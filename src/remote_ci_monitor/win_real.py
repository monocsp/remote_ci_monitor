"""승격된 단계가 쓰는 진짜 세계 가운데 옮기기 · sshd · 관리자 키 몫(M17 PR9).

`elevated.RealWorld` 가 이 모듈의 클래스를 돌려준다. 순서와 판단은 `win_move` · `win_sshd` ·
`admin_key` 에 있고 여기에는 Windows 에 묻고 시키는 줄만 있다 — 그래서 가짜 세계로 도는 단위
시험은 이 파일을 지나지 않는다. 진짜 Windows 에서 읽기만 하는 줄은 `windows_only` 시험이 본다.
쓰는 줄은 마지막 실기(`scripts/acceptance/m17_pr9_live.sh`)가 본다.
"""

from __future__ import annotations

import contextlib
import os
import re
import secrets
import subprocess
import sys
import time
import tomllib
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

    def _trusted_folder(self) -> None:
        """설정을 쓰거나 호스트 키를 만들기 전에 `ssh` 폴더가 관리자 키 폴더와 같은 검사(링크가
        아니고, 소유자와 접근 목록이 믿을 만하다)를 지나야 한다 — 아니면 거절한다(R3-6)."""
        folder = self.folder
        if not folder.exists() and not _is_reparse(folder):
            folder.mkdir(parents=True)
        if not folder.is_dir() or _is_reparse(folder):
            raise OSError(f"the folder {folder} is not a plain folder")
        try:
            why = folder_acl_problem(winapi.read_sddl(folder))
        except OSError:
            why = "its access list cannot be read"
        if why:
            raise OSError(f"the folder {folder} is not safe for OpenSSH's files: {why}")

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

    def generate_host_keys(self) -> None:
        """`ssh-keygen -A` — 시스템 OpenSSH 폴더의 프로그램을 깨끗한 환경으로(A1). 이미 있는 키는
        건드리지 않는다. 서비스는 띄우지 않는다."""
        self._trusted_folder()
        done = subprocess.run(
            [str(self.system / "OpenSSH" / "ssh-keygen.exe"), "-A"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
            check=False,
            env=winapi.clean_environment(),
            creationflags=winapi.CREATE_NO_WINDOW,
        )
        if done.returncode != 0:
            raise OSError("ssh-keygen -A failed")

    def service_auto(self) -> None:
        self._service("Set-Service sshd -StartupType Automatic")

    def read(self, name: str) -> bytes | None:
        try:
            return self._path(name).read_bytes()
        except FileNotFoundError:
            return None

    def write(self, name: str, data: bytes) -> None:
        path = self._path(name)
        self._trusted_folder()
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
        if os.path.lexists(self.path) and self.protected() is not True:
            # 사용자가 쓸 수 있는 파일의 줄을 믿을 수 있는 새 파일로 옮기지 않는다(HIGH-5)
            raise OSError(
                f"the key file {self.path} is not owned and guarded by SYSTEM and Administrators"
            )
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


def _idle_client(cfg: Any) -> Any:
    """쉼을 묻는 짝지은 클라이언트 — 토큰을 싣기 전에 서버의 신원을 확인하고(`PairGate`) 리디렉트를
    따르지 않는다. 짝지은 비밀이 없으면 만들지 않는다(A8)."""
    from .client import Client, PairGate

    gate = PairGate(cfg.server, cfg.pair_secret)
    return Client(cfg.server, cfg.token, timeout=IDLE_SECONDS, follow_redirects=False, pair=gate)


def main_idle(
    home: Path, make_client: Callable[[Any], Any] = _idle_client, config: Path | None = None
) -> str:
    """메인이 본 이 워커의 레인이 모두 `idle` 인가(§4.9 의 2). 모르면 쉬지 않는다 — 이름이 없거나
    레인이 없거나 서버의 신원이 확인되지 않거나 닿지 못하거나 문서가 덜 왔으면 `unknown` 이다."""
    try:
        from .config import load_worker_config

        cfg = load_worker_config(config or home / ".config" / "rcm" / "worker.toml", environ={})
        base = cfg.server.rstrip("/")
        if not (cfg.token and cfg.pair_secret) or not base.startswith(("http://", "https://")):
            return "unknown"
        client = make_client(cfg)
        who = client.whoami()
        name = who.get("name") if isinstance(who, dict) else None
        # 이름이 없으면 메인 자신의 `worker: null` 줄과 맞는다
        if not isinstance(name, str) or not name:
            return "unknown"
        server = client.status().get("server")
        workers = server.get("workers") if isinstance(server, dict) else None
        if not isinstance(workers, list):
            return "unknown"
        rows = [w for w in workers if isinstance(w, dict) and w.get("worker") == name]
    except Exception:  # noqa: BLE001 — 닿지 못한 · 신원이 틀린 · 꼴이 틀린 모든 것은 쉬지 않는 것이다
        return "unknown"
    if not rows:
        return "unknown"
    return "idle" if all(w.get("state") == "idle" for w in rows) else "busy"


def tree_idle(world: Any, label: str) -> str:
    """작업의 실행 중 인스턴스(`EnginePID`) 아래 워커 프로세스에 자식이 없는가. 엔진이 표에 없거나
    그 아래 워커 프로세스가 하나도 없으면(표가 덜 읽혔거나 키퍼가 아직 워커를 띄우지 않았다) 쉬는
    것이 아니라 모른다."""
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
    if engine not in parents:
        return "unknown"
    workers = {pid for pid, parent in parents.items() if parent == engine}
    if not workers:
        return "unknown"
    busy = any(parent in workers for parent in parents.values())
    return "busy" if busy else "idle"


#: 잠금을 기다리는 시간(초) — 넘으면 못 쥔 것이다. 잠금이 안 쥐어지면 옮기지 않는다(C2)
LOCK_WAIT_SECONDS = 30.0


def _flock_try(path: Any) -> int | None:
    """POSIX 의 한 번 잠가 보기 — Windows 의 `winfiles.try_lock` 과 같은 뜻이다(시험용)."""
    import fcntl

    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _flock_unlock(fd: int) -> None:
    import fcntl

    with contextlib.suppress(OSError):
        fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)


