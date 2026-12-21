"""M17 PR9b — 검증 2라운드 고침(P2-5): 올리기의 일지와 멈춤(R2 · R3 · R7 · MED-R2-4). 진짜
`win_upgrade.run` 위에서 도는 PR9 의 가짜 세계다."""

# ruff: noqa: F811, F401

from __future__ import annotations

import pytest

from m17_pr9_support import Crash
from remote_ci_monitor import win_upgrade
from remote_ci_monitor.core import install as ci
from test_m17_pr9_upgrade import HEADER, NEW, OLD, Fake, go

# ── R2 · HIGH-R2-2: 멈춘 것을 보기 전에는 「바꿨다」 는 걸음을 적지 않는다 ─────────────


def test_r3_high_r2_2_a_stop_that_was_not_seen_leaves_the_journal_at_stopping_wm132():
    world = Fake()
    world.stop_ok = False
    world.crash_at = "before-start"  # 승격 요청이 가기 전에 죽는다
    with pytest.raises(Crash):
        go(world)
    assert world.journal is not None and world.journal.stage == "stopping"


def test_r3_high_r2_2_a_resume_with_the_old_service_still_running_drains_again_wm132():
    world = Fake()
    world.stop_ok = False
    world.crash_at = "before-start"
    with pytest.raises(Crash):
        go(world)
    world.paused_by = None  # 그 사이 누가 큐를 풀었고
    world.busy = [1, 1, 0]  # 새 잡이 들어왔다
    world.stop_ok = True
    res = go(world)
    assert res.code == 0, res.lines
    waits = [i for i, e in enumerate(world.events) if e == "status:busy=1"]
    assert waits and world.events.index("end") > max(waits)  # 새 잡이 끝난 뒤에야 끝냈다
    assert world.events[world.index("start:1.2.0") :].count("pause") == 0


def test_r3_high_r2_2_a_switched_journal_with_the_old_version_running_drains_again_wm132():
    world = Fake()
    world.journal = ci.Journal(OLD, NEW, "switched", [], HEADER)
    world.busy = [1, 0]
    res = go(world)
    assert res.code == 0, res.lines
    assert world.index("pause") < world.events.index("end") < world.index("start:1.2.0")
    assert world.count("status:busy=1") >= 1


def test_r3_high_r2_2_a_switched_journal_whose_new_version_already_runs_does_not_drain_wm132():
    world = Fake()
    world.version = NEW  # 작업이 새 판을 가리키고 돈다
    world.journal = ci.Journal(OLD, NEW, "switched", [], HEADER)
    res = go(world)
    assert res.code == 0, res.lines
    assert world.count("pause") == 0 and world.count("end") == 0


def test_r3_high_r2_2_an_unreadable_registration_is_treated_as_the_old_version_wm132():
    world = Fake()
    world.registered_unknown = True
    world.journal = ci.Journal(OLD, NEW, "switched", [], HEADER)
    world.busy = [1, 0]
    res = go(world)
    assert res.code == 0, res.lines
    assert world.index("pause") < world.events.index("end")


# ── R3 · HIGH-R2-3: 되돌리는 동안 서버 작업은 꺼져 있다 ──────────────────────────


def rolling_back(world: Fake, stage: str = "begin") -> None:
    world.journal = ci.Journal(
        OLD, NEW, "rolling-back", [], HEADER, restore=ci.Restore("rcm.sqlite3.failed-x", stage)
    )
    world.up = False
    world.header = HEADER


def test_r3_high_r2_3_the_task_is_held_off_before_the_database_is_displaced_wm164():
    world = Fake()
    rolling_back(world)
    res = go(world)
    assert res.code == 1
    assert world.index("hold") < world.index("restore-db")


def test_r3_high_r2_3_a_task_that_cannot_be_held_off_stops_the_restore_wm164():
    world = Fake()
    rolling_back(world)
    world.hold_refused = True
    res = go(world)
    assert res.code == 1 and not world.restored and world.count("start:") == 0


def test_r3_high_r2_3_an_unknown_database_header_never_starts_the_old_build_wm164():
    world = Fake()
    world.journal = ci.Journal(OLD, NEW, "rolling-back", [], None)
    res = go(world)
    assert res.code == 1 and world.count("start:") == 0
    assert any("not started" in line or "old build" in line for line in res.lines)


# ── MED-R2-4: 큐를 멈춘 이름은 토큰을 폐기해도 일지에 남는다 ────────────────────────


def test_r3_med_r2_4_a_failed_resume_keeps_the_pause_owner_for_the_retry_wm187():
    world = Fake()
    world.stuck_pause = True  # 풀었다고 답하고 안 풀린다
    first = go(world)
    assert first.code == 1 and world.paused_by is not None
    assert world.journal is not None and world.journal.upgrade_tokens == []
    assert world.journal.pause_owners  # 토큰은 폐기했어도 누가 멈췄는지는 남았다
    world.stuck_pause = False
    again = go(world)
    assert again.code == 0, again.lines
    assert world.paused_by is None and world.journal is None  # 풀고서야 끝났다


def test_r3_med_r2_4_the_journal_keeps_no_owner_once_the_queue_is_read_resumed_wm187():
    world = Fake()
    res = go(world)
    assert res.code == 0 and world.journal is None
    assert world.paused_by is None


# ── R7 · HIGH-10: 모르는 상태 · 빈 풀 · 풀린 큐 ──────────────────────────────────


def test_r3_r7_a_queue_row_with_a_state_rcm_does_not_know_is_not_idle_wm132():
    status = {"pools": [{"queue": [{"state": "unknown"}]}]}
    assert win_upgrade._busy_and_scheduled(status) is None


def test_r3_r7_an_empty_pool_list_is_not_a_drained_queue_wm132():
    assert win_upgrade._busy_and_scheduled({"pools": []}) is None


def test_r3_r7_known_job_states_still_count_wm132():
    status = {
        "pools": [{"queue": [{"state": "queued"}, {"state": "running"}, {"state": "failed"}]}]
    }
    assert win_upgrade._busy_and_scheduled(status) == (1, 0)


def test_r3_r7_a_queue_that_is_no_longer_paused_is_paused_again_during_the_drain_wm132():
    world = Fake()
    world.busy = [1, 1, 0]
    seen = []
    status = world.status

    def status_then_someone_resumes(secret):
        seen.append(1)
        doc = status(secret)
        if len(seen) == 2:
            world.paused_by = None  # 기다리는 동안 누가 큐를 풀었다
        return doc

    world.status = status_then_someone_resumes
    res = go(world)
    assert res.code == 0, res.lines
    assert world.count("pause") >= 2  # 다시 멈췄다
