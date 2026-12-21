"""GAP-ROLLBACK-TASK — DB 를 되돌리려고 끈 서버 작업은 옛 판을 띄우기 전에 다시 켠다."""

from __future__ import annotations

from remote_ci_monitor.core import install as ci
from test_m17_pr9_round5_upgrade import rolling_back
from test_m17_pr9_upgrade import HEADER, NEW, OLD, Fake, go


def test_gap_rollback_task_released_after_restore_before_old_version_starts():
    world = Fake()
    rolling_back(world)
    res = go(world)
    assert res.code == 1 and world.version == OLD
    order = [world.index(e) for e in ("hold", "restore-db", "release", "switch:", "start:")]
    assert order == sorted(order)


def test_gap_rollback_task_release_failure_names_the_enable_command_and_starts_nothing():
    world = Fake()
    rolling_back(world)
    world.release_refused = True
    res = go(world)
    assert res.code == 1 and world.count("start:") == 0
    assert any("/Change /TN com.remote-ci-monitor.server /ENABLE" in line for line in res.lines)


def test_gap_rollback_task_not_held_by_us_is_not_released():
    world = Fake()
    world.journal = ci.Journal(
        OLD, NEW, "rolling-back", [], HEADER, restore=ci.Restore("rcm.sqlite3.failed-x", "restored")
    )
    world.up = False
    res = go(world)
    assert res.code == 1 and world.count("hold") == 0 and world.count("release") == 0
