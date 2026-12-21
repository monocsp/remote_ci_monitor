"""`rcm setup` — 이 머신의 역할을 고르고 설정 파일과 서비스 파일을 쓴다(M5t-a 결정 239~242,
docs/m5t-workplan.md §4.1).

묻고 · 쓰고 · 조회하는 쪽이다. 역할별 결정과 파일 내용은 `core/setup.py` 에 있다.

- **기존 `init` 을 조립한다.** 템플릿과 쓰는 함수는 cli 의 것(`read_template` ·
  `client_template` · `worker_template` · `write_private` · `worker_plist` · `worker_unit` ·
  `_this_rcm`)을 그대로 부른다.
- **덮지 않는다.** 있는 파일은 `--force config|service`(또는 `--force` 로 둘 다)를 준 것만 덮는다.
  쓸 파일을 모두 확인한 뒤에 쓰고, 중간에 실패하면 이미 쓴 파일을 되돌린다 — 반쪽 설정은 없다.
- **등록하지 않는다(⛔ Q9).** 서비스 파일은 `~/Library/LaunchAgents/` 가 아니라 설정 폴더 아래
  `service/` 에 쓰고, 복사 · 시작 명령만 찍는다. 같은 라벨이 로드돼 있는지는 읽기 전용
  조회(`launchctl print`, `systemctl --user is-active` · `is-enabled`)로만 본다.
- **운영을 스스로 알아본다(결정 352).** 계획을 마친 뒤와 쓰기 직전에 이 머신의 rcm 서비스
  (`scan_services`)를 찾아, 쓸 자리가 그 서비스의 설정 · data_dir · venv · 체크아웃이거나 그
  안이면, 또는 라벨이 같으면 거절한다(`core.production_refusal`, 종료 1, 우회 플래그 없음).
  훅(`tools/guard_production.py`)은 셸 글을 판정하는 1차 방어라 바깥이 남는다 — 그 바깥을 여기서
  막는다.
- **Store 를 열지 않고 토큰을 만들지 않는다.** 다른 빌드가 DB 를 열면 그 자리에서
  마이그레이션한다. `--reuse-data-dir` 의 DB 판은 헤더만 읽는다(6-B-V3).
- **토큰을 받는 길은 `--pair` 하나다(M5t-c §4.6).** 워커 · 클라이언트 역할에서 코디네이터의
  `rcm pair` 가 보인 코드를 TTY 의 `getpass` 나 stdin 한 줄로 받아, 코드는 보내지 않고 코드 키의
  증명으로 `POST /pair/exchange` 를 한다(301). 답의 MAC 을 본 뒤에만 토큰 · `pair_secret` 이 든
  설정을 0600 으로 쓰고, 저장한 URL 로 hello 한 번(주소 확인)을 한다. 코드 · 토큰 · `pair_secret`
  은 어디에도 찍지 않는다(PI17).
- **묻는 것은** stdin 과 stderr 가 모두 TTY 이고 `--yes` 가 없을 때뿐이다(결정 240). 물을 사람이
  없으면 역할마다 꼭 줘야 하는 인자가 빠졌을 때 사용법 오류(종료 2)다.

종료 코드: 설정을 썼으면 0(다 쓴 뒤 보고 중의 Ctrl-C 도), 쓰지 못했으면 1, 사용법 오류 2, 쓰기 전 ·
쓰는 중의 Ctrl-C 130.

cli 는 `register(subparsers)` 로 `rcm setup` 을 달고, 인자 없는 `rcm` 에서 `first_run()` 을
부른다(첫 실행 질문). `setup` 은 버전 따라가기를 하지 않는다(`follow.NO_FOLLOW_COMMANDS`).
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import getpass
import hashlib
import http.client
import json
import os
import plistlib
import re
import secrets
import shlex
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

from remote_ci_monitor import elevated, installed, paths, winapi, winfiles, winnet
from remote_ci_monitor.core import doctor as dc
from remote_ci_monitor.core import pairing as cpair
from remote_ci_monitor.core import pick
from remote_ci_monitor.core import setup as core

#: sqlite 파일의 첫 16바이트 — 헤더만 읽고 연결하지 않는다
SQLITE_MAGIC = b"SQLite format 3\x00"
DB_FILE = "rcm.sqlite3"
#: systemd 사용자 서비스의 선행 조건 — 로그인 없이도 user manager 가 돌게 한다
LINGER_LINE = (
    "first, if no user manager runs for you here (a headless machine, or once you log out): "
    "sudo loginctl enable-linger $USER"
)
#: 서비스 관리자 조회의 시한(초)
QUERY_TIMEOUT = 5.0
EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_INTERRUPTED = 0, 1, 2, 130

ROLE_HELP = {
    dc.ROLE_CLIENT: "sends jobs and reads their results",
    dc.ROLE_COORDINATOR: "queues jobs and hands them to other machines; runs none itself",
    dc.ROLE_WORKER: "a sub — runs the jobs the main hands it",
    dc.ROLE_COORDINATOR_WORKER: "the main — hands out the work and also runs jobs on this machine",
}
#: 역할 없는 setup 이 막힌 찾기를 다시 찾기까지 기다리는 초(M9 §4.1 5). 첫 송신이 macOS 의 Local
#: Network 창을 띄우므로 사람이 허용할 시간을 주는 것이다. 모두 세 번 찾는다
SEARCH_RETRY_SECONDS = 10.0
SEARCH_ATTEMPTS = 3
#: 메인이 없다고 판정해 이 컴퓨터가 메인이 될 때 stdout 에 찍는 두 줄(M9 §4.1 4)
NO_MAIN_LINES = (
    "no rcm coordinator answered on this network — this machine is the coordinator now",
    "a coordinator that is switched off, has advertise = false, listens only on Tailscale, is on "
    "another subnet or behind a VPN does not answer",
)
WSL_SEARCH_LINE = (
    "inside WSL the search may not reach this network (WSL 2 in NAT mode does not pass mDNS) — "
    "choose a role yourself"
)
WINDOWS_UNSURE_LINE = (
    "no coordinator answered, but on Windows that does not prove there is none — not making this "
    "machine the coordinator on my own"
)


class SetupUsage(Exception):
    """사용법 오류 — 종료 2. 아무것도 쓰지 않았다."""


class SetupFailed(Exception):
    """설정을 쓰지 못했다 — 종료 1. 쓴 것은 되돌렸다."""


# ── 바깥 세계 ────────────────────────────────────────────────────────────────


def _windows_rcm() -> tuple[Path | None, bool]:
    """Windows 의 `find_rcm` — 이 Python 옆의 `rcm.exe`(venv), 그 아래 `Scripts`, 마지막이 PATH."""
    folder = Path(sys.executable).parent
    for path in (folder / "rcm.exe", folder / "Scripts" / "rcm.exe"):
        if path.is_file():
            return path, False
    found = shutil.which("rcm")
    return (Path(found), True) if found else (None, False)


def find_pythonw() -> str | None:
    """부팅 작업이 띄울 `pythonw.exe`(창 없는 Python) — 이 Python 과 같은 폴더의 것이다."""
    path = Path(sys.executable).with_name("pythonw.exe")
    return str(path) if path.is_file() else None


def service_log_dir(manager: str, home: Path, *, environ: Mapping[str, str] | None = None) -> Path:
    """서비스(launchd · systemd · 작업 스케줄러)의 로그가 놓일 폴더. Windows 의 작업 스케줄러는 새
    배치의 logs 자리고, 나머지는 `core.setup.log_dir` 그대로다(M17 PR4, 인계 · 되기가 Windows 메인을
    만나는 자리). `paths` 는 core 를 들이지 않으므로(WM151) 이 함수는 여기 있다."""
    if winapi.IS_WINDOWS and manager == core.TASK:
        return paths.logs_dir(environ=environ, home=home)
    return core.log_dir(manager, home)


def find_rcm() -> tuple[Path | None, bool]:
    """(서비스가 띄울 `rcm`, PATH 에서 찾았나). `cli._this_rcm()` 을 그대로 부른다 — 지금 도는
    실행 파일, 그다음 이 Python 옆의 `rcm`, 마지막이 PATH 다. 마지막으로 떨어졌으면 setup 을 돌린
    빌드가 아닐 수 있어 그렇다고 알린다(6-B-V6)."""
    if winapi.IS_WINDOWS:
        return _windows_rcm()
    from remote_ci_monitor import cli

    found = cli._this_rcm()
    if found is None:
        return None, False
    own: list[Path] = []
    argv0 = Path(sys.argv[0]) if sys.argv and sys.argv[0] else None
    if argv0 is not None and argv0.name == "rcm":
        own.append(argv0 if argv0.is_absolute() else Path.cwd() / argv0)
    own.append(Path(sys.executable).parent / "rcm")
    return found, found not in own


def addresses() -> list[str]:
    """이 머신의 비루프백 IPv4 — mDNS 광고와 같은 목록이다."""
    from remote_ci_monitor import mdns

    return mdns.local_ipv4s()


def is_local_address(address: str) -> bool:
    """이 머신의 인터페이스에 있는 주소인가 — 그 주소에 묶어 본다. `0.0.0.0` 은 모든 주소다."""
    if address in (core.ALL_ADDRESS, "::"):
        return True
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as s:
            s.bind((address, 0))
    except (OSError, UnicodeError):
        return False
    return True


def port_in_use(host: str, port: int) -> bool | None:
    """고른 주소와 포트에 묶어 본다(6-B-V9). 연결하지 않는다 — 다른 서버에 요청이 가지 않는다.
    `SO_REUSEADDR` 없이 묶으므로 다른 프로세스가 `0.0.0.0` 이든 그 주소든 그 포트를 잡고 있으면
    EADDRINUSE 다. Windows 는 독점으로 묶는다. 다른 이유로 못 묶으면 모른다(None)."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as s:
            if winapi.IS_WINDOWS:
                # 독점으로 묶어야 같은 포트의 다른 주소(127.0.0.1)나 `SO_REUSEADDR` 로 잡은 서버도
                # 막는다(M17 §4.6 · WM49)
                winapi.exclusive_bind(s)  # mutcheck: win-port-probe-not-exclusive
            s.bind((host, port))
    except OSError as e:
        # Windows 의 독점 바인드는 남이 쥔 포트에 「접근 거부」(WSAEACCES, errno 13)로도 실패한다
        held = e.errno == errno.EADDRINUSE or (winapi.IS_WINDOWS and e.errno == errno.EACCES)
        return True if held else None
    return False


def _query(argv: list[str]) -> tuple[int, str] | None:
    """(종료 코드, stdout + stderr). 실행하지 못했거나 시한을 넘기면 None."""
    try:
        done = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=QUERY_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.returncode, (done.stdout or "") + (done.stderr or "")


#: `launchctl print` 이 그 라벨이 없다고 답하는 말 — 이 Mac(macOS 26)에서 잰 값은 종료 113 과
#: `Could not find service "<label>" in domain for user gui: <uid>` 다. 도메인이 없으면 112 와
#: `Could not find domain …`, 권한이 없으면 1 과 `Could not print domain …` 이다 — 그쪽은 모른다
LAUNCHD_NO_SERVICE = "Could not find service"
#: `systemctl is-active` 의 「active 아님」 — systemctl(1) 「Exit status」 표의 3(LSB 의 「program
#: is not running」). 버스에 닿지 못하면(`Failed to connect to bus`) 1 이다 — 그쪽은 모른다
SYSTEMD_INACTIVE = 3
#: 3 과 함께 stdout 이 이 낱말일 때만 「없음」이다. `activating` · `reloading` · `deactivating`
#: 은 그 유닛이 있다는 뜻이라 모른다(P6 재확인 4 · v1-2). 없는 유닛은 `inactive` 다
SYSTEMD_ABSENT_STATES = frozenset({"inactive", "unknown"})
#: 3 과 함께 이 낱말이면 유닛이 있다 — 실패한 유닛은 `reset-failed` 전까지 올라가 있다(P6 재확인
#: v1-7). 없는 유닛은 `failed` 가 아니라 `inactive` 다
SYSTEMD_FAILED = "failed"


def _task_folder() -> Path | None:
    """작업 스케줄러가 등록한 작업을 두는 폴더. `%SystemRoot%` 를 모르면 None."""
    root = os.environ.get("SystemRoot")
    return Path(root, "System32", "Tasks") if root and os.path.isabs(root) else None


def _task_registered(label: str) -> bool | None:
    """같은 이름의 작업이 있나(§4.8, M18).

    파일이 없다는 오류만 「없음」이고 schtasks 가 종료 0 으로 답해야 「있음」이다. 그 밖은 모른다.
    schtasks 는 없는 작업과 볼 수 없는 작업에 같은 종료 코드를 낸다."""
    folder = _task_folder()
    if folder is None or not folder.is_dir():
        return None
    try:
        os.stat(folder / label)
    except FileNotFoundError:
        return False
    except OSError:
        pass  # 볼 권한이 없다 — schtasks 에 묻는다
    answer = _query([str(folder.parent / "schtasks.exe"), "/Query", "/TN", label])
    return True if answer is not None and answer[0] == 0 else None


def service_loaded(manager: str, label: str) -> bool | None:
    """같은 라벨이 이미 로드돼 있나 — 읽기 전용 조회만 한다(TR36). 0 아닌 종료가 모두
    「없음」은 아니다(P5 A-E2): 서비스 관리자가 「그런 서비스는 없다」고 답한 것만 False 이고,
    도메인 · 버스에 닿지 못한 것은 모른다(None)."""
    if manager == core.TASK:
        return _task_registered(label)
    if manager == core.LAUNCHD:
        exe = shutil.which("launchctl")
        if exe is None:
            return None
        answer = _query([exe, "print", f"gui/{os.getuid()}/{label}"])
        if answer is None:
            return None
        code, text = answer
        if code == 0:
            return True
        return False if LAUNCHD_NO_SERVICE in text else None
    exe = shutil.which("systemctl")
    if exe is None:
        return None
    unit = core.unit_name(label)
    answers = [_query([exe, "--user", word, unit]) for word in ("is-active", "is-enabled")]
    if any(answer is not None and answer[0] == 0 for answer in answers):
        return True
    active = answers[0]
    if active is None or active[0] != SYSTEMD_INACTIVE:
        return None
    state = active[1].strip().split("\n", 1)[0].strip()
    if state == SYSTEMD_FAILED:
        return True
    return False if state in SYSTEMD_ABSENT_STATES else None


# ── 운영 알아보기(결정 352) ──────────────────────────────────────────────────

#: setup 이 rcm 서비스를 찾는 시스템 자리 — launchd 의 모든 사용자 자리와 데몬 자리, systemd 의
#: 시스템 유닛과 모든 사용자의 사용자 유닛(`/etc/xdg` · `/usr/local/lib` 의 자리도 systemd 가
#: 읽는다, batch 12 L3). 시험이 바꿔 끼운다
SYSTEM_SERVICE_PLACES: tuple[Path, ...] = (
    Path("/Library/LaunchAgents"),
    Path("/Library/LaunchDaemons"),
    Path("/etc/systemd/system"),
    Path("/etc/systemd/user"),
    Path("/etc/xdg/systemd/user"),
    Path("/usr/local/lib/systemd/system"),
    Path("/usr/local/lib/systemd/user"),
)
#: root 가 읽고 `User=` · `UserName` 으로 띄우는 자리 — 그 유닛의 `%h` · `~` 는 이 사용자의 홈이
#: 아니다
_ROOT_PLACES = ("LaunchDaemons", "system")
#: 읽지 못한 서비스 파일이 rcm 의 것일 수 있나 — 바이트에 rcm 실행 파일 · 패키지 이름이 있다
_RCM_BYTES = re.compile(rb"(?<![\w.-])rcm(?![\w.-])|remote_ci_monitor|remote-ci-monitor")
#: 읽지 못한 파일의 이름이 rcm 같은가 — 앞뒤가 글자 · 숫자가 아닌 `rcm`, 패키지 이름(batch 11 MED)
_RCM_NAME = re.compile(r"(?<![a-z0-9])rcm(?![a-z0-9])|remote[_-]ci[_-]monitor")
#: 띄우는 명령 줄의 rcm — 앞뒤가 이름 글자가 아닌 `rcm`(경로 마디 `…/rcm/…` 는 아니다), 패키지
#: 이름. 파일 전체가 아니라 명령 줄만 본다: rcm-ci-connect 의 ci-watch plist 는 라벨과 스크립트 ·
#: 로그 경로에 rcm 이 들었지만 rcm 서비스가 아니다(batch 12 MED)
_RCM_COMMAND = re.compile(r"(?<![\w.-])rcm(?![\w./-])|remote_ci_monitor|remote-ci-monitor")
#: 서비스 하위 명령마다 data_dir 을 읽는 절과 그 환경 변수 · 기본값(config.py 와 같다)
_DATA_DIRS = {
    "serve": ("server", "RCM_SERVER_DATA_DIR", "~/.local/share/rcm"),
    "worker": ("worker", "RCM_WORKER_DATA_DIR", "~/.local/share/rcm-worker"),
}


def account_home() -> Path | None:
    """이 사용자의 passwd 홈 — `$HOME` 이 다른 곳을 가리켜도 그 계정의 서비스가 있는 자리다
    (batch 10 H3). passwd 를 읽지 못하면 None. 시험이 바꿔 끼운다. Windows 는 `USERPROFILE` 이다."""
    if winapi.IS_WINDOWS:
        profile = os.environ.get("USERPROFILE")
        return Path(profile) if profile else None
    try:
        import pwd

        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, OSError):
        return None


def real_path(path: Path) -> Path:
    """심볼릭 링크를 푼 경로 — 있는 조상까지 `realpath` 로 풀고 없는 꼬리는 그대로 붙인다."""
    head = Path(os.path.abspath(path))
    tail: list[str] = []
    while not os.path.lexists(head) and head != head.parent:
        tail.append(head.name)
        head = head.parent
    return Path(os.path.realpath(head)).joinpath(*reversed(tail))


def scan_homes() -> list[Path]:
    """스캔이 사용자 자리를 찾는 홈 — `$HOME` 과 passwd 의 홈(`account_home`) 둘 다다. 다르면 둘
    다 본다: `HOME=/tmp/x rcm setup --config <진짜 홈>/…` 가 `$HOME` 만 보는 스캔을 지났다(batch
    10 H3). passwd 에서 그 홈을 찾지 못하면 `$HOME` 만 믿지 않고 거절한다(batch 11 L3) — 그 홈
    아래의 운영 서비스를 볼 수 없다."""
    account = account_home()
    if winapi.IS_WINDOWS:
        if account is None:
            raise SetupFailed(
                "cannot find this account's home — refusing (nothing was written); USERPROFILE is "
                "not set, so setup cannot look for the rcm services under it"
            )
        return [account]
    if account is None:
        raise SetupFailed(
            f"cannot find this account's home — refusing (nothing was written); uid {os.getuid()} "
            "has no home in the user database, so setup cannot look for the rcm services under it"
        )
    return [Path.home(), account]


def service_places(
    homes: Sequence[Path], environ: Mapping[str, str]
) -> list[tuple[Path, bool, Path]]:
    """(자리, root 자리인가, 그 자리의 홈). 홈마다 사용자 자리(`~/Library/LaunchAgents`,
    `~/.config/systemd/user`, `~/.local/share/systemd/user` — 실제 홈 아래의 기본 XDG 자리),
    `$XDG_CONFIG_HOME/systemd/user`, `$XDG_DATA_HOME/systemd/user`, 시스템 자리
    (`SYSTEM_SERVICE_PLACES`)다. 심볼릭 링크를 푼 자리가 같으면 한 번만 본다. Windows 는 홈만 본다
    — launchd · systemd 의 시스템 자리가 없고 등록된 작업의 폴더는 일반 계정이 나열할 수 없다."""
    if winapi.IS_WINDOWS:
        return [(core.install_dir(core.SYSTEMD, home), False, home) for home in homes]
    first = homes[0]
    found: list[tuple[Path, bool, Path]] = []
    for home in homes:
        found.append((home / "Library" / "LaunchAgents", False, home))
        found.append((home / ".config" / "systemd" / "user", False, home))
        # systemd 는 데이터 자리의 사용자 유닛도 읽는다(batch 12 L3)
        found.append((home / ".local" / "share" / "systemd" / "user", False, home))
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"):
        xdg = environ.get(name)
        if xdg and os.path.isabs(xdg):
            found.append((Path(xdg) / "systemd" / "user", False, first))
    found += [(place, place.name in _ROOT_PLACES, first) for place in SYSTEM_SERVICE_PLACES]
    out: list[tuple[Path, bool, Path]] = []
    seen: set[Path] = set()
    for place, root, home in found:
        key = real_path(place)
        if key not in seen:
            seen.add(key)
            out.append((place, root, home))
    return out


def _editable_checkout(venv: Path) -> Path | None:
    """venv 가 editable 로 설치한 rcm 소스 폴더(`direct_url.json`). 없거나 못 읽으면 None."""
    for info in venv.glob("lib/python*/site-packages/remote_ci_monitor-*.dist-info"):
        try:
            record = json.loads((info / "direct_url.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or not (record.get("dir_info") or {}).get("editable"):
            continue
        url = str(record.get("url", ""))
        if url.startswith("file://"):
            return real_path(Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)))
    return None


def _venv_of(program: str | None, env: Mapping[str, str]) -> Path | None:
    """서비스가 실행하는 파일의 venv. 먼저 링크를 따라가지 않은 `…/bin/x` 의 위를 본다 —
    `<venv>/bin/python -m remote_ci_monitor` 의 `bin/python` 은 시스템 파이썬으로 가는 링크라
    따라가면 venv 를 놓친다(batch 10 M2). 거기에 `pyvenv.cfg` 가 없으면 링크를 푼 자리를 본다
    (`~/.local/bin/rcm` → `<venv>/bin/rcm`). 이름만 적혀 있으면 서비스의 PATH 로 찾는다."""
    if not program:
        return None
    found = program if os.path.isabs(program) else shutil.which(program, path=env.get("PATH"))
    if not found:
        return None
    for exe in (Path(os.path.abspath(found)), Path(os.path.realpath(found))):
        venv = exe.parent.parent
        if (venv / "pyvenv.cfg").is_file():
            return real_path(venv)
    return None


def rcm_program(program: str | None, env: Mapping[str, str]) -> bool:
    """서비스가 띄우는 실행 파일이 이름과 상관없이 rcm 인가(batch 12 MED) — 링크를 푼 이름이
    `rcm` 이거나(`~/.local/bin/ci-hub` → `<venv>/bin/rcm`), remote_ci_monitor 가 설치된
    venv(`pyvenv.cfg`)의 bin 에 든 파이썬이 아닌 실행 파일이다. 그 venv 의 파이썬은 다른
    스크립트도 띄우므로 이것만으로는 rcm 이 아니다."""
    if not program:
        return False
    found = program if os.path.isabs(program) else shutil.which(program, path=env.get("PATH"))
    if not found:
        return False
    real = Path(os.path.realpath(found))
    if real.name == "rcm":
        return True
    if real.name.startswith("python") or real.parent.name != "bin":
        return False
    venv = real.parent.parent
    installed = venv.glob("lib/python*/site-packages/remote_ci_monitor-*.dist-info")
    return (venv / "pyvenv.cfg").is_file() and any(installed)


def _runs_rcm(argv: Sequence[str], env: Mapping[str, str]) -> bool:
    """명령 하나(argv)가 rcm 을 띄우는 것처럼 보이나 — 실행 파일이 rcm 이거나(`rcm_program`)
    명령 줄에 rcm 이 보인다(`_RCM_COMMAND`)."""
    program = argv[0].lstrip("@-:+!") if argv else None
    return rcm_program(program, env) or any(_RCM_COMMAND.search(word) for word in argv)


#: 띄우는 명령이 `python -m remote_ci_monitor` 인가 — 패키지 이름만 준 꼴(batch 10 M2)
_PACKAGE_MODULE = ["-m", "remote_ci_monitor"]


def _launch(sf: Any) -> dict[str, Any] | None:
    """서비스가 rcm 을 띄우는 인자 — doctor 가 푼 것. doctor 가 풀지 않는
    `python -m remote_ci_monitor …` 는 `.cli` 꼴로 바꿔 같은 파서로 푼다."""
    from remote_ci_monitor import doctor

    if sf.launch is not None:
        return dict(sf.launch)
    argv = list(sf.argv)
    if rcm_program(sf.program, sf.env):  # 다른 이름의 rcm — rcm 의 인자로 읽는다(batch 12 MED)
        return doctor.rcm_launch("rcm", ["rcm", *argv[1:]])
    if sf.program and os.path.basename(sf.program).startswith("python"):
        if argv[1:3] == _PACKAGE_MODULE:
            return doctor.rcm_launch(
                sf.program, [argv[0], "-m", "remote_ci_monitor.cli", *argv[3:]]
            )
    return None


def _service_path(raw: str, *, home: str | None, workdir: str) -> Path | None:
    """서비스가 받은 경로 글자 하나를 그 서비스의 눈으로 푼다 — `~` 는 그 서비스의 홈, 상대
    경로는 작업 폴더 기준. 풀 수 없으면(홈을 모르는 `~`, `~user`) None."""
    if raw == "~" or raw.startswith("~/"):
        if not home:
            return None
        raw = home.rstrip("/") + raw[1:]
    elif raw.startswith("~"):
        return None
    return real_path(Path(os.path.join(workdir, raw)))


def unread_may_be_rcm(path: Path) -> bool:
    """권한 때문에 읽지 못한 서비스 파일이 rcm 의 것일 수 있나 — 내용을 볼 수 없으니 이름으로
    가린다(batch 11 MED). 파일 이름이나, 링크면 링크가 가리키는 파일 이름이 rcm 같으면(`_RCM_NAME`,
    `doctor.looks_like_rcm` 의 라벨 규칙) 참이다. 이름을 판단할 수 없을 때(UTF-8 이 아닌 이름, 빈
    이름, 링크를 풀지 못함)도 참이다(닫는 쪽)."""
    from remote_ci_monitor import doctor

    try:
        names = dict.fromkeys((path.name, real_path(path).name))
    except (OSError, ValueError):
        return True
    for name in names:
        try:
            text = os.fsencode(name).decode("utf-8")
        except UnicodeDecodeError:
            return True
        stem = text.rsplit(".", 1)[0]
        if not stem.strip():
            return True
        if _RCM_NAME.search(text.casefold()):
            return True
        if doctor.looks_like_rcm(doctor.ServiceFile(path=Path(text), label=stem)):
            return True
    return False


def _unread(path: Path, reason: str) -> core.RcmService:
    """읽지 못한 서비스 파일 하나 — 이름이 rcm 같으면 닫는 쪽(`problem`), 분명히 다른 프로그램이면
    경고만(batch 11 MED: rcm 과 무관한 파일 하나가 setup 전체를 막았다)."""
    if unread_may_be_rcm(path):
        return core.RcmService(path.stem, real_path(path), problem=reason, entry=path)
    return core.RcmService(
        path.stem,
        real_path(path),
        warning=f"could not read {path} — skipped; if it runs rcm, setup cannot protect it",
        entry=path,
    )


