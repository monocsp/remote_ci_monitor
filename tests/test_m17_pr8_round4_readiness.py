# ruff: noqa: F811  # 픽스처(`sec` · `pd`)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 준비 확인은 규칙의 로컬 주소도 제한 없음(`Any`)이어야 한다(M-d).

원격 주소만 보면 로컬 주소를 루프백 따위로 좁힌 규칙이 준비된 것으로 읽혀, 옛 메인이 닿지 못하는
채 확인이 멈춘다. 실제 방화벽에 닿지 않는다.
"""

from __future__ import annotations

import pytest

from remote_ci_monitor import elevated, install, winnet
from test_m17_pr7_elevated import expected_rule, pd, request, sec  # noqa: F401
from test_m17_pr8_round2_standby import reader, two_rules


def test_md_the_rule_scripts_read_the_local_address_too():
    assert "local_address" in winnet.rule_script_get_active("rcm-tcp-9100")
    assert "LocalAddress" in winnet.rule_script_get("rcm-tcp-9100")


@pytest.mark.parametrize("narrow", ["127.0.0.1", "192.168.1.0/24", "LocalSubnet", ""])
def test_md_a_rule_restricted_to_another_local_address_is_not_prepared(pd, sec, narrow):
    rules = two_rules(pd, sec)
    rules["rcm-tcp-9100"]["local_address"] = narrow
    with pytest.raises(OSError, match="firewall rule"):
        install.prepared_ports_live(pd.env, read_rule=reader(rules))


def test_md_a_rule_whose_local_address_was_not_read_is_not_prepared(pd, sec):
    rules = two_rules(pd, sec)
    del rules["rcm-mdns"]["local_address"]  # 읽지 못했다 — 준비됐다고 하지 않는다
    with pytest.raises(OSError, match="firewall rule"):
        install.prepared_ports_live(pd.env, read_rule=reader(rules))


def test_md_an_unrestricted_local_address_is_prepared(pd, sec):
    rules = two_rules(pd, sec)
    assert all(rule["local_address"] == "Any" for rule in rules.values())
    assert install.prepared_ports_live(pd.env, read_rule=reader(rules)) == [9100]


def test_md_the_persistent_comparison_of_the_administrator_step_is_unchanged():
    rule = expected_rule("rcm-tcp-9100", local_address="127.0.0.1")
    assert elevated.rule_differences("rcm-tcp-9100", rule) == []  # 승격된 쪽의 비교는 그대로다
    assert elevated.rule_differences("rcm-tcp-9100", rule, local_address=True) == ["local_address"]
