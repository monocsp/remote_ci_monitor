"""`rcm setup` 의 순수한 판단(M5t-a 결정 239~242, docs/m5t-workplan.md §4.1).

역할별 결정 · 검증 · 서비스 파일 내용 · 출력할 명령을 만든다. 시계도 I/O 도 없다 — 묻고 쓰고
조회하는 쪽은 `remote_ci_monitor/setup.py` 다. 질문과 안내는 CLI 문구라 영어다(AGENTS.md).

**setup 이 어디에 쓰는지는 `where` 하나가 정한다.** setup 의 명령줄 정의(`add_arguments`)와
경로 해석기(`where`)가 여기 있고, setup 과 운영 보호 훅(`tools/guard_production.py`)이 둘 다
이것을 쓴다. 훅은 셸이 하는 일(변수 펼치기 · `~` · 따옴표)만 하고 나머지는 이 함수에 맡긴다.
P3 1 · 2라운드의 HIGH 는 모두 훅이 setup 의 계산을 따로 다시 하다 어긋난 것이었다. 그래서 이
모듈과 이것이 들여오는 모듈(`core.doctor` · `core.mdns` · `core.progress` · `core.model`)은
표준 라이브러리만 쓴다 — 훅은 패키지를 설치하지 않은 python3 로 돈다.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import plistlib
import re
import shlex
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any
from xml.sax.saxutils import escape

from remote_ci_monitor.core import doctor as dc
from remote_ci_monitor.core.mdns import ipv4_rank

LAUNCHD, SYSTEMD, TASK = dc.LAUNCHD, dc.SYSTEMD, dc.TASK
ROLES = dc.ROLES
SERVER_ROLES = (dc.ROLE_COORDINATOR, dc.ROLE_COORDINATOR_WORKER)
#: 표준 라벨 — `examples/` 의 서비스 파일과 `rcm init worker --service-file` 이 쓰는 이름
STANDARD_LABELS = {
    "server": "com.remote-ci-monitor.server",
    "worker": "com.remote-ci-monitor.worker",
}
#: systemd 유닛 이름 규칙(6-B-V1): 표준 라벨은 `examples/systemd/` 의 이름, 다른 라벨은
#: `<label>.service`. `tools/guard_production.py` 의 `unit_name` 이 같은 규칙을 따로 들고 있다
#: (훅은 패키지를 들여오지 않는다) — tests/test_guard_production_setup.py 가 둘을 맞춘다
_STANDARD_UNITS = {
    STANDARD_LABELS["server"]: "rcm-server",
    STANDARD_LABELS["worker"]: "rcm-worker",
}
#: 서버 서비스의 파일 디스크립터 상한 — `examples/` 의 서버 서비스 파일과 같은 값
NOFILE = 4096
#: 라벨 — launchd 의 `Label` 이자 파일 이름이다. 경로 구분자나 공백이 들어가면 안 된다.
#: `fullmatch` 로 본다 — `$` 는 끝 줄바꿈 앞에서도 맞는다(P3 2라운드 v1-5)
_LABEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")

#: `--yes`(또는 물을 사람이 없을 때) 역할마다 꼭 줘야 하는 인자(§4.1 표)
YES_REQUIRED: dict[str, tuple[str, ...]] = {
    dc.ROLE_CLIENT: ("server",),
    dc.ROLE_WORKER: ("server", "pool", "lanes"),
    dc.ROLE_COORDINATOR: ("bind",),
    dc.ROLE_COORDINATOR_WORKER: ("bind",),
}

#: 역할마다 쓰는 플래그(§4.1 `--yes` 표의 꼭 줄 인자와 선택 인자, 그리고 모든 역할의 `--config` ·
#: `--force`). 이 밖의 플래그는 그 역할에 쓰이지 않는다 — 조용히 버리지 않고 알린다(P3 v1-7)
_COMMON_FLAGS = frozenset({"config", "force"})
_SERVER_FLAGS = frozenset(
    {"bind", "port", "data_dir", "label", "advertise", "service_file", "reuse_data_dir"}
)
ROLE_FLAGS: dict[str, frozenset[str]] = {
    dc.ROLE_CLIENT: _COMMON_FLAGS | {"server", "by"},
    dc.ROLE_WORKER: _COMMON_FLAGS | {"server", "pool", "lanes", "label", "service_file"},
    dc.ROLE_COORDINATOR: _COMMON_FLAGS | _SERVER_FLAGS,
    dc.ROLE_COORDINATOR_WORKER: _COMMON_FLAGS | _SERVER_FLAGS,
}


def unused_flags(role: str, given: Mapping[str, Any]) -> list[str]:
    """준 플래그 가운데 그 역할이 쓰지 않는 것(`--lanes` 처럼 플래그 이름으로). 값이 None 이나
    False 인 것은 주지 않은 것이다. `advertise` 는 False 도 준 것이다(`--no-advertise`)."""
    out: list[str] = []
    for name, value in given.items():
        if name in ROLE_FLAGS.get(role, frozenset()) or value is None:
            continue
        if name == "advertise":
            out.append("--advertise" if value else "--no-advertise")
        elif value is not False:
            out.append("--" + name.replace("_", "-"))
    return out


#: bind 의 종류
TAILSCALE, LAN, ALL, LOOPBACK = "tailscale", "lan", "all", "loopback"
ALL_ADDRESS = "0.0.0.0"
_LOOPBACK = ("127.0.0.1", "localhost", "::1")

READ_OPEN = (
    "anyone on this network can read the queue, the shelf and the machine list "
    "(reads need no token)"
)
TAILNET_OPEN = (
    "everyone on your tailnet can read the queue, the shelf and the machine list "
    "(reads need no token)"
)
DHCP_NOTE = (
    "reserve this address for this machine in your router (DHCP reservation) — the server "
    "does not start when the address changes"
)
TAILSCALE_NOTE = (
    "advertise = false: on a Tailscale address mDNS would hand LAN workers an address they "
    "cannot reach — give workers and clients the server URL instead"
)
LOOPBACK_NOTE = (
    "only this machine can reach a loopback address — workers and clients on other machines "
    "cannot connect"
)


def service_kind(role: str) -> str | None:
    """역할이 띄우는 서비스 — `server`(rcm serve) · `worker`(rcm worker) · 없음(client)."""
    if role in SERVER_ROLES:
        return "server"
    if role == dc.ROLE_WORKER:
        return "worker"
    return None


def default_label(role: str) -> str | None:
    kind = service_kind(role)
    return STANDARD_LABELS[kind] if kind else None


def unit_name(label: str) -> str:
    """systemd 유닛 파일 이름(6-B-V1)."""
    return f"{_STANDARD_UNITS.get(label, label)}.service"


def service_file_name(label: str, manager: str) -> str:
    if manager == TASK:
        return f"{label}.xml"
    return unit_name(label) if manager == SYSTEMD else f"{label}.plist"


def staged_service_dir(config: Path) -> Path:
    """`--service-file` 이 없을 때 setup 이 서비스 파일을 두는 폴더 — 설정 파일 옆 `service/`.
    doctor 가 `--config` 의 서비스 파일을 찾는 자리도 이 함수다(온보딩 시험 OB2)."""
    return config.parent / "service"


def log_file_name(label: str) -> str:
    """로그 파일 이름은 라벨에서 만든다. 표준 라벨은 지금의 이름(`server.log` ·
    `worker.log`) 그대로다(6-B-V7) — 운영 문서와 doctor 가 그 이름을 읽는다."""
    for kind, standard in STANDARD_LABELS.items():
        if label == standard:
            return f"{kind}.log"
    return f"{label}.log"


def label_problem(label: str) -> str | None:
    if _LABEL_RE.fullmatch(label):
        return None
    return f"--label must be letters, digits, '.', '_' or '-' (got {label!r})"


def missing_for_yes(role: str, given: Mapping[str, Any]) -> list[str]:
    """묻지 않고 돌 때 빠진 필수 인자(`--bind` 처럼 플래그 이름으로)."""
    return [f"--{name}" for name in YES_REQUIRED.get(role, ()) if given.get(name) is None]


# ── 역할 없는 setup 의 첫 판정(M9 §4.1 · 결정 581~585) ─────────────────────────

#: `RoleProposal.kind` — 찾기 결과를 어떻게 읽었나
PROPOSAL_BLOCKED = "blocked"  # 찾기가 막혔다: 「없다」고 말할 수 없다
PROPOSAL_WSL_UNKNOWN = "wsl_unknown"  # WSL 안: 없어도 「없다」고 말할 수 없다(F49)
PROPOSAL_NONE_SEEN = "none_seen"  # 오류 없이 0대: 이 컴퓨터가 메인
PROPOSAL_WINDOWS_UNSURE = "windows_unsure"  # 0대인데 Windows: 「없다」고 믿을 수 없다 — 묻는다
PROPOSAL_OTHER_NONE = "other_none"  # 0대인데 darwin · linux 가 아닌 곳: 저절로 메인이 되지 않는다
PROPOSAL_ONE = "one"  # 한 대: 그 메인에 신청(M8 의 한 대 길)
PROPOSAL_SEVERAL = "several"  # 여러 대: 고른다(M8 의 고르기)


#: 묻지 않고 메인이 되는 플랫폼은 이 둘뿐이다(`sys.platform`). 그 밖은 묻는다(M9 §4.1 2)
AUTO_MAIN_PLATFORMS = ("darwin", "linux")


@dataclass(frozen=True)
class RoleProposal:
    """`first_role_proposal` 의 답. `role` 은 제안하는 역할이고 묻거나 막아야 하면 None 이다."""

    role: str | None
    kind: str


def first_role_proposal(
    found: int,
    error: str | None,
    platform: str,
    in_wsl: bool,
    windows: WindowsVerdict | None = None,
) -> RoleProposal:
    """`--role` 없는 setup 이 같은 망을 찾은 결과를 읽는다. `found` 는 목록에 낼 수 있는 서버 수
    (여러 대는 2 이상)이고 `error` 는 찾기가 막혔다는 errno 이름이다. 오류가 있으면 찾은 것이
    있어도 막힘이다 — 막힘을 0대로 읽으면 망에 메인이 둘이 된다(fail-open 금지).

    `win32` 에서 0대는 `windows` 판정(§4.6, 결정 780)이 믿을 만할 때만 「없다」(`none_seen`)다.
    판정을 주지 않았거나 믿을 수 없으면 `windows_unsure` 다 — 묻는다. cygwin · msys 는 다른 OS 와
    같이 `other_none` 이다(F58)."""
    if error is not None:  # mutcheck: m9-search-error-read-as-none
        return RoleProposal(None, PROPOSAL_BLOCKED)
    if found <= 0:
        if platform == "win32":
            trusted = windows is not None and windows.reliable
            if not trusted:  # mutcheck: win-first-main-trusts-unsure-search
                return RoleProposal(None, PROPOSAL_WINDOWS_UNSURE)
            return RoleProposal(dc.ROLE_COORDINATOR_WORKER, PROPOSAL_NONE_SEEN)
        if in_wsl:  # mutcheck: m9-wsl-becomes-coordinator
            return RoleProposal(None, PROPOSAL_WSL_UNKNOWN)
        if platform not in AUTO_MAIN_PLATFORMS:  # mutcheck: m9-other-platform-becomes-main
            return RoleProposal(None, PROPOSAL_OTHER_NONE)
        return RoleProposal(dc.ROLE_COORDINATOR_WORKER, PROPOSAL_NONE_SEEN)
    if found == 1:
        return RoleProposal(dc.ROLE_WORKER, PROPOSAL_ONE)
    return RoleProposal(dc.ROLE_WORKER, PROPOSAL_SEVERAL)


# ── Windows 에서 「메인 없음」을 믿을 수 있나(M17 §4.6, 결정 780) ─────────────────

#: 센 인터페이스에서 빼는 `InterfaceType` — 53 가상, 131 터널(Tailscale · VPN). 24 는 루프백이다
IF_TYPE_LOOPBACK = 24
IF_TYPES_NOT_COUNTED = (53, 131)
#: 인터페이스가 있는 쪽 프로필 이름 → 방화벽 프로필 이름
_FIREWALL_OF = {"Private": "Private", "DomainAuthenticated": "Domain"}
_CATEGORIES = {0: "Public", 1: "Private", 2: "DomainAuthenticated"}
_GPO = {0: "False", 1: "True", 2: "NotConfigured"}
_PROFILE_BITS = {"Domain": 1, "Private": 2, "Public": 4}
#: Windows 방화벽 자신의 제품 이름 — 그 밖의 제품이 `SecurityCenter2` 에 있으면 제3자 방화벽이다
_OWN_FIREWALL = ("windows firewall", "windows defender firewall")


@dataclass(frozen=True)
class NetworkInterface:
    """`Get-NetAdapter` · `Get-NetIPConfiguration` · `Get-NetConnectionProfile` 을 `InterfaceGuid`
    로 묶은 한 줄. `category` 는 연결 프로필이 없으면 None 이다."""

    guid: str
    index: int
    alias: str
    kind: int
    up: bool
    ipv4: tuple[str, ...]
    gateway: bool
    category: str | None
    #: 숨은 어댑터인가(`Get-NetAdapter -IncludeHidden`)
    hidden: bool = False
    #: 이 어댑터의 색인에 맞은 IP 설정 · 연결 프로필의 수 — 하나여야 맞춘 것이다(스크립트가 센다)
    cfg_count: int = 1
    profile_count: int | None = None
    #: IP 설정이 말하는 어댑터의 GUID — 있으면 어댑터의 것과 같아야 한다
    cfg_guid: str | None = None


@dataclass(frozen=True)
class FirewallProfile:
    """`Get-NetFirewallProfile -PolicyStore ActiveStore` 한 줄. 값은 `True` · `False` ·
    `NotConfigured` 글이다."""

    name: str
    enabled: str
    inbound: str  # AllowInboundRules
    unicast: str  # AllowUnicastResponseToMulticast


@dataclass(frozen=True)
class BlockRule:
    """켜져 있는 들어오는 차단 규칙 하나."""

    name: str
    profiles: frozenset[str]
    protocol: str
    program: str
    local_port: str


@dataclass(frozen=True)
class NetworkView:
    """망 · 방화벽 조회의 읽은 결과. `products` 가 None 이면 `SecurityCenter2` 를 읽지 못했다."""

    interfaces: tuple[NetworkInterface, ...]
    firewall: tuple[FirewallProfile, ...]
    rules: tuple[BlockRule, ...]
    products: tuple[str, ...] | None


@dataclass(frozen=True)
class WindowsVerdict:
    """`windows_main_verdict` 의 답 — `reasons` 는 믿을 수 없는 까닭(사람이 읽는 영어 한 줄씩)."""

    reliable: bool
    reasons: tuple[str, ...]


def _items(value: Any, what: str) -> list[Any]:
    """객체 하나는 목록으로, 빈 값(null · 빈 글)은 빈 목록으로 — `ConvertTo-Json` 이 그렇게 낸다."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return []
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return value
    raise ValueError(f"{what} is not a list")


