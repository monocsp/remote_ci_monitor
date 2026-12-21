"""Windows 설치기의 순서와 판단(M17 §4.7, 결정 761 · 765 · 770 · 774).

`rcm-install-windows.ps1` 이 Python 과 판 폴더의 rcm 을 깐 뒤 이 모듈을 부른다. 이 모듈은 §4.7 의
표 1 ~ 6 의 **순서와 판단**만 가진다 — 잠금, 역할, 옛 `venv` 옮기기, `rcmw` 내려받기, 같은 이름의
작업, 짝짓기, 승격 한 번, 확인, 도구. 바깥 세계(뮤텍스 · 작업 스케줄러 · 네트워크 · UAC)는 모두
`World` 의 메서드라 어느 OS 에서나 시험한다.

원칙:

- **UAC 는 한 번이다(WM92).** 새 설치도, 옮기기가 든 업그레이드도 `world.elevate` 를 한 번만 부른다.
  업그레이드는 `win_upgrade` 가 큐를 멈추고 잡이 끝나기를 기다린 **뒤에** 그 한 번을 쓴다 — 옮기기는
  잡이 끝난 뒤에만 한다(`win-move-before-drain`).
- **아무것도 쓰기 전에 설치기 잠금을 쥔다(WM149).** 못 쥐면 종료 1.
- **관리자 창이면 종료 2 다**(WM61, M5y 규칙 그대로).
- **UAC 에서 아니요면 아무것도 바뀌지 않고 종료 1**이다. 같은 줄을 다시 실행하면 처음부터
  한다(WM136).
- 짝짓기는 옮기기보다 앞이다. 다만 새 뿌리에 `phase: "waiting"` · `"moving"` 이 있으면(옮기다 멈춘
  PC) 발견 · 짝짓기 · 설정 찾기 앞에 옮기기만 하는 복구를 먼저 끝낸다(WM182, C5).
"""

from __future__ import annotations

import argparse
import dataclasses
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from . import elevated
from .core import setup as core_setup

ROLES = ("coordinator", "coordinator-worker", "worker")
HALF_MOVED = ("waiting", "moving")
COORDINATOR_ROLES = ("coordinator", "coordinator-worker")
BUSY_LINE = "another rcm installer is running"
ADMIN_WINDOW_LINE = (
    "run this in an ordinary window, not as administrator; it asks for the rights it needs"
)
RCMW_MISSING_LINE = "Rust worker: not installed"
SSHD_QUESTION = (
    "Install the OpenSSH server so that your main computer can reach this one over SSH? "
    "It takes keys only, never passwords. [Y/n] "
)
SSHD_REMOVE_QUESTION = "Remove the OpenSSH server too? rcm installed it. [y/N] "
NETWORK_QUESTION = (
    "rcm made the network {name} Private before, and this computer is the main again. "
    "Keep it Private so that other computers can reach it? [Y/n] "
)
NETWORK_NO_LINE = (
    "the network {name} stays Public, so other computers may not be able to reach this one"
)
LEFT_ENABLING_LINE = (
    "rcm was moving its files when it stopped; run the Windows installer again to finish"
)
DELETE_HINT = "to remove it: schtasks /Delete /TN {label} /F  (in an administrator window)"


class UserStop(Exception):
    """사람이 그만두라 했다."""


@dataclass
class Args:
    role: str | None = None
    server: str = ""
    pair: bool = False
    lanes: int = 0
    pool: str = ""
    wheel: str = ""
    uninstall: bool = False


@dataclass
class Layout:
    """이 PC 의 지금 모습 — 옛 단일 `venv`, 옛 배치, 새 뿌리의 옮기기 표지."""

    legacy_venv: bool = False
    old_places: bool = False
    new_places: bool = False
    moving_phase: str | None = None  # `waiting` · `moving` · `enabling` · None
    installed_version: str | None = None
    version: str = ""
    admin_account: bool = False
    upgrade_journal: str | None = None  # `pending`(올리기 일지가 있다) · `unreadable` · None


@dataclass
class Rcmw:
    ok: bool
    reason: str = ""


@dataclass
class Facts:
    """승격된 단계에 실을 값들 — 설치기가 승격 전에 푼 것이다."""

    tasks: tuple[elevated.TaskSpec, ...] = ()
    #: 메인 역할이 나중에 은퇴할 때 쓸 대기 워커 작업 — 등록만 하고 시작하지 않는다(PR8 D1)
    prepare: tuple[elevated.TaskSpec, ...] = ()
    port: int | None = None
    move: elevated.MoveSpec | None = None
    user: str = ""
    config: str = ""
    user_sid: str = ""


