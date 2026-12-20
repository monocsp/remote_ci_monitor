"""M17 PR7 라운드 5 — 설치 쪽과 서비스 관리의 항목
(`docs/m17-workplan.md` §4.5, 리뷰 HIGH-7 · HIGH-9 · HIGH-11 · M3 · M4 · MED).

승격된 단계의 장부 · 작업 멈춤 · 망 의도는 `test_m17_pr7_round5.py` 가 본다. 여기는 그 결과를 받는
설치 쪽(`setup`), 작업을 다시 띄우고 지우는 쪽(`install`)이다. 바깥 세계는 모두 가짜다.
"""

from __future__ import annotations

import pytest

from remote_ci_monitor import elevated, install
from remote_ci_monitor.core import setup as core
from test_m17_pr7_install import SERVER, task_bytes, wire  # noqa: F401 — `wire` fixture
from test_m17_pr7_setup import Win, home  # noqa: F401 — `home` is a fixture

# ── HIGH-7 · M3 · M4: `/End` 가 0 으로 끝나도 멈췄다고 읽어야 멈춘 것이다 ──────────────────────


def test_r5b_an_end_that_exits_0_while_the_task_still_runs_is_not_a_stop_for_restart(wire):  # noqa: F811
    wire.states[SERVER] = "Running"
    with pytest.raises(install.ServiceError, match="stop"):
        install.restart_service(SERVER, manager=core.TASK)
    assert "/Run" not in wire.verbs()
    assert all("/Run" not in arguments for _, arguments in wire.elevated_cmds)


def test_r5b_an_end_that_exits_0_while_the_task_still_runs_is_not_a_stop_for_delete(wire):  # noqa: F811
    wire.tasks[SERVER] = task_bytes()
    wire.states[SERVER] = "Running"
    with pytest.raises(install.ServiceError, match="stop"):
        install.remove_service(SERVER, manager=core.TASK)
    assert "/Delete" not in wire.verbs()
    assert all("/Delete" not in arguments for _, arguments in wire.elevated_cmds)


def test_r5b_an_unreadable_state_after_the_end_is_not_a_stop(wire):  # noqa: F811
    wire.states[SERVER] = None
    with pytest.raises(install.ServiceError, match="stop"):
        install.restart_service(SERVER, manager=core.TASK)
    assert "/Run" not in wire.verbs()


def test_r5b_a_stop_that_takes_a_moment_is_waited_for_with_the_injected_sleep(wire):  # noqa: F811
    wire.lag = 2
    install.restart_service(SERVER, manager=core.TASK)
    assert wire.verbs() == ["/End", "/Run"] and wire.slept and wire.elevated_cmds == []


def test_r5b_the_stop_is_read_even_when_the_end_exits_0_and_the_task_is_stopped(wire, monkeypatch):  # noqa: F811
    seen: list[str] = []
    real = install.SYSTEM.task_state

    def spy(label):
        seen.append(label)
        return real(label)

    monkeypatch.setattr(install.SYSTEM, "task_state", spy)
    install.restart_service(SERVER, manager=core.TASK)
    assert seen, "the state was never read after /End"


# ── HIGH-7: 승격된 대안은 멈춤을 따로 확인한 뒤에야 다음을 한다 ───────────────────────────────


def test_r5b_a_refused_plain_end_is_elevated_alone_and_read_before_the_run(wire):  # noqa: F811
    wire.codes["/End"] = 1
    wire.states[SERVER] = "Running"
    wire.elevated_ends = True
    install.restart_service(SERVER, manager=core.TASK)
    ((program, arguments),) = wire.elevated_cmds
    assert "/End" in arguments and "/Run" not in arguments and "&" not in arguments
    assert wire.verbs() == ["/End", "/Run"]  # 승격된 /End 뒤에 읽고 나서 평범한 /Run


def test_r5b_a_refused_plain_run_is_elevated_alone_without_another_end(wire):  # noqa: F811
    wire.codes["/Run"] = 1
    install.restart_service(SERVER, manager=core.TASK)
    ((program, arguments),) = wire.elevated_cmds
    assert "/Run" in arguments and "/End" not in arguments and "&" not in arguments


