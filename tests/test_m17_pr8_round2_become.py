# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 2라운드 — 대상 쪽(러너)의 실패 안전: 준비는 지금 읽고(R6), 실패하면 되돌린다.

옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient` 다(`test_m17_pr8_become` 와
같은 뼈대). 시간은 손으로 밀고 진짜 기다림이 없다. 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import threading

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, install
from test_e2e_handover import srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401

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


def test_r8_the_runner_log_says_the_reason_and_the_command_not_only_the_code(srv, tmp_path):
    from remote_ci_monitor.core import setup as core
    from test_e2e_handover import Bed

    bed = Bed(tmp_path, srv)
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
    bed.deps.end_task = lambda label: gate.events.append("end")
    # 되돌림이 시작되면 그 사이에 막힌 호출이 끝난다
    bed.on_wait = lambda b: gate.gate.set() if any("rolling back" in m for m in b.logs) else None
    assert bed.run() == "rolled_back"
    gate.gate.set()  # 되돌림이 기다리지 않았다면 이제야 끝난다
    settle_services()
    assert gate.events == ["start-done", "end"]  # 멈추는 것이 띄우는 것보다 뒤다


def test_r10_a_call_that_never_returns_is_undone_when_it_finally_finishes(
    win_target, srv, tmp_path, gate, monkeypatch
):
    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    monkeypatch.setattr(become, "SERVICES_JOIN_SECONDS", 3.0)
    bed = windows_bed(tmp_path, srv, win_target)
    bed.deps.start_task = gate
    bed.deps.end_task = lambda label: gate.events.append("end")
    assert bed.run() == "rolled_back"  # 기다리다 포기하고 되돌렸다
    assert gate.events == ["end"]
    gate.gate.set()  # 막혔던 호출이 뒤늦게 끝난다
    settle_services()
    assert gate.events == ["end", "start-done", "end"]  # 뒤늦은 시작을 곧 다시 멈췄다
