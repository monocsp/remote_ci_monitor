"""자식 프로세스가 진짜 홈(~/.config/rcm · ~/.local/share/rcm · 상태 폴더)을 건드리지 않는 환경.

시험이 `rcm` 이나 시험 도우미를 자식 프로세스로 돌릴 때 이 환경을 쓴다. 공유 도우미라 한 곳에 둔다.
"""

from __future__ import annotations

import os
from pathlib import Path

XDG_SUBDIRS = (
    ("XDG_CONFIG_HOME", ".config"),
    ("XDG_DATA_HOME", ".local/share"),
    ("XDG_CACHE_HOME", ".cache"),
    ("XDG_STATE_HOME", "state"),
)


def isolated_home_env(tmp_path: Path, base: dict | None = None) -> dict:
    """진짜 홈 · 설정 · 데이터 · 캐시 · 상태 폴더 대신 이 시험의 tmp_path 만 가리키는 환경.

    `RCM_*` 변수는 걸러 낸다. `base` 가 없으면 `os.environ` 에서 시작한다.
    """
    home = tmp_path / "home"
    env = {
        k: v for k, v in (os.environ if base is None else base).items() if not k.startswith("RCM_")
    }
    env["HOME"] = str(home)
    for var, sub in XDG_SUBDIRS:
        env[var] = str(home / sub)
    home.mkdir(parents=True, exist_ok=True)
    return env


def points_outside(env: dict, root: Path) -> list[str]:
    """`root` 밖을 가리키는 홈 · XDG 변수의 이름들 — 비어 있어야 한다."""
    names = ["HOME", *(var for var, _ in XDG_SUBDIRS)]
    return [n for n in names if not Path(env.get(n, "/")).resolve().is_relative_to(root.resolve())]
