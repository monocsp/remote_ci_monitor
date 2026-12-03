"""부팅 작업이 띄우는 지킴이 (docs/m5y-workplan.md §4.8) — 아직 아무 일도 하지 않는다."""

from __future__ import annotations

import os  # noqa: F401
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import winapi, winproc

LOG_LIMIT = 0


class Log:
    def __init__(self, path: Path, *, limit: int = LOG_LIMIT) -> None:
        self.path = path

    def write(self, data: bytes) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch()

    def close(self) -> None:
        pass


def worker_python(executable: str) -> str:
    return executable


def run(
    config: str,
    *,
    environ: Mapping[str, str] | None = None,
    spawn: Callable[..., Any] = winproc.spawn,
    profile_dir: Callable[[], str] = winapi.user_profile_dir,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    python: str | None = None,
) -> int:
    return 0


def main(argv: list[str] | None = None) -> int:
    return 0