class Locks:
    """옮기는 동안 쥐는 잠금들. 부르면 모두 놓는다. `release_data()` 는 데이터 폴더 안의 잠금만
    놓는다 — Windows 는 안에 열린 파일이 있는 폴더를 옮기지 못한다."""

    def __init__(self) -> None:
        self.config = contextlib.ExitStack()
        self.data = contextlib.ExitStack()

    def release_data(self) -> None:
        self.data.close()

    def __call__(self) -> None:
        self.data.close()
        self.config.close()


def _data_dirs(home: Path, root: Path, config: Path | None) -> list[Path]:
    """워커 데이터 폴더 후보 — 설정에 `data_dir` 이 적혀 있으면 그것, 아니면 옛 기본 자리와 새
    자리. **런타임의 자리 고르기(`paths`)를 부르지 않는다** — 옮기는 중에는 `Moving` 을 낸다(C5)."""
    if config is not None:
        try:
            doc = tomllib.loads(config.read_bytes().decode("utf-8"))
        except (OSError, ValueError):
            doc = {}
        raw = doc.get("data_dir")
        if isinstance(raw, str) and raw:
            if raw == "~" or raw.startswith(("~/", "~\\")):
                return [home / raw[2:]]
            return [Path(raw)]
    return [home / ".local" / "share" / "rcm-worker", root / "worker"]


def data_dir_problem(home: Path, root: Path) -> str | None:
    """워커 데이터 폴더가 요청한 계정의 프로필 안에 있고 그 사이에 링크가 없나 — 아니면 까닭(R3,
    HIGH-R2-4). 승격된 쪽이 사용자가 가리킨 곳에 잠금 · 세션 폴더를 만들면 안 된다."""
    config = next(
        (
            c
            for c in (home / ".config" / "rcm" / "worker.toml", root / "config" / "worker.toml")
            if c.is_file()
        ),
        None,
    )
    return _dirs_problem(_data_dirs(home, root, config), home)


def _dirs_problem(dirs: list[Path], home: Path) -> str | None:
    for data in dirs:
        if not os.path.lexists(data):
            continue
        if not _under(data, home):
            return (
                f"the worker's data folder {data} is not in this account's profile; rcm does not "
                "lock or move anything there. Move it into the profile or change data_dir"
            )
        here = data
        while here != here.parent and Path(os.path.normcase(here)) != Path(os.path.normcase(home)):
            if _is_reparse(here):
                return f"{here} is a link; rcm does not lock or move anything through it"
            here = here.parent
    return None


