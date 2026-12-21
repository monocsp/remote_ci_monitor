"""WM20 의 고침 — 맥의 `rcm discover` 가 같은 망의 Windows 메인을 못 찾았다(2026-12-22 실기).

원인은 둘이다. (1) 맥은 두 망에 물려 있다(en0 기본 경로, en1 = Windows 와 같은 LAN). 질의 소켓이
`IP_MULTICAST_IF` 를 정하지 않아 멀티캐스트가 기본 경로 en0 로만 나갔고 en1 쪽 LAN 에는 아무도 묻지
않았다. 인터페이스마다 묻는 것은 Windows 만 했다. (2) Windows 응답기는 인터페이스마다 광고하면서도
같은 바이트(이 컴퓨터의 모든 주소 — WSL `vEthernet` · Tailscale 포함)를 실어 보냈다. 받은 쪽은
`ips[0]` 로 붙으므로 닿지 않는 주소를 고를 수 있다.

고침: 찾기는 모든 OS 에서 IPv4 인터페이스마다 보내고, Windows 응답기는 인터페이스마다 그
인터페이스의 주소 하나만 싣는다. 여러 주소가 오면 답이 온 쪽과 같은 서브넷의 것이 앞선다.
"""

from __future__ import annotations

import socket
import struct
import sys
from types import SimpleNamespace

import pytest

from remote_ci_monitor import mdns, winapi
from remote_ci_monitor.core.mdns import (
    MDNS_GROUP,
    MDNS_PORT,
    SERVICE,
    TYPE_PTR,
    decode,
    encode_query,
    encode_response,
    found_from_records,
)

GROUP = (MDNS_GROUP, MDNS_PORT)
UNICAST_IF = 31  # Windows 의 `IP_UNICAST_IF` — 라우팅 표와 상관없이 나갈 인터페이스를 정한다
IDX = {"wsl": 9, "wifi": 3, "tailscale": 8}  # 윈도우 PC 의 인터페이스 색인
EN0, EN1 = "192.168.10.125", "192.168.0.15"  # 맥: 기본 경로 · 윈도우와 같은 LAN
WIFI, WSL, TAILSCALE = "192.168.0.6", "172.25.64.1", "100.92.99.62"  # 윈도우 PC
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="getifaddrs")


class FakeSocket:
    """보낸 것과 멀티캐스트 인터페이스를 적고, 받을 것을 미리 받아 둔 소켓."""

    def __init__(self, inbox: list[tuple[bytes, tuple[str, int]]] | None = None) -> None:
        self.interface = "0.0.0.0"
        self.unicast_if = 0  # `IP_UNICAST_IF`(Windows) — 단방향 전송이 나갈 인터페이스 색인
        self.fail_unicast_if: set[int] = set()
        self.inbox = list(inbox or [])
        self.sent: list[tuple[str, bytes, tuple[str, int]]] = []
        self.sent_via: list[int] = []  # 보낼 때 맞춰 둔 `IP_UNICAST_IF`

    def setsockopt(self, level: int, option: int, value: bytes) -> None:
        assert level == socket.IPPROTO_IP
        if option == UNICAST_IF:
            self.unicast_if = struct.unpack("!I", value)[0]
            return
        assert option == socket.IP_MULTICAST_IF
        self.interface = socket.inet_ntoa(value)

    def getsockopt(self, level: int, option: int, size: int) -> bytes:
        return socket.inet_aton(self.interface)

    def settimeout(self, value: float | None) -> None:
        pass

    def close(self) -> None:
        pass

    def sendto(self, payload: bytes, dest: tuple[str, int]) -> int:
        if self.unicast_if in self.fail_unicast_if:
            raise OSError(10051, "unreachable")
        self.sent.append((self.interface, payload, dest))
        self.sent_via.append(self.unicast_if)
        return len(payload)

    def recvfrom(self, size: int) -> tuple[bytes, tuple[str, int]]:
        if self.inbox:
            return self.inbox.pop(0)
        raise TimeoutError


class Clock:
    """부를 때마다 조금 앞으로 가는 시계 — 진짜 기다림이 없다."""

    def __init__(self, step: float = 0.25) -> None:
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


def adapter(address: str, *, kind: int = 6, index: int = 1) -> winapi.Adapter:
    return winapi.Adapter(name=f"if{index}", index=index, kind=kind, address=address, up=True)


