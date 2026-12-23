"""한 줄 설치 프로그램의 Python 쪽 (M8 PR3, `docs/m8-workplan.md` §4.1 · §4.10).

서비스 함수 셋(`register_service` · `restart_service` · `remove_service`)은 M9 PR3 과 M10 PR1 이
그대로 부르는 이름이다. 서비스 관리자에 닿는 모든 호출은 `SYSTEM` 하나를 거친다 — 시험이 통째로
바꿔 끼운다.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import hashlib
import json
import ntpath
import os
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from remote_ci_monitor import __version__, elevated, leave_marker, winapi, winfiles, winnet
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import setup as core_setup

try:
    import fcntl
except ImportError:  # Windows — 잠금은 `winfiles` 가 한다(docs/m17-workplan.md §4.2)
    fcntl = None  # type: ignore[assignment]

#: Windows 에는 `os.getuid` 가 없어 -1 을 준다(그 값을 쓰는 길은 PR7 · PR9 가 Windows 갈래를 둔다)
_getuid: Callable[[], int] = getattr(os, "getuid", lambda: -1)


def _run_real(argv: Sequence[str]) -> tuple[int, str]:
    """서비스 관리자 · 사용자 도구를 돌린다 — (종료 코드, 출력). 못 찾으면 127."""
    try:
        # errors="replace": 도구는 제 나라 말로 찍는다(한국어 Windows 의 schtasks 는 cp949).
        # 읽는 쪽이 UTF-8 이면(PYTHONUTF8=1) 못 읽는 바이트에서 죽는다 — 사람에게 보일 글이니
        # 바꿔 적는다
        done = subprocess.run(  # noqa: S603 — argv 는 이 모듈이 만든 목록이다
            list(argv),
            capture_output=True,
            text=True,
            errors="replace",  # mutcheck: install-tool-output-decode-strict
            timeout=60,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return 127, f"{argv[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]}: timed out"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


@dataclass
class System:
    """바깥 세계 — 서비스 함수가 쓰는 것. 시험이 통째로 바꿔 끼운다(실제 서비스 관리자 금지)."""

    run: Callable[[Sequence[str]], tuple[int, str]] = _run_real
    home: Callable[[], Path] = Path.home
    uid: Callable[[], int] = _getuid
    scan: Callable[[], list[Any]] = rcm_setup.scan_services
    #: Windows 작업 스케줄러 갈래(`core_setup.TASK`)가 쓴다. 승격 한 번에 요청을 맡긴다
    elevate: Callable[[elevated.Request], elevated.Outcome] = field(
        default_factory=lambda: lambda req: rcm_setup._elevate(req)  # noqa: SLF001
    )
    #: 프로그램 하나를 승인(UAC)을 받아 돌리고 종료 코드를 준다. 「아니요」면 `OSError`
    run_elevated: Callable[[str, str], int] = field(
        default_factory=lambda: lambda program, arguments: winapi.run_elevated(program, arguments)
    )
    #: 등록된 작업의 XML — 없으면 None, 못 읽으면 `OSError`
    task_xml: Callable[[str], bytes | None] = field(
        default_factory=lambda: lambda label: rcm_setup._task_xml(label)  # noqa: SLF001
    )
    #: 작업의 상태(`Running` · `Ready` …) — 없으면 None, 못 읽어도 None
    task_state: Callable[[str], str | None] = field(
        default_factory=lambda: lambda label: _task_state(label)
    )
    #: 이 계정의 SID
    sid: Callable[[], str] = field(default_factory=lambda: lambda: winapi.user_sid())
    #: 이름 → SID. 못 풀면 `OSError`
    account_sid: Callable[[str], str] = field(default_factory=lambda: winapi.account_sid)
    #: 작업의 프로그램이 rcm 의 파이썬(이 실행의 것이거나 `rcm.exe` 가 옆에 있는 가상환경)인가
    rcm_python: Callable[[str], bool] = field(default_factory=lambda: _is_rcm_python)
    #: 방화벽 규칙 하나를 지금 읽는다 — 없으면 None, 읽지 못하면 `OSError`. 승격은 부르지 않는다(R6)
    firewall_rule: Callable[[str], dict | None] = field(
        default_factory=lambda: lambda name: winnet.Real().firewall_rule(name)
    )
    #: 방화벽 규칙 하나를 **실제로 적용되는 정책**(`ActiveStore`)에서 읽는다(O2) — 메인 교체의 준비
    #: 확인은 이것으로 한다. 그룹 정책이 덮거나 지운 규칙은 준비된 것이 아니다
    active_firewall_rule: Callable[[str], dict | None] = field(
        default_factory=lambda: lambda name: winnet.Real().active_firewall_rule(name)
    )
    #: 이 설치가 작업에 쓰는 `pythonw.exe` — 준비된 작업은 정확히 이것을 띄운다(R5). 없으면 None
    pythonw: Callable[[], str | None] = field(
        default_factory=lambda: lambda: rcm_setup.find_pythonw()
    )
    #: `C:\Windows\System32` — `schtasks` · `cmd` 의 자리(PATH 를 믿지 않는다)
    system_folder: Callable[[], str] = field(default_factory=lambda: winapi.system_folder)
    #: 작업이 멈추기를 기다리는 사이(초) — 시험은 시계를 손으로 민다
    sleep: Callable[[float], None] = time.sleep


def _task_state(label: str) -> str | None:
    try:
        return winnet.Real().task_state(label) if winapi.IS_WINDOWS else None
    except OSError:
        return None


def _is_rcm_python(command: str) -> bool:
    """`pythonw.exe` · `python.exe` 가 rcm 의 가상환경 것인가. 이 실행의 것이거나 같은 폴더에
    `rcm.exe` 가 있다."""
    folder = ntpath.dirname(command)
    if ntpath.normcase(folder) == ntpath.normcase(os.path.dirname(sys.executable)):
        return True
    return os.path.exists(ntpath.join(folder, "rcm.exe"))


SYSTEM = System()


class ServiceError(Exception):
    """서비스를 등록 · 내리기 · 지우지 못했다 — 글은 사람에게 보일 한 줄이다."""


class TaskConflict(ServiceError):
    """같은 이름의 작업이 우리가 놓은 것이 아니다(다른 설정 · 역할 · 모양) — 아무것도 멈추지 않았다
    (M17 PR8 O1)."""


#: 바깥 호출을 하는 스레드마다 「취소됐나」를 묻는 곳 — 메인 교체의 서비스 단계가 자기 스레드에
#: 건다(`cancellable`). 호출이 시작되기 전에 `cancel_point` 가 본다(M17 PR8 X1)
_cancel_local = threading.local()


@contextlib.contextmanager
def cancellable(is_cancelled: Callable[[], bool]):
    """이 스레드의 바깥 호출들이 `is_cancelled()` 가 참이면 시작하지 않게 한다."""
    previous = getattr(_cancel_local, "check", None)
    _cancel_local.check = is_cancelled
    try:
        yield
    finally:
        _cancel_local.check = previous


def cancel_point() -> None:
    """바깥 호출(서비스 관리자 · 작업 스케줄러) 하나를 시작하기 전에 부른다 — 취소됐으면 시작하지
    않고 `ServiceError` 다."""
    check = getattr(_cancel_local, "check", None)
    if check is not None and check():  # mutcheck: win-services-cancel-not-checked
        raise ServiceError("cancelled — the handover is rolling back, so nothing more was started")


def _gui(label: str) -> str:
    return f"{core_setup.gui_domain(SYSTEM.uid())}/{label}"


def _make_log_folder(data: bytes, manager: str) -> None:
    """서비스 파일이 로그를 쓸 폴더를 만든다 — 없으면 launchd · systemd 가 시작하지 못한다."""
    text = data.decode("utf-8", "replace")
    if manager == core_setup.LAUNCHD:
        found = re.search(r"<key>StandardOutPath</key>\s*<string>([^<]+)</string>", text)
    else:
        found = re.search(r"^StandardOutput=append:(.+)$", text, re.M)
    if found:
        Path(found.group(1).strip()).parent.mkdir(parents=True, exist_ok=True)


def _create_exclusive(path: Path, data: bytes) -> None:
    """`cp -n` — 없을 때만 만든다. 그 사이에 생겼으면 덮지 않는다."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def register_service(service_file: Path, *, label: str, manager: str) -> None:
    """서비스 파일을 바이트 그대로 사용자 자리에 두고 올린다(§4.10, 약속 D).

    파일은 `cp -n` + `cmp` 와 같다 — 있는 다른 파일은 덮지 않고 거절한다. launchd 는 올라간 같은
    라벨을 먼저 `bootout` 한다(IN137). 끊을 때 `disable` 했으므로 `enable` 을 먼저 부른 뒤
    `bootstrap` 한다(IN171). systemd 는 `enable --now` 가 아니라 `enable` + `restart` 다 — 도는 옛
    프로세스를 새것으로 바꾼다(IN172)."""
    data = Path(service_file).read_bytes()
    cancel_point()
    if manager == core_setup.TASK:
        _register_task(data, label)
        return
    dest = core_setup.install_path(label, manager, SYSTEM.home())
    dest.parent.mkdir(parents=True, exist_ok=True)
    _make_log_folder(data, manager)
    if not os.path.lexists(dest):
        _create_exclusive(dest, data)
    if dest.read_bytes() != data:
        raise ServiceError(ci.service_differs_line(str(dest)))
    domain = core_setup.gui_domain(SYSTEM.uid())
    cancel_point()
    if manager == core_setup.LAUNCHD:
        loaded, _ = SYSTEM.run(["launchctl", "print", _gui(label)])
        if loaded == 0:
            cancel_point()  # mutcheck: win-launchd-calls-after-cancel
            SYSTEM.run(["launchctl", "bootout", _gui(label)])  # 올라간 옛 일은 먼저 내린다
        cancel_point()  # mutcheck: win-launchd-enable-after-cancel
        code, out = SYSTEM.run(["launchctl", "enable", _gui(label)])  # 끊을 때 `disable` 했다
        if code != 0:  # 켜지 않으면 다시 띄워도 재부팅 뒤에 돌아오지 않는다
            raise ServiceError(ci.enable_failed_line(label, out))
        cancel_point()  # mutcheck: win-launchd-bootstrap-after-cancel
        code, _ = SYSTEM.run(["launchctl", "bootstrap", domain, str(dest)])
        if code != 0:
            raise ServiceError(ci.NO_LOGIN_SESSION)
        return
    unit = core_setup.unit_name(label)
    code, _ = SYSTEM.run(["systemctl", "--user", "daemon-reload"])
    if code != 0:
        raise ServiceError(ci.NO_USER_MANAGER)
    cancel_point()
    code, out = SYSTEM.run(["systemctl", "--user", "enable", unit])
    if code != 0:
        raise ServiceError(ci.enable_failed_line(label, out))
    cancel_point()
    code, out = SYSTEM.run(["systemctl", "--user", "restart", unit])  # 도는 옛 프로세스를 바꾼다
    if code != 0:
        raise ServiceError(ci.systemd_start_line(out))


def restart_service(label: str, *, manager: str) -> None:
    """서비스를 다시 띄운다 — launchd `kickstart -k`, systemd `restart`, 작업 스케줄러 `/End` 다음
    `/Run`."""
    if manager == core_setup.TASK:
        _restart_task(label)
        return
    if manager == core_setup.LAUNCHD:
        code, out = SYSTEM.run(["launchctl", "kickstart", "-k", _gui(label)])
    else:
        code, out = SYSTEM.run(["systemctl", "--user", "restart", core_setup.unit_name(label)])
    if code != 0:
        raise ServiceError(ci.restart_failed_line(label, out))


# ── Windows 작업 스케줄러(`core_setup.TASK`, M17 PR7 · F23) ──────────────────────────────────────

_TASK_LABEL = re.compile(r"[A-Za-z0-9._-]{1,80}")


def _task_label(label: str) -> str:
    """명령 줄에 들어가는 이름이다 — 평범한 글자만 받는다."""
    if _TASK_LABEL.fullmatch(label) is None:
        raise ServiceError(f"{label!r} is not a plain task name")
    return label


_SID_FORM = re.compile(r"S-1-\d+(?:-\d+)+")


def _keeper_facts(raw: bytes) -> core_setup.TaskFacts:
    """작업 XML 이 이 계정의 rcm 지킴이 작업의 꼴인가. 아니면 `ServiceError`."""
    try:
        facts = core_setup.task_facts(raw)
    except ValueError as e:
        raise ServiceError(f"the task is not a task file ({e})") from None
    head = ("-m", core_setup.KEEPER_MODULE)
    if facts.arguments[:2] != head or Path(facts.command.replace("\\", "/")).name.lower() not in (
        "pythonw.exe",
        "python.exe",
    ):
        raise ServiceError("the task is not an rcm keeper task (python -m …worker_keeper)")
    return facts


def _task_failure(out: elevated.Outcome) -> ServiceError:
    parts = [*out.failed, *(line for line in out.lines if line not in out.failed)]
    return ServiceError("\n".join(parts) or "the administrator step failed")


def _register_task(data: bytes, label: str) -> None:
    """작업 파일을 승격 한 번으로 등록한다. 파일은 rcm 이 쓴 그대로여야 한다 — 다시 만든 바이트와
    다르면 (누가 고쳤으면) 등록하지 않는다. 같은 이름의 남의 작업은 승격된 쪽이 덮지 않는다
    (WM42); rcm 지킴이 작업이 인자만 다르면 바꾼다(RC15)."""
    _task_label(label)
    facts = _keeper_facts(data)
    serve = "--role" in facts.arguments and "serve" in facts.arguments
    role = "server" if serve else "worker"
    try:
        again = core_setup.task_xml(
            command=facts.command,
            arguments=facts.arguments,
            user=facts.user,
            label=label,
            role=role,
        )
    except ValueError as e:
        raise ServiceError(f"the task file cannot be written again ({e})") from None
    if again != data:
        raise ServiceError("the task file is not the one rcm writes; it was not registered")
    spec = elevated.TaskSpec(
        label=label,
        role=role,
        user=facts.user,
        command=facts.command,
        arguments=tuple(facts.arguments),
        replace=True,
    )
    request = elevated.Request(run_id=secrets.token_hex(16), user_sid=SYSTEM.sid(), tasks=(spec,))
    why = elevated.problem(request)
    if why is not None:
        raise ServiceError(f"cannot ask for the administrator step: {why}")
    out = SYSTEM.elevate(request)
    if out.code != 0:
        raise _task_failure(out)


def _schtasks_argv(*words: str) -> list[str]:
    return [str(Path(SYSTEM.system_folder()) / "schtasks.exe"), *words]


def _elevated_cmd(*steps: Sequence[str]) -> int:
    """`cmd /c` 하나에 `schtasks` 단계들을 이어 승인(UAC)을 한 번만 받는다."""
    chain = " & ".join(" ".join([f'"{step[0]}"', *step[1:]]) for step in steps)
    cmd = str(Path(SYSTEM.system_folder()) / "cmd.exe")
    return SYSTEM.run_elevated(cmd, f'/d /s /c "{chain}"')


#: 멈췄다고 읽는 상태와, 돌고 있는 동안 읽는 횟수 · 사이(초)
_STOPPED_STATES = ("Ready", "Disabled")
_STOP_LOOKS = 6
_STOP_PAUSE = 1.0


def _stopped(label: str) -> bool:
    """작업이 멈췄다고 **읽었나**. 돌고 있는 동안은 몇 번 기다려 읽고, 읽지 못하면 아니다(M3 ·
    M4 · HIGH-7)."""
    for look in range(_STOP_LOOKS):
        cancel_point()  # mutcheck: win-stopped-query-after-cancel
        state = SYSTEM.task_state(label)
        if state != "Running":
            return state in _STOPPED_STATES
        if look + 1 < _STOP_LOOKS:
            SYSTEM.sleep(_STOP_PAUSE)
    return False


def _stop_task(label: str) -> None:
    """돌고 있는 작업을 멈춘다 — 먼저 승격 없이 `/End`, 그래도 돌고 있으면(또는 읽지 못하면) 승격
    한 번으로 다시. 멈췄다고 읽지 못하면 `ServiceError` — 멈추지 못한 작업을 다시 띄우거나 지우지
    않는다(M3 · M4)."""
    code, out = SYSTEM.run(_schtasks_argv("/End", "/TN", label))
    if _stopped(label):  # `/End` 가 0 으로 끝났어도 읽는다. 돌고 있지 않은 작업의 /End 는 실패한다
        return
    try:
        _elevated_cmd(_schtasks_argv("/End", "/TN", label))
    except OSError as e:
        raise ServiceError(
            f"cannot stop the task {label}: {out.strip() or 'it is still running'} ({e})"
        ) from None
    if not _stopped(label):
        raise ServiceError(
            f"cannot stop the task {label}: it was not seen stopped after /End; end it by hand "
            f"(schtasks /End /TN {label}) and try again"
        )


def _restart_task(label: str) -> None:
    """멈추고 `/Run`. 멈췄다고 읽은 뒤에만 시작한다. 먼저 승격 없이 해 보고, 안 되면 승격 한 번으로
    다시 해 본다."""
    _task_label(label)
    _stop_task(label)
    code, out = SYSTEM.run(_schtasks_argv("/Run", "/TN", label))
    if code == 0:
        return
    try:  # 멈춤은 위에서 읽어 확인했다 — 승격된 쪽은 `/Run` 하나만 한다(HIGH-7)
        again = _elevated_cmd(_schtasks_argv("/Run", "/TN", label))
    except OSError as e:
        raise ServiceError(ci.restart_failed_line(label, f"{out.strip()} ({e})")) from None
    if again != 0:
        raise ServiceError(ci.restart_failed_line(label, out))


