"""M17 PR9b — 검증 3라운드 고침(P2-6): 올리기의 `stopping` 다시 실행."""

# ruff: noqa: F811, F401

from __future__ import annotations

from remote_ci_monitor.core import install as ci
from test_m17_pr9_upgrade import HEADER, NEW, OLD, Fake, go


def test_r4_high_r3_2_a_stopping_retry_whose_new_version_runs_does_not_end_it():
    world = Fake()
    world.version = NEW  # 새 판이 등록돼 도는 중이다
    world.journal = ci.Journal(OLD, NEW, "stopping", [], HEADER)
    world.busy = [1, 0]  # 새 코디네이터에 일이 들어왔다
    res = go(world)
    assert res.code == 0, res.lines
    assert world.count("end") == 0, world.events  # 일하는 새 판을 끝내지 않는다


def test_r4_s_med_5_a_failed_restore_says_the_server_task_stays_off():
    world = Fake()
    world.journal = ci.Journal(
        OLD, NEW, "rolling-back", [], HEADER, restore=ci.Restore("rcm.sqlite3.failed-x", "begin")
    )
    world.up = False
    world.header = HEADER
    world.restore_db = lambda restore, mark: False
    res = go(world)
    assert res.code == 1
    assert any("stays turned off" in line for line in res.lines), res.lines
