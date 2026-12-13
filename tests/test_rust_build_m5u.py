"""Rust 작업 공간의 빌드 · cargo 시험 · 빌드 잠금 · 건너뛰기 규칙.

M5u §4.6 · RW20 (b) · RW27 · RW30.

rcm/ci 는 pytest 안에서 cargo 를 돌린다(결정 369 · Q7 (a)). 이 모듈의 `slow` 시험이 세 명령을 돌리고
「test result: ok. N passed」 의 N 이 0 보다 큰지 본다. `RCM_REQUIRE_RUST=1` 인 rcm-ci 에서 cargo 가
없으면 이 모듈은 skip 이 아니라 수집 오류다(`tests/rust_tool.py`).
"""

from __future__ import annotations

import ast
import fcntl
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

import rust_tool
from remote_ci_monitor import __version__

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = rust_tool.ROOT
#: 빌드 보고를 싣는 `user_properties` 의 키 — `tests/conftest.py` 의 같은 이름과 같다
RUST_BUILD_PROPERTY = "rcmw_build"


#: §4.6 의 세 명령 — (보고의 이름, cargo 인자)
_THREE_COMMANDS = (
    ("release", ("build", "--release", "--locked")),
    ("test-knobs", ("build", "--locked", "--features", "test-knobs")),
    ("test", ("test", "--locked")),
)


def _three_commands() -> tuple[dict[str, float], dict[str, str], int]:
    """세 명령을 돌린 (걸린 시간, 출력, 릴리스 바이너리 크기). 하나라도 실패면 AssertionError."""
    took: dict[str, float] = {}
    outputs: dict[str, str] = {}
    # cargo 는 빌드마다 `release/rcmw` 를 다시 놓는다 — 다른 워커가 그 자리를 보는 동안 지우지 않게
    # `release_binary()` 와 같은 잠금 아래에서 돈다(P2-4)
    with rust_tool.build_lock():  # mutcheck: m5u-three-cargo-commands-unlocked
        for name, args in _THREE_COMMANDS:
            began = time.monotonic()
            done = rust_tool.cargo(*args)
            took[name] = time.monotonic() - began
            outputs[name] = done.stdout + done.stderr
            assert done.returncode == 0, f"cargo {' '.join(args)}\n{outputs[name][-3000:]}"
        size = (rust_tool.target_dir() / "release" / "rcmw").stat().st_size
    return took, outputs, size


@pytest.mark.slow
def test_rw27_rw30_the_three_cargo_commands_build_and_run_tests(record_property):
    """§4.6 의 세 명령. 시험이 0개인 판은 통과로 세지 않는다. 걸린 시간 · 크기 · cargo 시험 수는
    rcm-ci 잡 로그에 남긴다(§3.6) — `record_property` 로 넘기면 `tests/conftest.py` 가 `-s`
    없이도 요약 구역 「Rust build」 에 찍는다."""
    took, outputs, size = _three_commands()
    passed = rust_tool.passed_count(outputs["test"])
    assert passed > 0, outputs["test"][-3000:]
    report = (
        "rcmw build: "
        + ", ".join(f"{k} {v:.1f}s" for k, v in took.items())
        + f", release binary {size} bytes, cargo tests {passed} passed"
    )
    print(report)
    record_property(RUST_BUILD_PROPERTY, report)


#: 빌드 보고 한 줄 — 세 명령의 시간, 릴리스 바이너리 크기, cargo 시험 수
_BUILD_REPORT = re.compile(
    r"rcmw build: release \d+\.\d+s, test-knobs \d+\.\d+s, test \d+\.\d+s, "
    r"release binary \d+ bytes, cargo tests \d+ passed"
)


@pytest.mark.slow
def test_rw27_the_build_report_reaches_the_job_log_without_s():
    """P3 1라운드 LOW · §3.6 — 빌드 시간 · 바이너리 크기 · cargo 시험 수는 rcm-ci 잡 로그(pytest
    의 출력)에 남아야 한다. 통과한 시험의 `print` 는 `-s` 없이 안 보이므로 요약 구역으로 낸다.
    xdist(`-n 2`)에서도 컨트롤러의 요약에 나온다.

    자식 pytest 는 `rust_tool.run_tree` 로 돈다. 시한에 걸리면 자식의 그룹과 거기서 새 세션으로
    나간 자손(cargo 시험의 잡 · 감독자)까지 거두고, 끝난 뒤 남은 프로세스가 0 인지 본다(FL3 —
    rcm-ci 잡 4527 에서 `subprocess.run` 의 시한이 cargo 시험 바이너리와 감독자 셋을 7시간 넘게
    남겼다). 시한은 자식이 도는 세 cargo 명령의 상한(`CARGO_TIMEOUT_SECONDS`, 하나마다)의 합이다."""
    out = rust_tool.run_tree(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
            "-n",
            "2",
            "tests/test_rust_build_m5u.py::test_rw27_rw30_the_three_cargo_commands_build_and_run_tests",
        ],
        cwd=ROOT,
        timeout=rust_tool.CARGO_TIMEOUT_SECONDS * len(_THREE_COMMANDS),
    )
    assert out.survivors == [], f"the child run left processes behind: {out.survivors}"
    assert out.returncode is not None, f"the child run timed out\n{out.stdout[-2000:]}"
    assert out.returncode == 0, out.stdout[-2000:]
    assert _BUILD_REPORT.search(out.stdout), out.stdout[-2000:]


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


