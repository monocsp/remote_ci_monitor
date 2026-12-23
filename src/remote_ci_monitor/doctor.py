"""`rcm doctor` — 이 머신이 무엇을 빌드하고 시험할 수 있는지, 무엇을 더 깔아야 하는지(M5t-a 결정
246 · 247, docs/m5t-workplan.md §4.5).

재는 쪽이다. 판정과 출력 모양은 `core/doctor.py` 에 있다.

- **측정 환경.** 셸의 환경이 아니라 깨끗한 서비스 환경에서 잰다: `env -i` 에 서비스 관리자의
  기본 변수와 서비스 파일의 환경 변수만. 셸의 `JAVA_HOME` 이 새지 않는다.
- **서버.** 워커는 `/api/health` · `/api/whoami` · `/worker/spec` 을, coordinator 계열은 로컬
  `server.toml` 의 bind · port 로 `/api/health` · `/api/machines` 를 GET 으로만 읽는다. DB 는 열지
  않고 서버에는 읽기 요청만 보낸다 — 등록도 능력 보고도 없다(조언일 뿐이다, 위임 결정 E2).
- **mDNS 로 찾은 서버**에는 사람이 확인하기 전에 어떤 요청도 보내지 않는다. 비TTY 면 종료 3.
  M5t-c `auto` 표(§4.3): 짝짓지 않은 `auto` 워커 · 토큰을 가진 클라이언트는 찾지 않고 문제다
  (A5 · A7). 짝지은 설정은 묻지 않고 hello 로 서버를 확인한 뒤에만 토큰 요청을 보낸다(A6 · A9 ·
  A10). 묻는 길(결정 246)은 토큰 없는 클라이언트(A8)에만 남는다.
- **출력**에는 홈 경로 · 프리셋 env 값 · 서비스 파일의 환경 변수 값이 없다.
"""

from __future__ import annotations

import contextlib
import errno
import json
import math
import os
import plistlib
import re
import shlex
import sqlite3
import subprocess
import sys
import tarfile
import xml.parsers.expat
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from remote_ci_monitor import __version__, hostsample, paths, runner, winapi, winproc
from remote_ci_monitor.core import capability as capcore
from remote_ci_monitor.core import doctor as dc
from remote_ci_monitor.core import jobenv, winrules, wintools
from remote_ci_monitor.core import setup as setup_core

#: 플랫폼 — 시험이 바꿔 끼운다(Local Network 안내 · 설치 문구 · 서비스 관리자)
PLATFORM = sys.platform
MIN_PYTHON = (3, 11, 4)
MIN_GIT_TOKEN_FILE = (2, 31)
#: `git --version` 의 시한(초) — 시험이 줄인다
GIT_VERSION_TIMEOUT = 10.0
#: 시한을 넘긴 프로브의 트리를 끝낸 뒤 거두기를 기다리는 초(Windows)
REAP_TIMEOUT = 3.0
MIN_SQLITE = (3, 24, 0)
FD_WANTED = 4096
#: 표준 라벨의 설치 자리(launchd · systemd 사용자 유닛)
LAUNCH_AGENTS_GLOB = "com.remote-ci-monitor.*.plist"
SYSTEMD_GLOB = "rcm-*.service"
#: 시스템 자리 — 서비스 관리자가 root 로 읽는다. 문서의 Linux 서버 설치는 `examples/systemd/
#: rcm-server.service` 를 `/etc/systemd/system/` 에 넣는다(`User=rcm`). 시험이 바꿔 끼운다
SYSTEM_UNIT_DIR = Path("/etc/systemd/system")
LAUNCH_DAEMONS_DIR = Path("/Library/LaunchDaemons")
#: 서비스의 환경을 바꾸지만 rcm 이 따라가지 않는 systemd 줄(P3 2라운드 MED). `EnvironmentFile=` 의
#: 값은 `Environment=` 를 덮으므로 PATH 도 모른다
SYSTEMD_UNFOLLOWED = ("EnvironmentFile", "PassEnvironment", "UnsetEnvironment")
#: 라벨(plist 의 `Label` · 파일 이름)이 이 이름으로 끝나면 rcm 의 서비스처럼 보인다
#: (`com.remote-ci-monitor.worker` · `rcm-server.service`)
RCM_LABEL_ROLES = ("worker", "server")
#: launchd 는 `WorkingDirectory` 가 없으면 `/` 에서 띄운다(launchd.plist(5) WorkingDirectory)
LAUNCHD_DEFAULT_WORKDIR = "/"
#: 역할마다 서비스 파일이 띄워야 하는 `rcm` 하위 명령 — 후보를 이것으로 거른다(6-B-V2)
ROLE_COMMANDS = {
    dc.ROLE_WORKER: "worker",
    dc.ROLE_COORDINATOR: "serve",
    dc.ROLE_COORDINATOR_WORKER: "serve",
}
REQUEST_TIMEOUT = 10.0
WORKER_TOKEN_HINT = "a worker token is needed (rcm token add NAME --worker on the server)"
CLIENT_TOKEN_HINT = "a client token is needed (rcm token add NAME on the server)"
DISCOVER_SECONDS = 1.5

#: rcm 자신의 의존성에 한한 OS 별 일반 설치 안내(결정 246 · Q7). 프리셋 도구의 안내는 `[[tools]]`
INSTALL: dict[str, dict[str, str]] = {
    "python": {
        "darwin": "brew install python@3.13",
        "apt-get": "sudo apt-get install python3.12 python3.12-venv",
        "dnf": "sudo dnf install python3.12",
        "pacman": "sudo pacman -S python",
        "any": "install Python 3.12 or newer (https://www.python.org/downloads/)",
    },
    "git": {
        "darwin": "xcode-select --install",
        "apt-get": "sudo apt-get install git",
        "dnf": "sudo dnf install git",
        "pacman": "sudo pacman -S git",
        "any": "install git with the system's package manager",
    },
}


#: Windows 의 같은 안내. `[[tools]]` 의 OS 이름에는 windows 가 없고(결정 470) `INSTALL` 의 키는
#: 설치 관리자 목록과 같아야 하므로 따로 둔다
WINDOWS_INSTALL = {
    "python": "winget install --id Python.Python.3.12",
    "git": "winget install --id Git.Git",
}
#: 레지스트리에서 PATH 를 읽는 두 자리 — 로그인 없이 뜬 작업이 받는 값이다(§4.8)
_SYSTEM_ENVIRONMENT = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
_USER_ENVIRONMENT = "Environment"


class DoctorUsage(Exception):
    """사용법 오류 — 종료 2."""


class ConfigUnknown(Exception):
    """서비스가 어느 설정으로 도는지 모른다 — 사용법 오류가 아니라 「판정 못 함」(종료 3)이다.
    서비스 파일을 못 읽었거나, 그 파일이 가리키는 설정을 doctor 가 못 읽었다(P3 4라운드 HIGH)."""


class ServiceFileUnreadable(Exception):
    """서비스 파일을 읽지 못했다 — 사용법 오류가 아니라 「판정 못 함」(종료 3)이다. `reason` 에는
    파일의 값이 들지 않는다(TD55)."""

    def __init__(self, path: Path, reason: str):
        super().__init__(f"{path.name}: {reason}")
        self.path, self.reason = path, reason


def is_tty() -> bool:
    """사람에게 물어도 되나 — stdin 과 stderr 가 모두 TTY 일 때만(결정 240 과 같은 조건)."""
    return sys.stdin.isatty() and sys.stderr.isatty()


def ask(question: str) -> bool:
    sys.stderr.write(f"{question} [y/N] ")
    sys.stderr.flush()
    return sys.stdin.readline().strip().lower() in ("y", "yes")


def choose(paths: list[Path], home: str) -> Path | None:
    sys.stderr.write("several service files match:\n")
    for i, p in enumerate(paths, 1):
        sys.stderr.write(f"  {i}) {dc.mask_home(str(p), home)}\n")
    sys.stderr.write("which one? ")
    sys.stderr.flush()
    answer = sys.stdin.readline().strip()
    if answer.isdigit() and 1 <= int(answer) <= len(paths):
        return paths[int(answer) - 1]
    return None


def lookup_user(name: str) -> tuple[str, str, str] | None:
    """(이름, 홈, 셸) — 시스템 서비스가 도는 사용자(`User=` · `UserName`). 이 머신이 모르는
    사용자면 None. 숫자는 uid 다. 시험이 바꿔 끼운다."""
    import pwd

    try:
        pw = pwd.getpwuid(int(name)) if name.isdigit() else pwd.getpwnam(name)
    except (KeyError, ValueError, OverflowError):
        return None
    return pw.pw_name, pw.pw_dir, pw.pw_shell


def registry_paths() -> tuple[str | None, str | None]:
    """레지스트리의 (시스템 `Path`, 사용자 `Path`). 못 읽은 것은 None 이다. 사용자 `Path` 는 없는
    계정이 있으므로 값이 없으면 빈 글자다. 시험이 바꿔 끼운다."""
    if sys.platform != "win32":
        return None, None
    import winreg

    def read(root: int, key: str, absent: str | None) -> str | None:
        try:
            with winreg.OpenKey(root, key) as handle:
                value, kind = winreg.QueryValueEx(handle, "Path")
        except FileNotFoundError:
            return absent
        except OSError:
            return None
        if not isinstance(value, str):
            return None
        if kind != winreg.REG_EXPAND_SZ:
            return value
        try:
            return winreg.ExpandEnvironmentStrings(value)
        except OSError:
            return None

    return (
        read(winreg.HKEY_LOCAL_MACHINE, _SYSTEM_ENVIRONMENT, None),
        read(winreg.HKEY_CURRENT_USER, _USER_ENVIRONMENT, ""),
    )


def join_paths(*paths: str, sep: str = os.pathsep) -> str:
    """PATH 여럿을 잇는다. 빈 항목은 「현재 폴더」로 읽히므로 버리고 항목을 감싼 따옴표는 뗀다."""
    parts = (part.strip().strip('"') for path in paths for part in path.split(sep))
    return sep.join(part for part in parts if part)


def os_name(platform: str) -> str:
    """`[[tools]] install` 의 OS 키로 찾을 이름. Windows 는 `windows` 키를 먼저 읽고 그 줄이
    없을 때만 `any` 를 읽는다(`hint_for` 가 `any` 로 넘어간다 — M17 결정 775 가 M5y 결정 470 을
    넓혔다)."""
    if platform == "win32":
        return "windows"  # mutcheck: win-doctor-linux-hint
    return "darwin" if platform.startswith("darwin") else "linux"


def python_version() -> tuple[int, ...]:
    return tuple(sys.version_info[:3])


# ── rcm 자신의 요구 ──────────────────────────────────────────────────────────


def install_hint(what: str, *, platform: str, package_manager: str | None, root: bool) -> str:
    """rcm 자신의 의존성 설치 문구. root 면 sudo 를 뺀다(컨테이너, TD7)."""
    if platform == "win32":
        return WINDOWS_INSTALL[what]
    table = INSTALL[what]
    if platform.startswith("darwin"):
        text = table["darwin"]
    else:
        text = table.get(package_manager or "", table["any"])
    return dc.without_sudo(text) if root else text


def requirement(
    name: str, state: str, detail: str, needed_for: str, install: str = ""
) -> dict[str, Any]:
    return {
        "name": name,
        "state": state,
        "detail": detail,
        "needed_for": needed_for,
        "install": install,
    }


#: `pairing` 요구 행(M5t-c §4.6 · F68 · F69) — 짝짓기 코드 키의 scrypt 는 OpenSSL 1.1+ 로 빌드한
#: 파이썬에만 있다. 없어도 종료 코드는 그대로다(수동 토큰은 된다)
PAIRING_NEEDED_FOR = "rcm pair and rcm setup --pair"
NO_SCRYPT = (
    "this Python has no hashlib.scrypt — rcm pair (on the coordinator) and rcm setup --pair cannot"
    " run with it; rcm token add still works"
)


def pairing_requirement() -> dict[str, Any]:
    """doctor 를 실행한 파이썬의 `hashlib.scrypt`. 서비스의 파이썬은 재지 않는다 — 코디네이터의
    `POST /pair` 501 이 알려 준다(§4.6)."""
    from remote_ci_monitor.core import pairing as cpair

    if cpair.scrypt_available():  # mutcheck: scrypt-missing-not-reported
        return requirement("pairing", "ok", "hashlib.scrypt", PAIRING_NEEDED_FOR)
    return requirement("pairing", "warn", NO_SCRYPT, PAIRING_NEEDED_FOR)


#: `ssh` 행(M10 §4.12) — 두 역할 모두 `rcm_requirements` 의 항목이다. 최상위 키는 그대로다
SSH_NEEDED_FOR = "ssh to workers"
#: 메인의 Include 를 쓸 수 없어 `rcm-<기기>` 별칭을 사용자 config 에서 못 쓰는 상태
SSH_INCLUDE_BROKEN = ("home_mismatch", "unsafe_ssh_path")


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def ssh_main_requirement(cfg: Any) -> dict[str, Any]:
    """메인의 `ssh` 행 — 켜짐 · 꺼짐, 기기 수, Include 상태, `alias_taken` 수. 읽기만 하고
    기기에 닿지 않는다(결정 404). Include 를 쓸 수 없으면 `warn`, 그 밖은 `info` 다."""
    if not getattr(cfg.server, "device_ssh", True):
        return requirement("ssh", "info", "off ([server] device_ssh = false)", SSH_NEEDED_FOR)
    doc = _read_json(Path(cfg.data_dir) / "ssh" / "state.json") or {}
    devices = doc.get("devices") if isinstance(doc.get("devices"), dict) else {}
    include = str(doc.get("include") or "ok")
    taken = sum(
        1 for d in devices.values() if isinstance(d, dict) and d.get("why") == "alias_taken"
    )
    detail = f"on — {len(devices)} device(s), include {include}, alias_taken {taken}"
    state = "warn" if include in SSH_INCLUDE_BROKEN else "info"
    if state == "warn":
        detail += " — the rcm-<device> names are not added to this account's ~/.ssh/config"
    return requirement("ssh", state, detail, SSH_NEEDED_FOR)


#: 관리자 키 줄의 만료가 이 안으로 다가오면 doctor 가 먼저 말한다(WM168)
ADMIN_KEY_WARN = timedelta(days=7)
WINDOWS_INSTALLER = "run the Windows installer again"
ADMIN_WANTED = "ssh-admin-wanted"  # ssh_offer · leave_ssh_flag 와 같은 이름이다
SSH_HINTS = {
    "admin_keys_need_elevation": (
        " — this account is an administrator, so its key lives in a file only an elevated process "
        f"can change; {WINDOWS_INSTALLER} to change it, or run in an administrator window: "
        "rcm setup --apply-ssh-key"
    ),
    "keys_file_shared": (
        " — other accounts can write to this account's .ssh\\authorized_keys, so sshd ignores it; "
        "limit its write access to you, SYSTEM and Administrators and rcm tries again within "
        "the hour"
    ),
}


def read_installed(*, windows: bool | None = None) -> dict[str, Any]:
    """`%ProgramData%\\rcm\\installed.json`(승격된 단계가 쓰고 사용자도 읽는다, M17 §4.5). 파일을
    파일 경로와 읽기는 `installed` 모듈이 한다. 믿어도 되는지는 여기서 보지 않는다 — 그 판정은
    `ssh_offer.default_installed_problem` 이 따로 한다. Windows 가 아니거나 읽을 수 없으면 빈
    사전이다."""
    if not (winapi.IS_WINDOWS if windows is None else windows):
        return {}
    from remote_ci_monitor import installed

    return installed.read(check=False)


def _admin_key_expiry(installed: Mapping[str, Any]) -> datetime | None:
    ssh = installed.get("ssh")
    key = ssh.get("admin_key") if isinstance(ssh, dict) else None
    text = key.get("expires_at") if isinstance(key, dict) else None
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def _admin_key_fingerprint(installed: Mapping[str, Any]) -> str | None:
    ssh = installed.get("ssh")
    key = ssh.get("admin_key") if isinstance(ssh, dict) else None
    text = key.get("fingerprint") if isinstance(key, dict) else None
    return text if isinstance(text, str) and text else None


def _admin_key_note(installed: Mapping[str, Any], now: datetime, fingerprint: Any) -> str:
    """관리자 키 줄의 만료 7일 전부터 · 만료 뒤에 붙는 말(WM168). 줄은 승격해야 바꿀 수 있다.
    이 워커가 받은 키(`fingerprint`)의 줄일 때만 말한다 — 다른 키의 기록은 이 행의 일이 아니다."""
    if not fingerprint or _admin_key_fingerprint(installed) != fingerprint:
        return ""
    expires = _admin_key_expiry(installed)
    if expires is None:
        return ""
    if now >= expires:
        return f" — the administrator key has expired, so SSH is closed; {WINDOWS_INSTALLER}"
    if expires - now <= ADMIN_KEY_WARN:
        return (
            f" — the administrator key expires {expires:%Y-%m-%d}; "
            f"{WINDOWS_INSTALLER} to put in a new one"
        )
    return ""


def _admin_wanted() -> bool:
    try:
        return (paths.state_dir() / ADMIN_WANTED).exists()
    except (OSError, paths.Moving):
        return False


def ssh_worker_requirement(
    cfg: Any,
    *,
    windows: bool | None = None,
    installed: Mapping[str, Any] | None = None,
    now: datetime | None = None,
    admin_wanted: bool | None = None,
) -> dict[str, Any]:
    """서브의 `ssh` 행 — 확인한 만큼만 말한다: 이 컴퓨터의 sshd 가 그 키를 받는다는 것까지다.
    메인에서 이 컴퓨터에 닿는지는 재지 않는다(결정 404 · 618). Windows(`windows`)면 sshd 를
    설치하는 쪽과 관리자 키 줄의 만료도 말한다. 설치 기록 · 표시 · 시계는 시험이 넣는다."""
    on_windows = winapi.IS_WINDOWS if windows is None else windows
    when = now or datetime.now(UTC)
    record = (read_installed(windows=on_windows) if installed is None else installed) or {}

    def note(fingerprint: Any) -> str:
        return _admin_key_note(record, when, fingerprint) if on_windows else ""

    if not getattr(cfg, "pair_secret", ""):
        until = _admin_key_expiry(record) if on_windows else None
        if until is not None and (_admin_wanted() if admin_wanted is None else admin_wanted):
            return requirement(
                "ssh",
                "info",
                "left — the rcm key line in administrators_authorized_keys is removed the next "
                "time the installer runs elevated; until then it closes by itself "
                f"({until:%Y-%m-%d})",
                SSH_NEEDED_FOR,
            )
        return requirement("ssh", "info", "—", SSH_NEEDED_FOR)
    doc = _read_json(Path(cfg.data_path) / "ssh" / "state.json")
    if doc is None:
        return requirement("ssh", "info", "not prepared (not offered yet)", SSH_NEEDED_FOR)
    if doc.get("state") == "prepared":
        user = doc.get("user") or "this account"
        detail = (
            f"ok — this computer's sshd accepts {redact_server(cfg)}'s key (checked here on "
            f"127.0.0.1:{doc.get('port')} as {user}), key valid until {doc.get('expires_at')}; "
            f"whether {redact_server(cfg)} can reach this computer is not checked"
        )
        return requirement("ssh", "info", detail, SSH_NEEDED_FOR)
    if doc.get("state") == "admin_pending":
        detail = (
            "waiting — rcm has the main computer's key, but it is not in the administrators key "
            f"file yet; {WINDOWS_INSTALLER} to put it in"
        )
        return requirement("ssh", "info", detail + note(doc.get("fingerprint")), SSH_NEEDED_FOR)
    if doc.get("state") == "admin_installed":
        # 설치기의 기록이 말하는 것이다 — 이 워커가 확인한 것이 아니므로 `ok` 로 시작하지 않는다
        detail = (
            "info — per the installer's record (installed.json) the administrator key file holds "
            f"rcm's key, valid until {doc.get('expires_at')}; whether {redact_server(cfg)} can "
            "reach this computer is not checked"
        )
        if doc.get("why"):  # 이 컴퓨터 안의 확인이 어긋났다 — 줄이 살아 있어 메인에는 알리지 않았다
            detail += (
                f" — a check here failed ({doc['why']}); the main computer was not told because "
                "the key is still valid"
            )
        return requirement("ssh", "info", detail + note(doc.get("fingerprint")), SSH_NEEDED_FOR)
    why = doc.get("why") or "unknown"
    if why == "windows":  # 1.0.x 의 옛 낱말 — 지금은 sshd 가 없다는 같은 말이다
        why = "sshd_off"
    detail = f"not prepared ({why})"
    if why == "sshd_off":
        detail += (
            f" — {WINDOWS_INSTALLER} to install and turn it on "
            "(asks for administrator approval once)"
            if on_windows
            else " — run the install line again to turn it on "
            "(asks for the administrator password once)"
        )
    if on_windows:
        detail += SSH_HINTS.get(why, "")
    if why == "admin_keys_need_elevation":  # 메인이 버린 키라 지문은 `last_fingerprint` 에만 있다
        detail += note(doc.get("last_fingerprint"))
    return requirement("ssh", "info", detail, SSH_NEEDED_FOR)


def redact_server(cfg: Any) -> str:
    """주소에서 사용자 정보를 뺀 서버 이름."""
    text = str(getattr(cfg, "server", "") or "the main computer")
    return re.sub(r"//[^/@]*@", "//", text)


#: hello 판정 → (`pairing.server_identity`, `pairing.reason`) — 값 집합은 상태 파일과 같다(§4.3)
HELLO_STATE = {
    "ok": ("verified", None),
    "mismatch": ("failing", "hello_bad_mac"),
    "refused_address": ("failing", "hello_wrong_address"),
    "unavailable": ("unknown", "hello_no_answer"),
    "other": ("unknown", "hello_unrecognized"),
}


#: `python` 행이 잰 Python — doctor 를 실행한 것이다(P6 GAP X-python)
DOCTOR_PYTHON = "the Python that ran rcm doctor"
SERVICE_PYTHON = "the Python the service runs"
#: 서비스의 Python 을 재는 시한(초)
SERVICE_PYTHON_TIMEOUT = 10.0
_PYTHON_PROBE = "import sys, tarfile; print(*sys.version_info[:3], hasattr(tarfile, 'data_filter'))"
#: pip 이 긴 경로 · 빈칸 경로의 콘솔 스크립트에 쓰는 sh 트램펄린의 둘째 줄 — 작은따옴표 셋, `exec`,
#: 작은따옴표 하나 뒤에 Python 경로가 온다. 빈칸이 든 경로는 큰따옴표로 감싸 있으니 나머지를 sh
#: 처럼 낱말로 나눠 읽는다. 빈칸에서 자르면 `…/Application Support/…` 가 `…/Application` 이 된다
#: (2026-12-01 VM 설치 시험, pipx 1.19.2)
_TRAMPOLINE = re.compile(r"^'{3}exec' (.*)$")


def python_requirement(
    version: tuple[int, ...],
    has_filter: bool,
    *,
    platform: str,
    package_manager: str | None,
    root: bool = False,
    name: str = "python",
    who: str = DOCTOR_PYTHON,
) -> dict[str, Any]:
    """Python 3.11.4+ 와 `tarfile.data_filter`(산출물 · 트리를 안전하게 푼다). 미달이면 FAIL. 어느
    Python 을 잰 것인지(`who`)를 적는다(P6 GAP X-python)."""
    shown = ".".join(str(x) for x in version[:3])
    ok = tuple(version[:3]) >= MIN_PYTHON and has_filter
    if ok:
        return requirement(name, "ok", f"{shown} · tarfile data filter ({who})", "every role")
    detail = f"{shown} ({who}) — rcm needs Python 3.11.4+ with the tarfile data filter; use 3.12+"
    hint = install_hint("python", platform=platform, package_manager=package_manager, root=root)
    return requirement(name, "fail", detail, "every role", hint)


