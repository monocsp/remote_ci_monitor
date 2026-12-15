"""M8 PR1: 코디네이터 찾기 — `mdns.search_servers` · `core/pick.py` · 시험이 LAN 에 묻지 않는 고정물
(docs/m8-workplan.md §4.3 · §7.1 의 IN4 · IN5 · IN7 · IN13 · IN148).

소켓은 가짜뿐이다. 진짜 망에 질의를 보내지 않는다. 시계는 가짜 소켓이 읽을 때마다 손으로 민다.
setup 이 이 모듈을 쓰는 길(IN1~IN3 · IN6 · IN10~IN15)은 `tests/test_setup_pick_m8.py` 다.
"""

from __future__ import annotations

import errno
import socket
import struct
from typing import Any

import pytest

from remote_ci_monitor import mdns
from remote_ci_monitor.core import pick
from remote_ci_monitor.core.mdns import (
    TYPE_A,
    TYPE_PTR,
    TYPE_SRV,
    Found,
    _header,
    _rr,
    encode_goodbye,
    encode_name,
    encode_query,
    encode_response,
    instance_name,
)

IPS_A = "192.0.2.10"  # TEST-NET-1 — 실제 망에 없는 주소
IPS_B = "198.51.100.7"  # TEST-NET-2

BIDI, ZWSP = chr(0x202E), chr(0x200B)  # ruff 가 \u 이스케이프를 글자로 풀어 쓰므로 chr 로 만든다
BAD_NAME = "bu\x1bild\n-01" + BIDI + ZWSP + "!"


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class FakeSock:
    """`search_servers` 가 쓰는 소켓 표면. 준비된 패킷을 하나씩 주고 다 떨어지면 시계를 크게 돌려
    시간 초과를 낸다. 보내기가 실패하게 할 수도, 받기가 실패하게 할 수도 있다."""

    def __init__(
        self,
        packets: list[bytes],
        clock: Clock,
        *,
        send_error: OSError | None = None,
        recv_error: OSError | None = None,
    ) -> None:
        self.packets = list(packets)
        self.clock = clock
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
        if self.recv_error is not None:
            raise self.recv_error
        if self.packets:
            self.clock.t += 0.1
            item = self.packets.pop(0)
            if isinstance(item, tuple):  # (패킷, 보낸 주소) — 주소를 안 주면 LAN 의 한 컴퓨터
                return item[0], (item[1], 5353)
            return item, ("192.0.2.10", 5353)
        self.clock.t += 10.0
        raise TimeoutError("timed out")

    def close(self) -> None:
        self.closed = True


def answer(
    name: str = "build-01",
    port: int = 8787,
    ips: tuple[str, ...] = (IPS_A,),
    version: str = "0.15.0",
    *,
    host: str | None = None,
    lanes: str = "2",
) -> bytes:
    """서버 하나가 보내는 mDNS 응답 패킷(PTR · SRV · TXT · A). `host` 는 SRV 대상 이름이다."""
    return encode_response(
        instance_name(name),
        host or f"{name}.local.",
        port,
        list(ips),
        {"name": name, "v": version, "lanes": lanes},
    )


def run_search(
    packets: list[Any], *, timeout: float = 1.5, **kw: Any
) -> tuple[mdns.ServerSearch, FakeSock]:
    clock = Clock()
    sock = FakeSock(packets, clock, **kw)
    result = mdns.search_servers(timeout=timeout, sock_factory=lambda: sock, clock=clock)
    return result, sock


# ── 찾기 ─────────────────────────────────────────────────────────────────────


def test_in5_nobody_answering_is_none_not_blocked():
    """IN5: 응답기 없는 가짜 소켓(송신 성공) — `found` 가 비었고 `error` 는 None 이다."""
    result, sock = run_search([])
    assert result.found == ()
    assert result.error is None
    assert sock.sent, "the query never went out"
    assert sock.closed


def test_in5_a_server_that_answers_is_found_with_its_facts():
    result, _ = run_search([answer("build-01", 8787, (IPS_A,), "0.15.0")])
    assert result.error is None
    (f,) = result.found
    assert (f.name, f.port, f.ips, f.version) == ("build-01", 8787, (IPS_A,), "0.15.0")