def test_r5b_a_refused_plain_delete_is_elevated_alone(wire):  # noqa: F811
    wire.tasks[SERVER] = task_bytes()
    wire.codes["/Delete"] = 1
    install.remove_service(SERVER, manager=core.TASK)
    ((program, arguments),) = wire.elevated_cmds
    assert "/Delete" in arguments and "/End" not in arguments and "&" not in arguments


# ── MED: 옛 설정과 새 설정의 포트 · bind 가 다르면 다시 띄우라고 묻는다 ────────────────────────


def test_r5b_a_first_setup_asks_for_no_restart(home, tmp_path):  # noqa: F811
    win = Win(tmp_path)
    assert win.setup() == 0
    assert win.requests[0].restart is False


def test_r5b_the_same_port_and_bind_again_asks_for_no_restart(home, tmp_path):  # noqa: F811
    assert Win(tmp_path).setup() == 0
    again = Win(tmp_path)
    assert again.setup("coordinator-worker", "--force", "all") == 0, again.text
    assert again.requests[0].restart is False


@pytest.mark.parametrize(
    "change", [("--port", "18791"), ("--bind", "127.0.0.2")], ids=["port", "bind"]
)
def test_r5b_a_new_port_or_bind_in_the_old_config_asks_for_a_restart(home, tmp_path, change):  # noqa: F811
    assert Win(tmp_path).setup() == 0
    again = Win(tmp_path)
    assert again.setup("coordinator-worker", "--force", "all", *change) == 0, again.text
    assert again.requests[0].restart is True


def test_r5b_an_old_config_that_cannot_be_read_asks_for_a_restart(home, tmp_path):  # noqa: F811
    assert Win(tmp_path).setup() == 0
    (tmp_path / "cfg" / "server.toml").write_bytes(b"\xff\xfe not text \x00")
    again = Win(tmp_path)
    assert again.setup("coordinator-worker", "--force", "all") == 0, again.text
    assert again.requests[0].restart is True


# ── HIGH-11: 승격된 쪽이 작업 상태를 말하지 않았으면 등록만 됐다고 하지 않는다 ───────────────────


def test_r5d_a_missing_task_state_is_not_reported_as_registered(home, tmp_path):  # noqa: F811
    def silent(req):
        return elevated.Outcome(0, ["registered the task"], done=["registered the task"])

    win = Win(tmp_path, outcome=silent)
    assert win.setup() == 0
    assert "did not report" in win.text and "the server runs now" not in win.text, win.text
    assert "was not started now" not in win.text


# ── HIGH-12: 계획이 쓸 작업과 견주는 사실은 쓸 파일에서 읽는다 ───────────────────────────────────


def planned_task(win: Win, **kw) -> bytes:
    from test_m17_pr7_setup import LABEL, PYTHONW, SID

    return core.task_xml(
        command=PYTHONW,
        arguments=core.keeper_arguments(win.config, "serve"),
        user=SID,
        label=LABEL,
        role="server",
        **kw,
    )


def test_r5d_the_planner_accepts_a_task_identical_to_the_one_it_would_write(home, tmp_path):  # noqa: F811
    win = Win(tmp_path)
    win.xml = planned_task(win)
    assert win.setup() == 0, win.text


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("<Count>255</Count>", "<Count>1</Count>"),
        ("<Priority>5</Priority>", "<Priority>9</Priority>"),
    ],
    ids=["restart-count", "priority"],
)
def test_r5d_the_planner_stops_on_a_task_that_differs_in_a_property_rcm_writes(
    home,  # noqa: F811
    tmp_path,
    old,
    new,
):
    win = Win(tmp_path)
    text = planned_task(win).decode("utf-16").replace(old, new)
    win.xml = b"\xff\xfe" + text.encode("utf-16-le")
    assert win.setup() == 1 and win.requests == []
    assert "settings" in win.text and not win.config.exists()


# ── HIGH-9 · R5-2: 되돌릴 때는 이 실행이 쓴 파일만, 잠금을 쥐고 ─────────────────────────────────


