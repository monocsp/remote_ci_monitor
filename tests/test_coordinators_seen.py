"""같은 망의 다른 메인 찾기(M9 PR6) — 망 찾기 · `coordinators_seen` · 같은 신원 정지.

명세는 docs/m9-workplan.md §4.8 1 · 4 와 §5 의 PR6 행. 찾기 · hello · health 는 대역이고(실제 망에
닿지 않는다) 시간은 `srv.clock.advance()` 로만 민다.
"""

from __future__ import annotations

import pytest

from coordinators_support import OTHER, OWN_NAME, Knock, Net, found
from handover_support import HandoverServer, fake_services  # noqa: F401
from remote_ci_monitor.knock_client import KnockStop


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path, advertise=True, advertise_name=OWN_NAME)
    s.paired("build-02")
    s.net = Net()
    s.net.plug(s.app)
    yield s
    s.close()


def seen(srv: HandoverServer):
    status, body = srv.req("GET", "/api/status", token="admin")
    assert status == 200, body
    return body["coordinators_seen"]


def round_(srv: HandoverServer, *, advance: float = 60.0) -> bool:
    srv.clock.advance(advance)
    return srv.app.tick_coordinators()


def own() -> object:
    return found(OWN_NAME, ip="192.0.2.1")


def test_a_server_that_never_searched_reports_null(srv):
    assert seen(srv) is None


def test_ho131_the_server_itself_is_left_out_of_the_servers_it_saw(srv):
    srv.net.found = [own(), found("other")]
    assert srv.app.tick_coordinators()
    doc = seen(srv)
    assert doc["error"] is None and doc["checked_at"]
    assert doc["servers"] == [
        {"name": "other", "url": OTHER, "version": "0.17.0", "same_identity": False}
    ]


def test_hello_is_sent_with_the_first_paired_token_of_this_server(srv):
    srv.net.found = [found("other")]
    srv.app.tick_coordinators()
    assert srv.net.hellos == [(OTHER, srv.pair_ids["build-02"])]


def test_at_most_eight_candidates_get_a_hello(srv):
    srv.net.found = [found(f"m{i}", ip=f"192.0.2.{20 + i}") for i in range(12)]
    srv.app.tick_coordinators()
    assert len(srv.net.hellos) == 8
    assert len(seen(srv)["servers"]) == 8


def test_the_search_runs_once_a_minute_not_more(srv):
    assert srv.app.tick_coordinators() is True
    srv.clock.advance(59)
    assert srv.app.tick_coordinators() is False
    srv.clock.advance(1)
    assert srv.app.tick_coordinators() is True
    assert srv.net.searches == 2


def test_a_server_that_does_not_advertise_never_searches(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path, advertise=False)
    try:
        net = Net()
        net.plug(s.app)
        assert s.app.tick_coordinators() is False
        assert net.searches == 0
        status, body = s.req("GET", "/api/status", token="admin")
        assert body["coordinators_seen"] is None
    finally:
        s.close()


def test_a_handover_in_progress_pauses_the_search(srv):
    srv.to_copying()
    assert srv.app.tick_coordinators() is False
    assert srv.net.searches == 0


def test_ho162_a_blocked_search_reports_unknown_not_the_old_list(srv):
    srv.net.found = [found("other")]
    round_(srv)
    assert len(seen(srv)["servers"]) == 1
    srv.net.found, srv.net.error = [], "EHOSTUNREACH"
    round_(srv)
    doc = seen(srv)
    assert doc["servers"] is None and doc["error"] == "EHOSTUNREACH"


def test_a_search_that_raises_does_not_break_the_status_document(srv):
    def boom():
        raise RuntimeError("no network")

    srv.app.coord_search_fn = boom
    srv.app.tick_coordinators()
    doc = seen(srv)
    assert doc["servers"] is None and doc["error"] == "RuntimeError"


def test_a_blocked_search_logs_once_an_hour(srv):
    logs: list[str] = []
    srv.app.log = logs.append
    srv.net.error = "EHOSTUNREACH"
    for _ in range(3):
        round_(srv)
    blocked = [m for m in logs if "EHOSTUNREACH" in m]
    assert len(blocked) == 1
    srv.clock.advance(3600)
    srv.app.tick_coordinators()
    assert len([m for m in logs if "EHOSTUNREACH" in m]) == 2


def test_ho132_a_server_with_the_same_identity_pauses_this_one(srv):
    srv.net.found = [found("copy")]
    srv.net.verdicts[OTHER] = "ok"
    srv.app.tick_coordinators()
    paused = srv.store.get_paused()
    assert paused is not None and paused.by == "rcm" and paused.reason == "identity_conflict"
    status, body = srv.req("GET", "/api/status", token="admin")
    assert body["server"]["paused"]["reason"] == "identity_conflict"
    assert body["coordinators_seen"]["servers"][0]["same_identity"] is True


