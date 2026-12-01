"""근처 기기 목록 · 조회자 · 검색 스레드 · knock 속도 상한(M5w · docs/m5w-workplan.md §4.4).

모두 서버 프로세스 메모리에만 있다. 재시작하면 비고 DB 표는 없다(결정 410).

- `NearbyList`: 연결을 기다리는 기기의 행. 행 키는 knock id 다. 직접 신청(`POST /pair/knock`,
  기기 비밀이 맞아야 그 id 가 나온다)으로 확인된 행과 mDNS 답으로만 본 행을 가른다. 상한은
  셋이다. 검색 한 번의 수집 128(`search_knocks` 가 센다), 출발 주소당 4행, 목록 32행이다. 상한에
  걸리면 도착 종류를 보고 밀어낸다(결정 419 · 422 · 425). 열린 창에 묶인 행은 밀어내지 않는다.
- `ViewerLog`: 서버 서비스 `_rcm._tcp` 를 PTR · ANY 로 물은 출발 주소(조회자, 결정 394). 상한
  32, 같은 주소 2초 접기, 서버 자신과 127/8 은 뺀다.
- `SearchRunner`: 백그라운드 스레드 하나가 도는 검색. 이미 도는 검색이 있으면 그 상태를 함께
  쓴다(Q8). 요청 스레드는 기다리지 않는다(F36). 실패는 errno 와 함께 남기고 0대로 그리지
  않는다(결정 406, PLAN 「fail-open 금지」).
- `KnockRateLimiter`: 두 익명 knock 라우트가 함께 쓰는 10초 고정 창. 출발 주소마다 40, 전체
  400 이다. 받은 요청만 세고 창이 바뀌면 표를 비운다. 거절은 요약 줄로 60초에 많아야 한 번
  알린다(결정 421 · 426).

나이는 단조 시계(`mono`, 초)로 센다. 행의 낡음 · 지움 · 밀어냄 순서, 조회자 접기 · 밀어냄 ·
자기 주소 다시 읽기가 그렇다. 벽시계는 화면에 보이는 `first_seen` · `last_seen` 시각에만 쓴다 —
NTP 가 시계를 뒤로 돌려도 조용한 행이 낡고, 앞으로 돌려도 살아 있는 행이 지워지지 않는다.

이 모듈은 기기 쪽 주소로 소켓을 열지 않는다(결정 404). 기기 비밀은 받지도 두지도 않는다.
행에 남는 것은 서버가 파생한 knock id 뿐이다(결정 420).
"""

from __future__ import annotations

import ipaddress
import sys
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from remote_ci_monitor.core.knock import knock_short
from remote_ci_monitor.core.mdns import Knock
from remote_ci_monitor.core.status import iso
from remote_ci_monitor.mdns import BLOCKED_CODES, LOCAL_NETWORK_HINT, KnockSearch

#: 웹 「검색」 한 번의 시한(Q8). CLI `rcm discover` 의 1.5초는 그대로다
NEARBY_SEARCH_SECONDS = 3.0
#: 목록 상한과 검색 한 번이 모으는 서로 다른 knock id 의 상한(결정 419)
NEARBY_LIST_MAX = 32
NEARBY_SEARCH_COLLECT_MAX = 4 * NEARBY_LIST_MAX
#: 출발 주소 하나가 `addrs` 에 들어 있는 행의 상한, 행 하나가 남기는 출발 주소의 상한
NEARBY_ROWS_PER_ADDR = 4
NEARBY_ADDRS_PER_ROW = 4
#: 마지막으로 본 뒤 이만큼 넘으면 행을 지운다(Q8), 이만큼 넘으면 `stale`
NEARBY_STALE_SECONDS = 120
NEARBY_FRESH_SECONDS = 10
#: 조회자 상한 · 같은 주소를 하나로 접는 시간 · 서버 자신의 주소를 다시 읽는 간격(결정 403)
VIEWER_MAX = 32
VIEWER_FOLD_SECONDS = 2
VIEWER_SELF_REFRESH_SECONDS = 60
#: knock 속도 상한(결정 421 · 426)
KNOCK_RATE_WINDOW_SECONDS = 10
KNOCK_RATE_PER_ADDR = 40
KNOCK_RATE_TOTAL = 400
KNOCK_RATE_LOG_SECONDS = 60
#: `changed_since_first` 의 칸 이름과 그 고정 순서(결정 427)
CHANGED_FIELDS = ("name", "os", "version", "role", "addr")
VIA_ORDER = ("mdns", "direct")


