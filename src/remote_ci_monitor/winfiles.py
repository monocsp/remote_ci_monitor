"""Windows 의 파일: 비공개 파일, 잠금, 다시 해 보는 바꾸기와 지우기 (docs/m5y-workplan.md §4.3 ·
§4.5 · §4.6).

POSIX 에서 모드 0600, `flock`, `rename` 이 하던 일의 Windows 짝이다.

- **비공개.** Windows 의 모드 비트는 누가 읽을 수 있는지를 말하지 않는다. 파일을 만들 때부터 나 ·
  SYSTEM · Administrators 만 적힌 접근 목록을 주고, 읽기 전에 그 목록을 본다.
- **잠금.** 공유 삭제로 연 핸들의 데이터 밖 한 바이트(자리 `LOCK_OFFSET`)를 잠근다. 쥔 프로세스가
  죽으면 풀리고, 잠근 채로도 그 폴더를 지울 수 있다(M3a). 다른 핸들은 잠근 파일의 데이터를 읽고
  쓴다(docs/m17-workplan.md §4.2 · 결정 776).
- **다시 하기.** 누가 읽는 중인 파일은 바꾸거나 지울 수 없다(WinError 5 · 32). 잠깐인 일이라 20 ms
  간격으로 2 초까지 다시 한다.

Windows 는 폴더를 fsync 할 수 없어 하지 않는다(M3).
"""

from __future__ import annotations

import contextlib
import errno
import os
import secrets
import shutil
import stat
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import winapi
from .core import winrules

#: 잠그는 한 바이트의 자리. 데이터 밖이라 다른 핸들이 데이터를 읽고 쓰는 일을 막지 않고, 잠가도
#: 파일은 늘지 않는다. Rust 워커의 `LockFileEx` 도 같은 자리를 쓴다(결정 776, F60)
LOCK_OFFSET = 2**40
#: 막힌 바꾸기와 지우기를 다시 해 보는 시간과 간격(초, 결정 454)
RETRY_SECONDS = 2.0
RETRY_STEP_SECONDS = 0.02
#: 누가 쥐고 있을 때 나는 오류. 이 둘만 기다리면 풀릴 수 있다
_BUSY = (winapi.ERROR_ACCESS_DENIED, winapi.ERROR_SHARING_VIOLATION)

Clock = Callable[[], float]
Sleep = Callable[[float], None]
PathLike = str | os.PathLike[str]
#: (SDDL, 내 SID) 에서 문제가 되는 주체들을 고르는 함수
Judge = Callable[[str, str], tuple[str, ...]]

# ── 바꾸기와 지우기 ───────────────────────────────────────────────────────────


def replace(
    src: PathLike, dst: PathLike, *, clock: Clock = time.monotonic, sleep: Sleep = time.sleep
) -> None:
    """`os.replace` 와 같되 누가 쥐고 있으면(WinError 5 · 32) 2 초까지 다시 한다. 그래도 막히면 그
    오류다. `dst` 가 폴더면 같은 5 가 나지만 기다려도 풀리지 않으므로 바로 올린다."""
    deadline = clock() + RETRY_SECONDS
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError as e:
            if winapi.error_code(e) not in _BUSY or os.path.isdir(dst) or clock() >= deadline:
                raise
        sleep(RETRY_STEP_SECONDS)


def rename(
    src: PathLike, dst: PathLike, *, clock: Clock = time.monotonic, sleep: Sleep = time.sleep
) -> None:
    """`os.rename` 과 같되 누가 쥐고 있으면(WinError 5 · 32) 2 초까지 다시 한다. 막 푼 폴더를 백신이
    잡고 있는 때를 위한 것이다. `dst` 가 이미 있으면 기다리지 않고 바로 그 오류다."""
    deadline = clock() + RETRY_SECONDS
    while True:
        try:
            os.rename(src, dst)
            return
        except PermissionError as e:
            if (
                winapi.error_code(e) not in _BUSY
                or os.path.lexists(dst)
                or clock() >= deadline  # mutcheck: win-follow-rename-once
            ):
                raise
        sleep(RETRY_STEP_SECONDS)


