"""Windows 에서 자기를 다시 실행하기: 앞단과 자식 (docs/m5y-workplan.md §4.11, 결정 477).

POSIX 는 `os.execve` 로 같은 PID 를 이어 간다. Windows 의 `os.execve` 는 부모를 바로 끝내고 종료
코드도 잃으므로(M13) 이 모듈의 `execve` 를 그 자리에 쓴다. 인자는 같고, 성공하면 돌아오지 않는다.

- **앞단.** 설치본 프로세스가 `execve` 를 부르면 앞단이 된다: 자식을 띄우고, 끝날 때까지 기다리고,
  그 종료 코드로 끝난다. 자식은 앞단만 쥔 Job Object 안에 있어서 앞단이 어떻게 죽든 커널이 자식과
  그 자손을 끝낸다. 콘솔의 Ctrl-C 와 Ctrl-Break 는 앞단이 무시하고 자식이 받는다.
- **자식.** 앞단이 띄운 프로세스가 `execve` 를 부르면 새 프로세스를 띄우지 않고 물려받은 파이프에
  다음에 띄울 것을 쓰고 끝난다. 앞단이 그것을 띄운다. 그래서 몇 번을 갈아타도 프로세스는 둘이다.

파이프로 가는 것은 JSON `{"v": 1, "argv": […], "env": {…}}` 다. 앞단은 설치본이라 오래 안 바뀌고
자식은 서버를 따라 새 버전이 되므로 **`v` 1 의 꼴은 바꾸지 않는다.** 환경에는 토큰이 들어 있을 수
있어 디스크, 인자, 로그에 쓰지 않는다.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from typing import Any, NoReturn

from . import winapi, winproc

#: 자식이 물려받은 파이프의 핸들 번호. 자식이 시작하자마자 지운다
ENV_HANDLE = "RCM_HOP_HANDLE"
VERSION = 1
#: 자식이 끝난 뒤 남은 자손과 파이프를 정리하는 데 주는 초
END_SECONDS = 5.0

Order = tuple[list[str], dict[str, str]]

#: 이 프로세스를 앞단이 띄웠나
_child = False
#: 앞단으로 쓰는 파이프의 핸들. 한 번 쓰면 없다
_pipe: int | None = None


# ── 자식 ────────────────────────────────────────────────────────────────────


def adopt() -> None:
    """앞단이 물려준 파이프를 챙긴다. `cli` 가 다른 일을 하기 전에 부른다.

    변수를 환경에서 지우고 핸들을 더 물려주지 않게 한다 — 잡이 그 파이프에 쓰면 앞단이 그것을 띄울
    것으로 읽는다. 앞단이 띄운 프로세스가 아니면 아무 일도 하지 않는다."""
    global _child, _pipe
    text = os.environ.pop(ENV_HANDLE, None)  # mutcheck: win-hop-handle-left-in-env
    if text is None or not winapi.IS_WINDOWS:
        return
    _child = True
    with contextlib.suppress(OSError, ValueError, OverflowError):
        handle = int(text)
        os.set_handle_inheritable(handle, False)  # type: ignore[attr-defined]
        _pipe = handle


def is_child() -> bool:
    """앞단이 띄운 프로세스인가. 참이면 스스로 앞단이 되지 않는다."""
    return _child


def _hand_over(argv: Sequence[str], env: Mapping[str, str]) -> None:
    """다음에 띄울 것을 앞단에 넘긴다. 다 쓰지 못하면 `OSError`."""
    global _pipe
    handle, _pipe = _pipe, None
    if handle is None:
        raise OSError(errno.EBADF, "the process that started this one cannot be reached")
    # 짝이 없는 대리 문자가 든 환경 값도 `\\uXXXX` 로 그대로 건너간다
    _write(handle, json.dumps({"v": VERSION, "argv": [*argv], "env": {**env}}).encode("ascii"))


def _write(handle: int, data: bytes) -> None:
    import msvcrt

    fd = msvcrt.open_osfhandle(handle, os.O_WRONLY)  # type: ignore[attr-defined]
    with os.fdopen(fd, "wb") as pipe:
        pipe.write(data)


# ── 앞단 ────────────────────────────────────────────────────────────────────


def execve(exe: str, argv: Sequence[str], env: Mapping[str, str]) -> NoReturn:
    """`os.execve` 의 Windows 짝. 못 띄우거나 못 넘기면 `OSError` 이고 이 프로세스가 이어 간다."""
    argv = [exe, *argv[1:]]
    if _child:
        _hand_over(argv, env)
        os._exit(0)
    code = _front(argv, dict(env))
    with contextlib.suppress(OSError, ValueError, AttributeError):
        sys.stderr.flush()
    # `os._exit` 는 부호 있는 32 비트를 받는다: 3221225477 은 -1073741819 로 넘겨야 그대로 나온다
    os._exit(code - (1 << 32) if code >= 1 << 31 else code)


def _front(argv: list[str], env: dict[str, str]) -> int:
    """자식을 띄우고, 자식이 넘긴 것을 이어 띄우고, 마지막 자식의 종료 코드를 돌려준다."""
    before = {n: signal.signal(n, signal.SIG_IGN) for n in _console_signals()}
    try:
        child = _Child(argv, env)
    except BaseException:
        for number, handler in before.items():
            signal.signal(number, handler)
        raise
    while True:
        code, said = child.finish()
        if said == b"":
            return code
        if said is None:
            _say(
                "cannot restart: "
                "could not see the last process of rcm end and read what it asked for"
            )
            return code or 1
        try:
            order = _read_order(said)
        except ValueError:
            _say("cannot restart: the last process of rcm ended before it said what to start")
            return code or 1
        if order is None:
            _say("cannot restart: the installed rcm does not understand the running version")
            return code or 1
        try:
            child = _Child(*order)
        except (OSError, ValueError) as e:  # 설치본은 워커로 이어지지 않는다
            _say(f"cannot restart: {getattr(e, 'strerror', None) or type(e).__name__}")
            return 1


def _console_signals() -> set[int]:
    """Ctrl-C 와 Ctrl-Break. 무시는 이 프로세스만의 일이고 자식이 물려받지 않는다."""
    return {signal.SIGINT, getattr(signal, "SIGBREAK", signal.SIGINT)}


def _say(text: str) -> None:
    with contextlib.suppress(OSError, ValueError, AttributeError):
        sys.stderr.write(f"rcm: {text}\n")


def _read_order(said: bytes) -> Order | None:
    """자식이 넘긴 것. 모르는 `v` 이거나 꼴이 다르면 None, 쓰다 끊겼으면 `ValueError`."""
    doc = json.loads(said)
    known = isinstance(doc, dict) and doc.get("v") == VERSION
    if not known:
        return None
    argv, env = doc.get("argv"), doc.get("env")
    if not isinstance(argv, list) or not argv or not isinstance(env, dict):
        return None
    if not all(isinstance(text, str) for text in (*argv, *env.values())):
        return None
    return argv, env


class _Child:
    """앞단이 띄운 프로세스 하나와 그것이 쓰는 파이프."""

    def __init__(self, argv: Sequence[str], env: Mapping[str, str]) -> None:
        import msvcrt

        self._said: bytes | None = None
        reading, writing = os.pipe()
        try:
            handle = msvcrt.get_osfhandle(writing)  # type: ignore[attr-defined]
            os.set_handle_inheritable(handle, True)  # type: ignore[attr-defined]
            self._tree = _spawn(argv, {**env, ENV_HANDLE: str(handle)}, handle)
        except BaseException:
            os.close(reading)
            raise
        finally:
            os.close(writing)  # 자식이 끝나면 읽기가 끝나게
        self._reader = threading.Thread(
            target=self._read, args=(reading,), name="rcm-hop", daemon=True
        )
        self._reader.start()

    def _read(self, fd: int) -> None:
        with contextlib.suppress(OSError), os.fdopen(fd, "rb") as pipe:
            self._said = pipe.read()

    def finish(self) -> tuple[int, bytes | None]:
        """끝날 때까지 기다린다. (종료 코드, 파이프에 쓴 것). 남은 자손을 다 끝내지 못했거나
        파이프를 끝까지 못 읽었으면 쓴 것이 None 이다 — 그때는 다음 자식을 띄우면 안 된다."""
        with self._tree as tree:
            code = tree.proc.wait()
            tree.terminate()
            empty = tree.wait_empty(END_SECONDS)
        self._reader.join(END_SECONDS)
        said = None if self._reader.is_alive() else self._said
        seen = empty or said == b""  # mutcheck: win-next-child-beside-the-last
        return code, said if seen else None


def _spawn(argv: Sequence[str], env: Mapping[str, str], handle: int) -> winproc.Tree:
    """`winproc.spawn` 과 같되 새 프로세스 그룹을 만들지 않는다.

    새 그룹의 프로세스는 Ctrl-C 를 받지 못한다. 앞단의 자식은 사람이 친 Ctrl-C 를 받아야 하고,
    앞단의 그룹에 보낸 Ctrl-Break 도 받아야 한다."""
    startup = subprocess.STARTUPINFO(lpAttributeList={"handle_list": [handle]})  # type: ignore
    job = winapi.create_job()
    try:
        winapi.set_kill_on_close(job)
        proc = subprocess.Popen(
            argv,
            env=env,
            creationflags=winapi.CREATE_SUSPENDED,
            startupinfo=startup,
            stdin=_inherited(0),
            stdout=_inherited(1),
            stderr=_inherited(2),
        )
        try:
            winapi.assign_process(job, proc.pid)
            winapi.resume_process(proc.pid)
        except BaseException:
            winproc._discard(proc)
            raise
    except BaseException:
        with contextlib.suppress(OSError):
            winapi.close_handle(job)
        raise
    return winproc.Tree(proc, job)


def _inherited(fd: int) -> Any:
    """자식에게 그대로 줄 표준 입출력. 이 프로세스에 없으면 `DEVNULL`."""
    import msvcrt

    try:
        return fd if msvcrt.get_osfhandle(fd) >= 0 else subprocess.DEVNULL  # type: ignore
    except OSError:
        return subprocess.DEVNULL
