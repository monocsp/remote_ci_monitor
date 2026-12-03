"""연결된 기기의 순수 규칙(docs/m5z-workplan.md §4.1~§4.4). IO 가 없다.

목록(`devices.py`)과 저장소(`store.py`)가 같은 함수를 쓴다. `connected_at` 의 글을 만드는 함수가
둘이면 관리자가 본 글과 서버가 견주는 글이 갈린다. 삭제 표시가 유효한지 보는 판정도 하나다.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from remote_ci_monitor.core.model import TOKEN_CLIENT, TOKEN_WORKER

#: `server_state` 의 삭제 표시 키 앞부분(§4.4). 뒤에 기기 이름이 붙는다
REMOVAL_PREFIX = "device_removal:"
#: 릴리스 드라이버가 실행마다 만드는 토큰의 이름 앞부분(`release_driver.TOKEN_PREFIX` + `:`).
#: 사람이 연결한 기기가 아니다
DRIVER_PREFIX = "store-driver:"

STATE_REMOVING = "removing"
STATE_REVOKED = "revoked"
STATE_UNREGISTERED = "unregistered"
STATE_DOWN = "down"
STATE_BUSY = "busy"
STATE_HELD = "held"
STATE_IDLE = "idle"

_CONNECTED_AT_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}Z")


def connected_at_text(created_at: datetime) -> str:
    """`tokens.created_at` 의 글 — UTC, 소수 여섯 자리, `Z`.

    삭제 요청이 이 글을 그대로 돌려보내 「관리자가 본 토큰」을 가리킨다. 초까지만 적으면 같은 초에
    다시 연결한 기기와 같아 보인다(F41). `isoformat()` 은 마이크로초가 0 이면 소수를 빼므로
    `timespec` 을 준다."""
    utc = created_at.astimezone(UTC).replace(tzinfo=None)
    # mutcheck: device-connected-at-drops-zero-fraction
    return utc.isoformat(timespec="microseconds") + "Z"


def is_connected_at(text: Any) -> bool:
    """`connected_at_text` 가 쓰는 꼴의 글인가(있는 날짜여야 한다). 초까지만 적은 글은 아니다."""
    if not isinstance(text, str) or _CONNECTED_AT_RE.fullmatch(text) is None:
        return False
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def is_listed(name: str, kind: str, *, revoked: bool, registered: bool) -> bool:
    """목록에 나오고 지울 수 있는 기기인가(결정 501 · §4.3). 목록과 삭제 요청이 같은 규칙을 쓴다.

    관리자 토큰과 릴리스 드라이버의 토큰은 사람이 연결한 기기가 아니다. 폐기된 토큰은 워커이고
    `workers` 행이 남았을 때만 나온다. 행까지 없으면 이미 지운 기기다."""
    if name.startswith(DRIVER_PREFIX):
        return False
    if kind not in (TOKEN_CLIENT, TOKEN_WORKER):
        return False
    return not revoked or (kind == TOKEN_WORKER and registered)


def removal_key(name: str) -> str:
    return REMOVAL_PREFIX + name


def live_mark(raw: str | None, created_at: datetime | None) -> dict[str, Any] | None:
    """`server_state` 의 삭제 표시가 **지금 토큰의 것**이면 그 값, 아니면 None(§4.4).

    교체로 다시 짝지으면 `tokens.created_at` 이 바뀌므로 옛 토큰의 표시는 없는 것이 된다. 삭제 요청,
    claim, 마무리, 목록이 모두 이 함수로 묻는다. 읽지 못하는 값도 표시가 아니며 마무리가 지운다."""
    if raw is None or created_at is None:
        return None
    try:
        mark = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(mark, dict):
        return None
    if mark.get("created_at") != connected_at_text(created_at):
        return None
    return mark


def worker_state(
    *, removing: bool, revoked: bool, registered: bool, alive: bool, busy: bool, held: bool
) -> str:
    """워커 줄의 `state` — 위에서부터 먼저 맞는 것 하나(§4.2)."""
    if removing:
        return STATE_REMOVING
    if revoked:
        return STATE_REVOKED
    if not registered:
        return STATE_UNREGISTERED
    if not alive:
        return STATE_DOWN
    if busy:
        return STATE_BUSY
    return STATE_HELD if held else STATE_IDLE


__all__ = [
    "DRIVER_PREFIX",
    "REMOVAL_PREFIX",
    "connected_at_text",
    "is_connected_at",
    "is_listed",
    "live_mark",
    "removal_key",
    "worker_state",
]
