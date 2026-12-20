"""Windows 의 부팅 작업이 띄우는 지킴이 (docs/m5y-workplan.md §4.8, 결정 468 · 475).

작업 스케줄러는 `pythonw -m remote_ci_monitor.worker_keeper --config <절대 경로>` 를 띄운다.
코디네이터 역할의 작업은 `--role serve` 를 더해 같은 지킴이가 `rcm serve` 를 지킨다(M17 §4.5,
WM41). 이 문서에서 「워커」는 지키는 프로그램이다 — `--role serve` 면 서버다.
지킴이는 워커를 숨은 콘솔로 띄우고(잡에 Ctrl-Break 를 보내려면 콘솔이 있어야 한다), 워커의 출력을
로그에 옮기고, 워커가 죽으면 다시 띄운다. 워커와 그 자식은 모두 지킴이의 Job Object 안에 있어서
`schtasks /End` 로 지킴이가 끝나면 커널이 나머지도 끝낸다.

- **종료 0 은 다시 띄우지 않는다.** 사람이 멈춘 것이다. 지킴이도 0 으로 끝난다.
- **0 이 아니면 10 초 뒤 다시 띄운다.** 60 초를 못 채운 실패가 이어지면 기다림을 두 배로 늘리고
  300 초에서 멈춘다. 한 번이라도 60 초를 채우면 10 초로 돌아간다.
- **`USERPROFILE` 이 비어 있으면 채운다.** 프로필 폴더를 모르면 로그를 쓸 곳도 없으므로 워커를
  띄우지 않고 종료 1 이다. 작업 스케줄러의 마지막 결과에 1 이 남는다.

로그는 `~/.local/share/rcm-worker/worker.log` 이고 10 MB 에서 `worker.log.1` 로 넘긴다. Windows 의
새 배치에서는 `%LOCALAPPDATA%` 아래 `rcm/logs/worker.log` 다(`paths.keeper_log`). 서버 역할은 같은
폴더의 `server.log` 에 쓴다 — 한 계정에서 서버와 워커 작업을 둘 돌려도 로그가 섞이지 않는다.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import IO, Any

from . import paths, winapi, winproc
from .core import setup as core
from .core import winrules

FIRST_WAIT = 10.0
LONGEST_WAIT = 300.0
#: 이만큼 돈 워커는 제대로 뜬 것이다 — 기다림이 처음으로 돌아간다
SETTLED = 60.0
LOG_LIMIT = 10_000_000
#: 지킴이가 지키는 것 — `worker` 는 `rcm worker`, `serve` 는 `rcm serve`
ROLES = ("worker", "serve")
SERVER_LOG = "server.log"
#: 워커가 끝난 뒤 남은 출력을 기다리는 초. 트리를 끝낸 뒤라 파이프는 곧 닫힌다
DRAIN_SECONDS = 5.0


class Log:
    """크기를 지키는 로그. 쓰지 못해도 예외를 내지 않는다 — 로그 때문에 워커가 멈추면 안 된다."""

    def __init__(self, path: Path, *, limit: int = LOG_LIMIT) -> None:
        self.path, self.limit = path, limit
        self._file: IO[bytes] | None = None
        self._size = 0
        self._lock = threading.Lock()

    def write(self, data: bytes) -> None:
        with self._lock:
            try:
                self._open()
                if self._size and self._size + len(data) > self.limit:
                    self._next()
                assert self._file is not None
                self._file.write(data)
                self._size += len(data)
            except OSError:
                self._close()

    def say(self, text: str) -> None:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        self.write(f"{stamp} keeper: {text}\n".encode("utf-8", "replace"))

    def close(self) -> None:
        with self._lock:
            self._close()

    def _open(self) -> None:
        if self._file is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(self.path, "ab", buffering=0)  # noqa: SIM115 — 계속 열어 둔다
            self._size = os.fstat(self._file.fileno()).st_size

    def _next(self) -> None:
        """옛 파일 하나를 남기고 새 파일로 넘긴다. 누가 열고 있어 못 넘기면 이어 쓴다."""
        self._close()
        with contextlib.suppress(OSError):
            os.replace(self.path, self.path.with_name(self.path.name + ".1"))
        self._open()

    def _close(self) -> None:
        if self._file is not None:
            with contextlib.suppress(OSError):
                self._file.close()
            self._file = None


def _worker_env(
    environ: Mapping[str, str], profile_dir: Callable[[], str]
) -> tuple[dict[str, str], str]:
    """(워커의 환경, 프로필 폴더). 프로필을 모르면 `OSError`."""
    env = dict(environ)
    env["PYTHONUNBUFFERED"] = "1"  # 로그가 워커보다 늦지 않게
    profile = winrules.env_get(env, "USERPROFILE")
    if not profile:
        profile = profile_dir()
        if not profile:
            raise OSError("this account has no profile folder")
        env = {name: value for name, value in env.items() if name.upper() != "USERPROFILE"}
        env["USERPROFILE"] = profile  # mutcheck: win-keeper-home-not-filled
    return env, profile


def _run_worker(argv: list[str], env: dict[str, str], spawn: Callable[..., Any], log: Log) -> int:
    """워커 하나를 띄워 끝날 때까지 기다린다. 띄우지 못하면 `OSError`."""
    tree = spawn(
        argv,
        creationflags=winapi.CREATE_NO_WINDOW,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
    )
    stdout = tree.proc.stdout

    def copy() -> None:
        # 로그에 못 써도 끝까지 읽는다 — 파이프가 차면 워커가 멈춘다
        with contextlib.suppress(OSError, ValueError):
            while data := stdout.read(65536):
                log.write(data)

    reader = threading.Thread(target=copy, name="rcm-worker-log", daemon=True)
    try:
        reader.start()
        return tree.proc.wait()
    finally:
        # 워커가 남긴 프로세스가 파이프를 쥐고 있으면 읽기가 끝나지 않는다 — 먼저 끝낸다
        tree.terminate()
        tree.close()
        reader.join(DRAIN_SECONDS)
        if not reader.is_alive():
            stdout.close()


def _say_moving() -> None:
    """옮기는 중 줄을 stderr 에 찍는다. 창 없는 `pythonw` 는 stderr 가 없을 수 있다."""
    try:
        print(paths.MOVING_LINE, file=sys.stderr, flush=True)
    except (OSError, ValueError, AttributeError):
        pass


def run(
    config: str,
    *,
    role: str = "worker",
    environ: Mapping[str, str] | None = None,
    spawn: Callable[..., Any] = winproc.spawn,
    profile_dir: Callable[[], str] = winapi.user_profile_dir,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    python: str | None = None,
    standby: bool = False,
) -> int:
    """워커(`role="serve"` 면 서버)가 종료 0 으로 끝날 때까지 지킨다.

    `standby` 는 메인 교체가 미리 등록해 둔 대기 작업이다: 설정 파일이 없으면 아무것도 띄우지 않고
    0 으로 끝난다(부팅마다 실패를 되풀이하지 않는다). 교체가 설정을 놓은 뒤 이 작업을 `/Run` 하면
    그때부터는 보통 지킴이와 같다."""
    if role not in ROLES:
        raise ValueError(f"the role {role!r} is not one of {', '.join(ROLES)}")
    if standby and not Path(config).is_file():  # mutcheck: win-standby-keeper-starts-without-config
        return 0
    name = "server" if role == "serve" else "worker"
    source = os.environ if environ is None else environ
    try:
        env, profile = _worker_env(source, profile_dir)
        place = paths.logs_dir(environ=source, home=Path(profile))
        log = Log(place / (SERVER_LOG if role == "serve" else paths.KEEPER_LOG))
    except paths.Moving:
        _say_moving()  # 옮기는 중이면 설치기가 끝내 줄 때까지 뜨지 않는다
        return 1
    except OSError:
        return 1  # 로그를 쓸 곳을 모른다
    argv = [python or core.console_python(sys.executable), "-m", "remote_ci_monitor.cli"]
    argv += [role, "--config", config]
    wait = FIRST_WAIT
    try:
        while True:
            began = clock()
            log.say(f"starting the {name}")
            try:
                code: int | None = _run_worker(argv, env, spawn, log)
            except OSError as e:
                code = None
                log.say(f"could not start the {name} ({e.strerror or type(e).__name__})")
            else:
                log.say(f"{name} exited with {code}")
            if code == 0:  # mutcheck: win-keeper-restarts-exit-0
                return 0
            settled = clock() - began >= SETTLED
            if settled:
                wait = FIRST_WAIT
            log.say(f"starting it again in {wait:.0f} s")
            sleep(wait)
            if not settled and role != "serve":  # 서버는 10초 고정 — 늘리는 것은 워커뿐이다(WM41)
                wait = min(wait * 2, LONGEST_WAIT)
    finally:
        log.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m remote_ci_monitor.worker_keeper",
        description="Start the rcm worker and start it again when it dies (Windows boot task).",
        allow_abbrev=False,
    )
    p.add_argument("--config", required=True, help="absolute path of worker.toml or server.toml")
    p.add_argument(
        "--role",
        choices=ROLES,
        default="worker",
        help="what to keep running: the worker (default) or the server (`rcm serve`)",
    )
    p.add_argument(
        "--standby",
        action="store_true",
        help="a task registered ahead of a coordinator handover: do nothing while the config is "
        "missing",
    )
    args = p.parse_args(argv)
    if args.standby:
        return run(args.config, role=args.role, standby=True)
    return run(args.config, role=args.role)


if __name__ == "__main__":
    sys.exit(main())
