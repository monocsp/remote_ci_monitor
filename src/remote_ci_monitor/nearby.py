"""근처 기기 목록 · 조회자 · 검색 스레드 · knock 속도 상한(M5w · docs/m5w-workplan.md §4.4).

뼈대다. 이름과 시그니처를 먼저 두고 몸통은 다음 커밋이 채운다.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from remote_ci_monitor.core.mdns import Knock
from remote_ci_monitor.mdns import KnockSearch

NEARBY_SEARCH_SECONDS = 3.0
NEARBY_LIST_MAX = 32
NEARBY_SEARCH_COLLECT_MAX = 4 * NEARBY_LIST_MAX
NEARBY_ROWS_PER_ADDR = 4
NEARBY_STALE_SECONDS = 120
NEARBY_FRESH_SECONDS = 10
VIEWER_MAX = 32
VIEWER_FOLD_SECONDS = 2
VIEWER_SELF_REFRESH_SECONDS = 60
KNOCK_RATE_WINDOW_SECONDS = 10
KNOCK_RATE_PER_ADDR = 40
KNOCK_RATE_TOTAL = 400
KNOCK_RATE_LOG_SECONDS = 60
CHANGED_FIELDS = ("name", "os", "version", "role", "addr")


@dataclass(frozen=True)
class RateReport:
    refused: int
    since: float
    top_addr: str | None
    top_refused: int


class KnockRateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()

    def admit(self, addr: str, now: float, *, route: str = "knock") -> bool:
        return True

    def tracked_addrs(self) -> int:
        return 0

    def take_report(self, now: float) -> RateReport | None:
        return None


class NearbyList:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.truncated = 0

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
        pinned: frozenset[str] = frozenset(),
    ) -> bool:
        return True

    def mdns(self, knock: Knock, now: datetime, pinned: frozenset[str] = frozenset()) -> None:
        return None

    def apply_search(
        self, result: KnockSearch, now: datetime, pinned: frozenset[str] = frozenset()
    ) -> None:
        return None

    def contains(self, knock_id: str, now: datetime) -> bool:
        return True

    def name_of(self, knock_id: str) -> str | None:
        return None

    def remove(self, knock_id: str) -> None:
        return None

    def rows(self, now: datetime) -> list[dict[str, Any]]:
        return []


class ViewerLog:
    def __init__(self, self_ips_fn: Callable[[], list[str]], *, started_at: datetime) -> None:
        self.started_at = started_at

    def record(self, addr: Any, now: datetime) -> None:
        return None

    def doc(self, recorded: bool) -> dict[str, Any]:
        return {"recorded": recorded, "since": None, "rows": [], "evicted": 0}


class SearchRunner:
    def __init__(
        self,
        search_fn: Callable[[], KnockSearch],
        on_result: Callable[[KnockSearch], None],
        now_fn: Callable[[], datetime],
    ) -> None:
        self.search_fn = search_fn

    def start(self) -> dict[str, Any]:
        return {}

    def doc(self) -> dict[str, Any] | None:
        return None

    def wait(self, timeout: float) -> bool:
        return True