def _build_lock_is_held() -> bool:
    """`rust_tool` 의 빌드 잠금을 지금 누가 쥐고 있는가. flock 은 같은 프로세스라도 따로 연 파일끼리
    부딪치므로 이 프로세스가 쥔 잠금도 보인다."""
    folder = rust_tool.target_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".rcm-pytest.lock", "w") as probe:
        try:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(probe, fcntl.LOCK_UN)
        return False


def test_rw27_the_three_cargo_commands_run_under_the_build_lock(monkeypatch, tmp_path):
    """P2-4 — cargo 는 아무것도 안 바뀐 빌드에서도 `release/rcmw` 를 지우고 새 inode 로 다시
    놓는다. 세 명령이 빌드 잠금 밖에서 돌면 다른 xdist 워커의 `release_binary()` 가 확인하거나
    띄우는 그 파일이 사라진다(`FileNotFoundError` · 「no rcmw at」). 세 명령은 모두 그 잠금
    아래에서 돈다. cargo 는 가짜다 — 부를 때마다 잠금이 쥐어져 있는지 본다."""
    monkeypatch.setenv("CARGO_TARGET_DIR", str(tmp_path))
    (tmp_path / "release").mkdir()
    (tmp_path / "release" / "rcmw").write_bytes(b"rcmw")
    held: list[tuple[str, ...]] = []

    def fake_run(cmd, **kwargs):
        if _build_lock_is_held():
            held.append(tuple(cmd[1:]))
        return subprocess.CompletedProcess(cmd, 0, "test result: ok. 1 passed; 0 failed", "")

    monkeypatch.setattr(rust_tool.subprocess, "run", fake_run)
    _three_commands()
    assert held == [args for _name, args in _THREE_COMMANDS]


@pytest.mark.slow
def test_rw27_the_release_binary_a_test_runs_is_not_replaced_by_another_build(request):
    """P2-4 — `release_binary()` 가 준 경로는 다른 워커의 빌드(같은 대상 폴더의
    `cargo build --release`)가 지우거나 바꾸지 못한다: cargo 가 다시 놓는 `release/rcmw` 가 아니라
    이 프로세스 몫의 하드 링크다."""
    mine = rust_tool.release_binary(request)
    before = mine.stat().st_ino
    with rust_tool.build_lock():  # 다른 워커의 빌드 그대로
        rebuilt = rust_tool.cargo("build", "--release", "--locked")
    assert rebuilt.returncode == 0, rebuilt.stderr[-2000:]
    after = mine.stat().st_ino if mine.exists() else None
    assert after == before, f"another build replaced the rcmw this process runs: {mine}"
    # Linux 의 cargo 는 `release/rcmw` 를 하드 링크로 놓고, 바뀐 것이 없으면 그대로 둔다(macOS 는
    # 빌드마다 새 inode 다). 그래서 그 자리가 없는 순간을 잠금 아래에서 직접 만든다
    with rust_tool.build_lock():
        (rust_tool.target_dir() / "release" / "rcmw").unlink()
        alone = mine.stat().st_ino if mine.exists() else None
        restored = rust_tool.cargo("build", "--release", "--locked")
    assert restored.returncode == 0, restored.stderr[-2000:]
    assert alone == before, f"the rcmw this process runs is the one cargo replaces: {mine}"


@pytest.mark.slow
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