class World(Protocol):
    def is_admin(self) -> bool: ...
    def take_lock(self) -> bool: ...
    def release_lock(self) -> None: ...
    def discover(self) -> list[str]: ...
    def search_complete(self) -> bool: ...
    def main_verdict(self) -> tuple[bool, tuple[str, ...]]: ...
    def existing_roles(self) -> list[str]: ...
    def layout(self) -> Layout: ...
    def migrate_legacy_venv(self) -> bool: ...
    def install_version_folder(self) -> None: ...
    def fetch_rcmw(self) -> Rcmw: ...
    def task_conflict(self, label: str) -> str | None: ...
    def revert_wanted(self) -> bool: ...
    def retired_network(self) -> elevated.NetworkChange | None: ...
    def network_unreadable(self) -> bool: ...
    def facts(self, role: str) -> Facts: ...
    def recovery_request(self) -> elevated.Request: ...
    def pair(self, args: Args, role: str) -> bool: ...
    def upgrade(self, request: elevated.Request, previous: str, current: str) -> int: ...
    def elevate(self, request: elevated.Request) -> elevated.Outcome: ...
    def registered(self) -> bool: ...
    def healthy(self, role: str) -> bool: ...
    def web_link(self) -> str: ...
    def tools(self, role: str) -> None: ...
    def sshd_installed_by_rcm(self) -> bool: ...
    def admin_key_recorded(self) -> bool: ...
    def admin_wanted(self) -> bool: ...
    def key_written(self) -> bool: ...
    def commit_admin_pending(self) -> None: ...
    def clear_admin_wanted(self) -> None: ...
    def clear_revert(self) -> None: ...
    def removal_hints(self) -> list[str]: ...
    def ask(self, prompt: str, default: bool) -> bool: ...
    def say(self, line: str) -> None: ...
    def new_run_id(self) -> str: ...


@dataclass
class Summary:
    lines: list[str] = field(default_factory=list)


def decide_role(args: Args, found: Sequence[str]) -> str:
    """역할 — 인자가 있으면 그것, 없으면 같은 망의 메인이 0 대면 coordinator-worker, 1 대 이상이면
    worker 다(1.0.0 의 `rcm-install.sh` 와 같은 규칙). 전체 판단은 `choose_role` 이 한다."""
    if args.role is not None:
        return args.role
    return "worker" if found else "coordinator-worker"


NOT_SURE_LINE = (
    "rcm could not tell whether a coordinator is on this network ({why}); nothing was changed. "
    "Run the installer again with -Role coordinator-worker (this computer becomes the "
    "coordinator) or -Role worker -Server http://HOST:8787 (it joins one)"
)


def choose_role(args: Args, world: World) -> str | None:
    """역할 없이 부른 설치기의 판정(`rcm setup` 과 같은 순서). 정하지 못하면 None 이고 까닭은
    말했다.

    ① 주소(`-Server` · `-Pair`)를 받았으면 워커다. ② 이 컴퓨터에 설정이 있으면 그 역할을 지킨다
    — 메인이던 컴퓨터가 옆의 메인을 보고 워커가 되지 않는다. ③ 찾는다. 찾기가 막혔거나 알 수
    없으면 「아무도 없다」가 아니다. ④ 아무도 없으면 쓰기 바로 앞에서 한 번 더 찾는다."""
    if args.role is not None:
        return args.role
    if args.server or args.pair:
        return "worker"
    return _automatic_role(world)


def existing_role(here: Sequence[str]) -> str | None:
    """이 컴퓨터의 설정이 말하는 역할 이름(`doctor.infer_roles` 의 값)에서 설치기가 지킬 역할. 메인
    역할의 이름은 `core.SERVER_ROLES` 에서 읽는다 — 메인이면서 워커인 `coordinator-worker` 도
    메인이다(N1). 없으면 None."""
    server = any(role in core_setup.SERVER_ROLES or role == "server" for role in here)
    lanes = "worker" in here or "coordinator-worker" in here
    if server:
        return "coordinator-worker" if lanes else "coordinator"
    return "worker" if "worker" in here else None


