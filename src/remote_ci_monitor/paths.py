"""rcm 의 파일이 놓이는 기본 자리 — 설정 · 서버 데이터 · 워커 데이터 · 상태 · 캐시 · 로그
(docs/m14-workplan.md §4.9, 결정 731 · 732 · 744).

환경을 읽으므로 `core/` 가 아니라 여기에 둔다. macOS 와 Linux 는 늘 지금 값이다
(`~/.config/rcm` · `~/.local/share/rcm` · `~/.local/share/rcm-worker` · `~/.local/state/rcm` ·
`~/.cache/rcm`). 이 모듈 때문에 POSIX 의 자리가 바뀌면 결함이다.

Windows 의 새 배치는 `%LOCALAPPDATA%` 아래 `rcm/{config,data,worker,state,cache,logs}` 다. 자리는 이
순서로 고른다. 사람이 준 자리(`XDG_*`, 호출한 쪽의 `--config` · `data_dir` · `RCM_*`)가 있으면
그것이고 더 하는 일이 없다. 없으면 새 배치에 그 파일이 있는지 본다. 있으면 새 배치다. 새 배치에는
없고 옛 배치(`%USERPROFILE%` 아래 POSIX 모양)에만 있으면 옛 배치를 쓰고 한 줄 안내한다. 둘 다
있으면 새 배치를 쓰고 옛 경로를 말하는 경고를 한 줄 낸다. 둘 다 없으면 새 배치다. 이 모듈은
파일을 옮기지 않는다. 옮기기는 설치기만 한다(결정 744).

새 뿌리의 `.moving.json` 이 옮기는 중이면(`phase` 가 `moving`, 또는 읽을 수 없거나 믿을 수
없음) 자리를 고르지 않고 `Moving` 을 낸다. `waiting` 은 옮기는 중이 아니고, `enabling` 은 옮김이
끝났다는 뜻이라 새 배치를 쓴다.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import stat
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from remote_ci_monitor import winapi

#: 새 배치의 뿌리 폴더 이름
ROOT_NAME = "rcm"
#: 옮기는 동안 새 뿌리에 있는 표지(4.9)
MOVING_FILE = ".moving.json"
MOVING_LINE = (
    "rcm is moving its files to %LOCALAPPDATA%\\rcm; run the Windows installer again to finish"
)
_BS = "\\"

PLACES = ("config", "server_data", "worker_data", "state", "cache", "logs")
#: 새 뿌리 아래 폴더 이름
_NEW_NAMES = {
    "config": "config",
    "server_data": "data",
    "worker_data": "worker",
    "state": "state",
    "cache": "cache",
    "logs": "logs",
}
#: 이름을 주지 않았을 때 설정 폴더에 「rcm 의 파일이 있다」고 보는 파일
_CONFIG_FILES = ("server.toml", "worker.toml", "client.toml", "client-version")

#: 지킴이의 로그 파일 이름 — 넘어간 것은 뒤에 `.1` 이 붙는다
KEEPER_LOG = "worker.log"
#: 옮길 수 있는 이름의 닫힌 목록(4.9 의 1) — 설정 · 데이터 · 상태 · 캐시 · 로그의 정해진 이름이다.
#: `.moving.json` 의 `names` 는 이 안에서만 받는다. 설치기(PR9)도 같은 목록을 쓴다.
MOVE_NAMES = (
    # 설정 자리(`config`): 설정 파일과 따라가기 핀, 서버가 옮겨 갔다는 기록, 서비스 파일 폴더
    "server.toml",
    "worker.toml",
    "client.toml",
    "client-version",
    "server-moved.json",
    "service",
    # 상태 자리(`state`): 제출 기록
    "submissions.json",
    # 캐시 자리(`cache`): 따라가기가 받은 클라이언트 · 그 기록, 서버가 내준 `rcmw` 바이너리
    "clients",
    "follow.json",
    "workers",
    # 데이터 자리(`server_data` · `worker_data`)는 폴더째 옮긴다 — 옛 폴더 이름만 적는다
    "rcm",
    "rcm-worker",
    # 로그 자리(`logs`): 지킴이의 로그와 넘어간 로그
    KEEPER_LOG,
    KEEPER_LOG + ".1",
)
#: 옮기는 이름이 아닌 것 — 닫힌 목록에 넣지 않고 이름을 붙여 거른다. 잠금(`*.lock`: 설정의
#: `<config>.lock`, `submissions.json.lock`, `helper-*.lock`, `left.lock`)과 임시 파일은 순간만
#: 있고 옮길 내용이 없다. 임시 파일은 `*.tmp` · `*.new`(setup 의 「없을 때만」 쓰기), `.tmp-*` ·
#: `.trash-*` 접두사, 그리고 앞에 점이 붙은 `TRANSIENT_DOT_TEMP` 모양이다. `handover-replaced-<hid>`
#: · `handover-failed-<hid>` 는 인계마다 이름이 달라 닫을 수 없는 동적 폴더라 접두사로 거른다.
TRANSIENT_SUFFIXES = (".lock", ".tmp", ".new")
TRANSIENT_PREFIXES = (".tmp-", ".trash-", "handover-replaced-", "handover-failed-")
#: 앞에 점이 붙은 임시 이름 — `winfiles.write_private` 의 `.<이름>.<hex8>`(그 이름이 또 임시
#: 이름이면 점이 둘) 과 설정 잠금 안의 마무리가 옆으로 옮겨 둔 `.<이름>.rcm-left-<hex32>`
TRANSIENT_DOT_TEMP = re.compile(r"^\.[^/\\]+\.(?:[0-9a-f]{8}|rcm-left-[0-9a-f]{32})$")
#: rcm 의 두 작업 이름 — `.moving.json` 의 `tasks` 는 이 이름을 키로 하고 값은 켜져 있었나(bool)다.
#: `core.setup.STANDARD_LABELS` 와 같은 글자다(시험이 맞춘다). `core.setup` 은 끌어오지 않는다.
TASK_NAMES = ("com.remote-ci-monitor.server", "com.remote-ci-monitor.worker")

PHASE_WAITING, PHASE_MOVING, PHASE_ENABLING = "waiting", "moving", "enabling"
_PHASES = (PHASE_WAITING, PHASE_MOVING, PHASE_ENABLING)
#: 이보다 큰 표지는 믿지 않는다
_MARKER_MAX_BYTES = 1 << 20

_ALLOWED = 0
_QUIET = 0
_SAID: set[str] = set()


class Moving(SystemExit):
    """설치기가 파일을 옮기는 중이라 자리를 고르지 않는다.

    `SystemExit` 이라 `except Exception` 이 삼켜 옛 자리에 새 파일을 만들지 못한다. 처리하지 않으면
    파이썬이 문장을 stderr 에 찍고 종료 1 로 끝낸다. `cli` 는 잡아서 같은 일을 한다."""

    def __init__(self) -> None:
        super().__init__(MOVING_LINE)
        self.line = MOVING_LINE


class DefaultPath(str):
    """설정의 기본 `data_dir` 글자 — 사람이 적은 같은 글자와 다르다(사람이 준 자리가 이긴다)."""

    __slots__ = ()


def reset_notices() -> None:
    """한 실행에 한 번만 찍는 안내 줄을 다시 찍게 한다."""
    _SAID.clear()


@contextlib.contextmanager
def allow_moving() -> Iterator[None]:
    """`rcm doctor` 용 — 옮기는 중이어도 자리를 고른다(읽기만 하는 명령이 쓴다)."""
    global _ALLOWED
    _ALLOWED += 1
    try:
        yield
    finally:
        _ALLOWED -= 1


@contextlib.contextmanager
def quiet() -> Iterator[None]:
    """사람이 자리를 줬는데도 기본 자리를 알아봐야 하는 호출용 — 옛 자리 안내와 경고는 안 찍는다."""
    global _QUIET
    _QUIET += 1
    try:
        yield
    finally:
        _QUIET -= 1


def _say(key: str, line: str) -> None:
    if _QUIET or key in _SAID:
        return
    _SAID.add(key)
    print(line, file=sys.stderr, flush=True)


def _env(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _home(home: Path | None) -> Path:
    return Path.home() if home is None else Path(home)


def _lookup(env: Mapping[str, str], name: str) -> str | None:
    """Windows 의 환경 변수 이름은 대소문자를 가리지 않는다."""
    if name in env:
        return env[name]
    for key, value in env.items():
        if key.upper() == name:
            return value
    return None


def new_root(environ: Mapping[str, str] | None = None) -> Path | None:
    """`%LOCALAPPDATA%` 아래 `rcm`. Windows 가 아니거나 `LOCALAPPDATA` 가 절대 경로가 아니면
    None."""
    if not winapi.IS_WINDOWS:
        return None
    raw = _lookup(_env(environ), "LOCALAPPDATA") or ""
    return Path(raw) / ROOT_NAME if raw and os.path.isabs(raw) else None


def is_transient(name: str) -> bool:
    """잠금 · 임시 · 동적 이름 — 옮기는 이름의 닫힌 목록에 들지 않는 것(`TRANSIENT_*`)."""
    return (
        name.endswith(TRANSIENT_SUFFIXES)
        or name.startswith(TRANSIENT_PREFIXES)
        or TRANSIENT_DOT_TEMP.match(name) is not None
    )


def _trusted(doc: dict[str, Any]) -> bool:
    """`names` 는 닫힌 목록(`MOVE_NAMES`)의 이름만, `tasks` 는 `TASK_NAMES` 가 키이고 값이 bool 인
    dict 만 믿는다. 목록 밖의 이름 · `..` · 절대 경로 · 다른 모양은 믿지 않는다(4.9)."""
    if "names" in doc:
        names = doc["names"]
        if not isinstance(names, list):
            return False
        if any(n not in MOVE_NAMES for n in names):
            return False
    if "tasks" in doc:
        tasks = doc["tasks"]
        if not isinstance(tasks, dict):
            return False
        if any(k not in TASK_NAMES or not isinstance(v, bool) for k, v in tasks.items()):
            return False
    return True


def _read_marker(root: Path) -> str:
    marker = root / MOVING_FILE
    try:
        info = os.lstat(marker)
    except FileNotFoundError:
        return "none"
    except OSError:
        return PHASE_MOVING  # 있는지조차 알 수 없다 — 믿을 수 없는 표지다
    if not stat.S_ISREG(info.st_mode) or info.st_size > _MARKER_MAX_BYTES:
        return PHASE_MOVING
    try:
        doc = json.loads(marker.read_bytes().decode("utf-8"))
    except (OSError, ValueError):  # UnicodeDecodeError 는 ValueError 다
        return PHASE_MOVING
    if not isinstance(doc, dict) or doc.get("phase") not in _PHASES:
        return PHASE_MOVING
    if not _trusted(doc):
        return PHASE_MOVING
    return str(doc["phase"])


def moving_state(environ: Mapping[str, str] | None = None) -> str:
    """`none`(표지 없음) · `waiting` · `moving` · `enabling`. 읽을 수 없거나 믿을 수 없는 표지는
    `moving` 이다(4.9). POSIX 는 늘 `none` 이다."""
    root = new_root(environ)
    return "none" if root is None else _read_marker(root)


def check_moving(environ: Mapping[str, str] | None = None) -> None:
    """옮기는 중이면 `Moving`. `allow_moving()` 안에서는 아무것도 하지 않는다."""
    if not _ALLOWED and moving_state(environ) == PHASE_MOVING:
        raise Moving


def _nonempty(folder: Path) -> bool:
    try:
        return folder.is_dir() and any(True for _ in folder.iterdir())
    except OSError:
        return False


def _has(place: str, folder: Path, name: str | None) -> bool:
    """이 배치에 그 자리의 파일이 있나."""
    if place == "config":
        names = (name,) if name else _CONFIG_FILES  # mutcheck: win-paths-config-file-name-ignored
        return any(os.path.lexists(folder / n) for n in names)
    if place == "state" and name:
        return os.path.lexists(folder / name)
    if place == "logs":
        return os.path.lexists(folder / KEEPER_LOG)
    return _nonempty(folder)


def _pick(
    place: str,
    explicit: Path | None,
    old: Path,
    environ: Mapping[str, str],
    name: str | None = None,
) -> Path:
    """4.9 의 순서로 자리를 고른다. `explicit` 은 사람이 준 자리, `old` 는 옛 배치의 자리다."""
    if explicit is not None:
        return explicit  # mutcheck: win-paths-explicit-config-overridden
    root = new_root(environ)
    if root is None:
        return old
    state = _read_marker(root)
    if state == PHASE_MOVING and not _ALLOWED:  # mutcheck: win-moving-marker-ignored-by-runtime
        raise Moving
    new = root / _NEW_NAMES[place]
    if state == PHASE_ENABLING:  # mutcheck: win-runtime-blocks-enabling-marker
        return new
    new_has, old_has = _has(place, new, name), _has(place, old, name)
    if new_has and old_has:
        _say(
            f"both:{old}",
            f"rcm: warning: {old} is an old copy that is not read or moved; "
            f"using {new} (delete or move the old one yourself)",
        )
        return new
    if old_has and not new_has:  # mutcheck: win-paths-old-layout-ignored
        _say(
            "old-only",
            f"rcm: still using {old}; "
            "run the Windows installer again to move rcm's files to %LOCALAPPDATA%\\rcm",
        )
        return old
    return new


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
    old = _home(home) / ".local" / "share" / "rcm-worker"
    return _pick("worker_data", None, old, _env(environ))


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
    """지킴이의 `worker.log` 가 있는 폴더. 옛 배치와 POSIX 의 모양은 워커 데이터 폴더다."""
    old = _home(home) / ".local" / "share" / "rcm-worker"
    return _pick("logs", None, old, _env(environ))


def service_log_dir(manager: str, home: Path, *, environ: Mapping[str, str] | None = None) -> Path:
    """서비스(launchd · systemd · 작업 스케줄러)의 로그가 놓일 폴더. Windows 의 작업 스케줄러는 새
    배치의 logs 자리고, 나머지는 `core.setup.log_dir` 그대로다(M14 PR4, 인계 · 되기가 Windows 메인을
    만나는 자리)."""
    from remote_ci_monitor.core import setup as core_setup

    if winapi.IS_WINDOWS and manager == core_setup.TASK:
        return logs_dir(environ=environ, home=home)
    return core_setup.log_dir(manager, home)


def keeper_log(*, environ: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    """지킴이의 로그 파일."""
    return logs_dir(environ=environ, home=home) / KEEPER_LOG


_POSIX_SHOWN = {
    "config": "~/.config/rcm",
    "server_data": "~/.local/share/rcm",
    "worker_data": "~/.local/share/rcm-worker",
    "state": "~/.local/state/rcm",
    "cache": "~/.cache/rcm",
    "logs": "~/.local/share/rcm-worker",
}


def shown(place: str, name: str = "") -> str:
    """도움말 · 문서에 적는 기본 자리 글자. POSIX 는 `~/.config/rcm/<name>` 꼴 그대로이고 Windows 는
    새 배치의 `%LOCALAPPDATA%` 아래 `rcm` 꼴이다."""
    if winapi.IS_WINDOWS:
        base = f"%LOCALAPPDATA%{_BS}{ROOT_NAME}{_BS}{_NEW_NAMES[place]}"
        return f"{base}{_BS}{name}" if name else base
    base = _POSIX_SHOWN[place]
    return f"{base}/{name}" if name else base


# ── 템플릿 글 ─────────────────────────────────────────────────────────────────

_QUOTED_POSIX = re.compile(r'"(~/\.(?:config|local/share|local/state|cache)/rcm[^"\n]*)"')
_PROSE_POSIX = re.compile(
    r"~/\.(?:config|local/share|local/state|cache)/rcm(?:-worker)?(?:/[^\s\"'`)#,]*)?"
)
_ACTIVE_DATA_DIR = re.compile(r'^data_dir = "~/\.local/share/rcm"[ \t]*(?=\r?$)', re.M)
_PREFIXES = (  # 긴 글자가 먼저다
    ("~/.local/share/rcm-worker", "worker_data"),
    ("~/.local/share/rcm", "server_data"),
    ("~/.config/rcm", "config"),
    ("~/.local/state/rcm", "state"),
    ("~/.cache/rcm", "cache"),
)


def _place_of(text: str) -> tuple[str, str] | None:
    for prefix, place in _PREFIXES:
        if text == prefix or text.startswith(prefix + "/"):
            return place, text[len(prefix) :].lstrip("/")
    return None


def _absolute(place: str, rest: str, environ: Mapping[str, str] | None) -> str:
    """새 배치의 절대 경로 글자. 새 뿌리를 모르면 `%LOCALAPPDATA%` 로 적는다."""
    root = new_root(environ)
    base = str(root / _NEW_NAMES[place]) if root else shown(place)
    return base + (_BS + rest.replace("/", _BS) if rest else "")


def localize(text: str, environ: Mapping[str, str] | None = None) -> str:
    """템플릿 글의 POSIX 자리 글자를 이 OS 의 자리로 바꾼다. POSIX 에서는 글을 그대로 돌려준다.

    TOML 값(따옴표 안)은 `~` 를 풀지만 `%VAR%` 는 풀지 않으므로 절대 경로로 적는다. 켜져 있는
    `data_dir = "~/.local/share/rcm"` 줄은 주석으로 바꿔 기본 자리를 쓰게 한다(새 배치와 옛 배치
    가운데 `paths` 가 고른다)."""
    if not winapi.IS_WINDOWS:
        return text

    def toml_value(path: str) -> str:
        return '"' + path.replace(_BS, _BS * 2) + '"'

    def active(_: re.Match[str]) -> str:
        shown_dir = toml_value(_absolute("server_data", "", environ))
        return f"# data_dir = {shown_dir}   # the default: delete the # to pin it"

    def quoted(m: re.Match[str]) -> str:
        got = _place_of(m.group(1))
        return m.group(0) if got is None else toml_value(_absolute(got[0], got[1], environ))

    def prose(m: re.Match[str]) -> str:
        got = _place_of(m.group(0))
        if got is None:
            return m.group(0)
        return shown(got[0]) + (_BS + got[1].replace("/", _BS) if got[1] else "")

    text = _ACTIVE_DATA_DIR.sub(active, text)
    return _PROSE_POSIX.sub(prose, _QUOTED_POSIX.sub(quoted, text))