def _ms(seconds: float) -> int:
    """시각을 정수 밀리초로 — 창 경계와 60초 간격을 부동소수 오차 없이 가른다(LF118)."""
    return round(seconds * 1000)


# ── knock 속도 상한 ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RateReport:
    """요약 로그 한 줄의 재료(결정 426). `refused` 는 지난 줄 뒤에 거절한 수, `since` 는 그 수를
    세기 시작한 시각(단조 시계), `top_addr` 는 지금 창에서 거절이 가장 많은 출발 주소다. 칸 있는
    주소의 거절이 없으면(전체 상한만 찼다) None 이다."""

    refused: int
    since: float
    top_addr: str | None
    top_refused: int


@dataclass
class _Slot:
    accepted: int = 0
    refused: int = 0


class KnockRateLimiter:
    """두 익명 knock 라우트의 10초 고정 창(결정 421). 시각은 부르는 쪽이 준다(단조 시계, 초).

    받은 요청만 주소 칸과 전체 칸에 센다. 429 로 거절한 요청은 세지 않는다. 그래야 한 주소의
    홍수가 전체 칸을 채워 다른 주소를 막지 못한다(LF117). 창이 바뀌면 표를 통째로 비운다. 그래서
    주소 칸 수는 한 창에 받은 요청 수(≤ 전체 상한)를 넘지 않는다(LF116). 거절은 칸이 있는 주소면
    그 칸에, 없으면 「전체 상한」 한 칸에 센다. 거절로 새 칸을 만들지 않는다."""

    def __init__(
        self,
        *,
        per_addr: int = KNOCK_RATE_PER_ADDR,
        total: int = KNOCK_RATE_TOTAL,
        window_seconds: int = KNOCK_RATE_WINDOW_SECONDS,
        log_seconds: int = KNOCK_RATE_LOG_SECONDS,
    ) -> None:
        self._lock = threading.Lock()
        self.per_addr = per_addr
        self.total = total
        self.window_ms = window_seconds * 1000
        self.log_ms = log_seconds * 1000
        self._window: int | None = None
        self._slots: dict[Any, _Slot] = {}
        self._accepted = 0
        self._orphan_refused = 0  # 칸 없는 주소의 거절(전체 상한)
        self._pending = 0  # 지난 요약 줄 뒤의 거절 수
        self._pending_since: float | None = None
        self._last_line_ms: int | None = None

    def _roll(self, now_ms: int) -> None:
        window = now_ms // self.window_ms
        if window != self._window:  # mutcheck: knock-rate-window-never-resets
            self._window = window
            self._slots = {}
            self._accepted = 0
            self._orphan_refused = 0

    def admit(self, addr: str, now: float, *, route: str = "knock") -> bool:
        """받으면 True(칸에 센다), 넘으면 False(세지 않고 거절 수만 남긴다). `route` 는 칸을
        가르지 않는다 — 신청과 claim 이 같은 칸이다(LF115)."""
        now_ms = _ms(now)
        with self._lock:
            self._roll(now_ms)
            slot_key = addr  # mutcheck: knock-rate-claim-separate-bucket
            slot = self._slots.get(slot_key)
            over_addr = slot is not None and slot.accepted >= self.per_addr
            over_total = self._accepted >= self.total  # mutcheck: knock-rate-total-unlimited
            if over_addr or over_total:  # mutcheck: knock-rate-unlimited
                if slot is not None:
                    slot.refused += 1
                else:
                    self._orphan_refused += 1
                if self._pending == 0:
                    self._pending_since = now
                self._pending += 1  # mutcheck: knock-rate-counts-refused
                return False
            if slot is None:
                slot = self._slots[slot_key] = _Slot()
            slot.accepted += 1
            self._accepted += 1
            return True

    def tracked_addrs(self) -> int:
        """지금 창의 주소 칸 수(시험용 읽기, LF116)."""
        with self._lock:
            return len(self._slots)

    def take_report(self, now: float) -> RateReport | None:
        """요약 줄을 쓸 때면 그 재료를 돌려주고 센 것을 비운다. 지난 줄에서 60초가 안 지났거나
        새 거절이 없으면 None. 서버 시작 뒤 첫 거절은 바로 쓴다."""
        now_ms = _ms(now)
        with self._lock:
            if self._pending == 0:
                return None
            if self._last_line_ms is not None and now_ms - self._last_line_ms < self.log_ms:
                return None
            self._roll(now_ms)
            refused = [(s.refused, str(k)) for k, s in self._slots.items() if s.refused]
            top = max(refused) if refused else None
            report = RateReport(
                refused=self._pending,
                since=self._pending_since if self._pending_since is not None else now,
                top_addr=top[1] if top else None,
                top_refused=top[0] if top else self._orphan_refused,
            )
            self._pending = 0
            self._pending_since = None
            self._last_line_ms = now_ms
            return report


