"""설정 잠금 `<worker.toml>.lock` (M10 §13 3 ~ 5 행).

`worker.toml` 을 쓰거나 지우는 쪽과 워커 데이터의 이름들을 옮기는 쪽이 같은 잠금을 쥔다. 주인이
바뀌는 순간(`worker.toml` 을 쓰는 순간)이 하나가 되게 하려는 것이다.

- 파일은 `worker.toml` 과 같은 폴더의 `<이름>.lock` 이다. 0600 이고 비어 있고 **지우지 않는다**
  (지우면 기다리던 쪽과 새로 여는 쪽이 다른 파일을 잠근다).
- 설정이 심볼릭 링크면 링크 옆의 잠금과 대상 옆의 잠금을 이 차례로 둘 다 쥔다.
- 누구든 시한 없이 기다린다. 처음과 1분마다 한 줄을 쓴다. 멈춤 신호에는 기다림을 멈춘다.
- 쥔 프로세스가 죽으면 운영체제가 놓는다.
- 쥔 직후 옮기다 만 `.worker.toml.rcm-left-<hex 32자>` 가 있으면 먼저 정리한다(마무리가 설정을
  옆 이름으로 옮긴 뒤 죽은 경우, 9 행).
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from remote_ci_monitor import fsops, winapi, winfiles

try:
    import fcntl
except ImportError:  # Windows — 잠금은 `winfiles` 가 한다(docs/m14-workplan.md §4.2)
    fcntl = None  # type: ignore[assignment]

#: 폴더에 쓸 권한이 없어 잠금 파일을 만들 수 없을 때 — 그 폴더에는 rcm 의 다른 쪽도 쓸 수 없다
_NO_RIGHTS = (errno.EACCES, errno.EPERM, errno.EROFS)
POLL_SECONDS = 0.2
SAY_EVERY_SECONDS = 60.0


class CannotLock(Exception):
    """잠금을 쥘 수 없다 — `errname` 은 errno 이름."""

    def __init__(self, path: Path, errname: str) -> None:
        super().__init__(f"cannot lock {path} ({errname})")
        self.path = path
        self.errname = errname


class Interrupted(Exception):
    """잠금을 기다리다 멈춤 신호를 받았다."""


def lock_path(config: Path) -> Path:
    """`worker.toml` 옆 `<이름>.lock`."""
    return config.with_name(config.name + ".lock")


def _paths(config: Path) -> list[Path]:
    """쥘 잠금들 — 링크 옆의 것, 그다음 대상 옆의 것(링크가 아니면 하나)."""
    first = lock_path(config)
    try:
        if config.is_symlink():
            target = Path(os.path.realpath(config))
            second = lock_path(target)
            if second != first:
                return [first, second]
    except OSError:
        pass
    return [first]


def aside_pattern(config: Path) -> re.Pattern[str]:
    return re.compile(r"^\." + re.escape(config.name) + r"\.rcm-left-[0-9a-f]{32}$")


def _recover_aside(config: Path) -> None:
    """옮기다 만 설정을 정리한다 — `worker.toml` 이 없으면 되돌려 놓고 있으면 남은 것을 지운다."""
    folder = config.parent
    pattern = aside_pattern(config)
    try:
        names = sorted(n for n in os.listdir(folder) if pattern.match(n))
    except OSError:
        return
    for name in names:
        aside = folder / name
        try:
            if aside.is_symlink() or not aside.is_file():
                continue
            if os.path.lexists(config):
                fsops.unlink(aside)
            else:
                try:
                    # 되돌려 놓는다. 그 사이 생겼으면 그것을 둔다
                    os.link(aside, config, follow_symlinks=False)
                except FileExistsError:
                    pass
                fsops.unlink(aside)
        except OSError:
            continue


def _take_one(
    path: Path,
    *,
    say: Callable[[str], None],
    stop: Callable[[], bool],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
    config: Path,
) -> int | None:
    """잠금 파일 하나를 쥐고 fd 를 돌려준다. 권한이 없어 만들 수 없으면 None(잠금 없이)."""
    if winapi.IS_WINDOWS:
        return _take_one_windows(
            path, say=say, stop=stop, sleep=sleep, monotonic=monotonic, config=config
        )
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as e:
        if e.errno in _NO_RIGHTS:
            return None
        raise CannotLock(path, errno.errorcode.get(e.errno or 0, "EIO")) from e
    began = monotonic()
    said = -1
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fd
            except OSError as e:
                if e.errno not in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
                    raise CannotLock(path, errno.errorcode.get(e.errno or 0, "EIO")) from e
            if stop():
                raise Interrupted()
            minutes = int((monotonic() - began) // SAY_EVERY_SECONDS)
            if minutes != said:
                said = minutes
                say(f"waiting for another rcm process that is changing {config}")
            sleep(POLL_SECONDS)
    except BaseException:
        os.close(fd)
        raise


def _errname(error: OSError | None) -> str:
    return errno.errorcode.get(getattr(error, "errno", 0) or 0, "EIO")


def _take_one_windows(
    path: Path,
    *,
    say: Callable[[str], None],
    stop: Callable[[], bool],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
    config: Path,
) -> int | None:
    """Windows 의 `_take_one`: `winfiles` 의 잠금(데이터 밖 한 바이트)이고 기다림은 같은 규칙이다.
    열 수 없는 잠금 파일은 잠금 없이 계속하지 않고 `CannotLock` 이다(WM5)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise CannotLock(path, _errname(e)) from e
    began = monotonic()
    said = -1
    while True:
        state, fd, error = winfiles.lock_attempt(path)
        if fd is not None:
            return fd
        if state == "unknown":
            # mutcheck: win-lock-falls-back-to-no-lock
            raise CannotLock(path, _errname(error)) from error
        if stop():
            raise Interrupted()
        minutes = int((monotonic() - began) // SAY_EVERY_SECONDS)
        if minutes != said:
            said = minutes
            say(f"waiting for another rcm process that is changing {config}")
        sleep(POLL_SECONDS)


@contextlib.contextmanager
def hold(
    config: Path,
    *,
    say: Callable[[str], None] = lambda line: None,
    stop: Callable[[], bool] = lambda: False,
    required: bool = True,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> Iterator[None]:
    """설정 잠금을 쥔다. `required` 가 거짓이면 쥘 수 없을 때(13 행 (2)) 한 줄을 쓰고 잠금 없이
    계속한다(`rcm setup` · `rcm init worker`). 참이면 `CannotLock` 을 낸다(치우기)."""
    fds: list[int] = []
    try:
        try:
            for path in _paths(config):
                fd = _take_one(
                    path, say=say, stop=stop, sleep=sleep, monotonic=monotonic, config=config
                )
                if fd is not None:
                    fds.append(fd)
        except CannotLock as e:
            if required:
                raise
            say(f"cannot lock {e.path} ({e.errname}) — rcm goes on without the lock")
        _recover_aside(config)
        yield
    finally:
        for fd in reversed(fds):
            if winapi.IS_WINDOWS:
                winfiles.unlock(fd)  # 풀고 닫는다
                continue
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
