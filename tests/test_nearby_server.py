"""M5w PR3 서버 — 근처 기기 목록 · 검색 · 조회자(docs/m5w-workplan.md §4.4 · §4.7 · §7).

서버는 in-process HTTP(`test_pairing_server.PairServer`, 주입 시계)다. 검색은 PR1 의
`search_knocks` 를 가짜 소켓(`test_mdns_knock.FakeSock`)으로 돌린다. 진짜 망에서
`_rcm-knock._tcp` 를 찾거나 `_rcm._tcp` 를 광고하지 않는다(이 맥에는 운영 서버가 돈다). 조회자는
서버 응답기를 띄우지 않고 `handle` 만 부른다. 직접 신청은 시험용 기기(`test_knock_server.Device`)가
와이어대로 보낸다. 시계는 손으로 민다.
"""

from __future__ import annotations

import base64
import dataclasses
import errno
import json
import sys
import threading
from typing import Any

import pytest

from remote_ci_monitor.core.knock import knock_instance_label, knock_txt
from remote_ci_monitor.core.mdns import (
    MDNS_PORT,
    SERVICE,
    TYPE_A,
    TYPE_PTR,
    TYPE_TXT,
    _header,
    _rr,
    encode_knock_response,
    encode_name,
    encode_query,
    encode_response,
    knock_goodbye,
    knock_instance_name,
    txt_rdata,
)
from remote_ci_monitor.core.status import iso
from remote_ci_monitor.mdns import LOCAL_NETWORK_HINT, search_knocks
from test_knock_server import WAITING, Device, knock, opened_knock, windows
from test_mdns_knock import FakeClock, FakeSock
from test_pairing_server import PairServer

SELF_IP = "192.0.2.200"


# ── 도우미 ──────────────────────────────────────────────────────────────────


def answer(dev: Device, *, name: str | None = None, goodbye: bool = False) -> bytes:
    """기기의 knock 응답 패킷(PTR + TXT) — PR1 의 인코더 그대로."""
    txt = knock_txt(
        dev.knock_id,
        host_name=name or dev.host_name,
        os_name=dev.os_name,
        version=dev.version,
        role=dev.role,
    )
    inst = knock_instance_name(knock_instance_label(dev.host_name, dev.knock_id))
    return knock_goodbye(inst, txt) if goodbye else encode_knock_response(inst, txt)


def other_service_answer(service: str, dev: Device) -> bytes:
    """knock 꼴 TXT 를 실었지만 서비스 이름이 다른 답(`_http._tcp` 등)."""
    inst = f"box-{dev.short}.{service}"
    txt = knock_txt(dev.knock_id, host_name="box", os_name="macos", version="1.0", role="worker")
    answers = [
        _rr(service, TYPE_PTR, 4500, encode_name(inst), flush=False),
        _rr(inst, TYPE_TXT, 120, txt_rdata(txt), flush=True),
    ]
    return _header(True, 0, len(answers)) + b"".join(answers)


