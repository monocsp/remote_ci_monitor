"""승격된 단계가 쓰는 진짜 세계 가운데 옮기기 · sshd · 관리자 키 몫(M17 PR9).

`elevated.RealWorld` 가 이 모듈의 클래스를 돌려준다. 순서와 판단은 `win_move` · `win_sshd` ·
`admin_key` 에 있고 여기에는 Windows 에 묻고 시키는 줄만 있다 — 그래서 가짜 세계로 도는 단위
시험은 이 파일을 지나지 않는다. 진짜 Windows 에서 읽기만 하는 줄은 `windows_only` 시험이 본다.
쓰는 줄은 마지막 실기(`scripts/acceptance/m17_pr9_live.sh`)가 본다.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import config_lock, installed, winapi, winfiles, winnet

CAPABILITY = "OpenSSH.Server~~~~0.0.1.0"
RULE = "OpenSSH-Server-In-TCP"
_ACE = re.compile(r"\(([A-Z]+);([A-Z]*);([0-9A-Za-z]*);;;([A-Z0-9-]+)\)")
#: 키 파일 · `rcm.conf` 가 가질 접근 목록(소유자 Administrators, 상속 없음) — sshd 의 StrictModes
_CONF_SDDL = "O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;" + installed.READ_RIGHTS + ";;;BU)"
IDLE_SECONDS = 2.0


def ssh_folder() -> Path:
    return Path(winapi.program_data_folder()) / "ssh"


def parse_effective(text: str) -> dict[str, str]:
    """`sshd -T` 의 출력 — 소문자 낱말 하나와 값 한 줄씩."""
    found: dict[str, str] = {}
    for line in text.splitlines():
        word, _, value = line.strip().partition(" ")
        if word:
            found.setdefault(word.lower(), value.strip().lower())
    return found


#: SDDL 의 소유자 · (그룹) · DACL 머리(`D:` 뒤 깃발과 ACE 들) 읽기
_SDDL = re.compile(
    r"O:(?P<owner>S-1-[0-9-]+|[A-Z]{2})(?:G:(?:S-1-[0-9-]+|[A-Z]{2}))?"
    r"D:(?P<flags>[A-Z]*)(?P<aces>(?:\([^)]*\))*)"
)
_FULL_HEX = 0x1F01FF
_READ_HEX = 0x1200A9
_READ_ONLY = frozenset({"GR", "GX", "FR", "FX", "RC"})
_FULL_WORDS = frozenset({"FA", "GA"})
#: 키 파일이 처음부터 가질 소유자와 접근 목록 — 소유자 Administrators, SYSTEM · Administrators 만
KEY_FILE_SDDL = "O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)"
_SYSTEM = frozenset({"SY", "S-1-5-18"})
_ADMINS = frozenset({"BA", "S-1-5-32-544"})


def _rights(text: str) -> tuple[bool, bool]:
    """(모든 권한인가, 읽기 · 실행뿐인가). 풀 수 없으면 둘 다 거짓."""
    if text[:2].lower() == "0x":
        try:
            mask = int(text, 16)
        except ValueError:
            return False, False
        return mask & _FULL_HEX == _FULL_HEX, mask & ~_READ_HEX == 0
    words = [text[i : i + 2] for i in range(0, len(text), 2)]
    if not words or len("".join(words)) != len(text):
        return False, False
    return bool(_FULL_WORDS & set(words)), all(w in _READ_ONLY for w in words)


def _parse_sddl(sddl: str) -> tuple[str, str, list[tuple[str, str, str]]] | None:
    """(소유자, DACL 깃발, [(ACE 종류, 권한, 주체)]). 어느 한 조각이라도 읽지 못하면 None — 못 읽은
    ACE 를 건너뛰지 않는다(A5)."""
    found = _SDDL.match(sddl)
    if found is None:
        return None
    groups = re.findall(r"\([^)]*\)", found["aces"])
    aces = _ACE.findall(found["aces"])
    if len(groups) != len(aces):
        return None
    return found["owner"], found["flags"], [(a[0], a[2], a[3]) for a in aces]


def acl_only_trusted(sddl: str) -> bool:
    """키 파일의 접근 목록: 소유자가 Administrators 이거나 SYSTEM 이고, 상속을 끊었고(`P`), 허용
    ACE 가 SYSTEM 과 Administrators 의 **모든 권한**뿐이다. 못 읽은 ACE · 다른 주체 · 거부 · 모자란
    권한이 하나라도 있으면 거짓이다(WM176)."""
    parsed = _parse_sddl(sddl)
    if parsed is None:
        return False
    owner, flags, aces = parsed
    if owner not in _SYSTEM | _ADMINS or "P" not in flags or not aces:
        return False
    seen: set[str] = set()
    for kind, rights, who in aces:
        if kind != "A" or not _rights(rights)[0]:
            return False
        if who in _SYSTEM:
            seen.add("system")
        elif who in _ADMINS:
            seen.add("admins")
        else:
            return False
    return seen == {"system", "admins"}


def folder_acl_problem(sddl: str) -> str | None:
    """`%ProgramData%\\ssh` 의 접근 목록에서 관리자 키를 맡길 수 없는 까닭. 소유자가 SYSTEM ·
    Administrators 이고, 그 둘 밖의 주체에게는 읽기 · 실행 말고는 허용하지 않아야 한다."""
    parsed = _parse_sddl(sddl)
    if parsed is None:
        return "its access list cannot be read"
    owner, _flags, aces = parsed
    if owner not in _SYSTEM | _ADMINS:
        return "it is not owned by SYSTEM or Administrators"
    for kind, rights, who in aces:
        if kind != "A" or who in _SYSTEM | _ADMINS:
            continue
        if not _rights(rights)[1]:
            return f"{who} may change it"
    return None


def _is_reparse(path: Path) -> bool:
    """링크 · 정션이면 참 — 따라가지 않는다."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _has_console() -> bool:
    stream = sys.stdin
    try:
        return stream is not None and stream.isatty()
    except (OSError, ValueError):
        return False