def _int(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{what} is not a number")
    return value


def _text(value: Any, what: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{what} is not text")
    return value


def _flag(value: Any, what: str, *, required: bool = False) -> bool:
    """참 · 거짓. 목록(`IPv4DefaultGateway`)은 비었는지로 읽는다. `required` 면 `null` 은 모르는
    값이다 — 거짓으로 읽지 않는다."""
    if required and value is None:
        raise ValueError(f"{what} is missing")
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "up", "1"):
        return True
    if isinstance(value, str) and value.strip().lower() in ("false", "down", "0", ""):
        return False
    if isinstance(value, list):
        return bool(value)
    if value is None:
        return False
    raise ValueError(f"{what} is not a yes or no")


def _category(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, int) and not isinstance(value, bool) and value in _CATEGORIES:
        return _CATEGORIES[value]
    if isinstance(value, str):
        for name in ("Public", "Private", "DomainAuthenticated"):
            if value.strip().lower() == name.lower():
                return name
        if value.strip().lower() == "domain":
            return "DomainAuthenticated"
    raise ValueError("a network category it does not know")


def _gpo(value: Any, what: str) -> str:
    """`GpoBoolean`: False 0 · True 1 · NotConfigured 2 — 정수도 이름도 읽는다."""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, int) and value in _GPO:
        return _GPO[value]
    if isinstance(value, str):
        for name in _GPO.values():
            if value.strip().lower() == name.lower():
                return name
    raise ValueError(f"{what} is a value it does not know")


def _profile_set(value: Any) -> frozenset[str]:
    """규칙의 `Profile`: `Any` · 이름 · `Domain, Private` · 비트 합(1 · 2 · 4, 0 은 모두)."""
    everything = frozenset(_PROFILE_BITS)
    if isinstance(value, bool) or value is None:
        raise ValueError("a rule profile it does not know")
    if isinstance(value, int):
        if not 0 <= value <= 7:
            raise ValueError("a rule profile it does not know")
        return (
            everything
            if value in (0, 7)
            else frozenset(n for n, bit in _PROFILE_BITS.items() if value & bit)
        )
    if not isinstance(value, str):
        raise ValueError("a rule profile it does not know")
    names: set[str] = set()
    for token in re.split(r"[,\s]+", value.strip()):
        if not token:
            continue
        low = token.lower()
        if low in ("any", "all"):
            return everything
        for name in _PROFILE_BITS:
            if low == name.lower():
                names.add(name)
                break
        else:
            raise ValueError("a rule profile it does not know")
    if not names:
        raise ValueError("a rule profile it does not know")
    return frozenset(names)


#: 규칙의 `Protocol` — 이름이거나 번호다. 그 밖의 글은 모르는 프로토콜이다
_PROTOCOLS = ("any", "tcp", "udp", "icmpv4", "icmpv6", "igmp", "gre", "esp", "ah", "l2tp")


