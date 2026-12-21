"""M17 PR9b — 검증 1라운드 고침(P2-2). 시험 이름은 검토 항목 번호와 WM 행을 단다
(`test_r2_h16_…_wm56`). 진짜 `task_differences` · 진짜 승격 단계 위에서 도는 시험만 둔다 —
바깥(작업 스케줄러 · 방화벽)만 PR7 의 가짜다.
"""

from __future__ import annotations

import pytest

from m17_pr7_support import make_pd, make_sec
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import FakeWorld, go, request, spec, the_task_xml

SERVER = "com.remote-ci-monitor.server"
ROOT = r"C:\Users\me\AppData\Local\Programs\rcm"
OLD_VENV = ROOT + r"\venv\Scripts\pythonw.exe"
OLD_VERSIONED = ROOT + r"\versions\1.0.0\venv\Scripts\pythonw.exe"
ARGS = (
    "-m",
    "remote_ci_monitor.worker_keeper",
    "--role",
    "serve",
    "--config",
    r"C:\cfg\server.toml",
)


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


@pytest.mark.parametrize("command", [OLD_VENV, OLD_VERSIONED], ids=["flat venv", "versioned venv"])
def test_r2_h16_a_task_that_differs_only_in_the_program_under_rcms_tree_is_replaced_wm56(
    pd, command
):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(command=command)
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 0, out.lines
    assert core.task_facts(world.tasks[SERVER]).command == spec().command


def test_r2_h16_a_task_that_differs_only_in_the_arguments_is_not_replaced_wm56(pd):
    world = FakeWorld()
    other = (*ARGS[:5], r"C:\old\s.toml")
    world.tasks[SERVER] = the_task_xml(command=OLD_VENV, arguments=other)
    out = go(pd, world, request(tasks=(spec(command=OLD_VENV, replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines


def test_r2_h16_a_program_outside_rcms_tree_is_not_replaced_wm56(pd):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(command=r"C:\Users\me\AppData\Local\Temp\rcm\pythonw.exe")
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines


def test_r2_h16_both_changed_program_and_arguments_is_not_replaced_wm56(pd):
    world = FakeWorld()
    other = (*ARGS[:5], r"C:\old\s.toml")
    world.tasks[SERVER] = the_task_xml(command=OLD_VENV, arguments=other)
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines
