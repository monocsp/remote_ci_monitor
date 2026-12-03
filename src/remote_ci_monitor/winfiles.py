"""Windows 의 파일 (docs/m5y-workplan.md §4.3 · §4.5 · §4.6) — 서명만 있는 뼈대."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any

from . import winapi  # noqa: F401 — 시험이 이 이름을 바꿔 끼운다


def replace(src: Any, dst: Any, *, clock: Any = time.monotonic, sleep: Any = time.sleep) -> None:
    pass


def remove_tree(path: Any, *, clock: Any = time.monotonic, sleep: Any = time.sleep) -> bool:
    shutil.rmtree(path, ignore_errors=True)
    return False


def is_reparse(path: Any) -> bool:
    return os.path.isfile(path)


def create_private(path: Any) -> int:
    return os.open(path, os.O_CREAT | os.O_RDWR)


def write_private(
    path: Any, data: bytes, *, clock: Any = time.monotonic, sleep: Any = time.sleep
) -> None:
    Path(path).write_bytes(data)


def make_private_folder(path: Any) -> None:
    Path(path).mkdir(exist_ok=True)


def private_problem(target: Any) -> str | None:
    return "unknown"


def private_fix(path: Any) -> str:
    return ""


def try_lock(path: Any) -> int | None:
    return None


def wait_lock(
    path: Any,
    seconds: float | None = None,
    *,
    clock: Any = time.monotonic,
    sleep: Any = time.sleep,
) -> int:
    return -1


def unlock(fd: int) -> None:
    pass


def opened_inside(fd: int, root: Any) -> bool:
    return False