def _automatic_role(world: World) -> str | None:
    here = existing_role(world.existing_roles())
    if here in COORDINATOR_ROLES:
        world.say("this computer is already a coordinator; the installer keeps that role")
        return here
    if here == "worker":
        world.say("this computer is already a worker; the installer keeps that role")
        return "worker"
    found = world.discover()
    if not found and not world.search_complete():
        world.say(NOT_SURE_LINE.format(why="the search was blocked or did not finish"))
        return None
    if found:
        return "worker"
    found = world.discover()  # 쓰기 바로 앞의 둘째 찾기 — 그 사이에 켜진 메인을 놓치지 않는다
    if not found and not world.search_complete():
        world.say(NOT_SURE_LINE.format(why="the second search was blocked or did not finish"))
        return None
    if found:
        return "worker"
    # 찾기가 0대여도 이 컴퓨터의 방화벽 · 어댑터가 응답을 막고 있을 수 있다 — PR8 의 Windows
    # 판정(질의한 인터페이스 · 망 정책 · 어댑터 목록)이 믿을 수 있다고 할 때만 첫 메인이 된다
    # (HIGH-R2-7)
    reliable, reasons = world.main_verdict()
    if not reliable:
        why = "; ".join(reasons) or "the network state could not be trusted"
        world.say(NOT_SURE_LINE.format(why=why))
        return None
    return "coordinator-worker"


def run(args: Args, world: World) -> int:
    """종료 코드를 돌려준다 — 0 은 끝까지 됐다, 1 은 덜 됐다(다시 실행하면 이어진다), 2 는 이 창에서
    안 된다."""
    if world.is_admin():  # 아무것도 하기 전에 — 잠금도 쥐지 않는다
        world.say(ADMIN_WINDOW_LINE)
        return 2
    if args.role is not None and args.role not in ROLES:
        world.say(f"-Role takes one of {', '.join(ROLES)}")
        return 2
    if not world.take_lock():  # mutcheck: win-installer-lock-after-writes
        world.say(BUSY_LINE)
        return 1
    try:
        return _uninstall(world) if args.uninstall else _install(args, world)
    finally:
        world.release_lock()


def version_key(text: str) -> tuple[int, ...] | None:
    """`1.10.0` 같은 판을 숫자로 견준다. 숫자가 아닌 마디가 있으면 None(견주지 않는다)."""
    parts = text.split(".")
    if not parts or not all(p.isascii() and p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)


def _older_than_installed(layout: Layout) -> bool:
    """이 설치기가 이미 깔린 판보다 옛 판인가 — 더 새 판의 작업을 옛 판으로 돌리지 않는다(B8)."""
    if not layout.installed_version or not layout.version:
        return False
    have, mine = version_key(layout.installed_version), version_key(layout.version)
    return have is not None and mine is not None and mine < have