class GateSock(FakeSock):
    """`gate` 가 열릴 때까지 받지 않는 가짜 소켓 — 검색이 도는 동안 다른 요청을 본다."""

    def __init__(self, gate: threading.Event, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.gate = gate

    def recvfrom(self, bufsize: int) -> tuple[bytes, tuple[str, int]]:
        assert self.gate.wait(30)
        return super().recvfrom(bufsize)


def use_packets(
    ps: PairServer,
    packets: list[tuple[bytes, tuple[str, int]]],
    *,
    gate: threading.Event | None = None,
    send_error: OSError | None = None,
) -> list[int]:
    """다음 검색이 이 패킷들을 받게 한다. 돌려준 목록에 검색이 연 소켓 수가 쌓인다."""
    made: list[int] = []

    def run() -> Any:
        clock = FakeClock()
        if gate is None:
            sock = FakeSock(list(packets), clock, send_error=send_error)
        else:
            sock = GateSock(gate, list(packets), clock, send_error=send_error)
        made.append(1)
        return search_knocks(3.0, 128, sock_factory=lambda: sock, clock=clock)

    ps.app.nearby_search_fn = run
    return made


def start_search(ps: PairServer) -> dict:
    status, doc = ps.req("POST", "/pair/nearby/search", token="admin", json_body={})
    assert status == 202, (status, doc)
    return doc


def search(ps: PairServer, packets: list[tuple[bytes, tuple[str, int]]], **kw: Any) -> dict:
    use_packets(ps, packets, **kw)
    start_search(ps)
    assert ps.app.nearby_search.wait(30)
    return nearby(ps)


def nearby(ps: PairServer) -> dict:
    status, doc = ps.req("GET", "/pair/nearby", token="admin")
    assert status == 200, (status, doc)
    return doc


def devices(ps: PairServer) -> dict[str, dict]:
    return {d["id"]: d for d in nearby(ps)["devices"]}


def at(addr: str) -> tuple[str, int]:
    return (addr, MDNS_PORT)


def server_responder(ps: PairServer):
    r = ps.app._make_responder("macmini", "macmini")
    r.ips_fn = lambda: [SELF_IP]
    r.route_fn = lambda _ip: None
    return r


@pytest.fixture
def ps(tmp_path):
    s = PairServer(tmp_path)
    s.app.pair_ips_fn = lambda: [SELF_IP]
    yield s
    s.close()


# ── 찾기 ────────────────────────────────────────────────────────────────────


def test_lf1_knocks_and_searches_never_open_a_window_or_mint_a_token(ps):
    tokens = len(ps.store.list_tokens())
    for _ in range(3):
        strangers = [Device(f"fake-{i}") for i in range(5)]
        search(ps, [(answer(d), at(f"192.0.2.{i + 1}")) for i, d in enumerate(strangers)])
        for d in strangers:
            assert knock(ps, d) == (200, WAITING)
        ps.clock.advance(10)
    assert [w for w in windows(ps) if w["state"] == "open"] == []
    assert len(ps.store.list_tokens()) == tokens


def test_lf15_one_waiting_machine_seen_over_mdns_fills_its_row(ps):
    dev = Device("mac-mini", os_name="linux", version="0.15.0", role="client")
    doc = search(ps, [(answer(dev), at("192.0.2.31"))])
    assert doc["search"]["ok"] is True and doc["search"]["found"] == 1
    row = devices(ps)[dev.knock_id]
    assert (row["name"], row["addrs"], row["os"], row["version"], row["role"]) == (
        "mac-mini",
        ["192.0.2.31"],
        "linux",
        "0.15.0",
        "client",
    )
    assert row["short"] == dev.short and row["via"] == ["mdns"]
    assert row["changed_since_first"] == [] and row["window"] is None


def test_lf16_two_addresses_and_a_direct_knock_make_one_row(ps):
    dev = Device()
    search(ps, [(answer(dev), at("192.0.2.31")), (answer(dev), at("192.0.2.32"))])
    assert knock(ps, dev, addr="192.0.2.32") == (200, WAITING)
    rows = nearby(ps)["devices"]
    assert len(rows) == 1
    assert rows[0]["addrs"] == ["192.0.2.31", "192.0.2.32"]
    assert rows[0]["via"] == ["mdns", "direct"]


def test_lf17_a_silent_machine_goes_stale_after_10_s_and_away_after_120_s(ps):
    dev = Device()
    search(ps, [(answer(dev), at("192.0.2.31"))])
    assert devices(ps)[dev.knock_id]["stale"] is False
    ps.clock.advance(11)
    assert devices(ps)[dev.knock_id]["stale"] is True
    ps.clock.advance(109)
    assert devices(ps)[dev.knock_id]["stale"] is True
    ps.clock.advance(1)
    assert dev.knock_id not in devices(ps)


def test_lf17_b_row_ages_follow_the_monotonic_clock_when_the_wall_clock_jumps(ps):
    """행의 낡음(10초) · 지움(120초)은 단조 시계로 센다(P5 GAP). 벽시계가 한 시간 뒤로 가도
    조용한 행은 낡고 지워지며, 한 시간 앞으로 가도 방금 신청한 행은 그대로다. 화면의
    `first_seen` · `last_seen` 은 벽시계 시각 그대로다."""
    back, ahead = Device("back-box"), Device("ahead-box")
    assert knock(ps, back, addr="192.0.2.41") == (200, WAITING)
    ps.clock.jump(-3600)  # 벽시계만 한 시간 뒤로
    ps.clock.advance(11)
    assert devices(ps)[back.knock_id]["stale"] is True
    ps.clock.advance(110)
    assert back.knock_id not in devices(ps)

    first = ps.clock()
    assert knock(ps, ahead, addr="192.0.2.42") == (200, WAITING)
    ps.clock.jump(3600)  # 벽시계만 한 시간 앞으로
    row = devices(ps)[ahead.knock_id]
    assert row["stale"] is False
    ps.clock.advance(5)
    assert knock(ps, ahead, addr="192.0.2.42") == (200, WAITING)
    row = devices(ps)[ahead.knock_id]
    assert (row["first_seen"], row["last_seen"]) == (iso(first), iso(ps.clock()))
    ps.clock.advance(11)
    assert devices(ps)[ahead.knock_id]["stale"] is True


def test_lf12_a_refused_search_is_a_failure_never_zero_machines(ps, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    doc = search(ps, [], send_error=OSError(errno.EHOSTUNREACH, "No route to host"))
    s = doc["search"]
    assert (s["ok"], s["error"], s["found"], s["running"]) == (False, "EHOSTUNREACH", None, False)
    assert s["hint"] == LOCAL_NETWORK_HINT


def test_lf12_b_a_search_that_fails_after_answers_keeps_their_rows_and_reports_failure(ps):
    """답 몇 개를 모은 뒤 실패한 검색: 모은 답은 진짜라 행으로 남고, 상태는 실패다
    (`ok` false · `found` null — 「찾은 기기 n대」 로 읽히지 않는다, fail-open 금지)."""
    early, late = Device("early-one"), Device("early-two")

    def refused_after_answers() -> Any:
        # 답 둘을 받은 뒤 같은 망 송신이 거절됐다(macOS Local Network) — 검색 결과의 꼴 그대로
        clock = FakeClock()
        packets = [(answer(early), at("192.0.2.61")), (answer(late), at("192.0.2.62"))]
        got = search_knocks(3.0, 128, sock_factory=lambda: FakeSock(packets, clock), clock=clock)
        assert len(got.found) == 2
        return dataclasses.replace(got, error="EHOSTUNREACH")

    ps.app.nearby_search_fn = refused_after_answers
    start_search(ps)
    assert ps.app.nearby_search.wait(30)
    doc = nearby(ps)
    s = doc["search"]
    assert (s["ok"], s["error"], s["found"], s["running"]) == (False, "EHOSTUNREACH", None, False)
    assert {early.knock_id, late.knock_id} <= {d["id"] for d in doc["devices"]}

    # 받다가 소켓이 실패한 검색(PR1 의 `recv_error` 길)도 같다
    third = Device("third-one")
    packets = [(answer(third), at("192.0.2.63"))]

    def failed_while_receiving() -> Any:
        clock = FakeClock()
        sock = FakeSock(
            list(packets), clock, recv_error=OSError(errno.EHOSTUNREACH, "No route to host")
        )
        return search_knocks(3.0, 128, sock_factory=lambda: sock, clock=clock)

    ps.app.nearby_search_fn = failed_while_receiving
    start_search(ps)
    assert ps.app.nearby_search.wait(30)
    doc = nearby(ps)
    s = doc["search"]
    assert (s["ok"], s["error"], s["found"]) == (False, "EHOSTUNREACH", None)
    assert third.knock_id in {d["id"] for d in doc["devices"]}


class _NoThread(threading.Thread):
    """`start` 가 언제나 실패하는 스레드 — 스레드를 더 못 만드는 서버를 흉내 낸다."""

    def start(self) -> None:
        raise RuntimeError("can't start new thread")


def test_lf12_c_a_search_whose_thread_fails_to_start_or_raises_is_a_failure(ps, monkeypatch):
    """검색 스레드를 못 띄우거나 검색 함수가 예외를 내도 상태는 `running` false · `ok` false 로
    끝나고 0대로 그리지 않는다. 다음 「검색」은 새로 시작한다(P5 GAP, 결정 406)."""
    made = use_packets(ps, [])
    with monkeypatch.context() as m:
        # 이 블록 안에서는 HTTP 요청을 보내지 않는다 — 서버의 요청 스레드도 못 뜬다
        m.setattr(threading, "Thread", _NoThread)
        doc = ps.app.nearby_search_start()["search"]
    expect = (False, False, "RuntimeError", None)
    assert (doc["running"], doc["ok"], doc["error"], doc["found"]) == expect, doc
    assert made == []
    s = nearby(ps)["search"]
    assert (s["running"], s["ok"], s["error"], s["found"]) == expect, s

    start_search(ps)
    assert ps.app.nearby_search.wait(30)
    s = nearby(ps)["search"]
    assert (s["running"], s["ok"], s["error"], s["found"]) == (False, True, None, 0), s
    assert made == [1]

    def broken() -> Any:
        raise ValueError("broken search")

    ps.app.nearby_search_fn = broken
    start_search(ps)
    assert ps.app.nearby_search.wait(30)
    s = nearby(ps)["search"]
    assert (s["running"], s["ok"], s["error"], s["found"]) == (False, False, "ValueError", None)

    made = use_packets(ps, [])
    doc = start_search(ps)["search"]
    # 새 검색이다 — 지난 실패를 물려받지 않는다(start 는 잠금 안에서 이 문서를 만든다)
    assert (doc["running"], doc["ok"], doc["error"]) == (True, None, None), doc
    assert ps.app.nearby_search.wait(30)
    s = nearby(ps)["search"]
    assert (s["running"], s["ok"], s["error"], s["found"]) == (False, True, None, 0), s
    assert made == [1]


def test_lf14_a_flood_of_500_answers_keeps_32_rows_and_counts_468(ps):
    flood = [Device(f"box{i}") for i in range(500)]
    packets = [(answer(d), at(f"10.0.{i // 250}.{i % 250 + 1}")) for i, d in enumerate(flood)]
    gate = threading.Event()
    use_packets(ps, packets, gate=gate)
    start_search(ps)
    try:
        assert ps.req("GET", "/api/health")[0] == 200
    finally:
        gate.set()
    assert ps.app.nearby_search.wait(30)
    doc = nearby(ps)
    assert len(doc["devices"]) == 32
    assert doc["devices_truncated"] == 468
    assert doc["search"]["found"] == 128


def test_lf45_broken_answers_do_not_break_the_search(ps):
    dev = Device()
    loop = _header(True, 0, 1) + b"\xc0\x0c" + b"\x00\x0c\x00\x01\x00\x00\x00\x78\x00\x02\xc0\x0c"
    packets = [
        (b"garbage", at("192.0.2.1")),
        (answer(dev)[:30], at("192.0.2.2")),
        (loop, at("192.0.2.3")),
        (b"\x00" * 600, at("192.0.2.4")),
        (answer(dev), at("192.0.2.5")),
    ]
    doc = search(ps, packets)
    assert doc["search"]["ok"] is True and doc["search"]["error"] is None
    assert [d["id"] for d in doc["devices"]] == [dev.knock_id]
    assert ps.req("GET", "/api/health")[0] == 200


def test_lf50_twenty_searches_at_once_run_one_query_batch(ps):
    gate = threading.Event()
    made = use_packets(ps, [], gate=gate)
    results: list[int] = []
    lock = threading.Lock()

    def one() -> None:
        status, _ = ps.req("POST", "/pair/nearby/search", token="admin", json_body={})
        with lock:
            results.append(status)

    threads = [threading.Thread(target=one) for _ in range(20)]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        assert results == [202] * 20
        assert ps.req("GET", "/api/health")[0] == 200
        assert nearby(ps)["search"]["running"] is True
    finally:
        gate.set()
    assert ps.app.nearby_search.wait(30)
    assert made == [1]


def test_a_search_takes_an_empty_body_and_refuses_a_broken_one(ps):
    """§4.4 「검색」: 본문은 1 KiB 이하이고 비어도 된다. 웹은 본문 없이 보낼 수 있다."""
    use_packets(ps, [])
    for body in (None, b""):
        status, _, payload = ps.req(
            "POST", "/pair/nearby/search", token="admin", body=body, raw=True
        )
        assert status == 202, payload
        assert ps.app.nearby_search.wait(30)
    status, doc = ps.req("POST", "/pair/nearby/search", token="admin", body=b"{nope")
    assert (status, doc["code"]) == (400, "bad_pair_admin_request")


def test_lf76_a_goodbye_removes_a_row_seen_only_over_mdns(ps):
    dev = Device()
    search(ps, [(answer(dev), at("192.0.2.31"))])
    assert dev.knock_id in devices(ps)
    search(ps, [(answer(dev, goodbye=True), at("192.0.2.31"))])
    assert dev.knock_id not in devices(ps)


def test_lf83_other_services_and_coordinators_are_not_machines(ps):
    a, b = Device("airplay"), Device("web")
    coordinator = encode_response(
        "macmini._rcm._tcp.local.",
        "macmini.local.",
        8787,
        ["192.0.2.10"],
        {"v": "0.14.2", "name": "macmini", "lanes": "2"},
    )
    packets = [
        (other_service_answer("_airplay._tcp.local.", a), at("192.0.2.40")),
        (other_service_answer("_http._tcp.local.", b), at("192.0.2.41")),
        (coordinator, at("192.0.2.10")),
    ]
    doc = search(ps, packets)
    assert doc["search"]["ok"] is True
    assert doc["devices"] == []


def test_lf89_mdns_never_rewrites_or_removes_a_directly_confirmed_row(ps):
    dev = Device("mac-mini")
    assert knock(ps, dev, addr="192.0.2.10") == (200, WAITING)
    before = devices(ps)[dev.knock_id]
    search(ps, [(answer(dev, name="evil-name"), at("192.0.2.99"))])
    row = devices(ps)[dev.knock_id]
    assert (row["name"], row["os"], row["addrs"], row["via"], row["last_seen"]) == (
        before["name"],
        before["os"],
        before["addrs"],
        before["via"],
        before["last_seen"],
    )
    search(ps, [(answer(dev, goodbye=True), at("192.0.2.99"))])
    assert dev.knock_id in devices(ps)


def test_lf40_a_name_that_is_already_a_token_is_marked(ps):
    ps.store.add_token("mac-mini", admin=False, now=ps.clock())
    taken, free = Device("mac-mini"), Device("fresh-box")
    for d in (taken, free):
        assert knock(ps, d)[1] == WAITING
    rows = devices(ps)
    assert rows[taken.knock_id]["name_taken"] is True
    assert rows[free.knock_id]["name_taken"] is False


def test_lf27_status_machines_and_the_txt_carry_nothing_new(ps):
    def status_doc() -> dict:
        return ps.req("GET", "/api/status", token="admin")[1]

    keys_before = set(status_doc())
    dev = Device()
    search(ps, [(answer(dev), at("192.0.2.31"))])
    assert knock(ps, dev)[1] == WAITING
    opened_knock(ps, dev)
    server_responder(ps).handle(encode_query([(SERVICE, TYPE_PTR)]), at("192.0.2.50"))
    doc = status_doc()
    assert doc["schema_version"] == 1 and set(doc) == keys_before
    text = json.dumps(doc) + json.dumps(ps.req("GET", "/api/machines", token="admin")[1])
    for word in ("nearby", "viewers", "devices_truncated", "knock", dev.knock_id):
        assert word not in text
    assert set(server_responder(ps).txt_fn()) == {"v", "name", "lanes"}


def test_lf48_the_nearby_routes_need_an_admin_bearer_token(tmp_path):
    for read_auth in ("none", "basic"):
        s = PairServer(tmp_path / read_auth, read_auth=read_auth)
        try:
            basic = base64.b64encode(f"alice-laptop:{s.tokens['alice']}".encode()).decode()
            admin_basic = base64.b64encode(f"macmini-admin:{s.tokens['admin']}".encode()).decode()
            for method, path in (("GET", "/pair/nearby"), ("POST", "/pair/nearby/search")):
                body = b"{}" if method == "POST" else None
                for kw in (
                    {},
                    {"token": "alice"},
                    {"headers": {"Authorization": f"Basic {basic}"}},
                    {"headers": {"Authorization": f"Basic {admin_basic}"}},
                ):
                    status, _, payload = s.req(method, path, body=body, raw=True, **kw)
                    assert status in (401, 403), (read_auth, path, kw, status)
                    assert b"devices" not in payload and b"viewers" not in payload
        finally:
            s.close()


def test_lf59_with_advertising_off_viewers_are_not_recorded(tmp_path):
    s = PairServer(tmp_path, advertise=False)
    try:
        doc = nearby(s)
        assert doc["advertise"]["on"] is False
        assert doc["viewers"]["recorded"] is False and doc["viewers"]["rows"] == []
        assert doc["search"] is None
    finally:
        s.close()


def test_lf59_b_a_responder_whose_socket_failed_is_not_recorded(ps):
    """응답기는 있지만 소켓이 실패했으면(`responder.error`) 질의를 못 듣고 있을 수 있다 —
    `recorded` 는 false 다. 0명으로 그리면 fail-open 이다(§4.4 「응답기가 없으면(광고 꺼짐 ·
    소켓 실패) false」)."""
    r = server_responder(ps)
    ps.app.responder = r
    r.handle(encode_query([(SERVICE, TYPE_PTR)]), at("192.0.2.50"))
    assert nearby(ps)["viewers"]["recorded"] is True
    r.error = "OSError: [Errno 49] Can't assign requested address"
    assert nearby(ps)["viewers"]["recorded"] is False
    r.error = None
    assert nearby(ps)["viewers"]["recorded"] is True


# ── 조회자 ──────────────────────────────────────────────────────────────────


def test_lf20_a_service_query_from_another_address_is_one_viewer_row(ps):
    r = server_responder(ps)
    ps.app.responder = r
    r.handle(encode_query([(SERVICE, TYPE_PTR)]), at("192.0.2.50"))
    r.handle(encode_query([("macmini.local.", TYPE_A)]), at("192.0.2.51"))
    v = nearby(ps)["viewers"]
    now = iso(ps.clock())
    assert v["recorded"] is True and v["evicted"] == 0
    assert v["rows"] == [{"addr": "192.0.2.50", "count": 1, "first_seen": now, "last_seen": now}]
    assert v["since"] == iso(ps.app.started_at)


def test_lf47_ten_thousand_viewers_keep_32_rows(ps):
    r = server_responder(ps)
    ps.app.responder = r
    query = encode_query([(SERVICE, TYPE_PTR)])
    for i in range(10_000):
        r.handle(query, at(f"10.{i // 65536}.{i // 256 % 256}.{i % 256}"))
    v = nearby(ps)["viewers"]
    assert len(v["rows"]) == 32
    assert v["evicted"] == 9_968


def test_lf70_a_repeat_within_2_s_folds_and_after_2_s_counts(ps):
    r = server_responder(ps)
    ps.app.responder = r
    query = encode_query([(SERVICE, TYPE_PTR)])
    r.handle(query, at("192.0.2.50"))
    ps.clock.advance(1.5)
    r.handle(query, at("192.0.2.50"))
    rows = nearby(ps)["viewers"]["rows"]
    assert [(x["addr"], x["count"]) for x in rows] == [("192.0.2.50", 1)]
    assert rows[0]["last_seen"] == iso(ps.clock())
    ps.clock.advance(2.5)
    r.handle(query, at("192.0.2.50"))
    rows = nearby(ps)["viewers"]["rows"]
    assert [(x["addr"], x["count"]) for x in rows] == [("192.0.2.50", 2)]


def test_lf70_b_folding_follows_the_monotonic_clock_when_the_wall_clock_jumps(ps):
    """조회자의 2초 접기는 단조 시계로 센다(P5 GAP). 벽시계가 뒤로 가도 2초 뒤의 질의는 새로
    세고, 앞으로 가도 2초 안의 질의는 접는다. `last_seen` 은 벽시계 시각이다."""
    r = server_responder(ps)
    ps.app.responder = r
    query = encode_query([(SERVICE, TYPE_PTR)])
    r.handle(query, at("192.0.2.51"))
    ps.clock.jump(-3600)
    ps.clock.advance(2.5)
    r.handle(query, at("192.0.2.51"))
    rows = nearby(ps)["viewers"]["rows"]
    assert [(x["addr"], x["count"]) for x in rows] == [("192.0.2.51", 2)]
    ps.clock.jump(3600)
    ps.clock.advance(1)
    r.handle(query, at("192.0.2.51"))
    rows = nearby(ps)["viewers"]["rows"]
    assert [(x["addr"], x["count"]) for x in rows] == [("192.0.2.51", 2)]
    assert rows[0]["last_seen"] == iso(ps.clock())


def test_lf71_the_server_itself_and_loopback_are_not_viewers(ps):
    r = server_responder(ps)
    ps.app.responder = r
    query = encode_query([(SERVICE, TYPE_PTR)])
    for addr in (SELF_IP, "127.0.0.1", "127.8.9.10", "192.0.2.50"):
        r.handle(query, at(addr))
    rows = nearby(ps)["viewers"]["rows"]
    assert [x["addr"] for x in rows] == ["192.0.2.50"]


# ── 크기 상한 · 밀어냄 ──────────────────────────────────────────────────────


def test_lf98_one_address_holds_four_rows_and_the_rest_wait(ps):
    devs = [Device(f"nat-{i}") for i in range(10)]
    answers = [knock(ps, d, addr="192.0.2.20") for d in devs]
    assert answers == [(200, WAITING)] * 10
    doc = nearby(ps)
    rows = [d for d in doc["devices"] if "192.0.2.20" in d["addrs"]]
    assert sorted(d["id"] for d in rows) == sorted(d.knock_id for d in devs[:4])
    assert doc["devices_truncated"] == 6


def test_lf99_a_direct_knock_pushes_out_an_mdns_only_row_when_the_list_is_full(ps):
    seen = [Device(f"m{i}") for i in range(32)]
    search(ps, [(answer(d), at(f"10.0.0.{i + 1}")) for i, d in enumerate(seen)])
    assert len(nearby(ps)["devices"]) == 32
    dev = Device("real-box")
    assert knock(ps, dev, addr="192.0.2.77") == (200, WAITING)
    doc = nearby(ps)
    assert len(doc["devices"]) == 32
    assert dev.knock_id in {d["id"] for d in doc["devices"]}
    assert doc["devices_truncated"] == 1


def test_lf100_a_row_with_an_open_window_survives_a_flood(ps):
    k = Device("k-box")
    search(ps, [(answer(k), at("192.0.2.31"))])
    opened_knock(ps, k)
    ps.clock.advance(1)
    flood = [Device(f"box{i}") for i in range(500)]
    search(ps, [(answer(d), at(f"10.0.{i // 250}.{i % 250 + 1}")) for i, d in enumerate(flood)])
    rows = devices(ps)
    assert k.knock_id in rows
    assert rows[k.knock_id]["window"]["state"] == "open"
    assert len(rows) == 32


def test_lf100_b_a_row_with_an_open_window_outlives_120_quiet_seconds(ps):
    """열린 창에 묶인 행은 120초 조용해도 지우지 않는다 — 밀어냄과 같은 규칙(P5 GAP). 지우면
    창은 열려 있는데 목록에서 그 기기와 창이 사라진다. 창이 닫히면 보통 규칙으로 돌아간다."""
    dev, mdns_only = Device("k-box"), Device("m-box")
    assert knock(ps, dev) == (200, WAITING)
    doc = opened_knock(ps, dev)
    search(ps, [(answer(mdns_only), at("192.0.2.33"))])
    opened_knock(ps, mdns_only, "client")
    ps.clock.advance(121)
    rows = devices(ps)
    for d in (dev, mdns_only):
        assert d.knock_id in rows, d.host_name
        assert rows[d.knock_id]["stale"] is True
        assert rows[d.knock_id]["window"]["state"] == "open"
    status, _ = ps.req(
        "POST", "/pair/cancel", token="admin", json_body={"kind": "worker", "id": doc["id"]}
    )
    assert status == 200
    rows = devices(ps)
    assert dev.knock_id not in rows
    assert mdns_only.knock_id in rows


def test_lf111_a_direct_knock_pushes_out_the_oldest_mdns_row_of_its_address(ps):
    fakes = [Device(f"fake-{i}") for i in range(4)]
    for d in fakes:
        search(ps, [(answer(d), at("192.0.2.20"))])
        ps.clock.advance(1)
    before = nearby(ps)["devices_truncated"]
    dev = Device("real-box")
    assert knock(ps, dev, addr="192.0.2.20") == (200, WAITING)
    doc = nearby(ps)
    rows = {d["id"]: d for d in doc["devices"]}
    assert rows[dev.knock_id]["via"] == ["direct"]
    assert sum(1 for d in doc["devices"] if "192.0.2.20" in d["addrs"]) == 4
    assert fakes[0].knock_id not in rows
    assert all(d.knock_id in rows for d in fakes[1:])
    assert doc["devices_truncated"] == before + 1


def test_lf112_a_machine_restarted_five_times_keeps_its_newest_run(ps):
    runs = [Device("mac-mini") for _ in range(5)]
    for r, dev in enumerate(runs):
        polls = 1 if r == 4 else 10
        for _ in range(polls):
            assert knock(ps, dev, addr="192.0.2.20") == (200, WAITING)
            ps.clock.advance(2)
    rows = devices(ps)
    assert runs[4].knock_id in rows
    assert runs[0].knock_id not in rows
    assert sum(1 for d in rows.values() if "192.0.2.20" in d["addrs"]) == 4


def test_lf113_a_fifth_machine_behind_one_address_waits_until_one_goes_quiet(ps):
    four = [Device(f"nat-{i}") for i in range(4)]
    fifth = Device("nat-5")
    t = 0
    while t <= 16:
        for i, d in enumerate(four):
            if i == 0 and t > 4:
                continue  # 첫 기기는 4초에 마지막으로 묻고 멈춘다
            assert knock(ps, d, addr="192.0.2.20") == (200, WAITING)
        assert knock(ps, fifth, addr="192.0.2.20") == (200, WAITING)
        rows = devices(ps)
        if t <= 14:
            assert fifth.knock_id not in rows, t
            assert all(d.knock_id in rows for d in four), t
        else:
            assert fifth.knock_id in rows
            assert four[0].knock_id not in rows
        ps.clock.advance(2)
        t += 2


def test_lf114_mdns_cannot_push_out_confirmed_rows_of_its_address(ps):
    four = [Device(f"nat-{i}") for i in range(4)]
    for d in four:
        assert knock(ps, d, addr="192.0.2.20") == (200, WAITING)
    before = devices(ps)
    truncated = nearby(ps)["devices_truncated"]
    newcomer = Device("newcomer")
    doc = search(ps, [(answer(newcomer), at("192.0.2.20"))])
    rows = {d["id"]: d for d in doc["devices"]}
    assert newcomer.knock_id not in rows
    for d in four:
        assert rows[d.knock_id]["last_seen"] == before[d.knock_id]["last_seen"]
        assert rows[d.knock_id]["via"] == ["direct"]
    assert doc["devices_truncated"] == truncated + 1


def test_lf98_b_an_address_already_in_four_rows_is_not_added_to_a_fifth(ps):
    """주소 상한(결정 419 (2) · 425)은 새 knock id 에만 걸리지 않는다. 이미 있는 행에 그 주소가
    붙어도 「그 주소를 `addrs` 에 가진 행」 이 다섯이 되면 안 된다 — 붙이지 않고 행의 나머지
    갱신은 한다. 직접 신청이면 `changed_since_first` 의 `addr` 는 그대로 켜진다(427)."""
    a, b, c = "192.0.2.20", "192.0.2.21", "192.0.2.22"
    four = [Device(f"nat-{i}") for i in range(4)]
    for d in four:
        assert knock(ps, d, addr=a) == (200, WAITING)
    roamer = Device("roamer")
    assert knock(ps, roamer, addr=b) == (200, WAITING)
    ps.clock.advance(2)
    assert knock(ps, roamer, addr=a) == (200, WAITING)
    doc = nearby(ps)
    row = {d["id"]: d for d in doc["devices"]}[roamer.knock_id]
    assert row["addrs"] == [b]
    assert row["last_seen"] == iso(ps.clock())
    assert row["changed_since_first"] == ["addr"]
    assert sum(a in d["addrs"] for d in doc["devices"]) == 4

    # mDNS 로만 본 행도 같다 — 다른 주소에서 본 행에 꽉 찬 주소의 답이 와도 붙지 않는다
    seen = Device("seen-only")
    search(ps, [(answer(seen), at(c))])
    doc = search(ps, [(answer(seen), at(a))])
    row = {d["id"]: d for d in doc["devices"]}[seen.knock_id]
    assert row["addrs"] == [c]
    assert sum(a in d["addrs"] for d in doc["devices"]) == 4


def test_lf120_a_secret_holder_rewrites_the_row_but_the_change_flag_stays(ps):
    d = Device("mac-mini", os_name="macos")
    holder = Device("build-box", os_name="linux", secret=d.secret)
    assert knock(ps, d, addr="192.0.2.10") == (200, WAITING)
    assert devices(ps)[d.knock_id]["changed_since_first"] == []
    assert knock(ps, holder, addr="192.0.2.66") == (200, WAITING)
    row = devices(ps)[d.knock_id]
    assert row["name"] == "build-box"
    assert row["changed_since_first"] == ["name", "os", "addr"]
    assert knock(ps, d, addr="192.0.2.10") == (200, WAITING)
    row = devices(ps)[d.knock_id]
    assert row["name"] == "mac-mini"
    assert row["changed_since_first"] == ["name", "os", "addr"]


def test_lf122_a_list_full_of_live_confirmed_rows_takes_no_newcomer_until_one_goes_quiet(ps):
    live = [Device(f"box{i}") for i in range(32)]

    def poll(skip: int | None = None) -> None:
        for i, d in enumerate(live):
            if i != skip:
                assert knock(ps, d, addr=f"10.0.1.{i + 1}") == (200, WAITING)

    poll()
    truncated = nearby(ps)["devices_truncated"]
    seen_only = Device("mdns-only")
    doc = search(ps, [(answer(seen_only), at("192.0.2.90"))])
    assert seen_only.knock_id not in {d["id"] for d in doc["devices"]}
    assert len(doc["devices"]) == 32
    assert doc["devices_truncated"] == truncated + 1
    newcomer = Device("newcomer")
    assert knock(ps, newcomer, addr="192.0.2.91") == (200, WAITING)
    doc = nearby(ps)
    assert newcomer.knock_id not in {d["id"] for d in doc["devices"]}
    assert doc["devices_truncated"] == truncated + 2
    for _ in range(6):
        ps.clock.advance(2)
        poll(skip=0)
    assert knock(ps, newcomer, addr="192.0.2.91") == (200, WAITING)
    rows = devices(ps)
    assert newcomer.knock_id in rows
    assert live[0].knock_id not in rows
    assert all(d.knock_id in rows for d in live[1:])