def test_a_pause_a_person_set_is_not_overwritten_by_the_conflict(srv):
    srv.store.set_paused("macmini-admin", srv.clock())
    srv.net.found = [found("copy")]
    srv.net.verdicts[OTHER] = "ok"
    srv.app.tick_coordinators()
    paused = srv.store.get_paused()
    assert paused.by == "macmini-admin" and paused.reason is None


def test_ho133_the_pause_stays_when_the_other_server_disappears(srv):
    srv.net.found = [found("copy")]
    srv.net.verdicts[OTHER] = "ok"
    srv.app.tick_coordinators()
    srv.net.found = []
    for _ in range(4):
        round_(srv)
    paused = srv.store.get_paused()
    assert paused is not None and paused.reason == "identity_conflict"
    assert [s for s in seen(srv)["servers"] if s["same_identity"]] == []


def test_the_conflicting_server_is_gone_only_after_three_misses(srv):
    srv.net.found = [found("copy")]
    srv.net.verdicts[OTHER] = "ok"
    srv.app.tick_coordinators()
    srv.net.found = []
    round_(srv)
    round_(srv)
    assert [s["same_identity"] for s in seen(srv)["servers"]] == [True]
    round_(srv)
    assert seen(srv)["servers"] == []


def test_a_server_that_never_pauses_is_not_resumed_by_the_search(srv):
    srv.net.found = []
    for _ in range(4):
        round_(srv)
    assert srv.store.get_paused() is None


def seal_done(srv: HandoverServer) -> None:
    """이 서버가 live 가 된 새 메인이라고 적어 둔다 — `handover_done` 행."""
    with srv.store.handover_tx() as tx:
        tx.put_done({"id": "h1", "from_url": OTHER, "at": "2026-12-08T00:00:00Z"})


@pytest.mark.parametrize("state", ["sealed", "retired"])
def test_ho172_ho181_the_old_coordinator_still_handing_over_is_not_a_conflict(srv, state):
    seal_done(srv)
    srv.net.found = [found("old")]
    srv.net.verdicts[OTHER] = "ok"
    srv.net.healths[OTHER] = {"handover": {"state": state, "id": "h1"}}
    srv.app.tick_coordinators()
    assert srv.store.get_paused() is None
    assert srv.net.health_calls == [OTHER]


@pytest.mark.parametrize(
    "health",
    [
        None,
        {"handover": None},
        {"handover": {"state": "sealed", "id": "other-id"}},
        {"handover": {"state": "pending", "id": "h1"}},
        {"handover": {"state": "merging", "id": "h1"}},
        "garbage",
    ],
)
def test_an_unreadable_or_different_health_is_still_a_conflict(srv, health):
    seal_done(srv)
    srv.net.found = [found("old")]
    srv.net.verdicts[OTHER] = "ok"
    srv.net.healths[OTHER] = health
    srv.app.tick_coordinators()
    paused = srv.store.get_paused()
    assert paused is not None and paused.reason == "identity_conflict"


def test_without_a_handover_done_the_health_is_not_even_asked(srv):
    srv.net.found = [found("old")]
    srv.net.verdicts[OTHER] = "ok"
    srv.net.healths[OTHER] = {"handover": {"state": "sealed", "id": "h1"}}
    srv.app.tick_coordinators()
    assert srv.net.health_calls == []
    assert srv.store.get_paused() is not None


def test_a_server_without_paired_tokens_lists_others_but_proves_nothing(
    tmp_path,
    fake_services,  # noqa: F811
):
    s = HandoverServer(tmp_path, advertise=True, advertise_name=OWN_NAME)
    try:
        net = Net()
        net.plug(s.app)
        knock = Knock()  # 빈 메인은 스스로 노크한다 — 대역이 받는다
        # 노크가 승인되면 자동 합치기가 끝까지 가서 은퇴한다(PR8 부터 은퇴 행을 쓴다).
        # 이 시험은 목록만 보므로 노크가 승인 없이 끝나게 한다.
        knock.fail = KnockStop("no coordinator connected this machine")
        s.app.coord_knock_fn = knock
        s.app.merge_autorun = False
        net.found = [found("other")]
        s.app.tick_coordinators()
        assert net.hellos == []
        status, body = s.req("GET", "/api/status", token="admin")
        assert body["coordinators_seen"]["servers"][0]["same_identity"] is False
    finally:
        s.close()


def test_review1_low5_its_own_responder_under_another_name_is_not_a_copy(srv, monkeypatch):
    from remote_ci_monitor import coordinators

    monkeypatch.setattr(coordinators, "local_ipv4s", lambda: ["192.0.2.77"])
    port = srv.app.config.server.port
    me = found("renamed", ip="192.0.2.77", port=port)
    srv.net.found = [me]
    srv.net.verdicts[me.address] = "ok"  # 자기 hello 는 자기 신원을 증명한다
    round_(srv)
    assert seen(srv)["servers"] == []
    assert srv.store.get_paused() is None