class Sshd:
    """`win_sshd.run` 의 진짜 세계."""

    def __init__(self, world: Any) -> None:
        self.world = world
        self.folder = ssh_folder()
        self.system = Path(winapi.system_folder())

    def _path(self, name: str) -> Path:
        if name == "sshd_config_default":
            return self.system / "OpenSSH" / name
        if name not in ("sshd_config", "rcm.conf"):
            raise ValueError(name)
        return self.folder / name

    def feature(self) -> str | None:
        text = self.world._ps(
            winnet.PREAMBLE + f"(Get-WindowsCapability -Online -Name '{CAPABILITY}').State\n"
        ).strip()
        return {"Installed": "present", "NotPresent": "absent"}.get(text)

    def install_feature(self) -> None:
        self.world._ps(
            winnet.PREAMBLE + f"Add-WindowsCapability -Online -Name '{CAPABILITY}' | Out-Null\n"
        )

    def remove_feature(self) -> None:
        self.world._ps(
            winnet.PREAMBLE + f"Remove-WindowsCapability -Online -Name '{CAPABILITY}' | Out-Null\n"
        )

    def _service(self, script: str) -> None:
        self.world._ps(winnet.PREAMBLE + script + "\n")

    def service_start(self) -> None:
        self._service("Start-Service sshd")

    def service_stop(self) -> None:
        self._service("Stop-Service sshd -Force")

    def service_restart(self) -> None:
        self._service("Restart-Service sshd")

    def service_auto(self) -> None:
        self._service("Set-Service sshd -StartupType Automatic")

    def read(self, name: str) -> bytes | None:
        try:
            return self._path(name).read_bytes()
        except FileNotFoundError:
            return None

    def write(self, name: str, data: bytes) -> None:
        path = self._path(name)
        if name == "rcm.conf":
            # 소유자가 Administrators 이고 사용자는 쓸 수 없다 — 처음부터 그 목록으로 만든다
            with contextlib.suppress(FileNotFoundError):
                path.unlink()
            fd = winapi.create_file(path, _CONF_SDDL)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)  # 있는 파일의 접근 목록을 그대로 둔다

    def delete(self, name: str) -> None:
        with contextlib.suppress(FileNotFoundError):
            self._path(name).unlink()

    def effective(self, user: str) -> dict[str, str]:
        done = subprocess.run(
            [
                str(self.system / "OpenSSH" / "sshd.exe"),
                "-T",
                "-C",
                f"user={user},host=x,addr=127.0.0.1",
            ],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
            check=False,
            env=winapi.clean_environment(),
            creationflags=winapi.CREATE_NO_WINDOW,
        )
        if done.returncode != 0:
            raise OSError("sshd -T failed")
        return parse_effective(done.stdout.decode("utf-8", "replace"))

    def narrow_firewall(self) -> bool:
        text = self.world._ps(
            winnet.PREAMBLE
            + f"$r = Get-NetFirewallRule -Name '{RULE}' -ErrorAction SilentlyContinue\n"
            f"if ($r) {{ Set-NetFirewallRule -Name '{RULE}' -Profile Private,Domain; 'yes' }}\n"
        )
        return text.strip() == "yes"

    def firewall_profile(self) -> str | None:
        """규칙이 지금 적용되는 범주(`Private, Domain` …). 규칙이 없거나 읽지 못하면 None."""
        text = self.world._ps(
            winnet.PREAMBLE
            + f"$r = Get-NetFirewallRule -Name '{RULE}' -ErrorAction SilentlyContinue\n"
            "if ($r) { [string]$r.Profile }\n"
        )
        return text.strip() or None


