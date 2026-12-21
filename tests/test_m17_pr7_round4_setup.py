"""M17 PR7 라운드 4 — 설치 쪽과 서비스 관리의 항목(`docs/m17-workplan.md` §4.5, 리뷰 H8 · H13 ·
H14 · M2 · M3 · M4 · M6 · M12 · 토큰 · 제거 안내).

승격된 단계의 세 상태 결과는 `test_m17_pr7_round4.py` 가 본다. 여기는 그 결과를 받는 설치 쪽
(`setup`), 작업을 다시 띄우고 지우는 쪽(`install`), 작업 파일 견주기(`task_differences`)다.
바깥 세계는 모두 가짜다.
"""

from __future__ import annotations

import contextlib
import shlex
import sys
import types
from pathlib import Path

import pytest

from m17_pr7_support import make_pd, make_sec
from remote_ci_monitor import cli, config_lock, elevated, install, installed, setup
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import (
    SERVER,
    FakeWorld,
    go,
    request,
    spec,
    the_task_xml,
)
from test_m17_pr7_install import task_bytes, wire  # noqa: F401 — `wire` fixture
from test_m17_pr7_setup import CAFE, GUID, Win, home, profile  # noqa: F401 — `home` fixture


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


# ── M6: 되돌리지 못했으면 「아무것도 안 바뀌었다」고 하지 않는다 ─────────────────────


def test_m6_a_failed_rollback_does_not_say_nothing_was_changed(home, tmp_path, monkeypatch):  # noqa: F811
    def failed(req):
        return elevated.Outcome(1, ["cannot register the task"], failed=["cannot register"])

    win = Win(tmp_path, outcome=failed)
    real = Path.unlink

    def stubborn(self, missing_ok=False):
        if self.name == "server.toml":
            raise PermissionError(13, "in use", None, 32)
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", stubborn)
    assert win.setup() == 1
    text = win.text
    assert "nothing was changed" not in text, text
    assert "could not restore" in text and "server.toml" in text, text


def test_m6_a_complete_rollback_still_says_nothing_was_changed(home, tmp_path):  # noqa: F811
    def failed(req):
        return elevated.Outcome(1, ["cannot register the task"], failed=["cannot register"])

    win = Win(tmp_path, outcome=failed)
    assert win.setup() == 1
    assert "nothing was changed" in win.text and not win.config.exists()


# ── M12: 되돌리기 표시를 지우지 못하면 끝이 아니다 ───────────────────────────────────


def broken_clear():
    raise OSError(13, "access denied")


def test_m12_a_revert_marker_that_cannot_be_deleted_is_reported_and_exits_1(home, tmp_path):  # noqa: F811
    win = Win(tmp_path, marked=True, profiles=[profile("Private")], clear_revert=broken_clear)
    assert win.setup() == 1
    assert "revert-wanted" in win.text and "access denied" in win.text, win.text


def test_m12_the_revert_network_command_reports_it_too(home, tmp_path):  # noqa: F811
    win = Win(tmp_path, marked=True, clear_revert=broken_clear)
    args = setup.build_parser().parse_args(["--revert-network"])
    assert setup.run(args, win.world) == 1
    assert "revert-wanted" in win.text and "access denied" in win.text, win.text


def test_m12_the_real_marker_removal_reports_a_failure_and_ignores_a_missing_file(
    home,  # noqa: F811
    monkeypatch,
    tmp_path,
):
    mark = tmp_path / "state" / "revert-wanted"
    monkeypatch.setattr(setup, "_revert_mark", lambda: mark)
    setup.clear_revert()  # 없으면 조용하다
    mark.parent.mkdir()
    mark.write_text("x")
    real = Path.unlink

    def stubborn(self, missing_ok=False):
        if self.name == "revert-wanted":
            raise PermissionError(13, "access denied", None, 5)
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", stubborn)
    with pytest.raises(OSError):
        setup.clear_revert()


