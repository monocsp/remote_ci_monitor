"""서버가 Rust 워커 바이너리 `rcmw` 를 내주고 앞단이 받아 둔다(M5u PR6) — 구현 전 자리.

시험(`tests/test_worker_binaries_m5u.py`)이 먼저다. 이름만 두고 아무것도 하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

SERVED_TARGETS = ("aarch64-apple-darwin",)
SUMS_NAME = "SHA256SUMS"
NO_BINARY_CODE = "no_worker_binary"
SHA_HEADER = "X-RCM-SHA256"
VERSION_HEADER = "X-RCM-Version"
MAX_BINARY_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class Served:
    path: Path
    sha256: str


def read_sums(text: str) -> dict[str, str]:
    return {}


def served_binary(folder: Any, version: str, target: str) -> Served | None:
    return None


def target_for(plat: str, machine: str, translated: bool | None = None) -> str | None:
    return None


def host_target() -> str | None:
    return None


def local_rcmw_row(cfg: Any) -> tuple[str, bool | None, str] | None:
    return None
