"""떠나기가 남기는 내용 없는 표시 `ssh-admin-wanted` (docs/m14-workplan.md §4.4, 결정 739 · 746)."""

from __future__ import annotations

from pathlib import Path

FLAG_NAME = "ssh-admin-wanted"


def flag_path() -> Path:
    raise NotImplementedError


def write_if_admin() -> bool:
    return False
