"""Windows 의 프로세스 트리와 프로세스 신원 (docs/m5y-workplan.md §4.2 · §4.3).

**트리.** Windows 에는 프로세스 그룹에 보내는 SIGKILL 이 없고, 부모가 끝난 손자는 부모 줄기로 찾을
수 없다. 그래서 명령을 Job Object 안에서 띄운다: `spawn` 이 멈춘 채 만들어 넣은 뒤에 재개하므로 그
명령이 띄우는 것은 콘솔에서 떼어 낸 손자까지 모두 들어간다. Job Object 의 핸들은 이 프로세스에만
있고 `KILL_ON_JOB_CLOSE` 가 켜져 있다. 이 프로세스가 어떻게 죽든 커널이 트리를 끝낸다.

**신원.** pid 는 다시 쓰이므로 프로세스는 pid 와 생성 시각으로 알아본다. 살았는지는 열어 보고
안다 — `os.kill(pid, 0)` 은 Windows 에서 답이 아니라 Ctrl-C 다(M1a).

잡 러너 · git · 프로브가 모두 이 모듈로 띄우고 끝낸다. 언제 공손히 멈추고 얼마나 기다리는지는
부르는 쪽이 정한다.
"""

from __future__ import annotations

import contextlib
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from . import winapi

#: `wait_empty` 가 수를 다시 읽는 간격(초)
POLL_SECONDS = 0.02
#: 띄우지 못한 프로세스를 끝낸 뒤 거두기를 기다리는 시간(초)
DISCARD_SECONDS = 5.0

ALIVE = "alive"
GONE = "gone"
UNKNOWN = "unknown"

# ── 트리 ────────────────────────────────────────────────────────────────────


