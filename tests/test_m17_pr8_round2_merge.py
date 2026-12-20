# ruff: noqa: F811  # 픽스처(`srv` · `iso` …)를 가져와 인자로 받는다
"""M17 PR8 2라운드 — 합치기(`/api/merge`)로 서브가 되는 Windows 메인도 승인을 받지 않는다(R2 · R3).

교체의 은퇴와 같은 준비된 워커 작업 활성화를 쓴다: 지우기 · 등록 · 승인은 기록한 뒤 깨지고,
가짜 작업 스케줄러가 부른 `schtasks` 를 모두 적는다. 합치기 자신의 트랜잭션 · 취소는 그대로다.
모든 자리는 임시 폴더고 시간은 손으로 민다.
"""

from __future__ import annotations

import sys
import tomllib
from types import SimpleNamespace

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import coordinators, handover, install, winapi, worker_keeper
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import setup as core
from remote_ci_monitor.handover import read_marker, worker_config_path
from test_coordinators_merge import merge, srv  # noqa: F401
from test_m17_pr7_setup import PYTHONW, SID
from test_m17_pr8_become import fake_private, iso  # noqa: F401
from test_m17_pr8_round1_prepare import FakeTasks, prepared_xml

WORKER = core.default_label("worker")


@pytest.fixture
def win_world(request, monkeypatch, iso, fake_services, srv) -> SimpleNamespace:
    """합치는 쪽이 Windows. 지우기 · 등록 · 승인은 기록한 뒤 깨진다."""
    if sys.platform != "win32":
        request.getfixturevalue("fake_private")
    seen = SimpleNamespace(removed=[], registered=[], elevated=[], sched=FakeTasks(), marks=[])
    sched = seen.sched

    def register(service_file, *, label, manager):
        seen.registered.append((label, manager))
        raise AssertionError("a merge registered a service")

    def remove(label, *, manager, from_inside=False):
        seen.removed.append((label, manager))
        raise AssertionError("a merge removed a service")

    def forbidden(*a, **k):
        seen.elevated.append(a)
        raise AssertionError("a merge asked for the administrator step")

    for name, value in (
        ("run", sched.run),
        ("task_xml", sched.xml),
        (
            "task_state",
            lambda label: sched.state.get(label, "Ready" if label in sched.tasks else None),
        ),
        ("sid", lambda: SID),
        ("account_sid", lambda name: SID),
        ("rcm_python", lambda command: True),
        ("pythonw", lambda: PYTHONW),
        ("system_folder", lambda: r"C:\Windows\System32"),
        ("sleep", lambda seconds: None),
        ("elevate", forbidden),
        ("run_elevated", forbidden),
    ):
        monkeypatch.setattr(install.SYSTEM, name, value)
    monkeypatch.setattr(install, "register_service", register)
    monkeypatch.setattr(install, "remove_service", remove)
    monkeypatch.setattr(handover, "_manager", lambda: core.TASK)
    monkeypatch.setattr(coordinators, "_manager", lambda: core.TASK)
    monkeypatch.setattr(rcm_setup, "mark_revert", lambda: seen.marks.append("marked"))
    config = worker_config_path(srv.cfg)
    seen.config = config
    seen.log = []
    srv.app.log = seen.log.append
    srv.app.handover_windows_problem = lambda: install.prepared_task_problem(
        WORKER, role="worker", config=config
    )
    return seen


def prepare_worker_task(win_world, *, standby=True) -> None:
    win_world.sched.tasks[WORKER] = prepared_xml(
        win_world.config, role="worker", standby=standby, label=WORKER, user=SID
    )
    win_world.sched.state[WORKER] = "Ready"


def forbidden_calls(win_world) -> list:
    deleted = [a for a in win_world.sched.argv if a[1] == "/Delete"]
    return [*win_world.removed, *win_world.registered, *win_world.elevated, *deleted]


# ── R2: 합치기로 서브가 되는 길도 준비된 작업을 켜고 띄우기만 한다 ───────────────────────────


def test_r2_a_windows_merge_activates_and_starts_the_prepared_worker_task(win_world, srv):
    prepare_worker_task(win_world)
    status, body = merge(srv)
    assert status == 200, body
    srv.app.tick_merge()
    assert forbidden_calls(win_world) == []
    assert win_world.sched.state[WORKER] == "Running"
    assert worker_keeper.is_active("worker", win_world.config)  # 켜 두고 띄웠다(R4)
    marker = read_marker(srv.cfg.data_dir)
    assert marker is not None and marker["kind"] == "merge" and marker["became_sub_at"]
    assert srv.retired_calls == [("retired", None)]


def test_r2_the_merge_worker_gets_at_least_one_lane_even_if_the_coordinator_ran_none(
    win_world, srv
):
    srv.cfg.server.lanes = 0  # 서버만 돌던 컴퓨터
    prepare_worker_task(win_world)
    merge(srv)
    srv.app.tick_merge()
    assert tomllib.loads(win_world.config.read_text(encoding="utf-8"))["lanes"] >= 1


def test_r2_a_merge_without_the_prepared_task_is_refused_before_a_row_is_made(win_world, srv):
    status, body = merge(srv)  # 작업이 등록돼 있지 않다
    assert status == 409 and body["code"] == "handover_not_prepared"
    assert core.PREPARE_WORKER_COMMAND in body["error"]
    assert srv.row() is None and not win_world.config.exists()
    prepare_worker_task(win_world)
    status, _ = merge(srv)
    assert status == 200  # 준비한 뒤에는 시작한다


def test_r2_a_task_that_will_not_start_leaves_the_coordinator_working_and_deletes_nothing(
    win_world, srv
):
    prepare_worker_task(win_world)
    merge(srv)
    win_world.sched.run_code = 1  # `/Run` 이 거절된다
    srv.app.tick_merge()
    assert forbidden_calls(win_world) == []
    assert read_marker(srv.cfg.data_dir) is None and srv.retired_calls == []
    assert not win_world.config.exists()  # 쓴 설정은 되돌렸다
    assert not worker_keeper.is_active("worker", win_world.config)
    assert WORKER in win_world.sched.tasks  # 있던 작업은 그대로다
    status, _ = srv.submit()
    assert status == 201


def test_r2_a_finished_merge_writes_the_revert_mark_and_says_the_network_is_unchanged(
    win_world, srv
):
    prepare_worker_task(win_world)
    merge(srv)
    srv.app.tick_merge()
    text = "\n".join(win_world.log)
    assert win_world.marks == ["marked"]
    assert "unchanged" in text and core.REVERT_NETWORK_COMMAND in text
    assert "reverted" not in text.lower()


def test_r2_a_posix_merge_is_not_asked_about_a_prepared_task(srv, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(install, "prepared_task_problem", lambda *a, **k: pytest.fail("asked"))
    srv.app.handover_windows_problem = lambda: handover.retirement_unprepared(srv.cfg)
    status, _ = merge(srv)
    assert status == 200