def _same_config(a: str, b: str) -> bool:
    def fold(text: str) -> str:
        return ntpath.normcase(ntpath.normpath(text))

    return fold(a) == fold(b)


def prepared_task_problem(label: str, *, role: str, config: Path | str) -> str | None:
    """메인 교체가 승인 없이 `/Run` 할 수 있는 준비된 작업인가 — 맞으면 None, 아니면 까닭 한 줄.

    작업 스케줄러의 XML 을 읽는다(사용자는 자기 작업을 읽는다). 이 계정의 rcm 지킴이 작업이고,
    `role`(`serve` · `worker`)의 줄(대기든 보통이든)이 `config` 를 지켜야 한다. 읽을 수 없으면
    맞다고 하지 않는다. 아무것도 바꾸지 않는다."""
    try:
        _task_label(label)
        raw = SYSTEM.task_xml(label)
    except (OSError, ServiceError) as e:
        return f"cannot read the task {label} ({e})"
    if raw is None:
        return f"no task {label} is registered"
    try:
        facts = _keeper_facts(raw)
    except ServiceError:
        return f"the task {label} is not an rcm keeper task"
    if not SYSTEM.rcm_python(facts.command) or not _same_account(facts.user):
        return f"the task {label} is not an rcm keeper task of this account"
    line = core_setup.keeper_line(facts.arguments)
    if line is None or line.role != role:
        what = "the server" if role == "serve" else "the worker"
        return f"the task {label} does not run {what} the way rcm sets it up"
    if not _same_config(line.config, str(config)):
        return f"the task {label} points at {line.config}, not at {config}"
    return _differs_from_registered(  # mutcheck: win-prepared-ignores-registered-differences
        label, facts, role=role, config=config
    )


def _differs_from_registered(
    label: str, facts: core_setup.TaskFacts, *, role: str, config: Path | str
) -> str | None:
    """등록된 작업이 이 설치가 등록하는 작업과 PR7 의 비교(`elevated.task_differences`)로 같은가 —
    같은 파이썬 · 계정 · 설정 · 권한 · 방아쇠 · 설정값 · 동작 하나. 대기 꼴과 보통 꼴만 달라도
    된다(R5). 다르거나 이 설치가 쓰는 `pythonw.exe` 를 모르면 까닭 한 줄이다."""
    try:
        pythonw = SYSTEM.pythonw()
        mine = SYSTEM.sid()
    except OSError as e:
        return f"cannot tell which account and python rcm registers the task for ({e})"
    if not pythonw:
        return f"cannot tell which pythonw.exe rcm registers, so the task {label} is unchecked"
    kind = "server" if role == "serve" else "worker"

    def account_sid(name: str) -> str:
        cancel_point()  # mutcheck: win-comparison-lookup-after-cancel
        return SYSTEM.account_sid(name)

    forms = []
    for standby in (True, False):
        try:
            xml = core_setup.task_xml(
                command=pythonw,
                arguments=core_setup.keeper_arguments(config, role, standby=standby),
                user=mine,
                label=label,
                role=kind,
            )
        except ValueError as e:
            return f"the task {label} cannot be checked ({e})"
        forms.append(elevated.task_differences(facts, core_setup.task_facts(xml), account_sid))
    if any(not words for words in forms):
        return None
    words = min(forms, key=len)
    return f"the task {label} is not the one rcm registers ({', '.join(words)} differ)"


def prepared_ports_live(
    environ: Mapping[str, str] | None = None,
    *,
    read_rule: Callable[[str], dict | None] | None = None,
) -> list[int]:
    """메인 교체가 승인 없이 쓸 수 있는 서버 포트 — 기록(`installed.json`)이 만들었다고 적은 규칙이
    **지금 실제로 적용되는 정책(ActiveStore)에서도** rcm 이 만든 모양으로 있는 포트(오름차순).
    기록은 설치했었다는 증거일 뿐이다 — 규칙을 밖에서 지우거나 프로필을 바꿨으면 그 포트는
    준비된 것이 아니다(R6). 규칙을 읽지 못하면 `OSError`, 기록에는 있으나 지금 맞지 않는 규칙
    때문에 쓸 수 있는 포트가 하나도 없으면 까닭을 `OSError` 로 말한다. 승격은 부르지 않는다."""
    from remote_ci_monitor import installed

    # mutcheck: win-ports-read-persistent-store
    read = read_rule or SYSTEM.active_firewall_rule
    recorded = installed.prepared_ports(environ)
    ready: list[int] = []
    spoiled: list[str] = []
    for port in recorded:
        why = None
        for name in (f"rcm-tcp-{port}", "rcm-mdns"):
            cancel_point()  # mutcheck: win-firewall-read-after-cancel
            rule = read(name)  # 읽지 못하면 `OSError` — 준비됐다고 하지 않는다
            if rule is None:
                why = f"firewall rule {name} is gone"
            # mutcheck: win-ports-changed-rule-ok
            elif elevated.rule_differences(name, rule, local_address=True):
                why = f"firewall rule {name} is not as rcm made it"
            if why:
                break
        if why is None:
            ready.append(port)
        else:
            spoiled.append(why)
    if recorded and not ready:  # mutcheck: win-prepared-ports-all-spoiled-is-ready
        raise OSError("; ".join(spoiled))
    return ready


def start_prepared_task(label: str, *, role: str, config: Path | str) -> None:
    """준비된 작업을 `config` 로 띄운다 — 돌고 있으면 먼저 멈추고(옛 설정으로 돌던 것), `/Run` 하고,
    돈다고 읽는다. 승인(UAC)은 부르지 않는다: 이 계정의 작업이라 사용자 권한으로 된다. 안 되면
    `ServiceError` — 승격으로 물러서지 않는다(메인 교체 때는 승격을 받을 길이 없다)."""
    from remote_ci_monitor import worker_keeper

    cancel_point()
    why = prepared_task_problem(label, role=role, config=config)
    if why is not None:
        raise ServiceError(why)
    cancel_point()
    end_prepared_task(label)
    cancel_point()
    try:  # 대기 지킴이는 이 표시가 있어야 뜬다 — `/Run` 직전에 쓴다(R4 · R11)
        worker_keeper.activate(role, config)  # mutcheck: win-activation-mark-not-written
    except OSError as e:
        raise ServiceError(f"cannot turn the task {label} on ({e}); it was not started") from None
    cancel_point()
    code, out = SYSTEM.run(_schtasks_argv("/Run", "/TN", label))  # mutcheck: win-handover-elevates
    if code != 0:
        raise ServiceError(ci.restart_failed_line(label, out))
    for look in range(_STOP_LOOKS):
        cancel_point()
        if SYSTEM.task_state(label) == "Running":
            return
        if look + 1 < _STOP_LOOKS:
            SYSTEM.sleep(_STOP_PAUSE)
    raise ServiceError(f"the task {label} was started but not seen running")


def end_prepared_task(label: str) -> None:
    """작업을 `/End` 하고 멈췄다고 읽는다. 승인은 부르지 않는다 — 멈췄다고 읽지 못하면
    `ServiceError`."""
    _task_label(label)
    cancel_point()
    SYSTEM.run(_schtasks_argv("/End", "/TN", label))
    if not _stopped(label):
        raise ServiceError(
            f"the task {label} was not seen stopped after /End (no administrator prompt is "
            f"asked for here); end it by hand with `schtasks /End /TN {label}` and try again"
        )


def end_owned_task(label: str, *, role: str, config: Path | str) -> bool:
    """우리가 놓은 작업이면 `/End` 하고 멈췄다고 읽는다 — 지우지도 승인을 부르지도 않는다. 없으면
    아무것도 하지 않고 False 다. `role` · `config` 가 준비된 작업과 같아야 한다
    (`prepared_task_problem` — 계정 · 파이썬 · 설정 · 역할 · 모양): 다르면 같은 이름의 다른
    작업이므로 `TaskConflict` 이고 아무것도 멈추지 않는다(O1). 멈췄다고 읽지 못하면
    `ServiceError`."""
    _task_label(label)
    cancel_point()
    try:
        raw = SYSTEM.task_xml(label)
    except OSError as e:
        raise ServiceError(f"cannot read the task {label} ({e}); it was not stopped") from None
    if raw is None:
        return False
    why = prepared_task_problem(label, role=role, config=config)
    if why is not None:  # mutcheck: win-end-owned-task-skips-the-comparison
        raise TaskConflict(f"{why}; it was not stopped")
    end_prepared_task(label)
    return True


def _remove_task(label: str, from_inside: bool) -> None:
    """이 계정의 rcm 지킴이 작업이면 멈추고(안에서 부르면 빼고) `/Delete`. 낯선 것은 거절."""
    _task_label(label)
    try:
        raw = SYSTEM.task_xml(label)
    except OSError as e:
        raise ServiceError(f"cannot read the task {label} ({e}); it was not removed") from None
    if raw is None:
        return  # 이미 없다
    facts = _keeper_facts_of(label, raw)
    if not SYSTEM.rcm_python(facts.command) or not _same_account(facts.user):
        raise ServiceError(
            f"the task {label} is not an rcm keeper task of this account; it was not removed"
        )
    if not from_inside:
        _stop_task(label)
    code, out = SYSTEM.run(_schtasks_argv("/Delete", "/TN", label, "/F"))
    if code == 0:
        return
    try:
        again = _elevated_cmd(_schtasks_argv("/Delete", "/TN", label, "/F"))
    except OSError as e:
        raise ServiceError(f"cannot remove the task {label}: {out.strip()} ({e})") from None
    if again != 0:
        raise ServiceError(f"cannot remove the task {label}: {out.strip()}")


def _keeper_facts_of(label: str, raw: bytes) -> core_setup.TaskFacts:
    try:
        return _keeper_facts(raw)
    except ServiceError:
        raise ServiceError(
            f"the task {label} is not an rcm keeper task of this account; it was not removed"
        ) from None


def _same_account(user: str) -> bool:
    if not user:
        return False
    cancel_point()  # mutcheck: win-account-lookup-after-cancel
    try:
        mine = SYSTEM.sid()
        if _SID_FORM.fullmatch(user):
            theirs = user
        else:
            cancel_point()  # mutcheck: win-account-lookup-after-sid-cancel
            theirs = SYSTEM.account_sid(user)
    except OSError:
        return False
    return theirs.casefold() == mine.casefold()


def _in_system_place(entry: Path) -> Path | None:
    folder = rcm_setup.real_path(entry.parent)
    for place in rcm_setup.SYSTEM_SERVICE_PLACES:
        if rcm_setup.real_path(place) == folder:
            return place
    return None


def _is_ours(entry: Path, trusted: Sequence[Path]) -> bool:
    """`SYSTEM.scan()` 이 rcm 서비스로 알아보지 못한 항목 — 라벨 자리에 있는 낯선 파일 — 을 지워도
    되는가(review-m8pr3 #4, 코디네이터 결정 2라운드). 부른 쪽이 넘겨받으려고 믿은 경로이거나 설치
    표지가 그 경로를 적은 것만 지운다. 스캔이 rcm 서비스로 알아본 사용자 자리의 파일은 이 검사를
    거치지 않는다(IN136 — 준비된 사본이 있든 없든 받는다)."""
    if entry in trusted:
        return True
    if not os.path.lexists(entry):
        return True  # 지울 것이 없다
    marker = read_marker(SYSTEM.home() / ".local" / "share" / ci.ROOT_NAME)
    return marker is not None and any(
        f.get("kind") == "service" and f.get("path") == str(entry) for f in marker.files
    )


def remove_service(label: str, *, manager: str, from_inside: bool = False) -> None:
    """라벨의 사용자 자리 서비스를 내리고 그 항목을 지운다(§4.10, 약속 D ② · O).

    지우는 것은 서비스 자리의 항목이다 — 심링크면 링크만 없어진다(IN154). 시스템 자리의 서비스면
    아무것도 부르지 않고 거절한다(IN136). 스캔이 rcm 서비스로 알아본 사용자 자리의 파일은 누가
    두었든 받는다. 알아보지 못한 낯선 파일이면 거절한다(`_is_ours`).
    `from_inside=True` 는 그 서비스 자신의 프로세스가 부를 때라 `bootout` 도 정지도 하지 않고
    `disable` 만 한다(IN135) — 종료 0 은 다시 띄우지 않는다. 작업 스케줄러(Windows)는 이 계정의
    rcm 지킴이 작업만 `/End` · `/Delete` 한다(`_remove_task`)."""
    if manager == core_setup.TASK:
        _remove_task(label, from_inside)
        return
    _remove_service(label, manager, from_inside, ())


def _remove_service(label: str, manager: str, from_inside: bool, trusted: Sequence[Path]) -> None:
    suffix = ".plist" if manager == core_setup.LAUNCHD else ".service"
    mine: list[Path] = []
    recognised: set[Path] = set()
    system_place: Path | None = None
    for found in SYSTEM.scan():
        entry = getattr(found, "entry", None)
        if label not in found.names or entry is None or entry.suffix != suffix:
            continue
        place = _in_system_place(entry)
        if place is not None:
            system_place = place
        else:
            mine.append(entry)
            recognised.add(entry)
    if system_place is not None and not mine:  # 시스템 자리는 건드리지 않는다
        raise ServiceError(ci.system_service_line(label, str(system_place)))
    if not mine:
        fallback = core_setup.install_path(label, manager, SYSTEM.home())
        if os.path.lexists(fallback):
            mine.append(fallback)
    for entry in mine:  # 내리기 전에 — 남의 파일이면 아무것도 부르지 않는다
        if entry not in recognised and not _is_ours(entry, trusted):
            raise ServiceError(ci.not_ours_line(str(entry)))
    unit = core_setup.unit_name(label)
    if not from_inside:  # 안에서 부르면 자기를 멈추지 않는다
        if manager == core_setup.LAUNCHD:
            SYSTEM.run(["launchctl", "bootout", _gui(label)])
        else:
            SYSTEM.run(["systemctl", "--user", "disable", "--now", unit])
    for entry in mine:
        try:
            os.unlink(entry)  # 항목만 — 링크면 링크만 없어진다
        except FileNotFoundError:
            pass
    if from_inside:
        if manager == core_setup.LAUNCHD:
            SYSTEM.run(["launchctl", "disable", _gui(label)])
        else:
            SYSTEM.run(["systemctl", "--user", "disable", unit])
    if manager == core_setup.SYSTEMD:
        SYSTEM.run(["systemctl", "--user", "daemon-reload"])


# ══════════════════════════════════════════════════════════════════════════════
# 바깥 세계 — 프로세스를 띄우는 한 곳(§4.5 · §4.6)
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class Spawn:
    """설치 프로그램이 운영체제에 청하는 프로세스 하나. 관리자 동작 · 사용자 도구 단계 · 읽기
    전용 확인이 모두 이 꼴이다 — 시험은 `Env.spawn` 하나를 바꿔 끼우고 무엇을 청했는지 본다.

    `stdin` 은 `"devnull"` 이거나 `"tty"`(터미널을 물려준다 — 암호를 묻는 `sudo` 만)다.
    `new_session` 은 사용자 도구 단계의 `start_new_session` 이다(IN112)."""

    argv: tuple[str, ...]
    env: Mapping[str, str]
    stdin: str = "devnull"
    new_session: bool = False
    timeout: float | None = 60.0
    #: 표준 입력으로 줄 바이트 — 관리자 쓰기가 내용을 사용자 소유 파일 없이 root 에게 넘긴다
    input: bytes | None = None


def _exec_real(spawn: Spawn, on_line: Callable[[str], None] | None = None) -> tuple[int, str]:
    """(종료 코드, 출력). 못 찾으면 127, 시한을 넘기면 124. `on_line` 이 있으면 줄마다 부른다."""
    argv, env = list(spawn.argv), dict(spawn.env)
    try:
        if spawn.input is not None:  # 터미널의 암호는 sudo 가 /dev/tty 에서 스스로 읽는다
            piped = subprocess.run(  # noqa: S603
                argv, env=env, input=spawn.input, capture_output=True, timeout=spawn.timeout
            )
            text = (piped.stdout + piped.stderr).decode("utf-8", "replace")
            return piped.returncode, text
        if spawn.stdin == "tty":  # 암호는 sudo 가 터미널에서 스스로 읽는다 — 우리는 받지 않는다
            done = subprocess.run(  # noqa: S603
                argv,
                env=env,
                stdin=None,
                stdout=subprocess.PIPE,
                text=True,
                errors="replace",  # mutcheck: install-tty-step-decode-strict
                timeout=spawn.timeout,
                start_new_session=spawn.new_session,
            )
            return done.returncode, done.stdout or ""
        if on_line is None:
            done = subprocess.run(  # noqa: S603
                argv,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",  # mutcheck: install-captured-step-decode-strict
                timeout=spawn.timeout,
                start_new_session=spawn.new_session,
            )
            return done.returncode, (done.stdout or "") + (done.stderr or "")
        proc = subprocess.Popen(  # noqa: S603
            argv,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",  # mutcheck: install-streamed-step-decode-strict
            start_new_session=spawn.new_session,
        )
        seen: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            seen.append(line)
            on_line(line.rstrip("\n"))
        return proc.wait(), "".join(seen)
    except FileNotFoundError:
        return 127, f"{argv[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]}: timed out"
    except OSError as e:
        return 126, f"{argv[0]}: {e.strerror or e}"


def _real_doctor(env: Env, config: Path) -> tuple[int, dict[str, Any] | None]:
    """이 설치의 `rcm doctor --role worker --json` — (종료 코드, 문서). 문서를 못 읽으면 None."""
    rcm = env.root / "current" / "bin" / "rcm"
    argv = (str(rcm), "doctor", "--role", "worker", "--json", "--config", str(config))
    clean = {k: v for k, v in env.environ.items() if k != "SUDO_ASKPASS"}
    code, out = env.spawn(Spawn(argv, clean, "devnull", False, 180.0), None)
    start = out.find("{")
    if start < 0:
        return code, None
    try:
        doc, _ = json.JSONDecoder().raw_decode(out[start:])
    except ValueError:
        return code, None
    return code, doc if isinstance(doc, dict) else None


