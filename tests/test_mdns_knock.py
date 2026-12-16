"""M5w PR1 — mDNS 소켓 쪽 knock(docs/m5w-workplan.md §4.2 · §4.4 · §7).

`remote_ci_monitor.mdns` 의 새 부분을 가짜 소켓으로 본다. 진짜 멀티캐스트에는 아무것도 보내지
않는다. 이 맥에는 `_rcm._tcp` 를 광고하는 운영 서버가 돈다(시험이 그 망에 `_rcm-knock._tcp` 를
알리거나 `_rcm._tcp` 를 찾지 않는다).

- 서버 `Responder` 의 `on_query` 훅: 서버 서비스의 PTR · ANY 질의에서만 불린다(LF84, 결정 394).
- `KnockResponder`: 기기 쪽 알림. knock 서비스 질의에만 답하고 첫 announce 결과를 남긴다.
- `search_knocks`: 서버의 검색. 수집 상한과 버린 수(LF101), 실패의 errno(결정 406).
- 옛 `discover()` · `rcm discover --json` 은 대기 기기를 보지 못한다(LF28).

순수 쪽(knock id · MAC · TXT · 레코드)은 `test_knock_wire.py` 다. 시계는 손으로 민다.
"""

from __future__ import annotations

import errno
import json
import struct
from typing import Any

import pytest

from remote_ci_monitor import cli
from remote_ci_monitor.core.knock import knock_id_of
from remote_ci_monitor.core.mdns import (
    KNOCK_SERVICE,
    MAX_ANSWERS_PER_SECOND,
    MAX_PACKET,
    MDNS_GROUP,
    MDNS_PORT,
    SERVICE,
    TYPE_A,
    TYPE_ANY,
    TYPE_PTR,
    TYPE_SRV,
    TYPE_TXT,
    Found,
    MdnsError,
    Question,
    Record,
    decode,
    encode_knock_response,
    encode_query,
    encode_response,
    knock_goodbye,
    knocks_from_records,
)
from remote_ci_monitor.mdns import (
    KnockResponder,
    KnockSearch,
    Responder,
    discover,
    search_knocks,
)

INSTANCE = "macmini._rcm._tcp.local."
HOST = "macmini.local."
PORT = 8787
IPS = ["192.0.2.10", "192.0.2.11"]
TXT = {"v": "0.2.1", "name": "macmini", "lanes": "2"}
ADDR = ("192.0.2.50", MDNS_PORT)
LEGACY_ADDR = ("192.0.2.60", 40000)
KID = knock_id_of("ab" * 32)
KNOCK_INSTANCE = f"mac-mini-{KID[:6]}.{KNOCK_SERVICE}"
JSON_KEYS = {"name", "host", "port", "ips", "address", "version", "lanes"}


@pytest.fixture(autouse=True)
def _no_host_adapters(monkeypatch):
    """Windows 는 인터페이스마다 보낸다(M17 PR4). 이 파일의 시험은 이 PC 의 어댑터를 보지 않는다 —
    인터페이스 목록은 `tests/test_m17_pr4_mdns.py` 가 가짜로 둔다."""
    monkeypatch.setattr("remote_ci_monitor.mdns.interface_ips", lambda: [])


class FakeClock:
    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


class FakeSock:
    """질의기 · 응답기 소켓 대역. `recvfrom` 은 준비된 (패킷, 주소)를 하나씩 주며 시계를 `step` 만큼
    민다. 다 떨어지면 시계를 크게 밀고 TimeoutError, `recv_error` 가 있으면 그 OSError."""

    def __init__(
        self,
        packets: list[tuple[bytes, tuple[str, int]]],
        clock: FakeClock,
        *,
        step: float = 0.001,
        send_error: OSError | None = None,
        recv_error: OSError | None = None,
    ) -> None:
        self.packets = list(packets)
        self.clock = clock
        self.step = step
        self.send_error = send_error
        self.recv_error = recv_error
        self.sent: list[tuple[bytes, tuple[str, int]]] = []
        self.closed = False

    def settimeout(self, t: float | None) -> None:
        pass

    def sendto(self, data: bytes, addr: tuple[str, int]) -> int:
        if self.send_error is not None:
            raise self.send_error
        self.sent.append((bytes(data), addr))
        return len(data)

    def recvfrom(self, bufsize: int) -> tuple[bytes, tuple[str, int]]:
        if self.packets:
            self.clock.t += self.step
            return self.packets.pop(0)
        if self.recv_error is not None:
            raise self.recv_error
        self.clock.t += 10.0
        raise TimeoutError("timed out")

    def close(self) -> None:
        self.closed = True