def test_in4_one_server_answering_on_two_interfaces_is_one_found_with_both_addresses():
    """IN4: 같은 `(이름, 포트)` 가 두 인터페이스에서 서로 다른 주소로 답하면 하나로 합친다."""
    result, _ = run_search([answer(ips=(IPS_A,)), answer(ips=(IPS_B,))])
    assert result.error is None
    (f,) = result.found
    assert f.ips == (IPS_A, IPS_B)


def test_in4_the_same_address_twice_is_listed_once_and_other_servers_stay_apart():
    result, _ = run_search(
        [
            answer("build-01", 8787, (IPS_A,)),
            answer("build-01", 8787, (IPS_A,)),
            answer("build-01", 8788, (IPS_B,)),
            answer("alpha", 8787, (IPS_B,)),
        ]
    )
    assert [(f.name, f.port, f.ips) for f in result.found] == [
        ("alpha", 8787, (IPS_B,)),
        ("build-01", 8787, (IPS_A,)),
        ("build-01", 8788, (IPS_B,)),
    ]


def test_in7_a_socket_that_cannot_send_is_blocked_not_none():
    """IN7: 소켓이 `EHOSTUNREACH` 로 실패하면 `error` 가 그 이름이다(None 이 아니다)."""
    result, _ = run_search([], send_error=OSError(errno.EHOSTUNREACH, "No route to host"))
    assert result.error == "EHOSTUNREACH"
    assert result.found == ()


def test_in7_a_socket_that_cannot_be_opened_is_blocked():
    def refuse() -> socket.socket:
        raise OSError(errno.EPERM, "Operation not permitted")

    result = mdns.search_servers(sock_factory=refuse, clock=Clock())
    assert result.error == "EPERM"
    assert result.found == ()


def test_in7_a_socket_that_fails_while_receiving_is_blocked():
    result, _ = run_search([], recv_error=OSError(errno.ENETDOWN, "Network is down"))
    assert result.error == "ENETDOWN"


def test_in7_blocked_wins_even_when_something_was_found():
    """루프백만 나가고 같은 망 질의는 못 나갔다 — 찾은 것은 두되 막힘으로 읽는다(fail-open 금지)."""
    result = mdns.ServerSearch(
        found=(Found("a", "a.local.", 1, (IPS_A,), "0.15.0"),), error="EPERM"
    )
    assert pick.classify(result) == "blocked"


# ── 목록 · 판정 ──────────────────────────────────────────────────────────────


def test_in7_the_picker_draws_nothing_when_the_search_is_blocked():
    """IN7: 막힘이면 M8 의 고르기 화면(목록)이 그려지지 않는다 — 없음과 한 가지로 보지도 않는다."""
    blocked = mdns.ServerSearch(found=(), error="EHOSTUNREACH")
    assert pick.classify(blocked) == "blocked"
    assert pick.classify(mdns.ServerSearch(found=(), error=None)) == "none"


def test_classify_counts_the_rows_not_the_raw_answers():
    one = Found("a", "a.local.", 8787, (IPS_A,), "0.15.0")
    twice = Found("a", "a.local.", 8787, (IPS_B,), "0.15.0")
    other = Found("b", "b.local.", 8787, (IPS_B,), "0.15.0")
    assert pick.classify(mdns.ServerSearch((one,), None)) == "one"
    assert pick.classify(mdns.ServerSearch((one, twice), None)) == "one"
    assert pick.classify(mdns.ServerSearch((one, other), None)) == "several"


def test_in4_rows_merge_the_same_name_and_port_into_one_line_with_both_addresses():
    a = Found("build-01", "x.local.", 8787, (IPS_A,), "0.15.0")
    b = Found("build-01", "x.local.", 8787, (IPS_B,), "0.15.0")
    (row,) = pick.rows([a, b])
    line = pick.row_line(1, row)
    assert line == f"1) build-01  http://{IPS_A}:8787, http://{IPS_B}:8787  rcm 0.15.0"
    assert row.url == f"http://{IPS_A}:8787"