# ── 근처 목록 ───────────────────────────────────────────────────────────────


@dataclass
class _Row:
    id: str
    name: str
    os: str
    version: str
    role: str
    first_seen: datetime
    last_seen: datetime
    # 마지막으로 본 때의 단조 시계 — 낡음 · 지움 · 밀어냄 순서는 이것으로 잰다
    seen_mono: float
    addrs: list[str] = field(default_factory=list)
    via: set[str] = field(default_factory=set)
    # 처음 직접 신청의 값(이름 · os · 판 · 역할 · 출발 주소) — 서버 안에만 둔다(결정 427)
    first_direct: tuple[str, str, str, str, str] | None = None
    changed: set[str] = field(default_factory=set)

    @property
    def confirmed(self) -> bool:
        """직접 신청이 한 번이라도 온 행 — 그 knock id 의 기기 비밀을 낸 쪽이 있었다."""
        return "direct" in self.via

    def add_addr(self, addr: str) -> None:
        if addr and addr not in self.addrs and len(self.addrs) < NEARBY_ADDRS_PER_ROW:
            self.addrs.append(addr)

    def quiet(self, mono: float) -> float:
        """마지막으로 본 뒤 지난 초(단조 시계)."""
        return mono - self.seen_mono

    def doc(self, mono: float) -> dict[str, Any]:
        return {
            "id": self.id,
            "short": knock_short(self.id),
            "name": self.name,
            "os": self.os,
            "version": self.version,
            "role": self.role,
            "addrs": list(self.addrs),
            "via": [v for v in VIA_ORDER if v in self.via],
            "first_seen": iso(self.first_seen),
            "last_seen": iso(self.last_seen),
            "stale": self.quiet(mono) > NEARBY_FRESH_SECONDS,
            "changed_since_first": [f for f in CHANGED_FIELDS if f in self.changed],
        }