def server_responder(**kw: Any) -> Responder:
    return Responder(
        INSTANCE,
        HOST,
        PORT,
        ips_fn=lambda: list(IPS),
        txt_fn=lambda: dict(TXT),
        clock=kw.pop("clock", FakeClock()),
        route_fn=lambda _ip: None,
        **kw,
    )


def knock_responder(kid: str = KID, **kw: Any) -> KnockResponder:
    return KnockResponder(
        kid,
        host_name=kw.pop("host_name", "mac-mini"),
        os_name="macos",
        version="0.15.0",
        role="worker",
        clock=kw.pop("clock", FakeClock()),
        **kw,
    )


def server_answer() -> bytes:
    return encode_response(INSTANCE, HOST, PORT, IPS, TXT)


def knock_answer(i: int) -> bytes:
    kid = knock_id_of(f"{i:064x}")
    return knock_responder(kid, host_name=f"box{i}").response()


# ── LF84 조회자 훅 ──────────────────────────────────────────────────────────


def test_lf84_on_query_fires_only_for_service_ptr_and_any_questions():
    """다른 주소에서 `_rcm._tcp` PTR · `_rcm._tcp` ANY · 서버 인스턴스 SRV · 같은 인스턴스 TXT ·
    서버 호스트 이름 A 를 하나씩(패킷 다섯) 보내면 `on_query` 는 정확히 두 번(PTR · ANY 패킷)
    불린다. 답 바이트는 다섯 모두 그대로다(변이 `viewer-hook-counts-any-question` 이 여기서
    빨개진다)."""
    calls: list[tuple[int, Any]] = []
    sent = 0
    r = server_responder(on_query=lambda addr: calls.append((sent, addr)))
    questions = [
        (SERVICE, TYPE_PTR),
        (SERVICE, TYPE_ANY),
        (INSTANCE, TYPE_SRV),
        (INSTANCE, TYPE_TXT),
        (HOST, TYPE_A),
    ]
    for sent, q in enumerate(questions):  # noqa: B007 — 훅이 지금 몇 번째 패킷인지 읽는다
        assert r.handle(encode_query([q]), ADDR) == server_answer()
    assert calls == [(0, ADDR), (1, ADDR)]


def test_on_query_runs_before_the_rate_limit_and_survives_a_raising_hook():
    """훅은 속도 상한과 무관하게 불리고, 훅이 던져도 답은 나가며 로그는 한 줄이다."""
    clock = FakeClock()
    seen: list[Any] = []
    r = server_responder(clock=clock, on_query=seen.append)
    q = encode_query([(SERVICE, TYPE_PTR)])
    answers = [r.handle(q, ADDR) for _ in range(MAX_ANSWERS_PER_SECOND + 3)]
    assert sum(a is not None for a in answers) == MAX_ANSWERS_PER_SECOND
    assert len(seen) == MAX_ANSWERS_PER_SECOND + 3

    logs: list[str] = []

    def boom(_addr: Any) -> None:
        raise RuntimeError("viewer log is full")

    r = server_responder(on_query=boom, log=logs.append)
    assert r.handle(q, ADDR) == server_answer()
    assert r.handle(q, ADDR) == server_answer()
    assert len(logs) == 1 and "RuntimeError" in logs[0]


@pytest.mark.parametrize(
    "packet",
    [
        server_answer(),
        encode_query([(KNOCK_SERVICE, TYPE_PTR)]),
        encode_query([("_http._tcp.local.", TYPE_PTR)]),
        b"garbage",
    ],
    ids=["a-response", "knock-service-query", "other-service", "garbage"],
)
def test_on_query_ignores_responses_other_services_and_garbage(packet):
    seen: list[Any] = []
    server_responder(on_query=seen.append).handle(packet, ADDR)
    assert seen == []