def test_row_lines_are_numbered_in_order():
    found = [
        Found("alpha", "alpha.local.", 8787, (IPS_A,), "0.15.0"),
        Found("beta", "beta.local.", 8788, (IPS_B,), "0.14.0"),
    ]
    lines = [pick.row_line(i, r) for i, r in enumerate(pick.rows(found), 1)]
    assert lines == [
        f"1) alpha  http://{IPS_A}:8787  rcm 0.15.0",
        f"2) beta  http://{IPS_B}:8788  rcm 0.14.0",
    ]


def test_in13_a_dirty_name_is_cleaned_in_the_row_and_in_the_coordinator_line():
    """IN13: TXT 이름의 ESC · 줄바꿈 · bidi 제어 글자는 목록 줄과 코디네이터 줄에 없다."""
    f = Found(BAD_NAME, "x.local.", 8787, (IPS_A,), "0.15.0")
    (row,) = pick.rows([f])
    for text in (pick.row_line(1, row), pick.coordinator_line(row, only=True)):
        for bad in ("\x1b", "\n", BIDI, ZWSP):
            assert bad not in text
        assert "build-01!" in text


def test_in13_a_dirty_host_name_never_reaches_a_row():
    """주소 칸의 글(호스트 이름만 있는 답): 제어 글자가 든 이름은 정리해 쓰는 대신 그 줄을 버린다.
    정리하면 다른 호스트가 되기 때문이다."""
    f = Found("a", "ho\x1bst\n.local.", 8787, (), "0.15.0")
    assert pick.rows([f]) == ()


def test_coordinator_line_says_the_only_one_that_answered_only_for_one():
    f = Found("build-01", "x.local.", 8787, (IPS_A,), "0.15.0")
    (row,) = pick.rows([f])
    assert (
        pick.coordinator_line(row, only=True)
        == f"coordinator: build-01 http://{IPS_A}:8787 (the only one that answered)"
    )
    assert pick.coordinator_line(row, only=False) == f"coordinator: build-01 http://{IPS_A}:8787"


def test_a_missing_version_is_a_question_mark_not_a_blank():
    (row,) = pick.rows([Found("a", "a.local.", 8787, (IPS_A,), "")])
    assert pick.row_line(1, row).endswith("rcm ?")


# ── 답 읽기 ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "count", "kind", "number"),
    [
        ("2", 3, "number", 2),
        (" 3 ", 3, "number", 3),
        ("r", 3, "again", None),
        ("R", 3, "again", None),
        ("0", 3, "range", None),
        ("4", 3, "range", None),
        ("", 3, "bad", None),
        ("²", 3, "bad", None),
        ("١", 3, "bad", None),
        ("http://192.0.2.10:8787", 3, "address", None),
        ("https://rcm.example:8787/", 3, "address", None),
        ("what", 3, "bad", None),
    ],
)
def test_read_answer(text: str, count: int, kind: str, number: int | None):
    got = pick.read_answer(text, count)
    assert (got.kind, got.number) == (kind, number)


def test_read_answer_keeps_the_typed_address_as_typed():
    assert pick.read_answer(" http://192.0.2.10:8787 ", 2).text == "http://192.0.2.10:8787"


def test_the_prompt_is_the_spec_sentence():
    assert pick.PROMPT == "number, r to search again, or an address"


# ── 시험은 LAN 에 묻지 않는다 ─────────────────────────────────────────────────


def test_in148_a_search_without_a_stand_in_gets_enetunreach_and_opens_no_real_socket(
    monkeypatch,
):
    """IN148: 대역 없이 `search_servers()` 를 부르면 `error == "ENETUNREACH"` 이고 진짜 질의
    소켓은 열리지 않는다(autouse 고정물 `_no_lan_query`)."""
    opened: list[str] = []
    real_socket = socket.socket

    class Watching(real_socket):  # type: ignore[misc, valid-type]
        def __init__(self, *a: Any, **kw: Any) -> None:
            opened.append("socket")
            super().__init__(*a, **kw)

    monkeypatch.setattr(socket, "socket", Watching)
    result = mdns.search_servers()
    assert result.error == "ENETUNREACH"
    assert result.found == ()
    assert opened == []