def test_r5e_a_rollback_leaves_a_config_that_another_setup_wrote_since(home, tmp_path):  # noqa: F811
    def another_setup_then_nothing_changed(req):
        win.config.write_text("# written by a later setup\n", encoding="utf-8")
        return elevated.Outcome(1, ["cannot register the task"], failed=["cannot register"])

    win = Win(tmp_path, outcome=another_setup_then_nothing_changed)
    assert win.setup() == 1
    assert win.config.exists(), "the rollback deleted the config another setup wrote"
    assert win.config.read_text(encoding="utf-8") == "# written by a later setup\n"
    assert not win.service.exists()  # 이 실행이 쓴 그대로인 파일은 되돌린다
    assert str(win.config) in win.err.getvalue() and "since" in win.err.getvalue()


def test_r5e_a_rollback_restores_the_files_this_run_wrote_when_nobody_touched_them(
    home,  # noqa: F811
    tmp_path,
):
    win = Win(
        tmp_path,
        outcome=lambda req: elevated.Outcome(1, ["cannot register"], failed=["cannot register"]),
    )
    assert win.setup() == 1
    assert not win.config.exists() and not win.service.exists()


def test_r5e_a_lock_that_cannot_be_taken_stops_before_the_first_write(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    """라운드 6 에서 잠금은 첫 쓰기부터 쥔다(N2) — 못 쥐면 쓰기 전에 멈추고 되돌릴 것도 없다."""
    import contextlib

    from remote_ci_monitor import config_lock

    @contextlib.contextmanager
    def hold(path, *, required=True, **kw):
        if required:
            raise config_lock.CannotLock(path, "EACCES")
        yield

    monkeypatch.setattr(config_lock, "hold", hold)
    win = Win(
        tmp_path,
        outcome=lambda req: elevated.Outcome(1, ["cannot register"], failed=["cannot register"]),
    )
    assert win.setup() == 1
    assert not win.config.exists() and not win.service.exists() and win.requests == []
    text = win.err.getvalue()
    assert "EACCES" in text and "nothing was written" in text


# ── M12 · MED: 표시를 지우다 실패해도 그 경로를 다시 풀다 죽지 않는다 ───────────────────────────


def test_r5e_a_state_folder_being_moved_does_not_escape_the_message_about_the_mark(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    from remote_ci_monitor import paths, setup

    def clear():
        raise OSError("the state folder is being moved")

    def moving():
        raise paths.Moving()

    monkeypatch.setattr(setup, "_revert_mark", moving)
    win = Win(tmp_path, marked=True, clear_revert=clear)
    try:
        code = win.setup()
    except SystemExit:
        pytest.fail("paths.Moving escaped the message about the revert mark")
    assert code == 1 and "mark could not be deleted" in win.err.getvalue()


def test_r5e_the_direct_revert_with_a_moving_state_folder_ends_with_its_message(home, monkeypatch):  # noqa: F811
    import dataclasses

    from remote_ci_monitor import paths, setup
    from test_m17_pr7_cli import Rev

    def clear():
        raise OSError("the state folder is being moved")

    def moving():
        raise paths.Moving()

    monkeypatch.setattr(setup, "_revert_mark", moving)
    rev = Rev()
    world = dataclasses.replace(rev.world, clear_revert=clear)
    args = setup.build_parser().parse_args(["--revert-network"])
    try:
        code = setup.run(args, world)
    except SystemExit:
        pytest.fail("paths.Moving escaped the message about the revert mark")
    assert code == 1 and "mark could not be deleted" in rev.err.getvalue()


def test_r5e_a_direct_revert_whose_summary_was_not_written_keeps_the_mark(home):  # noqa: F811
    from test_m17_pr7_cli import Rev

    rev = Rev(
        elevated_now=True,
        outcome=lambda req: elevated.Outcome(0, ["removed firewall rule rcm-mdns"], unwritten=True),
    )
    assert rev.run() == 1
    assert rev.cleared == 0 and "summary" in rev.err.getvalue()


# ── 결정: 두 파일이 같은 파일이면 어느 플랫폼에서나 쓰기 전에 거절한다 ────────────────────────────


def test_r5e_two_files_for_one_destination_are_refused_before_anything_is_written(home, tmp_path):  # noqa: F811
    from remote_ci_monitor import setup

    win = Win(tmp_path)
    argv = [*win.argv(), "--yes", "--service-file", str(win.config)]
    assert setup.run(setup.build_parser().parse_args(argv), win.world) == 2
    assert not win.config.exists() and win.requests == []
    assert "same file" in win.err.getvalue()