def test_a_raising_hook_is_logged_by_its_type_name_only():
    """P3 1라운드 LOW: 훅 예외의 메시지는 바깥 값(주소 · 패킷에서 온 글)을 담을 수 있다. 로그 줄에는
    예외 종류 이름만 싣는다."""
    logs: list[str] = []

    def boom(_addr: Any) -> None:
        raise ValueError("\x1b[2Jforged line\nmdns: announcing evil")

    r = server_responder(on_query=boom, log=logs.append)
    assert r.handle(encode_query([(SERVICE, TYPE_PTR)]), ADDR) == server_answer()
    assert logs == ["mdns: query hook failed: ValueError"]


def test_on_query_needs_a_source_address():
    seen: list[Any] = []
    r = server_responder(on_query=seen.append)
    assert r.handle(encode_query([(SERVICE, TYPE_PTR)]), None) == server_answer()
    assert seen == []


# ── KnockResponder ──────────────────────────────────────────────────────────


def test_knock_responder_answers_knock_questions_only():
    r = knock_responder()
    assert r.instance == KNOCK_INSTANCE
    want = encode_knock_response(KNOCK_INSTANCE, r.txt_fn())
    for q in [(KNOCK_SERVICE, TYPE_PTR), (KNOCK_SERVICE, TYPE_ANY), (KNOCK_INSTANCE, TYPE_TXT)]:
        assert r.handle(encode_query([q]), ADDR) == want
    for q in [
        (SERVICE, TYPE_PTR),
        (SERVICE, TYPE_ANY),
        (INSTANCE, TYPE_SRV),
        (KNOCK_INSTANCE, TYPE_SRV),
        ("mac-mini.local.", TYPE_A),
    ]:
        assert r.handle(encode_query([q]), ADDR) is None
    legacy = r.handle(encode_query([(KNOCK_SERVICE, TYPE_PTR)]), LEGACY_ADDR)
    assert legacy is not None and legacy[2:] == want[2:]
    got = knocks_from_records(decode(want)[1])
    assert [(k.knock_id, k.name, k.os, k.version, k.role) for k in got] == [
        (KID, "mac-mini", "macos", "0.15.0", "worker")
    ]
    assert r.goodbye() == knock_goodbye(KNOCK_INSTANCE, r.txt_fn())


def test_knock_responder_start_sends_the_first_announce_then_a_goodbye_on_stop():
    """`start()` 가 첫 announce 를 바로 보내고(`first_send_error` None), `stop()` 이 goodbye 를
    보낸다. 받는 소켓이 닫히면 스레드는 끝난다."""
    clock = FakeClock()
    sock = FakeSock([], clock, recv_error=OSError(errno.EBADF, "Bad file descriptor"))
    logs: list[str] = []
    r = knock_responder(clock=clock, sock_factory=lambda: sock, log=logs.append)
    assert r.start() is True
    assert r.first_send_error is None
    r.stop()
    assert [p for p, _ in sock.sent] == [r.response(), r.goodbye()]
    assert {dest for _, dest in sock.sent} == {(MDNS_GROUP, MDNS_PORT)}
    assert sock.closed


def test_knock_responder_reports_a_refused_first_send_by_errno_name():
    """§4.5 ③: 기기는 「waiting」 줄을 찍기 전에 첫 송신의 errno 를 본다."""
    clock = FakeClock()
    sock = FakeSock(
        [],
        clock,
        send_error=OSError(errno.EHOSTUNREACH, "No route to host"),
        recv_error=OSError(errno.EBADF, "Bad file descriptor"),
    )
    r = knock_responder(clock=clock, sock_factory=lambda: sock)
    assert r.start() is True
    assert r.first_send_error == "EHOSTUNREACH"
    r.stop()

    def no_socket() -> Any:
        raise OSError(errno.EADDRINUSE, "Address already in use")

    r = knock_responder(sock_factory=no_socket)
    assert r.start() is False and r.error and "Address already in use" in r.error


# ── LF101 · 검색 ────────────────────────────────────────────────────────────


def run_search(packets: list[tuple[bytes, tuple[str, int]]], **kw: Any) -> tuple[KnockSearch, Any]:
    clock = FakeClock()
    sock = FakeSock(packets, clock, **kw)
    result = search_knocks(3.0, 128, sock_factory=lambda: sock, clock=clock)
    return result, sock