def service_interpreter(program: str | None, path: str | None) -> str | None:
    """서비스가 rcm 을 띄우는 Python — 실행 파일이 Python 이면 그것, rcm 콘솔 스크립트면 그 `#!`
    줄(pip 의 sh 트램펄린 포함)의 Python. 어느 Python 인지 모르면 None 이다(다른지도 모른다)."""
    if not program:
        return None
    base = os.path.basename(program)
    if base.startswith("python"):
        candidate = program
    elif base == "rcm" and os.path.isabs(program):
        try:
            with open(program, "rb") as fh:
                head = fh.read(4096).decode("utf-8", "replace").splitlines()
        except OSError:
            return None
        words = head[0][2:].split() if head and head[0].startswith("#!") else []
        if not words:
            return None
        if os.path.basename(words[0]) == "sh":
            m = _TRAMPOLINE.match(head[1]) if len(head) > 1 else None
            try:
                exec_words = shlex.split(m.group(1)) if m is not None else []
            except ValueError:  # 닫히지 않은 따옴표 — sh 도 못 돌린다
                return None
            if not exec_words:
                return None
            candidate = exec_words[0]
        elif os.path.basename(words[0]) == "env" and len(words) > 1:
            candidate = words[1]
        else:
            candidate = words[0]
    else:
        return None
    if os.path.isabs(candidate):
        return candidate
    import shutil

    return shutil.which(candidate, path=path) if path is not None else None


def _run_in_tree(
    argv: list[str], *, env: Mapping[str, str], timeout: float
) -> subprocess.CompletedProcess[str]:
    """Windows 에서 `gitops._run_process` 의 자리 — 시한을 넘기면 손자까지 트리를 끝낸다(§4.2)."""
    tree = winproc.spawn(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(env),
        creationflags=winapi.CREATE_NO_WINDOW,
    )
    try:
        out, err = tree.proc.communicate(timeout=timeout)
    except BaseException:
        tree.terminate()  # mutcheck: win-doctor-probe-timeout-kills-leader-only
        with contextlib.suppress(subprocess.TimeoutExpired, OSError, ValueError):
            tree.proc.communicate(timeout=REAP_TIMEOUT)
        raise
    finally:
        tree.close()
    return subprocess.CompletedProcess(argv, tree.proc.returncode, out, err)


def _run_probe(
    argv: list[str], *, env: Mapping[str, str], timeout: float
) -> subprocess.CompletedProcess[str]:
    """명령 하나를 자기 그룹(Windows 는 트리)에서 돌린다. 시한을 넘기면 손자까지 거둔다."""
    if winapi.IS_WINDOWS:
        return _run_in_tree(argv, env=env, timeout=timeout)
    from remote_ci_monitor.gitops import _run_process

    return _run_process(
        argv,
        capture_output=True,
        text=True,
        errors="replace",  # mutcheck: doctor-probe-decode-strict
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        env=dict(env),
        start_new_session=True,
    )