def _install(args: Args, world: World) -> int:
    summary = Summary()
    layout = world.layout()
    if layout.moving_phase in HALF_MOVED:  # mutcheck: win-pairing-into-half-moved-root
        # 옮기다 멈춘 PC — 발견 · 짝짓기 · rcmw 자리 · 설정 찾기 **앞에** 옛 자리와 새 자리를 아는
        # 복구를 먼저 끝낸다. 표지가 `moving` 이면 런타임의 자리 고르기가 막히기 때문이다(C5)
        if (code := _recover_move(world)) != 0:
            return code
        layout = dataclasses.replace(world.layout(), moving_phase=None)
    if layout.upgrade_journal is None and _older_than_installed(layout):
        world.say(
            f"rcm {layout.installed_version} is installed here and this installer is "
            f"{layout.version}, which is older — nothing was changed; use the installer of "
            f"{layout.installed_version} or a newer one"
        )
        return 1
    if layout.upgrade_journal is not None:  # 올리기 일지는 역할을 찾기 전에 그 메인을 이어 올린다
        if args.role == "worker" or args.server or args.pair:  # 조용히 무시하지 않는다(S-MED-4)
            world.say(
                "an unfinished upgrade of this computer's coordinator is waiting; -Role worker, "
                "-Server and -Pair do not apply until it is finished — nothing was changed. "
                "Run the installer again without them"
            )
            return 1
        kept = existing_role(world.existing_roles())
        role = kept if kept in COORDINATOR_ROLES else "coordinator"
        if args.role in COORDINATOR_ROLES:
            role = args.role
    else:
        role = choose_role(args, world)
    if role is None:
        return 1
    if layout.legacy_venv and not world.migrate_legacy_venv():  # 옛 단일 venv 를 판 폴더로(WM60)
        return 1
    try:
        world.install_version_folder()
    except UserStop as e:
        world.say(str(e))
        return 1
    if role in COORDINATOR_ROLES:
        rcmw = world.fetch_rcmw()
        if not rcmw.ok:  # 두지 않고 이유 한 줄, 설치는 이어 간다(WM62)
            world.say(f"the Rust worker for Macs was not installed: {rcmw.reason}")
            summary.lines.append(RCMW_MISSING_LINE)
    facts = world.facts(role)
    for spec in facts.tasks:  # 같은 이름의 다른 작업은 덮지 않는다(WM135)
        why = world.task_conflict(spec.label)
        if why is not None:
            world.say(f"a task named {spec.label} is there and it is not rcm's own: {why}")
            world.say(DELETE_HINT.format(label=spec.label))
            return 1
    if role == "worker" and not world.pair(args, role):
        return 1
    request = _request(args, world, role, layout, facts, summary)
    if request is None:
        return 1
    previous = layout.installed_version
    upgrading = bool(previous and layout.version and previous != layout.version)
    if layout.upgrade_journal is not None:  # 일지는 복구의 입력이다 — 같은 판이어도 복구가 돈다(B6)
        upgrading, previous = True, previous or layout.version
    if upgrading and role in COORDINATOR_ROLES:  # mutcheck: win-move-before-drain
        code = world.upgrade(request, previous, layout.version)  # 잡이 끝난 뒤 그 한 번의 UAC
        if code:
            return code
    else:
        outcome = world.elevate(request)
        if outcome.code != 0:
            for line in outcome.lines:
                world.say(line)
            if outcome.refused:
                world.say("nothing was changed; run the installer again to start from the top")
            return 1
    if (
        request.revert
    ):  # 되돌리기가 끝났다 — 표시를 지운다. 지우지 못하면 다음 실행이 또 되돌린다(WM142)
        try:
            world.clear_revert()
        except OSError as e:
            world.say(f"the mark revert-wanted could not be deleted ({e.strerror or e})")
    if (
        request.admin_key is not None
        and request.admin_key.action == "fetch"
        and world.key_written()
    ):
        try:  # 승격된 단계는 워커 상태를 쓰지 않는다 — 요청이 돌아온 뒤 승격 없이 적는다(R3)
            world.commit_admin_pending()
        except (OSError, ValueError) as e:
            world.say(f"the worker's ssh state was not updated ({e}); it is not needed to go on")
    if request.admin_key is not None and world.admin_wanted():
        if not world.key_written():  # 키를 받지 못한 채 0 으로 끝났다 — 표시는 그대로 둔다(A12)
            world.say(
                "the mark ssh-admin-wanted stays: the administrator key was not written; "
                "run rcm setup --apply-ssh-key from an administrator window"
            )
        else:
            try:  # 승격된 단계가 키를 바꿨다 — 「바꿀 것이 있다」 는 표시를 지운다(WM167)
                world.clear_admin_wanted()
            except OSError as e:
                world.say(f"the mark ssh-admin-wanted could not be deleted ({e.strerror or e})")
    # 마지막에 읽는다 — 등록되지 않은 워커는 끝이 아니다
    if role == "worker" and not world.registered():
        world.say(
            "the worker did not register with the coordinator; the installation is not finished — "
            "run the Windows installer again"
        )
        return 1
    if role in COORDINATOR_ROLES and not world.healthy(role):
        world.say("the coordinator did not answer /api/health with this version yet")
        return 1
    world.tools(role)
    for line in summary.lines:
        world.say(line)
    link = world.web_link()
    if link:
        world.say(f"open the web page of this computer: {link}")
    return 0


def _recover_move(world: World) -> int:
    """옮기다 멈춘 PC 의 복구 — 옮기기만 하는 승격 요청 하나. 끝나면 0, 아니면 1."""
    outcome = world.elevate(world.recovery_request())
    if outcome.code != 0:
        for line in outcome.lines:
            world.say(line)
        world.say("rcm did not finish moving its files; run the Windows installer again")
        return 1
    return 0