def test_lf101_search_keeps_128_distinct_ids_and_counts_the_372_it_dropped():
    """`search_knocks(limit=128)` 가 한 검색에서 서로 다른 knock id 답 500개를 받으면 `found`
    128개 · `dropped` 372(변이 `knock-search-collect-uncapped` 가 여기서 빨개진다)."""
    packets = [(knock_answer(i), (f"192.0.2.{i % 250 + 1}", MDNS_PORT)) for i in range(500)]
    result, sock = run_search(packets)
    assert result.error is None
    assert len(result.found) == 128
    assert result.dropped == 372
    want = [knock_id_of(f"{i:064x}") for i in range(128)]
    assert [k.knock_id for k in result.found] == want
    assert sock.closed


def test_search_sends_the_knock_ptr_query_to_the_group():
    result, sock = run_search([])
    assert result == KnockSearch(found=(), error=None, dropped=0)
    assert sock.sent and {dest for _, dest in sock.sent} == {(MDNS_GROUP, MDNS_PORT)}
    assert {
        decode(data) == ([Question(KNOCK_SERVICE, TYPE_PTR, False)], []) for data, _ in sock.sent
    } == {True}


def test_search_merges_repeats_of_one_id_and_keeps_their_addresses():
    """같은 id 의 답이 되풀이되면 하나로 합치고(버린 수에 안 센다) 출발 주소를 처음 본 순서로
    넷까지 남긴다. goodbye 는 `gone` 으로 온다."""
    packets = [(knock_answer(0), (f"192.0.2.{n}", MDNS_PORT)) for n in (1, 2, 1, 3, 4, 5)]
    packets.append((knock_responder(host_name="mac-mini").goodbye(), ("192.0.2.9", MDNS_PORT)))
    clock = FakeClock()
    sock = FakeSock(packets, clock)
    result = search_knocks(3.0, 1, sock_factory=lambda: sock, clock=clock)
    # 다른 id 의 goodbye 는 상한 1 이 대기 기기로 차 있어 버린다. 기기를 가린 게 아니라 세지 않는다
    assert result.dropped == 0
    assert [k.knock_id for k in result.found] == [knock_id_of(f"{0:064x}")]
    assert [k.addrs for k in result.found] == [("192.0.2.1", "192.0.2.2", "192.0.2.3", "192.0.2.4")]
    result, _ = run_search(
        [
            (knock_responder().response(), ("192.0.2.1", MDNS_PORT)),
            (knock_responder().goodbye(), ("192.0.2.1", MDNS_PORT)),
        ]
    )
    assert [(k.knock_id, k.gone) for k in result.found] == [(KID, True)]


def test_search_skips_garbage_queries_and_other_services_without_a_traceback():
    packets = [
        (b"garbage", ("192.0.2.1", MDNS_PORT)),
        (b"", ("192.0.2.1", MDNS_PORT)),
        (b"\x00" * 600, ("192.0.2.1", MDNS_PORT)),
        (encode_query([(KNOCK_SERVICE, TYPE_PTR)]), ("192.0.2.1", MDNS_PORT)),
        (server_answer(), ("192.0.2.10", MDNS_PORT)),
        (knock_responder().response(), ("192.0.2.70", MDNS_PORT)),
    ]
    result, _ = run_search(packets)
    assert result.error is None and result.dropped == 0
    assert [(k.knock_id, k.addrs) for k in result.found] == [(KID, ("192.0.2.70",))]


def test_search_failure_is_an_errno_never_an_empty_success():
    """결정 406 · PLAN 「fail-open 금지」: 소켓을 못 열거나 질의를 하나도 못 보냈거나 받다가 소켓이
    실패하면 `error` 에 errno 이름이 있다. 빈 `found` 를 「없음」으로 내지 않는다."""

    def no_socket() -> Any:
        raise OSError(1, "Operation not permitted")

    assert search_knocks(3.0, 128, sock_factory=no_socket, clock=FakeClock()) == KnockSearch(
        found=(), error="EPERM", dropped=0
    )
    result, sock = run_search([], send_error=OSError(errno.EHOSTUNREACH, "No route to host"))
    assert result.error == "EHOSTUNREACH" and result.found == () and sock.closed
    result, _ = run_search(
        [(knock_responder().response(), ("192.0.2.70", MDNS_PORT))],
        recv_error=OSError(errno.ECONNRESET, "Connection reset by peer"),
    )
    assert result.error == "ECONNRESET"
    assert [k.knock_id for k in result.found] == [KID]