def _rcm_service(path: Path, *, home: Path, root: bool) -> core.RcmService | None:
    """서비스 파일 하나 → rcm 서비스의 사실. rcm 의 서비스가 아님이 확실하면 None."""
    from remote_ci_monitor import doctor

    file = real_path(path)
    stem = path.name.rsplit(".", 1)[0]
    data: bytes | None = None
    try:
        data = path.read_bytes()
        sf = doctor.read_service_file(path, user_home=None if root else str(home), system=root)
    except (OSError, doctor.ServiceFileUnreadable) as e:
        if isinstance(e, OSError) or isinstance(e.__cause__, OSError):
            # 읽지 못했으면(권한 거부 · EIO …) 바이트로 가릴 수 없다 — 조용히 건너뛰지 않고
            # 이름으로 가린다(batch 10 L1 · 11 MED · 12 L2)
            why = e.strerror if isinstance(e, OSError) else e.reason
            return _unread(path, f"setup cannot read it ({why or type(e).__name__})")
        named = doctor.looks_like_rcm(doctor.ServiceFile(path=path, label=stem))
        if named or (data is not None and _RCM_BYTES.search(data)):
            reason = f"setup cannot read it ({e.reason})"
            return core.RcmService(stem, file, (stem,), problem=reason, entry=path)
        return None
    name = sf.label if path.suffix == ".plist" and sf.label else stem
    names = tuple(dict.fromkeys(n for n in (sf.label, stem) if n))

    def problem(why: str) -> core.RcmService:
        return core.RcmService(name, file, names, data=data, problem=why, entry=path)

    launch = _launch(sf)
    if sum(_runs_rcm(argv, sf.env) for argv in sf.exec_argvs) > 1:
        # rcm 을 띄우는 ExecStart= 가 둘 이상이다 — 어느 것의 설정을 지킬지 고르지 않고 닫는
        # 쪽이다(batch 12 L1)
        return problem("it has several ExecStart= lines that start rcm")
    if launch is None:
        exec_unread = [u for u in sf.unreadable_lines if "ExecStart" in u]
        if exec_unread and data is not None and _RCM_BYTES.search(data):
            # 띄우는 명령 줄을 끝내 읽지 못했는데 바이트에 rcm 이 있다 — 이름이 rcm 같지 않아도
            # 닫는 쪽이다(doctor 의 `_matching` 과 같은 규칙, batch 11 HIGH)
            return problem(f"setup cannot read its {exec_unread[0]}")
        if rcm_program(sf.program, sf.env) or doctor.looks_like_rcm(sf):
            return problem("setup cannot tell which rcm command it starts")
        commands = [[sf.program or "", *sf.argv], *sf.exec_argvs]
        if any(_RCM_COMMAND.search(word) for argv in commands for word in argv):
            # `sh -c "cd x;rcm serve"` · `(rcm …)` · `'rcm'` · `$(which rcm)` — 낱말로 나눠
            # 보는 `looks_like_rcm` 이 놓친다. 명령 줄에 rcm 이 보이면 닫는 쪽이다(batch 12 MED)
            return problem(
                "its command line runs rcm in a way setup cannot read (through a shell, a "
                "subshell, a quoted or a substituted name)"
            )
        return None
    if sf.launch_unexpanded:
        return problem("its command line has a systemd specifier setup does not expand")
    if sf.launch_vars:  # systemd 는 펼치고 setup 은 펼치지 않는다(batch 11 L4)
        return problem("its command line uses $VARIABLES setup does not expand")
    skipped = [*sf.unfollowed, *sf.unreadable_lines]
    if skipped:  # 그 줄에 data_dir · 설정이 있을 수 있다 — 닫는 쪽이다(batch 10 M3)
        return problem(f"setup does not follow some of its lines ({'; '.join(skipped)})")
    service_home = sf.env.get("HOME") or (None if root else str(home))
    if sf.workdir is not None and os.path.isabs(sf.workdir):
        workdir = sf.workdir
    elif sf.workdir_unknown:
        return problem("setup cannot tell its working directory")
    else:  # launchd 와 시스템 유닛은 `/`, systemd 사용자 유닛은 그 사용자의 홈에서 돈다
        workdir = "/" if path.suffix == ".plist" or root else (service_home or "/")
    venv = _venv_of(sf.program, sf.env)
    checkout = _editable_checkout(venv) if venv is not None else None
    command = launch.get("command")
    raw_config = launch.get("config") or sf.env.get("RCM_CONFIG")
    config = None
    if raw_config:
        config = _service_path(str(raw_config), home=service_home, workdir=workdir)
        if config is None:
            return problem(f"setup cannot resolve its config path {raw_config}")
    data_dir: Path | None = None
    others: tuple[Path, ...] = ()
    if command in _DATA_DIRS:
        if config is None:
            return problem("it names no --config, so setup cannot tell which config it reads")
        section, env_name, default = _DATA_DIRS[command]
        try:
            with config.open("rb") as fh:
                doc = tomllib.load(fh)
        except (OSError, ValueError) as e:
            why = getattr(e, "strerror", None) or type(e).__name__
            return problem(f"setup cannot read its config {config} ({why})")
        table = doc.get(section)
        declared = table.get("data_dir") if isinstance(table, dict) else None
        # 설정의 data_dir(없으면 기본값), env, 유닛의 `--data-dir` — 우선순위를 흉내 내지 않고
        # 모두 지킨다(batch 10 M1). 이긴 쪽만 고르면 진 쪽의 진짜 DB 를 놓친다
        raws = [declared if isinstance(declared, str) else default]
        raws += [raw for raw in (sf.env.get(env_name), launch.get("data_dir")) if raw]
        dirs: list[Path] = []
        for raw_data in raws:
            resolved = _service_path(str(raw_data), home=service_home, workdir=workdir)
            if resolved is None:
                return problem(f"setup cannot resolve its data_dir {raw_data}")
            dirs.append(resolved)
        data_dir, others = dirs[0], tuple(dirs[1:])
    return core.RcmService(
        name, file, names, config, data_dir, venv, checkout, data, data_dirs=others, entry=path
    )


def scan_services(
    homes: Sequence[Path] | None = None, environ: Mapping[str, str] | None = None
) -> list[core.RcmService]:
    """이 머신에서 찾을 수 있는 rcm 서비스 — 지원하는 자리의 `*.plist` · `*.service` 만 본다
    (결정 352). 설정은 TOML 로 읽기만 하고 DB 는 열지 않는다. 읽지 못하는 자리(권한)도 닫는
    쪽이다 — 그 안에 rcm 서비스가 있는지 모른다."""
    homes = scan_homes() if homes is None else homes
    environ = os.environ if environ is None else environ
    out: list[core.RcmService] = []
    for place, root, home in service_places(homes, environ):
        try:
            entries = sorted(place.iterdir())
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as e:
            reason = f"setup cannot list that folder ({e.strerror or type(e).__name__})"
            out.append(core.RcmService(place.name, real_path(place), problem=reason))
            continue
        for path in entries:
            if path.suffix not in (".plist", ".service"):
                continue
            try:
                regular = path.is_file()
            except OSError as e:  # stat 할 권한이 없다 — 그 파일이 무엇인지 모른다(batch 10 L1)
                reason = f"setup cannot look at it ({e.strerror or type(e).__name__})"
                if isinstance(e, PermissionError):  # 이름으로 가린다(batch 11 MED)
                    out.append(_unread(path, reason))
                else:
                    out.append(
                        core.RcmService(path.stem, real_path(path), problem=reason, entry=path)
                    )
                continue
            if not regular:
                continue
            found = _rcm_service(path, home=home, root=root)
            if found is not None:
                out.append(found)
    return out


def host_facts() -> dict[str, Any]:
    from remote_ci_monitor import hostsample

    return hostsample.host_facts()


@dataclass
class World:
    """바깥 세계 — `cmd_setup` 이 진짜를 채우고 시험이 바꿔 끼운다."""

    platform: str = sys.platform
    stdin: TextIO = field(default_factory=lambda: sys.stdin)
    stdout: TextIO = field(default_factory=lambda: sys.stdout)
    stderr: TextIO = field(default_factory=lambda: sys.stderr)
    #: 물어도 되나 — stdin 과 stderr 가 모두 TTY 일 때(결정 240, doctor 와 같은 함수)
    interactive: Callable[[], bool] = field(default_factory=lambda: _is_tty)
    addresses: Callable[[], list[str]] = addresses
    is_local_address: Callable[[str], bool] = is_local_address
    port_in_use: Callable[[str, int], bool | None] = port_in_use
    service_loaded: Callable[[str, str], bool | None] = service_loaded
    host_facts: Callable[[], dict[str, Any]] = host_facts
    find_rcm: Callable[[], tuple[Path | None, bool]] = find_rcm
    services: Callable[[], list[core.RcmService]] = scan_services
    #: `--pair`: TTY 에서 코드를 되울리지 않고 읽는다(프롬프트는 터미널로)
    read_code: Callable[[str], str] = field(default_factory=lambda: getpass.getpass)
    #: `--pair`: 교환의 `host_name` 이 될 호스트 이름
    host_name: Callable[[], str] = field(default_factory=lambda: socket.gethostname)
    #: `--pair`: 교환 · 주소 확인의 전체 기한을 재는 단조 시계. `--knock` 의 신청 간격 · 60분도
    clock: Callable[[], float] = field(default_factory=lambda: time.monotonic)
    #: `--knock`: 신청 사이의 잠(M5w §4.5) — 시험은 시계와 함께 손으로 민다
    sleep: Callable[[float], None] = field(default_factory=lambda: time.sleep)
    #: `--knock` LAN 모드: 같은 망의 코디네이터 찾기(`mdns.discover`)
    discover: Callable[[], list[Any]] = field(default_factory=lambda: _discover)
    #: 역할 없는 setup 의 코디네이터 찾기(`mdns.search_servers`, M8 §4.3) — 시험은 결과를 정해 준다
    search: Callable[[], Any] = field(default_factory=lambda: _search)
    #: `--knock` LAN 모드: 연결 대기 알림 응답기 만들기(`mdns.KnockResponder`)
    knock_responder: Callable[..., Any] = field(default_factory=lambda: _knock_responder)
    #: `--knock`: WSL 안인가(`cli._in_wsl`, F49 — cli 는 늦게 들여온다)
    in_wsl: Callable[[], bool] = field(default_factory=lambda: _in_wsl)
    #: 도는 Python 이 설치된 폴더 — Microsoft Store 판인지 본다(Windows, M5y 결정 486)
    base_prefix: str = sys.base_prefix
    #: 부팅 작업이 돌 계정의 SID(Windows, 결정 474)
    task_user: Callable[[], str] = field(default_factory=lambda: winapi.user_sid)
    #: 부팅 작업이 띄울 `pythonw.exe` — 없으면 None(Windows)
    pythonw: Callable[[], str | None] = field(default_factory=lambda: find_pythonw)
    #: 설정을 다 쓴 바로 뒤에 계획을 받는 자리 — 한 줄 설치가 무엇을 골랐는지(역할 · 설정 · 라벨 ·
    #: 서비스 파일) 안다(M8 §4.2 9). 기본은 없다
    on_written: Callable[[Plan], None] | None = None
    #: 끝의 보고(파일 목록 · 서비스를 올리는 명령 · 제거 줄)를 찍나 — 등록을 직접 하는 설치
    #: 프로그램은 끈다. 경고와 짝지은 줄은 끄더라도 나온다
    report: bool = True
    #: 새 `server.toml` 의 `worker_binaries_dir` — 한 줄 설치가 Rust 워커용 바이너리를 둘 폴더를
    #: 준다(M8 §4.7). 기본은 없다: 템플릿의 주석 줄이 그대로 남는다
    worker_binaries_dir: str | None = None
    #: Windows 의 서버 역할(M17 §4.5): 관리자 권한이 필요한 일(작업 · 방화벽 · 망 범주 · 되돌리기)을
    #: UAC 한 번으로 승격된 단계에 맡긴다. 시험은 이것을 바꿔 끼운다
    elevate: Callable[[elevated.Request], elevated.Outcome] = field(
        default_factory=lambda: _elevate
    )
    #: 연결된 망 프로필(승격 없이 읽는다). 못 읽으면 `OSError`
    profiles: Callable[[], list[dict]] = field(default_factory=lambda: _profiles)
    #: 등록된 작업의 XML — 없으면 None, 못 읽으면 `OSError`
    task_xml: Callable[[str], bytes | None] = field(default_factory=lambda: _task_xml)
    #: `revert-wanted` 표시가 있나 · 지운다. 표시는 「있다 / 없다」만 뜻한다(WM138)
    revert_wanted: Callable[[], bool] = field(default_factory=lambda: revert_wanted)
    clear_revert: Callable[[], None] = field(default_factory=lambda: clear_revert)
    #: `ssh-admin-wanted` 표시를 지운다(`--apply-ssh-key` 가 끝났을 때). 못 지우면 `OSError`
    clear_admin_wanted: Callable[[], None] = field(default_factory=lambda: clear_admin_wanted)
    #: 이 계정의 `worker.toml` — 없으면 None
    worker_config: Callable[[], Path | None] = field(default_factory=lambda: _worker_config)
    #: 승격된 단계가 적은 새 관리자 키의 지문을 워커의 `admin_pending` 으로 적는다(승격 없이)
    commit_admin_pending: Callable[[Path], None] = field(
        default_factory=lambda: _commit_admin_pending
    )
    #: 이 창이 이미 승격됐나 — 그러면 `--revert-network` 이 UAC 없이 여기서 한다
    is_elevated: Callable[[], bool] = field(default_factory=lambda: _is_elevated)
    #: 승격된 창에서 요청을 이 프로세스 안에서 한다(UAC 없이)
    run_here: Callable[[elevated.Request], elevated.Outcome] = field(
        default_factory=lambda: _run_here
    )
    #: 서버의 bind 주소를 가진 인터페이스의 색인 — 0.0.0.0 이면 기본 경로의 인터페이스. 모르면 None,
    #: 못 읽으면 `OSError`(S3)
    bind_index: Callable[[str], int | None] = field(default_factory=lambda: _bind_index)
    #: `installed.json` 에 기록된 망 프로필 목록(승격 없이 읽는다 — 믿을 수 없으면 비었다)
    recorded_networks: Callable[[], list[dict]] = field(default_factory=lambda: _recorded_networks)
    #: §4.6 이 세는 인터페이스의 색인 — 와일드카드 bind 에서 기본 경로가 가상일 때의 마지막 길(R2-4)
    counted_indexes: Callable[[], list[int]] = field(default_factory=lambda: _counted_indexes)
    #: Windows 에서 「메인 없음」을 믿어도 되나 보려고 읽는 망 · 방화벽 조회의 JSON(§4.6).
    #: 못 읽으면 `OSError`
    network_view: Callable[[], str] = field(default_factory=lambda: network_view)
    #: 찾기가 질의를 보낸 인터페이스의 IPv4 주소 · rcm 의 Python 실행 파일(§4.6 3). 찾기 결과가 보낸
    #: 주소를 싣고 있으면(`ServerSearch.asked`) 그것이 앞선다 — 이 목록은 싣지 않은 결과의 길이다
    queried_ips: Callable[[], list[str]] = field(default_factory=lambda: _queried_ips)
    #: 찾기가 아는 활성 인터페이스 (색인, IPv4 주소) — 망 조회가 하나씩 맞아야 한다(검토 1.2)
    active_adapters: Callable[[], list[tuple[int, str]]] = field(
        default_factory=lambda: _active_adapters
    )
    #: 이 컴퓨터에 등록된 rcm 지킴이 작업(Windows, 어느 라벨이든). 못 읽으면 `OSError`
    windows_tasks: Callable[[], list[WindowsTask]] = field(
        default_factory=lambda: scan_windows_tasks
    )
    rcm_pythons: Callable[[], tuple[str, ...]] = field(default_factory=lambda: _rcm_pythons)
    #: 마지막 판정이 「믿을 수 없다」고 한 까닭(`_proposal_of` 가 채운다) — 묻기 전에 보여 준다
    unsure_reasons: tuple[str, ...] = ()


# ── Windows 에서 「메인 없음」을 믿을 수 있나 — 망 · 방화벽 조회(M17 §4.6) ────────

#: 읽기만 하는 PowerShell 한 번. `Get-NetAdapter -IncludeHidden` · `Get-NetIPConfiguration` ·
#: `Get-NetConnectionProfile` 을 인터페이스 색인으로 묶되 몇 개가 맞았는지 세어 싣는다(하나만 맞아야
#: 맞춘 것이고 여럿이 맞는 것을 하나로 고르지 않는다 — 판정이 본다). 설정이 말하는 GUID 도 싣는다.
#: `Get-NetFirewallProfile -PolicyStore
#: ActiveStore`(그룹 정책 · MDM 이 합쳐진 실제 값)와 켜진 UDP 차단 규칙, `SecurityCenter2` 의
#: 방화벽 제품을 더해 JSON 으로 낸다. `netsh` 가 찍는 지역화된 글은 읽지 않는다. 결과는 표준
#: 출력으로 온다(`winnet.PREAMBLE` 이 출력을 UTF-8 로 고정한다) — 한국어 별칭도 그대로다.
NETWORK_VIEW_SCRIPT = winnet.PREAMBLE + (
    r"""
$cfg = @(Get-NetIPConfiguration -All)
$profiles = @(Get-NetConnectionProfile)
$ifs = @(Get-NetAdapter -IncludeHidden | ForEach-Object {
  $a = $_
  $c = @($cfg | Where-Object { $_.InterfaceIndex -eq $a.InterfaceIndex })
  $p = @($profiles | Where-Object { $_.InterfaceIndex -eq $a.InterfaceIndex })
  $cc = $(if ($c.Count -eq 1) { $c[0] } else { $null })
  $pp = $(if ($p.Count -eq 1) { $p[0] } else { $null })
  [pscustomobject]@{
    guid = [string]$a.InterfaceGuid; index = [int]$a.InterfaceIndex; alias = [string]$a.Name
    type = [int]$a.InterfaceType; up = ([string]$a.Status -eq 'Up'); hidden = [bool]$a.Hidden
    ipv4 = @($cc.IPv4Address | ForEach-Object { [string]$_.IPAddress })
    gateway = [bool]($cc.IPv4DefaultGateway)
    category = $(if ($pp) { [int]$pp.NetworkCategory } else { $null })
    cfg_count = [int]$c.Count; profile_count = [int]$p.Count
    cfg_guid = $(if ($cc -and $cc.NetAdapter) { [string]$cc.NetAdapter.InterfaceGuid }
      else { $null })
  }
})
$fw = @(Get-NetFirewallProfile -PolicyStore ActiveStore | ForEach-Object {
  [pscustomobject]@{ profile = [string]$_.Name
    enabled = $(if ($null -eq $_.Enabled) { $null } else { [int]$_.Enabled })
    inbound = $(if ($null -eq $_.AllowInboundRules) { $null } else { [int]$_.AllowInboundRules })
    unicast = $(if ($null -eq $_.AllowUnicastResponseToMulticast) { $null }
      else { [int]$_.AllowUnicastResponseToMulticast }) }
})
try {
  $found = @(Get-NetFirewallRule -PolicyStore ActiveStore -Direction Inbound -Action Block `
    -Enabled True)
} catch {
  if ($_.CategoryInfo.Category -eq 'ObjectNotFound') { $found = @() } else { throw }
}
$rules = @($found | ForEach-Object {
  $port = $_ | Get-NetFirewallPortFilter
  $app = $_ | Get-NetFirewallApplicationFilter
  [pscustomobject]@{ name = [string]$_.Name; profile = [string]$_.Profile
    protocol = [string]$port.Protocol; local_port = [string]$port.LocalPort
    program = [string]$app.Program }
})
try {
  $products = @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName FirewallProduct |
    ForEach-Object { [string]$_.displayName })
} catch { $products = $null }
ConvertTo-Json -Compress -Depth 4 -InputObject ([pscustomobject]@{
  interfaces = $ifs; firewall = $fw; rules = $rules; products = $products })
"""
)


def network_view() -> str:
    """이 컴퓨터의 망 · 방화벽 상태를 읽은 JSON 글. 못 읽으면 `OSError`. 읽기만 한다."""
    return winnet.Real()._ps(NETWORK_VIEW_SCRIPT)


def _rcm_pythons() -> tuple[str, ...]:
    """rcm 의 Python 이 될 수 있는 실행 파일 — 도는 것과 그 옆의 `python.exe` · `pythonw.exe`."""
    here = Path(sys.executable)
    names = (here.name, "python.exe", "pythonw.exe")
    return tuple(dict.fromkeys(str(here.with_name(n)) for n in names))


def _queried_ips() -> list[str]:
    """찾기가 질의를 보낸 인터페이스의 IPv4 주소 — `mdns.interface_ips` 와 같다(Windows)."""
    from remote_ci_monitor import mdns

    return mdns.interface_ips()


def _active_adapters() -> list[tuple[int, str]]:
    """찾기가 아는 활성 인터페이스 — 켜져 있고 루프백이 아닌 IPv4 주소마다 (색인, 주소). 못 읽으면
    `OSError`."""
    if not winapi.IS_WINDOWS:
        return []
    return [
        (one.index, one.address)
        for one in winapi.ipv4_adapters()
        if one.up and one.kind != winapi.IF_TYPE_LOOPBACK and not one.address.startswith("127.")
    ]


def _windows_verdict(world: World, search: Any = None) -> core.WindowsVerdict:
    """찾기가 0대였을 때 Windows 컴퓨터가 「메인 없음」을 믿어도 되나(§4.6). 조회가 실패하거나 읽을
    수 없으면 믿지 않는다. 물은 인터페이스는 이 찾기가 **질의를 보낸** 주소(`search.asked`)다 —
    실패한 인터페이스를 다시 세지 않는다. 주소를 싣지 않은 결과는 `world.queried_ips()` 를 쓴다."""
    try:
        view = core.parse_network_view(world.network_view())
        inventory = world.active_adapters()
    except (OSError, ValueError, winapi.MayHaveHappened) as e:
        text = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
        return core.WindowsVerdict(False, (f"could not read the network state ({text})",))
    asked = getattr(search, "asked", None)
    if asked is None:
        asked = world.queried_ips()
    return core.windows_main_verdict(
        view,
        asked,
        world.rcm_pythons(),
        local_port=getattr(search, "local_port", None),
        inventory=inventory,
    )


# ── Windows 에 등록된 rcm 지킴이 작업(첫 설치 보호 · 되돌리기) ─────────────────────

#: 루트 폴더의 작업 가운데 rcm 지킴이를 띄우는 것의 XML 을 모두 낸다 — 읽기만 한다
TASK_INVENTORY_SCRIPT = winnet.PREAMBLE + (
    r"""
$found = @(Get-ScheduledTask -TaskPath '\' | Where-Object {
  @($_.Actions | Where-Object {
    $_.Arguments -like '*remote_ci_monitor.worker_keeper*' }).Count -gt 0
})
foreach ($t in $found) { Export-ScheduledTask -InputObject $t }
"""
)


@dataclass(frozen=True)
class WindowsTask:
    """등록된 rcm 지킴이 작업 하나 — `role` 은 `server` · `worker`, `config` 는 지키는 설정 파일."""

    label: str
    role: str
    config: str
    standby: bool = False


_TASK_ELEMENT = re.compile(r"<Task\b[^>]*>.*?</Task>", re.DOTALL)
_TASK_START = re.compile(r"<Task\b")
_XML_DECLARATION = re.compile(r"<\?xml\b[^>]*\?>")
_TASK_URI = re.compile(r"<URI>\s*\\*([^<]*?)\s*</URI>")


def parse_task_inventory(raw: str) -> list[WindowsTask]:
    """`Export-ScheduledTask` 가 이어 낸 XML 에서 rcm 지킴이 작업을 뽑는다. 빈 글은 작업 없음이다.
    작업 XML 이 하나도 없는 글이나 rcm 의 글자가 든 읽을 수 없는 작업은 `ValueError` — 부르는 쪽이
    「모른다」로 읽는다. 지킴이가 아닌 작업(다른 프로그램)은 건너뛴다."""
    if not raw.strip():
        return []
    elements = _TASK_ELEMENT.findall(raw)
    if not elements:
        raise ValueError("the task list is not task XML")
    # 끝까지 닫힌 작업만 읽었는지 본다 — 작업 사이에 남는 것은 XML 선언과 빈칸뿐이어야 한다. 그 밖의
    # 글(반쯤에서 끊긴 다음 작업 · 알 수 없는 꼬리)은 「없다」가 아니라 「읽지 못했다」다(R16 · O5)
    rest = _XML_DECLARATION.sub("", _TASK_ELEMENT.sub("", raw))
    # mutcheck: win-task-inventory-partial-is-empty
    cut_off = len(_TASK_START.findall(raw)) != len(elements)
    # mutcheck: win-task-inventory-tail-ignored
    if cut_off or rest.strip():
        raise ValueError("the task list ends in text that is not a complete task")
    out: list[WindowsTask] = []
    for element in elements:
        try:
            actions = core.task_exec_actions(element)
        except ValueError:
            if core.KEEPER_MODULE in element:
                raise
            continue
        named = _TASK_URI.search(element)
        for _command, arguments in actions:  # mutcheck: win-task-inventory-first-action-only
            if arguments[:2] != ("-m", core.KEEPER_MODULE):
                # 지킴이의 모듈 이름이 든 동작이 정해진 꼴(`-m <모듈> …`)이 아니면 PowerShell 의
                # 걸러내기는 잡았는데 우리는 못 읽은 것이다 — 「없다」가 아니라 「모른다」(O5)
                if any(core.KEEPER_MODULE in word for word in arguments):
                    raise ValueError("a task action looks like the keeper but cannot be read")
                continue
            words = list(arguments)
            config = words[words.index("--config") + 1] if "--config" in words[:-1] else ""
            out.append(
                WindowsTask(
                    label=named.group(1) if named else "(unnamed)",
                    role="server" if "serve" in words and "--role" in words else "worker",
                    config=config,
                    standby="--standby" in words,
                )
            )
    return out


def scan_windows_tasks() -> list[WindowsTask]:
    """이 컴퓨터에 등록된 rcm 지킴이 작업. Windows 가 아니면 없다. 못 읽으면 `OSError` ·
    `ValueError`."""
    if not winapi.IS_WINDOWS:
        return []
    return parse_task_inventory(winnet.Real()._ps(TASK_INVENTORY_SCRIPT))


#: 승격 없는 쪽이 남기는 「되돌릴 것이 있다」 표시(떠나기가 쓴다). 내용은 읽지 않는다
REVERT_MARK = "revert-wanted"


def _revert_mark() -> Path:
    return paths.state_dir(xdg=False, name=REVERT_MARK) / REVERT_MARK


def _revert_mark_text() -> str:
    """표시의 경로를 사람에게 말할 글로 — 상태 폴더를 옮기는 중이면 경로를 풀 수 없다(`Moving`).
    오류를 다루는 길에서 부르므로 또 새 나가지 않게 한다(R5)."""
    try:
        return str(_revert_mark())
    except (OSError, paths.Moving):
        return f"the {REVERT_MARK} file in the rcm state folder"


def revert_wanted() -> bool:
    """`%LOCALAPPDATA%\\rcm\\state\\revert-wanted` 가 있나. 있다 / 없다만 본다 — 승격된 쪽은 이
    파일의 내용을 믿지 않으므로 여기서도 읽지 않는다(WM138)."""
    try:
        return os.path.lexists(_revert_mark())
    except (OSError, paths.Moving):
        return False


def mark_revert() -> None:
    """은퇴한 Windows 메인이 남기는 「되돌릴 것이 있다」 표시를 쓴다(WM99). 규칙과 범주는 승격 없이
    못 바꾸므로 지금은 아무것도 바꾸지 않고 표시만 둔다 — 다음 `rcm setup` 이 승격해 되돌린다. 있는
    표시는 그대로 둔다. 쓰지 못하면 `OSError`."""
    path = _revert_mark()
    if os.path.lexists(path):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    data = b""  # 있다 / 없다만 본다(§4.5) — 내용이 없다
    if winapi.IS_WINDOWS:
        winfiles.write_private(path, data)
    else:
        path.write_bytes(data)


#: 되돌리기를 마친 때를 적는 상태 파일 — 은퇴 표식의 `revert_noted` 가 아니라 이것이 되돌린 일의
#: 기록이다(그 갱신은 실패할 수 있다, R14)
REVERT_DONE = "revert-done"


def _revert_done() -> Path:
    return paths.state_dir(xdg=False, name=REVERT_DONE) / REVERT_DONE


