"""설치기의 진짜 세계 — `win_installer.World` 와 `win_upgrade.World` 를 Windows 에 잇는다(M17 §4.7).

순서와 판단은 `win_installer` · `win_upgrade` 에 있고 여기에는 Windows 에 묻고 시키는 줄만
있다. 그래서 가짜 세계로 도는 단위 시험은 이 파일을 지나지 않는다 — 읽기만 하는 줄은
`windows_only` 시험이, 쓰는 줄은 마지막 실기(`scripts/acceptance/m17_pr9_live.sh`)가 본다.

코디네이터 역할의 첫 설치는 `rcm setup` 이 이미 하는 일(설정 쓰기 · 작업 · 방화벽 · 망 범주 ·
되돌리기 · 대기 작업)을 **그대로 쓴다**. 설치기는 `rcm setup` 이 승격 요청을 보내는 자리에서
요청에 PR9 의 칸(옮기기 · sshd · 관리자 키)만 더해 UAC 를 한 번으로 만든다.
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import re
import subprocess
import sys
import time
from argparse import Namespace
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import (
    __version__,
    elevated,
    install,
    paths,
    setup,
    win_move,
    win_upgrade,
    winapi,
    winnet,
    worker_install,
)
from . import setup as rcm_setup
from .core import install as ci
from .core import setup as core
from .win_installer import Args, Facts, Layout, Rcmw, UserStop, existing_role

LABELS = {"server": "com.remote-ci-monitor.server", "worker": "com.remote-ci-monitor.worker"}
_VERSIONS = "versions"
_VERSION_DIR = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}")
HEALTH_SECONDS = win_upgrade.HEALTH_SECONDS
_MUTEX_SDDL = "D:(A;;GA;;;{sid})(A;;GA;;;SY)(A;;GA;;;BA)"


def program_root(environ: Mapping[str, str]) -> Path:
    """`%LOCALAPPDATA%\\Programs\\rcm` — 판 폴더와 일지가 있는 곳."""
    return Path(environ["LOCALAPPDATA"]) / "Programs" / "rcm"


def version_python(root: Path, version: str, *, windowless: bool = True) -> Path:
    name = "pythonw.exe" if windowless else "python.exe"
    return root / _VERSIONS / version / "venv" / "Scripts" / name


def installed_version_of(xml: bytes | None, root: Path) -> str | None:
    """등록된 서버 작업이 가리키는 판 폴더의 이름. 판 폴더 밖이거나 읽지 못하면 None."""
    if xml is None:
        return None
    try:
        command = core.task_facts(xml).command
    except ValueError:
        return None
    found = re.search(r"[\\/]versions[\\/]([^\\/]+)[\\/]venv[\\/]", command, re.IGNORECASE)
    if found is None or _VERSION_DIR.fullmatch(found[1]) is None:
        return None
    base = os.path.normcase(os.path.normpath(str(root / _VERSIONS)))
    return found[1] if os.path.normcase(os.path.normpath(command)).startswith(base) else None


def place_rcmw(config: Path, version: str, say: Any, release_asset: Any = None) -> Rcmw:
    """이 판의 Rust 워커 바이너리를 `worker_binaries_dir` 에 둔다(1.0.0 과 같은 길 — `SHA256SUMS` 와
    견주고 틀리면 두지 않는다, WM62). 설정이 없거나 둘 자리가 없으면 아무것도 하지 않는다."""
    lines: list[str] = []
    shim = Namespace(
        say=lambda line, **kw: lines.append(line),
        release_asset=release_asset or install._real_release_asset,
        platform="win32",
        environ=dict(os.environ),
    )
    if install._binaries_folder(config) is None:
        return Rcmw(True, "no place for it is set in the server configuration yet")
    placed = install.place_binaries(shim, config, version)  # type: ignore[arg-type]
    if placed:
        return Rcmw(True)
    return Rcmw(False, lines[-1] if lines else "it could not be placed")


#: 토큰 명령 · 서버 설정 읽기에 물려주는 환경 — 허용 목록뿐이다. `RCM_SERVER_*` 는 서버 설정을
#: 덮어쓰고 `PYTHON*` 은 부르는 파이썬을 바꾼다. 서비스(작업 스케줄러)는 이 창의 환경을 보지 않는다
#: — 서비스와 같은 설정을 보게 한다(B7)
_ENV_KEEP = frozenset(
    name.upper()
    for name in (
        "SystemRoot",
        "windir",
        "ProgramData",
        "TEMP",
        "TMP",
        "PATH",
        "PATHEXT",
        "ComSpec",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "HOMEDRIVE",
        "HOMEPATH",
        "USERNAME",
        "USERDOMAIN",
        "HOME",
    )
)


def clean_env(environ: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in environ.items() if k.upper() in _ENV_KEEP}


@contextlib.contextmanager
def loopback_only() -> Iterator[None]:
    """코디네이터(이 컴퓨터) 한 번 부르는 동안 프록시 환경 변수가 요청을 다른 곳으로 돌리지 않게
    한다 — 관리자 토큰이 실린다. 끝나면 원래대로다(B7)."""
    names = ("NO_PROXY", "no_proxy")
    saved = {n: os.environ.get(n) for n in names}
    for n in names:
        os.environ[n] = "*"
    try:
        yield
    finally:
        for n, old in saved.items():
            if old is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = old


class LocalApi(install._RealApi):
    """코디네이터의 HTTP — 리디렉트를 따르지 않고 프록시를 거치지 않는다(관리자 토큰, B7)."""

    def _client(self, secret: str) -> Any:
        from remote_ci_monitor.client import Client

        return Client(self.url, secret, timeout=15.0, follow_redirects=False)

    def whoami(self, secret: str) -> dict[str, Any] | None:
        with loopback_only():
            return super().whoami(secret)

    def status(self, secret: str) -> dict[str, Any]:
        with loopback_only():
            return super().status(secret)

    def pause(self, secret: str) -> None:
        with loopback_only():
            super().pause(secret)

    def resume(self, secret: str) -> None:
        with loopback_only():
            super().resume(secret)


class Console:
    """질문과 말 — 콘솔이 없으면 기본 답이다."""

    def say(self, line: str) -> None:
        print(line, flush=True)

    def ask(self, prompt: str, default: bool) -> bool:
        try:
            answer = input(prompt)
        except (EOFError, OSError):
            return default
        text = answer.strip().lower()
        return default if not text else text in ("y", "yes")


class InstallerWorld(Console):
    """`win_installer.World` 의 진짜 세계. 쓰는 줄은 실기가 본다."""

    def __init__(self, args: Args) -> None:
        self.args = args
        self.environ = os.environ
        self.root = program_root(self.environ)
        self.home = Path.home()
        self.local = Path(self.environ["LOCALAPPDATA"])
        self.sid = winapi.user_sid()
        self._mutex: int | None = None
        self.net = winnet.Real()
        self.wi = worker_install.World()
        self.role = ""

    # 이 컴퓨터

    def is_admin(self) -> bool:
        try:
            return winapi.is_elevated()
        except OSError:
            return True  # 모르면 승격된 것으로 친다

    def take_lock(self) -> bool:
        name = f"Global\\rcm-installer-{self.sid}"
        try:
            handle = winapi.open_mutex(name, _MUTEX_SDDL.format(sid=self.sid))
            status = winapi.wait_mutex(handle, 0.0)
        except OSError:
            return False
        if status == "timeout":
            winapi.close_handle(handle)
            return False
        self._mutex = handle
        return True

    def release_lock(self) -> None:
        if self._mutex is not None:
            with contextlib.suppress(OSError):
                winapi.release_mutex(self._mutex)
            winapi.close_handle(self._mutex)
            self._mutex = None

    _search_ok = True

    def discover(self) -> list[str]:
        """같은 망의 메인 주소들. 찾기가 막히거나 실패하면 `search_complete()` 가 거짓이 된다 — 빈
        목록은 「아무도 없다」가 아니다."""
        from . import mdns

        try:
            search = mdns.search_servers()
        except OSError:
            self._search_ok = False
            self._search = None
            return []
        self._search = search
        self._search_ok = search.error is None and not search.dropped
        return [str(d.address) for d in search.found]

    def search_complete(self) -> bool:
        return self._search_ok

    _search: Any = None

    def main_verdict(self) -> tuple[bool, tuple[str, ...]]:
        """찾기가 0대일 때 이 Windows 컴퓨터가 「메인 없음」을 믿어도 되나 — `rcm setup` 이 쓰는
        PR8 의 판정 그대로(질의한 인터페이스 · 망 정책 · 어댑터 목록). 마지막 찾기 결과를 쓴다."""
        try:
            verdict = setup._windows_verdict(setup.World(), self._search)
        except Exception as e:  # noqa: BLE001 — 판정을 못 내리면 믿지 않는다
            return False, (f"the network state was not read ({type(e).__name__})",)
        return verdict.reliable, tuple(verdict.reasons)

    def existing_roles(self) -> list[str]:
        """이 컴퓨터에 있는 설정이 말하는 역할(`rcm setup` 과 같은 읽기). 읽지 못하면 비어 있다."""
        try:
            roles, _warning = setup.scan_roles(self.environ)
        except (setup.SetupUsage, OSError):
            return []
        return list(roles)

    def layout(self) -> Layout:
        marker = self.root / "venv" / "made-by-rcm-native-worker.txt"
        state = paths.moving_state(self.environ)
        old = any(os.path.lexists(self.home.joinpath(*item.old)) for item in win_move.ITEMS)
        new_root = paths.new_root(self.environ)
        xml = None
        with contextlib.suppress(OSError, ValueError):
            xml = self.net.task_xml(LABELS["server"])
        try:
            admin = winapi.is_admin_member()
        except OSError:
            admin = False
        return Layout(
            legacy_venv=marker.is_file(),
            old_places=old,
            new_places=bool(new_root and new_root.is_dir()),
            moving_phase=None if state == "none" else state,
            installed_version=installed_version_of(xml, self.root),
            version=__version__,
            admin_account=admin,
            upgrade_journal=self._journal_state(),
        )

    def _journal_state(self) -> str | None:
        """올리기 일지: 없으면 None, 있으면 `pending`, 못 읽거나 믿을 수 없으면 `unreadable`."""
        path = self.root / install.UPGRADE_JOURNAL
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return "unreadable"
        return "pending" if ci.parse_journal(text) is not None else "unreadable"

    def migrate_legacy_venv(self) -> bool:
        """옛 단일 `venv`(1.0.x 의 워커)는 새 판 폴더가 일하게 된 뒤에도 그 자리에 둔다 — 도는
        작업이 그 안의 Python 을 가리킨다. 작업을 새 판으로 바꾼 뒤에 사람이 지운다."""
        self.say(
            "an older rcm folder (venv) was found; the new version is installed beside it and "
            "the task is pointed at the new one"
        )
        return True

    def install_version_folder(self) -> None:
        python = version_python(self.root, __version__)
        if not python.is_file():
            raise UserStop(
                f"rcm {__version__} is not in {python.parent}; run rcm-install-windows.ps1 again"
            )

    def fetch_rcmw(self) -> Rcmw:
        config = paths.config_dir(name="server.toml") / "server.toml"
        return place_rcmw(config, __version__, self.say)

    def task_conflict(self, label: str) -> str | None:
        try:
            xml = self.net.task_xml(label)
        except OSError as e:
            return f"it cannot be read ({e.strerror or e})"
        if xml is None:
            return None
        try:
            found = core.task_facts(xml)
        except ValueError:
            return "it cannot be read as a task"
        if core.keeper_line(found.arguments) is not None:
            return None  # rcm 의 지킴이 줄이다 — 승격된 단계가 같은 계정이면 바꾼다
        return f"it runs {found.command}"

    def revert_wanted(self) -> bool:
        return setup.revert_wanted()

    _network_unreadable = False

    def network_unreadable(self) -> bool:
        """`retired_network` 가 기록을 못 읽었다 — 이번에는 어느 망도 Public 으로 안 돌린다."""
        return self._network_unreadable

    def retired_network(self) -> elevated.NetworkChange | None:
        """rcm 이 Public 에서 Private 으로 바꿨고 이 서버의 인터페이스에 그대로 있는 망 하나.
        이미 서버 작업이 있는 컴퓨터(올리기 길)만 여기서 묻는다 — 첫 설치는 `rcm setup` 이 같은
        질문을 한다(WM44). 여럿이면 첫째다. 읽지 못하면 None 이고 `network_unreadable()` 이 참이다.
        """
        try:
            xml = self.net.task_xml(LABELS["server"])
        except OSError:
            xml = None
        if installed_version_of(xml, self.root) is None:
            return None
        sw = rcm_setup.World()
        try:
            recorded = sw.recorded_networks()
        except OSError:
            self._network_unreadable = True
            return None
        try:
            found = sw.profiles()
            config = paths.config_dir(name="server.toml") / "server.toml"
            from .config import load_server_config

            bind = load_server_config(config, environ={}, check_tools=False).server.bind
        except Exception:  # noqa: BLE001 — 읽지 못하면 묻지 않는다(되돌리기는 `keep_all` 이 막는다)
            self._network_unreadable = True
            return None
        public = [p for p in found if p.get("category") == "Public"]
        index = rcm_setup.server_interface(sw, bind, public)
        if index is None:
            return None
        carried = [p for p in found if p.get("index") == index]
        hits = rcm_setup._revert_hits(recorded, carried)
        if not hits:
            return None
        return elevated.NetworkChange(guid=hits[0]["guid"], name=hits[0]["name"])

    def _same_volume(self) -> bool:
        try:
            return (
                os.path.splitdrive(os.path.abspath(self.home))[0].casefold()
                == os.path.splitdrive(os.path.abspath(self.local))[0].casefold()
                and os.stat(self.home).st_dev == os.stat(self.local).st_dev
            )
        except OSError:
            return False

    def final_config(self, name: str) -> Path:
        """설정 파일이 **옮기기가 끝난 뒤** 있을 자리 — 작업 요청과 키 받기 요청에 이 경로를 싣는다.
        옮길 것이면 새 자리다(C1). 사람이 준 `XDG_CONFIG_HOME` 이 있으면 그 자리다."""
        if self.environ.get("XDG_CONFIG_HOME"):
            return paths.config_dir(name=name) / name
        spec = win_move.Spec(self.home, self.local)
        return win_move.final_path(
            spec, name, same_volume=self._same_volume(), scheduled=self.move_scheduled()
        )

    def move_scheduled(self) -> bool:
        """설치기의 요청이 옮기기를 싣는가 — `win_installer._request` 와 같은 판단이다: 옛 자리에
        것이 있고 새 뿌리가 아직 없거나, 멈춘 옮기기(표지)가 있다(MED-R2-5)."""
        old = any(os.path.lexists(self.home.joinpath(*item.old)) for item in win_move.ITEMS)
        new_root = win_move.Spec(self.home, self.local).root  # `layout()` 의 새 뿌리와 같은 폴더다
        return (old and not new_root.is_dir()) or paths.moving_state(self.environ) != "none"

    def recovery_request(self) -> elevated.Request:
        """옮기다 멈춘 PC 의 복구 — 옮기기만 하는 요청. 두 뿌리는 이 사용자의 것으로 이미 안다."""
        return elevated.Request(
            run_id=self.new_run_id(),
            user_sid=self.sid,
            move=elevated.MoveSpec(str(self.home), str(self.local)),
        )

    def _server_port(self) -> int | None:
        """이 메인의 서버 설정에 적힌 포트 — 읽지 못하면 None(기본 포트를 짐작하지 않는다)."""
        from .config import load_server_config

        for config in (
            self.final_config("server.toml"),
            paths.config_dir(name="server.toml") / "server.toml",
        ):
            if os.path.lexists(config):
                try:
                    return load_server_config(config, environ={}, check_tools=False).server.port
                except Exception:  # noqa: BLE001
                    return None
        return None

    def facts(self, role: str) -> Facts:
        self.role = role
        home = str(self.home)
        move = elevated.MoveSpec(home, str(self.local))
        worker_config = self.final_config("worker.toml")
        python = str(version_python(self.root, __version__))
        spec = lambda label, kind, config: elevated.TaskSpec(  # noqa: E731
            label=label,
            role=kind,
            user=self.sid,
            command=python,
            arguments=tuple(core.keeper_arguments(config, "serve" if kind == "server" else kind)),
            replace=True,
        )
        port: int | None = None
        if role == "worker":
            tasks = (spec(LABELS["worker"], "worker", str(worker_config)),)
            # 오너 결정 D3: 워커 설치는 늘 메인이 될 준비를 같은 승격에 싣는다 — 대기 서버 작업
            # (등록만, 방아쇠 없음)과 개인 · 도메인 방화벽 규칙(서버 포트). `--prepare main` 과 같다
            server_config = self.final_config("server.toml")
            prepare: tuple[elevated.TaskSpec, ...] = (
                setup._prepared_spec("server", server_config, user=self.sid, pythonw=python),
            )
            port = setup._default_port()
        else:
            tasks, prepare = (), ()  # `rcm setup` 이 서버 작업 · 대기 작업을 요청에 싣는다
            if role in ("coordinator", "coordinator-worker"):
                port = self._server_port()  # 올리기가 방화벽 규칙을 이 메인의 포트로 되살린다
        return Facts(
            tasks=tasks,
            prepare=prepare,
            port=port,
            move=move,
            user=os.environ.get("USERNAME", ""),
            config=str(worker_config),
            user_sid=self.sid,
        )

    def pair(self, args: Args, role: str) -> bool:
        config = paths.config_dir(name="worker.toml") / "worker.toml"
        staged = core.staged_service_dir(config) / core.service_file_name(
            worker_install.LABEL, core.TASK
        )
        ns = Namespace(
            server=args.server or None,
            pair=args.pair,
            lanes=args.lanes or None,
            pool=args.pool or None,
        )
        try:
            worker_install.find_git(self.wi)  # 없으면 사용자 범위로 깐다. 안 돼도 이어 간다
            if os.path.lexists(config):
                worker_install.check_pairing(ns, self.wi, config, staged)
            else:
                worker_install.connect(ns, self.wi, config, staged)
            # 이 컴퓨터가 워커를 다시 맡았다 — 떠났다는 표시를 거두고 rcm 명령을 Path 에 둔다
            worker_install.clear_left_mark(self.wi, config)
            worker_install.offer_rcm(self.wi, self.root)
        except worker_install.Stop as e:
            self.say(f"FAILED: {e}")
            for line in e.lines:
                self.say(f"  {line}")
            return False
        return True

    # 승격 한 번

    def _launch(self, request: elevated.Request) -> elevated.Outcome:
        environ = {"ProgramData": winapi.program_data_folder()}
        python = core.console_python(str(version_python(self.root, __version__)))
        return elevated.launch(
            request, run_elevated=winapi.run_elevated, python=python, environ=environ
        )

    _last_done: list[str] = []

    def elevate(self, request: elevated.Request) -> elevated.Outcome:
        if self.role in ("coordinator", "coordinator-worker") and not request.tasks:
            out = self._through_setup(request)  # 처음 설치 — `rcm setup` 이 작업을 계획한다
        else:
            out = self._launch(request)  # 이미 작업이 정해진 요청(업그레이드 · 되돌리기 · 워커)
        self._last_done = list(out.done)
        return out

    def _through_setup(self, extra: elevated.Request) -> elevated.Outcome:
        """`rcm setup --role <역할>` 이 승격 요청을 보내는 자리에서 PR9 의 칸을 더한다. 처음 설치만
        이 길을 탄다 — `--bind` 같은 질문은 setup 이 사람에게 묻는다(`--yes` 를 주지 않는다)."""
        seen: list[elevated.Outcome] = []

        def merged(req: elevated.Request) -> elevated.Outcome:
            full = dataclasses.replace(
                req, move=extra.move, sshd=extra.sshd, admin_key=extra.admin_key
            )
            out = self._launch(full)
            seen.append(out)
            return out

        argv = ["--role", self.role]
        world = rcm_setup.World(elevate=merged)
        parsed = rcm_setup.build_parser().parse_args(argv)
        # 역할을 설치기가 자동으로 고른 첫 메인이면 setup 이 쓰기 바로 앞에 한 번 더 찾는다(R3-5)
        parsed.installer_auto = bool(
            self.role == "coordinator-worker"
            and self.args.role is None
            and not (self.args.server or self.args.pair)
            and existing_role(self.existing_roles()) is None
        )
        code = rcm_setup.run(parsed, world)
        if code != 0:  # 앞선 자식이 성공했어도 setup 의 실패가 이긴다(H9)
            failed = dataclasses.replace(seen[-1], code=code) if seen else None
            return failed or elevated.Outcome(code, [f"rcm setup ended with {code}"])
        if seen:
            return seen[-1]
        return elevated.Outcome(0, [])

    def upgrade(self, request: elevated.Request, previous: str, current: str) -> int:
        world = UpgradeWorld(self, request, previous, current)
        res = win_upgrade.run(world, from_=previous, to=current)
        for line in res.lines:
            self.say(line)
        return res.code

    def registered(self) -> bool:
        """워커가 코디네이터에 등록된 것을 읽는다 — 승격 한 번이 작업을 등록하고 띄운 뒤의 마지막
        확인이다(F3). 못 보면 이유와 로그 끝을 말하고 거짓이다."""
        config = paths.config_dir(name="worker.toml") / "worker.toml"
        try:
            worker_install.wait_registered(self.wi, worker_install.load(config))
        except worker_install.Stop as e:
            self.say(f"FAILED: {e}")
            for line in e.lines:
                self.say(f"  {line}")
            return False
        return True

    def healthy(self, role: str) -> bool:
        config = paths.config_dir(name="server.toml") / "server.toml"
        end = time.monotonic() + HEALTH_SECONDS
        while True:
            if install._real_health_version(config) == __version__:
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(2.0)

    def web_link(self) -> str:
        if self.role not in ("coordinator", "coordinator-worker"):
            return ""
        try:
            config = paths.config_dir(name="server.toml") / "server.toml"
            return install._server_url(config) + "/"
        except Exception:  # noqa: BLE001 — 주소를 못 읽으면 링크만 뺀다
            return ""

    def tools(self, role: str) -> None:
        name = "worker.toml" if role == "worker" else "server.toml"
        file = paths.config_dir(name=name) / name
        # 도구 목록은 이 컴퓨터의 실제 역할로 묻는다 — 메인이 워커 몫만 받지 않는다
        wi = dataclasses.replace(
            self.wi, doctor=lambda python, config: worker_install._doctor(python, config, role)
        )
        worker_install.install_tools(wi, file, own_config=role != "worker")

    def sshd_installed_by_rcm(self) -> bool:
        from . import installed, win_sshd

        try:
            doc = installed.Store().snapshot()
        except (OSError, installed.Refused):
            return False
        ssh = doc.get("ssh")
        return win_sshd.rcm_installed(ssh.get("sshd") if isinstance(ssh, dict) else None)

    def admin_key_recorded(self) -> bool:
        from . import installed

        try:
            ssh = installed.Store().snapshot().get("ssh")
        except (OSError, installed.Refused):
            return False
        return isinstance(ssh, dict) and "admin_key" in ssh

    def admin_wanted(self) -> bool:
        """표시가 어느 상태 폴더에든 있나 — 지우는 쪽과 같은 두 자리를 본다."""
        from . import leave_ssh_flag

        try:
            return (
                leave_ssh_flag.flag_path().is_file()
                or (paths.state_dir() / leave_ssh_flag.FLAG_NAME).is_file()
            )
        except (OSError, paths.Moving):
            return False

    def key_written(self) -> bool:
        """방금의 승격이 관리자 키 파일을 실제로 바꿨다고 기록에 적었나(A12)."""
        return any("administrators' key file" in text for text in self._last_done)

    def commit_admin_pending(self) -> None:
        """승격된 단계가 받아 적은 관리자 키의 지문을 `installed.json` 에서 읽어 워커의 `ssh` 상태에
        `admin_pending` 으로 적는다 — 사용자 권한으로(R3). 못 읽으면 적지 않는다."""
        from . import ssh_offer

        ssh_offer.commit_recorded_admin_key(
            self.environ, self.final_config("worker.toml"), now=lambda: datetime.now(UTC)
        )

    def clear_admin_wanted(self) -> None:
        rcm_setup.clear_admin_wanted()

    def clear_revert(self) -> None:
        # 표시를 지우기 전에 되돌렸다고 적는다 — 못 적으면 표시를 남긴다
        rcm_setup.record_reverted()
        rcm_setup.clear_revert()

    def removal_hints(self) -> list[str]:
        lines = ["rcm's files are left in place; to take the rest out of this account:"]
        for label in LABELS.values():
            task = core.task_lines(label, Path("unused.xml"))
            lines.append(f"  {task['end']}")
            lines.append(f"  {task['delete']}")
        lines.append(f"  delete the folder {self.root} and {paths.new_root(self.environ)}")
        return lines

    def new_run_id(self) -> str:
        import secrets

        return secrets.token_hex(16)


class UpgradeWorld:
    """`win_upgrade.World` — 큐 · 토큰은 옛 판의 `rcm`, 작업은 `install` 의 멈춤과 승격 한 번."""

    interactive = True

    def __init__(
        self, outer: InstallerWorld, request: elevated.Request, previous: str, current: str
    ) -> None:
        self.outer, self.request = outer, request
        self.previous, self.current = previous, current
        # 서버 설정은 여기서 한 번 푼다 — 토큰 명령 · HTTP · DB 읽기가 모두 이 자리를 쓴다. 옮기기가
        # 이 요청에 들어 있으면 끝난 뒤의 자리는 `live_config()` 가 둘 중 있는 쪽으로 고른다(B7)
        self.config = paths.config_dir(name="server.toml") / "server.toml"
        self.api = LocalApi(self.config)

    # 일지

    @property
    def _journal_path(self) -> Path:
        return self.outer.root / install.UPGRADE_JOURNAL

    def read_journal(self) -> ci.Journal | None:
        """없으면 None. 있는데 못 읽거나 믿을 수 없으면 `JournalProblem`(없는 것이 아니다, B6)."""
        try:
            text = self._journal_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            raise win_upgrade.JournalProblem(str(e)) from None
        journal = ci.parse_journal(text)
        if journal is None:
            raise win_upgrade.JournalProblem("it is not a journal this rcm knows")
        return journal

    def write_journal(self, journal: ci.Journal) -> None:
        self._journal_path.parent.mkdir(parents=True, exist_ok=True)
        install._write_new(self._journal_path, journal.text().encode("utf-8"), 0o600)

    def drop_journal(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            self._journal_path.unlink()

    # 토큰 · HTTP

    def live_config(self) -> Path:
        """지금 서버 설정이 있는 자리 — 옮기기가 끝났으면 새 자리, 아니면 처음 푼 자리."""
        final = self.outer.final_config("server.toml")
        return final if os.path.lexists(final) else self.config

    def _token(self, build: str, *words: str) -> tuple[int, str]:
        self._token_err = ""
        rcm = self.outer.root / _VERSIONS / build / "venv" / "Scripts" / "rcm.exe"
        try:
            done = subprocess.run(
                [str(rcm), "token", "--config", str(self.live_config()), *words],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=60,
                check=False,
                encoding="utf-8",
                errors="replace",
                creationflags=winapi.CREATE_NO_WINDOW,
                env=clean_env(os.environ),
            )
        except (OSError, subprocess.SubprocessError) as e:
            self._token_err = str(e)
            return 1, str(e)
        self._token_err = done.stderr or ""
        return done.returncode, done.stdout

    def mint(self, build: str, name: str) -> str | None:
        code, out = self._token(build, "add", name, "--admin")
        secret = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
        if code != 0 or len(secret) < 16 or " " in secret:
            return None
        who = self.api.whoami(secret)
        return secret if who and who.get("admin") else None

    def revoke(self, build: str, name: str) -> bool:
        """폐기했거나 이미 없는 이름이면 참. 못 했으면 거짓 — 일지가 이름을 남긴다(B7)."""
        code, _out = self._token(build, "revoke", name)
        return code == 0 or "no active token" in self._token_err

    def _call(self, call: Any, *args: Any) -> Any:
        try:
            return call(*args)
        except Exception as e:  # noqa: BLE001 — 코디네이터가 답하지 않은 모든 것
            raise win_upgrade.ApiProblem(str(e)) from None

    def status(self, secret: str) -> Mapping[str, Any]:
        return self._call(self.api.status, secret)

    def pause(self, secret: str) -> None:
        self._call(self.api.pause, secret)

    def resume(self, secret: str) -> None:
        self._call(self.api.resume, secret)

    # 작업 · 판

    def place_binaries(self) -> None:
        with contextlib.suppress(Exception):  # 못 두어도 올리기는 간다
            res = place_rcmw(self.config, self.current, self.outer.say)
            if not res.ok:
                self.outer.say(f"the Rust worker was not placed: {res.reason}")

    def service_running(self) -> bool | None:
        """서버 작업이 돌고 있나. `Running` 이면 참, `Ready` · `Disabled` 면 거짓. 못 읽은 것 ·
        없는 작업 · `Queued` · `Unknown` 은 모름(None)이다 — 멈췄다고 말하지 않는다(P-b)."""
        try:
            state = self.outer.net.task_state(LABELS["server"])
        except (OSError, ValueError):
            return None
        if state == "Running":
            return True
        return False if state in ("Ready", "Disabled") else None

    def registered_version(self) -> str | None:
        """서버 작업 XML 이 가리키는 판. 읽지 못하거나 rcm 의 판 폴더가 아니면 None(R2)."""
        try:
            xml = self.outer.net.task_xml(LABELS["server"])
        except (OSError, ValueError):
            return None
        return installed_version_of(xml, self.outer.root)

    def task_is_ours(self, label: str) -> bool:
        """서버 작업이 rcm 의 열쇠지기 줄이고 그 프로그램이 승인한 설치 자리의 판 폴더의 파이썬과
        같다 — 아니면 끄거나 끝내지 않는다."""
        try:
            xml = self.outer.net.task_xml(label)
            facts = core.task_facts(xml) if xml is not None else None
        except (OSError, ValueError):
            return False
        version = installed_version_of(xml, self.outer.root)
        line = core.keeper_line(facts.arguments) if facts is not None else None
        if facts is None or version is None or line is None or line.role != "serve":
            return False
        mine = str(version_python(self.outer.root, version))
        norm = lambda text: os.path.normcase(os.path.normpath(text))  # noqa: E731
        return norm(facts.command) == norm(mine)

    def hold_task(self) -> bool:
        """서버 작업을 **꺼서** 부팅 · 방아쇠로 다시 뜨지 않게 하고 멈춘 것과 꺼진 것을 읽었으면
        참. 되돌리기가 쓰던 DB 를 옆으로 치우는 동안 새 판이 다시 뜨면 빈 DB 를 만들 수 있다(R3).
        다시 켜는 것은 옛 판으로 작업을 등록하는 승격 한 번이다."""
        label = LABELS["server"]
        if not self.task_is_ours(label):  # 끄기 전에 rcm 이 등록한 작업인지 본다(HIGH-15)
            return False
        with contextlib.suppress(OSError):
            install.SYSTEM.run(install._schtasks_argv("/Change", "/TN", label, "/DISABLE"))
        if not self.stop_task():
            return False
        try:
            return self.outer.net.task_state(label) == "Disabled"
        except (OSError, ValueError):
            return False

    def release_task(self) -> bool:
        """`hold_task` 가 끈 서버 작업을 다시 켜고 켜진 것을 읽었으면 참. 끄기처럼 rcm 의 작업인지
        먼저 본다(GAP-ROLLBACK-TASK)."""
        label = LABELS["server"]
        ours = self.task_is_ours(label)
        if not ours:
            return False
        with contextlib.suppress(OSError):
            install.SYSTEM.run(install._schtasks_argv("/Change", "/TN", label, "/ENABLE"))
        try:
            return self.outer.net.task_state(label) not in ("Disabled", None)
        except (OSError, ValueError):
            return False

    def stop_task(self) -> bool:
        """서버 작업이 멈춘 것을 **읽었으면** 참. 승격 없이 `/End` 하고 읽는다 — 안 멈추면 따로
        승격을 띄우지 않고 거짓이다(승격은 설치기의 한 번뿐 — 작업 바꾸기가 끝내고 읽는다, B9)."""
        label = LABELS["server"]
        with contextlib.suppress(OSError):
            install.SYSTEM.run(install._schtasks_argv("/End", "/TN", label))
        try:
            return install._stopped(label)
        except OSError:
            return False

    def schema_version(self) -> int:
        from .store import DB_VERSION

        return DB_VERSION

    def switch(self, version: str) -> None:
        self.target = version  # 판은 작업의 XML 이 가리킨다 — 심링크는 없다

    def start_version(self, version: str) -> bool:
        python = str(version_python(self.outer.root, version))
        # 새 판은 옮기기가 끝난 뒤의 자리를, 돌아갈 때는 지금 설정이 있는 자리를 지킨다(B7, C1)
        config = (
            self.outer.final_config("server.toml")
            if version == self.current
            else self.live_config()
        )
        args = tuple(core.keeper_arguments(str(config), "serve"))
        spec = elevated.TaskSpec(
            LABELS["server"], "server", self.outer.sid, python, args, replace=True
        )
        if version == self.current:  # 새 판 — 계획한 요청의 옮기기 · sshd · 키에 서버 작업을 더한다
            others = tuple(t for t in self.request.tasks if t.label != spec.label)
            request = dataclasses.replace(self.request, tasks=(spec, *others))
        else:  # 되돌아가기 — 옛 판의 `pythonw.exe` 로 서버 작업만 다시 등록한다(옛 작업을 싣는다)
            request = elevated.Request(
                run_id=self.outer.new_run_id(), user_sid=self.outer.sid, tasks=(spec,)
            )
        out = self.outer.elevate(request)
        self._refused = out.refused
        for line in out.lines:
            self.outer.say(line)
        return out.code == 0

    def start_refused(self) -> bool:
        """방금의 시작 요청이 「아니요」로 아무것도 하지 않고 끝났다(B9)."""
        return getattr(self, "_refused", False)

    def restart_old(self) -> bool:
        """멈춰 둔 옛 서비스를 옛 판으로 다시 띄운다(승격 한 번)."""
        return self.start_version(self.previous)

    def wait_healthy(self, version: str) -> bool:
        end = time.monotonic() + HEALTH_SECONDS
        while True:
            with loopback_only():
                answered = install._real_health_version(self.live_config())
            if answered == version:
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(2.0)

    # DB

    def _db(self) -> Path:
        from .config import load_server_config

        return load_server_config(self.live_config(), environ={}, check_tools=False).data_dir / (
            "rcm.sqlite3"
        )

    def db_header(self) -> int | None:
        try:
            return rcm_setup.db_header_version(self._db())
        except Exception:  # noqa: BLE001
            return None

    def backup_header(self, version: int) -> int | None:
        try:
            return rcm_setup.db_header_version(
                self._db().parent / "backup" / f"rcm.sqlite3.v{version}.bak"
            )
        except Exception:  # noqa: BLE001
            return None

    def _restoring(self) -> Path:
        db = self._db()
        return db.with_name(db.name + ".restoring")

    #: 쓰던 DB 와 곁파일 — 옆으로 치울 때 이 차례다
    _SUFFIXES = ("", "-wal", "-shm")

    def _staged(self, backup: Path, restoring: Path, version: int) -> None:
        """백업을 임시 사본으로 만들고 **읽어 확인한다** — 쓰던 DB 를 옆으로 치우기 전에 한다(B5).
        백업이 sqlite 가 아니거나 판이 다르면 아무것도 바꾸지 않고 멈춘다. 임시 사본은 우리 것이라
        다시 만들어도 된다(같은 바이트가 새 이름으로 들어간다)."""
        data = backup.read_bytes()
        install._write_new(restoring, data, 0o600)
        if restoring.read_bytes() != data:
            raise OSError("the staged copy of the backup does not match the backup")
        if rcm_setup.db_header_version(restoring) != version:
            raise OSError(f"the backup {backup.name} is not an rcm database of version {version}")

    def _displace(self, db: Path, kept: Path) -> None:
        """쓰던 DB 와 곁파일을 `backup/` 의 보관 이름으로 옆에 둔다. 걸음마다 멱등이다 — 죽은 뒤
        다시 와도 옮긴 것은 건너뛰고 옮기지 못한 것만 옮긴다. 보관 이름에 **이미 다른 것이 있으면**
        덮지 않고 멈춘다(보관본은 되돌릴 수 없다)."""
        for suffix in self._SUFFIXES:
            src = db.with_name(db.name + suffix)
            dst = kept.with_name(kept.name + suffix)
            if not os.path.lexists(src):
                continue
            if os.path.lexists(dst):
                raise OSError(f"{dst.name} is already kept; not overwriting it")
            os.replace(src, dst)

    def _put_back(self, restoring: Path, db: Path, version: int) -> None:
        """임시 사본을 DB 자리에 놓는다. 자리에 DB 나 쓰던 곁파일이 있으면 놓지 않는다. 사본이 이미
        자리에 가 있고(죽은 뒤) 머리글이 맞으면 끝난 일이다."""
        if not os.path.lexists(restoring):
            if rcm_setup.db_header_version(db) == version and not self._left_sides(db):
                return
            raise OSError("the staged copy of the old database is gone")
        if os.path.lexists(db) or self._left_sides(db):
            raise OSError(f"{db.name} or its side files are in the way; not overwriting them")
        os.replace(restoring, db)
        if rcm_setup.db_header_version(db) != version:
            raise OSError(f"the restored {db.name} is not version {version}")

    def _left_sides(self, db: Path) -> list[Path]:
        return [
            side
            for side in (db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm"))
            if os.path.lexists(side)
        ]

    def restore_db(self, restore: ci.Restore, mark: Callable[[str], None]) -> bool:
        """백업을 확인해 사본으로 만들고 → 쓰던 DB 와 곁파일을 옆에 두고 → 사본을 자리에 놓는다.
        보이는 일 하나가 끝날 때마다 `mark` 가 일지의 걸음을 고친다. 걸음과 이름은 일지의 것이다 —
        죽은 뒤 다시 와도 그 걸음부터 이어 가고 이름을 새로 짓지 않는다(B5). 작업이 멈춘 것을 읽지
        못하면 아무것도 하지 않는다(B9)."""
        try:
            journal = self.read_journal()
            version = journal.db_user_version if journal is not None else None
            if version is None:
                raise OSError("the journal does not say which database version to restore")
            db = self._db()
            backup = db.parent / "backup" / f"rcm.sqlite3.v{version}.bak"
            kept = db.parent / "backup" / restore.kept
            restoring = self._restoring()
            if not self.stop_task():
                raise OSError("the server task was not seen stopped; end it first")
            if restore.stage == "begin":
                self._staged(backup, restoring, version)
                mark("staged")
                restore.stage = "staged"
            if restore.stage == "staged":
                self._displace(db, kept)
                mark("displaced")
                restore.stage = "displaced"
            if restore.stage == "displaced":
                self._put_back(restoring, db, version)
                mark("restored")
                restore.stage = "restored"
        except (OSError, install.ServiceError, win_upgrade.JournalProblem) as e:
            self.outer.say(f"could not put the old database back ({e})")
            return False
        return True

    def ask(self, prompt: str) -> str | None:
        try:
            return input(prompt + " ")
        except (EOFError, OSError):
            return None

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now_stamp(self) -> str:
        return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    def log_tail(self) -> str:
        return ""


def main(argv: list[str] | None = None) -> int:
    from . import win_installer

    args = win_installer.parse_args(argv)
    return win_installer.run(args, InstallerWorld(args))


if __name__ == "__main__":
    sys.exit(main())
