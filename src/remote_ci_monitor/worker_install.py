"""새 Windows 11 컴퓨터를 워커로 만드는 설치의 뒤 절반 (docs/m5y-workplan.md §4.12, 결정 481 ~ 486).

`examples/windows/rcm-native-worker.ps1` 이 Python 과 rcm 을 깐 뒤 그 venv 의 Python 으로
`python -I -m remote_ci_monitor.worker_install` 을 부른다. git, 짝짓기, 사용자 `Path` 의 `rcm`, 부팅
작업, 확인 순서로 간다.

무엇을 했는지 적어 두지 않는다. 단계마다 지금의 상태를 보고 모자란 것만 한다. 그래서 어디서 끊겨도
같은 것을 다시 실행하면 이어진다.

- **승격은 `schtasks.exe` 한 번이다(결정 475).** Python 과 rcm 은 관리자 권한으로 돌지 않는다.
  승격된 창에서 부르면 아무것도 만들지 않고 종료 2 다. 다른 계정의 프로필에 깔릴 수 있다.
- **종료 0 은 등록된 워커를 본 것이다(결정 485).** `rcm worker --check` 의 `worker state` 와 같은
  판정을 쓴다. 1 은 덜 됐고 다시 실행하면 이어진다. 2 는 이 컴퓨터나 이 창에서 안 된다.
- **도는 워커를 건드리지 않는다.** 설치본이 도는 중이거나 도는지 모르면 있는 파일을 바꾸지 않는다.
- **토큰과 `pair_secret` 을 찍지 않고 명령 줄에 싣지 않는다.** 짝짓기 코드도 인자로 넘기지 않는다.

바깥과 닿는 것은 모두 `World` 에 있다. 시험은 그것을 바꿔 끼워 어느 OS 에서나 순서와 판단을 본다.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import re
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from . import paths, setup, winapi, winfiles
from .config import ConfigError, WorkerConfig, load_worker_config, user_config_dir
from .core import doctor as dc
from .core import setup as core
from .core import winrules, wintools

LABEL = core.default_label(dc.ROLE_WORKER) or ""
#: 코디네이터 화면의 풀 칸은 `default` 로 열린다. 그대로 두면 남의 잡이 이 컴퓨터로 온다
DEFAULT_POOL = "windows"
#: 화면에서 다른 풀을 고르면 새 코드로 다시 한다
PAIR_TRIES = 5
REGISTERED_SECONDS = 60.0
REGISTERED_STEP = 2.0
LOG_LINES = 10
#: winget 이 이보다 오래 걸리면 멈춘 것으로 본다
PROGRAM_SECONDS = 1800
WINGET_GIT = (
    "install --id Git.Git --exact --scope user --source winget --silent --disable-interactivity "
    "--accept-package-agreements --accept-source-agreements"
)
#: `knock_client.show` 의 코드 줄: 코드, 이 컴퓨터의 이름, 화면의 표지
CODE_LINE = re.compile(r"code:\s+([A-Z0-9-]+)\s.*next to (.+) \S ([0-9a-f]{6})$")
#: 설정을 쓴 뒤의 줄. 그다음은 사람이 칠 등록 명령이고 이 설치가 대신 한다
SAVED_LINE = re.compile(r"paired with |saved ")
OTHER_POOL = "differs from the coordinator's pool"


GO_ON = "What was done so far stays. Run the same thing again; it goes on from here."


class Stop(Exception):
    """설치를 끝내는 까닭. `lines` 는 사람이 칠 줄이다."""

    def __init__(self, text: str, *lines: str, code: int = 1) -> None:
        super().__init__(text)
        self.lines, self.code = lines, code


# ── 바깥 세계 ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Process:
    """도는 프로세스 하나. 못 읽은 값은 None 이다."""

    pid: int
    parent: int
    path: str | None
    created: int | None


def _processes() -> list[Process]:
    found = []
    for pid, parent in winapi.process_parents().items():
        path = created = None
        with contextlib.suppress(OSError):
            handle = winapi.open_process(pid)
            try:
                created = winapi.process_created(handle)
                path = winapi.process_path(handle)
            finally:
                winapi.close_handle(handle)
        found.append(Process(pid, parent, path, created))
    return found


def _winget() -> str | None:
    """`%LOCALAPPDATA%` 아래 WindowsApps 의 `winget.exe` 하나만 본다. 없으면 None."""
    path = wintools.winget_path(os.environ)
    return path if path is not None and os.path.isfile(path) else None


def _registry() -> Any:
    import winreg

    return winreg


def _service_path() -> str:
    """부팅 작업이 볼 PATH. 이 창의 PATH 는 다르다(M19)."""
    from . import doctor

    return doctor.join_paths(*(path or "" for path in doctor.registry_paths()))


def _run(program: str, arguments: str) -> int | None:
    """프로그램을 이 창에서 돌린다. 띄우지 못하거나 끝나지 않으면 None."""
    try:
        return subprocess.run(
            f"{subprocess.list2cmdline([program])} {arguments}",
            stdin=subprocess.DEVNULL,
            timeout=PROGRAM_SECONDS,
            check=False,
        ).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def _task_xml(label: str) -> str | None:
    """등록된 작업의 XML. 못 읽으면 None.

    파이프로 받으면 콘솔 코드 페이지로 온다. 그 코드 페이지에 없는 글자가 계정 이름에 있으면
    깨지므로 숨은 콘솔을 UTF-8 로 바꾸고 묻는다. `label` 은 상수라 명령 줄에 그대로 넣는다."""
    try:
        system = winapi.system_folder()
        done = subprocess.run(
            f'"{system}\\cmd.exe" /d /s /c ""{system}\\chcp.com" 65001 >nul & '
            f'"{system}\\schtasks.exe" /Query /TN "{label}" /XML"',
            stdin=subprocess.DEVNULL,
            capture_output=True,
            creationflags=winapi.CREATE_NO_WINDOW,
            timeout=30,
            check=False,
        )
        return done.stdout.decode("utf-8") if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _rcm(
    python: str, argv: Sequence[str], answer: str | None, on_line: Callable[[str], None]
) -> int:
    """`rcm` 을 돌리며 나오는 줄을 넘긴다. `answer` 는 표준 입력으로 준다(짝짓기 코드)."""
    process = subprocess.Popen(
        # -I: 이 폴더의 파일이나 PYTHON* 환경 변수가 다른 코드를 들여오지 못한다
        [python, "-I", "-u", "-X", "utf8", "-m", "remote_ci_monitor.cli", *argv],
        stdin=subprocess.PIPE if answer is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    try:
        if process.stdin is not None:
            with contextlib.suppress(OSError):  # 읽기 전에 끝났다. 까닭은 출력에 있다
                process.stdin.write(f"{answer}\n")
                process.stdin.close()
        assert process.stdout is not None
        for line in process.stdout:
            on_line(line.rstrip())
        return process.wait()
    except KeyboardInterrupt:
        # Ctrl-C 는 같은 콘솔의 그쪽도 받았다. 토큰이 나갔을 수 있다는 줄을 마저 보인다
        with contextlib.suppress(subprocess.TimeoutExpired, KeyboardInterrupt):
            rest, _ = process.communicate(timeout=10)
            for line in (rest or "").splitlines():
                on_line(line)
        raise
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                with contextlib.suppress(OSError):
                    stream.close()


def _ask_code() -> str:
    """사람이 칠 짝짓기 코드. 화면에 되울리지 않는다."""
    if sys.stdin is not None and sys.stdin.isatty():
        return getpass.getpass("  pairing code (from rcm pair): ")
    return sys.stdin.readline() if sys.stdin is not None else ""


def _ask(question: str) -> str | None:
    """사람에게 묻는다. 물을 터미널이 없으면 None."""
    if sys.stdin is None or not sys.stdin.isatty():
        return None
    try:
        return input(f"  {question}")
    except EOFError:
        return ""


@contextlib.contextmanager
def _hold(path: Path) -> Iterator[tuple[bytes, str]]:
    """파일을 못 바꾸게 쥐고 (내용, 진짜 경로)를 준다. 경로에 정션이 있으면 그것은 쥔 채로도
    돌려놓을 수 있으므로, 쓸 쪽에는 정션을 푼 경로를 준다."""
    fd = winapi.open_held(path)
    try:
        with open(fd, "rb", closefd=False) as fh:
            data = fh.read(1 << 20)
        yield data, winapi.final_path(fd)
    finally:
        os.close(fd)


def _worker_state(cfg: WorkerConfig) -> Any:
    """`rcm worker --check` 의 `worker state` 행과 같은 판정."""
    from . import pair_state

    return pair_state.judge_now(cfg.data_path, cfg.pair_id or "")


def _hello(server: str, cfg: WorkerConfig) -> str:
    """그 주소의 서버가 이 워커와 짝지은 코디네이터인가(`client.pair_hello` 의 판정)."""
    from . import client
    from .core import pairing

    parsed = pairing.parse_pair_secret(cfg.pair_secret)
    return client.pair_hello(server, *parsed).verdict if parsed else "other"


def _token_rejected(cfg: WorkerConfig) -> bool:
    """코디네이터가 이 토큰을 거절했고 그 거절이 증명됐나. 답을 못 받은 것은 거절이 아니다."""
    from .client import ClientError, WorkerClient

    try:
        WorkerClient(cfg.server, cfg.token, pair_secret=cfg.pair_secret, pool=cfg.pool).whoami()
    except ClientError as e:
        return e.status == 401 and bool(e.reject_verified)
    return False


@dataclass
class World:
    """바깥 세계. 시험이 바꿔 끼운다."""

    windows: bool = winapi.IS_WINDOWS
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    home: Callable[[], Path] = Path.home
    out: TextIO = field(default_factory=lambda: sys.stdout)
    #: 설치 venv 의 `python.exe`
    python: str = sys.executable
    elevated: Callable[[], bool] = winapi.is_elevated
    #: 관리자 승인을 받아 프로그램 하나를 돌린다
    run_elevated: Callable[[str, str], int] = winapi.run_elevated
    system_folder: Callable[[], str] = winapi.system_folder
    sid: Callable[[], str] = winapi.user_sid
    account_sid: Callable[[str], str] = winapi.account_sid
    processes: Callable[[], list[Process]] = _processes
    service_path: Callable[[], str] = _service_path
    #: winget 의 절대 경로 — PATH 로 찾지 않는다(`wintools.winget_path`, WM109)
    winget: Callable[[], str | None] = lambda: _winget()
    run: Callable[[str, str], int | None] = _run
    rcm: Callable[..., int] = _rcm
    ask_code: Callable[[], str] = _ask_code
    ask: Callable[[str], str | None] = _ask
    discover: Callable[[], list[Any]] = setup._discover
    registry: Callable[[], Any] = _registry
    announce: Callable[[], None] = winapi.announce_environment
    task_there: Callable[[str], bool | None] = setup._task_registered
    task_xml: Callable[[str], str | None] = _task_xml
    hold: Callable[[Path], contextlib.AbstractContextManager[tuple[bytes, str]]] = _hold
    worker_state: Callable[[WorkerConfig], Any] = _worker_state
    hello: Callable[[str, WorkerConfig], str] = _hello
    token_rejected: Callable[[WorkerConfig], bool] = _token_rejected
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    #: 짝지은 뒤 도구 목록을 읽는다(§4.7 의 6)
    doctor: Callable[[str, Path], dict[str, Any] | None] = lambda python, config: _doctor(
        python, config
    )

    def say(self, text: str = "") -> None:
        self.out.write(f"{text}\n")
        self.out.flush()

    def info(self, text: str) -> None:
        self.say(f"  {text}")

    def step(self, text: str) -> None:
        self.say(f"\n== {text}")


# ── 도는 중인가 ──────────────────────────────────────────────────────────────


def running(folder: Path, world: World) -> list[Process] | None:
    """실행 파일이 `folder` 아래인 프로세스들. 이 설치와 그 조상은 뺀다. 모르면 None.

    조회가 안 되거나 자기 경로도 못 읽으면 모르는 것이다. 남의 경로 하나만 비면 그것은 넘긴다."""
    try:
        found = {p.pid: p for p in world.processes()}
    except OSError:
        return None
    me = found.get(os.getpid())
    if me is None or me.path is None:
        return None  # mutcheck: win-install-unknown-is-idle
    mine = {me.pid}
    child = me
    while (parent := found.get(child.parent)) is not None and parent.pid not in mine:
        # 부모가 끝난 뒤 그 번호를 다른 프로세스가 받았으면 자식보다 늦게 떴다
        if parent.created is None or child.created is None or parent.created > child.created:
            break
        mine.add(parent.pid)
        child = parent
    top = setup.real_path(folder)
    return [
        p
        for p in found.values()
        if p.pid not in mine
        and p.path is not None
        and core.same_or_inside(Path(p.path), top, fold_case=True)
    ]


# ── git ──────────────────────────────────────────────────────────────────────


def _has_git(world: World) -> bool:
    """워커가 git 을 찾을까. 워커는 이 창의 PATH 가 아니라 레지스트리의 PATH 를 본다."""
    places = winrules.tool_candidates("git", world.service_path(), None)
    return any(os.path.isfile(place) for place in places)


def find_git(world: World) -> None:
    """git 이 없으면 사용자 범위로 깐다. 안 돼도 계속한다. `git_ref` 프리셋만 못 돈다."""
    if _has_git(world):
        world.info("git is there")
        return
    world.info("installing Git for Windows for this account")
    winget = world.winget()
    if winget is not None:
        world.run(winget, WINGET_GIT)
    if _has_git(world):
        world.info("git is installed; a worker that runs already sees it after its next start")
    else:
        world.info("warning: there is no git, so presets with source git_ref cannot run here.")
        world.info("  Get it from https://git-scm.com/download/win and run this again.")


# ── 짝짓기 ───────────────────────────────────────────────────────────────────


def show_pairing(world: World, server: str | None, pool: str, code: str, name: str, mark: str):
    """`server` 는 사람이 준 주소다. 망에서 찾은 주소를 관리자 토큰을 넣을 곳으로 보이지 않는다.
    누구나 답할 수 있는 이름풀이에서 왔다."""
    line = "=" * 74
    if server:
        page = ("  1. Open this page:", "", f"         {server}/#/nearby")
    else:
        page = (
            "  1. Open the rcm page you already use, from your bookmark or by its usual",
            "     address, and choose the tab Nearby.",
        )
    for text in (
        "",
        line,
        "  CONNECT THIS COMPUTER. Do this in a browser, best on the coordinator.",
        line,
        "",
        *page,
        "",
        "  2. The page wants an ADMIN TOKEN, unless this browser already has one.",
        "     It is NOT on this screen. It is made on the coordinator, the computer",
        "     that runs the rcm server:",
        "",
        "         rcm token add <name> --admin",
        "",
        "  3. In the list, find this computer and press Connect:",
        "",
        f"         {name}   mark {mark}",
        "",
        '  4. A window opens. Its Pool box holds "default". Clear it and type:',
        "",
        f"         {pool}",
        "",
        '     With "default" left there, jobs of other projects could come to this',
        "     computer, so this installation refuses it.",
        "",
        "  5. In the same window, type this PAIRING CODE:",
        "",
        f"         {code}",
        "",
        "  The code is NOT a token. It works for this one connection.",
        line,
        "",
        "  Waiting for the connection, at most 60 minutes. Ctrl-C stops it.",
    ):
        world.say(text)


def _find_server(world: World) -> str | None:
    """같은 망에서 하나만 답하고 사람이 맞다고 하면 그 주소. 답이 하나가 아니면 None 이고
    `--knock` 이 망에 알린다."""
    world.info("looking for a coordinator on this network")
    found = world.discover()
    if len(found) != 1:
        what = "several coordinators answered" if found else "no coordinator answered"
        world.info(f"{what}; this computer will show up on the page of every coordinator here")
        world.info("  (or stop with Ctrl-C and give the address: -Server http://HOST:8787)")
        return None
    name, address = dc.clean_text(found[0].name, 64), dc.clean_text(found[0].address, 128)
    if address != found[0].address:  # mutcheck: win-install-odd-address-asked
        raise Stop(
            "the address that answered cannot be shown as it is, so it was not used",
            "Give your coordinator's address: -Server http://HOST:8787",
            code=2,
        )
    world.info("this answered, and anything on this network can answer:")
    world.info(f"  {name}   {address}")
    answer = world.ask("Is this your coordinator? [y/N] ")  # mutcheck: win-install-found-unasked
    if answer is None:
        why = "nobody can be asked here whether that is your coordinator"
    elif answer.strip().casefold() in ("y", "yes"):
        return found[0].address
    else:
        why = "that is not your coordinator, so this computer was not connected"
    raise Stop(why, "Give its address: -Server http://HOST:8787", code=2)


def connect(args: argparse.Namespace, world: World, config: Path, staged: Path) -> None:
    """`rcm setup` 으로 짝짓고 `worker.toml` 과 작업 XML 을 쓰게 한다."""
    server = args.server if args.server or args.pair else _find_server(world)
    pool = args.pool or DEFAULT_POOL
    argv = ["setup", "--role", "worker", "--yes", "--lanes", str(args.lanes or 1)]
    argv += ["--pair"] if args.pair else ["--knock", "--pool", pool]
    if args.pair and args.pool:
        argv += ["--pool", args.pool]
    if server:
        argv += ["--server", server]
    if staged.exists():  # 설정 없이 남은 작업 파일. 같은 내용으로 다시 쓴다
        argv += ["--force", "service"]
    for _ in range(1 if args.pair else PAIR_TRIES):
        answer = world.ask_code().strip() if args.pair else None
        if answer == "":
            raise Stop("no pairing code was typed")
        seen: deque[str] = deque(maxlen=1)
        saved = False

        def on_line(line: str, seen: deque[str] = seen) -> None:
            nonlocal saved
            code = CODE_LINE.match(line)
            if code:
                show_pairing(world, args.server, pool, code[1], code[2], code[3])
            elif line and not saved and not line.startswith(("this machine:", "waiting for a ")):
                saved = SAVED_LINE.match(line) is not None
                seen.append(line)
                world.info(line)

        code = world.rcm(world.python, argv, answer, on_line)
        last = seen[0] if seen else f"rcm ended with {code}"
        if code == 0:
            if config.is_file():
                return
            raise Stop(
                "connected, but not as a worker; choose the role worker in the window of the page"
            )
        if OTHER_POOL not in last or args.pair:
            raise Stop(f"this computer was not connected: {last}")
        world.say()
        world.info("Another pool was chosen on the page. Nothing was connected. First press Cancel")
        world.info("  where the page still waits. Here is a new code:")
    raise Stop(f"this computer was not paired for the pool {pool}; nothing was written")


def _again(world: World, staged: Path, server: str) -> tuple[str, ...]:
    """새로 짝짓는 줄. 설치는 있는 설정을 스스로 덮지 않는다."""
    rcm = core.powershell_quote(str(Path(world.python).with_name("rcm.exe")))
    where = f" --server {server}" if server.startswith("http") else ""
    force = "--force config" + (" --force service" if staged.exists() else "")
    return (
        "To pair this computer anew, type this in PowerShell and run the installation again:",
        f"  & {rcm} setup --role worker --knock{where} {force}",
        "The old token stays valid on its coordinator until it is revoked there.",
    )


def load(config: Path) -> WorkerConfig:
    """워커가 읽을 대로 읽는다. 부팅 작업은 이 창의 환경 변수를 보지 않는다."""
    try:
        return load_worker_config(config, environ={})
    except ConfigError as e:
        raise Stop(f"{e}") from None


def check_pairing(args: argparse.Namespace, world: World, config: Path, staged: Path) -> None:
    """있는 `worker.toml` 이 이 코디네이터와 짝지은 것인가. 바꾸지 않는다."""
    cfg = load(config)
    if not cfg.pair_secret or not cfg.token:
        raise Stop(f"{config} is there, but not paired", *_again(world, staged, cfg.server))
    server = args.server
    if server and server != cfg.server:
        verdict = world.hello(server, cfg)
        if verdict == "mismatch":
            raise Stop(
                f"this worker belongs to {cfg.server}, not to {server}; nothing was changed",
                *_again(world, staged, server),
            )
        if verdict != "ok":
            world.info(f"note: cannot tell whether {server} is the coordinator at {cfg.server}")
    if world.worker_state(cfg).state != "ok" and not cfg.wants_discovery:
        verdict = world.hello(cfg.server, cfg)
        if verdict == "mismatch":
            raise Stop(
                f"the server at {cfg.server} is not the coordinator this computer is paired with",
                *_again(world, staged, cfg.server),
            )
        if verdict == "ok" and world.token_rejected(cfg):
            raise Stop(
                "the coordinator rejected the token of this computer (revoked or replaced)",
                *_again(world, staged, cfg.server),
            )
        if verdict != "ok":
            world.info(f"note: {cfg.server} gives no proof now; the worker keeps trying")
    world.info(f"this computer is paired with {cfg.server}, pool {cfg.pool}, lanes {cfg.lanes}")
    for name, given, have in (("Lanes", args.lanes, cfg.lanes), ("Pool", args.pool, cfg.pool)):
        if given is not None and given != have:
            world.info(f"note: -{name} {given} was not applied; {config} says {have} and was kept.")
            world.info("  Change it there by hand, then end and start the worker.")


# ── `rcm` 을 어디서나 ────────────────────────────────────────────────────────


def put_rcm(world: World, root: Path) -> None:
    """`bin` 에 `rcm.exe` 하나를 둔다(결정 483). venv 의 `Scripts` 는 남의 `python` 을 가린다."""
    source, target = Path(world.python).with_name("rcm.exe"), root / "bin" / "rcm.exe"
    data = source.read_bytes()
    if target.exists():
        if target.read_bytes() == data:
            return
        if running(root / "venv", world) != []:
            world.info(f"note: rcm is running (or that is unknown), so {target} was kept")
            return
    target.parent.mkdir(parents=True, exist_ok=True)
    fresh = target.with_name("rcm.exe.new")
    fresh.write_bytes(data)
    winfiles.replace(fresh, target)


def add_to_path(world: World, folder: Path) -> bool:
    """사용자 `Path` 끝에 더한다. 있는 항목은 글자 그대로 둔다(M17). 더했으면 참."""
    reg = world.registry()
    access = reg.KEY_QUERY_VALUE | reg.KEY_SET_VALUE
    with reg.OpenKey(reg.HKEY_CURRENT_USER, "Environment", 0, access) as key:
        try:
            value, kind = reg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            value, kind = "", reg.REG_EXPAND_SZ
        if kind not in (reg.REG_SZ, reg.REG_EXPAND_SZ) or not isinstance(value, str):
            raise OSError("the Path of this account is not text")

        def plain(entry: str) -> str:
            return reg.ExpandEnvironmentStrings(entry.strip().strip('"')).rstrip("\\").casefold()

        if plain(str(folder)) in (plain(entry) for entry in value.split(";")):
            return False
        joined = f"{value.rstrip(';')};{folder}" if value.strip(";") else str(folder)
        # mutcheck: win-install-path-expanded
        reg.SetValueEx(key, "Path", 0, reg.REG_EXPAND_SZ, joined)
    with contextlib.suppress(OSError):
        world.announce()
    return True


def offer_rcm(world: World, root: Path) -> None:
    """새 터미널에서 `rcm` 을 칠 수 있게 한다. 안 돼도 계속한다."""
    try:
        put_rcm(world, root)
        if add_to_path(world, root / "bin"):
            world.info("rcm can be typed in terminals opened from now on")
        else:
            world.info("rcm is on the Path of this account")
    except OSError as e:
        world.info(f"warning: rcm could not be put on the Path ({e.strerror or e}); the worker")
        world.info("  does not need it")


# ── 부팅 작업 ────────────────────────────────────────────────────────────────


def _same_account(user: str, sid: str, world: World) -> bool:
    if not user.upper().startswith("S-1-"):
        try:
            user = world.account_sid(user)
        except OSError:
            return False
    return user.casefold() == sid.casefold()


def difference(found: core.TaskFacts, wanted: core.TaskFacts, world: World) -> list[str]:
    """두 작업의 다른 점. `wanted.user` 는 SID 이고 스케줄러는 이름으로 답할 수 있다."""
    words = []
    if not _same_account(found.user, wanted.user, world):
        words.append("account")
    if found.run_level.casefold() != wanted.run_level.casefold():
        words.append("rights")
    line = [(f.command.strip(), *(a.strip() for a in f.arguments)) for f in (found, wanted)]
    if [w.casefold() for w in line[0]] != [w.casefold() for w in line[1]]:
        words.append("program")
    return words


def _facts(xml: bytes | str | None) -> core.TaskFacts | None:
    try:
        return core.task_facts(xml) if xml is not None else None
    except ValueError:
        return None


def write_task(world: World, wanted: core.TaskFacts, staged: Path) -> bytes:
    """등록할 XML 을 두고 그 글을 준다. 있는 파일은 글자까지 같을 때만 쓰고 다르면 치운다. 몇
    값만 견주면 명령이나 트리거가 하나 더 든 파일이 통과한다."""
    data = core.task_xml(
        command=wanted.command, arguments=wanted.arguments, user=wanted.user, label=LABEL
    )
    staged.parent.mkdir(parents=True, exist_ok=True)
    if staged.exists():
        if staged.read_bytes() == data:
            return data
        aside = staged.with_name(f"{staged.name}.old")
        winfiles.replace(staged, aside)
        world.info(f"{staged.name} was not what this installation writes; it is now {aside}")
    staged.write_bytes(data)
    return data


def register(world: World, staged: Path, data: bytes, by_hand: str) -> None:
    """관리자 승인을 받아 작업을 등록한다. 승인 창이 떠 있는 사이에 같은 계정의 프로그램이 XML 을
    바꾸면 승인한 사람이 관리자 작업을 등록하게 된다. 그래서 파일을 쥐고, 쥔 것을 읽어 이 설치가
    쓴 글과 견준 뒤, 승격된 프로그램이 끝날 때까지 놓지 않는다."""
    changed = "so nothing was registered and no administrator rights were asked for"
    try:
        with world.hold(staged) as (found, place):
            if found != data:  # mutcheck: win-install-xml-unchecked
                raise Stop(f"{staged} was changed by another program, {changed}")
            world.info("Windows now asks for administrator rights, once. They only register the")
            world.info("  task that starts the worker with Windows. The worker runs without them.")
            create = ("/Create", "/TN", LABEL, "/XML", place)
            _elevate(world, create, "the task is not registered", by_hand)
    except OSError as e:
        raise Stop(f"{staged} cannot be held ({e.strerror or e}), {changed}") from None


def _elevate(world: World, arguments: Sequence[str], what: str, by_hand: str) -> None:
    """`schtasks.exe` 하나를 승격해 부른다. 이 설치에서 승격하는 곳은 여기뿐이다."""
    lines = (
        "Type this in an administrator's PowerShell, then run the installation again:",
        by_hand,
    )
    program = str(Path(world.system_folder()) / "schtasks.exe")
    try:
        code = world.run_elevated(program, subprocess.list2cmdline(arguments))
    except OSError as e:
        if winapi.error_code(e) == winapi.ERROR_CANCELLED:
            raise Stop(f"the administrator rights were refused, so {what}", *lines) from None
        raise Stop(f"{what} ({e.strerror or e})", *lines) from None
    if code != 0:
        raise Stop(f"{what} (schtasks ended with {code})", *lines)


def _refuse_task(why: str, staged: Path) -> Stop:
    """다른 작업은 덮지 않는다. 끝내고 지우는 것은 사람이 한다."""
    task = core.task_lines(LABEL, staged)
    return Stop(
        why,
        "If you do not need that task, type these in an administrator's PowerShell, then run the",
        "installation again (the first line ends the worker and its jobs):",
        f"  {task['end']}",
        f"  {task['delete']}",
    )


def keep_running(world: World, cfg: WorkerConfig, config: Path, staged: Path, venv: Path) -> None:
    """부팅 작업을 등록하고 되읽는다. 맞는 작업이 이미 있으면 건너뛴다."""
    pythonw = Path(world.python).with_name("pythonw.exe")
    if not pythonw.is_file():
        raise Stop(f"{pythonw} is missing, and the task starts the worker with it")
    wanted = core.TaskFacts(
        user=world.sid(),
        logon="S4U",
        run_level="LeastPrivilege",
        command=str(pythonw),
        arguments=tuple(core.keeper_arguments(config)),
    )
    task = core.task_lines(LABEL, staged)
    alive = world.worker_state(cfg).state == "ok"
    there = world.task_there(LABEL)
    # mutcheck: win-install-registers-again
    if there is False:
        if alive:
            # 같은 토큰의 둘째 워커가 뜨면 서버가 첫째를 밀어내고 그 잡이 끊긴다
            raise Stop(
                "a worker already runs on this computer, but not from the task that starts with "
                "Windows",
                "End it with Ctrl-C in its terminal, then run the installation again.",
            )
        try:
            data = write_task(world, wanted, staged)
        except ValueError as e:
            raise Stop(f"the task that starts with Windows cannot be written: {e}") from None
        register(world, staged, data, f"  {task['register']}")
    found = _facts(world.task_xml(LABEL))
    if found is None:
        raise Stop(
            f"the task {LABEL} cannot be read back, so nobody knows what it starts",
            "Look at it in an administrator's PowerShell:",
            f"  {task['status']}",
        )
    words = difference(found, wanted, world)  # mutcheck: win-install-task-not-read-back
    if words:
        raise _refuse_task(
            f"the registered task {LABEL} is not the one this installation writes "
            f"(different: {', '.join(words)})",
            staged,
        )
    if there is False:
        world.info("the task is registered and reads back as written")
        return
    world.info("the task that starts with Windows is there")
    if not alive and running(venv, world) == []:
        # 사람이 작업을 끝내고 다시 실행했다. 등록은 이미 돼 있어서 저절로 뜨지 않는다
        world.info("the worker does not run; starting the task")
        program = str(Path(world.system_folder()) / "schtasks.exe")
        if world.run(program, subprocess.list2cmdline(["/Run", "/TN", LABEL])) != 0:
            world.info("Windows asks for administrator rights to start it")
            start = ("/Run", "/TN", LABEL)
            _elevate(world, start, "the task was not started", f"  {task['start']}")


# ── 확인 ─────────────────────────────────────────────────────────────────────


def _log_tail(path: Path) -> list[str]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 16384))
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return ["  (there is no such file yet)"]
    return [f"  | {dc.clean_text(line, 300)}" for line in text.splitlines()[-LOG_LINES:]]


def wait_registered(world: World, cfg: WorkerConfig) -> None:
    """워커가 코디네이터에 등록된 것을 볼 때까지 기다린다. 못 보면 됐다고 하지 않는다."""
    world.info("waiting for the worker to register with the coordinator")
    deadline = world.clock() + REGISTERED_SECONDS
    while (state := world.worker_state(cfg)).state != "ok":
        if world.clock() >= deadline:
            # mutcheck: win-install-unregistered-is-ready
            log = paths.keeper_log(environ=world.environ, home=world.home())
            raise Stop(
                f"the worker did not register within {REGISTERED_SECONDS:.0f} seconds: "
                f"{state.text}",
                f"Its log is {log}. The last lines:",
                *_log_tail(log),
            )
        world.sleep(REGISTERED_STEP)
    world.info(state.text)


def clear_left_mark(world: World, config: Path) -> None:
    """이 컴퓨터가 워커 역할을 다시 맡았다 — 떠났다는 표시를 거둔다. 못 지우면 지킴이가 워커를
    띄우지 않으니 알린다(M-c)."""
    from . import worker_keeper

    try:
        worker_keeper.clear_left("worker", config=config, environ=world.environ, home=world.home())
    except (OSError, paths.Moving) as e:
        world.info(
            "the mark that this computer left the worker role could not be removed "
            f"({type(e).__name__}: {getattr(e, 'strerror', None) or e}) — the keeper will not "
            "start the worker until that file is deleted"
        )


def install(args: argparse.Namespace, world: World) -> None:
    root = world.environ.get("LOCALAPPDATA", "")
    if not os.path.isabs(root):
        raise Stop("LOCALAPPDATA is not set for this account")
    folder = Path(root) / "Programs" / "rcm"
    config = user_config_dir("worker.toml") / "worker.toml"
    staged = core.staged_service_dir(config) / core.service_file_name(LABEL, core.TASK)

    world.step("Git")
    find_git(world)
    world.step("Pairing")
    # mutcheck: win-install-pairs-again
    if os.path.lexists(config):
        check_pairing(args, world, config, staged)
    else:
        connect(args, world, config, staged)
    clear_left_mark(world, config)  # mutcheck: win-install-keeps-the-left-mark
    cfg = load(config)
    world.step("The rcm command")
    offer_rcm(world, folder)
    world.step("Starting with Windows")
    keep_running(world, cfg, config, staged, folder / "venv")
    world.step("Reading everything back")
    wait_registered(world, cfg)
    install_tools(world, config)

    task = core.task_lines(LABEL, staged)
    for text in (
        "",
        "  This computer is a worker. The coordinator lists it: rcm machines",
        "",
        "  Not observed: a restart of Windows. To see whether the worker comes back before",
        "  anybody signs in, restart, wait five minutes without signing in, and run",
        "  rcm machines on another computer.",
        "  While this computer sleeps, no job runs: set it not to sleep.",
        "",
        "  To take the worker out again, in an administrator's PowerShell:",
        f"    {task['end']}",
        f"    {task['delete']}",
        f"  The program is in {folder}, the settings (with a token) in {config.parent}.",
    ):
        world.say(text)


def _doctor(python: str, config: Path, role: str = "worker") -> dict[str, Any] | None:
    """`rcm doctor --json --role <역할>` 의 문서. 못 돌리거나 JSON 이 아니면 None. 기본은 워커다."""
    argv = [python, "-I", "-X", "utf8", "-m", "remote_ci_monitor.cli", "doctor", "--json"]
    argv += ["--role", role, "--config", str(config)]
    try:
        done = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=120,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
        doc = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return doc if isinstance(doc, dict) else None


def install_tools(world: World, config: Path, *, own_config: bool = False) -> list[str]:
    """§4.7 의 6: 짝지은 뒤 메인이 말한 도구를 승격 없이 설치한다(4.11, 결정 774). 짝짓기로 메인의
    신원을 확인한 문서만 받는다 — 처음 컴퓨터가 메인이 되는 경우는 자기 설정(`own_config`)이다. 도구
    설치는 어느 경우에도 설치의 실패가 아니다: 못 한 것은 칠 명령으로 요약에 든다."""
    from . import win_tools

    world.step("Tools")
    doc = world.doctor(world.python, config)
    if doc is None:
        world.info("the tools were not looked at: rcm doctor did not answer")
        return []
    out = win_tools.install_prerequisites(doc, own_config=own_config)
    for line in out.summary:
        world.info(line)
    return list(out.summary)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m remote_ci_monitor.worker_install",
        description="Second half of examples/windows/rcm-native-worker.ps1: pair this computer "
        "and keep its worker running.",
        allow_abbrev=False,
    )
    p.add_argument("--server", metavar="URL", help="address of the coordinator")
    p.add_argument("--pair", action="store_true", help="type a code that the coordinator gave")
    p.add_argument("--lanes", type=int, metavar="N", help="parallel job lanes, 1-64 (default 1)")
    p.add_argument(
        "--pool", metavar="NAME", help=f"the worker's pool (default {DEFAULT_POOL}, without --pair)"
    )
    return p


def _refuse(args: argparse.Namespace, world: World) -> None:
    """아무것도 만들기 전에 보는 것. 모두 종료 2 다."""
    if not world.windows:
        raise Stop("this is for Windows 11", code=2)
    try:
        elevated = world.elevated()
    except OSError:
        elevated = True  # 모르면 승격된 것으로 친다
    if elevated:
        raise Stop(
            "run this in an ordinary window, not as administrator; it asks for the rights it needs",
            code=2,
        )
    if args.pair and not args.server:
        raise Stop("-Pair needs the coordinator's address, as -Server http://HOST:8787", code=2)
    if args.lanes is not None and not 1 <= args.lanes <= 64:
        raise Stop("-Lanes takes 1 to 64", code=2)
    if args.server is not None:
        try:
            args.server = setup._url(args.server)
        except setup.SetupUsage as e:
            raise Stop(str(e), code=2) from None


def main(argv: Sequence[str] | None = None, world: World | None = None) -> int:
    args = build_parser().parse_args(argv)
    world = world or World()
    try:
        _refuse(args, world)
        install(args, world)
    except Stop as e:
        world.say()
        world.say(f"FAILED: {e}")
        for line in e.lines:
            world.info(line)
        if e.code == 1:
            world.say()
            world.info(GO_ON)
        return e.code
    except OSError as e:
        world.say(f"\nFAILED: {type(e).__name__}: {e.strerror or e}")
        world.info(GO_ON)
        return 1
    except KeyboardInterrupt:
        world.say("\nStopped. Run the same thing again; it goes on from here.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