@pytest.mark.allow_lan_query
def test_in148_a_test_marked_allow_lan_query_gets_the_real_querier_socket():
    """IN148: 표식이 붙은 시험에서는 고정물이 빠진다 — 진짜 `_querier_socket` 이 그대로다. 진짜
    소켓은 열지 않고 함수만 본다."""
    assert mdns._querier_socket.__name__ == "_querier_socket"
    assert mdns._querier_socket.__module__ == "remote_ci_monitor.mdns"
    assert getattr(mdns._querier_socket, "_rcm_test_stub", False) is False


# ── 격리 검토 1라운드(batch-3) ───────────────────────────────────────────────


def test_in7_a_txt_lanes_value_that_is_not_ascii_digits_does_not_kill_the_search():
    """검토 Opus #2: `lanes=²` 는 `isdigit()` 이 참이고 `int()` 가 죽는다 — 한 응답이 검색 전체를
    죽이면 안 된다. 좋은 서버는 그대로 찾는다."""
    result, _ = run_search([answer("odd", lanes="²"), answer("good")])
    assert result.error is None
    assert {f.name: f.lanes for f in result.found} == {"good": 2, "odd": None}


def test_in7_one_packet_that_breaks_the_reader_is_dropped_and_the_rest_is_read(monkeypatch):
    real = mdns.found_from_records
    calls: list[int] = []

    def flaky(records: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise ValueError("a record the reader cannot digest")
        return real(records)

    monkeypatch.setattr(mdns, "found_from_records", flaky)
    result, _ = run_search([answer("first"), answer("second")])
    assert result.error is None
    assert [f.name for f in result.found] == ["second"]


def test_in4_the_same_name_and_port_from_two_hosts_are_two_servers_and_a_choice():
    """검토 Opus #3: 이름 · 포트가 같아도 SRV 호스트가 다르면 다른 서버다 — 「여럿」이라 사람이
    고른다. 같은 호스트의 두 주소는 한 줄이다(IN4)."""
    result, _ = run_search(
        [
            answer(ips=(IPS_A,), host="x.local."),
            answer(ips=(IPS_B,), host="y.local."),
            answer(ips=("198.51.100.9",), host="y.local."),
        ]
    )
    assert [(f.host, f.ips) for f in result.found] == [
        ("x.local.", (IPS_A,)),
        ("y.local.", (IPS_B, "198.51.100.9")),
    ]
    assert pick.classify(result) == "several"


def test_in4_pick_rows_keep_two_hosts_with_the_same_name_apart():
    a = Found("build-01", "x.local.", 8787, (IPS_A,), "0.15.0")
    b = Found("build-01", "y.local.", 8787, (IPS_B,), "0.15.0")
    assert len(pick.rows([a, b])) == 2


@pytest.mark.parametrize("ip", ["0.0.0.0", "224.0.0.251", "255.255.255.255"])
def test_in7_an_address_nobody_can_be_reached_at_is_not_accepted(ip: str):
    """검토 Sonnet 18: 0.0.0.0 · 멀티캐스트 · 브로드캐스트는 코디네이터 주소가 아니다."""
    result, _ = run_search([answer(ips=(ip,))])
    assert result.found == ()
    assert pick.rows([Found("a", "a.local.", 8787, (ip,), "0.15.0")]) == ()


def test_in7_loopback_is_accepted_only_from_a_loopback_sender():
    from_lan, _ = run_search([answer(ips=("127.0.0.1",))])
    assert from_lan.found == ()
    from_here, _ = run_search([(answer(ips=("127.0.0.1",)), "127.0.0.1")])
    assert [f.ips for f in from_here.found] == [("127.0.0.1",)]


@pytest.mark.parametrize("host", ["evil host.local.", "a/b.local.", 'ev"il.local.', "u@h.local."])
def test_in7_an_srv_host_that_is_not_a_plain_host_name_drops_the_server(host: str):
    """검토 Sonnet 20 · Opus #5: A 레코드가 없으면 SRV 이름이 주소가 된다 — 글자가
    `[A-Za-z0-9.-]` 로 된 호스트일 때만 쓴다."""
    result, _ = run_search([answer(ips=(), host=host)])
    assert result.found == ()


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1.",
        "0.0.0.0.",
        "224.0.0.251.",
        "255.255.255.255.",
        "localhost.",
        "a.localhost.",
        "host.0x7f.",
        "host.123.",
    ],
)
def test_in7_an_srv_host_that_is_an_unreachable_address_or_looks_like_one_is_dropped(host: str):
    """2라운드 검토 Opus #1 · Sonnet N8: A 레코드가 없을 때의 SRV 이름에도 주소 규칙이 걸린다 — IP
    글자는 `usable_ip` 와 루프백 보낸이 규칙을, `localhost` · 숫자로 끝나는 이름은 버림을 탄다."""
    result, _ = run_search([answer(ips=(), host=host)])
    assert result.found == ()