LOOPBACK_IF = bytes([127, 0, 0, 1])


class TwoLegSock(FakeSock):
    """멀티캐스트 인터페이스를 아는 질의기 소켓 대역. 인터페이스가 루프백이 아닐 때(같은 망)의
    송신만 `lan_error` 로 실패한다. `start_if` 를 루프백으로 주면 처음부터 루프백 소켓이다."""

    def __init__(self, *args: Any, lan_error: OSError | None, start_if: bytes, **kw: Any):
        super().__init__(*args, **kw)
        self.lan_error = lan_error
        self.mcast_if = start_if
        self.legs: list[str] = []

    def getsockopt(self, level: int, opt: int, size: int) -> bytes:
        return self.mcast_if

    def setsockopt(self, level: int, opt: int, value: bytes) -> None:
        self.mcast_if = value

    def sendto(self, data: bytes, addr: tuple[str, int]) -> int:
        leg = "loopback" if self.mcast_if == LOOPBACK_IF else "lan"
        if leg == "lan" and self.lan_error is not None:
            raise self.lan_error
        self.legs.append(leg)
        return super().sendto(data, addr)


def run_two_leg_search(
    *, lan_error: OSError | None, start_if: bytes = bytes([192, 0, 2, 5])
) -> tuple[KnockSearch, TwoLegSock]:
    clock = FakeClock()
    sock = TwoLegSock(
        [(knock_responder().response(), ("127.0.0.1", MDNS_PORT))],
        clock,
        lan_error=lan_error,
        start_if=start_if,
    )
    return search_knocks(3.0, 128, sock_factory=lambda: sock, clock=clock), sock


def test_search_reports_a_refused_same_network_send_even_when_loopback_went_out():
    """P3 1라운드 MED · 결정 406: 같은 망 송신이 `EHOSTUNREACH`(macOS Local Network 거부)로 막히고
    루프백 송신만 나갔으면 같은 호스트의 기기는 찾아도 같은 망에는 묻지 못했다. 찾은 것은 그대로
    두고 `error` 에 그 errno 이름을 싣는다(「0대」 와 「못 물었다」 를 가른다). 같은 망 송신이
    나갔거나 소켓이 처음부터 루프백이면 `error` 는 없다(변이 `knock-search-hides-a-refused-lan-send`
    가 여기서 빨개진다)."""
    result, sock = run_two_leg_search(lan_error=OSError(errno.EHOSTUNREACH, "No route to host"))
    assert sock.legs == ["loopback", "loopback"]
    assert result.error == "EHOSTUNREACH"
    assert [k.knock_id for k in result.found] == [KID]

    result, sock = run_two_leg_search(lan_error=None)
    assert sock.legs == ["lan", "loopback", "lan", "loopback"]
    assert result.error is None and [k.knock_id for k in result.found] == [KID]

    result, sock = run_two_leg_search(
        lan_error=OSError(errno.EHOSTUNREACH, "No route to host"), start_if=LOOPBACK_IF
    )
    assert sock.legs == ["loopback", "loopback"]
    assert result.error is None and [k.knock_id for k in result.found] == [KID]


def other_goodbye(i: int) -> bytes:
    kid = knock_id_of(f"{i:064x}")
    return knock_responder(kid, host_name=f"box{i}").goodbye()


def test_search_goodbyes_of_unseen_ids_never_take_the_place_of_a_waiting_machine():
    """P3 1라운드 LOW · §4.4 「떠남」: 처음 보는 id 의 goodbye(TTL 0)는 `found` 에 빈칸이 있을 때만
    `gone` 으로 남고(서버가 앞선 검색의 행을 지우는 근거), 대기 중인 새 id 가 오면 그 자리를
    내준다. 상한이 대기 기기로 차 있으면 버리며, 기기를 가린 것이 아니므로 `dropped` 에 세지
    않는다."""
    clock = FakeClock()
    goodbyes = [(other_goodbye(i), ("192.0.2.9", MDNS_PORT)) for i in range(1, 4)]
    live = [(knock_answer(i), ("192.0.2.1", MDNS_PORT)) for i in (10, 11)]
    sock = FakeSock([*goodbyes, *live, (other_goodbye(5), ("192.0.2.9", MDNS_PORT))], clock)
    result = search_knocks(3.0, 2, sock_factory=lambda: sock, clock=clock)
    assert [(k.knock_id, k.gone) for k in result.found] == [
        (knock_id_of(f"{10:064x}"), False),
        (knock_id_of(f"{11:064x}"), False),
    ]
    assert result.dropped == 0 and result.error is None

    clock = FakeClock()
    sock = FakeSock([goodbyes[0], live[0]], clock)
    result = search_knocks(3.0, 2, sock_factory=lambda: sock, clock=clock)
    assert [(k.knock_id, k.gone) for k in result.found] == [
        (knock_id_of(f"{1:064x}"), True),
        (knock_id_of(f"{10:064x}"), False),
    ]


