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
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import IO, Any

from . import paths, winapi, winfiles, winproc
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


#: 대기 작업(`--standby`)을 켜는 표시 — 상태 폴더의 `standby-active-<역할>`. 메인 교체가 `/Run` 하기
#: 직전에 쓰고, 되돌릴 때와 그 역할을 떠날 때 지운다(M17 PR8 R4)
ACTIVE_PREFIX = "standby-active-"


def activation_file(
    role: str, *, environ: Mapping[str, str] | None = None, home: Path | None = None
) -> Path:
    """`role`(`worker` · `serve`)의 활성 표시 경로. 상태 폴더를 옮기는 중이면 `paths.Moving`."""
    if role not in ROLES:
        raise ValueError(f"the role {role!r} is not one of {', '.join(ROLES)}")
    name = ACTIVE_PREFIX + role
    return paths.state_dir(environ=environ, home=home, xdg=False, name=name) / name


#: 그 역할을 떠났다는 표시 — 상태 폴더의 `standby-left-<역할>`. 새 메인이 된 컴퓨터의 옛 워커 작업이
#: 부팅 때 다시 워커로 뜨지 않게 한다(R1). 이 표시는 **역할이 바뀔 때만** 거둔다 — 설치가 그 역할을
#: 새로 쓰거나(`clear_left`) 교체가 그 역할을 켤 때(`activate`)다. 설정 파일의 시각이 바뀐 것은
#: 역할의 바뀜이 아니고, 표시를 읽지 못하면 떠난 것으로 본다(X4)
LEFT_PREFIX = "standby-left-"


def _left_file(
    role: str, *, environ: Mapping[str, str] | None = None, home: Path | None = None
) -> Path:
    if role not in ROLES:
        raise ValueError(f"the role {role!r} is not one of {', '.join(ROLES)}")
    name = LEFT_PREFIX + role
    return paths.state_dir(environ=environ, home=home, xdg=False, name=name) / name