def _real_ask(prompt: str) -> str | None:
    """한 줄 답. EOF 면 None — 답이 없는 것이다."""
    sys.stderr.write(prompt)
    sys.stderr.flush()
    try:
        line = sys.stdin.readline()
    except (OSError, ValueError):
        return None
    return None if line == "" else line.strip()


def _real_interactive() -> bool:
    try:
        return sys.stdin.isatty()
    except (OSError, ValueError):
        return False


def _real_read_file(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _real_read_bytes(path: str) -> bytes | None:
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


def _real_resolve(name: str) -> str | None:
    """이름의 첫 IP 주소(역방향 조회는 하지 않는다). 못 찾으면 None."""
    try:
        found = socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
    except OSError:
        return None
    return str(found[0][4][0]) if found else None


def _real_listdir(path: str) -> list[str]:
    try:
        return os.listdir(path)
    except OSError:
        return []


def _trusted_admin_path(path: str) -> bool:
    """설정이 준 절대 경로를 관리자 동작으로 받을 수 있나 — 그 파일과 위 폴더가 모두 root 소유이고
    그룹 · 다른 사용자가 쓸 수 없다(§4.5, IN144)."""
    current = Path(path)
    try:
        for entry in (current, *current.parents):
            st = os.lstat(entry)
            if st.st_uid != 0 or st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                return False
    except OSError:
        return False
    return True


@dataclass
class AdminOutcome:
    """관리자 부분(§4.2 의 11)의 결과 — 요약이 읽는다."""

    status: str = "none"  # none | ran | declined | no-sudo | interrupted
    done: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    declined: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)  # 요약에 들어갈 줄
    code: int | None = None  # 끊겼을 때의 종료 코드(128 + 신호 번호)


def _why(code: int, out: str) -> str:
    """실패의 까닭 한 줄 — 출력의 첫 줄이거나 종료 코드다."""
    first = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
    return ci.one_line(first, 120) if first else f"exit {code}"


@dataclass
class _Done:
    """성공한 동작 하나 — 되돌릴 때 필요한 것만 담는다."""

    action: ci.AdminRun | ci.AdminWrite
    mode: str | None = None  # `restore` 쓰기의 사본 규칙(reuse · copy)


@dataclass
class _StepResult:
    ok: bool
    line: str | None = None  # 실패했을 때 요약에 들어갈 줄
    interrupted: bool = False


def sudo_program(env: Env) -> str | None:
    """`sudo` 의 절대 경로 — `SAFE_ADMIN_PATH` 에서만 찾는다(IN144, 검증 2라운드 LOW)."""
    return ci.find_admin_program("sudo", exists=env.lexists, trusted=env.trusted)