# ── H8: 읽을 수 없는 기록은 「기록 없음」이 아니다 ───────────────────────────────────


def unreadable():
    raise OSError("installed.json cannot be trusted")


def test_h8_an_unreadable_record_keeps_every_network_private_this_run(home, tmp_path):  # noqa: F811
    win = Win(tmp_path, marked=True, answers=[], profiles=[profile("Private")])
    win.world.recorded_networks = unreadable
    assert win.setup(yes=False) == 0
    (req,) = win.requests
    assert req.revert is True and req.keep == () and req.keep_all is True
    assert win.cleared == 0  # 망은 되돌리지 않았다 — 표시를 남긴다
    assert "rcm setup --revert-network" in win.text and "cannot be trusted" in win.text


def test_h8_no_record_at_all_is_an_ordinary_revert(home, tmp_path):  # noqa: F811
    win = Win(tmp_path, marked=True, answers=[], profiles=[profile("Private")], recorded=[])
    assert win.setup(yes=False) == 0
    (req,) = win.requests
    assert req.revert is True and req.keep == () and req.keep_all is False
    assert win.cleared == 1


def test_h8_the_real_record_hook_tells_no_file_from_an_unreadable_one(home, monkeypatch):  # noqa: F811
    from remote_ci_monitor import winapi

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "program_data_folder", lambda: r"C:\PD")
    monkeypatch.setattr(setup.installed, "read_checked", lambda environ=None, **kw: {})
    assert setup._recorded_networks() == []

    def refuse(environ=None, **kw):
        raise OSError("installed.json cannot be trusted")

    monkeypatch.setattr(setup.installed, "read_checked", refuse)
    with pytest.raises(OSError):
        setup._recorded_networks()


# ── H13: 설정과 서비스 파일이 같은 파일이면 거절한다 ──────────────────────────────────


def with_service(win: Win, path: Path) -> list[str]:
    argv = win.argv()
    argv[argv.index("--service-file") + 1] = str(path)
    return [*argv, "--yes"]


def test_h13_a_service_file_that_is_the_config_file_is_refused_before_anything_is_written(
    home,  # noqa: F811
    tmp_path,
):
    win = Win(tmp_path)
    argv = with_service(win, win.config)
    assert setup.run(setup.build_parser().parse_args(argv), win.world) != 0
    assert not win.config.exists() and win.requests == []
    assert "same file" in win.text, win.text


def test_h13_a_path_that_differs_only_in_case_is_the_same_file_on_windows(home, tmp_path):  # noqa: F811
    win = Win(tmp_path)  # 이 세계는 win32 다 — 대소문자를 접는다
    argv = with_service(win, Path(str(win.config).upper()))
    assert setup.run(setup.build_parser().parse_args(argv), win.world) != 0
    assert win.requests == [] and "same file" in win.text, win.text


def test_h13_two_different_files_are_fine(home, tmp_path):  # noqa: F811
    win = Win(tmp_path)
    assert win.setup() == 0


def test_h13_rcm_init_worker_task_refuses_a_target_that_is_the_config(tmp_path, capsys):
    config = tmp_path / "worker.toml"
    code = cli._init_worker_task(types.SimpleNamespace(force=True), config, config)
    assert code != 0 and not config.exists()
    assert "same file" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform != "win32", reason="Windows folds the case of a path")
def test_h13_init_worker_task_folds_case_on_windows(tmp_path, capsys):
    config = tmp_path / "worker.toml"
    code = cli._init_worker_task(
        types.SimpleNamespace(force=True), config, tmp_path / "WORKER.toml"
    )
    assert code != 0 and "same file" in capsys.readouterr().err


# ── H14: 기계 전체 작업 잠금 ────────────────────────────────────────────────────────


