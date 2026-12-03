"""Windows 의 프로세스 트리와 신원 (docs/m5y-workplan.md §4.2 · §4.3) — 서명만 있는 뼈대."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from . import winapi

ALIVE, GONE, UNKNOWN = "alive", "gone", "unknown"


@dataclass(frozen=True)
class Process:
    state: str
    start: str | None


def look_up(pid: int) -> Process:
    return Process("", None)


def process_start(pid: int) -> str | None:
    return ""


class Tree:
    """Job Object 없이 리더만 아는 트리."""

    def __init__(self, proc: subprocess.Popen) -> None:
        self.proc = proc
        self.pid = proc.pid

    def __enter__(self) -> Tree:
        return self

    def __exit__(self, *exc: object) -> None:
        self.proc.kill()

    def ask_to_stop(self) -> bool:
        return True

    def terminate(self, code: int = 1) -> bool:
        self.proc.kill()
        return True

    def active(self) -> int | None:
        return 0

    def wait_empty(
        self,
        seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> bool:
        return True

    def close(self) -> None:
        self.proc.kill()


def spawn(argv: Sequence[str], *, creationflags: int = 0, **popen: Any) -> Tree:
    flags = winapi.CREATE_NEW_PROCESS_GROUP | creationflags
    return Tree(subprocess.Popen(argv, creationflags=flags, **popen))
