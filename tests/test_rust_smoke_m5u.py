"""태그 빌드가 내보낼 `rcmw` 의 스모크(M5u PR6 · RW33 · 결정 391, 오너 Q3 (i)).

운영자가 받는 `rcmw` 는 태그 때 GitHub Actions 의 `rcmw-build` 잡이 빌드한다. rcm-ci(맥미니)가
시험한 빌드와 다른 머신이다. 그래서 `rcmw-smoke` 잡이 **그 같은 파일**로 이 모듈을 돌고, 통과해야
`github-release` 가 그 파일을 자산과 `SHA256SUMS` 로 올린다(`.github/workflows/release.yml`,
`tests/test_ci_release_workflow.py` 가 순서를 잠근다). 스모크가 빨가면 Release 도 wheel 도 나가지
않는다(PLAN 「fail-open 금지」).

바이너리는 env `RCMW_SMOKE_BINARY` 가 주면 그 파일이다(태그 잡). 없으면 이 체크아웃의 `rust/` 를
태그 잡과 같은 `--remap-path-prefix` 로 빌드한 것이다(rcm-ci · 개발 머신). 보는 것은 넷이다.
`--version` 이 태그(없으면 `__version__`)와 같은지, `supervise` 가 미시작일 때 125 와 표지를 내는지,
진짜 서버에 등록하고 성공 잡 하나를 돌려 finish 하는지(와이어 골든 대조 — `worker_golden` 의
`success` 시나리오), 바이트에 빌드 머신 경로(`/Users/` · `/home/`)가 없는지(§8)다.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import rust_tool
import worker_golden as wg
from remote_ci_monitor import __version__
from remote_ci_monitor.job_supervisor import NOT_STARTED_MARKER
from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV

#: 태그 잡이 스모크할 파일을 넘기는 env
SMOKE_ENV = "RCMW_SMOKE_BINARY"
GIVEN = os.environ.get(SMOKE_ENV, "")

pytestmark = pytest.mark.skipif(not (GIVEN or rust_tool.AVAILABLE), reason=rust_tool.SKIP_REASON)

#: 태그 잡(`rcmw-build`)과 같은 경로 지우기. 왼쪽은 그 잡의 `$GITHUB_WORKSPACE` 와 `$HOME` 자리다 —
#: `tests/test_ci_release_workflow.py` 가 워크플로의 글과 맞춘다
REMAP = ("{workspace}=/rcm", "{home}=~")


def remap_flags(workspace: Path, home: Path) -> str:
    return " ".join(
        "--remap-path-prefix=" + r.format(workspace=workspace, home=home) for r in REMAP
    )


def _remapped_release() -> Path:
    """`rust/` 를 태그 잡과 같은 `RUSTFLAGS` 로 `--release --locked` 빌드한 이 프로세스 몫.
    대상 폴더(`<target>/rcm-remap`)를 따로 둬 보통 릴리스 빌드의 inode 를 건드리지 않는다.
    끝난 프로세스의 몫(`rcm-pytest-held-remap/<pid>/`)은 `rust_tool._hold` 처럼 지운다."""
    target = rust_tool.target_dir()
    out = target / "rcm-remap"
    flags = remap_flags(rust_tool.ROOT, Path.home())
    with rust_tool.build_lock():
        held_dir = target / "rcm-pytest-held-remap"
        for entry in held_dir.iterdir() if held_dir.is_dir() else ():
            pid = int(entry.name) if entry.name.isdigit() else os.getpid()
            if pid != os.getpid() and not rust_tool._alive(pid):
                shutil.rmtree(entry, ignore_errors=True)
        done = subprocess.run(
            [
                rust_tool.CARGO or "cargo",
                "build",
                "--release",
                "--locked",
                "--target-dir",
                str(out),
            ],
            cwd=rust_tool.RUST_DIR,
            env={**os.environ, "RUSTFLAGS": flags},
            capture_output=True,
            text=True,
            timeout=rust_tool.CARGO_TIMEOUT_SECONDS,
            check=False,
        )
        assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
        mine = target / "rcm-pytest-held-remap" / str(os.getpid())
        mine.mkdir(parents=True, exist_ok=True)
        held = mine / "rcmw"
        held.unlink(missing_ok=True)
        try:
            os.link(out / "release" / "rcmw", held)
        except OSError:
            shutil.copy2(out / "release" / "rcmw", held)
    return held


@pytest.fixture(scope="module")
def rcmw() -> Path:
    if GIVEN:
        path = Path(GIVEN).expanduser().absolute()
        assert path.is_file() and os.access(path, os.X_OK), (
            f"{SMOKE_ENV}={GIVEN}: not an executable"
        )
        return path
    return _remapped_release()


def _want_version() -> str:
    tag = os.environ.get("TAG", "")
    return tag[1:] if tag.startswith("v") else __version__


@pytest.mark.slow
def test_rw33_the_binary_reports_the_tag_version(rcmw):
    done = subprocess.run([str(rcmw), "--version"], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == _want_version() == __version__


@pytest.mark.slow
def test_rw33_supervise_starts_nothing_for_a_gone_parent_and_exits_125(rcmw, tmp_path):
    flag = tmp_path / "ran"
    done = subprocess.run(
        [str(rcmw), "supervise", "--parent", "1", "--grace", "1", "--", "touch", str(flag)],
        cwd=tmp_path,
        capture_output=True,
        timeout=30,
        start_new_session=True,
    )
    assert done.returncode == 125
    assert done.stdout.startswith(f"{NOT_STARTED_MARKER}parent_gone\n".encode()), done.stdout
    assert not flag.exists()


@pytest.mark.slow
def test_rw33_the_binary_registers_runs_a_job_and_matches_the_golden(rcmw, tmp_path, monkeypatch):
    """진짜 서버(`rcm serve`)에 등록하고 성공 잡 하나를 돌려 finish 한다 — 녹화기가 적은 요청이
    커밋된 골든 `success` 와 같다(Rust 만 보내는 `worker_impl` 은 허용 목록으로 빠진다)."""
    monkeypatch.setenv(WORKER_IMPL_ENV, "rust")
    monkeypatch.setenv(WORKER_BINARY_ENV, str(rcmw))
    rec = wg.run_scenario("success", tmp_path)
    registers = [r for r in rec.records if r["target"] == "/worker/register"]
    assert registers, rec.records
    assert all(json.loads(r["body"]).get("worker_impl") == "rust" for r in registers)
    assert any(r["target"].endswith("/finish") for r in rec.records), rec.records
    assert wg.recording_problems(rec, wg.load_allowed(), impl="rust", version=__version__) == []


@pytest.mark.slow
def test_rw33_s8_the_binary_holds_no_build_machine_paths(rcmw):
    data = rcmw.read_bytes()
    assert b"/Users/" not in data
    assert b"/home/" not in data
    assert b"RCM_TEST_" not in data  # 시험 훅이 없는 릴리스 프로필(결정 373)


def test_rw33_the_remapped_build_clears_what_dead_runs_left(monkeypatch, tmp_path):
    # P6-1 P3-L (e) — 끝난 프로세스의 `rcm-pytest-held-remap/<pid>/` 는 남기지 않는다
    # (`rust_tool._hold` 와 같은 규칙). cargo 는 가짜다
    target = tmp_path / "target"
    p = subprocess.Popen(["/usr/bin/true"])
    p.wait()
    assert not rust_tool._alive(p.pid)
    dead = target / "rcm-pytest-held-remap" / str(p.pid)
    dead.mkdir(parents=True)
    (dead / "rcmw").write_bytes(b"old")

    def fake_run(argv, **kwargs):
        out = Path(argv[argv.index("--target-dir") + 1]) / "release"
        out.mkdir(parents=True, exist_ok=True)
        (out / "rcmw").write_bytes(b"rcmw")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(rust_tool, "target_dir", lambda: target)
    monkeypatch.setattr(subprocess, "run", fake_run)
    held = _remapped_release()
    assert held.read_bytes() == b"rcmw" and held.parent.name == str(os.getpid())
    assert not dead.exists(), "a dead run's hold stays"
