# ruff: noqa: F811  # 픽스처(`sec` · `pd` · `tasks`)를 가져와 인자로 받는다
"""M17 PR8 3라운드 — 준비됐다는 읽기는 실제로 적용되는 것을 본다(O2), 임시 파일은 안전한 자리에만
둔다(O3), 목록이 모자라면 믿지 않는다(O4 · O5).

모든 자리는 임시 폴더이고, 작업 스케줄러 · 방화벽 · PowerShell 은 가짜다.
"""

from __future__ import annotations

import pytest

from remote_ci_monitor import install, winnet
from test_m17_pr7_elevated import pd, sec  # noqa: F401 — 픽스처
from test_m17_pr8_round2_standby import reader, two_rules

# ── O2: 준비 확인은 ActiveStore(합쳐진 정책)에서 읽는다 ──────────────────────────────────────


def test_o2_the_active_rule_script_reads_the_effective_policy_and_the_plain_one_does_not():
    active = winnet.rule_script_get_active("rcm-mdns")
    plain = winnet.rule_script_get("rcm-mdns")
    assert "-PolicyStore ActiveStore" in active
    assert "-PolicyStore" not in plain  # 소유 확인 · 지우기는 저장소의 것을 읽는다


def test_o2_the_real_active_reader_runs_the_active_script(monkeypatch):
    seen: list[str] = []
    real = winnet.Real()
    monkeypatch.setattr(real, "_ps", lambda script: seen.append(script) or "")
    assert real.active_firewall_rule("rcm-tcp-9100") is None
    assert real.firewall_rule("rcm-tcp-9100") is None
    assert "ActiveStore" in seen[0] and "ActiveStore" not in seen[1]


def test_o2_a_rule_overridden_in_the_active_store_is_not_prepared(pd, sec, monkeypatch):
    rules = two_rules(pd, sec)
    persistent = reader(rules)
    overridden = {name: dict(rule) for name, rule in rules.items()}
    overridden["rcm-tcp-9100"]["action"] = "Block"  # 그룹 정책이 막는다
    monkeypatch.setattr(install.SYSTEM, "firewall_rule", persistent)  # 저장소에는 멀쩡하다
    monkeypatch.setattr(install.SYSTEM, "active_firewall_rule", reader(overridden), raising=False)
    with pytest.raises(OSError, match="firewall rule"):
        install.prepared_ports_live(pd.env)


def test_o2_a_rule_missing_in_the_active_store_is_not_prepared(pd, sec, monkeypatch):
    rules = two_rules(pd, sec)
    monkeypatch.setattr(install.SYSTEM, "firewall_rule", reader(rules))
    monkeypatch.setattr(install.SYSTEM, "active_firewall_rule", lambda name: None, raising=False)
    with pytest.raises(OSError, match="is gone"):
        install.prepared_ports_live(pd.env)


def test_o2_a_rule_present_in_the_active_store_is_prepared(pd, sec, monkeypatch):
    rules = two_rules(pd, sec)
    monkeypatch.setattr(install.SYSTEM, "firewall_rule", lambda name: None)  # 저장소는 안 본다
    monkeypatch.setattr(install.SYSTEM, "active_firewall_rule", reader(rules))
    assert install.prepared_ports_live(pd.env) == [9100]