def _write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if winapi.IS_WINDOWS:
        winfiles.write_private(path, data)
        return
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def mark_left(
    role: str,
    config: str | Path,
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> None:
    """떠났다는 표시만 쓴다 — 활성 표시는 건드리지 않는다. 쓰지 못하면 `OSError`."""
    doc = json.dumps({"config": str(config)})
    _write_private(_left_file(role, environ=environ, home=home), doc.encode("utf-8"))


def leave(
    role: str,
    config: str | Path,
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> None:
    """이 컴퓨터가 `role` 을 떠났다 — 지킴이(보통이든 대기든)가 지금의 `config` 로는 더 띄우지
    않는다. 활성 표시도 지운다. 쓰지 못하면 `OSError`."""
    mark_left(role, config, environ=environ, home=home)
    deactivate(role, environ=environ, home=home)


def left_snapshot(
    role: str, *, environ: Mapping[str, str] | None = None, home: Path | None = None
) -> bytes | None:
    """떠났다는 표시 파일의 지금 내용 — 없으면 None. 읽지 못하면 `OSError`."""
    try:
        return _left_file(role, environ=environ, home=home).read_bytes()
    except FileNotFoundError:
        return None


def restore_left(
    role: str,
    raw: bytes | None,
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> None:
    """`left_snapshot` 이 읽어 둔 대로 표시를 되돌린다 — 없었으면 지운다. 쓰지 못하면 `OSError`."""
    path = _left_file(role, environ=environ, home=home)
    if raw is None:
        path.unlink(missing_ok=True)
    else:
        _write_private(path, raw)


def left_mark_path(
    role: str, *, environ: Mapping[str, str] | None = None, home: Path | None = None
) -> Path:
    """떠났다는 표시 파일의 자리 — 손으로 지워야 할 때 안내에 싣는다."""
    return _left_file(role, environ=environ, home=home)


def clear_left(
    role: str,
    *,
    config: str | Path | None = None,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> None:
    """설치가 이 역할을 새로 쓴다 — 떠났다는 표시를 거둔다. `config` 를 주면 읽을 수 있는 표시가
    **그 설정**의 것일 때만 거둔다 — 다른 설정을 위해 쓴 표시는 그 설정의 옛 작업을 계속 막아야
    한다(G3). 읽지 못하는 · 꼴을 모르는 표시는 거둔다. 없으면 조용하고, 지우지 못하면 `OSError`."""
    path = _left_file(role, environ=environ, home=home)
    if config is not None:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            doc = None
        # mutcheck: win-left-mark-cleared-for-another-config
        if isinstance(doc, dict) and isinstance(doc.get("config"), str):
            if not _same_config(doc["config"], str(config)):
                return
    path.unlink(missing_ok=True)


def is_left(
    role: str,
    config: str | Path,
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> bool:
    """이 컴퓨터가 `config` 의 역할을 떠났나. 표시가 없으면(그 폴더가 없거나 폴더가 아닌 것도 같다)
    아니다. 표시가 있는데 읽지 못하거나 꼴을 모르겠으면 떠난 것으로 본다 — 모르면 띄우지 않는다.
    설정 파일의 시각은 보지 않는다(X4)."""
    try:
        text = _left_file(role, environ=environ, home=home).read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return False  # 표시도 그 폴더도 없다 — 상태 폴더가 폴더가 될 수 없는 자리(`.local` 이 파일)
    except (OSError, ValueError, paths.Moving):
        return True  # mutcheck: win-unreadable-left-mark-is-not-left
    try:
        doc = json.loads(text)
    except ValueError:
        return True
    if not isinstance(doc, dict) or not isinstance(doc.get("config"), str):
        return True
    return _same_config(doc["config"], str(config))


def _same_config(a: str, b: str) -> bool:
    def fold(text: str) -> str:
        return os.path.normcase(os.path.normpath(text))

    return fold(a) == fold(b)


def activate(
    role: str,
    config: str | Path,
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> None:
    """대기 작업이 `config` 로 뜨도록 켠다 — 이 계정만 여는 파일에 설정 경로를 적는다. 쓰지 못하면
    `OSError`."""
    _write_private(activation_file(role, environ=environ, home=home), str(config).encode("utf-8"))
    with contextlib.suppress(OSError):  # 다시 그 역할이 된다 — 이 설정의 낡은 떠남 표시를 거둔다
        clear_left(role, config=config, environ=environ, home=home)


def deactivate(
    role: str, *, environ: Mapping[str, str] | None = None, home: Path | None = None
) -> None:
    """활성 표시를 지운다 — 없으면 조용하고, 지우지 못하면 `OSError`."""
    activation_file(role, environ=environ, home=home).unlink(missing_ok=True)


def is_active(
    role: str,
    config: str | Path,
    *,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> bool:
    """`config` 로 켜져 있나. 읽지 못하거나 다른 설정이면 아니다 — 모르면 띄우지 않는다."""
    try:
        text = activation_file(role, environ=environ, home=home).read_text(encoding="utf-8")
    except (OSError, ValueError, paths.Moving):
        return False
    return _same_config(text.strip(), str(config))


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

    `standby` 는 메인 교체가 미리 등록해 둔 대기 작업이다: 설정 파일이 없거나 교체가 켜지
    않았으면(같은 계정의 활성 표시 `standby-active-<역할>` 이 이 설정을 가리키지 않으면)
    아무것도 띄우지 않고 0 으로 끝난다 — 낡은 설정이 부팅 때 서버나 워커를 띄우지 못한다(R4).
    교체가 설정을 놓고 표시를 쓴 뒤 이 작업을 `/Run` 하면 그때부터는 보통 지킴이와 같다."""
    if role not in ROLES:
        raise ValueError(f"the role {role!r} is not one of {', '.join(ROLES)}")
    if standby and not Path(config).is_file():  # mutcheck: win-standby-keeper-starts-without-config
        return 0
    name = "server" if role == "serve" else "worker"
    source = os.environ if environ is None else environ
    try:
        env, profile = _worker_env(source, profile_dir)
        home = Path(profile)

        def off() -> str | None:
            """띄우면 안 되는 까닭 — 떠난 역할(R1), 켜지지 않은 대기 작업(R4). 둘 다면 떠난 쪽이
            까닭이다(G9). 띄우기 직전마다 다시 읽는다 — 재시도 사이에 꺼졌을 수 있다(X4)."""
            # mutcheck: win-left-worker-keeper-restarts
            if is_left(role, config, environ=source, home=home):
                return f"this computer left the {name} role"  # 새 메인이 된 컴퓨터의 옛 워커(R1)
            # mutcheck: win-standby-keeper-starts-without-activation
            if standby and not is_active(role, config, environ=source, home=home):
                return f"the {name} is not turned on"
            return None

        gone = off()
        if gone is not None:
            if is_left(role, config, environ=source, home=home):
                # 떠난 역할이라 뜨지 않는다 — 왜 아무것도 안 뜨는지 로그에 남긴다(M-c). 켜지지 않은
                # 대기 작업은 부팅마다 로그를 만들지 않으려고 조용히 끝난다
                place = paths.logs_dir(environ=source, home=home)
                said = Log(place / (SERVER_LOG if role == "serve" else paths.KEEPER_LOG))
                # mutcheck: win-keeper-silent-about-the-left-role
                said.say(
                    f"{gone} — not starting it (rcm setup writing the {name} role again turns "
                    "it back on)"
                )
                said.close()
            return 0
        place = paths.logs_dir(environ=source, home=home)
        log = Log(place / (SERVER_LOG if role == "serve" else paths.KEEPER_LOG))
    except paths.Moving:
        _say_moving()  # 옮기는 중이면 설치기가 끝내 줄 때까지 뜨지 않는다
        return 1
    except OSError:
        return 1  # 로그를 쓸 곳을 모른다
    argv = [python or core.console_python(sys.executable), "-m", "remote_ci_monitor.cli"]
    argv += [role, "--config", config]
    wait = FIRST_WAIT
    first = True
    try:
        while True:
            if not first:  # 기다리는 사이 꺼졌거나 떠났다면 다시 띄우지 않는다(X4)
                why = off()  # mutcheck: win-keeper-respawns-after-deactivation
                if why is not None:
                    log.say(f"{why} — not starting it again")
                    return 0
            first = False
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
