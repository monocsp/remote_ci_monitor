"""M17 PR8 2라운드 — 첫 메인 판정이 조회끼리 모순되면 믿지 않는다(R15 · R16).

바깥 세계는 가짜이고 모든 자리는 임시 폴더다. 진짜 작업 스케줄러 · 방화벽 · 네트워크에는 닿지
않는다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from remote_ci_monitor import setup
from remote_ci_monitor.core import setup as core
from test_m17_pr7_setup import home  # noqa: F401 — 격리 픽스처
from test_m17_pr8_first_main import LAN, TAILSCALE, WSL, fw, view, with_interface

pytestmark = pytest.mark.usefixtures("home")

INVENTORY = [(2, LAN), (27, WSL), (8, TAILSCALE)]
QUERIED = (LAN, WSL, TAILSCALE)


def why(doc: Any, **kw: Any) -> str:
    """믿을 수 없는 까닭을 한 글로 — 읽지 못해 `ValueError` 면 그 글이다. 믿으면 빈 글이다."""
    kw.setdefault("inventory", INVENTORY)
    try:
        got = core.windows_main_verdict(
            core.parse_network_view(json.dumps(doc, ensure_ascii=False)), QUERIED, (), **kw
        )
    except ValueError as e:
        return str(e)
    return "; ".join(got.reasons)


# ── R15: 조회끼리 어긋나면 모른다 ─────────────────────────────────────────────


def test_r15_an_adapter_the_discovery_calls_active_but_powershell_calls_down_is_unsure():
    assert why(view()) == ""
    doc = with_interface(view(), "Wi-Fi", up=False)  # 찾기는 활성이라는데 PowerShell 은 내려갔다
    assert "is down in the network view" in why(doc)


def test_r15_a_category_without_a_matching_profile_count_is_unsure():
    # 범주는 있는데 프로필이 없다
    assert "profile count" in why(with_interface(view(), "Wi-Fi", profile_count=0))
    # 프로필이 하나인데 범주가 없다
    assert "profile count" in why(with_interface(view(), "Wi-Fi", category=None, profile_count=1))


def test_r15_two_firewall_rows_for_the_same_profile_are_unsure_not_last_wins():
    doc = view(
        firewall=[fw("Domain"), fw("Private", unicast=2), fw("Private", unicast=0), fw("Public")]
    )
    assert "more than one row" in why(doc)
    assert "more than one row" in why(
        view(firewall=[fw("Domain"), fw("Private"), fw("Private"), fw("Public")])
    )


def test_r15_a_missing_firewall_state_is_not_read_as_off():
    doc = view(firewall=[fw("Domain"), fw("Private", enabled=None), fw("Public")])
    assert "firewall state" in why(doc)  # 읽지 못한 값은 「꺼짐」이 아니다


def test_r15_the_script_keeps_a_missing_firewall_value_empty_instead_of_casting_it_to_zero():
    script = setup.NETWORK_VIEW_SCRIPT
    assert "enabled = [int]$_.Enabled" not in script
    assert "$null -eq $_.Enabled" in script


# ── R16: 작업 목록은 모든 실행 동작을 보고 반쯤 읽은 목록은 읽지 못한 것이다 ──────────────────


def keeper_xml(label: str = "rcm-worker", *, other_first: bool = False) -> str:
    raw = core.task_xml(
        command=r"C:\Tools\v\Scripts\pythonw.exe",
        arguments=core.keeper_arguments(r"C:\cfg\worker.toml", "worker"),
        user="S-1-5-21-1-2-3-1001",
        label=label,
        role="worker",
    ).decode("utf-16")
    inner = raw.split("?>", 1)[1].strip()
    named = inner.replace("<RegistrationInfo>", f"<RegistrationInfo><URI>\\{label}</URI>")
    if other_first:
        other = (
            r"<Exec><Command>C:\Windows\notepad.exe</Command>"
            "<Arguments>notes.txt</Arguments></Exec>"
        )
        named = named.replace('<Actions Context="Author">', '<Actions Context="Author">' + other)
    return named


def test_r16_a_keeper_that_is_the_second_action_of_a_task_is_still_in_the_inventory():
    (one,) = setup.parse_task_inventory(keeper_xml(other_first=True))
    assert (one.label, one.role, one.config) == ("rcm-worker", "worker", r"C:\cfg\worker.toml")


def test_r16_a_truncated_list_after_a_complete_unrelated_task_is_unreadable_not_empty():
    unrelated = keeper_xml("other").replace("remote_ci_monitor.worker_keeper", "other_tool")
    cut = keeper_xml("rcm-worker")
    cut = cut[: len(cut) // 2]  # 둘째 작업이 반쯤에서 끊겼다
    with pytest.raises(ValueError):
        setup.parse_task_inventory(unrelated + "\n" + cut)


def test_r16_text_after_the_last_complete_task_that_looks_like_a_keeper_is_unreadable():
    tail = "<Task version='1.4'><Actions><Exec><Arguments>-m remote_ci_monitor.worker_keeper"
    with pytest.raises(ValueError):
        setup.parse_task_inventory(keeper_xml("rcm-worker") + tail)


def test_r16_two_complete_tasks_one_foreign_are_still_read_as_before():
    foreign = keeper_xml("other").replace("remote_ci_monitor.worker_keeper", "other_tool")
    (one,) = setup.parse_task_inventory(keeper_xml("rcm-worker") + "\n" + foreign)
    assert one.label == "rcm-worker"
