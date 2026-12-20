"""M17 PR7 라운드 8 — 풀지 못한 망 의도는 어느 길로도 「바꿈」으로 오르지 않는다
(`docs/m17-workplan.md` §4.5, 라운드 8 리뷰 R8-1).

뿌리: 라운드 7 은 되돌리기에서만 「지금 Private 이다」를 바꾼 증거로 치지 않게 했는데, 보통의
setup(`settle_intent` 의 보통 길과 `network()` 의 이미 Private 인 길)은 같은 읽기를 바꿈으로 올렸다.
사용자가 따로 Private 으로 바꾼 망이 그 뒤의 되돌리기에서 Public 으로 돌아간다. 바꿈으로 오르는 것은
이번 실행이 직접 확인한 `set_private` 하나뿐이다. 바깥 세계는 `FakeWorld` 의 가짜다.
"""

from __future__ import annotations

import pytest

from m17_pr7_support import make_pd, make_sec
from test_m17_pr7_elevated import (
    SSID,
    change,
    go,
    profile,
    recorded_state,
    request,
    revert_request,
    spec,
)
from test_m17_pr7_round4 import profiles_of, text_of
from test_m17_pr7_round5 import World5, intent_entry
from test_m17_pr7_round7 import withdrawal_that_fails


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


def private_world() -> World5:
    world = World5()
    world.profile_list = [profile(name=SSID, category="Private")]
    return world


def test_r8a_an_ordinary_setup_keeps_an_intent_it_reads_as_private_and_says_so(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = private_world()
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0, text_of(out)
    assert [e["state"] for e in profiles_of(pd)] == ["intent"]
    assert not world.ops("set_category")
    assert not any("network" in c for c in out.changed), out.changed
    assert "was kept" in text_of(out) and SSID in text_of(out), text_of(out)


def test_r8a_a_request_for_a_network_with_an_unresolved_intent_does_not_promote_it(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = private_world()
    out = go(pd, world, request(network=(change(),)))
    assert [e["state"] for e in profiles_of(pd)] == ["intent"], text_of(out)
    assert not world.ops("set_category")
    assert not any("network" in c for c in out.changed), out.changed
    assert "earlier" in text_of(out) and "kept" in text_of(out), text_of(out)


def test_r8a_the_whole_chain_never_turns_a_private_network_public(pd, sec):
    # 풀지 못한 철회 → 사용자가 Private 으로 바꿈 → 보통의 setup → 되돌리기
    world, first = withdrawal_that_fails(pd)
    assert first.code == 1
    world.profile_list[0]["category"] = "Private"
    before = len(world.ops("set_category"))
    ordinary = go(pd, world, request(tasks=(spec(),), run_id="a" * 32))
    assert [e["state"] for e in profiles_of(pd)] == ["intent"], text_of(ordinary)
    revert = go(pd, world, revert_request(run_id="b" * 32))
    assert revert.code == 1, text_of(revert)
    assert world.profile_list[0]["category"] == "Private", "the revert changed the network"
    assert [e["state"] for e in profiles_of(pd)] == ["intent"]
    assert len(world.ops("set_category")) == before


def test_r8a_an_intent_read_as_public_is_still_dropped_by_an_ordinary_setup(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.profile_list = [profile(name=SSID, category="Public")]
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0 and not profiles_of(pd), text_of(out)


def test_r8a_only_this_runs_own_confirmed_set_private_is_a_change(pd, sec):
    world = World5()
    world.profile_list = [profile(name=SSID, category="Public")]
    out = go(pd, world, request(network=(change(),)))
    assert [e["state"] for e in profiles_of(pd)] == ["changed"], text_of(out)
    assert any("network" in c for c in out.changed)
