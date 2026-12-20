# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 2라운드 — 대상 쪽(러너)의 실패 안전: 준비는 지금 읽고(R6), 실패하면 되돌린다.

옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient` 다(`test_m17_pr8_become` 와
같은 뼈대). 시간은 손으로 밀고 진짜 기다림이 없다. 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import threading

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, install, worker_keeper
from remote_ci_monitor.core import setup as core
from test_e2e_handover import Bed, Console, FakeAdmin, install_retired_main, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401
from test_m17_pr8_round1_prepare import prepared_xml
from test_m17_pr8_round3_confirm import pair_the_client

# ── R6: 준비된 포트는 실행 직전에 다시 읽는다 ──────────────────────────────────────────


def test_r6_a_port_whose_rule_vanishes_after_the_check_is_not_started(win_target, srv, tmp_path):
    bed = windows_bed(tmp_path, srv, win_target)
    full = list(win_target.ports)
    answers = iter([full])
    bed.deps.prepared_ports = lambda: next(answers, [])  # 점검 때는 있었고 그 뒤에는 없다
    assert bed.run() == "rolled_back"
    assert win_target.started == []  # 규칙이 없는 포트로 서버를 띄우지 않는다
    assert bed.last()["code"] == become.CODE_NOT_PENDING
    assert srv.marker() is None  # 옛 메인이 그대로 메인이다


def test_r6_the_default_dependency_reads_the_live_rules(iso, monkeypatch):
    monkeypatch.setattr(install, "prepared_ports_live", lambda *a, **k: [9100])
    assert become.RunnerDeps().prepared_ports() == [9100]


# ── R8: 은퇴 때의 준비 거절은 확정 전의 확실한 거절이다 ─────────────────────────────────────


def test_r8_a_refusal_at_retirement_time_rolls_the_target_back_and_cancels_the_handover(
    srv, tmp_path
):
    from test_e2e_handover import Bed

    bed = Bed(tmp_path, srv)
    pair_the_client(bed, srv)  # 확정 전의 거절은 짝지은 인증이 있을 때만 믿는다(C2)
    srv.app.handover_windows_problem = lambda: None  # 제안 때는 준비돼 있었다

    def removed_meanwhile() -> None:  # DB 를 내준 뒤 · 확인을 보내기 전에 준비된 작업이 사라졌다
        srv.app.handover_windows_problem = lambda: "no task com.remote-ci-monitor.worker"

    bed.hooks["confirm_marked"] = removed_meanwhile
    assert bed.run() == "rolled_back"  # 「확정됐다」고 하지 않는다
    assert srv.marker() is None and srv.row() is None  # 옛 메인이 그대로 메인이고 행도 치웠다
    assert bed.last()["code"] == "handover_not_prepared"
    assert not (bed.server_data / "rcm.sqlite3").exists()  # B 는 가져온 것을 치웠다
    assert bed.run_file() is None
    status, _ = srv.submit()
    assert status == 201  # 옛 메인이 다시 잡을 받는다


def test_r8_the_old_coordinator_cancels_by_itself_when_the_targets_abort_never_arrives(
    srv, tmp_path
):
    from remote_ci_monitor.client import ClientError
    from test_e2e_handover import Bed

    bed = Bed(tmp_path, srv)
    pair_the_client(bed, srv)  # 확정 전의 거절은 짝지은 인증이 있을 때만 믿는다(C2)
    srv.app.handover_windows_problem = lambda: None

    def lost(*args, **kwargs):
        raise ClientError(0, "the abort is lost")

    bed.client.inner.handover_abort = lost  # 대상의 취소 알림이 닿지 않는다

    def removed_meanwhile() -> None:
        srv.app.handover_windows_problem = lambda: "no task com.remote-ci-monitor.worker"

    bed.hooks["confirm_marked"] = removed_meanwhile
    assert bed.run() == "rolled_back"
    # 봉인된 채 남지 않는다 — 대상이 알리지 못해도 옛 메인이 스스로 접었다
    assert srv.marker() is None and srv.row() is None
    assert bed.last()["code"] == "handover_not_prepared"
    assert srv.submit()[0] == 201


def test_r8_the_runner_log_says_the_reason_and_the_command_not_only_the_code(srv, tmp_path):
    from remote_ci_monitor.core import setup as core
    from test_e2e_handover import Bed

    bed = Bed(tmp_path, srv)
    pair_the_client(bed, srv)  # 확정 전의 거절은 짝지은 인증이 있을 때만 믿는다(C2)
    srv.app.handover_windows_problem = lambda: None
    bed.hooks["confirm_marked"] = lambda: setattr(
        srv.app, "handover_windows_problem", lambda: "no task com.remote-ci-monitor.worker"
    )
    assert bed.run() == "rolled_back"
    text = "\n".join(bed.logs)
    assert "no task com.remote-ci-monitor.worker" in text
    assert core.PREPARE_WORKER_COMMAND in text


def test_r8_a_genuinely_ambiguous_refusal_still_leaves_the_run_file_for_the_server_to_decide(
    srv, tmp_path
):
    from test_e2e_handover import Bed

    bed = Bed(tmp_path, srv)
    real = srv.app.handover_confirm

    def odd(token, body):
        from remote_ci_monitor.handover import _api_error

        raise _api_error(409, "something else", code="handover_something_else")

    srv.app.handover_confirm = odd
    try:
        assert bed.run() == "committed"  # 확인을 보낸 뒤라 되돌리지 않는다 — 지금까지의 길
    finally:
        srv.app.handover_confirm = real


# ── R9: 확인에 답을 받은 뒤의 지역 I/O 오류는 확정됐을 수 있는 교체를 되돌리지 않는다 ───────────


def failing_proof_writes(monkeypatch, times: int | None):
    """증명을 쓰는 `update_in_file` 호출(`retired_proof` 가 든 것)을 `times` 번 실패시킨다.

    None 이면 계속 실패시킨다."""
    real = become.update_in_file
    calls = {"failed": 0}

    def flaky(data, **changes):
        if "retired_proof" in changes and (times is None or calls["failed"] < times):
            calls["failed"] += 1
            raise PermissionError("sharing violation")
        return real(data, **changes)

    monkeypatch.setattr(become, "update_in_file", flaky)
    return calls


def test_r9_a_transient_failure_writing_the_proof_is_retried_and_the_handover_still_commits(
    srv, tmp_path, monkeypatch
):
    from test_e2e_handover import Bed

    calls = failing_proof_writes(monkeypatch, 2)
    bed = Bed(tmp_path, srv)
    assert bed.run() == "committed"
    assert calls["failed"] == 2
    assert (bed.infile() or {}).get("retired_proof")  # 증명이 결국 놓였다


def test_r9_a_failure_that_does_not_clear_does_not_roll_back_a_committed_handover(
    srv, tmp_path, monkeypatch
):
    from test_e2e_handover import Bed

    failing_proof_writes(monkeypatch, None)
    bed = Bed(tmp_path, srv)
    assert bed.run() == "stopped"  # 되돌리지 않는다
    assert srv.marker() is not None  # 옛 메인은 이미 은퇴했다
    assert (bed.server_data / "rcm.sqlite3").exists()  # 대기 DB 가 그대로다
    assert not bed.failed_dir(bed.hid_after or srv.marker()["id"]).exists()  # 옮겨 두지 않았다
    assert bed.run_file() is not None  # 실행 파일도 남았다
    assert (bed.infile() or {}).get("confirm_sent") is True
    # 오류가 풀리면 같은 확인 길로 증명을 받는다
    monkeypatch.undo()
    assert bed.resume() == "committed"
    assert (bed.infile() or {}).get("retired_proof")


def test_r9_an_oserror_right_after_the_confirm_answer_is_never_a_place_failure(srv, tmp_path):
    from test_e2e_handover import Bed

    bed = Bed(tmp_path, srv)

    def boom() -> None:
        raise OSError("disk went away")

    bed.hooks["confirm_answered"] = boom
    assert bed.run() != "rolled_back"
    assert srv.marker() is not None and (bed.server_data / "rcm.sqlite3").exists()


def test_r9_an_oserror_before_the_confirm_is_sent_still_rolls_back(srv, tmp_path):
    from test_e2e_handover import Bed

    bed = Bed(tmp_path, srv)

    def boom() -> None:
        raise OSError("disk went away")

    bed.hooks["place:5"] = boom  # 확인을 보내기 한참 전이다
    assert bed.run() == "rolled_back"
    assert srv.marker() is None


# ── R10: 시간이 끊은 서비스 호출은 되돌림 뒤에 몰래 작업을 띄우지 못한다 ────────────────────


class Gate:
    """`start_task` 를 문이 열릴 때까지 세운다. 일이 끝난 순서를 `events` 에 적는다."""

    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.gate = threading.Event()
        self.entered = threading.Event()

    def __call__(self, label, role, config) -> None:
        self.entered.set()
        self.gate.wait(30)
        self.events.append("start-done")


@pytest.fixture
def gate():
    box = Gate([])
    yield box
    box.gate.set()


def services_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == "rcm-handover-services"]


def settle_services(timeout: float = 5.0) -> None:
    for t in services_threads():
        t.join(timeout)
        assert not t.is_alive()


def test_r10_a_rollback_waits_for_the_stuck_call_before_it_stops_the_task(
    win_target, srv, tmp_path, gate, monkeypatch
):
    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    bed = windows_bed(tmp_path, srv, win_target)
    bed.deps.start_task = gate
    bed.deps.end_task = lambda label, config: gate.events.append("end")
    # 되돌림이 시작되면 그 사이에 막힌 호출이 끝난다
    bed.on_wait = lambda b: gate.gate.set() if any("rolling back" in m for m in b.logs) else None
    assert bed.run() == "rolled_back"
    gate.gate.set()  # 되돌림이 기다리지 않았다면 이제야 끝난다
    settle_services()
    assert gate.events == ["start-done", "end"]  # 멈추는 것이 띄우는 것보다 뒤다


def test_r10_a_call_that_takes_very_long_is_waited_for_never_abandoned(
    win_target, srv, tmp_path, gate, monkeypatch
):
    """3라운드 X1: 되돌림은 막힌 호출을 포기하지 않는다 — 옛 한도(30초)가 지나도 끝날 때까지
    기다리고, 그동안 기록도 잠금도 놓지 않는다. 호출이 끝난 **뒤에** 멈추고 복원한다."""
    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    bed = windows_bed(tmp_path, srv, win_target)
    bed.deps.start_task = gate
    bed.deps.end_task = lambda label, config: gate.events.append("end")
    seen: list[tuple[bool, bool]] = []

    def release_late(b) -> None:
        if not any("rolling back" in m for m in b.logs):
            return
        b.rb_waits = getattr(b, "rb_waits", 0) + 1
        if b.rb_waits == 40:  # 옛 한도(30초)보다 오래 기다린 뒤에야 풀린다
            seen.append((b.run_file() is not None, b.runner._lock_fd is not None))
            gate.gate.set()

    bed.on_wait = release_late
    assert bed.run() == "rolled_back"
    settle_services()
    assert seen == [(True, True)]  # 호출이 도는 동안 기록도 잠금도 그대로였다
    assert gate.events == ["start-done", "end"]  # 몰래 뜬 것을 늦게 멈추는 일이 없다
    assert bed.run_file() is None


# ── R11: 되돌림은 표시를 먼저 끄고 우리 작업만 멈추며 복원 전에 기록을 지우지 않는다 ────────────

SERVER_LABEL = core.default_label("coordinator")


def real_task_bed(tmp_path, srv, win_target):
    """진짜 `_start_task` · `_end_task` 를 가짜 작업 스케줄러 위에서 돌린다(대기 작업이 있다)."""
    bed = windows_bed(tmp_path, srv, win_target)
    config = bed.config_dir / "server.toml"
    win_target.sched.tasks[SERVER_LABEL] = prepared_xml(
        config, role="serve", standby=True, label=SERVER_LABEL, user=win_target.sid
    )
    bed.deps.start_task = become._start_task
    bed.deps.end_task = become._end_task
    return bed, config


def test_r11_the_services_step_activates_the_standby_server_task_before_it_runs_it(
    win_target, srv, tmp_path
):
    bed, config = real_task_bed(tmp_path, srv, win_target)
    assert bed.run() == "committed"
    assert win_target.sched.state[SERVER_LABEL] == "Running"
    assert worker_keeper.is_active("serve", config)  # 켜지 않으면 대기 지킴이는 곧 0 으로 끝난다


def test_r11_the_rollback_turns_the_activation_off_before_it_stops_the_task(
    win_target, srv, tmp_path, monkeypatch
):
    bed, config = real_task_bed(tmp_path, srv, win_target)
    seen: list[bool] = []
    real_run = win_target.sched.run

    def spy(argv):
        if argv[1] == "/End":
            seen.append(worker_keeper.is_active("serve", config))
        return real_run(argv)

    monkeypatch.setattr(install.SYSTEM, "run", spy)
    win_target.sched.run_code = 1  # `/Run` 이 거절돼 되돌린다
    assert bed.run() == "rolled_back"
    assert seen and seen == [False] * len(seen)  # 멈추기 전에 이미 꺼져 있다
    assert not worker_keeper.is_active("serve", config)


def test_r11_a_task_that_is_not_ours_is_not_stopped_by_the_rollback(win_target, srv, tmp_path):
    bed, config = real_task_bed(tmp_path, srv, win_target)
    win_target.sched.run_code = 1
    real_start = become._start_task

    def swap_then_fail(label, role, cfg):
        # 교체 중에 같은 이름의 다른 계정 작업이 놓였다
        win_target.sched.tasks[SERVER_LABEL] = prepared_xml(
            config, role="serve", standby=True, label=SERVER_LABEL, user="S-1-5-21-9-9-9-9"
        )
        raise install.ServiceError("the task was not started")

    bed.deps.start_task = swap_then_fail
    assert real_start is become._start_task
    assert bed.run() == "rolled_back"
    assert "/End" not in win_target.sched.words()  # 남의 작업은 멈추지 않는다


def test_r11_a_restore_that_fails_keeps_the_run_file_and_the_next_runner_finishes_it(
    win_target, srv, tmp_path, fake_services, monkeypatch
):
    bed, config = real_task_bed(tmp_path, srv, win_target)
    install_retired_main(bed, fake_services, 9411)
    win_target.ports.append(9411)
    bed.deps.port_free = lambda port: port != 9411
    win_target.sched.run_code = 1
    real_move = become._move

    def broken(src, dst):
        if "handover-replaced" not in str(src):
            return real_move(src, dst)
        raise OSError("the folder is in use")  # 되돌림이 옛 설정을 돌려놓는 순간만 깨진다

    monkeypatch.setattr(become, "_move", broken)
    assert bed.run() == "rolled_back"
    run = bed.run_file()
    assert run is not None and run.get("rolling_back")  # 복원이 끝나지 않았다 — 기록을 남긴다
    assert not worker_keeper.is_active("serve", config)  # 새 서버는 되살아나지 않는다
    monkeypatch.setattr(become, "_move", real_move)
    win_target.sched.run_code = 0  # 이제 `/Run` 이 받아진다 — 옛 서버도 다시 올라온다
    assert bed.resume() == "rolled_back"  # 다음 러너가 되돌림을 이어서 끝낸다
    assert bed.run_file() is None


# ── R13: 준비를 안 한 대상의 거절은 CLI 에 까닭과 명령이 함께 보인다 ──────────────────────────

REFUSED_LAST = {
    "id": "h1",
    "outcome": "refused",
    "code": "target_windows_not_prepared",
    "missing": [
        {
            "kind": "preparation",
            "name": "no task com.remote-ci-monitor.server is registered",
            "path": "rcm setup --prepare main  (asks once for admin)",
        }
    ],
}


def test_r13_a_refusal_that_moved_to_last_is_shown_with_its_reason_and_command():
    admin = FakeAdmin(states=[None])  # 서버가 거절을 `last` 로 옮겼다 — 진행 중인 교체는 없다
    admin.last = REFUSED_LAST
    con = Console(answers=["y"])
    assert con.run(admin) == 1
    text = "\n".join([*con.out, *con.err])
    assert "no task com.remote-ci-monitor.server is registered" in text
    assert "rcm setup --prepare main" in text
    assert "not running" not in text  # 워커가 안 돈다고 말하지 않는다
    assert sum(con.sleeps) < 60  # 60초를 다 기다리지 않는다


def test_r13_a_preflight_that_names_both_the_reason_and_the_command_prints_both():
    pre = {
        "ready": False,
        "code": "target_windows_not_prepared",
        "missing": REFUSED_LAST["missing"],
    }
    admin = FakeAdmin(preflight=pre)
    con = Console(answers=["y"])
    assert con.run(admin) == 1
    text = "\n".join(con.out)
    assert "no task com.remote-ci-monitor.server is registered" in text
    assert "rcm setup --prepare main" in text


def test_r13_the_recovery_command_carries_the_retired_port_and_a_custom_config(
    win_target, srv, tmp_path, fake_services
):
    bed = windows_bed(tmp_path, srv, win_target)
    install_retired_main(bed, fake_services, 9411)
    win_target.ports = [8787]  # 9411 의 규칙이 없다
    assert bed.run() == "refused"
    missing = bed.last().get("missing") or []
    command = " ".join(str(m.get("path")) for m in missing)
    assert "--port 9411" in command  # 옛 포트로만 다시 뜰 수 있다
    assert f'--config "{bed.config_dir / "server.toml"}"' in command  # 기본이 아닌 자리다


def test_r14_a_retired_main_that_becomes_main_again_drops_the_stale_revert_reminder(
    win_target, srv, tmp_path, fake_services
):
    from remote_ci_monitor import setup as rcm_setup

    bed = windows_bed(tmp_path, srv, win_target)
    install_retired_main(bed, fake_services, 9411)
    win_target.ports.append(9411)
    bed.deps.port_free = lambda port: port != 9411
    rcm_setup.mark_revert()  # 옛 은퇴가 남긴 「규칙을 걷어라」 표시
    assert bed.run() == "committed"
    # 이 컴퓨터는 다시 메인이다 — 지금 쓰는 규칙을 걷으라고 하지 않는다
    assert not rcm_setup.revert_wanted()