def test_in7_a_loopback_literal_srv_host_is_kept_only_for_a_loopback_sender():
    from_lan, _ = run_search([answer(ips=(), host="192.0.2.5.")])
    assert [f.host for f in from_lan.found] == ["192.0.2.5."]
    loopback, _ = run_search([answer(ips=(), host="127.0.0.1.")])
    assert loopback.found == ()
    from_here, _ = run_search([(answer(ips=(), host="127.0.0.1."), "127.0.0.1")])
    assert [f.host for f in from_here.found] == ["127.0.0.1."]


def test_in7_answers_that_cannot_be_listed_do_not_take_the_slots():
    """2라운드 검토 Opus #3: 포트 0 처럼 목록에 낼 수 없는 응답이 64대 상한을 차지하면 진짜 서버가
    `dropped` 로만 남고 결과가 「없음」이 된다."""
    packets = [answer(f"s{i:03d}", port=0) for i in range(mdns.SEARCH_SERVERS_MAX)]
    result, _ = run_search([*packets, answer("real")], timeout=100.0)
    assert [f.name for f in result.found] == ["real"]
    assert result.dropped == 0
    assert pick.classify(result) == "one"


def test_in7_something_answered_but_nothing_is_listed_is_never_none():
    """2라운드 검토 Opus #3: `dropped > 0` 이면 「아무도 없다」가 아니다 — M9 는 `none` 일 때 묻지
    않고 메인이 된다."""
    assert pick.classify(mdns.ServerSearch((), None, dropped=3)) == "blocked"
    assert pick.classify(mdns.ServerSearch((), None)) == "none"


UNLISTABLE_ANSWERS = {
    "port-0": lambda: answer("real", port=0),
    "address-nobody-is-at": lambda: answer(ips=("0.0.0.0",)),
    "host-with-an-underscore": lambda: answer(ips=(), host="build_01.local."),
}


@pytest.mark.parametrize("case", sorted(UNLISTABLE_ANSWERS))
def test_in7_answers_seen_but_none_listable_end_in_an_error_never_in_nobody(case: str):
    """3라운드 검토 Opus #1: 응답을 보았는데 하나도 목록에 못 냈으면 `error` 가 비지 않는다 — 진짜
    검색이 낸 결과를 `classify` 도, 「오류 없고 0대」 로 메인이 되는 M9 의 규칙도 「아무도 없다」 로
    읽지 못한다."""
    result, _ = run_search([UNLISTABLE_ANSWERS[case]()])
    assert result.found == ()
    assert result.error is not None
    assert pick.classify(result) == "blocked"


def test_in7_a_packet_that_is_not_an_rcm_answer_does_not_count_as_seen():
    """같은 망의 보통 패킷(다른 서비스의 질의 · goodbye · 쓰레기)은 본 것으로 세지 않는다 — 아무도
    없으면 그대로 「없음」(`error` 도 비어 있다)이다."""
    goodbye = encode_goodbye(instance_name("gone"), "gone.local.", 8787)
    result, _ = run_search(
        [goodbye, encode_query([("_other._tcp.local.", TYPE_PTR)]), b"\x00" * 12]
    )
    assert (result.found, result.error, result.dropped) == ((), None, 0)
    assert pick.classify(result) == "none"