def take_locks(
    home: Path,
    root: Path | None = None,
    *,
    handover_only: bool = False,
    try_lock: Callable[[Any], int | None] | None = None,
    unlock: Callable[[int], None] | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Locks | None:
    """설정 잠금 · 워커 세션 잠금(파이썬 세션마다 `worker-sessions/<id>/lock` 과 앞단의 것) · 넘김
    잠금(`helper-handover.lock`)을 쥔다. 하나라도 못 쥐거나(살아 있는 쪽이 있다) 정해진 시간 안에
    설정 잠금을 못 쥐면 None — 막힌 채로 옮기지 않는다(C2). 새 자리와 옛 자리 둘 다 본다."""
    from .worker_launch import front_folder

    if try_lock is None or unlock is None:
        default = (
            (winfiles.try_lock, winfiles.unlock)
            if winapi.IS_WINDOWS
            else (
                _flock_try,
                _flock_unlock,
            )
        )
        try_lock, unlock = try_lock or default[0], unlock or default[1]
    root = root if root is not None else home / "AppData" / "Local" / "rcm"
    locks = Locks()
    config = next(
        (
            c
            for c in (home / ".config" / "rcm" / "worker.toml", root / "config" / "worker.toml")
            if c.is_file()
        ),
        None,
    )
    deadline = monotonic() + LOCK_WAIT_SECONDS

    def take(path: Path) -> bool:
        fd = try_lock(path)
        if fd is None:
            return False
        locks.data.callback(unlock, fd)
        return True

    try:
        # 설정 잠금 아래에서 폴더를 한 번만 읽고 검증한다 — 그 목록만 쓴다(HIGH-R3-3)
        if config is not None:
            if _is_reparse(config):
                raise config_lock.Interrupted
            locks.config.enter_context(
                config_lock.hold(
                    config, stop=lambda: monotonic() >= deadline, sleep=sleep, monotonic=monotonic
                )
            )
        dirs = _data_dirs(home, root, config)
        if _dirs_problem(dirs, home) is not None:  # 검증한 뿌리 밖에는 잠금도 폴더도 만들지 않는다
            raise config_lock.Interrupted
        taken: set[str] = set()  # 같은 잠금은 한 번만 — 두 손잡이는 서로를 막는다(MED-R2-3)

        def take_once(path: Path) -> bool:
            if _is_reparse(path) or not _under(path, home):
                return False
            key = os.path.normcase(os.path.realpath(path))
            if key in taken:
                return True
            if not take(path):
                return False
            taken.add(key)
            return True

        for data in dirs:
            if not data.is_dir():
                continue
            if not take_once(data / "helper-handover.lock"):
                raise config_lock.Interrupted
            if handover_only:  # 작업을 끝내기 전의 이른 잠금 — 세션 잠금은 작업이 끝난 뒤에 쥔다
                continue
            sessions = data / "worker-sessions"
            if sessions.is_dir():
                if _is_reparse(sessions):
                    raise config_lock.Interrupted
                for child in sorted(sessions.iterdir()):
                    lock = child / "lock"
                    if _is_reparse(child):
                        raise config_lock.Interrupted
                    if child.is_dir() and lock.is_file() and not take_once(lock):
                        raise config_lock.Interrupted
            front = front_folder(data)
            if _is_reparse(front):  # 만들기 전에 본다(S-LOW-1)
                raise config_lock.Interrupted
            front.mkdir(parents=True, exist_ok=True)
            if _is_reparse(front) or not take_once(front / "lock"):
                raise config_lock.Interrupted
    except (config_lock.CannotLock, config_lock.Interrupted, OSError):
        locks()
        return None
    return locks


_OPENSSH_TOOLS = frozenset({"ssh", "ssh-keygen", "ssh-keyscan", "sshd"})
_HOST_KEY_FILES = (
    "ssh_host_ed25519_key.pub",
    "ssh_host_ecdsa_key.pub",
    "ssh_host_rsa_key.pub",
)


def offer_env() -> Any:
    """승격된 쪽의 `SshOffer` 가 쓰는 바깥 — 프로그램은 시스템 폴더의 OpenSSH 에서만 찾고 깨끗한
    환경으로 돌린다. PATH · `ProgramData` · `USERNAME` 처럼 사용자가 바꿀 수 있는 환경 변수는
    보지 않는다 (A1, WM159)."""
    from . import ssh_offer

    openssh = Path(winapi.system_folder()) / "OpenSSH"

    def which(name: str) -> str | None:
        if name not in _OPENSSH_TOOLS:
            return None
        found = openssh / f"{name}.exe"
        return str(found) if found.is_file() else None

    def run(
        argv: list[str], timeout: float = ssh_offer.STEP_TIMEOUT, stderr: bool = False
    ) -> tuple[int, str]:
        program = which(argv[0]) if argv else None
        if program is None:
            return 127, ""
        try:
            done = subprocess.run(
                [program, *argv[1:]],
                capture_output=True,
                text=True,
                errors="replace",  # mutcheck: win-real-offer-run-decode-strict
                timeout=timeout,
                check=False,
                stdin=subprocess.DEVNULL,
                env=winapi.clean_environment(),
                creationflags=winapi.CREATE_NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            return 124, ""
        except OSError:
            return 126, ""
        return done.returncode, (done.stderr if stderr else done.stdout)

    def host_keys() -> list[str]:
        out: list[str] = []
        for name in _HOST_KEY_FILES:
            try:
                parts = (ssh_folder() / name).read_text(encoding="utf-8").split()
            except OSError:
                continue
            if len(parts) >= 2:
                out.append(f"{parts[0]} {parts[1]}")
        return out

    return ssh_offer.Env(
        which=which,
        run=run,
        host_keys=host_keys,
        user=winapi.user_name,
        is_admin=winapi.is_admin_member,
    )


def _make_client(cfg: Any) -> Any:
    """짝지은 워커 클라이언트 — 토큰을 싣기 전에 서버의 신원을 확인하고 리디렉트를 따르지 않는다."""
    from .client import WorkerClient

    return WorkerClient(cfg.server, cfg.token, pair_secret=cfg.pair_secret, pool=cfg.pool)


def _under(child: Path, parent: Path) -> bool:
    try:
        return Path(os.path.realpath(child)).is_relative_to(Path(os.path.realpath(parent)))
    except (OSError, ValueError):
        return False


def fetch_main_key(
    config: str,
    *,
    make_client: Callable[[Any], Any] = _make_client,
    env: Any = None,
    profile: str | None = None,
) -> Any:
    """sshd 가 뜬 뒤 승격된 쪽에서 메인에게 키를 받는다(13.9). 받지 못하면 None — 이유는 표준 오류에
    남는다. 이 길은 **좁다**: 워커 설정과 데이터 폴더는 요청한 계정의 프로필 아래여야 하고(A13),
    프로그램은 시스템 OpenSSH 만 쓰며(A1), 메인이 거절해도 사용자 파일을 치우지 않고(A2), 서버의
    신원은 짝지은 클라이언트가 확인한다(A8)."""
    import sys

    from . import admin_key as akey
    from . import ssh_offer
    from .config import load_worker_config

    def say(line: str) -> None:
        print(line, file=sys.stderr)

    try:
        home = Path(profile or winapi.user_profile_dir())
        cfg_path = Path(config)
        if cfg_path.name != "worker.toml" or not _under(cfg_path, home):
            say("ssh: the worker configuration is not in this account's profile; no key was asked")
            return None
        cfg = load_worker_config(config, environ={})
        data = cfg.data_path
        if not _under(data, home):
            say("ssh: the worker's data folder is not in this account's profile; no key was asked")
            return None
        if not (cfg.pair_secret and cfg.pair_id):
            say("ssh: this worker is not paired")
            return None
        client = make_client(cfg)
        who = client._inner.whoami()  # 짝지은 클라이언트가 서버의 신원을 확인한 뒤 토큰을 싣는다
        name = who.get("name") if isinstance(who, dict) else None
        if not isinstance(name, str) or not name:
            say("ssh: the main computer did not say who this worker is; no key was asked for")
            return None
        offer = ssh_offer.SshOffer(
            data_path=data,
            name=name,
            pair_secret=cfg.pair_secret,
            ssh_port=cfg.ssh_port,
            ssh_authorized_keys=cfg.ssh_authorized_keys,
            post=lambda body: client._post("/worker/ssh", body),
            contact=lambda: None,
            heartbeat_seconds=60.0,
            log=say,
            env=env or offer_env(),
            server=cfg.server,
        )
        got = offer.fetch_main_key(cleanup=False, record=False)
    except (OSError, ValueError) as e:
        say(f"ssh: no key was received ({e})")
        return None
    except Exception as e:  # noqa: BLE001 — 서버가 답하지 않은 모든 것: 키 없음이다
        say(f"ssh: no key was received ({type(e).__name__})")
        return None
    if got is None:
        return None
    return akey.Key(got.public_key, got.fingerprint, got.server, got.user, got.pair_id)