class NearbyList:
    """연결을 기다리는 기기의 목록(§4.4). 잠금 하나가 갱신 · 밀어냄 · 읽기를 차례로 세운다.

    `pinned` 는 열린 창에 묶인 knock id 다. 그 행은 어떤 상한으로도 밀어내지 않고 120초 낡음으로도
    지우지 않는다. 나머지 낡은 행은 읽고 쓸 때마다 지운다(120초)."""

    def __init__(
        self,
        *,
        max_rows: int = NEARBY_LIST_MAX,
        rows_per_addr: int = NEARBY_ROWS_PER_ADDR,
    ) -> None:
        self.lock = threading.Lock()
        self.max_rows = max_rows
        self.rows_per_addr = rows_per_addr
        self._rows: dict[str, _Row] = {}
        #: 서버가 시작한 뒤 상한 때문에 넣지 못했거나 밀려난 knock 답 · 신청의 수(§4.4)
        self.truncated = 0

    # ── 안쪽(잠금 안에서 부른다) ──

    def _prune(self, mono: float, pinned: frozenset[str]) -> None:
        """120초 넘게 안 본 행을 지운다. 열린 창에 묶인 행은 남긴다 — 지우면 창은 열린 채 목록에서
        그 기기와 창이 사라진다. 창이 닫히면 다음 읽기 · 쓰기에서 보통 규칙대로 지운다."""
        gone = [
            k
            for k, r in self._rows.items()
            if r.quiet(mono) > NEARBY_STALE_SECONDS
            and k not in pinned  # mutcheck: nearby-prunes-open-window-row
        ]
        for kid in gone:  # mutcheck: nearby-stale-never-dropped
            del self._rows[kid]

    def _victim(
        self, candidates: Iterable[_Row], *, direct: bool, pinned: frozenset[str], mono: float
    ) -> _Row | None:
        """밀어낼 행. ① mDNS 로만 본 행 가운데 가장 오래 안 본 것, 직접 신청이면 ② 없을 때
        `stale` 인 확인된 행 가운데 가장 오래 안 본 것. 열린 창에 묶인 행은 고르지 않는다."""
        # mutcheck: nearby-evicts-open-window-row
        free = [r for r in candidates if r.id not in pinned]
        # mutcheck: nearby-evicts-verified-first
        unconfirmed = [r for r in free if not r.confirmed]
        if unconfirmed:
            return min(unconfirmed, key=lambda r: r.seen_mono)
        if not direct:  # mutcheck: nearby-list-cap-mdns-evicts-confirmed
            return None
        stale = [r for r in free if r.confirmed and r.quiet(mono) > NEARBY_FRESH_SECONDS]
        return min(stale, key=lambda r: r.seen_mono) if stale else None

    def _make_room(self, addr: str, *, direct: bool, pinned: frozenset[str], mono: float) -> bool:
        """새 knock id 에 자리를 낸다. 주소 상한(결정 425) 뒤 목록 상한(결정 419). 못 내면
        False 이고, 넣지 못한 것 · 밀려난 것을 모두 `truncated` 에 센다."""
        if addr:
            same = [r for r in self._rows.values() if addr in r.addrs]
            if len(same) >= self.rows_per_addr:  # mutcheck: nearby-rows-per-addr-uncapped
                victim = self._victim(same, direct=direct, pinned=pinned, mono=mono)
                self.truncated += 1
                if victim is None:  # mutcheck: nearby-addr-cap-never-evicts
                    return False
                del self._rows[victim.id]
        if len(self._rows) >= self.max_rows:  # mutcheck: nearby-list-uncapped
            victim = self._victim(self._rows.values(), direct=direct, pinned=pinned, mono=mono)
            self.truncated += 1
            if victim is None:
                return False
            del self._rows[victim.id]
        return True

    def _attach(self, row: _Row, addr: str) -> None:
        """행에 출발 주소를 붙인다. 그 주소를 가진 다른 행이 이미 `rows_per_addr` 개면 붙이지
        않는다 — 주소 상한(결정 419 (2) · 425)은 새 knock id 만이 아니라 이미 있는 행에 붙는
        주소에도 걸린다. 그래서 한 주소를 `addrs` 에 가진 행은 언제나 그 상한 안이다."""
        if not addr or addr in row.addrs:
            return
        holders = sum(1 for r in self._rows.values() if r is not row and addr in r.addrs)
        if holders >= self.rows_per_addr:  # mutcheck: nearby-addr-cap-skips-known-rows
            return
        row.add_addr(addr)

    def _seen_over_mdns(
        self, knock: Knock, now: datetime, mono: float, pinned: frozenset[str]
    ) -> None:
        row = self._rows.get(knock.knock_id)
        if knock.gone:
            # 떠남은 mDNS 로만 본 행만 지운다 — 확인된 행은 TTL 0 답으로도 그대로(결정 422)
            if row is not None and not row.confirmed:
                del self._rows[knock.knock_id]
            return
        if row is not None and row.confirmed:  # mutcheck: nearby-mdns-overwrites-verified
            return  # 확인된 행에는 mDNS 답이 아무것도 바꾸지 않는다(결정 422, LF89)
        addrs = [a for a in knock.addrs if a]
        if row is None:
            first = addrs[0] if addrs else ""
            if not self._make_room(first, direct=False, pinned=pinned, mono=mono):
                return
            row = _Row(
                id=knock.knock_id,
                name=knock.name,
                os=knock.os,
                version=knock.version,
                role=knock.role,
                first_seen=now,
                last_seen=now,
                seen_mono=mono,
            )
            self._rows[row.id] = row
        row.name, row.os, row.version, row.role = knock.name, knock.os, knock.version, knock.role
        for a in addrs:
            self._attach(row, a)
        row.via.add("mdns")
        row.last_seen, row.seen_mono = now, mono

    # ── 바깥 ──

    def direct(
        self,
        knock_id: str,
        *,
        name: str,
        os: str,
        version: str,
        role: str,
        addr: str,
        now: datetime,
        mono: float,
        pinned: frozenset[str] = frozenset(),
    ) -> bool:
        """직접 신청 하나로 행을 만들거나 갱신한다. 상한 때문에 넣지 못하면 False(답은 그래도
        `waiting` 바이트다). 처음 직접 신청의 값과 다른 칸이 오면 `changed_since_first` 를 켜고
        행이 지워질 때까지 그대로 둔다(결정 427). `now` 는 화면 시각(벽시계), `mono` 는 나이를
        재는 단조 시계다."""
        with self.lock:
            self._prune(mono, pinned)
            row = self._rows.get(knock_id)
            if row is None:
                if not self._make_room(addr, direct=True, pinned=pinned, mono=mono):
                    return False
                row = _Row(
                    id=knock_id,
                    name=name,
                    os=os,
                    version=version,
                    role=role,
                    first_seen=now,
                    last_seen=now,
                    seen_mono=mono,
                )
                self._rows[knock_id] = row
            values = (name, os, version, role, addr)
            if row.first_direct is None:
                row.first_direct = values
            else:
                for f, first, new in zip(CHANGED_FIELDS, row.first_direct, values, strict=True):
                    if first != new:  # mutcheck: nearby-changed-not-flagged
                        row.changed.add(f)
            row.name, row.os, row.version, row.role = name, os, version, role
            self._attach(row, addr)
            row.via.add("direct")
            row.last_seen, row.seen_mono = now, mono
            return True

    def mdns(
        self, knock: Knock, now: datetime, *, mono: float, pinned: frozenset[str] = frozenset()
    ) -> None:
        """mDNS 답 하나(검색이 모은 `Knock`)."""
        with self.lock:
            self._prune(mono, pinned)
            self._seen_over_mdns(knock, now, mono, pinned)

    def apply_search(
        self,
        result: KnockSearch,
        now: datetime,
        *,
        mono: float,
        pinned: frozenset[str] = frozenset(),
    ) -> None:
        """검색 한 번의 결과를 넣는다. 수집 상한에서 버린 답도 `truncated` 에 센다."""
        with self.lock:
            self._prune(mono, pinned)
            for knock in result.found:
                self._seen_over_mdns(knock, now, mono, pinned)
            self.truncated += result.dropped

    def contains(self, knock_id: str, mono: float, pinned: frozenset[str] = frozenset()) -> bool:
        """그 knock id 가 지금 목록에 있나(직접 신청으로 확인된 행이든 mDNS 로만 본 행이든)."""
        with self.lock:
            self._prune(mono, pinned)
            return knock_id in self._rows

    def name_of(self, knock_id: str) -> str | None:
        with self.lock:
            row = self._rows.get(knock_id)
            return row.name if row is not None else None

    def remove(self, knock_id: str) -> None:
        """claim 이 성공한 행은 바로 지운다."""
        with self.lock:
            self._rows.pop(knock_id, None)

    def rows(self, mono: float, pinned: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
        """행 문서들(이름 → 첫 주소 순). `name_taken` 과 `window` 는 부르는 쪽이 채운다."""
        with self.lock:
            self._prune(mono, pinned)
            docs = [r.doc(mono) for r in self._rows.values()]
        docs.sort(key=lambda d: (d["name"], d["addrs"][0] if d["addrs"] else "", d["id"]))
        return docs


# ── 조회자 ──────────────────────────────────────────────────────────────────


@dataclass
class _Viewer:
    addr: str
    count: int
    first_seen: datetime
    last_seen: datetime
    # 마지막 질의의 단조 시계 — 2초 접기와 밀어냄 순서는 이것으로 잰다
    seen_mono: float


class ViewerLog:
    """`_rcm._tcp` 를 물은 출발 주소(결정 394). 응답기의 `on_query` 훅이 부른다.

    UDP 출발 주소는 위조할 수 있다. 그래서 이 기록은 정보이지 증거가 아니다. 상한이 있어
    출발 주소를 속인 폭주에도 메모리는 늘지 않는다."""

    def __init__(
        self,
        self_ips_fn: Callable[[], list[str]],
        *,
        started_at: datetime,
        max_rows: int = VIEWER_MAX,
    ) -> None:
        self.self_ips_fn = self_ips_fn
        self.started_at = started_at
        self.max_rows = max_rows
        self.lock = threading.Lock()
        self._rows: dict[str, _Viewer] = {}
        self.evicted = 0
        self._self_ips: frozenset[str] = frozenset()
        self._self_at: float | None = None  # 자기 주소를 마지막으로 읽은 단조 시계

    def _own(self, ip: str, mono: float) -> bool:
        """서버 자신의 주소인가. 자기 주소 집합은 60초마다 다시 읽는다(질의마다 읽지 않는다)."""
        with self.lock:
            due = self._self_at is None or mono - self._self_at >= VIEWER_SELF_REFRESH_SECONDS
        if due:
            try:
                ips = frozenset(str(x) for x in self.self_ips_fn())
            except Exception:  # noqa: BLE001 — 자기 주소를 못 읽어도 기록은 이어 간다
                ips = None
            with self.lock:
                if ips is not None:
                    self._self_ips = ips
                self._self_at = mono
        with self.lock:
            return ip in self._self_ips

    def record(self, addr: Any, now: datetime, *, mono: float) -> None:
        """질의 하나를 센다. `now` 는 화면 시각(벽시계), `mono` 는 접기를 재는 단조 시계다."""
        ip = str(addr[0] if isinstance(addr, tuple | list) else addr)
        try:
            parsed = ipaddress.ip_address(ip)
        except ValueError:
            return
        if parsed.is_loopback or self._own(ip, mono):  # mutcheck: viewer-self-not-excluded
            return
        with self.lock:
            row = self._rows.get(ip)
            if row is not None:
                folded = mono - row.seen_mono <= VIEWER_FOLD_SECONDS
                if not folded:  # mutcheck: viewer-no-fold
                    row.count += 1
                row.last_seen, row.seen_mono = now, mono
                return
            if len(self._rows) >= self.max_rows:  # mutcheck: viewer-log-uncapped
                oldest = min(self._rows.values(), key=lambda r: r.seen_mono)
                del self._rows[oldest.addr]
                self.evicted += 1
            self._rows[ip] = _Viewer(
                addr=ip, count=1, first_seen=now, last_seen=now, seen_mono=mono
            )

    def doc(self, recorded: bool) -> dict[str, Any]:
        with self.lock:
            rows = sorted(self._rows.values(), key=lambda r: (r.seen_mono, r.addr), reverse=True)
            return {
                "recorded": recorded,
                "since": iso(self.started_at),
                "rows": [
                    {
                        "addr": r.addr,
                        "count": r.count,
                        "first_seen": iso(r.first_seen),
                        "last_seen": iso(r.last_seen),
                    }
                    for r in rows
                ],
                "evicted": self.evicted,
            }


# ── 검색 스레드 ─────────────────────────────────────────────────────────────


def search_hint(error: str | None) -> str | None:
    """macOS 에서 망으로 못 나갔으면 Local Network 권한 안내(F17)."""
    if error in BLOCKED_CODES and sys.platform == "darwin":
        return LOCAL_NETWORK_HINT
    return None


class SearchRunner:
    """웹 「검색」의 백그라운드 스레드(결정 405). 도는 검색은 하나뿐이고, 그동안 온 요청은 그
    상태를 함께 받는다(Q8 「동시 묶음 1」)."""

    def __init__(
        self,
        search_fn: Callable[[], KnockSearch],
        on_result: Callable[[KnockSearch], None],
        now_fn: Callable[[], datetime],
    ) -> None:
        self.search_fn = search_fn
        self.on_result = on_result
        self.now_fn = now_fn
        self.lock = threading.Lock()
        self._doc: dict[str, Any] | None = None
        self._done = threading.Event()
        self._done.set()

    def start(self) -> dict[str, Any]:
        """도는 검색이 있으면 그 상태를, 없으면 새로 띄운 상태를 바로 돌려준다."""
        with self.lock:
            if self._doc is not None and self._doc["running"]:  # mutcheck: nearby-search-not-shared
                return dict(self._doc)
            self._doc = {
                "running": True,
                "started_at": iso(self.now_fn()),
                "finished_at": None,
                "ok": None,
                "error": None,
                "hint": None,
                "found": None,
            }
            self._done.clear()
            thread = threading.Thread(target=self._run, name="rcm-nearby-search", daemon=True)
            try:
                thread.start()
            except RuntimeError as e:  # 스레드를 못 띄우면 도는 중으로 남기지 않는다
                self._finish(None, type(e).__name__)
            return dict(self._doc)

    def _run(self) -> None:
        result: KnockSearch | None = None
        error: str | None
        try:
            result = self.search_fn()
            error = result.error
        except Exception as e:  # noqa: BLE001 — 검색 스레드는 어떤 예외에도 상태를 남긴다
            error = type(e).__name__
        if result is not None:
            try:
                # 실패한 검색이 모은 답도 진짜 답이다 — 목록에는 넣고 상태는 실패로 남긴다
                self.on_result(result)
            except Exception as e:  # noqa: BLE001
                error = error or type(e).__name__
        with self.lock:
            self._finish(result, error)

    def _finish(self, result: KnockSearch | None, error: str | None) -> None:
        """잠금 안에서 부른다."""
        assert self._doc is not None
        ok = error is None  # mutcheck: nearby-search-error-as-empty
        self._doc.update(
            running=False,
            finished_at=iso(self.now_fn()),
            ok=ok,
            error=error,
            hint=search_hint(error),
            found=len(result.found) if ok and result is not None else None,
        )
        self._done.set()

    def doc(self) -> dict[str, Any] | None:
        with self.lock:
            return dict(self._doc) if self._doc is not None else None

    def wait(self, timeout: float) -> bool:
        """도는 검색이 끝날 때까지(시험 · 종료용)."""
        return self._done.wait(timeout)


__all__ = [
    "CHANGED_FIELDS",
    "KNOCK_RATE_LOG_SECONDS",
    "KNOCK_RATE_PER_ADDR",
    "KNOCK_RATE_TOTAL",
    "KNOCK_RATE_WINDOW_SECONDS",
    "NEARBY_FRESH_SECONDS",
    "NEARBY_LIST_MAX",
    "NEARBY_ROWS_PER_ADDR",
    "NEARBY_SEARCH_COLLECT_MAX",
    "NEARBY_SEARCH_SECONDS",
    "NEARBY_STALE_SECONDS",
    "VIEWER_FOLD_SECONDS",
    "VIEWER_MAX",
    "VIEWER_SELF_REFRESH_SECONDS",
    "KnockRateLimiter",
    "NearbyList",
    "RateReport",
    "SearchRunner",
    "ViewerLog",
    "search_hint",
]
