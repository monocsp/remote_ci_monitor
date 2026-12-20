# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 3라운드 — 되돌림의 안전: 서비스 스레드를 끝까지 기다리고(X1) 우리 작업만 멈추며(O1) 이어
해도 복원된 것을 다시 치우지 않고(X2) 서버가 멈췄다고 읽기 전에는 데이터를 옮기지 않는다(X3).

옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient`, 작업 스케줄러는 가짜다.
시간은 손으로 밀고 진짜 기다림이 없다. 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, install, worker_keeper
from test_e2e_handover import Bed, install_retired_main, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401
from test_m17_pr8_round1_prepare import prepared_xml
from test_m17_pr8_round2_become import SERVER_LABEL, gate, real_task_bed  # noqa: F401

# ── X1: 서비스 단계의 바깥 호출은 시간 제한이 있고 취소 표시를 보며 되돌림은 끝까지 기다린다 ────


def test_x1_a_cancelled_start_issues_no_further_scheduler_call(win_target, tmp_path):
    cfg = tmp_path / "server.toml"
    win_target.sched.tasks[SERVER_LABEL] = prepared_xml(
        cfg, role="serve", standby=True, label=SERVER_LABEL, user=win_target.sid
    )
    with install.cancellable(lambda: True):
        with pytest.raises(install.ServiceError, match="cancelled"):
            install.start_prepared_task(SERVER_LABEL, role="serve", config=cfg)
    assert win_target.sched.argv == []  # `/End` 도 `/Run` 도 부르지 않았다
    assert not worker_keeper.is_active("serve", cfg)  # 켜지도 않았다


def test_x1_the_cancel_flag_is_checked_between_the_calls_of_one_start(win_target, tmp_path):
    cfg = tmp_path / "server.toml"
    win_target.sched.tasks[SERVER_LABEL] = prepared_xml(
        cfg, role="serve", standby=True, label=SERVER_LABEL, user=win_target.sid
    )
    cancelled = threading.Event()
    real_run = install.SYSTEM.run

    def run_then_cancel(argv):
        out = real_run(argv)
        cancelled.set()  # 첫 `/End` 가 끝난 순간 되돌림이 취소를 걸었다
        return out

    install.SYSTEM.run = run_then_cancel
    try:
        with install.cancellable(cancelled.is_set):
            with pytest.raises(install.ServiceError, match="cancelled"):
                install.start_prepared_task(SERVER_LABEL, role="serve", config=cfg)
    finally:
        install.SYSTEM.run = real_run
    assert "/Run" not in win_target.sched.words()
    assert not worker_keeper.is_active("serve", cfg)  # 켜는 일은 취소 뒤에 하지 않는다


def test_x1_every_outward_call_has_a_hard_timeout(monkeypatch):
    from remote_ci_monitor import winnet

    seen: list[object] = []

    class Done:
        returncode, stdout, stderr = 0, b"", b""

    def fake_run(argv, **kw):
        seen.append(kw.get("timeout"))
        return Done()

    monkeypatch.setattr(install.subprocess, "run", fake_run)
    install._run_real(["schtasks"])
    monkeypatch.setattr(winnet.subprocess, "run", fake_run)
    monkeypatch.setattr(winnet.winapi, "system_folder", lambda: r"C:\Windows\System32")
    monkeypatch.setattr(winnet.winapi, "clean_environment", lambda: {})
    winnet.Real()._ps(winnet.PREAMBLE + "Get-Date\n")
    assert len(seen) == 2 and all(isinstance(t, (int, float)) and 0 < t <= 120 for t in seen)


class Block:
    """한 번만 막히는 대역 — `calls` 번째 호출부터 문이 열릴 때까지 돌아오지 않는다."""

    def __init__(self, first_free: int, result) -> None:
        self.n, self.first_free, self.result = 0, first_free, result
        self.gate = threading.Event()
        self.entered = threading.Event()

    def __call__(self, *args):
        self.n += 1
        if self.n > self.first_free:
            self.entered.set()
            self.gate.wait(5)
        return self.result


def test_x1_the_initial_task_lookup_of_the_services_step_is_bounded_too(
    win_target, srv, tmp_path, monkeypatch
):
    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    bed = windows_bed(tmp_path, srv, win_target)
    block = Block(first_free=1, result=None)  # 점검 때는 답하고 서비스 단계에서 막힌다
    bed.deps.task_problem = block
    bed.on_wait = lambda b: block.gate.set() if any("rolling back" in m for m in b.logs) else None
    assert bed.run() == "rolled_back"
    assert block.entered.is_set()
    assert bed.last()["code"] == become.CODE_NOT_PENDING


def test_x1_the_firewall_recheck_of_the_services_step_is_bounded_too(
    win_target, srv, tmp_path, monkeypatch
):
    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    bed = windows_bed(tmp_path, srv, win_target)
    block = Block(first_free=1, result=list(win_target.ports))
    bed.deps.prepared_ports = block
    bed.on_wait = lambda b: block.gate.set() if any("rolling back" in m for m in b.logs) else None
    assert bed.run() == "rolled_back"
    assert block.entered.is_set()


def test_x1_a_stuck_posix_registration_never_leads_to_a_windows_end_after_the_rollback(
    srv, tmp_path, monkeypatch
):
    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    stuck = Block(first_free=0, result=None)
    monkeypatch.setattr(install, "register_service", lambda staged, *, label, manager: stuck(label))
    ended: list[str] = []
    removed: list[str] = []
    monkeypatch.setattr(
        install,
        "remove_service",
        lambda label, *, manager, from_inside=False: removed.append(label),
    )
    bed = Bed(tmp_path, srv)
    bed.deps.end_task = lambda label, config: ended.append(label)
    bed.on_wait = lambda b: stuck.gate.set() if any("rolling back" in m for m in b.logs) else None
    assert bed.run() == "rolled_back"
    for t in threading.enumerate():
        if t.name == "rcm-handover-services":
            t.join(5)
    assert ended == []  # 시작한 매니저로 정리한다 — POSIX 에 Windows 의 끝이 없다
    assert removed  # POSIX 는 서비스를 지운다


# ── O1: 되돌림은 우리가 놓은 작업(같은 계정 · 역할 · 설정)만 멈춘다 ──────────────────────────────


def test_o1_a_task_with_another_config_under_our_label_is_a_conflict_and_is_not_stopped(
    win_target, tmp_path
):
    mine = tmp_path / "config" / "server.toml"
    win_target.sched.tasks[SERVER_LABEL] = prepared_xml(
        mine.with_name("other.toml"),
        role="serve",
        standby=True,
        label=SERVER_LABEL,
        user=win_target.sid,
    )
    win_target.sched.state[SERVER_LABEL] = "Running"
    with pytest.raises(install.TaskConflict, match="points at"):
        install.end_owned_task(SERVER_LABEL, role="serve", config=mine)
    assert "/End" not in win_target.sched.words()


def test_o1_a_worker_keeper_under_the_server_label_is_a_conflict(win_target, tmp_path):
    mine = tmp_path / "config" / "server.toml"
    win_target.sched.tasks[SERVER_LABEL] = prepared_xml(
        mine, role="worker", standby=True, label=SERVER_LABEL, user=win_target.sid
    )
    with pytest.raises(install.TaskConflict):
        install.end_owned_task(SERVER_LABEL, role="serve", config=mine)
    assert "/End" not in win_target.sched.words()


def test_o1_our_own_task_is_stopped_and_read_back_stopped(win_target, tmp_path):
    mine = tmp_path / "config" / "server.toml"
    win_target.sched.tasks[SERVER_LABEL] = prepared_xml(
        mine, role="serve", standby=True, label=SERVER_LABEL, user=win_target.sid
    )
    win_target.sched.state[SERVER_LABEL] = "Running"
    assert install.end_owned_task(SERVER_LABEL, role="serve", config=mine) is True
    assert win_target.sched.state[SERVER_LABEL] == "Ready"


def test_o1_a_replacement_for_another_config_keeps_the_data_and_the_record_in_place(
    win_target, srv, tmp_path
):
    bed, config = real_task_bed(tmp_path, srv, win_target)
    win_target.sched.run_code = 1

    def swap_then_fail(label, role, cfg):
        win_target.sched.tasks[SERVER_LABEL] = prepared_xml(
            config.with_name("other.toml"),
            role="serve",
            standby=True,
            label=SERVER_LABEL,
            user=win_target.sid,
        )
        raise install.ServiceError("the task was not started")

    bed.deps.start_task = swap_then_fail
    assert bed.run() == "rolled_back"
    assert "/End" not in win_target.sched.words()  # 남이 놓은 작업은 멈추지 않는다
    run = bed.run_file()
    assert run is not None and run.get("rolling_back")  # 멈췄다고 읽지 못했으니 기록을 남긴다
    assert (bed.server_data / "rcm.sqlite3").exists()  # 돌고 있을 수 있는 서버의 데이터는 그대로다


# ── X2: 되돌림은 이어 해도 같다 — 이미 돌려놓은 옛 것을 다시 치우지 않는다 ───────────────────────


def retired_bed(win_target, srv, tmp_path, fake_services, *, first_start_fails=False):
    bed, config = real_task_bed(tmp_path, srv, win_target)
    install_retired_main(bed, fake_services, 9411)
    win_target.ports.append(9411)
    bed.deps.port_free = lambda port: port != 9411
    original = config.read_text(encoding="utf-8")
    if first_start_fails:  # 새 서버는 안 뜨고 옛 서버를 되살리는 두 번째 `/Run` 은 받아진다
        calls: list[int] = []

        def start(label, role, cfg):
            calls.append(1)
            if len(calls) == 1:
                raise install.ServiceError("the task was not started")
            return become._start_task(label, role, cfg)

        bed.deps.start_task = start
    return bed, config, original


def test_x2_a_replay_after_a_finished_restore_leaves_the_original_where_it_is(
    win_target, srv, tmp_path, fake_services, monkeypatch
):
    bed, config, original = retired_bed(
        win_target, srv, tmp_path, fake_services, first_start_fails=True
    )
    real_unlink = become.fsops.unlink

    def die_at_the_record(path, **kw):
        if Path(path).name == become.RUN_FILE:
            raise OSError("the worker died before it removed the run file")
        return real_unlink(path, **kw)

    monkeypatch.setattr(become.fsops, "unlink", die_at_the_record)
    with pytest.raises(OSError, match="died"):
        bed.run()
    monkeypatch.setattr(become.fsops, "unlink", real_unlink)
    # 복원은 끝났다 — 옛 설정과 옛 폴더가 제자리다
    assert config.read_text(encoding="utf-8") == original
    assert (bed.server_data / "handed-over.json").is_file()
    assert bed.resume() == "rolled_back"  # 기록이 남아 있어 이어 하지만
    assert config.read_text(encoding="utf-8") == original  # 옛 설정은 그대로다
    assert (bed.server_data / "handed-over.json").is_file()  # 옛 폴더도 다시 치워지지 않았다
    failed = list(bed.server_data.parent.glob(bed.server_data.name + ".failed-*"))
    assert len(failed) == 1  # 새 폴더를 옮겨 둔 것이 한 번뿐이다
    assert bed.run_file() is None


def test_x2_a_drop_that_fails_is_retried_without_moving_the_restored_folder_again(
    win_target, srv, tmp_path, fake_services, monkeypatch
):
    bed, config, original = retired_bed(
        win_target, srv, tmp_path, fake_services, first_start_fails=True
    )
    real_drop = become.HandoverRunner._drop_ours
    state = {"failed": False}

    def drop_once_fails(self, data):
        if not state["failed"] and (data / "handed-over.json").exists():
            state["failed"] = True
            raise OSError("in use")
        return real_drop(self, data)

    monkeypatch.setattr(become.HandoverRunner, "_drop_ours", drop_once_fails)
    assert bed.run() == "rolled_back"
    assert bed.run_file() is not None  # 복원이 끝나지 않았다
    assert bed.resume() == "rolled_back"
    assert (bed.server_data / "handed-over.json").is_file()  # 옛 폴더가 그대로 돌아와 있다
    assert config.read_text(encoding="utf-8") == original
    assert bed.run_file() is None
    failed = list(bed.server_data.parent.glob(bed.server_data.name + ".failed-*"))
    assert len(failed) == 1


def test_x2_the_data_folder_is_moved_aside_only_when_it_is_provably_this_handovers(
    win_target, srv, tmp_path, fake_services
):
    bed, config, original = retired_bed(
        win_target, srv, tmp_path, fake_services, first_start_fails=True
    )
    assert bed.run() == "rolled_back"
    runner = bed.runner
    assert runner is not None
    # 복원된 옛 폴더는 이 교체의 흔적이 없다 — 증거가 없으면 옮기지 않는다
    assert not runner._incoming(bed.server_data)


# ── X3: 받은 설정을 먼저 쓰이지 않게 하고, 멈췄다고 읽기 전에는 데이터를 옮기지 않는다 ─────────


def test_x3_the_incoming_config_is_taken_out_of_service_before_the_data_is_moved(
    win_target, srv, tmp_path, fake_services, monkeypatch
):
    bed, config, original = retired_bed(win_target, srv, tmp_path, fake_services)
    win_target.sched.run_code = 1
    events: list[str] = []
    real_move, real_replace = become._move, become.fsops.replace

    def move(src, dst):
        if Path(dst).parent.name.startswith("handover-failed-"):
            events.append("config-out")
        return real_move(src, dst)

    def replace(src, dst):
        if ".failed-" in str(dst) and Path(src) == bed.server_data:
            events.append("data-aside")
        return real_replace(src, dst)

    monkeypatch.setattr(become, "_move", move)
    monkeypatch.setattr(become.fsops, "replace", replace)
    assert bed.run() == "rolled_back"
    assert events.index("config-out") < events.index("data-aside")


def test_x3_an_unconfirmed_stop_keeps_the_data_and_the_record_and_retries(
    win_target, srv, tmp_path, fake_services
):
    bed, config, original = retired_bed(win_target, srv, tmp_path, fake_services)
    win_target.sched.run_code = 1
    win_target.sched.run_starts = True
    win_target.sched.end_stops = False  # `/End` 뒤에도 돌고 있는 것으로 읽힌다
    win_target.sched.state[SERVER_LABEL] = "Running"
    real_run = win_target.sched.run

    def run_then_state(argv):
        code = real_run(argv)
        if argv[1] == "/Run":
            win_target.sched.state[SERVER_LABEL] = "Running"  # 거절됐어도 떠 있는 서버
        return code

    install.SYSTEM.run = run_then_state
    assert bed.run() == "rolled_back"
    run = bed.run_file()
    assert run is not None and run.get("rolling_back")  # 기록을 지우지 않았다
    assert (bed.server_data / "rcm.sqlite3").exists()  # 돌고 있는 서버의 DB 를 옮기지 않았다
    assert not (bed.config_dir / "server.toml").exists()  # 받은 설정은 쓰이지 않는다
    assert any("not seen stopped" in m for m in bed.logs)
    # 서버가 멈추면 다음 러너가 끝낸다
    win_target.sched.end_stops = True
    win_target.sched.state[SERVER_LABEL] = "Ready"
    win_target.sched.run_code = 0
    install.SYSTEM.run = real_run
    assert bed.resume() == "rolled_back"
    assert bed.run_file() is None
    assert config.read_text(encoding="utf-8") == original


def test_x3_a_retired_server_that_does_not_come_back_keeps_the_record_as_pending_recovery(
    win_target, srv, tmp_path, fake_services
):
    bed, config, original = retired_bed(win_target, srv, tmp_path, fake_services)
    win_target.sched.run_code = 1  # 새 서버 `/Run` 도, 옛 서버를 되살리는 `/Run` 도 거절된다
    assert bed.run() == "rolled_back"
    assert config.read_text(encoding="utf-8") == original  # 복원은 끝났다
    run = bed.run_file()
    assert run is not None and run.get("rolling_back")  # 그러나 옛 서버가 못 돌아왔다 — 남긴다
    assert any("retired server is not back up" in m for m in bed.logs)
    win_target.sched.run_code = 0
    assert bed.resume() == "rolled_back"
    assert win_target.sched.state[SERVER_LABEL] == "Running"  # 이제 옛 서버가 돌아왔다
    assert bed.run_file() is None


# ── S6: 복원이 덜 됐어도 워커는 평소로 돌아가고 남은 것은 말한다 ────────────────────────────────


def test_s6_an_incomplete_restore_still_restarts_the_worker_and_says_what_is_pending(
    win_target, srv, tmp_path, fake_services
):
    bed, config, original = retired_bed(win_target, srv, tmp_path, fake_services)
    win_target.sched.run_code = 1
    assert bed.run() == "rolled_back"  # 옛 서버가 못 돌아왔다
    assert bed.run_file() is not None
    assert bed.finishing  # 러너는 워커의 새 잡 받기를 멈추었다
    assert bed.restarts == 1  # 그래도 워커는 평소로 돌아간다
    text = "\n".join(bed.logs)
    assert "not everything is restored" in text and "the next worker start retries" in text


def test_s6_a_resumed_rollback_does_not_restart_the_worker_again(
    win_target, srv, tmp_path, fake_services
):
    bed, config, original = retired_bed(win_target, srv, tmp_path, fake_services)
    win_target.sched.run_code = 1
    bed.run()
    before = bed.restarts
    assert bed.resume() == "rolled_back"  # 이번에도 옛 서버는 안 돌아온다
    assert bed.restarts == before  # 다시 시작이 되풀이되지 않는다


# ── T3: 부팅을 흉내 내고(대기 작업의 BootTrigger 가 지킴이를 띄운다) 끝 상태를 본다 ──────────


def boot(config, *, role="serve"):
    """컴퓨터가 켜졌다 — 대기 작업의 부팅 방아쇠가 지킴이를 띄운다. 무엇을 띄웠는지 돌려준다."""
    from m17_pr7_support import Clock, Spawner

    spawner = Spawner(Clock(), [(0.0, 0)])
    code = worker_keeper.run(
        str(config),
        role=role,
        standby=True,
        spawn=spawner,
        clock=spawner.clock,
        sleep=spawner.clock.sleep,
        python="py",
    )
    assert code == 0
    return spawner.argv


def test_t3_after_a_committed_handover_a_boot_starts_the_server(win_target, srv, tmp_path):
    bed, config = real_task_bed(tmp_path, srv, win_target)
    assert bed.run() == "committed"
    assert win_target.sched.state[SERVER_LABEL] == "Running"
    assert [a[3] for a in boot(config)] == ["serve"]  # 켜 둔 작업은 부팅 때 서버를 띄운다


def test_t3_after_a_rolled_back_handover_a_boot_starts_nothing(win_target, srv, tmp_path):
    bed, config = real_task_bed(tmp_path, srv, win_target)

    def refused(label, role, cfg):
        raise OSError("scheduler refused")

    bed.deps.start_task = refused
    assert bed.run() == "rolled_back"
    assert not worker_keeper.is_active("serve", config)
    assert win_target.sched.state.get(SERVER_LABEL) != "Running"
    assert boot(config) == []  # 부팅이 낡은 설정으로 서버를 띄우지 못한다


def test_t3_a_start_that_completes_after_the_rollback_leaves_the_task_off_and_the_config_gone(
    win_target, srv, tmp_path, monkeypatch
):
    """늦게 끝나는 `/Run` 이 되돌림 뒤에 서버를 되살리지 않는다 — 이벤트 순서가 아니라 끝 상태를
    본다: 작업은 멈췄고, 활성 표시는 꺼졌고, 놓은 설정도 없다."""
    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    bed, config = real_task_bed(tmp_path, srv, win_target)
    release = threading.Event()
    real_start = become._start_task

    def late_start(label, role, cfg):
        release.wait(30)  # 되돌림이 이미 시작된 뒤에야 깬다
        return real_start(label, role, cfg)

    bed.deps.start_task = late_start
    bed.on_wait = lambda b: release.set() if any("rolling back" in m for m in b.logs) else None
    assert bed.run() == "rolled_back"
    release.set()
    for t in threading.enumerate():
        if t.name == "rcm-handover-services":
            t.join(5)
    assert win_target.sched.state.get(SERVER_LABEL) != "Running"
    assert not worker_keeper.is_active("serve", config)
    assert not config.exists()
    assert boot(config) == []


def test_x1_a_stop_while_the_rollback_waits_keeps_the_runner_lock_until_the_call_ends(
    win_target, srv, tmp_path, gate, monkeypatch
):
    """워커가 멈추는 동안 서비스 호출이 아직 돌면 이 러너의 잠금을 놓지 않는다 — 다른 러너가 같은
    폴더를 그 사이에 만지지 못한다. 호출이 끝나면 기록이 남아 다음 러너가 이어 간다."""
    from test_m17_pr8_round2_become import settle_services

    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    bed = windows_bed(tmp_path, srv, win_target)
    bed.deps.start_task = gate
    bed.stop_when = lambda: any("rolling back" in m for m in bed.logs)
    assert bed.run() == "stopped"
    assert bed.runner._lock_fd is not None  # 호출이 도는 동안 잠금을 쥐고 있다
    assert bed.run_file() is not None  # 다음 러너가 이어 갈 기록도 그대로다
    gate.gate.set()
    settle_services()