@pytest.fixture
def mac(monkeypatch) -> SimpleNamespace:
    """두 망에 물린 POSIX(맥)."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(mdns, "interface_ips", lambda: [])
    monkeypatch.setattr(mdns, "posix_interface_ips", lambda: [EN0, EN1], raising=False)
    return SimpleNamespace()


@pytest.fixture
def pc(monkeypatch) -> SimpleNamespace:
    """WSL · Wi-Fi · Tailscale 이 있는 Windows PC."""
    seen = SimpleNamespace(
        adapters=[
            adapter(WSL, kind=6, index=IDX["wsl"]),
            adapter(WIFI, kind=71, index=IDX["wifi"]),
            adapter(TAILSCALE, kind=53, index=IDX["tailscale"]),
        ]
    )
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "ipv4_adapters", lambda: list(seen.adapters))
    return seen


def records_of(packet: bytes):
    return decode(packet)[1]


def a_records(packet: bytes) -> list[str]:
    return [r.data for r in records_of(packet) if r.rtype == 1]


# ── 찾기: 모든 OS 에서 인터페이스마다 ─────────────────────────────────────────


def test_wm20_a_two_homed_mac_asks_on_both_networks_not_only_the_default_route(mac):
    sock = FakeSocket()
    legs: dict[str, OSError | None] = {}
    assert mdns._send_query(sock, b"query", GROUP, legs) is True
    assert [s[0] for s in sock.sent] == ["0.0.0.0", EN0, EN1, "127.0.0.1"]
    assert sock.interface == "0.0.0.0"  # 기본으로 되돌려 둔다
    assert legs == {"lan": None, "loopback": None}


def test_wm20_discover_on_a_mac_sends_the_query_on_every_interface(mac):
    sock = FakeSocket()
    assert mdns.discover(timeout=1.0, sock_factory=lambda: sock, clock=Clock()) == []
    queries = {iface for iface, _payload, _dest in sock.sent}
    assert {EN0, EN1} <= queries, f"asked only on {sorted(queries)}"


def test_wm20_search_servers_on_a_mac_asks_on_every_interface_and_reports_them(mac):
    sock = FakeSocket()
    result = mdns.search_servers(timeout=1.0, sock_factory=lambda: sock, clock=Clock())
    assert {EN0, EN1} <= {iface for iface, _p, _d in sock.sent}
    assert {EN0, EN1} <= set(result.asked or ())


def test_wm20_an_interface_that_cannot_send_does_not_stop_the_others(mac):
    class Flaky(FakeSocket):
        def sendto(self, payload, dest):
            if self.interface == EN0:
                raise OSError(65, "no route")
            return super().sendto(payload, dest)

    sock = Flaky()
    assert mdns._send_query(sock, b"query", GROUP) is True
    assert [s[0] for s in sock.sent] == ["0.0.0.0", EN1, "127.0.0.1"]


def test_wm20_a_mac_whose_interface_list_cannot_be_read_asks_on_the_default_route(
    monkeypatch,
):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(mdns, "interface_ips", lambda: [])
    monkeypatch.setattr(mdns, "posix_interface_ips", lambda: [], raising=False)
    sock = FakeSocket()
    mdns._send_query(sock, b"query", GROUP)
    assert [s[0] for s in sock.sent] == ["0.0.0.0", "127.0.0.1"]


def test_wm20_a_query_that_is_already_on_loopback_is_not_repeated_on_the_interfaces(mac):
    sock = FakeSocket()
    sock.interface = "127.0.0.1"
    mdns._send_query(sock, b"query", GROUP)
    assert [s[0] for s in sock.sent] == ["127.0.0.1"]


@posix_only
def test_wm20_the_real_posix_interface_list_has_no_loopback_and_no_link_local(monkeypatch):
    monkeypatch.undo()  # conftest 의 대역을 걷고 진짜 `getifaddrs` 를 읽는다
    ips = mdns.posix_interface_ips()
    assert len(ips) == len(set(ips))
    assert all(not ip.startswith(("127.", "169.254.")) for ip in ips)
    for ip in ips:
        socket.inet_aton(ip)


def test_wm20_the_posix_interface_list_is_the_up_multicast_ones_with_an_ipv4(monkeypatch):
    up, multicast = 0x1 | 0x40, getattr(mdns, "IFF_MULTICAST", 0x1000)
    rows = [
        ("lo0", up | multicast | 0x8, "127.0.0.1"),  # 루프백
        ("lo", up | multicast | 0x8, "10.255.255.254"),  # 루프백 인터페이스의 127 밖 주소(WSL)
        ("en0", up | multicast, EN0),
        ("en1", up | multicast, EN1),
        ("en1", up | multicast, EN1),  # 같은 주소 두 번
        ("en5", multicast, "198.51.100.4"),  # 내려 있다
        ("en6", up, "198.51.100.5"),  # 멀티캐스트를 못 한다
        ("en7", up | multicast, "169.254.7.7"),  # 링크 로컬
        ("en8", up | multicast, None),  # IPv4 주소가 없다(IPv6 · 링크 행)
    ]
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(mdns, "_ifaddrs_rows", lambda: rows, raising=False)
    assert mdns.posix_interface_ips() == [EN0, EN1]


def test_wm20_a_posix_list_that_cannot_be_read_is_empty(monkeypatch):
    def broken():
        raise OSError("getifaddrs")

    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(mdns, "_ifaddrs_rows", broken, raising=False)
    assert mdns.posix_interface_ips() == []


# ── 광고: 인터페이스마다 그 인터페이스의 주소 하나 ───────────────────────────


class Ending(FakeSocket):
    """받을 것이 떨어지면 `OSError` 를 내 응답기 스레드가 끝난다."""

    def recvfrom(self, size):
        if not self.inbox:
            raise OSError("done")
        return super().recvfrom(size)


def served(pc, inbox=None, *, route=None) -> tuple[FakeSocket, mdns.Responder]:
    """응답기 스레드의 한 바퀴를 소켓 대역 위에서 돈다(받을 것이 떨어지면 끝난다)."""
    sock = Ending(inbox)
    return sock, served_on(pc, sock, route=route)


def served_on(pc, sock: FakeSocket, *, route=None) -> mdns.Responder:
    sock.__class__ = Ending
    one = mdns.Responder(
        "rcm-test",
        "fm.local.",
        8787,
        ips_fn=lambda: [WSL, WIFI, TAILSCALE],
        route_fn=route or (lambda _ip: None),
        clock=Clock(step=10.0),
    )
    one._sock = sock  # type: ignore[assignment]
    one._announces = 1
    one._serve()
    return one


def test_wm20_each_announce_carries_only_the_address_of_the_interface_it_leaves_on(pc):
    sock, _ = served(pc)
    by_interface = {iface: a_records(payload) for iface, payload, _dest in sock.sent}
    assert by_interface == {WSL: [WSL], WIFI: [WIFI], TAILSCALE: [TAILSCALE]}


def test_wm20_the_wsl_and_tailscale_addresses_never_leave_on_the_lan_interface(pc):
    sock, _ = served(pc)
    on_lan = [a_records(payload) for iface, payload, _dest in sock.sent if iface == WIFI]
    assert on_lan == [[WIFI]]


def test_wm20_an_answer_to_a_multicast_query_is_per_interface_too(pc):
    query = encode_query([(SERVICE, TYPE_PTR)])
    sock, _ = served(pc, [(query, ("192.168.0.15", MDNS_PORT))])
    answered = [(iface, a_records(p)) for iface, p, dest in sock.sent if dest == GROUP]
    # 첫 묶음은 announce, 뒤 묶음이 질의에 대한 답이다
    assert answered[-3:] == [(WSL, [WSL]), (WIFI, [WIFI]), (TAILSCALE, [TAILSCALE])]


ASKER = ("192.168.0.15", 51234)  # 5353 이 아닌 포트 — legacy unicast


def unicasts(sock: FakeSocket, dest: tuple[str, int]) -> list[tuple[int, list[str]]]:
    """`dest` 로 간 단방향 답마다 (보낼 때의 `IP_UNICAST_IF`, A 레코드)."""
    return [
        (sock.sent_via[n], a_records(sock.sent[n][1]))
        for n in range(len(sock.sent))
        if sock.sent[n][2] == dest
    ]


def test_wm20_a_unicast_answer_leaves_on_every_interface_with_that_interfaces_own_address(pc):
    # 2026-12-22 실기: 이 PC 는 Tailscale 이 192.168.0.0/24 를 광고해 라우팅 표가 맥으로 가는
    # 길을 Tailscale 로 잡았다. 물은 쪽으로 보내는 답이 기본 길로만 나가면 맥에 닿지 않는다
    query = encode_query([(SERVICE, TYPE_PTR)])
    sock, _ = served(pc, [(query, ASKER)])
    direct = unicasts(sock, ASKER)
    assert direct == [
        (IDX["wsl"], [WSL]),
        (IDX["wifi"], [WIFI]),
        (IDX["tailscale"], [TAILSCALE]),
    ]
    assert sock.unicast_if == 0  # 다음 전송이 기본 길로 가도록 되돌려 둔다


def test_wm20_an_interface_that_cannot_send_the_unicast_answer_does_not_stop_the_others(pc):
    query = encode_query([(SERVICE, TYPE_PTR)])
    sock = FakeSocket([(query, ASKER)])
    sock.fail_unicast_if = {IDX["wsl"], IDX["tailscale"]}
    served_on(pc, sock)
    direct = [a_records(p) for _i, p, dest in sock.sent if dest == ASKER]
    assert direct == [[WIFI]]


def test_wm20_a_unicast_answer_that_no_interface_could_send_falls_back_to_the_plain_send(pc):
    query = encode_query([(SERVICE, TYPE_PTR)])
    sock = FakeSocket([(query, ASKER)])
    sock.fail_unicast_if = set(IDX.values())
    served_on(pc, sock)
    # 인터페이스마다의 전송이 모두 막히면 옛 길(색인 0, 전체 목록) 한 번이다 — 답을 잃지 않는다
    direct = unicasts(sock, ASKER)
    assert direct == [(0, [WSL, WIFI, TAILSCALE])]
    assert sock.unicast_if == 0


def test_wm20_a_unicast_answer_with_no_interface_list_is_one_plain_send_with_every_address(
    pc, monkeypatch
):
    monkeypatch.setattr(mdns, "interface_ips", lambda: [])
    query = encode_query([(SERVICE, TYPE_PTR)])
    sock, _ = served(pc, [(query, ASKER)])
    direct = unicasts(sock, ASKER)
    assert direct == [(0, [WSL, WIFI, TAILSCALE])]


def test_wm20_a_unicast_answer_to_the_same_pc_is_not_steered_to_an_interface(pc):
    query = encode_query([(SERVICE, TYPE_PTR)])
    asker = ("127.0.0.1", 51234)
    sock, _ = served(pc, [(query, asker)], route=lambda _ip: "127.0.0.1")
    direct = unicasts(sock, asker)
    assert direct == [(0, [WSL, WIFI, TAILSCALE])]


def test_wm20_the_answer_handle_builds_for_a_unicast_asker_names_the_address_that_reaches_it(pc):
    one = mdns.Responder(
        "rcm-test",
        "fm.local.",
        8787,
        ips_fn=lambda: [WSL, WIFI, TAILSCALE],
        route_fn=lambda _ip: WIFI,
    )
    out = one.handle(encode_query([(SERVICE, TYPE_PTR)]), ASKER)
    assert out is not None and a_records(out) == [WIFI]


def test_wm20_off_windows_the_answer_keeps_every_address_with_the_reachable_one_first(
    monkeypatch,
):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    one = mdns.Responder(
        "rcm-test",
        "mini.local.",
        8787,
        ips_fn=lambda: ["10.0.0.2", "192.168.0.9"],
        route_fn=lambda _ip: "192.168.0.9",
    )
    out = one.handle(encode_query([(SERVICE, TYPE_PTR)]), ("192.168.0.15", 51234))
    assert out is not None and a_records(out) == ["192.168.0.9", "10.0.0.2"]


# ── 받은 쪽: 답이 온 쪽과 같은 서브넷의 주소가 앞선다 ─────────────────────────


def reply(ips: list[str]) -> bytes:
    return encode_response("rcm-win", "fm.local.", 8851, ips, {"v": "1"})


def test_wm20_found_prefers_the_address_on_the_network_the_answer_came_from(mac):
    packet = reply([WSL, WIFI, TAILSCALE])
    sock = FakeSocket([(packet, (WIFI, MDNS_PORT))])
    (found,) = mdns.discover(timeout=1.0, sock_factory=lambda: sock, clock=Clock())
    assert found.ips[0] == WIFI and found.address == f"http://{WIFI}:8851"
    assert set(found.ips) == {WSL, WIFI, TAILSCALE}


def test_wm20_an_address_on_the_same_subnet_wins_when_the_source_is_not_one_of_them(mac):
    packet = reply(["172.25.64.1", "192.168.0.77"])
    sock = FakeSocket([(packet, ("192.168.0.6", MDNS_PORT))])
    (found,) = mdns.discover(timeout=1.0, sock_factory=lambda: sock, clock=Clock())
    assert found.ips[0] == "192.168.0.77"


def test_wm20_answers_on_two_networks_for_one_server_are_merged_not_dropped(mac):
    first = FakeSocket(
        [
            (reply([WIFI]), (WIFI, MDNS_PORT)),
            (reply(["10.1.1.6"]), ("10.1.1.6", MDNS_PORT)),
        ]
    )
    (found,) = mdns.discover(timeout=1.0, sock_factory=lambda: first, clock=Clock())
    assert set(found.ips) == {WIFI, "10.1.1.6"}


def test_wm20_a_loopback_answer_keeps_the_order_it_came_with(mac):
    packet = reply(["192.168.0.6", "100.92.99.62"])
    sock = FakeSocket([(packet, ("127.0.0.1", MDNS_PORT))])
    (found,) = mdns.discover(timeout=1.0, sock_factory=lambda: sock, clock=Clock())
    assert found.ips == ("192.168.0.6", "100.92.99.62")


def test_wm20_found_records_still_parse_after_the_reorder():
    assert found_from_records(records_of(reply([WIFI])))[0].ips == (WIFI,)