def _protocol(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        raise ValueError("a rule protocol it does not know")
    if isinstance(value, int):
        if not 0 <= value <= 255:
            raise ValueError("a rule protocol it does not know")
        return str(value)
    if not isinstance(value, str):
        raise ValueError("a rule protocol it does not know")
    word = value.strip()
    if word.lower() in _PROTOCOLS or (word.isdigit() and int(word) <= 255):
        return word
    raise ValueError("a rule protocol it does not know")


def _port_spec(value: Any) -> str:
    if value is None:
        raise ValueError("a rule port is missing")
    if isinstance(value, list):
        return ",".join(str(p) for p in value)
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("a rule port it does not know")
    return str(value)


def _product(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("a firewall product has no name")
    return value


def parse_network_view(raw: str) -> NetworkView:
    """`rcm setup` 의 망 조회가 낸 JSON 글. 읽을 수 없거나 모르는 값이 있으면 `ValueError` —
    부르는 쪽은 그것을 「모른다」(`windows_unsure`)로 읽는다. 객체 하나 · 빈 값 · 정수 열거형 ·
    이름 글 · 한국어 별칭을 모두 읽는다(WM144)."""
    try:
        doc = json.loads(raw)
    except (TypeError, ValueError):
        raise ValueError("the network answer is not JSON") from None
    if not isinstance(doc, dict) or not {"interfaces", "firewall"} <= set(doc):
        raise ValueError("the network answer is not of the known form")
    interfaces = []
    for one in _items(doc["interfaces"], "the interface list"):
        if not isinstance(one, dict):
            raise ValueError("an interface is not an object")
        ips = one.get("ipv4")
        addresses = [ips] if isinstance(ips, str) else _items(ips, "an interface's addresses")
        guid_of = one.get("cfg_guid")
        if guid_of is not None and not isinstance(guid_of, str):
            raise ValueError("an interface configuration guid is not text")
        interfaces.append(
            NetworkInterface(
                guid=_text(one.get("guid", ""), "an interface guid"),
                index=_int(one.get("index"), "an interface index"),
                alias=_text(one.get("alias"), "an interface name"),
                kind=_int(one.get("type"), "an interface type"),
                up=_flag(one.get("up"), "an interface state", required=True),
                ipv4=tuple(_text(a, "an address") for a in addresses if a),
                gateway=_flag(one.get("gateway"), "a gateway", required=True),
                category=_category(one.get("category")),
                hidden=_flag(one.get("hidden"), "an adapter's hidden flag", required=True),
                cfg_count=_int(one.get("cfg_count"), "an interface configuration count"),
                profile_count=_int(one.get("profile_count"), "an interface profile count"),
                cfg_guid=guid_of or None,
            )
        )
    firewall = []
    for one in _items(doc["firewall"], "the firewall profile list"):
        if not isinstance(one, dict):
            raise ValueError("a firewall profile is not an object")
        name = _text(one.get("profile"), "a firewall profile name").strip().title()
        if name not in _PROFILE_BITS:
            raise ValueError("a firewall profile it does not know")
        firewall.append(
            FirewallProfile(
                name=name,
                enabled=_gpo(one.get("enabled"), "a firewall state"),
                inbound=_gpo(one.get("inbound"), "AllowInboundRules"),
                unicast=_gpo(one.get("unicast"), "AllowUnicastResponseToMulticast"),
            )
        )
    if "rules" not in doc:  # mutcheck: win-first-main-missing-rules-is-empty
        # 빈 목록과 달리 「읽지 못함」이다
        raise ValueError("the block rule list is missing")
    rules = []
    for one in _items(doc["rules"], "the block rule list"):
        if not isinstance(one, dict):
            raise ValueError("a firewall rule is not an object")
        rules.append(
            BlockRule(
                name=_text(one.get("name"), "a firewall rule name"),
                profiles=_profile_set(one.get("profile")),
                protocol=_protocol(one.get("protocol")),
                program=_text(one.get("program"), "a firewall rule program"),
                local_port=_port_spec(one.get("local_port")),
            )
        )
    products: tuple[str, ...] | None
    if doc.get("products") is None:
        products = None
    else:
        raw_products = doc["products"]
        listed = (
            [raw_products]
            if isinstance(raw_products, str)
            else _items(raw_products, "the firewall product list")
        )
        products = tuple(_product(p) for p in listed)
    return NetworkView(tuple(interfaces), tuple(firewall), tuple(rules), products)


def _port_hit(spec: str, port: int | None) -> bool:
    """규칙의 로컬 포트 조건이 찾기의 응답(UDP, 질의 소켓의 지역 포트)을 막을 수 있나(§4.6, WM113 ·
    WM162). 5353 만 막는 규칙은 mDNS 듣기 포트의 것이라 응답 포트가 아니다 — 보지 않는다. `port` 를
    모르면(None) 5353 말고는 모두 막을 수 있는 규칙이다. `Any` · 모르는 글(`RPC`)도 그렇다."""
    tokens = [t for t in re.split(r"[,\s]+", spec.strip()) if t]
    if not tokens:
        return True  # 조건을 읽지 못했다
    if all(t == "5353" for t in tokens):  # mutcheck: win-first-main-5353-rule-counts
        return False
    if port is None:
        return True
    for token in tokens:
        if token.lower() in ("any", "*"):
            return True
        match = re.fullmatch(r"(\d{1,5})(?:-(\d{1,5}))?", token)
        if match is None:
            return True  # 모르는 낱말 — 막지 않는다고 말할 수 없다
        low, high = int(match.group(1)), int(match.group(2) or match.group(1))
        if low <= port <= high:
            return True
    return False


def _same_program(a: str, b: str) -> bool:
    import ntpath

    return ntpath.normcase(ntpath.normpath(a)) == ntpath.normcase(ntpath.normpath(b))


def _rule_hits(
    rule: BlockRule, profile: str, pythons: Sequence[str], local_port: int | None = None
) -> bool:
    """이 차단 규칙이 그 프로필에서 rcm 의 찾기 응답(UDP, 질의 소켓의 지역 포트)을 막을 수 있나."""
    if rule.protocol.strip().lower() not in ("udp", "any", "17"):
        return False
    if profile not in rule.profiles:
        return False
    program = rule.program.strip()
    if program.lower() not in ("any", "*", "") and not any(
        _same_program(program, python) for python in pythons
    ):
        return False
    return _port_hit(rule.local_port, local_port)  # mutcheck: win-first-main-ignores-rule-port


def _reconcile(
    view: NetworkView,
    inventory: Sequence[tuple[int, str]] | None,
    queried: Sequence[str] = (),
) -> tuple[dict[int, list[NetworkInterface]], list[str]]:
    """어댑터를 색인으로 묶고, 찾기가 아는 활성 인터페이스(`inventory`: 색인 · 주소)와 조회가
    양쪽으로 맞는지 본다 — 목록의 것이 조회에 하나씩 맞아야 하고, 찾기가 질의를 보낸 주소를 가진
    켜진 인터페이스는 목록에도 있어야 한다. 둘이 다르면 어느 인터페이스를 건너뛰었는지 알 수
    없다(§4.6, 검토 1.2 · 3라운드 O4)."""
    by_index: dict[int, list[NetworkInterface]] = {}
    for nic in view.interfaces:
        by_index.setdefault(nic.index, []).append(nic)
    reasons: list[str] = []
    active = {index for index, _ in (inventory or ())}
    for index, group in by_index.items():
        if len(group) > 1 and (any(n.up for n in group) or index in active):
            names = ", ".join(n.alias for n in group)
            reasons.append(f"{names} share the interface index {index}; they cannot be told apart")
    for index, address in inventory or ():
        group = by_index.get(index, [])
        if len(group) != 1:
            reasons.append(
                f"the active interface {address} (index {index}) cannot be matched to one "
                "adapter in the network view"
            )
        elif not group[0].up:  # mutcheck: win-first-main-ignores-down-adapter
            # 찾기는 활성이라고 하는데 조회는 내려갔다고 한다 — 어느 쪽이 맞는지 모른다(R15)
            reasons.append(
                f"{group[0].alias} is down in the network view but the search sees it active "
                f"({address})"
            )
        elif address not in group[0].ipv4:
            reasons.append(
                f"{group[0].alias} is up with {address}, which its IP configuration does not list"
            )
    if inventory is not None:  # 반대쪽: 질의를 보낸 켜진 인터페이스가 목록에 없다(O4)
        known = {(index, address) for index, address in inventory}
        asked = set(queried)
        for nic in view.interfaces:
            if not nic.up or nic.kind == IF_TYPE_LOOPBACK:
                continue
            for address in nic.ipv4:
                missing = (nic.index, address) not in known
                if address in asked and not address.startswith("127.") and missing:
                    # mutcheck: win-first-main-inventory-one-way
                    reasons.append(
                        f"{nic.alias} is up with {address} and the search asked on it, but the "
                        "search's own list of active interfaces does not have it"
                    )
    return by_index, reasons


def windows_main_verdict(
    view: NetworkView | None,
    queried: Sequence[str],
    pythons: Sequence[str],
    *,
    local_port: int | None = None,
    inventory: Sequence[tuple[int, str]] | None = None,
) -> WindowsVerdict:
    """같은 망에서 메인을 못 찾은 Windows 컴퓨터가 「메인 없음」을 믿어도 되나(§4.6 의 셋째
    조건까지, 첫째는 찾기가 오류 없이 끝났다는 것으로 `first_role_proposal` 이 본다).

    - 센 인터페이스: 켜져 있고 IPv4 가 있으며 루프백 · 가상(53) · 터널(131)이 아니다. 링크 로컬
      (169.254)만 가진 켜진 어댑터도 센다 — 연결 프로필도 기본 게이트웨이도 없으면(WSL 의
      `vEthernet`) 뺀다. 게이트웨이는 있는데 프로필이 없으면(식별 중) 믿을 수 없다. 센 것이 없거나
      하나라도 Public 이거나 찾기가 질의를 **보낸** 곳(`queried`)에 없으면 믿을 수 없다. 켜진
      어댑터의 IP 설정이 정확히 하나로 맞지 않거나 프로필이 둘 이상 맞거나 GUID 가 다르거나
      `inventory`(찾기가 아는 활성 인터페이스)가 조회와 맞지 않으면 믿을 수 없다.
    - 방화벽: 센 인터페이스의 프로필마다 꺼져 있거나, 들어오는 연결 전부 차단이 아니고 멀티캐스트
      유니캐스트 응답을 허용하고 rcm 의 응답(질의 소켓의 지역 포트 `local_port`)을 막는 켜진 UDP
      차단 규칙이 없다. 포트를 모르면 5353 만 막는 규칙 말고는 막을 수 있는 규칙으로 본다.
    - 제3자 방화벽이 있거나 `SecurityCenter2` 를 읽지 못했으면 믿을 수 없다.

    `reasons` 는 믿을 수 없는 까닭 한 줄씩이고, 비어 있으면 믿는다."""
    if view is None:
        return WindowsVerdict(False, ("could not read the network state",))
    reasons: list[str] = []
    if view.products is None:
        reasons.append("could not tell which firewall products are installed")
    else:
        others = [p for p in view.products if p.strip().lower() not in _OWN_FIREWALL]
        if others:
            reasons.append(f"a firewall from another vendor is installed ({', '.join(others)})")
    _by_index, found = _reconcile(view, inventory, queried)
    reasons.extend(found)
    active = {index for index, _ in (inventory or ())}
    counted: list[NetworkInterface] = []
    for nic in view.interfaces:
        if not nic.up or nic.kind == IF_TYPE_LOOPBACK:
            continue
        if nic.kind in IF_TYPES_NOT_COUNTED:  # mutcheck: win-first-main-counts-tunnel-interface
            continue
        if nic.cfg_count != 1:  # mutcheck: win-first-main-ignores-ambiguous-adapter
            # 설정을 못 맞추면 주소가 없는 것이 아니라 모르는 것이다
            if not nic.hidden or nic.index in active:
                reasons.append(
                    f"{nic.alias} is up but its IP configuration was found {nic.cfg_count} times"
                )
            continue
        if nic.profile_count is not None and nic.profile_count > 1:
            reasons.append(f"{nic.alias} matches {nic.profile_count} network profiles")
            continue
        # mutcheck: win-first-main-category-without-profile
        if nic.profile_count is not None and (nic.profile_count == 1) != (nic.category is not None):
            reasons.append(  # 범주와 프로필 수가 어긋난다 — 어느 쪽도 믿지 않는다(R15)
                f"{nic.alias}: its network category and its profile count ({nic.profile_count}) "
                "disagree"
            )
            continue
        if nic.cfg_guid is not None and nic.cfg_guid.casefold() != nic.guid.casefold():
            reasons.append(f"{nic.alias}: its IP configuration belongs to another adapter")
            continue
        # mutcheck: win-first-main-skips-link-local
        usable = [a for a in nic.ipv4 if not a.startswith("127.")]
        if not usable:
            continue
        if nic.category is None:
            if nic.gateway:  # mutcheck: win-first-main-ignores-unidentified-lan
                reasons.append(f"{nic.alias} has a gateway but its network is not identified yet")
            continue
        counted.append(nic)
    if not counted and not reasons:
        reasons.append("no connected network interface to judge")
    asked = set(queried)
    profiles = {p.name: p for p in view.firewall}
    for name in sorted({p.name for p in view.firewall}):
        if (
            sum(1 for p in view.firewall if p.name == name) > 1
        ):  # mutcheck: win-first-main-last-profile-wins
            reasons.append(f"the {name} firewall profile was read as more than one row")
    judged: set[str] = set()
    for nic in counted:
        if nic.category == "Public":
            reasons.append(f"{nic.alias} is on a Public network")
            continue
        if not asked.intersection(nic.ipv4):  # mutcheck: win-first-main-counts-unasked-interface
            reasons.append(f"the search did not ask on {nic.alias}")
        name = _FIREWALL_OF[nic.category]
        if name in judged:
            continue
        judged.add(name)
        row = profiles.get(name)
        if row is None:
            reasons.append(f"no firewall settings were read for the {name} profile")
        elif row.enabled == "False":
            continue  # 방화벽이 꺼져 있다 — 막는 것이 없다
        elif row.enabled != "True":
            reasons.append(f"the {name} firewall state is not configured clearly")
        else:
            if row.inbound == "False":
                reasons.append(f"the {name} profile blocks all inbound connections")
            if row.unicast == "False":
                reasons.append(
                    f"the {name} profile does not allow unicast replies to multicast queries"
                )
            for rule in view.rules:
                if _rule_hits(rule, name, pythons, local_port):
                    # mutcheck: win-first-main-ignores-block-rule
                    reasons.append(f"a firewall rule ({rule.name}) blocks inbound UDP on {name}")
    return WindowsVerdict(not reasons, tuple(reasons))


#: 은퇴한 Windows 메인이 쓰는 표시 — 규칙 · 범주는 승격 없이 못 바꾼다(M17 §4.5 · WM99)
REVERT_NETWORK_COMMAND = "rcm setup --revert-network"
#: 메인 교체가 Windows 컴퓨터에서 승인 없이 되도록 한 번 해 두는 준비(M17 PR8 D1)
PREPARE_MAIN_COMMAND = "rcm setup --prepare main"
PREPARE_WORKER_COMMAND = "rcm setup --prepare worker"


def prepare_command(
    which: str,
    *,
    config: Path | str | None = None,
    default_config: Path | str | None = None,
    port: int | None = None,
    default_port: int | None = None,
) -> str:
    """`rcm setup --prepare main|worker` 를 사람이 그대로 칠 수 있게 쓴다(D2r). 기본과 다른 포트
    · 설정 자리만 싣는다 — 명령이 다른 설정이나 포트를 준비하면 거절이 되풀이된다(R13). 메인 교체의
    모든 거절이 같은 이 함수를 쓴다."""
    command = PREPARE_MAIN_COMMAND if which == "main" else PREPARE_WORKER_COMMAND
    if port is not None and default_port is not None and int(port) != int(default_port):
        # mutcheck: win-prepare-command-lacks-the-port
        command += f" --port {int(port)}"
    if config is not None and default_config is not None:
        here = os.path.normcase(os.path.normpath(config))
        # mutcheck: win-prepare-command-lacks-the-config
        if here != os.path.normcase(os.path.normpath(default_config)):
            command += f' --config "{config}"'
    return command


def network_unchanged_lines(*, marked: bool) -> tuple[str, ...]:
    """은퇴 결과와 `rcm doctor` 가 Windows 에서 하는 말: 방화벽 규칙과 망 범주는 그대로 있고
    (되돌리지 않았다) 되돌리는 명령은 이것이다. 명령은 늘 말한다. `marked` 는 `revert-wanted` 표시가
    있다는 뜻이고 아니면 표시를 못 썼다는 말을 따로 더한다(C3)."""
    lines = [
        "the firewall rules and the network category rcm set up on this computer are unchanged "
        "— changing them needs an administrator, and this step has none",
        # mutcheck: win-network-unchanged-omits-the-command
        f"to remove them, run `{REVERT_NETWORK_COMMAND}` (it asks for administrator "
        "permission once)",
    ]
    if marked:  # mutcheck: win-unmarked-retirement-promises-a-reminder
        lines.append("the next `rcm setup` on this computer will remind you of it")
    else:
        lines.append(
            "the revert-wanted mark could not be written, so nothing will remind you — "
            "run the command above yourself"
        )
    return tuple(lines)


# ── `--knock`(M5w §4.5) — 순수 판정 ─────────────────────────────────────────

#: `Retry-After` 가 없거나 깨졌을 때 기다리는 초와 따르는 최대 초(§4.2 「… · 429」)
KNOCK_RETRY_AFTER_DEFAULT = 10.0
KNOCK_RETRY_AFTER_MAX = 60.0


#: knock 의 `version` 에 들어갈 수 있는 글자(§4.2 `^[0-9A-Za-z.+-]{1,32}$`)
_KNOCK_VERSION_CHARS = frozenset(
    "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.+-"
)
KNOCK_VERSION_MAX = 32


def knock_problem(role: str | None, *, pair: bool, knock: bool) -> str | None:
    """`--knock` 의 사용법 오류 문장(종료 2) — 없으면 None. `--pair` 와 함께 쓸 수 없고, 역할은
    worker · client 뿐이다(F29). 역할을 아직 모르면(물어서 정한다) 판정하지 않는다."""
    if not knock:
        return None
    if pair:
        return "--knock and --pair do not go together — pick one"
    if role is not None and role not in (dc.ROLE_WORKER, dc.ROLE_CLIENT):
        return "--knock is for --role worker or --role client"
    return None


def knock_os(platform: str, in_wsl: bool) -> str:
    """knock 본문 · TXT 의 `os` 값(`macos` · `linux` · `wsl` · `other`)."""
    if platform.startswith("darwin"):
        return "macos"
    if platform.startswith("linux"):
        return "wsl" if in_wsl else "linux"
    return "other"


def knock_version(version: str) -> str:
    """knock 본문 · TXT 의 `version` — `^[0-9A-Za-z.+-]{1,32}$` 에 맞춘 rcm 판. 밖의 글자는 빼고
    32자에서 자른다. 남는 것이 없으면 `0` 이다(서버가 신청을 형식 오류로 거절하지 않게)."""
    kept = "".join(c for c in version if c in _KNOCK_VERSION_CHARS)[:KNOCK_VERSION_MAX]
    return kept or "0"


#: `Retry-After` 숫자의 자릿수 상한(앞의 0 을 뺀 뒤) — 넘으면 `int()` 를 부르지 않고 상한이다
_RETRY_AFTER_MAX_DIGITS = 6


def retry_after_seconds(raw: str | None) -> float:
    """429 의 `Retry-After` 를 초로 읽는다. ASCII 숫자만 읽고(날짜 꼴 · 소수 · 음수 · 전각 숫자는
    깨진 값), 깨졌거나 없으면 10초, 60초에서 자른다(§4.2).

    `int()` 를 부르기 전에 자릿수를 본다. 파이썬은 4300자리를 넘는 문자열에 `ValueError` 를 내고,
    그 값을 보낸 위장 응답기가 429 한 번으로 기기의 기다림을 끝낼 수 있었다(P3 1라운드). 앞의 0 을
    뺀 숫자가 여섯 자리를 넘으면 아주 긴 값이니 상한 60초다."""
    text = (raw or "").strip()
    if not text or not (text.isascii() and text.isdecimal()):
        return KNOCK_RETRY_AFTER_DEFAULT
    digits = text.lstrip("0") or "0"
    if len(digits) > _RETRY_AFTER_MAX_DIGITS:  # mutcheck: knock-retry-after-huge-crashes
        return KNOCK_RETRY_AFTER_MAX
    return min(float(int(digits)), KNOCK_RETRY_AFTER_MAX)


#: 이름을 준 `--bind` 의 거절 — setup 은 이름을 풀지 않는다(DNS · mDNS, P5 A-E7)
NAME_NOT_ADDRESS = "give an address, not a name"


#: 괄호를 친 IPv6 주소(`[::1]`)의 거절 — 이름이 아니라 괄호가 문제다(P6 재확인 6)
BRACKETED_ADDRESS = "write an IPv6 address without the brackets, such as ::1"


def is_address(text: str) -> bool:
    """IPv4 · IPv6 주소 글자인가. 이름(`localhost` · `macmini.local`)은 아니다 — 풀지 않는다."""
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def address_problem(text: str) -> str | None:
    """`--bind` 글자의 문제 — 주소면 None, 괄호를 친 주소(`[::1]`)면 괄호를 빼라는 말, 그 밖은
    이름이라는 말. 이름을 풀지 않는다."""
    if is_address(text):
        return None
    if text.startswith("[") and text.endswith("]") and is_address(text[1:-1]):
        return BRACKETED_ADDRESS
    return NAME_NOT_ADDRESS


def normal_address(text: str) -> str:
    """주소를 적는 꼴 하나로 — IPv6 은 줄인 꼴(`0:0:0:0:0:0:0:0` → `::`, `0:0::1` → `::1`)이다.
    그래야 `bind_kind` 의 `::` · `::1` 과 같은 글자로 견준다. IPv4 는 그대로다."""
    address = ipaddress.ip_address(text)
    return str(address) if address.version == 6 else text


def bind_kind(address: str) -> str:
    if address == ALL_ADDRESS or address == "::":
        return ALL
    if address in _LOOPBACK or address.startswith("127."):
        return LOOPBACK
    if ipv4_rank(address) == 1:  # 100.64/10 — Tailscale(CGNAT)
        return TAILSCALE
    return LAN


def bind_choices(addresses: Sequence[str]) -> list[tuple[str, str]]:
    """역할 2·4 의 bind 선택지(⛔ Q10 추천). Tailscale 주소가 있으면 그것만 권하고, 없으면 LAN
    인터페이스 주소와 `0.0.0.0` 이다. 루프백은 선택지가 아니다 — 워커가 닿지 못한다. 직접 입력은
    따로 받는다(이 머신의 주소만)."""
    seen = list(dict.fromkeys(a for a in addresses if bind_kind(a) in (TAILSCALE, LAN)))
    tailnet = [(a, TAILSCALE) for a in seen if bind_kind(a) == TAILSCALE]
    if tailnet:
        return tailnet
    return [(a, LAN) for a in seen] + [(ALL_ADDRESS, ALL)]


def bind_warnings(kind: str) -> list[str]:
    """그 bind 를 고르면 따라오는 경고. 읽기 인증은 제안하지 않는다 — 있는 모드(`none` · `basic`)
    가운데 `basic` 은 TLS 프록시 뒤에서만 쓰고, 토큰으로 읽기를 막는 모드는 없다(⛔ Q14)."""
    if kind == TAILSCALE:
        return [TAILSCALE_NOTE, TAILNET_OPEN]
    if kind == LAN:
        return [READ_OPEN, DHCP_NOTE]
    if kind == ALL:
        return [READ_OPEN]
    if kind == LOOPBACK:
        return [LOOPBACK_NOTE]
    return []


def advertise_default(kind: str) -> bool:
    """대화형 질문의 기본값 — 서버의 기본 규칙(bind 가 루프백이 아니면 켬)과 같다. Tailscale 은
    묻지 않고 끈다."""
    return kind in (LAN, ALL)


def toml_str(value: str) -> str:
    # JSON 문자열의 이스케이프는 TOML 기본 문자열에서도 그 뜻이다
    return json.dumps(value, ensure_ascii=False)


def set_value(text: str, key: str, literal: str, *, commented: bool = False) -> str:
    """템플릿의 `key = …` 줄 하나의 값만 바꾼다. 뒤 주석은 남긴다. `commented` 면 `# key = …`
    줄을 살려 쓴다. 정확히 한 줄이 아니면 템플릿이 바뀐 것이다 — 조용히 넘어가지 않는다."""
    head = r"#\s*" if commented else ""
    rx = re.compile(rf'^{head}{re.escape(key)}\s*=\s*("[^"\n]*"|[^\s#]+)', re.M)
    if len(rx.findall(text)) != 1:
        raise RuntimeError(f"template must have exactly one '{key} = …' line")
    return rx.sub(lambda m: f"{key} = {literal}", text, count=1)


def server_toml(
    template: str,
    *,
    bind: str,
    port: int,
    data_dir: str,
    lanes: int,
    advertise: bool | None,
    worker_binaries_dir: str | None = None,
) -> str:
    """서버 템플릿에서 bind · port · data_dir · lanes(· advertise · worker_binaries_dir)만 바꾼다.
    줄 수는 그대로다. `worker_binaries_dir` 는 한 줄 설치가 `World` 로 줄 때만 쓴다(M8 §4.7)."""
    text = set_value(template, "bind", toml_str(bind))
    text = set_value(text, "port", str(port))
    # Windows 템플릿은 켜진 data_dir 줄이 주석이다(`paths.localize`) — 그 줄을 살려 쓴다
    in_comment = re.search(r"^data_dir\s*=", text, re.M) is None
    text = set_value(text, "data_dir", toml_str(data_dir), commented=in_comment)
    text = set_value(text, "lanes", str(lanes))
    if advertise is not None:
        text = set_value(text, "advertise", "true" if advertise else "false", commented=True)
    if worker_binaries_dir is not None:
        text = set_value(text, "worker_binaries_dir", toml_str(worker_binaries_dir), commented=True)
    return text


# ── 버전 프로브 켜기(M8 §4.7) ─────────────────────────────────────────────────

_PROBE_HEAD = re.compile(r"^# \[\[probes\]\]\s*$")
_PROBE_ARGV = re.compile(r'^# argv = \["([^"]+)"')
_PROBE_NAME = re.compile(r'^# name = "([^"]+)"')
_LIVE_PROBES = re.compile(r"^\[\[probes\]\]", re.M)


def _probe_groups(lines: list[str]) -> list[tuple[int, int, str, str]]:
    """템플릿 목록의 프로브 묶음 — (시작 줄, 끝 줄(포함하지 않음), 프로브 이름, 프로그램). 묶음은
    `# [[probes]]` 에서 시작해 `#` 하나짜리 줄이 이어지는 동안이다 — `##` 설명 · 빈 `#` 줄 · 다음
    `# [[probes]]` 가 끝이다. 그 묶음의 `# [[tools]]` 블록이 함께 든다."""
    groups: list[tuple[int, int, str, str]] = []
    i = 0
    while i < len(lines):
        if not _PROBE_HEAD.match(lines[i]):
            i += 1
            continue
        end = i + 1
        while (
            end < len(lines) and lines[end].startswith("# ") and not _PROBE_HEAD.match(lines[end])
        ):
            end += 1
        name = program = ""
        for ln in lines[i:end]:
            if not name and (m := _PROBE_NAME.match(ln)):
                name = m.group(1)
            if not program and (m := _PROBE_ARGV.match(ln)):
                program = m.group(1)
        groups.append((i, end, name, program))
        i = end
    return groups


def enable_probes(text: str, found: Callable[[str], bool]) -> tuple[str, list[str]]:
    """`server.toml` 의 목록에서 `found(프로그램)` 이 참인 프로브의 `[[probes]]` ·
    `[[tools]]` 블록을 주석에서 꺼낸다 — `#` 하나짜리 줄의 `# ` 만 떼고 `##` 설명은 두며 줄 수는
    그대로다. 이미 `[[probes]]`
    가 하나라도 있으면(관리자가 쓴 목록) 아무것도 고치지 않는다. 켠 프로브의 이름을 함께 준다."""
    if _LIVE_PROBES.search(text):  # mutcheck: m8-probes-overwrite-admin-list
        return text, []
    lines = text.splitlines(keepends=True)
    enabled: list[str] = []
    for start, end, name, program in _probe_groups(lines):
        if not program or not found(program):
            continue
        for k in range(start, end):
            lines[k] = lines[k][2:]
        enabled.append(name)
    return "".join(lines), enabled


def template_value(template: str, key: str) -> str | None:
    """템플릿의 기본값(`port = 8787` 의 `8787`) — 대화형 질문의 기본값으로 쓴다."""
    m = re.search(rf'^{re.escape(key)}\s*=\s*"?([^"\s#]+)"?', template, re.M)
    return m.group(1) if m else None


def server_plist(*, rcm: Path, config: Path, home: Path, label: str, log: Path, path: str) -> bytes:
    """launchd plist(macOS) — `rcm serve --config <server.toml>`. 토큰은 싣지 않는다."""
    doc = {
        "Label": label,
        "ProgramArguments": [str(rcm), "serve", "--config", str(config)],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10,
        "SoftResourceLimits": {"NumberOfFiles": NOFILE},
        "WorkingDirectory": str(home),
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
        "EnvironmentVariables": {
            "PATH": path,
            "HOME": str(home),
            "LANG": "en_US.UTF-8",
            "PYTHONUNBUFFERED": "1",
        },
    }
    return plistlib.dumps(doc)


class UnitValueError(ValueError):
    """systemd 유닛에 쓸 수 없는 값 — 줄바꿈 · 제어 문자. setup 은 사용법 오류(종료 2)로 본다."""


def _unit_text(value: str) -> str:
    """유닛의 한 값. 줄바꿈 · 제어 문자는 유닛의 줄을 끊거나 바꾸므로 거절하고, `%` 는 지정자라
    `%%` 로 쓴다(systemd.unit 「Specifiers」)."""
    bad = next((c for c in value if ord(c) < 32 or ord(c) == 127), None)
    if bad is not None:
        raise UnitValueError(
            f"{value!r} holds a line break or control character, which a systemd unit cannot hold"
        )
    return value.replace("%", "%%")


def unit_path(value: str | Path) -> str:
    """경로 하나를 받는 키(`WorkingDirectory=` · `StandardOutput=append:`)의 값 — 따옴표를 풀지
    않는 키라 공백은 그대로 둔다."""
    return _unit_text(str(value))


def unit_word(value: str | Path, *, exec_line: bool = False) -> str:
    """`ExecStart=` 의 인자 하나 또는 `Environment=` 의 할당 하나(systemd.syntax 「Quoting」).
    공백 · 따옴표 · 백슬래시가 있으면 큰따옴표로 감싸고 안의 `\\` · `"` 를 escape 한다.
    `ExecStart=` 에서는 `$` 가 환경변수라 `$$` 로 쓴다(systemd.service 「Command lines」)."""
    text = _unit_text(str(value))
    if exec_line:
        text = text.replace("$", "$$")
    if text == "" or any(c.isspace() or c in "\"'\\;" for c in text):
        text = '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def exec_start(argv: Sequence[str | Path]) -> str:
    """`ExecStart=` 의 값 — 인자마다 `unit_word`."""
    return " ".join(unit_word(a, exec_line=True) for a in argv)


def server_unit(*, rcm: Path, config: Path, home: Path, label: str, log: Path, path: str) -> bytes:
    """systemd 사용자 유닛(Linux) — `systemctl --user` 로 올린다. 토큰은 싣지 않는다. 경로는
    `unit_path` · `unit_word` 로 쓴다 — 공백 · `%` · `$` 가 든 홈과 venv 도 그대로 읽힌다."""
    text = f"""# remote_ci_monitor server ({label}) — written by `rcm setup`.
[Unit]
Description=remote_ci_monitor job server ({label})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={unit_path(home)}
ExecStart={exec_start([rcm, "serve", "--config", config])}
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM
KillMode=mixed
TimeoutStopSec=30
LimitNOFILE={NOFILE}
Environment=PYTHONUNBUFFERED=1
Environment=LANG=en_US.UTF-8
Environment={unit_word(f"HOME={home}")}
Environment={unit_word(f"PATH={path}")}
StandardOutput=append:{unit_path(log)}
StandardError=append:{unit_path(log)}

[Install]
WantedBy=default.target
"""
    return text.encode("utf-8")


def worker_unit(*, rcm: Path, config: Path, home: Path, label: str, log: Path, path: str) -> bytes:
    """setup 이 쓰는 워커의 systemd 사용자 유닛 — 서버 유닛(`server_unit`)과 같은 방식으로 라벨의
    로그(`StandardOutput=append:`)와 `HOME` 을 싣는다(P5 B-E13 · A-E9). 토큰은 싣지 않는다.
    `rcm init worker --service-file` 은 지금처럼 `cli.worker_unit` 을 쓴다."""
    text = f"""# remote_ci_monitor worker ({label}) — written by `rcm setup`.
# The token is not in this file: put `token = "…"` in {unit_path(config)} (mode 600).
[Unit]
Description=remote_ci_monitor worker ({label})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={unit_path(home)}
ExecStart={exec_start([rcm, "worker", "--config", config])}
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM
KillMode=mixed
TimeoutStopSec=30
Environment=PYTHONUNBUFFERED=1
Environment=LANG=en_US.UTF-8
Environment={unit_word(f"HOME={home}")}
Environment={unit_word(f"PATH={path}")}
StandardOutput=append:{unit_path(log)}
StandardError=append:{unit_path(log)}

[Install]
WantedBy=default.target
"""
    return text.encode("utf-8")


#: 서비스 관리자가 서비스 파일을 읽는 시스템 자리 — 사용자 자리(`install_dir`)와 함께 setup 이
#: 쓰지 않는 곳이다(§4.1 「설치 자리에 쓰지 않는다」). guard 의 `SETUP_SERVICE_PLACES` 와 같다
SYSTEM_SERVICE_DIRS = (
    Path("/Library/LaunchAgents"),
    Path("/Library/LaunchDaemons"),
    Path("/etc/systemd/user"),
    Path("/etc/systemd/system"),
)


def install_places(home: Path, xdg: Path | None = None) -> tuple[Path, ...]:
    """서비스 관리자가 읽는 자리 전부 — launchd · systemd 의 사용자 자리와 시스템 자리. `xdg`
    (`$XDG_CONFIG_HOME`)를 주면 systemd 가 읽는 `$XDG_CONFIG_HOME/systemd/user` 도 든다(batch 10
    H2)."""
    user = (install_dir(LAUNCHD, home), install_dir(SYSTEMD, home))
    if xdg is not None:
        user += (xdg / "systemd" / "user",)
    return (*user, *SYSTEM_SERVICE_DIRS)


def xdg_config_home(environ: Mapping[str, str]) -> Path | None:
    """`$XDG_CONFIG_HOME` — 절대 경로일 때만(XDG 규약은 상대 경로를 버린다)."""
    raw = environ.get("XDG_CONFIG_HOME")
    return Path(raw) if raw and os.path.isabs(raw) else None


def folds_case(platform: str) -> bool:
    """그 플랫폼의 파일시스템을 대소문자를 가리지 않는 것으로 보나. macOS 의 기본 볼륨(APFS ·
    HFS+)은 가리지 않는다 — `~/library/launchagents` 가 `~/Library/LaunchAgents` 다. 볼륨마다
    재는 길(pathconf `_PC_CASE_SENSITIVE`)은 파이썬이 내주지 않으므로 darwin 이면 늘 접는다(막는
    쪽). 플랫폼은 호출자가 준다(`sys.platform` 을 여기서 읽지 않는다 — P3 3라운드 v1-5). 훅
    (`tools/guard_production.py`)의 `FOLD_CASE` 와 같은 규칙이다. Windows 의 NTFS 도 가리지
    않는다."""
    return platform.startswith("darwin") or platform == "win32"


def place_key(path: str | Path, *, fold_case: bool) -> str:
    """경로를 견줄 때 쓰는 글자 — `normpath` 하고, 대소문자를 가리지 않는 디스크면 접는다
    (유니코드 정규화도 같이 한다. macOS 는 정규화 형태도 가리지 않는다)."""
    text = os.path.normpath(str(path))
    if os.sep == "\\":  # Windows: 폴더 안인지는 `/` 로 본다(`same_or_inside`)
        text = text.replace("\\", "/")
    if fold_case:
        text = unicodedata.normalize("NFC", text).casefold()
    return text


def install_place_of(
    path: Path,
    home: Path,
    *,
    fold_case: bool,
    xdg: Path | None = None,
    resolve: Callable[[Path], Path] | None = None,
) -> Path | None:
    """`path` 가 설치 자리 안이면 그 자리. 바로 아래만이 아니라 그 안 전부다 — systemd 는
    `<유닛>.d/` 의 drop-in 도 읽는다. 경로는 글자로 비교하고, `resolve`(심볼릭 링크를 푸는 함수 —
    I/O 라 호출자가 준다)를 주면 푼 경로끼리도 견준다(batch 10 H2: 설치 자리를 가리키는 폴더
    링크). 대소문자는 `place_key` 가 `fold_case` 대로 다룬다."""
    for place in install_places(home, xdg):
        if same_or_inside(path, place, fold_case=fold_case):
            return place
        if resolve is not None and same_or_inside(
            resolve(path), resolve(place), fold_case=fold_case
        ):
            return place
    return None


def install_dir(manager: str, home: Path) -> Path:
    if manager == LAUNCHD:
        return home / "Library" / "LaunchAgents"
    return home / ".config" / "systemd" / "user"


def install_path(label: str, manager: str, home: Path) -> Path:
    """라벨의 서비스 파일이 설치될 자리. setup 이 찍는 복사 명령의 목적지이고, doctor 가
    setup 자리의 파일에서 거꾸로 찾는 자리다(6-B-V1: 유닛 이름 규칙 하나를 같이 쓴다)."""
    return install_dir(manager, home) / service_file_name(label, manager)


def label_of_file(name: str) -> tuple[str, str] | None:
    """서비스 파일 이름 → (라벨, 서비스 관리자). `service_file_name` 을 거꾸로 푼다 — 표준 유닛
    이름(`rcm-server.service`)은 표준 라벨로 돌린다. 서비스 파일 이름이 아니면 None."""
    if name.endswith(".plist"):
        return name.removesuffix(".plist"), LAUNCHD
    if name.endswith(".xml"):
        return name.removesuffix(".xml"), TASK
    if name.endswith(".service"):
        base = name.removesuffix(".service")
        standard = {unit: label for label, unit in _STANDARD_UNITS.items()}
        return standard.get(base, base), SYSTEMD
    return None


def log_dir(manager: str, home: Path) -> Path:
    if manager == LAUNCHD:
        return home / "Library" / "Logs" / "rcm"
    if manager == TASK:  # 지킴이가 쓴다. 워커의 기본 data_dir 이고 라벨과 상관없이 하나다
        return home / ".local" / "share" / "rcm-worker"
    return home / ".local" / "state" / "rcm"


def keeper_log(home: Path) -> Path:
    """지킴이의 로그 — 워커의 출력과 지킴이의 줄(§4.8)."""
    return log_dir(TASK, home) / "worker.log"


def gui_domain(uid: int | None = None) -> str:
    """launchd 의 사용자 도메인 `gui/<uid>` — 숫자 uid 를 그대로 쓴다. 사람이 복사해 붙이는 줄에
    셸 치환(`$(id -u)`)을 두지 않는다(온보딩 시험 OB3, 2026-11-26). uid 를 주지 않으면 이
    프로세스의 것이다."""
    return f"gui/{os.getuid() if uid is None else uid}"


def install_commands(
    manager: str,
    *,
    staged: Path,
    installed: Path,
    label: str,
    log: Path,
    uid: int | None = None,
    worker: bool = False,
) -> list[str]:
    """사람이 칠 명령(⛔ Q9: setup 은 등록도 시작도 하지 않는다).

    복사는 있는 파일을 덮지 않는 `cp -n` 이다. 그 종료 코드는 macOS 와 GNU 가 다르게 낸다(macOS 는
    건너뛰면 1, coreutils 는 판마다 다르다, 6-B-U2) — 그래서 시작 명령은 `cp` 의 종료 코드가 아니라
    `cmp -s` 로 설치 자리의 파일이 방금 쓴 파일과 같을 때만 돈다. 다르면 있던 파일을 그대로 두고
    멈춘다."""
    q = shlex.quote
    copy = f"cp -n {q(str(staged))} {q(str(installed))}"
    same = f"cmp -s {q(str(staged))} {q(str(installed))} && "
    # 시작하지 않았으면 조용히 끝나지 않는다(P3 v1-9). `a && b || c` 라 시작이 실패해도 이 줄이
    # 나온다 — 그래서 문장이 둘 다 말하고, 바꿔 끼우는 길도 가리킨다(P5 B-E2)
    if manager == LAUNCHD:
        start = f"launchctl bootstrap {gui_domain(uid)} {q(str(installed))}"
        if worker:  # 안에서 치운 워커의 이름표에는 launchd 의 꺼짐 표시가 남는다(M10 §13 25 행)
            start = f"launchctl enable {gui_domain(uid)}/{q(label)} && {start}"
        swap = "launchctl bootout, cp without -n, launchctl bootstrap"
    else:
        unit = installed.name
        start = f"systemctl --user daemon-reload && systemctl --user enable --now {q(unit)}"
        swap = "systemctl --user disable --now, cp without -n, daemon-reload, enable --now"
    said = (
        ' || echo "not started: the installed file differs from the one setup wrote,'
        f' or the start failed; to replace an installed one: {swap}"'
    )
    folders = f"mkdir -p {q(str(log.parent))} {q(str(installed.parent))}"
    return [folders, copy, same + start + said]


def replace_commands(
    manager: str,
    *,
    staged: Path,
    installed: Path,
    label: str,
    uid: int | None = None,
    worker: bool = False,
) -> list[str]:
    """이미 올라간 서비스를 setup 이 쓴 파일로 바꿔 끼우는 순서(P5 B-E2) — 내리고, 덮어
    쓰고(`cp`, `-n` 없이), 다시 올린다. `--force service` 로 다시 썼을 때와 같은 라벨이 이미
    올라가 있을 때 찍는다."""
    q = shlex.quote
    copy = f"cp {q(str(staged))} {q(str(installed))}"
    if manager == LAUNCHD:
        gui = gui_domain(uid)
        enable = [f"launchctl enable {gui}/{q(label)}"] if worker else []
        return [
            f"launchctl bootout {gui}/{q(label)}",
            copy,
            *enable,
            f"launchctl bootstrap {gui} {q(str(installed))}",
        ]
    unit = q(installed.name)
    return [
        f"systemctl --user disable --now {unit}",
        copy,
        "systemctl --user daemon-reload",
        f"systemctl --user enable --now {unit}",
    ]


#: 제거 줄 바로 앞에 찍는 줄 — 그 줄이 내리기의 실패와 상관없이 설치 파일을 지운다는 것
#: (batch 10 L2). 제거 줄 자체는 셸에 그대로 붙일 수 있게 둔다(zsh 는 대화형에서 `#` 를 주석으로
#: 읽지 않는다)
REMOVE_NOTE = (
    "the line below deletes the installed service file even when the unload fails — if the "
    "service is still running, stop it first"
)


def remove_line(
    manager: str | None,
    *,
    installed: Path | None,
    label: str | None,
    files: Sequence[Path],
    staged: Path | None = None,
    preloaded: bool = False,
    uid: int | None = None,
) -> str:
    """setup 이 한 일을 되돌리는 한 줄(P5 B-E3) — 서비스를 내리고(launchd `bootout`, systemd
    `disable --now`), 설치한 서비스 파일과 setup 이 쓴 파일을 지운다. data_dir 은 지우지 않는다.

    설치 자리의 파일은 setup 이 쓴 파일(`staged`)과 같을 때만(`cmp -s`) 내리고 지운다 — 다르면
    그 서비스는 다른 누가 쓴 것이라 그대로 둔다(P6 재확인 3 · v2-3). 같으면 내리기의 성패와
    상관없이 지운다(`cmp && { 내리기; rm; }`). 같은 라벨이 setup 전에 이미
    올라가 있었으면(`preloaded`) 그 서비스는 setup 이 쓴 것이 아닐 수 있다고 덧붙인다."""
    q = shlex.quote
    rm = "rm -f " + " ".join(q(str(p)) for p in files)
    service = ""
    if manager in (LAUNCHD, SYSTEMD) and installed is not None and staged is not None:
        same = f"cmp -s {q(str(staged))} {q(str(installed))}"
        gone = f"rm -f {q(str(installed))}"
        # 내리기가 실패해도(이미 내려간 서비스 · 닿지 않는 버스) cmp 가 같으면 지운다 — `&&` 로
        # 이으면 내리기의 실패가 `rm -f` 를 건너뛰었다(P6 재확인 v1-5 · v2-4)
        if manager == LAUNCHD and label:
            service = f"{same} && {{ launchctl bootout {gui_domain(uid)}/{q(label)}; {gone}; }}; "
        elif manager == SYSTEMD:
            unit = q(installed.name)
            service = (
                f"{same} && {{ systemctl --user disable --now {unit}; {gone}; "
                "systemctl --user daemon-reload; }; "
            )
    line = f"to remove: {service}{rm}"
    if service and preloaded:
        line += (
            f" (a service labelled {label} was already loaded before setup: it may not be one "
            "setup wrote, so the cmp keeps it unless its installed file is the one setup wrote)"
        )
    return line


def rcm_invocation(rcm: Path | None, *, windows: bool = False) -> str:
    """`rcm` 을 부르는 말머리 — 절대 경로면 그 경로(Windows 는 PowerShell 따옴표, 따옴표로 시작하면
    `&` 로 띄운다), 모르면 `rcm`."""
    if rcm is None:
        return "rcm"
    quoted = _windows_quote(str(rcm)) if windows else shlex.quote(str(rcm))
    return ("& " if windows and quoted.startswith("'") else "") + quoted


def token_commands(rcm: Path, config: Path, *, windows: bool = False) -> list[str]:
    """coordinator 계열의 토큰 명령 — 서비스와 같은 빌드로 실행한다(다른 빌드는 DB 를 열면서
    마이그레이션한다). client 권한이고 `--admin` 은 붙이지 않는다. `--config` 는 하위 명령
    앞이다. 워커는 짝짓기(`rcm pair --worker`)가 먼저이고 토큰 명령은 「without pairing」 이다
    (M5t-c R12 · TR27 개정, docs/m5tc-workplan.md §4.6). Windows 면 PowerShell 에 칠 꼴이다 —
    `doctor_command` 처럼 따옴표로 시작하는 명령은 `&` 로 띄운다."""
    q = _windows_quote if windows else shlex.quote
    call = rcm_invocation(rcm, windows=windows)
    head = f"{call} token --config {q(str(config))} add"
    return [
        f"{head} CLIENT_NAME",
        f"add a worker: {call} pair --worker (then on the worker: rcm setup "
        "--role worker --pair --server <URL>)",
        f"without pairing: {head} WORKER_NAME --worker",
    ]


def doctor_command(
    role: str,
    *,
    rcm: Path | None = None,
    config: Path | None = None,
    service_file: Path | None = None,
    windows: bool = False,
) -> str:
    """마지막에 칠 `rcm doctor` — setup 이 쓴 rcm 의 절대 경로로, 사용자가 준 `--config` ·
    `--service-file` 을 그대로 붙인다(P5 B-E7). 그래야 PATH 의 다른 빌드나 기본 자리의 다른
    설정을 보지 않는다. Windows 면 PowerShell 에 칠 꼴이다(따옴표로 시작하는 명령은 `&` 로
    띄운다)."""
    q = _windows_quote if windows else shlex.quote
    words = [q(str(rcm)) if rcm is not None else "rcm", "doctor", "--role", role]
    if config is not None:
        words += ["--config", q(str(config))]
    if service_file is not None:
        words += ["--service-file", q(str(service_file))]
    return ("& " if windows and words[0].startswith("'") else "") + " ".join(words)


def powershell_quote(text: str) -> str:
    """PowerShell 이 글자 그대로 읽는 말. 큰따옴표 안의 `$이름` 과 역따옴표는 바꿔 읽는다.

    PowerShell 은 굽은 작은따옴표(U+2018 ~ U+201B)도 작은따옴표로 읽으므로 같이 겹쳐 쓴다."""
    return "'" + re.sub("(['\u2018-\u201b])", r"\1\1", text) + "'"


def _windows_quote(text: str) -> str:
    return text if re.fullmatch(r"[\w:\\/.~-]+", text) else powershell_quote(text)


def db_version_note(have: int | None, want: int) -> str | None:
    """`--reuse-data-dir` 로 고른 폴더의 DB 헤더(`user_version`)와 이 빌드의 `DB_VERSION`
    (6-B-V3). 같으면 None. 헤더를 못 읽었으면 모른다고 적는다."""
    if have is None:
        return "cannot read the database version from rcm.sqlite3's header"
    if have < want:
        return (
            f"rcm.sqlite3 is v{have} and this build knows v{want}: the service migrates it to "
            f"v{want} when it starts, and a build older than this one cannot open it afterwards"
        )
    if have > want:
        return (
            f"rcm.sqlite3 is v{have}, newer than this build (v{want}): this build's server "
            "refuses to start on it"
        )
    return None


# ── Windows 의 부팅 작업(docs/m5y-workplan.md §4.8, 결정 468 · 474 · 476) ────

#: 작업이 `pythonw -m` 으로 띄우는 지킴이. 워커를 띄우고 죽으면 다시 띄운다
KEEPER_MODULE = "remote_ci_monitor.worker_keeper"
TASK_NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"
#: 작업 스케줄러가 명령 줄에서 바꿔 읽는 글자: 환경 변수 `%NAME%` 과 실행 인자 `$(Arg0)`
_TASK_EXPANDS = re.compile(r"%[^%]+%|\$\(")
#: XML 1.0 에 실을 수 없는 글자
_NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


@dataclass(frozen=True)
class TaskFacts:
    """작업 XML 에서 읽은 것. setup 이 쓴 파일, `schtasks /Query /XML` 의 답 어느 쪽이든 같다."""

    user: str
    logon: str
    run_level: str
    command: str
    arguments: tuple[str, ...]
    #: 동작의 개수 — rcm 의 작업은 프로그램 하나만 띄운다(M2)
    actions: int = 1
    #: 켜져 있는 방아쇠의 종류(정렬) — 부팅 · 등록 때 시작한다
    triggers: tuple[str, ...] = ("BootTrigger", "RegistrationTrigger")
    #: 작업의 동작을 정하는 설정(이름, 값)을 이름순으로. 빠진 `Enabled` 는 「true」다. 실패하면 다시
    #: 띄우는 간격 · 횟수와 우선순위도 rcm 이 쓰는 값이다(HIGH-12)
    settings: tuple[tuple[str, str], ...] = (
        ("AllowStartOnDemand", "true"),
        ("DisallowStartIfOnBatteries", "false"),
        ("Enabled", "true"),
        ("ExecutionTimeLimit", "PT0S"),
        ("MultipleInstancesPolicy", "IgnoreNew"),
        ("Priority", "5"),
        ("RestartOnFailure/Count", "255"),
        ("RestartOnFailure/Interval", "PT1M"),
        ("RunOnlyIfIdle", "false"),
        ("RunOnlyIfNetworkAvailable", "false"),
        ("StartWhenAvailable", "false"),
        ("StopIfGoingOnBatteries", "false"),
    )
    #: 동작의 작업 폴더 — rcm 은 쓰지 않는다. 있으면 `python -m` 이 그 폴더의 모듈을 먼저 찾는다
    working_directory: str = ""
    #: 켜져 있는 방아쇠마다 종류와 그 속성(지연 · 반복 …)을 한 줄로 — 종류만 보면 지연이 붙은
    #: 방아쇠도 같아 보인다
    trigger_props: tuple[str, ...] = ("BootTrigger", "RegistrationTrigger")


#: `task_facts` 가 읽어 견주는 설정의 이름
TASK_SETTING_NAMES = (
    "AllowStartOnDemand",
    "DisallowStartIfOnBatteries",
    "Enabled",
    "ExecutionTimeLimit",
    "MultipleInstancesPolicy",
    "Priority",
    "RestartOnFailure/Count",
    "RestartOnFailure/Interval",
    "RunOnlyIfIdle",
    "RunOnlyIfNetworkAvailable",
    "StartWhenAvailable",
    "StopIfGoingOnBatteries",
)
#: 빠진 설정을 스케줄러가 읽는 값 — 쓴 파일에는 없고 읽어 온 파일에는 적혀 있어도 같게 본다.
#: 시작을 막을 수 있는 설정(`RunOnlyIfIdle` …)이 켜져 있으면 다르다(N9)
TASK_SETTING_DEFAULTS = {
    "AllowStartOnDemand": "true",
    "Enabled": "true",
    "RunOnlyIfIdle": "false",
    "RunOnlyIfNetworkAvailable": "false",
    "StartWhenAvailable": "false",
}


def store_python(base_prefix: str) -> bool:
    """Microsoft Store 판 Python 인가(결정 486). 그 판은 파일 쓰기를 앱마다 다른 자리로 돌려
    부팅 작업이 설정을 찾지 못할 수 있다."""
    parts = PureWindowsPath(base_prefix).parts
    return any(p.casefold() == "windowsapps" for p in parts)  # mutcheck: win-store-python-accepted


def console_python(executable: str) -> str:
    """작업이 띄우는 `pythonw.exe` 옆의 `python.exe` — 지킴이는 워커를 이것으로 띄운다. 워커에게는
    콘솔이 있어야 잡에 Ctrl-Break 를 보낼 수 있다."""
    path = PureWindowsPath(executable)
    return str(path.with_name("python.exe")) if path.name.lower() == "pythonw.exe" else executable


def keeper_arguments(
    config: str | Path, role: str = "worker", *, standby: bool = False
) -> list[str]:
    """지킴이의 인자. 설정은 절대 경로다 — 작업의 환경에 `USERPROFILE` 이 없을 수 있다.

    워커의 인자는 `--role` 을 싣지 않는다 — 이미 등록된 작업과 글자까지 같아야 견줄 수 있다.
    서버(`role="serve"`)만 `--role serve` 를 더한다. `standby` 는 설정 앞에 `--standby` 를 더한다
    — 설정 파일이 없으면 아무것도 띄우지 않고 0 으로 끝나는 대기 작업이다(메인 교체가 미리 둔다)."""
    if role == "worker":
        head = ["-m", KEEPER_MODULE]
    elif role == "serve":
        head = ["-m", KEEPER_MODULE, "--role", "serve"]
    else:
        raise ValueError(f"the role {role!r} is not worker or serve")
    return [*head, *(["--standby"] if standby else []), "--config", str(config)]


@dataclass(frozen=True)
class KeeperLine:
    """지킴이 인자 한 줄이 말하는 것 — 역할(`worker` · `serve`) · 대기인가 · 지키는 설정 경로."""

    role: str
    standby: bool
    config: str


def keeper_line(arguments: Sequence[str]) -> KeeperLine | None:
    """`keeper_arguments` 가 만든 꼴이면 그것이 말하는 것, 아니면 None. 글자 하나도 다른 줄은
    지킴이의 줄이 아니다 — 작업이 돌리는 것은 정확히 이 꼴뿐이다."""
    words = list(arguments)
    if not words:
        return None
    config = words[-1]
    for role in ("worker", "serve"):
        for standby in (False, True):
            if words == keeper_arguments(config, role, standby=standby):
                return KeeperLine(role, standby, config)
    return None


def _task_text(value: str) -> str:
    """작업 XML 에 실을 글자. 스케줄러가 바꿔 읽을 글자나 XML 에 없는 글자면 `ValueError`."""
    if _NOT_XML.search(value) or "\n" in value or "\r" in value:
        raise ValueError(f"{value!r} has a control character")
    found = _TASK_EXPANDS.search(value)
    if found:
        raise ValueError(
            f"{value!r} holds {found.group()!r}, which Task Scheduler replaces — use another path"
        )
    return escape(value)


def task_xml(
    *,
    command: str,
    arguments: Sequence[str],
    user: str,
    label: str,
    role: str = "worker",
    enabled: bool = True,
) -> bytes:
    """부팅 작업 XML(§4.8 의 표). 암호 없이(`S4U`) 관리자 권한 없이(`LeastPrivilege`) 돈다.
    `enabled=False` 면 꺼진 채로 등록한다 — 옮기기의 5(M17 §4.9)가 쓴다. 꺼진 작업은 방아쇠가
    있어도 뜨지 않는다.

    `WorkingDirectory` 는 쓰지 않는다. `python -m` 은 작업 폴더에서 먼저 모듈을 찾으므로, 일반
    사용자가 쓸 수 없는 기본 폴더(`System32`)에 둔다."""
    exe = _task_text(command)
    line = _task_text(subprocess.list2cmdline(list(arguments)))
    described = f"remote_ci_monitor {_task_text(role)} ({_task_text(label)}), written by rcm setup"
    keeper = keeper_line(arguments)
    # 대기 작업은 등록하는 순간 뜨지 않는다 — 낡은 설정을 읽어 띄울 수 있다(R4). 부팅 때 뜨는 길은
    # 지킴이가 활성 표시를 보고 막는다
    off = "" if enabled else "\n    <Enabled>false</Enabled>"
    registration = (
        ""
        if keeper is not None and keeper.standby
        else """
    <RegistrationTrigger>
      <Enabled>true</Enabled>
    </RegistrationTrigger>"""
    )
    text = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="{TASK_NS}">
  <RegistrationInfo>
    <Description>{described}</Description>
  </RegistrationInfo>
  <Triggers>
    <BootTrigger>
      <Enabled>true</Enabled>
    </BootTrigger>{registration}
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{_task_text(user)}</UserId>
      <LogonType>S4U</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>{off}
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>255</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{exe}</Command>
      <Arguments>{line}</Arguments>
    </Exec>
  </Actions>
</Task>
"""
    return b"\xff\xfe" + text.encode("utf-16-le")


def task_facts(raw: bytes | str) -> TaskFacts:
    """작업 XML 을 읽는다. 작업이 아니거나 명령이 없으면 `ValueError`."""
    if isinstance(raw, bytes):
        try:
            utf16 = raw[:2] in (b"\xff\xfe", b"\xfe\xff")
            raw = raw.decode("utf-16" if utf16 else "utf-8-sig")
        except UnicodeDecodeError as e:
            raise ValueError("the task file is not UTF-16 or UTF-8 text") from e
    # 이미 글자로 풀었다 — 선언의 encoding 을 두면 파서가 그것으로 다시 풀려 한다
    body = re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", raw)
    if "<!DOCTYPE" in body:
        raise ValueError("the task file has a DOCTYPE")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        raise ValueError(f"the task file is not XML ({e})") from e

    def text(path: str) -> str:
        found = root.findtext("/".join(f"{{{TASK_NS}}}{part}" for part in path.split("/")))
        return (found or "").strip()

    command = text("Actions/Exec/Command")
    if root.tag != f"{{{TASK_NS}}}Task" or not command:
        raise ValueError("the task file starts no program")
    principal = "Principals/Principal/"
    ns = f"{{{TASK_NS}}}"
    actions = root.find(f"{ns}Actions")
    triggers = root.find(f"{ns}Triggers")
    enabled = [
        t
        for t in (list(triggers) if triggers is not None else [])
        if (t.findtext(f"{ns}Enabled") or "true").strip().casefold() != "false"
    ]
    on = sorted(t.tag.removeprefix(ns) for t in enabled)
    props = sorted(_trigger_line(t, ns) for t in enabled)
    settings = tuple(
        (
            name,
            text("Settings/" + name) or TASK_SETTING_DEFAULTS.get(name, ""),
        )
        for name in TASK_SETTING_NAMES
    )
    return TaskFacts(
        user=text(principal + "UserId"),
        logon=text(principal + "LogonType"),
        run_level=text(principal + "RunLevel"),
        command=command,
        arguments=split_arguments(text("Actions/Exec/Arguments")),
        actions=len(list(actions)) if actions is not None else 0,
        triggers=tuple(on),
        settings=settings,
        working_directory=text("Actions/Exec/WorkingDirectory"),
        trigger_props=tuple(props),
    )


def task_exec_actions(raw: str) -> list[tuple[str, tuple[str, ...]]]:
    """작업 XML 의 실행 동작을 **모두** `(명령, 인자)` 로. 작업이 아니거나 읽을 수 없으면
    `ValueError`. `task_facts` 는 첫 동작만 본다 — 지킴이가 둘째 동작인 작업을 놓치지 않으려는
    목록 읽기용이다."""
    body = re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", raw)
    if "<!DOCTYPE" in body:
        raise ValueError("the task file has a DOCTYPE")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        raise ValueError(f"the task file is not XML ({e})") from e
    ns = f"{{{TASK_NS}}}"
    if root.tag != f"{ns}Task":
        raise ValueError("the task file is not a task")
    out: list[tuple[str, tuple[str, ...]]] = []
    for exec_ in root.iterfind(f"{ns}Actions/{ns}Exec"):
        command = (exec_.findtext(f"{ns}Command") or "").strip()
        out.append((command, split_arguments((exec_.findtext(f"{ns}Arguments") or "").strip())))
    return out


def _trigger_line(trigger: ET.Element, ns: str) -> str:
    """방아쇠 하나를 종류와 속성(`Enabled` 말고, 안쪽까지)을 이름순으로 이은 한 줄로."""
    found: list[str] = []

    def walk(node: ET.Element, prefix: str) -> None:
        for child in node:
            name = prefix + child.tag.removeprefix(ns)
            if len(child):
                walk(child, name + "/")
            elif name != "Enabled":
                found.append(f"{name}={(child.text or '').strip()}")

    walk(trigger, "")
    kind = trigger.tag.removeprefix(ns)
    return kind + (":" + ";".join(sorted(found)) if found else "")


def split_arguments(line: str) -> tuple[str, ...]:
    """Windows 명령 줄을 인자로 나눈다(`subprocess.list2cmdline` 을 거꾸로 푼다).

    따옴표 앞의 역슬래시 둘은 하나이고, 홀수로 남은 하나는 그 따옴표를 글자로 만든다."""
    out: list[str] = []
    word: str | None = None
    quoted = False
    for piece in re.findall(r'\\*"|\\+|[ \t]+|[^\\" \t]+', line):
        if piece.endswith('"'):
            slashes = len(piece) - 1
            word = (word or "") + "\\" * (slashes // 2)
            if slashes % 2:
                word += '"'
            else:
                quoted = not quoted
        elif piece[0] in " \t" and not quoted:
            if word is not None:
                out.append(word)
            word = None
        else:
            word = (word or "") + piece
    return (*out, word) if word is not None else tuple(out)


def task_lines(label: str, staged: Path) -> dict[str, str]:
    """사람이 관리자 PowerShell 창에서 칠 `schtasks` 줄. 암호(`/RP`)도 덮어쓰기(`/F`)도 없다 — 같은
    이름의 작업이 있으면 schtasks 가 묻는다."""
    name = f"/TN {powershell_quote(label)}"
    return {
        "register": f"schtasks /Create {name} /XML {powershell_quote(str(staged))}",
        "status": f"schtasks /Query {name} /V /FO LIST",
        "end": f"schtasks /End {name}",
        "start": f"schtasks /Run {name}",
        "delete": f"schtasks /Delete {name}",
    }


def task_remove_lines(label: str | None, staged: Path | None, files: Sequence[Path]) -> list[str]:
    """setup 이 한 일을 되돌리는 PowerShell 줄 — 작업을 끝내고 지운 뒤 쓴 파일을 지운다. `del` 은
    이름의 `[ ]` 를 와일드카드로 읽어 다른 파일을 지울 수 있다."""
    lines = []
    if label is not None and staged is not None:
        task = task_lines(label, staged)
        lines = [task["end"], task["delete"]]
    return [*lines, *(f"Remove-Item -LiteralPath {powershell_quote(str(p))}" for p in files)]


# ── 명령줄과 경로 해석 — setup 과 훅이 같이 쓴다 ─────────────────────────────


def add_arguments(p: argparse.ArgumentParser) -> None:
    """`rcm setup` 의 인자. setup 의 파서(`setup.build_parser` · `setup.register`)와 훅의 파서
    (`parse_args`)가 이것 하나로 만든다."""
    p.add_argument("--role", choices=ROLES, help="the role this machine takes")
    p.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="ask nothing; flags the role needs must be given",
    )
    p.add_argument("--server", metavar="URL", help="the coordinator's URL (client, worker)")
    p.add_argument("--by", metavar="LABEL", help="requester label in client.toml (client)")
    p.add_argument("--config", metavar="PATH", help="where to write the config file")
    p.add_argument("--pool", metavar="NAME", help="the worker's pool (worker)")
    p.add_argument("--lanes", type=int, metavar="N", help="parallel job lanes, 1-64 (worker)")
    p.add_argument(
        "--label",
        metavar="LABEL",
        help="service label (default: com.remote-ci-monitor.server or .worker)",
    )
    p.add_argument(
        "--service-file",
        dest="service_file",
        metavar="PATH",
        help="where to write the service file (default: <config dir>/service/)",
    )
    p.add_argument("--port", type=int, metavar="N", help="server port (coordinator roles)")
    p.add_argument(
        "--revert-network",
        dest="revert_network",
        action="store_true",
        help="Windows: undo what setup did to the firewall and the network category "
        "(asks for administrator rights once)",
    )
    p.add_argument(
        "--apply-ssh-key",
        dest="apply_ssh_key",
        action="store_true",
        help="Windows, administrator account: take the main computer's current key and put it "
        "into the administrators' key file (asks for administrator rights once)",
    )
    p.add_argument(
        "--prepare",
        choices=("main", "worker"),
        help="Windows: get this computer ready for a coordinator handover, once, with "
        "administrator rights — `main` prepares the server task and the firewall rules (a worker "
        "that may become the main), `worker` prepares the worker task (a coordinator that may "
        "retire)",
    )
    p.add_argument(
        "--data-dir", dest="data_dir", metavar="PATH", help="server data_dir (coordinator roles)"
    )
    p.add_argument(
        "--advertise",
        dest="advertise",
        action="store_true",
        default=None,
        help="advertise the server over mDNS",
    )
    p.add_argument("--no-advertise", dest="advertise", action="store_false")
    p.add_argument(
        "--bind",
        metavar="ADDRESS",
        help="address the server listens on — an address of this machine or 0.0.0.0 "
        "(coordinator roles; required with --yes)",
    )
    p.add_argument(
        "--force",
        action="append",
        nargs="?",
        const="all",
        choices=("config", "service", "all"),
        help="replace an existing config file, service file, or both (no value)",
    )
    p.add_argument(
        "--reuse-data-dir",
        dest="reuse_data_dir",
        action="store_true",
        help="use a data_dir that already holds rcm.sqlite3",
    )
    p.add_argument(
        "--pair",
        action="store_true",
        help="pair with the coordinator: type the code rcm pair printed there; this writes the "
        "token and pair_secret (worker, client)",
    )
    p.add_argument(
        "--knock",
        action="store_true",
        help="wait for the coordinator to connect this machine: show a code here, type it on the "
        "coordinator's web page (Nearby tab); without --role and --server, use the coordinator "
        "found on this network (one is used without asking, several are listed); with --role "
        "and no --server, announce on this network (worker, client)",
    )


#: 줄인 옵션(`--conf` · `--data`)을 받지 않는다 — 훅과 setup 이 같은 이름만 읽는다(P3 v1-1 · v2-2)
PARSER_OPTIONS: dict[str, Any] = {"allow_abbrev": False}


class SetupArgError(ValueError):
    """setup 의 파서가 거절할 명령줄 — setup 은 사용법 오류(종료 2)로 끝난다."""


class _Parser(argparse.ArgumentParser):
    """종료하지 않고 예외를 내는 파서 — 훅이 명령줄을 setup 과 같은 규칙으로 읽을 때 쓴다."""

    def error(self, message: str) -> Any:
        raise SetupArgError(message)

    def exit(self, status: int = 0, message: str | None = None) -> Any:
        raise SetupArgError(message or f"argparse exit {status}")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    """`rcm setup` 뒤의 인자를 setup 과 같은 정의로 읽는다. 거절할 명령줄이면 `SetupArgError`."""
    p = _Parser(prog="rcm setup", add_help=False, **PARSER_OPTIONS)
    add_arguments(p)
    return p.parse_args(list(argv))


def manager_of(platform: str) -> str | None:
    """그 플랫폼의 서비스 관리자 — launchd(macOS) · systemd(Linux) · 작업 스케줄러(Windows) ·
    없음."""
    if platform.startswith("darwin"):
        return LAUNCHD
    if platform.startswith("linux"):
        return SYSTEMD
    if platform == "win32":
        return TASK
    return None


#: 서버 템플릿(`examples/rcm.toml`)의 `data_dir` — setup 은 템플릿에서 읽고, 훅은 이 값을 쓴다.
#: tests/test_setup.py 가 둘을 맞춘다
DEFAULT_DATA_DIR = "~/.local/share/rcm"
#: 역할마다 `--config` 가 없을 때 쓰는 설정 파일 이름
CONFIG_NAMES = {
    dc.ROLE_CLIENT: "client.toml",
    dc.ROLE_WORKER: "worker.toml",
    dc.ROLE_COORDINATOR: "server.toml",
    dc.ROLE_COORDINATOR_WORKER: "server.toml",
}
#: 빈 값을 받지 않는 플래그 — 빈 `--config` 는 기본 자리로 떨어졌다(P3 2라운드 v2-1)
NONEMPTY_FLAGS = ("config", "service_file", "data_dir", "label")


class SetupValueError(ValueError):
    """`where` 가 풀 수 없는 값 — 빈 경로 · 맞지 않는 라벨 · 모르는 역할. setup 은 종료 2 다."""


def blank_flags(values: Mapping[str, Any]) -> list[str]:
    """빈 값이나 공백뿐인 값을 받은 플래그(`--config` 처럼 플래그 이름으로)."""
    return [
        "--" + name.replace("_", "-")
        for name in NONEMPTY_FLAGS
        if isinstance(values.get(name), str) and not values[name].strip()
    ]


#: `~user` 를 그 사용자의 홈으로 푸는 함수 — passwd 를 읽는 I/O 라 호출자가 준다
#: (`os.path.expanduser`). 풀 수 없으면 받은 글자를 그대로 돌려준다
ExpandUser = Callable[[str], str]


def abs_path(raw: str, *, home: Path, cwd: Path, expand_user: ExpandUser) -> Path:
    """setup 이 받은 경로 글자 하나를 절대 경로로 — `os.path.abspath(os.path.expanduser(raw))`
    와 같은데 HOME · 작업 폴더 · `~user` 를 푸는 함수를 인자로 받는다. `~` · `~/…` 는 `home`,
    `~user` 는 `expand_user`, 상대 경로는 `cwd` 기준이다. 심링크는 풀지 않는다."""
    if raw == "~" or raw.startswith("~/"):
        root = str(home).rstrip("/")
        text = (root + raw[1:]) or "/"
    elif raw.startswith("~"):
        text = expand_user(raw)
    else:
        text = raw
    return Path(os.path.normpath(os.path.join(str(cwd), text)))


def home_of(environ: Mapping[str, str], fallback: Path) -> Path:
    """`Path.home()` 이 그 환경에서 낼 값 — `HOME` 이 있으면 그것(빈 값은 `/`), 없으면
    `fallback`(passwd 의 홈)."""
    if "HOME" not in environ:
        return fallback
    return Path(environ["HOME"].rstrip("/") or "/")


def config_dir(
    environ: Mapping[str, str], *, home: Path, cwd: Path, expand_user: ExpandUser
) -> Path:
    """설정 폴더 — `$XDG_CONFIG_HOME/rcm`, 없으면 `~/.config/rcm`(config.py `user_config_dir`)."""
    raw = environ.get("XDG_CONFIG_HOME") or "~/.config"
    return abs_path(raw, home=home, cwd=cwd, expand_user=expand_user) / "rcm"


@dataclass(frozen=True)
class Where:
    """setup 이 그 역할로 쓸 자리 — 설정 파일, 서비스 파일, 서버의 data_dir."""

    role: str
    config_dir: Path
    config: Path
    #: 서비스 라벨 — 서비스가 없는 역할(client)은 None
    label: str | None
    #: 쓸 서비스 파일 — client 나 서비스 관리자가 없는 플랫폼은 None
    service_file: Path | None
    #: 서비스 파일이 서비스 관리자가 읽는 자리 안이면 그 자리 — setup 은 거절한다
    install_place: Path | None
    #: 서버 역할(2 · 4)의 data_dir — 다른 역할은 None
    data_dir: Path | None


def where(
    role: str,
    *,
    environ: Mapping[str, str],
    cwd: Path,
    home: Path,
    manager: str | None,
    config: str | None = None,
    label: str | None = None,
    service_file: str | None = None,
    data_dir: str | None = None,
    default_data_dir: str = DEFAULT_DATA_DIR,
    config_folder: Path | None = None,
    fold_case: bool,
    expand_user: ExpandUser,
    resolve: Callable[[Path], Path] | None = None,
) -> Where:
    """setup 이 어디에 쓸지 — setup 의 경로 결정은 모두 이 함수를 거친다.

    값은 setup 이 받은 글자 그대로다(셸이 펼친 뒤). `--config` 가 없으면 설정 폴더의 역할 파일,
    `--service-file` 이 없으면 설정 파일 옆 `service/` 의 라벨 파일, `--data-dir` 이 없으면
    `default_data_dir`(템플릿의 기본값)을 `home` 으로 푼 것이다. 빈 값 · 맞지 않는 라벨 · 모르는
    역할은 `SetupValueError` 다 — 빈 `--config` 를 기본 자리로 읽지 않는다.

    기계에서 읽는 것은 없다: 대소문자 규칙(`fold_case`, `folds_case(platform)`)과 `~user` 를 푸는
    함수(`expand_user`), 심볼릭 링크를 푸는 함수(`resolve`, 설치 자리 비교용)는 호출자가
    준다(P3 3라운드 v1-5). `config_folder` 는 호출자가 이미 고른 설정 폴더다 — Windows 는 `paths`
    가 새 배치와 옛 배치 가운데 고른 것을 준다(M17 4.9). 없으면 `XDG_CONFIG_HOME` 과 `home` 으로
    푼다."""
    if role not in CONFIG_NAMES:
        raise SetupValueError(f"--role must be one of {', '.join(ROLES)} (got {role!r})")
    given = {"config": config, "service_file": service_file, "data_dir": data_dir, "label": label}
    blank = blank_flags(given)
    if blank:
        raise SetupValueError(f"{' '.join(blank)} must not be empty")
    if label is not None and (problem := label_problem(label)):
        raise SetupValueError(problem)
    folder = (
        config_folder
        if config_folder is not None
        else config_dir(environ, home=home, cwd=cwd, expand_user=expand_user)
    )
    conf = (
        abs_path(config, home=home, cwd=cwd, expand_user=expand_user)
        if config is not None
        else folder / CONFIG_NAMES[role]
    )
    kind = service_kind(role)
    chosen = (label if label is not None else default_label(role)) if kind else None
    service: Path | None = None
    place: Path | None = None
    if chosen is not None and manager is not None:
        if service_file is not None:
            service = abs_path(service_file, home=home, cwd=cwd, expand_user=expand_user)
        else:
            service = staged_service_dir(conf) / service_file_name(chosen, manager)
        place = install_place_of(
            service, home, fold_case=fold_case, xdg=xdg_config_home(environ), resolve=resolve
        )
    data: Path | None = None
    if role in SERVER_ROLES:
        raw = data_dir if data_dir is not None else default_data_dir
        data = abs_path(raw, home=home, cwd=cwd, expand_user=expand_user)
    return Where(role, folder, conf, chosen, service, place, data)


# ── 운영 알아보기(결정 352) ──────────────────────────────────────────────────
#
# 훅(`tools/guard_production.py`)은 셸 글을 판정하므로 닫힌 목록(런처 · 메타 문자 · 자리)마다
# 바깥이 있다(P6 재확인 여덟 라운드). 그래서 setup 자신이 쓰기 직전에, 이 머신에서 찾을 수 있는
# rcm 서비스의 설정 · data_dir · venv · 체크아웃 · 라벨과 쓸 자리를 견준다. 사실을 모으는 것(스캔)은
# `remote_ci_monitor/setup.py` 의 일이고, 여기는 모은 사실과 대상만 보고 거절 이유를 낸다.


@dataclass(frozen=True)
class RcmService:
    """설치 자리에서 찾은 rcm 서비스 하나 — 경로는 모두 심볼릭 링크를 푼 것이다."""

    #: 거절 문장에 쓰는 이름 — plist 의 `Label`, systemd 는 유닛 이름(`.service` 를 뗀 것)
    name: str
    #: 설치된 서비스 파일
    file: Path
    #: 라벨 비교에 쓰는 이름들 — `Label` 과 파일 이름(확장자를 뗀 것)
    names: tuple[str, ...] = ()
    #: 서비스가 읽는 설정 파일
    config: Path | None = None
    #: 그 설정의 data_dir(서버는 `[server]`, 워커는 `[worker]`)
    data_dir: Path | None = None
    #: 서비스가 실행하는 venv
    venv: Path | None = None
    #: 그 venv 가 editable 로 설치한 소스 폴더
    checkout: Path | None = None
    #: 서비스 파일의 바이트 — 설치 파일이 setup 이 쓴 것과 같은지(cmp) 본다
    data: bytes | None = None
    #: rcm 처럼 보이는데 읽지 못했거나 설정 · data_dir 을 풀지 못한 이유 — 있으면 닫는 쪽이다
    problem: str | None = None
    #: 그 서비스가 쓸 수 있는 다른 data_dir — 유닛의 `--data-dir` 플래그와 env 값. 어느 것이
    #: 이기는지 흉내 내지 않고 모두 지킨다(batch 10 M1)
    data_dirs: tuple[Path, ...] = ()
    #: 읽지 못했지만 이름이 다른 프로그램의 것이라 건너뛴 파일의 경고 — 거절하지 않고 보고에 남긴다
    #: (batch 11 MED)
    warning: str | None = None
    #: 서비스 자리에 있는 풀지 않은 경로(`file` 은 심링크를 푼 경로다) — 한 줄 설치의
    #: `remove_service` 가 이 항목만 지운다. 링크인 항목은 링크만 없어지고 대상은 그대로다
    #: (M8 §4.10, IN154)
    entry: Path | None = None


#: 운영 서비스에서 견주는 자리와 거절 문장의 이름
PRODUCTION_PIECES = (
    ("file", "service file"),
    ("config", "config"),
    ("data_dir", "data_dir"),
    ("data_dirs", "data_dir"),
    ("venv", "venv"),
    ("checkout", "checkout"),
)


#: setup 이 설치한 자기 서비스의 조각을 지키는 거절에 붙는 다음 할 일 — 그 서비스는 `--force` 로
#: 다시 쓸 수 없다(batch 10 H1). 먼저 내린다(batch 11 L1)
OWN_SERVICE_NEXT = (
    "setup installed that service: to set it up again, remove the installed service first — see "
    "the `to remove:` line from the run that installed it"
)


def same_or_inside(path: Path, root: Path, *, fold_case: bool) -> bool:
    """`path` 가 `root` 이거나 그 안인가 — 글자로 견준다(심볼릭 링크는 호출자가 푼다)."""
    text, top = place_key(path, fold_case=fold_case), place_key(root, fold_case=fold_case)
    return text == top or text.startswith(top.rstrip("/") + "/")


def production_refusal(
    services: Sequence[RcmService],
    targets: Mapping[str, Path],
    *,
    label: str | None,
    written: Sequence[bytes],
    force_service: bool,
    fold_case: bool,
    installed: Path | None = None,
    left_config: Path | None = None,
) -> str | None:
    """setup 이 쓸 자리(`targets`: 플래그 이름 → 경로)가 이 머신의 rcm 서비스가 쓰는 것이면 그
    거절 문장, 아니면 None. 우회 플래그는 없다.

    1. 읽지 못했거나 설정 · data_dir 을 풀지 못한 rcm 서비스가 하나라도 있으면 거절한다(닫는
       쪽) — 그 서비스가 무엇을 쓰는지 모른다.
    2. 대상이 어느 서비스의 서비스 파일 · 설정 · data_dir · venv · 체크아웃이거나 그 안이면
       거절한다.
    3. setup 의 라벨(과 그 유닛 이름)이 설치된 서비스의 이름이면 `--force service` 이고, 그
       서비스 파일이 그 라벨의 설치 자리(`installed`, 푼 경로)이고, 설치 파일이 setup 이 쓴(쓸)
       파일과 같을 때(`written`: 렌더한 바이트와 설정 폴더 아래의 staged 사본)만 받는다. 이
       예외는 라벨 검사에만 있다 — 그 서비스의 서비스 파일 · 설정 · data_dir · venv · 체크아웃은
       2 에서 예외 없이 거절한다(batch 10 H1 · H2: 같은 인자에 `--force all` 이면 설치된 서비스가
       읽는 설정을 덮었고, 설치된 유닛을 가리키는 `--service-file` 이 own 을 참으로 만들었다)."""
    for svc in services:
        if svc.problem is not None:
            return (
                f"{svc.file} looks like an rcm service, but {svc.problem} — setup cannot tell "
                "what that service uses, so it is refusing (nothing was written)"
            )

    def names(of: Iterable[str]) -> set[str]:
        """라벨을 견줄 글자 — 경로처럼 대소문자를 가리지 않는 디스크면 접는다(batch 11 L5)."""
        return {unicodedata.normalize("NFC", n).casefold() if fold_case else n for n in of}

    mine = names((label, unit_name(label))) if label is not None else set()

    def ours(svc: RcmService) -> bool:
        """setup 이 쓴 서비스인가 — 라벨이 같고, 그 라벨의 설치 자리에 있고, 바이트가 같다."""
        named = bool(mine.intersection(names(svc.names)))
        placed = installed is not None and same_or_inside(svc.file, installed, fold_case=fold_case)
        return named and placed and svc.data is not None and svc.data in written

    def own(svc: RcmService) -> bool:
        return force_service and ours(svc)

    def left(svc: RcmService) -> bool:
        """끊은 설정을 읽는 setup 자신의 서비스 하나(M13 결정 706, M10 §13 24 행) — 읽는 설정의
        진짜 경로가 이번에 쓸 `worker.toml` 과 같고(1), 나머지 셋은 `ours` 의 조건 그대로다.
        (2) 끊은 설정이라는 판정은 부르는 쪽이 하고 `left_config` 로 넘긴다."""
        return (
            left_config is not None
            and svc.config is not None
            and same_or_inside(svc.config, left_config, fold_case=fold_case)
            and same_or_inside(left_config, svc.config, fold_case=fold_case)
            and ours(svc)
        )

    for flag, target in targets.items():
        for svc in services:
            for attr, what in PRODUCTION_PIECES:
                # 그 서비스의 설정 검사만 뺀다 — 서비스 파일 · data_dir · venv 는 그대로
                if attr == "config" and left(svc):  # mutcheck: setup-left-config-exception-widens
                    continue
                value = getattr(svc, attr)
                for root in value if isinstance(value, tuple) else (value,):
                    if root is not None and same_or_inside(target, root, fold_case=fold_case):
                        # setup 이 설치한 자기 서비스면 다음 할 일을 말한다 — `--force` 로는 풀리지
                        # 않는다(batch 11 L1)
                        hint = f"; {OWN_SERVICE_NEXT}" if ours(svc) else ""
                        return (
                            f"{flag} {target}: this is {svc.name}'s {what} — refusing (nothing "
                            f"was written){hint}"
                        )
    for svc in services:
        if mine.intersection(names(svc.names)) and not own(svc) and not left(svc):
            return (
                f"--label {label}: this is {svc.name}'s label — refusing (nothing was written); "
                f"{svc.file} is installed and is not a file this setup wrote. Pass another "
                "--label; --force service rewrites it only when the installed file is the one "
                "setup wrote"
            )
    return None
