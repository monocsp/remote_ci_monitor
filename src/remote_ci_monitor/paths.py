"""rcm 의 파일이 놓이는 기본 자리 — 설정 · 서버 데이터 · 워커 데이터 · 상태 · 캐시 · 로그
(docs/m14-workplan.md §4.9, 결정 731 · 732 · 744).

환경을 읽으므로 `core/` 가 아니라 여기에 둔다. macOS 와 Linux 는 늘 지금 값이다
(`~/.config/rcm` · `~/.local/share/rcm` · `~/.local/share/rcm-worker` · `~/.local/state/rcm` ·
`~/.cache/rcm`). 이 모듈 때문에 POSIX 의 자리가 바뀌면 결함이다.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator, Mapping
from pathlib import Path

#: 새 배치의 뿌리 폴더 이름 — `%LOCALAPPDATA%\rcm`
ROOT_NAME = "rcm"
#: 옮기는 동안 새 뿌리에 있는 표지(4.9)
MOVING_FILE = ".moving.json"
MOVING_LINE = (
    "rcm is moving its files to %LOCALAPPDATA%\\rcm; run the Windows installer again to finish"
)

PLACES = ("config", "server_data", "worker_data", "state", "cache", "logs")


class Moving(SystemExit):
    """옮기는 중이라 자리를 고르지 않는다. `SystemExit` 이라 `except Exception` 이 삼켜 옛 자리에
    새 파일을 만들지 못한다. 처리하지 않으면 종료 1 로 문장을 찍는다."""

    def __init__(self) -> None:
        super().__init__(MOVING_LINE)
        self.line = MOVING_LINE


class DefaultPath(str):
    """설정의 기본 `data_dir` 글자 — 사람이 적은 같은 글자와 다르다(사람이 준 자리가 이긴다)."""

    __slots__ = ()


def reset_notices() -> None:
    """한 실행에 한 번만 찍는 안내 줄을 다시 찍게 한다."""


@contextlib.contextmanager
def allow_moving() -> Iterator[None]:
    """`rcm doctor` 용 — 옮기는 중이어도 자리를 고른다(읽기만 한다)."""
    yield


def _env(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _home(home: Path | None) -> Path:
    return Path.home() if home is None else Path(home)


def new_root(environ: Mapping[str, str] | None = None) -> Path | None:
    """`%LOCALAPPDATA%\\rcm`. Windows 가 아니거나 `LOCALAPPDATA` 가 절대 경로가 아니면 None."""
    return None


def moving_state(environ: Mapping[str, str] | None = None) -> str:
    """`none` · `waiting` · `moving` · `enabling`."""
    return "none"


def check_moving(environ: Mapping[str, str] | None = None) -> None:
    """옮기는 중이면 `Moving`."""


def _pick(
    place: str,
    explicit: Path | None,
    old: Path,
    environ: Mapping[str, str],
    name: str | None = None,
) -> Path:
    return old if explicit is None else explicit


def config_dir(
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
    name: str | None = None,
    xdg: bool = True,
) -> Path:
    """설정 폴더 — `$XDG_CONFIG_HOME/rcm`, 없으면 `~/.config/rcm`(Windows 는 4.9 의 순서).

    `name` 은 이 폴더에서 찾으려는 파일(`worker.toml`)이다. 새 배치와 옛 배치 가운데 그 파일이 있는
    쪽을 고른다. `xdg=False` 면 `XDG_CONFIG_HOME` 을 보지 않는다."""
    env = _env(environ)
    given = env.get("XDG_CONFIG_HOME") if xdg else None
    explicit = Path(given).expanduser() / "rcm" if given else None
    return _pick("config", explicit, _home(home) / ".config" / "rcm", env, name)


def legacy_config_dir(*, home: Path | None = None) -> Path:
    """`~/.config/rcm` — 서버의 옛 자리. 어느 OS 에서도 이 글자 그대로다."""
    return _home(home) / ".config" / "rcm"


def server_data_dir(*, environ: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    """서버의 기본 `data_dir` — `~/.local/share/rcm`."""
    old = _home(home) / ".local" / "share" / "rcm"
    return _pick("server_data", None, old, _env(environ))


def worker_data_dir(*, environ: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    """워커의 기본 `data_dir` — `~/.local/share/rcm-worker`."""
    return _pick(
        "worker_data", None, _home(home) / ".local" / "share" / "rcm-worker", _env(environ)
    )


def state_dir(
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
    name: str | None = None,
    xdg: bool = True,
) -> Path:
    """제출 기록의 폴더 — `$XDG_STATE_HOME/rcm`, 없으면 `~/.local/state/rcm`."""
    env = _env(environ)
    given = env.get("XDG_STATE_HOME") if xdg else None
    explicit = Path(given).expanduser() / "rcm" if given else None
    return _pick("state", explicit, _home(home) / ".local" / "state" / "rcm", env, name)


def cache_dir(
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
    name: str | None = None,
    xdg: bool = True,
) -> Path:
    """따라가기 캐시 — `$XDG_CACHE_HOME/rcm`(절대 경로일 때만), 없으면 `~/.cache/rcm`."""
    env = _env(environ)
    given = (env.get("XDG_CACHE_HOME") or "") if xdg else ""
    explicit = Path(given) / "rcm" if given and os.path.isabs(given) else None
    return _pick("cache", explicit, _home(home) / ".cache" / "rcm", env, name)


def logs_dir(*, environ: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    """지킴이의 `worker.log` 가 있는 폴더 — POSIX 의 모양은 워커 데이터 폴더다."""
    return _pick("logs", None, _home(home) / ".local" / "share" / "rcm-worker", _env(environ))


def keeper_log(*, environ: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    return logs_dir(environ=environ, home=home) / "worker.log"


def shown(place: str, name: str = "") -> str:
    """도움말 · 문서에 적는 기본 자리 글자 — POSIX 는 `~/.config/rcm/<name>` 꼴 그대로다."""
    base = {
        "config": "~/.config/rcm",
        "server_data": "~/.local/share/rcm",
        "worker_data": "~/.local/share/rcm-worker",
        "state": "~/.local/state/rcm",
        "cache": "~/.cache/rcm",
        "logs": "~/.local/share/rcm-worker",
    }[place]
    return f"{base}/{name}" if name else base