class Keys:
    """`admin_key` 의 진짜 세계 — `%ProgramData%\\ssh\\administrators_authorized_keys`. 폴더를 먼저
    확인하고(소유자 · 접근 목록 · 링크), 처음부터 최종 접근 목록을 가진 임시 파일에 써서 바꾼다."""

    def __init__(self, world: Any) -> None:
        self.world = world
        self.path = ssh_folder() / "administrators_authorized_keys"

    def folder_problem(self) -> str | None:
        folder = self.path.parent
        if not folder.is_dir() or _is_reparse(folder):
            return f"the folder {folder} is missing or is a link; install OpenSSH Server first"
        try:
            why = folder_acl_problem(winapi.read_sddl(folder))
        except OSError:
            why = "its access list cannot be read"
        return f"the folder {folder} is not safe for the key file: {why}" if why else None

    def _check(self) -> None:
        why = self.folder_problem()
        if why is None and _is_reparse(self.path):
            why = f"the key file {self.path} is a link"
        if why is not None:
            raise OSError(why)

    def read(self) -> str | None:
        self._check()
        try:
            return self.path.read_bytes().decode("utf-8")  # 줄바꿈을 바꾸지 않는다
        except FileNotFoundError:
            return None

    def write(self, text: str) -> None:
        self._check()
        temp = self.path.with_name(f".rcm-{secrets.token_hex(8)}.tmp")
        try:
            with os.fdopen(winapi.create_file(temp, KEY_FILE_SDDL), "wb") as f:
                f.write(text.encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            winfiles.replace(temp, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                temp.unlink()
            raise

    def protect(self) -> None:
        """파일은 처음부터 최종 접근 목록으로 만들어 바꿔 놓았다 — 다시 줄 것이 없다. 확인은
        `protected()` 가 한다."""

    def protected(self) -> bool | None:
        try:
            return acl_only_trusted(winapi.read_sddl(self.path))
        except OSError:
            return None

    def now(self) -> datetime:
        return datetime.now(UTC)

    def confirm(self, text: str) -> bool:
        """승격된 콘솔의 확인 — 분명한 「예」(빈 줄 · y · yes)만 예다. 콘솔이 없거나 읽지 못하거나
        모르는 답이면 아니요다(P-b)."""
        if not _has_console():
            return False
        print(text)
        try:
            answer = input("Put it in? [Y/n] ")
        except (EOFError, OSError):
            return False
        return answer.strip().lower() in ("", "y", "yes")


# ── 옮기기의 세계 ────────────────────────────────────────────────────────────


def _get(url: str, token: str) -> Any:
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(request, timeout=IDLE_SECONDS) as answer:  # noqa: S310
        return json.loads(answer.read(1 << 20).decode("utf-8"))


def main_idle(home: Path, get: Callable[[str, str], Any] = _get) -> str:
    """메인이 본 이 워커의 레인이 모두 `idle` 인가(§4.9 의 2). 레인이 없거나 `idle` 이 아니거나 닿지
    못하거나 읽을 수 없으면 쉬지 않는다."""
    try:
        from .config import load_worker_config

        cfg = load_worker_config(home / ".config" / "rcm" / "worker.toml", environ={})
        base = cfg.server.rstrip("/")
        if not cfg.token or not base.startswith(("http://", "https://")):
            return "unknown"
        name = get(base + "/api/whoami", cfg.token).get("name")
        rows = [
            w
            for w in get(base + "/api/status", cfg.token).get("server", {}).get("workers", [])
            if w.get("worker") == name
        ]
    except (OSError, ValueError, AttributeError, urllib.error.URLError):
        return "unknown"
    if not rows:
        return "unknown"
    return "idle" if all(w.get("state") == "idle" for w in rows) else "busy"


def tree_idle(world: Any, label: str) -> str:
    """작업의 실행 중 인스턴스(`EnginePID`) 아래 워커 프로세스에 자식이 없는가. 찾지 못하면 쉬지
    않는 것으로 본다."""
    try:
        text = world._ps(
            winnet.PREAMBLE + "$s = New-Object -ComObject Schedule.Service\n$s.Connect()\n"
            f"$s.GetRunningTasks(0) | Where-Object {{ $_.Name -eq '{label}' }} | "
            "ForEach-Object { [string]$_.EnginePID }\n"
        )
        engine = int(text.split()[0])
        parents = winapi.process_parents()
    except (OSError, ValueError, IndexError):
        return "unknown"
    workers = {pid for pid, parent in parents.items() if parent == engine}
    busy = any(parent in workers for parent in parents.values())
    return "busy" if busy else "idle"


def take_locks(home: Path) -> Callable[[], None] | None:
    """설정 잠금과 워커 세션 잠금(앞단 폴더의 잠금)을 쥔다. 못 쥐면 None."""
    from .worker_launch import front_folder

    stack = contextlib.ExitStack()
    try:
        stack.enter_context(config_lock.hold(home / ".config" / "rcm" / "worker.toml"))
        data = home / ".local" / "share" / "rcm-worker"
        with contextlib.suppress(OSError, ValueError):
            from .config import load_worker_config

            data = load_worker_config(
                home / ".config" / "rcm" / "worker.toml", environ={}
            ).data_path
        folder = front_folder(data)
        if folder.parent.exists():
            folder.mkdir(parents=True, exist_ok=True)
            fd = winfiles.try_lock(folder / "lock")
            if fd is None:
                stack.close()
                return None
            stack.callback(winfiles.unlock, fd)
    except config_lock.CannotLock:
        stack.close()
        return None
    return stack.close


def fetch_main_key(config: str) -> Any:
    """sshd 가 뜬 뒤 승격된 쪽에서 메인에게 키를 받는다(13.9). 받지 못하면 None — 이유는 표준 오류에
    남는다. 설정 파일은 이 계정(같은 SID)의 것이다."""
    import socket
    import sys

    from . import admin_key as akey
    from . import ssh_offer
    from .client import WorkerClient
    from .config import load_worker_config

    try:
        cfg = load_worker_config(config, environ={})
        if not (cfg.pair_secret and cfg.pair_id):
            print("ssh: this worker is not paired", file=sys.stderr)
            return None
        client = WorkerClient(cfg.server, cfg.token, pair_secret=cfg.pair_secret, pool=cfg.pool)
        offer = ssh_offer.SshOffer(
            data_path=cfg.data_path,
            name=cfg.name or socket.gethostname().split(".")[0],
            pair_secret=cfg.pair_secret,
            ssh_port=cfg.ssh_port,
            ssh_authorized_keys=cfg.ssh_authorized_keys,
            post=lambda body: client._post("/worker/ssh", body),
            contact=lambda: None,
            heartbeat_seconds=60.0,
            log=lambda line: print(line, file=sys.stderr),
            server=cfg.server,
        )
        got = offer.fetch_main_key()
    except (OSError, ValueError) as e:
        print(f"ssh: no key was received ({e})", file=sys.stderr)
        return None
    if got is None:
        return None
    return akey.Key(got.public_key, got.fingerprint, got.server, got.user, got.pair_id)