def remove_tree(
    path: PathLike, *, clock: Clock = time.monotonic, sleep: Sleep = time.sleep
) -> bool:
    """폴더를 지운다. 다 지워졌으면(처음부터 없었어도) 참, 남았거나 볼 수 없으면 거짓이다. 예외를
    내지 않는다.

    읽기 전용은 풀고 지운다. 막히면 2 초까지 다시 하고, 2 초를 세는 것은 다시 하는 시간이다 — 큰
    폴더의 첫 훑기는 끝까지 하고 시계는 그 뒤에 돈다. 정션과 심링크는 링크만 지우고 가리키는 곳은
    건드리지 않는다."""
    deadline = None
    while not _gone(path):
        if is_reparse(path):
            _remove_link(path)
        elif sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=_remove_read_only)
        else:
            shutil.rmtree(path, onerror=_remove_read_only)
        if _gone(path):
            break
        if deadline is None:
            deadline = clock() + RETRY_SECONDS
        elif clock() >= deadline:
            return False
        sleep(RETRY_STEP_SECONDS)
    return True


def _gone(path: PathLike) -> bool:
    """그 이름이 없는가. `os.path.lexists` 와 달리 볼 수 없는 것은 없는 것이 아니다."""
    try:
        os.lstat(path)
    except (FileNotFoundError, ValueError):  # ValueError 는 파일 이름이 될 수 없는 글자다
        return True
    except OSError:
        pass
    return False


def _remove_link(path: PathLike) -> None:
    for remove in (os.unlink, os.rmdir):  # 폴더 링크를 어느 쪽이 지우는지는 종류마다 다르다
        _remove_read_only(remove, path)


def _remove_read_only(function: Callable[..., Any], path: PathLike, _info: Any = None) -> None:
    """막힌 것 하나: 읽기 전용을 풀고 지운다. 남은 것은 다음 훑기가 본다.

    Windows 의 `os.chmod` 는 정션이든 심링크든 링크 자신을 고친다(3.12 에서 잼). 읽기 전용인
    링크도 풀어야 지워진다. POSIX 에서는 가리키는 곳을 고치므로 링크에 부르지 않는다."""
    if function not in (os.unlink, os.rmdir):
        return  # 폴더를 못 열었다 — 여기서 부르면 fd 나 빈칸을 지우려 든다
    with contextlib.suppress(OSError):
        if winapi.IS_WINDOWS or not os.path.islink(path):
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
        function(path)


def is_reparse(path: PathLike) -> bool:
    """다른 곳을 가리키는 이름(정션 · 심링크)인가. 참이면 그 안으로 들어가지 않는다.

    정션은 `os.path.islink` 가 거짓이라 `os.walk` 가 안으로 들어간다(M5b). 클라우드에만 있는 파일도
    재분석 지점이지만 다른 곳을 가리키지 않으므로 거짓이다. 볼 수 없는 경로는 참이다. `collect.py`
    와 `client.py` 가 이것을 부르고 macOS 시험은 이것을 바꿔 끼운다(§4.5)."""
    try:
        found = os.lstat(path)
    except OSError:
        return True
    if stat.S_ISLNK(found.st_mode):
        return True
    if not getattr(found, "st_file_attributes", 0) & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
        return False
    tag = getattr(found, "st_reparse_tag", 0)
    return tag == 0 or bool(tag & 0x20000000)  # 다른 이름을 대신한다는 비트(name surrogate)


def opened_inside(fd: int, root: PathLike) -> bool:
    """연 파일이 정말 `root` 폴더 안에 있는가. 알 수 없으면 거짓이다.

    Windows 에는 `dir_fd` 가 없어 검사와 열기 사이에 폴더가 정션으로 바뀔 수 있다. 연 뒤에 핸들의
    진짜 경로를 보면 그 시간차가 없다(§4.5)."""
    try:
        path = os.path.normcase(winapi.final_path(fd))
        base = os.path.normcase(os.path.realpath(root, strict=True))
    except (OSError, ValueError):
        return False
    return path.startswith(base.rstrip("\\/") + os.sep)


# ── 비공개 파일 ──────────────────────────────────────────────────────────────


