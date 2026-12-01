"""`rust_tool.Tree` — 시험이 띄운 자식 pytest · cargo 와 그 자손을 시한에 거둔다(FL3).

rcm-ci 잡 4527 에서 `test_rw27_the_build_report_reaches_the_job_log_without_s` 가 띄운 자식
pytest 안의 `cargo test --locked` 가 600초를 넘겼다. `subprocess.run(timeout=…)` 은 바로 아래
자식(cargo)만 죽인다. 그래서 cargo 시험 바이너리와 그것이 띄운 감독자(`supervise --parent <pid>`,
제 세션의 우두머리) 셋이 부모 1 에 붙어 7시간 넘게 남았다. `Tree` 는 자식을 새 세션에 두고, 시한에
걸리면 그 그룹과 그 그룹 밖으로 나간 자손(새 세션)까지 죽인 뒤 다 사라졌는지 본다.

자손은 진짜 프로세스(`sleep`)지만 시한은 대역이다: 자손이 다 뜬 것을 본 뒤 `finish(timeout=0)`
을 부르므로 부하와 관계없이 시한 쪽 길을 탄다.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import rust_tool

#: 자식이 띄우는 자손 둘 — 같은 그룹의 것, 그리고 감독자처럼 새 세션으로 나간 것. 둘 다 오래 잔다
SPAWNS_TWO = """
import subprocess, sys, time
from pathlib import Path

quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
same = subprocess.Popen(["sleep", "300"], **quiet)
other = subprocess.Popen(["sleep", "301"], start_new_session=True, **quiet)
Path(sys.argv[1]).write_text(f"{same.pid} {other.pid}")
if sys.argv[2] == "stay":
    time.sleep(300)
"""


def _alive(pid: int) -> bool:
    out = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False
    ).stdout.strip()
    return bool(out) and not out.startswith("Z")


def _pids(pidfile: Path) -> list[int]:
    """자식이 적은 자손 pid 둘. 자식이 뜨고 적을 때까지 기다린다(시한이 아니라 준비 기다림)."""
    began = time.monotonic()
    while not pidfile.is_file() or len(pidfile.read_text().split()) != 2:
        assert time.monotonic() - began < 60, "the child never wrote its descendants"
        time.sleep(0.05)
    return [int(p) for p in pidfile.read_text().split()]


def _kill(pids: list[int]) -> None:
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def test_fl3_a_timed_out_tree_leaves_no_process(tmp_path):
    """FL3 — 시한에 걸린 자식의 자손은, 같은 그룹이든 새 세션으로 나갔든, `finish` 가 돌아올 때
    하나도 살아 있지 않다. `survivors` 도 비어 있다."""
    pidfile = tmp_path / "pids"
    tree = rust_tool.Tree([sys.executable, "-c", SPAWNS_TWO, str(pidfile), "stay"], cwd=tmp_path)
    pids = _pids(pidfile)
    try:
        got = tree.finish(timeout=0)
        alive = [pid for pid in pids if _alive(pid)]
        assert got.returncode is None
        assert alive == [] and got.survivors == [], (alive, got.survivors)
    finally:
        _kill(pids)


def test_fl3_b_a_finished_tree_sweeps_what_its_leader_left_in_its_group(tmp_path):
    """FL3 — 자식이 정상으로 끝나도 그룹에 남긴 자손(부모 1 에 붙은 것)은 `finish` 가 거둔다.
    새 세션으로 나간 것은 자식이 끝난 뒤에는 찾을 길이 없으니 여기서는 보지 않는다."""
    pidfile = tmp_path / "pids"
    tree = rust_tool.Tree([sys.executable, "-c", SPAWNS_TWO, str(pidfile), "go"], cwd=tmp_path)
    got = tree.finish(timeout=120)
    pids = _pids(pidfile)
    try:
        assert got.returncode == 0, got.stderr
        assert not _alive(pids[0]), "the leader's group member outlived the run"
        assert got.survivors == []
    finally:
        _kill(pids)
