"""한 줄 설치 프로그램의 Python 쪽 (M8 PR3, `docs/m8-workplan.md` §4.1 · §4.10).

서비스 함수 셋(`register_service` · `restart_service` · `remove_service`)은 M9 PR3 과 M10 PR1 이
그대로 부르는 이름이다. 서비스 관리자에 닿는 모든 호출은 `SYSTEM` 하나를 거친다 — 시험이 통째로
바꿔 끼운다.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import setup as core_setup


def _run_real(argv: Sequence[str]) -> tuple[int, str]:
    """서비스 관리자 · 사용자 도구를 돌린다 — (종료 코드, 출력). 못 찾으면 127."""
    try:
        done = subprocess.run(  # noqa: S603 — argv 는 이 모듈이 만든 목록이다
            list(argv), capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL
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
    uid: Callable[[], int] = os.getuid
    scan: Callable[[], list[Any]] = rcm_setup.scan_services


SYSTEM = System()


class ServiceError(Exception):
    """서비스를 등록 · 내리기 · 지우지 못했다 — 글은 사람에게 보일 한 줄이다."""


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
    dest = core_setup.install_path(label, manager, SYSTEM.home())
    dest.parent.mkdir(parents=True, exist_ok=True)
    _make_log_folder(data, manager)
    if not os.path.lexists(dest):
        _create_exclusive(dest, data)
    if dest.read_bytes() != data:
        raise ServiceError(ci.service_differs_line(str(dest)))
    domain = core_setup.gui_domain(SYSTEM.uid())
    if manager == core_setup.LAUNCHD:
        loaded, _ = SYSTEM.run(["launchctl", "print", _gui(label)])
        if loaded == 0:
            SYSTEM.run(["launchctl", "bootout", _gui(label)])  # 올라간 옛 일은 먼저 내린다
        SYSTEM.run(["launchctl", "enable", _gui(label)])  # 끊을 때 `disable` 했다
        code, _ = SYSTEM.run(["launchctl", "bootstrap", domain, str(dest)])
        if code != 0:
            raise ServiceError(ci.NO_LOGIN_SESSION)
        return
    unit = core_setup.unit_name(label)
    code, _ = SYSTEM.run(["systemctl", "--user", "daemon-reload"])
    if code != 0:
        raise ServiceError(ci.NO_USER_MANAGER)
    SYSTEM.run(["systemctl", "--user", "enable", unit])
    code, out = SYSTEM.run(["systemctl", "--user", "restart", unit])  # 도는 옛 프로세스를 바꾼다
    if code != 0:
        raise ServiceError(ci.systemd_start_line(out))


def restart_service(label: str, *, manager: str) -> None:
    """서비스를 다시 띄운다 — launchd `kickstart -k`, systemd `restart`."""
    if manager == core_setup.LAUNCHD:
        code, out = SYSTEM.run(["launchctl", "kickstart", "-k", _gui(label)])
    else:
        code, out = SYSTEM.run(["systemctl", "--user", "restart", core_setup.unit_name(label)])
    if code != 0:
        raise ServiceError(ci.restart_failed_line(label, out))


def _in_system_place(entry: Path) -> Path | None:
    folder = rcm_setup.real_path(entry.parent)
    for place in rcm_setup.SYSTEM_SERVICE_PLACES:
        if rcm_setup.real_path(place) == folder:
            return place
    return None


def remove_service(label: str, *, manager: str, from_inside: bool = False) -> None:
    """라벨의 사용자 자리 서비스를 내리고 그 항목을 지운다(§4.10, 약속 D ② · O).

    지우는 것은 서비스 자리의 항목이다 — 심링크면 링크만 없어진다(IN154). 시스템 자리의 서비스면
    아무것도 부르지 않고 거절한다(IN136). `from_inside=True` 는 그 서비스 자신의 프로세스가 부를
    때라 `bootout` 도 정지도 하지 않고 `disable` 만 한다(IN135) — 종료 0 은 다시 띄우지 않는다."""
    suffix = ".plist" if manager == core_setup.LAUNCHD else ".service"
    mine: list[Path] = []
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
    if system_place is not None and not mine:  # 시스템 자리는 건드리지 않는다
        raise ServiceError(ci.system_service_line(label, str(system_place)))
    if not mine:
        fallback = core_setup.install_path(label, manager, SYSTEM.home())
        if os.path.lexists(fallback):
            mine.append(fallback)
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
