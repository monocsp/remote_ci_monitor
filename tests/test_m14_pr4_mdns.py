"""M14 PR4 — Windows 의 mDNS 광고와 찾기는 IPv4 인터페이스마다 따로 보낸다
(`docs/m14-workplan.md` §4.1, F29 · F53, 결정 719). WM20 의 단위 쪽.

이 PC 에서 잰 값이 근거다: 기본 경로 인터페이스가 Tailscale 이라 `224.0.0.251` 로 보낸 질의가
Wi-Fi 로는 나가지 않았다. 그래서 Windows 는 인터페이스마다 `IP_MULTICAST_IF` 를 바꿔 가며
보낸다. 목록은 표준 라이브러리 밖의 패키지 없이 `winapi.ipv4_adapters`
(ctypes `GetAdaptersAddresses`)가 읽는다.

`pc` 는 `winapi.IS_WINDOWS` 를 켜고 인터페이스 목록을 가짜로 둔다. 어느 OS 에서나 돈다.
`windows_only` 가 붙은 시험은 진짜 `GetAdaptersAddresses` 를 부른다. 망에 패킷을 내보내지 않는다.
"""

from __future__ import annotations

import ipaddress
import socket
import sys
import threading
from types import SimpleNamespace

import pytest

from remote_ci_monitor import mdns, winapi
from remote_ci_monitor.core.mdns import MDNS_GROUP, MDNS_PORT

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
WIFI, TAILSCALE = "192.0.2.10", "100.64.0.5"
GROUP = (MDNS_GROUP, MDNS_PORT)


def adapter(address: str, *, kind: int = 6, up: bool = True, index: int = 1) -> winapi.Adapter:
    return winapi.Adapter(name=f"if{index}", index=index, kind=kind, address=address, up=up)


class FakeSocket:
    """보낸 것과 멀티캐스트 인터페이스를 적는 소켓."""

    def __init__(self, interface: str = "0.0.0.0", fail_on: set[str] | None = None) -> None:
        self.interface = interface
        self.fail_on = fail_on or set()
        self.sent: list[tuple[str, bytes, tuple[str, int]]] = []
        self.options: list[str] = []

    def setsockopt(self, level: int, option: int, value: bytes) -> None:
        assert (level, option) == (socket.IPPROTO_IP, socket.IP_MULTICAST_IF)
        self.interface = socket.inet_ntoa(value)
        self.options.append(self.interface)

    def getsockopt(self, level: int, option: int, size: int) -> bytes:
        return socket.inet_aton(self.interface)

    def close(self) -> None:
        pass

    def sendto(self, payload: bytes, dest: tuple[str, int]) -> int:
        if self.interface in self.fail_on:
            raise OSError(10051, "unreachable")
        self.sent.append((self.interface, payload, dest))
        return len(payload)


@pytest.fixture
def pc(monkeypatch) -> SimpleNamespace:
    seen = SimpleNamespace(adapters=[adapter(WIFI, kind=71, index=3), adapter(TAILSCALE, kind=53)])
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "ipv4_adapters", lambda: list(seen.adapters))
    return seen


# ── 인터페이스 목록 ──────────────────────────────────────────────────────────


def test_wm20_the_interfaces_to_send_on_are_the_up_ones_with_a_usable_address(pc):
    pc.adapters = [
        adapter(WIFI, kind=71),
        adapter(TAILSCALE, kind=53),
        adapter("127.0.0.1", kind=24),  # 루프백은 따로 다룬다
        adapter("169.254.9.9", kind=6),  # 링크 로컬 — 어디에도 닿지 않는다
        adapter("198.51.100.4", kind=6, up=False),  # 내려 있다
        adapter(WIFI, kind=6),  # 같은 주소가 두 번 — 한 번만
    ]
    assert mdns.interface_ips() == [WIFI, TAILSCALE]