def measure_python(python: str, env: Mapping[str, str]) -> tuple[tuple[int, ...], bool] | None:
    """그 Python 의 (버전, data filter 유무). 실행하지 못하거나 답을 못 읽으면 None(모름)."""
    try:
        proc = _run_probe([python, "-c", _PYTHON_PROBE], env=env, timeout=SERVICE_PYTHON_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    parts = (proc.stdout or "").split()
    if proc.returncode != 0 or len(parts) != 4 or not all(p.isdigit() for p in parts[:3]):
        return None
    return tuple(int(p) for p in parts[:3]), parts[3] == "True"


def _git_version(git: str, env: Mapping[str, str]) -> tuple[int, int] | None:
    """서비스 환경으로 돈다 — 셸의 환경(`GIT_EXEC_PATH` 같은 것)이 다른 답을 주지 않게. 자기
    프로세스 그룹에서 돌고 시한을 넘기면 그룹째 거둔다 — 감싼 git 의 손자가 doctor 뒤에 남지
    않게(P6 GAP E2)."""
    try:
        proc = _run_probe([git, "--version"], env=env, timeout=GIT_VERSION_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"(\d+)\.(\d+)", proc.stdout or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def git_requirement(
    env: Mapping[str, str],
    *,
    token_file: bool,
    platform: str,
    package_manager: str | None,
    root: bool,
) -> dict[str, Any]:
    """`[[repos]]` 나 `git_ref` 를 쓰면 git 이 필수, `token_file` 을 쓰면 2.31 이상."""
    path = env.get("PATH", "")
    git = runner.find_tool("git", path)
    needed = "[[repos]] and git_ref presets"
    hint = install_hint("git", platform=platform, package_manager=package_manager, root=root)
    if git is None:
        note = runner.missing_note("git", env) or "missing"
        return requirement("git", "fail", f"{note} on the service PATH", needed, hint)
    if token_file:
        version = _git_version(git, env)
        if version is None:
            # 버전을 읽지 못한 것은 「낮다」가 아니다 — 모름이다(P3 3라운드)
            detail = "cannot read its version — token_file needs git 2.31+"
            return requirement("git", "unknown", detail, needed)
        if version < MIN_GIT_TOKEN_FILE:
            shown = ".".join(map(str, version))
            return requirement("git", "fail", f"{shown} — token_file needs git 2.31+", needed, hint)
    return requirement("git", "ok", "on the service PATH", needed)


def sampler_requirement(env: Mapping[str, str], platform: str) -> dict[str, Any]:
    """호스트 샘플러가 부르는 명령(`hostsample` 의 상수). 없으면 부하 표본과 게이트가 null 이다."""
    if platform == "win32":  # 명령이 아니라 Windows API 로 잰다(§4.7)
        detail = "uses the Windows API, no commands"
        return requirement("host sampler", "ok", detail, "host load and admission")
    if platform.startswith("darwin"):
        names = [
            hostsample.MAC_VM_STAT[0],
            hostsample.MAC_MEMSIZE[0],
            hostsample.MAC_TOP[0],
            hostsample.MAC_PS[0],
            hostsample.MAC_IOREG[0],
        ]
    else:
        names = [hostsample.LINUX_PS[0]]
    lost = runner.missing_tools(tuple(names), env, cwd="/")
    if not lost:
        return requirement("host sampler", "ok", " · ".join(names), "host load and admission")
    detail = f"{', '.join(lost)} not on the service PATH (it needs /usr/sbin)"
    return requirement("host sampler", "warn", detail, "host load and admission")


#: Windows 서버 작업 행의 이름(M17 §4.6)
SERVER_TASK_ROW = "server task"
SERVER_TASK_NEEDED = "the server starting at logon"


#: 작업 스케줄러가 돌 수 있는 작업에 쓰는 상태(`Disabled` 는 앞에서 따로 본다)
_KNOWN_TASK_STATES = ("Ready", "Running", "Queued")


def _same_path(a: str, b: str) -> bool:
    import ntpath

    return ntpath.normcase(ntpath.normpath(a)) == ntpath.normcase(ntpath.normpath(b))


def server_task_requirement(
    label: str,
    raw: bytes | OSError | None,
    state: str | None,
    *,
    staged_argv: list[str] | None,
    rcm_python: Callable[[str], bool],
    config: str | None = None,
) -> dict[str, Any]:
    """등록된 서버 작업(Windows)을 읽은 행. `raw` 는 작업 XML — 없으면 None, 못 읽었으면 그 오류다.
    가정하지 않고 읽은 것만 말한다: 없음 · 꺼짐 · 다른 파이썬 · 다른 명령은 경고, 못 읽음은 모름.
    `staged_argv` 는 setup 이 쓴 작업 파일의 명령(있으면 등록된 것과 견준다). `config` 는 지금
    보는 서버의 설정 파일이다 — 알면 작업이 그 설정을 가리키는지 본다."""
    if isinstance(raw, OSError):
        detail = f"cannot read the registered task {label}: {type(raw).__name__}"
        return requirement(SERVER_TASK_ROW, "unknown", detail, SERVER_TASK_NEEDED)
    if raw is None:
        return requirement(
            SERVER_TASK_ROW,
            "warn",
            f"the task {label} is not registered — the server does not start when you log on",
            SERVER_TASK_NEEDED,
            "run rcm setup for this config (it asks for administrator permission once)",
        )
    try:
        facts = setup_core.task_facts(raw)
    except ValueError:
        return requirement(
            SERVER_TASK_ROW,
            "warn",
            f"the registered task {label} cannot be read as a task rcm wrote",
            SERVER_TASK_NEEDED,
            "run rcm setup for this config again",
        )
    settings = dict(facts.settings)
    if settings.get("Enabled") == "false" or state == "Disabled" or not facts.triggers:
        return requirement(
            SERVER_TASK_ROW,
            "warn",
            f"the task {label} is disabled — the server does not start when you log on",
            SERVER_TASK_NEEDED,
            "enable it in Task Scheduler, or run rcm setup for this config again",
        )
    words = facts.arguments
    keeper = setup_core.keeper_line(words)
    # 글자 하나도 다른 줄은 지킴이의 줄이 아니다 — `serve` 가 어딘가에 든다고 서버 작업이 아니다
    # (R17)
    if keeper is None or keeper.role != "serve":  # mutcheck: win-doctor-loose-keeper-line
        return requirement(
            SERVER_TASK_ROW,
            "warn",
            f"the task {label} does not start the server",  # mutcheck: win-doctor-prints-foreign-args  # noqa: E501
            SERVER_TASK_NEEDED,
            "run rcm setup for this config again",
        )
    elsewhere = config is not None and not _same_path(keeper.config, config)
    if elsewhere:  # mutcheck: win-doctor-ignores-the-checked-config
        return requirement(
            SERVER_TASK_ROW,
            "warn",
            f"the task {label} starts the server with another config than this one",
            SERVER_TASK_NEEDED,
            "run rcm setup for this config again",
        )
    if not rcm_python(facts.command):
        return requirement(
            SERVER_TASK_ROW,
            "warn",
            f"the task {label} starts a program that is not rcm's Python",
            SERVER_TASK_NEEDED,
            "run rcm setup for this config again",
        )
    if staged_argv is not None and [facts.command, *words] != staged_argv:
        return requirement(
            SERVER_TASK_ROW,
            "warn",
            f"the registered task {label} differs from the task file rcm setup wrote "
            "(another Python or another config)",
            SERVER_TASK_NEEDED,
            "run rcm setup for this config again",
        )
    if state is None:  # mutcheck: win-doctor-unreadable-state-is-ok
        return requirement(
            SERVER_TASK_ROW,
            "unknown",
            f"the task {label} is registered but its state cannot be read",
            SERVER_TASK_NEEDED,
        )
    if state not in _KNOWN_TASK_STATES:  # mutcheck: win-doctor-unknown-state-is-ok
        return requirement(
            SERVER_TASK_ROW,
            "unknown",
            f"the task {label} is registered but its state ({state or 'empty'}) is not "
            "one rcm knows",
            SERVER_TASK_NEEDED,
        )
    return requirement(
        SERVER_TASK_ROW, "ok", f"{label} is registered ({state})", SERVER_TASK_NEEDED
    )


def revert_requirement(marked: bool) -> dict[str, Any] | None:
    """`revert-wanted` 표시가 있는 Windows 컴퓨터(은퇴한 옛 메인)의 행. 규칙과 망 범주는 그대로이고
    되돌리는 명령은 승격이 필요하다(WM99) — 「되돌렸다」고 말하지 않는다. 표시가 없으면 None."""
    if not marked:
        return None
    return requirement(
        "network",
        "warn",
        " ".join(setup_core.network_unchanged_lines(marked=True)[:1]),
        "undoing what rcm set up in the firewall and the network category",
        setup_core.REVERT_NETWORK_COMMAND,
    )


def local_network_requirement() -> dict[str, Any]:
    """macOS 15+ 의 Local Network 권한 — rcm 은 판정할 수 없다. 안내만 한다(TD50)."""
    return requirement(
        "local network",
        "info",
        "macOS asks once for Local Network permission when the service first talks on the "
        "network; rcm cannot check it (docs/operating.md)",
        'advertising and server = "auto"',
    )


# ── 워커 구현(M5u PR7 · 결정 362 · 374) ─────────────────────────────────────

#: `rcm worker --check` 와 `rcm doctor --role worker` 의 구현 행 이름
IMPL_ROW = "worker impl"
#: 구현 행이 「무엇에 필요한가」 칸에 적는 것
IMPL_NEEDED_FOR = "rcm worker"
#: 브라우저로 받은 파일에 macOS 가 붙이는 격리 속성(결정 366)
QUARANTINE = "com.apple.quarantine"
#: 구현을 고르는 env — 파일을 이긴다(§4.3). 행이 그 이름을 말해야 파일만 고친 사람이 안다
IMPL_ENV = "RCM_WORKER_IMPLEMENTATION"
BINARY_ENV = "RCM_WORKER_RUST_BINARY"
_TARGET_ARCH = {"arm64": "aarch64", "x86_64": "x86_64"}
_TARGET_OS = {"darwin": "apple-darwin", "linux": "unknown-linux-gnu"}


def rust_target(arch: str, platform: str | None = None) -> str:
    """Rust target 이름 — `arm64` 의 macOS 면 `aarch64-apple-darwin`. 모르는 조합은
    `<arch>-<os>` 다. `platform` 을 안 주면 `PLATFORM` 이다."""
    platform = platform or PLATFORM
    os_name = next((v for k, v in _TARGET_OS.items() if platform.startswith(k)), platform)
    return f"{_TARGET_ARCH.get(arch, arch)}-{os_name}"


def quarantined(path: Path) -> bool | None:
    """`com.apple.quarantine` 확장 속성이 붙었나. macOS 밖이면 해당이 없어 거짓이다 — 표준
    라이브러리의 `os.getxattr` 는 macOS 에 없어 libc 의 `getxattr` 를 부른다. 시험이 바꿔 끼우는
    `PLATFORM` 이 아니라 이 프로세스가 도는 OS 로 고른다 — libc 의 함수 꼴이 OS 마다 다르다.

    속성이 없으면(ENOATTR) 거짓, 파일이 없으면(ENOENT) 붙을 곳이 없어 거짓이다. libc 를 못
    부르거나 다른 오류(EPERM · ENOTSUP · EACCES …)면 모른다 — None 이고 부르는 쪽이 warn 으로
    말한다(P6 G5)."""
    if sys.platform != "darwin":
        return False
    import ctypes
    import ctypes.util

    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        getxattr = libc.getxattr
    except (OSError, AttributeError):
        return None
    getxattr.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_uint32,
        ctypes.c_int,
    ]
    getxattr.restype = ctypes.c_ssize_t
    if getxattr(os.fsencode(path), QUARANTINE.encode(), None, 0, 0, 0) >= 0:
        return True
    # mutcheck: m5u-quarantine-error-is-clean
    return False if ctypes.get_errno() in (errno.ENOATTR, errno.ENOENT) else None


def file_sha256(path: Path) -> str | None:
    import hashlib

    digest = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


@dataclass(frozen=True)
class WorkerImpl:
    """지금 설정이 고른 워커 구현과 그 바이너리의 사실. `rcm worker --check` 와 doctor 가 같은
    것을 읽는다.

    `usable` 은 시작이 이 설정으로 뜨나다 — 판정은 시작과 같은 `worker_launch.check_binary` 다.
    못 뜨면 `problem` 이 시작이 낼 그 한 줄이고 `fix` 가 고치는 법이다. 격리 속성은 뜨더라도
    `fix` 에 지우는 법을 싣는다(`quarantine`). `unsure` 는 확인하지 못한 사실이 있다는 것이다 —
    ok 가 아니라 warn 이고 `fix` 가 무엇을 모르는지와 확인하는 법이다(P6 G1 · G5)."""

    implementation: str
    usable: bool
    facts: str
    problem: str = ""
    fix: str = ""
    quarantine: bool = False
    unsure: bool = False


#: doctor 가 서버가 내주는 `rcmw` 를 말하는 사실 — 받지 않으니 확인하지 않았다(P6 G1)
SERVED_NOT_CHECKED = "the rcmw the server hands out (not checked here)"
SERVED_FIX = (
    "rcm worker fetches it from the server at start; rcm worker --check --config <worker.toml> "
    "fetches it now and shows its path, version and sha256"
)


def worker_impl(
    cfg: Any,
    environ: Mapping[str, str],
    *,
    checked: tuple[bool, str] | None = None,
    found: Path | None = None,
) -> WorkerImpl:
    """`cfg`(관문을 지난 설정)의 구현 · 바이너리 사실. `environ` 은 구현을 고른 env 를 말하는 데만
    쓴다 — 값은 `cfg` 에 이미 들었다.

    `checked` 는 같은 설정으로 이미 돈 `worker_launch.find_binary` 의 결과다(통과했나, 거절의 한
    줄)이고 `found` 는 그것이 찾은 바이너리다. 주면 바이너리 검사(`rcmw --version`)를 다시 하지
    않는다 — `rcm worker --check` 의 `rust binary` 행과 이 행이 한 번의 검사를 함께 쓴다(P3
    1라운드 L2). 서버가 내준 `rcmw` 는 설정에 경로가 없으니 `found` 가 그 캐시 파일이다(P6 G1).

    `checked` 없이(doctor) `rust_binary` 가 비었으면 서버에 묻지 않는다: 배포 target 이 아니면
    시작이 낼 줄로 못 씀, 맞으면 「확인 안 함」(`unsure`)이다."""
    from remote_ci_monitor import worker_launch as wl

    impl = getattr(cfg, "implementation", "python")
    head = impl + (f" ({IMPL_ENV})" if environ.get(IMPL_ENV) else "")
    if impl != "rust":
        return WorkerImpl(impl, True, head)
    if checked is not None and not checked[0]:
        return WorkerImpl(impl, False, head, problem=checked[1], fix=_binary_fix(cfg))
    if checked is not None:
        if found is None:
            # `find_binary` 가 통과했는데 파일을 모른다 — 지어내지 않는다
            fix = "the check did not say which file it found"
            return WorkerImpl(impl, True, head, fix=fix, unsure=True)
        path = found
    elif not cfg.rust_binary:
        try:
            wl.served_target()  # mutcheck: m5u-doctor-served-anywhere
        except wl.LaunchError as e:
            return WorkerImpl(impl, False, head, problem=str(e), fix=_binary_fix(cfg))
        facts = f"{head} · {SERVED_NOT_CHECKED}"
        return WorkerImpl(impl, True, facts, fix=SERVED_FIX, unsure=True)
    else:
        try:
            path = wl.check_binary(cfg)  # 시작과 같은 검사 — `--version` 까지
        except wl.LaunchError as e:
            return WorkerImpl(impl, False, head, problem=str(e), fix=_binary_fix(cfg))
    here = wl.normalize_arch(platform_machine())
    digest = file_sha256(path)
    facts = (
        f"{head} · {path} · v{__version__} · {rust_target(here)} · sha256 {digest or 'unreadable'}"
    )
    marked = quarantined(path)
    if marked:
        return WorkerImpl(impl, True, facts, fix=_quarantine_fix(path), quarantine=True)
    # 모르는 사실은 ok 가 아니다 — 무엇을 모르는지 말한다(P6 G5)
    unknown = []
    if digest is None:  # mutcheck: m5u-impl-unreadable-sha-is-ok
        unknown.append(f"cannot read {path} to hash it — let this user read it")
    if marked is None:  # mutcheck: m5u-impl-unknown-quarantine-is-ok
        unknown.append(
            f"cannot read the {QUARANTINE} attribute of {path} — look with xattr -l {path}"
        )
    if unknown:
        return WorkerImpl(impl, True, facts, fix=" · ".join(unknown), unsure=True)
    return WorkerImpl(impl, True, facts)


def platform_machine() -> str:
    import platform

    return platform.machine()


def _quarantine_fix(path: Path) -> str:
    return f"{QUARANTINE} is set (a browser download) — clear it: xattr -d {QUARANTINE} {path}"


def _binary_fix(cfg: Any) -> str:
    """시작이 거절한 바이너리를 고치는 법 — `check_binary` 와 같은 순서로 무엇이 틀렸는지 본다.
    격리 속성이 붙었으면 그것이 먼저다: 그 파일은 macOS 가 실행을 막아 `--version` 도 안 돈다."""
    from remote_ci_monitor import worker_launch as wl

    back = 'or use implementation = "python"'
    if not cfg.rust_binary:
        return f"set rust_binary (or {BINARY_ENV}) to the rcmw path, {back}"
    path = Path(cfg.rust_binary).expanduser().absolute()
    state, _ = wl.stat_state(path)  # 접근 못 하는 폴더에서 `exists()` 는 올린다(P6 G2)
    if state == "missing":
        return f"put rcmw at {path} or point rust_binary at it, {back}"
    if state == "unreadable":
        return f"let this user read {path} and the folders above it, {back}"
    if state != "file":
        return f"{path} is not a file — point rust_binary at the rcmw binary, {back}"
    if quarantined(path):
        return _quarantine_fix(path)
    if not os.access(path, os.X_OK):
        return f"chmod +x {path}"
    here = wl.normalize_arch(platform_machine())
    if here not in wl.binary_archs(path):
        return f"use an rcmw built for {rust_target(here)}, {back}"
    return f"use the rcmw of v{__version__} (the release assets or cargo build at that tag), {back}"


def impl_requirement(cfg: Any, environ: Mapping[str, str]) -> dict[str, Any]:
    """doctor 의 구현 행. `rcm worker` 가 거절할 설정(관문, 결정 390)과 시작이 거절할 바이너리는
    fail, 격리 속성만 붙은 바이너리는 warn 이다."""
    from remote_ci_monitor import worker_launch as wl
    from remote_ci_monitor.config import ConfigError

    try:
        wl.refuse_unsupported(cfg)
    except ConfigError as e:
        detail = f"rcm worker refuses this config: {e}"
        return requirement(IMPL_ROW, "fail", detail, IMPL_NEEDED_FOR)
    got = worker_impl(cfg, environ)
    if not got.usable:
        return requirement(IMPL_ROW, "fail", got.problem, IMPL_NEEDED_FOR, got.fix)
    if got.quarantine:
        return requirement(IMPL_ROW, "warn", got.facts, IMPL_NEEDED_FOR, got.fix)
    if got.unsure:  # mutcheck: m5u-doctor-unsure-is-ok
        return requirement(IMPL_ROW, "warn", got.facts, IMPL_NEEDED_FOR, got.fix)
    return requirement(IMPL_ROW, "ok", got.facts, IMPL_NEEDED_FOR)


def sleep_requirement() -> dict[str, Any]:
    """잠자는 Mac 은 잡을 받지 않는다 — rcm 은 전원 설정을 재지 않고 안내만 한다(위임 결정 6)."""
    return requirement(
        "sleep",
        "info",
        "keep the machine awake (pmset -a sleep 0); rcm does not check it",
        "jobs that run while nobody is at the machine",
    )


def unknown_path_requirement(name: str, needed_for: str) -> dict[str, Any]:
    """서비스 PATH 를 모르면 PATH 로 찾는 도구는 재지 않는다 — 지어낸 PATH 로 「빠짐」을 내지
    않는다(위임 결정 5)."""
    return requirement(name, "info", "not checked — the service PATH is unknown", needed_for)


def fd_requirement(service: ServiceFile | None) -> dict[str, Any]:
    needed = "the coordinator service"
    if service is None:
        return requirement("open files", "warn", "no service file to read the limit from", needed)
    if service.nofile is None or service.nofile < FD_WANTED:
        shown = "not set" if service.nofile is None else str(service.nofile)
        detail = f"{shown} in the service file — set {FD_WANTED} (docs/operating.md)"
        return requirement("open files", "warn", detail, needed)
    return requirement("open files", "ok", str(service.nofile), needed)


def sqlite_requirement() -> dict[str, Any]:
    version = sqlite3.sqlite_version_info
    shown = sqlite3.sqlite_version
    if tuple(version) < MIN_SQLITE:
        return requirement("sqlite", "fail", f"{shown} — needs 3.24+ (UPSERT)", "the coordinator")
    return requirement("sqlite", "ok", shown, "the coordinator")


def linger_requirement(user: str | None) -> dict[str, Any]:
    """Linux 사용자 유닛은 로그아웃 뒤에도 돌려면 linger 가 켜져 있어야 한다. 사용자를 모르면 행을
    빼지 않고 모름이다(P6 GAP X-linger)."""
    if not user:
        return requirement(
            "linger",
            "unknown",
            "cannot tell which user runs the service (USER is not set) — run rcm doctor as that "
            "user",
            "a systemd user service",
        )
    if Path(f"/var/lib/systemd/linger/{user}").exists():
        return requirement("linger", "ok", "enabled", "a systemd user service")
    return requirement(
        "linger",
        "warn",
        "off — the service stops when you log out",
        "a systemd user service",
        f"sudo loginctl enable-linger {user}",
    )


# ── 서비스 파일 ──────────────────────────────────────────────────────────────


@dataclass
class ServiceFile:
    path: Path | None = None
    manager: str = ""
    command: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    nofile: int | None = None
    program: str | None = None  # 띄우는 실행 파일(argv[0]) — venv 의 bin 이 PATH 에 있는지 본다
    #: 읽지 못한 줄(systemd) — `line 3 (Environment=)` 처럼 줄 번호와 키만. 값은 담지 않는다
    unreadable_lines: list[str] = field(default_factory=list)
    #: 읽었지만 rcm 이 따라가지 않는 줄(`EnvironmentFile=` · 풀지 않는 지정자 `%h`) — 줄과 이유
    unfollowed: list[str] = field(default_factory=list)
    #: 그 줄 때문에 서비스의 PATH 를 모른다
    path_unknown: bool = False
    #: 서비스가 rcm 을 띄우는 인자를 rcm 자신의 파서로 읽은 것(`command` · `config` · `port` …).
    #: rcm 을 띄우는지, 어느 하위 명령인지 풀지 못했으면 None
    launch: dict[str, Any] | None = None
    #: 띄우는 명령 줄에 rcm 이 풀지 않는 지정자가 있다(`%S` · 사용자 유닛인지 모르는 파일의 `%h`) —
    #: 명령(역할)은 알지만 그 인자의 값(`--config` …)은 모른다
    launch_unexpanded: bool = False
    #: plist 의 `Label`, systemd 는 파일 이름 — rcm 의 서비스처럼 보이는지 가린다
    label: str | None = None
    #: 띄우는 인자 전부(실행 파일 포함) — 풀지 못한 명령이 rcm 을 띄우는 것처럼 보이는지 본다
    argv: list[str] = field(default_factory=list)
    #: 서비스의 작업 폴더(`WorkingDirectory`) — 적혀 있지 않으면 None
    workdir: str | None = None
    #: 작업 폴더가 적혀 있지만 rcm 이 풀지 못한다(지정자 · 상대 경로)
    workdir_unknown: bool = False
    #: 사용자 유닛인 것을 안다(`~/.config/systemd/user/` · setup 자리) — `%h` 가 그 홈이다
    user_unit: bool = False
    #: systemd 유닛의 `[Service]` 에 적힌 ExecStart= 명령 모두(빈 `ExecStart=` 가 지운 것은 뺀다).
    #: `argv` 는 그중 rcm 으로 풀리는 첫 명령, 없으면 마지막 명령이다(batch 12 L1)
    exec_argvs: list[list[str]] = field(default_factory=list)
    #: 띄우는 명령 줄에 systemd 가 서비스의 환경으로 펼치는 `$VAR` · `${VAR}` 가 있다 — rcm 은
    #: 펼치지 않으므로 그 인자의 값(`--config` · `--data-dir` …)은 모른다(batch 11 L4)
    launch_vars: bool = False
    #: 시스템 자리(`/etc/systemd/system` · `/Library/LaunchDaemons`)의 파일 — 관리자가 root 로
    #: 읽고 `run_user`(없으면 root)로 띄운다
    system: bool = False
    #: `User=` · `UserName` 의 값(적혀 있지 않으면 None)
    run_user: str | None = None

    @property
    def env_names(self) -> list[str]:
        """환경 변수 **이름**만 — 값은 어디에도 찍지 않는다(TD55)."""
        return sorted(self.env)


def rcm_launch(program: str | None, argv: list[str]) -> dict[str, Any] | None:
    """서비스가 띄우는 명령 → rcm 이 그 인자를 읽은 결과(`{"command": "worker", "config": …}`).

    실행 파일이 `rcm`(또는 `python -m remote_ci_monitor.cli`)이고 rcm 자신의 파서가 그 인자를
    받을 때만 푼다 — `--config=X` · 줄여 쓴 옵션도 서비스가 뜰 때와 똑같이 읽는다. `env rcm …` ·
    `sh -c` 처럼 rcm 을 바로 띄우지 않거나 rcm 이 받지 않을 인자면 None(풀지 못함)이다."""
    import contextlib
    import io

    if not program:
        return None
    exe = os.path.basename(program)
    if exe == "rcm":
        rest = argv[1:]
    elif exe.startswith("python") and argv[1:3] == ["-m", "remote_ci_monitor.cli"]:
        rest = argv[3:]
    else:
        return None
    from remote_ci_monitor import cli

    try:
        # 파서는 틀린 인자에 사용법을 찍고 SystemExit 을 낸다 — doctor 의 출력에 섞이지 않게 막는다
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            args = cli.build_parser().parse_args(rest)
    except SystemExit:
        return None
    return {k: v for k, v in vars(args).items() if k != "func"}


def looks_like_rcm(sf: ServiceFile) -> bool:
    """띄우는 명령을 rcm 의 하위 명령으로 풀지 못한 파일이 rcm 의 서비스일 수 있나.

    실행 파일과 인자 어디에도 rcm(`rcm` 실행 파일, `remote_ci_monitor` 모듈)이 없고 라벨도
    worker · server 가 아니면 rcm 의 서비스가 아님이 확실하다. 그런 파일은 후보가 아니다 —
    rcm-ci-connect 스킬의 `com.remote-ci-monitor.ci-watch.plist`(`python3 rcm_ci_watch.py`)가
    그렇다(검증 사이클 2 의 1라운드 HIGH 1). `sh -c "exec rcm worker"` 처럼 한 인자에 든 명령은
    낱말로 나눠 본다."""
    for arg in [sf.program or "", *sf.argv]:
        for word in arg.split():
            if os.path.basename(word) == "rcm":
                return True
            if word == "remote_ci_monitor" or word.startswith("remote_ci_monitor."):
                return True
    names = [sf.label or "", sf.path.stem if sf.path is not None else ""]
    for name in names:
        tail = name.removeprefix("com.remote-ci-monitor.").removeprefix("rcm-")
        if tail in RCM_LABEL_ROLES:
            return True
    return False


def expand_specifiers(value: str, home: str | None) -> str | None:
    """systemd 지정자를 푼다 — `%%` 는 `%`, `%h` 는 사용자 유닛의 홈(`home`, 모르면 None).
    다른 지정자는 rcm 이 풀지 않는다: None(모름)."""
    out: list[str] = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch != "%":
            out.append(ch)
            i += 1
            continue
        spec = value[i + 1 : i + 2]
        if spec == "%":
            out.append("%")
        elif spec == "h" and home:
            out.append(home.rstrip("/") or "/")
        else:
            return None
        i += 2
    return "".join(out)


def _plist_reason(e: Exception) -> str:
    """plist 를 못 읽은 이유 — 형식 이름과 위치만. 메시지에는 파일의 값이 섞일 수 있다."""
    if isinstance(e, xml.parsers.expat.ExpatError):
        return f"not valid XML (line {e.lineno}, column {e.offset})"
    return f"not a valid plist ({type(e).__name__})"


def _read_plist(p: Path) -> ServiceFile:
    try:
        doc = plistlib.loads(p.read_bytes())
    except OSError as e:
        raise ServiceFileUnreadable(p, type(e).__name__) from e
    except (ValueError, plistlib.InvalidFileException, xml.parsers.expat.ExpatError) as e:
        # ExpatError(잘린 XML)는 ValueError 가 아니다 — 따로 잡지 않으면 traceback 이 난다
        raise ServiceFileUnreadable(p, _plist_reason(e)) from e
    if not isinstance(doc, dict):
        raise ServiceFileUnreadable(p, f"the top level is a {type(doc).__name__}, not a dict")
    raw_args = doc.get("ProgramArguments") or []
    raw_env = doc.get("EnvironmentVariables") or {}
    limits = doc.get("SoftResourceLimits") or {}
    program = doc.get("Program")
    if not isinstance(raw_args, list):
        raise ServiceFileUnreadable(p, "ProgramArguments is not an array")
    if not isinstance(raw_env, dict):
        raise ServiceFileUnreadable(p, "EnvironmentVariables is not a dict")
    if not isinstance(limits, dict):
        raise ServiceFileUnreadable(p, "SoftResourceLimits is not a dict")
    nofile = limits.get("NumberOfFiles")
    if nofile is not None and (isinstance(nofile, bool) or not isinstance(nofile, int)):
        raise ServiceFileUnreadable(p, "SoftResourceLimits.NumberOfFiles is not an integer")
    if program is not None and not isinstance(program, str):
        raise ServiceFileUnreadable(p, "Program is not a string")
    workdir = doc.get("WorkingDirectory")
    if workdir is not None and not isinstance(workdir, str):
        raise ServiceFileUnreadable(p, "WorkingDirectory is not a string")
    label = doc.get("Label")
    user = doc.get("UserName")
    if user is not None and not isinstance(user, str):
        raise ServiceFileUnreadable(p, "UserName is not a string")
    # launchd 는 인자와 환경 변수 값을 문자열로만 받는다 — `str()` 로 바꿔 「PATH 가 7」로 재지
    # 않는다(P3 4라운드 LOW). 이유에는 이름만 넣고 값은 넣지 않는다
    if not all(isinstance(a, str) for a in raw_args):
        raise ServiceFileUnreadable(p, "ProgramArguments has an item that is not a string")
    for k, v in raw_env.items():
        if not isinstance(v, str):
            raise ServiceFileUnreadable(
                p, f"EnvironmentVariables.{dc.clean_text(k, 64)} is not a string"
            )
    args = list(raw_args)
    env = dict(raw_env)
    exe = str(program or (args[0] if args else "")) or None
    launch = rcm_launch(exe, args)
    return ServiceFile(
        p,
        dc.LAUNCHD,
        None if launch is None else launch["command"],
        env,
        nofile or None,
        exe,
        launch=launch,
        label=label if isinstance(label, str) else None,
        argv=args,
        workdir=workdir or None,
        # launchd 는 `~` 를 풀지 않는다 — 절대 경로가 아니면 그 폴더를 모른다
        workdir_unknown=bool(workdir) and not os.path.isabs(str(workdir)),
        run_user=user or None,
    )


#: systemd 가 ExecStart 에서 펼치는 변수의 머리 — `$NAME` · `${NAME}`(`$$` 는 글자 `$`)
_EXEC_VARIABLE = re.compile(r"\$(?:\{|[A-Za-z_])")


def has_exec_variable(word: str) -> bool:
    """ExecStart 의 낱말 하나에 systemd 가 펼치는 변수가 있나(systemd.service 「Command lines」).
    `$$` 는 글자 `$` 라서 건너뛴다."""
    i = word.find("$")
    while i >= 0:
        if word.startswith("$$", i):
            i = word.find("$", i + 2)
            continue
        if _EXEC_VARIABLE.match(word, i):
            return True
        i = word.find("$", i + 1)
    return False


def _read_task(p: Path) -> ServiceFile:
    """setup 이 쓴 작업 스케줄러 XML(Windows, §4.8). 작업이 띄우는 것은 지킴이이고, 지킴이는 옆의
    `python.exe` 로 `rcm worker` 를 띄운다. 그 명령으로 읽는다. 환경 변수는 실리지 않는다."""
    try:
        facts = setup_core.task_facts(p.read_bytes())
    except OSError as e:
        raise ServiceFileUnreadable(p, type(e).__name__) from e
    except ValueError as e:
        raise ServiceFileUnreadable(p, "not a task Task Scheduler can start") from e
    program, launch = facts.command, None
    line = setup_core.keeper_line(facts.arguments)
    if (
        line is not None
    ):  # 지킴이의 역할이 띄우는 하위 명령을 정한다 — 서버 작업은 `rcm serve` 다(D-1)
        program = setup_core.console_python(facts.command)
        sub = "serve" if line.role == "serve" else "worker"  # mutcheck: win-doctor-server-as-worker
        argv = ["-m", "remote_ci_monitor.cli", sub, "--config", line.config]
        launch = rcm_launch("python.exe", ["python.exe", *argv])
    return ServiceFile(
        p,
        dc.TASK,
        None if launch is None else launch["command"],
        program=program,
        launch=launch,
        label=p.stem,
        argv=[facts.command, *facts.arguments],
    )


def unit_lines(text: str) -> list[tuple[int, str]]:
    """systemd 유닛의 논리 줄 — (첫 줄 번호, 앞뒤 빈칸을 뗀 줄). systemd 처럼 읽는다
    (systemd.syntax(7)): 주석 줄(`#` · `;`)은 줄 잇기보다 먼저 버리고, 홀수 개의 역슬래시로 끝나는
    줄은 마지막 역슬래시를 빈칸으로 바꿔 다음 줄과 잇는다. 잇는 중에 나온 주석 줄도 건너뛴다.
    잇지 않으면 `ExecStart=rcm serve \\` 의 argv 가 비어 rcm 을 띄우는 유닛을 놓친다(batch 11
    HIGH)."""
    out: list[tuple[int, str]] = []
    held: str | None = None
    start = 0
    for number, raw in enumerate(text.splitlines(), 1):
        if raw.lstrip()[:1] in ("#", ";"):
            continue
        if held is None:
            start = number
        line = raw if held is None else held + raw
        if (len(raw) - len(raw.rstrip("\\"))) % 2:
            held = line[:-1] + " "
            continue
        held = None
        out.append((start, line.strip()))
    if held is not None:  # 마지막 줄이 역슬래시로 끝났다 — systemd 도 모은 만큼 읽는다
        out.append((start, held.strip()))
    return out


def read_service_file(
    path: str | os.PathLike[str], *, user_home: str | None = None, system: bool = False
) -> ServiceFile:
    """launchd plist 나 systemd 유닛을 읽는다. 파일을 못 읽으면 `ServiceFileUnreadable`.

    `user_home` 은 그 유닛이 사용자 유닛인 것을 알 때(`~/.config/systemd/user/` · setup 자리)의
    홈이다. 그때 `%h` 는 그 홈으로 푼다 — systemd 가 사용자 유닛의 `%h` 를 그 사용자의 홈으로 풀기
    때문이다(systemd.unit 「Specifiers」). 시스템 유닛의 `%h` 는 `/root` 라서, 어느 쪽인지 모르는
    파일에서는 풀지 않는다(검증 사이클 2 의 1라운드 MED 4).

    systemd 유닛의 줄 하나를 못 읽으면(닫히지 않은 따옴표 · 숫자가 아닌 한도) 그 줄을 건너뛰되
    `unreadable_lines` 에 남긴다 — 조용히 버리면 「PATH 를 주지 않았다」 같은 틀린 안내가 나간다.

    rcm 이 따라가지 않는 줄(`SYSTEMD_UNFOLLOWED`)과 rcm 이 풀지 않는 지정자가 든 `Environment=` ·
    `ExecStart=` 값은 `unfollowed` 에 남긴다. 지정자가 든 값은 환경에 넣지 않는다 — 글자 그대로
    재면 없는 「빠짐」(종료 1)을 지어낸다. PATH 에 닿으면 `path_unknown` 이다. `$` 는 남긴다:
    systemd 는 `Environment=` 에서 변수를 펼치지 않으므로(systemd.exec 「Environment=」) 글자
    그대로가 서비스가 실제로 받는 값이다.
    """
    p = Path(path)
    if p.suffix == ".plist":
        return replace(_read_plist(p), system=system)
    if p.suffix == ".xml":
        return _read_task(p)
    home = None if system else (user_home or None)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as e:
        raise ServiceFileUnreadable(p, type(e).__name__) from e
    except ValueError as e:  # UnicodeDecodeError
        raise ServiceFileUnreadable(p, "not UTF-8") from e
    env: dict[str, str] = {}
    command: str | None = None
    program: str | None = None
    launch: dict[str, Any] | None = None
    nofile_unit: int | None = None
    unreadable: list[str] = []
    unfollowed: list[str] = []
    path_unknown = False
    argv: list[str] = []
    unexpanded = False
    exec_vars = False
    workdir: str | None = None
    workdir_unknown = False
    user: str | None = None
    #: ExecStart= 마다 (argv, 실행 파일, rcm 으로 푼 인자, `$VAR` 가 있나, 풀지 않은 지정자가 있나)
    execs: list[tuple[list[str], str | None, dict[str, Any] | None, bool, bool]] = []
    section: str | None = None
    for number, line in unit_lines(text):
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if section not in (None, "Service"):
            # systemd 는 `[Service]` 밖의 ExecStart= · Environment= 를 서비스에 쓰지 않는다
            # (batch 12 L1). 섹션 머리가 없는 줄은 예전처럼 읽는다
            continue
        key, _, value = line.partition("=")
        # `=` 앞뒤의 빈칸은 버린다(systemd.syntax(7)) — `ExecStart = rcm …` 도 ExecStart= 다
        key, value = key.strip(), value.strip()
        try:
            if key in SYSTEMD_UNFOLLOWED:
                unfollowed.append(f"line {number} ({key}=): rcm does not follow {key}=")
                if key == "EnvironmentFile" or "PATH" in value.split():
                    path_unknown = True
            elif key == "Environment":
                for item in shlex.split(value):
                    k, sep, v = item.partition("=")
                    if not sep:
                        continue
                    expanded = expand_specifiers(v, home)
                    if expanded is None:
                        unfollowed.append(
                            f"line {number} ({key}=): rcm does not expand systemd specifiers "
                            f"such as %h in {k}"
                        )
                        path_unknown = path_unknown or k == "PATH"
                        env.pop(k, None)
                        continue
                    env[k] = expanded
            elif key == "ExecStart":
                if not value:  # 빈 값은 그때까지의 명령을 지운다(systemd.service 「ExecStart=」)
                    execs.clear()
                    continue
                argv = shlex.split(value)
                exec_vars = any(has_exec_variable(a) for a in argv)
                expanded_argv = [expand_specifiers(a, home) for a in argv]
                unexpanded = any(a is None for a in expanded_argv)
                if unexpanded:
                    # 명령(역할)은 글자 그대로 읽되 인자의 값은 모른다 — `%h/…` 를 상대 경로로
                    # 읽어 「상대 --config」라고 말하지 않는다
                    unfollowed.append(
                        f"line {number} ({key}=): rcm does not expand this systemd specifier "
                        "in ExecStart"
                    )
                else:
                    # `$$` 는 글자 `$` 다(systemd.service 「Command lines」 — `$NAME` 은 환경변수)
                    argv = [a.replace("$$", "$") for a in expanded_argv if a is not None]
                program = argv[0].lstrip("@-:+!") if argv else None
                execs.append((argv, program, rcm_launch(program, argv), exec_vars, unexpanded))
            elif key == "WorkingDirectory":
                # `-` 앞머리는 「없어도 된다」, `~` 는 사용자의 홈이다
                # (systemd.exec 「WorkingDirectory=」)
                wd = value.strip().removeprefix("-")
                if wd == "~":
                    wd = home or ""
                resolved = expand_specifiers(wd, home) if wd else None
                workdir = resolved
                workdir_unknown = resolved is None or not os.path.isabs(resolved)
            elif key == "User":
                user = value.strip() or None
            elif key == "LimitNOFILE":
                first = value.split(":", 1)[0].strip()
                nofile_unit = 1 << 20 if first == "infinity" else int(first)
        except ValueError:
            unreadable.append(f"line {number} ({key}=)")
    # ExecStart= 가 여럿이면(Type=oneshot) rcm 으로 풀리는 첫 명령을 읽는다 — 마지막 줄만 읽으면
    # 앞줄의 rcm 을 놓친다(batch 12 L1). 없으면 마지막 명령이다
    last = execs[-1] if execs else ([], None, None, False, False)
    argv, program, launch, exec_vars, unexpanded = next(
        (e for e in execs if e[2] is not None), last
    )
    command = None if launch is None else launch["command"]
    return ServiceFile(
        p,
        dc.SYSTEMD,
        command,
        env,
        nofile_unit,
        program,
        unreadable,
        unfollowed,
        path_unknown,
        launch,
        launch_unexpanded=unexpanded,
        launch_vars=exec_vars,
        label=p.stem,
        argv=argv,
        exec_argvs=[e[0] for e in execs],
        workdir=None if workdir_unknown else workdir,
        workdir_unknown=workdir_unknown,
        user_unit=home is not None,
        system=system,
        run_user=user,
    )


def system_place(p: Path) -> bool:
    """시스템 자리의 파일인가 — 관리자가 root 로 읽고 `User=` 로 띄운다."""
    return p.absolute().parent in (SYSTEM_UNIT_DIR, LAUNCH_DAEMONS_DIR)


def _matching(
    paths: list[Path],
    role: str,
    unreadable: list[ServiceFileUnreadable],
    user_home: str | None = None,
) -> list[ServiceFile]:
    """그 역할의 `rcm` 하위 명령을 띄우는 파일만. 못 읽은 파일은 버리지 않고 `unreadable` 에
    모은다 — 그 파일이 이 역할의 것이었는지 모르기 때문이다. rcm 의 서비스가 아님이 확실한
    파일(`looks_like_rcm`)은 후보도 못 읽은 파일도 아니다."""
    want = ROLE_COMMANDS.get(role)
    out: list[ServiceFile] = []
    for p in paths:
        try:
            sf = read_service_file(p, user_home=user_home, system=system_place(p))
        except ServiceFileUnreadable as e:
            unreadable.append(e)
            continue
        if sf.command is None and any("ExecStart" in u for u in sf.unreadable_lines):
            # 띄우는 명령 줄을 못 읽었다 — 이 역할의 파일인지 모른다
            unreadable.append(ServiceFileUnreadable(p, f"cannot read {sf.unreadable_lines[0]}"))
            continue
        if sf.launch is None and not looks_like_rcm(sf):
            # rcm 의 서비스가 아님이 확실하다(rcm-ci-connect 의 ci-watch plist). 이 파일을 「못
            # 읽음」으로 적으면 모든 입력을 읽은 실행이 종료 3 이 된다(검증 사이클 2 의 1라운드
            # HIGH 1)
            continue
        if sf.launch is None:
            # rcm 의 표준 자리에 있는데 띄우는 명령을 rcm 의 하위 명령으로 풀지 못했다(`env rcm …` ·
            # `sh -c` · rcm 이 받지 않을 인자) — 조용히 빼면 이 역할의 서비스를 놓친다
            # (P3 4라운드 LOW)
            unreadable.append(
                ServiceFileUnreadable(
                    p,
                    "cannot tell which rcm command it starts — start the rcm executable itself "
                    "with arguments rcm accepts",
                )
            )
            continue
        if want is None or sf.command == want:
            out.append(sf)
    return out


def _service_files_in(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob("*") if p.suffix in (".plist", ".service") and p.is_file())


def _default_config_dir(config: Path, home: Path, config_dir: Path) -> bool:
    """`config` 가 기본 설정 폴더(`user_config_dir()` 나 서버의 옛 자리 `~/.config/rcm`)의 파일인가.
    역할마다의 기본 설정 파일(`server.toml` · `worker.toml` · `client.toml`)이 모두 그 폴더에 있다.
    실경로로 견주고 대소문자는 setup 의 `place_key` 규칙을 따른다(macOS 는 접는다)."""
    fold = setup_core.folds_case(PLATFORM)
    here = setup_core.place_key(config.parent.resolve(), fold_case=fold)
    return any(
        here == setup_core.place_key(d.resolve(), fold_case=fold)
        for d in (config_dir, paths.legacy_config_dir(home=home))
    )


def _own_service_files(config: Path, home: Path) -> list[Path]:
    """`--config` 의 설치가 쓰는 서비스 파일 후보 — setup 이 그 설정 옆에 둔 파일
    (`core.setup.staged_service_dir`, setup 이 쓰는 자리와 같은 규칙)마다 하나.

    같은 라벨로 서비스 관리자의 자리(`core.setup.install_path`)에 설치된 사본이 있으면 그 사본이
    이긴다. 바이트도 `--config` 도 견주지 않는다 — 서비스 관리자가 읽는 것은 그 파일이다(6-B-V2
    의 「설치본 우선」). 견주었더니 손으로 고친 설치본이나 상대 경로 `--config` 로 뜨는 설치본이
    setup 사본에 졌다(PR #277 검토 MED 1)."""
    out: list[Path] = []
    for p in _service_files_in(setup_core.staged_service_dir(config)):
        named = setup_core.label_of_file(p.name)
        there = setup_core.install_path(*named, home) if named else None
        out.append(there if there is not None and there.is_file() else p)
    return out


def _own_service_file(
    config: Path, role: str, *, home: Path, config_dir: Path, user_home: str | None
) -> ServiceFile | None:
    """`--config` 의 설치가 쓰는 서비스 파일 하나, 또는 None(이 단계에서는 고르지 않았다).

    이 단계는 예전 순서 앞에 더한 것이라 예전에 성공하던 경우의 결과를 바꾸지 않는다(PR #277
    검토). 그래서 기본 설정 폴더의 `--config` 면 돌지 않는다 — 그 폴더의 `service/` 는 예전 순서의
    마지막 자리다. 이 역할의 파일이 여럿이거나 그 폴더의 파일을 못 읽어도 고르지 않는다. 사용법
    오류(exit 2)도 「서비스 파일 없음」도 새로 내지 않고 예전 순서로 넘긴다(검토 MED 2)."""
    if _default_config_dir(config, home, config_dir):
        return None
    skipped: list[ServiceFileUnreadable] = []
    found = _matching(_own_service_files(config, home), role, skipped, user_home)
    if skipped or len(found) != 1:
        return None
    return found[0]


def _pick_task_file(
    explicit: str | None,
    role: str,
    *,
    home: Path,
    config_dir: Path,
    unreadable: list[ServiceFileUnreadable],
    config_file: Path | None,
) -> ServiceFile | None:
    """Windows 의 `pick_service_file` — setup 이 쓴 XML 만 본다. 등록된 작업의 폴더는 일반 계정이
    나열할 수 없다. 준 `--config` 옆의 `service/` 가 먼저이고 다음이 기본 설정 폴더의 것이다."""
    if explicit:
        given = Path(explicit).expanduser()
        if not given.is_file():
            raise DoctorUsage(f"service file not found: {given.name}")
        return read_service_file(given)
    # 옛 자리(`~/.config/rcm`)의 `service/` 도 마지막에 본다 — 이전에 깐 작업의 파일이 거기 있다
    configs = [config_dir / "worker.toml", paths.legacy_config_dir(home=home) / "worker.toml"]
    if config_file is not None:
        configs.insert(0, config_file)
    for folder in dict.fromkeys(setup_core.staged_service_dir(c) for c in configs):
        before = len(unreadable)
        tasks = sorted(p for p in folder.glob("*.xml") if p.is_file())
        candidates = _matching(tasks, role, unreadable)
        if len(unreadable) > before:
            return None  # 못 읽은 파일이 이 역할의 것일 수 있다
        if len(candidates) == 1:
            return candidates[0]
        if candidates:
            names = ", ".join(dc.mask_home(str(sf.path), str(home)) for sf in candidates)
            raise DoctorUsage(f"several service files match: {names} — pass --service-file PATH")
    return None


def pick_service_file(
    explicit: str | None,
    role: str,
    *,
    home: Path,
    config_dir: Path,
    unreadable: list[ServiceFileUnreadable] | None = None,
    config_file: Path | None = None,
) -> ServiceFile | None:
    """찾는 순서: `--service-file`, `config_file`(사람이 준 `--config`)의 설치가 쓰는 서비스 파일,
    표준 라벨의 설치 자리(사용자 자리와 시스템 자리 `/etc/systemd/system` ·
    `/Library/LaunchDaemons`), setup 의 자리 `<config dir>/service/*`.

    `config_file` 의 자리를 먼저 보는 것은 시험 설치 때문이다 — 도는 설치 옆의 시험 설치에서
    doctor 가 시험 설치의 서비스 파일을 못 보고 도는 설치의 서비스로 쟀다(온보딩 시험 OB2). 그
    단계는 기본 설정 폴더 밖의 `config_file` 에서만 돌고, 같은 라벨의 설치본이 setup 사본을
    이기며, 이 역할의 파일 하나를 읽었을 때만 고른다. 아니면 아래 순서로 간다(`_own_service_file`).

    설치 자리를 setup 자리보다 먼저 본다 — 서비스 관리자가 실제로 읽는 파일이다(6-B-V2). 후보는
    그 역할의 `rcm` 하위 명령을 띄우는 파일로 거른다. 같은 자리에 둘 이상이면 사람이 고르고,
    비TTY 면 사용법 오류다. 없으면 None(「서비스 파일 없음」).

    읽지 못한 파일은 `unreadable` 에 모은다. 자동으로 찾은 후보면 빼고 같은 자리의 나머지로
    찾지만, 그 자리에서 고른 파일이 없으면 다음 자리로 넘어가지 않고 None 이다 — 설치 자리의 못
    읽은 파일이 서비스 관리자가 읽는 파일일 수 있어서, setup 자리의 사본으로 재면 짐작이다(P3
    3라운드 HIGH). `--service-file` 로 준 파일이면 `ServiceFileUnreadable` 를 그대로 던진다.
    """
    skipped: list[ServiceFileUnreadable] = [] if unreadable is None else unreadable
    if PLATFORM == "win32":
        return _pick_task_file(
            explicit,
            role,
            home=home,
            config_dir=config_dir,
            unreadable=skipped,
            config_file=config_file,
        )
    user_dir = home / ".config" / "systemd" / "user"
    staged_dir = config_dir / "service"
    # 사용자 유닛인 것을 아는 자리 — 그 유닛의 `%h` 는 이 홈이다. setup 의 자리도 사용자 유닛을 쓴다
    # (`rcm init worker --service-file` 의 안내: `~/.config/systemd/user/` 에 넣는다)
    user_places = (user_dir, staged_dir)
    user_home = str(home) if str(home) not in ("", ".") else None
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise DoctorUsage(f"service file not found: {p.name}")
        known_user = p.absolute().parent in user_places
        return read_service_file(
            p, user_home=user_home if known_user else None, system=system_place(p)
        )
    launch_agents = sorted((home / "Library" / "LaunchAgents").glob(LAUNCH_AGENTS_GLOB))
    user_units = sorted(user_dir.glob(SYSTEMD_GLOB))
    # 시스템 자리도 설치 자리다 — 문서의 Linux 서버 설치가 `/etc/systemd/system/rcm-server.service`
    # 다(P3 사이클 2 r2 검증자 1 #1)
    system_files = sorted(LAUNCH_DAEMONS_DIR.glob(LAUNCH_AGENTS_GLOB)) + sorted(
        SYSTEM_UNIT_DIR.glob(SYSTEMD_GLOB)
    )
    staged = _service_files_in(staged_dir)
    # `rcm setup --label` 로 쓴 서비스는 표준 라벨의 글롭에 걸리지 않는다. setup 자리의 파일마다
    # setup 이 찍은 복사 명령의 목적지를 같은 규칙(`core.setup.install_path`, 6-B-V1)으로 풀어 설치
    # 자리 후보에 더한다 — 설치한 뒤에는 서비스 관리자가 읽는 그 파일을 잰다
    for p in staged:
        named = setup_core.label_of_file(p.name)
        if named is None:
            continue
        there = setup_core.install_path(named[0], named[1], home)
        place = launch_agents if named[1] == setup_core.LAUNCHD else user_units
        if there.is_file() and there not in place:
            place.append(there)
    if config_file is not None:
        own = _own_service_file(
            config_file, role, home=home, config_dir=config_dir, user_home=user_home
        )
        if own is not None:
            return own
    for stage in (launch_agents + user_units + system_files, staged):
        before = len(skipped)
        found = _matching(stage, role, skipped, user_home)
        if len(skipped) > before:
            # 못 읽은 파일이 이 역할의 서비스였는지 모른다 — 같은 자리의 읽히는 파일로도 재지 않고
            # 다음 자리로도 넘어가지 않는다(P3 3라운드 HIGH · 4라운드 LOW)
            return None
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            names = ", ".join(dc.mask_home(str(sf.path), str(home)) for sf in found)
            if is_tty():
                picked = choose([sf.path for sf in found if sf.path], str(home))
                if picked is not None:
                    return next(sf for sf in found if sf.path == picked)
            raise DoctorUsage(f"several service files match: {names} — pass --service-file PATH")
    return None


# ── 역할 읽기 ────────────────────────────────────────────────────────────────


def _server_retired(section: Mapping[str, Any]) -> bool:
    """그 서버 설정의 `data_dir` 에 메인 교체가 남긴 `handed-over.json` 이 있다 — 은퇴했다."""
    given = section.get("data_dir")
    try:
        data = Path(str(given)).expanduser() if given else paths.server_data_dir()
    except (OSError, paths.Moving):
        return False
    return (data / "handed-over.json").is_file()


def _revert_reminder() -> str:
    """역할을 못 골라 멈추는 Windows 컴퓨터에도 은퇴가 남긴 「되돌릴 것이 있다」를 알린다(R18).
    표시가 없거나 Windows 가 아니면 빈 글이다."""
    if PLATFORM != "win32":
        return ""
    from remote_ci_monitor import setup as rcm_setup

    if not rcm_setup.revert_wanted():
        return ""
    lines = setup_core.network_unchanged_lines(marked=True)[:2]
    return chr(10) + chr(10).join(lines)


def infer_roles(environ: Mapping[str, str]) -> list[str]:
    """있는 설정에서 역할을 읽어 낸다(결정 239). 환경변수만 쓰는 워커 · 클라이언트도
    「설정 있음」이다(TD49)."""
    from remote_ci_monitor.config import (
        ConfigError,
        _read_toml,
        find_client_config,
        find_server_config,
        user_config_dir,
    )

    roles: list[str] = []
    try:
        server = find_server_config(None)
        # `rcm serve` 와 같은 읽기 — UTF-8 이 아니거나 TOML 이 아니면 사용법 오류다
        raw = _read_toml(server) if server is not None else {}
    except ConfigError as e:
        raise DoctorUsage(str(e)) from e
    has_worker = (user_config_dir("worker.toml") / "worker.toml").is_file() or bool(
        environ.get("RCM_WORKER_TOKEN")
    )
    if server is not None:
        section = raw.get("server", {})
        if not isinstance(section, dict):
            raise DoctorUsage(f"{server}: [server] must be a table")
        lanes = section.get("lanes", 1)
        coordinator_only = isinstance(lanes, int) and lanes == 0
        # 은퇴한 옛 메인은 서버 설정이 남아 있어도 워커다 — 둘로 읽으면 역할을 못 골라 「되돌릴 것이
        # 있다」는 알림도 못 낸다(D-2). 워커 설정이 없으면(끊었다) 그대로 서버로 본다
        if not (has_worker and _server_retired(section)):  # mutcheck: win-doctor-retired-ambiguous
            roles.append(dc.ROLE_COORDINATOR if coordinator_only else dc.ROLE_COORDINATOR_WORKER)
    if has_worker:
        roles.append(dc.ROLE_WORKER)
    try:
        client = find_client_config(None)
    except ConfigError:
        client = None
    if client is not None or environ.get("RCM_SERVER") or environ.get("RCM_TOKEN"):
        roles.append(dc.ROLE_CLIENT)
    return roles


def git_ref_presets(
    presets: tuple[SpecPreset, ...], rows: list[dc.PresetRow]
) -> tuple[dict[str, str], list[str]]:
    """이 머신에 오는 git_ref 프리셋 → 저장소 이름, 그리고 모르는 것의 줄. 오는 프리셋의 `checks`
    에 이름이 오른 점검 프리셋도 든다 — 점검은 그 머신을 지정한 git_ref 잡이다(결정 94).

    서버가 `source_modes` 를 말하지 않은 프리셋, git_ref 인데 `repo` 를 말하지 않은 프리셋은
    「git_ref 아님」 · 「저장소 없음」으로 읽지 않고 모름으로 둔다(P3 3라운드 (g))."""
    by_name = {dc.clean_text(p.name, 64): p for p in presets}
    coming = {r.name for r in rows if r.counts}
    names = set(coming)
    for r in rows:
        if r.name in coming:
            names.update(c for c in r.checks if c in by_name)
    known: dict[str, str] = {}
    unknown: list[str] = []
    for name in sorted(names):
        p = by_name.get(name)
        if p is None:
            continue
        if p.source_modes is None:
            unknown.append(
                f"{name}: the server does not say whether it takes git_ref jobs (older rcm) — "
                "cannot check git and [[repos]] for it"
            )
        elif "git_ref" in p.source_modes:
            if p.repo is None:
                unknown.append(
                    f"{name}: the server does not say which repository its git_ref jobs use — "
                    "cannot check [[repos]] for it"
                )
            else:
                known[name] = dc.clean_text(p.repo, 64)
    return known, unknown


# ── 서버 답의 모양과 파싱 ────────────────────────────────────────────────────
#
# 서버 답이 사실이 되는 자리는 여기 한 곳이다(P3 3라운드 근본 원인). 답은 먼저 모양(`Shape`)을
# 보고 — 필수 칸이 없거나 null 이면 rcm 서버의 답이 아니다 — 그다음 타입이 정해진 사실(`Health` ·
# `Spec` · `Machines`)로 바꾼다. 뒤에서 판정하는 자리는 이 사실만 받는다. 사실 칸의 `None` 은
# 「서버가 말하지 않았다 = 모름」이고, 확정값으로 바꾸지 않는다 — 기본값을 넣는 것은 그 칸이
# 판정에 들지 않을 때뿐이고 그 자리에 이유를 적는다.


@dataclass(frozen=True)
class Shape:
    """서버 답에서 doctor 가 쓰는 칸의 모양. `required` 칸이 없거나 null 이면 그 답 전체가 rcm
    서버의 답이 아니다(남의 서비스의 `{"status":"ok"}`, `{}`). 필수가 아닌 칸이 없거나 null 이면
    모름이다 — 파싱이 `None` 으로 옮기고, 판정이 그 `None` 을 모름으로 다룬다. 있는데 타입이
    틀리면 답 전체를 알아볼 수 없는 답으로 둔다 — 쓰다가 터지거나, 문자열을 목록처럼 한 글자씩
    돌거나, `"yes"` 를 참으로 읽지 않게(P3 2라운드 HIGH)."""

    types: tuple[type, ...]
    keys: Mapping[str, Shape] = field(default_factory=dict)
    items: Shape | None = None  # 배열의 항목
    values: Shape | None = None  # 객체의 값(이름이 서버가 정한 것일 때)
    required: bool = False
    #: 이름 · 버전 · 종류처럼 비면 없는 것과 같은 문자열 — rcm 서버는 빈 문자열을 보내지 않는다
    #: (P3 4라운드 LOW)
    nonempty: bool = False


def _req(shape: Shape) -> Shape:
    return replace(shape, required=True)


_STR = Shape((str,))
_NAME = Shape((str,), nonempty=True)
_NUMBER = Shape((int, float))
_BOOL = Shape((bool,))
_COUNT = Shape((int,))
_STRS = Shape((list,), items=_STR)
_NAMES = Shape((list,), items=_NAME)
_GENERATION = Shape((str, int))
_PRESET = Shape(
    (dict,),
    {
        "name": _req(_NAME),
        "requires": _req(_NAMES),
        "env_passthrough": _req(_NAMES),
        "env": _req(Shape((dict,), values=_STR)),  # 환경 변수 값은 비어도 된다
        "pool": _NAME,
        "pools": _NAMES,
        "placement": _NAME,
        "checks": _NAMES,
        "source_modes": _NAMES,
        "repo": _NAME,
        "paths": _STRS,
        "needs_os": _STRS,
        "role": _BOOL,
        "unreachable_checks": Shape(
            (list,), items=Shape((dict,), {"name": _req(_NAME), "code": _req(_NAME)})
        ),
    },
)
# argv 의 뒤 인자는 빈 문자열일 수 있다 — 실행 파일(첫 항목)만 `parse_spec` 이 본다
_PROBE = Shape((dict,), {"name": _req(_NAME), "argv": _req(_STRS), "timeout_seconds": _NUMBER})
_TOOL = Shape((dict,), {"name": _req(_NAME), "docs": _STR, "install": Shape((dict,), values=_STR)})
_MACHINE = Shape(
    (dict,),
    {
        "id": _req(_NAME),
        "display_name": _STR,
        "kind": _req(_NAME),
        "pool": _NAME,
        "alive": _BOOL,
        "presets": Shape((dict,), values=Shape((dict,), {"state": _STR, "code": _STR})),
    },
)
#: 라우트 → 그 답의 모양. `reach` 가 답을 넘기기 전에 한 번 본다
ANSWER_SHAPES: dict[str, Shape] = {
    "/api/health": Shape(
        (dict,),
        {
            "ok": _req(_BOOL),
            "version": _req(_NAME),
            "error": _STR,
            "preset_env": Shape(
                (dict,),
                values=Shape(
                    (dict,),
                    {
                        "missing_tools": _req(_STRS),
                        "missing_passthrough": _req(_STRS),
                        # 어느 정의를 쟀는지 — 없으면(이 키를 모르는 서버) 그 프리셋은 모름이다
                        "digest": _STR,
                    },
                ),
            ),
            # 갈 수 있는 머신이 있는 프리셋 수 / 전체(M5t-a 결정 243). 없으면 옛 서버다
            "capacity": Shape(
                (dict,),
                {
                    "total": _req(_COUNT),
                    "reachable": _req(_COUNT),
                    "unreachable": _req(_NAMES),
                },
            ),
        },
    ),
    "/api/whoami": Shape((dict,), {"name": _STR, "kind": _req(_NAME), "admin": _BOOL}),
    "/worker/spec": Shape(
        (dict,),
        {
            "generation": _GENERATION,
            "probes": Shape((list,), items=_PROBE),
            "presets": _req(Shape((list,), items=_PRESET)),
            "tools": Shape((list,), items=_TOOL),
        },
    ),
    "/api/machines": Shape(
        (dict,),
        {"generation": _GENERATION, "machines": _req(Shape((list,), items=_MACHINE))},
    ),
}
_JSON_KIND = {dict: "an object", list: "an array", str: "a string", bool: "a boolean"}


def _json_kind(t: type) -> str:
    return _JSON_KIND.get(t, "a number")


def _fits(value: Any, types: tuple[type, ...]) -> bool:
    if isinstance(value, bool):  # bool 은 int 의 하위 형이다 — 숫자 칸에 참거짓을 받지 않는다
        return bool in types
    if isinstance(value, float) and not math.isfinite(value):  # JSON 의 NaN · Infinity
        return False
    return isinstance(value, types)


def shape_problem(value: Any, shape: Shape, where: str = "") -> str | None:
    """`value` 가 `shape` 에 맞지 않으면 어디가 어떻게 틀렸는지 한 줄(`presets[0].env is an
    array, not an object` · `version is missing`). 값은 넣지 않는다."""
    if not _fits(value, shape.types):
        got = "null or empty" if value is None else _json_kind(type(value))
        want = " or ".join(dict.fromkeys(_json_kind(t) for t in shape.types))
        return f"{where or 'the answer'} is {got}, not {want}"
    if shape.nonempty and isinstance(value, str) and not value.strip():
        return f"{where or 'the answer'} is empty"
    dot = f"{where}." if where else ""
    if isinstance(value, dict):
        for key, sub in shape.keys.items():
            if value.get(key) is None:
                if sub.required:
                    return f"{dot}{key} is missing"
                continue
            problem = shape_problem(value[key], sub, f"{dot}{key}")
            if problem:
                return problem
        if shape.values is not None:
            for key, item in value.items():
                problem = shape_problem(item, shape.values, f"{dot}{dc.clean_text(key, 64)}")
                if problem:
                    return problem
    if isinstance(value, list) and shape.items is not None:
        for i, item in enumerate(value):
            problem = shape_problem(item, shape.items, f"{where or 'the answer'}[{i}]")
            if problem:
                return problem
    return None


class AnswerUnreadable(Exception):
    """모양은 맞는데 값이 rcm 서버가 보낼 수 없는 것이다(빈 argv · 범위 밖 시한) — 답 전체를
    알아볼 수 없는 답으로 둔다. `ValueError` 가 아니다: `reach` 는 그것을 「JSON 아님」으로
    읽는다."""


@dataclass(frozen=True)
class Health:
    """`/api/health` 의 사실. `preset_env` 가 None 이면 서버가 자기 측정을 싣지 않았다(옛 서버)."""

    ok: bool
    version: str
    error: str | None
    preset_env: dict[str, PresetEnv] | None
    #: 갈 수 있는 머신이 있는 프리셋(M5t-a 결정 243). None 이면 서버가 말하지 않았다(옛 서버)
    capacity: Capacity | None = None
    #: 열린 그룹 홀드(M5t-b §4.8). None 이면 모른다 — 서버가 키를 싣지 않았거나(옛 서버) 못
    #: 읽었거나(null) 알아볼 수 없는 항목이 있었다
    holds: tuple[dict[str, Any], ...] | None = None


@dataclass(frozen=True)
class Capacity:
    """`/api/health` 의 `capacity` — 지금 갈 수 있는 머신이 있는 프리셋 수 / 전체 프리셋 수와 갈
    곳이 없는 프리셋 이름."""

    total: int
    reachable: int
    unreachable: tuple[str, ...]


@dataclass(frozen=True)
class PresetEnv:
    missing_tools: tuple[str, ...]
    missing_passthrough: tuple[str, ...]
    #: 서버가 잰 프리셋 정의의 지문(`dc.preset_env_digest`). None 이면 서버가 말하지 않았다
    digest: str | None = None


@dataclass(frozen=True)
class Whoami:
    kind: str
    #: 토큰 이름 — 워커 토큰이면 곧 워커 이름이다(M5t-b T19). 모르면 None
    name: str | None = None


@dataclass(frozen=True)
class SpecPreset:
    """`/worker/spec` 프리셋 하나. 판정에 쓰는 칸의 `None` 은 「서버가 말하지 않았다」이다 —
    `placement` 가 None 이면 옛 서버(TD5)라 `pool` 로 짐작하지 않는다."""

    name: str
    requires: tuple[str, ...]
    env_passthrough: tuple[str, ...]
    env: dict[str, str]
    placement: str | None
    pool: str | None
    pools: tuple[str, ...] | None
    checks: tuple[str, ...] | None
    unreachable: dict[str, str] | None
    source_modes: tuple[str, ...] | None
    repo: str | None
    #: 서버가 명세에 실은 절대 경로(M7). 없으면 옛 서버다
    paths: tuple[str, ...] | None = None
    #: 요구하는 운영체제 · 비밀이 필요한 역할 프리셋인가(M7 3라운드). 없으면 옛 서버다
    needs_os: tuple[str, ...] | None = None
    role: bool | None = None

    def entry(self) -> dict[str, Any]:
        """`dc.classify_preset` 가 읽는 칸 — 모르는 칸은 null 그대로다."""
        return {
            "name": self.name,
            "requires": list(self.requires),
            "placement": self.placement,
            "pool": self.pool,
            "pools": None if self.pools is None else list(self.pools),
            "checks": None if self.checks is None else list(self.checks),
            "source_modes": None if self.source_modes is None else list(self.source_modes),
            "repo": self.repo,
            "paths": None if self.paths is None else list(self.paths),
            "needs_os": None if self.needs_os is None else list(self.needs_os),
            "role": self.role,
        }


@dataclass(frozen=True)
class Spec:
    generation: str | None
    probes: tuple[Any, ...]  # config.Probe
    presets: tuple[SpecPreset, ...]
    hints: dict[str, dict[str, Any]]
    #: 프로브 이름 → 코디네이터의 기준값(M8). None 은 이 서버가 `reference` 를 아예 싣지 않는다 —
    #: 옛 서버다. 키는 있는데 값이 null 이면 그 프로브의 기준값만 모르는 것이다
    references: dict[str, str | None] | None = None
    #: 도구 이름 → 한 명령으로 맞추는 방법(`dc.tool_methods`)
    methods: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class Machine:
    """`/api/machines` 의 머신 하나. `pool` · `alive` · `presets` 의 None 은 모름(표시만 한다)."""

    id: str
    name: str
    kind: str
    pool: str | None
    alive: bool | None
    presets: dict[str, dict[str, str | None]] | None


@dataclass(frozen=True)
class Machines:
    generation: str | None
    machines: tuple[Machine, ...]


def _strs(value: list[Any] | None) -> tuple[str, ...] | None:
    return None if value is None else tuple(value)


def _generation(value: str | int | None) -> str | None:
    return None if value is None else dc.clean_text(value, 64) or None


def parse_health(answer: dict[str, Any]) -> Health:
    raw = answer.get("preset_env")
    preset_env = (
        None
        if raw is None
        else {
            name: PresetEnv(
                tuple(v["missing_tools"]), tuple(v["missing_passthrough"]), v.get("digest")
            )
            for name, v in raw.items()
        }
    )
    cap = answer.get("capacity")
    capacity = None
    if cap is not None:
        total, reachable, names = cap["total"], cap["reachable"], cap["unreachable"]
        if not 0 <= reachable <= total or len(names) != total - reachable:
            raise AnswerUnreadable("capacity does not add up")
        capacity = Capacity(total, reachable, tuple(dc.clean_text(n, 64) for n in names))
    return Health(
        answer["ok"],
        answer["version"],
        answer.get("error"),
        preset_env,
        capacity,
        parse_holds(answer.get("irreversible_holds")),
    )


#: `irreversible_holds` 항목의 칸(M5t-b §4.8, `core/status.hold_item_json`)
HOLD_KEYS = ("job_id", "preset", "group", "scope", "worker", "cause", "since")


def _hold_worker_readable(item: dict[str, Any]) -> bool:
    """홀드 항목의 `worker` 가 읽히나 — 키가 있고 문자열이거나 null(로컬 레인)이어야 한다."""
    return "worker" in item and (  # mutcheck: doctor-hold-missing-worker-read-as-local
        item["worker"] is None or isinstance(item["worker"], str)
    )


def parse_holds(raw: Any) -> tuple[dict[str, Any], ...] | None:
    """`/api/health` 의 `irreversible_holds` — 씻은 항목들. 모르면 None.

    홀드는 판정에 들지 않는다(종료 코드 규칙은 그대로, §4.8). 그래서 모양이 틀려도 답 전체를
    알아볼 수 없다고 하지 않고 홀드만 모름(None)으로 둔다. 알아볼 수 없는 항목 하나를 빼고
    나머지만 보이면 「여기에는 홀드가 없다」로 읽힐 수 있다 — 빼지 않는다."""
    if not isinstance(raw, list):
        return None
    out = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        job_id = item.get("job_id")
        if not isinstance(job_id, int) or isinstance(job_id, bool):
            return None
        if not isinstance(item.get("group"), str) or not item["group"].strip():
            return None
        # `worker: null` 은 서버의 로컬 레인이다 — 키가 없거나 다른 꼴이면 로컬과 구별할 수 없다.
        # 로컬로 읽으면 이 머신의 홀드를 놓치거나 남의 홀드를 제 것으로 읽는다(P6-1 G7)
        if not _hold_worker_readable(item):
            return None
        hold: dict[str, Any] = {"job_id": job_id}
        for key in HOLD_KEYS[1:]:
            value = item.get(key)
            hold[key] = dc.clean_text(value, 120) if isinstance(value, str) else None
        out.append(hold)
    return tuple(out)


def parse_whoami(answer: dict[str, Any]) -> Whoami:
    name = answer.get("name")
    shown = dc.clean_text(name, 64) if isinstance(name, str) else ""
    return Whoami(answer["kind"], shown or None)


def parse_spec(answer: dict[str, Any]) -> Spec:
    from remote_ci_monitor.config import PROBE_TIMEOUT_MAX, Probe

    probes = []
    # 프로브는 판정에 들지 않는다(시한 초과만 모름이다) — 칸이 없으면 잴 것이 없다
    raw_probes = answer.get("probes")
    for i, p in enumerate([] if raw_probes is None else raw_probes):
        timeout = p.get("timeout_seconds")
        timeout = 10 if timeout is None else timeout  # config.Probe 의 기본값
        if isinstance(timeout, float) or not 1 <= timeout <= PROBE_TIMEOUT_MAX:
            raise AnswerUnreadable(
                f"probes[{i}].timeout_seconds is not an integer from 1 to {PROBE_TIMEOUT_MAX}"
            )
        if not p["argv"] or not p["argv"][0].strip():
            raise AnswerUnreadable(f"probes[{i}].argv is empty")
        probes.append(Probe(name=p["name"], argv=tuple(p["argv"]), timeout_seconds=timeout))
    presets = []
    for p in answer["presets"]:
        far = p.get("unreachable_checks")
        presets.append(
            SpecPreset(
                name=p["name"],
                requires=tuple(p["requires"]),
                env_passthrough=tuple(p["env_passthrough"]),
                env=dict(p["env"]),
                placement=p.get("placement"),
                pool=p.get("pool"),
                pools=_strs(p.get("pools")),
                checks=_strs(p.get("checks")),
                unreachable=None
                if far is None
                else {dc.clean_text(c["name"], 64): dc.clean_text(c["code"], 64) for c in far},
                source_modes=_strs(p.get("source_modes")),
                repo=p.get("repo"),
                paths=_strs(p.get("paths")),
                needs_os=_strs(p.get("needs_os")),
                role=p.get("role"),
            )
        )
    tools = answer.get("tools")
    # 코디네이터의 기준값(M8) — 어느 프로브도 `reference` 키가 없으면 옛 서버다
    references: dict[str, str | None] | None = None
    if raw_probes is not None and (not raw_probes or any("reference" in p for p in raw_probes)):
        references = {
            dc.clean_text(p["name"], 64): (
                (dc.clean_text(p["reference"]) or None)
                if isinstance(p.get("reference"), str)
                else None
            )
            for p in raw_probes
        }
    return Spec(
        generation=_generation(answer.get("generation")),
        probes=tuple(probes),
        presets=tuple(presets),
        # 설치 안내는 표시만 한다 — 칸이 없으면 안내가 없을 뿐이다
        hints=dc.tool_hints([] if tools is None else tools),
        references=references,
        methods=dc.tool_methods([] if tools is None else tools),
    )


def parse_machines(answer: dict[str, Any]) -> Machines:
    out = []
    for m in answer["machines"]:
        raw = m.get("presets")
        verdicts = (
            None
            if raw is None
            else {name: {"state": v.get("state"), "code": v.get("code")} for name, v in raw.items()}
        )
        shown = m.get("display_name")
        out.append(
            Machine(
                id=m["id"],
                name=shown if shown is not None else m["id"],
                kind=m["kind"],
                pool=m.get("pool"),
                alive=m.get("alive"),
                presets=verdicts,
            )
        )
    return Machines(_generation(answer.get("generation")), tuple(out))


def plan_method(
    info: Mapping[str, Any] | None,
    reference: str | None,
    platform: str,
    described: frozenset[str],
) -> tuple[dict[str, Any] | None, str | None]:
    """도구 하나를 한 명령으로 맞추는 방법 — `(method, 거절한 까닭)`(M8 §4.4).

    방법이 없으면(`[[tools]]` 에 없음 · 이 OS 의 단계가 없음) `(None, None)` 이다 — 지어내지 않는다.
    있으면 `{version}` 을 코디네이터의 기준값에서 `version_capture` 로 뽑아 채운다(값은 꼴에 맞아야
    한다). 채운 단계마다 `config.tool_argv_problem` 으로 **다시 검사한다** — 서버가 거절했어야 할
    단계가 와도 실행 후보가 되지 않는다. 어긋나면 `(None, 까닭 한 줄)` 이다. 이 함수는 싣기만
    한다. 돌리는 것은 서브의 관리자가 허락한 뒤의 설치 프로그램이다."""
    from remote_ci_monitor.config import (
        TOOL_STEPS_MAX,
        TOOL_VERSION_RE,
        VERSION_PLACEHOLDER,
        bin_dir_problem,
        tool_argv_problem,
        version_capture_problem,
    )

    if info is None:
        return None, None
    keys = dc.os_keys(platform)
    used = next((k for k in keys if info["install_argv"].get(k)), None)
    if used is None:
        return None, None
    steps = info["install_argv"][used]
    if not 1 <= len(steps) <= TOOL_STEPS_MAX:
        return None, f"install_argv.{used} must be 1 to {TOOL_STEPS_MAX} steps"
    dirs_key = next((k for k in keys if info["bin_dirs"].get(k)), None)
    dirs = info["bin_dirs"][dirs_key] if dirs_key else []
    texts = [w for s in steps if isinstance(s, list) for w in s if isinstance(w, str)]
    texts += [d for d in dirs if isinstance(d, str)]
    version = None
    if any(VERSION_PLACEHOLDER in t for t in texts):
        capture = info["version_capture"]
        if capture is None:
            return None, "the steps need a version but the tool has no version_capture"
        if reference is None:
            return None, "the steps need a version but the coordinator sent no value to read"
        bad = version_capture_problem(capture)
        if bad:  # 서버의 말만 믿지 않는다 — 서브가 받은 값도 같은 함수로 본다
            return None, bad
        # 프로브 값은 최대 120 자다 — 앞 120 자만 훑어 검색 비용에 상한을 둔다
        found = re.search(capture, reference[: capcore.PROBE_VALUE_MAX])
        version = found.group(1) if found is not None and found.re.groups == 1 else None
        if version is None or not TOOL_VERSION_RE.match(version):
            return None, "the version read from the coordinator's value is not a plain version"
    fill = (lambda t: t.replace(VERSION_PLACEHOLDER, version)) if version else (lambda t: t)
    windows = wintools.is_windows(platform)  # mutcheck: win-tools-plan-method-ungated
    filled = []
    if windows:
        # Windows 는 메인이 준 단계를 실행하지 않는다 — 허용 표의 argv 만 싣는다(결정 779).
        # 표에 없는 단계는 까닭과 칠 명령이 붙은 거절이고, 관리자 여부도 표가 정한다(늘 아니오)
        words = [
            [fill(w) if isinstance(w, str) else w for w in s] if isinstance(s, list) else s
            for s in steps
        ]
        gated, why = wintools.gate_steps(words)
        if gated is None:
            return None, why
        filled = gated
    else:
        for n, step in enumerate(steps, 1):
            if not isinstance(step, list):
                return None, f"install_argv.{used} step {n} is not a list"
            step = [fill(w) if isinstance(w, str) else w for w in step]
            problem = tool_argv_problem(step, described)
            if problem:
                return None, f"install_argv.{used} step {n}: {problem}"
            filled.append(step)
    bins = []
    for d in dirs:
        d = fill(d) if isinstance(d, str) else d
        problem = bin_dir_problem(d, "windows" if windows else None)
        if problem:
            return None, f"bin_dirs.{dirs_key} {d!r} {problem}"
        bins.append(d)
    admin = False  # mutcheck: win-tools-admin-from-the-main
    if not windows:
        admin = used in info["install_admin"]
    return {"steps": filled, "admin": admin, "bin_dirs": bins}, None


#: 라우트 → 모양이 맞은 답을 사실로 바꾸는 함수
ANSWER_PARSERS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "/api/health": parse_health,
    "/api/whoami": parse_whoami,
    "/worker/spec": parse_spec,
    "/api/machines": parse_machines,
}