# ── P6 GAP E-a2 · E-b: 손으로 만든 패킷 ─────────────────────────────────────


def dns_name(name: str) -> bytes:
    parts = name.rstrip(".").split(".")
    return b"".join(bytes([len(p.encode())]) + p.encode() for p in parts) + b"\x00"


def rr(name: str, rtype: int, rdata: bytes, *, ttl: int = 120) -> bytes:
    """레코드 하나(압축 없음, class IN)."""
    return dns_name(name) + struct.pack("!HHIH", rtype, 1, ttl, len(rdata)) + rdata


def ptr_rr(instance: str, *, ttl: int = 120) -> bytes:
    return rr(KNOCK_SERVICE, TYPE_PTR, dns_name(instance), ttl=ttl)


def txt_rr(instance: str, items: list[bytes], *, ttl: int = 120) -> bytes:
    return rr(instance, TYPE_TXT, b"".join(bytes([len(i)]) + i for i in items), ttl=ttl)


def answer_packet(answers: list[bytes], additional: tuple[bytes, ...] | list[bytes] = ()) -> bytes:
    """응답 패킷 — answer 절과 additional 절을 따로 받는다(authority 는 비운다)."""
    head = struct.pack("!6H", 0, 0x8400, 0, len(answers), 0, len(additional))
    return head + b"".join(answers) + b"".join(additional)


def items_of(kid: str, name: str = "mac-mini") -> list[bytes]:
    return [
        b"v=1",
        b"id=" + kid.encode(),
        b"name=" + name.encode(),
        b"os=macos",
        b"ver=0.15.0",
        b"role=worker",
    ]


def kid_of(i: int) -> str:
    return knock_id_of(f"{i:064x}")


