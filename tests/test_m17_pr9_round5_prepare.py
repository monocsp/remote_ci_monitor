# ruff: noqa: F811, F401  # 픽스처(`sec` · `pd`)를 가져와 인자로 받는다
"""M17 PR9b 검증 2라운드(P2-5) MED-R2-2: 워커를 다시 깔 때 D3 가 미리 등록해 둔 대기 서버 작업도
프로그램 경로만 바뀐 것이면 RC15 로 바꾼다. 두 작업을 바꾸기 전에 둘 다 먼저 살핀다."""

from __future__ import annotations

from pathlib import Path

from m17_pr7_support import ME
from remote_ci_monitor import elevated, setup
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import (
    OLD_PYTHONW,
    PYTHONW,
    SERVER,
    WORKER,
    go,
    pd,
    request,
    sec,
    the_task_xml,
)
from test_m17_pr9_elevated import World as FakeWorld

SERVER_CFG = r"C:\cfg\server.toml"
WORKER_CFG = r"C:\cfg\worker.toml"
STANDBY = tuple(core.keeper_arguments(SERVER_CFG, "serve", standby=True))


def worker_spec(**kw) -> elevated.TaskSpec:
    kw.setdefault("command", PYTHONW)
    return elevated.TaskSpec(
        label=WORKER,
        role="worker",
        user=ME,
        arguments=tuple(core.keeper_arguments(WORKER_CFG, "worker")),
        replace=True,
        **kw,
    )


def standby_server(**kw) -> elevated.TaskSpec:
    return setup._prepared_spec(
        "server", Path(SERVER_CFG), user=ME, pythonw=kw.pop("pythonw", PYTHONW)
    )


def the_standby(command=OLD_PYTHONW, arguments=STANDBY) -> bytes:
    return the_task_xml(command=command, arguments=arguments, label=SERVER)


def test_r3_med_r2_2_the_prepared_standby_task_may_be_replaced_when_only_the_program_differs():
    assert standby_server().replace is True


def test_r3_med_r2_2_a_second_install_replaces_the_standby_program_and_keeps_its_arguments(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_standby()
    out = go(pd, world, request(prepare=(standby_server(),)))
    assert out.code == 0, out.lines
    (call,) = world.ops("task_create")
    assert call[2] is True  # 바꿔 등록했다
    facts = core.task_facts(world.tasks[SERVER])
    assert facts.command == PYTHONW and tuple(facts.arguments) == STANDBY  # 대기 표시는 그대로


def test_r3_med_r2_2_a_standby_task_with_other_arguments_is_still_refused(pd, sec):
    world = FakeWorld()
    other = tuple(core.keeper_arguments(r"C:\old\server.toml", "serve", standby=True))
    world.tasks[SERVER] = the_standby(arguments=other)
    out = go(pd, world, request(prepare=(standby_server(),)))
    assert out.code == 1 and not world.ops("task_create")


def test_r3_med_r2_2_both_tasks_are_checked_before_either_is_changed(pd, sec):
    world = FakeWorld()
    world.tasks[WORKER] = the_task_xml(
        command=OLD_PYTHONW,
        arguments=tuple(core.keeper_arguments(WORKER_CFG, "worker")),
        label=WORKER,
    )
    world.states[WORKER] = "Ready"
    other = tuple(core.keeper_arguments(r"C:\old\server.toml", "serve", standby=True))
    world.tasks[SERVER] = the_standby(arguments=other)  # 이것이 거부된다
    out = go(pd, world, request(tasks=(worker_spec(),), prepare=(standby_server(),)))
    assert out.code == 1
    assert not world.ops("task_create")  # 워커 작업도 바꾸지 않았다
    assert core.task_facts(world.tasks[WORKER]).command == OLD_PYTHONW