# ── 실행 ─────────────────────────────────────────────────────────────────────


@dataclass
class Options:
    role: str | None = None
    server: str | None = None
    config: str | None = None
    json: bool = False
    offline: bool = False
    shell_path: bool = False
    service_file: str | None = None


@dataclass
class Context:
    """바깥 세계 — CLI 가 채운다. 시험은 `cli.discover` 와 `cli._ls_remote_problem` 을 바꾼다."""

    environ: Mapping[str, str]
    discover: Callable[[float], list[Any]]
    #: (저장소 URL, git 실행 파일, 환경) → 문제 사유 또는 None — 서비스 PATH 의 git, 서비스 환경
    ls_remote: Callable[[str, str, Mapping[str, str]], str | None]
    worker_service_path: str
    out: Callable[[str], None] = print
    err: Callable[[str], None] = lambda m: say_err(m)


class _Run:
    """한 번의 진단 — 줄을 모으고 마지막에 문서 하나로 낸다."""

    def __init__(self, opts: Options, ctx: Context, role: str, home: str):
        self.opts, self.ctx, self.role = opts, ctx, role
        self.home = home  # 모르면 "" — 가리지 못할 뿐이다(`run` 이 그때는 재지 않는다)
        self.problems: list[str] = []
        self.undecided: list[str] = []
        self.warnings: list[str] = []
        self.requirements: list[dict[str, Any]] = []
        self.rows: list[dc.PresetRow] = []
        self.probes: dict[str, dict[str, Any]] = {}
        self.server: dict[str, Any] | None = None
        self.service: dict[str, Any] | None = None
        self.shell: dict[str, Any] | None = None
        self.remote: list[dict[str, Any]] | None = None
        self.measured_in = "none"
        self.host: dict[str, Any] = {}
        self.judged = False  # 프리셋 판정까지 갔나 — 못 갔으면 「올 프리셋 0개」 규칙을 걸지 않는다
        self.pool = dc.DEFAULT_POOL
        self._service_file: ServiceFile | None = None
        #: `server_config_target` 가 한 번 정한 `(경로, 덮어쓰기, 서비스가 가리킨 것인가)` (D4r)
        self._server_target: tuple[Path | str | None, dict[str, dict[str, Any]], bool] | None = None
        #: 서비스 파일 후보나 사람이 준 서비스 파일을 못 읽었다 — 서비스가 어느 설정으로 도는지
        #: 모른다
        self.service_unread = False
        self.path_known = True  # 서비스 PATH 를 아나 — 모르면 PATH 로 찾는 것은 재지 않는다
        #: 이 머신에 오는 git_ref 프리셋 → 저장소 이름(명세를 받았을 때만 안다)
        self.git_presets: dict[str, str] | None = None
        #: 판정에 쓰는 사실 가운데 서버가 말하지 않은 것 — `document` 가 「판정 못 함」 줄로 옮긴다.
        #: 행 · 프로브 · rcm 자신의 요구의 모름은 각자의 상태에서 따로 끌어낸다
        self.unknown: list[str] = []
        #: 모름(unknown)인 프로브 → 그 이유
        self.probe_why: dict[str, str] = {}
        #: 「설치할 것」 — 이 컴퓨터에 없거나 코디네이터와 버전이 다른 도구(M8). 종료 코드에 안 든다
        self.to_install: list[dict[str, Any]] = []
        #: 코디네이터와 견주지 못한 프로브(M8). 종료 코드에 들지 않는다
        self.versions_unknown: list[dict[str, str]] = []
        #: 어느 프리셋이 git_ref 인지 서버가 다 말하지 않았다(옛 서버 · 모르는 배치)
        self.unsure_git = False
        #: 시스템 서비스의 `User=` 를 이 머신이 모른다 — 그 이유 줄(모르면 None)
        self.service_user_unknown: str | None = None
        #: 이 머신에서 돈 잡의 열린 그룹 홀드(M5t-b §4.8). 역할이 worker · coordinator-worker 일
        #: 때만 채운다 — 모르면(서버에 못 닿음 · 옛 서버 · 다른 역할) None
        self.holds: list[dict[str, Any]] | None = None
        #: `--json` 의 `pairing`(M5t-c §4.6). 짝짓지 않은 설정 · coordinator 계열은 이 꼴 그대로
        self.pairing: dict[str, Any] = {
            "paired": False,
            "server_identity": None,
            "reason": None,
            "worker_state": None,
        }

    # ── 공통 ──

    def mask(self, text: str) -> str:
        return dc.mask_home(text, self.home)

    def host_facts(self, path: str | None) -> None:
        self.host = {**hostsample.host_facts(path=path), "rcm": __version__}

    def base_requirements(self, env: Mapping[str, str] | None = None) -> None:
        """rcm 자신의 요구. `python` 행은 doctor 를 실행한 Python 이다. 서비스 파일이 다른 Python
        으로 rcm 을 띄우면 그 Python 도 `service python` 행으로 잰다 — 못 재면 모름이다(P6 GAP
        X-python)."""
        platform: dict[str, Any] = {
            "platform": PLATFORM,
            "package_manager": self.host.get("package_manager"),
            "root": bool(self.host.get("root")),
        }
        self.requirements.append(
            python_requirement(python_version(), hasattr(tarfile, "data_filter"), **platform)
        )
        self.requirements.append(pairing_requirement())
        sf = self._service_file
        if sf is None or env is None:
            return
        python = service_interpreter(sf.program, env.get("PATH") if self.path_known else None)
        if python is None or os.path.realpath(python) == os.path.realpath(sys.executable):
            return
        if runner.tool_blocked(python):
            # CLT 없는 Mac 의 `/usr/bin/python3` shim — 실행하면 설치 창이 뜬다. 돌리지 않는다:
            # 그 서비스는 돌 수 없으니 FAIL 이다(batch 10 재확인 X-python shim). 안내는 rcm 이
            # 바라는 Python 설치다 — CLT 를 깔아 생기는 python3 가 3.11.4 이상이라는 보장은 없다
            self.requirements.append(
                requirement(
                    "service python",
                    "fail",
                    f"{self.mask(python)} is {runner.CLT_NOTE} ({SERVICE_PYTHON})",
                    "every role",
                    install_hint("python", **platform),
                )
            )
            return
        got = measure_python(python, env)
        if got is None:
            self.requirements.append(
                requirement(
                    "service python",
                    "unknown",
                    f"cannot run {self.mask(python)} to read its version ({SERVICE_PYTHON})",
                    "every role",
                )
            )
            return
        version, has_filter = got
        self.requirements.append(
            python_requirement(
                version, has_filter, name="service python", who=SERVICE_PYTHON, **platform
            )
        )

    @staticmethod
    def found_where(found: Any) -> str:
        """mDNS 로 찾은 서버의 이름과 주소 — 한 줄로 정리한다. 이름은 LAN 의 TXT 레코드에서 온다:
        ESC · 줄바꿈 · bidi 가 남으면 R1 을 지키는 질문 위에서 줄을 지우거나 가짜 질문 줄을 만든다
        (P6 GAP X-mdns)."""
        return f"{dc.clean_text(found.name, 64)} ({dc.clean_text(found.address, 200)})"

    def confirm(self, found: Any) -> bool:
        """mDNS 로 찾은 서버 — 사람이 확인하기 전에는 어떤 요청도 보내지 않는다(TD10 · TD28)."""
        where = self.found_where(found)
        if not is_tty():
            self.undecided.append(
                f"server {where} was found on this network and nobody confirmed it — "
                "pass --server URL or run rcm doctor in a terminal"
            )
            return False
        if not ask(f"Use the rcm server {where} found on this network?"):
            self.undecided.append(f"server {where} was not confirmed")
            return False
        return True

    def discover(self, server_name: str = "") -> Any | None:
        found = list(self.ctx.discover(DISCOVER_SECONDS))
        want = server_name.strip()
        picks = [f for f in found if f.name == want] if want else found
        if not picks:
            self.undecided.append("no rcm server found on this network — pass --server URL")
            return None
        if len(picks) > 1:
            names = ", ".join(self.found_where(f) for f in picks)
            raise DoctorUsage(f"several rcm servers on this network: {names} — pass --server URL")
        return picks[0] if self.confirm(picks[0]) else None

    # ── 짝짓기 (M5t-c §4.3 `auto` 표 · §4.6 `rcm doctor`) ──

    def proving_server(self, pair_secret: str, who: str) -> str | None:
        """짝지은 `auto`(A6 · A9): 찾은 후보 최대 8개에 hello, J1 이 정확히 하나면 그 URL —
        사람에게 묻지 않는다(hello 통과가 확인을 대신한다, 결정 310 · 315). 0개 · 둘 이상이면
        `undecided` 한 줄과 None. 토큰은 나가지 않는다."""
        from remote_ci_monitor.client import PairGate
        from remote_ci_monitor.remote_worker import PAIR_DISCOVERY_MAX

        found = list(self.ctx.discover(DISCOVER_SECONDS))
        urls = list(dict.fromkeys(str(f.address).rstrip("/") for f in found if f.address))
        proved = []
        for url in urls[:PAIR_DISCOVERY_MAX]:
            if PairGate(url, pair_secret).hello_at(url).verdict == "ok":
                proved.append(url)
        if len(proved) == 1:
            return proved[0]
        self.pairing.update(
            server_identity="unknown",
            reason="discovery_ambiguous" if proved else "discovery_none",
        )
        self.undecided.append(
            f"several servers prove this {who}'s identity — a copied data_dir is not supported"
            " (decision 289)"
            if proved
            else f"no server on this network proves this {who}'s identity — pass --server URL"
        )
        return None

    def verify_server(self, gate: Any, role: str, *, record: bool = True) -> bool:
        """짝지은 설정의 hello 하나(A10 — 토큰 요청 앞). J1 이면 참. J2 · J3 은 `problems`, J4 ·
        J5 는 `undecided` 이고 토큰 요청은 보내지 않는다(§4.6)."""
        from remote_ci_monitor.client import client_hello_sentence

        h = gate.hello()
        identity, reason = HELLO_STATE.get(h.verdict, ("unknown", "hello_unrecognized"))
        if record:  # 코디네이터 역할은 `pairing` 을 채우지 않는다(그 역할은 짝짓지 않는다)
            self.pairing.update(server_identity=identity, reason=reason)
        if identity == "verified":
            return True
        if self.server is not None:
            self.server["state"] = "not verified"
        if identity == "failing":
            self.problems.append(client_hello_sentence(h, role=role))
        else:
            what = str(h.status) if h.status else "no answer"
            self.undecided.append(
                f"cannot verify the server at {h.dialed} ({what}) — no token was sent"
            )
        return False

    def worker_state(self, cfg: Any) -> None:
        """짝지은 워커가 남긴 상태 파일(§4.3 읽는 표) → `pairing.worker_state` 와 그 행의 자리
        (`warnings` · `undecided` · `problems`)."""
        from remote_ci_monitor import pair_state

        j = pair_state.judge_now(cfg.data_path, cfg.pair_id)
        self.pairing["worker_state"] = {
            "state": j.json_state,
            "text": j.text,
            "updated_at": j.updated_at,
        }
        bucket = {"warnings": self.warnings, "undecided": self.undecided}.get(j.bucket or "")
        if j.bucket == "problems":
            bucket = self.problems
        if bucket is not None:
            bucket.append(f"worker state: {j.text}")

    def check_url(self, url: str, origin: Path | None) -> None:
        """설정이나 플래그로 받은 서버 주소는 http(s) 여야 한다 — 아니면 urllib 이 요청을 만들다
        터진다. 어디서 온 값인지(파일 이름 · 플래그)를 보이는 사용법 오류다."""
        if not url or url.startswith(("http://", "https://")):
            return
        where = "--server" if self.opts.server else (self.mask(str(origin)) if origin else "")
        where = where or "the environment"
        raise DoctorUsage(f"{where}: server must start with http:// or https://")

    def server_doc(self, url: str, found_by: str, state: str) -> dict[str, Any]:
        self.server = {
            "url": url,
            "found_by": found_by,
            "state": state,
            "generation": None,
            "version": None,
        }
        return self.server

    def answered(self, health: Health) -> None:
        """`/api/health` 가 왔다. 503 `ok: false`(janitor 멈춤 · 워커 down)에도 본문은 오지만
        서버가 성한 것은 아니다 — `state` 를 ok 로 적지 않고 이유를 경고로 보인다. 이 머신의
        판정은 그대로다."""
        assert self.server is not None
        version = dc.clean_text(health.version, 64) or None
        if not health.ok:
            self.server.update(state="not ok", version=version)
            why = "no reason given" if health.error is None else dc.clean_text(health.error, 120)
            self.warnings.append(f"the server answers but reports a problem: {why}")
        else:
            self.server.update(state="ok", version=version)

    def reach(self, call: Callable[[], Any], route: str, token_hint: str) -> tuple[bool, Any]:
        """GET 하나. 닿지 않거나 401 · 옛 서버면 판정 못 함(종료 3)으로 적고 (False, None).

        답이 JSON 이 아니거나(틀린 포트의 HTML · 빈 본문) 그 라우트의 모양(`ANSWER_SHAPES`)에
        맞지 않으면 — 필수 칸이 없거나 null 이어도 — 판정 못 함이다. 맞으면 그 라우트의 파서
        (`ANSWER_PARSERS`)가 타입이 정해진 사실로 바꿔 돌려준다. 서버 답이 사실이 되는 자리는
        여기 한 곳이다 — 뒤에서 판정하는 자리는 날 dict 를 읽지 않는다."""
        from remote_ci_monitor.client import ClientError

        assert self.server is not None
        try:
            answer = call()
        except ValueError:  # JSON 이 아니다(UnicodeDecodeError 도 ValueError 다)
            why: str | None = "not JSON"
        except ClientError as e:
            if e.status == 0:
                self.undecided.append(f"cannot reach {self.server['url']}")
                self.server["state"] = "unreachable"
            elif e.status in (401, 403):
                self.undecided.append(f"the server refused the token ({e.status}) — {token_hint}")
                self.server["state"] = "token refused"
            elif e.status == 404:
                self.undecided.append(f"the server has no {route} (older rcm)")
            else:
                self.undecided.append(f"the server answered {e.status}: {dc.clean_text(e.message)}")
            return False, None
        else:
            why = shape_problem(answer, ANSWER_SHAPES[route])
            if why is None:
                try:
                    return True, ANSWER_PARSERS[route](answer)
                except AnswerUnreadable as e:
                    why = str(e)
        self.undecided.append(
            f"{self.server['url']} gave {route} an answer rcm cannot read ({why}) — check that "
            "the URL and port are the rcm server's"
        )
        self.server["state"] = "unreadable answer"
        return False, None

    def document(self) -> dict[str, Any]:
        """종료 코드는 사실에서 끌어낸다. 「판정 못 함」은 손으로 적은 줄(닿지 않음 · 토큰 ·
        서비스 파일)에 더해, 모름인 행 · 프로브 · rcm 자신의 요구와 서버가 말하지 않은 사실에서
        나온다 — 읽는 자리마다 종료 3 을 기억해 넣지 않아도 된다. 「문제」는 확정된 사실(빠진 도구 ·
        FAIL 요구 · 아무 프리셋도 오지 않음)에서만 나온다."""
        rows = self.rows
        if self.judged and self.role in (dc.ROLE_WORKER, dc.ROLE_COORDINATOR_WORKER):
            reason = dc.no_jobs_reason(rows, self.pool)
            if reason:
                self.problems.append(reason)
        undecided = list(self.undecided)
        undecided += dc.unknown_rows(rows)
        undecided += [f"probe {name}: {why}" for name, why in self.probe_why.items()]
        undecided += [
            f"{r['name']}: {r['detail']}" for r in self.requirements if r["state"] == "unknown"
        ]
        undecided += self.unknown
        undecided = list(dict.fromkeys(undecided))
        problems = dc.preset_problems(rows) + self.problems
        problems += [
            f"{r['name']}: {r['detail']}" for r in self.requirements if r["state"] == "fail"
        ]
        warnings = list(self.warnings)
        warnings += [f"{r.name}: {r.warn}" for r in rows if r.warn]
        warnings += [
            f"{r['name']}: {r['detail']}" for r in self.requirements if r["state"] == "warn"
        ]
        code = dc.decide_exit(problems, undecided)
        # 키는 늘 있다 — 모르는 값은 키를 빼지 않고 null 이다(위임 결정 J). 읽는 쪽은 모르는 키를
        # 무시한다(docs/operating.md)
        doc: dict[str, Any] = {
            "doctor_version": dc.DOCTOR_VERSION,
            "role": self.role,
            "measured_in": self.measured_in,
            "host": self.host,
            "server": self.server,
            "service": self.service,
            "shell": self.shell,
            "rcm_requirements": self.requirements,
            "presets": [r.to_json() for r in rows],
            "probes": self.probes,
            "remote_machines": self.remote,
            "summary": dc.summary(rows),
            "problems": problems,
            "undecided": undecided,
            "warnings": warnings,
            "exit": code,
            # 이 머신의 그룹 홀드(M5t-b §4.8). 종료 코드에는 들지 않는다 — 「이 머신이 무엇을 할
            # 수 있나」의 질문이 아니다. 키만 더했다(doctor_version 1)
            "irreversible_holds": self.holds,
            # 짝짓기(M5t-c §4.6). 키만 더했다(doctor_version 1)
            "pairing": self.pairing,
            # 한 명령으로 맞추기(M8 §4.4). 종료 코드에 들지 않는 두 목록이고 워커 역할만 채운다.
            # 키만 더했다(doctor_version 1)
            "to_install": self.to_install,
            "versions_unknown": self.versions_unknown,
        }
        return doc

    # ── 서비스 환경 ──

    def default_worker_dir(self) -> Path:
        """기본 설정 폴더. `--config` 를 줬으면 옛 자리 안내는 찍지 않는다."""
        from remote_ci_monitor.config import user_config_dir

        with paths.quiet() if self.opts.config else contextlib.nullcontext():
            return user_config_dir("worker.toml")

    def windows_service_env(self) -> dict[str, str]:
        """부팅 작업이 받을 환경(§4.8) — 레지스트리의 시스템 PATH 와 사용자 PATH, Windows 가 늘 주는
        변수. 터미널의 PATH 로는 재지 않는다. 그 창에만 있는 값이 섞인다.

        작업 파일은 환경을 싣지 않으므로 파일을 못 읽어도 PATH 는 안다."""

        skipped: list[ServiceFileUnreadable] = []
        sf = None
        config = Path(self.opts.config).expanduser().absolute() if self.opts.config else None
        try:
            sf = pick_service_file(
                self.opts.service_file,
                self.role,
                home=Path(self.home),
                config_dir=self.default_worker_dir(),
                unreadable=skipped,
                config_file=config,
            )
        except ServiceFileUnreadable as e:
            skipped.append(e)
        for e in skipped:
            where = self.mask(str(e.path))
            self.undecided.append(
                f"cannot read the service file {where}: {e.reason} — write it again with rcm setup "
                "or pass --service-file PATH"
            )
        if sf is not None and sf.launch is None:
            self.undecided.append(
                f"cannot tell which rcm command the service file {self.mask(str(sf.path))} "
                "starts, so its config is unknown — use a task rcm setup wrote"
            )
        env = winrules.base_env(self.ctx.environ)
        system, user = registry_paths()
        if system is None or user is None:
            lost = " and the ".join(
                name for name, path in (("system", system), ("user", user)) if path is None
            )
            self.undecided.append(
                f"the service PATH is unknown — rcm cannot read the {lost} Path in the registry"
            )
        else:
            env["PATH"] = join_paths(system, user)  # mutcheck: win-doctor-shell-path
        self.path_known = "PATH" in env
        self.service_unread = bool(skipped)
        shown = sf.path if sf is not None else (skipped[0].path if skipped else None)
        self.service = {
            "file": self.mask(str(shown)) if shown else None,
            "manager": dc.TASK,
            "path": self.mask(env["PATH"]) if self.path_known else None,
            "env_names": [],
        }
        self._service_file = sf
        if self.opts.shell_path:
            path = winrules.env_get(self.ctx.environ, "PATH") or ""
            self.shell = {"path": self.mask(path)}
        return env

    def service_env(self) -> dict[str, str]:
        if PLATFORM == "win32":
            return self.windows_service_env()

        skipped: list[ServiceFileUnreadable] = []
        broken: ServiceFileUnreadable | None = None
        try:
            sf = pick_service_file(
                self.opts.service_file,
                self.role,
                home=Path(self.home),
                config_dir=self.default_worker_dir(),
                unreadable=skipped,
                # 준 설정의 설치가 쓰는 서비스 파일을 먼저 본다(온보딩 시험 OB2)
                config_file=(
                    Path(self.opts.config).expanduser().absolute() if self.opts.config else None
                ),
            )
        except ServiceFileUnreadable as e:
            sf, broken = None, e
        for e in [*skipped, *([broken] if broken else [])]:
            # 못 읽은 파일은 「판정 못 함」이다 — traceback 도 조용한 무시도 아니다(P3 HIGH)
            self.undecided.append(
                f"cannot read the service file {self.mask(str(e.path))}: {e.reason} — fix it "
                "or pass --service-file PATH"
            )
        #: 사람이 준 파일인데 띄우는 명령을 rcm 의 하위 명령으로 풀지 못했다(`env PATH=… rcm` ·
        #: `sh -c`) — 그 실행이 받는 PATH 와 읽는 설정을 모른다(검증 사이클 2 의 1라운드 MED 3)
        unresolved = bool(self.opts.service_file) and sf is not None and sf.launch is None
        if sf is not None:
            for where in sf.unreadable_lines:
                self.undecided.append(
                    f"cannot read {where} of the service file "
                    f"{self.mask(str(sf.path))} — fix that line"
                )
            for where in sf.unfollowed:
                # 그 줄이 바꾸는 값을 모른다 — 판정 못 함이다(P3 2라운드 MED)
                advice = (
                    "write the paths out in full"
                    if "(ExecStart=)" in where
                    else "write the values out in Environment= lines"
                )
                self.undecided.append(
                    f"cannot read {where} (service file {self.mask(str(sf.path))}) — {advice}"
                )
            if unresolved:
                self.undecided.append(
                    f"cannot tell which rcm command the service file {self.mask(str(sf.path))} "
                    "starts, so its PATH and config are unknown — start the rcm executable "
                    "itself with arguments rcm accepts"
                )
        manager = sf.manager if sf else (dc.LAUNCHD if PLATFORM == "darwin" else dc.SYSTEMD)
        #: 서버 역할인데 서비스 파일이 하나도 없다 — 서버가 어느 PATH 로 도는지 모른다
        no_server_file = (
            sf is None
            and broken is None
            and not skipped
            and self.role in (dc.ROLE_COORDINATOR, dc.ROLE_COORDINATOR_WORKER)
        )
        if broken is not None:
            # 사람이 준 파일을 못 읽었다 — 그 PATH 를 모르므로 기본 PATH 로 재지 않는다
            manager = dc.LAUNCHD if broken.path.suffix == ".plist" else dc.SYSTEMD
            env = dc.clean_env(manager, self.ctx.environ, {})
            env.pop("PATH", None)
        elif sf is not None:
            env = dc.clean_env(manager, self.run_user_env(sf), sf.env)
            if sf.path_unknown or unresolved:
                env.pop("PATH", None)
        elif skipped:
            # 후보를 못 읽어 고른 파일이 없다 — 그 파일의 PATH 를 모른다. 기본 PATH 를 짐작하는
            # 것은 후보가 하나도 없을 때뿐이다(P3 3라운드 HIGH)
            env = dc.clean_env(manager, self.ctx.environ, {})
            env.pop("PATH", None)
        elif no_server_file:
            # 워커의 서비스 PATH(`WORKER_SERVICE_PATH`)는 `rcm init worker` 가 쓰는 워커의 것이다 —
            # 서버의 PATH 로 짐작하지 않는다(P3 사이클 2 r2 검증자 1 #1)
            env = dc.clean_env(manager, self.ctx.environ, {})
            env.pop("PATH", None)
        else:
            env = dc.clean_env(
                manager, self.ctx.environ, {}, default_path=self.ctx.worker_service_path
            )
        self.path_known = "PATH" in env
        self.service_unread = bool(skipped) or broken is not None
        shown = sf.path if sf is not None else (broken.path if broken is not None else None)
        self.service = {
            "file": self.mask(str(shown)) if shown else None,
            "manager": manager,
            "path": self.mask(env["PATH"]) if self.path_known else None,
            "env_names": sf.env_names if sf else [],
        }
        self._service_file = sf
        if self.service_user_unknown is not None:
            self.undecided.append(self.service_user_unknown)
        if no_server_file:
            self.undecided.append(
                "no service file for the rcm server was found (the user and system places for "
                "launchd and systemd) — rcm cannot tell the PATH the server runs with; pass "
                "--service-file PATH"
            )
        elif (
            not self.path_known
            and broken is None
            and not skipped
            and not (sf and sf.path_unknown)
            and not unresolved
        ):
            # systemd 의 기본 PATH 는 배포판마다 다르다 — 추정해서 재면 없는 「빠짐」을 지어낸다
            self.undecided.append(
                "the service file sets no PATH and systemd's default differs between "
                "distributions — add Environment=PATH=… to the service file"
            )
        elif self.path_known and sf is not None and sf.program and os.path.isabs(sf.program):
            own_bin = os.path.dirname(sf.program)
            if own_bin in env["PATH"].split(":"):
                self.warnings.append(
                    f"{self.mask(own_bin)} (where the service's rcm lives) is on the service "
                    "PATH — a preset's python3 becomes that venv's; keep the absolute path to "
                    "rcm in the service file and drop it from PATH (docs/operating.md)"
                )
        want = ROLE_COMMANDS.get(self.role)
        if (
            self.opts.service_file
            and sf is not None
            and want
            and sf.command != want
            and not unresolved
        ):
            # 사람이 고른 파일이라 거르지 않는다 — 그 파일로 재되 다른 역할의 파일이라고 알린다(E1)
            self.warnings.append(
                f"{self.service['file']} starts rcm {sf.command or '(no command)'}, not rcm "
                f"{want} — measured with it as given"
            )
        if self.opts.shell_path:
            self.shell = {"path": self.mask(self.ctx.environ.get("PATH", ""))}
        return env

    def run_user_env(self, sf: ServiceFile) -> Mapping[str, str]:
        """서비스 관리자가 그 프로세스에 주는 사용자 변수(HOME · USER · LOGNAME · SHELL)의 출처.
        사용자 자리의 파일이면 이 사용자(doctor 의 환경)다. 시스템 자리의 파일이면 `User=` ·
        `UserName`(없으면 root)의 것이다 — 이 머신이 그 사용자를 모르면 그 변수는 없고 홈을
        모른다(P3 사이클 2 r2 검증자 1 #1)."""
        if not sf.system:
            return self.ctx.environ
        name = sf.run_user or "root"
        found = None if "%" in name else lookup_user(name)
        if found is None:
            self.service_user_unknown = (
                f"the service file {self.mask(str(sf.path))} runs rcm as user "
                f"{dc.clean_text(name, 64)}, whom this machine does not know — rcm cannot tell "
                "its home folder"
            )
            return {}
        user, home, shell = found
        return {"HOME": home, "USER": user, "LOGNAME": user, "SHELL": shell}

    # ── 설정: 서비스가 읽는 것 ──

    def service_launch(self) -> dict[str, Any] | None:
        """서비스가 rcm 을 띄우는 인자(`rcm_launch`). 서비스 파일이 하나도 없으면 None — 표준 자리의
        설정을 쓴다. 후보나 사람이 준 파일을 못 읽어 고른 파일이 없으면 그 서비스가 어느 설정으로
        도는지 모른다(`ConfigUnknown`). 다른 역할의 파일을 사람이 줬으면(E1) 그 인자는 쓰지 않는다.
        """
        sf = self._service_file
        if sf is None:
            if self.service_unread:
                raise ConfigUnknown(
                    "cannot tell which config the service starts with — its service file could "
                    "not be read (pass --config PATH)"
                )
            return None
        if sf.launch is None or sf.command != ROLE_COMMANDS.get(self.role):
            if self.opts.service_file and sf.launch is None:
                # 사람이 준 파일의 명령을 풀지 못했다 — 표준 자리의 설정으로 재지 않는다(MED 3)
                raise ConfigUnknown(
                    "cannot tell which config the service starts with — rcm cannot read its "
                    "command (pass --config PATH)"
                )
            return None
        if sf.launch_unexpanded:
            raise ConfigUnknown(
                "cannot tell which config the service starts with — its ExecStart= line has a "
                "systemd specifier rcm does not expand (see above)"
            )
        return sf.launch

    def service_config_path(self, raw: str) -> Path:
        """서비스 인자의 `--config` — rcm 은 `~` 를 그 서비스의 홈으로 푼다. 상대 경로는 서비스의
        작업 폴더에 달렸으므로 모른다."""
        p = Path(raw).expanduser()
        if not p.is_absolute():
            raise ConfigUnknown(
                f"the service starts rcm with a relative --config ({self.mask(raw)}) — rcm cannot "
                "tell its working directory (write the absolute path in the service file)"
            )
        return p

    def config_unknown(self, error: Exception) -> ConfigUnknown:
        return ConfigUnknown(
            f"cannot read the config the service starts with: {dc.hide_home(str(error), self.home)}"
            " — fix it or pass --config PATH"
        )

    def compare_config(self) -> None:
        """사람이 준 `--config` 로 잰다. 서비스가 다른 파일로 뜨면 알린다 — 그 서비스가 읽는 것은
        그 파일이다."""
        try:
            launch = self.service_launch()
        except ConfigUnknown:
            return
        theirs = None if launch is None else launch.get("config")
        if not theirs or self.opts.config is None:
            return
        mine = Path(self.opts.config).expanduser()
        if not Path(theirs).expanduser().is_absolute():
            # 서비스의 상대 경로는 서비스의 작업 폴더에 달렸다 — doctor 가 선 폴더로 풀어 「같은
            # 파일」이나 「다른 파일」이라고 말하지 않는다(검증 사이클 2 의 1라운드 LOW)
            self.warnings.append(
                f"the service starts rcm with a relative --config ({self.mask(theirs)}) — rcm "
                f"cannot tell whether that is {self.mask(str(mine))}; measured with the file given"
            )
            return
        if Path(theirs).expanduser().resolve() != mine.resolve():
            # 찾은 서비스는 이 설정을 쓰지 않는다 — 시험 설치 옆의 운영 서비스일 수 있다. 「the
            # service」 만 말하면 그 서비스가 자기 것인지 알 수 없었다(온보딩 시험 OB2). 라벨과
            # 파일을 대고 다른 설치의 설정이라고 말한다. 판정 · `--json` 의 키는 그대로다
            sf = self._service_file
            label = sf.path.stem if sf is not None else "the service"
            shown = self.mask(str(mine))
            if self.opts.service_file:
                # 사람이 준 파일 하나만 봤다 — 「이 설정으로 뜨는 서비스가 없다」는 과장이다(PR #277
                # 검토 LOW). 그 파일이 다른 설정으로 뜬다고만 말한다
                self.warnings.append(
                    f"the given service file ({self.service['file']}) starts rcm with --config "
                    f"{self.mask(theirs)}, not {shown}; {shown} was measured as given"
                )
                return
            self.warnings.append(
                f"no service starts rcm with --config {shown} — {label} "
                f"({self.service['file']}) starts rcm with --config {self.mask(theirs)}, another "
                f"install's config; {shown} was measured as given"
            )

    def config_dirs(self, env: Mapping[str, str], name: str) -> list[Path]:
        """서비스가 설정을 찾는 폴더(`rcm` 의 `user_config_dir` 와 같은 규칙). 서비스 파일이 있으면
        그 서비스 환경의 `XDG_CONFIG_HOME`, 없으면 서비스 홈의 `.config` 다 — doctor 셸의
        `XDG_CONFIG_HOME` 이 아니다(검증 사이클 2 의 1라운드 HIGH 2). 서비스 파일이 없으면 `rcm
        init` 이 쓰는 자리(`user_config_dir`)다. 둘째 항목은 서버의 옛 자리 `~/.config/rcm` 이다."""
        from remote_ci_monitor.config import user_config_dir

        if self._service_file is None:
            first = user_config_dir(name)
            legacy = paths.legacy_config_dir(home=Path(self.home))
        else:
            home = env.get("HOME") or ""
            if not home:
                if self._service_file.system:
                    # 시스템 서비스가 도는 사용자의 홈을 모른다 — doctor 의 홈으로 찾지 않는다
                    raise ConfigUnknown(
                        "cannot tell where the service looks for its config — rcm does not know "
                        "the home folder of the user it runs as (pass --config PATH)"
                    )
                home = self.home
            xdg = env.get("XDG_CONFIG_HOME") or ""
            if xdg.startswith("~"):
                xdg = home + xdg[1:]
            legacy = paths.legacy_config_dir(home=Path(home))
            first = Path(xdg) / "rcm" if xdg else legacy
            if not first.is_absolute():
                raise ConfigUnknown(
                    "the service's XDG_CONFIG_HOME is not an absolute path — rcm cannot tell "
                    "where it looks for its config (pass --config PATH)"
                )
        return [first] if first == legacy else [first, legacy]

    def service_workdirs(self) -> list[str]:
        """`rcm serve` 가 `./rcm.toml` 을 찾는 폴더 — 서비스의 작업 폴더. 적혀 있지 않으면 관리자의
        기본값이다: launchd 는 `/`, systemd 는 사용자 유닛이면 홈 · 시스템 유닛이면 `/` 라서 어느
        쪽인지 모르는 유닛은 둘 다다. 적혀 있는데 풀지 못하면 모른다(`ConfigUnknown`)."""
        sf = self._service_file
        assert sf is not None
        if sf.workdir_unknown:
            raise ConfigUnknown(
                "cannot tell the service's working directory, where rcm serve looks for "
                "rcm.toml — write an absolute WorkingDirectory or --config in the service file"
            )
        if sf.workdir:
            return [sf.workdir]
        if sf.manager == dc.LAUNCHD or sf.system:
            # launchd 와 시스템 유닛의 기본 작업 폴더는 `/` 다(systemd.exec 「WorkingDirectory=」)
            return [LAUNCHD_DEFAULT_WORKDIR]
        home = self.home
        return [home] if sf.user_unit else ["/", home]

    def service_server_config(
        self, launch: dict[str, Any], env: Mapping[str, str]
    ) -> tuple[Path | None, bool]:
        """서비스의 `rcm serve` 가 고르는 설정과, 그것을 서비스가 가리켰는지 — `--config` → 서비스
        환경의 `RCM_CONFIG` → 서비스 작업 폴더의 `rcm.toml` → 표준 자리(`find_server_config` 의
        순서). doctor 셸의 `RCM_CONFIG` 와 doctor 가 선 폴더는 보지 않는다(검증 사이클 2 의
        1라운드 HIGH 2)."""
        raw = launch.get("config") or env.get("RCM_CONFIG")
        if raw:
            return self.service_config_path(raw), True
        dirs = self.service_workdirs()
        found = [Path(d) / "rcm.toml" for d in dirs if (Path(d) / "rcm.toml").is_file()]
        if found and len(dirs) > 1:
            raise ConfigUnknown(
                f"{self.mask(str(found[0]))} may be the server's config — rcm cannot tell whether "
                "the unit runs from that folder (write WorkingDirectory= or --config in the "
                "service file)"
            )
        if found:
            return found[0], True
        return self.standard_server_config(env), False

    def standard_server_config(self, env: Mapping[str, str]) -> Path | None:
        """표준 자리의 `server.toml` — 서비스의 설정 폴더(`config_dirs`) 순서대로 처음 있는 것."""
        return next(
            (
                d / "server.toml"
                for d in self.config_dirs(env, "server.toml")
                if (d / "server.toml").is_file()
            ),
            None,
        )

    def worker_config(self, env: Mapping[str, str]) -> Any:
        """워커의 설정 — `rcm worker` 가 고르는 것과 같은 것(`cli._worker_config`). `--config` 가
        먼저, 없으면 서비스 인자의 `--config` · `--server` · `--pool` · `--lanes`, 그것도 없으면
        서비스의 설정 폴더(`config_dirs`)의 `worker.toml`. 서비스가 가리키는 파일을 못 읽은 것은
        사용법 오류가 아니라 모름이다."""
        from remote_ci_monitor.config import ConfigError, load_worker_config

        path: Path | str | None = self.opts.config
        overrides: dict[str, Any] = {}
        from_service = False
        if path is None:
            launch = self.service_launch()
            default = self.config_dirs(env, "worker.toml")[0] / "worker.toml"
            if launch is not None:
                overrides = {k: launch.get(k) for k in ("server", "pool", "lanes")}
                if launch.get("config"):
                    path, from_service = self.service_config_path(launch["config"]), True
                elif launch.get("server") is None and default.is_file():
                    path = default  # `rcm worker` 도 `--server` 없이 뜨면 이 파일을 읽는다
            elif default.is_file():
                path = default
        else:
            self.compare_config()
        if self.opts.server:
            overrides["server"] = self.opts.server
        try:
            return load_worker_config(path, overrides=overrides)
        except ConfigError as e:
            if from_service:
                raise self.config_unknown(e) from e
            raise DoctorUsage(str(e)) from e

    def server_config_target(
        self, env: Mapping[str, str]
    ) -> tuple[Path | str | None, dict[str, dict[str, Any]], bool]:
        """`rcm serve` 가 읽을 설정 파일의 자리 — `(경로, 덮어쓰기, 서비스가 가리킨 것인가)`. 파일은
        읽지 않는다. 서버 작업 행이 어느 설정인지 알고 견주도록(D4r) `server_config` 와
        `windows_rows` 가 함께 쓰므로 한 번만 정한다(`compare_config` 의 줄이 두 번 안 나온다)."""
        if self._server_target is not None:
            return self._server_target
        path: Path | str | None = self.opts.config
        overrides: dict[str, dict[str, Any]] = {}
        from_service = False
        if path is None:
            launch = self.service_launch()
            sf = self._service_file
            if launch is not None and sf is not None:
                if sf.unfollowed or sf.unreadable_lines:
                    # 따라가지 않는 줄(`EnvironmentFile=`)이 `RCM_CONFIG` · `RCM_SERVER_PORT` 를 줄
                    # 수 있다 — 그 서버가 어느 설정 · 포트로 도는지 모른다
                    raise ConfigUnknown(
                        "cannot tell which config and port the server's service uses — its service "
                        "file has lines rcm does not read (see above)"
                    )
                overrides = {"server": {"bind": launch.get("bind"), "port": launch.get("port")}}
                path, from_service = self.service_server_config(launch, env)
            else:
                path = self.standard_server_config(env)
        else:
            self.compare_config()
        self._server_target = (path, overrides, from_service)
        return self._server_target

    def server_config(self, env: Mapping[str, str]) -> Any:
        """서버의 설정 — `rcm serve` 가 읽는 것. `--config` 가 먼저, 없으면 서비스 인자의
        `--config` · `--bind` · `--port` 와 서비스 환경(`RCM_CONFIG` · `RCM_SERVER_*`) · 작업 폴더,
        그것도 없으면 표준 자리. 환경 덮어쓰기(`RCM_SERVER_*`)는 언제나 서비스 환경의 것이다 —
        doctor 셸의 것이 아니다. 어디에도 설정 파일이 없으면 doctor 는 무엇을 잴지(프리셋 · 포트)
        모른다 — 기본값(프리셋 없음 · 8787)으로 그 포트의 아무 서버에 묻지 않고 사용법 오류다
        (P3 4라운드 HIGH)."""
        from remote_ci_monitor.config import ConfigError, load_server_config

        path, overrides, from_service = self.server_config_target(env)
        if path is None:  # 서버 설정 파일이 어디에도 없다
            # `load_server_config(None)` 은 이 프로세스(doctor 셸)의 `RCM_CONFIG` 와 작업 폴더를
            # 본다 — 부르지 않는다
            raise DoctorUsage(
                "no server config found — pass --config PATH (without one, rcm serve starts with "
                "no presets and doctor would only be guessing the port)"
            )
        try:
            # 서비스가 받는 환경 — 셸의 `RCM_SERVER_PORT` 가 아니다
            cfg = load_server_config(
                path, check_tools=False, overrides=overrides, environ=dict(env)
            )
        except ConfigError as e:
            if from_service:
                raise self.config_unknown(e) from e
            raise DoctorUsage(str(e)) from e
        return cfg

    # ── 역할: worker ──

    def windows_rows(self) -> None:
        """Windows 에서만: 서버 작업을 읽고(서버 역할) `revert-wanted` 표시를 알린다(은퇴한 메인은
        워커다). PR7 의 서비스 모듈이 등록된 작업을 읽는다 — 가정하지 않는다."""
        if PLATFORM != "win32":
            return
        from remote_ci_monitor import install
        from remote_ci_monitor import setup as rcm_setup

        if self.role in (dc.ROLE_COORDINATOR, dc.ROLE_COORDINATOR_WORKER):
            sf = self._service_file
            label = sf.label if sf is not None and sf.label else None
            # mutcheck: win-doctor-label-of-worker
            label = label or setup_core.default_label(dc.ROLE_COORDINATOR)
            label = label or "com.remote-ci-monitor.server"
            try:
                raw: bytes | OSError | None = install.SYSTEM.task_xml(label)
            except OSError as e:
                raw = e
            try:
                state = install.SYSTEM.task_state(label)
            except OSError:
                state = None
            staged = sf.argv if sf is not None and sf.manager == dc.TASK else None
            self.requirements.append(
                server_task_requirement(
                    label,
                    raw,
                    state,
                    staged_argv=staged,
                    rcm_python=install.SYSTEM.rcm_python,
                    config=self._known_server_config(),
                )
            )
        if self.role == dc.ROLE_WORKER:
            prepared = self.retired_worker_requirement()
            if prepared is not None:
                self.requirements.append(prepared)
        note = revert_requirement(rcm_setup.revert_wanted())
        if note is not None:
            self.requirements.append(note)

    def retired_worker_requirement(self) -> dict[str, Any] | None:
        """은퇴한 Windows 메인(서버 설정의 `data_dir` 에 `handed-over.json` 이 있는 컴퓨터)의 워커는
        다음 교체가 승인 없이 되도록 준비된 워커 작업이 있어야 한다 — 없거나 다르면 알린다(D1r).
        은퇴하지 않은 워커 · 읽지 못하는 설정은 말하지 않는다."""
        import tomllib

        from remote_ci_monitor import install
        from remote_ci_monitor.handover import worker_prepare_command

        try:
            worker = (
                Path(self.opts.config)
                if self.opts.config
                else self.config_dirs(self.service_env(), "worker.toml")[0] / "worker.toml"
            )
            doc = tomllib.loads(worker.with_name("server.toml").read_text(encoding="utf-8"))
        except (OSError, ValueError, ConfigUnknown):
            return None
        section = doc.get("server")
        if not isinstance(section, dict) or not _server_retired(section):
            return None
        label = setup_core.default_label(dc.ROLE_WORKER) or "com.remote-ci-monitor.worker"
        try:
            why = install.prepared_task_problem(label, role="worker", config=worker)
        except OSError as e:
            return requirement(
                "worker task",
                "unknown",
                f"cannot read the worker task {label}: {type(e).__name__}",
                "the next coordinator handover without administrator permission",
            )
        if why is None:
            return None
        return requirement(
            "worker task",
            "warn",
            f"{why} — this computer stood down as the coordinator, and the next handover needs "
            "the worker task prepared",
            "the next coordinator handover without administrator permission",
            f"run {worker_prepare_command(worker)} (it asks for administrator permission once)",
        )

    def _known_server_config(self) -> str | None:
        """지금 보는 서버의 설정 파일 — `--config` 가 먼저, 없으면 `rcm serve` 가 읽을 자리(D4r).
        어디에도 없거나 정하지 못하면 None 이다(작업이 어느 설정을 가리키는지는 견주지 않는다)."""
        if self.opts.config:
            return str(self.opts.config)
        try:
            path, _overrides, _from_service = self.server_config_target(self.service_env())
        except (ConfigUnknown, DoctorUsage):
            return None
        return str(path) if path is not None else None

    def worker(self) -> None:
        env = self.service_env()
        self.measured_in = "clean_service_env"
        self.host_facts(env.get("PATH"))
        self.base_requirements(env)
        self.windows_rows()
        try:
            cfg = self.worker_config(env)
        except ConfigUnknown as e:
            # 설정을 모르면 그 설정에 달린 것(서버 · 토큰 · 풀 · 저장소)은 재지 않는다
            self.undecided.append(str(e))
            return
        self.pool = cfg.pool
        self.worker_requirements(cfg, env)
        self.requirements.append(ssh_worker_requirement(cfg))
        self.worker_server(cfg, env)
        # 명세를 받았든 못 받았든 git 행은 그 뒤에 정한다(오는 git_ref 프리셋을 알아야 한다)
        self.git_requirements(cfg, env)

    def worker_server(self, cfg: Any, env: dict[str, str]) -> None:
        from remote_ci_monitor import leave_marker, leave_notifier
        from remote_ci_monitor.client import WorkerClient

        marker = leave_marker.marker_for(cfg.data_path, cfg.token) if cfg.token else None
        if marker is not None:  # mutcheck: worker-check-ignores-leave-marker-doctor
            # M10 §4.5 — 끊기 표식이 맞는 컴퓨터는 서버에 묻지 않는다. 요청은 0 이다
            self.server_doc("—", "config", "not checked")
            self.problems.append(leave_notifier.marker_sentence(marker))
            return
        secret = getattr(cfg, "pair_secret", "") or ""
        self.pairing["paired"] = bool(secret)
        if secret:
            self.worker_state(cfg)  # 서버 없이 읽는 것 — 서버 단계가 어디서 멈추든 먼저
        url, found_by = cfg.server, "flag" if self.opts.server else "config"
        if not cfg.wants_discovery:
            self.check_url(url, cfg.path)
        elif not secret:  # mutcheck: unpaired-auto-doctor-confirms
            # A5 — 짝짓지 않은 `auto` 는 `rcm worker` 가 거절한다(A1). mDNS · 요청 0
            from remote_ci_monitor.cli import A1_UNPAIRED_AUTO_WORKER

            self.server_doc("—", "mdns", "not checked")
            self.problems.append(f"rcm worker refuses this config: {A1_UNPAIRED_AUTO_WORKER}")
            return
        elif secret:  # mutcheck: paired-auto-still-asks
            # A6 — 묻지 않는다. 후보 hello 가 J1 하나일 때만 그 서버로 잰다
            proved = self.proving_server(secret, "worker")
            if proved is None:
                self.server_doc("—", "mdns", "not verified")
                return
            url, found_by = proved, "mdns"
        else:
            found = self.discover(cfg.server_name)
            if found is None:
                self.server_doc("—", "mdns", "not confirmed")
                return
            url, found_by = found.address, "mdns"
        self.server_doc(url, found_by, "—")
        if not cfg.token:
            self.undecided.append(
                "a worker token is needed: set RCM_WORKER_TOKEN or token in worker.toml "
                "(create one on the server with rcm token add NAME --worker)"
            )
            return
        # 자기 풀을 싣는다 — 등록 전에도 서버가 이 풀로 거른 명세를 준다(§4.5 「질의 `pool`」)
        client = WorkerClient(
            url,
            cfg.token,
            timeout=REQUEST_TIMEOUT,
            pair_secret=secret or None,
            pool=cfg.pool,  # mutcheck: doctor-spec-pool-not-sent
        )
        if client.pair is not None and not self.verify_server(client.pair, "worker"):
            return  # A10 — 토큰 요청 0
        ok, health = self.reach(client.health, "/api/health", WORKER_TOKEN_HINT)
        if not ok:
            return
        self.answered(health)
        ok, me = self.reach(client.whoami, "/api/whoami", WORKER_TOKEN_HINT)
        if not ok:
            return
        if me.kind != "worker":
            self.undecided.append(
                f"a worker token is needed — this one is a {dc.clean_text(me.kind, 64)} "
                "token (rcm token add NAME --worker)"
            )
            return
        # 워커 토큰의 이름이 곧 워커 이름이다 — 이름을 모르면 어느 홀드가 여기 것인지도 모른다
        if health.holds is not None and me.name:
            self.holds = [h for h in health.holds if h["worker"] == me.name]
        ok, spec = self.reach(client.spec_answer, "/worker/spec", WORKER_TOKEN_HINT)
        if not ok:
            return
        self.server["generation"] = spec.generation
        self.measure(
            spec,
            env,
            pool=cfg.pool,
            accept_any=bool(cfg.accept_any),
            repos=[r.name for r in cfg.repos],
        )

    def git_requirements(self, cfg: Any, env: Mapping[str, str]) -> None:
        """git 은 이 머신에 오는 git_ref 프리셋이 있으면 잰다(위임 결정 6). 명세가 `source_modes`
        를 싣지 않으면(옛 서버, 명세를 못 받음) 지금처럼 `[[repos]]` 가 있을 때 잰다. 오는
        git_ref 프리셋의 저장소가 이 워커의 `[[repos]]` 에 없으면 `repo_missing` 이다(E4, §3.6
        D8) — 넣어야 할 이름을 알려 줄 뿐 채우지 않는다."""
        if self.git_presets is None or self.unsure_git:
            # 명세를 못 받았거나 서버가 어느 프리셋이 git_ref 인지 다 말하지 않았다 — 지금처럼
            # `[[repos]]` 가 있으면 잰다
            needed = bool(cfg.repos) or bool(self.git_presets)
        else:
            needed = bool(self.git_presets)
        if needed:
            self.requirements.append(self.git_row(env, cfg.repos))
        have = {r.name for r in cfg.repos}
        for name, repo in sorted((self.git_presets or {}).items()):
            if repo and repo not in have:
                self.problems.append(
                    f"{name}: repository {repo!r} is not in this worker's [[repos]] — its "
                    "git_ref jobs fail with repo_missing (add it to worker.toml)"
                )

    def git_row(self, env: Mapping[str, str], repos: Any) -> dict[str, Any]:
        if not self.path_known:
            return unknown_path_requirement("git", "git_ref presets")
        return git_requirement(
            env,
            token_file=any(r.token_file for r in repos),
            platform=PLATFORM,
            package_manager=self.host.get("package_manager"),
            root=bool(self.host.get("root")),
        )

    def worker_requirements(self, cfg: Any, env: Mapping[str, str]) -> None:
        self.requirements.append(self.impl_row(cfg, env))
        if cfg.repos:
            if self.opts.offline:
                self.requirements.append(
                    requirement("repos", "info", "not checked (--offline)", "git_ref presets")
                )
            else:
                # 닿지 못하는 저장소의 git_ref 일은 받을 수 없다 — FAIL, 종료 1(위임 결정 4).
                # 서비스 PATH 의 git 을 서비스 환경으로 돌린다. 막힌 shim 이면 돌리지 않는다
                # (실행하면 CLT 설치 창이 뜬다) — git 행이 그 사연을 보인다
                git = runner.find_tool("git", env["PATH"]) if self.path_known else None
                details: list[str] = []
                bad = unsure = False
                for r in cfg.repos:
                    problem, doubt = self.repo_reach(r, git, env)
                    bad = bad or problem is not None
                    unsure = unsure or doubt is not None
                    details.append(f"{r.name} ({problem or doubt or 'ok'})")
                state = "fail" if bad else "unknown" if unsure else "ok"
                self.requirements.append(
                    requirement("repos", state, " · ".join(details), "git_ref presets")
                )
        if self.path_known:
            self.requirements.append(sampler_requirement(env, PLATFORM))
        else:
            self.requirements.append(
                unknown_path_requirement("host sampler", "host load and admission")
            )
        if PLATFORM.startswith("darwin"):
            self.requirements.append(local_network_requirement())
            self.requirements.append(sleep_requirement())
        elif self._service_file is not None and self._service_file.user_unit:
            # linger 는 사용자 유닛의 것이다 — 시스템 유닛에는 없다(P6 GAP X-linger)
            user = self.ctx.environ.get("USER") or self.ctx.environ.get("LOGNAME")
            self.requirements.append(linger_requirement(user or None))
        elif (
            self._service_file is not None
            and self._service_file.manager == dc.SYSTEMD
            and not self._service_file.system
        ):
            # 사용자 유닛 자리도 시스템 자리도 아닌 `--service-file` — 사용자 유닛인지 모른다.
            # 행을 빼면 linger 가 꺼진 사용자 유닛을 「문제 없음」으로 보인다(batch 10 triage)
            self.requirements.append(
                requirement(
                    "linger",
                    "unknown",
                    f"cannot tell whether {self.mask(str(self._service_file.path))} is a systemd "
                    "user unit — a user unit needs linger to keep running after you log out "
                    "(loginctl enable-linger USER)",
                    "a systemd user service",
                )
            )

    def impl_row(self, cfg: Any, env: Mapping[str, str]) -> dict[str, Any]:
        """구현 행(M5u PR7). 서비스 파일의 env 가 설정 파일을 이긴다 — 서비스는 그 env 로 돈다.
        값이 틀린 env 는 `rcm worker` 와 같은 설정 오류 문장의 fail 이다(상대 경로 `rust_binary` 도,
        P6 G4)."""
        from remote_ci_monitor.config import WORKER_IMPLEMENTATIONS, ConfigError, check_rust_binary

        chosen = replace(
            cfg,
            implementation=env.get(IMPL_ENV) or cfg.implementation,
            rust_binary=env.get(BINARY_ENV) or cfg.rust_binary,
        )
        if chosen.implementation not in WORKER_IMPLEMENTATIONS:
            detail = 'worker implementation must be "python" or "rust"'
            return requirement(IMPL_ROW, "fail", detail, IMPL_NEEDED_FOR)
        try:
            check_rust_binary(chosen.rust_binary)
        except ConfigError as e:
            return self.mask_row(requirement(IMPL_ROW, "fail", str(e), IMPL_NEEDED_FOR))
        return self.mask_row(impl_requirement(chosen, {**self.ctx.environ, **env}))

    def mask_row(self, row: dict[str, Any]) -> dict[str, Any]:
        """홈 경로를 가린 행 — doctor 출력에는 홈 경로가 없다(머리말)."""
        return {**row, "detail": self.mask(row["detail"]), "install": self.mask(row["install"])}

    def repo_reach(
        self, repo: Any, git: str | None, env: Mapping[str, str]
    ) -> tuple[str | None, str | None]:
        """(문제, 모름의 이유) — 둘 다 None 이면 닿는다. 모르는 것을 「닿지 않음」으로 적지 않는다.

        `token_file` 저장소는 워커가 git 을 부를 때처럼(`gitops._run_git`) 그 파일을 읽는 자격
        헬퍼 하나(`gitops.git_env`)로 부른다 — URL 만 넘겨 전역 자격으로 재면 워커가 닿는 저장소를
        「닿지 않음」으로 단정한다(P3 3라운드 MED). 그 헬퍼는 git 2.31+ 에서만 먹는다."""
        from remote_ci_monitor import gitops

        if not self.path_known:
            return None, "not checked — the service PATH is unknown"
        if git is None:
            return "git missing", None
        credential = repo.credential
        if credential is None:
            return _reached(self.ctx.ls_remote(repo.url, git, env))
        if not os.access(credential, os.R_OK):
            return None, (
                "not checked — this user cannot read its token_file (run rcm doctor as the "
                "service's user)"
            )
        version = _git_version(git, env)
        if version is None or version < MIN_GIT_TOKEN_FILE:
            return None, "not checked — token_file needs git 2.31+ (see the git row)"
        return _reached(
            self.ctx.ls_remote(repo.url, git, gitops.git_env(env, credential=credential))
        )

    def measure(
        self,
        spec: Spec,
        env: dict[str, str],
        *,
        pool: str,
        accept_any: bool,
        repos: list[str] | None = None,
    ) -> None:
        """명세대로 깨끗한 환경에서 잰다 — 잰 것을 서버에 보내지 않는다(TD12)."""
        if not self.path_known:
            # 서비스 PATH 를 모르면 프로브도 돌리지 않는다 — 빈 PATH 로 돌리면 「missing」을
            # 지어낸다. 프리셋도 재지 않는다. 판정 못 함은 service_env 가 이미 적었다
            for probe in spec.probes:
                name = dc.clean_text(probe.name, 64)
                self.probes[name] = {
                    "state": dc.TOOL_UNKNOWN,
                    "value": None,
                    "reference": self.mask_ref((spec.references or {}).get(name)),
                    "applies": None,  # 프리셋도 재지 않았으니 적용 여부를 모른다
                }
                self.probe_why[name] = "not run — the service PATH is unknown"
            return
        for raw_name, r in hostsample.run_probes(list(spec.probes), env).items():
            name = dc.clean_text(raw_name, 64)  # 서버가 보낸 이름 — 찍기 전에 정리한다
            state = {
                "ok": dc.TOOL_OK,
                "missing": dc.TOOL_MISSING,
                "error": dc.TOOL_BROKEN,
                "timeout": dc.TOOL_UNKNOWN,
            }.get(r.state, dc.TOOL_UNKNOWN)
            # 프로브 값에 이 머신의 경로가 섞일 수 있다 — 홈은 가린다
            value = None if r.value is None else dc.hide_home(dc.clean_text(r.value), self.home)
            self.probes[name] = {"state": state, "value": value}
            if state == dc.TOOL_UNKNOWN:
                self.probe_why[name] = "timed out" if r.state == "timeout" else "no answer"
        here_os = os_name(PLATFORM)
        coming: list[tuple[SpecPreset, dc.PresetRow]] = []

        def never_comes(p: SpecPreset, os_name: str) -> bool:
            """이 컴퓨터에 영영 오지 않는 프리셋 — `needs.os` 가 다르거나 비밀이 필요한 역할이다.
            그 도구를 설치해도 오지 않으므로 「설치할 것」에 들지 않는다(도구가 없어서 못 오는
            것과 다르다)."""
            return bool(p.needs_os and os_name not in p.needs_os) or p.role is True

        for p in spec.presets:
            job_env = jobenv.job_env(p.env_passthrough, p.env, env)
            missing, workspace = runner.measure_tools(p.requires, job_env)
            unset = [
                dc.clean_text(u, 64)
                for u in jobenv.missing_passthrough(p.env_passthrough, env, preset_env=p.env)
            ]
            # 이 머신에서 돌 수 없는 점검은 서버가 `unreachable_checks` 에 적는다(TO18, 위임 결정
            # 2). 칸이 없으면(None) 그 점검은 「모름」이다 — 목록에 무엇이 빠졌는지로 짐작하지
            # 않는다. `placement` 가 없으면(옛 서버) 그 프리셋은 모름이다 — `pool` 로 짐작하지
            # 않는다(TD5)
            row = dc.classify_preset(
                p.entry(),
                {
                    "missing_tools": missing,
                    "workspace_tools": workspace,
                    # M7: 서버가 물은 절대 경로 가운데 이 머신에 없는 것 · 이 워커의 저장소 이름들
                    "missing_paths": [x for x in (p.paths or ()) if not os.path.exists(x)],
                    "repos": None if repos is None else list(repos),
                },
                pool=pool,
                accept_any=accept_any,
                hints=spec.hints,
                os_name=os_name(PLATFORM),
                unreachable=p.unreachable,
            )
            for m in row.missing:
                note = runner.missing_note(m["tool"], job_env)
                if note:
                    m["note"] = note
            if unset and row.applies != dc.APPLIES_OTHER_POOL:
                self.warnings.append(
                    f"{row.name}: {', '.join(unset)} not set in the service environment "
                    "(env_passthrough)"
                )
            if self.opts.shell_path and row.applies != dc.APPLIES_OTHER_POOL:
                shell_env = jobenv.job_env(p.env_passthrough, p.env, self.ctx.environ)
                row.shell_differs = runner.measure_tools(p.requires, shell_env) != (
                    missing,
                    workspace,
                )
            self.rows.append(row)
            if row.applies != dc.APPLIES_OTHER_POOL and not never_comes(p, here_os):
                coming.append((p, row))
        self.judged = True
        self.version_facts(spec, coming)
        self.git_presets, unsure = git_ref_presets(spec.presets, self.rows)
        self.unknown += unsure
        self.unsure_git = bool(unsure) or any(r.applies == dc.APPLIES_UNKNOWN for r in self.rows)

    def mask_ref(self, value: str | None) -> str | None:
        """메인이 보낸 기준값 — 이 컴퓨터의 값처럼 홈 경로를 가린다. 빈 글은 값이 없다."""
        return dc.hide_home(value, self.home) if value else None

    def version_facts(self, spec: Spec, coming: list[tuple[SpecPreset, dc.PresetRow]]) -> None:
        """코디네이터와 버전을 견주고 「설치할 것」 · 「견주지 못함」 을 채운다(M8 §4.4).

        프로브마다 `reference`(코디네이터의 기준값) · `applies`(이 컴퓨터가 받을 프리셋이 그 도구를
        요구하는가)를 문서에 적고, 낱말 하나는 `core/capability.probe_match` 가 낸다(서버의
        `/api/machines` 와 같은 함수). 두 목록은 종료 코드에 안 든다 — 판정은 프리셋 행의 몫이다."""
        from remote_ci_monitor.config import described_programs

        # 메인의 값도 이 컴퓨터의 값처럼 홈 경로를 가린다. 같은 사용자 이름이면 서버와 같은
        # 낱말이고 메인의 홈 경로가 출력에 나오지 않는다
        refs = (
            None
            if spec.references is None
            else {k: self.mask_ref(v) for k, v in spec.references.items()}
        )
        version_probe = {tool: info["version_probe"] for tool, info in spec.methods.items()}
        wanted = {p.name: dc._names(p.requires) for p, _row in coming}
        applying = capcore.applying_probes(wanted.values(), version_probe)
        states = {
            dc.TOOL_OK: capcore.PROBE_OK,
            dc.TOOL_MISSING: capcore.PROBE_MISSING,
            dc.TOOL_BROKEN: capcore.PROBE_ERROR,
            dc.TOOL_UNKNOWN: capcore.PROBE_TIMEOUT,
        }
        matches: dict[str, str] = {}
        for name, entry in self.probes.items():
            ref = refs.get(name) if refs else None
            entry["reference"], entry["applies"] = ref, name in applying
            matches[name] = capcore.probe_match(
                name in applying, ref, states[entry["state"]], entry["value"]
            )
            if matches[name] == capcore.MATCH_UNCOMPARED and name in applying:
                why = "old_server" if refs is None else "no_coordinator_value"
                if refs is not None and ref is not None:
                    why = "here_error"
                self.versions_unknown.append({"probe": name, "why": why})
        described = described_programs(
            list(spec.methods), [p.argv[0] for p in spec.probes if p.argv]
        )
        found: dict[tuple[str, str], list[str]] = {}
        for p, row in coming:
            for m in row.missing:
                found.setdefault((m["tool"], "missing"), []).append(p.name)
        gone = {tool for tool, _reason in found}  # 없는 도구는 「다르다」 로 또 올리지 않는다
        for p, _row in coming:
            for tool in wanted[p.name]:
                if tool not in gone and (
                    matches.get(version_probe.get(tool, tool)) == capcore.MATCH_DIFFERS
                ):
                    found.setdefault((tool, "differs"), []).append(p.name)
        # 이 컴퓨터에 없는 프로브인데 그 도구는 있다(프로브는 서비스 환경으로, 도구는 프리셋의
        # 환경으로 잰다). 견주지 못했으니 두 목록이 함께 비어 「설치할 것 없음」 으로 읽히면 안 된다
        for name, word in matches.items():
            if word != capcore.MATCH_MISSING or name not in applying:
                continue
            tools = [
                t for names in wanted.values() for t in names if version_probe.get(t, t) == name
            ]
            if not any(t in gone for t in tools):
                self.versions_unknown.append({"probe": name, "why": "here_error"})
        for (tool, reason), presets in found.items():
            probe = version_probe.get(tool, tool)
            reference = refs.get(probe) if refs else None
            method, refused = plan_method(spec.methods.get(tool), reference, PLATFORM, described)
            got: dict[str, Any] = {
                "tool": tool,
                "reason": reason,
                "presets": [dc.clean_text(n, 64) for n in dict.fromkeys(presets)],
                "install": dc.install_text(tool, spec.hints, PLATFORM),
                "docs": (spec.hints.get(tool) or {}).get("docs") or "",
                "here": self.probes[probe]["value"] if reason == "differs" else None,
                "coordinator": reference,
                "method": method,
            }
            if refused:
                got["method_refused"] = refused
            self.to_install.append(got)

    # ── 역할: coordinator · coordinator-worker ──

    def coordinator(self) -> None:
        from remote_ci_monitor.client import Client, PairGate
        from remote_ci_monitor.config import ConfigError, advertise_enabled, load_client_config

        env = self.service_env()
        # 서버의 측정을 실제로 읽었을 때만 `server_service_env` 다(`local_lane`)
        self.measured_in = "none"
        self.host_facts(env.get("PATH"))
        self.base_requirements(env)
        self.requirements.append(sqlite_requirement())
        self.requirements.append(fd_requirement(self._service_file))
        self.windows_rows()
        try:
            cfg = self.server_config(env)
        except ConfigUnknown as e:
            # 설정을 모르면 프리셋 · 포트를 모른다 — 서버에 묻지 않고 프리셋도 판정하지 않는다
            self.undecided.append(str(e))
            return
        self.requirements.append(ssh_main_requirement(cfg))
        # 서버는 git_ref 제출의 ref 를 풀고 점검을 건다 — git_ref 프리셋이 있으면 git 을 잰다(위임
        # 결정 6). 프리셋의 저장소가 `[[repos]]` 에 있는지는 설정 검증이 이미 본다
        if any("git_ref" in p.source_modes for p in cfg.presets):
            self.requirements.append(self.git_row(env, cfg.repos))
        if self.path_known:
            self.requirements.append(sampler_requirement(env, PLATFORM))
        else:
            self.requirements.append(
                unknown_path_requirement("host sampler", "host load and admission")
            )
        if PLATFORM.startswith("darwin") and advertise_enabled(cfg.server):
            self.requirements.append(local_network_requirement())
        if PLATFORM.startswith("darwin"):
            self.requirements.append(sleep_requirement())
        if self.role == dc.ROLE_COORDINATOR:
            self.local_lane_only(cfg)
        bind = cfg.server.bind
        host = "127.0.0.1" if bind in ("0.0.0.0", "::", "") else bind
        host = f"[{host}]" if ":" in host else host
        self.check_url(self.opts.server or "", None)
        url = self.opts.server or f"http://{host}:{cfg.server.port}"
        self.server_doc(url.rstrip("/"), "flag" if self.opts.server else "config", "—")
        try:
            cc = load_client_config(None)
            token, secret = cc.token, cc.pair_secret
        except ConfigError:
            token, secret = "", ""
        if not token:
            self.undecided.append(
                "a client token is needed to read the server's measurements: set RCM_TOKEN or "
                "token in client.toml (rcm token add NAME on the server)"
            )
            return
        # 짝지은 client.toml 의 토큰도 hello 를 지난 뒤에만 싣는다(M5t-c §4.3 · P3 1라운드 HIGH 2).
        # 코디네이터 역할의 `pairing` 칸은 그대로 둔다
        gate = PairGate(self.server["url"], secret) if secret else None
        client = Client(self.server["url"], token, timeout=REQUEST_TIMEOUT, pair=gate)
        if gate is not None and not self.verify_server(gate, "client", record=False):
            return
        ok, health = self.reach(client.health, "/api/health", CLIENT_TOKEN_HINT)
        if not ok:
            return
        ok, _me = self.reach(client.whoami, "/api/whoami", CLIENT_TOKEN_HINT)
        if not ok:
            return
        self.answered(health)
        ok, machines = self.reach(
            lambda: client.get_json("/api/machines"), "/api/machines", CLIENT_TOKEN_HINT
        )
        if not ok:
            return
        self.server["generation"] = machines.generation
        # 원격 머신 목록은 표시만 한다(종료 코드에 들지 않는다). 서버가 말하지 않은 칸은 null 이다 —
        # `pool` 이 없는 머신을 "None" 풀로, `alive` 가 없는 머신을 down 으로 적지 않는다
        self.remote = [
            {
                "name": dc.clean_text(m.name, 64),
                "pool": None if m.pool is None else dc.clean_text(m.pool, 64),
                "alive": m.alive,
                "eligible": None
                if m.presets is None
                else sum(1 for v in m.presets.values() if v["state"] == "eligible"),
                "presets": None if m.presets is None else len(m.presets),
            }
            for m in machines.machines
            if m.kind != "local"
        ]
        if self.role == dc.ROLE_COORDINATOR:
            self.report_capacity(cfg, health, machines)
        if self.role == dc.ROLE_COORDINATOR_WORKER:
            local = next((m for m in machines.machines if m.kind == "local"), None)
            self.local_lane(cfg, health, local)
            # 서버의 로컬 레인 잡은 홀드의 `worker` 가 null 이다(M5t-b §4.8)
            if health.holds is not None:
                self.holds = [h for h in health.holds if h["worker"] is None]

    def report_capacity(self, cfg: Any, health: Health, machines: Machines) -> None:
        """분배 전용 코디네이터의 판정은 「올 프리셋이 0개」가 아니라 `capacity` 다(TD38). 어느
        머신도 못 돌리는 프리셋이 전부면 문제(종료 1), 일부면 warn 으로 그 목록을 보인다. 그 가운데
        `pool` 배치라서 못 가는 프리셋은 받을 수 있는 다른 풀의 워커를 댄다(TD20). 배치를 바꿀지는
        사람이 정한다 — doctor 는 설정을 고치지 않는다. 판정은 서버가 후보 함수로 센 것을 읽는다."""
        from remote_ci_monitor.capabilities import remote_can_take
        from remote_ci_monitor.core.model import PLACEMENT_CAPABLE

        cap = health.capacity
        if cap is None:
            # 옛 서버다. `lanes = 0` 설정이면 그 판정이 capacity 뿐이라 모름이다. 레인이 있는
            # 설정이면 capacity 는 덧붙이는 정보라 없어도 판정을 바꾸지 않는다
            if cfg.server.lanes == 0:
                self.undecided.append(
                    "the server does not report capacity (older rcm) — cannot tell which "
                    "presets a machine can take"
                )
            return
        if cap.total == 0:
            return  # 프리셋이 없다 — 그릴 것이 없다(`rcm check` 와 같다)
        names = ", ".join(cap.unreachable)
        if cap.reachable == 0:
            self.problems.append(
                f"capacity 0/{cap.total} — no machine can take any preset: {names}"
            )
        elif cap.unreachable:
            self.warnings.append(
                f"capacity {cap.reachable}/{cap.total} — no machine can take: {names}"
            )
        presets = {p.name: p for p in cfg.presets}
        for name in cap.unreachable:
            p = presets.get(name)
            # any-capable 은 이미 아무 머신에나 간다. local_only 는 배치를 바꿔도 원격에 안 간다
            if p is None or p.placement == PLACEMENT_CAPABLE or not remote_can_take(cfg, p):
                continue
            able = [
                dc.clean_text(m.name, 64)
                for m in machines.machines
                if m.kind != "local"
                and m.alive
                and m.pool != p.pool
                and (m.presets or {}).get(name, {}).get("state") == "eligible"
            ]
            if able:
                self.warnings.append(
                    f'{name}: placement = "pool" keeps it in pool {p.pool}, where no machine can '
                    f"take it — capable worker(s) in other pools ({', '.join(able)}) would take "
                    'it as placement = "any-capable" (rcm does not change the preset)'
                )

    def local_lane_only(self, cfg: Any) -> None:
        """원격 머신이 후보가 아닌 프리셋을 「로컬 레인 필요」로 보인다(TO6). 판정은 서버의 후보
        함수(`capabilities.remote_can_take`)가 한다 — 같은 규칙을 여기 다시 쓰지 않는다(6-A-U1).
        설정만 보므로 서버에 닿지 못해도 보인다."""
        from remote_ci_monitor.capabilities import remote_can_take

        for p in cfg.presets:
            if remote_can_take(cfg, p):
                continue
            self.rows.append(
                dc.PresetRow(
                    p.name,
                    dc.APPLIES_LOCAL_LANE,
                    None,
                    checks=list(p.checks),
                    code="local_only",
                    tools=[os.path.basename(t) for t in p.requires],
                    note=dc.LOCAL_LANE_NOTE,
                )
            )

    def local_lane(self, cfg: Any, health: Health, local: Machine | None) -> None:
        """로컬 레인은 서버가 자기 서비스 환경에서 잰 값으로 본다(`preset_env`, G7 · TD30).

        서버가 그 프리셋을 재지 않았으면(키가 없는 옛 서버, 항목이 없음) `requires` 가 있는
        프리셋은 「모름」이다 — 빈 「빠진 도구」로 읽어 ready 라 부르지 않는다. 서버는 `requires` 와
        `env_passthrough` 가 둘 다 없는 프리셋은 재지 않으므로 그 프리셋은 항목이 없어도 된다.

        프리셋은 디스크의 설정에서, 측정은 서버의 메모리에서 온다. 둘은 이름으로만 이어지므로
        서버가 아직 그 설정을 reload 하지 않았으면 옛 정의의 측정을 읽게 된다. 그래서 항목의
        `digest` 를 디스크의 정의로 만든 지문과 견준다. 다르거나 항목이 지문을 싣지 않았으면 그
        프리셋은 모름이다(P6 GAP E4).
        """
        measured = health.preset_env
        if measured is not None:
            self.measured_in = "server_service_env"
        # 서버의 판정 코드는 표시만 한다 — 없으면 doctor 가 정한 코드를 둔다
        verdicts = {} if local is None or local.presets is None else local.presets
        # 로컬 레인 행도 워커와 같은 `[[tools]]` 안내를 쓴다(위임 결정 E3)
        hints = dc.tool_hints(
            [{"name": t.name, "docs": t.docs, "install": dict(t.install)} for t in cfg.tools]
        )
        for p in cfg.presets:
            got = None if measured is None else measured.get(p.name)
            mine = dc.preset_env_digest(p.requires, p.env_passthrough, p.env)
            stale = got is not None and got.digest != mine
            entry = {
                "name": p.name,
                "requires": list(p.requires),
                "pool": p.pool,
                "pools": list(p.pools),
                "placement": "any-capable" if p.placement != "pool" else "pool",
                "checks": list(p.checks),
            }
            row = dc.classify_preset(
                entry,
                {
                    "missing_tools": [] if got is None else list(got.missing_tools),
                    # 서버는 워크스페이스 도구를 따로 세지 않는다 — 빠진 도구에 든다
                    "workspace_tools": [],
                },
                pool=dc.DEFAULT_POOL,
                accept_any=bool(cfg.server.local_accept_any),
                hints=hints,
                os_name=os_name(PLATFORM),
                unreachable={},  # 서버의 로컬 레인은 모든 점검을 돌린다(local_only 도)
            )
            verdict = verdicts.get(p.name)
            if verdict is not None and verdict["code"] is not None:
                row.code = dc.clean_text(verdict["code"], 64)
            if got is None and p.requires and row.counts:
                why = "older rcm" if measured is None else "no preset_env entry"
                row.state, row.code = dc.UNKNOWN, "tools_unknown"
                row.note = f"the server did not report its own tool measurements ({why})"
            if stale and row.counts:
                # 서버의 측정이 이 정의의 것이 아니다 — 빠진 도구도 판정 코드도 읽지 않는다
                row.state, row.code = dc.UNKNOWN, "not_reloaded"
                row.note = (
                    "the server measured another definition of this preset — it has not "
                    "reloaded this config yet (rcm reload)"
                    if got is not None and got.digest is not None
                    else "the server does not say which definition it measured (older rcm)"
                )
                row.missing = []
            unset = (
                []
                if got is None or stale
                else [dc.clean_text(v, 64) for v in got.missing_passthrough]
            )
            if unset and row.applies != dc.APPLIES_OTHER_POOL:
                self.warnings.append(
                    f"{p.name}: {', '.join(unset)} not set in the server's service environment"
                )
            self.rows.append(row)
        self.judged = True

    # ── 역할: client ──

    def client(self) -> None:
        from remote_ci_monitor.client import Client, PairGate
        from remote_ci_monitor.config import ConfigError, load_client_config

        try:
            cfg = load_client_config(self.opts.config, server=self.opts.server)
        except ConfigError as e:
            raise DoctorUsage(str(e)) from e
        self.host_facts(None)
        self.base_requirements()
        secret = getattr(cfg, "pair_secret", "") or ""
        self.pairing["paired"] = bool(secret)
        url, found_by = cfg.server, "flag" if self.opts.server else "config"
        if not cfg.wants_discovery:
            self.check_url(url, cfg.path)
        elif cfg.token and not secret:
            # A7 — 토큰을 가진 짝짓지 않은 `auto` 는 명령이 거절한다. mDNS · 요청 0
            from remote_ci_monitor.cli import A7_UNPAIRED_AUTO_CLIENT

            self.server_doc("—", "mdns", "not checked")
            self.problems.append(f"rcm refuses this config: {A7_UNPAIRED_AUTO_CLIENT}")
            return
        elif secret and cfg.token:
            # A9 — 묻지 않는다. 후보 hello 가 J1 하나일 때만 그 서버
            proved = self.proving_server(secret, "machine")
            if proved is None:
                self.server_doc("—", "mdns", "not verified")
                return
            url, found_by = proved, "mdns"
        else:
            # A8 — 토큰 없는 `auto`: 결정 246 그대로(묻고, 비TTY 3)
            found = self.discover()
            if found is None:
                self.server_doc("—", "mdns", "not confirmed")
                return
            url, found_by = found.address, "mdns"
        self.server_doc(url or "—", found_by, "—")
        if not url:
            self.undecided.append("no server configured — pass --server URL or write client.toml")
            return
        gate = PairGate(url, secret) if secret and cfg.token else None
        client = Client(url, cfg.token or None, timeout=REQUEST_TIMEOUT, pair=gate)
        if gate is not None and not self.verify_server(gate, "client"):
            return  # A10 — 토큰 요청 0
        ok, health = self.reach(client.health, "/api/health", CLIENT_TOKEN_HINT)
        if not ok:
            return
        self.answered(health)
        version = self.server["version"]
        if version is not None and version != __version__:
            self.warnings.append(
                f"this client runs v{__version__} and the server v{version} — rcm follows the "
                "server's version on the next command (docs/operating.md)"
            )
        if not cfg.token:
            self.undecided.append(
                f"a client token is needed: set {cfg.token_env} or token in client.toml"
            )
            return
        self.reach(client.whoami, "/api/whoami", CLIENT_TOKEN_HINT)


