"""M8 PR1: 코디네이터 찾기 — `mdns.search_servers` · `core/pick.py` · 시험이 LAN 에 묻지 않는 고정물
(docs/m8-workplan.md §4.3 · §7.1 의 IN4 · IN5 · IN7 · IN13 · IN148).

소켓은 가짜뿐이다. 진짜 망에 질의를 보내지 않는다. 시계는 가짜 소켓이 읽을 때마다 손으로 민다.
setup 이 이 모듈을 쓰는 길(IN1~IN3 · IN6 · IN10~IN15)은 `tests/test_setup_pick_m8.py` 다.
"""

from __future__ import annotations

import errno
import socket
from typing import Any

import pytest

from remote_ci_monitor import mdns
from remote_ci_monitor.core import pick
from remote_ci_monitor.core.mdns import Found, encode_response, instance_name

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
            return self.packets.pop(0), ("192.0.2.10", 5353)
        self.clock.t += 10.0
        raise TimeoutError("timed out")

    def close(self) -> None:
        self.closed = True


def answer(
    name: str = "build-01",
    port: int = 8787,
    ips: tuple[str, ...] = (IPS_A,),
    version: str = "0.15.0",
) -> bytes:
    """서버 하나가 보내는 mDNS 응답 패킷(PTR · SRV · TXT · A)."""
    return encode_response(
        instance_name(name),
        f"{name}.local.",
        port,
        list(ips),
        {"name": name, "v": version, "lanes": "2"},
    )


def run_search(packets: list[bytes], **kw: Any) -> tuple[mdns.ServerSearch, FakeSock]:
    clock = Clock()
    sock = FakeSock(packets, clock, **kw)
    result = mdns.search_servers(timeout=1.5, sock_factory=lambda: sock, clock=clock)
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
    b = Found("build-01", "y.local.", 8787, (IPS_B,), "0.15.0")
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


def test_in13_a_dirty_host_name_is_cleaned_too():
    """주소 칸의 글(호스트 이름만 있는 답)도 같은 규칙으로 정리한다."""
    f = Found("a", "ho\x1bst\n.local.", 8787, (), "0.15.0")
    (row,) = pick.rows([f])
    assert "\x1b" not in row.url and "\n" not in row.url
    assert "\x1b" not in pick.row_line(1, row)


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
