"""한 줄 설치 프로그램의 Python 쪽 (M8 PR3, `docs/m8-workplan.md` §4.1 · §4.10).

이 모듈은 아직 서비스 함수 셋만 둔다 — 시험이 먼저 빨갛게 보이도록 몸이 빈 뼈대다.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from remote_ci_monitor import setup as rcm_setup


def _run_real(argv: Sequence[str]) -> tuple[int, str]:
    """서비스 관리자 · 사용자 도구를 돌린다 — (종료 코드, 출력). 못 찾으면 127."""
    try:
        done = subprocess.run(  # noqa: S603 — argv 는 이 모듈이 만든 목록이다
            list(argv), capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL
        )
    except FileNotFoundError:
        return 127, f"{argv[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]}: timed out"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


@dataclass
class System:
    """바깥 세계 — 서비스 함수가 쓰는 것. 시험이 통째로 바꿔 끼운다(실제 서비스 관리자 금지)."""

    run: Callable[[Sequence[str]], tuple[int, str]] = _run_real
    home: Callable[[], Path] = Path.home
    uid: Callable[[], int] = os.getuid
    scan: Callable[[], list[Any]] = rcm_setup.scan_services


SYSTEM = System()


class ServiceError(Exception):
    """서비스를 등록 · 내리기 · 지우지 못했다 — 글은 사람에게 보일 한 줄이다."""


def register_service(service_file: Path, *, label: str, manager: str) -> None:
    return None


def restart_service(label: str, *, manager: str) -> None:
    return None


def remove_service(label: str, *, manager: str, from_inside: bool = False) -> None:
    return None