def other_service_answer() -> bytes:
    """같은 망의 다른 서비스(`_http._tcp`)가 보내는 진짜 응답 패킷 — PTR · SRV · A 가 다 있다."""
    inst = "printer._http._tcp.local."
    host = "printer.local."
    answers = [
        _rr("_http._tcp.local.", TYPE_PTR, 4500, encode_name(inst), flush=False),
        _rr(inst, TYPE_SRV, 120, struct.pack("!HHH", 0, 0, 80) + encode_name(host), flush=True),
        _rr(host, TYPE_A, 120, bytes([192, 0, 2, 50]), flush=True),
    ]
    return _header(True, 0, len(answers)) + b"".join(answers)


def test_in7_a_real_answer_of_another_service_does_not_count_as_seen():
    """M9 가 「아무도 없다」(오류 없고 0대)로 읽는 것이 맞으려면 다른 서비스(`_http._tcp` 의 PTR ·
    SRV · A)의 진짜 응답이 본 것으로 세어지지 않아야 한다 — 세어지면 `EADDRNOTAVAIL` 이 되어 아무도
    없는 망에서 첫 컴퓨터가 메인이 되지 못한다."""
    result, _ = run_search([other_service_answer()])
    assert (result.found, result.error, result.dropped) == ((), None, 0)
    assert pick.classify(result) == "none"


def test_in7_the_unlistable_error_is_documented_on_server_search():
    assert mdns.UNLISTABLE_ERROR == "EADDRNOTAVAIL"
    assert "EADDRNOTAVAIL" in (mdns.ServerSearch.__doc__ or "")


def test_in7_one_real_server_next_to_unlistable_answers_is_still_the_one():
    result, _ = run_search(
        [answer("junk", port=0), answer(ips=("0.0.0.0",), name="junk2"), answer("real")]
    )
    assert result.error is None
    assert [f.name for f in result.found] == ["real"]
    assert pick.classify(result) == "one"


def test_in7_a_plain_srv_host_without_a_record_is_kept():
    result, _ = run_search([answer(ips=(), host="ok-host.local.")])
    (f,) = result.found
    (row,) = pick.rows([f])
    assert row.url == "http://ok-host.local:8787"


def test_in13_an_address_that_would_be_cut_is_dropped_not_truncated():
    """검토 Sonnet 19: 너무 긴 주소는 자르면 다른 곳을 가리킨다 — 그 줄을 버린다."""
    long_host = "c" * 191 + ".local."
    assert pick.rows([Found("a", long_host, 8787, (), "0.15.0")]) == ()


def test_in4_addresses_per_server_are_capped():
    """검토 Opus #4 · Sonnet 17: 한 서버의 주소 수에 상한이 있다(`KNOCK_SEARCH_ADDRS_MAX`)."""
    packets = [answer(ips=(f"192.0.2.{i}",)) for i in range(10, 20)]
    result, _ = run_search(packets, timeout=100.0)
    (f,) = result.found
    assert len(f.ips) == mdns.KNOCK_SEARCH_ADDRS_MAX
    (row,) = pick.rows(
        [Found("a", "a.local.", 8787, tuple(f"192.0.2.{i}" for i in range(10, 30)), "")]
    )
    assert len(row.addresses) == mdns.KNOCK_SEARCH_ADDRS_MAX


def test_in7_servers_over_the_cap_are_counted_and_a_single_row_is_then_not_the_only_one():
    """검토 Sonnet 16: 64대를 넘겨 자른 것은 `dropped` 에 센다. 잘렸으면 한 대로 치지 않는다."""
    result, _ = run_search([answer(f"s{i:03d}") for i in range(70)], timeout=100.0)
    assert len(result.found) == mdns.SEARCH_SERVERS_MAX
    assert result.dropped == 70 - mdns.SEARCH_SERVERS_MAX
    one = Found("a", "a.local.", 8787, (IPS_A,), "0.15.0")
    assert pick.classify(mdns.ServerSearch((one,), None)) == "one"
    assert pick.classify(mdns.ServerSearch((one,), None, dropped=2)) == "several"


def test_read_answer_a_5000_digit_number_is_out_of_range_not_a_crash():
    """검토 Sonnet 11: `int()` 가 4300자리를 넘으면 ValueError 다 — 다시 묻는다."""
    assert pick.read_answer("9" * 5000, 3).kind == "range"
