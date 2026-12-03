"""M12 — 이 브라우저는 어느 컴퓨터인가(docs/m12-workplan.md §4.1.1 · §4.1.3).

뼈대만 있다: 구현은 다음 커밋이 채운다.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import Any


def normalize_addr(addr: Any) -> str | None:
    return None


def computer_of(
    token: Any,
    tokens: Iterable[Any],
    worker_hosts: Mapping[str, str | None],
    local_label: str,
    local_host_key: str | None,
) -> dict[str, Any] | None:
    return None


def computer_by_addr(
    addr: Any,
    heard: Mapping[str, str],
    own_ips: Collection[str],
    worker_hosts: Mapping[str, str | None],
    local_host_key: str | None,
    local_label: str = "",
    alive: Collection[str] | None = None,
) -> dict[str, Any] | None:
    return None
