"""M17 PR9b — 검증 2라운드 고침(P2-5): 승격된 작업 단계. 진짜 `_Run` · 진짜 `task_differences` ·
진짜 폴더 위에서 돌고 작업 스케줄러만 PR7 의 가짜다.
"""

# ruff: noqa: F811, F401

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from m17_pr7_support import ME, Clock
from remote_ci_monitor import elevated, win_real
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import go, request
from test_m17_pr9_elevated import (
    RCM_PYTHONW,
    WORKER,
    World,
    home,
    pd,
    sec,
    worker_xml,
)

NEW_PYTHONW = r"C:\Users\me\AppData\Local\Programs\rcm\versions\1.1.0\venv\Scripts\pythonw.exe"


def replace_spec(config: Path) -> elevated.TaskSpec:
    return elevated.TaskSpec(
        label=WORKER,
        role="worker",
        user=ME,
        command=NEW_PYTHONW,
        arguments=tuple(core.keeper_arguments(str(config), "worker")),
        replace=True,
    )


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(
        elevated, "time", SimpleNamespace(monotonic=c, sleep=c.sleep, time=c), raising=True
    )
    return c


def running_worker(home):
    base, _local = home
    config = base / ".config" / "rcm" / "worker.toml"
    world = World()
    world.tasks[WORKER] = worker_xml(config)
    world.states[WORKER] = "Running"
    return world, config


# ── R1 · HIGH-R2-1: 도는 워커 작업은 쉬는 것을 보고서야 바꾼다 ───────────────────


def test_r3_high_r2_1_a_running_worker_is_not_replaced_while_it_works_wm172(
    pd, home, clock, monkeypatch
):
    world, config = running_worker(home)
    monkeypatch.setattr(win_real, "main_idle", lambda home, get=None, config=None: "busy")
    out = go(pd, world, request(tasks=(replace_spec(config),)))
    assert out.code == 1, out.lines
    assert not world.ops("task_create") and not world.ops("task_end"), world.calls
    assert world.states[WORKER] == "Running"  # 일은 그대로 돈다
    assert any("job" in line for line in out.lines)


def test_r3_high_r2_1_the_replacement_disables_looks_again_then_ends_wm172(
    pd, home, clock, monkeypatch
):
    world, config = running_worker(home)
    looks: list[int] = []

    def main_idle(home, get=None, config=None):
        looks.append(len([c for c in world.calls if c[0] == "task_set_enabled"]))
        return "idle"

    monkeypatch.setattr(win_real, "main_idle", main_idle)
    out = go(pd, world, request(tasks=(replace_spec(config),)))
    assert out.code == 0, out.lines
    kinds = [c[0] for c in world.calls if c[0] in ("task_set_enabled", "task_end", "task_create")]
    assert kinds.index("task_set_enabled") < kinds.index("task_end") < kinds.index("task_create")
    assert 0 in looks and 1 in looks  # 끄기 전과 끈 뒤에 다시 봤다
    assert world.states[WORKER] == "Running"  # 등록한 뒤 새 프로그램으로 다시 떴다
    assert core.task_facts(world.tasks[WORKER]).command == NEW_PYTHONW


def test_r3_high_r2_1_an_unknown_idle_look_is_not_idle_wm172(pd, home, clock, monkeypatch):
    world, config = running_worker(home)
    monkeypatch.setattr(win_real, "main_idle", lambda home, get=None, config=None: "unknown")
    out = go(pd, world, request(tasks=(replace_spec(config),)))
    assert out.code == 1 and not world.ops("task_end") and not world.ops("task_create")
