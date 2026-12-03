"""코디네이터 고르기의 순수한 규칙(M8 §4.3 · 결정 556 · 557) — 찾은 서버를 줄로 만들고, 한 대면 쓰고
여러 대면 묻는다. 입출력은 없다(화면 · 질문은 `setup.py`).

- 줄: `(이름, SRV 호스트, 포트)` 마다 하나이고 그 서버의 주소를 그 줄에 합친다. 이름 · 주소 ·
  판은 서버가 보낸 글이라 찍기 전에 `clean_text` 로 정리한다(제어 · bidi · 보이지 않는 글자).
- 판정: 막힘(`ServerSearch.error`)이 있으면 찾은 것이 있어도 막힘이다. 없음과 막힘을 한 가지로
  보지 않는다(fail-open 금지). 막힘 · 없음 뒤의 일은 이 모듈이 아니라 M9 의 몫이다.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from remote_ci_monitor.core import pairing as cpair
from remote_ci_monitor.core.doctor import clean_text

#: 여러 대일 때 묻는 말
PROMPT = "number, r to search again, or an address"

#: 줄의 이름 · 판에 남기는 글자 수(서버가 긴 글을 보내 줄이 넘치지 않게)
NAME_MAX = 64
VERSION_MAX = 32
ADDRESS_MAX = 200
#: 한 줄에 싣는 주소 수 — `mdns.KNOCK_SEARCH_ADDRS_MAX` 와 같다(시험이 둘을 맞춘다)
ADDRESSES_MAX = 4
#: 고르기 답으로 읽는 숫자의 자릿수 상한
MAX_NUMBER_DIGITS = 6
LIMITED_BROADCAST = ipaddress.IPv4Address("255.255.255.255")
#: A 레코드가 없을 때 SRV 대상 이름을 주소로 쓸 수 있는 글자
_HOST_RE = re.compile(r"[A-Za-z0-9.-]+")

BLOCKED, NONE, ONE, SEVERAL = "blocked", "none", "one", "several"


@dataclass(frozen=True)
class Row:
    """목록의 한 줄 — 정리가 끝난 글이다. `addresses` 는 `http://<주소>:<포트>` 이고 첫 번째가
    신청할 곳(`url`)이다."""

    name: str
    addresses: tuple[str, ...]
    version: str

    @property
    def url(self) -> str:
        return self.addresses[0]


@dataclass(frozen=True)
class Answer:
    """고르기 질문의 답 하나. `kind` 는 `number`(`number` 가 목록 안의 번호) · `range`(숫자인데
    목록 밖) · `again`(다시 찾기) · `address`(`text` 가 친 주소 그대로) · `bad`(그 밖)."""

    kind: str
    number: int | None = None
    text: str = ""


def usable_ip(ip: str, *, from_loopback: bool = True) -> bool:
    """코디네이터의 주소가 될 수 있는 IPv4 인가. 0.0.0.0 · 멀티캐스트 · 브로드캐스트는 아니다.
    루프백은 그 응답이 루프백에서 왔을 때만이다(`from_loopback`) — 같은 망의 다른 컴퓨터가
    「127.0.0.1」 이라고 답해 이 컴퓨터의 다른 포트로 신청을 돌리지 못하게 한다(M8 PR1 검토
    Sonnet 18)."""
    try:
        addr = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    nobody_there = addr.is_unspecified or addr.is_multicast or addr == LIMITED_BROADCAST
    if nobody_there:  # mutcheck: m8-odd-address-accepted
        return False
    return from_loopback or not addr.is_loopback  # mutcheck: m8-loopback-from-another-computer


def usable_host(host: str, *, from_loopback: bool = True) -> bool:
    """A 레코드가 없을 때 SRV 대상 이름을 주소로 쓸 수 있나. 글자가 `[A-Za-z0-9.-]` 뿐인 호스트다
    (공백 · 따옴표 · `/` · `@` 가 든 이름은 아니다). IP 글자면 `usable_ip` 와 루프백 보낸이
    규칙을 그대로 탄다. `localhost` · `*.localhost` 와 마지막 이름표가 숫자뿐이거나 `0x` 로
    시작하는 이름은 resolver 가 IP 로 읽을 수 있어 버린다(2라운드 검토 Opus #1 · Sonnet N8)."""
    name = str(host).rstrip(".")
    if _HOST_RE.fullmatch(name) is None:
        return False
    try:
        ipaddress.IPv4Address(name)
    except ValueError:
        pass
    else:
        return usable_ip(name, from_loopback=from_loopback)
    labels = name.lower().split(".")
    if labels[-1] == "localhost" or labels[-1].isdigit() or labels[-1].startswith("0x"):
        return False
    return True


def _targets(f: Any) -> list[str]:
    """한 응답에서 신청할 수 있는 호스트들. A 레코드가 있으면 쓸 수 있는 것만(다 걸러졌으면 이
    응답을 버린다), 없으면 SRV 대상 이름이 쓸 수 있는 호스트일 때만이다."""
    if f.ips:
        return [str(ip) for ip in f.ips if usable_ip(str(ip))]
    return [str(f.host).rstrip(".")] if usable_host(f.host) else []


def _url(target: str, port: int) -> str | None:
    """`http://<호스트>:<포트>` — 형식이 맞고 `ADDRESS_MAX` 안일 때만. 자르지 않고 버린다."""
    url = cpair.canonical_dialed(f"http://{target}:{port}")
    if url is None or len(url) > ADDRESS_MAX:
        return None
    return url


def rows(found: Iterable[Any]) -> tuple[Row, ...]:
    """`Found` 들 → 줄들. 같은 `(이름, SRV 호스트, 포트)` 는 한 줄이고 주소는 처음 본 순서로 합친다
    (한 서버의 두 인터페이스). 이름 · 포트가 같아도 호스트가 다르면 다른 서버다. 줄의 주소는
    `ADDRESSES_MAX` 개까지다. 쓸 수 있는 주소가 하나도 없는 응답은 버린다."""
    grouped: dict[tuple[str, str, int], dict[str, Any]] = {}
    for f in found:
        urls = [u for t in _targets(f) if (u := _url(t, f.port)) is not None]
        if not urls:
            continue
        key = (f.name, str(f.host).lower().rstrip("."), f.port)
        entry = grouped.setdefault(key, {"addresses": [], "version": f.version})
        for url in urls:
            if url not in entry["addresses"] and len(entry["addresses"]) < ADDRESSES_MAX:
                entry["addresses"].append(url)
        if not entry["version"]:
            entry["version"] = f.version
    out = []
    for (name, _host, _port), entry in grouped.items():
        out.append(
            Row(
                name=clean_text(name, NAME_MAX) or "(unnamed)",  # mutcheck: m8-pick-row-not-cleaned
                addresses=tuple(entry["addresses"]),
                version=clean_text(entry["version"], VERSION_MAX) or "?",
            )
        )
    return tuple(out)


def row_line(number: int, row: Row) -> str:
    """`<n>) <name>  <addresses>  rcm <version>`."""
    return f"{number}) {row.name}  {', '.join(row.addresses)}  rcm {row.version}"


def coordinator_line(row: Row, *, only: bool) -> str:
    """기기 화면에 코드 앞에 더하는 줄 — 어느 코디네이터에 신청하는지."""
    tail = " (the only one that answered)" if only else ""
    return f"coordinator: {row.name} {row.url}{tail}"


def classify(search: Any) -> str:
    """찾기 결과 → `blocked` · `none` · `one` · `several`. 오류가 있으면 찾은 것이 있어도
    막힘이다."""
    if search.error is not None:  # mutcheck: m8-search-blocked-drawn-as-none
        return BLOCKED
    count = len(rows(search.found))
    if count == 0:
        # 응답을 보았는데 하나도 목록에 못 냈으면 「아무도 없다」 가 아니다
        return BLOCKED if getattr(search, "dropped", 0) else NONE  # mutcheck: m8-dropped-is-none
    # 상한에 걸려 잘린 응답이 있으면 한 줄이어도 「그 하나뿐」 이 아니다
    return ONE if count == 1 and not getattr(search, "dropped", 0) else SEVERAL


def read_answer(text: str, count: int) -> Answer:
    """사람이 친 답을 읽는다. 숫자는 ASCII 0-9 만 받는다(`"²".isdigit()` 은 참이다)."""
    answer = text.strip()
    if answer.isascii() and answer.isdecimal():
        if len(answer) > MAX_NUMBER_DIGITS:  # `int()` 가 4300자리를 넘으면 ValueError 다
            return Answer("range")
        number = int(answer)
        if 1 <= number <= count:
            return Answer("number", number=number)
        return Answer("range")
    if answer.lower() == "r":
        return Answer("again")
    if answer.lower().startswith(("http://", "https://")):
        return Answer("address", text=answer)
    return Answer("bad")
