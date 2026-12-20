# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 2라운드 — D1: 메인 교체는 어느 길로도 작업을 지우거나 승인을 받지 않는다(R1 · R2 · R3).

가짜 작업 스케줄러(`win_target.sched`)가 부른 `schtasks` 를 모두 적고, 지우기 · 등록 · 승인은
기록한 뒤 깨진다. 진짜 작업 스케줄러 · 승인 · 방화벽에는 닿지 않는다. 시간은 손으로 민다.
"""

from __future__ import annotations

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import handover, worker_keeper
from remote_ci_monitor.core import setup as core
from test_e2e_handover import StartedB, srv  # noqa: F401
from test_handover_retire import retire
from test_handover_retire import srv as retired_srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401
from test_m17_pr8_round1_prepare import prepared_xml

WORKER_LABEL = core.default_label("worker")


def worker_task(win_target, bed, *, standby=False, running=True) -> None:
    """B 의 옛 워커 작업 — 설치가 등록해 둔 것. 돌고 있다."""
    cfg = bed.config_dir / "worker.toml"
    win_target.sched.tasks[WORKER_LABEL] = prepared_xml(
        cfg, role="worker", standby=standby, label=WORKER_LABEL, user=win_target.sid
    )
    if running:
        win_target.sched.state[WORKER_LABEL] = "Running"


def forbidden_calls(win_target) -> list:
    """부르면 안 되는 길을 탄 흔적 — 지움 · 등록 · 승인 · `schtasks /Delete`."""
    deleted = [a for a in win_target.sched.argv if a[1] == "/Delete"]
    return [*win_target.removed, *win_target.registered, *win_target.elevated, *deleted]


# ── R1: 새 메인이 살아날 때 옛 워커 작업은 멈추기만 한다 ──────────────────────────────────


def test_r1_going_live_stops_the_old_worker_task_and_never_deletes_or_elevates_it(
    win_target, srv, tmp_path, monkeypatch
):
    monkeypatch.setattr(handover, "_manager", lambda: core.TASK)  # 진짜 Windows 갈래를 탄다
    bed = windows_bed(tmp_path, srv, win_target)
    worker_task(win_target, bed)
    assert bed.run() == "committed"
    b = StartedB(bed, srv, monkeypatch)
    try:
        b.go_live()
    finally:
        b.close()
    assert forbidden_calls(win_target) == []  # 지우거나 승인을 부르지 않았다
    assert WORKER_LABEL in win_target.sched.tasks  # 다음 은퇴의 대기 작업으로 남는다
    assert win_target.sched.state[WORKER_LABEL] == "Ready"  # 멈췄다고 읽었다
    config = bed.config_dir / "worker.toml"
    assert worker_keeper.is_left("worker", config)  # 다음 부팅에 다시 워커가 되지 않는다
    assert not worker_keeper.is_active("worker", config)


def test_r1_a_worker_task_that_is_not_rcms_is_left_running_and_untouched(
    win_target, srv, tmp_path, monkeypatch
):
    monkeypatch.setattr(handover, "_manager", lambda: core.TASK)
    bed = windows_bed(tmp_path, srv, win_target)
    win_target.sched.tasks[WORKER_LABEL] = b"<Task/>"  # rcm 의 작업이 아니다
    win_target.sched.state[WORKER_LABEL] = "Running"
    assert bed.run() == "committed"
    b = StartedB(bed, srv, monkeypatch)
    try:
        b.go_live()
    finally:
        b.close()
    assert forbidden_calls(win_target) == []
    assert win_target.sched.words() == []  # 남의 작업에는 /End 도 하지 않는다
    assert win_target.sched.state[WORKER_LABEL] == "Running"


def test_r1_a_worker_task_that_will_not_stop_is_said_in_the_log_and_never_elevated(
    win_target, srv, tmp_path, monkeypatch
):
    monkeypatch.setattr(handover, "_manager", lambda: core.TASK)
    bed = windows_bed(tmp_path, srv, win_target)
    worker_task(win_target, bed)
    win_target.sched.end_stops = False
    assert bed.run() == "committed"
    b = StartedB(bed, srv, monkeypatch)
    said: list[str] = []
    b.app.log = said.append
    try:
        b.go_live()
    finally:
        b.close()
    assert forbidden_calls(win_target) == []
    assert any("schtasks /End" in line for line in said), said  # 손으로 멈추는 법을 말한다


def test_r1_a_posix_main_still_removes_the_old_worker_service(
    srv, tmp_path, monkeypatch, fake_services
):
    from test_e2e_handover import Bed

    removed: list[str] = []
    from remote_ci_monitor import install

    monkeypatch.setattr(
        install,
        "remove_service",
        lambda label, *, manager, from_inside=False: removed.append(label),
    )
    bed = Bed(tmp_path, srv)
    assert bed.run() == "committed"
    b = StartedB(bed, srv, monkeypatch)
    try:
        b.go_live()
    finally:
        b.close()
    assert removed == [core.default_label("worker")]


# ── R1: 은퇴한 옛 메인을 사람이 되돌릴 때(수동 되돌리기)도 같다 ───────────────────────────


def test_r1_the_manual_undo_on_windows_stops_the_worker_task_without_removing_it(
    win_target, tmp_path, monkeypatch
):
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    worker_config = config_dir / "worker.toml"
    win_target.sched.tasks[WORKER_LABEL] = prepared_xml(
        worker_config, role="worker", standby=True, label=WORKER_LABEL, user=win_target.sid
    )
    win_target.sched.state[WORKER_LABEL] = "Running"
    worker_keeper.activate("worker", worker_config)
    handover.leave_worker_role(WORKER_LABEL, worker_config, lambda text: None)
    assert win_target.sched.state[WORKER_LABEL] == "Ready"
    assert win_target.sched.words() == ["/End"]
    assert WORKER_LABEL in win_target.sched.tasks and forbidden_calls(win_target) == []
    assert not worker_keeper.is_active("worker", worker_config)


def test_r1_removing_the_marker_of_a_retired_windows_main_stops_its_worker_task_only(
    retired_srv, win_target, tmp_path, monkeypatch
):  # 은퇴한 서버가 먼저 선다 — 뒤에 Windows 인 척한다
    monkeypatch.setattr(handover, "_manager", lambda: core.TASK)
    hid, _ = retire(retired_srv)
    config = retired_srv.cfg
    worker_config = handover.worker_config_path(config)
    win_target.sched.tasks[WORKER_LABEL] = prepared_xml(
        worker_config, role="worker", standby=True, label=WORKER_LABEL, user=win_target.sid
    )
    win_target.sched.state[WORKER_LABEL] = "Running"
    (config.data_dir / "handed-over.json").unlink()
    handover.startup_check(retired_srv.store, config, lambda text: None)
    assert retired_srv.store.handover_last()["outcome"] == "undone"
    assert forbidden_calls(win_target) == []
    assert win_target.sched.state[WORKER_LABEL] == "Ready"
    assert WORKER_LABEL in win_target.sched.tasks
    assert hid