def _load_mutcheck():
    path = ROOT / "scripts" / "mutcheck.py"
    spec = importlib.util.spec_from_file_location("mutcheck_rust_under_test", path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("runner", ["cargo", "pytest"])
def test_rw27_mutcheck_runs_every_cargo_command_under_the_toolchain_pin(
    monkeypatch, tmp_path, runner
):
    """P3 1라운드 LOW — rustup 은 cwd 에서 위로 `rust-toolchain.toml` 을 찾는다. 사본 뿌리에서
    `--manifest-path rust/Cargo.toml` 로 부르면 핀(`rust/rust-toolchain.toml`)을 지나쳐 기본
    툴체인이 돈다. mutcheck 의 cargo 호출(cargo 러너의 대조군 · 변이 · `--list`, `.rs` 변이의
    컴파일 확인)은 모두 `<사본>/rust` 에서 돈다."""
    mc = _load_mutcheck()
    project = tmp_path / "proj"
    (project / "rust").mkdir(parents=True)
    (project / "rust" / "rust-toolchain.toml").write_text('[toolchain]\nchannel = "1.0.0"\n')
    (project / "rust" / "x.rs").write_text("fn f() { OLD }\n")
    copy = tmp_path / "copy"
    copy.mkdir()
    monkeypatch.setattr(mc, "ROOT", project)
    monkeypatch.setattr(mc.shutil, "which", lambda name, path=None: f"/fake/bin/{name}")
    cargo_cwds: list[Path] = []
    runs = iter([0, 1])

    def fake_pytest(cmd, cwd, env=None):
        if cmd[0] == "/fake/bin/cargo":
            cargo_cwds.append(Path(cwd))
        return next(runs), 0.1, ""

    def fake_run(cmd, **kwargs):
        if cmd[0] == "/fake/bin/cargo":
            cargo_cwds.append(Path(kwargs["cwd"]))
        return subprocess.CompletedProcess(cmd, 0, "x::y: test\n", "")

    monkeypatch.setattr(mc, "_pytest", fake_pytest)
    monkeypatch.setattr(mc.subprocess, "run", fake_run)
    m = mc.Mutant(name="x", path="rust/x.rs", old="OLD", new="NEW", tests=("x::",), runner=runner)
    ok, info = mc._run_in_copy(m, copy, dict(os.environ))
    assert ok, info
    assert cargo_cwds, "no cargo command was run"
    assert set(cargo_cwds) == {copy / "rust"}, cargo_cwds


def _pytest_without_cargo(
    tmp_path, *, workers: str = "0", path: str | None = None, **extra: str
) -> subprocess.CompletedProcess:
    """cargo 가 PATH 에 없는 셸에서 Rust 시험 모듈 하나를 돌린다(`path` 를 주면 그 PATH 로).

    PATH 는 빈 폴더 하나다. `/usr/bin:/bin` 이면 `/usr/bin/cargo` 를 둔 호스트(배포판의 cargo
    꾸러미)에서 cargo 가 있는 셸이 된다(P3 1라운드 LOW). 하위 pytest 는 절대 경로로 뜨고 이 모듈은
    PATH 의 도구를 부르지 않는다."""
    if path is None:
        empty = tmp_path / "no-cargo-bin"
        empty.mkdir(exist_ok=True)
        path = str(empty)
        assert shutil.which("cargo", path=path) is None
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


@pytest.mark.slow  # 하위 pytest 가 cargo metadata 를 돈다
def test_rw30_with_cargo_the_summary_has_no_skip_line(tmp_path):
    """cargo 가 있으면 그 줄은 없다 — 이 시험 자신의 PATH 로 같은 모듈을 돌린다."""
    out = _pytest_without_cargo(tmp_path, path=os.environ["PATH"])
    assert out.returncode == 0, out.stdout[-2000:]
    assert "Rust tests skipped" not in out.stdout, out.stdout[-2000:]


def test_rw30_require_rust_turns_a_missing_cargo_into_a_collection_error(tmp_path):
    out = _pytest_without_cargo(tmp_path, **{rust_tool.REQUIRE_ENV: "1"})
    assert out.returncode != 0, out.stdout[-2000:]
    assert "RustRequired" in out.stdout and "skipped" not in out.stdout, out.stdout[-2000:]


#: 시험 본문에 이 글이 있으면 cargo 나 rustc 를 부른다. `release_binary` · `rcmw` 픽스처는 빌드할
#: 때 `rust_tool` 이 그 자리에서 `slow` 를 단다(`_once`)
_CALLS_RUST = ("rust_tool.cargo(", "rust_tool.cargo_test(", '"rustc"', '"cargo"')
#: cargo 를 부르지 않고 가짜로 바꾼 시험의 표시
_FAKES_CARGO = "monkeypatch.setattr(rust_tool.subprocess"


def test_rw27_tests_that_call_cargo_or_rustc_are_marked_slow():
    """P3 1라운드 LOW — cargo · rustc 를 부르는 시험은 `@pytest.mark.slow` 를 단다. 그 시간은
    부하와 차가운 캐시에 따라 크게 변하고 conftest 의 시간 예산(직렬 20초)을 넘을 수 있다."""
    unmarked = []
    for path in sorted((ROOT / "tests").glob("test_rust_*_m5u.py")):
        text = path.read_text(encoding="utf-8")
        for node in ast.parse(text).body:
            if not isinstance(node, ast.FunctionDef) or not node.name.startswith("test_"):
                continue
            body = ast.get_source_segment(text, node) or ""
            if _FAKES_CARGO in body or not any(needle in body for needle in _CALLS_RUST):
                continue
            slow = any(ast.unparse(d) == "pytest.mark.slow" for d in node.decorator_list)
            if not slow:
                unmarked.append(f"{path.name}::{node.name}")
    assert unmarked == []


def test_rw30_the_require_rule_itself(tmp_path):
    """`find_cargo` — 켜짐(`1` 등)이면 없음이 예외, 꺼짐(없음 · 빈 값 · `0`)이면 None."""
    empty = str(tmp_path)
    for value in ("1", "yes"):
        with pytest.raises(rust_tool.RustRequired):
            rust_tool.find_cargo({"PATH": empty, rust_tool.REQUIRE_ENV: value})
    for env in ({"PATH": empty}, {"PATH": empty, rust_tool.REQUIRE_ENV: ""}):
        assert rust_tool.find_cargo(env) is None
    assert rust_tool.find_cargo({"PATH": empty, rust_tool.REQUIRE_ENV: "0"}) is None
