"""끊기 표식 `left.json` · 알리미 잠금 `left.lock` (M10 §4.3 · §4.5).

표식은 `<워커 data_path>/left.json`(모드 0600)이다. 토큰 값은 들어가지 않고 토큰의 sha256 으로 그
토큰과 짝지어진다. 다시 짝지어 새 토큰을 받으면 옛 표식은 없는 것이다. 잘못된 모양의 표식도 없는
것이다(Rust 쪽 `rcmw` 는 같은 판정을 하고, 두 구현은 같은 벡터로 견준다 — M13).

`rcm leave` 는 `left.lock` 을 잠그지 않고 mtime(박동)만 읽는다(§4.2 7b). 이 잠금을 쥐는 프로세스는
알리미뿐이다.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from remote_ci_monitor import paths, winapi, winfiles

try:
    import fcntl
except ImportError:  # Windows — 잠금은 `winfiles` 가 한다(docs/m14-workplan.md §4.2)
    fcntl = None  # type: ignore[assignment]

MARKER_NAME = "left.json"
LOCK_NAME = "left.lock"
NOTIFIER_LOG_NAME = "leave-notifier.log"
STATES = ("leaving", "left")
DEFAULT_DATA_DIR = "~/.local/share/rcm-worker"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def token_sha256(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _shaped(doc: Any) -> bool:
    if not isinstance(doc, dict) or doc.get("v") != 1:
        return False
    for key in ("server", "name", "at"):
        if not isinstance(doc.get(key), str):
            return False
    if not (isinstance(doc.get("token_sha256"), str) and _HEX64.match(doc["token_sha256"])):
        return False
    if doc.get("state") not in STATES:
        return False
    # 0 · 1 은 불리언이 아니다 — 파이썬의 `0 == False` 에 기대지 않는다(Rust 와 같은 답)
    if doc.get("proven") is not None and not isinstance(doc["proven"], bool):
        return False
    blocked = doc.get("blocked", [])
    return isinstance(blocked, list) and all(isinstance(b, str) for b in blocked)


def read_marker(data_path: Path) -> dict[str, Any] | None:
    """표식을 읽는다. 없거나 읽지 못하거나 모양이 틀리면 None — 없는 것으로 본다."""
    try:
        with open(Path(data_path) / MARKER_NAME, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError, RecursionError):
        return None
    return doc if _shaped(doc) else None


def marker_for(data_path: Path, token: str) -> dict[str, Any] | None:
    """이 토큰의 표식. 다른 토큰의 것이면 None."""
    doc = read_marker(data_path)
    if doc is None or doc["token_sha256"] != token_sha256(token):
        return None
    return doc


def write_marker(
    data_path: Path,
    *,
    server: str,
    name: str,
    token_sha256: str,
    at: str,
    state: str,
    proven: bool | None,
    blocked: list[str] | tuple[str, ...] = (),
    notify_expired: bool = False,
) -> OSError | None:
    """표식을 원자적으로 쓴다(같은 폴더에 쓴 뒤 `replace`). 쓰지 못하면 그 `OSError` 를 돌려준다 —
    반쯤 쓴 파일은 남지 않는다."""
    doc: dict[str, Any] = {
        "v": 1,
        "server": server,
        "name": name,
        "token_sha256": token_sha256,
        "at": at,
        "state": state,
        "proven": proven,
        "blocked": list(blocked),
    }
    if notify_expired:
        doc["notify_expired"] = True
    folder = Path(data_path)
    if winapi.IS_WINDOWS:
        # `fchmod` 와 폴더 fsync 가 없다 — 비공개 임시 파일에 쓰고 fsync 한 뒤 다시 해 보며 바꾼다
        try:
            winfiles.write_private(folder / MARKER_NAME, json.dumps(doc).encode("utf-8"))
        except OSError as e:
            return e
        return None
    tmp: str | None = None
    try:
        fd, tmp = tempfile.mkstemp(prefix=".left-", suffix=".tmp", dir=folder)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            os.fchmod(fh.fileno(), 0o600)
            json.dump(doc, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, folder / MARKER_NAME)
        tmp = None
        dfd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError as e:
        return e
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return None


def remove_marker(data_path: Path) -> None:
    """표식과 알리미 잠금을 지운다(마지막 파일들 — 안의 알리미가 잠금을 쥔 채 지워도 된다)."""
    for name in (MARKER_NAME, LOCK_NAME):
        try:
            os.unlink(Path(data_path) / name)
        except FileNotFoundError:
            pass
        except OSError:
            pass


#: 마지막으로 잠금을 판정하지 못한 오류의 이름(`ENOLCK` 등). 알리미가 로그 줄에 쓴다
last_lock_errno: str | None = None


def _remember(e: OSError) -> None:
    global last_lock_errno
    last_lock_errno = errno.errorcode.get(e.errno or 0, "unknown")


def notifier_lock(path: Path) -> tuple[str, int | None]:
    """알리미 잠금. `("mine", fd)` 잡음 · `("held", None)` 다른 알리미가 쥠(EWOULDBLOCK) ·
    `("unknown", None)` 판정할 수 없음(그 밖의 OSError). 알리미만 부른다."""
    if winapi.IS_WINDOWS:
        state, fd, error = winfiles.lock_attempt(path)
        if error is not None:
            _remember(error)
        return (state, fd)
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as e:
        _remember(e)
        return ("unknown", None)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        os.close(fd)
        if e.errno in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
            return ("held", None)
        _remember(e)
        return ("unknown", None)
    return ("mine", fd)


def release_lock(fd: int) -> None:
    """`notifier_lock` 이 준 fd 를 놓는다. Windows 는 잠긴 채 닫으면 풀리는 때가 정해져 있지 않아
    `winfiles.unlock` 이 풀고 닫는다."""
    with contextlib.suppress(OSError):
        if winapi.IS_WINDOWS:
            winfiles.unlock(fd)
        else:
            os.close(fd)


def beat(path: Path) -> OSError | None:
    """박동 — `left.lock` 의 mtime 을 지금으로 고친다. 고치지 못하면 그 오류."""
    try:
        os.utime(path, None)
    except OSError as e:
        return e
    return None


def worker_file(config: Path) -> tuple[str | None, Path] | None:
    """`worker.toml` 에 적힌 `token`(없으면 None)과 워커 `data_path`. 읽지 못하면 None."""
    try:
        with open(config, "rb") as fh:
            doc = tomllib.load(fh)
    except (OSError, ValueError):
        return None
    token = doc.get("token")
    token = token if isinstance(token, str) and token else None
    raw = doc.get("data_dir")
    data = Path(raw).expanduser() if isinstance(raw, str) and raw else paths.worker_data_dir()
    return token, data


def left_config(worker_toml: Path) -> bool:
    """이 `worker.toml` 이 이미 끊은 설정인가(§13 15 행). 파일에 적힌 `token`(env 는 보지 않는다)이
    그 파일의 `data_path` 의 `left.json`(`state: "left"`)과 맞을 때만 참이다."""
    got = worker_file(Path(worker_toml))
    if got is None or got[0] is None:
        return False
    token, data = got
    doc = read_marker(data)
    return doc is not None and doc["state"] == "left" and doc["token_sha256"] == token_sha256(token)
