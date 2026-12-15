"""`rcm leave` 의 명령줄(M10 §4.2) — 인자와 종료 코드. 일은 `leave.py` 가 한다."""

from __future__ import annotations

import argparse
from typing import Any

from remote_ci_monitor import leave, paths

HELP = (
    "leave the coordinator this worker is connected to (cancels its jobs after asking) and "
    "remove this computer's worker settings and service"
)


def add_parser(sub: Any) -> None:
    """`rcm leave [--config PATH] [--yes] [--json]` — 서버 버전을 따라가지 않는다."""
    p = sub.add_parser("leave", help=HELP)
    default = paths.shown("config", "worker.toml").replace("%", "%%")  # argparse 서식 글자
    p.add_argument(
        "--config",
        help=(f"worker.toml path (default: {default}, the one `rcm worker` reads)"),
    )
    p.add_argument("--yes", action="store_true", help="do not ask — cancel the jobs and leave")
    p.add_argument(
        "--json", action="store_true", help="print one JSON line on stdout (ten keys, always)"
    )
    p.set_defaults(func=cmd_leave)


def cmd_leave(args: argparse.Namespace) -> int:
    """종료 코드: 0 끊김(`removed` · `removed_earlier`), 1 이 컴퓨터는 그대로(`refused` · `failed`),
    2 사용법 · 묻지 못함 · 「아니오」, 3 `leaving`(메인은 아직 모른다)."""
    return leave.run(args).exit
