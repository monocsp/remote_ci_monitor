"""mDNS/DNS-SD 소켓 쪽(M5c) — 서버의 응답기 스레드와 클라이언트의 질의기.

- 응답기: UDP `0.0.0.0:5353`(SO_REUSEADDR/SO_REUSEPORT — macOS mDNSResponder · avahi 와 공존),
  `224.0.0.251` 가입 — 인터페이스마다(멀티홈 서버: 유선 + Wi-Fi 어느 쪽 질의든 듣는다). 우리
  서비스에 대한 질의에만 답한다. 시작 announce 2회, 종료 goodbye. A 레코드는 질의자에게 가는
  인터페이스의 주소를 맨 앞에 — 노트북은 첫 A 로 붙는다. 루프백에도 가입한다(아래).
- 질의기: 임의 포트에서 PTR 질의를 멀티캐스트하고 timeout 동안 응답을 모은다. 표준 라이브러리만.
  질의는 기본 경로 한 번에 더해 IPv4 인터페이스마다 따로 보낸다(`IP_MULTICAST_IF`, 모든 OS —
  두 망에 물린 맥이 기본 경로가 아닌 쪽 LAN 의 서버를 못 찾던 것, WM20 실기 2026-12-22).
  같은 질의를 루프백 인터페이스로 한 번 더 보낸다 — 같은 호스트의 서버가 LAN 인터페이스로 오는
  멀티캐스트를 받지 못해도(실측 2026-11-26: macOS 에서 터미널로 띄운 서버는 en0 로 온 질의를 하나도
  못 받았고 lo0 로 온 것은 받았다) 루프백으로 듣고 답한다.
- 소켓은 `sock_factory` 로 바꿔 끼울 수 있다(테스트 · 다른 포트).
- knock(M5w §4.2 · §4.4): 서버 응답기의 `on_query` 훅은 서버 서비스의 PTR · ANY 질의를 보낸
  주소를 넘긴다(조회자 기록, 결정 394). 답 바이트는 그대로다. 기기 쪽 알림은 `KnockResponder`
  (같은 스레드 · 송신 · 속도 상한, 레코드와 답하는 질의만 다르다), 서버의 검색은 `search_knocks`
  다. `search_knocks` 는 실패를 errno 이름으로 돌려준다(결정 406). `discover()` 는 그대로다.
- 코디네이터 찾기(M8 §4.3): `search_servers` 는 `discover` 와 같은 질의에 `search_knocks` 와 같은
  오류 보고를 더한다. 막힘(`error`)과 없음(`found` 가 빔)을 가르고 한 서버의 주소들을 합친다.
  `rcm setup` 의 역할 없는 길이 `World.search` 로 부른다.
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import ipaddress
import socket
import struct
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from remote_ci_monitor import winapi
from remote_ci_monitor.core import pick
from remote_ci_monitor.core.knock import knock_instance_label, knock_txt
from remote_ci_monitor.core.mdns import (
    KNOCK_SERVICE,
    MDNS_GROUP,
    MDNS_PORT,
    SERVICE,
    TYPE_PTR,
    Found,
    Knock,
    MdnsError,
    RateLimiter,
    asks_for_service,
    decode,
    encode_goodbye,
    encode_knock_response,
    encode_query,
    encode_response,
    found_from_records,
    is_query,
    knock_goodbye,
    knock_instance_name,
    knocks_from_records,
    order_ipv4s,
    query_id,
    should_answer,
    should_answer_knock,
)

RECV_SIZE = 2048
ANNOUNCE_TIMES = 2
#: 로컬 네트워크로 못 나갈 때의 errno. macOS 는 Local Network 권한이 없는 프로세스의
#: LAN 트래픽을 멀티캐스트든 유니캐스트든 EHOSTUNREACH 로 막는다(launchd 서비스는 기본 거부).
BLOCKED_CODES = frozenset({"EHOSTUNREACH", "ENETUNREACH", "EPERM", "EACCES"})
LOCAL_NETWORK_HINT = (
    "macOS needs Local Network permission for this process "
    "(System Settings > Privacy & Security > Local Network); launchd services are denied by default"
)
SEND_ERROR = "cannot send on this network: "
#: 이만큼 연속으로 실패하면 광고가 실제로 안 되는 것으로 보고 health 에 올린다.
SEND_FAILURES_BEFORE_ERROR = 2
#: 같은 호스트의 서버와 질의기가 만나는 인터페이스
LOOPBACK_IF = "127.0.0.1"
#: `getifaddrs` 의 `ifa_flags`. 올라와 있고 달려 있는 인터페이스만 묻는다. `IFF_MULTICAST` 만
#: OS 마다 값이 다르다(Linux 0x1000, macOS · BSD 0x8000)
IFF_UP = 0x1
IFF_LOOPBACK = 0x8
IFF_RUNNING = 0x40


def _bsd_like(platform: str) -> bool:
    return platform == "darwin" or "bsd" in platform


def _multicast_flag(platform: str) -> int:
    """플랫폼 이름으로 고른 `IFF_MULTICAST`: macOS · BSD 0x8000, 그 밖(Linux)은 0x1000."""
    return 0x8000 if _bsd_like(platform) else 0x1000


_BSD_LIKE = _bsd_like(sys.platform)
IFF_MULTICAST = _multicast_flag(sys.platform)
#: Windows 의 `IP_UNICAST_IF` — 단방향(unicast) 전송이 나갈 인터페이스를 라우팅 표와 상관없이
#: 정한다. IPv4 는 색인을 네트워크 바이트 순서로 준다. Python 의 `socket` 모듈에는 이름이 없다
IP_UNICAST_IF = 31
#: 검색 한 번에서 knock id 하나에 남기는 출발 주소 수(목록 행의 `addrs` 상한과 같다, §4.4)
KNOCK_SEARCH_ADDRS_MAX = 4


def errno_name(error: OSError) -> str:
    """OSError 의 errno 이름(`EHOSTUNREACH` 등). errno 가 없으면 예외 종류 이름."""
    if error.errno is None:
        return type(error).__name__
    return errno.errorcode.get(error.errno, str(error.errno))


def _multicast_socket(port: int, *, bind_ip: str = "0.0.0.0", loop: bool = True) -> socket.socket:
    """그룹에 가입한 UDP 소켓. 같은 포트를 다른 데몬과 나눠 듣는다. 실패하면 소켓을 닫고 OSError."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        s.bind((bind_ip, port))
        # 그룹 가입 — 기본 인터페이스(INADDR_ANY)에 더해 주소가 있는 인터페이스마다 한 번씩.
        # INADDR_ANY 만 가입하면 기본 경로 인터페이스에서만 듣는다(실측: 유선 + Wi-Fi 멀티홈
        # 서버가 Wi-Fi 쪽 질의를 못 들었다). 루프백에도 — LAN 쪽 멀티캐스트를 받지 못하는
        # 프로세스라도 같은 호스트의 질의기에는 답한다. 이미 가입한 인터페이스는 EADDRINUSE — 무시.
        # 루프백 가입은 덤이다 — 세지 않는다. 실제 인터페이스 가입이 하나도 안 되면(오프라인 ·
        # 기본 경로 없음) 루프백만 되어도 광고는 꺼진 것으로 올린다(`start()` False + `error`).
        joined = 0
        failure: OSError | None = None
        for iface in join_addresses():
            mreq = struct.pack("4s4s", socket.inet_aton(MDNS_GROUP), socket.inet_aton(iface))
            try:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            except OSError as e:
                if iface != LOOPBACK_IF:
                    failure = e
                continue
            joined += iface != LOOPBACK_IF
        if not joined:
            raise failure if failure is not None else OSError("cannot join the multicast group")
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1 if loop else 0)
    except OSError:
        s.close()
        raise
    return s


