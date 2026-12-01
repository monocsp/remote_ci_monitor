"""기기 쪽 knock(M5w · docs/m5w-workplan.md §4.5 · §4.2 · 결정 396 · 399 · 401 · 412 · 420 · 424).

`rcm setup --role worker|client --knock` 이 쓰는 I/O 다. 기기 비밀 · 코드를 만들고, 같은 망에
연결 대기를 알리고(`KnockResponder`), 코디네이터에 `POST /pair/knock` 으로 신청하며 기다린다.
ready 증명이 맞을 때만 claim 하고, 응답 MAC 이 맞을 때만 setup 에 발급값을 넘긴다.

(뼈대 — 몸통은 다음 커밋이 채운다)
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from remote_ci_monitor.core import knock as ck

#: 한 서버에 신청하는 간격(초, §4.7 상수)
KNOCK_POLL_SECONDS = 2.0
#: LAN 모드에서 코디네이터를 다시 찾는 간격(초)
KNOCK_REDISCOVER_SECONDS = 30.0
#: 찾은 코디네이터가 0 인 동안 그 줄을 다시 내는 간격(초, 결정 424)
KNOCK_NONE_FOUND_EVERY_SECONDS = 120.0
#: 아무도 연결하지 않으면 포기하는 시간(분)
KNOCK_GIVE_UP_MINUTES = 60
#: 한 URL 의 연결 실패 경고를 다시 내는 간격(초)
KNOCK_WARN_EVERY_SECONDS = 600.0
#: LAN 모드에서 신청하는 코디네이터 수의 상한(`remote_worker.PAIR_DISCOVERY_MAX` 와 같다, F23)
KNOCK_DISCOVERY_MAX = 8


class KnockStop(Exception):
    """기다림을 끝내는 실패. `usage` 면 종료 2, 아니면 종료 1 이다."""

    def __init__(self, message: str, *, usage: bool = False):
        super().__init__(message)
        self.usage = usage


@dataclass(frozen=True)
class Device:
    """이 실행의 기기 — knock id 는 공개, 기기 비밀 · 코드 · 코드 키는 찍지 않는다."""

    knock_id: str
    host_name: str
    os_name: str
    version: str
    role: str
    secret: str = field(repr=False)
    code: str = field(repr=False)
    code_key: bytes = field(repr=False)

    @property
    def short(self) -> str:
        return ck.knock_short(self.knock_id)


def new_device(*, host_name: str, os_name: str, version: str, role: str) -> Device:
    return Device("", host_name, os_name, version, role, "", "", b"")


@dataclass(frozen=True)
class Reply:
    status: int
    doc: Any
    retry_after: str | None = None
    sent: bool = True


@dataclass(frozen=True)
class Ready:
    url: str
    window_id: str
    kind: str
    pool: str | None


def post_json(
    url: str, path: str, body: dict[str, Any], clock: Callable[[], float], deadline: float
) -> Reply:
    return Reply(0, None, sent=False)


def show(device: Device, *, server: str | None, in_wsl: bool, out: Any, say: Any) -> None:
    return None


def waiting_line(device: Device, server: str | None) -> str:
    return ""


def start_announcing(device: Device, factory: Callable[..., Any], *, platform: str) -> Any:
    return None


def stop_announcing(responder: Any) -> None:
    return None


class Waiter:
    def __init__(
        self,
        device: Device,
        *,
        server: str | None,
        say: Callable[[str], None],
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        discover: Callable[[], list[Any]],
        post: Callable[..., Reply] = post_json,
    ):
        self.device = device
        self.server = server
        self.say = say
        self.clock = clock
        self.sleep = sleep
        self.discover = discover
        self.post = post

    def wait_ready(self) -> Ready:
        return Ready("", "", "", None)

    def claim(self, ready: Ready) -> dict[str, Any] | None:
        return None


__all__ = [
    "KNOCK_DISCOVERY_MAX",
    "KNOCK_GIVE_UP_MINUTES",
    "KNOCK_NONE_FOUND_EVERY_SECONDS",
    "KNOCK_POLL_SECONDS",
    "KNOCK_REDISCOVER_SECONDS",
    "Device",
    "KnockStop",
    "Ready",
    "Reply",
    "Waiter",
    "new_device",
    "post_json",
    "show",
    "start_announcing",
    "stop_announcing",
    "waiting_line",
]
