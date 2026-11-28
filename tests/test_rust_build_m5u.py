"""Rust 작업 공간의 빌드 · cargo 시험 · 빌드 잠금 · 건너뛰기 규칙.

M5u §4.6 · RW20 (b) · RW27 · RW30.

rcm/ci 는 pytest 안에서 cargo 를 돌린다(결정 369 · Q7 (a)). 이 모듈의 `slow` 시험이 세 명령을 돌리고
「test result: ok. N passed」 의 N 이 0 보다 큰지 본다. `RCM_REQUIRE_RUST=1` 인 rcm-ci 에서 cargo 가
없으면 이 모듈은 skip 이 아니라 수집 오류다(`tests/rust_tool.py`).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import tomllib

import pytest

import rust_tool
from remote_ci_monitor import __version__

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = rust_tool.ROOT


@pytest.mark.slow
def test_rw27_rw30_the_three_cargo_commands_build_and_run_tests():
    """§4.6 의 세 명령. 시험이 0개인 판은 통과로 세지 않는다. 걸린 시간과 크기는 rcm-ci 잡
    로그에 남긴다(§3.6)."""
    took: dict[str, float] = {}
    outputs: dict[str, str] = {}
    for name, args in (
        ("release", ("build", "--release", "--locked")),
        ("test-knobs", ("build", "--locked", "--features", "test-knobs")),
        ("test", ("test", "--locked")),
    ):
        began = time.monotonic()
        done = rust_tool.cargo(*args)
        took[name] = time.monotonic() - began
        outputs[name] = done.stdout + done.stderr
        assert done.returncode == 0, f"cargo {' '.join(args)}\n{outputs[name][-3000:]}"
    assert rust_tool.passed_count(outputs["test"]) > 0, outputs["test"][-3000:]
    size = (rust_tool.target_dir() / "release" / "rcmw").stat().st_size
    print(
        "rcmw build: "
        + ", ".join(f"{k} {v:.1f}s" for k, v in took.items())
        + f", release binary {size} bytes"
    )


def test_rw20_b_rcmw_version_is_the_python_version(request):
    """빌드 잠금 — 바이너리의 `--version` 은 `__version__` 그대로다(등록 `version` 과 같은 값)."""
    out = subprocess.run(
        [str(rust_tool.release_binary(request)), "--version"],
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert (out.returncode, out.stdout) == (0, f"{__version__}\n".encode())


def test_rw27_the_release_binary_carries_no_test_hook(request):
    """시험 훅과 `test-knobs` 의 env 는 `RCM_TEST_` 로 시작한다. 릴리스 바이너리에는 그 글자가
    없다(결정 373 · RW26 (d) 의 바이트 검사)."""
    data = rust_tool.release_binary(request).read_bytes()
    assert b"RCM_TEST_" not in data


def test_rw30_the_toolchain_is_one_pinned_version():
    """`rust/rust-toolchain.toml` 은 버전 하나를 고정하고 `rust/` 에서 도는 rustc 가 그 버전이다."""
    pinned = tomllib.loads((rust_tool.RUST_DIR / "rust-toolchain.toml").read_text())["toolchain"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", pinned["channel"]), pinned
    rustc = subprocess.run(
        ["rustc", "--version"],
        cwd=rust_tool.RUST_DIR,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env={
            **os.environ,
            "PATH": os.path.dirname(rust_tool.CARGO) + os.pathsep + os.environ["PATH"],
        },
    )
    assert rustc.stdout.startswith(f"rustc {pinned['channel']} "), rustc


@pytest.mark.parametrize("value", ["~/rcm-ci-cargo-target", "relative/cargo-target"])
def test_rw30_cargo_and_the_tests_use_one_target_folder(monkeypatch, value):
    """P3 1라운드 v2 — cargo 는 env 의 `CARGO_TARGET_DIR` 를 펼치지 않는다: `~` 는 글자 그대로의
    폴더이고 상대 경로는 cargo 의 cwd(`rust/`) 기준이다. `target_dir()` 는 그 값을 펼친 절대 경로로
    읽고 cargo 에도 같은 값을 넘긴다 — 시험이 찾는 바이너리가 cargo 가 만든 그것이다."""
    seen: dict = {}

    def fake_run(cmd, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setenv("CARGO_TARGET_DIR", value)
    monkeypatch.setattr(rust_tool.subprocess, "run", fake_run)
    rust_tool.cargo("--version")
    folder = rust_tool.target_dir()
    assert folder.is_absolute() and "~" not in folder.parts, folder
    assert (seen.get("env") or {}).get("CARGO_TARGET_DIR") == str(folder), seen.get("env")


def _pytest_without_cargo(
    tmp_path, *, workers: str = "0", path: str = "/usr/bin:/bin", **extra: str
) -> subprocess.CompletedProcess:
    """cargo 가 PATH 에 없는 셸에서 Rust 시험 모듈 하나를 돌린다(`path` 를 주면 그 PATH 로)."""
    env = {k: v for k, v in os.environ.items() if k != rust_tool.REQUIRE_ENV}
    env.update(PATH=path, **extra)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
            "--color=yes",
            "-n",
            workers,
            "tests/test_rust_deps_m5u.py",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_rw30_without_require_rust_a_missing_cargo_is_a_skip(tmp_path):
    out = _pytest_without_cargo(tmp_path)
    assert out.returncode == 0, out.stdout[-2000:]
    assert re.search(r"\d+ skipped", out.stdout), out.stdout[-2000:]
    assert "passed" not in out.stdout


#: 요약의 빨간 줄 — 터미널 색 빨강(31) 으로 시작해 그 제목을 담은 구역 줄
_RED_SKIP_LINE = re.compile(r"\x1b\[31m[^\n]*Rust tests skipped: cargo is not on PATH")


@pytest.mark.parametrize("workers", ["0", "2"])
def test_rw30_a_skip_for_a_missing_cargo_prints_a_red_line_in_the_summary(tmp_path, workers):
    """§4.6 「그 env 가 없으면 Rust 시험을 skip 하고 요약에 빨간 줄을 찍는다」. xdist(`-n 2`)
    에서도 컨트롤러의 요약에 나온다. 줄에는 건너뛴 수와 `RCM_REQUIRE_RUST=1` 이 있다."""
    out = _pytest_without_cargo(tmp_path, workers=workers)
    assert out.returncode == 0, out.stdout[-2000:]
    assert _RED_SKIP_LINE.search(out.stdout), out.stdout[-2000:]
    assert re.search(r"\d+ Rust tests? skipped [^\n]*RCM_REQUIRE_RUST=1", out.stdout), out.stdout[
        -2000:
    ]


def test_rw30_the_summary_hook_knows_the_skip_reason():
    """conftest 는 `rust_tool` 을 들여오지 않고 이유의 첫머리로 센다 — 두 글자가 같다."""
    import conftest

    assert rust_tool.SKIP_REASON.startswith(conftest.RUST_SKIP_MARK)


def test_rw30_with_cargo_the_summary_has_no_skip_line(tmp_path):
    """cargo 가 있으면 그 줄은 없다 — 이 시험 자신의 PATH 로 같은 모듈을 돌린다."""
    out = _pytest_without_cargo(tmp_path, path=os.environ["PATH"])
    assert out.returncode == 0, out.stdout[-2000:]
    assert "Rust tests skipped" not in out.stdout, out.stdout[-2000:]


def test_rw30_require_rust_turns_a_missing_cargo_into_a_collection_error(tmp_path):
    out = _pytest_without_cargo(tmp_path, **{rust_tool.REQUIRE_ENV: "1"})
    assert out.returncode != 0, out.stdout[-2000:]
    assert "RustRequired" in out.stdout and "skipped" not in out.stdout, out.stdout[-2000:]


def test_rw30_the_require_rule_itself(tmp_path):
    """`find_cargo` — 켜짐(`1` 등)이면 없음이 예외, 꺼짐(없음 · 빈 값 · `0`)이면 None."""
    empty = str(tmp_path)
    for value in ("1", "yes"):
        with pytest.raises(rust_tool.RustRequired):
            rust_tool.find_cargo({"PATH": empty, rust_tool.REQUIRE_ENV: value})
    for env in ({"PATH": empty}, {"PATH": empty, rust_tool.REQUIRE_ENV: ""}):
        assert rust_tool.find_cargo(env) is None
    assert rust_tool.find_cargo({"PATH": empty, rust_tool.REQUIRE_ENV: "0"}) is None