def test_gap_e_a2_odd_txt_shapes_are_read_by_rule_without_an_exception():
    """P6 GAP E-a2. 무엇을 기대하는지:

    (a) 1 바이트 TXT 항목 255개. 레코드로 직접 읽으면(`knocks_from_records`) knock 여섯 항목과 함께
        온 것은 그 knock 으로 읽히고(`=` 없는 1 바이트 항목은 깨진 항목으로 버린다), 1 바이트 항목만
        있는 것은 knock 이 아니다. 패킷으로는 255개가 rdata 510 바이트라 패킷이 512 바이트를 넘고
        `decode` 가 거절한다(`MAX_PACKET`). 검색은 그 패킷을 건너뛰고 다음 답을 읽는다. 512 바이트
        안에 드는 만큼 1 바이트 항목을 채운 knock 답은 읽힌다.
    (b) rdlength 0 TXT 는 항목이 없어 `v` · `id` 가 없으므로 knock 이 아니다. 예외는 없다.
    (c) additional 절에만 있는 PTR(TXT 는 answer 절, 또는 둘 다 additional 절)은 읽힌다. `decode` 는
        answer · authority · additional 을 한 목록으로 읽는다(RFC 6762 §6 은 응답기가 레코드를
        additional 에 둘 수 있게 한다).
    """
    one_byte = [b"x"] * 255
    inst_a = f"box-a-{kid_of(1)[:6]}.{KNOCK_SERVICE}"
    rec = [
        Record(KNOCK_SERVICE, TYPE_PTR, 120, inst_a),
        Record(inst_a, TYPE_TXT, 120, tuple(i.decode() for i in items_of(kid_of(1)) + one_byte)),
    ]
    got = knocks_from_records(rec)
    assert [(k.knock_id, k.name, k.os, k.version, k.role) for k in got] == [
        (kid_of(1), "mac-mini", "macos", "0.15.0", "worker")
    ]
    only_bytes = [rec[0], Record(inst_a, TYPE_TXT, 120, tuple(i.decode() for i in one_byte))]
    assert knocks_from_records(only_bytes) == []

    over = answer_packet([ptr_rr(inst_a), txt_rr(inst_a, items_of(kid_of(1)) + one_byte)])
    assert len(over) > MAX_PACKET
    with pytest.raises(MdnsError):
        decode(over)

    inst_b = f"box-b-{kid_of(2)[:6]}.{KNOCK_SERVICE}"
    empty_txt = answer_packet([ptr_rr(inst_b), rr(inst_b, TYPE_TXT, b"")])
    assert decode(empty_txt)[1][1].data == ()
    assert knocks_from_records(decode(empty_txt)[1]) == []

    inst_c = f"box-c-{kid_of(3)[:6]}.{KNOCK_SERVICE}"
    ptr_in_additional = answer_packet([txt_rr(inst_c, items_of(kid_of(3)))], [ptr_rr(inst_c)])
    inst_d = f"box-d-{kid_of(4)[:6]}.{KNOCK_SERVICE}"
    all_additional = answer_packet([], [ptr_rr(inst_d), txt_rr(inst_d, items_of(kid_of(4)))])
    for packet, kid in ((ptr_in_additional, kid_of(3)), (all_additional, kid_of(4))):
        assert [k.knock_id for k in knocks_from_records(decode(packet)[1])] == [kid]

    inst_e = f"box-e-{kid_of(5)[:6]}.{KNOCK_SERVICE}"

    def filled_with(n: int) -> bytes:
        return answer_packet([ptr_rr(inst_e), txt_rr(inst_e, items_of(kid_of(5)) + [b"x"] * n)])

    fill = 0
    while len(filled_with(fill + 1)) <= MAX_PACKET:
        fill += 1
    filled = filled_with(fill)
    assert fill > 100 and len(filled) <= MAX_PACKET

    src = ("192.0.2.5", MDNS_PORT)
    result, _ = run_search(
        [
            (over, src),
            (empty_txt, src),
            (ptr_in_additional, src),
            (all_additional, src),
            (filled, src),
        ]
    )
    assert result.error is None and result.dropped == 0
    assert [k.knock_id for k in result.found] == [kid_of(3), kid_of(4), kid_of(5)]
    assert {k.name for k in result.found} == {"mac-mini"}


def test_gap_e_b_one_host_name_with_two_knock_ids_gives_two_rows():
    """P6 GAP E-b. 같은 호스트 이름 · 다른 knock id 둘(같은 기계에서 두 번 띄운 기기, 이름이 같은
    두 기계)은 (a) 한 검색의 따로 온 답에서도, (b) 한 패킷에 함께 와도 `found` 에 각자 있다.
    인스턴스 라벨 `<라벨>-<short>` 의 short 가 다르기 때문이다.

    short(knock id 앞 6자)가 겹치면 인스턴스 이름이 같다. 이때 (c) 따로 온 답 둘은 검색이 knock id
    로 합치므로 둘 다 있다(실제 기기는 저마다 자기 답만 보낸다). (d) 한 패킷에 같은 인스턴스 이름의
    TXT 가 둘이면 `knocks_from_records` 는 그 이름의 첫 TXT 만 읽어 하나만 있다: RFC 6762 에서
    인스턴스 이름은 서비스 하나를 가리키고, 한 응답기는 자기 인스턴스의 TXT 를 하나만 낸다.
    """
    kid1, kid2 = kid_of(11), kid_of(12)
    assert kid1[:6] != kid2[:6]
    a, b = knock_responder(kid1), knock_responder(kid2)
    assert a.instance != b.instance and a.txt_fn()["name"] == b.txt_fn()["name"] == "mac-mini"
    result, _ = run_search(
        [(a.response(), ("192.0.2.1", MDNS_PORT)), (b.response(), ("192.0.2.2", MDNS_PORT))]
    )
    assert [(k.knock_id, k.name, k.addrs) for k in result.found] == [
        (kid1, "mac-mini", ("192.0.2.1",)),
        (kid2, "mac-mini", ("192.0.2.2",)),
    ]

    both = answer_packet(
        [
            ptr_rr(a.instance),
            txt_rr(a.instance, [f"{k}={v}".encode() for k, v in a.txt_fn().items()]),
            ptr_rr(b.instance),
            txt_rr(b.instance, [f"{k}={v}".encode() for k, v in b.txt_fn().items()]),
        ]
    )
    result, _ = run_search([(both, ("192.0.2.3", MDNS_PORT))])
    assert [(k.knock_id, k.instance, k.addrs) for k in result.found] == [
        (kid1, a.instance, ("192.0.2.3",)),
        (kid2, b.instance, ("192.0.2.3",)),
    ]

    twin = kid1[:6] + "0" * 26
    assert twin != kid1
    c = knock_responder(twin)
    assert c.instance == a.instance
    result, _ = run_search(
        [(a.response(), ("192.0.2.1", MDNS_PORT)), (c.response(), ("192.0.2.4", MDNS_PORT))]
    )
    assert [(k.knock_id, k.instance, k.addrs) for k in result.found] == [
        (kid1, a.instance, ("192.0.2.1",)),
        (twin, a.instance, ("192.0.2.4",)),
    ]

    one_packet = answer_packet(
        [
            ptr_rr(a.instance),
            txt_rr(a.instance, [f"{k}={v}".encode() for k, v in a.txt_fn().items()]),
            ptr_rr(c.instance),
            txt_rr(c.instance, [f"{k}={v}".encode() for k, v in c.txt_fn().items()]),
        ]
    )
    assert [k.knock_id for k in knocks_from_records(decode(one_packet)[1])] == [kid1]
    result, _ = run_search([(one_packet, ("192.0.2.3", MDNS_PORT))])
    assert [k.knock_id for k in result.found] == [kid1]


