"""M17 PR9b — 검증 3라운드 고침(P2-6): 작업의 프로그램은 rcm 이 정한 자리에서 온다(HIGH-15)."""

# ruff: noqa: F811, F401

from __future__ import annotations

from m17_pr7_support import ME
from remote_ci_monitor import elevated
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import go, request
from test_m17_pr9_elevated import RCM_PYTHONW, SERVER, WORKER, World, home, move_request, pd, sec
from test_m17_pr9_round2 import iw
from test_m17_pr9_round5_elevated import NEW_PYTHONW


def worker_with(base, command):
    config = base / ".config" / "rcm" / "worker.toml"
    return core.task_xml(
        command=command,
        arguments=core.keeper_arguments(str(config), "worker"),
        user=ME,
        label=WORKER,
        role="worker",
    )


def test_r4_high_15_a_program_that_is_not_rcms_python_stops_the_move_untouched(pd, home):
    base, local = home
    custom = r"C:\Users\me\AppData\Local\Programs\rcm\venv\custom.exe"
    for command in (custom, custom.replace("custom.exe", r"Scripts\custom.exe")):
        world = World()
        xml = worker_with(base, command)
        world.tasks[WORKER] = xml
        out = go(pd, world, move_request(home))
        assert out.code == 1, (command, out.lines)
        assert world.tasks[WORKER] == xml and not world.ops("task_end")


def test_r4_med_1_a_task_the_rollback_disabled_is_replaced_and_enabled_again(pd, home):
    base, local = home
    config = base / ".config" / "rcm" / "server.toml"
    args = tuple(core.keeper_arguments(str(config), "serve"))
    world = World()
    world.tasks[SERVER] = core.task_xml(
        command=NEW_PYTHONW, arguments=args, user=ME, label=SERVER, role="server", enabled=False
    )
    world.states[SERVER] = "Disabled"
    spec = elevated.TaskSpec(SERVER, "server", ME, RCM_PYTHONW, args, replace=True)
    out = go(pd, world, request(tasks=(spec,)))
    assert out.code == 0, out.lines
    assert core.task_facts(world.tasks[SERVER]).command == RCM_PYTHONW
    assert dict(core.task_facts(world.tasks[SERVER]).settings).get("Enabled", "true") != "false"


# ── hold_task 는 끄기 전에 서버 작업이 rcm 의 것인지 본다 ───────────────────────


def _hold_world(iw, monkeypatch, command):
    from remote_ci_monitor import install, win_installer_real

    config = iw.root / "config" / "server.toml"
    xml = core.task_xml(
        command=command,
        arguments=core.keeper_arguments(str(config), "serve"),
        user=ME,
        label=win_installer_real.LABELS["server"],
        role="server",
    )
    ran = []
    monkeypatch.setattr(iw.net, "task_xml", lambda label: xml)
    monkeypatch.setattr(iw.net, "task_state", lambda label: "Disabled")
    monkeypatch.setattr(install.SYSTEM, "run", lambda argv, **kw: ran.append(argv))
    monkeypatch.setattr(install, "_stopped", lambda label: True)
    up = win_installer_real.UpgradeWorld(iw, _plan_request(iw), "1.0.0", "1.1.0")
    return up, ran


def _plan_request(world):
    facts = world.facts("coordinator")
    return elevated.Request(run_id="a" * 32, user_sid=ME, tasks=facts.tasks, move=facts.move)


def test_r4_high_15_hold_task_does_not_disable_a_task_that_is_not_rcms(iw, monkeypatch):
    up, ran = _hold_world(iw, monkeypatch, r"C:\Windows\System32\cmd.exe")
    assert up.hold_task() is False
    assert not ran  # 끄지도 끝내지도 않았다


def test_r4_high_15_hold_task_disables_rcms_own_server_task(iw, monkeypatch):
    from remote_ci_monitor import win_installer_real

    own = str(win_installer_real.version_python(iw.root, "1.0.0"))
    up, ran = _hold_world(iw, monkeypatch, own)
    assert up.hold_task() is True
    assert any("/DISABLE" in " ".join(a) for a in ran)
