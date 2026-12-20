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
import subprocess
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
_TRUSTED_ONLY = frozenset({"SY", "BA", "S-1-5-18", "S-1-5-32-544"})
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


def acl_only_trusted(sddl: str) -> bool:
    """접근 목록이 상속을 끊었고(`D:P`) SYSTEM · Administrators 만 갖는다(WM176)."""
    dacl = sddl.partition("D:")[2]
    if not dacl.startswith("P"):
        return False
    aces = _ACE.findall(dacl)
    return bool(aces) and all(a[3] in _TRUSTED_ONLY and a[0] == "A" for a in aces)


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


class Keys:
    """`admin_key` 의 진짜 세계 — `%ProgramData%\\ssh\\administrators_authorized_keys`."""

    def __init__(self, world: Any) -> None:
        self.world = world
        self.path = ssh_folder() / "administrators_authorized_keys"

    def read(self) -> str | None:
        try:
            return self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    def write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(text.encode("utf-8"))

    def protect(self) -> None:
        icacls = Path(winapi.system_folder()) / "icacls.exe"
        done = subprocess.run(
            [
                str(icacls),
                str(self.path),
                "/inheritance:r",
                "/grant",
                "*S-1-5-18:F",
                "/grant",
                "*S-1-5-32-544:F",
            ],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
            check=False,
            env=winapi.clean_environment(),
            creationflags=winapi.CREATE_NO_WINDOW,
        )
        if done.returncode != 0:
            raise OSError(winnet.error_text(done.stderr + done.stdout) or "icacls failed")

    def protected(self) -> bool | None:
        try:
            return acl_only_trusted(winapi.read_sddl(self.path))
        except OSError:
            return None

    def now(self) -> datetime:
        return datetime.now(UTC)

    def confirm(self, text: str) -> bool:
        print(text)
        try:
            answer = input("Put it in? [Y/n] ")
        except (EOFError, OSError):
            return True  # 콘솔이 없으면 기본 답(예)이다
        return answer.strip().lower() not in ("n", "no")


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