def test_wm20_off_windows_there_is_no_per_interface_list(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(winapi, "ipv4_adapters", lambda: pytest.fail("windows"))
    assert mdns.interface_ips() == []


def test_wm20_a_list_that_cannot_be_read_is_empty_and_the_default_route_stays(pc, monkeypatch):
    def broken():
        raise OSError("no")

    monkeypatch.setattr(winapi, "ipv4_adapters", broken)
    assert mdns.interface_ips() == []


# ── 광고 ─────────────────────────────────────────────────────────────────────


def responder(sock: FakeSocket) -> mdns.Responder:
    one = mdns.Responder("rcm-test", "host.local", 8787, ips_fn=lambda: [WIFI])
    one._sock = sock  # type: ignore[assignment]
    return one


def test_wm20_windows_advertises_on_every_interface_one_after_another(pc):
    sock = FakeSocket()
    responder(sock)._send(b"announce")
    assert sock.sent == [(WIFI, b"announce", GROUP), (TAILSCALE, b"announce", GROUP)]
    assert sock.interface == "0.0.0.0"  # 기본으로 되돌려 둔다


def test_wm20_an_answer_to_a_unicast_asker_is_sent_once_to_that_address(pc):
    sock = FakeSocket()
    responder(sock)._send(b"answer", ("192.0.2.77", 51234))
    assert sock.sent == [("0.0.0.0", b"answer", ("192.0.2.77", 51234))] and sock.options == []


def test_wm20_one_interface_failing_does_not_stop_the_others_or_the_advertising(pc):
    sock = FakeSocket(fail_on={WIFI})
    one = responder(sock)
    one._send(b"announce")
    assert sock.sent == [(TAILSCALE, b"announce", GROUP)]
    assert one.send_failures == 0 and one.error is None  # 하나는 나갔다


def test_wm20_every_interface_failing_counts_as_a_failed_send(pc):
    sock = FakeSocket(fail_on={WIFI, TAILSCALE})
    one = responder(sock)
    one._send(b"a")
    one._send(b"b")
    assert one.send_failures == 2 and one.error and "cannot send on this network" in one.error


def test_wm20_posix_advertises_with_one_send_on_the_default_route(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    sock = FakeSocket()
    responder(sock)._send(b"announce")
    assert sock.sent == [("0.0.0.0", b"announce", GROUP)] and sock.options == []


def test_wm20_the_group_is_joined_on_every_windows_interface(pc, monkeypatch):
    monkeypatch.setattr(mdns, "local_ipv4s", lambda: [WIFI])
    assert mdns.join_addresses() == ["0.0.0.0", WIFI, TAILSCALE, mdns.LOOPBACK_IF]
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert mdns.join_addresses() == ["0.0.0.0", WIFI, mdns.LOOPBACK_IF]


# ── 찾기 ─────────────────────────────────────────────────────────────────────


def test_wm20_a_search_asks_on_every_interface_then_on_loopback(pc):
    sock = FakeSocket()
    legs: dict[str, OSError | None] = {}
    assert mdns._send_query(sock, b"query", GROUP, legs) is True
    assert [s[0] for s in sock.sent] == ["0.0.0.0", WIFI, TAILSCALE, "127.0.0.1"]
    assert sock.interface == "0.0.0.0" and legs == {"lan": None, "loopback": None}


def test_wm20_a_search_whose_default_route_fails_still_asks_on_the_interfaces(pc):
    sock = FakeSocket(fail_on={"0.0.0.0"})
    legs: dict[str, OSError | None] = {}
    assert mdns._send_query(sock, b"query", GROUP, legs) is True
    assert [s[0] for s in sock.sent] == [WIFI, TAILSCALE, "127.0.0.1"]
    assert legs["lan"] is None  # 같은 망에 물었다 — 기본 경로만 막힌 것이다


def test_wm20_a_search_that_reaches_no_interface_reports_the_lan_error(pc):
    sock = FakeSocket(fail_on={"0.0.0.0", WIFI, TAILSCALE})
    legs: dict[str, OSError | None] = {}
    assert mdns._send_query(sock, b"query", GROUP, legs) is True  # 루프백은 나갔다
    assert isinstance(legs["lan"], OSError) and legs["loopback"] is None


def test_wm20_posix_search_is_the_default_route_then_loopback(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    sock = FakeSocket()
    mdns._send_query(sock, b"query", GROUP)
    assert [s[0] for s in sock.sent] == ["0.0.0.0", "127.0.0.1"]


# ── 진짜 Windows ─────────────────────────────────────────────────────────────


@windows_only
def test_wm20_the_real_adapter_list_has_addresses_kinds_and_indexes():
    found = winapi.ipv4_adapters()
    assert found, "this PC has at least a loopback interface"
    for one in found:
        ipaddress.IPv4Address(one.address)  # 읽을 수 있는 주소다
        assert one.index > 0 and isinstance(one.kind, int) and isinstance(one.up, bool)
    assert any(one.address == "127.0.0.1" and one.kind == 24 for one in found)
    ips = mdns.interface_ips()
    assert all(not ip.startswith(("127.", "169.254.")) for ip in ips)
    assert len(ips) == len(set(ips))


@windows_only
def test_wm20_a_real_udp_socket_can_take_each_interface_as_its_multicast_source():
    ips = mdns.interface_ips()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        for ip in ips:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
            assert (
                socket.inet_ntoa(sock.getsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, 4))
                == ip
            )
    finally:
        sock.close()


def test_wm20_the_goodbye_goes_out_on_every_interface_like_the_announce(pc):
    # F7: 끝낼 때의 goodbye(TTL 0)가 기본 경로(Tailscale) 하나로만 나가면 Wi-Fi 쪽 기기는 광고가
    # 사라진 것을 TTL 이 다 될 때까지 모른다
    sock = FakeSocket()
    one = responder(sock)
    one.stop()
    goodbye = one.goodbye()
    assert sock.sent == [(WIFI, goodbye, GROUP), (TAILSCALE, goodbye, GROUP)]
    assert sock.interface == "0.0.0.0"


def test_wm20_each_send_is_made_on_the_interface_set_just_before_it(pc):
    # F7: `IP_MULTICAST_IF` 를 먼저 맞추고 그 위로 보낸다. 보낸 뒤에 맞추면 둘째 인터페이스가 첫째
    # 인터페이스의 길로 나간다
    order: list[str] = []

    class Ordered(FakeSocket):
        def setsockopt(self, level, option, value):
            order.append(f"set {socket.inet_ntoa(value)}")
            super().setsockopt(level, option, value)

        def sendto(self, payload, dest):
            order.append(f"send on {self.interface}")
            return super().sendto(payload, dest)

    responder(Ordered())._send(b"announce")
    assert order == [
        f"set {WIFI}",
        f"send on {WIFI}",
        f"set {TAILSCALE}",
        f"send on {TAILSCALE}",
        "set 0.0.0.0",
    ]


def test_wm20_a_send_holds_the_lock_from_the_first_setting_to_the_last_reset(pc):
    # R2-2: 응답기 스레드의 광고와 stop() 의 goodbye 가 같은 소켓의 `IP_MULTICAST_IF` 를 번갈아
    # 바꾸면 한 패킷이 다른 인터페이스로 나간다 — 한 번의 전송 내내 잠금을 쥐고 있어야 한다
    held: list[bool] = []
    one: mdns.Responder

    class Watching(FakeSocket):
        def setsockopt(self, level, option, value):
            lock = getattr(one, "_send_lock", None)
            held.append(lock is not None and lock.locked())
            super().setsockopt(level, option, value)

        def sendto(self, payload, dest):
            lock = getattr(one, "_send_lock", None)
            held.append(lock is not None and lock.locked())
            return super().sendto(payload, dest)

    one = responder(Watching())
    one._send(b"announce")
    assert held == [True] * 5  # 설정 · 보내기 · 설정 · 보내기 · 되돌리기
    assert not one._send_lock.locked()


def test_wm20_two_threads_sending_at_once_do_not_mix_their_interfaces(pc, monkeypatch):
    # R2-2: A 가 첫 인터페이스에서 보내는 중에 B 가 들어오면, 잠금이 없을 때 B 가 소켓의
    # 인터페이스를 바꿔 놓아 A 의 다음 패킷이 엉뚱한 쪽으로 나간다. B 가 잠금 앞에서 기다린 뒤에야
    # A 를 푼다
    entered, release, b_waits = threading.Event(), threading.Event(), threading.Event()

    class Blocking(FakeSocket):
        def sendto(self, payload, dest):
            if payload == b"A" and not self.sent:
                entered.set()
                assert release.wait(5)
            return super().sendto(payload, dest)

    class Watched:
        """B 가 잠금을 잡으려 할 때 알려 주는 잠금."""

        def __init__(self) -> None:
            self.inner = threading.Lock()

        def acquire(self, *args, **kwargs):
            if threading.current_thread().name == "sender-b":
                b_waits.set()
            return self.inner.acquire(*args, **kwargs)

        def release(self) -> None:
            self.inner.release()

        def locked(self) -> bool:
            return self.inner.locked()

        def __enter__(self):
            self.acquire()
            return self

        def __exit__(self, *exc) -> None:
            self.release()

    sock = Blocking()
    one = responder(sock)
    monkeypatch.setattr(one, "_send_lock", Watched(), raising=False)
    a = threading.Thread(target=one._send, args=(b"A",), name="sender-a")
    b = threading.Thread(target=one._send, args=(b"B",), name="sender-b")
    a.start()
    assert entered.wait(5)
    b.start()
    assert b_waits.wait(5), "B never reached the send lock"
    release.set()
    a.join(5)
    b.join(5)
    assert sock.sent == [
        (WIFI, b"A", GROUP),
        (TAILSCALE, b"A", GROUP),
        (WIFI, b"B", GROUP),
        (TAILSCALE, b"B", GROUP),
    ]


def test_wm20_stop_ends_the_responder_thread_before_it_says_goodbye(pc):
    # R2-2: 스레드가 아직 광고를 보내는 중에 goodbye 를 보내면 둘이 소켓을 두고 다툰다
    order: list[str] = []

    class Ordered(FakeSocket):
        def sendto(self, payload, dest):
            order.append("send")
            return super().sendto(payload, dest)

    class Thread:
        def join(self, timeout=None):
            order.append("join")

    one = responder(Ordered())
    one._thread = Thread()  # type: ignore[assignment]
    one.stop()
    assert order == ["join", "send", "send"]