def reverted_since(at: Any) -> bool:
    """`at`(은퇴한 때의 ISO 시각) 뒤에 되돌리기가 끝난 적이 있나. 읽지 못하거나 시각이 깨졌으면
    아니다 — 모르면 표시를 다시 둔다."""
    try:
        done = datetime.fromisoformat(_revert_done().read_text(encoding="utf-8").strip())
        then = datetime.fromisoformat(str(at))
    except (OSError, ValueError, TypeError, paths.Moving):
        return False
    if done.tzinfo is None or then.tzinfo is None:
        return False
    return done >= then


def clear_revert() -> None:
    """표시를 지운다. 없으면 조용하고, 지우지 못하면 `OSError` 다(M12) — 표시가 남아 있으면 다음
    setup 이 되돌리기를 또 한다. 되돌렸다는 기록은 `record_reverted` 가 따로 적는다."""
    try:
        _revert_mark().unlink(missing_ok=True)
    except paths.Moving as e:
        raise OSError(f"the state folder is being moved ({e})") from None


def clear_admin_wanted() -> None:
    """`ssh-admin-wanted` 표시를 지운다. 없으면 조용하고 지우지 못하면 `OSError` 다."""
    from remote_ci_monitor import leave_ssh_flag

    try:  # 워커(`ssh_offer`)와 떠나기가 같은 이름을 쓰지만 XDG 가 있으면 폴더가 다를 수 있다
        leave_ssh_flag.flag_path().unlink(missing_ok=True)
        (paths.state_dir() / leave_ssh_flag.FLAG_NAME).unlink(missing_ok=True)
    except paths.Moving as e:
        raise OSError(f"the state folder is being moved ({e})") from None


def _commit_admin_pending(config: Path) -> None:
    from datetime import UTC, datetime

    from . import ssh_offer

    ssh_offer.commit_recorded_admin_key(os.environ, config, now=lambda: datetime.now(UTC))


def _worker_config() -> Path | None:
    found = paths.config_dir(name="worker.toml") / "worker.toml"
    return found if found.is_file() else None


def record_reverted() -> None:
    """`rcm setup --revert-network` 가 끝났다 — 그 때를 상태 폴더에 적는다. **표시를 지우기 전에**
    부른다: 기록 없이 표시만 지우면 다음 은퇴 길이 되돌린 일을 모르고 표시를
    되살린다(D3r). 못 적으면 `OSError` 다 — 부르는 쪽이 표시를 남기고 실패로 알린다."""
    try:
        done = _revert_done()
        done.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().isoformat().encode("utf-8")
        if winapi.IS_WINDOWS:
            winfiles.write_private(done, stamp)
        else:
            done.write_bytes(stamp)
    except paths.Moving as e:
        raise OSError(f"the state folder is being moved ({e})") from None


def _profiles() -> list[dict]:
    """연결된 망 프로필. Windows 가 아니면 읽을 것이 없다."""
    return winnet.Real().profiles() if winapi.IS_WINDOWS else []


def _task_xml(label: str) -> bytes | None:
    return winnet.Real().task_xml(label) if winapi.IS_WINDOWS else None


def _program_data_environ() -> dict[str, str]:
    """`%ProgramData%` — 환경 변수가 아니라 Windows 에 묻는다(S1). 못 물으면 `OSError`."""
    return {"ProgramData": winapi.program_data_folder()}