def _usable_adapters() -> list[winapi.Adapter]:
    """올라와 있고 루프백도 링크 로컬(169.254/16)도 아닌 Windows 인터페이스의 주소 하나씩. 같은
    주소는 한 번이다. POSIX 와 목록을 못 읽을 때는 빈 목록."""
    if not winapi.IS_WINDOWS:
        return []
    try:
        adapters = winapi.ipv4_adapters()
    except OSError:
        return []
    found: list[winapi.Adapter] = []
    for one in adapters:
        usable = one.up and one.kind != winapi.IF_TYPE_LOOPBACK
        if usable and not one.address.startswith(("127.", "169.254.")):
            if all(one.address != other.address for other in found):
                found.append(one)
    return found


def interface_ips() -> list[str]:
    """Windows 에서 멀티캐스트를 따로 보낼 IPv4 인터페이스의 주소들(M17 결정 757). 올라와 있고
    루프백도 링크 로컬(169.254/16)도 아닌 것만이다. 같은 주소는 한 번이다. POSIX 와 목록을
    못 읽을 때는 빈 목록이고, 그때는 기본 경로 한 번이다."""
    return [one.address for one in _usable_adapters()]


def interface_indexes() -> dict[str, int]:
    """`interface_ips()` 의 주소마다 그 인터페이스의 색인(`IP_UNICAST_IF` 에 준다)."""
    return {one.address: one.index for one in _usable_adapters()}


def on_link_interfaces(asker: str) -> list[tuple[str, int]]:
    """질의자 `asker` 와 이어진 Windows 인터페이스의 (주소, 색인): 서브넷이 질의자의 주소를 품은
    것이다(RFC 6762 §11 — 이어진 질의자에게만 답한다). 서브넷 길이를 모르는 것(0), 가상(53) ·
    터널(131) 종류는 서브넷이 품어도 뺀다."""
    try:
        target = ipaddress.ip_address(asker)
    except ValueError:
        return []
    skipped = (winapi.IF_TYPE_VIRTUAL, winapi.IF_TYPE_TUNNEL)
    found: list[tuple[str, int]] = []
    for one in _usable_adapters():  # 질의 하나에 어댑터 목록을 한 번만 읽는다
        if one.kind in skipped or not 1 <= one.prefix <= 32:
            continue
        if target in ipaddress.ip_network(f"{one.address}/{one.prefix}", strict=False):
            found.append((one.address, one.index))
    return found


class _IfAddrs(ctypes.Structure):
    pass


_IfAddrs._fields_ = [
    ("next", ctypes.POINTER(_IfAddrs)),
    ("name", ctypes.c_char_p),
    ("flags", ctypes.c_uint),
    ("addr", ctypes.c_void_p),
    ("netmask", ctypes.c_void_p),
    ("dest", ctypes.c_void_p),
    ("data", ctypes.c_void_p),
]


def _sockaddr_ipv4(raw: bytes, *, bsd: bool = _BSD_LIKE) -> str | None:
    """`sockaddr` 의 앞 8바이트에서 IPv4 주소. BSD · macOS 는 `sin_len`(1바이트) 뒤에
    `sin_family`(1바이트)가 오고, Linux 는 `sin_family` 가 2바이트다. 계열이 IPv4 가 아니면
    (링크 · IPv6) None."""
    family = raw[1] if bsd else int.from_bytes(raw[:2], sys.byteorder)
    if family != socket.AF_INET:
        return None
    return ".".join(str(part) for part in raw[4:8])