class AdminSession:
    """한 번의 승격(§4.5, 약속 E). `sudo -v` 는 한 번이고 암호는 sudo 가 터미널에서 스스로 읽는다 —
    설치 프로그램은 암호를 받지도 넘기지도 않는다. 관리자 동작은 `sudo -n -- <절대 경로 argv>` 다.
    끝나는 모든 길에서 `sudo -k` 로 표를 버린다."""

    def __init__(self, env: Env, marker: ci.Marker | None) -> None:
        self.env = env
        self.marker = marker
        self.every_step = False  # `timestamp_timeout=0` 인 컴퓨터(IN145)
        self.signum: int | None = None
        self.kept: list[str] = []
        self._old: dict[int, Any] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ── 프로세스 ──
    def _clean_env(self) -> dict[str, str]:
        return {k: v for k, v in self.env.environ.items() if k != "SUDO_ASKPASS"}

    def sudo(
        self, args: Sequence[str], *, tty: bool = False, data: bytes | None = None
    ) -> tuple[int, str]:
        program = sudo_program(self.env)
        if program is None:  # 암호를 받는 프로그램은 사용자의 PATH 에서 찾지 않는다
            return 127, f"sudo: not found in {ci.SAFE_ADMIN_PATH}"
        self.env.elevated = True
        spawn = Spawn(
            (program, *args), self._clean_env(), "tty" if tty else "devnull", False, None, data
        )
        return self.env.spawn(spawn, None)

    def admin(self, argv: Sequence[str], data: bytes | None = None) -> tuple[int, str]:
        if self.every_step:  # 이 컴퓨터는 단계마다 암호를 묻는다
            return self.sudo(["--", *argv], tty=True, data=data)
        return self.sudo(["-n", "--", *argv], data=data)

    def check(self, check: ci.AdminCheck) -> tuple[bool, str]:
        if check.admin:
            code, out = self.admin(check.argv)
        else:
            code, out = self.env.spawn(
                Spawn(tuple(check.argv), self._clean_env(), "devnull", False, 60.0), None
            )
        if code not in check.ok_codes:
            return False, _why(code, out)
        if re.search(check.expect, out) is None:
            return False, "the output did not match"
        return True, ""

    # ── 신호(IN163) ──
    def _on_signal(self, signum: int, frame: Any) -> None:
        if self.signum is None:
            self.signum = signum

    def _hold_signals(self) -> None:
        if threading.current_thread() is not threading.main_thread():
            return
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with contextlib.suppress(ValueError, OSError):
                self._old[number] = signal.signal(number, self._on_signal)

    def _release_signals(self) -> None:
        for number, handler in self._old.items():
            with contextlib.suppress(ValueError, OSError):
                signal.signal(number, handler)
        self._old.clear()

    # ── 시작과 끝 ──
    def begin(self) -> str:
        """`no-sudo` · `declined` · `interrupted` · `ok`. 암호를 물을 수 있는 호출은 이 `sudo -v`
        하나뿐이다. 안전한 경로에 `sudo` 가 없으면 아무것도 부르지 않고 그렇다고 알린다."""
        if sudo_program(self.env) is None:
            return "no-sudo"
        self._hold_signals()
        code, _ = self.sudo(["-v"], tty=True)
        if self.signum in (signal.SIGTERM, signal.SIGHUP):  # 거절이 아니라 중단이다
            return "interrupted"
        if code != 0:  # 틀린 암호 · 터미널 없음 · 암호 입력 중의 Ctrl-C 는 거절이다
            self.signum = None
            return "declined"
        if self.signum is not None:
            return "interrupted"
        code, _ = self.sudo(["-n", "-v"])
        if code != 0:
            self.every_step = True
            self.env.say(ci.SUDO_EVERY_STEP)
        else:
            self._thread = threading.Thread(target=self._keepalive, daemon=True)
            self._thread.start()
        return "ok"

    def _keepalive(self) -> None:
        while not self._stop.wait(ci.KEEPALIVE_SECONDS):
            self.sudo(["-n", "-v"])

    def end(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        with contextlib.suppress(Exception):
            self.sudo(["-k"])
        self._release_signals()

    # ── 단계 하나 ──
    def run_step(self, step: ci.PlannedStep) -> _StepResult:
        done: list[_Done] = []
        failure: tuple[str, str] | None = None
        skipped = False
        for planned in step.actions:
            if self.signum is not None:  # 남은 동작은 돌리지 않는다
                skipped = True
                break
            failure = self._do(planned, done)
            if failure is not None:
                break
        if failure is None and not skipped:
            self._keep_originals(done)
            return _StepResult(True)
        self._rollback(done)
        if self.signum is not None:
            return _StepResult(False, None, True)
        assert failure is not None
        return _StepResult(False, ci.step_failed_line(step.name, *failure))

    def _do(self, planned: ci.PlannedAction, done: list[_Done]) -> tuple[str, str] | None:
        """동작 하나 — 실패하면 (동작, 까닭). 실패한 동작 자신의 `undo` 는 쌓지 않는다."""
        a = planned.action
        if isinstance(a, ci.AdminCheck):
            ok, why = self.check(a)
            return None if ok else (ci.describe_check(a), why)
        if isinstance(a, ci.AdminRun):
            code, out = self.admin(a.argv)
            if code != 0 and a.fallback:
                code, out = self.admin(a.fallback)
            if code != 0:
                return ci.join_argv(a.argv), _why(code, out)
            done.append(_Done(a))
            return None
        return self._write(a, planned.mode, done)

    def _write(
        self, a: ci.AdminWrite, mode: str | None, done: list[_Done]
    ) -> tuple[str, str] | None:
        """root 가 만든 root 만의 임시 폴더에 내용을 표준 입력으로 쓰고, 거기서 `install` 로 둔 뒤
        `cmp` 로 견주고 폴더를 지운다. 사용자 소유 경로는 root 가 열지 않는다."""
        label = f"write {a.path}"
        undo_copy = ci.undo_copy(a.path)
        if a.undo == "restore":
            if mode == "blocked":  # 앞선 실행이 죽으며 남긴 원본일 수 있다 — 아무것도 하지 않는다
                return label, ci.blocked_why(undo_copy)
            if mode == "copy":
                code, out = self.admin((ci.CP_BIN, "-p", a.path, undo_copy))
                if code != 0:
                    return label, _why(code, out)
        code, out = self.admin((ci.MKTEMP_BIN, "-d", ci.ROOT_TMP_TEMPLATE))
        folder = out.strip().splitlines()[-1].strip() if out.strip() else ""
        if code != 0 or not ci.root_tmp_name_ok(folder):
            if code == 0 and ci.root_tmp_name_removable(folder):
                self.admin((ci.RM_BIN, "-rf", folder))
            return label, self._failed_before_install(a, mode, _why(code or 1, out))
        staged = f"{folder}/content"
        try:
            code, out = self.admin((ci.TEE_BIN, staged), a.content)
            if code == 0:
                code, out = self.admin(
                    (ci.INSTALL_BIN, "-m", f"{a.mode:04o}", "-o", "root", staged, a.path)
                )
                installed = code == 0
            else:
                installed = False
            if not installed:
                return label, self._failed_before_install(a, mode, _why(code, out))
            same, out = self.admin((ci.CMP_BIN, staged, a.path))
        finally:
            gone, _ = self.admin((ci.RM_BIN, "-rf", folder))
            if gone != 0:
                self.env.say(f"could not remove the temporary folder {folder} — remove it yourself")
        if same == 0:
            done.append(_Done(a, mode))
            return None
        differs = same == 1
        fixed = self._remove_bad_write(a, mode)
        if a.undo == "restore":
            if differs:
                return label, ci.WRITE_DIFFERS_RESTORED if fixed else ci.WRITE_DIFFERS_NOT_RESTORED
            return label, ci.WRITE_UNCHECKED_RESTORED if fixed else ci.WRITE_UNCHECKED_NOT_RESTORED
        if differs:
            return label, ci.WRITE_DIFFERS if fixed else ci.WRITE_DIFFERS_KEPT
        return label, ci.WRITE_UNCHECKED if fixed else ci.WRITE_UNCHECKED_KEPT

    def _failed_before_install(self, a: ci.AdminWrite, mode: str | None, why: str) -> str:
        """파일을 두기 전에 실패했다. 사본에서 되돌리지 못했으면 그것도 말하고 경로를 남긴다."""
        if self._undo_in_write(a, mode):
            return why
        self._note_kept(a.path)
        return f"{why} — {ci.WRITE_NOT_RESTORED}"

    def _remove_bad_write(self, a: ci.AdminWrite, mode: str | None) -> bool:
        """견주기가 틀린 파일을 두지 않는다. 지우지 못하면 그 경로를 남긴 것으로 적는다."""
        if a.undo == "remove":
            code, _ = self.admin((ci.RM_BIN, "-f", a.path))
            if code != 0:
                self._note_kept(a.path)
                return False
            return True
        if self._undo_in_write(a, mode):
            return True
        self._note_kept(a.path)
        return False

    def _undo_in_write(self, a: ci.AdminWrite, mode: str | None) -> bool:
        """이 동작 안의 정리 — 되돌림이 아니다. `restore` 쓰기는 원래 파일을 사본에서 되돌린다.
        되돌렸으면(할 일이 없었어도) True, 되돌리지 못했으면 False."""
        if a.undo != "restore":
            return True
        if mode == "copy":
            back, _ = self.admin((ci.MV_BIN, ci.undo_copy(a.path), a.path))
            if back != 0:
                self._keep(a.path)
            return back == 0
        if mode == "reuse":
            code, _ = self.admin((ci.CP_BIN, "-p", ci.before_copy(a.path), a.path))
            return code == 0
        return True

    # ── 원래 파일을 잃지 않는다(사본 규칙 4) ──
    def _note_kept(self, copy: str) -> None:
        if copy not in self.kept:
            self.kept.append(copy)
        if self.marker is not None and copy not in self.marker.kept:
            self.marker.kept.append(copy)

    def _keep(self, path: str) -> str:
        """`.rcm-install-undo` 를 `.rcm-install-before` 로 남긴다 — `ln` 은 덮어쓰지 않고, 이름이
        생겼을 때만 `.rcm-install-undo` 를 지운다. 생기지 않았으면 그 사본이 남긴 사본이다."""
        before, undo_copy = ci.before_copy(path), ci.undo_copy(path)
        self.admin((ci.LN_BIN, undo_copy, before))
        if self.env.lexists(before):
            self.admin((ci.RM_BIN, "-f", undo_copy))
            copy = before
        else:
            copy = undo_copy
        self._note_kept(copy)
        return copy

    def _keep_originals(self, done: list[_Done]) -> None:
        for d in done:
            a = d.action
            if not isinstance(a, ci.AdminWrite) or a.undo != "restore":
                continue
            copy = self._keep(a.path) if d.mode == "copy" else ci.before_copy(a.path)
            self._note_kept(copy)
            self.env.say(ci.kept_line(a.path, copy))

    # ── 되돌림(약속 N (마) · 약속 V) ──
    def _undo_of(self, d: _Done) -> tuple[str, tuple[str, ...], str] | None:
        a = d.action
        if isinstance(a, ci.AdminRun):
            if a.undo is None:
                return None
            text = ci.join_argv(a.undo)
            return text, tuple(a.undo), text
        if a.undo == "remove":
            return f"remove {a.path}", (ci.RM_BIN, "-f", a.path), a.path
        if d.mode == "reuse":
            return f"restore {a.path}", (ci.CP_BIN, "-p", ci.before_copy(a.path), a.path), a.path
        return f"restore {a.path}", (ci.MV_BIN, ci.undo_copy(a.path), a.path), a.path

    def _kept_for(self, d: _Done) -> str | None:
        """되돌리지 못한 `restore` 쓰기의 원래 파일을 담은 사본(없으면 None)."""
        a = d.action
        if not isinstance(a, ci.AdminWrite) or a.undo != "restore":
            return None
        if d.mode == "copy":
            return self._keep(a.path)
        before = ci.before_copy(a.path)
        self._note_kept(before)
        return before

    def _rollback(self, done: list[_Done]) -> None:
        failed_before = False
        for d in reversed(done):
            undo = self._undo_of(d)
            if undo is None:
                continue
            what, argv, left = undo
            guard = d.action.undo_guard
            if guard is not None:
                reason = None
                if failed_before:
                    reason = "an undo before it failed"
                else:
                    ok, _ = self.check(guard)
                    if not ok:
                        reason = f"{ci.join_argv(guard.argv)} did not pass"
                if reason is not None:
                    kept = self._kept_for(d)
                    self.env.say(ci.undo_skipped_line(what, reason))
                    self.env.say(ci.left_in_place_line(left, kept))
                    continue
            code, out = self.admin(argv)
            if code == 0:
                if d.mode == "reuse":
                    self._note_kept(ci.before_copy(d.action.path))  # type: ignore[union-attr]
                self.env.say(ci.undone_line(what))
            else:
                failed_before = True
                kept = self._kept_for(d)
                self.env.say(ci.undo_failed_line(what, _why(code, out), left, kept))


def run_admin(
    env: Env, steps: Sequence[ci.PlannedStep], marker: ci.Marker | None = None
) -> AdminOutcome:
    """관리자 부분(§4.2 의 11) — `sudo -v` 한 번, 단계마다 `sudo -n --`, 끝에 `sudo -k`.
    한 단계가 실패해도 다음 단계는 선다(약속 N (라)). 신호는 (바) 대로 되돌린 뒤 멈춘다."""
    out = AdminOutcome()
    if not steps:
        return out
    session = AdminSession(env, marker)
    try:
        state = session.begin()
        if state == "no-sudo":
            out.status = "no-sudo"
            out.declined = [s.name for s in steps]
            out.lines.append(ci.no_sudo_line(out.declined))
            return out
        if state == "declined":
            out.status = "declined"
            out.declined = [s.name for s in steps]
            out.lines.append(ci.declined_line(out.declined))
            return out
        if state == "interrupted":
            out.status = "interrupted"
            out.code = ci.signal_exit_code(session.signum or 0)
            env.say(ci.interrupted_after_line("the password prompt"))
            return out
        out.status = "ran"
        for step in steps:
            result = session.run_step(step)
            if result.ok:
                out.done.append(step.name)
            else:
                out.failed.append(step.name)
                if result.line:
                    out.lines.append(result.line)
            if result.interrupted:
                env.say(ci.interrupted_line(step.name))
                break
            if session.signum is not None:
                env.say(ci.interrupted_after_line(step.name))
                break
        if session.signum is not None:
            out.status = "interrupted"
            out.code = ci.signal_exit_code(session.signum)
    finally:
        session.end()
        if marker is not None and session.kept:
            with contextlib.suppress(OSError):
                if env.root.is_dir() and not env.root.is_symlink():
                    write_marker(env.root, marker)
    return out


# ══════════════════════════════════════════════════════════════════════════════
# 설치 흐름 (§4.1 · §4.2)
# ══════════════════════════════════════════════════════════════════════════════

ROLES = ("client", "worker", "coordinator-worker", "coordinator")
SERVER_ROLES = ("coordinator", "coordinator-worker")
POLL_SECONDS = 2.0


class UsageError(Exception):
    """명령줄이 틀렸다 — 종료 2, 아무것도 만들지 않는다."""


class LinkError(Exception):
    """로그인 링크를 만들지 못했다 — 글은 사람에게 보일 까닭이다."""


class Busy(Exception):
    """다른 설치가 같은 컴퓨터에서 돌고 있다 — 종료 1."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        raise UsageError(message)

    def exit(self, status: int = 0, message: str | None = None) -> Any:
        raise UsageError(message or "usage")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    """설치 프로그램의 일곱 플래그(§4.1). 줄인 옵션 · 코드 · 암호 · 토큰 플래그는 없다(IN29)."""
    p = _Parser(prog="rcm-install", add_help=False, allow_abbrev=False)
    p.add_argument("--role", choices=ROLES)
    p.add_argument("--server", metavar="URL")
    p.add_argument("--pair", action="store_true")
    p.add_argument("--pool", metavar="NAME")
    p.add_argument("--lanes", type=int, metavar="N")
    p.add_argument("--bind", metavar="ADDR")
    p.add_argument("--remove", action="store_true")
    return p.parse_args(list(argv))


def _real_venv_version(venv: Path) -> str | None:
    code, out = _run_real(
        [
            str(venv / "bin" / "python"),
            "-I",
            "-c",
            "import remote_ci_monitor as m; print(m.__version__)",
        ]
    )
    return out.strip() if code == 0 else None


def _real_build_venv(root: Path, version: str, wheel: Path | None, python: str) -> None:
    if wheel is None:
        raise ServiceError("no wheel to install")
    venv = root / "versions" / version / "venv"
    for argv in (
        [python, "-m", "venv", str(venv)],
        [
            str(venv / "bin" / "python"),
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--no-index",
            "--disable-pip-version-check",
            str(wheel),
        ],
    ):
        code, out = _run_real(argv)
        if code != 0:
            raise ServiceError(f"could not build the virtual environment: {ci.one_line(out)}")


def _real_handover(env: Env, venv: Path, argv: Sequence[str]) -> int:
    python = str(venv / "bin" / "python")
    os.execv(python, [python, "-m", "remote_ci_monitor.install", *argv])  # noqa: S606
    return ci.EXIT_FAILED  # 닿지 않는다


def _real_registered(config: Path) -> bool:
    """짝지은 워커의 상태 파일이 registered 이고 새것인가 — 짝짓지 않은 설정은 알 수 없어 참이다."""
    from remote_ci_monitor import pair_state
    from remote_ci_monitor.config import load_worker_config

    try:
        cfg = load_worker_config(config, environ={})
    except Exception:  # noqa: BLE001
        return False
    if not cfg.pair_id:
        return True
    path = Path(cfg.data_dir).expanduser() / pair_state.PAIR_STATE_DIR / f"{cfg.pair_id}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        at = pair_state._parse_iso(doc.get("updated_at"))
    except (OSError, ValueError):
        return False
    fresh = at is not None and (datetime.now(UTC) - at).total_seconds() < 180
    return bool(fresh and doc.get("registration") == "registered")


def _real_read_log(path: Path) -> str:
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 8192))
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return ""


def _real_hello(config: Path) -> bool:
    from remote_ci_monitor import client as rcm_client
    from remote_ci_monitor.config import load_client_config, load_worker_config
    from remote_ci_monitor.core import pairing as cpair

    try:
        kind = ci.kinds_of(tomllib.loads(config.read_text(encoding="utf-8")))
        cfg = (
            load_worker_config(config, environ={})
            if kind == "worker"
            else load_client_config(config, environ={})
        )
        if not cfg.pair_secret:
            return True  # 짝지은 설정이 아니면 서버 확인이 없다 — 토큰이 그대로 쓰인다
        parsed = cpair.parse_pair_secret(cfg.pair_secret)
        if parsed is None:
            return False
        pair_id, key = parsed
        return rcm_client.pair_hello(cfg.server, pair_id, key).verdict == "ok"
    except Exception:  # noqa: BLE001
        return False


def _real_jobs_running(config: Path) -> bool | None:
    """도는 잡이 있는가. **모르면 None** 이다 — 데이터베이스가 없거나 읽을 수 없거나 깨졌거나 `jobs`
    표가 없을 때 「없다」 고 답하면 도는 잡 위에서 코디네이터를 내리게 된다(review-m8pr3 #1).
    업로드 중 · 실행 중 · 취소하는 중이 모두 도는 잡이다."""
    import sqlite3

    from remote_ci_monitor.config import load_server_config
    from remote_ci_monitor.core.model import BUSY_STATES, UPLOADING

    states = sorted(BUSY_STATES | {UPLOADING})
    try:
        cfg = load_server_config(config, environ={}, check_tools=False)
        db = cfg.data_dir / "rcm.sqlite3"
        if not db.is_file():
            return None
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            marks = ",".join("?" * len(states))
            row = con.execute(
                f"SELECT COUNT(*) FROM jobs WHERE state IN ({marks})",  # noqa: S608
                states,
            ).fetchone()
        finally:
            con.close()
        return bool(row and row[0])
    except Exception:  # noqa: BLE001 — 모르면 모른다고 답한다
        return None


RELEASE_API = "https://api.github.com/repos/monocsp/remote_ci_monitor/releases/tags/v{version}"
RELEASE_PREFIX = "https://github.com/monocsp/remote_ci_monitor/releases/download/v{version}/"
MAX_ASSET_BYTES = 64 * 1024 * 1024


def _real_release_asset(version: str, name: str) -> bytes | None:
    """릴리스 `v<version>` 의 자산 `name` 의 바이트 — 정확한 이름 · 주소 앞부분 · API `digest` 를
    견줘 맞을 때만 준다(§4.7). `SHA256SUMS` 는 신뢰의 뿌리라 `digest` 가 꼭 있어야 한다.
    받지 못하거나
    견줘 틀리면 None 이다."""
    import urllib.request

    try:
        request = urllib.request.Request(  # noqa: S310
            RELEASE_API.format(version=version),
            headers={"Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(request, timeout=30) as resp:  # noqa: S310
            doc = json.loads(resp.read(4 * 1024 * 1024))
        asset = next((a for a in doc.get("assets") or [] if a.get("name") == name), None)
        url = asset.get("browser_download_url") if isinstance(asset, dict) else None
        if not isinstance(url, str) or not url.startswith(RELEASE_PREFIX.format(version=version)):
            return None
        with urllib.request.urlopen(url, timeout=120) as resp:  # noqa: S310
            data = resp.read(MAX_ASSET_BYTES + 1)
        if len(data) > MAX_ASSET_BYTES:
            return None
        digest = asset.get("digest")
        if isinstance(digest, str) and digest.startswith("sha256:"):
            if digest[7:].lower() != hashlib.sha256(data).hexdigest():
                return None
        elif name == ci.SUMS_ASSET:
            return None
        return data
    except Exception:  # noqa: BLE001 — 못 받는 것은 모두 「없다」 다
        return None


def _server_url(config: Path) -> str:
    """이 컴퓨터에서 코디네이터에 닿는 주소 — 모든 주소에 묶였으면 루프백이다."""
    from remote_ci_monitor.config import load_server_config

    cfg = load_server_config(config, environ={}, check_tools=False)
    host = "127.0.0.1" if cfg.server.bind in ("0.0.0.0", "", "::") else cfg.server.bind
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{cfg.server.port}"


def _real_health_version(config: Path) -> str | None:
    """`GET /api/health` 가 200 으로 답한 서버의 판. 답이 없거나 200 이 아니면 None."""
    import urllib.request

    try:
        with urllib.request.urlopen(  # noqa: S310
            f"{_server_url(config)}/api/health", timeout=3
        ) as resp:
            if resp.status != 200:
                return None
            version = json.loads(resp.read(65536)).get("version")
            return version if isinstance(version, str) else None
    except Exception:  # noqa: BLE001
        return None


def _real_healthy(config: Path) -> bool:
    """이 판(`__version__`)으로 health 가 답하는가 — 올라갔다는 것만으로는 「됐다」 가 아니다."""
    return _real_health_version(config) == __version__


@dataclass
class Env:
    """바깥 세계 — 시험이 칸마다 바꿔 끼운다. 기본값이 진짜 컴퓨터다."""

    home: Path = field(default_factory=Path.home)
    platform: str = sys.platform
    environ: dict[str, str] = field(default_factory=lambda: dict(os.environ))
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    version: str = __version__
    python: str = sys.executable
    world: Callable[[], Any] = rcm_setup.World
    setup_run: Callable[[Any, Any], int] = rcm_setup.run
    scan: Callable[[], list[Any]] = lambda: SYSTEM.scan()  # noqa: E731
    build_venv: Callable[[Path, str, Path | None, str], None] = _real_build_venv
    venv_version: Callable[[Path], str | None] = _real_venv_version
    handover: Callable[[Any, Path, Sequence[str]], int] = _real_handover
    clock: Callable[[], float] = field(default=lambda: __import__("time").monotonic())
    sleep: Callable[[float], None] = field(default=lambda s: __import__("time").sleep(s))
    registered: Callable[[Path], bool] = _real_registered
    read_log: Callable[[Path], str] = _real_read_log
    hello: Callable[[Path], bool] = _real_hello
    ticket_link: Callable[[Path | None, Any], str] = lambda config, env: make_link(  # noqa: E731
        config, environ=env.environ, is_local=env.is_local, notes=env.link_notes
    )
    #: 이 컴퓨터의 주소인가 — SSH 로 설치한 코디네이터의 링크가 서버 주소를 고를 때(§4.16)
    is_local: Callable[[str], bool] = rcm_setup.is_local_address
    #: 링크를 만들면서 생긴 안내 줄 — 링크 줄 다음에 낸다
    link_notes: list[str] = field(default_factory=list)
    #: 릴리스 자산의 바이트(받은 곳에서 digest 를 견준 것) — 못 받으면 None(§4.7)
    release_asset: Callable[[str, str], bytes | None] = _real_release_asset
    #: `GET /api/health` 가 답하는 판. None 이면 `healthy` 로 알아낸다(`served_version`)
    health_version: Callable[[Path], str | None] | None = None
    #: 코디네이터의 HTTP — 올리기가 whoami · status · pause · resume 에 쓴다(§4.8)
    api: Callable[[Path], Any] = lambda config: _RealApi(config)  # noqa: E731
    jobs_running: Callable[[Path], bool | None] = _real_jobs_running
    healthy: Callable[[Path], bool] = _real_healthy
    #: 프로세스를 띄우는 한 곳 — 관리자 동작 · 사용자 도구 단계 · 읽기 전용 확인(§4.5)
    spawn: Callable[[Spawn, Callable[[str], None] | None], tuple[int, str]] = _exec_real
    #: 도구 계획을 읽는 doctor — (종료 코드, 문서)
    doctor: Callable[[Any, Path], tuple[int, dict[str, Any] | None]] = _real_doctor
    ask: Callable[[str], str | None] = _real_ask
    interactive: Callable[[], bool] = _real_interactive
    lexists: Callable[[str], bool] = os.path.lexists
    read_file: Callable[[str], str | None] = _real_read_file
    #: 관리자가 쓴 파일을 **사용자 권한으로** 되읽는다 — 임시 파일이 바뀌지 않았는지 본다(§4.5)
    read_bytes: Callable[[str], bytes | None] = _real_read_bytes
    listdir: Callable[[str], list[str]] = _real_listdir
    resolve: Callable[[str], str | None] = _real_resolve
    trusted: Callable[[str], bool] = _trusted_admin_path
    user: Callable[[], str] = getpass.getuser
    uid: Callable[[], int] = _getuid
    #: `sudo` 를 부른 적이 있다 — 끝나는 모든 길에서 `sudo -k` 를 다시 부른다(IN82)
    elevated: bool = False

    @property
    def root(self) -> Path:
        return self.home / ".local" / "share" / ci.ROOT_NAME

    @property
    def lock_path(self) -> Path:
        return self.home / ".local" / "share" / ci.LOCK_NAME

    @property
    def bin_link(self) -> Path:
        return self.home / ".local" / "bin" / "rcm"

    def served_version(self, config: Path) -> str | None:
        """코디네이터의 `/api/health` 가 답하는 판. 답이 없으면 None. `health_version` 을 끼우지
        않았으면 `healthy` 가 이 판으로 답하는가로 알아낸다(진짜 `healthy` 는 판을 견주므로
        진짜일 때는 판을 직접 읽는다)."""
        if self.health_version is not None:
            return self.health_version(config)
        if self.healthy is _real_healthy:
            return _real_health_version(config)
        return self.version if self.healthy(config) else None

    def say(self, line: str, *, stream: str = "err", log: str | None = None) -> None:
        """한 줄을 터미널에 내고 설치 로그에도 남긴다. 로그에 남길 글이 따로 있으면 `log` 다."""
        (self.out if stream == "out" else self.err).write(line + "\n")
        (self.out if stream == "out" else self.err).flush()
        self.log(line if log is None else log)

    def log(self, line: str) -> None:
        path = self.root / ci.LOG_NAME
        if not self.root.is_dir() or self.root.is_symlink():
            return
        with contextlib.suppress(OSError):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")


# ── 표지 · 설치 자리 ──────────────────────────────────────────────────────────


def read_marker(root: Path) -> ci.Marker | None:
    try:
        return ci.parse_marker((root / ci.MARKER_NAME).read_text(encoding="utf-8"))
    except OSError:
        return None


def write_marker(root: Path, marker: ci.Marker) -> None:
    """임시 파일에 쓰고 fsync 한 뒤 rename 한다 — 반쯤 쓴 표지가 남지 않는다."""
    fd, tmp = tempfile.mkstemp(prefix=".marker-", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(marker.text())
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, root / ci.MARKER_NAME)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def root_state(root: Path) -> str:
    """`none` · `empty` · `marked` · `unmarked` · `link`."""
    if root.is_symlink():
        return "link"
    if not root.exists():
        return "none"
    if not root.is_dir():
        return "unmarked"
    if read_marker(root) is not None:
        return "marked"
    return "empty" if not any(root.iterdir()) else "unmarked"


@contextlib.contextmanager
def locked(env: Env) -> Iterator[None]:
    """설치 자리 밖의 잠금 — 기다리지 않는다(§4.1). 다른 실행이 쥐고 있으면 `Busy`."""
    path = env.lock_path
    path.parent.mkdir(parents=True, exist_ok=True)
    if winapi.IS_WINDOWS:
        held = winfiles.try_lock(path)
        if held is None:
            raise Busy(ci.ANOTHER_RUNNING)
        try:
            yield
        finally:
            winfiles.unlock(held)
        return
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Busy(ci.ANOTHER_RUNNING) from None
        yield
    finally:
        os.close(fd)


def _inside(path: Path, root: Path) -> bool:
    real, base = Path(os.path.realpath(path)), Path(os.path.realpath(root))
    return real == base or base in real.parents


def prune_versions(root: Path, current: str | None, previous: str | None) -> None:
    """쓰고 있는 판과 그 앞 판을 뺀 `versions/` 의 나머지를 지운다. 자리 안의 폴더만 지우고 심링크는
    따라가지 않고 링크만 지운다(IN121)."""
    folder = root / "versions"
    if not folder.is_dir():
        return
    for name in ci.versions_to_prune([p.name for p in folder.iterdir()], current, previous):
        entry = folder / name
        if entry.is_symlink():
            entry.unlink()
        elif entry.is_dir() and _inside(entry, root):
            shutil.rmtree(entry)


def prune_python(root: Path, keep: str | None) -> None:
    """남기는 독립 Python 폴더와 어느 venv 의 `pyvenv.cfg` 가 가리키는 폴더를 뺀 나머지를
    지운다(§4.1). 자리 안의 폴더만 지우고 심링크는 따라가지 않는다. 복사하다 죽은
    `.tmp-<pid>` 도 지운다."""
    folder = root / "python"
    if not folder.is_dir() or folder.is_symlink():
        return
    homes: list[Path] = []
    for cfg in (root / "versions").glob("*/venv/pyvenv.cfg"):
        with contextlib.suppress(OSError):
            found = re.search(r"^home\s*=\s*(.+)$", cfg.read_text(encoding="utf-8"), re.M)
            if found:
                homes.append(Path(os.path.realpath(found.group(1).strip())))
    keep_real = Path(os.path.realpath(keep)) if keep else None
    for entry in folder.iterdir():
        if entry.is_symlink() or not entry.is_dir():
            continue
        real = Path(os.path.realpath(entry))
        if keep_real is not None and (real == keep_real or keep_real.is_relative_to(real)):
            continue
        if not entry.name.startswith(".tmp-") and any(h.is_relative_to(real) for h in homes):
            continue
        if _inside(entry, root):
            shutil.rmtree(entry, ignore_errors=True)


_PY_NAME = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")


def _check_standalone(env: Env) -> tuple[Path, str, str] | str | None:
    """sh 가 받아 둔 독립 Python — 없으면 None, 쓸 수 있으면 (폴더, 판, target), 아니면 거절하는
    줄. 폴더는 지금 도는 Python 이 들어 있는 곳이어야 한다(바깥 환경 변수가 다른 폴더를
    가리키지 못한다)."""
    raw = env.environ.get("RCM_INSTALL_STANDALONE")
    if not raw:
        return None
    version = env.environ.get("RCM_INSTALL_PY_VERSION", "")
    target = env.environ.get("RCM_INSTALL_PY_TARGET", "")
    src = Path(raw)
    if not (_PY_NAME.match(version) and _PY_NAME.match(target)):
        return (
            "rcm-install: the standalone Python has no usable version or target — nothing installed"
        )
    if src.is_symlink() or not src.is_dir() or not _inside(Path(env.python), src):
        return (
            "rcm-install: the standalone Python folder is not the Python that is running — "
            "nothing was installed"
        )
    return src, version, target


def _place_standalone(env: Env, marker: ci.Marker, found: tuple[Path, str, str]) -> str:
    """임시 폴더의 독립 Python 을 설치 자리로 **복사한다**(§4.1, IN151).
    `<root>/python/.tmp-<pid>` 에 복사한 뒤 이름을 바꾼다 — 임시 폴더가 다른 파일시스템일 수
    있어 `rename` 만으로 옮기지 않는다. venv 는 그 복사본이 짓는다. 돌려주는 값은 복사본의
    `python3` 경로다."""
    src, version, target = found
    dest = env.root / "python" / f"{version}-{target}"
    if not (dest / "bin" / "python3").exists():
        folder = dest.parent
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f".tmp-{os.getpid()}"
        if os.path.lexists(tmp):
            shutil.rmtree(tmp, ignore_errors=True) if tmp.is_dir() else tmp.unlink()
        shutil.copytree(src, tmp, symlinks=True)
        if os.path.lexists(dest):
            shutil.rmtree(dest, ignore_errors=True)
        os.rename(tmp, dest)
    marker.python = str(dest)
    write_marker(env.root, marker)
    return str(dest / "bin" / "python3")


def point_current(root: Path, version: str) -> None:
    """`current` 를 원자적으로 바꾼다 — 새 링크를 만들고 `rename` 으로 덮는다(IN120)."""
    tmp = root / f"current.tmp-{os.getpid()}"
    with contextlib.suppress(FileNotFoundError):
        tmp.unlink()
    tmp.symlink_to(Path("versions") / version)
    os.replace(tmp, root / "current")


def _points_into(link: Path, root: Path) -> bool:
    """심링크 `link` 의 대상이 `root` 폴더 **안**인가 — 글자 앞부분이 아니라 경로 마디로 본다
    (`…/rcm-install-other` 는 `…/rcm-install` 안이 아니다, review-m8pr3 #6)."""
    if not link.is_symlink():
        return False
    target = Path(os.path.normpath(link.parent / os.readlink(link)))
    return target.is_relative_to(Path(os.path.normpath(root)))


def _link_bin(env: Env) -> None:
    """`~/.local/bin/rcm` — 이 설치 자리의 링크일 때만 바꾼다. 다른 것은 그대로 두고 알린다."""
    link, target = env.bin_link, env.root / "current" / "bin" / "rcm"
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(link):
        ours = _points_into(link, env.root)
        if not ours:
            env.say(ci.foreign_rcm_line(str(link), str(target)))
            return
        link.unlink()
    link.symlink_to(target)


def _path_line(env: Env, marker: ci.Marker) -> bool:
    """PATH 에 `~/.local/bin` 이 없으면 시작 파일에 표시한 줄을 한 번 더한다. 방금 썼으면 참."""
    if ci.on_path(env.home / ".local" / "bin", env.environ.get("PATH", "")):
        return False
    target = ci.rc_target(env.environ.get("SHELL"), env.platform, env.home)
    if target is None:
        env.say(ci.path_unknown_shell_line())
        return False
    rc, line = target
    existing = rc.read_text(encoding="utf-8") if rc.exists() else ""
    marker.add_file(rc, "rc", line=line)
    if ci.PATH_MARK in existing:
        return False
    rc.parent.mkdir(parents=True, exist_ok=True)
    glue = "" if not existing or existing.endswith("\n") else "\n"
    rc.write_text(existing + glue + line + "\n", encoding="utf-8")
    return True


# ── 서비스를 보고 갈린다 · 넘겨받기 ──────────────────────────────────────────


def _render_worker_service(
    manager: str, *, rcm: Path, config: Path, home: Path, label: str
) -> bytes:
    """넘겨받은 워커의 새 서비스 파일 — setup 이 그리는 워커 서비스와 같은 모양이다."""
    from remote_ci_monitor import cli

    log = core_setup.log_dir(manager, home) / core_setup.log_file_name(label)
    if manager == core_setup.LAUNCHD:
        import plistlib

        doc = plistlib.loads(cli.worker_plist(rcm, config, home))
        doc["Label"] = label
        doc["StandardOutPath"] = doc["StandardErrorPath"] = str(log)
        return plistlib.dumps(doc)
    return core_setup.worker_unit(
        rcm=rcm, config=config, home=home, label=label, log=log, path=cli.WORKER_SERVICE_PATH
    )


def _stage(config: Path, label: str, manager: str, data: bytes) -> Path:
    """준비된 사본 — 설정 폴더의 `service/` 에 먼저 쓰고 서비스 자리에는 같은 바이트다(M13-4)."""
    staged = core_setup.staged_service_dir(config) / core_setup.service_file_name(label, manager)
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(data)
    return staged


def _adopt(env: Env, marker: ci.Marker, old: Any, manager: str) -> None:
    """pipx 로 깐 옛 워커 서비스를 설치 프로그램의 것으로 바꾼다(§4.10). 짝짓지 않는다."""
    label = core_setup.STANDARD_LABELS["worker"]
    entry = Path(old.entry) if old.entry is not None else Path(old.file)
    config = Path(old.config) if old.config is not None else None
    if config is None:
        raise ServiceError("the old worker service names no config — nothing was changed")
    kept = env.root / "adopted-services" / entry.name
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(Path(old.file).read_bytes())
    _remove_service(label, manager, False, (entry,))  # 넘겨받는 서비스라서 이 항목은 믿는다
    marker.role, marker.label = "worker", label
    marker.add_file(config, "config", adopted=True)
    marker.add_file(kept, "adopted-service")
    write_marker(env.root, marker)
    data = _render_worker_service(
        manager, rcm=env.root / "current" / "bin" / "rcm", config=config, home=env.home, label=label
    )
    staged = _stage(config, label, manager, data)
    register_service(staged, label=label, manager=manager)
    marker.add_file(core_setup.install_path(label, manager, env.home), "service")
    env.say(f"took over the worker service {label}; the old one is kept at {kept}")
    if old.venv:
        env.say(f"the old install at {old.venv} was left as it was")


# ── 한 화면 · 한 번의 답 · 승격 · 도구(§4.2 의 10 · 11 · 14, §4.6) ───────────────────────────


def _answered_yes(answer: str | None, default_yes: bool) -> bool:
    if answer is None:  # EOF — 답이 없다
        return False
    word = answer.strip().lower()
    if word == "":
        return default_yes
    return word in ("y", "yes")


def _under(path: str, folder: Path) -> bool:
    real, base = Path(os.path.realpath(path)), Path(os.path.realpath(folder))
    return real == base or base in real.parents


class _Phase:
    """계획 → 한 화면 → 한 번의 답(10) → 관리자 부분(11) → 사용자 권한의 도구(14) → 다시 재기.
    서비스 등록(12)과 「됐다」(13)는 부르는 쪽이 이 사이에 끼운다."""

    def __init__(
        self,
        env: Env,
        marker: ci.Marker,
        config: Path | None,
        label: str | None,
        manager: str | None,
    ) -> None:
        self.env, self.marker, self.config = env, marker, config
        self.label, self.manager = label, manager
        self.role = marker.role or ""
        self.own: list[ci.PlannedStep] = []
        self.approved: list[ci.ToolItem] = []
        self.summary: list[str] = []
        self.state: dict[str, str] = {}  # 도구 → ok · failed · declined
        self.linger_ran = False

    # ── 읽기 ──
    def _clean_env(self) -> dict[str, str]:
        return {k: v for k, v in self.env.environ.items() if k != "SUDO_ASKPASS"}

    def _read(self, argv: Sequence[str]) -> tuple[int, str]:
        """사용자 권한으로 읽기만 한다 — `sudo` 가 없다."""
        return self.env.spawn(Spawn(tuple(argv), self._clean_env(), "devnull", False, 15.0), None)

    def _find(self, name: str) -> str | None:
        return ci.find_admin_program(name, exists=self.env.lexists, trusted=self.env.trusted)

    def _port(self) -> int:
        if self.role in SERVER_ROLES and self.config is not None:
            from remote_ci_monitor.config import load_server_config

            with contextlib.suppress(Exception):
                return int(
                    load_server_config(self.config, environ={}, check_tools=False).server.port
                )
        return 8787

    def _facts(self) -> ci.AdminFacts:
        python = os.path.realpath(self.env.root / "current" / "bin" / "python")
        return ci.AdminFacts(
            platform=self.env.platform,
            user=self.env.user(),
            uid=self.env.uid(),
            home=str(self.env.home),
            role=self.role,
            port=self._port(),
            service_python=python,
            read=self._read,
            exists=self.env.lexists,
            read_text=self._read_text,
            listdir=self.env.listdir,
            which=self._find,
            main_name=self._main_host(),
            main_addr="",
            resolve=self.env.resolve,
        )

    def _read_text(self, path: str) -> str:
        text = self.env.read_file(path)
        if text is None:
            raise OSError(path)
        return text

    def _main_host(self) -> str:
        """짝지은 메인의 호스트 — 워커 설정의 `server` 주소에서 읽는다. 짝짓지 않았으면 빈 값."""
        if self.config is None or self.role != "worker":
            return ""
        try:
            doc = tomllib.loads(self.config.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            return ""
        if not doc.get("token") or not doc.get("pair_secret"):
            return ""
        from urllib.parse import urlsplit

        try:
            return urlsplit(str(doc.get("server", ""))).hostname or ""
        except ValueError:
            return ""

    # ── rcm 자신의 관리자 단계 ──
    def _own_steps(self, facts: ci.AdminFacts) -> list[ci.AdminStep]:
        env, steps = self.env, []
        if self.role not in ("worker", *SERVER_ROLES):
            return steps
        if env.platform.startswith("linux"):
            code, out = self._read(("loginctl", "show-user", facts.user, "--property=Linger"))
            if code == 0 and re.search(r"^Linger=no\s*$", out, re.M):
                steps.append(
                    ci.AdminStep(
                        "enable-linger",
                        "start at boot without logging in",
                        (ci.AdminRun(("loginctl", "enable-linger", facts.user)),),
                    )
                )
        if self.role in SERVER_ROLES:
            steps += self._coordinator_firewall(facts)
        elif env.platform.startswith("darwin"):
            steps += self._sub_firewall(facts)
        return steps

    def _mac_firewall_on(self) -> bool | None:
        code, out = self._read((ci.FIREWALL_TOOL, "--getglobalstate"))
        found = re.search(r"State\s*=\s*([0-9])", out) if code == 0 else None
        return None if found is None else found.group(1) in ("1", "2")

    def _sub_firewall(self, facts: ci.AdminFacts) -> list[ci.AdminStep]:
        """서브의 방화벽 미리 허용(macOS 만, IN162) — 서비스 python 이 설치 프로그램 자신의 독립
        Python 일 때만 한다. 찾은 Python 은 다른 모든 프로그램이 함께 쓰므로 하지 않는다."""
        if self._mac_firewall_on() is not True:
            return []
        py = facts.service_python
        if not _under(py, self.env.root / "python"):
            self.summary.append(ci.firewall_shared_line(py))
            return []
        return [
            ci.AdminStep(
                "allow-incoming-later",
                ci.PREALLOW_WHY,
                (
                    ci.AdminRun((ci.FIREWALL_TOOL, "--add", py)),
                    ci.AdminRun((ci.FIREWALL_TOOL, "--unblockapp", py)),
                ),
            )
        ]

    def _coordinator_firewall(self, facts: ci.AdminFacts) -> list[ci.AdminStep]:
        """코디네이터의 방화벽(§4.7) — 켜져 있을 때만 단계를 두고 그 상태는 root 없이 읽는다.
        되돌림은 없다: 이미 있던 허용까지 지울 수 있기 때문이다."""
        env, port = self.env, facts.port
        if env.platform.startswith("darwin"):
            if self._mac_firewall_on() is not True:
                return []
            py = facts.service_python
            return [
                ci.AdminStep(
                    "open-firewall",
                    "allow incoming connections for rcm's python",
                    (
                        ci.AdminRun((ci.FIREWALL_TOOL, "--add", py)),
                        ci.AdminRun((ci.FIREWALL_TOOL, "--unblockapp", py)),
                    ),
                )
            ]
        conf = env.read_file("/etc/ufw/ufw.conf")
        if conf is not None and re.search(r"^ENABLED=yes\s*$", conf, re.M):
            return [
                ci.AdminStep(
                    "open-firewall",
                    f"allow {port}/tcp",
                    (ci.AdminRun(("ufw", "allow", f"{port}/tcp")),),
                )
            ]
        code, out = self._read(("firewall-cmd", "--state"))
        if code == 0 and out.strip() == "running":
            return [
                ci.AdminStep(
                    "open-firewall",
                    f"allow {port}/tcp",
                    (
                        ci.AdminRun(("firewall-cmd", f"--add-port={port}/tcp", "--permanent")),
                        ci.AdminRun(("firewall-cmd", "--reload")),
                    ),
                )
            ]
        if conf is None:  # 어느 쪽도 root 없이 읽지 못했다 — 모른다고 말한다(§4.7)
            self.summary.append(ci.firewall_unknown_line(port))
        return []

    # ── 도구 계획 ──
    def _read_tools(self) -> tuple[list[str], list[ci.ToolItem]]:
        from remote_ci_monitor.config import bin_dir_problem, tool_argv_problem

        assert self.config is not None
        code, doc = self.env.doctor(self.env, self.config)
        if doc is None or code in (2, 3):
            reason = f"doctor exit {code}" if code else "doctor gave no answer"
            return [ci.could_not_tell_line(reason)], []
        view = ci.recheck_items(
            ci.parse_tools(doc), argv_problem=tool_argv_problem, dir_problem=bin_dir_problem
        )
        view = ci.resolve_admin_items(view, self._find)
        return ci.tool_screen_lines(view, self.env.platform), [i for i in view.items if i.runnable]

    # ── 10 단계 ──
    def plan(self) -> None:
        env = self.env
        facts = self._facts()
        steps = self._own_steps(facts)
        for provider in ci.EXTRA_ADMIN_STEPS:
            steps += provider(facts)
        found = ci.plan_admin(steps, find=self._find, lexists=env.lexists)
        self.own = found.steps
        self.summary += found.notes
        screen: list[str] = []
        if self.own:
            screen.append("rcm will do as administrator:")
            for step in self.own:
                screen += ci.render_step(step)
        screen += found.notes
        runnable: list[ci.ToolItem] = []
        if self.role == "worker" and self.config is not None:
            lines, runnable = self._read_tools()
            screen += lines
        for line in screen:
            env.say(line)
        if not runnable:
            return
        if not env.interactive():
            env.say(ci.TOOLS_NO_TERMINAL)
            self.summary.append(ci.TOOLS_NO_TERMINAL)
            return
        default_yes = not any(i.admin for i in runnable)
        answer = env.ask(
            "Run the coordinator's commands above? " + ("[Y/n] " if default_yes else "[y/N] ")
        )
        if _answered_yes(answer, default_yes):
            self.approved = runnable
        else:
            self.summary.append(ci.not_approved_line([i.tool for i in runnable]))

    # ── 11 단계 ──
    def admin(self) -> int | None:
        """관리자 부분. 끊겼으면 종료 코드(128 + 신호 번호), 아니면 None."""
        steps = list(self.own)
        admin_items = [i for i in self.approved if i.admin]
        for item in admin_items:
            actions = tuple(ci.PlannedAction(ci.AdminRun(s)) for s in item.steps)
            steps.append(ci.PlannedStep(item.tool, f"install {item.tool}", actions))
        if not steps:
            return None
        out = run_admin(self.env, steps, self.marker)
        self.summary += out.lines
        if "sshd" in out.failed:
            from remote_ci_monitor import sshd_setup

            self.summary += sshd_setup.failure_lines(
                out.lines, self.env.read_bytes(sshd_setup.CONF)
            )
        for item in admin_items:
            self.state[item.tool] = (
                "declined"
                if out.status in ("declined", "no-sudo")
                else "ok"
                if item.tool in out.done
                else "failed"
            )
        self.linger_ran = "enable-linger" in out.done
        return out.code if out.status == "interrupted" else None

    # ── 14 단계 ──
    def user_tools(self) -> None:
        env = self.env
        ran = False
        for item in self.approved:
            if item.admin:
                ran = ran or self.state.get(item.tool) in ("ok", "failed")
                continue
            good = True
            for step in item.steps:
                ran = True
                spawn = Spawn(tuple(step), self._clean_env(), "devnull", True, None)
                code, out = env.spawn(spawn, lambda line: env.say("    " + line))
                if code != 0:
                    self.summary.append(
                        ci.not_installed_line(item.tool, ci.join_argv(step), _why(code, out))
                    )
                    good = False
                    break
            self.state[item.tool] = "ok" if good else "failed"
        if ran:
            self._after()

    def _put_path(self, dirs: list[str]) -> bool:
        """`bin_dirs` 를 워커 서비스의 PATH 맨 앞에 넣는다. 설정 폴더의 준비된 사본에 먼저 쓰고 같은
        바이트를 서비스 자리에 둔다(M13-4) — 서비스 자리만 고치면 다시 연결이 거절된다."""
        if not (self.config and self.label and self.manager):
            return False
        dest = core_setup.install_path(self.label, self.manager, self.env.home)
        staged = core_setup.staged_service_dir(self.config) / core_setup.service_file_name(
            self.label, self.manager
        )
        try:
            data = (staged if staged.exists() else dest).read_bytes()
        except OSError:
            return False
        if self.manager == core_setup.LAUNCHD:
            new = ci.prepend_path_in_plist(data, dirs)
        else:
            new = ci.prepend_path_in_unit(data, dirs)
        _stage(self.config, self.label, self.manager, new)
        tmp = dest.with_name(f"{dest.name}.tmp-{os.getpid()}")
        tmp.write_bytes(new)
        os.replace(tmp, dest)
        return True

    def _after(self) -> None:
        """도구를 하나라도 돌렸으면 `bin_dirs` 를 넣고 워커를 한 번 다시 띄운 뒤 다시 잰다."""
        env = self.env
        dirs = [
            ci.expand_bin_dir(d, str(env.home))
            for item in self.approved
            if self.state.get(item.tool) == "ok"
            for d in item.bin_dirs
        ]
        changed = False
        if dirs:
            try:
                changed = self._put_path(dirs)
            except OSError as e:
                self.summary.append(f"could not put the tool folders on the worker's PATH ({e})")
        if self.label and self.manager:
            try:
                if changed and self.config is not None:
                    staged = core_setup.staged_service_dir(self.config) / (
                        core_setup.service_file_name(self.label, self.manager)
                    )
                    register_service(staged, label=self.label, manager=self.manager)
                else:
                    restart_service(self.label, manager=self.manager)
            except ServiceError as e:
                self.summary.append(f"rcm-install: {e}")
        if self.config is None:
            return
        code, doc = env.doctor(env, self.config)
        self.summary.append("checked again after the install:")
        if doc is None or code in (2, 3):
            self.summary.append(ci.could_not_tell_line("the re-check gave no answer"))
            return
        now = {i.tool: i for i in ci.parse_tools(doc).items}
        for item in self.approved:
            self.summary.append(ci.after_line(item.tool, item, now.get(item.tool)))

    def flush(self) -> None:
        for line in self.summary:
            self.env.say(line)
        self.summary.clear()


def _admin_part(env: Env, phase: _Phase) -> int | None:
    """계획 → 한 화면 → 한 번의 답 → 관리자 부분. 끊겼으면 종료 코드(128 + 신호 번호)."""
    phase.plan()
    stopped = phase.admin()
    if stopped is not None:
        phase.flush()
    return stopped


def _register(env: Env, phase: _Phase | None, service_file: Path, label: str, manager: str) -> None:
    """서비스를 등록한다. 방금 linger 를 켰는데 사용자 서비스 관리자가 아직 없으면 한 번 다시
    해 본다(IN104)."""
    try:
        register_service(service_file, label=label, manager=manager)
    except ServiceError:
        if phase is None or not phase.linger_ran or manager != core_setup.SYSTEMD:
            raise
        env.sleep(POLL_SECONDS)
        register_service(service_file, label=label, manager=manager)


# ── 단계 하나 · 둘 ────────────────────────────────────────────────────────────


def bootstrap(argv: Sequence[str], *, wheel: Path | None = None, env: Env | None = None) -> int:
    """sh 가 받아 둔 wheel 위에서 도는 첫 단계(§4.1) — 임시 폴더 밖에 무엇을 쓰기 전에 거절할 것을
    거절하고, 잠금 · 표지 · venv 를 만든 뒤 venv 의 Python 에 넘긴다."""
    env = env or Env()
    try:
        args = parse_args(argv)
    except UsageError as e:
        env.err.write(f"rcm-install: {e}\n")
        return ci.EXIT_USAGE
    standalone = _check_standalone(env)
    if isinstance(standalone, str):
        env.err.write(standalone + "\n")
        return ci.EXIT_FAILED
    state = root_state(env.root)
    verdict = ci.judge_services(env.scan(), marked=state == "marked")
    if verdict.kind == "refuse":
        for line in verdict.lines:
            env.err.write(line + "\n")
        return verdict.code
    try:
        with locked(env):
            state = root_state(env.root)
            if state == "link":
                env.err.write(ci.root_is_a_link_line(str(env.root)) + "\n")
                return ci.EXIT_USAGE
            if state == "unmarked":
                env.err.write(ci.root_is_unmarked_line(str(env.root)) + "\n")
                return ci.EXIT_USAGE
            if args.remove:
                return remove(env)
            if state in ("none", "empty"):
                env.root.mkdir(parents=True, exist_ok=True)
                os.chmod(env.root, 0o700)
                write_marker(env.root, ci.Marker(root=str(env.root)))
            marker = read_marker(env.root) or ci.Marker(root=str(env.root))
            python = (
                env.python if standalone is None else _place_standalone(env, marker, standalone)
            )
            code = _build_version(env, marker, wheel, python)
            if code != ci.EXIT_OK:
                return code
    except Busy as e:
        env.err.write(f"rcm-install: {e}\n")
        return ci.EXIT_FAILED
    return env.handover(env, env.root / "versions" / env.version / "venv", list(argv))


def _build_version(env: Env, marker: ci.Marker, wheel: Path | None, python: str) -> int:
    vdir = env.root / "versions" / env.version
    if not (vdir / ci.OK_NAME).exists():
        if os.path.lexists(vdir):
            if vdir.is_symlink():
                vdir.unlink()
            elif _inside(vdir, env.root):
                shutil.rmtree(vdir)
        try:
            env.build_venv(env.root, env.version, wheel, python)
        except ServiceError as e:
            env.say(f"rcm-install: {e}")
            return ci.EXIT_FAILED
        if env.venv_version(vdir / "venv") != env.version:
            env.say(f"rcm-install: the new virtual environment is not rcm {env.version}")
            return ci.EXIT_FAILED
        with contextlib.suppress(FileExistsError):
            (vdir / "bin").symlink_to(Path("venv") / "bin")
        (vdir / ci.OK_NAME).write_text(env.version + "\n", encoding="utf-8")
    if env.version not in marker.versions:
        marker.versions.append(env.version)
        write_marker(env.root, marker)
    return ci.EXIT_OK


def main(argv: Sequence[str] | None = None, *, env: Env | None = None) -> int:
    """`python -m remote_ci_monitor.install` — venv 안에서 도는 둘째 단계와 `--remove`.
    `sudo` 를 한 번이라도 불렀으면 어느 길로 끝나든 마지막에 `sudo -k` 로 표를 버린다(IN82)."""
    env = env or Env()
    try:
        return _main(argv, env)
    finally:
        program = sudo_program(env) if env.elevated else None
        if program is not None:
            clean = {k: v for k, v in env.environ.items() if k != "SUDO_ASKPASS"}
            with contextlib.suppress(Exception):
                env.spawn(Spawn((program, "-k"), clean, "devnull", False, None), None)


def _main(argv: Sequence[str] | None, env: Env) -> int:
    args_in = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parse_args(args_in)
    except UsageError as e:
        env.err.write(f"rcm-install: {e}\n")
        return ci.EXIT_USAGE
    try:
        with locked(env):
            state = root_state(env.root)
            if args.remove:
                return remove(env)
            if state != "marked":
                env.err.write("rcm-install: nothing is installed here — run the install line\n")
                return ci.EXIT_USAGE
            try:
                return _install(env, args)
            except ServiceError as e:
                env.say(f"rcm-install: {e}")
                return ci.EXIT_FAILED
    except Busy as e:
        env.err.write(f"rcm-install: {e}\n")
        return ci.EXIT_FAILED


def _setup_namespace(args: argparse.Namespace, env: Env | None = None) -> argparse.Namespace:
    """setup 에 넘길 인자 — 사람이 주지 않으면 `--role` 을 넘기지 않는다(약속 C). 코디네이터 역할을
    사람이 준 뒷길에서는 `--bind` 를 대신 정하지 않는다 — 물을 수 없으면 종료 2(IN51)."""
    parts: list[str] = []
    if args.role:
        parts += ["--role", args.role]
    if args.pair:
        parts.append("--pair")
    elif args.role not in SERVER_ROLES:
        parts.append("--knock")
    for flag, value in (
        ("--server", args.server),
        ("--pool", args.pool),
        ("--lanes", args.lanes),
        ("--bind", args.bind),
    ):
        if value is not None:
            parts += [flag, str(value)]
    if args.role in SERVER_ROLES and (env is None or not env.interactive()):
        parts.append("--yes")  # 물을 사람이 없다 — 빠진 `--bind` 는 setup 이 종료 2 로 말한다
    ns = rcm_setup.build_parser().parse_args(parts)
    ns._argv = parts
    return ns


def _config_of(marker: ci.Marker) -> Path | None:
    for f in marker.files:
        if f.get("kind") == "config":
            return Path(f["path"])
    return None


def _manager(env: Env) -> str:
    manager = core_setup.manager_of(env.platform)
    if manager is None:
        raise ServiceError(f"no service manager on {env.platform}")
    return manager


def _wait_registered(env: Env, config: Path, log: Path | None, label: str) -> bool:
    """워커가 코디네이터에 등록될 때까지(§4.2 13). 60 초, Local Network 에 막혀 있으면 5 분까지."""
    manager = _manager(env)
    start = env.clock()
    blocked_said = False
    next_restart = start
    while True:
        if env.registered(config):
            return True
        now = env.clock()
        tail = env.read_log(log) if log is not None else ""
        blocked = env.platform.startswith("darwin") and bool(ci.LOCAL_NETWORK_RE.search(tail))
        if blocked:
            if not blocked_said:
                env.say(ci.local_network_wait_line("the rcm worker"))
                blocked_said = True
            if now >= next_restart:
                with contextlib.suppress(ServiceError):
                    restart_service(label, manager=manager)
                next_restart = now + ci.LOCAL_NETWORK_RETRY_SECONDS
            if now - start >= ci.LOCAL_NETWORK_SECONDS - 1:
                env.say(ci.local_network_blocked_line("the rcm worker"))
                return False
        elif now - start >= ci.READY_SECONDS:
            env.say(ci.not_registered_line(str(log or "—"), ci.one_line(tail[-200:], 160)))
            return False
        env.sleep(POLL_SECONDS)


# ── 코디네이터 역할: Rust 워커 바이너리 · 버전 프로브(§4.7) ───────────────────────


def _mine(st: os.stat_result) -> bool:
    """이 사용자의 것인가 — 시험이 다른 사용자를 흉내 내려고 바꿔 끼운다."""
    return st.st_uid == os.getuid()


def _unsafe_folder(path: Path) -> str | None:
    """바이너리를 둘 자리의 한 마디가 안전한가. 없으면 괜찮다. 심링크 · 폴더가 아닌 것 · 다른
    사용자 소유면 까닭을 준다 — 심링크 밑에 쓰면 다른 곳에 쓰게 된다(IN122)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError as e:
        return f"cannot look at {path} ({e.strerror or e})"
    if stat.S_ISLNK(st.st_mode):  # mutcheck: m8-rcmw-under-symlink
        return f"{path} is a symbolic link"
    if not stat.S_ISDIR(st.st_mode):
        return f"{path} is not a folder"
    if not _mine(st):
        return f"{path} is not yours"
    return None


def _write_new(path: Path, data: bytes, mode: int) -> None:
    """같은 폴더의 새 임시 이름에 `O_EXCL` 로 쓰고 이름을 바꾼다 — 반쯤 쓴 파일이 보이지 않는다."""
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _binaries_folder(config: Path) -> Path | None:
    from remote_ci_monitor.config import load_server_config

    try:
        raw = load_server_config(config, environ={}, check_tools=False).server.worker_binaries_dir
    except Exception:  # noqa: BLE001 — 읽지 못하면 둘 곳을 모른다
        return None
    return Path(raw).expanduser() if raw else None


def _already_placed(base: Path, t: ci.RustTarget) -> bool:
    """이미 있고 `SHA256SUMS` 의 줄과 맞는가 — 맞으면 다시 받지 않는다(IN123). 첫 target(macOS)
    이 아닌 것은 놓아 둔 `SHA256SUMS` 에 줄이 없으면 그 릴리스가 싣지 않은 것이라 둔 것으로 본다."""
    try:
        sums = ci.parse_sums((base / ci.SUMS_ASSET).read_text(encoding="utf-8"))
    except OSError:
        return False
    want = sums.get(t.sums_key)
    if not want:
        return t is not ci.RUST_TARGETS[0]
    try:
        # mutcheck: m17-already-placed-false-for-windows
        return hashlib.sha256((base / t.target / t.file).read_bytes()).hexdigest() == want
    except OSError:
        return False


def _release_binary(
    env: Env, version: str, sums: dict[str, str], t: ci.RustTarget, *, required: bool
) -> bytes | None:
    """한 target 의 자산을 받아 `SHA256SUMS` 의 줄과 맞으면 그 바이트, 아니면 None(줄은 이미 냈다).
    `required` 가 아닌 target 은 릴리스에 자산도 줄도 없으면 말없이 건너뛴다 — 그 target 을 싣기
    전의 릴리스다(M17 R3)."""
    body = env.release_asset(version, t.asset)
    if body is None:
        if required or t.sums_key in sums:
            env.say(ci.rust_fallback_line(f"the release v{version} has no matching assets"))
        return None
    want = sums.get(t.sums_key)
    if want != hashlib.sha256(body).hexdigest():  # mutcheck: m8-rcmw-placed-without-sum
        env.say(ci.rust_fallback_line("its checksum does not match SHA256SUMS"))
        return None
    return body


def place_binaries(env: Env, config: Path, version: str) -> bool:
    """이 판의 Rust 워커 바이너리(`ci.RUST_TARGETS` — macOS arm64 와 Windows x64)와 `SHA256SUMS` 를
    `worker_binaries_dir` 아래에 둔다(§4.7). 이 바이너리는 메인이 어느 OS 든 내준다(M17 R3). 둘
    곳이 설정에 없으면 하지 않는다. 지문이 틀리거나 자리가 안전하지 않거나 받지 못하면 그 바이너리는
    두지 않고 줄 하나를 낸다 — 설치는 계속되고 종료 코드는 그대로다(IN48). 하나라도 두었으면 참."""
    folder = _binaries_folder(config)
    if folder is None:
        return False
    base = folder / version
    leaves = [base / t.target for t in ci.RUST_TARGETS]
    for part in (folder, base, *leaves):  # 쓰기 전에 마디마다 본다
        problem = _unsafe_folder(part)
        if problem is not None:
            env.say(ci.rust_fallback_line(problem))
            return False
    if all(_already_placed(base, t) for t in ci.RUST_TARGETS):
        return True
    sums = env.release_asset(version, ci.SUMS_ASSET)
    if sums is None:
        env.say(ci.rust_fallback_line(f"the release v{version} has no matching assets"))
        return False
    table = ci.parse_sums(sums.decode("utf-8", "replace"))
    bodies: dict[ci.RustTarget, bytes] = {}
    for t in ci.RUST_TARGETS:
        body = _release_binary(env, version, table, t, required=t is ci.RUST_TARGETS[0])
        if body is not None:
            bodies[t] = body
    if not bodies:
        return False
    try:
        for t in bodies:
            (base / t.target).mkdir(parents=True, exist_ok=True)
        for part in (
            folder,
            base,
            *leaves,
        ):  # 만든 뒤 다시 본다 — 그 사이에 바뀐 자리에는 쓰지 않는다
            problem = _unsafe_folder(part)
            if problem is not None:
                env.say(ci.rust_fallback_line(problem))
                return False
        for t, body in bodies.items():
            _write_new(base / t.target / t.file, body, 0o755)
        _write_new(base / ci.SUMS_ASSET, sums, 0o644)
    except OSError as e:
        env.say(ci.rust_fallback_line(f"cannot write {base} ({e.strerror or e})"))
        return False
    for t in bodies:
        _drop_quarantine(env, base / t.target / t.file)
    return True


def _drop_quarantine(env: Env, binary: Path) -> None:
    """내려받은 파일의 macOS 격리 속성을 본다 — 있으면 지운다(§4.7). 못 읽으면 그대로다."""
    if not env.platform.startswith("darwin"):
        return
    clean = {k: v for k, v in env.environ.items() if k != "SUDO_ASKPASS"}
    code, out = env.spawn(Spawn(("xattr", "-l", str(binary)), clean, "devnull", False, 15.0), None)
    if code == 0 and "com.apple.quarantine" in out:
        argv = ("xattr", "-d", "com.apple.quarantine", str(binary))
        env.spawn(Spawn(argv, clean, "devnull", False, 15.0), None)


def refresh_server_toml(env: Env, config: Path, *, service_path: str | None) -> list[str]:
    """설치 프로그램이 쓴 `server.toml` 에 빠진 것만 채운다(§4.7): `worker_binaries_dir` 키가 없으면
    `set_value` 로 그 한 줄을 더하고, `[[probes]]` 가 없으면 서비스 PATH 에서 찾은 도구의 프로브
    블록을 켠다. 나머지 바이트는 그대로다. 사람에게 보일 줄을 준다."""
    from remote_ci_monitor import runner

    try:
        text = config.read_text(encoding="utf-8")
    except OSError:
        return []
    new = text
    if not re.search(r"^worker_binaries_dir\s*=", new, re.M):
        with contextlib.suppress(RuntimeError):  # 그 줄이 템플릿에 없으면 손대지 않는다
            new = core_setup.set_value(
                new,
                "worker_binaries_dir",
                core_setup.toml_str(str(env.root / ci.BINARIES_DIR)),
                commented=True,
            )
    notes: list[str] = []
    if service_path:
        new, enabled = core_setup.enable_probes(
            new, lambda program: runner.find_tool(program, service_path) is not None
        )
        if enabled:
            notes.append(ci.probes_line(enabled))
    if new != text:
        mode = stat.S_IMODE(config.stat().st_mode)
        _write_new(config, new.encode("utf-8"), mode)
    return notes


def _coordinator_extras(env: Env, plan: Any) -> None:
    """코디네이터를 시작하기 전에 둘 것 — 프로브 블록과 Rust 워커 바이너리(§4.7)."""
    path = None
    if plan.service is not None and plan.manager:
        with contextlib.suppress(OSError):
            path = ci.service_path_of(Path(plan.service).read_bytes(), plan.manager)
    for line in refresh_server_toml(env, plan.config, service_path=path):
        env.say(line)
    place_binaries(env, plan.config, env.version)


# ── 코디네이터 올리기(§4.8) ───────────────────────────────────────────────────


class _RealApi:
    """코디네이터의 HTTP — 올리기가 쓰는 네 가지만. 시험은 `Env.api` 를 바꿔 끼운다."""

    def __init__(self, config: Path) -> None:
        self.url = _server_url(config)

    def _client(self, secret: str) -> Any:
        from remote_ci_monitor.client import Client

        return Client(self.url, secret, timeout=15.0)

    def whoami(self, secret: str) -> dict[str, Any] | None:
        from remote_ci_monitor.client import ClientError

        try:
            return self._client(secret).whoami()
        except (ClientError, OSError):
            return None

    def status(self, secret: str) -> dict[str, Any]:
        return self._client(secret).status()

    def pause(self, secret: str) -> None:
        self._client(secret).pause()

    def resume(self, secret: str) -> None:
        self._client(secret).resume()


def stop_service(label: str, *, manager: str) -> None:
    """서비스를 내린다 — 이미 내려 있어도 괜찮다(다시 실행이 같은 길을 지난다)."""
    if manager == core_setup.LAUNCHD:
        SYSTEM.run(["launchctl", "bootout", _gui(label)])
    else:
        SYSTEM.run(["systemctl", "--user", "stop", core_setup.unit_name(label)])


BUSY_JOB_STATES = ("running", "cancelling", "uploading")
UPGRADE_JOURNAL = "upgrade.json"


@dataclass
class _Up:
    """올리기 한 번의 상태 — 일지(`journal`)와 이 프로세스만 아는 것(`secret`)."""

    env: Env
    config: Path
    manager: str
    label: str
    service_file: Path
    journal: ci.Journal
    secret: str | None = None

    @property
    def path(self) -> Path:
        return self.env.root / UPGRADE_JOURNAL

    def save(self, stage: str | None = None) -> None:
        if stage is not None:
            self.journal.stage = stage
        _write_new(self.path, self.journal.text().encode("utf-8"), 0o600)

    def drop_journal(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            self.path.unlink()

    def api(self) -> Any:
        return self.env.api(self.config)


def _api_errors() -> tuple[type[BaseException], ...]:
    from remote_ci_monitor.client import ClientError

    return (ClientError, OSError)


def _read_journal(env: Env) -> ci.Journal | None:
    try:
        return ci.parse_journal((env.root / UPGRADE_JOURNAL).read_text(encoding="utf-8"))
    except OSError:
        return None


def _current_build(env: Env) -> str | None:
    link = env.root / "current"
    return os.path.basename(os.readlink(link)) if link.is_symlink() else None


def _coordinator_service(env: Env, marker: ci.Marker, manager: str) -> Path | None:
    """이 설치 프로그램이 깐 코디네이터면 그 서비스 파일. 서비스가 `<root>/versions` 밖의 venv 나
    editable 체크아웃을 돌리거나 찾지 못하면 None — 닫는 쪽이다(IN124)."""
    if not marker.label:
        return None
    versions = rcm_setup.real_path(env.root) / "versions"
    for svc in env.scan():
        if marker.label not in (svc.name, *svc.names):
            continue
        if svc.problem or svc.checkout is not None or svc.venv is None:
            return None
        if not _inside(Path(svc.venv), versions):
            return None
        return Path(svc.file)
    return None


def _token_command(up: _Up, build: str, *words: str) -> tuple[int, str]:
    """`versions/<build>` 의 `rcm token …` — 토큰 값은 이 함수의 반환으로만 나온다."""
    env = up.env
    rcm = env.root / "versions" / build / "venv" / "bin" / "rcm"
    clean = {k: v for k, v in env.environ.items() if k != "SUDO_ASKPASS"}
    argv = (str(rcm), "token", "--config", str(up.config), *words)  # `--config` 는 `token` 의 것
    return env.spawn(Spawn(argv, clean, "devnull", False, 60.0), None)


def _revoke_all(up: _Up, build: str) -> None:
    for name in up.journal.upgrade_tokens:
        _token_command(up, build, "revoke", name)  # 이미 없는 이름은 끝난 일이다
    up.secret = None


def _mint(up: _Up, build: str) -> bool:
    """새 이름을 **일지에 먼저** 적고(IN103) `build` 로 관리자 토큰을 만든 뒤 whoami 로 본다."""
    import secrets as _secrets

    name = ci.upgrade_token_name(_secrets.token_hex(4))
    up.journal.upgrade_tokens.append(name)
    up.save()
    code, out = _token_command(up, build, "add", name, "--admin")
    secret = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
    if code != 0 or len(secret) < 16 or " " in secret:
        return False
    up.secret = secret
    try:
        who = up.api().whoami(secret)
    except Exception:  # noqa: BLE001 — 답이 없으면 관리자인지 모른다
        who = None
    return bool(who and who.get("admin"))


def _give_up_token(up: _Up, build: str, *, late: bool) -> int:
    """관리자 토큰을 못 얻었다 — 이름을 모두 폐기한다. 아직 멈춘 게 없으면 일지를 지운다."""
    env = up.env
    _revoke_all(up, build)
    if late:
        up.save()
        env.say(ci.NOT_ADMIN_LATE)
    else:
        up.drop_journal()
        env.say(ci.NOT_ADMIN_FIRST)
    return ci.EXIT_FAILED


def _paused_by(status: Mapping[str, Any]) -> str | None:
    server = status.get("server")
    paused = server.get("paused") if isinstance(server, dict) else None
    by = paused.get("by") if isinstance(paused, dict) else None
    return by if isinstance(by, str) else ("" if paused else None)


def _busy_and_scheduled(status: Mapping[str, Any]) -> tuple[int, int]:
    busy = scheduled = 0
    for pool in status.get("pools") or []:
        for row in pool.get("queue") or []:
            if row.get("state") in BUSY_JOB_STATES:
                busy += 1
        scheduled += len(pool.get("scheduled") or [])
    return busy, scheduled


def _refresh_and_place(up: _Up) -> None:
    """서버 설정에 빠진 것을 채우고 새 판의 Rust 워커 바이너리를 둔다 — 못 두어도 올리기는 간다."""
    env = up.env
    path = None
    with contextlib.suppress(OSError):
        path = ci.service_path_of(up.service_file.read_bytes(), up.manager)
    for line in refresh_server_toml(env, up.config, service_path=path):
        env.say(line)
    place_binaries(env, up.config, env.version)


def _pause_step(up: _Up) -> None:
    api, secret = up.api(), up.secret or ""
    by = _paused_by(api.status(secret))
    if by is None:  # 멈춰 있지 않다 — 이 이름으로 멈춘다
        api.pause(secret)
    # 이 일지의 이름이 멈춰 둔 것이거나(이어가기) 운영자가 멈춘 것(건드리지 않는다)이면 그대로 간다


def _wait_for_jobs(up: _Up) -> None:
    env = up.env
    api, secret = up.api(), up.secret or ""
    said = False
    while True:
        busy, scheduled = _busy_and_scheduled(api.status(secret))
        if not said and scheduled:
            env.say(ci.scheduled_line(scheduled))
        if busy == 0:
            return
        if not said:
            env.say(f"waiting for {busy} running job(s) to finish — Ctrl-C gives the queue back")
        said = True
        env.sleep(POLL_SECONDS)


def _give_queue_back(up: _Up, build: str) -> None:
    """자기가 멈춘 큐면 풀고, 토큰을 폐기하고, 일지를 지운다."""
    if up.secret is not None:
        try:
            by = _paused_by(up.api().status(up.secret))
            if by is not None and by in up.journal.upgrade_tokens:
                up.api().resume(up.secret)
        except Exception:  # noqa: BLE001 — 풀지 못해도 토큰과 일지는 정리한다
            pass
    _revoke_all(up, build)
    up.drop_journal()


def _start_and_wait(up: _Up, version: str) -> bool:
    env = up.env
    try:
        register_service(up.service_file, label=up.label, manager=up.manager)
    except ServiceError as e:
        env.say(f"rcm-install: {e}")
        return False
    return _wait_healthy(env, up.config, version=version, say=False)


def _db_path(up: _Up) -> Path:
    from remote_ci_monitor.config import load_server_config

    return load_server_config(up.config, environ={}, check_tools=False).data_dir / "rcm.sqlite3"


def _finish_ok(up: _Up, previous: str | None) -> int:
    """새 판이 답했다 — 큐를 풀고(자기가 멈춘 것만) 토큰을 폐기하고 일지를 지운다."""
    env = up.env
    build = _current_build(env) or env.version
    if up.secret is None and not _mint(up, build):  # 늦은 다시 실행(IN65) — 서비스가 답한 뒤에야
        return _give_up_token(up, build, late=True)
    try:
        by = _paused_by(up.api().status(up.secret or ""))
        if by is not None and by in up.journal.upgrade_tokens:
            up.api().resume(up.secret or "")
    except _api_errors() as e:  # 큐를 못 풀었다 — 토큰은 폐기하고 일지는 남긴다
        _revoke_all(up, build)
        up.save()
        env.say(
            f"rcm-install: could not give the queue back ({ci.one_line(str(e), 120)}) — "
            "the queue stays paused; run this line again"
        )
        return ci.EXIT_FAILED
    _revoke_all(up, build)
    up.drop_journal()
    marker = read_marker(env.root)
    assert marker is not None
    return _finish(env, marker, up.config, previous, announce=True)


def _going_back(up: _Up, *, header_changed: bool) -> int:
    """사람이 손봐야 한다 — 일지는 남긴다. 머리글이 그대로면 옛 빌드로 토큰을 폐기하고, 바뀌었거나
    모르면 그 빌드를 돌리지 않으므로 토큰은 두고 그렇다고 말한다."""
    up.env.say(ci.going_back_line(up.journal.from_, up.journal.to))
    if header_changed:
        up.env.say(
            "the upgrade tokens (rcm-install-upgrade-*) stay active until you run this line again"
        )
    else:
        _revoke_all(up, up.journal.from_)
    up.save()
    return ci.EXIT_FAILED


def _back_to_old(up: _Up) -> int:
    """`current` 를 옛 판으로 돌리고 띄운다 — 옛 판이 답하면 큐를 풀고 정리한다. 종료 1."""
    env = up.env
    old = up.journal.from_
    with _held_sigint() as held:  # 옛 판을 띄우고 답할 때까지 SIGINT 는 기록만 한다
        point_current(env.root, old)
        up.save("rolling-back")
        answered = _start_and_wait(up, old)
    if not answered:
        env.say(f"rcm-install: the old version {old} did not answer either — see the service log")
        changed = rcm_setup.db_header_version(_db_path(up)) != up.journal.db_user_version
        return _going_back(up, header_changed=changed)
    if held.hit:
        env.say(
            f"rcm-install: interrupted — {old} was started again, the queue stays paused; "
            "run this line again to finish"
        )
        return 130
    if up.secret is None and not _mint(up, old):
        return _give_up_token(up, old, late=True)
    _give_queue_back(up, old)
    env.say(f"rcm-install: {up.journal.to} did not start — went back to {old}")
    log = _service_log(env, up.label)
    tail = ci.one_line(env.read_log(log)[-400:], 200) if log is not None else ""
    if tail:
        env.say(f"the end of the server log: {tail}")
    return ci.EXIT_FAILED


def _restore_database(up: _Up, kept_name: str) -> bool:
    """바뀐 DB 를 옮겨 두고 서버가 올리기 전에 만든 사본을 들여놓는다(옮긴 파일은 지우지 않는다)."""
    db = _db_path(up)
    backup = db.parent / "backup" / f"rcm.sqlite3.v{up.journal.db_user_version}.bak"
    kept = db.parent / "backup" / kept_name
    up.save("rolling-back")  # 멈추기 전에 — 여기서 죽어도 다시 실행이 새 판을 또 띄우지 않는다
    stop_service(up.label, manager=up.manager)
    try:
        os.replace(db, kept)
        for suffix in ("-wal", "-shm"):
            side = db.with_name(db.name + suffix)
            if side.exists():
                os.replace(side, kept.with_name(kept.name + suffix))
        _write_new(db, backup.read_bytes(), 0o600)
    except OSError as e:
        up.env.say(f"rcm-install: could not put the old database back ({e.strerror or e})")
        up.save("started")  # 반쯤 옮겼을 수 있다 — 다시 실행이 머리글부터 다시 본다
        return False
    return True


def _start_failed(up: _Up) -> int:
    """새 판이 60 초 안에 답하지 않았다 — DB 머리글이 말해 준다(§4.8)."""
    env = up.env
    stop_service(up.label, manager=up.manager)
    db = _db_path(up)
    header = rcm_setup.db_header_version(db)
    old_int = up.journal.db_user_version
    if old_int is None or header is None:  # 모르면 되돌리지 않는다
        return _going_back(up, header_changed=True)
    if header == old_int:
        return _back_to_old(up)
    backup = db.parent / "backup" / f"rcm.sqlite3.v{old_int}.bak"
    if rcm_setup.db_header_version(backup) != old_int:
        return _going_back(up, header_changed=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    kept_name = f"rcm.sqlite3.failed-{up.journal.to}-{stamp}"
    if not env.interactive():
        return _going_back(up, header_changed=True)
    answer = env.ask(ci.restore_question(up.journal.from_, f"backup/{kept_name}"))
    if (answer or "").strip().lower() not in ("y", "yes"):  # mutcheck: m8-restore-without-confirm
        return _going_back(up, header_changed=True)
    with _held_sigint():  # 복원부터 옛 판이 뜰 때까지 한 구간이다
        if not _restore_database(up, kept_name):
            return _going_back(up, header_changed=True)
        return _back_to_old(up)


def _late_steps(up: _Up) -> int:
    """멈춘 뒤의 길 — 처음 실행도 늦은 다시 실행도 같은 길을 지난다. 모든 걸음이 되풀이해도 된다."""
    env = up.env
    previous = up.journal.from_
    with _held_sigint() as held:  # 멈춤부터 시작이 돌아올 때까지 SIGINT 는 기록만 한다(§4.8 의 8)
        if up.journal.stage not in ("switched", "started"):
            up.save("stopping")
            stop_service(up.label, manager=up.manager)
            if up.journal.db_user_version is None:
                up.journal.db_user_version = rcm_setup.db_header_version(_db_path(up))
                up.save()
            point_current(env.root, env.version)
            up.save("switched")
        registered = _register_new(up)
        if registered and not _wait_healthy(
            env, up.config, version=env.version, say=False
        ):  # 헬스 기다림도 같은 구간이다
            registered = False
    if not registered:  # 잡아 둔 SIGINT 가 있어도 먼저 못 뜬 새 판을 다룬다
        return _start_failed(up)
    if held.hit:
        env.say(
            "rcm-install: interrupted — the service was started again, the queue stays paused; "
            "run this line again to finish"
        )
        return 130
    return _finish_ok(up, previous)


_ACTIVE: list[_Held] = []


class _Held:
    hit = False

    def record(self) -> None:
        self.hit = True


@contextlib.contextmanager
def _held_sigint() -> Iterator[_Held]:
    """블록 안에서 SIGINT 를 받으면 기록만 하고 블록 뒤에 부르는 쪽이 처리한다. 메인 스레드가
    아니면 걸 수 없으므로 그대로 둔다."""
    if _ACTIVE:  # 바깥이 이미 잡고 있다 — 같은 기록을 쓴다
        yield _ACTIVE[-1]
        return
    held = _Held()
    try:
        old = signal.signal(signal.SIGINT, lambda signum, frame: held.record())
    except ValueError:
        yield held
        return
    _ACTIVE.append(held)
    try:
        yield held
    finally:
        _ACTIVE.pop()
        signal.signal(signal.SIGINT, old)


def _register_new(up: _Up) -> bool:
    env = up.env
    if up.journal.stage == "started" and env.served_version(up.config) == env.version:
        return True  # 이미 떠서 답한다 — 다시 띄우지 않는다
    try:
        register_service(up.service_file, label=up.label, manager=up.manager)
    except ServiceError as e:
        env.say(f"rcm-install: {e}")
        return False
    up.save("started")
    return True


def _upgrade(env: Env, marker: ci.Marker, config: Path | None, manager: str | None) -> int:
    """`rcm-install` 을 새 판으로 다시 실행했다 — 코디네이터를 그 판으로 올린다(§4.8)."""
    journal = _read_journal(env)
    service_file = _coordinator_service(env, marker, manager) if manager else None
    if service_file is None or config is None or manager is None or not marker.label:
        env.say(ci.NOT_INSTALLED_COORDINATOR)
        return ci.EXIT_USAGE
    up = _Up(env, config, manager, marker.label, service_file, journal or ci.Journal("", ""))
    current = _current_build(env)
    if journal is None:
        if current == env.version:
            if env.served_version(config) == env.version:
                env.say(ci.already_current_line(env.version))
                return _finish(env, marker, config, None, announce=False)
            return _ready_and_finish(env, marker, config, marker.label, None, None, None)
        vdir = env.root / "versions" / env.version
        if not (vdir / ci.OK_NAME).exists() or env.venv_version(vdir / "venv") != env.version:
            env.say(
                f"rcm-install: the build of rcm {env.version} is not complete — nothing changed"
            )
            return ci.EXIT_FAILED
        up.journal = ci.Journal(current or "", env.version, "token")
        return _early(up, first=True)
    up.journal = journal
    if journal.stage == "rolling-back":
        if not _db_path(up).exists():  # 옮긴 뒤 죽었다 — 빈 DB 로 옛 판을 띄우지 않는다
            return _going_back(up, header_changed=True)
        return _back_to_old(up)
    if journal.stage in ci.LATE_STAGES:
        return _late_steps(up)
    return _early(up, first=False)


def _early(up: _Up, *, first: bool) -> int:
    """멈추기 전의 길 — 토큰, 바이너리, 멈춤, 기다림. 다시 실행이면 옛 이름은 폐기한다."""
    env = up.env
    build = up.journal.from_
    if not first:
        _revoke_all(up, build)
    if not _mint(up, build):
        late = up.journal.stage not in ("token", "binaries")
        return _give_up_token(up, build, late=late)
    index = ci.STAGES.index(up.journal.stage)
    try:
        if index <= ci.STAGES.index("binaries"):
            up.save("binaries")
            _refresh_and_place(up)
        if index <= ci.STAGES.index("paused"):
            up.save("paused")
        _pause_step(up)  # 큐가 풀렸으면 `waiting` 의 다시 실행도 다시 멈춘다
        up.save("waiting")
        _wait_for_jobs(up)
    except KeyboardInterrupt:
        _give_queue_back(up, build)
        env.say("rcm-install: stopped — the queue was given back and nothing was changed")
        return 130
    except OSError as e:
        _give_queue_back(up, build)
        env.say(
            f"rcm-install: stopped by a local error ({ci.one_line(str(e), 120)}) — "
            "the queue was given back and nothing was changed"
        )
        return ci.EXIT_FAILED
    except _api_errors()[0] as e:
        _give_queue_back(up, build)
        env.say(
            f"rcm-install: could not talk to the coordinator ({ci.one_line(str(e), 120)}) — "
            "the queue was given back and nothing was changed"
        )
        return ci.EXIT_FAILED
    return _late_steps(up)


def _install(env: Env, args: argparse.Namespace) -> int:
    marker = read_marker(env.root)
    assert marker is not None
    manager = core_setup.manager_of(env.platform)
    config = _config_of(marker)
    interrupted = _read_journal(env)
    if interrupted is not None and interrupted.to != env.version:  # IN79
        env.say(ci.interrupted_upgrade_line(interrupted.to))
        return ci.EXIT_USAGE
    # 끊은 설정인가(M10 §13 16 행) — 한 번 판정하고 그 답을 끝까지 쓴다. 참이면 그 설정은
    # 「설치됨」으로도 「짝지었음」으로도 세지 않는다
    # mutcheck: install-marked-config-counts-as-paired
    left = bool(config is not None and leave_marker.left_config(config))
    have_service = bool(
        marker.label
        and manager
        and os.path.lexists(core_setup.install_path(marker.label, manager, env.home))
    )
    # 짝지은 뒤 등록 앞에서 끊긴 실행(§13 16 행 (3)): 설치된 서비스 파일이 준비된 사본과 다르다
    unfinished = bool(
        marker.role == "worker"
        and have_service
        and not left
        and _unfinished_registration(env, marker, config, manager)
    )
    # 이미 설치된 워커 — 새 판은 지어 두되 `current` 와 서비스는 그대로다(568)
    if marker.role == "worker" and have_service and not left and not unfinished:
        env.say(ci.FOLLOWS_COORDINATOR)
        return _finish(env, marker, config, None, announce=False)
    if marker.role in SERVER_ROLES and have_service:
        return _upgrade(env, marker, config, manager)
    # 첫 설치(또는 이어가기): `current` 를 놓고 `rcm` 링크를 건다
    previous = None
    if (env.root / "current").is_symlink():
        previous = os.path.basename(os.readlink(env.root / "current"))
    point_current(env.root, env.version)
    _link_bin(env)
    verdict = ci.judge_services(env.scan(), marked=marker.role is not None)
    log_path: Path | None = None
    label = marker.label
    if verdict.kind == "adopt" and manager:
        _adopt(env, marker, verdict.adopt, manager)
        config = _config_of(marker)
        label = marker.label
        return _ready_and_finish(env, marker, config, label, None, previous, None)
    paired = marker.role in SERVER_ROLES or (config is not None and not left and env.hello(config))
    phase: _Phase | None = None
    if config is None or not config.exists() or not paired:
        plan_box: list[Any] = []
        world = env.world()
        world.on_written = plan_box.append
        world.report = False
        world.find_rcm = lambda: (env.root / "current" / "bin" / "rcm", False)
        world.worker_binaries_dir = str(env.root / ci.BINARIES_DIR)
        code = env.setup_run(_setup_namespace(args, env), world)
        if code != 0:
            return code
        if not plan_box:
            env.say("rcm-install: setup finished without writing a config")
            return ci.EXIT_FAILED
        plan = plan_box[0]
        marker.role, marker.label = plan.role, plan.label
        marker.add_file(plan.config, "config")
        write_marker(env.root, marker)
        config, label, log_path = plan.config, plan.label, plan.log
        if plan.role in SERVER_ROLES:
            _coordinator_extras(env, plan)
        if plan.service is not None and plan.manager:
            if plan.role == "worker" and not _is_python_worker(plan.config):
                env.say("rcm-install: this installer pairs Python workers only")
                return ci.EXIT_FAILED
            phase = _Phase(env, marker, plan.config, plan.label, plan.manager)
            stopped = _admin_part(env, phase)
            if stopped is not None:
                return stopped
            if left:  # 등록 바로 앞에 옛 서비스를 치운다 — 짝짓기 앞에는 건드리지 않았다
                remove_service(  # mutcheck: install-left-service-not-removed
                    plan.label or "", manager=plan.manager, from_inside=False
                )
            _register(env, phase, plan.service, plan.label or "", plan.manager)
            marker.add_file(
                core_setup.install_path(plan.label or "", plan.manager, env.home), "service"
            )
    elif marker.role in ("worker", *SERVER_ROLES) and label and manager:
        staged = core_setup.staged_service_dir(config) / core_setup.service_file_name(
            label, manager
        )
        phase = _Phase(env, marker, config, label, manager)
        stopped = _admin_part(env, phase)
        if stopped is not None:
            return stopped
        if staged.exists():
            if unfinished:  # 짝짓기는 건너뛰고 옛 서비스를 치운 뒤 등록한다
                remove_service(label, manager=manager, from_inside=False)
            _register(env, phase, staged, label, manager)
    return _ready_and_finish(env, marker, config, label, log_path, previous, phase)


def _unfinished_registration(
    env: Env, marker: ci.Marker, config: Path | None, manager: str | None
) -> bool:
    """설치된 서비스 파일의 바이트가 설정 폴더에 준비된 사본과 다르면 끊긴 실행이다(§13 16 행 (3)).
    사본이 없거나 읽지 못하면 아니다 — M8 그대로 둔다. (그 서비스의 프로세스가 없을 때의 판정은
    이 판에 없다.)"""
    if config is None or manager is None or not marker.label:
        return False
    staged = core_setup.staged_service_dir(config) / core_setup.service_file_name(
        marker.label, manager
    )
    installed = core_setup.install_path(marker.label, manager, env.home)
    try:
        return (
            staged.is_file()
            and not staged.is_symlink()
            and installed.read_bytes() != staged.read_bytes()
        )
    except OSError:
        return False


def _is_python_worker(config: Path) -> bool:
    from remote_ci_monitor.config import load_worker_config

    try:
        return load_worker_config(config, environ={}).implementation == ci.WORKER_IMPLEMENTATION
    except Exception:  # noqa: BLE001
        return True  # 읽지 못하면 막지 않는다 — 서비스가 시작할 때 드러난다


def _ready_and_finish(
    env: Env,
    marker: ci.Marker,
    config: Path | None,
    label: str | None,
    log_path: Path | None,
    previous: str | None,
    phase: _Phase | None = None,
) -> int:
    write_marker(env.root, marker)
    if marker.role == "worker" and config is not None and label:
        if log_path is None:
            log_path = core_setup.log_dir(_manager(env), env.home) / core_setup.log_file_name(label)
        if not _wait_registered(env, config, log_path, label):
            if phase is not None:
                phase.flush()
            return ci.EXIT_FAILED
        if phase is not None:
            phase.user_tools()
    elif marker.role in SERVER_ROLES and config is not None:
        if not _wait_healthy(env, config, log=log_path or _service_log(env, label)):
            if phase is not None:
                phase.flush()
            return ci.EXIT_FAILED
    if phase is not None:
        phase.flush()
    return _finish(env, marker, config, previous, announce=True)


def _service_log(env: Env, label: str | None) -> Path | None:
    manager = core_setup.manager_of(env.platform)
    if not (label and manager):
        return None
    return core_setup.log_dir(manager, env.home) / core_setup.log_file_name(label)


def _answers(env: Env, config: Path, want: str) -> bool:
    return env.served_version(config) == want


def _wait_healthy(
    env: Env,
    config: Path,
    *,
    version: str | None = None,
    log: Path | None = None,
    say: bool = True,
) -> bool:
    """`/api/health` 가 그 판(기본은 이 판)으로 답할 때까지 60 초. 서비스가 올라갔다는 것만으로는
    「됐다」 가 아니다(IN66)."""
    want = version or env.version
    start = env.clock()
    while not _answers(env, config, want):  # mutcheck: m8-install-coordinator-done-without-health
        if env.clock() - start >= ci.READY_SECONDS:
            if say:
                try:
                    url = _server_url(config)
                except Exception:  # noqa: BLE001
                    url = "the configured address"
                tail = ci.one_line(env.read_log(log)[-400:], 200) if log is not None else ""
                env.say(ci.coordinator_silent_line(url, str(log or "—"), tail))
            return False
        env.sleep(POLL_SECONDS)
    return True


def _finish(
    env: Env, marker: ci.Marker, config: Path | None, previous: str | None, *, announce: bool
) -> int:
    """링크 · PATH 줄 · 옛 판 지우기 · 요약. 종료 코드는 건드리지 않는다."""
    try:
        link = env.ticket_link(config, env)
    except LinkError as e:
        env.say(ci.link_failed_line(str(e)))
    else:
        env.say(ci.link_line(link), stream="out", log=ci.LINK_LOGGED)
        for note in env.link_notes:
            env.say(note)
    env.link_notes.clear()
    wrote = _path_line(env, marker)  # 모든 역할에 넣는다 — 워커도 `rcm web` 을 칠 수 있어야 한다
    write_marker(env.root, marker)
    here = env.root / "current"
    current = os.path.basename(os.readlink(here)) if here.is_symlink() else None
    prune_versions(env.root, current, previous)
    prune_python(env.root, marker.python)
    env.say(f"rcm {env.version} is installed — the command is {env.bin_link}")
    if wrote:
        env.say(ci.OPEN_A_NEW_TERMINAL)
    return ci.EXIT_OK


# ── 지우기 ────────────────────────────────────────────────────────────────────


def remove(env: Env) -> int:
    """`--remove` — 서비스 · `rcm` 링크 · PATH 줄 · 설치 자리를 지운다. 설정과 데이터는 남긴다."""
    marker = read_marker(env.root) if root_state(env.root) == "marked" else None
    if marker is None:
        env.err.write(f"rcm-install: nothing to remove — {env.root} is not rcm-install's\n")
        return ci.EXIT_USAGE
    config = _config_of(marker)
    if marker.role in SERVER_ROLES:
        running = env.jobs_running(config) if config is not None else None
        if running is None:  # 모르면 내리지 않는다
            env.say(ci.jobs_unknown_line())
            return ci.EXIT_FAILED
        if running:
            env.say(ci.coordinator_busy_line())
            return ci.EXIT_FAILED
    kept = list(marker.kept)
    manager = core_setup.manager_of(env.platform)
    if marker.label and manager:
        try:
            remove_service(marker.label, manager=manager, from_inside=False)
        except ServiceError as e:
            env.say(f"rcm-install: {e}")
            return ci.EXIT_FAILED
    link = env.bin_link
    if _points_into(link, env.root):
        link.unlink()
    for f in marker.files:
        if f.get("kind") == "rc":
            rc = Path(f["path"])
            with contextlib.suppress(OSError):
                text = rc.read_text(encoding="utf-8")
                rc.write_text(ci.strip_marked_lines(text), encoding="utf-8")
    if env.root.is_dir() and not env.root.is_symlink():  # 심링크는 따라가지 않는다
        shutil.rmtree(env.root)
    for path in kept:
        env.say(ci.kept_line(ci.original_of_copy(path), path, removing=True))
    env.say("rcm-install: removed — the config and data folders were left as they were")
    return ci.EXIT_OK


# ── 이 컴퓨터에서 웹 열기(§4.16) ─────────────────────────────────────────────


def _host_label(environ: Mapping[str, str]) -> str:
    name = socket.gethostname().split(".")[0]
    return re.sub(r"[^A-Za-z0-9._-]", "-", name) or "this-computer"


def _default_config(environ: Mapping[str, str]) -> Path | None:
    from remote_ci_monitor.config import (
        ConfigError,
        find_client_config,
        find_server_config,
        user_config_dir,
    )

    try:
        found = find_server_config(None)
        if found is not None:
            return found
        worker = user_config_dir("worker.toml") / "worker.toml"
        if worker.is_file():
            return worker
        return find_client_config(None)
    except ConfigError:
        return None


def make_link(
    config: Path | None,
    *,
    environ: Mapping[str, str],
    now: datetime | None = None,
    is_local: Callable[[str], bool] = rcm_setup.is_local_address,
    notes: list[str] | None = None,
) -> str:
    """로그인 링크 한 줄의 주소 — 한 번 쓰는 표(`lt-…`)를 싣고 토큰은 싣지 않는다(약속 F).

    서버 설정이면 이 컴퓨터의 DB 에 표의 행을 직접 쓴다(루프백 · admin). 워커나 클라이언트 설정이면
    코디네이터에 표를 청한다 — 워커 토큰은 `/worker/login-ticket`, 그 밖은 `/api/login-tickets`."""
    from remote_ci_monitor.config import ConfigError

    path = config if config is not None else _default_config(environ)
    if path is None or not Path(path).is_file():
        raise LinkError(f"no rcm config {path or 'on this computer'}")
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise LinkError(f"cannot read {path}: {e}") from None
    kind = ci.kinds_of(raw)
    try:
        if kind == "server":
            return _server_link(Path(path), environ, now, is_local, notes)
        return _asked_link(Path(path), kind)
    except ConfigError as e:
        raise LinkError(str(e)) from None


def _server_link(
    path: Path,
    environ: Mapping[str, str],
    now: datetime | None,
    is_local: Callable[[str], bool] = rcm_setup.is_local_address,
    notes: list[str] | None = None,
) -> str:
    from remote_ci_monitor.config import load_server_config
    from remote_ci_monitor.store import Store, StoreError

    cfg = load_server_config(path, environ=dict(environ))
    label = _host_label(environ)
    ticket = Store.new_login_ticket()
    bind = cfg.server.bind
    address = bind if bind not in ("0.0.0.0", "", "::") else "127.0.0.1"
    sources = ["local"]
    if environ.get("SSH_CONNECTION"):  # 화면 없이 SSH 로 설치했다(§4.16, IN158)
        target = ci.ssh_link_target(environ.get("SSH_CONNECTION"), bind, is_local)
        if target is not None:
            address, client = target
            sources = ["local", client]
        elif notes is not None:
            notes.append(ci.only_here_line())
    try:
        store = Store(cfg.data_dir / "rcm.sqlite3")
        try:
            store.put_login_ticket(
                ticket,
                kind="admin",
                name=f"{label}-web",
                paired_host=label,
                sources=sources,
                parent=None,
                now=now or datetime.now(UTC),
            )
        finally:
            store.close()
    except (StoreError, OSError) as e:
        raise LinkError(f"cannot open the coordinator's database ({e})") from None
    return ci.login_url(address, cfg.server.port, ticket)


def _asked_link(path: Path, kind: str) -> str:
    from remote_ci_monitor import cli
    from remote_ci_monitor.client import ClientError
    from remote_ci_monitor.config import load_client_config, load_worker_config

    if kind == "worker":
        cfg: Any = load_worker_config(path, environ={})
        route = "/worker/login-ticket"
    else:
        cfg = load_client_config(path, environ={})
        route = "/api/login-tickets"
    if not cfg.server or cfg.server.strip().lower() == "auto":
        raise LinkError("the config names no coordinator address")
    if not cfg.token:
        raise LinkError("the config holds no token")
    try:
        client = cli._client_for(cfg)
        status, _, body = client._request("POST", route, json_body={})
    except ClientError as e:
        raise LinkError(str(e)) from None
    if status != 200:
        raise LinkError(f"the coordinator answered {status}")
    try:
        ticket = json.loads(body)["ticket"]
    except (ValueError, KeyError, TypeError):
        raise LinkError("the coordinator's answer had no ticket") from None
    return f"{cfg.server.rstrip('/')}/#/token/{ticket}"


def cmd_web_link(config: str | None, environ: Mapping[str, str] | None = None) -> int:
    """`rcm web` — 로그인 링크 한 줄을 찍는다. 종료 0 · 1 · 2."""
    env = dict(os.environ if environ is None else environ)
    notes: list[str] = []
    try:
        link = make_link(Path(config).expanduser() if config else None, environ=env, notes=notes)
    except LinkError as e:
        sys.stderr.write(f"rcm: could not make the sign-in link: {e}\n")
        return ci.EXIT_FAILED
    sys.stdout.write(ci.link_line(link) + "\n")
    for note in notes:
        sys.stderr.write(note + "\n")
    return ci.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