def _default_route_address() -> str | None:
    """기본 경로로 나갈 때 쓰는 이 컴퓨터의 IPv4 주소. UDP 소켓을 `connect` 만 한다 — 패킷은 나가지
    않는다. 경로가 없으면 None."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # TEST-NET-1 — 기본 경로를 고를 뿐이다
        return str(probe.getsockname()[0])
    except OSError:
        return None
    finally:
        probe.close()


def _bind_index(host: str) -> int | None:
    """그 bind 주소를 가진 켜진 인터페이스의 색인(§4.6 이 인터페이스를 세는 길). `0.0.0.0` 이면 기본
    경로의 인터페이스다. 찾지 못하면 None, 읽지 못하면 `OSError`."""
    if not winapi.IS_WINDOWS:
        return None
    wildcard = _wildcard(host)
    address = _default_route_address() if wildcard else host
    if address is None:
        return None
    for one in winapi.ipv4_adapters():
        if one.up and one.address == address:
            if wildcard and one.kind in _NOT_COUNTED:  # 가상 · 터널은 세지 않는다 — 모른다(R2-4)
                return None
            return one.index
    return None


#: §4.6 이 세지 않는 `IfType` — 루프백 · 가상 · 터널(예: Tailscale)
_NOT_COUNTED = (winapi.IF_TYPE_LOOPBACK, 53, winapi.IF_TYPE_TUNNEL)


def _wildcard(host: str | None) -> bool:
    return host in ("0.0.0.0", "", None)


def _counted_indexes() -> list[int]:
    """§4.6 이 세는 인터페이스의 색인 — 켜져 있고, 루프백 · 가상 · 터널이 아니고, 링크 로컬 주소
    (169.254/16)가 아닌 IPv4 주소를 가진 것. 읽지 못하면 `OSError`."""
    if not winapi.IS_WINDOWS:
        return []
    found: list[int] = []
    for one in winapi.ipv4_adapters():
        counted = one.up and one.kind not in _NOT_COUNTED
        if counted and not one.address.startswith("169.254.") and one.index not in found:
            found.append(one.index)
    return found


def _recorded_networks() -> list[dict]:
    """`installed.json` 에 적힌 바꾼 망 목록. 파일이 없으면 비었고, 믿을 수 없거나 읽을 수 없거나
    꼴이 틀리면 `OSError` 다(H8) — 「기록 없음」과 「기록을 못 읽음」은 다른 일이다."""
    if not winapi.IS_WINDOWS:
        return []
    doc = installed.read_checked(_program_data_environ())
    part = doc.get("network")
    items = part.get("profiles") if isinstance(part, dict) else None
    return [e for e in items if isinstance(e, dict)] if isinstance(items, list) else []


def _is_elevated() -> bool:
    if not winapi.IS_WINDOWS:
        return False
    try:
        return winapi.is_elevated()
    except OSError:
        return False


def _run_here(req: elevated.Request) -> elevated.Outcome:
    """이미 승격된 이 프로세스가 요청을 한다 — `python -m remote_ci_monitor.elevated` 와 같은 길."""
    if not winapi.IS_WINDOWS:
        return elevated.Outcome(1, ["the administrator step runs only on Windows"])
    store = installed.Store()
    return elevated.run(req, elevated.RealWorld(store), store)


def _elevate(req: elevated.Request) -> elevated.Outcome:
    """UAC 를 한 번 띄워 요청을 승격된 단계에 맡긴다. Windows 가 아니면 띄우지 않는다."""
    if not winapi.IS_WINDOWS:
        return elevated.Outcome(1, ["the administrator step runs only on Windows"])
    try:
        environ = _program_data_environ()
    except OSError as e:
        return elevated.Outcome(
            1,
            [f"cannot ask Windows where ProgramData is ({e.strerror or e}); {elevated.NOT_RUN}"],
        )
    return elevated.launch(
        req,
        run_elevated=winapi.run_elevated,
        python=core.console_python(sys.executable),
        environ=environ,
    )


def _discover() -> list[Any]:
    from remote_ci_monitor import mdns

    return mdns.discover()


def _search() -> Any:
    from remote_ci_monitor import mdns

    return mdns.search_servers()


def _knock_responder(knock_id: str, **kw: Any) -> Any:
    from remote_ci_monitor import mdns

    return mdns.KnockResponder(knock_id, **kw)


def _in_wsl() -> bool:
    """WSL 안인가. 커널 이름(`cli._in_wsl`)에 더해 WSL 이 자기 프로세스에 넣는 환경 변수도 본다
    — 커널을 직접 빌드해 이름에 `microsoft` 가 없어도 WSL 이다(M9 격리 검토 Sonnet 9)."""
    from remote_ci_monitor import cli

    return bool(cli._in_wsl() or os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"))


def _is_tty() -> bool:
    from remote_ci_monitor import doctor

    return doctor.is_tty()


# ── 명령줄 ───────────────────────────────────────────────────────────────────


#: 줄인 옵션을 받지 않는다 — 정의는 core 에 있다(훅도 같은 정의로 읽는다)
PARSER_OPTIONS = core.PARSER_OPTIONS


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="rcm setup",
        description="Set this machine up for one role: config and service file.",
        **PARSER_OPTIONS,
    )
    core.add_arguments(p)
    return p


def register(subparsers: Any) -> argparse.ArgumentParser:
    """cli 의 하위 명령 목록에 `setup` 을 단다(`cli.build_parser` 가 부른다)."""
    p = subparsers.add_parser(
        "setup", help="set this machine up as a client, worker or coordinator", **PARSER_OPTIONS
    )
    core.add_arguments(p)
    p.set_defaults(func=cmd_setup)
    return p


# ── 역할 읽어 내기 ───────────────────────────────────────────────────────────


def existing_roles(environ: Mapping[str, str]) -> list[str]:
    """있는 설정에서 역할을 읽어 낸다(결정 239) — doctor 와 같은 함수다. `$RCM_CONFIG` 가 없는
    파일을 가리키면 사용법 오류다."""
    from remote_ci_monitor import doctor

    try:
        return doctor.infer_roles(environ)
    except doctor.DoctorUsage as e:
        raise SetupUsage(str(e)) from e


def scan_roles(environ: Mapping[str, str]) -> tuple[list[str], str | None]:
    """setup 이 쓰는 역할 스캔 — (역할들, 경고). 있는 서버 설정이 TOML · UTF-8 이 아니어서 읽지
    못해도 setup 을 막지 않는다(P5 A-E5): 그 파일은 `--force config` 로 고칠 수 있고, 덮는 것은
    여전히 `--force config` 일 때만이다(`_check_free`). 그때는 워커 · 클라이언트 설정만 본다.
    `$RCM_CONFIG` 가 없는 파일을 가리키는 것은 그대로 사용법 오류다(TR38)."""
    try:
        return existing_roles(environ), None
    except SetupUsage as e:
        from remote_ci_monitor.config import (
            ConfigError,
            find_client_config,
            find_server_config,
            user_config_dir,
        )

        named = environ.get("RCM_CONFIG")
        if named and not Path(named).expanduser().is_file():
            raise
        try:
            server = find_server_config(None)
        except ConfigError:
            raise e from None
        roles = []
        if (user_config_dir("worker.toml") / "worker.toml").is_file() or environ.get(
            "RCM_WORKER_TOKEN"
        ):
            roles.append(dc.ROLE_WORKER)
        # 클라이언트도 doctor.infer_roles 와 같은 규칙으로 찾는다(P6 재확인 5 · v1-3)
        try:
            client = find_client_config(None)
        except ConfigError:
            client = None
        if client is not None or environ.get("RCM_SERVER") or environ.get("RCM_TOKEN"):
            roles.append(dc.ROLE_CLIENT)
        reason = str(e).removeprefix(f"{server}: ") if server is not None else str(e)
        where = server if server is not None else "the existing config"
        return roles, (
            f"could not read {where} ({reason}) — its role is not known; setup goes on, and "
            "--force config replaces that file"
        )


def db_header_version(db: Path) -> int | None:
    """sqlite 헤더의 user_version(오프셋 60, 4바이트 big-endian). 연결하지 않는다 — 연결은 그
    자체로 `-wal` · `-shm` 을 만든다. 없거나 sqlite 가 아니거나 `-wal` 에 새 판이 있을 수 있으면
    None."""
    try:
        with db.open("rb") as fh:
            header = fh.read(100)
    except OSError:
        return None
    if len(header) < 64 or not header.startswith(SQLITE_MAGIC):
        return None
    try:
        if db.with_name(db.name + "-wal").stat().st_size > 0:
            return None
    except OSError:
        pass
    return int.from_bytes(header[60:64], "big")


# ── 묻기 ─────────────────────────────────────────────────────────────────────


class _Ask:
    """공용 질문 — 묻는 말은 stderr, 답은 stdin 한 줄. 빈 답은 기본값, 답이 끝나면(EOF) 사용법
    오류다."""

    def __init__(self, world: World):
        self.inp, self.err = world.stdin, world.stderr

    def line(self, question: str, default: str | None = None) -> str:
        shown = f" [{default}]" if default else ""
        self.err.write(f"{question}{shown}: ")
        self.err.flush()
        raw = self.inp.readline()
        if raw == "":
            self.err.write("\n")
            raise SetupUsage("no answer to read — pass the values as flags with --yes")
        return raw.strip() or (default or "")

    def yes_no(self, question: str, default: bool) -> bool:
        while True:
            answer = self.line(f"{question} (y/n)", "y" if default else "n").lower()
            if answer in ("y", "yes"):
                return True
            if answer in ("n", "no"):
                return False
            self.say("answer y or n")

    def number(self, question: str, default: int, low: int, high: int) -> int:
        while True:
            value = _whole_number(self.line(question, str(default)))
            if value is not None and low <= value <= high:
                return value
            self.say(f"a number from {low} to {high}")

    def say(self, text: str) -> None:
        self.err.write(f"  {text}\n")
        self.err.flush()


def _whole_number(answer: str) -> int | None:
    """ASCII 숫자만으로 된 답의 값. `"²".isdigit()` 은 참인데 `int("²")` 는 ValueError 이고,
    `int("١")` 은 1 이다 — 사람이 친 숫자는 0-9 만 받는다(P3 v2-3)."""
    if answer.isascii() and answer.isdecimal():
        return int(answer)
    return None


def _ask_role(ask: _Ask, default: str | None = None) -> str:
    ask.say("Which role does this machine take?")
    for i, role in enumerate(dc.ROLES, 1):
        ask.say(f"{i}) {role} — {ROLE_HELP[role]}")
    while True:
        answer = ask.line("role", default)
        index = _whole_number(answer)
        if index is not None and 1 <= index <= len(dc.ROLES):
            return dc.ROLES[index - 1]
        if answer in dc.ROLES:
            return answer
        ask.say(f"one of 1-{len(dc.ROLES)} or a role name")


def _ask_bind(ask: _Ask, world: World) -> str:
    choices = core.bind_choices(world.addresses())
    ask.say("Which address should the server listen on?")
    for i, (address, kind) in enumerate(choices, 1):
        tag = " (recommended)" if kind == core.TAILSCALE else ""
        ask.say(f"{i}) {address} — {kind}{tag}")
    ask.say("or type an address of this machine")
    while True:
        answer = ask.line("bind", choices[0][0] if choices else None)
        index = _whole_number(answer)
        if index is not None and 1 <= index <= len(choices):
            return choices[index - 1][0]
        problem = core.address_problem(answer) if answer else None
        if problem is not None:
            ask.say(f"{answer}: {problem}")
            continue
        answer = core.normal_address(answer) if answer else answer
        if answer and world.is_local_address(answer):
            return answer
        ask.say(f"{answer or '(empty)'} is not an address of this machine")


# ── 계획 ─────────────────────────────────────────────────────────────────────


@dataclass
class Planned:
    path: Path
    #: 쓸 바이트 — `--pair` 면 토큰 · `pair_secret` 이 들어 있어 repr 에 싣지 않는다(P3 2라운드)
    data: bytes = field(repr=False)  # mutcheck: planned-repr-shows-config
    mode: int
    kind: str  # "config" | "service"
    #: `--pair` 의 설정 — O_EXCL 0600 임시 파일 · fsync · 이름 바꾸기(`write_synced`)로 쓴다
    synced: bool = False
    #: `--knock` 이고 `--force config` 가 없으면 — 이름 바꾸기 대신 「없을 때만 만드는」 링크로
    #: 쓴다. 기다리는 동안 · claim 뒤에 생긴 파일을 덮지 않는다(P5 1라운드 GAP 1)
    exclusive: bool = False


@dataclass
class Issued:
    """교환이 발급한 것 — MAC 을 본 뒤의 값이다. `token` · `pair_secret` 은 찍지 않는다(repr 에도
    없다 — 예외 · 디버그 출력에 새지 않게, P3 1라운드 6)."""

    name: str
    pool: str | None
    presets_count: int | None
    token: str = field(repr=False)  # mutcheck: issued-repr-shows-secrets
    pair_secret: str = field(repr=False)


@dataclass
class PairJob:
    """`--pair` 의 할 일(§4.6) — 교환 전에 정한 것과 교환 뒤에 채우는 것."""

    kind: str  # "worker" | "client"
    url: str
    pool: str | None = None  # 준 `--pool`(창의 풀과 견준다)
    lanes: int = 1
    by: str | None = None
    #: 쓰기 전에 그 설정 파일이 있었나(`--force` 로 바꿨나 — 재시작 줄)
    replaced: bool = False
    issued: Issued | None = None
    #: 교환 요청을 보냈을 수 있는데 답을 받기 전에 멈췄나(Ctrl-C) — 코디네이터가 토큰을 냈을 수
    #: 있다(P3 1라운드 3)
    unanswered: bool = False
    written: bool = False
    #: 주소 확인이 통과하지 못한 이유(⑥) — None 이면 통과
    problem: str | None = None
    #: `--knock`(M5w §4.5) — `url` 은 `--server` 가 없으면 claim 한 서버로 나중에 채운다
    knock: bool = False
    #: 역할 없는 setup 이 찾아서 정한 코디네이터의 「coordinator: …」 줄(M8 §4.3). 기기
    #: 화면(`--knock`)과 교환 앞(`--pair`)에 낸다. `--server` 를 준 길에서는 None 이다
    coordinator: str | None = None


@dataclass
class Plan:
    role: str
    config: Path
    files: list[Planned] = field(default_factory=list)
    manager: str | None = None
    service: Path | None = None
    installed: Path | None = None
    label: str | None = None
    log: Path | None = None
    rcm: Path | None = None
    warnings: list[str] = field(default_factory=list)
    tokens: list[str] = field(default_factory=list)
    #: 쓰다 멈춘 뒤 되돌리지 못한 파일
    unrestored: list[Path] = field(default_factory=list)
    #: 되돌릴 때 이 실행이 쓴 그대로가 아니어서 건드리지 않은 파일 — 그 사이 다른 setup 이 썼다
    left_changed: list[Path] = field(default_factory=list)
    #: 그 파일을 왜 두었나 — `changed` · `missing` · 읽지 못한 까닭(N17)
    left_why: dict[Path, str] = field(default_factory=dict)
    #: 올라간 서비스를 바꿔 끼우는 순서를 찍나 — 같은 라벨이 올라가 있거나 `--force service` 로
    #: 있던 서비스 파일을 다시 쓸 때(P5 B-E2)
    replacing: bool = False
    #: 같은 라벨이 setup 전에 이미 올라가 있었나 — 제거 줄이 그 서비스는 setup 이 쓴 것이 아닐 수
    #: 있다고 말한다(P6 재확인 3)
    preloaded: bool = False
    #: 서버 역할의 data_dir — 운영 알아보기(결정 352)가 견준다
    data_dir: Path | None = None
    #: 마지막 `rcm doctor` 줄에 붙일 경로 — 사용자가 `--config` · `--service-file` 을 줬을 때만
    doctor_config: Path | None = None
    doctor_service: Path | None = None
    #: `--pair` 일 때만
    pair: PairJob | None = None
    #: 서버 역할의 포트 — 방화벽 규칙이 이 포트에 묶인다
    port: int | None = None
    #: 서버 역할의 bind 주소 — 어느 인터페이스의 망을 물을지 정한다(S3)
    bind: str | None = None
    #: 승격된 단계가 끝난 뒤에 보일 경고 — 되돌리면 서버의 망이 Public 이 된다(S5)
    warn_after: list[str] = field(default_factory=list)
    #: 그 경고가 말하는 망(GUID, 이름) — 승격된 쪽이 그 망을 되돌렸다고 읽은 때만 경고한다
    warn_after_for: dict[str, tuple[Callable[[str], str], list[tuple[str, str]]]] = field(
        default_factory=dict
    )
    #: Windows 의 서버 역할: 승격된 단계에 맡길 일(M17 §4.5)
    boot: BootJob | None = None
    #: 기록을 읽을 수 없어 이번에는 어느 망의 범주도 되돌리지 않는다(H8)
    keep_all: bool = False


@dataclass
class BootJob:
    """Windows 서버 역할의 승격 요청 — 계획 때 만들고, 파일을 쓴 뒤 UAC 한 번으로 보낸다."""

    request: elevated.Request
    #: 승격된 단계가 돌려준 결과 — 보내기 전에는 None
    outcome: elevated.Outcome | None = None


def _url(raw: str) -> str:
    """코디네이터 URL — `init client` · `init worker` 와 같은 규칙. setup 은 `auto` 를 쓰지 않는다
    (§9: 같은 네트워크에서 답하는 아무 서버나 집는다)."""
    url = raw.strip().rstrip("/")
    if url.lower() == "auto":
        raise SetupUsage(
            '--server must be the coordinator\'s URL — setup does not write server = "auto"'
        )
    if not url.startswith(("http://", "https://")):
        raise SetupUsage("--server must be a URL starting with http:// or https://")
    if any(c in '"\\' or c.isspace() for c in url):
        raise SetupUsage("--server must not contain quotes, backslashes or whitespace")
    try:
        host = urllib.parse.urlsplit(url).hostname
    except ValueError:
        host = None
    if not host:  # `http://` · `http:///x` · `http://:8787` — 갈 곳이 없다(P3 v2-12)
        raise SetupUsage(f"--server must name the coordinator's host (got {url!r})")
    return url


def _where(args: argparse.Namespace, world: World, role: str, **given: Any) -> core.Where:
    """setup 이 어디에 쓸지 — `core.where` 하나로 정한다. 훅(tools/guard_production.py)도 같은
    함수를 부르므로 둘이 다른 자리를 볼 수 없다(P3 2라운드). `given` 은 물어서 받은 값(라벨 ·
    data_dir)과 템플릿의 기본 data_dir 이다."""
    values: dict[str, Any] = {
        "config": args.config,
        "label": args.label,
        "service_file": args.service_file,
        "data_dir": args.data_dir,
    }
    values.update(given)
    home = Path.home()
    fold = core.folds_case(world.platform)
    if winapi.IS_WINDOWS:
        # 4.9 — 기본 자리는 `paths` 가 고른다(`XDG_CONFIG_HOME` 이 있으면 그것이 이긴다). 사람이
        # `--config` · `--data-dir` 로 자리를 줬으면 그 기본은 묻지 않는다(안내 · 경고 · 막힘 없음)
        if not values.get("config") and "config_folder" not in values:
            values["config_folder"] = paths.config_dir(
                name=core.CONFIG_NAMES.get(role) if role in core.CONFIG_NAMES else None
            )
        if not values.get("data_dir") and "default_data_dir" not in values:
            values["default_data_dir"] = str(paths.server_data_dir())
    try:
        found = core.where(
            role,
            environ=os.environ,
            cwd=Path.cwd(),
            home=home,
            manager=core.manager_of(world.platform),
            fold_case=fold,
            expand_user=os.path.expanduser,
            resolve=real_path,
            **values,
        )
    except core.SetupValueError as e:
        raise SetupUsage(str(e)) from None
    place = _install_place(found.config, world)
    if place is not None:
        # 설정 파일도 서비스 파일과 같은 규칙이다 — 서비스 관리자가 읽는 자리에 쓰지 않는다
        # (P3 3라운드 v1-1). 그 자리의 운영 서비스 파일을 `--config --force config` 로 덮을 수
        # 있었다
        raise SetupUsage(
            f"--config {found.config} is inside {place}, an install place the service manager "
            "reads — setup writes no config there; pick a config path outside it"
        )
    return found


def _install_place(path: Path, world: World) -> Path | None:
    """`path` 가 서비스 관리자가 읽는 자리 안이면 그 자리 — `$HOME` 과 passwd 의 홈(`scan_homes`)
    둘 다의 사용자 자리, `$XDG_CONFIG_HOME/systemd/user`, 시스템 자리다. 심볼릭 링크를 풀어서도
    견준다(batch 10 H2). Windows 는 등록된 작업의 폴더도 본다."""
    tasks = _task_folder() if world.platform == "win32" else None
    if tasks is not None and core.same_or_inside(real_path(path), tasks, fold_case=True):
        return tasks
    fold = core.folds_case(world.platform)
    xdg = core.xdg_config_home(os.environ)
    for home in scan_homes():
        place = core.install_place_of(path, home, fold_case=fold, xdg=xdg, resolve=real_path)
        if place is not None:
            return place
    return None


#: 글자로 받는 옵션 — 설정 · 서비스 파일에 UTF-8 로 들어간다
_TEXT_OPTIONS = (
    "role",
    "server",
    "by",
    "config",
    "pool",
    "label",
    "service_file",
    "data_dir",
    "bind",
)


def _check_text(args: argparse.Namespace) -> None:
    """UTF-8 이 아닌 인자(파이썬이 surrogate 로 받은 바이트)는 파일에 쓸 수 없다 — 쓰기 전에
    사용법 오류로 멈춘다(P3 v2-10)."""
    for name in _TEXT_OPTIONS:
        value = getattr(args, name, None)
        if not isinstance(value, str):
            continue
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise SetupUsage(
                f"--{name.replace('_', '-')} is not valid UTF-8 text — setup writes its files "
                "in UTF-8"
            ) from None


#: 역할에 따라 쓰이지 않을 수 있는 플래그 — `core.unused_flags` 가 본다
_FLAG_NAMES = (
    "server",
    "by",
    "pool",
    "lanes",
    "label",
    "service_file",
    "port",
    "data_dir",
    "advertise",
    "bind",
    "reuse_data_dir",
)


#: Microsoft Store 판 Python 으로는 워커를 세우지 않는다(M5y 결정 486)
STORE_PYTHON = (
    "this Python is from the Microsoft Store, which keeps files apart for each app, so a task at "
    "boot may not see the config — use Python from python.org or winget install "
    "--id Python.Python.3.12 (nothing was written)"
)


def _plan(args: argparse.Namespace, world: World, chosen: Chosen | None = None) -> Plan:
    _check_text(args)
    blank = core.blank_flags(vars(args))
    if blank:  # 빈 `--config` 는 기본 자리로 떨어졌다 — 묻기 전에 멈춘다(P3 2라운드 v2-1)
        raise SetupUsage(f"{' '.join(blank)} must not be empty")
    roles_here, unread = scan_roles(os.environ)
    asking = not args.yes and world.interactive()
    ask = _Ask(world)
    role = args.role
    if role is None:
        if not asking:
            raise SetupUsage(f"pass --role ROLE ({', '.join(dc.ROLES)}) — there is no one to ask")
        role = _ask_role(ask, getattr(args, "role_default", None))
    knocking = bool(getattr(args, "knock", False))
    problem = core.knock_problem(role, pair=bool(getattr(args, "pair", False)), knock=knocking)
    if problem is not None:
        raise SetupUsage(problem)
    pairing = bool(getattr(args, "pair", False)) or knocking
    if pairing and role not in (dc.ROLE_WORKER, dc.ROLE_CLIENT):
        raise SetupUsage("--pair is for --role worker or --role client")
    if not asking:
        # `--pair` 면 풀은 창이 정한다 — `--yes` 에 `--pool` 이 필요 없다(§4.6)
        pool = args.pool if not pairing else (args.pool or "(the window's)")
        # `--knock` 은 `--server` 가 없으면 같은 망에서 찾고, lanes 는 주지 않으면 1 이다(M5w §4.5)
        server = args.server if not knocking else (args.server or "(found on this network)")
        lanes = args.lanes if not knocking else (args.lanes or 1)
        given = {"server": server, "pool": pool, "lanes": lanes, "bind": args.bind}
        missing = core.missing_for_yes(role, given)
        if missing:
            raise SetupUsage(f"--role {role} without questions needs {' '.join(missing)}")
    if args.port is not None and not 1 <= args.port <= 65535:
        raise SetupUsage(f"--port must be 1-65535 (got {args.port})")
    if args.lanes is not None and not 1 <= args.lanes <= 64:
        raise SetupUsage(f"--lanes must be 1-64 (got {args.lanes})")
    if args.label is not None and (problem := core.label_problem(args.label)):
        raise SetupUsage(problem)
    if world.platform == "win32" and role != dc.ROLE_CLIENT:  # 작업이 `pythonw` 로 띄운다
        if core.store_python(world.base_prefix):
            raise SetupFailed(STORE_PYTHON)
    if role == dc.ROLE_CLIENT:
        plan = _client(args, ask if asking else None, world)
    elif role == dc.ROLE_WORKER:
        plan = _worker(args, ask if asking else None, world)
    else:
        plan = _server(args, ask if asking else None, world, role, roles_here)
    if role != dc.ROLE_CLIENT:
        _service(args, ask if asking else None, world, plan)
    given = {name: getattr(args, name, None) for name in _FLAG_NAMES}
    unused = core.unused_flags(role, given)
    if unused:
        plan.warnings.insert(0, f"{' '.join(unused)}: not used by --role {role} (ignored)")
    if unread:
        plan.warnings.insert(0, unread)
    if plan.rcm is None:  # 서비스 파일이 없는 역할도 마지막 doctor 줄은 이 빌드로 찍는다(P5 B-E7)
        plan.rcm, _ = world.find_rcm()
    plan.doctor_config = plan.config if args.config is not None else None
    plan.doctor_service = plan.service if args.service_file is not None else None
    if chosen is not None and plan.pair is not None:
        plan.pair.coordinator = chosen.line  # 기기 화면 · 교환 앞에 어느 코디네이터인지 말한다
    _check_production(args, plan, world)
    return plan


@dataclass(frozen=True)
class Chosen:
    """역할 없는 setup 이 찾아서 정한 코디네이터. `line` 은 「coordinator: …」 줄이다 — 사람이 친
    주소는 `--server` 와 같아 줄이 없다."""

    url: str
    line: str | None


def _find_first(
    args: argparse.Namespace, world: World, redo: _Redo | None = None
) -> tuple[argparse.Namespace, Chosen | None]:
    """`--role` 도 `--server` 도 없는 setup 이 역할을 묻기 전에 같은 망의 코디네이터를 찾는다
    (M8 §4.3, M9 HO32). 찾으면 그 코디네이터가 `--server` 고 역할은 worker 다(M9 의 `one`).
    `--knock` 도 `--pair` 도 없으면 신청하는 길(`--knock`)로 간다. 한 대는 터미널이 없거나 `--yes`
    여도 그 코디네이터에 신청하고, 여러 대는 고를 사람이 없으면 종료 2 다. 아무도 없으면(오류도
    없이) 묻지 않고 메인이 되는 인자를 돌려준다 — 이미 설정이 있는 컴퓨터와 `--knock` ·
    `--pair` · 워커 · 클라이언트 깃발을 준 실행은 그러지 않는다. 돌려주는 인자가 이후 모든 단계가
    보는 인자다. `redo` 는 메인이 되려던 계획을 쓰기 바로 앞의 둘째 찾기가 뒤집은 것이다."""
    if args.role is not None or args.server is not None:
        return args, None
    _check_text(args)
    blank = core.blank_flags(vars(args))
    if blank:  # `_plan` 과 같은 검사 — 묻기 전에 멈춘다
        raise SetupUsage(f"{' '.join(blank)} must not be empty")
    # 워커가 쓰지 않는 깃발(`--port` · `--bind` · `--data-dir` · `--advertise` …)이 있으면
    # 코디네이터가 되려는 것이다 — 워커로 붙으면 그 깃발을 조용히 버린다(검토 Sonnet 34).
    # `--by` 는 클라이언트 깃발이다: 근처 기기 탭이 클라이언트를 고를 수 있으니 막지 않는다
    flags = {name: getattr(args, name, None) for name in _FLAG_NAMES if name != "by"}
    if core.unused_flags(dc.ROLE_WORKER, flags):
        return args, None
    # 이미 코디네이터인 컴퓨터는 자기 자신을 찾아 워커로 붙으면 안 된다(검토 Sonnet 25). 서버
    # 설정이 읽히지 않아도(깨진 TOML · 권한 · 폴더 · 끊어진 링크) 있으면 그렇다(2라운드 Opus #2).
    # 보는 자리는 기본의 `server.toml` 이다. `--config` 는 쓸 설정(워커 · 클라이언트)의 자리라
    # 이미 있는 워커 설정을 가리켜도 서버 설정이 있는 것이 아니다(3라운드 Opus #2)
    from remote_ci_monitor.config import user_config_dir

    roles_here, unreadable = scan_roles(os.environ)
    server_toml = user_config_dir("server.toml") / "server.toml"
    main_here = coordinator_here(roles_here, unreadable)
    explicit = bool(getattr(args, "pair", False) or getattr(args, "knock", False))
    if main_here:  # mutcheck: m8-main-computer-searches
        if not explicit:  # 아무 말 없이 종료 2 가 되지 않게 — 이미 메인이라고 말한다
            _say(
                world,
                f"this machine already has a coordinator config ({_main_config_seen(server_toml)})"
                " — setup does not search or change it; pass --role to set up another role",
            )
        return args, None
    if redo is not None:  # 메인이 되려던 계획을 둘째 찾기가 뒤집었다 — 그 결과를 따른다
        how, got = _outcome(world, redo.search, redo.saw, appeared=True)
        if (
            how == _MAIN
        ):  # 도달하지 않는다(둘째 찾기는 아무도 없음 · 본 적 없음이면 되돌리지 않는다)
            return args, None
        return _resolve(args, world, how, got, explicit)
    # 신청하려는 사람(`--knock` · `--pair`), 워커 · 클라이언트만 쓰는 깃발을 준 사람, 이미 설정이
    # 있는 컴퓨터는 막힘 · 없음에도 지금의 역할 질문으로 간다. 이 컴퓨터를 묻지 않고 메인으로
    # 만들지 않는다(M9 §4.1 3). 막혔으면 같은 간격으로 다시 찾고 까닭을 말한다
    reason = None if explicit else _why_not_main(args, world, roles_here)
    if explicit or reason is not None:  # mutcheck: m9-knock-flag-becomes-main
        search, _ = _search_settled(world)
        kind = pick.classify(search)
        if kind == pick.BLOCKED:
            _say_blocked(world, search)
            return args, None
        if kind == pick.NONE:
            if reason is not None:  # 아무도 없는데 왜 메인이 되지 않는지 늘 말한다
                _say(world, _stays_line(reason))  # mutcheck: m9-reason-not-told
            else:  # `--knock` · `--pair`: 연결되려던 것이다 — 아무도 없었다고 말한다
                _say(world, _nobody_to_join_line(args))  # mutcheck: m9-knock-nobody-silent
            return args, None
        return _resolve(args, world, _FOUND, search, explicit)
    how, got = _first_install(args, world)
    return _resolve(args, world, how, got, explicit)


#: `_first_install` 의 갈래: 메인이 된다 · 사람에게 역할을 묻는다 · 찾은 코디네이터를 따른다
_MAIN, _ASK, _FOUND = "main", "ask", "found"
#: `_ASK` 의 덧붙임: Windows 에서 「메인 없음」을 믿지 못해 묻는다 — 역할 질문의 기본 답이
#: 이 컴퓨터를 메인으로 만드는 것이다(§4.6)
_UNSURE = "windows_unsure"


class _Redo(Exception):
    """쓰기 바로 앞의 둘째 찾기가 「아무도 없음」이 아니었다 — 계획한 것을 버리고 M8 의 길로 다시
    간다. 아직 아무것도 쓰지 않았다."""

    def __init__(self, search: Any, saw: bool):
        super().__init__("a coordinator showed up before the write")
        self.search, self.saw = search, saw


def coordinator_here(roles_here: list[str], unreadable: str | None) -> bool:
    """이 컴퓨터가 이미 코디네이터인가 — 서버 역할이 읽혔거나, 역할을 읽지 못했거나(깨진 TOML ·
    권한 · 폴더 · 끊어진 링크), 기본 자리에 `server.toml` 이 있다. `--config` 는 쓸 설정의 자리라
    여기서 보지 않는다. 실기 대본(`scripts/acceptance/m17_pr8_live.sh`)도 같은 판정을 쓴다."""
    from remote_ci_monitor.config import user_config_dir

    server_dir = user_config_dir("server.toml")  # 파일 이름을 줘서 그 파일이 있는 배치를 본다
    server_toml = server_dir / "server.toml"
    return (
        bool(set(roles_here) & set(core.SERVER_ROLES))
        or unreadable is not None
        or os.path.lexists(server_toml)  # mutcheck: m8-every-computer-counts-as-a-coordinator
    )


def _why_not_main(
    args: argparse.Namespace, world: World, roles_here: list[str]
) -> tuple[str, str] | None:
    """이 실행이 묻지 않고 메인이 되면 안 되는 까닭 — 이 컴퓨터가 이미 설정이 있거나 워커 ·
    클라이언트의 깃발을 줬다. 근거마다 `(무엇을 찾았나, 그래도 메인이 되려면 할 단계)` 이고 없으면
    None 이다. 단계는 따라 하면 통하는 것이다."""
    from remote_ci_monitor.config import user_config_dir

    # 기본 자리의 워커 · 클라이언트 설정(끊어진 링크도 있는 것이다). 파일마다 그 파일의 배치를 본다
    seen = [
        f
        for f in (user_config_dir(n) / n for n in ("worker.toml", "client.toml"))
        if os.path.lexists(f)
    ]
    if seen:  # mutcheck: m9-default-config-becomes-main
        return f"this machine already has a worker or client config ({seen[0]})", _ANYWAY
    # 역할 읽기(`scan_roles`)가 찾은 것: `RCM_TOKEN` · `RCM_SERVER` · `RCM_WORKER_TOKEN` 같은
    # 환경 변수, `./rcm.toml`, 옛 자리 `~/.config/rcm/client.toml`
    if roles_here:  # mutcheck: m9-worker-config-becomes-main
        return (
            f"this machine already has a client or worker setup ({', '.join(roles_here)}) — "
            "in the environment or a config folder"
        ), _ANYWAY
    # `--config` 가 이미 있는 파일을 가리킨다(`--force config` 가 남의 설정을 덮지 못하게)
    target = getattr(args, "config", None)
    named = Path(target).expanduser() if target is not None else None
    if named is not None and os.path.lexists(named):  # mutcheck: m9-config-target-becomes-main
        return (
            f"--config names a file that already exists ({named})",
            f"use another --config path (an existing file is not replaced without --force) with "
            f"{HOW_MAIN}",
        )
    # 이 컴퓨터에 설치된 rcm 서비스(이름표가 무엇이든). 다른 프로그램의 읽지 못한 파일은 아니다
    installed = [svc for svc in world.services() if svc.warning is None or svc.problem]
    if installed:  # mutcheck: m9-installed-service-becomes-main
        if installed[0].problem:  # 읽지 못하는 서비스는 그대로 두면 쓰기 직전에 거절된다
            fix = f"fix or remove that service file first, then pass {HOW_MAIN}"
        else:
            fix = _ANYWAY
        return f"this machine already has an rcm service ({installed[0].file})", fix
    # 등록된 rcm 작업(Windows, 어느 라벨이든). 못 읽으면 있는지 모른다 — 메인이 되지 않는다
    if world.platform == "win32":
        try:
            tasks = world.windows_tasks()
        except (OSError, ValueError) as e:
            return (
                f"could not read the Task Scheduler to see whether an rcm task is registered "
                f"({_one_line(e)})",
                f"look at it yourself (schtasks /Query), then pass {HOW_MAIN}",
            )
        if tasks:  # mutcheck: win-registered-task-becomes-main
            return (
                f"this machine already has an rcm task ({tasks[0].label}) in Task Scheduler",
                _ANYWAY,
            )
    # 워커 · 클라이언트만 쓰는 깃발
    for name, who in (("pool", "a worker"), ("lanes", "a worker"), ("by", "a client")):
        if getattr(args, name, None) is not None:  # mutcheck: m9-worker-flag-becomes-main
            return (
                f"--{name} is for {who}, not for a coordinator",
                f"to make it one anyway, drop --{name} and pass {HOW_MAIN}, or turn the main on "
                "and run this again",
            )
    return None


def _nobody_to_join_line(args: argparse.Namespace) -> str:
    """`--knock` · `--pair` 인데 아무도 답하지 않았다 — 무엇을 청했고 무엇을 하면 되는지."""
    flag = "--pair" if getattr(args, "pair", False) else "--knock"
    return (
        f"{flag} asks to be connected to a coordinator, but none answered on this network — "
        "turn the main on and run this again, or pass --role worker --server URL"
    )


#: 메인이 되는 인자(묻지 않고 메인이 될 때와 같다)
HOW_MAIN = "--role coordinator-worker --bind 0.0.0.0 --advertise"
_ANYWAY = f"to make it one anyway, pass {HOW_MAIN}"


def _stays_line(why: tuple[str, str]) -> str:
    """묻지 않고 메인이 되지 않은 까닭과 그래도 되려면 무엇을 하면 되는지 한 줄."""
    reason, step = why
    return f"{reason} — it was not made a coordinator on its own; {step}"


def _main_config_seen(server_toml: Path) -> Path:
    """이미 메인이라고 읽힌 설정 파일의 자리 — 역할 읽기가 보는 순서(`$RCM_CONFIG` · `./rcm.toml` ·
    기본 폴더 · 옛 `~/.config/rcm`) 가운데 실제로 있는 첫 파일. 없으면 기본 자리다."""
    named = os.environ.get("RCM_CONFIG")
    candidates = [
        Path(named).expanduser() if named else None,
        Path.cwd() / "rcm.toml",
        server_toml,
        paths.legacy_config_dir() / "server.toml",
    ]
    return next((c for c in candidates if c is not None and os.path.lexists(c)), server_toml)


def _resolve(
    args: argparse.Namespace, world: World, how: str, got: Any, explicit: bool
) -> tuple[argparse.Namespace, Chosen | None]:
    if how == _MAIN:
        return got, None  # 묻지 않고 메인(결정 581)
    if how == _ASK:
        if got == _UNSURE:  # Windows: 묻되 기본 답은 이 컴퓨터를 메인으로
            return argparse.Namespace(
                **{**vars(args), "role_default": dc.ROLE_COORDINATOR_WORKER}
            ), None
        return args, None  # 막힘 · WSL · 다른 OS: 지금의 역할 질문(비대화형은 종료 2)
    return _follow_found(args, world, got, explicit)


def _blocked_code(search: Any) -> str:
    """막힘의 이름 — 오류가 없으면 목록에 못 낸 응답이 있다는 말이다."""
    return search.error or "some answers could not be listed"


def _blocked_line(search: Any) -> str:
    """막힌 찾기를 사람이 알 말로. 응답은 보았는데 주소를 못 쓴 것(`EADDRNOTAVAIL`)은 망이 막힌
    것이 아니라 답한 서버의 주소를 쓸 수 없는 것이다."""
    from remote_ci_monitor import mdns

    if search.error == mdns.UNLISTABLE_ERROR:
        return (
            "a coordinator answered on this network, but its address cannot be used "
            f"({search.error})"
        )
    return f"cannot search this network: {_blocked_code(search)}"


def _say_blocked(world: World, search: Any) -> None:
    """다시 찾아도 막힌 찾기의 까닭 한 줄. macOS 는 Local Network 허용 안내가 붙는다."""
    from remote_ci_monitor import mdns

    line = _blocked_line(search)
    if world.platform == "darwin" and search.error in mdns.BLOCKED_CODES:
        line = f"{line} — {mdns.LOCAL_NETWORK_HINT}"
    _say(world, line)


def _saw(search: Any) -> bool:
    """이 시도가 메인을 하나라도 보았나 — 오류가 함께여도, 상한에 걸려 잘렸어도 본 것이다."""
    from remote_ci_monitor import mdns

    unlistable = search.error == mdns.UNLISTABLE_ERROR  # 응답은 보았다 — 쓸 수 없었을 뿐이다
    return bool(search.found) or bool(getattr(search, "dropped", 0)) or unlistable


def _retry_reason(search: Any) -> str:
    """다시 찾기 전에 말하는 까닭. 주소를 쓸 수 없는 응답은 막힌 것이 아니라고 말한다."""
    from remote_ci_monitor import mdns

    if search.error == mdns.UNLISTABLE_ERROR:
        return _blocked_line(search)
    return f"the search was blocked ({_blocked_code(search)})"


def _search_settled(world: World) -> tuple[Any, bool]:
    """찾는다. 막혔으면 `SEARCH_RETRY_SECONDS` 마다 더 찾아 모두 `SEARCH_ATTEMPTS` 번이다. 첫 송신이
    macOS 의 Local Network 창을 띄우므로 사람이 허용할 시간을 주는 것이다. 잠은 `World.sleep`.
    `(마지막 결과, 어느 시도에서든 메인을 보았나)` 를 돌려준다."""
    search = _search_world(world)
    saw = _saw(search)
    for _ in range(SEARCH_ATTEMPTS - 1):
        if pick.classify(search) != pick.BLOCKED:  # mutcheck: m9-blocked-no-retry
            break
        _say(world, f"{_retry_reason(search)} — trying again in {SEARCH_RETRY_SECONDS:g} seconds")
        world.sleep(SEARCH_RETRY_SECONDS)
        search = _search_world(world)
        saw = saw or _saw(search)
    return search, saw


def _proposal_of(search: Any, world: World) -> core.RoleProposal:
    """찾기 결과 → `core.first_role_proposal`. 개수는 목록에 낼 수 있는 줄이고, 오류 없이 목록에 못
    낸 응답만 있어도(상한에 걸려 잘림) 막힘이다(`pick.classify` 와 같다)."""
    kind = pick.classify(search)
    count = {pick.NONE: 0, pick.ONE: 1}.get(kind, 2)
    error = _blocked_code(search) if kind == pick.BLOCKED else None
    verdict = None
    if world.platform == "win32" and count == 0 and error is None:
        verdict = _windows_verdict(world, search)  # 오류 없이 0대일 때만(조회는 읽기뿐이다)
    proposal = core.first_role_proposal(count, error, world.platform, bool(world.in_wsl()), verdict)
    if proposal.kind == core.PROPOSAL_WINDOWS_UNSURE and verdict is not None:
        world.unsure_reasons = verdict.reasons
    return proposal


def _main_args(args: argparse.Namespace) -> argparse.Namespace:
    """묻지 않고 메인이 되는 인자 — 메인 역할에 `--bind 0.0.0.0 --advertise` 를 준 것과 같고
    나머지는 기본값이다. bind 를 LAN 주소로 박지 않는다(DHCP 가 주소를 바꾸면 서버가 못 뜬다).
    광고는 켠다 — 다음 설치가 이 메인을 찾는다(결정 583). `auto_main` 이 있으면 `run` 이 쓰기
    바로 앞에서 한 번 더 찾고, 쓴 뒤에야 메인이 되었다고 말한다."""
    return argparse.Namespace(
        **{
            **vars(args),
            "role": dc.ROLE_COORDINATOR_WORKER,
            "bind": "0.0.0.0",  # mutcheck: m9-auto-main-bind-lan
            "advertise": True,
            "yes": True,
            "auto_main": True,
        }
    )


def _default_port() -> int:
    from remote_ci_monitor import cli

    template = cli.read_template("server.toml").decode("utf-8")
    return int(core.template_value(template, "port") or 8787)


def _outcome(world: World, search: Any, saw: bool, *, appeared: bool) -> tuple[str, Any]:
    """찾기 결과를 읽고 갈래를 정한다. 아무도 없음(`_MAIN`)은 오류 없이 0대이고 앞선 시도도 메인을
    본 적이 없을 때뿐이다. `appeared` 는 계획을 세운 뒤에 나타난 메인이다."""
    proposal = _proposal_of(search, world)
    kind = proposal.kind
    if kind == core.PROPOSAL_NONE_SEEN:
        if saw:  # mutcheck: m9-seen-then-nobody-becomes-main
            _say(
                world,
                "a coordinator answered a moment ago but not on the last try — this machine "
                "was not made a coordinator; choose a role yourself",
            )
            return _ASK, None
        return _MAIN, None
    if kind in (core.PROPOSAL_ONE, core.PROPOSAL_SEVERAL):
        if appeared:
            for row in pick.rows(search.found):
                _say(
                    world,
                    f"a coordinator appeared on this network: {row.name} {row.url} — this "
                    "machine was not made a coordinator",
                )
        return _FOUND, search
    if kind == core.PROPOSAL_BLOCKED:
        _say_blocked(world, search)
    elif kind == core.PROPOSAL_WSL_UNKNOWN:
        _say(world, WSL_SEARCH_LINE)
    elif kind == core.PROPOSAL_OTHER_NONE:
        _say(
            world,
            "rcm makes a machine the coordinator on its own only on macOS and Linux "
            f"(this is {world.platform}) — choose a role yourself",
        )
    else:  # windows_unsure
        _say(world, WINDOWS_UNSURE_LINE)
        for reason in world.unsure_reasons or ("the network state was not read",):
            _say(world, f"  - {reason}")
        return _ASK, _UNSURE
    return _ASK, None


def _first_install(args: argparse.Namespace, world: World) -> tuple[str, Any]:
    """역할 없는 setup 의 첫 판정(M9 §4.1). 같은 망을 찾고(막히면 세 번까지) 오류 없이 0대이고 이
    컴퓨터의 8787 포트가 비어 있으면 메인이 되는 인자를 돌려준다. 쓰기 바로 앞의 둘째 찾기는
    `run` 이 한다(`_recheck_before_write`). 돌려주는 값은 `(_MAIN, 인자)` · `(_ASK, None)` ·
    `(_FOUND, 찾기 결과)` 다."""
    search, saw = _search_settled(world)
    how, got = _outcome(world, search, saw, appeared=False)
    if how != _MAIN:
        return how, got
    port = _default_port()
    held = world.port_in_use(core.ALL_ADDRESS, port)
    if held is not False:  # mutcheck: m9-port-held-becomes-main
        if held:
            why = f"port {port} is already in use on this machine"
            step = f"stop whatever holds the port, or add --port N to {HOW_MAIN}"
        else:
            why = f"could not tell whether port {port} is free"
            step = f"check the port, or add --port N to {HOW_MAIN}"
        _say(world, _stays_line((why, step)))
        return _ASK, None
    return _MAIN, _main_args(args)


def _recheck_before_write(world: World) -> None:
    """메인이 되려는 실행의 쓰기 바로 앞(계획 · 서비스 조회 · 포트 조회를 마친 뒤)의 둘째 찾기.
    아무도 없고(오류도 없이) 앞선 시도도 메인을 본 적이 없을 때만 지나간다. 아니면 쓰지 않고
    `_Redo` 로 계획을 버린다."""
    search, saw = _search_settled(world)  # mutcheck: m9-setup-second-search-skipped
    proposal = _proposal_of(search, world)
    nobody = proposal.kind == core.PROPOSAL_NONE_SEEN and not saw
    if nobody:  # mutcheck: m9-second-search-blocked-writes
        return
    raise _Redo(search, saw)


def _announce_main(world: World, plan: Plan) -> None:
    """메인이 되었다는 말 — 설정을 다 쓴 뒤에만, 되돌리는 법 한 줄과 함께."""
    lines = (
        *NO_MAIN_LINES,
        "to undo this: run the `to remove:` line setup prints at the end (it stops the service "
        "if you started it and deletes the config and the service files), then run setup again "
        "while the other coordinator is on — it joins that coordinator",
    )
    try:
        for line in lines:
            world.stdout.write(f"{line}\n")
        world.stdout.flush()
    except (OSError, ValueError):
        pass


def _follow_found(
    args: argparse.Namespace, world: World, search: Any, explicit: bool
) -> tuple[argparse.Namespace, Chosen]:
    """찾은 코디네이터(한 대 · 여러 대)를 따른다(M8 §4.3). 한 대면 묻지 않고 그 코디네이터에
    신청하고(터미널이 없어도 — M9 약속 R①), 여러 대면 번호 목록으로 묻는다. 터미널이 없거나
    `--yes` 인데 여러 대면 고를 사람이 없어 종료 2 다."""
    asking = not args.yes and world.interactive()
    ask = _Ask(world)
    kind = pick.classify(search)
    table = pick.rows(search.found)
    if not asking and kind == pick.SEVERAL:  # mutcheck: m9-one-found-exits-2
        _refuse_without_terminal(world, table, getattr(search, "dropped", 0))
    # 한 대(또는 고른 뒤)에는 다른 질문이 없다: `yes` 로 라벨 · 레인은 기본값이다(검토 Opus #1).
    # `--pair` 의 코드 입력은 `yes` 와 무관하게 남는다. `--pair` 만 레인이 필요하다 — `--knock` 은
    # 레인을 안 주면 1 이라, 넣어 두면 근처 기기 탭이 client 를 골랐을 때 사람이 안 친 `--lanes`
    # 가 「쓰이지 않는다」 로 경고된다(2라운드 Opus #4)
    found = argparse.Namespace(**{**vars(args), "role": dc.ROLE_WORKER})
    if getattr(args, "pair", False) and args.lanes is None:
        found.lanes = 1
    found.yes = True  # mutcheck: m8-chosen-asks-lanes-and-label
    if not explicit:
        found.knock = True
    # 이미 있는 설정 파일 · scrypt 는 사람에게 고르라고 묻기 전에 본다. 코디네이터와 역할이 검색
    # 뒤에야 정해지므로 검색은 그보다 앞이다(검토 Sonnet 24 · 26)
    _check_before_asking(found, world, table[0].url)
    chosen = _find_coordinator(search, kind, table, ask, world)
    found.server = chosen.url  # mutcheck: m8-pick-knocks-every-found
    return found, chosen


def _search_world(world: World) -> Any:
    """`World.search` — 예상 밖의 `OSError`(파일 서술자가 모자람 등)는 막힘이다."""
    try:
        return world.search()
    except OSError as e:
        from remote_ci_monitor import mdns

        return mdns.ServerSearch(found=(), error=mdns.errno_name(e))


def _refuse_without_terminal(world: World, table: tuple[pick.Row, ...], dropped: int = 0) -> None:
    """터미널이 없거나 `--yes` 인 역할 없는 setup 에 여러 대가 답했다: 고를 사람이 없다 — 종료 2,
    보낸 것이 없다. 한 대는 여기 오지 않는다(그 코디네이터에 신청한다, M9 약속 R①). 문구는
    이유(터미널이 없다 · `--yes`)를 맞게 말하고, 상한에 걸려 잘린 서버도 센다."""
    ask = _Ask(world)
    if world.interactive():  # 터미널은 있는데 `--yes` 로 묻기를 껐다
        why, way = "with --yes", "run it again without --yes"
    else:
        why, way = "with no terminal", "run it in a terminal"
    for n, row in enumerate(table, 1):
        ask.say(pick.row_line(n, row))
    if dropped:
        ask.say(f"{dropped} more answered and are not listed")
    total = len(table) + dropped
    answered = "a coordinator answered" if total == 1 else f"{total} coordinators answered"
    raise SetupUsage(
        f"{answered} on this network, and {why} there is no one to choose — {way}, or name "
        "one with --role worker --server URL (nothing was sent)"
    )


def _check_before_asking(found: argparse.Namespace, world: World, url: str) -> None:
    """고르라고 묻기 전에 막을 수 있는 것: scrypt 가 없는 Python, 이미 있는 설정 파일. 쓸 파일은
    워커 계획의 것이라 코디네이터가 어디든 같다."""
    if (found.pair or found.knock) and not cpair.scrypt_available():
        raise SetupUsage(PAIR_NO_SCRYPT)
    probe = argparse.Namespace(**{**vars(found), "server": url})
    plan = _plan(probe, world)
    _refuse_symlinked_pair_config(plan)
    if found.knock:
        _knock_check_free(probe, plan)
    else:
        _check_free(probe, plan)


def _find_coordinator(
    search: Any, kind: str, table: tuple[pick.Row, ...], ask: _Ask, world: World
) -> Chosen:
    """찾은 코디네이터를 정한다(M8 §4.3). 한 대면 묻지 않고 쓰고, 여러 대면 번호 목록으로 묻는다
    (답하기 전에는 아무 주소로도 보내지 않는다)."""
    if kind == pick.ONE:  # mutcheck: m8-pick-asks-with-one
        return Chosen(table[0].url, pick.coordinator_line(table[0], only=True))
    dropped = getattr(search, "dropped", 0)
    return _pick_coordinator(ask, world, table, dropped)  # mutcheck: m8-pick-takes-first-of-many


def _pick_coordinator(
    ask: _Ask, world: World, table: tuple[pick.Row, ...], dropped: int = 0
) -> Chosen:
    """여러 대의 목록을 보이고 한 대를 고르게 한다. `r` 은 다시 찾고, 친 주소는 `--server`
    처럼 쓴다. 답이 끝나면(EOF) `_Ask.line` 이 사용법 오류로 끝낸다 — 저절로 고르지 않는다.
    상한에 걸려 잘린 서버가 있으면 목록 끝에 한 줄로 알린다."""
    show = True  # mutcheck: m8-pick-hello-before-choice
    while True:
        if show:
            for n, row in enumerate(table, 1):
                ask.say(pick.row_line(n, row))
            if dropped:
                ask.say(f"{dropped} more answered and are not listed — r searches again")
            show = False
        answer = pick.read_answer(ask.line(pick.PROMPT), len(table))
        if answer.kind == "number":
            assert answer.number is not None
            row = table[answer.number - 1]
            return Chosen(row.url, pick.coordinator_line(row, only=False))
        if answer.kind == "address":
            scheme, _, rest = answer.text.partition("://")  # `HTTP://` 도 받는다
            try:
                return Chosen(_url(f"{scheme.lower()}://{rest}"), None)
            except SetupUsage:
                ask.say(f"{answer.text}: not a usable address — write it as http://host:port")
                continue
        if answer.kind == "again":
            again = _search_world(world)
            kind = pick.classify(again)
            if kind == pick.BLOCKED:
                ask.say(f"{_blocked_line(again)} — the list is unchanged")
            elif kind == pick.NONE:
                ask.say("no coordinator answered this time — the list is unchanged")
            else:
                table = pick.rows(again.found)
                dropped = getattr(again, "dropped", 0)
                show = True
            continue
        ask.say(
            f"a number from 1 to {len(table)}, r, or an address starting with http:// or https://"
        )


def _left_config(plan: Plan) -> Path | None:
    """역할 `worker` 이고 쓸 `worker.toml` 이 이미 끊은 설정이면 그 진짜 경로(M10 §13 15 행). 부를
    때마다 새로 판정한다 — 표식과 파일의 토큰이 맞을 때만 참이다."""
    if plan.role != dc.ROLE_WORKER:
        return None
    from remote_ci_monitor import leave_marker

    return real_path(plan.config) if leave_marker.left_config(plan.config) else None


def _left_replaceable(plan: Plan) -> set[Path]:
    """끊은 설정이면 `--force` 없이 바꿔도 되는 쓸 파일들(§13 15 행): 그 `worker.toml` 과, 설정
    폴더의 `service/` 안에 있고 링크가 아니며 이 설정을 읽는 준비된 서비스 파일."""
    if _left_config(plan) is None:
        return set()
    free = {plan.config}
    folder = real_path(core.staged_service_dir(plan.config))
    want = real_path(plan.config)
    for f in plan.files:
        if f.kind != "service" or f.path.is_symlink() or real_path(f.path.parent) != folder:
            continue
        try:
            svc = _rcm_service(f.path, home=account_home(), root=False)
        except Exception:  # noqa: BLE001 — 읽지 못하는 파일은 바꾸지 않는다
            continue
        if svc is not None and svc.config is not None and real_path(svc.config) == want:
            free.add(f.path)
    return free


@contextlib.contextmanager
def _config_held(plan: Plan, world: World, *, required: bool = False):
    """`worker.toml` 을 쓰는 실행(역할 `worker`)만 설정 잠금을 쥔다(§13 4 행). 잠글 수 없으면
    한 줄을 쓰고 그대로 쓴다. 파일을 되돌리는 쪽은 `required=True` 로 잠금을 반드시 쥔다 —
    못 쥐면 `config_lock.CannotLock` 이다(R5).

    Windows 의 서버 역할(승격된 단계가 있는 쪽)은 첫 쓰기부터 되돌릴지 정할 때까지, 승인을 기다리는
    동안도 쥔다 — 반드시 쥐고, 이미 다른 setup 이 쥐고 있으면 기다리지 않고 거절한다(N2)."""
    if plan.role != dc.ROLE_WORKER and plan.boot is None:  # 서버 역할도 승격된 일을 하면 쥔다(H14)
        yield
        return
    from remote_ci_monitor import config_lock

    boot = plan.boot is not None
    stack = contextlib.ExitStack()
    try:
        stack.enter_context(
            config_lock.hold(
                plan.config,
                say=lambda line: _say(world, f"rcm: {line}"),
                required=required or boot,
                stop=(lambda: True) if boot else (lambda: False),
            )  # mutcheck: setup-writes-without-the-config-lock
        )
    except config_lock.Interrupted:
        raise SetupFailed(
            f"another setup is running: it holds the lock of {plan.config} — wait for it to "
            "finish, then run the command again (nothing was written)"
        ) from None
    except config_lock.CannotLock as e:
        raise SetupFailed(f"{e} — nothing was written") from None
    with stack:
        yield


def _check_production(args: argparse.Namespace, plan: Plan, world: World) -> None:
    """쓸 자리가 이 머신의 rcm 서비스가 쓰는 것이면 거절한다(결정 352) — 종료 1, 쓰지 않는다,
    우회 플래그는 없다. 계획을 마친 뒤와 쓰기 직전에 한 번씩 부른다(스캔과 쓰기 사이에 생긴
    유닛). 경로는 심볼릭 링크를 풀어 견주고 darwin 은 대소문자를 접는다."""
    targets = {"--config": plan.config}
    if plan.service is not None:
        targets["--service-file"] = plan.service
    if plan.data_dir is not None:
        targets["--data-dir"] = plan.data_dir
    fold = core.folds_case(world.platform)
    # setup 이 쓴(쓸) 서비스 파일 — 렌더한 바이트와, 설정 폴더 아래에 있는 staged 사본뿐이다.
    # `--service-file` 이 가리키는 아무 파일의 바이트를 넣으면 설치된 유닛(이나 그 사본)을
    # 가리켜 운영 라벨을 setup 의 것으로 만들었다(batch 10 H2)
    written = [f.data for f in plan.files if f.kind == "service"]
    if plan.service is not None and core.same_or_inside(
        real_path(plan.service), real_path(plan.config.parent), fold_case=fold
    ):
        try:
            written.append(plan.service.read_bytes())
        except OSError:
            pass
    left = _left_config(
        plan
    )  # 서비스를 훑기 앞에 한 번 — 마무리가 그 사이에 끝나도 거절하지 않는다
    services = world.services()
    for svc in services:  # 읽지 못한 다른 프로그램의 파일 — 보고에 한 번 남긴다(batch 11 MED)
        if svc.warning is not None and svc.warning not in plan.warnings:
            plan.warnings.append(svc.warning)
    reason = core.production_refusal(
        services,
        {flag: real_path(path) for flag, path in targets.items()},
        label=plan.label if plan.service is not None else None,
        written=written,
        force_service=bool(set(args.force or ()) & {"service", "all"}),
        fold_case=fold,
        installed=real_path(plan.installed) if plan.installed is not None else None,
        left_config=left,
    )
    if reason is not None:
        raise SetupFailed(reason)


def _label(args: argparse.Namespace, ask: _Ask | None, role: str) -> str:
    default = core.default_label(role) or ""
    if args.label is not None:
        return args.label
    if ask is None:
        return default
    while True:
        label = ask.line("service label", default)
        problem = core.label_problem(label)
        if problem is None:
            return label
        ask.say(problem)


def _client(args: argparse.Namespace, ask: _Ask | None, world: World) -> Plan:
    from remote_ci_monitor import cli

    url = _coordinator_url(args, ask)
    by = args.by
    if by is None and ask is not None:
        by = ask.line("your name in the queue (empty: user@host)", "")
    if by and any(c in "\r\n" for c in by):
        raise SetupUsage("--by must not contain line breaks")
    path = _where(args, world, dc.ROLE_CLIENT).config
    plan = Plan(role=dc.ROLE_CLIENT, config=path)
    knocking = bool(getattr(args, "knock", False))
    if getattr(args, "pair", False) or knocking:
        # 내용은 교환(`--knock` 이면 claim)이 끝나야 정해진다 — 토큰을 넣을 줄은 없다
        plan.pair = PairJob(kind="client", url=url or "", by=by or None, knock=knocking)
        plan.files.append(Planned(path, b"", 0o600, "config", synced=True))
        return plan
    assert url is not None
    text = cli.client_template(url).decode("utf-8")
    if by:
        text = core.set_value(text, "label", core.toml_str(by))
    # 토큰이 들어갈 수 있는 파일이라 600 이다(`init client` 와 같다)
    plan.files.append(Planned(path, text.encode("utf-8"), 0o600, "config"))
    plan.tokens = [
        "on the coordinator, make a client token: rcm token add CLIENT_NAME",
        f'then: export RCM_TOKEN=… with that token (or token = "…" in {path}, mode 600)',
    ]
    return plan


def _worker(args: argparse.Namespace, ask: _Ask | None, world: World) -> Plan:
    from remote_ci_monitor import cli

    url = _coordinator_url(args, ask)
    if getattr(args, "pair", False) or getattr(args, "knock", False):
        return _pair_worker(args, ask, world, url)
    assert url is not None
    pool = args.pool
    if pool is None and ask is not None:
        pool = ask.line("pool", cli._short_hostname())
    pool = pool or cli._short_hostname()
    if not cli._WORKER_NAME_RE.match(pool):
        raise SetupUsage(f"--pool must be letters, digits, '.', '_' or '-' (got {pool!r})")
    lanes = args.lanes
    if lanes is None:
        lanes = ask.number("lanes", 1, 1, 64) if ask is not None else 1
    path = _where(args, world, dc.ROLE_WORKER).config
    plan = Plan(role=dc.ROLE_WORKER, config=path)
    plan.files.append(Planned(path, cli.worker_template(url, pool, lanes, None), 0o600, "config"))
    private = " (mode 600)"
    if world.platform == "win32":
        private = " (only this account, SYSTEM and administrators can open it)"
    plan.tokens = [
        "on the coordinator, make a worker token: rcm token add WORKER_NAME --worker",
        f'put it in {path} as token = "…"{private} — the service does not see '
        "RCM_WORKER_TOKEN from your shell",
    ]
    return plan


def _coordinator_url(args: argparse.Namespace, ask: _Ask | None) -> str | None:
    """코디네이터 URL — `--server`, 없으면 묻는다. `--knock` 은 묻지 않고 None(같은 망에서 찾는다,
    M5w §4.5)."""
    if args.server is None and getattr(args, "knock", False):
        return None
    raw = args.server if args.server is not None else ask.line("coordinator URL") if ask else ""
    return _url(raw)


def _pair_worker(args: argparse.Namespace, ask: _Ask | None, world: World, url: str | None) -> Plan:
    """`--role worker --pair` · `--knock` 의 계획 — 풀은 묻지 않는다(창이 정한다). 준 `--pool` 은
    `--pair` 면 교환 뒤에, `--knock` 이면 claim 전에(ready 의 풀과) 견준다."""
    from remote_ci_monitor import cli

    if args.pool is not None and not cli._WORKER_NAME_RE.match(args.pool):
        raise SetupUsage(f"--pool must be letters, digits, '.', '_' or '-' (got {args.pool!r})")
    lanes = args.lanes
    if lanes is None:
        lanes = ask.number("lanes", 1, 1, 64) if ask is not None else 1
    path = _where(args, world, dc.ROLE_WORKER).config
    plan = Plan(role=dc.ROLE_WORKER, config=path)
    knocking = bool(getattr(args, "knock", False))
    plan.pair = PairJob(kind="worker", url=url or "", pool=args.pool, lanes=lanes, knock=knocking)
    plan.files.append(Planned(path, b"", 0o600, "config", synced=True))
    return plan


# ── `--pair`: 코드 → 증명 교환 → 응답 검사(M5t-c §4.4 · §4.6) ──────────────────

PAIR_NO_SCRYPT = (
    "this Python has no hashlib.scrypt (it was built without OpenSSL 1.1+) — rcm cannot pair "
    "here: use a Python built with OpenSSL, or set server and a token from rcm token add by hand"
)
PAIR_CODE_SHAPE = (
    "pairing codes are 10 characters of A–Z and 2–7 (no 0, 1, 8 or 9) — check the code"
)
PAIR_CODE_PROMPT = "pairing code (from rcm pair): "
PAIR_WRONG_OR_USED = "the code was wrong or used, or the window is closed — ask for a new code"
PAIR_MALFORMED = (
    "the coordinator refused the request as malformed — the two rcm versions may differ; "
    "nothing was saved"
)
PAIR_STORE_FAILED = (
    "the coordinator could not store the token and closed the window — open a new one "
    "(rcm pair) and run this again"
)
PAIR_MAY_BE_ISSUED = (
    "a token may have been issued: on the coordinator check rcm token list (paired from) and "
    "revoke it, then open a new window"
)
PAIR_NO_ANSWER = f"no answer after the request was sent — {PAIR_MAY_BE_ISSUED}"
PAIR_RESTART = "restart the worker service — a running worker still holds the old token"
#: 새 서버의 고정 404(§4.4 「같은 404」) — 짝짓기를 모르는 옛 서버의 404 와 가른다(V2-2)
_NO_WINDOW = {"error": "no open pairing window for that code", "code": "no_pairing_window"}


def _read_code(world: World) -> str:
    """코드는 TTY 면 되울리지 않는 프롬프트, 아니면 stdin 한 줄 — 인자로는 받지 않는다(PI17)."""
    try:
        if world.interactive():
            raw = world.read_code(PAIR_CODE_PROMPT)
        else:
            raw = world.stdin.readline()
    except EOFError:
        raw = ""
    if not raw.strip():
        raise SetupUsage(
            "no pairing code to read — type the code rcm pair printed (at the prompt on a "
            "terminal, or as one line on stdin; it is never a flag)"
        )
    return raw


def _host_name(world: World) -> str:
    """교환의 `host_name` — 호스트 이름의 첫 `.` 앞을 64 코드 포인트로 자른 것(F60). 엄격한
    UTF-8 이 아니면(홀로 선 서러게이트) 빈 값이다 — 서버가 대체 이름을 짓는다."""
    try:
        raw = world.host_name() or ""
    except OSError:
        raw = ""
    first = raw.split(".", 1)[0][: cpair.PAIR_HOST_NAME_MAX]
    try:
        first.encode("utf-8")
    except UnicodeEncodeError:
        return ""
    return first


def _before_send(reason: Any) -> bool:
    """연결하지 못했다 — 요청 바이트가 나가지 않았다(거부 · 이름 풀이 실패 · 갈 길 없음 · TLS
    악수 실패). 모르면 거짓이다: 보냈을 수 있다고 말하는 쪽이 안전하다.

    TLS 오류는 악수에서 진 것만 「안 보냄」 이다 — 악수 뒤(보내는 중 · 읽는 중)의 `SSLEOFError`
    등은 요청이 나갔을 수 있다(P3 2라운드)."""
    if isinstance(reason, ssl.SSLError):
        return _tls_handshake_failed(reason)  # mutcheck: setup-ssl-error-always-not-sent
    if isinstance(reason, (ConnectionRefusedError, socket.gaierror, socket.herror)):
        return True
    unreachable = (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EADDRNOTAVAIL)
    return isinstance(reason, OSError) and reason.errno in unreachable


def _tls_handshake_failed(e: ssl.SSLError) -> bool:
    """TLS 오류가 악수에서 났나 — 인증서 검사 실패이거나, `ssl.SSLSocket.do_handshake` 안에서
    던져졌다(traceback 의 자리). urllib 은 연결 · 악수 · 보내기의 오류를 같은 `URLError` 로
    감싸므로 예외의 종류로는 가를 수 없다."""
    if isinstance(e, ssl.SSLCertVerificationError):
        return True
    tb = e.__traceback__
    while tb is not None:
        if tb.tb_frame.f_code.co_name == "do_handshake":
            return True
        tb = tb.tb_next
    return False


def _post_exchange(url: str, body: dict[str, Any], clock: Callable[[], float]) -> tuple[int, Any]:
    """`POST /pair/exchange` 하나 — 익명(토큰 · nonce 헤더 없음), 리디렉트를 따르지 않고(309)
    연결 · 보내기 · 머리 · 본문 모두 `PAIR_EXCHANGE_DEADLINE_SECONDS` 안이다. 답은 4.3 「믿지 못할
    답 읽기」의 한도(4096 바이트)로 읽는다 — 모양이 틀리면 본문은 None."""
    from remote_ci_monitor import __version__
    from remote_ci_monitor import client as rc

    shown = rc.redact_userinfo(url)
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        url + "/pair/exchange",
        data=data,
        method="POST",
        headers={
            "User-Agent": f"rcm/{__version__}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Content-Length": str(len(data)),
        },
    )
    end = clock() + rc.PAIR_EXCHANGE_DEADLINE_SECONDS
    resp: Any
    try:
        opener = rc._hello_opener(end, clock)
        resp = opener.open(req, timeout=max(0.05, end - clock()))
        status = int(resp.status)
    except urllib.error.HTTPError as e:
        resp, status = e, int(e.code)
    except urllib.error.URLError as e:
        if _before_send(e.reason):
            raise SetupFailed(f"cannot reach {shown} — nothing was sent") from None
        raise SetupFailed(PAIR_NO_ANSWER) from None
    except http.client.InvalidURL:
        raise SetupFailed(f"cannot reach {shown} — nothing was sent") from None
    except (TimeoutError, http.client.HTTPException, OSError, ValueError):
        raise SetupFailed(PAIR_NO_ANSWER) from None
    try:
        try:
            doc = rc.read_bounded_json(resp, rc.PAIR_RESPONSE_MAX_BYTES, end, clock=clock)
        except rc.BoundedRead as b:
            if b.why == "no_answer" and (status == 200 or status >= 500):
                raise SetupFailed(PAIR_NO_ANSWER) from None
            doc = None
    finally:
        try:
            resp.close()
        except Exception:  # noqa: BLE001 — 닫기 실패는 답을 바꾸지 않는다
            pass
    return status, doc


def _exchange_refusal(url: str, kind: str, status: int, doc: Any) -> str:
    """200 이 아닌 교환 답의 문장(§4.6 「교환 오류 표」). 어느 행도 토큰 · `pair_secret` · 코드
    값을 싣지 않는다. 서버가 준 글자는 제어문자를 걷고 싣는다."""
    from remote_ci_monitor import client as rc

    shown = rc.redact_userinfo(url)
    code = doc.get("code") if isinstance(doc, dict) else None
    if status == 404 and doc == _NO_WINDOW:  # mutcheck: setup-old-server-404-as-wrong-code
        return PAIR_WRONG_OR_USED
    if status in (404, 405):
        return (
            f"the server at {shown} does not support pairing — upgrade rcm on the coordinator "
            "(or check the URL); nothing was saved"
        )
    if status == 400 and code == "bad_pair_request":
        return PAIR_MALFORMED
    name = doc.get("name") if isinstance(doc, dict) else None
    if status == 409 and code == "name_taken" and isinstance(name, str):
        if cpair.PAIR_NAME_RE.fullmatch(name):
            return (
                f"the coordinator already has a token named '{name}' — on the coordinator: rcm "
                f"pair --cancel --{kind}, then rcm pair --{kind} --name <another name> (or "
                f"--name {name} --replace); nothing was saved"
            )
    if status == 503 and code == "pair_failed":
        return PAIR_STORE_FAILED
    if status >= 500:
        return PAIR_NO_ANSWER
    said = dc.clean_text(doc.get("error"), 200) if isinstance(doc, dict) else ""
    return f"the coordinator answered {status}: {said or 'no error message'} — nothing was saved"


def _pair_exchange(plan: Plan, world: World) -> None:
    """② 코드 형식 → ③ 교환 → ④ 응답 검사. 통과하면 쓸 설정의 내용을 채운다 — 저장은
    `_write` 다. 실패는 `SetupUsage`(2) · `SetupFailed`(1)이고 그때 아무것도 쓰지 않았다."""
    from remote_ci_monitor import cli
    from remote_ci_monitor import client as rc

    job = plan.pair
    assert job is not None
    if job.coordinator is not None:  # 역할 없는 setup 이 찾아서 정했다 — 어느 코디네이터인지 먼저
        _say(world, job.coordinator)
    for line in cli.pair_url_warnings([job.url]):  # 평문 · 이름 URL 경고(§4.4, PI6 · PI21)
        _say(world, f"warning: {line}")
    code = cpair.normalize_pair_code(_read_code(world))
    if not cpair.pair_code_shape_ok(code):  # mutcheck: code-format-not-prechecked
        raise SetupUsage(PAIR_CODE_SHAPE)
    host = _host_name(world)
    key = cpair.pair_code_key(code)
    nonce = secrets.token_hex(32)
    proof = cpair.exchange_proof(key, job.kind, host, nonce)
    # 코드는 본문 · 머리 · URL 어디에도 싣지 않는다 — 코드 키의 증명만(301).
    # mutcheck: exchange-sends-code
    body = {"v": 1, "kind": job.kind, "host_name": host, "worker_nonce": nonce, "proof": proof}
    try:
        status, doc = _post_exchange(job.url, body, world.clock)
    except KeyboardInterrupt:
        # 요청이 나갔는지 모른다 — 나갔다고 보는 쪽이 안전하다(「보낸 뒤 답 없음」 행과 같은 힌트)
        job.unanswered = True  # mutcheck: setup-interrupt-after-send-no-hint
        raise
    if status != 200:  # mutcheck: setup-saves-on-409
        raise SetupFailed(_exchange_refusal(job.url, job.kind, status, doc))
    # 저장하기 **전에** 형식 · kind · MAC 을 본다 — 코드를 모르는 서버는 맞는 MAC 을 못 만든다
    if not cpair.verify_exchange_response(  # mutcheck: exchange-response-mac-not-checked
        key, job.kind, host, nonce, doc
    ):
        raise SetupFailed(
            f"the server at {rc.redact_userinfo(job.url)} answered but does not know this code — "
            "it is not the coordinator that showed it; nothing was saved"
        )
    job.issued = Issued(
        name=doc["name"],
        pool=doc["pool"],
        presets_count=doc["presets_count"],
        token=doc["token"],
        pair_secret=doc["pair_secret"],
    )
    if job.kind == "worker" and job.pool is not None and job.pool != job.issued.pool:
        raise SetupUsage(
            f"--pool {job.pool} differs from the window's pool '{job.issued.pool}' — "
            f"{_unsaved(job.issued.name)}"
        )
    plan.files[0].data = _paired_config(plan, job, job.issued)


# ── `--knock`: 기다림 → ready 검증 → (다시 계획) → claim → 응답 검사(M5w §4.5) ──────


def _knock_check_free(args: argparse.Namespace, plan: Plan) -> None:
    """① `--knock` 의 파일 검사 — 있는 파일은 `--force` 없이 거절하고, 사용법 오류(종료 2)다
    (결정 412, LF81). 알리기 · 신청 · 코드 만들기 전이다."""
    try:
        _check_free(args, plan)
    except SetupFailed as e:
        raise SetupUsage(str(e)) from None


def _forced(args: argparse.Namespace) -> set[str]:
    """`--force` 가 바꿔도 된다고 한 파일 종류(`config` · `service`)."""
    forced = set(args.force or ())
    if "all" in forced:
        forced |= {"config", "service"}
    return forced


def _appeared(args: argparse.Namespace, plan: Plan) -> list[Planned]:
    """① 뒤에 생긴, `--force` 가 허락하지 않은 쓸 파일들. 대상이 없는 링크도 있는 것으로 센다."""
    forced = _forced(args)
    free = _left_replaceable(plan)
    return [
        f
        for f in plan.files
        if os.path.lexists(f.path) and f.kind not in forced and f.path not in free
    ]


def _knock_still_free(args: argparse.Namespace, plan: Plan) -> None:
    """⑥ claim **직전**: ① 의 파일 검사는 60분 대기 전이다. 그 사이 생긴 파일(사용자 · 같은 자리를
    노리는 다른 `rcm setup`)이 있으면 claim 하지 않는다 — 토큰이 나가지 않으니 종료 2 다(P5
    1라운드 GAP 1)."""
    found = _appeared(args, plan)
    if found:
        raise SetupUsage(
            "; ".join(
                f"{f.path} appeared while this machine was waiting — run again with --force "
                f"{f.kind}, or move that file away"
                for f in found
            )
            + " (no claim was sent; nothing was written)"
        )


def _knock_nothing_appeared(args: argparse.Namespace, plan: Plan) -> None:
    """쓰기 직전: claim 과 쓰기 사이에 생긴 파일도 덮지 않는다. 토큰은 이미 발급됐으니 종료 1 과
    그 이름의 폐기 안내다(`_issued_tail`). 이 검사 뒤의 좁은 틈은 `write_synced(exclusive=True)`
    의 링크가 막는다."""
    found = _appeared(args, plan)
    if found:
        raise SetupFailed(
            "; ".join(f"{f.path} appeared after the claim — it was not replaced" for f in found)
            + " — nothing was written"
        )


class _KnockInterrupted(KeyboardInterrupt):
    """`--knock` 기다림 · claim 중의 Ctrl-C 가 그때의 계획을 싣는다. 다시 계획했으면(⑤) `run` 이
    쥔 계획은 옛것이라, 옛것을 보면 claim 뒤 「토큰이 발급됐을 수 있다」 안내가 사라진다(P3
    1라운드). 그래서 경계는 이 계획으로 보고한다."""

    def __init__(self, plan: Plan):
        super().__init__()
        self.plan = plan


def _knock_signals() -> Callable[[], None]:
    """`--knock` 이 기다리는 동안 SIGTERM(`kill` · 서비스 관리자) · SIGHUP(터미널 · SSH 가 닫힘)을
    Ctrl-C 와 같게 — KeyboardInterrupt 로 — 받는다(P5 1라운드 GAP 3, `rcm pair` 의
    `cli._pair_signals` 와 같은 규칙). 그래야 goodbye 가 나가고, claim 을 보낸 뒤면 「토큰이
    발급됐을 수 있다」 를 말한다. 무시하게 띄운 신호(`nohup`)는 그대로 두고, 메인 스레드가 아니면
    아무것도 바꾸지 않는다. 돌려주는 함수가 원래 처리기로 돌린다."""

    def as_interrupt(signum: int, frame: Any) -> None:
        raise KeyboardInterrupt  # mutcheck: knock-signal-not-interrupt

    saved: list[tuple[int, Any]] = []
    if threading.current_thread() is threading.main_thread():
        for name in ("SIGTERM", "SIGHUP"):
            sig = getattr(signal, name, None)
            if sig is None or signal.getsignal(sig) is signal.SIG_IGN:
                continue
            try:
                saved.append((sig, signal.signal(sig, as_interrupt)))
            except (OSError, ValueError):
                pass

    def restore() -> None:
        for sig, old in saved:
            try:
                # 파이썬 밖에서 건 처리기는 None 으로 읽힌다 — 기본 동작으로 돌린다
                signal.signal(sig, signal.SIG_DFL if old is None else old)
            except (OSError, ValueError, TypeError):
                pass

    return restore


def _knock_end(announcement: Any, plan: Plan, restore: Callable[[], None]) -> None:
    """기다림의 끝: goodbye 를 보내고 신호 처리기를 돌려놓는다. goodbye 를 보내는 사이의 Ctrl-C ·
    신호도 지금 계획(다시 계획했으면 그것, 받은 토큰이 있으면 그 이름)으로 경계에 넘긴다."""
    try:
        if announcement is not None:
            announcement.stop()
    except KeyboardInterrupt:
        raise _KnockInterrupted(plan) from None
    finally:
        restore()


def _knock_replan(args: argparse.Namespace, world: World, kind: str) -> Plan:
    """⑤ 관리자가 고른 kind 가 `--role` 과 다르면 그 kind 로 ① 을 다시 한다 — 파일 검사 포함,
    토큰 0 인 상태다(결정 399, LF64). 다시 묻지 않는다."""
    again = argparse.Namespace(**{**vars(args), "role": kind, "yes": True})
    plan = _plan(again, world)
    _refuse_symlinked_pair_config(plan)
    _knock_check_free(again, plan)
    return plan


def _knock(plan: Plan, args: argparse.Namespace, world: World) -> Plan:
    """①′ ~ ⑥: 기기 비밀 · 코드를 만들고 보이고, (LAN 모드면) 알리며 신청한다. 검증된 ready 와
    claim 을 지나 응답 MAC 이 맞으면 쓸 설정의 내용을 채운 계획을 돌려준다(kind 가 바뀌었으면 새
    계획). 실패는 `SetupUsage`(2) · `SetupFailed`(1)이고 그때 아무것도 쓰지 않았다. 알림은 어떻게
    끝나든 goodbye 로 멈춘다."""
    from remote_ci_monitor import __version__, cli
    from remote_ci_monitor import knock_client as kc

    job = plan.pair
    assert job is not None and job.knock
    asked = job.kind
    server = job.url or None
    # `os` 는 `--server` 여도 `wsl` 이다. 경고는 LAN 모드일 때만(`kc.show`)
    in_wsl = bool(world.in_wsl())
    device = kc.new_device(
        host_name=_host_name(world),
        os_name=core.knock_os(world.platform, in_wsl),
        version=core.knock_version(__version__),
        role=job.kind,
    )
    try:
        kc.show(
            device,
            server=server,
            in_wsl=in_wsl,
            out=world.stdout,
            say=lambda s: _say(world, s),
            coordinator=job.coordinator,
        )
    except kc.CodeNotShown as e:
        # 코드를 보일 수 없으면 아무도 이 기기를 연결할 수 없다 — 기기 비밀을 보내기 전에 멈춘다
        # (P5 1라운드 GAP 4: 닫힌 stdout · 끊긴 파이프). stderr 경고 줄의 오류는 이 문장이 아니라
        # 경계의 원래 길로 간다(P6 LOW 2)
        raise SetupFailed(
            f"cannot show the code on stdout ({_one_line(e.__cause__ or e)}) — nothing was sent; "
            "nothing was written"
        ) from None
    warned: set[str] = set()

    def plain_warnings(url: str) -> None:
        if url in warned:
            return
        warned.add(url)
        for line in cli.pair_url_warnings([url]):  # 평문 · 이름 URL 경고(F38)
            _say(world, f"warning: {line}")

    if server is not None:
        plain_warnings(server)
    announcement: kc.Announcement | None = None
    restore = _knock_signals()
    try:
        if server is None:
            announcement = kc.Announcement(
                device,
                world.knock_responder,
                platform=world.platform,
                say=lambda s: _say(world, s),
            )
            announcement.start()
        on = announcement is None or announcement.on
        _say(world, kc.waiting_line(device, server, announcing=on))
        waiter = kc.Waiter(
            device,
            server=server,
            say=lambda s: _say(world, s),
            clock=world.clock,
            sleep=world.sleep,
            discover=world.discover,
            first_contact=plain_warnings,
            health=announcement.check if announcement is not None else None,
        )
        while True:
            ready = waiter.wait_ready()
            if ready.kind != plan.pair.kind:  # mutcheck: knock-replan-skipped
                _say(
                    world,
                    f"the coordinator chose {ready.kind} for this machine (you asked for {asked})",
                )
                plan = _knock_replan(args, world, ready.kind)
            job = plan.pair
            assert job is not None
            if job.kind == "worker" and job.pool is not None and job.pool != ready.pool:
                raise SetupUsage(
                    f"--pool {job.pool} differs from the coordinator's pool '{ready.pool}' — "
                    "nothing was issued"
                )
            _knock_still_free(args, plan)  # mutcheck: knock-claims-over-a-file-that-appeared
            _refuse_symlinked_pair_config(plan)
            try:
                doc = waiter.claim(ready)
            except KeyboardInterrupt:
                # claim 이 나갔는지 모른다 — 나갔다고 보는 쪽이 안전하다(`--pair` 와 같은 힌트)
                job.unanswered = True  # mutcheck: knock-interrupt-after-claim-no-hint
                raise
            if doc is None:
                continue  # 창이 닫혔다 — 다시 기다린다
            # 받은 즉시 — 그 뒤(goodbye 중)의 Ctrl-C · 신호가 폐기할 이름을 말하게(P5 1라운드 GAP 3)
            job.issued = Issued(
                name=doc["name"],
                pool=doc["pool"],
                presets_count=doc["presets_count"],
                token=doc["token"],
                pair_secret=doc["pair_secret"],
            )
            break
    except KeyboardInterrupt:
        raise _KnockInterrupted(plan) from None  # 다시 계획한 계획을 경계로 넘긴다
    except kc.KnockStop as e:
        if e.usage:
            raise SetupUsage(str(e)) from None
        raise SetupFailed(str(e)) from None
    finally:
        _knock_end(announcement, plan, restore)
    job.url = ready.url  # LAN 모드면 찾은 그 코디네이터(`Found.address`)
    job.replaced = plan.config.exists()
    plan.files[0].data = _paired_config(plan, job, job.issued)
    plan.files[0].exclusive = "config" not in _forced(args) and plan.files[
        0
    ].path not in _left_replaceable(plan)
    return plan


def _paired_config(plan: Plan, job: PairJob, got: Issued) -> bytes:
    """짝지은 설정의 내용 — 템플릿에 `server`(넣은 URL) · `token` · `pair_secret` 을 채운다.
    워커는 `pool`(창의 풀)과 `name`(토큰 이름)도."""
    from remote_ci_monitor import cli

    if job.kind == "worker":
        assert got.pool is not None
        text = cli.worker_template(job.url, got.pool, job.lanes, got.name).decode("utf-8")
        text = core.set_value(text, "token", core.toml_str(got.token), commented=True)
        text = core.set_value(text, "pair_secret", core.toml_str(got.pair_secret), commented=True)
        text = _keep_implementation(text, plan.config)
        return text.encode("utf-8")
    text = cli.client_template(job.url).decode("utf-8")
    if job.by:
        text = core.set_value(text, "label", core.toml_str(job.by))
    text = core.set_value(text, "token", core.toml_str(got.token), commented=True)
    secret = f"pair_secret = {core.toml_str(got.pair_secret)}"
    text = text.rstrip("\n") + f"\n{secret:<35} # written by rcm setup --pair — never by hand\n"
    return text.encode("utf-8")


def _keep_implementation(text: str, old_config: Path) -> str:
    """다시 짝지을 때(`--force config`) 옛 `worker.toml` 의 `implementation` · `rust_binary` 를
    새 템플릿으로 옮긴다(M13 결정 695). 옛 파일이 없거나 TOML 로 읽히지 않거나 두 값 가운데
    하나라도 지금의 검사(`WORKER_IMPLEMENTATIONS` · `check_rust_binary`)에 지면 템플릿 그대로다."""
    from remote_ci_monitor import config as rcfg

    try:
        with old_config.open("rb") as fh:
            old = tomllib.load(fh)
    except (OSError, ValueError):  # mutcheck: m13-setup-reads-a-broken-config
        return text
    keep: dict[str, str] = {}
    impl = old.get("implementation")
    binary = old.get("rust_binary")
    if impl is not None:
        if impl not in rcfg.WORKER_IMPLEMENTATIONS:
            return text
        keep["implementation"] = impl
    if binary is not None:
        if not isinstance(binary, str):
            return text
        try:
            rcfg.check_rust_binary(binary)
        except rcfg.ConfigError:  # mutcheck: m13-setup-keeps-an-invalid-binary
            return text
        keep["rust_binary"] = binary
    for key, value in keep.items():  # mutcheck: m13-setup-drops-the-implementation
        text = core.set_value(text, key, core.toml_str(value), commented=True)
    return text


def _unsaved(name: str) -> str:
    """교환이 토큰을 발급했는데 설정을 쓰지 못했을 때의 꼬리(§4.6 교환 오류 표 마지막 행)."""
    return (
        f"issued as '{name}' but not saved — on the coordinator: rcm token revoke {name}, then "
        "open a new window"
    )


def _address_check(plan: Plan, world: World) -> str | None:
    """⑥ 주소 확인(V1-2): 저장한 URL 로 hello 한 번. 신원 검사가 아니다(교환 MAC 이 이미 했다) —
    그 URL 이 hello 의 `dialed` 규칙을 통과하는지 지금 알린다. 통과하면 None, 아니면 이유 문장."""
    from remote_ci_monitor import client as rc

    job = plan.pair
    assert job is not None and job.issued is not None
    parsed = cpair.parse_pair_secret(job.issued.pair_secret)
    assert parsed is not None  # verify_exchange_response 가 꼴을 봤다
    h = rc.pair_hello(job.url, parsed[0], parsed[1], clock=world.clock)
    if h.verdict == "ok":
        return None
    d = h.dialed
    why = {
        "refused_address": f"the coordinator does not answer to {d}",
        "mismatch": f"the server at {d} did not prove it is the coordinator that paired this "
        "machine",
        "unavailable": f"no answer from {d}" + (f" ({h.status})" if h.status else ""),
    }.get(h.verdict, f"the server at {d} answered {h.status or 'something unexpected'}")
    check = "rcm worker --check" if job.kind == "worker" else "rcm check"
    return (
        f"saved {plan.config}, but the address check failed: {why} — set public_url on the "
        f"coordinator, then {check}"
    )


def _paired_line(job: PairJob) -> str:
    """완료 줄(§4.6) — 이름 · 풀 · 갈 프리셋 수. 값(토큰 · `pair_secret`)은 싣지 않는다."""
    from remote_ci_monitor import client as rc

    got = job.issued
    assert got is not None
    shown = rc.redact_userinfo(job.url)
    if job.kind == "worker":
        return (
            f"paired with {shown} as '{got.name}' · pool {got.pool} · {got.presets_count} presets "
            "can come here · results go back to the coordinator and the requester's rcm wait "
            "gets them"
        )
    return (
        f"paired with {shown} as '{got.name}' · client · rcm run sends jobs there and rcm wait "
        "reads their results"
    )


def _server(
    args: argparse.Namespace,
    ask: _Ask | None,
    world: World,
    role: str,
    roles_here: list[str],
) -> Plan:
    from remote_ci_monitor import cli
    from remote_ci_monitor.store import DB_VERSION

    template = cli.read_template("server.toml").decode("utf-8")
    if args.bind is not None:
        bind = args.bind.strip()
        problem = core.address_problem(bind)  # 이름은 풀지 않는다 — DNS · mDNS 를 묻지 않는다
        if problem == core.NAME_NOT_ADDRESS:
            raise SetupUsage(f"--bind {bind}: {problem}, such as 0.0.0.0")
        if problem is not None:  # 괄호를 친 주소(P6 재확인 6)
            raise SetupUsage(f"--bind {bind}: {problem}")
        bind = core.normal_address(bind)
        if not world.is_local_address(bind):
            raise SetupUsage(
                f"--bind {bind} is not an address of this machine — use one of its interface "
                "addresses or 0.0.0.0"
            )
    elif ask is not None:
        bind = _ask_bind(ask, world)
    else:  # missing_for_yes 가 이미 막았다
        raise SetupUsage(f"--role {role} needs --bind")
    kind = core.bind_kind(bind)
    default_port = int(core.template_value(template, "port") or 8787)
    port = args.port
    if port is None:
        port = ask.number("port", default_port, 1, 65535) if ask is not None else default_port
    template_data = core.template_value(template, "data_dir") or core.DEFAULT_DATA_DIR
    if winapi.IS_WINDOWS and args.data_dir is None:
        # 4.9 — 기본 자리는 템플릿의 POSIX 글자가 아니라 `paths` 가 고른다. `--data-dir` 을 줬으면
        # 그 기본은 묻지 않는다(안내 · 경고 · 막힘 없음)
        template_data = str(paths.server_data_dir())
    raw = args.data_dir
    if raw is None and ask is not None:
        shown = _where(args, world, role, default_data_dir=template_data).data_dir
        raw = ask.line("data_dir", str(shown))
    data_dir = _where(args, world, role, data_dir=raw, default_data_dir=template_data).data_dir
    assert data_dir is not None  # 서버 역할은 늘 data_dir 이 있다
    warnings: list[str] = []
    advertise: bool | None
    if kind == core.TAILSCALE:
        advertise = False
        if args.advertise:
            warnings.append("--advertise is ignored on a Tailscale address (advertise = false)")
    elif args.advertise is not None:
        advertise = args.advertise
    elif ask is not None:
        advertise = ask.yes_no(
            "advertise this server over mDNS so machines on this network find it",
            core.advertise_default(kind),
        )
    else:
        advertise = None  # 템플릿의 기본 규칙(루프백이 아니면 켬)
    label = _label(args, ask, role)
    lanes = 0 if role == dc.ROLE_COORDINATOR else int(core.template_value(template, "lanes") or 1)
    path = _where(args, world, role).config
    text = core.server_toml(
        template,
        bind=bind,
        port=port,
        data_dir=str(data_dir),
        lanes=lanes,
        advertise=advertise,
        worker_binaries_dir=world.worker_binaries_dir,
    )
    plan = Plan(role=role, config=path, label=label, warnings=warnings, data_dir=data_dir)
    plan.port = port
    plan.bind = bind
    plan.files.append(Planned(path, text.encode("utf-8"), 0o644, "config"))
    db = data_dir / DB_FILE
    try:
        present = db.exists()
    except OSError as e:  # 읽을 수 없는 폴더 — 있는지 모르면 쓰지 않는다(P3 v1-10)
        raise SetupFailed(
            f"cannot look into {data_dir}: {e.strerror or e} — choose a data_dir this user can "
            "read (nothing was written)"
        ) from e
    if present:
        if not args.reuse_data_dir:
            raise SetupFailed(
                f"{data_dir} already holds an rcm database ({DB_FILE}) — choose a new data_dir, "
                "or pass --reuse-data-dir to keep using it"
            )
        note = core.db_version_note(db_header_version(db), DB_VERSION)
        if note:
            warnings.append(note)
    held = world.port_in_use(core.ALL_ADDRESS if kind == core.ALL else bind, port)
    if held:
        warnings.append(
            f"port {port} is in use on this machine — the server does not start while "
            "something else holds it"
        )
    elif held is None:  # 모름은 모름이라고 쓴다(P3 v1-5)
        warnings.append(
            f"could not tell whether port {port} is free on {bind} — check it before you start "
            "the service"
        )
    warnings.extend(core.bind_warnings(kind))
    if role == dc.ROLE_COORDINATOR_WORKER and dc.ROLE_WORKER in roles_here:
        warnings.append(_worker_next_door(path, world))
    return plan


def _worker_next_door(config: Path, world: World) -> str:
    """이 머신에 워커가 있을 때의 경고 — 한 호스트에 레인이 두 벌 돈다는 것을 알린다.

    워커는 기본 설정 폴더(`user_config_dir()`)의 `worker.toml` 로 안다(`doctor.infer_roles`).
    이 설정이 그 폴더 밖이면(시험 설치의 `--config`) 그 파일은 다른 rcm 설치의 것이다 — 「이
    머신에 이미 있다」고 이 설치의 것처럼 말하지 않고 경로를 대고 별개라고 말한다(온보딩 시험
    OB1, 2026-11-26)."""
    from remote_ci_monitor.config import user_config_dir

    worker = user_config_dir("worker.toml") / "worker.toml"
    fold = core.folds_case(world.platform)
    here = core.place_key(real_path(config.parent), fold_case=fold)
    if worker.is_file() and core.place_key(real_path(worker.parent), fold_case=fold) != here:
        return (
            f"another rcm install's worker.toml is at {worker} — it is separate from this config "
            f"({config}); if both run, this host runs two sets of lanes"
        )
    return (
        "this machine already has worker.toml — an rcm worker next to a coordinator-worker "
        "runs two sets of lanes on one host; that is only needed for a second worker"
    )


def _task_account() -> str:
    """부팅 작업이 돌 계정의 SID — 이 프로세스의 계정이다."""
    return winapi.user_sid()


def _task_file(plan: Any, label: str) -> bytes:
    """Windows 의 서버 · 워커 부팅 작업 XML(`_boot_task` 와 같은 모양). 메인 교체의 대상과 은퇴한
    옛 메인이 서비스 파일을 만들 때 부른다."""
    serve = plan.role in core.SERVER_ROLES
    pythonw = find_pythonw()
    if pythonw is None:
        raise OSError(
            "there is no pythonw.exe next to this Python, and the boot task starts the "
            f"{'server' if serve else 'worker'} with it"
        )
    return core.task_xml(
        command=pythonw,
        arguments=core.keeper_arguments(plan.config, "serve" if serve else "worker"),
        user=_task_account(),
        label=label,
        role="server" if serve else "worker",
    )


def _render_service(
    plan: Plan, manager: str, *, rcm: Path, home: Path, label: str, log: Path
) -> bytes:
    from remote_ci_monitor import cli

    if (
        manager == core.TASK
    ):  # Windows: 작업 XML — systemd 유닛이 아니다(M17 §4.6, 메인 교체 · 은퇴)
        return _task_file(plan, label)
    if plan.role in core.SERVER_ROLES:
        render = core.server_plist if manager == core.LAUNCHD else core.server_unit
        return render(
            rcm=rcm,
            config=plan.config,
            home=home,
            label=label,
            log=log,
            path=cli.WORKER_SERVICE_PATH,
        )
    if manager == core.LAUNCHD:
        doc = plistlib.loads(cli.worker_plist(rcm, plan.config, home))
        doc["Label"] = label
        doc["StandardOutPath"] = doc["StandardErrorPath"] = str(log)
        return plistlib.dumps(doc)
    return core.worker_unit(
        rcm=rcm, config=plan.config, home=home, label=label, log=log, path=cli.WORKER_SERVICE_PATH
    )


def _boot_task(
    args: argparse.Namespace, ask: _Ask | None, world: World, plan: Plan, staged: Path
) -> None:
    """Windows 의 부팅 작업 XML 을 계획에 더한다(§4.8). 워커 역할은 등록을 사람이 관리자 창에서
    한다 — 여기서는 파일을 만들고 같은 이름의 작업이 있는지만 본다. 서버 역할은 같은 파일을 두고
    UAC 한 번으로 승격된 단계가 등록한다(M17 §4.5)."""
    label = plan.label or ""
    serve = plan.role in core.SERVER_ROLES
    pythonw = world.pythonw()
    if pythonw is None:
        raise SetupFailed(
            "there is no pythonw.exe next to this Python, and the boot task starts "
            f"the {'server' if serve else 'worker'} with it — run rcm from a Python that has one "
            "(nothing was written)"
        )
    try:
        user = world.task_user()
    except OSError as e:
        raise SetupFailed(
            f"cannot tell which account the boot task would run as ({_one_line(e)}) — nothing "
            "was written"
        ) from e
    words = core.keeper_arguments(plan.config, "serve" if serve else "worker")
    try:
        data = core.task_xml(
            command=pythonw,
            arguments=words,
            user=user,
            label=label,
            role="server" if serve else "worker",
        )
    except ValueError as e:
        raise SetupUsage(f"cannot write the boot task: {e}") from None
    if serve:
        _check_other_task(world, label, data)
    plan.files.append(Planned(staged, data, 0o644, "service"))
    plan.manager, plan.service = core.TASK, staged
    plan.log = _server_log() if serve else paths.keeper_log()
    loaded = world.service_loaded(core.TASK, label)
    plan.preloaded = bool(loaded)
    if serve:
        rcm, _ = world.find_rcm()
        plan.rcm = rcm
        plan.tokens = core.token_commands(rcm or Path("rcm"), plan.config, windows=True)
        spec = elevated.TaskSpec(
            label=label, role="server", user=user, command=pythonw, arguments=tuple(words)
        )
        reverting = world.revert_wanted()
        changes, keep = _network_plan(ask, world, plan, reverting)
        # 이 컴퓨터가 나중에 은퇴할 때 쓸 워커 작업 — 등록만 하고 시작하지 않는다(M17 PR8 D1)
        standby = _prepared_spec(
            "worker", plan.config.with_name("worker.toml"), user=user, pythonw=pythonw
        )
        request = elevated.Request(
            run_id=secrets.token_hex(16),
            user_sid=user,
            tasks=(spec,),
            prepare=(standby,),
            port=plan.port,
            network=tuple(changes),
            revert=reverting,
            keep=tuple(keep),
            keep_all=plan.keep_all,
            restart=_restart_wanted(plan),
        )
        why = elevated.problem(request)
        if why is not None:  # 계획이 만든 요청이 꼴에 맞지 않는다 — 쓰기 전에 멈춘다
            raise SetupFailed(f"cannot ask for the administrator step: {why} (nothing was written)")
        plan.boot = BootJob(request)
        return
    forced = set(args.force or ()) & {"service", "all"}
    plan.replacing = loaded is True or (bool(forced) and staged.exists())
    if loaded:
        plan.warnings.append(
            f"a task named {label} is already registered — setup leaves it alone; the register "
            "line asks before it replaces that task (the lines under 'to replace' do it in order, "
            "or pass --label to set up another one)"
        )
    elif loaded is None:
        plan.warnings.append(
            f"could not tell whether a task named {label} is already registered — Task Scheduler "
            "did not answer for this account; if schtasks asks to replace a task, answer N unless "
            "you mean to"
        )


def _prepared_spec(kind: str, config: Path, *, user: str, pythonw: str) -> elevated.TaskSpec:
    """메인 교체가 승인 없이 띄울 대기 작업 — `kind` 는 `server`(워커였던 컴퓨터가 메인이 된다) ·
    `worker`(메인이었던 컴퓨터가 서브가 된다). 설정 파일이 놓일 때까지 아무것도 띄우지 않는다."""
    serve = kind == "server"
    return elevated.TaskSpec(
        label=core.default_label("coordinator" if serve else "worker") or "",
        role=kind,
        user=user,
        command=pythonw,
        arguments=tuple(
            core.keeper_arguments(config, "serve" if serve else "worker", standby=True)
        ),
        replace=True,  # 다시 깔면 프로그램 경로만 바뀐 대기 작업은 RC15 로 바꾼다(MED-R2-2)
    )


def _restart_wanted(plan: Plan) -> bool:
    """이미 있는 설정의 포트나 bind 가 새 설정과 다르면 돌고 있는 서버를 다시 띄워야 한다 — 방화벽
    기록과 따로 정한다. 설정이 없으면 다시 띄울 것도 없고, 읽을 수 없으면 다시 띄운다."""
    try:
        text = plan.config.read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    try:  # `[server]` 만 본다 — 프리셋의 환경 같은 다른 구역의 `port` 에 속지 않는다(N5)
        server = tomllib.loads(text).get("server")
    except (tomllib.TOMLDecodeError, ValueError):
        return True
    if not isinstance(server, dict):
        return True
    port, bind = server.get("port"), server.get("bind")
    if isinstance(port, bool) or not isinstance(port, int) or not isinstance(bind, str):
        return True  # 읽을 수 없는 꼴 — 모르면 다시 띄운다
    return (port, bind) != (plan.port, plan.bind)


def _server_log() -> Path:
    from remote_ci_monitor import worker_keeper

    return paths.logs_dir() / worker_keeper.SERVER_LOG


def _shown(text: object) -> str:
    """사용자에게 보일 이름 — 제어 문자를 걷어 내고 길이를 줄인다. 망 이름은 남이 정한 글자다."""
    clean = re.sub(r"[\x00-\x1f\x7f]", "?", str(text))
    return clean if len(clean) <= 60 else clean[:57] + "..."


def _check_other_task(world: World, label: str, data: bytes) -> None:
    """같은 이름의 다른 작업이 있으면 아무것도 쓰기 전에 멈춘다(WM42). 덮지 않고, 지우는 줄을 준다.
    작업을 읽을 수 없으면 승격된 단계가 같은 검사를 한다."""
    try:
        raw = world.task_xml(label)
    except (OSError, ValueError):
        return
    if raw is None:
        return
    wanted = core.task_facts(data)  # 쓸 파일이 말하는 것 — 승격된 쪽과 같은 읽기로 견준다(HIGH-12)
    try:
        found = core.task_facts(raw)
    except ValueError:
        found = core.TaskFacts("", "", "", "", ())
    different = elevated.task_differences(found, wanted, winapi.account_sid)
    if not different:
        return
    # `rcm setup --prepare main` 이 미리 둔 대기 작업은 rcm 자신의 것이다 — 승격된 단계가
    # 보통 작업으로 바꾼다(R7). 낯선 작업만 거절한다
    twin = elevated.keeper_twins(found, wanted, winapi.account_sid)
    if twin:  # mutcheck: win-prepared-twin-refused-by-first-install
        return
    raise SetupFailed(
        f"a task named {label} is already registered and is not the one this setup registers "
        f"({', '.join(different)} differ) — nothing was written\n"
        "If you do not need that task, type these in an administrator's PowerShell, then run "
        "setup again (the first line ends the program and its jobs):\n"
        f"  schtasks /End /TN {label}\n"
        f"  schtasks /Delete /TN {label}"
    )


def _names(profiles: Sequence[dict]) -> str:
    return ", ".join(_shown(p["name"]) for p in profiles)


def _revert_hits(recorded: Sequence[dict], carried: Sequence[dict]) -> list[dict]:
    """기록된 「바꾼 망」 가운데 서버가 쓰는 인터페이스의 것이고 지금 범주가 기록의 「바꾼 뒤」
    라서 되돌리면 Public 이 되는 프로필(S5)."""
    hits: list[dict] = []
    for entry in recorded:
        if not isinstance(entry, dict) or entry.get("state") != "changed":
            continue
        if entry.get("before") != "Public" or not isinstance(entry.get("guid"), str):
            continue
        for p in carried:
            same = p["guid"].casefold() == entry["guid"].casefold()
            if same and p["name"] == entry.get("name") and p["category"] == entry.get("after"):
                hits.append(p)
    return hits


_REACH = (
    "other computers may not reach this server on it — Windows blocks incoming connections "
    "on a Public network, and the firewall rules setup makes are for Private and Domain "
    "networks"
)


def _one_counted_public(world: World, public: Sequence[dict]) -> int | None:
    """와일드카드 bind 인데 기본 경로가 가상 · 터널이라 서버의 인터페이스를 모를 때의 마지막 길:
    §4.6 이 세는 인터페이스 가운데 Public 망에 있는 것이 정확히 하나면 그것이다(R2-4)."""
    try:
        counted = set(world.counted_indexes())
    except OSError:
        return None
    here = {p.get("index") for p in public if p.get("index") in counted}
    return next(iter(here)) if len(here) == 1 else None


def server_interface(world: World, bind: str | None, public: Sequence[dict]) -> int | None:
    """서버가 쓰는 인터페이스의 색인 — setup 이 망 물음에서 쓰는 고르는 길 전부다: bind 주소를 가진
    어댑터, 와일드카드면 기본 경로의 어댑터, 그것도 모르면 세는 어댑터 가운데 Public 하나(R2-4).
    실기 대본도 이 함수를 불러 같은 인터페이스를 묻는다."""
    try:
        index = world.bind_index(bind or "")
    except OSError:
        index = None
    if index is None and _wildcard(bind):
        index = _one_counted_public(world, public)
    return index


def _warn_later(
    plan: Plan, build: Callable[[str], str], networks: Sequence[tuple[str, str]]
) -> None:
    """되돌린 뒤에 할 경고를 둔다 — `build` 는 망 이름들을 받아 글을 만든다. 승격된 쪽이 되돌렸다고
    읽은 망의 이름만 넣어 다시 만든다(N11)."""
    text = build(", ".join(_shown(name) for _, name in networks))
    plan.warn_after.append(text)
    plan.warn_after_for[text] = (build, list(networks))


def _later(plan: Plan, outcome: elevated.Outcome) -> list[str]:
    """승격된 쪽이 읽은 결과로 걸러 낸 경고 — 「다시 Public 이 된다」는 그 망을 되돌렸다고 읽었을
    때만 한다(그 사이 다른 범주로 바뀐 망은 되돌리지 않았다). 결과를 모르면 모두 한다."""
    if outcome.networks is None:
        return list(plan.warn_after)
    restored = {
        (str(n.get("guid", "")).casefold(), n.get("name"))
        for n in outcome.networks
        if n.get("result") == "restored"
    }
    lines: list[str] = []
    for text in plan.warn_after:
        if text not in plan.warn_after_for:
            lines.append(text)
            continue
        build, networks = plan.warn_after_for[text]
        hit = [(g, n) for g, n in networks if (g.casefold(), n) in restored]
        if hit:  # 되돌렸다고 읽은 망만 이름에 넣는다
            lines.append(build(", ".join(_shown(n) for _, n in hit)))
    return lines


def _keep_unknown(
    ask: _Ask | None, recorded: Sequence[dict], plan: Plan, reverting: bool
) -> list[elevated.NetworkChange]:
    """서버의 망을 알 수 없는데 되돌리기가 「바꾼」 망을 Public 으로 돌릴 때(R2-3): 말없이
    돌리지 않는다. 한 번 묻고 기본은 Private 로 둔다. 물을 사람이 없으면(`--yes`) 두고 한 줄로
    말한다. 돌려주는 것은 Private 로 둘 망의 GUID 다."""
    if not reverting:
        return []
    entries = [
        e
        for e in recorded
        if isinstance(e, dict)
        and e.get("state") == "changed"
        and e.get("before") == "Public"
        and isinstance(e.get("name"), str)
        and isinstance(e.get("guid"), str)
        and installed.guid_problem(e["guid"]) is None
    ]
    if not entries:
        return []
    names = _names(entries)
    guids = [elevated.NetworkChange(guid=e["guid"], name=e["name"]) for e in entries]
    unsure = "setup could not tell which network carries this server"
    if ask is None:
        plan.warnings.append(
            f"{unsure}, so the network {names} stays Private — an earlier setup changed it from "
            "Public; `rcm setup --revert-network` undoes that later"
        )
        return guids
    ask.say(
        f"{unsure}, and the network {names} was changed from Public to Private by an earlier "
        f"setup — rcm is about to undo that. If this server uses it, {_REACH}."
    )
    if ask.yes_no(f"Keep {names} Private", True):
        return guids
    _warn_later(
        plan,
        lambda names: (
            f"the network {names} is Public again — if this server uses it, other computers "
            "cannot reach it until it is set to Private (Windows settings, or setup)"
        ),
        [(e["guid"], e["name"]) for e in entries],
    )
    return []


def _network_plan(
    ask: _Ask | None, world: World, plan: Plan, reverting: bool
) -> tuple[list[elevated.NetworkChange], list[elevated.NetworkChange]]:
    """망 범주 질문을 정한다 — 서버 역할을 정한 뒤 한 번만, 아무것도 바꾸기 전에(WM44 ·
    WM90). 묻는 것은 서버의 bind 주소를 가진 인터페이스의 망 하나다(S3). 다른 Public 망은
    건드리지 않고 한 줄로 말한다. `reverting` 이고 그 망을 되돌리면 Public 이 되면 되돌릴지
    한 번 묻는다(S5). `--yes` 나 물을
    사람이 없으면 묻지 않고 바꾸지도 않는다 — 말만 한다. 돌려주는 것은 (바꿀 망, Private 로 둘 망의
    GUID)다."""
    recorded: list[dict] = []
    if reverting:
        try:
            recorded = world.recorded_networks()
        except OSError as e:
            # 읽지 못한 기록으로는 어느 망을 둘지 정하지 못한다 — 건드리지 않는다(H8)
            plan.keep_all = True
            reverting = False
            plan.warnings.append(
                f"could not read what an earlier setup changed ({_one_line(e)}) — no network "
                "is set back to Public in this run, and the revert mark stays; run "
                "`rcm setup --revert-network` later to finish the revert"
            )
    try:
        found = world.profiles()
    except OSError as e:
        plan.warnings.append(
            f"could not read the network profiles ({_one_line(e)}) — a Public network is "
            "not changed, and other computers may not reach this server on one"
        )
        return [], _keep_unknown(ask, recorded, plan, reverting)
    public = [p for p in found if p.get("category") == "Public"]
    index = server_interface(world, plan.bind, public)
    reach = _REACH
    if index is None or not found:
        if public and index is None:
            plan.warnings.append(
                f"could not tell which network carries this server (--bind {plan.bind}) — the "
                f"Public network {_names(public)} is not changed; {reach}; set it to Private in "
                "Windows settings if it is the one"
            )
        return [], _keep_unknown(ask, recorded, plan, reverting)
    carried = [p for p in found if p.get("index") == index]
    others = [p for p in public if p not in carried]
    if others:
        plan.warnings.append(
            f"the Public network {_names(others)} is left alone — setup only asks about the "
            "network that carries this server"
        )
    changes: list[elevated.NetworkChange] = []
    keep: list[elevated.NetworkChange] = []
    here = [p for p in carried if p.get("category") == "Public"]
    if here:
        names = _names(here)
        if ask is None:
            plan.warnings.append(
                f"the network {names} is Public and was not changed (without questions setup "
                f"never changes it) — {reach}; set it to Private in Windows settings, or run rcm "
                "setup again without --yes to be asked"
            )
        else:
            ask.say(f"The network {names} is set to Public, and {reach}.")
            ask.say(
                "Private is for networks you trust; rcm records the change so it can be undone."
            )
            if ask.yes_no(f"Change {names} to Private", False):
                changes = [elevated.NetworkChange(guid=p["guid"], name=p["name"]) for p in here]
            else:
                plan.warnings.append(f"the network {names} stays Public — {reach}")
    hits = _revert_hits(recorded, carried) if reverting else []
    if hits:
        names = _names(hits)
        if ask is None:
            keep = [elevated.NetworkChange(guid=p["guid"], name=p["name"]) for p in hits]
            plan.warnings.append(
                f"the network {names} stays Private — an earlier setup changed it from Public, "
                "and this server needs it; `rcm setup --revert-network` undoes that later"
            )
        else:
            ask.say(
                f"The network {names} was changed from Public to Private by an earlier setup, "
                f"and rcm is about to undo that — {reach}."
            )
            if ask.yes_no(f"Keep {names} Private", True):
                keep = [elevated.NetworkChange(guid=p["guid"], name=p["name"]) for p in hits]
            else:
                _warn_later(
                    plan,
                    lambda names: (
                        f"the network {names} is Public again — this server cannot be reached "
                        "from other computers until it is set to Private (Windows settings, or "
                        "setup)"
                    ),
                    [(p["guid"], p["name"]) for p in hits],
                )
    return changes, keep


def _service(args: argparse.Namespace, ask: _Ask | None, world: World, plan: Plan) -> None:
    """서비스 파일 하나를 계획에 더한다 — 설정 폴더 아래 `service/` 에, 등록하지 않는다."""

    if plan.label is None:
        plan.label = _label(args, ask, plan.role)
    manager = core.manager_of(world.platform)
    if manager is None:
        # 서비스 파일은 없어도 토큰 명령(TR21 · TR27)은 찍는다 — 서버를 띄우는 빌드로(P5 A-E3)
        rcm, _ = world.find_rcm()
        plan.rcm = rcm
        if plan.role in core.SERVER_ROLES:
            plan.tokens = core.token_commands(rcm or Path("rcm"), plan.config)
        plan.warnings.append(
            f"no launchd or systemd on {world.platform} — no service file; start "
            f"`rcm {'serve' if plan.role in core.SERVER_ROLES else 'worker'} --config "
            f"{shlex.quote(str(plan.config))}` yourself"
        )
        return
    home = Path.home()
    label = plan.label
    found = _where(args, world, plan.role, label=label)
    staged, place = found.service_file, found.install_place
    assert staged is not None  # 서비스가 있는 역할 · 서비스 관리자가 있는 플랫폼
    if place is None:  # passwd 의 홈 아래 설치 자리(batch 10 H2 · H3)
        place = _install_place(staged, world)
    if place is not None:
        # 설치 자리에 쓰지 않는다(§4.1, ⛔ Q9) — 그 자리의 파일은 서비스 관리자가 읽는 것이고,
        # 운영 서비스의 파일도 거기 있다(P3 v1-2)
        raise SetupUsage(
            f"--service-file {staged} is inside {place}, an install place the service manager "
            "reads — setup does not install; let it write the file elsewhere and copy it with "
            "the printed command"
        )
    if manager == core.TASK:
        _boot_task(args, ask, world, plan, staged)
        return
    rcm, via_path = world.find_rcm()
    if rcm is None:
        raise SetupFailed(
            "cannot find the rcm executable this command runs from — the service file would "
            "have nothing to start"
        )
    if via_path:
        plan.warnings.append(
            f"the service file runs {rcm}, the rcm found on PATH — check that it is the build "
            "you want the service to run"
        )
    log = core.log_dir(manager, home) / core.log_file_name(label)
    try:
        data = _render_service(plan, manager, rcm=rcm, home=home, label=label, log=log)
    except ValueError as e:
        # 줄바꿈 · 제어 문자가 든 경로는 유닛 · plist 에 쓸 수 없다 — 아무것도 쓰지 않는다(P3 v2-4)
        kind = "systemd unit" if manager == core.SYSTEMD else "launchd plist"
        raise SetupUsage(f"cannot write the {kind}: {e}") from None
    if plan.role in core.SERVER_ROLES:
        plan.tokens = core.token_commands(rcm, plan.config)
    plan.files.append(Planned(staged, data, 0o644, "service"))
    plan.manager, plan.service, plan.rcm, plan.log = manager, staged, rcm, log
    plan.installed = core.install_path(label, manager, home)
    loaded = world.service_loaded(manager, label)
    forced = set(args.force or ()) & {"service", "all"}
    plan.replacing = bool(loaded) or (bool(forced) and staged.exists())
    plan.preloaded = bool(loaded)
    if loaded:
        plan.warnings.append(
            f"a service labelled {label} is already loaded — setup leaves it alone; the copy "
            "below does not replace it (the lines under 'to replace' do, or pass --label to set "
            "up another one)"
        )
    elif loaded is None:  # 서비스 관리자가 답하지 않았다(P3 v1-5 · P5 A-E2)
        tool = "launchctl" if manager == core.LAUNCHD else "systemctl --user"
        plan.warnings.append(
            f"could not tell whether a service labelled {label} is already loaded — {tool} "
            "did not answer for this user; the start command printed below may fail on this "
            "machine (no user session or service manager to reach)"
        )


def _clear_left_mark(plan: Plan) -> None:
    """이 컴퓨터가 워커 역할을 다시 맡았다 — 떠났다는 표시를 거둔다. 못 지우면 지킴이가 워커를
    띄우지 않으니 경고로 알린다(X4)."""
    from remote_ci_monitor import worker_keeper

    try:
        worker_keeper.clear_left("worker", config=getattr(plan, "config", None))
    except (OSError, paths.Moving) as e:
        plan.warnings.append(
            "the mark that this computer left the worker role could not be removed "
            f"({_one_line(e)}) — the keeper will not start the worker until it is deleted"
        )


def _apply_boot(plan: Plan, world: World, written: list[tuple[Planned, bytes | None, int]]) -> None:
    """파일을 쓴 뒤 승격된 단계를 한 번 부른다. 아무것도 바꾸지 못했으면(「아니요」 · 첫 단계에서
    실패) 쓴 파일을 되돌리고 종료 1 이다(WM45). 일부를 했으면 파일을 둔다 — 등록된 작업이 이
    설정을 가리킨다(WM154). 표시(`revert-wanted`)는 되돌리기가 끝난 뒤에만 지운다(WM126)."""
    job = plan.boot
    assert job is not None
    try:
        outcome = world.elevate(job.request)
    except KeyboardInterrupt:
        raise SetupFailed(
            "interrupted while the administrator step ran — it may have finished; the files "
            "were kept (run rcm doctor to see where it stands)"
        ) from None
    job.outcome = outcome
    if outcome.code == 0:
        if job.request.revert and not job.request.keep_all:
            try:
                world.clear_revert()
            except OSError as e:  # 표시가 남으면 다음 setup 이 되돌리기를 또 한다(M12)
                tail = "\n".join(_later(plan, outcome))
                raise SetupFailed(
                    "the revert is done, but its mark could not be deleted "
                    f"({_one_line(e)}) — delete {_revert_mark_text()} yourself, or the next setup "
                    "asks for the revert again" + (f"\n{tail}" if tail else "")
                ) from None
        plan.warnings.extend(_later(plan, outcome))
        if plan.role == dc.ROLE_WORKER:  # 설치가 워커 역할을 새로 쓴다 — 떠났다는 표시를 거둔다(X4)
            _clear_left_mark(plan)
        return
    lines = "\n".join(outcome.lines) or "the administrator step failed"
    later = _later(plan, outcome)
    if "the revert" in outcome.finished and later:  # 되돌리기는 끝났다(R2-6)
        lines += "\n" + "\n".join(later)
    if outcome.unknown or outcome.unknown_steps:
        # 돌았는지 모른다 — 작업 · 규칙이 이미 있을 수 있다. 파일을 되돌리지 않는다(F1)
        raise SetupFailed(
            f"{lines}\nthe files were kept: the task and the firewall rules may already exist, "
            "and the task points at this config"
        )
    if not (outcome.changed or outcome.done):  # 장부가 비었다 — 바뀐 것이 없다(R5)
        # 잠금은 첫 쓰기부터 쥐고 있다. 늦은 되돌리기만 파일이 아직 이 실행의 것인지 본다(N2 · N17)
        _restore(plan, written, _plain_write(), verify=True)
        # 되돌리지 못한 파일이 있으면 「아무것도 안 바뀌었다」고 하지 않는다(M6)
        if plan.unrestored or plan.left_changed:
            raise SetupFailed(
                f"{lines}\n{_left(plan)}; the administrator step itself changed nothing"
            )
        raise SetupFailed(f"{lines}\nnothing was changed — {_left(plan)}")
    raise SetupFailed(
        f"{lines}\nwhat was done above stays done; the files were kept — fix the cause, then "
        "run the same command again with --force all (and --reuse-data-dir once the server has "
        "run): the administrator step skips what is already in place"
    )


def _check_free(args: argparse.Namespace, plan: Plan) -> None:
    forced = set(args.force or ())
    if "all" in forced:
        forced |= {"config", "service"}
    free = _left_replaceable(plan)
    blocked = [
        f for f in plan.files if f.path.exists() and f.kind not in forced and f.path not in free
    ]
    if blocked:
        raise SetupFailed(
            "; ".join(f"{f.path} exists — pass --force {f.kind} to replace it" for f in blocked)
            + " (nothing was written)"
        )


def _refuse_same_destination(plan: Plan, world: World) -> None:
    """쓸 파일 둘이 같은 파일이면 쓰기 전에 거절한다(H13) — `--config` 와 `--service-file` 이 같은
    경로면 나중에 쓴 XML 이 설정을 덮고, 부팅 작업은 XML 을 설정으로 읽는다. 심볼릭 링크는 풀고,
    대소문자를 가리지 않는 플랫폼(Windows · macOS)은 접어서 견준다."""
    fold = core.folds_case(world.platform)
    seen: dict[str, Planned] = {}
    for f in plan.files:
        key = core.place_key(real_path(f.path), fold_case=fold)
        other = seen.get(key)
        if other is not None and other.kind != f.kind:
            raise SetupUsage(
                f"the {other.kind} file and the {f.kind} file are the same file ({f.path}) — "
                f"give each its own path (nothing was written)"
            )
        seen[key] = f


def _refuse_symlinked_pair_config(plan: Plan) -> None:
    """`--pair` 의 설정 경로가 심볼릭 링크면 교환 전에 거절한다(P5 G6). `write_synced` 의
    `os.replace` 는 링크를 일반 파일로 바꾸고, 링크 대상(dotfiles)에는 옛 설정 · 옛 토큰이 남는다.
    대상에 대신 쓰지 않는다 — 대상을 고르는 것은 사람이고, `--config <대상>` 이면 그 파일을
    원자적으로 바꾸고 링크는 새 설정을 가리킨다. 대상이 없는 링크도 같다."""
    for f in plan.files:
        if f.synced and f.path.is_symlink():
            target = os.path.realpath(f.path)
            raise SetupFailed(
                f"{f.path} is a symbolic link to {target} — setup --pair would replace the link "
                f"with a plain file and leave the old token in {target}; pass --config {target} "
                "(or remove the link) — nothing was written"
            )


def _plain_write() -> Callable[[Path, bytes, int], None]:
    """짝짓기가 아닌 파일을 쓰는 함수. Windows 의 `os.open` 은 모드를 보지 않고 폴더의 접근 목록을
    물려주므로, 사람이 곧 토큰을 넣을 `worker.toml` 도 비공개 길로 쓴다."""
    if winapi.IS_WINDOWS:
        return write_synced
    from remote_ci_monitor import cli

    return cli.write_private


def _restore(
    plan: Plan,
    done: list[tuple[Planned, bytes | None, int]],
    plain: Callable[[Path, bytes, int], None],
    *,
    verify: bool = False,
) -> None:
    """쓴 파일을 되돌린다 — 새로 만든 파일은 지우고 덮은 파일은 옛 내용과 권한으로 돌린다.
    되돌리지 못한 파일은 삼키지 않고 `plan.unrestored` 에 남긴다(P3 v1-6). `verify` 면(승인을
    기다린 뒤의 늦은 되돌리기) 지금 내용이 이 실행이 쓴 것(sha256)과 같은 파일만 되돌린다 — 그 사이
    다른 setup 이 쓴 파일은 두고 까닭과 함께 `plan.left_changed` 에 남긴다(R5 · N17). 쓰다 멈춘
    보통의 되돌리기는 확인 없이 되돌린다."""
    for written, old, mode in reversed(done):
        try:
            why = _not_ours(written) if verify else None
            if why is not None:
                plan.left_changed.append(written.path)
                plan.left_why[written.path] = why
                continue
            if old is None:
                written.path.unlink(missing_ok=True)
            else:
                plain(written.path, old, mode)
        except OSError:
            plan.unrestored.append(written.path)


def _not_ours(written: Planned) -> str | None:
    """파일이 아직 이 실행이 쓴 내용이 아니면 그 까닭 — `missing` · `changed` · 읽지 못한 까닭.
    이 실행의 것이면 None 이다. 읽지 못한 것을 다른 setup 이 바꿨다고 말하지 않는다(N17)."""
    try:
        now = written.path.read_bytes()
    except FileNotFoundError:
        return "missing"
    except OSError as e:
        return f"unreadable: {e.strerror or e}"
    if hashlib.sha256(now).digest() == hashlib.sha256(written.data).digest():
        return None
    return "changed"


def _write(plan: Plan) -> list[tuple[Planned, bytes | None, int]]:
    """모두 쓰거나 아무것도 쓰지 않는다. 중간에 실패하면 이미 쓴 파일을 되돌린다 — 새로 만든
    파일은 지우고 덮은 파일은 옛 내용과 권한으로 돌린다(TR7). 쓴 것의 목록을 돌려준다 —
    승격된 단계가 아무것도 바꾸지 못하면 부른 쪽이 `_restore` 로 되돌린다."""
    plain = _plain_write()
    done: list[tuple[Planned, bytes | None, int]] = []
    current: Planned | None = None
    try:
        for current in plan.files:
            old = current.path.read_bytes() if current.path.is_file() else None
            mode = current.path.stat().st_mode & 0o777 if old is not None else current.mode
            write = write_synced if current.synced else plain
            if current.synced and current.exclusive:
                write = _write_synced_new
            write(current.path, current.data, current.mode)
            done.append((current, old, mode))
    except BaseException as e:
        # Ctrl-C 도 되돌린다 — 반쪽 설정을 남기지 않는다
        _restore(plan, done, plain)
        if not isinstance(e, OSError):
            raise
        where = current.path if current is not None else "?"
        raise SetupFailed(f"cannot write {where}: {e.strerror or e} — {_left(plan)}") from e
    return done


def _write_synced_windows(path: Path, data: bytes, *, exclusive: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not exclusive:
        winfiles.write_private(path, data)
        return
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.new")
    winfiles.write_private(tmp, data)
    try:
        _link_new(tmp, path)
    finally:
        with contextlib.suppress(OSError):  # 비공개 임시 이름 하나가 남을 뿐이다
            tmp.unlink()


def write_synced(path: Path, data: bytes, mode: int, *, exclusive: bool = False) -> None:
    """`--pair` 의 설정 쓰기(§4.6 ⑤): 임시 파일을 `O_CREAT | O_EXCL` 로 `mode` 로 만들고, 쓰고,
    `fsync` 한 뒤 이름을 바꾼다 — 느슨한 umask 에서도 비밀이 든 파일에 넓은 권한의 순간이 없고,
    반쯤 쓴 파일이 그 자리에 남지 않는다.

    `exclusive` 면(`--knock`, `--force config` 없음) 이름 바꾸기 대신 하드 링크를 만든다. 링크는
    그 자리에 무엇이든(링크 포함) 있으면 `EEXIST` 로 실패하는 원자적 「없을 때만 만들기」다 —
    검사와 쓰기 사이에 생긴 파일을 덮지 않는다(P5 1라운드 GAP 1). 하드 링크를 못 만드는 파일
    시스템이면 있는지 보고 바꾼다(그때만 좁은 틈이 남는다).

    Windows 에서는 `mode` 대신 비공개 ACL 이다(`winfiles`) — 소유자 · SYSTEM · 관리자만 읽는다."""
    if winapi.IS_WINDOWS:
        _write_synced_windows(path, data, exclusive=exclusive)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)  # umask 가 깎은 비트를 되돌린다
        if exclusive:
            _link_new(tmp, path)
            try:
                tmp.unlink()
            except OSError:
                pass  # 새 설정은 이미 제자리다. 0600 임시 이름 하나가 남을 뿐이다
        else:
            os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


#: 하드 링크를 지원하지 않는 파일 시스템의 errno(FAT · 일부 네트워크 드라이브)
_NO_HARD_LINKS = frozenset(
    getattr(errno, n) for n in ("EPERM", "ENOTSUP", "EOPNOTSUPP", "ENOSYS") if hasattr(errno, n)
)


def _link_new(tmp: Path, path: Path) -> None:
    """`tmp` 를 `path` 로 — `path` 가 없을 때만. 있으면 `FileExistsError`."""
    try:
        os.link(tmp, path)  # mutcheck: knock-write-replaces-a-new-file
    except FileExistsError:
        raise
    except OSError as e:
        if e.errno not in _NO_HARD_LINKS:
            raise
        if os.path.lexists(path):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(path)) from e
        os.replace(tmp, path)


def _write_synced_new(path: Path, data: bytes, mode: int) -> None:
    write_synced(path, data, mode, exclusive=True)


def _left(plan: Plan) -> str:
    """되돌린 뒤 디스크에 남은 것."""
    parts = []
    if plan.unrestored:
        parts.append("could not restore " + ", ".join(str(p) for p in plan.unrestored))
    for path in plan.left_changed:
        why = plan.left_why.get(path, "changed")
        if why == "missing":
            parts.append(f"{path} is gone, so there was nothing to put back")
        elif why.startswith("unreadable"):
            detail = why.partition(": ")[2]
            parts.append(
                f"{path} could not be read to check that it is still the one this setup wrote "
                f"({detail}), so it was left as it is"
            )
        else:
            parts.append(f"{path} was changed since this setup wrote it, so it was left as it is")
    return "; ".join(parts) or "nothing was written"


# ── 마지막: 서버 없이 도는 진단 ──────────────────────────────────────────────


def _config_row(plan: Plan) -> dict[str, Any]:
    from remote_ci_monitor import doctor
    from remote_ci_monitor.config import (
        ConfigError,
        load_client_config,
        load_server_config,
        load_worker_config,
    )

    try:
        if plan.role in core.SERVER_ROLES:
            load_server_config(plan.config, environ={}, check_tools=False)
        elif plan.role == dc.ROLE_WORKER:
            load_worker_config(plan.config, environ={})
        else:
            load_client_config(plan.config, environ={})
    except ConfigError as e:
        return doctor.requirement("config", "fail", str(e), "this role")
    return doctor.requirement("config", "ok", f"{plan.config} reads", "this role")


def advice(plan: Plan, world: World) -> list[str]:
    """rcm 자신의 요구 · 호스트 사실 · 설정 파일 검증 — 서버에 묻지 않고 DB 도 열지 않는다. 조언
    일 뿐 종료 코드에 들지 않는다(§4.1 「마지막」)."""
    from remote_ci_monitor import doctor

    facts = world.host_facts()
    platform = {
        "platform": world.platform,
        "package_manager": facts.get("package_manager"),
        "root": bool(facts.get("root")),
    }
    rows = [
        doctor.python_requirement(
            doctor.python_version(),
            hasattr(tarfile, "data_filter"),
            who="the Python that ran rcm setup",
            **platform,
        )
    ]
    if plan.role in core.SERVER_ROLES:
        rows.append(doctor.sqlite_requirement())
        sf = None
        if plan.service is not None:
            try:
                user_home = str(Path.home()) if plan.manager == core.SYSTEMD else None
                sf = doctor.read_service_file(plan.service, user_home=user_home)
            except doctor.ServiceFileUnreadable:
                sf = None
        rows.append(doctor.fd_requirement(sf))
    rows.append(_config_row(plan))
    host = " · ".join(
        str(facts[k]) for k in ("os", "os_release", "arch", "package_manager") if facts.get(k)
    )
    lines = [f"  host: {host or '—'}"]
    for r in rows:
        mark = dc.REQ_MARK.get(r["state"], r["state"])
        hint = f" — {r['install']}" if r.get("install") else ""
        lines.append(f"  {mark:<4} {r['name']}: {r['detail']}{hint}")
    return lines


def _boot_task_state(plan: Plan) -> str:
    """승격된 단계가 읽어서 확인한 서버 작업의 상태 — `running` · `start-requested` ·
    `registered`. 요약이 말하지 않으면 등록만 확인된 것으로 친다(H10)."""
    outcome = plan.boot.outcome if plan.boot is not None else None
    tasks = outcome.tasks if outcome is not None else {}
    return tasks.get(plan.label or "", "unreported")


def _boot_task_line(plan: Plan) -> str:
    """부팅 작업의 상태를 읽은 만큼만 말한다 — 「돈다」는 `Running` 으로 읽었을 때만(H10)."""
    state = _boot_task_state(plan)
    who = "as this account, with no password and no administrator rights"
    if state == "running":
        return (
            "the boot task is registered and started — the server runs now and at every boot, "
            f"{who}.\n"
        )
    if state == "start-requested":
        return (
            "the boot task is registered and was asked to start, but it was not seen running yet "
            f"(not confirmed) — it runs at every boot, {who}; check the status below.\n"
        )
    if state == "unreported":  # 승격된 쪽이 작업 상태를 말하지 않았다 — 등록만 됐다고도 하지 않는다
        return (
            "the boot task was handled by the administrator step, but it did not report the "
            f"task's state — check it with the lines below; it runs at every boot, {who}.\n"
        )
    return (
        "the boot task is registered but it was not started now — the server starts at the next "
        f"boot, {who}; start it with the line below.\n"
    )


def _task_report(plan: Plan, err: TextIO) -> None:
    """부팅 작업을 등록하고 다루는 줄 — 사람이 친다(setup 은 아무것도 등록하지 않는다)."""
    assert plan.service is not None
    task = core.task_lines(plan.label or "", plan.service)
    if plan.boot is not None:  # 서버 역할: 승격된 단계가 등록하고 시작했다
        err.write(_boot_task_line(plan))
        err.write("later, in an administrator PowerShell window:\n")
        err.write(f"  status:  {task['status']}\n")
        err.write(f"  stop:    {task['end']}   (running jobs are killed)\n")
        err.write(f"  start:   {task['start']}\n")
        err.write(f"  log:     {plan.log}\n")
        return
    err.write("next — register the boot task yourself (setup registers nothing).\n")
    err.write("type this line in an administrator PowerShell window:\n")
    err.write(f"  {task['register']}\n")
    err.write(
        "  (check that file first: UserId is your SID (whoami /user), S4U, LeastPrivilege, Command "
        "is the pythonw.exe next to this Python — whoever can write the file, this Python or its "
        "checkout decides what is registered and run)\n"
    )
    err.write(
        "  (the worker starts at once and at every boot, as this account, with no password and "
        "no administrator rights)\n"
    )
    err.write("later, in the same kind of window:\n")
    err.write(f"  status:  {task['status']}\n")
    err.write(f"  stop:    {task['end']}   (running jobs are killed)\n")
    err.write(f"  start:   {task['start']}\n")
    err.write("  restart: the stop line, then the start line\n")
    err.write(f"  log:     {plan.log}\n")
    if plan.replacing:
        err.write("to replace the task already registered, in this order:\n")
        for name in ("end", "delete", "register"):
            err.write(f"  {task[name]}\n")


def _report(plan: Plan, world: World) -> None:
    out, err = world.stdout, world.stderr
    if not world.report:  # 설치 프로그램이 등록 · 안내를 맡는다 — 경고와 짝지은 줄만 남긴다
        for w in plan.warnings:
            err.write(f"warning: {w}\n")
        if plan.pair is not None:
            err.write(f"{plan.pair.problem or _paired_line(plan.pair)}\n")
        err.flush()
        return
    for f in plan.files:
        out.write(f"{f.path}\n")
    out.flush()
    for w in plan.warnings:
        err.write(f"warning: {w}\n")
    if plan.boot is not None and plan.boot.outcome is not None:
        err.write("the administrator step (one prompt) did:\n")
        for line in plan.boot.outcome.lines:
            err.write(f"  {line}\n")
    job = plan.pair
    if job is not None:
        if job.problem is not None:  # ⑥ 주소 확인 실패 — 파일은 남았다
            err.write(f"{job.problem}\n")
        else:
            err.write(f"{_paired_line(job)}\n")
        # 주소 확인이 실패해도 설정은 이미 바뀌었다 — 도는 워커는 옛(폐기됐을 수 있는) 토큰을
        # 쥐고 있으므로 재시작 줄은 그 실패와 상관없이 나온다(P5 G2)
        if job.replaced and job.kind == "worker":  # mutcheck: setup-restart-line-only-on-success
            err.write(f"{PAIR_RESTART}\n")
    # 워커는 토큰을 넣은 뒤에 시작한다 — 토큰 없이 시작한 워커는 거절당하며 재시작을 되풀이한다
    # (P5 B-E9). 코디네이터의 토큰은 서버가 돈 뒤에 만든다
    token_first = plan.role == dc.ROLE_WORKER
    if plan.tokens and token_first:
        _tokens(plan, err)
    if plan.service is not None and plan.installed is not None and plan.manager is not None:
        err.write("next — install and start the service yourself (setup registers nothing):\n")
        if plan.manager == core.SYSTEMD:
            # 헤드리스 머신에는 로그인 세션이 없어 user manager 도 없다 — 시작 명령보다 먼저다
            # (P5 B-E5)
            err.write(f"  {LINGER_LINE}\n")
        for line in core.install_commands(
            plan.manager,
            staged=plan.service,
            installed=plan.installed,
            label=plan.label or "",
            log=plan.log or plan.service,
            worker=plan.role == dc.ROLE_WORKER,
        ):
            err.write(f"  {line}\n")
        err.write(
            "  (cp -n keeps a file already there; the start command runs only when the "
            "installed file is the one setup wrote)\n"
        )
        if plan.replacing:
            err.write("to replace the service already installed or loaded, in this order:\n")
            for line in core.replace_commands(
                plan.manager,
                staged=plan.service,
                installed=plan.installed,
                label=plan.label or "",
                worker=plan.role == dc.ROLE_WORKER,
            ):
                err.write(f"  {line}\n")
    if plan.service is not None and plan.manager == core.TASK:
        _task_report(plan, err)
    if plan.tokens and not token_first:
        _tokens(plan, err)
    err.write("advice — checks that need no server (they do not change the exit code):\n")
    for line in advice(plan, world):
        err.write(f"{line}\n")
    removal = core.remove_line(
        plan.manager,
        installed=plan.installed,
        label=plan.label,
        files=[f.path for f in plan.files],
        staged=plan.service,
        preloaded=plan.preloaded,
    )
    windows = world.platform == "win32"
    if windows:
        lines = core.task_remove_lines(plan.label, plan.service, [f.path for f in plan.files])
        if plan.boot is not None and plan.port:
            # 규칙을 이름으로 지우지 않는다 — 기록이 말하는 rcm 의 것만 지우는 것은 이 명령이다
            who = core.rcm_invocation(plan.rcm, windows=True)
            lines.insert(2, f"{who} setup --revert-network")
        removal = "\n  ".join(["to remove, in this order:", *lines])
    if plan.manager is not None and plan.installed is not None and plan.service is not None:
        err.write(f"{core.REMOVE_NOTE}\n")
    err.write(f"{removal}\n")
    doctor = core.doctor_command(
        plan.role,
        rcm=plan.rcm,
        config=plan.doctor_config,
        service_file=plan.doctor_service,
        windows=windows,
    )
    start = "register the task" if plan.manager == core.TASK else "start the service"
    if job is not None and plan.role == dc.ROLE_CLIENT:
        err.write(f"then: run `{doctor}`\n")  # 토큰은 이미 파일에 있다
    elif job is not None:
        err.write(f"then: {start}, then run `{doctor}`\n")  # TR13 개정(R13)
    elif plan.role == dc.ROLE_CLIENT:
        err.write(f"then: add your token and run `{doctor}`\n")
    elif token_first:
        err.write(f"then: put the worker token in, {start}, and run `{doctor}`\n")
    elif plan.boot is not None:
        err.write(f"then: add a token and run `{doctor}`\n")  # 서버는 이미 떠 있다
    else:
        err.write(f"then: start the service, add a token, and run `{doctor}`\n")
    err.flush()


def _tokens(plan: Plan, err: TextIO) -> None:
    if plan.role in core.SERVER_ROLES:
        err.write("tokens — once the server runs, with the same build as the service:\n")
    else:
        err.write("token:\n")
    for line in plan.tokens:
        err.write(f"  {line}\n")


# ── 진입점 ───────────────────────────────────────────────────────────────────


def _say(world: World, line: str) -> None:
    """경계의 한 줄. 이 줄을 쓰다 또 터지면(닫힌 파이프) 조용히 넘어간다 — 종료 코드가 남는다."""
    try:
        world.stderr.write(f"{line}\n")
        world.stderr.flush()
    except (OSError, ValueError):
        pass


def _after(plan: Plan | None, written: bool) -> str:
    """경계에서 멈췄을 때 디스크에 남은 것."""
    if plan is None:
        return "nothing was written"
    if not written:
        return _left(plan) + _issued_tail(plan)
    return "these files were written: " + ", ".join(str(f.path) for f in plan.files)


def _issued_tail(plan: Plan | None) -> str:
    """교환이 토큰을 발급했는데 설정을 쓰지 못한 채 멈췄으면 폐기할 이름을 댄다."""
    job = plan.pair if plan is not None else None
    if job is None or job.written:
        return ""
    if job.issued is None:
        # 교환을 보낸 뒤 답을 받기 전에 멈췄다 — 이름을 모르므로 목록을 보라고 한다
        return f"; {PAIR_MAY_BE_ISSUED}" if job.unanswered else ""
    return f"; {_unsaved(job.issued.name)}"


def _one_line(e: BaseException) -> str:
    """예외 하나를 한 줄로 — 이름과 첫 줄(제어 문자를 걷어 낸 것)."""
    first = dc.clean_text((str(e).splitlines() or [""])[0], 200)
    return f"{type(e).__name__}: {first}" if first else type(e).__name__


def _revert_network(args: argparse.Namespace, world: World) -> int:
    """`rcm setup --revert-network`(M17 §4.5, WM126 · WM178) — setup 이 방화벽 · 망 범주에 한 일을
    되돌린다. 이미 승격된 창이면 여기서 하고, 아니면 UAC 를 한 번 띄운다. 무엇을 되돌릴지는 승격된
    쪽이 `%ProgramData%\\rcm\\installed.json` 으로 정한다 — 여기서는 「되돌려라」 만 보낸다. 끝나면
    표시(`revert-wanted`)를 지운다."""
    if world.platform != "win32":
        _say(world, "rcm: --revert-network is for Windows — there is nothing to revert here")
        return EXIT_USAGE
    plain = build_parser().parse_args(["--revert-network"])
    other = sorted(
        "--" + dest.replace("_", "-")
        for dest, value in vars(args).items()
        if dest != "revert_network" and value != getattr(plain, dest, value)
    )
    if other:
        _say(
            world,
            f"rcm: --revert-network takes no other option ({', '.join(other)}) — it only undoes "
            "what setup changed",
        )
        return EXIT_USAGE
    request = elevated.Request(run_id=secrets.token_hex(16), user_sid="", mode="revert")
    try:
        outcome = world.run_here(request) if world.is_elevated() else world.elevate(request)
    except KeyboardInterrupt:
        _say(world, "\nrcm: interrupted — the administrator step may have finished")
        return EXIT_INTERRUPTED
    for line in outcome.lines:
        _say(world, line)
    if outcome.code == 0 and outcome.unwritten:  # 요약이 없으면 되돌렸는지 읽어 확인하지 못했다
        _say(
            world,
            "rcm: the revert ran, but its summary could not be written — the mark was kept; "
            "run `rcm setup --revert-network` again to see where it stands",
        )
        return EXIT_FAILED
    if outcome.code == 0:
        try:  # 되돌린 일을 먼저 기록한다 — 표시를 지운 뒤에 못 적으면 표시가 되살아난다(D3r)
            record_reverted()  # mutcheck: win-revert-network-leaves-no-record
        except OSError as e:
            _say(
                world,
                f"rcm: the revert is done, but it could not be recorded ({_one_line(e)}) — the "
                "mark was kept; run `rcm setup --revert-network` again once the state folder "
                "can be written",
            )
            # mutcheck: win-revert-record-failure-ignored
            return EXIT_FAILED
        try:
            world.clear_revert()
        except OSError as e:  # 표시가 남으면 다음 setup 이 또 되돌리려 한다(M12)
            _say(
                world,
                f"rcm: the revert is done, but its mark could not be deleted ({_one_line(e)}) — "
                f"delete {_revert_mark_text()} yourself",
            )
            return EXIT_FAILED
        return EXIT_OK
    return EXIT_FAILED


def _apply_ssh_key(args: argparse.Namespace, world: World) -> int:
    """`rcm setup --apply-ssh-key`(M17 §4.4 RE2 · WM167 · WM178) — 관리자 계정의 SSH 키는 승격해야
    고치므로, 승격된 단계에 「메인에서 지금 키를 받아 관리자 키 파일의 rcm 줄을 바꿔라」 하나만
    맡긴다. 확인 화면(지문 · 메인 · 계정)과 기록한 계정 검사는 승격된 쪽이 한다. 되면 표시
    (`ssh-admin-wanted`)를 지운다. 이미 승격된 창이면 여기서 하고 아니면 UAC 를 한 번 띄운다."""
    if world.platform != "win32":
        _say(world, "rcm: --apply-ssh-key is for Windows — SSH keys of other systems need no step")
        return EXIT_USAGE
    plain = build_parser().parse_args(["--apply-ssh-key"])
    given = sorted(
        "--" + dest.replace("_", "-")
        for dest, value in vars(args).items()
        if dest != "apply_ssh_key" and value != getattr(plain, dest, value)
    )
    if given:
        _say(world, f"rcm: --apply-ssh-key takes no other option ({', '.join(given)})")
        return EXIT_USAGE
    config = world.worker_config()
    if config is None:
        _say(world, "rcm: there is no worker configuration for this account; nothing to apply")
        return EXIT_FAILED
    spec = elevated.AdminKeySpec(action="fetch", config=str(config))
    request = elevated.Request(
        run_id=secrets.token_hex(16), user_sid="", mode="key", admin_key=spec
    )
    try:
        outcome = world.run_here(request) if world.is_elevated() else world.elevate(request)
    except KeyboardInterrupt:
        _say(world, "\nrcm: interrupted — the administrator step may have finished")
        return EXIT_INTERRUPTED
    for line in outcome.lines:
        _say(world, line)
    if outcome.code != 0:  # mutcheck: win-apply-key-clears-mark-on-failure
        return EXIT_FAILED
    if any("administrators' key file" in line for line in outcome.lines):
        try:  # 승격된 단계는 워커 상태를 쓰지 않는다 — 새 지문은 여기서 적는다(Codex MED 2)
            world.commit_admin_pending(config)
        except (OSError, ValueError) as e:
            _say(world, f"rcm: the worker's ssh state was not updated ({_one_line(e)})")
    try:  # 키가 들어간 것이 확인된 뒤에만 표시를 지운다
        world.clear_admin_wanted()
    except OSError as e:
        _say(
            world,
            f"rcm: the key is in place, but the mark ssh-admin-wanted could not be deleted "
            f"({_one_line(e)}) — delete it yourself",
        )
        return EXIT_FAILED
    return EXIT_OK


def _prepare(args: argparse.Namespace, world: World) -> int:
    """`rcm setup --prepare main|worker`(M17 PR8 D1) — 메인 교체에 Windows 가 낄 때 교체가 승인을
    받지 않도록 승격된 단계가 미리 대기 작업(`--standby`)을 등록하고 서버 포트의 방화벽 규칙을
    만든다. 설정도 서비스 파일도 쓰지 않는다. 이미 승격된 창이면 여기서 하고, 아니면 UAC 를 한 번
    띄운다."""
    which = args.prepare
    if world.platform != "win32":
        _say(world, "rcm: --prepare is for Windows — a handover there needs it, not here")
        return EXIT_USAGE
    plain = build_parser().parse_args(["--prepare", which])
    kept = ("prepare", "port", "config", "yes")
    extra = sorted(
        "--" + dest.replace("_", "-")
        for dest, value in vars(args).items()
        if dest not in kept and value != getattr(plain, dest, value)
    )
    if extra:
        _say(
            world,
            f"rcm: --prepare takes no other option than --port, --config and --yes "
            f"({', '.join(extra)}) — nothing was done",
        )
        return EXIT_USAGE
    main = which == "main"
    if args.port is not None and (not main or not 1 <= args.port <= 65535):
        _say(world, "rcm: --port is for `--prepare main` and must be 1-65535 — nothing was done")
        return EXIT_USAGE
    name = "server.toml" if main else "worker.toml"
    try:
        config = Path(args.config) if args.config else paths.config_dir(name=name) / name
        user, pythonw = world.task_user(), world.pythonw()
    except (OSError, paths.Moving) as e:
        _say(world, f"rcm: cannot tell where to prepare ({_one_line(e)}) — nothing was done")
        return EXIT_FAILED
    if pythonw is None:
        _say(world, "rcm: there is no pythonw.exe next to this Python — nothing was done")
        return EXIT_FAILED
    request = elevated.Request(
        run_id=secrets.token_hex(16),
        user_sid=user,
        prepare=(
            _prepared_spec("server" if main else "worker", config, user=user, pythonw=pythonw),
        ),
        port=(args.port or _default_port()) if main else None,
    )
    why = elevated.problem(request)
    if why is not None:
        _say(world, f"rcm: cannot ask for the administrator step: {why} — nothing was done")
        return EXIT_FAILED
    from remote_ci_monitor import config_lock

    try:
        # 승인을 기다리는 동안도 설정 잠금을 쥔다 — 서버 설치와 같다(R7). 이미 쥐고 있으면 기다리지
        # 않고 거절한다
        # mutcheck: win-prepare-skips-the-config-lock
        with config_lock.hold(
            config,
            say=lambda line: _say(world, f"rcm: {line}"),
            required=True,
            stop=lambda: True,
        ):
            outcome = world.run_here(request) if world.is_elevated() else world.elevate(request)
    except config_lock.Interrupted:
        _say(
            world,
            f"rcm: another setup is running: it holds the lock of {config} — wait for it to "
            "finish, then run the command again (nothing was done)",
        )
        return EXIT_FAILED
    except config_lock.CannotLock as e:
        _say(world, f"rcm: {e} — nothing was done")
        return EXIT_FAILED
    except KeyboardInterrupt:
        _say(world, "\nrcm: interrupted — the administrator step may have finished")
        return EXIT_INTERRUPTED
    for line in outcome.lines:
        _say(world, line)
    if outcome.code != 0:
        return EXIT_FAILED
    what = "the server task and the firewall rules" if main else "the worker task"
    _say(world, f"rcm: prepared {what} — a coordinator handover needs no administrator now")
    return EXIT_OK


def run(args: argparse.Namespace, world: World, _redo: _Redo | None = None) -> int:
    """setup 의 맨 바깥 경계. 예상 못 한 예외도 traceback 이 아니라 한 줄이고, 그 한 줄은 디스크에
    남은 것을 말한다(P3 v2-3 · v2-11).

    종료 코드는 파일을 썼는지로 정한다(§4.1 「설정을 썼으면 0」). 쓰기 전 · 쓰는 중의 예외는
    종료 1, Ctrl-C 는 130 이다. 다 쓴 뒤 보고(`_report`)에서 난 예외와 Ctrl-C 는 종료 0 에 그 한
    줄을 붙인다(P3 2 · 3라운드).

    `--pair`(M5t-c §4.6)는 ⓪ scrypt → ① 쓸 파일 → ② 코드 형식 → ③ 교환 → ④ 응답 검사 →
    ⑤ 쓰기 → ⑥ 주소 확인 순서다. ⑥ 이 통과하지 못하면 파일은 둔 채 종료 1 이다.

    `--knock`(M5w §4.5)은 ⓪ scrypt → ① 쓸 파일(있으면 종료 2) → ①′ 기기 비밀 · 코드 → ② 표시 →
    ③ 알림(LAN 모드) → ④ 신청 → ⑤ ready 검증(kind 가 다르면 ① 다시 · 풀 검사) → ⑥ claim · 응답
    검사 → 쓰기 → 주소 확인이다. 쓰기부터는 `--pair` 와 같은 함수다.

    묻지 않고 메인이 되는 실행은 계획 · 서비스 조회 · 포트 조회를 모두 마친 뒤 쓰기 바로 앞에서
    한 번 더 찾는다(M9 §4.1 8). 그 사이에 메인이 보였으면 쓰지 않고 `_Redo` 로 M8 의 길을 다시
    탄다 — 메인이 되었다는 말은 쓴 뒤에만 한다."""
    if getattr(args, "revert_network", False):
        return _revert_network(args, world)
    if getattr(args, "apply_ssh_key", False):
        return _apply_ssh_key(args, world)
    if getattr(args, "prepare", None):
        return _prepare(args, world)
    plan: Plan | None = None
    chosen: Chosen | None = None
    original = args
    auto = False
    try:
        args, chosen = _find_first(args, world, _redo)  # 역할도 서버도 없으면 먼저 찾는다
    except SetupUsage as e:
        _say(world, f"rcm: {e}")
        return EXIT_USAGE
    except SetupFailed as e:  # `--pair` 의 이미 있는 파일 검사 — 교환 전의 거절과 같다
        _say(world, f"rcm: {e}")
        return EXIT_FAILED
    except KeyboardInterrupt:
        _say(world, "\nrcm: interrupted — nothing was written")
        return EXIT_INTERRUPTED
    except Exception as e:  # noqa: BLE001 — 찾기 · 고르기에서 난 예상 못 한 예외(쓴 것이 없다)
        _say(
            world,
            f"rcm: setup stopped on an unexpected error ({_one_line(e)}) — nothing was written",
        )
        return EXIT_FAILED
    knocking = bool(getattr(args, "knock", False))
    # ⓪ 맨 앞: 코드를 묻기(`--knock` 이면 만들기) 전에, 파일 검사보다도 먼저(F69 · M5w LF82)
    pairing = bool(getattr(args, "pair", False)) or knocking
    if pairing and not cpair.scrypt_available():  # mutcheck: setup-scrypt-missing-crashes
        _say(world, f"rcm: {PAIR_NO_SCRYPT}")
        return EXIT_USAGE
    try:
        plan = _plan(args, world, chosen)
        _refuse_same_destination(plan, world)  # mutcheck: setup-two-files-one-destination
        _refuse_symlinked_pair_config(plan)  # mutcheck: setup-pair-writes-over-a-link
        if knocking:
            _knock_check_free(args, plan)  # ① 알리기 · 신청 전에(LF81, 종료 2)
            plan = _knock(plan, args, world)  # ①′ ~ ⑥
        else:
            _check_free(args, plan)  # ① 교환 전에 — 있는 파일은 `--force` 없이 거절
        if plan.pair is not None and not knocking:
            plan.pair.replaced = plan.config.exists()
            _pair_exchange(plan, world)  # ② ③ ④
        with _config_held(plan, world):  # 쓰기 직전부터 쓰기가 끝날 때까지(§13 4 행)
            _check_production(args, plan, world)  # 쓰기 직전에 한 번 더(결정 352)
            if knocking:
                _knock_nothing_appeared(args, plan)  # claim 뒤에 생긴 파일(P5 1라운드 GAP 1)
            else:
                _check_free(args, plan)  # 잠금 안에서 본 파일 — 잠금을 쥔 뒤의 것이다
            auto = bool(getattr(args, "auto_main", False))
            auto = auto or bool(getattr(args, "installer_auto", False))  # 설치기가 고른 첫 메인
            if auto:
                _recheck_before_write(world)  # 쓰기 바로 앞 — 메인이 보이면 `_Redo`
                _check_free(args, plan)  # 그 찾기 동안 다른 실행이 파일을 만들었으면 덮지 않는다
            written = _write(plan)  # ⑤
            if plan.pair is not None:
                plan.pair.written = True
            if world.on_written is not None:
                world.on_written(plan)
            if plan.boot is not None:  # UAC 한 번 — 잠금을 쥔 채로 되돌릴지 정할 때까지(N2)
                _apply_boot(plan, world, written)
            elif plan.role == dc.ROLE_WORKER and world.platform == "win32":
                # 승격 없이 워커 설정을 새로 썼다 — 떠났다는 표시를 거둔다(M-c). 승격이 있는 길은
                # `_apply_boot` 가 같은 일을 한다
                _clear_left_mark(plan)  # mutcheck: win-plain-worker-setup-keeps-the-left-mark
    except _Redo as again:
        # 설치기가 자동으로 고른 첫 메인 — 다시 계획하지 않고 쓰지 않은 채 멈춘다
        if getattr(original, "installer_auto", False):
            _say(
                world,
                "rcm: another coordinator appeared or the network state changed while the "
                "installer prepared this computer; nothing was written. Run the installer again",
            )
            return EXIT_FAILED
        return run(original, world, again)
    except SetupUsage as e:
        _say(world, f"rcm: {e}")
        return EXIT_USAGE
    except SetupFailed as e:
        _say(world, f"rcm: {e}{_issued_tail(plan)}")
        return EXIT_FAILED
    except KeyboardInterrupt as e:
        if isinstance(e, _KnockInterrupted):
            plan = e.plan  # mutcheck: knock-interrupt-forgets-the-replan
        _say(world, f"\nrcm: interrupted — {_after(plan, False)}")
        return EXIT_INTERRUPTED
    except Exception as e:  # noqa: BLE001 — setup 의 맨 바깥 경계
        _say(
            world,
            f"rcm: setup stopped on an unexpected error ({_one_line(e)}) — {_after(plan, False)}",
        )
        return EXIT_FAILED
    done = EXIT_OK
    if plan.pair is not None:
        try:
            plan.pair.problem = _address_check(plan, world)  # ⑥
        except KeyboardInterrupt:
            plan.pair.problem = f"saved {plan.config}, but the address check was interrupted"
        except Exception as e:  # noqa: BLE001 — 파일은 이미 썼다
            plan.pair.problem = f"saved {plan.config}, but the address check failed: {_one_line(e)}"
        if plan.pair.problem is not None:
            done = EXIT_FAILED
    try:
        if auto:
            _announce_main(world, plan)  # 쓴 뒤에만 — 여기서의 Ctrl-C 는 파일을 쓴 뒤의 것이다
        _report(plan, world)
    except KeyboardInterrupt:  # 파일은 이미 다 썼다 — 설정을 썼으면 0 이다(P3 3라운드 v2-2)
        _say(world, f"\nrcm: files written; report interrupted — {_after(plan, True)}")
        return done
    except Exception as e:  # noqa: BLE001 — 파일은 이미 다 썼다
        _say(world, f"rcm: files written; the report failed: {_one_line(e)}")
        return done
    return done


#: 인자 없는 `rcm` 이 설정 없는 터미널에서 묻는 말(결정 240)
FIRST_RUN_QUESTION = "No rcm config on this machine yet. Set it up now?"


def first_run(world: World | None = None, environ: Mapping[str, str] | None = None) -> int | None:
    """인자 없는 `rcm`(결정 240, §4.1 「첫 실행」). stdin 과 stderr 가 모두 TTY 이고 역할을 읽어 낼
    설정이 하나도 없을 때만 설정을 시작할지 묻는다. 예면 대화형 setup 을 돌려 그 종료 코드를
    돌려준다. None 이면 지금처럼 사용법 오류(종료 2)로 간다 — 물을 사람이 없을 때, 설정이 있을
    때(환경변수만 쓰는 클라이언트 · 워커 포함), `$RCM_CONFIG` 가 없는 파일을 가리킬 때, 아니오나
    답이 없을 때다.

    설정은 새로 찾지 않고 `existing_roles`(doctor 와 같은 `infer_roles` → `find_server_config` ·
    `find_client_config` · `user_config_dir()/worker.toml`)로 본다. TTY 가 아니면 설정 파일도 읽지
    않는다."""
    world = World() if world is None else world
    environ = os.environ if environ is None else environ
    if not world.interactive():
        return None
    try:
        roles = existing_roles(environ)
    except SetupUsage as e:
        world.stderr.write(f"rcm: {e}\n")
        return None
    if roles:
        return None
    ask = _Ask(world)
    try:
        wanted = ask.yes_no(FIRST_RUN_QUESTION, True)
    except SetupUsage:
        return None
    except KeyboardInterrupt:
        world.stderr.write("\nrcm: interrupted\n")
        return EXIT_INTERRUPTED
    if not wanted:
        return None
    return run(build_parser().parse_args([]), world)


def cmd_setup(args: argparse.Namespace) -> int:
    """`rcm setup` — 진짜 바깥 세계로 돈다."""
    return run(args, World())


def main(argv: list[str] | None = None) -> int:
    return cmd_setup(build_parser().parse_args(argv))