def create_private(path: PathLike) -> int:
    """나 · SYSTEM · Administrators 만 여는 새 파일의 fd(읽기 · 쓰기, 바이트 그대로).

    첫 바이트를 쓰기 전부터 비공개다. 이미 있으면 `FileExistsError` — 있던 파일의 접근 목록을
    믿지 않는다."""
    return winapi.create_file(path, winrules.private_sddl(winapi.user_sid()))


def write_private(
    path: PathLike, data: bytes, *, clock: Clock = time.monotonic, sleep: Sleep = time.sleep
) -> None:
    """비공개 파일에 쓴다: 곁의 비공개 임시 파일에 쓰고 fsync 한 뒤 `replace`.

    읽는 쪽은 옛 내용이나 새 내용만 본다. 실패하면 임시 파일을 지우고 그 오류를 올린다."""
    target = Path(path)
    tmp = target.with_name(f".{target.name}.{secrets.token_hex(4)}")
    fd = create_private(tmp)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        replace(tmp, target, clock=clock, sleep=sleep)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def make_private_folder(path: PathLike) -> None:
    """비공개 폴더를 만든다. 안에 새로 만드는 파일이 그 접근 목록을 물려받는다. 이미 있으면
    `FileExistsError` — 부르는 쪽이 `private_problem` 으로 본다."""
    winapi.make_folder(path, winrules.private_sddl(winapi.user_sid(), folder=True))


def private_problem(target: PathLike | int) -> str | None:
    """비공개면 None, 아니면 까닭 한 줄(영어, 경로는 없다). `target` 은 경로나 열린 fd 다.

    접근 목록을 못 읽거나 해석하지 못해도 문제다(PLAN 「fail-open 금지」). 읽을 파일이면 먼저 열고
    그 fd 로 보는 쪽이 검사한 파일과 읽은 파일이 같다."""
    return _problem(target, _openers, "other accounts can open it or own it: ")


def owned_by_me(path: PathLike) -> bool:
    """그 파일이나 폴더의 소유자가 이 프로세스의 계정인가. 소유자를 읽을 수 없거나 해석하지 못하면
    거짓이다. POSIX 의 `st_uid == os.getuid()` 에 해당한다(Windows 의 `st_uid` 는 늘 0, F10)."""
    try:
        owner = winrules.parse_sddl(winapi.read_sddl(path)).owner
        me = winapi.user_sid()
    except (OSError, ValueError):
        return False
    with contextlib.suppress(OSError):  # 소유자도 줄임말(`BA`)로 적힐 수 있다
        owner = winapi.full_sid(owner)
    return owner == me


def replace_problem(path: PathLike) -> str | None:
    """남이 이 폴더나 그 안의 이름을 바꿔치울 수 있으면 그 까닭, 아니면 None. 읽기만 되는 것은
    괜찮다. 접근 목록을 못 읽으면 문제다."""
    return _problem(path, winrules.replacers, "other accounts can replace it: ")


def _problem(target: PathLike | int, judge: Judge, said: str) -> str | None:
    try:
        people = _others(target, judge)
    except (OSError, ValueError) as e:
        code = winapi.error_code(e) if isinstance(e, OSError) else 0
        return "its access list cannot be read" + (f" (WinError {code})" if code else "")
    return said + ", ".join(people) if people else None


def private_fix(path: PathLike) -> str:
    """사용자가 칠 `icacls` 한 줄: 나만 남기고 물려받기를 끊는다(M7). POSIX 의 `chmod 600` 이다.

    소유자가 남이면 이 줄로는 고쳐지지 않는다. 내 SID 를 못 읽으면 소유자(OWNER RIGHTS)를 남긴다.
    오류 안내를 만드는 중에 부르므로 그때도 예외를 내지 않는다."""
    rights = "(OI)(CI)F" if os.path.isdir(path) else "F"
    people = ["S-1-5-32-545", "S-1-1-0", "S-1-5-11"]  # Users · Everyone · Authenticated Users
    me = "S-1-3-4"  # OWNER RIGHTS
    with contextlib.suppress(OSError, ValueError):
        me = winapi.user_sid()
        people += [who for who in _others(path, _openers) if who.startswith("S-1-")]
    remove = " ".join(f'"*{who}"' for who in dict.fromkeys(people))
    grant = f'"*{me}:{rights}"'
    return f'icacls "{os.fspath(path)}" /inheritance:r /grant:r {grant} /remove:g {remove}'