def _request(
    args: Args, world: World, role: str, layout: Layout, facts: Facts, summary: Summary
) -> elevated.Request | None:
    """승격된 단계에 맡길 일 전부 — 한 요청이다. 순서는 승격된 쪽이 정한다(옮기기, 되돌리기, 작업,
    방화벽, 망, sshd, 관리자 키)."""
    network: tuple[elevated.NetworkChange, ...] = ()
    keep: tuple[elevated.NetworkChange, ...] = ()
    revert = world.revert_wanted()  # 같은 승격에서 되돌리고 표시를 지운다(WM142)
    keep_all = False
    if revert and role in COORDINATOR_ROLES:
        retired = world.retired_network()
        # 기록을 읽지 못하면 어느 망을 둘지 모른다 — 이번에는 어느 망도 Public 으로 되돌리지 않는다
        keep_all = world.network_unreadable()
        if retired is not None:
            if world.ask(NETWORK_QUESTION.format(name=retired.name), True):
                # 되돌리기가 이 망을 Public 으로 돌리지 않는다(MED-R2-7)
                network = keep = (retired,)
            else:
                summary.lines.append(NETWORK_NO_LINE.format(name=retired.name))
    sshd = key = None
    if role in ("worker", "coordinator-worker") and world.ask(SSHD_QUESTION, True):
        sshd = elevated.SshdSpec(user=facts.user)
        if layout.admin_account:
            key = elevated.AdminKeySpec(action="fetch", config=facts.config)
    if key is None and layout.admin_account and world.admin_key_recorded() and world.admin_wanted():
        key = elevated.AdminKeySpec(action="remove")  # 떠난 뒤의 줄 — 이번에는 새 키가 없다(WM157)
    move = facts.move if layout.old_places and not layout.new_places else None
    if move is None and layout.moving_phase is not None and facts.move is not None:
        move = facts.move  # 멈춘 옮기기는 같은 요청으로 이어 간다
    return elevated.Request(
        run_id=world.new_run_id(),
        user_sid=facts.user_sid,
        tasks=facts.tasks,
        prepare=facts.prepare if role in ("coordinator", "worker") else (),
        port=facts.port if role in (*COORDINATOR_ROLES, "worker") else None,
        network=network,
        keep=keep,
        keep_all=keep_all,
        revert=revert,
        move=move,
        sshd=sshd,
        admin_key=key,
        restart=False,
    )


def _uninstall(world: World) -> int:
    """`-Uninstall` — 기록의 규칙을 지우고(rcm 이 바꾼 범주는 옛 범주로) rcm 줄을 뺀다. rcm 이 깐
    sshd 는 사람이 예라고 할 때만 지운다(기본 아니오, WM100 · WM137)."""
    remove_sshd = world.sshd_installed_by_rcm() and world.ask(SSHD_REMOVE_QUESTION, False)
    facts = world.facts("worker")
    request = elevated.Request(
        run_id=world.new_run_id(),
        user_sid=facts.user_sid,
        mode="revert",
        sshd=elevated.SshdSpec(user=facts.user, action="remove") if remove_sshd else None,
        admin_key=elevated.AdminKeySpec(action="remove") if world.admin_key_recorded() else None,
    )
    outcome = world.elevate(request)
    for line in outcome.lines:
        world.say(line)
    if outcome.code != 0:
        return 1
    for line in world.removal_hints():
        world.say(line)
    return 0


_SERVER = re.compile(r"https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?")
_POOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def parse_args(argv: Sequence[str] | None = None) -> Args:
    """`rcm-install-windows.ps1` 이 넘기는 인자. 값은 평범한 낱말이어야 한다 — 명령 줄 · 화면에
    들어간다. 틀리면 종료 2 다."""
    p = argparse.ArgumentParser(prog="rcm-install-windows", allow_abbrev=False)
    p.add_argument("--role", choices=ROLES)
    p.add_argument("--server", default="")
    p.add_argument("--pair", action="store_true")
    p.add_argument("--lanes", type=int, default=0)
    p.add_argument("--pool", default="")
    p.add_argument("--wheel", default="")
    p.add_argument("--uninstall", action="store_true")
    got = p.parse_args(argv)
    if got.server and _SERVER.fullmatch(got.server) is None:
        p.error("--server takes an address like http://192.0.2.10:8787")
    if got.pool and _POOL.fullmatch(got.pool) is None:
        p.error("--pool takes letters, digits, dot, dash and underscore")
    if got.pair and not got.server:
        p.error("--pair needs --server")
    if got.lanes and not 1 <= got.lanes <= 64:
        p.error("--lanes takes 1 to 64")
    return Args(
        role=got.role,
        server=got.server,
        pair=got.pair,
        lanes=got.lanes,
        pool=got.pool,
        wheel=got.wheel,
        uninstall=got.uninstall,
    )
