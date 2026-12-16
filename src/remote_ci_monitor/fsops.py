"""서버가 파일을 바꾸고 지우는 자리의 한 길목 (docs/m14-workplan.md §4.1 · F17 · 결정 715).

POSIX 는 `os.replace` · `os.rename` · `shutil.rmtree` · `Path.unlink` 그대로다 — 한 줄도 다르지
않다. Windows 는 누가 읽는 중인 파일을 바꾸거나 지울 수 없으므로(WinError 5 · 32) `winfiles` 가
2 초까지 다시 해 본다. 서버는 코디네이터라서 잡의 프로세스나 백신이 막 놓은 폴더를 자주 건드린다.

시험이 시간을 밀 수 있게 시계와 쉼은 이 모듈의 `CLOCK` · `SLEEP` 로 읽는다.
"""

from __future__ import annotations

import errno
import os
import shutil
import time
from pathlib import Path

from . import winapi, winfiles

PathLike = str | os.PathLike[str]

#: 시험이 바꿔 끼운다 — 진짜 sleep 없이 시간을 민다
CLOCK = time.monotonic
SLEEP = time.sleep


def _clock() -> float:
    return CLOCK()


def _sleep(seconds: float) -> None:
    SLEEP(seconds)


def replace(src: PathLike, dst: PathLike) -> None:
    """`os.replace`. Windows 는 막히면 2 초까지 다시 하고, 그래도 막히면 그 오류를 올린다."""
    if winapi.IS_WINDOWS:
        winfiles.replace(src, dst, clock=_clock, sleep=_sleep)
    else:
        os.replace(src, dst)


def rename(src: PathLike, dst: PathLike) -> None:
    """`os.rename`. Windows 는 막히면 2 초까지 다시 한다."""
    if winapi.IS_WINDOWS:
        winfiles.rename(src, dst, clock=_clock, sleep=_sleep)
    else:
        os.rename(src, dst)


def unlink(path: PathLike, *, missing_ok: bool = False) -> None:
    """`Path.unlink`. Windows 는 누가 쥐고 있으면(WinError 5 · 32) 2 초까지 다시 한다. 그래도
    막히면 그 오류를 올린다. 폴더는 쥔 것이 아니라 종류가 틀려 막힌 것이니 다시 하지 않고 바로
    실패한다(옛 호출과 같다)."""
    if not winapi.IS_WINDOWS:
        Path(path).unlink(missing_ok=missing_ok)
        return
    deadline = _clock() + winfiles.RETRY_SECONDS
    while True:
        try:
            Path(path).unlink(missing_ok=missing_ok)
            return
        except PermissionError as e:
            if (
                winapi.error_code(e) not in winfiles._BUSY
                or _clock() >= deadline
                or os.path.isdir(path)
            ):
                raise
        _sleep(winfiles.RETRY_STEP_SECONDS)


def rmtree(path: PathLike, *, ignore_errors: bool = False) -> None:
    """`shutil.rmtree`. Windows 는 `winfiles.remove_tree` 가 읽기 전용을 풀고 2 초까지 다시 한다.
    남으면 `ignore_errors` 일 때는 말없이 두고(다음 청소가 지운다), 아니면 `OSError` 다. 없는
    폴더는 POSIX 처럼 `FileNotFoundError` 다."""
    if not winapi.IS_WINDOWS:
        shutil.rmtree(path, ignore_errors=ignore_errors)
        return
    if not os.path.lexists(path):
        if ignore_errors:
            return
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), os.fspath(path))
    gone = winfiles.remove_tree(path, clock=_clock, sleep=_sleep)
    if not gone and not ignore_errors:
        raise PermissionError(errno.EACCES, "could not remove it", os.fspath(path))
