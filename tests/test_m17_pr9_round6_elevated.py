"""M17 PR9b — 검증 3라운드 고침(P2-6): 승격된 작업 단계의 워커 재시작."""

# ruff: noqa: F811, F401

from __future__ import annotations

from pathlib import Path

import pytest

from remote_ci_monitor import elevated, win_real
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import go, request
from test_m17_pr9_elevated import RCM_PYTHONW, WORKER, home, pd, sec
from test_m17_pr9_round5_elevated import clock, replace_spec, running_worker


def kinds(world):
    return [c[0] for c in world.calls if c[0] in ("task_set_enabled", "task_end", "task_create")]


def test_r4_high_r3_1_a_replacement_that_started_by_itself_is_not_ended_again(
    pd, home, clock, monkeypatch
):
    world, config = running_worker(home)
    monkeypatch.setattr(win_real, "main_idle", lambda home, get=None, config=None: "idle")
    create = world.task_create

    def autostart(label, xml, replace=False):
        create(label, xml, replace)
        world.states[label] = "Running"  # 등록 방아쇠가 새 워커를 바로 띄웠다

    world.task_create = autostart
    out = go(pd, world, request(tasks=(replace_spec(config),)))
    assert out.code == 0, out.lines
    ks = kinds(world)
    assert "task_end" in ks
    assert "task_end" not in ks[ks.index("task_create") :], world.calls  # 새 워커는 건드리지 않는다
    assert world.states[WORKER] == "Running"


def test_r4_high_r3_1_a_restart_of_an_unchanged_busy_worker_waits_for_it_to_rest(
    pd, home, clock, monkeypatch
):
    world, config = running_worker(home)
    monkeypatch.setattr(win_real, "main_idle", lambda home, get=None, config=None: "busy")
    spec = replace_spec(config)
    same = elevated.TaskSpec(
        label=WORKER,
        role="worker",
        user=spec.user,
        command=RCM_PYTHONW,
        arguments=spec.arguments,
    )
    out = go(pd, world, request(tasks=(same,), restart=True))
    assert not world.ops("task_end"), world.calls  # 일하는 워커를 끝내지 않는다
    assert world.states[WORKER] == "Running"
    assert out.code == 1, out.lines


def test_r4_s_med_1_a_disabled_task_with_a_live_instance_is_not_treated_as_stopped(
    pd, home, clock, monkeypatch
):
    world, config = running_worker(home)
    world.states[WORKER] = "Disabled"  # 꺼져 있어도 도는 인스턴스가 남을 수 있다
    world.task_instances = lambda label: 1
    monkeypatch.setattr(win_real, "main_idle", lambda home, get=None, config=None: "busy")
    out = go(pd, world, request(tasks=(replace_spec(config),)))
    assert out.code == 1, out.lines
    assert not world.ops("task_end") and not world.ops("task_create"), world.calls
