"""시험이 Rust 작업 공간(`rust/`)을 빌드하고 cargo 시험을 돌리는 도구(M5u §4.6 · §7.2 · 결정 369).

cargo 는 `PATH` 에서만 찾는다. 운영 프리셋 `rcm-ci` 는 cargo 가 든 PATH 를 준다.

- `RCM_REQUIRE_RUST` 가 비어 있지 않고 `0` 이 아니면(rcm-ci 는 `1`) cargo 가 없을 때 이 모듈을
  들여오는 순간 `RustRequired` 를 낸다. Rust 시험 모듈은 맨 위에서 이 모듈을 들여오므로 skip 이
  아니라 수집 오류로 끝난다.
- 그 env 가 없으면 `AVAILABLE` 이 거짓이고, Rust 시험 모듈은 맨 위의
  `pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)` 한 줄로
  건너뛴다. 본문 안의 `pytest.skip()` 은 쓰지 않는다(F63).

빌드는 세션마다 한 번이다. xdist 워커 여럿이 같은 대상 폴더를 쓰므로 `flock` 으로 줄을 세운다.
빌드를 하거나 기다린 시험은 그 시간이 setup 에 들어가므로 `slow` 표식을 그 자리에서 단다
(`tests/conftest.py` 의 시간 예산, F32). 대상 폴더는 `CARGO_TARGET_DIR` 이 있으면 그것
(rcm-ci 의 데운 캐시), 없으면 `rust/target` 이다.
"""

from __future__ import annotations

import fcntl
import os
import re
import shutil
import subprocess
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUST_DIR = ROOT / "rust"
MANIFEST = RUST_DIR / "Cargo.toml"
REQUIRE_ENV = "RCM_REQUIRE_RUST"
SKIP_REASON = (
    "cargo is not on PATH — the Rust tests are skipped (set RCM_REQUIRE_RUST=1 to make this a "
    "failure; rcm-ci does)"
)
#: cargo 빌드 한 번 · cargo 시험 한 판의 상한(초). 차가운 릴리스 빌드도 이 안에 끝난다
CARGO_TIMEOUT_SECONDS = 600
#: libtest 가 시험 바이너리마다 찍는 결과 줄
_RESULT_RE = re.compile(r"^test result: (\w+)\. (\d+) passed; (\d+) failed", re.M)


class RustRequired(RuntimeError):
    """`RCM_REQUIRE_RUST` 가 켜졌는데 cargo 가 없다 — Rust 시험을 건너뛰지 않고 실패로 만든다."""


def required(environ: Mapping[str, str]) -> bool:
    return environ.get(REQUIRE_ENV, "") not in ("", "0")


def find_cargo(environ: Mapping[str, str]) -> str | None:
    """cargo 의 경로. 없으면 None. `RCM_REQUIRE_RUST` 가 켜졌는데 없으면 `RustRequired`."""
    cargo = shutil.which("cargo", path=environ.get("PATH", ""))
    if cargo is None and required(environ):
        raise RustRequired(
            f"{REQUIRE_ENV}={environ.get(REQUIRE_ENV)!r} but cargo is not on PATH — the Rust "
            "tests are required here, so this is a collection error, not a skip"
        )
    return cargo


CARGO = find_cargo(os.environ)
AVAILABLE = CARGO is not None


def target_dir() -> Path:
    """cargo 의 대상 폴더(절대 경로). `CARGO_TARGET_DIR` 의 `~` 는 펼치고 상대 경로는 pytest 의
    cwd 기준으로 읽는다 — cargo 는 둘 다 하지 않으므로(`~` 는 글자 그대로, 상대 경로는 cargo 의
    cwd `rust/` 기준) `cargo()` 가 이 값을 cargo 에 넘긴다(P3 1라운드 v2)."""
    explicit = os.environ.get("CARGO_TARGET_DIR")
    if explicit:
        return Path(explicit).expanduser().absolute()
    return RUST_DIR / "target"


def cargo(*args: str, timeout: float = CARGO_TIMEOUT_SECONDS) -> subprocess.CompletedProcess:
    """`cargo <args>` 를 `rust/` 에서 돌린다. 출력은 글로 모은다(stdout + stderr). 대상 폴더는
    `target_dir()` 그대로다."""
    if CARGO is None:
        raise RustRequired(SKIP_REASON)
    return subprocess.run(
        [CARGO, *args],
        cwd=RUST_DIR,
        env={**os.environ, "CARGO_TARGET_DIR": str(target_dir())},
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def passed_count(output: str) -> int:
    """libtest 결과 줄의 「N passed」 합. 한 줄이라도 ok 가 아니면 -1."""
    total = 0
    for status, passed, _failed in _RESULT_RE.findall(output):
        if status != "ok":
            return -1
        total += int(passed)
    return total


_BUILT: dict[str, Path] = {}


@contextmanager
def build_lock() -> Iterator[None]:
    """대상 폴더의 빌드 잠금(`.rcm-pytest.lock` 의 flock). 그 폴더에 바이너리를 놓는 cargo 는 이
    잠금 아래에서 돈다."""
    folder = target_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".rcm-pytest.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _locked(key: str, args: tuple[str, ...]) -> None:
    """대상 폴더의 잠금을 잡고 `cargo <args>` 를 돌린다. 실패면 AssertionError(출력 꼬리와 함께)."""
    with build_lock():
        done = cargo(*args)
    if done.returncode != 0:
        tail = "\n".join(done.stdout.splitlines()[-20:] + done.stderr.splitlines()[-20:])
        raise AssertionError(f"cargo {' '.join(args)} failed (exit {done.returncode})\n{tail}")


def _once(key: str, args: tuple[str, ...], request: object | None) -> None:
    if key in _BUILT:
        return
    if request is not None:  # 이 시험이 빌드 시간을 낸다 — 시간 예산 밖으로(F32)
        import pytest

        request.node.add_marker(pytest.mark.slow)  # type: ignore[attr-defined]
    _locked(key, args)
    _BUILT[key] = target_dir()


def release_binary(request: object | None = None) -> Path:
    """`cargo build --release --locked` 로 만든 `rcmw` 의 경로(세션에 한 번 빌드)."""
    _once("release", ("build", "--release", "--locked"), request)
    path = target_dir() / "release" / "rcmw"
    assert path.is_file(), f"no rcmw at {path}"
    return path


def cargo_test(filter_prefix: str, request: object | None = None) -> tuple[int, str]:
    """`cargo test --locked -- <filter_prefix>` 의 (passed 합, 출력). 시험 바이너리 빌드는 세션에
    한 번이다(`--no-run`)."""
    _once("test", ("test", "--locked", "--no-run"), request)
    done = cargo("test", "--locked", "--", filter_prefix)
    output = done.stdout + done.stderr
    if done.returncode != 0:
        return -1, output
    return passed_count(output), output
