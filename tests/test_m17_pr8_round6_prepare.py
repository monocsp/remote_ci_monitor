# ruff: noqa: F811  # 픽스처(`sec` · `pd`)를 가져와 인자로 받는다
"""M17 PR8 6라운드 — 준비(`--prepare`)가 이미 있는 규칙의 로컬 주소도 본다(G8).

준비 확인(`prepared_ports_live`)이 로컬 주소가 좁혀진 규칙을 거절하는데 준비 명령이 그 규칙을
받아들여 성공이라고 하면, 다음 교체가 또 거절된다. 모든 규칙은 대역이다.
"""

from __future__ import annotations

import json

from test_m17_pr7_elevated import FakeWorld, expected_rule, go, pd, record, request, sec  # noqa: F401


def test_g8_an_existing_rule_restricted_to_a_local_address_is_a_conflict(pd, sec):
    world = FakeWorld()
    narrow = expected_rule("rcm-tcp-8787", local_address="127.0.0.1")
    world.rules["rcm-tcp-8787"] = dict(narrow)
    out = go(pd, world, request(port=8787))
    assert out.code == 1, out.lines  # 조용한 성공이 아니다
    assert "rcm-tcp-8787" in "\n".join(out.lines)
    assert world.rules["rcm-tcp-8787"] == narrow and not world.ops("firewall_remove")  # 남의 규칙
    assert "rcm-tcp-8787" not in json.dumps(record(pd).get("firewall", {}))


def test_g8_a_recorded_rule_that_was_restricted_afterwards_is_not_reported_in_place(pd, sec):
    world = FakeWorld()
    first = go(pd, world, request(port=8787))
    assert first.code == 0, first.lines
    world.rules["rcm-tcp-8787"]["local_address"] = "192.168.1.0/24"  # 밖에서 좁혔다
    again = go(pd, world, request(port=8787, run_id="d" * 32))
    assert again.code == 1, again.lines
    assert "is in place" not in "\n".join(again.lines)
    assert world.rules["rcm-tcp-8787"]["local_address"] == "192.168.1.0/24"  # 건드리지 않았다


def test_g8_an_unrestricted_existing_rule_is_still_adopted(pd, sec):
    world = FakeWorld()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    out = go(pd, world, request(port=8787))
    assert out.code == 0, out.lines
    assert "rcm-tcp-8787" in [r["name"] for r in record(pd)["firewall"]["rules"]]