class Tree:
    """`spawn` 이 띄운 명령과 그 자손 전부. 다 쓰면 `close` 하거나 `with` 로 쓴다.

    `proc` 은 리더의 `Popen` 이다: 출력 읽기와 `wait` · `returncode` 는 거기서 한다. 종료 코드는
    부호 없는 32 비트 값 그대로다. 메서드는 다른 스레드에서 불러도 되고 예외를 내지 않는다."""

    def __init__(self, proc: subprocess.Popen, job: int) -> None:
        self.proc = proc
        self.pid: int = proc.pid
        self._job: int | None = job  # 닫은 뒤에는 None — 닫은 핸들 번호는 다시 쓰인다
        self._closed = False  # 정말 닫혔나 — 그때만 커널이 트리를 끝냈다
        self._lock = threading.Lock()

    def __enter__(self) -> Tree:
        return self

    def __exit__(self, *exc: object) -> None:
        self.terminate()
        self.close()

    def ask_to_stop(self) -> bool:
        """공손한 멈춤: 트리에 Ctrl-Break 를 보낸다. 못 보냈으면 거짓이고 부르는 쪽이 바로
        `terminate` 한다(§4.2 3번).

        리더가 살아 있고 이 프로세스와 같은 콘솔에 있는지 먼저 본다. 콘솔 밖의 그룹 번호를 주면 API
        가 성공이라고 답하면서 이 프로세스에 보내기도 한다(Windows 11 에서 잼). **보기와 보내기는 한
        동작이 아니다.** 그 사이에 리더가 끝나거나 콘솔을 떠나면 참이어도 받은 프로세스가 없을 수
        있고, 이 프로세스가 받지 않는다는 보장도 없다. `Popen` 이 핸들을 쥐고 있어 그 pid 가 남의
        것이 되지는 않는다. 콘솔에서 떼어 낸 자손도 받지 못하므로 유예 뒤의 `terminate` 는 늘
        필요하다."""
        with self._lock:
            if self._job is None or self.proc.poll() is not None:
                return False
            try:
                if self.pid not in winapi.console_pids():
                    return False
                winapi.send_ctrl_break(self.pid)
            except OSError:
                return False
            return True

    def terminate(self, code: int = 1) -> bool:
        """트리 전체를 바로 끝낸다. 리더의 종료 코드는 `code` 가 된다. 끝내지 못했거나 끝났는지
        모르면 거짓."""
        with self._lock:
            if self._job is None:
                return self._closed  # 닫혔으면 커널이 끝냈다
            try:
                winapi.terminate_job(self._job, code)
            except OSError:
                return False
            return True

    def active(self) -> int | None:
        """살아 있는 프로세스 수. 못 읽거나 이미 닫았으면 None — 0 으로 세지 않는다."""
        with self._lock:
            if self._job is None:
                return None
            try:
                return winapi.job_active(self._job)
            except OSError:
                return None

    def wait_empty(
        self,
        seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> bool:
        """`seconds` 안에 트리가 비었으면 참. 수를 못 읽으면 비지 않은 것이다(§4.2 4번)."""
        deadline = clock() + seconds
        while self.active() != 0:
            if clock() >= deadline:
                return False
            sleep(POLL_SECONDS)
        return True

    def close(self) -> None:
        """핸들을 닫는다. **남은 프로세스는 커널이 끝낸다.** 여러 번 불러도 된다. 닫지 못했으면 그
        뒤의 `terminate` 가 거짓이다."""
        with self._lock:
            job, self._job = self._job, None
            if job is not None:
                with contextlib.suppress(OSError):
                    winapi.close_handle(job)
                    self._closed = True


def spawn(argv: Sequence[str], *, creationflags: int = 0, **popen: Any) -> Tree:
    """명령을 새 트리로 띄운다. 나머지 인자는 `subprocess.Popen` 에 그대로 간다.

    멈춘 채 만들어 Job Object 에 넣은 다음 재개한다. 넣거나 재개하지 못하면 그 프로세스를 끝내고
    오류를 올린다 — 추적하지 못하는 명령은 한 줄도 돌리지 않는다. 띄우지 못한 오류는 `Popen` 이 낸
    그대로다. `creationflags` 로 자기 콘솔을 주면(`CREATE_NO_WINDOW`) `ask_to_stop` 은 늘 거짓이다.
    """
    flags = winapi.CREATE_SUSPENDED | winapi.CREATE_NEW_PROCESS_GROUP | creationflags
    job = winapi.create_job()
    try:
        winapi.set_kill_on_close(job)  # mutcheck: win-job-without-kill-on-close
        proc = subprocess.Popen(argv, creationflags=flags, **popen)
        try:
            winapi.assign_process(job, proc.pid)  # mutcheck: win-unassigned-process-resumed
            winapi.resume_process(proc.pid)
        except BaseException:
            _discard(proc)
            raise
    except BaseException:
        with contextlib.suppress(OSError):
            winapi.close_handle(job)
        raise
    return Tree(proc, job)


def _discard(proc: subprocess.Popen) -> None:
    """돌아 본 적 없는 프로세스를 끝내고 파이프를 닫는다."""
    with contextlib.suppress(OSError):
        proc.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=DISCARD_SECONDS)
    for pipe in (proc.stdin, proc.stdout, proc.stderr):
        if pipe is not None:
            with contextlib.suppress(OSError):
                pipe.close()


# ── 신원 ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Process:
    """`look_up` 이 본 것. `state` 는 `ALIVE` · `GONE` · `UNKNOWN`, `start` 는 `win:<생성
    FILETIME>` 이고 산 프로세스의 시각을 읽었을 때만 있다."""

    state: str
    start: str | None


def look_up(pid: int) -> Process:
    """pid 의 프로세스를 본다. 아무것도 보내지 않는다(§4.3).

    접근 거부는 「있다」이고 시각은 모른다. 끝났는데 누가 핸들을 쥔 프로세스는 없는 것이다. 그 밖의
    오류는 `UNKNOWN` 이며 없는 것으로 세면 안 된다."""
    if not 0 < pid < 1 << 32:
        return Process(GONE, None)
    try:
        handle = winapi.open_process(pid)
    except OSError as e:
        code = winapi.error_code(e)
        if code == winapi.ERROR_INVALID_PARAMETER:
            return Process(GONE, None)
        return Process(ALIVE if code == winapi.ERROR_ACCESS_DENIED else UNKNOWN, None)
    try:
        try:
            if winapi.process_ended(handle):
                return Process(GONE, None)
        except OSError:
            return Process(UNKNOWN, None)
        try:
            return Process(ALIVE, f"win:{winapi.process_created(handle)}")
        except OSError:
            return Process(ALIVE, None)
    finally:
        with contextlib.suppress(OSError):
            winapi.close_handle(handle)


def process_start(pid: int) -> str | None:
    """산 프로세스의 신원 글자 `win:<생성 FILETIME>`. 없거나 못 읽으면 None."""
    return look_up(pid).start