# ── LF28 옛 발견은 대기 기기를 보지 못한다 ──────────────────────────────────


def run_cli(capsys: Any, argv: list[str]) -> tuple[int, str, str]:
    try:
        code = cli.main(argv)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 2
    cap = capsys.readouterr()
    return code, cap.out, cap.err


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("HOME", str(h))
    for var in ("XDG_CONFIG_HOME", "RCM_LABEL", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    return h


def test_lf28_discover_and_rcm_discover_do_not_see_a_waiting_machine(home, monkeypatch, capsys):
    """knock 응답기가 답하는 중에 `discover()` 와 `rcm discover --json` 을 돌린다. 같은 패킷을 서버
    검색은 대기 기기로 읽지만(양성 대조) `discover()` 결과에는 그 기기가 없다. `--json` 의 키는
    `name host port ips address version lanes` 그대로이고, 코디네이터가 없으면 종료 1 이다."""
    kr = knock_responder()
    assert kr.handle(encode_query([(SERVICE, TYPE_PTR)]), ADDR) is None  # discover 의 질의
    asked = kr.handle(encode_query([(KNOCK_SERVICE, TYPE_PTR)]), LEGACY_ADDR)
    assert asked is not None
    knock_packets = [(kr.response(), ("192.0.2.70", MDNS_PORT)), (asked, ("192.0.2.70", 40000))]

    seen, _ = run_search(list(knock_packets))
    assert [k.knock_id for k in seen.found] == [KID]

    def fake_discover(packets: list[tuple[bytes, tuple[str, int]]]) -> Any:
        def call(timeout: float = 1.5, **_kw: Any) -> list[Found]:
            clock = FakeClock()
            sock = FakeSock(list(packets), clock, step=0.1)
            return discover(timeout=timeout, sock_factory=lambda: sock, clock=clock)

        return call

    assert fake_discover(knock_packets)() == []
    both = [*knock_packets, (server_answer(), ("192.0.2.10", MDNS_PORT))]
    assert [f.name for f in fake_discover(both)()] == ["macmini"]

    monkeypatch.setattr(cli, "discover", fake_discover(both))
    code, out, err = run_cli(capsys, ["discover", "--json"])
    assert code == 0, err
    docs = json.loads(out)
    assert [d["name"] for d in docs] == ["macmini"]
    assert all(set(d) == JSON_KEYS for d in docs)

    monkeypatch.setattr(cli, "discover", fake_discover(knock_packets))
    code, out, err = run_cli(capsys, ["discover", "--json"])
    assert code == 1, (out, err)
    assert KID not in out + err