def _libc() -> Any:
    """`getifaddrs` · `freeifaddrs` 를 가진 C 라이브러리. 없으면 `OSError`."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.getifaddrs.argtypes = [ctypes.POINTER(ctypes.POINTER(_IfAddrs))]
        libc.getifaddrs.restype = ctypes.c_int
        libc.freeifaddrs.argtypes = [ctypes.POINTER(_IfAddrs)]
        libc.freeifaddrs.restype = None
    except (AttributeError, TypeError, OSError) as e:
        raise OSError(f"getifaddrs is not available: {e}") from e
    return libc


def _ifaddrs_rows() -> list[tuple[str, int, str | None]]:
    """POSIX 의 `getifaddrs`(표준 라이브러리 밖의 패키지 없이 ctypes) — 주소마다 (인터페이스 이름,
    플래그, IPv4 주소). IPv4 가 아닌 행(링크 · IPv6)의 주소는 None 이다. 못 읽으면 `OSError`."""
    libc = _libc()
    head = ctypes.POINTER(_IfAddrs)()
    if libc.getifaddrs(ctypes.byref(head)) != 0:
        code = ctypes.get_errno()
        raise OSError(code, "getifaddrs failed")
    rows: list[tuple[str, int, str | None]] = []
    try:
        entry = head
        while entry:
            one = entry.contents
            address: str | None = None
            if one.addr:
                # sockaddr_in 의 앞 8바이트: 길이 · 계열 · 포트 · 주소
                address = _sockaddr_ipv4(ctypes.string_at(one.addr, 8))
            name = one.name.decode("ascii", "replace") if one.name else ""
            rows.append((name, int(one.flags), address))
            entry = one.next
    finally:
        libc.freeifaddrs(head)
    return rows


def posix_interface_ips() -> list[str]:
    """POSIX(맥 · Linux)에서 질의를 따로 보낼 IPv4 인터페이스의 주소들. 올라와 있고 달려 있고
    멀티캐스트를 하는 것 가운데 루프백도 링크 로컬(169.254/16)도 아닌 것이다. 같은 주소는 한
    번이다. Windows 와 목록을 못 읽을 때는 빈 목록이고, 그때는 기본 경로 한 번이다."""
    if winapi.IS_WINDOWS:
        return []
    try:
        rows = _ifaddrs_rows()
    except (OSError, AttributeError, ValueError, TypeError):
        return []
    found: list[str] = []
    want = IFF_UP | IFF_RUNNING | IFF_MULTICAST
    for _name, flags, address in rows:
        if address is None or flags & want != want or flags & IFF_LOOPBACK:
            continue
        if address.startswith(("127.", "169.254.")) or address in found:
            continue
        found.append(address)
    return found


def query_interface_ips() -> list[str]:
    """찾기가 질의를 따로 보낼 인터페이스의 주소들 — Windows 는 `GetAdaptersAddresses`, 그 밖은
    `getifaddrs`. 비면 기본 경로 한 번이다."""
    return interface_ips() if winapi.IS_WINDOWS else posix_interface_ips()


def join_addresses() -> list[str]:
    """그룹에 가입할 인터페이스 주소들: 기본 · 이 컴퓨터의 주소들 · (Windows 는 인터페이스마다) ·
    루프백. 같은 주소는 한 번이다."""
    found: list[str] = []
    for address in ("0.0.0.0", *local_ipv4s(), *interface_ips(), LOOPBACK_IF):
        if address not in found:
            found.append(address)
    return found


def _source_ipv4_for(peer_ip: str, port: int = MDNS_PORT) -> str | None:
    """`peer_ip` 로 갈 때 커널이 고르는 출발 주소(라우팅 표 그대로 — 패킷은 나가지 않는다).
    멀티홈 서버가 질의자와 같은 네트워크의 주소를 A 레코드 맨 앞에 싣는 근거. 모르면 None."""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return None
    try:
        probe.connect((peer_ip, port))
        ip = probe.getsockname()[0]
        return ip or None
    except OSError:
        return None
    finally:
        probe.close()


def _hostname_ipv4s() -> list[str]:
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    return [info[4][0] for info in infos]


def local_ipv4s() -> list[str]:
    """이 머신의 비루프백 IPv4 들(발견 응답의 A 레코드). 순서가 곧 `Found.address` 다 — 기본 경로
    인터페이스(멀티캐스트 그룹으로 나가는 쪽)의 주소가 먼저, 그다음 LAN → Tailscale(100.64/10) →
    링크로컬(`order_ipv4s`). 실패하면 빈 목록."""
    return order_ipv4s(_hostname_ipv4s(), first=_source_ipv4_for(MDNS_GROUP))


class Responder:
    """서버 쪽 광고. `handle` 은 소켓 없이도 시험할 수 있다(패킷 → 응답 바이트 또는 None).

    `on_query(addr)` 는 서버 서비스의 PTR · ANY 질문이 든 질의마다 불린다(`asks_for_service`,
    M5w 결정 394). 속도 상한과 무관하게 부르고, 훅이 던진 예외는 삼킨다. 답 바이트는 훅이 있든
    없든 같다."""

    def __init__(
        self,
        instance: str,
        host: str,
        port: int,
        *,
        ips_fn: Callable[[], list[str]] = local_ipv4s,
        txt_fn: Callable[[], dict[str, str]] | None = None,
        log: Callable[[str], None] | None = None,
        mdns_port: int = MDNS_PORT,
        sock_factory: Callable[[], socket.socket] | None = None,
        clock: Callable[[], float] = time.monotonic,
        route_fn: Callable[[str], str | None] = _source_ipv4_for,
        on_query: Callable[[Any], None] | None = None,
    ):
        self.instance = instance
        self.host = host
        self.port = port
        self.ips_fn = ips_fn
        self.txt_fn = txt_fn or (lambda: {})
        self.log = log or (lambda msg: None)
        self.mdns_port = mdns_port
        self.sock_factory = sock_factory or (lambda: _multicast_socket(mdns_port))
        self.clock = clock
        self.route_fn = route_fn  # 질의자 IP → 그쪽으로 나가는 우리 주소(멀티홈: 첫 A 로)
        self.on_query = on_query  # 조회자 기록(서버 서비스의 PTR · ANY 질의를 보낸 주소)
        self._hook_failed = False
        self.limiter = RateLimiter()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        # Windows 의 인터페이스별 전송은 소켓의 `IP_MULTICAST_IF` 를 바꿔 가며 보낸다 — 응답기
        # 스레드와 stop() 이 동시에 보내도 한 번의 전송이 끝나야 다음이 시작한다
        self._send_lock = threading.Lock()
        self.error: str | None = None
        self.answered = 0
        self.send_failures = 0  # 연속 송신 실패 수(성공하면 0)
        self._last_send_code: str | None = None  # 같은 errno 를 로그에 반복하지 않으려고
        # 스레드가 보낼 announce 수와 첫 announce 까지의 초. knock 응답기는 첫 announce 를
        # start() 에서 직접 보내므로 둘을 바꾼다
        self._announces = ANNOUNCE_TIMES
        self._first_announce_delay = 0.0

    # ── 규칙 ────────────────────────────────────────────────────────────────

    def _should_answer(self, questions: list[Any]) -> bool:
        return should_answer(questions, self.instance, self.host)

    def goodbye(self) -> bytes:
        """떠날 때 보내는 바이트(TTL 0)."""
        return encode_goodbye(self.instance, self.host, self.port)

    def response(
        self, query_id: int = 0, *, prefer: str | None = None, only: str | None = None
    ) -> bytes:
        """응답 바이트. `prefer` 가 우리 주소 중 하나면 그것을 첫 A 로(질의자가 닿는 주소).
        `only` 가 있으면 A 레코드는 그 주소 하나뿐이다 — Windows 가 인터페이스마다 그 인터페이스의
        주소만 싣는다(받은 쪽이 `ips[0]` 로 붙어도 닿지 않는 WSL · Tailscale 주소를 고르지
        않는다)."""
        if only:
            ips = [only]  # 주소 목록은 읽지 않는다
        else:
            ips = list(self.ips_fn())
            if prefer and prefer in ips:
                ips = [prefer, *(ip for ip in ips if ip != prefer)]
        return encode_response(
            self.instance, self.host, self.port, ips, self.txt_fn(), query_id=query_id
        )

    def handle(self, packet: bytes, addr: Any = None) -> bytes | None:
        """질의(QR=0)이고 우리 이름을 묻고 속도 상한 안이면 응답 바이트, 아니면 None. 예외는 나가지
        않는다 — 응답기 스레드는 어떤 패킷·콜백에도 죽지 않는다."""
        if not is_query(packet):
            return None
        try:
            questions, _ = decode(packet)
        except MdnsError:
            return None
        if self.on_query is not None and addr and asks_for_service(questions):
            try:
                self.on_query(addr)
            except Exception as e:  # noqa: BLE001 — 기록이 실패해도 답은 나간다
                if not self._hook_failed:  # 질의 홍수에 로그가 같은 줄로 차지 않게 한 번만
                    self._hook_failed = True
                    # 메시지는 바깥 값(주소 · 패킷의 글)을 담을 수 있어 종류 이름만 싣는다
                    self.log(f"mdns: query hook failed: {type(e).__name__}")
        if not self._should_answer(questions):
            return None
        if not self.limiter.allow(self.clock()):
            return None
        self.answered += 1
        # 5353 이 아닌 포트에서 온 질의는 legacy unicast — 응답에 질의 id 를 되돌려 준다
        # (RFC 6762 §6.7)
        legacy = bool(addr) and addr[1] != self.mdns_port
        prefer: str | None = None
        if addr:
            try:
                prefer = self.route_fn(addr[0])
            except Exception:  # noqa: BLE001 — 라우팅을 못 알아내면 기본 순서
                prefer = None
        try:
            # Windows 는 물은 쪽에 닿는 우리 주소 하나만 싣는다(인터페이스마다 광고하는 것과 같은
            # 규칙): 길이 알려 준 우리 주소, 아니면 목록의 맨 앞(LAN 이 먼저다) 하나. 전체 목록은
            # 같은 PC 의 질의기(루프백)에만 간다
            only: dict[str, str] = {}
            if legacy and winapi.IS_WINDOWS and not str(addr[0]).startswith("127."):
                one = self._narrowed_address(prefer)
                if one:
                    only = {"only": one}
            return self.response(query_id=query_id(packet) if legacy else 0, prefer=prefer, **only)
        except MdnsError as e:
            self.log(f"mdns: cannot build response: {e}")
            return None
        except Exception as e:  # noqa: BLE001 — ips_fn/txt_fn 이 무엇을 던져도 응답기는 산다
            self.log(f"mdns: cannot build response: {type(e).__name__}: {e}")
            return None

    # ── 스레드 ──────────────────────────────────────────────────────────────

    def _narrowed_address(self, route: str | None) -> str | None:
        """길이 알려 준 우리 주소 `route`, 우리 주소가 아니거나 모르면 `ips_fn` 의 맨 앞(LAN 이
        먼저다). 목록이 비면 None. 인터페이스를 가르지 못하는 Windows 의 전송이 전체 목록 대신
        싣는 주소 하나다."""
        ours = list(self.ips_fn())
        return route if route in ours else (ours[0] if ours else None)

    def _route_address(self, peer: str) -> str | None:
        try:
            return self._narrowed_address(self.route_fn(peer))
        except Exception:  # noqa: BLE001 — 라우팅을 못 알아내면 목록 맨 앞
            return self._narrowed_address(None)

    def _own_address_response(self, ip: str | None) -> bytes:
        """인터페이스 `ip` 로 나가는 광고 — 그 인터페이스의 주소 하나만 싣는다. `ip` 가 None 이면
        (인터페이스를 가르지 못할 때) 전체 목록이다."""
        return self.response(only=ip) if ip else self.response()

    def _answer_with(self, out: bytes) -> Callable[[str | None], bytes]:
        """멀티캐스트 질의의 답: 인터페이스를 알면 그 주소 하나, 모르면 `handle` 이 만든 `out`."""
        return lambda ip: self._own_address_response(ip) if ip else out

    def _unicast_answer_with(self, out: bytes, qid: int) -> Callable[[str | None], bytes]:
        """legacy unicast 의 답: 인터페이스를 알면 그 주소 하나(질의 id 를 되돌려 준다), 모르면
        `out`."""
        return lambda ip: self.response(query_id=qid, only=ip) if ip else out

    def _send(
        self,
        payload: bytes | Callable[[str | None], bytes],
        addr: tuple[str, int] | None = None,
    ) -> None:
        """멀티캐스트(기본)나 질의자에게 그대로. 실패는 errno 이름으로 남긴다 — 「OSError」만으로는
        무엇이 막았는지 알 수 없다(실측: macOS launchd 서비스의 EHOSTUNREACH). `payload` 가 함수면
        Windows 의 인터페이스별 전송이 그 인터페이스의 주소로 부르고, 그 밖에는 None 으로 부른다."""
        if self._sock is None:
            return
        try:
            if addr is None and winapi.IS_WINDOWS:
                self._send_on_every_interface(payload)
            elif callable(payload) and winapi.IS_WINDOWS and not str(addr[0]).startswith("127."):
                # 인터페이스를 가르는 답(함수)만 인터페이스마다 보낸다. 같은 PC 의 질의기에는
                # 라우팅이 필요 없다
                self._send_unicast_on_every_interface(payload, addr)
            else:
                body = payload(None) if callable(payload) else payload
                self._sock.sendto(body, addr or (MDNS_GROUP, self.mdns_port))
        except OSError as e:
            self._send_failed(e)
            return
        except Exception as e:  # noqa: BLE001 — 답을 만들다 무엇이 나와도 응답기 스레드는 산다
            self.log(f"mdns: cannot build response: {type(e).__name__}: {e}")
            if self.error is None:  # 첫 오류만 — `/api/health` 의 advertise.error 가 이유를 말한다
                self.error = f"{type(e).__name__}: {e}"
            return
        self.send_failures = 0
        self._last_send_code = None
        if self.error is not None and self.error.startswith(SEND_ERROR):
            self.error = None

    def _send_on_every_interface(self, payload: bytes | Callable[[str | None], bytes]) -> None:
        """Windows: 기본 경로가 Tailscale 같은 가상 인터페이스라 멀티캐스트가 Wi-Fi 로 나가지
        않는다(F53). 인터페이스마다 `IP_MULTICAST_IF` 를 바꿔 가며 보내고 기본으로 되돌린다.
        하나라도 나갔으면 보낸 것이다. 목록이 비면 기본 경로 한 번이다. 다 실패하면 처음 오류를
        올린다. `payload` 가 함수면 인터페이스마다 그 주소로 불러 그 인터페이스의 주소만 싣는다
        (WM20 실기: 한 답에 WSL · Tailscale 주소까지 실려 맥이 닿지 않는 주소를 고를 수 있었다)."""
        sock = self._sock
        assert sock is not None
        group = (MDNS_GROUP, self.mdns_port)
        ips = interface_ips()
        if not ips:
            # 인터페이스를 가르지 못하면 기본 길로 한 번이다. 그때도 전체 목록이 아니라 기본 길의
            # 주소(길이 알려 준 것)나 목록 맨 앞 하나만 싣는다
            body = payload(self._route_address(MDNS_GROUP)) if callable(payload) else payload
            sock.sendto(body, group)
            return
        sent = False
        first: OSError | None = None
        with self._send_lock:
            try:
                for ip in ips:
                    try:
                        sock.setsockopt(
                            socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip)
                        )
                        sock.sendto(payload(ip) if callable(payload) else payload, group)
                        sent = True
                    except OSError as e:
                        first = first or e
            finally:  # 답을 만들다 다른 예외가 나도 소켓을 기본 인터페이스로 되돌린다
                with contextlib.suppress(OSError):
                    sock.setsockopt(
                        socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton("0.0.0.0")
                    )
        if not sent and first is not None:
            raise first

    def _send_unicast_on_every_interface(
        self, payload: Callable[[str | None], bytes], addr: tuple[str, int]
    ) -> None:
        """Windows: 5353 이 아닌 포트에서 온 질의(legacy unicast)의 답은 물은 주소로 간다. 기본은
        라우팅 표를 따라 나가는데, 이 PC 에서는 Tailscale 이 192.168.0.0/24 를 경로로 광고해
        같은 LAN 의 맥으로 가는 길이 Tailscale 로 잡혔다(2026-12-22 실기: 답 4개가 맥에 하나도
        닿지 않았다). 그래서 서브넷이 물은 주소를 품은 인터페이스(`on_link_interfaces`)로만
        `IP_UNICAST_IF` 로 길을 정해 그 인터페이스의 주소 하나만 실어 보낸다(RFC 6762 §11 —
        이어진 질의자에게만, 터널 · 가상 인터페이스로는 보내지 않는다). 이어진 인터페이스가 없거나
        보낸 것이 하나도 없으면 라우팅을 따르는 한 번이다. 그 답은 `payload(None)`, 곧 길이 알려 준
        우리 주소나 목록 맨 앞 하나만 싣는다. 전체 목록이 아니다."""
        sock = self._sock
        assert sock is not None
        targets = on_link_interfaces(str(addr[0]))
        sent = False
        with self._send_lock:
            try:
                for ip, index in targets:
                    try:
                        sock.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack("!I", index))
                        sock.sendto(payload(ip), addr)
                        sent = True
                    except OSError:
                        continue
            finally:  # 답을 만들다 다른 예외가 나도 길을 정해 둔 채로 두지 않는다
                if targets:
                    with contextlib.suppress(OSError):
                        sock.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack("!I", 0))
            if not sent:
                sock.sendto(payload(None), addr)

    def _send_failed(self, e: OSError) -> None:
        code = errno.errorcode.get(e.errno or 0, str(e.errno))
        self.send_failures += 1
        if code != self._last_send_code:
            hint = ""
            if code in BLOCKED_CODES and sys.platform == "darwin":
                hint = f" — {LOCAL_NETWORK_HINT}"
            self.log(f"mdns: send failed: {code}{hint}")
            self._last_send_code = code
        if self.send_failures >= SEND_FAILURES_BEFORE_ERROR:
            self.error = f"{SEND_ERROR}{code}"

    def _loop(self) -> None:
        try:
            self._serve()
        except Exception as e:  # noqa: BLE001 — 스레드가 조용히 죽지 않게: 로그 + error(health 에)
            self.error = f"{type(e).__name__}: {e}"
            self.log(f"mdns: responder stopped — {self.error}")

    def _serve(self) -> None:
        assert self._sock is not None
        self._sock.settimeout(0.2)
        # announce 는 recv 루프 안에서 시각으로 — 시작 직후에도 질의에 바로 답한다(실측: 2초 귀먹음)
        announces_left = self._announces
        next_announce = self.clock() + self._first_announce_delay
        while not self._stop.is_set():
            if announces_left and self.clock() >= next_announce:
                self._send(self._own_address_response)
                announces_left -= 1
                next_announce = self.clock() + 1.0
            try:
                packet, addr = self._sock.recvfrom(RECV_SIZE)
            except TimeoutError:
                continue
            except OSError:
                break
            out = self.handle(packet, addr)
            if out is None:
                continue
            if addr and addr[1] != self.mdns_port:  # legacy unicast: 물어본 그 주소로
                self._send(self._unicast_answer_with(out, query_id(packet)), addr)
            else:
                # 멀티캐스트 질의의 답도 인터페이스마다 그 주소로(`handle` 이 만든 `out` 은 Windows
                # 밖의 한 번짜리 전송에 쓴다)
                self._send(self._answer_with(out))

    def start(self) -> bool:
        """소켓을 열고 스레드를 띄운다. 못 열면 False + `error`(발견은 부가 기능 — 서버는 계속)."""
        try:
            self._sock = self.sock_factory()
        except OSError as e:
            self.error = f"{type(e).__name__}: {e}"
            self.log(f"mdns: advertise off — {self.error}")
            return False
        self._thread = threading.Thread(target=self._loop, name="rcm-mdns", daemon=True)
        self._thread.start()
        self.log(f"mdns: advertising {self.instance} on port {self.port}")
        return True

    def stop(self) -> None:
        self._stop.set()
        # 스레드가 끝난 뒤에 goodbye 를 보낸다 — 아직 광고를 보내는 중이면 둘이 소켓을 두고 다툰다
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self._sock is not None:
            try:
                if winapi.IS_WINDOWS:  # 광고와 같은 길 — 인터페이스마다(F53)
                    self._send_on_every_interface(self.goodbye())
                else:
                    self._sock.sendto(self.goodbye(), (MDNS_GROUP, self.mdns_port))
            except OSError:
                pass
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None


def nearest_first(ips: tuple[str, ...], source: str) -> tuple[str, ...]:
    """답이 온 출발 주소 `source` 에 가까운 주소를 앞에 둔다: 그 주소 자체, 같은 /24, 나머지 순서다
    (그 안에서는 받은 순서). `Found.address` 가 `ips[0]` 이라, 맥이 닿지 않는 WSL · Tailscale 주소
    대신 답이 온 LAN 의 주소로 붙는다. 출발지가 루프백이거나 모르면 그대로다."""
    if not ips or not source or source.startswith("127."):
        return ips
    net = source.rsplit(".", 1)[0]

    def rank(ip: str) -> int:
        return 0 if ip == source else 1 if ip.rsplit(".", 1)[0] == net else 2

    return tuple(sorted(ips, key=rank))


def _no_route(_ip: str) -> str | None:
    return None


class KnockResponder(Responder):
    """기기 쪽 「연결 대기」 알림(M5w §4.2 · 결정 407). `_rcm-knock._tcp` 의 PTR + TXT 만 싣는다.
    SRV · A 는 없다(기기는 어떤 포트도 열지 않는다). 서버 `Responder` 와 같은 스레드 · 송신 ·
    속도 상한을 쓰고, 답하는 질의(`should_answer_knock`)와 레코드만 다르다. 서버 서비스
    `_rcm._tcp` 질의에는 답하지 않는다. `on_query` 는 두지 않는다(조회자 기록은 서버의 일이다).

    `start()` 는 첫 announce 를 부르는 스레드에서 바로 보내고 그 결과를 `first_send_error`(errno
    이름, 보냈으면 None)에 남긴다. 기기는 「waiting」 줄을 찍기 전에 이 값으로 Local Network 거부를
    알아챈다(§4.5 ③). 나머지 announce 는 1초 뒤 스레드가 보낸다. `stop()` 은 goodbye(같은 PTR ·
    TXT, TTL 0)를 보낸다."""

    def __init__(
        self,
        knock_id: str,
        *,
        host_name: str,
        os_name: str,
        version: str,
        role: str,
        log: Callable[[str], None] | None = None,
        mdns_port: int = MDNS_PORT,
        sock_factory: Callable[[], socket.socket] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        txt = knock_txt(knock_id, host_name=host_name, os_name=os_name, version=version, role=role)
        super().__init__(
            knock_instance_name(knock_instance_label(host_name, knock_id)),
            "",
            0,
            ips_fn=list,
            txt_fn=lambda: dict(txt),
            log=log,
            mdns_port=mdns_port,
            sock_factory=sock_factory,
            clock=clock,
            route_fn=_no_route,
        )
        self.knock_id = knock_id
        self.first_send_error: str | None = None

    def _should_answer(self, questions: list[Any]) -> bool:
        return should_answer_knock(questions, self.instance)

    def response(
        self, query_id: int = 0, *, prefer: str | None = None, only: str | None = None
    ) -> bytes:
        """knock 응답 바이트(PTR + TXT). `prefer` · `only` 는 쓰지 않는다(A 레코드가 없다)."""
        return encode_knock_response(self.instance, self.txt_fn(), query_id=query_id)

    def goodbye(self) -> bytes:
        return knock_goodbye(self.instance, self.txt_fn())

    def start(self) -> bool:
        """소켓을 열고 첫 announce 를 보낸 뒤 스레드를 띄운다. 소켓을 못 열면 False + `error`."""
        try:
            self._sock = self.sock_factory()
        except OSError as e:
            self.error = f"{type(e).__name__}: {e}"
            self.log(f"mdns: knock announce off — {self.error}")
            return False
        self._send(self.response())
        self.first_send_error = self._last_send_code
        self._announces = ANNOUNCE_TIMES - 1
        self._first_announce_delay = 1.0
        self._thread = threading.Thread(target=self._loop, name="rcm-mdns-knock", daemon=True)
        self._thread.start()
        self.log(f"mdns: announcing {self.instance}")
        return True


@dataclass(frozen=True)
class KnockSearch:
    """`search_knocks` 의 결과(M5w §4.4 · 결정 406). `found` 는 서로 다른 knock id 최대 `limit`
    개이고 PTR 이 처음 온 순서다(각 `Knock.addrs` 에 답이 온 출발 주소). `dropped` 는 `limit` 을
    넘어 버린 새 knock id 답의 수다. `error` 는 소켓을 못 열었거나 질의를 하나도 못 보냈거나 받다가
    소켓이 실패했을 때, 또는 루프백 질의만 나가고 같은 망 질의는 한 번도 못 나갔을 때의 errno
    이름이다. 그때 `found` 를 「없음」으로 읽으면 안 된다(fail-open 금지). 마지막 경우에는 같은
    호스트에서 찾은 기기가 `found` 에 그대로 있다."""

    found: tuple[Knock, ...]
    error: str | None
    dropped: int


def search_knocks(
    timeout: float,
    limit: int,
    *,
    sock_factory: Callable[[], socket.socket] | None = None,
    clock: Callable[[], float] = time.monotonic,
    mdns_port: int = MDNS_PORT,
) -> KnockSearch:
    """같은 망의 대기 기기를 묻는다(서버의 「검색」). 임의 포트 소켓에서 `_rcm-knock._tcp.local.`
    PTR 질의를 0 · 0.4초에 두 번(LAN + 루프백, `discover` 와 같은 규칙) 보내고 `timeout` 동안 답을
    모은다. 깨진 패킷은 건너뛴다. 같은 knock id 의 답은 마지막 값으로 합치고 출발 주소는 처음 본
    순서로 `KNOCK_SEARCH_ADDRS_MAX` 개까지 남긴다. goodbye(TTL 0)는 `gone` 으로 남되 대기 기기의
    자리를 차지하지 않는다: 상한이 차면 대기 기기에 자리를 내주고, 처음 보는 id 의 goodbye 는
    빈칸이 있을 때만 남는다. 검색 질의는 멀티캐스트 그룹으로만 나간다.
    답한 기기의 주소로는 아무것도 보내지 않는다(결정 404).

    행은 knock id 로 나뉜다. 호스트 이름이 같은 두 기기도, short 가 겹쳐 인스턴스 이름까지 같은
    두 기기도 답이 따로 오면 `found` 에 각자 있다. 512 바이트를 넘는 패킷(1 바이트 TXT 항목 255개
    등)은 `decode` 가 거절해 건너뛴다. 한 패킷 안의 규칙은 `core.mdns.knocks_from_records` 다."""
    try:
        sock = sock_factory() if sock_factory else _querier_socket()
    except OSError as e:
        return KnockSearch(found=(), error=errno_name(e), dropped=0)
    found: dict[str, Knock] = {}
    dropped = 0
    error: str | None = None
    query = encode_query([(KNOCK_SERVICE, TYPE_PTR)])
    deadline = clock() + timeout
    next_send = clock()
    sends = 0
    sent_any = False
    lan_ok = False  # 같은 망 송신이 한 번이라도 나갔다
    lan_error: OSError | None = None  # 같은 망 송신의 마지막 실패
    try:
        while True:
            now = clock()
            if sends < 2 and now >= next_send:
                legs: dict[str, OSError | None] = {}
                if _send_query(sock, query, (MDNS_GROUP, mdns_port), legs):
                    sent_any = True
                elif not sent_any:
                    failed = [e for e in legs.values() if e is not None]
                    error = errno_name(failed[0]) if failed else "OSError"
                    break
                if "lan" in legs:
                    lan_ok = lan_ok or legs["lan"] is None
                    lan_error = legs["lan"] or lan_error
                sends += 1
                next_send = now + 0.4
            remaining = deadline - now
            if remaining <= 0:
                break
            try:
                sock.settimeout(min(0.2, remaining))
                packet, addr = sock.recvfrom(RECV_SIZE)
            except TimeoutError:
                continue
            except OSError as e:
                error = errno_name(e)
                break
            if not packet or is_query(packet):
                continue
            try:
                _, records = decode(packet)
            except (MdnsError, struct.error, IndexError):
                continue
            src = str(addr[0]) if addr else ""
            for knock in knocks_from_records(records):
                prev = found.get(knock.knock_id)
                if prev is not None:
                    addrs = prev.addrs
                    if src and src not in addrs and len(addrs) < KNOCK_SEARCH_ADDRS_MAX:
                        addrs = (*addrs, src)
                    found[knock.knock_id] = replace(knock, addrs=addrs)
                elif knock.gone:
                    # 처음 보는 id 의 goodbye 는 빈칸에만 남긴다(서버가 앞선 검색의 행을 지우는
                    # 근거, §4.4 「떠남」). 기기를 가린 게 아니라 버려도 `dropped` 에 세지 않는다
                    if len(found) < limit:
                        found[knock.knock_id] = replace(knock, addrs=(src,) if src else ())
                elif len(found) < limit:
                    found[knock.knock_id] = replace(knock, addrs=(src,) if src else ())
                else:
                    # 상한이 찼으면 goodbye 칸(먼저 온 것)을 대기 기기에 내준다. 없으면 버린다
                    leaving = next((kid for kid, k in found.items() if k.gone), None)
                    if leaving is None:
                        dropped += 1
                    else:
                        del found[leaving]
                        found[knock.knock_id] = replace(knock, addrs=(src,) if src else ())
    finally:
        try:
            sock.close()
        except OSError:
            pass
    # 루프백만 나가고 같은 망 송신은 한 번도 못 나갔다(macOS Local Network 거부 등): 같은 호스트의
    # 기기는 찾았어도 같은 망에는 묻지 못했다. 찾은 것은 두고 그 errno 를 싣는다(결정 406)
    if error is None and lan_error is not None and not lan_ok:
        error = errno_name(lan_error)
    return KnockSearch(found=tuple(found.values()), error=error, dropped=dropped)


@dataclass(frozen=True)
class ServerSearch:
    """`search_servers` 의 결과(M8 §4.3 · 결정 557). `found` 는 `(이름, SRV 호스트, 포트)` 마다
    하나이고 이름 · 호스트 · 포트 순이다(같은 서버가 여러 인터페이스로 답하면 `ips` 를
    `KNOCK_SEARCH_ADDRS_MAX` 개까지 합친다). `error` 는 소켓을 못 열었거나 질의를 하나도 못
    보냈거나 받다가 소켓이 실패했을 때, 또는 루프백 질의만 나가고 같은 망 질의는 한 번도 못
    나갔을 때의 errno 이름이다. 또 하나는 `UNLISTABLE_ERROR`(`EADDRNOTAVAIL`)다: rcm 서버의
    응답을 보았는데 하나도 목록에 못 냈을 때(포트 0 · 쓸 수 없는 주소뿐) — 망이 막힌 것이 아니라
    답한 서버의 주소를 쓸 수 없는 것이다. 그때 `found` 를 「없음」으로 읽으면 안 된다(fail-open
    금지): 없음은 `error is None` 이고 `found` 가 빈 것이다. `dropped` 는 `SEARCH_SERVERS_MAX` 에
    걸려 담지 못한 서버 수다. 0 이 아니면 `found` 가 전부가 아니다. 기본값이 있어
    `ServerSearch(found, error)` 로 만들어도 된다(M9 이 그렇게 쓴다)."""

    found: tuple[Found, ...]
    error: str | None
    dropped: int = 0
    #: 질의가 **나간** 인터페이스의 IPv4 주소(모든 OS — 인터페이스마다 따로 보낸다). 한 번도
    #: 못 보낸 인터페이스는 없다: 「그 망에 없다」는 판정은 이 주소들로만 한다(M17 §4.6, 결정 780).
    #: 만들 때 주지 않으면 None 이고, 그때는 어느 인터페이스로 물었는지 모른다
    asked: tuple[str, ...] | None = None
    #: 질의 소켓의 지역 포트 — 응답이 오는 포트다. 방화벽 규칙이 그 응답을 막는지 본다. 모르면
    #: None
    local_port: int | None = None


#: 검색 한 번에서 남기는 서버 수의 상한 — 같은 망의 누군가가 이름을 바꿔 가며 답해도 목록이 끝없이
#: 길어지지 않게 한다(고르기 화면의 줄 수)
SEARCH_SERVERS_MAX = 64
#: rcm 서버의 응답을 보았는데 하나도 목록에 못 냈을 때 `ServerSearch.error` 에 싣는 이름
UNLISTABLE_ERROR = "EADDRNOTAVAIL"


def search_servers(
    timeout: float = 1.5,
    *,
    sock_factory: Callable[[], socket.socket] | None = None,
    clock: Callable[[], float] = time.monotonic,
    mdns_port: int = MDNS_PORT,
) -> ServerSearch:
    """같은 망의 rcm 서버들을 묻는다(설정 명령의 코디네이터 찾기). `discover` 와 같은 질의(PTR 을
    0 · 0.4초에 두 번, LAN + 루프백)를 보내고 `timeout` 동안 답을 모으되, `search_knocks` 처럼
    실패를 errno 이름으로 돌려준다 — 막힘과 없음을 가른다. 같은 `(이름, SRV 호스트, 포트)` 의
    `ips` 는 처음 본 순서로 합친다. 답한 서버의 주소로는 아무것도 보내지 않는다. `discover()`
    는 그대로다."""
    try:
        sock = sock_factory() if sock_factory else _querier_socket()
    except OSError as e:
        return ServerSearch(found=(), error=errno_name(e))
    found: dict[tuple[str, str, int], Found] = {}
    overflow: set[tuple[str, str, int]] = set()  # 상한 때문에 못 담은 서버
    unlisted = False  # rcm 응답을 보았지만 목록에 못 낸 것이 있다
    error: str | None = None
    query = encode_query([(SERVICE, TYPE_PTR)])
    deadline = clock() + timeout
    next_send = clock()
    sends = 0
    sent_any = False
    lan_ok = False  # 같은 망 송신이 한 번이라도 나갔다
    lan_error: OSError | None = None  # 같은 망 송신의 마지막 실패
    asked: list[str] = []  # 질의가 나간 인터페이스 주소 — 실패한 인터페이스는 들어오지 않는다
    try:
        local_port: int | None = sock.getsockname()[1]
    except (OSError, AttributeError, IndexError, TypeError):
        local_port = None
    try:
        while True:
            now = clock()
            if sends < 2 and now >= next_send:
                legs: dict[str, OSError | None] = {}
                if _send_query(sock, query, (MDNS_GROUP, mdns_port), legs, asked):
                    sent_any = True
                elif not sent_any:
                    failed = [e for e in legs.values() if e is not None]
                    error = errno_name(failed[0]) if failed else "OSError"
                    break
                if "lan" in legs:
                    lan_ok = lan_ok or legs["lan"] is None
                    lan_error = legs["lan"] or lan_error
                sends += 1
                next_send = now + 0.4
            remaining = deadline - now
            if remaining <= 0:
                break
            try:
                sock.settimeout(min(0.2, remaining))
                packet, addr = sock.recvfrom(RECV_SIZE)
            except TimeoutError:
                continue
            except OSError as e:
                error = errno_name(e)
                break
            if not packet or is_query(packet):
                continue
            try:
                _, records = decode(packet)
            except (MdnsError, struct.error, IndexError):
                continue
            try:
                answered = found_from_records(records)
            except (ValueError, IndexError, KeyError, TypeError, struct.error, MdnsError):
                continue  # 이상한 응답 한 묶음은 버리고 나머지를 본다
            from_loopback = str(addr[0]).startswith("127.") if addr else False
            for f in answered:
                if f.ips:
                    usable = tuple(
                        ip for ip in f.ips if pick.usable_ip(ip, from_loopback=from_loopback)
                    )
                    if not usable:
                        # 쓸 수 없는 주소뿐인 응답(0.0.0.0 · 멀티캐스트 · 남의 루프백)
                        unlisted = True
                        continue
                    near = nearest_first(usable, str(addr[0]) if addr else "")
                    f = replace(f, ips=near[:KNOCK_SEARCH_ADDRS_MAX])
                elif not pick.usable_host(f.host, from_loopback=from_loopback):
                    unlisted = True
                    continue
                # 목록에 낼 수 없는 응답(포트 0 · 긴 호스트 …)은 64대 상한을 차지하지 않는다
                if not pick.rows([f]):  # mutcheck: m8-unlistable-answer-takes-a-slot
                    unlisted = True
                    continue
                # 같은 이름 · 포트라도 SRV 호스트가 다르면 다른 서버다(한 서버의 두 인터페이스만
                # 합친다)
                key = (f.name, f.host, f.port)  # mutcheck: m8-same-name-other-host-merged
                prev = found.get(key)
                if prev is None:
                    if len(found) < SEARCH_SERVERS_MAX:
                        found[key] = f
                    else:
                        overflow.add(key)
                    continue
                new_ips = (ip for ip in f.ips if ip not in prev.ips)
                ips = (*prev.ips, *new_ips)[:KNOCK_SEARCH_ADDRS_MAX]
                found[key] = replace(
                    prev,
                    ips=ips,
                    host=prev.host or f.host,
                    version=prev.version or f.version,
                    lanes=prev.lanes if prev.lanes is not None else f.lanes,
                )
    finally:
        try:
            sock.close()
        except OSError:
            pass
    # 루프백만 나가고 같은 망 송신은 한 번도 못 나갔다(macOS Local Network 거부 등): 같은 호스트의
    # 서버는 찾았어도 같은 망에는 묻지 못했다. 찾은 것은 두고 그 errno 를 싣는다(결정 406 과 같다)
    if error is None and not lan_ok and lan_error is not None:
        error = errno_name(lan_error)
    # rcm 서버의 응답을 보았는데 하나도 목록에 못 냈다: 「아무도 없다」(오류 없고 0대)가 아니다.
    # M9 는 그때 묻지 않고 메인이 되므로 오류로 알린다(3라운드 검토 Opus #1). rcm 응답이 아닌 보통
    # 패킷은 `found_from_records` 가 아무것도 내지 않아 세지 않는다
    if error is None and not found and unlisted:  # mutcheck: m8-unlisted-answers-read-as-nobody
        error = UNLISTABLE_ERROR
    ordered = sorted(found.values(), key=lambda f: (f.name, f.host, f.port))
    return ServerSearch(
        found=tuple(ordered),
        error=error,
        dropped=len(overflow),
        asked=tuple(asked),
        local_port=local_port,
    )


def discover(
    timeout: float = 1.5,
    *,
    sock_factory: Callable[[], socket.socket] | None = None,
    clock: Callable[[], float] = time.monotonic,
    mdns_port: int = MDNS_PORT,
) -> list[Found]:
    """같은 네트워크의 rcm 서버들. PTR 질의를 두 번(0 · 0.4초) 보내고 timeout 동안 응답을 모은다.
    소켓을 못 열면 빈 목록(발견은 부가 기능)."""
    try:
        sock = sock_factory() if sock_factory else _querier_socket()
    except OSError:
        return []
    found: dict[tuple[str, int], Found] = {}
    query = encode_query([(SERVICE, TYPE_PTR)])
    deadline = clock() + timeout
    next_send = clock()
    sends = 0
    try:
        while True:
            now = clock()
            if sends < 2 and now >= next_send:
                if not _send_query(sock, query, (MDNS_GROUP, mdns_port)):
                    break
                sends += 1
                next_send = now + 0.4
            remaining = deadline - now
            if remaining <= 0:
                break
            try:
                sock.settimeout(min(0.2, remaining))
                packet, addr = sock.recvfrom(RECV_SIZE)
            except TimeoutError:
                continue
            except OSError:
                break
            if not packet or is_query(packet):
                continue
            try:
                _, records = decode(packet)
            except MdnsError:
                continue
            source = str(addr[0]) if addr else ""
            for f in found_from_records(records):
                f = replace(f, ips=nearest_first(f.ips, source))
                key = (f.name, f.port)
                prev = found.get(key)
                if prev is None or (not prev.ips and f.ips):
                    found[key] = f
                    continue
                # 같은 서버가 두 망으로 답하면 주소를 합친다 — 먼저 온 답의 순서가 앞선다
                more = tuple(
                    ip
                    for ip in f.ips
                    if ip not in prev.ips
                    and pick.usable_ip(ip, from_loopback=source.startswith("127."))
                )
                if more:
                    keep = max(len(prev.ips), KNOCK_SEARCH_ADDRS_MAX)
                    found[key] = replace(prev, ips=(*prev.ips, *more)[:keep])
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return sorted(found.values(), key=lambda f: (f.name, f.port))


def _send_query(
    sock: socket.socket,
    query: bytes,
    dest: tuple[str, int],
    legs: dict[str, OSError | None] | None = None,
    asked: list[str] | None = None,
) -> bool:
    """질의를 소켓의 멀티캐스트 인터페이스(기본: LAN)로, 이어서 루프백 인터페이스로 한 번 더
    보내고 인터페이스를 원래 값으로 되돌린다. 이미 루프백이면 한 번만. 한쪽이 실패해도 다른 쪽은
    보낸다 — 하나라도 나갔으면 True. `legs` 를 주면 보낸 쪽마다(`"lan"` · `"loopback"`) 결과를
    남긴다: 나갔으면 None, 실패했으면 그 OSError(검색이 같은 망에 묻지 못한 것을 알리려고).
    소켓이 처음부터 루프백이면 첫 송신은 `"loopback"` 이고 `"lan"` 은 남지 않는다. `asked` 를
    주면 인터페이스별 송신이 **나간** 주소를 그 목록에 더한다(한 주소는 한 번만)."""
    sent = False
    first: OSError | None = None
    try:
        sock.sendto(query, dest)
        sent = True
    except OSError as e:
        first = e
    loopback = socket.inet_aton(LOOPBACK_IF)
    try:
        before = sock.getsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, 4)
    except (OSError, AttributeError):  # `sock_factory` 의 소켓이 이 옵션을 모르면 LAN 만
        if legs is not None:
            legs["lan"] = first
        return sent
    if before != loopback:
        # 기본 경로 인터페이스로만 나가면 다른 망의 서버를 못 찾는다 — Windows 는 Tailscale 이
        # 기본 경로일 때(F53), 맥은 두 망에 물려 기본 경로가 아닌 쪽 LAN 일 때(WM20 실기
        # 2026-12-22). 그래서 모든 OS 가 인터페이스마다 묻는다. 하나라도 나가면 같은 망에 물은
        # 것이다
        for ip in query_interface_ips():
            try:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
                sock.sendto(query, dest)
                sent, first = True, None
                if asked is not None and ip not in asked:  # mutcheck: win-first-main-counts-unsent
                    asked.append(ip)
            except OSError:
                pass
        with contextlib.suppress(OSError):
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, before)
    if legs is not None:
        legs["loopback" if before == loopback else "lan"] = first
    if before == loopback:
        return sent
    try:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, loopback)
    except OSError:
        return sent
    try:
        sock.sendto(query, dest)
        sent = True
        if legs is not None:
            legs["loopback"] = None
    except OSError as e:
        if legs is not None:
            legs["loopback"] = e
    finally:
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, before)
        except OSError:
            pass
    return sent


def _querier_socket() -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
    s.bind(("0.0.0.0", 0))
    return s


__all__ = [
    "KnockResponder",
    "KnockSearch",
    "Responder",
    "ServerSearch",
    "discover",
    "errno_name",
    "local_ipv4s",
    "search_knocks",
    "search_servers",
]