def _reached(result: str | None) -> tuple[str | None, str | None]:
    """`ls_remote` 의 답 → (문제, 모름의 이유). 시한 초과 · 실행 실패(`dc.Unsure`)는 저장소에
    닿지 않는다는 사실이 아니다 — 모름이다(P3 4라운드 MED)."""
    if isinstance(result, dc.Unsure):
        return None, f"not checked — {result}"
    return result, None


def known_home(environ: Mapping[str, str]) -> str | None:
    """홈 폴더. HOME 이 없고 이 uid 에 passwd 항목도 없으면 None — `Path.home()` 의
    `RuntimeError` 가 경계 밖에서 traceback 이 되지 않게(P3 4라운드 MED). Windows 는 워커가 쓰는
    `USERPROFILE` 이다 — Git Bash 가 넣는 `HOME` 은 다른 폴더일 수 있다."""
    home = environ.get("USERPROFILE" if PLATFORM == "win32" else "HOME")
    if home:
        return home
    try:
        return str(Path.home())
    except (RuntimeError, KeyError, OSError):
        return None


#: Ctrl-C 로 멈춘 실행의 종료 코드(다른 rcm 명령과 같다)
EXIT_INTERRUPTED = 130

#: 홈 폴더를 모를 때의 판정 못 함 줄
NO_HOME = (
    "HOME is not set and this user has no home folder — rcm cannot find its config and service "
    "files (set HOME)"
)


