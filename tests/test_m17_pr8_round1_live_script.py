"""M17 PR8 1라운드 E2 — 실기 대본의 WM46 이 진짜 결정을 읽기만 하며 그대로 돌리는지.

대본(`scripts/acceptance/m17_pr8_live.sh`)의 파이썬 조각을 꺼내 가짜 세계에서 돌린다. 진짜 망 ·
작업 스케줄러 · 찾기에는 닿지 않고, 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import setup
from test_m17_pr7_setup import home  # noqa: F401 — 격리 픽스처
from test_m17_pr8_first_main import first_world, view, with_interface
from test_setup_pick_m8 import found

pytestmark = pytest.mark.usefixtures("home")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "acceptance" / "m17_pr8_live.sh"


def snippet() -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    got = re.search(r"<<'PYEOF'\n(.*?)\nPYEOF\n", text, re.S)
    assert got is not None
    return got.group(1)


def decide(tmp_path, capsys, monkeypatch, doc: Any, *, port: str | None, **kw) -> dict[str, Any]:
    win = first_world(tmp_path, doc, **kw)
    monkeypatch.setattr(setup, "World", lambda: win.world)
    if port is None:
        monkeypatch.delenv("M17_PORT", raising=False)
    else:
        monkeypatch.setenv("M17_PORT", port)
    exec(compile(snippet(), str(SCRIPT), "exec"), {"__name__": "live"})  # noqa: S102
    return json.loads(capsys.readouterr().out)


def test_e2_a_clean_pc_with_a_free_test_port_is_the_main(tmp_path, capsys, monkeypatch):
    got = decide(tmp_path, capsys, monkeypatch, view(), port="18946")
    assert got["how"] == "main" and got["why_not_main"] is None and got["port_free"] is True


def test_e2_without_a_test_port_the_port_row_is_not_established(tmp_path, capsys, monkeypatch):
    got = decide(tmp_path, capsys, monkeypatch, view(), port=None)
    assert got["how"] == "main" and got["port_free"] is None  # 대본은 UNKNOWN 을 찍는다


def test_e2_a_port_held_is_not_free(tmp_path, capsys, monkeypatch):
    def held(host, port):
        return True

    got = decide(tmp_path, capsys, monkeypatch, view(), port="18946", port_in_use=held)
    assert got["port_free"] is False


def test_e2_a_public_network_is_unsure_with_its_reasons(tmp_path, capsys, monkeypatch):
    doc = with_interface(view(), "Wi-Fi", category=0)
    got = decide(tmp_path, capsys, monkeypatch, doc, port="18946")
    assert got["unsure"] is True and got["reasons"] and got["how"] == "ask"


def test_e2_another_main_on_the_network_is_found(tmp_path, capsys, monkeypatch):
    got = decide(
        tmp_path,
        capsys,
        monkeypatch,
        view(),
        port="18946",
        found_result=found("http://192.0.2.77:8787"),
    )
    assert got["how"] == "found"


def test_e2_a_registered_rcm_task_keeps_it_from_becoming_the_main(tmp_path, capsys, monkeypatch):
    task = setup.WindowsTask(label="com.remote-ci-monitor.worker", role="worker", config="x")
    got = decide(tmp_path, capsys, monkeypatch, view(), port="18946", windows_tasks=lambda: [task])
    assert got["why_not_main"] and "rcm task" in got["why_not_main"][0]


def test_e2_the_script_never_uses_the_production_port_or_the_old_verdict_call():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "_windows_verdict(world)" not in text  # 찾기 결과 없이 판정만 부르던 옛 길
    assert "must not be the production port 8787" in text
    assert "--prepare main" in text and "--prepare worker" in text
    assert "target_windows_not_prepared" in text and "handover_not_prepared" in text
    assert "Search" not in snippet()  # 가짜를 쓰지 않는다 — 진짜 찾기를 부른다