def test_h14_one_operation_lock_wraps_every_record_lock_of_the_run(pd, sec):
    world = FakeWorld()
    out = go(pd, world, request(tasks=(spec(),), port=8787))
    assert out.code == 0, out.lines
    log = sec.mutex_log
    assert log[0] == ("open", installed.OPERATION_MUTEX_NAME)
    assert log[1] == ("acquire", installed.OPERATION_MUTEX_NAME)
    assert log[-1] == ("release", installed.OPERATION_MUTEX_NAME)
    assert installed.OPERATION_MUTEX_NAME != installed.MUTEX_NAME
    inside = [n for _, n in log[2:-1]]
    assert inside and set(inside) == {installed.MUTEX_NAME}
    assert ("wait", installed.OPERATION_SECONDS) in sec.mutex_calls


def test_h14_a_second_run_that_cannot_get_the_lock_changes_nothing_and_writes_no_summary(pd, sec):
    sec.wait_results[installed.OPERATION_MUTEX_NAME] = "timeout"
    world = FakeWorld()
    out = go(pd, world, request(tasks=(spec(),), port=8787))
    assert out.code == 1 and not world.changed_anything() and out.unwritten
    text = "\n".join(out.lines)
    assert installed.OPERATION_MUTEX_NAME in text, text
    # 승격된 쪽은 「바꾼 것이 없다」고만 말한다. 「아무것도 바뀌지 않았다」는 설치 쪽의 말이다(R6-3)
    assert "the administrator step changed nothing" in text and "nothing was changed" not in text
    assert not (pd.folder / "last-elevated.json").exists()  # 다른 실행의 요약을 덮지 않는다


def test_h14_a_revert_takes_the_same_lock(pd, sec):
    from test_m17_pr7_elevated import recorded_state, revert_request

    recorded_state(pd, sec)
    go(pd, FakeWorld(), revert_request())
    assert ("acquire", installed.OPERATION_MUTEX_NAME) in sec.mutex_log


def test_h14_the_coordinator_holds_the_config_lock_for_the_write_and_for_the_rollback(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    held: list[Path] = []
    inside: list[bool] = []
    open_now: list[int] = []

    @contextlib.contextmanager
    def hold(path, **kw):
        held.append(Path(path))
        open_now.append(1)
        try:
            yield
        finally:
            open_now.pop()

    monkeypatch.setattr(config_lock, "hold", hold)

    def failed(req):
        inside.append(bool(open_now))  # 승인을 기다리는 동안도 쥐고 있다(R6, N2)
        return elevated.Outcome(1, ["cannot register the task"], failed=["cannot register"])

    win = Win(tmp_path, outcome=failed)
    assert win.setup() == 1
    assert held == [win.config] and inside == [True]  # 한 번 쥐고 쓰기부터 되돌리기까지
    assert not win.config.exists()  # 되돌리기는 그 잠금 안에서 일어났다
    held.clear()
    ok = Win(tmp_path / "ok")
    assert ok.setup() == 0
    assert held == [ok.config]


# ── M2: 작업 견주기 ────────────────────────────────────────────────────────────────


def edited(old: str, new: str) -> bytes:
    text = the_task_xml().decode("utf-16")
    assert old in text, old
    return b"\xff\xfe" + text.replace(old, new).encode("utf-16-le")


DISABLED = edited("<Enabled>true</Enabled>", "<Enabled>false</Enabled>")
EXTRA_ACTION = edited("</Exec>", "</Exec>\n    <Exec><Command>C:\\Evil\\x.exe</Command></Exec>")
SLOW_LIMIT = edited(
    "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>", "<ExecutionTimeLimit>PT1H</ExecutionTimeLimit>"
)
SETTINGS_OFF = edited("<Settings>", "<Settings>\n    <Enabled>false</Enabled>")


@pytest.mark.parametrize(
    ("xml", "word"),
    [
        (DISABLED, "triggers"),
        (EXTRA_ACTION, "actions"),
        (SLOW_LIMIT, "settings"),
        (SETTINGS_OFF, "settings"),
    ],
    ids=["triggers disabled", "second action", "time limit", "task disabled"],
)
def test_m2_a_task_that_differs_in_more_than_the_program_is_not_the_same_task(pd, sec, xml, word):
    world = FakeWorld()
    world.tasks[SERVER] = xml
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines
    assert word in "\n".join(out.lines)


def test_m2_a_program_only_difference_is_the_only_one_the_keeper_replace_covers(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(
        command=r"C:\Users\me\AppData\Local\Programs\rcm\venv\Scripts\pythonw.exe"
    )
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 0 and world.ops("task_create"), out.lines


def test_m2_an_argument_only_difference_is_not_replaced(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = edited("server.toml", "other.toml")
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines


def test_m2_arguments_and_disabled_triggers_together_are_not_replaced(pd, sec):
    world = FakeWorld()
    text = DISABLED.decode("utf-16").replace("server.toml", "other.toml")
    world.tasks[SERVER] = b"\xff\xfe" + text.encode("utf-16-le")
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines


def test_m2_the_planner_stops_on_the_same_differences(home, tmp_path):  # noqa: F811
    win = Win(tmp_path, xml=DISABLED)
    assert win.setup() == 1 and win.requests == []
    assert "triggers" in win.text and not win.config.exists()


def test_m2_a_task_this_setup_wrote_has_the_facts_it_compares_against():
    facts = core.task_facts(the_task_xml())
    assert facts.actions == 1 and facts.triggers == ("BootTrigger", "RegistrationTrigger")
    assert dict(facts.settings)["ExecutionTimeLimit"] == "PT0S"


# ── M3 · M4: 멈추지 못한 작업을 다시 띄우거나 지우지 않는다 ───────────────────────────


def test_m3_a_task_that_cannot_be_stopped_is_not_restarted(wire):  # noqa: F811
    wire.codes["/End"] = 1
    wire.states[SERVER] = "Running"
    with pytest.raises(install.ServiceError, match="stop"):
        install.restart_service(SERVER, manager=core.TASK)
    assert "/Run" not in wire.verbs()


def test_m3_a_task_that_the_prompt_stops_is_restarted(wire):  # noqa: F811
    wire.codes["/End"] = 1
    wire.states[SERVER] = "Running"
    wire.elevated_ends = True  # 승격된 /End 가 작업을 멈춘다
    install.restart_service(SERVER, manager=core.TASK)
    assert "/Run" in wire.verbs()


def test_m3_a_stopped_task_whose_end_failed_is_started(wire):  # noqa: F811
    wire.codes["/End"] = 1
    wire.states[SERVER] = "Ready"
    install.restart_service(SERVER, manager=core.TASK)
    assert wire.verbs() == ["/End", "/Run"]


def test_m3_a_task_whose_state_cannot_be_read_after_a_failed_end_is_not_restarted(wire):  # noqa: F811
    wire.codes["/End"] = 1
    wire.states[SERVER] = None
    with pytest.raises(install.ServiceError):
        install.restart_service(SERVER, manager=core.TASK)
    assert "/Run" not in wire.verbs()


def test_m4_a_task_that_cannot_be_stopped_is_not_deleted(wire):  # noqa: F811
    wire.tasks[SERVER] = task_bytes()
    wire.codes["/End"] = 1
    wire.states[SERVER] = "Running"
    with pytest.raises(install.ServiceError, match="stop"):
        install.remove_service(SERVER, manager=core.TASK)
    assert "/Delete" not in wire.verbs()
    assert not any("/Delete" in arguments for _, arguments in wire.elevated_cmds)


def test_m4_from_inside_never_ends_or_checks_itself(wire):  # noqa: F811
    wire.tasks[SERVER] = task_bytes()
    wire.states[SERVER] = "Running"
    install.remove_service(SERVER, manager=core.TASK, from_inside=True)
    assert wire.verbs() == ["/Delete"]


def test_m4_a_task_that_was_not_running_is_deleted_even_when_end_failed(wire):  # noqa: F811
    wire.tasks[SERVER] = task_bytes()
    wire.codes["/End"] = 1
    wire.states[SERVER] = "Ready"
    install.remove_service(SERVER, manager=core.TASK)
    assert wire.verbs() == ["/End", "/Delete"]


# ── 토큰 · 제거 안내 ───────────────────────────────────────────────────────────────


def test_token_commands_in_windows_mode_use_powershell_quoting_and_the_call_operator():
    rcm = Path(r"C:\Tools\rcm venv\Scripts\rcm.exe")
    lines = core.token_commands(rcm, Path(r"C:\cfg dir\server.toml"), windows=True)
    assert lines[0] == (
        "& 'C:\\Tools\\rcm venv\\Scripts\\rcm.exe' token --config 'C:\\cfg dir\\server.toml' "
        "add CLIENT_NAME"
    )
    assert lines[1].startswith(
        "add a worker: & 'C:\\Tools\\rcm venv\\Scripts\\rcm.exe' pair --worker"
    )
    assert lines[2].startswith("without pairing: & 'C:\\Tools") and lines[2].endswith("--worker")
    assert not any('"' in line for line in lines)


def test_token_commands_elsewhere_are_unchanged():
    rcm, config = Path("/opt/rcm"), Path("/etc/rcm/server.toml")
    lines = core.token_commands(rcm, config)
    q = shlex.quote
    assert lines[0] == f"{q(str(rcm))} token --config {q(str(config))} add CLIENT_NAME"


def test_the_windows_setup_prints_the_powershell_token_lines(home, tmp_path):  # noqa: F811
    win = Win(tmp_path)
    assert win.setup() == 0
    assert "& 'C:\\Tools\\rcm venv\\Scripts\\rcm.exe' token --config " in win.text


def test_the_removal_instructions_use_the_revert_command_not_raw_firewall_lines(home, tmp_path):  # noqa: F811
    win = Win(tmp_path)
    assert win.setup() == 0
    assert "Remove-NetFirewallRule" not in win.text, win.text
    assert "setup --revert-network" in win.text


def test_the_operation_lock_name_is_not_the_record_lock_name():
    assert installed.OPERATION_MUTEX_NAME.startswith("Global\\")
    assert installed.OPERATION_MUTEX_NAME != installed.MUTEX_NAME
    assert installed.OPERATION_SECONDS > 0


def test_an_unknown_step_with_nothing_done_keeps_the_files_and_does_not_say_nothing_changed(
    home,  # noqa: F811
    tmp_path,
):
    # R4: `done` 이 비어도 「아무것도 안 바뀌었다」가 아니다 — 모름이면 파일을 되돌리지 않는다
    def unknown(req):
        return elevated.Outcome(
            1,
            ["result unknown: the task t — registering did not finish"],
            failed=["result unknown: the task t — registering did not finish"],
            unknown=True,
            unknown_steps=["the task t"],
        )

    win = Win(tmp_path, outcome=unknown)
    assert win.setup() == 1
    assert win.config.exists() and win.service.exists()
    assert "result unknown" in win.text and "nothing was changed" not in win.text, win.text


def test_token_commands_in_windows_mode_quote_only_what_powershell_needs():
    plain = core.token_commands(
        Path(r"C:\Tools\rcm.exe"), Path(r"C:\cfg\server.toml"), windows=True
    )
    assert plain[0] == r"C:\Tools\rcm.exe token --config C:\cfg\server.toml add CLIENT_NAME"
    quoted = core.token_commands(Path(r"C:\O'Neil\rcm.exe"), Path(r"C:\cfg\s.toml"), windows=True)
    assert quoted[0].startswith(r"& 'C:\O''Neil\rcm.exe' token --config ")