def _emit(opts: Options, ctx: Context, doc: dict[str, Any]) -> None:
    """문서를 낸다. 글자를 못 찍는 stdout(UTF-8 이 아닌 로캘)이면 JSON 은 `\\uXXXX` 로 다시 적고
    글은 못 찍는 글자만 바꾼다 — 판정을 잃지 않는다(P6 GAP E3)."""
    if opts.json:
        try:
            ctx.out(json.dumps(doc, ensure_ascii=False, indent=2))
        except UnicodeEncodeError:
            ctx.out(json.dumps(doc, ensure_ascii=True, indent=2))
        return
    for line in dc.render(doc):
        try:
            ctx.out(line)
        except UnicodeEncodeError as e:
            ctx.out(line.encode(e.encoding, "replace").decode(e.encoding))


def _silence_stdout() -> None:
    """읽는 쪽이 닫은 파이프(`rcm doctor | head`) — 남은 출력은 버린다. 파이썬이 끝날 때 다시
    flush 하다 `Exception ignored … BrokenPipeError` 와 종료 120 을 내지 않게 stdout 을 devnull 로
    돌린다(파이썬 문서 「Note on SIGPIPE」의 방법)."""
    _silence(sys.stdout)


def _silence(stream: Any) -> None:
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, stream.fileno())
        os.close(devnull)
    except (OSError, ValueError, AttributeError):  # 파일이 아닌 stream(시험의 capsys)
        pass


