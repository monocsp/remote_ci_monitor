"""서브 쪽 SSH 준비(M10 §4.8 · §4.10, 결정 618 ~ 622).

짝지은 파이썬 워커는 등록한 뒤 한 번 메인에 SSH 제안을 보낸다. 묻지 않는다(LV57). 순서는 이렇다.

1. 이 컴퓨터가 준비할 수 있는지 본다 — OS · 기본 자리 규칙 · `ssh-keygen` · `sshd -G` 의 포트와 키
   파일 · 배너 · 임시 키로 하는 자체 시험(루프백). 하나라도 어긋나면 `not_prepared` 와 그 까닭을
   보낸다.
2. 메인이 준 공개키는 `ssh_mac` · `options == "restrict,pty"` · 키 꼴을 모두 확인해야 쓴다. 줄은
   서브가 직접 만든다. 하나라도 어긋나면 쓰지 않고 `not_prepared` 다(위조된 메인에 알릴 것이 없다).
   Windows 워커도 같은 순서다(M17 §4.4). 계정이 Administrators 그룹이면 sshd 는 사용자 파일이 아니라
   `administrators_authorized_keys` 만 읽는데 그 파일은 승격해야 고칠 수 있다. 그래서 이 모듈은 어느
   키 파일에도 쓰지 않고 `admin_keys_need_elevation` 과 `ssh-admin-wanted` 표시만 남긴다. 설치기가
   먼저 `fetch_main_key` 로 메인의 키를 받아 승격 단계에 넘기고, `installed.json` 이 그 키의 지문 ·
   이 짝의 id · 만료 전의 줄을 말하는 동안에는 제안도 보내지 않는다(메인이 키를 돌리지 않는다).
   키를 받은 뒤 하루(`ADMIN_PENDING_GRACE`)는 설치기가 줄을 넣을 시간이라 아무것도 보내지 않는다.
3. 줄에는 7일짜리 `expiry-time` 이 붙는다. 한 시간마다 남은 기한이 6일보다 짧고 마지막 2H 안에
   메인의 heartbeat 를 받았으면 7일로 다시 쓴다.

지우는 일은 치우기(`leave_cleanup`)와 J6 만 한다: `remove_line(data_path)` 는 상태 파일의 `line` 과
바이트가 같은 줄만 뺀다. 이 모듈의 쓰기는 `RemoteWorker.run` 이 끝날 때 `close()` 로 기다린 뒤에야
치우기가 시작된다(LV168).
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from remote_ci_monitor import paths, winapi, winfiles
from remote_ci_monitor import setup as account_setup
from remote_ci_monitor.client import redact_userinfo
from remote_ci_monitor.core import pairing as pair_core
from remote_ci_monitor.core import sshfiles as sf

LABEL_OFFER = pair_core.LABEL_SSH_OFFER
LABEL_ACCEPT = pair_core.LABEL_SSH_ACCEPT
#: `not_prepared` 를 다시 제안하기까지(초) · 메인이 꺼 둔 것을 다시 묻기까지(초)
RETRY_NOT_PREPARED = 3600.0
RETRY_DEVICE_SSH_OFF = 86400.0
#: 기한을 보는 간격(초)과 「메인과 연락했다」로 치는 길이(2H, H = heartbeat 초)
TICK_SECONDS = 3600.0
HOST_KEY_DIR = Path("/etc/ssh")
#: 승격 없는 쪽이 `state\` 에 남기는 내용 없는 표시 — 「관리자 키 파일에서 바꿀 것이 있다」
#: (M17 §4.4).
#: 무엇을 넣고 지울지는 승격된 쪽이 그때 메인에서 받은 키와 `installed.json` 으로 정한다
ADMIN_WANTED = "ssh-admin-wanted"  # leave_ssh_flag.FLAG_NAME 과 같은 이름이다
#: 키를 받고 설치기가 줄을 넣기까지 기다리는 시간 ·
#: 설치 기록의 만료가 지금에서 이보다 멀면 믿지 않는다
ADMIN_PENDING_GRACE = timedelta(days=1)
ADMIN_RECORD_MAX = timedelta(days=31)
HOST_KEY_NAMES = ("ssh_host_ed25519_key.pub", "ssh_host_ecdsa_key.pub", "ssh_host_rsa_key.pub")
STEP_TIMEOUT = 20.0
#: 명세 §4.8 의 시한(초) — `sshd -G` · 배너 · 자체 시험의 `ssh`
SSHD_G_TIMEOUT = 2.0
BANNER_TIMEOUT = 2.0
SELFTEST_TIMEOUT = 10.0
#: 자체 시험이 어긋났을 때 로그에 남기는 `ssh` 오류 줄의 길이 상한
ERR_LOG_CHARS = 200


def _utc(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _iso(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_run(
    argv: list[str], timeout: float = STEP_TIMEOUT, stderr: bool = False
) -> tuple[int, str]:
    """외부 프로그램 하나 — 없거나 시한을 넘기면 (127 · 124, ""). `stderr` 면 두 번째 값이 표준
    오류다."""
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            errors="replace",  # mutcheck: ssh-offer-run-decode-strict
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 126, ""
    return done.returncode, (done.stderr if stderr else done.stdout)


def default_banner(port: int, timeout: float = BANNER_TIMEOUT) -> bool:
    """`127.0.0.1:<port>` 가 `SSH-2.0-` 배너를 내는가 — 연결 하나, 읽기만."""
    want = b"SSH-2.0-"
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as conn:
            conn.settimeout(timeout)
            got = b""
            while len(got) < len(want):
                chunk = conn.recv(len(want) - len(got))
                if not chunk:
                    break
                got += chunk
            return got == want
    except OSError:
        return False


def host_key_dir() -> Path:
    """sshd 의 호스트 키 폴더. Windows 는 `%ProgramData%/ssh` 다(승격 없는 계정은 못 읽는다)."""
    if winapi.IS_WINDOWS:
        return Path(os.environ.get("ProgramData") or "C:/ProgramData") / "ssh"
    return HOST_KEY_DIR


def default_host_keys() -> list[str]:
    out: list[str] = []
    for name in HOST_KEY_NAMES:
        try:
            parts = (host_key_dir() / name).read_text(encoding="utf-8").split()
        except OSError:
            continue
        if len(parts) >= 2:
            out.append(f"{parts[0]} {parts[1]}")
    return out


def default_is_wsl() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8").lower()
    except OSError:
        return False


def default_user() -> str:
    if winapi.IS_WINDOWS:
        return os.environ.get("USERNAME", "")
    try:
        import pwd

        return pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError, OSError):
        return os.environ.get("USER", "")


def default_is_admin() -> bool:
    """이 계정이 Administrators 그룹인가(Windows). 판정이 실패하면 참이다."""
    return winapi.is_admin_member()


def default_acl_problem(path: Path) -> str | None:
    """남이 그 파일(없으면 폴더)을 바꿔치울 수 있으면 그 까닭. Windows sshd 는 소유자 · SYSTEM ·
    Administrators 밖의 누군가가 쓸 수 있는 키 파일을 무시한다(WM38)."""
    return winfiles.replace_problem(path)


def default_installed() -> dict[str, Any]:
    """`%ProgramData%/rcm/installed.json` — 승격된 단계가 쓰고 사용자도 읽는다. 없거나 못 읽으면
    빈 사전이다."""
    from remote_ci_monitor import doctor

    return doctor.read_installed()


def default_installed_problem() -> str | None:
    """`installed.json` 을 믿어도 되는가 — 그 파일과 `%ProgramData%/rcm` 폴더를 승격 없는 쪽이
    바꿔치울 수 없고 링크도 아니면 None, 아니면 까닭 한 줄. 없는 것은 읽을 것도 없으니 문제가
    아니다. Windows 만 본다. 판정은 `installed.trust_problem` 이 한다."""
    if not winapi.IS_WINDOWS:
        return None
    from remote_ci_monitor import installed

    return installed.trust_problem()


def default_mark_admin_wanted() -> None:
    """`state/ssh-admin-wanted` 에 내용 없는 표시를 남긴다. 승격 없이 쓸 수 있는 자리다."""
    folder = paths.state_dir()
    sf.make_folder(folder)
    sf.atomic_write(folder / ADMIN_WANTED, b"")


@dataclass
class Env:
    """바깥 세계로 나가는 자리 — 시험이 모두 갈아 끼운다."""

    platform: str = sys.platform
    is_wsl: Callable[[], bool] = default_is_wsl
    run: Callable[..., tuple[int, str]] = default_run
    banner: Callable[[int], bool] = default_banner
    which: Callable[[str], str | None] = shutil.which
    host_keys: Callable[[], list[str]] = default_host_keys
    user: Callable[[], str] = default_user
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    #: Windows 만 쓴다 — 계정이 Administrators 그룹인가 · 키 파일이 남에게 열려 있나 · 표시 쓰기
    is_admin: Callable[[], bool] = default_is_admin
    acl_problem: Callable[[Path], str | None] = default_acl_problem
    mark_admin_wanted: Callable[[], None] = default_mark_admin_wanted
    #: 관리자 계정만 쓴다 — 설치기가 적은 `installed.json` 의 내용(`ssh.admin_key`)
    installed: Callable[[], dict[str, Any]] = default_installed
    #: `installed.json` 을 믿어도 되는가 — 문제가 있으면 그 까닭(없으면 None)
    installed_problem: Callable[[], str | None] = default_installed_problem
    #: 줄을 쓰기 직전에 부르는 자리(LV168 의 멈춤)
    before_write: Callable[[], None] | None = None


# ── 상태 파일 ────────────────────────────────────────────────────────────────


def state_path(data_path: Path) -> Path:
    return Path(data_path) / "ssh" / "state.json"


def read_state(data_path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(state_path(data_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("v") == 1 else None


STATE_LOCK_SECONDS = 10.0


@contextlib.contextmanager
def state_lock(
    data_path: Path,
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[None]:
    """`ssh/state.json` 을 읽고 고쳐 쓰는 동안 쥐는 잠금(M17 §13.9). Windows 에서는 설치기의 승격된
    단계와 워커가 같은 파일을 고친다 — 한쪽이 읽은 사이에 다른 쪽이 쓰면 지문과 표시가 어긋난다.
    잠금 파일은 `ssh/state.lock`, 몇 초 안에 못 쥐면 `TimeoutError`. POSIX 는 쓰는 쪽이 워커
    하나라 잠그지 않는다."""
    if sys.platform != "win32":
        yield
        return
    from . import winfiles

    folder = Path(data_path) / "ssh"
    sf.make_folder(folder)
    deadline = clock() + STATE_LOCK_SECONDS
    fd = winfiles.try_lock(folder / "state.lock")
    while fd is None:
        if clock() >= deadline:
            raise TimeoutError("ssh/state.json is held by another rcm process")
        sleep(0.2)
        fd = winfiles.try_lock(folder / "state.lock")
    try:
        yield
    finally:
        winfiles.unlock(fd)


def commit_admin_pending(
    data_path: Path,
    pair_id: str | None,
    fingerprint: str,
    *,
    now: Callable[[], datetime],
    server: str = "",
    port: int | None = None,
) -> None:
    """승격된 단계가 관리자 키를 받아 적은 **뒤에** 승격 없는 설치기가 부른다 — 워커가 같은 키를
    다시 제안하지 않게 `admin_pending` 을 적는다(R3). 상태 파일은 사용자의 것이므로 사용자의
    권한으로 쓴다."""
    with state_lock(data_path):
        old = read_state(data_path) or {}
        write_state(
            data_path,
            {
                "v": 1,
                "pair_id": pair_id,
                "server": old.get("server") or server,  # 이어받을 상태가 없으면 설정이 아는 주소
                "path": None,
                "line": None,
                "host_keys": old.get("host_keys", []),
                "port": old.get("port") if old.get("port") is not None else port,
                "user": old.get("user"),
                "prev_line": None,
                "prev_path": None,
                "state": "admin_pending",
                "why": None,
                "expires_at": None,
                "renewed_at": None,
                "at": _iso(now()),
                "fingerprint": fingerprint,
                "last_fingerprint": fingerprint,
            },
        )


def commit_recorded_admin_key(environ: Any, config: Path, *, now: Callable[[], datetime]) -> None:
    """`installed.json` 의 관리자 키 지문을 워커의 `admin_pending` 으로 적는다 —
    승격 없이, 설치기와 `rcm setup --apply-ssh-key` 가 요청이 돌아온 뒤 부른다. 기록이 없으면
    `OSError`."""
    from . import installed
    from .config import load_worker_config

    ssh = installed.read(environ).get("ssh")
    key = ssh.get("admin_key") if isinstance(ssh, dict) else None
    if not isinstance(key, dict) or not isinstance(key.get("fingerprint"), str):
        raise OSError("installed.json has no administrator key record")
    cfg = load_worker_config(config, environ={})
    pair_id = key.get("pair_id")
    commit_admin_pending(
        cfg.data_path,
        pair_id if isinstance(pair_id, str) else None,
        key["fingerprint"],
        now=now,
        server=cfg.server or "",
        port=cfg.ssh_port,
    )


def write_state(data_path: Path, doc: dict[str, Any]) -> None:
    path = state_path(data_path)
    sf.make_folder(path.parent)
    sf.atomic_write(path, json.dumps(doc, indent=1, sort_keys=True).encode(), mode=0o600)


def _read_text(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8", errors="surrogateescape")
    except FileNotFoundError:
        return ""


def _write_text(path: Path, text: str) -> None:
    sf.atomic_write(path, text.encode("utf-8", errors="surrogateescape"))


def remove_line(data_path: Path) -> bool:
    """치우기와 J6 이 부른다 — 상태 파일이 적어 둔 줄과 바이트가 같은 줄 하나만 뺀다. 파일 · 줄이
    없으면 아무것도 안 한다. 뺐으면 참. 상태 파일은 치우기가 옮기므로 여기서 지우지 않는다."""
    st = read_state(data_path)
    if not st:
        return False
    removed = False
    # 현재 줄과, 쓰는 도중에 멈췄을 때 남을 수 있는 직전 줄(`prev_*`)을 모두 찾는다
    for line_key, path_key in (("line", "path"), ("prev_line", "prev_path")):
        line, where = st.get(line_key), st.get(path_key)
        if not line or not where:
            continue
        path = Path(where)
        try:
            text = _read_text(path)
        except OSError:
            continue
        new = sf.remove_line(text, line)
        if new != text:
            _write_text(path, new)
            removed = True
    return removed


# ── 준비 ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class AdminKey:
    """`fetch_main_key` 의 결과 — 승격된 단계에 데이터로 넘길 것. 키 파일에는 아직 쓰지 않았다."""

    public_key: str
    fingerprint: str
    server: str
    user: str
    port: int
    #: 설치기가 `installed.json` 의 `ssh.admin_key.pair_id` 로 적는다(다시 짝지은 메인의 키와
    #: 섞이지 않게)
    pair_id: str


@dataclass
class Plan:
    """로컬에서 정한 것 — 준비할 수 없으면 `why` 만 있다."""

    why: str | None = None
    path: Path | None = None
    port: int = 22
    user: str = ""
    host_keys: list[str] = field(default_factory=list)


def _expand(template: str, home: Path, user: str) -> Path | None:
    """`%h` · `%u` · `%%` 를 풀고 상대 경로는 홈 기준으로. 모르는 `%` 는 못 푼다(None)."""
    out: list[str] = []
    i = 0
    while i < len(template):
        ch = template[i]
        if ch != "%":
            out.append(ch)
            i += 1
            continue
        nxt = template[i + 1 : i + 2]
        if nxt == "h":
            out.append(str(home))
        elif nxt == "u":
            out.append(user)
        elif nxt == "%":
            out.append("%")
        else:
            return None
        i += 2
    path = Path("".join(out))
    return path if path.is_absolute() else home / path


def _sshd_values(out: str) -> tuple[int | None, list[str]]:
    port: int | None = None
    files: list[str] = []
    for line in out.splitlines():
        key, _, value = line.partition(" ")
        if key == "port" and port is None and value.strip().isdigit():
            port = int(value.strip())
        elif key == "authorizedkeysfile":
            files = value.split()
    return port, files


class SshOffer:
    """워커 하나의 SSH 준비. 스레드 하나가 한 번에 한 가지 일을 한다."""

    def __init__(
        self,
        *,
        data_path: Path,
        name: str,
        pair_secret: str,
        ssh_port: int,
        ssh_authorized_keys: str,
        post: Callable[[dict[str, Any]], dict[str, Any] | None],
        contact: Callable[[], datetime | None],
        heartbeat_seconds: float,
        log: Callable[[str], None],
        env: Env | None = None,
        server: str = "",
    ):
        self.data_path = Path(data_path)
        self.name = name
        self.ssh_port = ssh_port
        self.ssh_authorized_keys = ssh_authorized_keys
        self._post = post
        self._contact = contact
        self._heartbeat = heartbeat_seconds
        self.log = log
        self.env = env or Env()
        #: 메인의 주소(글자). `fetch_main_key` 가 승격된 쪽에 보여 줄 확인 화면에 싣는다
        self.server = server
        parsed = pair_core.parse_pair_secret(pair_secret)
        self.pair_id, self._k = parsed if parsed else (None, b"")
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._closed = False
        #: `close()` 가 불렸다 — 시험이 기다리는 신호(쓰기가 끝나기 전에도 선다)
        self.closing = threading.Event()
        self._last_tick: datetime | None = None

    # ── 스레드 ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        """등록 뒤 한 번. 이미 일이 돌고 있거나 닫혔으면 아무것도 안 한다."""
        self._spawn(self.prepare)

    def tick(self) -> None:
        """heartbeat 고리가 매번 부른다 — 한 시간에 한 번만 일한다."""
        now = self.env.now()
        with self._lock:
            if self._closed or (
                self._last_tick is not None
                and now - self._last_tick < timedelta(seconds=TICK_SECONDS)
            ):
                return
            self._last_tick = now
        self._spawn(self.periodic)

    def _spawn(self, target: Callable[[], None]) -> None:
        with self._lock:
            if self._closed or self.pair_id is None:
                return
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._guarded, args=(target,), name="ssh-offer", daemon=True
            )
            self._thread.start()

    def _guarded(self, target: Callable[[], None]) -> None:
        try:
            target()
        except Exception as e:  # noqa: BLE001 — SSH 준비가 워커를 멈추지 않는다
            self.log(f"ssh: {type(e).__name__} — will try again later")

    def close(self) -> None:
        """실행 중인 일을 기다리고 이후의 쓰기를 막는다. 치우기보다 앞에서 부른다(LV168)."""
        self.closing.set()
        with self._lock:
            self._closed = True
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join()  # mutcheck: leave-ssh-beside-the-cleanup

    # ── 언제 다시 제안하나 ─────────────────────────────────────────────────

    def periodic(self) -> None:
        """한 시간마다: 다시 제안할 때인지 보고, 아니면 기한을 늘린다."""
        with self._lock:
            if self._closed:
                return
            if self._should_offer():
                self.prepare()
            else:
                self.renew()

    def _should_offer(self) -> bool:
        st = read_state(self.data_path)
        now = self.env.now()
        if st is None or st.get("pair_id") != self.pair_id:
            return True
        at = _utc(str(st.get("at", "")))
        age = (now - at).total_seconds() if at else RETRY_DEVICE_SSH_OFF * 2
        if st.get("state") == "not_prepared":
            if st.get("why") == "device_ssh_off":
                return age >= RETRY_DEVICE_SSH_OFF
            return age >= RETRY_NOT_PREPARED
        if st.get("state") != "prepared":
            return True
        keys = self.env.host_keys()
        if keys and sorted(keys) != sorted(st.get("host_keys", [])):
            return True
        path = Path(st["path"]) if st.get("path") else None
        return path is None or sf.find_line(_read_text(path), self.pair_id) is None

    def prepare(self) -> None:
        """제안 하나를 만들어 보내고 답을 처리한다."""
        with self._lock:
            if self._closed or self.pair_id is None:
                return
            if not self._should_offer():
                return
            plan = self.plan()
            if self.env.platform.startswith("win") and self.env.is_admin():
                if self._admin_key_installed(plan.why):
                    return  # 설치기가 넣은 줄이 살아 있다 — 메인이 키를 돌리지 않게 보내지 않는다
                if self._admin_pending_fresh():
                    return  # 키를 막 받았다 — 설치기가 줄을 넣을 때까지 기다린다
            if plan.why == "admin_keys_need_elevation":
                self._want_admin_key()
            if plan.why is not None:
                self._offer_not_prepared(plan.why)
                return
            self._offer_prepared(plan)

    def _own_state(self) -> dict[str, Any]:
        """이 짝의 상태 파일. 다른 짝의 것(메인을 다시 짝지었다)이면 비어 있는 것으로 본다."""
        st = read_state(self.data_path)
        return st if st and st.get("pair_id") == self.pair_id else {}

    def _admin_pending_fresh(self) -> bool:
        """키를 받은(`admin_pending`) 지 하루가 안 됐나 — 그동안은 제안도 `not_prepared` 도 없다."""
        st = self._own_state()
        if st.get("state") != "admin_pending":
            return False
        at = _utc(str(st.get("at", "")))
        if at is None or at.tzinfo is None:
            return False
        age = self.env.now() - at
        return timedelta(0) <= age < ADMIN_PENDING_GRACE  # mutcheck: ssh-admin-grace

    def _admin_key_installed(self, local_why: str | None = None) -> bool:
        """관리자 키 파일의 설치기 줄이 이 짝이 마지막에 받은 키이고 아직 만료 전인가. 그러면
        상태를 `admin_installed` 로 적는다. 이 컴퓨터 안의 까닭(`sshd_off` 등)이 있으면 상태에만
        적고 메인에는 알리지 않는다 — 줄이 살아 있는데 `not_prepared` 를 보내면 메인이 키를 버린다.
        `installed.json` 은 사용자도 읽는 기록이다."""
        st = self._own_state()
        fingerprint = st.get("fingerprint")
        if st.get("state") not in ("admin_pending", "admin_installed") or not fingerprint:
            return False
        key_fp = str(fingerprint)
        expires = self._admin_record_expiry(key_fp)  # mutcheck: ssh-admin-installed-always
        if expires is None:
            return False
        self._record(
            "admin_installed",
            None if local_why == "admin_keys_need_elevation" else local_why,
            line=None,
            path=None,
            fingerprint=fingerprint,
            expires_at=_iso(expires),
        )
        return True

    def _admin_record_expiry(self, fingerprint: str) -> datetime | None:
        """`installed.json` 의 `ssh.admin_key` 가 이 키 · 이 짝의 것이고 믿을 수 있으며 만료 전이면
        그 만료 시각, 아니면 None. 만료는 시간대가 있는 글자여야 하고 지금부터 31일 안이어야
        한다."""
        env = self.env
        problem = env.installed_problem()
        if problem is not None:
            self.log(f"ssh: installed.json is not trusted ({problem})")
            return None
        ssh = env.installed().get("ssh")
        key = ssh.get("admin_key") if isinstance(ssh, dict) else None
        if not isinstance(key, dict) or key.get("fingerprint") != fingerprint:
            return None
        if key.get("pair_id") != self.pair_id:  # mutcheck: ssh-admin-record-pair-id
            return None
        text = key.get("expires_at")
        expires = _utc(text) if isinstance(text, str) else None
        now = env.now()
        if expires is None or expires.tzinfo is None or expires <= now:
            return None
        if expires > now + ADMIN_RECORD_MAX:  # mutcheck: ssh-admin-expiry-cap
            return None
        return expires

    def fetch_main_key(self, *, cleanup: bool = True, record: bool = True) -> AdminKey | None:
        """관리자 계정이 키 파일 없이 메인의 키만 받는다(M17 §4.4 · 메인 세션의 결정). 설치기가
        승격하기 앞에 부른다. `prepared` 제안과 답 검사는 `prepare` 와 같고 키 파일 · 자체 시험은
        건너뛴다. 받으면 상태에 `admin_pending` 과 지문을 적고 키를 돌려준다. 관리자 계정이 아니거나
        준비할 수 없거나 답이 어긋나면 None 이다. `cleanup=False`(승격된 쪽)는 메인이 거절해도
        워커의 키 줄을 치우지 않는다 — 상태 파일이 가리키는 파일은 사용자가 쓸 수 있다(A2).
        `record=False`(승격된 쪽)는 워커의 상태 파일도 쓰지 않는다 — 그 파일의 자리는 사용자가 바꿀
        수 있고 이 쓰기는 링크를 따라간다. 상태는 승격 없는 설치기가 `commit_admin_pending` 으로
        적는다(R3)."""
        with self._lock:
            env = self.env
            if self._closed or self.pair_id is None:
                return None
            if not (env.platform.startswith("win") and env.is_admin()):
                return None
            if not self.server:
                self.log("ssh: the main computer's address is unknown — no key was asked for")
                return None
            plan = self.plan(fetch_admin_key=True)
            if plan.why is not None:
                self.log(f"ssh: cannot ask the main computer for a key yet ({plan.why})")
                return None
            verdict, public = self._ask_prepared(plan, cleanup=cleanup)
            if verdict != "ok" or public is None:
                return None
            fingerprint = sf.key_fingerprint(public)  # mutcheck: ssh-fetch-writes-the-key-line
            if record:  # mutcheck: win-elevated-fetch-writes-worker-state
                self._record(
                    "admin_pending",
                    None,
                    line=None,
                    path=None,
                    fingerprint=fingerprint,
                    host_keys=plan.host_keys,
                    port=plan.port,
                    user=plan.user,
                )
            # 주소에 `user:pass@` 가 있어도 승격된 쪽의 확인 화면 · 로그에는 싣지 않는다
            shown = redact_userinfo(self.server)
            return AdminKey(public, fingerprint, shown, plan.user, plan.port, self.pair_id)

    # ── 로컬 판정 ──────────────────────────────────────────────────────────

    def plan(self, *, fetch_admin_key: bool = False) -> Plan:
        """`fetch_admin_key` 면 관리자 계정도 `prepared` 로 계획한다. 키 파일 · 자체 시험은 없다."""
        env = self.env
        windows = env.platform.startswith("win")
        if not windows and env.is_wsl():
            return Plan(why="wsl")
        user = env.user()
        if windows:
            # Windows 의 이름은 대소문자를 가리지 않고 메인은 소문자만 받는다
            user = user.lower()
        home: Path | None = None
        path: Path | None = None
        explicit = bool(self.ssh_authorized_keys)
        if explicit:
            path = Path(self.ssh_authorized_keys).expanduser()
        else:
            home = account_setup.account_home()
            if home is None or Path(os.path.realpath(home)) != Path(os.path.realpath(Path.home())):
                return Plan(why="home_mismatch")
            default = paths.worker_data_dir(home=home)
            if account_setup.real_path(self.data_path) != account_setup.real_path(default):
                return Plan(why="custom_data_dir")
        if env.which("ssh-keygen") is None or env.which("ssh") is None:
            return Plan(why="no_ssh_keygen")
        port = self.ssh_port
        sshd_port: int | None = None
        files: list[str] = []
        if port == 22 and not explicit:  # 둘 다 정하지 않았을 때만 sshd 가 알려 준다(§4.8 3a)
            # Windows 는 `sshd -G` 를 부르지 않는다 — 포트는 22, 키 파일은 사용자 파일이다
            rc, out = (127, "") if windows else env.run(["sshd", "-G"], timeout=SSHD_G_TIMEOUT)
            sshd_port, files = _sshd_values(out) if rc == 0 else (None, [])
        if port == 22 and sshd_port is not None:
            port = sshd_port
        if path is None:
            assert home is not None
            default = ".ssh/authorized_keys"
            # 기본 파일이 목록 어디에든 있거나 목록이 비면 그것, 아니면 첫 항목
            template = default if (not files or default in files) else files[0]
            path = _expand(template, home, user)
            if path is None or not sf.path_safe(str(path)):
                return Plan(why="unsafe_ssh_path" if path is not None else "self_test_failed")
            try:
                inside = Path(os.path.realpath(path.parent)).is_relative_to(
                    Path(os.path.realpath(home))
                )
            except (OSError, ValueError):
                inside = False
            if not inside:
                return Plan(why="self_test_failed")  # 홈 밖의 키 파일은 쓰지 않는다
        elif not sf.path_safe(str(path)):
            return Plan(why="unsafe_ssh_path")
        if not env.banner(port):  # 시한 2초는 default_banner 의 것
            return Plan(why="sshd_off")  # Windows: sshd 가 없고 설치하지 않았어도 같은 낱말이다
        admin_fetch = False
        if windows and env.is_admin():  # mutcheck: win-ssh-key-line-wrong-file
            # 관리자 계정의 키는 승격해야 쓰는 파일에만 둔다. 사용자 파일에 쓰면 승격 없이 도는
            # 아무 프로세스나 키를 넣어 관리자 토큰을 얻는다(결정 777) — 어느 파일에도 쓰지 않는다
            if not fetch_admin_key:
                return Plan(why="admin_keys_need_elevation")
            admin_fetch = True
        if windows and not admin_fetch:
            # 있는 파일은 파일과 그 폴더를 모두 본다 — 폴더를 바꿔치울 수 있으면 파일도 바꾼다
            for probe in [path, path.parent] if path.exists() else [path.parent]:
                problem = env.acl_problem(probe) if probe.exists() else None
                if problem is not None:
                    self.log(f"ssh: {probe.name} is open to other accounts — {problem}")
                    return Plan(why="keys_file_shared")
        keys = env.host_keys()
        if windows:
            scanned = self._scan_host_keys(port)
            if keys and scanned and not set(scanned) <= set(keys):  # mutcheck: ssh-scan-compare
                self.log("ssh: the host keys sshd shows on 127.0.0.1 are not in its key files")
                return Plan(why="self_test_failed")
            if not keys:
                keys = scanned  # 승격 없는 계정은 sshd 의 호스트 키 파일을 못 읽는다
        if not keys or not user or sf.USER_RE.fullmatch(user) is None:
            return Plan(why="self_test_failed")
        if admin_fetch:
            return Plan(port=port, user=user, host_keys=keys[:3])  # 줄도 자체 시험도 없다
        if not self._self_test(path, port, user):
            return Plan(why="self_test_failed")
        return Plan(path=path, port=port, user=user, host_keys=keys[:3])

    def _scan_host_keys(self, port: int) -> list[str]:
        """루프백 `ssh-keyscan` 이 받은 호스트 키(꼴이 맞는 것만, 셋까지). 그 포트에서 대답하는 것이
        보여 주는 키다 — 이 컴퓨터의 sshd 라고 증명하지는 못한다. 읽을 수 있는 호스트 키 파일이
        있으면 그것이 먼저고, 스캔은 그 파일과 맞는지 견주는 데 쓴다. 못 받으면 빈 목록이다."""
        rc, out = self.env.run(
            ["ssh-keyscan", "-T", "5", "-p", str(port), "127.0.0.1"], timeout=SELFTEST_TIMEOUT
        )
        found: list[str] = []
        for line in out.splitlines() if rc == 0 else []:
            parts = line.split()
            if len(parts) == 3 and not line.startswith("#"):
                key = f"{parts[1]} {parts[2]}"
                if sf.HOSTKEY_RE.fullmatch(key) and key not in found:
                    found.append(key)
        return found[:3]

    def _want_admin_key(self) -> None:
        """승격된 쪽이 볼 표시. 쓰지 못해도 제안은 그대로 간다 — 표시가 없으면 doctor 가 말한다."""
        try:
            self.env.mark_admin_wanted()
        except (OSError, paths.Moving) as e:
            self.log(f"ssh: could not leave the {ADMIN_WANTED} mark ({type(e).__name__})")

    def _self_test(self, path: Path, port: int, user: str) -> bool:
        """임시 키로 `rcm-selftest` 줄을 쓰고 루프백으로 들어가 본다. 줄과 키는 늘 치운다(LV109)."""
        env = self.env
        work = Path(tempfile.mkdtemp(prefix="rcm-selftest-"))
        line = ""
        written = False
        existed = path.exists()
        try:
            key = work / "k"
            rc, _ = env.run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(key)]
            )
            if rc != 0:
                return False
            parts = Path(f"{key}.pub").read_text(encoding="utf-8").split()
            public = f"{parts[0]} {parts[1]}"
            if not sf.public_key_ok(public):
                return False
            line = sf.selftest_line(public, env.now() + timedelta(minutes=10))
            _write_text(path, sf.add_line(_read_text(path), line))
            written = True
            rc, err = env.run(
                [
                    "ssh",
                    "-F",
                    os.devnull,
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "IdentitiesOnly=yes",
                    "-o",
                    "StrictHostKeyChecking=no",
                    "-o",
                    f"UserKnownHostsFile={os.devnull}",
                    "-o",
                    "ConnectTimeout=5",
                    "-i",
                    str(key),
                    "-p",
                    str(port),
                    f"{user}@127.0.0.1",
                    "true",
                ],
                timeout=SELFTEST_TIMEOUT,
                stderr=True,
            )
            if rc != 0:
                last = next((ln for ln in reversed(err.splitlines()) if ln.strip()), "")
                self.log(f"ssh: the self test failed (exit {rc}): {last[:ERR_LOG_CHARS]}")
            return rc == 0
        except OSError:
            return False
        finally:
            if written:  # mutcheck: ssh-selftest-line-kept
                with contextlib.suppress(OSError):
                    left = sf.remove_line(_read_text(path), line)
                    if existed or left:
                        _write_text(path, left)
                    else:
                        path.unlink()  # 이 시험이 만든 빈 파일은 남기지 않는다
            shutil.rmtree(work, ignore_errors=True)

    # ── 제안 · 답 ──────────────────────────────────────────────────────────

    def _body(self, state: str, **fields: Any) -> dict[str, Any]:
        body: dict[str, Any] = {"v": 1, "state": state, **fields, "nonce": secrets.token_hex(32)}
        body["mac"] = pair_core.pair_mac(
            self._k, LABEL_OFFER, *sf.offer_mac_fields(self.name, body)
        )
        return body

    def _send(self, body: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
        """`("ok", 답)` · `("off", None)`(409) · `("failed", None)`."""
        try:
            doc = self._post(body)
        except Exception as e:  # noqa: BLE001
            status = getattr(e, "status", 0)
            code = (getattr(e, "body", {}) or {}).get("code")
            if status == 409 and code == "device_ssh_off":
                return "off", None
            if status == 404 and not code:
                # 옛 메인은 이 길을 모른다 — not_prepared 처럼 1시간 뒤에 다시 묻는다(M13 §4.9)
                self.log("ssh: the coordinator does not know the offer route — asking again later")
                return "old", None
            self.log(f"ssh: the offer was not accepted ({status or type(e).__name__})")
            return "failed", None
        return "ok", doc if isinstance(doc, dict) else {}

    def _record(self, state: str, why: str | None, **extra: Any) -> None:
        with state_lock(self.data_path):  # mutcheck: win-ssh-state-unlocked
            self._record_locked(state, why, **extra)

    def _record_locked(self, state: str, why: str | None, **extra: Any) -> None:
        old = read_state(self.data_path) or {}
        doc: dict[str, Any] = {
            "v": 1,
            "pair_id": self.pair_id,
            "server": old.get("server", ""),
            "path": extra.pop("path", old.get("path")),
            "line": extra.pop("line", old.get("line")),
            "host_keys": extra.pop("host_keys", old.get("host_keys", [])),
            "port": extra.pop("port", old.get("port")),
            "user": extra.pop("user", old.get("user")),
            "prev_line": extra.pop("prev_line", None),
            "prev_path": extra.pop("prev_path", None),
            "state": state,
            "why": why,
            "expires_at": extra.pop("expires_at", None),
            "renewed_at": extra.pop("renewed_at", None),
            "at": _iso(self.env.now()),
        }
        fingerprint = extra.pop("fingerprint", None)
        if fingerprint:  # 관리자 계정만 — POSIX 의 상태 파일 꼴은 그대로다
            doc["fingerprint"] = fingerprint
        mine = old if old.get("pair_id") == self.pair_id else {}
        # `not_prepared` 로 지문을 버린 뒤에도 doctor 가 같은 키인지 가리게 마지막 지문을 남긴다.
        # 조용한 길(`_admin_key_installed`)은 `fingerprint` 만 보므로 이것으로 되살아나지 않는다
        last = fingerprint or mine.get("fingerprint") or mine.get("last_fingerprint")
        if last:
            doc["last_fingerprint"] = last
        write_state(self.data_path, doc)

    def _drop_own_line(self) -> None:
        with contextlib.suppress(OSError):
            remove_line(self.data_path)

    def _offer_not_prepared(self, why: str) -> None:
        verdict, _ = self._send(self._body("not_prepared", why=why))
        if verdict == "failed":
            return
        self._drop_own_line()
        left = {"off": "device_ssh_off", "old": "old_coordinator"}.get(verdict, why)
        self._record("not_prepared", left, line=None)

    def _offer_prepared(self, plan: Plan) -> None:
        assert plan.path is not None
        verdict, public = self._ask_prepared(plan)
        if verdict == "ok" and public is not None:
            self._write_line(plan, public)

    def _ask_prepared(self, plan: Plan, *, cleanup: bool = True) -> tuple[str, str | None]:
        """`prepared` 제안을 보내고 답을 검사한다. `("ok", 공개키)` · `("failed", None)`(아무것도
        적지 않음) · `("off" | "old" | "bad", None)`(자기 줄을 치우고 `not_prepared` 를 적었다)."""
        body = self._body("prepared", user=plan.user, port=plan.port, host_keys=plan.host_keys)
        verdict, doc = self._send(body)
        if verdict == "failed":
            return "failed", None
        if verdict in ("off", "old"):
            if cleanup:
                self._drop_own_line()
                self._record(
                    "not_prepared",
                    "device_ssh_off" if verdict == "off" else "old_coordinator",
                    line=None,
                )
            return verdict, None
        assert doc is not None
        public, options = doc.get("public_key"), doc.get("options")
        want = (
            pair_core.pair_mac(self._k, LABEL_ACCEPT, body["nonce"], public, options)
            if isinstance(public, str) and isinstance(options, str)
            else None
        )
        if (
            want is None
            or not pair_core.same_mac(doc.get("ssh_mac"), want)
            or options != sf.OPTIONS
            or not sf.public_key_ok(public)
        ):
            self.log("ssh: the main computer's answer did not check out — nothing was written")
            if cleanup:
                self._drop_own_line()
                self._record("not_prepared", "bad_answer", line=None)
            return "bad", None
        return "ok", public

    def _write_line(self, plan: Plan, public: str) -> None:
        """줄을 쓴다. 상태를 읽고, `pending` 을 적고, 파일을 쓰고, `prepared` 를 적는 일을 **한
        잠금 안에서** 한다 — 읽은 뒤 다른 쓰는 쪽이 고친 상태 위에 쓰지 않는다(E1). 네트워크는
        이미 끝났다."""
        assert plan.path is not None
        with state_lock(self.data_path):
            self._write_line_locked(plan, public)

    def _write_line_locked(self, plan: Plan, public: str) -> None:
        assert plan.path is not None
        now = self.env.now()
        expires = now + timedelta(days=sf.EXPIRY_DAYS)
        line = sf.authorized_line(public, self.pair_id or "", expires)
        before = read_state(self.data_path) or {}
        # 파일을 쓰기 전에 줄을 상태에 적는다 — 쓰다 멈춰도 치우기가 찾는다(`pending`)
        self._record_locked(
            "pending",
            None,
            path=str(plan.path),
            line=line,
            prev_line=before.get("line"),
            prev_path=before.get("path"),
            host_keys=plan.host_keys,
            port=plan.port,
            user=plan.user,
        )
        if self.env.before_write is not None:
            self.env.before_write()
        text = _read_text(plan.path)
        if before.get("line") and before.get("path") == str(plan.path):
            text = sf.remove_line(text, before["line"])  # 교체 연결 — 옛 줄은 이 줄로 바뀐다(LV64)
        elif before.get("line") and before.get("path"):
            # 키 파일 자리가 바뀌었다 — 옛 파일의 줄을 뺀다
            with contextlib.suppress(OSError):
                other = Path(before["path"])
                _write_text(other, sf.remove_line(_read_text(other), before["line"]))
        old = sf.find_line(text, self.pair_id)
        if old is not None:
            new = sf.replace_line(text, old, line)
        else:
            new = sf.add_line(text, line)
        _write_text(plan.path, new)
        self._record_locked(
            "prepared",
            None,
            path=str(plan.path),
            line=line,
            host_keys=plan.host_keys,
            port=plan.port,
            user=plan.user,
            expires_at=_iso(expires),
            renewed_at=_iso(now),
        )

    # ── 기한 늘리기 ────────────────────────────────────────────────────────

    def renew(self) -> bool:
        """남은 기한이 6일보다 짧고 마지막 2H 안에 연락이 있었으면 기한만 7일로 고친다(LV108).
        상태는 잠금을 쥔 **뒤에** 읽는다 — 기다린 사이 다른 쓰는 쪽이 고친 상태를 따른다(E1)."""
        with self._lock:
            if self._closed:
                return False
            now = self.env.now()
            heard = self._contact()
            if heard is None or now - heard > timedelta(seconds=2 * self._heartbeat):
                return False
            try:
                with state_lock(self.data_path):
                    return self._renew_locked(now)
            except TimeoutError as e:
                self.log(f"ssh: {e}; the line is renewed later")
                return False

    def _renew_locked(self, now: datetime) -> bool:
        st = read_state(self.data_path)
        if not st or st.get("state") != "prepared" or not st.get("line") or not st.get("path"):
            return False
        if not sf.renew_due(st["line"], now):
            return False
        got = sf.parse_line(st["line"])
        if got is None:
            return False
        path = Path(st["path"])
        expires = now + timedelta(days=sf.EXPIRY_DAYS)
        line = sf.authorized_line(
            f"ssh-ed25519 {st['line'].split()[2]}", self.pair_id or "", expires
        )
        text = _read_text(path)
        if st["line"] not in text:
            return False
        old_line = st["line"]
        # 새 줄을 먼저 적고(직전 줄은 `prev_line`) 파일을 쓴 뒤 직전 줄을 비운다
        st.update(line=line, prev_line=old_line, prev_path=str(path))
        write_state(self.data_path, st)
        if self.env.before_write is not None:
            self.env.before_write()
        _write_text(path, sf.replace_line(text, old_line, line))
        st.update(expires_at=_iso(expires), renewed_at=_iso(now), at=_iso(now))
        st.pop("prev_line", None)
        st.pop("prev_path", None)
        write_state(self.data_path, st)
        return True
