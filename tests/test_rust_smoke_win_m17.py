"""태그 빌드가 내보낼 Windows `rcmw.exe` 의 스모크(M17 R3 · WM84, 결정 776).

`tests/test_rust_smoke_m5u.py` 의 Windows 짝이다. 릴리스의 `rcmw-smoke-windows` 잡이
`rcmw-build-windows` 가 지은 **그 같은 파일**로 이 모듈을 돌고, 통과해야 `github-release` 가 그
파일을 `rcmw-x86_64-pc-windows-msvc.exe` 자산과 `SHA256SUMS` 로 올린다
(`tests/test_m17_r3_release.py` 가 순서를 잠근다). `ci.yml` 의 손으로 도는 `rcmw-windows` 잡도
같은 모듈을 자기가 지은 파일로 돌린다.

바이너리는 env `RCMW_SMOKE_BINARY` 가 주면 그 파일이다(태그 잡). 없으면 이 체크아웃의 `rust/` 를
`cargo build --release --locked` 한 것이다(개발 PC). 보는 것은 넷이다. `--version` 이 태그(없으면
`__version__`)와 같은지, `supervise` 가 Windows 에서 쓰지 않는다고 밝히고 125 로 끝나는지, 진짜
서버에 등록하고 잡 하나를 성공으로 끝내는지(앞단 `rcm worker` 가 이 파일을 띄운다 — 격리된 임시
서버 · 포트 · 폴더), 바이트에 빌드 머신 경로가 없는지(§8)다. 경로 시험은 `RCMW_SMOKE_BINARY` 가
있을 때만 돈다 — 경로를 지우는 `RUSTFLAGS` 는 태그 잡의 것이다.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import rust_tool
from rcmw_rig import Rig, copy_rcmw, python_preset
from remote_ci_monitor import __version__
from remote_ci_monitor.job_supervisor import NOT_STARTED_MARKER

#: 태그 잡이 스모크할 파일을 넘기는 env
SMOKE_ENV = "RCMW_SMOKE_BINARY"
GIVEN = os.environ.get(SMOKE_ENV, "")
#: GitHub 러너인가 — 거기서 파일 경로가 비어 있으면 건너뛰지 않고 실패한다(`given_binary`)
ON_CI = bool(os.environ.get("GITHUB_ACTIONS"))

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the Windows rcmw.exe smoke")
pytestmark = [
    windows_only,
    pytest.mark.skipif(not (GIVEN or ON_CI or rust_tool.AVAILABLE), reason=rust_tool.SKIP_REASON),
]


def given_binary(given: str, on_ci: bool) -> Path | None:
    """스모크할 파일 — env 가 준 것. 없으면 None(개발 PC 는 이 체크아웃을 지어 쓴다)."""
    if given:
        path = Path(given).expanduser().absolute()
        assert path.is_file() and path.suffix == ".exe", f"{SMOKE_ENV}={given}: not an .exe file"
        return path
    if on_ci:  # mutcheck: m17-smoke-on-ci-builds-its-own-binary
        raise AssertionError(
            f"{SMOKE_ENV} is empty on a CI runner: the smoke must test the file the job built "
            "and will publish, never a fresh build of this checkout"
        )
    return None


@pytest.fixture(scope="module")
def rcmw(request: pytest.FixtureRequest) -> Path:
    return given_binary(GIVEN, ON_CI) or rust_tool.release_binary(request)


def _want_version() -> str:
    tag = os.environ.get("TAG", "")
    return tag[1:] if tag.startswith("v") else __version__


def test_wm84_the_release_binary_of_a_checkout_is_the_exe_cargo_builds(rcmw):
    # D3 — `release_binary()` 는 Windows 에서 `release/rcmw.exe` 를 본다
    assert rust_tool.BINARY_NAME == "rcmw.exe"
    assert rcmw.name == "rcmw.exe" or GIVEN


@pytest.mark.slow
def test_wm84_the_binary_reports_the_tag_version(rcmw):
    done = subprocess.run([str(rcmw), "--version"], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == _want_version() == __version__


@pytest.mark.slow
def test_wm84_supervise_says_it_is_not_used_on_windows_and_exits_125(rcmw, tmp_path):
    flag = tmp_path / "ran"
    done = subprocess.run(
        [
            str(rcmw),
            "supervise",
            "--parent",
            "1",
            "--grace",
            "1",
            "--",
            sys.executable,
            "-c",
            f"open({str(flag)!r}, 'w').close()",
        ],
        cwd=tmp_path,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 125
    # 표지는 표준 오류로 나온다(Windows 에는 supervise 가 없다 — 러너는 Job Object 로 트리를 끝낸다)
    assert done.stderr.startswith(NOT_STARTED_MARKER.encode()), done.stderr
    assert b"not used on Windows" in done.stderr
    assert not flag.exists()


@pytest.mark.slow
def test_wm84_the_binary_registers_runs_a_job_and_finishes_it(rcmw, tmp_path):
    """진짜 서버(`rcm serve`)에 등록하고 성공 잡 하나를 돌려 끝낸다 — 앞단이 이 파일을 띄운다."""
    rig = Rig(tmp_path)
    try:
        rig.write_config(python_preset("ok", "print('::rcm::summary::smoke ok')"))
        rig.client = rig.token("laptop")
        worker_token = rig.token("w-smoke", "--worker")
        rig.start_server()
        exe = copy_rcmw(rcmw, tmp_path / "bin" / "rcmw.exe")
        rig.start_worker("w-smoke", worker_token, rust=exe)
        doc = rig.wait_state(rig.submit("ok"), ("succeeded", "failed", "cancelled"))
        assert doc["state"] == "succeeded", (doc, rig.logs())
    finally:
        rig.close()


@pytest.mark.slow
@pytest.mark.skipif(not GIVEN, reason="the path-free build is the tag job's own RUSTFLAGS")
def test_wm84_the_binary_holds_no_build_machine_paths(rcmw):
    data = rcmw.read_bytes()
    assert b"\\Users\\" not in data
    assert b"/Users/" not in data
    assert b"/home/" not in data
    assert b"RCM_TEST_" not in data  # 시험 훅이 없는 릴리스 프로필(결정 373)
    workspace = os.environ.get("GITHUB_WORKSPACE", "")
    if workspace:
        assert workspace.encode() not in data