def say_err(message: str) -> None:
    """사용법 · 판정 못 함 한 줄을 stderr 로. stderr 가 닫힌 파이프(`rcm doctor 2>&-` 를 받은
    쪽이 끝났다)면 stdout 처럼 조용히 버린다 — 종료 코드가 판정이다(P6 GAP E3, batch 10
    triage)."""
    try:
        print(message, file=sys.stderr, flush=True)
    except BrokenPipeError:
        _silence(sys.stderr)


def _deliver(opts: Options, ctx: Context, doc: dict[str, Any]) -> None:
    """출력도 경계 안이다 — 닫힌 파이프는 traceback 없이 조용히, 종료 코드는 판정 그대로(P6 GAP
    E3). stdout 은 여기서 flush 한다: 블록 버퍼라 파이프가 닫힌 것을 종료 때가 아니라 여기서
    안다."""
    try:
        _emit(opts, ctx, doc)
        sys.stdout.flush()
    except BrokenPipeError:
        _silence_stdout()


def run(opts: Options, ctx: Context) -> tuple[int, dict[str, Any] | None]:
    """(종료 코드, 문서). 사용법 오류면 (2, None) — 이유는 ctx.err 로 이미 나갔다.

    맨 바깥 경계: 읽는 자리가 모르는 예외는 traceback 이 아니라 「판정 못 함」(종료 3)이다. 모름을
    성공으로 적지 않고 모름으로 적을 뿐이다. 경계는 마지막 그물이다 — 읽는 자리마다 모양을 먼저
    보고, 망가진 입력 표 시험(tests/test_doctor_cli.py)은 이 줄이 보이면 빨개진다."""
    home = known_home(ctx.environ)
    role = opts.role
    if home is None:
        # 설정과 서비스 파일의 표준 자리가 모두 홈 아래다 — 재지 않고 판정 못 함이다
        ctx.err(f"rcm: {NO_HOME}")
        blind = _Run(opts, ctx, role or "unknown", "")
        blind.undecided.append(NO_HOME)
        doc = blind.document()
        _deliver(opts, ctx, doc)
        return dc.EXIT_UNKNOWN, doc
    try:
        if role is None:
            roles = infer_roles(ctx.environ)
            if not roles:
                raise DoctorUsage(
                    "no rcm config found on this machine — pass --role, or run rcm init first"
                )
            if len(roles) > 1:
                raise DoctorUsage(
                    f"this machine has several roles ({', '.join(roles)}) — pass --role ROLE"
                    + _revert_reminder()  # mutcheck: win-doctor-ambiguity-hides-reminder
                )
            role = roles[0]
        r = _Run(opts, ctx, role, home)
        if role == dc.ROLE_WORKER:
            r.worker()
        elif role in (dc.ROLE_COORDINATOR, dc.ROLE_COORDINATOR_WORKER):
            r.coordinator()
        else:
            r.client()
        doc = r.document()
    except KeyboardInterrupt:
        # Ctrl-C — 도는 프로브를 그룹째 내린다. 두면 시한(최대 60초)까지 남는다(P6 GAP X-ctrlc)
        hostsample.kill_probes()
        ctx.err("rcm: interrupted")
        return EXIT_INTERRUPTED, None
    except DoctorUsage as e:
        # 설정 파일의 절대 경로가 문장에 든다 — 홈 폴더는 가린다(검증자 1 #5)
        ctx.err(f"rcm: {dc.hide_home(str(e), home)}")
        return dc.EXIT_USAGE, None
    except Exception as e:  # noqa: BLE001 — doctor 의 맨 바깥 경계
        line = dc.could_not_decide(e, home)
        ctx.err(line)
        crashed = _Run(opts, ctx, role or "unknown", home)
        crashed.undecided.append(line)
        doc = crashed.document()
        if opts.json:
            _deliver(opts, ctx, doc)
        return dc.EXIT_UNKNOWN, doc
    _deliver(opts, ctx, doc)
    return int(doc["exit"]), doc


def main(args: Any, ctx: Context) -> int:
    opts = Options(
        role=getattr(args, "role", None),
        server=getattr(args, "server", None),
        config=getattr(args, "config", None),
        json=bool(getattr(args, "json", False)),
        offline=bool(getattr(args, "offline", False)),
        shell_path=bool(getattr(args, "shell_path", False)),
        service_file=getattr(args, "service_file", None),
    )
    return run(opts, ctx)[0]