def _openers(text: str, me: str) -> tuple[str, ...]:
    return winrules.strangers(winrules.parse_sddl(text), me)


def _others(target: PathLike | int, judge: Judge) -> tuple[str, ...]:
    """`judge` 가 접근 목록에서 고른 주체들의 SID. 줄임말은 풀어서 견준다 — 내 계정도
    줄임말(`LA`)로 적힐 수 있다. 풀지 못한 줄임말은 그대로 남는다."""
    me = winapi.user_sid()
    out = []
    for who in judge(winapi.read_sddl(target), me):
        with contextlib.suppress(OSError):
            who = winapi.full_sid(who)
        if who != me:
            out.append(who)
    return tuple(dict.fromkeys(out))


# ── 잠금 ────────────────────────────────────────────────────────────────────


def try_lock(path: PathLike) -> int | None:
    """잠가 본다. 잠그면 fd(`unlock` 에 준다), 누가 쥐고 있거나 판정할 수 없으면 None.

    `remote_worker.try_lock` 의 `flock` 과 같은 뜻이다. 파일이 없으면 만들고 폴더는 만들지 않는다.
    잠금 파일은 비워 둔다. 돌려주는 fd 의 위치는 0 이다."""
    try:
        return _lock(path)
    except OSError:
        return None


def lock_state(path: PathLike) -> tuple[str, int | None]:
    """잠가 보고 셋 중 하나를 돌려준다: `("mine", fd)` 잠갔다(`unlock` 에 준다) · `("held", None)`
    다른 핸들이 쥐고 있다 · `("unknown", None)` 열 수 없거나 판정할 수 없다. `leave_marker` 의
    알리미 잠금이 쥠과 모름을 가른다."""
    state, fd, _ = lock_attempt(path)
    return state, fd


def lock_attempt(path: PathLike) -> tuple[str, int | None, OSError | None]:
    """`lock_state` 와 같되 모를 때의 `OSError` 도 준다(오류 이름을 적는 쪽이 쓴다)."""
    try:
        fd = _lock(path)
    except OSError as e:
        return "unknown", None, e
    if fd is None:
        return "held", None, None
    return "mine", fd, None


def wait_lock(
    path: PathLike,
    seconds: float | None = None,
    *,
    clock: Clock = time.monotonic,
    sleep: Sleep = time.sleep,
) -> int:
    """잠길 때까지 다시 해 본다. `seconds` 안에 못 잠그면 `TimeoutError`, None 이면 끝없이
    기다린다. 열지 못하는 파일은 바로 `OSError` 다.

    `msvcrt` 의 기다리는 잠금은 9 초쯤 뒤에 포기해서 쓰지 않는다(M3a)."""
    deadline = None if seconds is None else clock() + seconds
    while True:
        fd = _lock(path)
        if fd is not None:
            return fd
        if deadline is not None and clock() >= deadline:
            raise TimeoutError("the lock is held by another process")
        sleep(RETRY_STEP_SECONDS)


def _lock(path: PathLike) -> int | None:
    """한 번 잠가 본다. 쥔 쪽이 있으면 None, 그 밖의 실패는 `OSError`."""
    import msvcrt

    fd = winapi.open_shared(path)
    try:
        # `msvcrt.locking` 은 지금 위치부터 잠근다 — 데이터 밖의 자리로 갔다가 0 으로 돌아온다
        os.lseek(fd, LOCK_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
        os.lseek(fd, 0, os.SEEK_SET)
    except OSError as e:
        os.close(fd)
        if e.errno in (errno.EACCES, errno.EDEADLK):
            return None
        raise
    except BaseException:
        os.close(fd)
        raise
    return fd


def unlock(fd: int) -> None:
    """잠금을 풀고 닫는다. 프로세스가 끝나면 커널이 같은 일을 한다."""
    import msvcrt

    try:
        with contextlib.suppress(OSError):
            os.lseek(fd, LOCK_OFFSET, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
    finally:
        os.close(fd)
