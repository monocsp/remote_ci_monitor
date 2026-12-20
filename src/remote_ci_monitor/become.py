"""새 메인 B 쪽 — 워커 안의 러너 · 옛 메인의 정리 · 뒷길 CLI (M9 PR4, `docs/m9-workplan.md` §4.5).

`HandoverRunner` 는 B 의 `rcm worker`(Python) 안에서 도는 스레드의 몸이다. 사람은 B 에서 아무것도
치지 않는다. 단계는 `handover-run.json` 에 적어 두고, 꺼졌다 켜져도 거기서 이어 간다. 서비스는
M8 PR3 의 `install.register_service` · `install.remove_service` 로만 올리고 내린다.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import stat
import sys
import threading
import time
import tomllib
from collections.abc import Callable
from datetime import datetime
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

from remote_ci_monitor import __version__, fsops, paths, winapi, winfiles
from remote_ci_monitor.client import PART_FOLDER, ClientError
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core import setup as core_setup
from remote_ci_monitor.core.status import iso
from remote_ci_monitor.handover import (
    IN_FILE,
    MARKER_FILE,
    drop_stale_revert,
    ensure_revert_mark,
    plain_file_index,
    private_folder,
    read_json_file,
    read_marker,
    update_in_file,
    update_marker,
    write_json_private,
    write_private,
)

try:
    import fcntl
except ImportError:  # Windows — 잠금은 `winfiles` 가 한다(docs/m17-workplan.md §4.2)
    fcntl = None  # type: ignore[assignment]

RUN_FILE = "handover-run.json"
#: 러너가 도는 동안 쥐는 잠금 파일(워커 `data_dir`, 0600, 비어 있음) — 죽은 부모의 도우미와
#: 새 부모의
#: 도우미(또는 Python 워커 안의 러너)가 겹치지 않게 한다(M13 §4.6)
LOCK_FILE = "helper-handover.lock"
LOCK_WAIT_SECONDS = 30.0
RUN_VERSION = 1
STAGING_PREFIX = ".handover-"

#: 러너의 단계 — `handover-run.json` 의 `step`(§4.5 1 · 10)
STEP_CHECK = "check"
STEP_COPY = "copy"
STEP_WAIT_SEAL = "wait_seal"
STEP_FETCH_SEALED = "fetch_sealed"
STEP_PLACE = "place"
STEP_SERVICES = "services"
STEP_WAIT_PENDING = "wait_pending"
STEP_COMMIT = "commit"
STEPS = (
    STEP_CHECK,
    STEP_COPY,
    STEP_WAIT_SEAL,
    STEP_FETCH_SEALED,
    STEP_PLACE,
    STEP_SERVICES,
    STEP_WAIT_PENDING,
    STEP_COMMIT,
)
#: `sealed` 를 보기 전의 단계 — A 에 닿지 않으면 되돌린다. 본 뒤에는 되돌리지 않는다(§4.5 10)
# mutcheck: m9-runner-waits-forever-before-seal
BEFORE_SEAL = (STEP_CHECK, STEP_COPY, STEP_WAIT_SEAL)

#: 시간(초)
UNREACHABLE_SECONDS = 120.0
RETRY_SECONDS = 5.0
PENDING_SECONDS = 60.0
CLOCK_SKEW_SECONDS = 3600.0
UNREACHABLE_LOG_SECONDS = 60.0
#: 확인을 보낸 뒤 답이 없는 채로 기다리는 한도 — 옛 메인이 은퇴한 뒤 ⑦ 이 지우기까지의 말미(§4.6)
CONFIRM_GIVE_UP_SECONDS = ch.GRACE_SECONDS
PORT_FIRST, PORT_TRIES = 8787, 200

#: 점검 거절 코드와 되돌림 코드(§4.10)
CODE_VERSION = "target_version_differs"
CODE_SKEW = "target_clock_skew"
CODE_DISK = "target_disk_short"
CODE_OVERWRITE = "target_would_overwrite_service"
CODE_PRODUCTION = "target_production"
CODE_FETCH = "runner_fetch_failed"
CODE_SUM = "runner_sum_mismatch"
CODE_BOX = "runner_box_tag"
CODE_PLACE = "runner_place_failed"
CODE_NOT_PENDING = "runner_server_not_pending"
CODE_UNREACHABLE = "runner_a_unreachable"
#: Windows 대상이 승인 없이 메인이 될 준비(대기 서버 작업 · 포트 규칙)를 하지 않았다(M17 PR8 D1)
CODE_NOT_PREPARED = "target_windows_not_prepared"
CODE_FILE_NAMES = "target_file_names"
#: 옛 메인이 서브가 될 준비(미리 등록한 워커 작업)를 하지 않아 은퇴를 확정하지 못했다(R8)
CODE_OLD_NOT_PREPARED = "handover_not_prepared"
#: 서비스 단계가 이보다 오래 걸리면 되돌린다(초) — 하트비트가 살아 있어도 멈춘 단계를 끝낸다
SERVICES_SECONDS = 120.0


def port_is_free(port: int) -> bool:
    """이 컴퓨터의 모든 주소에서 그 포트에 bind 할 수 있는가(서버가 `0.0.0.0` 으로 뜬다)."""
    import socket

    probe = socket.socket()
    try:
        if winapi.IS_WINDOWS:  # 독점으로 묶어야 127.0.0.1 에 묶인 서버도 잡힌다(M17 §4.6)
            winapi.exclusive_bind(probe)
        probe.bind(("0.0.0.0", port))
    except OSError:
        return False
    finally:
        probe.close()
    return True


def _is_link(path: Path) -> bool:
    """심볼릭 링크나 Windows 의 재해석 지점(정션 따위)인가 — 따라가지 않고 본다."""
    try:
        st = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def free_bytes(path: Path) -> int:
    """`path` 나 그 가장 가까운 있는 윗 폴더의 여유 바이트."""
    here = Path(path)
    while not here.exists() and here != here.parent:
        here = here.parent
    return shutil.disk_usage(here).free


def local_health(url: str) -> dict[str, Any] | None:
    """`GET <url>/api/health` — 닿지 않으면 None. 서버가 아프면(503) 본문을 그대로 돌려준다."""
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/health", timeout=3.0) as resp:
            doc = json.loads(resp.read(1 << 20))
    except urllib.error.HTTPError as e:
        try:
            doc = json.loads(e.read(1 << 20))
        except (OSError, ValueError):
            return None
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _prepared_ports() -> list[int]:
    from remote_ci_monitor import install

    return install.prepared_ports_live()


def _task_problem(label: str, role: str, config: Path) -> str | None:
    from remote_ci_monitor import install

    return install.prepared_task_problem(label, role=role, config=config)


def _start_task(label: str, role: str, config: Path) -> None:
    from remote_ci_monitor import install

    install.start_prepared_task(label, role=role, config=config)


def _end_task(label: str, config: Path) -> None:
    """되돌림이 서버 작업을 멈춘다: 활성 표시를 **먼저** 지워 멈춘 뒤 부팅이나 지킴이가 되살리지
    못하게 하고, 우리가 놓은 작업(같은 계정 · 역할 · 설정 — 준비된 작업의 엄격한 비교)일 때만
    `/End` 한다. 같은 이름의 다른 작업이면 `TaskConflict` 이고 아무것도 멈추지 않는다(R11 · O1)."""
    from remote_ci_monitor import install, worker_keeper

    off: OSError | None = None
    try:  # mutcheck: win-rollback-leaves-the-activation
        worker_keeper.deactivate("serve")
    except OSError as e:
        off = e  # 그래도 멈춘다 — 못 지운 것은 아래에서 알린다
    # mutcheck: win-rollback-stops-a-foreign-task
    if not install.end_owned_task(label, role="serve", config=config):
        # 등록이 사라졌다 — 지워도 떠 있는 프로그램은 남을 수 있다. 멈췄다고 읽은 것이 아니다(H3)
        raise install.ServiceError(  # mutcheck: win-vanished-task-counts-as-stopped
            f"the task {label} is no longer registered; the server it started may still be running"
        )
    if off is not None:
        raise install.ServiceError(f"could not turn the server task off ({off})")


def _scan_installed() -> list[Any]:
    from remote_ci_monitor import install

    return list(install.SYSTEM.scan())


@dataclasses.dataclass
class RunnerDeps:
    """러너가 바깥과 닿는 이음매 — 시험은 시계 · 기다림 · 서비스 관리자 · 포트를 갈아 끼운다."""

    version: str = __version__
    platform: str = sys.platform
    now_fn: Callable[[], float] = time.time
    mono_fn: Callable[[], float] = time.monotonic
    #: 기다림 하나 — 멈추는 중이면 참을 돌려준다. 시험은 여기서 시계를 밀고 heartbeat 를 한 번 친다
    wait: Callable[[float], bool] = lambda seconds: bool(time.sleep(seconds))
    log: Callable[[str], None] = lambda msg: None
    #: 단계 경계마다 이름을 받는다 — 시험이 여기서 `Crash` 를 던져 워커가 죽은 것을 흉내 낸다
    stage: Callable[[str], None] = lambda name: None
    begin_finishing: Callable[[str], None] = lambda reason: None
    restart: Callable[[], None] = lambda: None
    port_free: Callable[[int], bool] = port_is_free
    disk_free: Callable[[Path], int] = free_bytes
    path_exists: Callable[[str], bool] = lambda path: Path(path).exists()
    scan_services: Callable[[], list[Any]] = _scan_installed
    health: Callable[[str], dict[str, Any] | None] = local_health
    link: Callable[[Any, Any], None] = os.link
    rand_dh: Callable[[], int] = lambda: secrets.randbits(256)
    manager: Callable[[], str | None] = lambda: core_setup.manager_of(sys.platform)
    #: 진행이 바뀔 때마다 받는다(`{id, phase, done_bytes, total_bytes}`) — 도우미가 워커에 넘긴다
    progress: Callable[[dict[str, Any]], None] = lambda doc: None
    #: 워커가 멈추는 중인가 — 복사가 조각마다 본다(SIGTERM 이 파일 하나를 기다리지 않게)
    stopped: Callable[[], bool] = lambda: False
    #: Windows 대상(M17 PR8 D1): 설치가 미리 준비한 것을 읽고 쓴다. 교체는 승인을 받지 않는다 —
    #: 준비된 서버 포트 · 준비된 작업의 점검 · 그 작업을 사용자 권한으로 띄우고 멈춤
    prepared_ports: Callable[[], list[int]] = lambda: _prepared_ports()
    task_problem: Callable[[str, str, Path], str | None] = lambda label, role, config: (
        _task_problem(label, role, config)
    )
    start_task: Callable[[str, str, Path], None] = lambda label, role, config: _start_task(
        label, role, config
    )
    end_task: Callable[[str, Path], None] = lambda label, config: _end_task(label, config)


@dataclasses.dataclass
class RunnerHost:
    """러너가 도는 워커에서 쓰는 넷(M13 §4.10) — 새 claim 멈춤 · 도는 잡 수 · 진행 · 다시 실행.
    Python 워커와 도우미가 하나씩 만든다. 러너의 단계와 파일은 이것으로 바뀌지 않는다."""

    begin_finishing: Callable[[str], None]
    running_jobs: Callable[[], int]
    progress: Callable[[dict[str, Any]], None]
    restart: Callable[[], None]
    stopped: Callable[[], bool] = lambda: False

    def bind(self, deps: RunnerDeps) -> RunnerDeps:
        deps.begin_finishing = self.begin_finishing
        deps.restart = self.restart
        deps.progress = self.progress
        deps.stopped = self.stopped
        return deps


class _Rollback(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Refused(Exception):
    def __init__(self, code: str, missing: list[dict[str, Any]] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.missing = missing or []


class _Stopped(Exception):
    """워커가 멈추는 중이다 — 단계를 적어 두었으니 다음에 이어 간다."""


def _read_run(path: Path) -> dict[str, Any] | None:
    doc = read_json_file(path)
    if doc is None or doc.get("v") != RUN_VERSION or not isinstance(doc.get("id"), str):
        return None
    return doc


def needs_resume(worker_data: Path) -> bool:
    """워커가 뜰 때 — `handover-run.json` 이 있으면 러너를 이어 띄운다(§4.5 10)."""
    return _read_run(Path(worker_data) / RUN_FILE) is not None


def _host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _windows_name_problem(text: str) -> str | None:
    """Windows 에 놓을 수 없는 이름의 까닭 — 드라이브 · 절대 경로 · 스트림 표시(`:`)는 경로를
    합칠 때 받는 폴더를 벗어나거나 다른 곳을 가리킨다(H4). 괜찮으면 None."""
    win = PureWindowsPath(text)
    if win.drive or win.root or ":" in text:
        return "it names a drive, an absolute path or a stream"
    if any(p in ("..", ".") for p in win.parts):
        return "it leaves the download folder"
    return None


def _ordinal_upper(text: str) -> str:
    """글자마다 대문자 하나로만 바꾼다 — Windows 의 순서 비교(`CompareStringOrdinal`)가 쓰는 단순
    대문자 대응에 가깝다. 대문자가 여러 글자로 늘어나는 글자(`ß` · `ᾀ`)는 그대로 둔다."""
    out = []
    for ch_ in text:
        up = ch_.upper()
        out.append(up if len(up) == 1 else ch_)
    return "".join(out)


def _fold_parts(text: str, fold: Callable[[str], str]) -> tuple[str, ...]:
    return tuple(fold(p.rstrip(". ")) for p in text.split("/"))


def _windows_keys(text: str) -> tuple[tuple[str, ...], ...]:
    """Windows 가 같은 파일로 볼 수 있는 이름의 키들 — 대소문자를 가리지 않고 끝의 점과 공백은
    버려진다. 두 이름은 키 **하나라도** 맞으면 같다고 본다(P2): casefold 키(`ß` = `ss` ·
    `ᾀ` = `ᾈ`)와 글자별 대문자 키(`ı` = `I`)가 서로 다른 짝을 잡는다. 넓게 잡아 틀려도 안전하다 —
    검사는 더 거부하고, 마지막 동기화는 `samefile` 로 한 번 더 묻는다."""
    return (
        _fold_parts(text, str.casefold),  # mutcheck: win-key-drops-the-casefold-twin
        _fold_parts(text, _ordinal_upper),  # mutcheck: win-key-drops-the-upper-twin
    )


def _landed_twins(landed: dict[tuple[int, tuple[str, ...]], list[str]], rel: str) -> list[str]:
    """`rel` 과 키 하나라도 맞는, 방금 받은 이름들(중복 없이)."""
    found: dict[str, None] = {}
    for i, key in enumerate(_windows_keys(rel)):
        found.update(dict.fromkeys(landed.get((i, key), ())))
    return list(found)


def windows_name_clash(names: list[str]) -> tuple[str, str] | None:
    """한 도착 자리가 되는 서로 다른 이름 둘(또는 한쪽이 파일이고 다른 쪽이 그 이름의 폴더 안인
    둘)을 찾는다 — 둘 다 받으면 나중 것이 앞의 것을 덮는다(H4). 없으면 None."""
    seen: list[dict[tuple[str, ...], str]] = [{}, {}]
    for name in names:
        keys = _windows_keys(name)
        for table, key in zip(seen, keys, strict=True):
            other = table.get(key)
            if other is not None and other != name:  # mutcheck: win-name-clash-not-seen
                return other, name
            table[key] = name
    for table in seen:
        for key, name in table.items():
            for i in range(1, len(key)):
                other = table.get(key[:i])
                if other is not None:
                    return other, name
    return None


#: 이름 공간마다 도착 폴더 — `files` 는 data_dir, `ssh` 는 data_dir/ssh, 나머지는 설정 폴더 아래다.
#: 서로 다른 공간의 이름도 같은 도착 자리에 떨어질 수 있다(G1)
_DESTINATION_ROOTS = {
    "files": "data",
    "ssh": "data/ssh",
    "secrets": "config/secrets",
    "creds": "config/repo-tokens",
    "includes": "config/included",
}


#: 인계가 대상 data_dir 바로 아래에 쓰는 파일(`handover-in.json` · 표식 · DB 와 곁 파일 · 키 ·
#: 받는 폴더). 복사되는 파일이 같은 자리에 떨어지면 그 파일을 덮는다(K1). Windows 키로 견준다
_RESERVED_ROOT_NAMES = frozenset(
    k[0] for n in ("handover-in.json", "handed-over.json", "pair.key") for k in _windows_keys(n)
)
_RESERVED_ROOT_PREFIXES = tuple(
    k[0] for n in ("rcm.sqlite3", "pair.key.tmp-", ".handover-") for k in _windows_keys(n)
)


def _reserved_root_name(text: str) -> bool:
    return any(
        first in _RESERVED_ROOT_NAMES or first.startswith(_RESERVED_ROOT_PREFIXES)
        for first in (k[0] for k in _windows_keys(text))
    )


def windows_destination_problem(names: dict[str, Any]) -> tuple[str, str] | None:
    """Windows 대상에 놓일 모든 이름 공간(파일 · `ssh/` · 릴리스 비밀 · 자격 · 포함 파일)을 한꺼번에
    본다 — 드라이브 · 절대 경로 · 스트림 표시나 `..` 가 있거나, 대소문자 · 끝 점 · 끝 공백으로만
    다른 둘(다른 공간끼리도)이 한 자리에 떨어지면 `(이름, 까닭)`. 없으면 None(G1)."""
    placed: list[str] = []
    seen: dict[str, str] = {}
    for kind, root in _DESTINATION_ROOTS.items():
        values = names.get(kind)
        if not isinstance(values, (list, tuple)):
            continue
        for name in values:
            text = str(name)
            why = _windows_name_problem(text)
            if why is not None or not text or text.startswith("/") or "\\" in text:
                return text, why or "it cannot be placed here"
            # 인계가 data_dir 에 쓰는 파일의 이름은 복사 파일이 쓸 수 없다(K1)
            # mutcheck: win-copied-file-takes-a-control-file-name
            if kind == "files" and _reserved_root_name(text):
                return text, "it is a file the handover itself writes here"
            dest = f"{root}/{text}.token" if kind == "creds" else f"{root}/{text}"
            # 다른 공간의 같은 이름 — 둘 다 놓으면 나중 것이 덮는다
            # mutcheck: win-destination-ignores-cross-namespace-twin
            if dest in seen:
                return seen[dest], f"{text} lands on the same file"
            seen[dest] = text
            placed.append(dest)
    clash = windows_name_clash(placed)
    if clash is not None:
        first = seen.get(clash[0], clash[0])
        second = seen.get(clash[1], clash[1])
        return first, f"Windows treats {second} as it"
    return None


def _safe_rel(rel: Any, *, windows: bool = False) -> str:
    """옛 메인이 준 상대 경로 — 밖으로 나가는 꼴은 받지 않는다. Windows 대상이면 드라이브 · 스트림
    표시(`:`)도 받지 않는다(H4)."""
    text = str(rel)
    parts = text.split("/")
    if not text or text.startswith("/") or any(p in ("", ".", "..") for p in parts) or "\\" in text:
        raise _Rollback(CODE_FETCH)
    if windows and _windows_name_problem(text) is not None:  # mutcheck: win-safe-rel-allows-drive
        raise _Rollback(CODE_FETCH)
    return text


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _move(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fsops.replace(src, dst)


def _unique(path: Path) -> Path:
    out, n = path, 2
    while out.exists():
        out = path.with_name(f"{path.name}-{n}")
        n += 1
    return out


def _release(fd: int) -> None:
    """`_take_lock` 이 쥔 잠금을 놓고 닫는다."""
    if winapi.IS_WINDOWS:
        winfiles.unlock(fd)
    else:
        os.close(fd)


class HandoverRunner:
    """B 의 러너 — `run()` 이 블로킹으로 돈다. `heard()` 는 워커의 heartbeat 스레드가 부른다."""

    def __init__(
        self,
        client: Any,
        *,
        pair_secret: str,
        worker_data: Path,
        config_dir: Path,
        server_data_dir: Path,
        lanes: int = 1,
        handover: dict[str, Any] | None = None,
        deps: RunnerDeps | None = None,
    ) -> None:
        self.client = client
        self.worker_data = Path(worker_data)
        self.config_dir = Path(config_dir)
        self.lanes = int(lanes)
        self.deps = deps or RunnerDeps()
        self.k = bytes.fromhex(pair_secret.split(":", 1)[1])
        self._run_path = self.worker_data / RUN_FILE
        self._latest: dict[str, Any] | None = handover
        self._heard_once = handover is not None
        self._last_ok = self.deps.mono_fn()
        self._phase = "check"
        self._done = 0
        self._total = 0
        self._finishing = False
        self._boxes: dict[str, bytes] | None = None
        self._lock_fd: int | None = None
        #: 확인을 보냈거나 보내는 중이다 — 디스크 기록이 흔들려도 이 러너는 안다(C3)
        self._confirm_boundary = False
        existing = _read_run(self._run_path)
        if existing is not None:
            self.state: dict[str, Any] = existing
            self.server_data_dir = Path(existing["server_data_dir"])
            if STEPS.index(existing["step"]) > STEPS.index(STEP_COPY):
                self._phase = "copied"
        else:
            self.server_data_dir = Path(server_data_dir)
            self.state = {
                "v": RUN_VERSION,
                "id": str((handover or {}).get("id") or ""),
                "step": STEP_CHECK,
                "from_url": str(getattr(client, "server", "")),
                "dh_b_secret": None,
                "server_data_dir": str(self.server_data_dir),
                "server_config": str(self.config_dir / "server.toml"),
                "place_done": [],
                "a_last_seen": None,
                "to_url": None,
                "port": None,
                "dh_a": None,
                "retired_main": None,
                "placed": [],
                "aside_started": False,
                "retired_service_removed": False,
            }

    # ── 워커가 부르는 곳 ─────────────────────────────────────────────────────

    @property
    def hid(self) -> str:
        return str(self.state["id"])

    def heard(self, handover: dict[str, Any] | None) -> None:
        """heartbeat 응답의 `handover` 부분(없으면 None — A 가 이 교체를 모른다)."""
        self._latest = handover
        self._heard_once = True
        self._ok()
        self.deps.progress(self.progress())

    def touch(self) -> None:
        """A 가 어떤 답이든(503 도) 했다 — 닿는다는 뜻이다."""
        self._ok()

    def progress(self) -> dict[str, Any]:
        """heartbeat 본문의 `handover`(§4.5 11) — 이것이 리스를 잇는다."""
        return {
            "id": self.hid,
            "phase": self._phase,
            "done_bytes": self._done,
            "total_bytes": self._total,
        }

    # ── 도우미 ───────────────────────────────────────────────────────────────

    def _ok(self) -> None:
        self._last_ok = self.deps.mono_fn()
        self.state["a_last_seen"] = self.deps.now_fn()

    def _save(self) -> None:
        write_json_private(self._run_path, self.state)

    def _set_step(self, step: str) -> None:
        self.state["step"] = step
        self._save()
        self.deps.progress(self.progress())
        self.deps.stage(f"step:{step}")

    def _log(self, msg: str) -> None:
        self.deps.log(msg)

    def _sleep(self, seconds: float) -> None:
        if self.deps.wait(seconds):
            raise _Stopped

    def _silent_for(self) -> float:
        return self.deps.mono_fn() - self._last_ok

    def _silent(self) -> None:
        """A 에 닿지 않는다 — `sealed` 를 보기 전에 120초면 되돌리고 본 뒤에는 5초마다 다시 한다."""
        # mutcheck: m9-runner-rolls-back-after-seal
        if self.state["step"] in BEFORE_SEAL and self._silent_for() > UNREACHABLE_SECONDS:
            raise _Rollback(CODE_UNREACHABLE)
        self._sleep(RETRY_SECONDS)

    def _a(self, fn: Callable[..., Any], *args: Any, **kw: Any) -> Any:
        """A 에 한 번 말한다. 닿지 않으면 규칙대로 기다리고, 닿으면 답이다."""
        while True:
            try:
                out = fn(*args, **kw)
            except ClientError as e:
                if e.status == 0:
                    self._silent()
                    continue
                self._ok()
                code = (e.body or {}).get("code")
                if e.status == 409 and code == ch.CODE_NO_HANDOVER:
                    raise _Rollback(ch.CODE_NO_HANDOVER) from e
                if e.status in (502, 503, 504):
                    self._sleep(RETRY_SECONDS)
                    continue
                raise
            self._ok()
            return out

    def _await(self, accept: tuple[str, ...]) -> dict[str, Any]:
        """heartbeat 가 알려 주는 A 의 상태가 `accept` 안에 들 때까지 기다린다."""
        while True:
            h = self._latest
            if self._heard_once and (h is None or h.get("id") != self.hid):
                raise _Rollback(ch.CODE_NO_HANDOVER)
            if h is not None and h.get("state") in accept:
                return h
            if self.state["step"] in BEFORE_SEAL and self._silent_for() > UNREACHABLE_SECONDS:
                raise _Rollback(CODE_UNREACHABLE)
            self._sleep(1.0)

    def _staging(self) -> Path:
        return self.server_data_dir / f"{STAGING_PREFIX}{self.hid}"

    def _begin_finishing(self) -> None:
        if not self._finishing:
            self._finishing = True
            self.deps.begin_finishing("handover")

    @staticmethod
    def _server_label() -> str:
        return core_setup.default_label("coordinator") or "com.remote-ci-monitor.server"

    # ── 몸 ──────────────────────────────────────────────────────────────────

    def _take_lock(self) -> bool:
        """`helper-handover.lock` 을 쥔다. 쥔 쪽이 있으면 30초까지 기다리고 안 되면 거짓이다 —
        그동안 `handover-run.json` 에는 손대지 않는다."""
        self.worker_data.mkdir(parents=True, exist_ok=True)
        path = self.worker_data / LOCK_FILE
        if winapi.IS_WINDOWS:
            fd = None  # 잠글 때마다 `winfiles` 가 연다
        else:
            fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
        began = self.deps.mono_fn()
        while True:
            if winapi.IS_WINDOWS:
                fd = winfiles.try_lock(path)
                locked = fd is not None
            else:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                except OSError:
                    locked = False
            if not locked:
                if self.deps.mono_fn() - began >= LOCK_WAIT_SECONDS or self.deps.wait(1.0):
                    if fd is not None:
                        os.close(fd)
                    return False
                continue
            try:  # 기다리는 사이 앞 러너가 파일을 지웠다면 새 파일에서 다시 쥔다
                same = os.fstat(fd).st_ino == os.stat(path).st_ino
            except OSError:
                same = False
            if not same:
                _release(fd)
                return self._take_lock()
            self._lock_fd = fd
            return True

    def _drop_lock(self) -> None:
        # 서비스 단계의 스레드가 아직 돌면 잠금을 놓지 않는다 — 다른 러너가 그 사이에 같은 폴더를
        # 만지지 못하게 한다(워커가 멈추는 중이므로 프로세스가 끝나면 풀린다, X1)
        alive = self._services_alive()
        if (
            self._lock_fd is not None and not alive
        ):  # mutcheck: win-lock-released-with-service-alive
            if not self._run_path.exists():  # 남길 진행이 없으면 잠금 파일도 남기지 않는다
                fsops.unlink((self.worker_data / LOCK_FILE), missing_ok=True)
            _release(self._lock_fd)  # 닫으면 잠금도 풀린다
            self._lock_fd = None

    def run(self) -> str:
        """`committed`(증명을 받았다) · `refused`(점검 거절) · `rolled_back` · `stopped` ·
        `locked`(다른 러너가 잠금을 쥐고 있다)."""
        # mutcheck: m13-two-runners-at-once
        if not self._take_lock():
            self._log(f"handover {self.hid}: another runner holds {LOCK_FILE} — not starting")
            return "locked"
        try:
            return self._run_locked()
        finally:
            self._drop_lock()

    def _run_locked(self) -> str:
        try:
            if not self._run_path.exists():
                self._save()  # 러너를 띄울 때부터 있다(§4.5 1)
            code = self.state.get("rolling_back")
            if code:  # 되돌림이 끝나지 않은 채 멈췄다 — 앞으로 가지 않고 되돌림을 이어서 한다(R11)
                return self._do_rollback(str(code))
            if STEPS.index(self.state["step"]) >= STEPS.index(STEP_COPY):
                self._begin_finishing()
            return self._drive()
        except _Refused as r:
            self._refuse(r)
            return "refused"
        except _Rollback as r:
            return self._do_rollback(r.code)
        except _Stopped:
            return "stopped"
        except ClientError as e:
            self._log(f"handover {self.hid}: the old coordinator refused — {e.message}")
            return self._do_rollback(CODE_FETCH)
        # mutcheck: m9-place-error-not-rolled-back
        except (OSError, sqlite3.Error, ValueError) as e:
            # 디스크가 찼거나 폴더가 읽기 전용이거나 DB 가 아프다. A 는 봉인됐을 수 있어 둘 다
            # 못 서는 것보다 되돌리는 쪽이 낫다(§4.5 4).
            self._log(f"handover {self.hid}: {type(e).__name__} — {e}")
            if self._confirm_may_have_been_sent():
                # 확인을 보낸 뒤다 — A 는 은퇴했을 수 있고, 되돌리면 어느 쪽도 못 선다(R9)
                self._log(
                    f"handover {self.hid}: the confirm may have gone through — not rolled back"
                )
                return "stopped"
            return self._do_rollback(CODE_PLACE)

    def _do_rollback(self, code: str) -> str:
        """되돌림을 하고 결과를 돌려준다. 서비스 스레드를 기다리다 워커가 멈추면 `stopped` — 기록에
        `rolling_back` 이 적혀 있어 다음 러너가 이어 간다(X1)."""
        try:
            self._rollback(code)
        except _Stopped:
            return "stopped"
        return "rolled_back"

    def _confirm_may_have_been_sent(self) -> bool:
        """확인(`confirm`)을 A 에 보냈을 수 있나 — 확인 단계이고, 디스크의 `confirm_sent` 가
        켜져 있거나 읽지 못한다. 읽지 못하는 것을 「안 보냈다」로 읽지 않는다."""
        if self.state.get("step") != STEP_COMMIT:
            return False
        if self._confirm_boundary:  # mutcheck: win-confirm-boundary-not-in-memory
            return True
        try:
            doc = read_json_file(self.server_data_dir / IN_FILE)
        except OSError:
            return True
        if doc is None:
            return (self.server_data_dir / IN_FILE).exists()
        return doc.get("confirm_sent") is True

    def _drive(self) -> str:
        while True:
            step = self.state["step"]
            if step == STEP_CHECK:
                self._do_check()
            elif step == STEP_COPY:
                self._do_copy()
            elif step == STEP_WAIT_SEAL:
                self._do_wait_seal()
            elif step == STEP_FETCH_SEALED:
                self._do_fetch_sealed()
            elif step == STEP_PLACE:
                self._do_place()
            elif step == STEP_SERVICES:
                self._do_services()
            elif step == STEP_WAIT_PENDING:
                self._do_wait_pending()
            else:
                self._do_commit()
                return "committed"

    # ── 점검 ────────────────────────────────────────────────────────────────

    def _retired_main(self) -> dict[str, Any] | None:
        """이 기기가 예전에 은퇴한 메인이면 그 서버 설정 · data_dir · 포트(§4.5 2)."""
        path = self.config_dir / "server.toml"
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        server = doc.get("server") if isinstance(doc.get("server"), dict) else {}
        given = server.get("data_dir")
        data = Path(str(given)).expanduser() if given else paths.server_data_dir()
        if not (data / MARKER_FILE).is_file():
            return None
        return {"data_dir": str(data), "port": int(server.get("port") or PORT_FIRST)}

    def _conflict(self, retired: dict[str, Any] | None, data: Path) -> str | None:
        """이 기기의 다른 서비스를 덮어쓰거나 운영 자리를 건드리는가(F37 · F38)."""
        target_cfg = self.config_dir / "server.toml"
        fold = core_setup.folds_case(self.deps.platform)
        label = self._server_label()
        for svc in self.deps.scan_services():
            if getattr(svc, "problem", None):
                continue
            cfg = getattr(svc, "config", None)
            if retired is not None and cfg is not None and Path(cfg) == target_cfg.resolve():
                continue  # 이 교체가 바꿀 자리다
            for attr in ("venv", "checkout"):
                root = getattr(svc, attr, None)
                if root is not None and (
                    core_setup.same_or_inside(data, Path(root), fold_case=fold)
                    or core_setup.same_or_inside(target_cfg, Path(root), fold_case=fold)
                ):
                    return CODE_PRODUCTION
            if label in getattr(svc, "names", ()):
                return CODE_OVERWRITE
            if cfg is not None and core_setup.same_or_inside(target_cfg, Path(cfg), fold_case=fold):
                return CODE_OVERWRITE
            dirs = [getattr(svc, "data_dir", None), *getattr(svc, "data_dirs", ())]
            for d in dirs:
                if d is not None and core_setup.same_or_inside(data, Path(d), fold_case=fold):
                    return CODE_OVERWRITE
        return None

    def _windows(self) -> bool:
        return self.deps.platform == "win32"

    def _prepare_command(self, port: int | None = None) -> str:
        """준비를 마치려고 돌릴 명령 — 옛 메인이 쓰던 기본이 아닌 포트와 기본이 아닌 설정 자리를
        싣는다(명령이 다른 설정이나 포트를 준비하면 거절이 되풀이된다, R13)."""
        try:  # `rcm setup --prepare main` 이 고르는 자리와 같은 이름 조회로 기본을 정한다(M-f)
            # mutcheck: win-runner-default-config-unnamed-lookup
            default: Path | None = paths.config_dir(name="server.toml") / "server.toml"
        except (OSError, paths.Moving):
            default = None
        return core_setup.prepare_command(
            "main",
            config=self.config_dir / "server.toml",
            default_config=default,
            port=port,
            default_port=PORT_FIRST,
        )

    def _unprepared(self, why: str, *, port: int | None = None) -> _Refused:
        """Windows 대상이 승인 없이 메인이 될 준비를 하지 않았다 — 이유와 돌릴 명령을 싣는다."""
        self._log(f"handover {self.hid}: this computer is not prepared — {why}")
        command = self._prepare_command(port)
        return _Refused(
            CODE_NOT_PREPARED,
            [{"kind": "preparation", "name": why, "path": f"{command}  (asks once for admin)"}],
        )

    def _prepared(self, retired: dict[str, Any] | None) -> list[int]:
        """Windows 대상의 준비를 읽는다 — 준비된 서버 포트(규칙) 목록. 서버 작업이 준비돼 있어야
        한다. 하나라도 읽지 못하거나 모자라면 거절한다. 준비됐다고 말해 놓고 승인을 받으려
        하지 않는다(D1)."""
        # 옛 서버가 있었으면 그 포트로만 다시 뜰 수 있다 — 어느 거절이든 그 포트를 준비하라고 한다
        want = int(retired["port"]) if retired is not None else None
        try:
            ports = self.deps.prepared_ports()
        except OSError as e:  # mutcheck: win-prepared-ports-unreadable-is-prepared
            raise self._unprepared(
                f"the prepared firewall rules cannot be read or are not as setup made them ({e})",
                port=want,
            ) from None
        if not ports:  # mutcheck: win-prepared-ports-empty-is-prepared
            raise self._unprepared("no firewall rule is prepared for a server port", port=want)
        why = self.deps.task_problem(
            self._server_label(), "serve", self.config_dir / "server.toml"
        )  # mutcheck: win-target-ignores-missing-preparation
        if why is not None:
            raise self._unprepared(why, port=want)
        if retired is not None and int(retired["port"]) not in ports:
            raise self._unprepared(
                f"the port {retired['port']} this computer served on has no prepared firewall rule",
                port=int(retired["port"]),
            )
        return ports

    def _choose_port(
        self, plan_port: int, retired: dict[str, Any] | None, prepared: list[int] | None = None
    ) -> int:
        # mutcheck: m9-retired-target-port-not-reused
        if retired is not None:
            return int(retired["port"])
        usable = (lambda p: True) if prepared is None else (lambda p: p in prepared)
        # mutcheck: m9-port-not-chosen
        if usable(plan_port) and self.deps.port_free(plan_port):
            return plan_port
        candidates = range(PORT_FIRST, PORT_FIRST + PORT_TRIES) if prepared is None else prepared
        for port in candidates:
            if port != plan_port and usable(port) and self.deps.port_free(port):
                return port
        if prepared is not None:
            raise self._unprepared(
                "every port with a prepared firewall rule is in use on this computer"
            )
        raise _Refused(CODE_OVERWRITE)

    def _do_check(self) -> None:
        hid = self.hid
        plan = self._a(self.client.handover_plan, hid)
        if str(plan.get("version")) != str(self.deps.version):
            raise _Refused(CODE_VERSION)
        try:
            theirs = datetime.fromisoformat(str(plan.get("now"))).timestamp()
        except ValueError:
            theirs = self.deps.now_fn()
        if abs(theirs - self.deps.now_fn()) > CLOCK_SKEW_SECONDS:
            raise _Refused(CODE_SKEW)
        retired = self._retired_main()
        data = Path(retired["data_dir"]) if retired is not None else self.server_data_dir
        sizes = plan.get("sizes") if isinstance(plan.get("sizes"), dict) else {}
        from remote_ci_monitor.config import ServerConfig

        need = (
            int(sizes.get("files_bytes") or 0)
            + 2 * int(sizes.get("db_bytes") or 0)
            + ServerConfig().server.min_free_bytes
        )
        if self.deps.disk_free(data) < need:
            raise _Refused(CODE_DISK)
        why = self._conflict(retired, data)
        if why is not None:
            raise _Refused(why)
        dh_a = plan.get("dh_a")
        if not (
            ch.dh_public_ok(dh_a) and ch.dh_mac_ok(self.k, "a", hid, dh_a, plan.get("dh_a_mac"))
        ):
            raise _Refused(CODE_BOX)
        missing = [
            {"kind": p.get("kind"), "name": p.get("name"), "path": p.get("path")}
            for p in plan.get("paths") or []
            if isinstance(p, dict) and not self.deps.path_exists(str(p.get("path")))
        ]
        if self._windows():
            # mutcheck: win-file-names-not-checked-before-the-copy
            self._check_file_names(plan)  # 받기 전에 · 봉인 전에 도착 자리 전체를 본다(H4)
        prepared = self._prepared(retired) if self._windows() else None
        port = self._choose_port(int(plan.get("port") or PORT_FIRST), retired, prepared)
        seen = str((self._latest or {}).get("seen_addr") or "127.0.0.1")
        host = f"[{seen}]" if ":" in seen else seen
        to_url = f"http://{host}:{port}"
        if self.state["dh_b_secret"] is None:
            self.state["dh_b_secret"] = format(ch.new_dh_secret(self.deps.rand_dh()), "x")
        # mutcheck: m13-handover-secret-logged
        dh_b = ch.dh_public(int(self.state["dh_b_secret"], 16))
        self.state.update(
            to_url=to_url,
            port=port,
            dh_a=format(dh_a, "x"),
            server_data_dir=str(data),
            retired_main=retired,
        )
        self.server_data_dir = data
        self._save()
        body = {
            "id": hid,
            "ready": True,
            "dh_b": format(dh_b, "x"),
            "dh_b_mac": ch.dh_mac(self.k, "b", hid, dh_b),
            "to_url": to_url,
            "free_bytes": self.deps.disk_free(data),
            "need_bytes": need,
            "missing": missing,
        }
        try:
            self._a(self.client.handover_answer, body)
        except ClientError as e:
            if not (e.status == 409 and (e.body or {}).get("code") == "handover_active"):
                raise
        self.deps.stage("check_answered")
        self._set_step(STEP_COPY)

    def _check_file_names(self, plan: dict[str, Any]) -> None:
        """Windows 대상: 옛 메인이 줄 이름이 모두 이 기기의 도착 자리에 따로따로 놓이는지 본다 —
        복사되는 파일만이 아니라 점검 답(`plan["names"]`)에 실린 `ssh/` · 릴리스 비밀 · 자격 ·
        포함 파일 이름까지. 드라이브 · 절대 경로 · 스트림 표시나, 대소문자 · 끝 점으로만 다른 이름
        둘이면 거절한다 — 아무것도 받거나 봉인하기 전이다(H4 · G1)."""
        names = {
            "files": [
                str((e or {}).get("path"))
                for e in self._a(self.client.handover_files, self.hid, "copy")
            ]
        }
        sent = plan.get("names")
        if isinstance(sent, dict):  # mutcheck: win-box-names-not-read-from-the-plan
            names.update(
                {k: v for k, v in sent.items() if k in _DESTINATION_ROOTS and k != "files"}
            )
        for name in names["files"]:
            try:
                _safe_rel(name, windows=True)
            except _Rollback:
                raise _Refused(
                    CODE_FILE_NAMES,
                    [{"kind": "file", "name": name, "path": "cannot be stored on Windows"}],
                ) from None
        found = windows_destination_problem(names)
        if found is not None:
            raise _Refused(CODE_FILE_NAMES, [{"kind": "file", "name": found[0], "path": found[1]}])

    def _refuse(self, r: _Refused) -> None:
        """점검 거절 — A 에 `ready: false` 로 답하고 이 기기에는 아무것도 남기지 않는다."""
        self._log(f"handover {self.hid}: refused — {r.code}")
        with contextlib.suppress(ClientError):
            self.client.handover_answer(
                {"id": self.hid, "ready": False, "code": r.code, "missing": r.missing}
            )
        # mutcheck: m13-refused-handover-leaves-the-run-file
        fsops.unlink(self._run_path, missing_ok=True)

    # ── 복사 ────────────────────────────────────────────────────────────────

    def _manifest_path(self) -> Path:
        return self._staging() / "manifest.json"

    def _read_manifest(self) -> dict[str, list[int]]:
        doc = read_json_file(self._manifest_path()) or {}
        return {k: list(v) for k, v in doc.items() if isinstance(v, list)}

    def _guard_staging(self) -> None:
        """받는 폴더의 링크 · 소유자만 본다 — 권한은 바꾸지 않는다. 링크를 따라가 권한을 바꾸기
        전에 거절하려는 것이다(O3). 못 믿으면 `OSError`."""
        staging = self._staging()
        for folder in (staging, staging / "files"):
            if _is_link(folder):  # mutcheck: win-staging-link-accepted
                raise OSError(f"{folder.name} is a link — it is not used")
        if staging.exists() and not staging.is_dir():
            raise OSError(f"{staging.name} is not a folder")
        if not winapi.IS_WINDOWS and staging.exists() and staging.stat().st_uid != os.getuid():
            raise OSError(f"{staging.name} is owned by someone else")

    def _check_staging(self) -> None:
        """받는 폴더를 지금 다시 믿을 수 있나 본다 — 복사의 처음만이 아니라 이어 받을 때와 봉인 뒤
        받기도 들어갈 때마다. 링크(심볼릭 링크 · 정션)나 남의 폴더는 거절하고, 이 계정만 여는지
        다시 읽고, 지난 러너가 남긴 임시 파일(`.rcm-part/` 안)은 치운다(R12 · O3). 못 믿으면
        `OSError`."""
        self._guard_staging()
        staging = self._staging()
        private_folder(staging)  # mutcheck: win-staging-not-checked-on-resume
        if staging.is_dir():
            self._sweep_parts(staging)

    @staticmethod
    def _sweep_parts(root: Path) -> None:
        """받는 폴더의 전용 임시 폴더(`<staging>/.rcm-part/`) 안을 비운다 — 링크는 따라가지 않고
        그것만 지운다. 옮기는 이름 공간(`files/`) 안은 보지 않는다 — 거기 `.rcm-part` 라는 이름이
        있으면 옛 메인이 준 파일이다(M-e)."""
        folder = root / PART_FOLDER
        if _is_link(folder) or (folder.exists() and not folder.is_dir()):
            fsops.unlink(folder, missing_ok=True)
            return
        if not folder.is_dir():
            return
        for stale in folder.iterdir():
            if _is_link(stale) or stale.is_file():
                fsops.unlink(stale, missing_ok=True)

    def _scratch(self) -> Path:
        """받는 중인 파일을 두는 전용 폴더 — `files/` 밖이다. 링크나 폴더가 아니면 `OSError`."""
        folder = self._staging() / PART_FOLDER
        folder.mkdir(exist_ok=True)
        if _is_link(folder) or not folder.is_dir():
            raise OSError(f"{PART_FOLDER} is not a plain folder")
        return folder

    def _checked_dest(self, rel: str, *, create: bool) -> Path:
        """`files/<rel>` — 그 위의 모든 폴더가 링크 · 재해석 지점이 아닌 폴더인지 한 단계씩 본다.
        `create` 면 없는 폴더는 하나씩 만들고 다시 본다. 이어 받는 폴더에 심어 둔 링크를 따라
        밖에 쓰지 않으려는 것이다(O3). 못 믿으면 `_Rollback(CODE_FETCH)`."""
        here = self._staging() / "files"
        try:
            self._guard_staging()
            steps = [
                here,
                *(here.joinpath(*Path(rel).parts[:i]) for i in range(1, len(Path(rel).parts))),
            ]
            for folder in steps:
                if create and not folder.exists() and not _is_link(folder):
                    folder.mkdir()
                if not folder.exists() and not create:
                    break
                if _is_link(folder) or not folder.is_dir():  # mutcheck: win-staging-ancestor-link
                    raise OSError(f"{folder.name} is not a plain folder")
        except OSError as e:
            self._log(f"handover {self.hid}: the download folder cannot be trusted — {e}")
            raise _Rollback(CODE_FETCH) from e
        return here / rel

    def _sync_files(self, phase: str) -> None:
        """`copy` 는 목록의 파일을 받는다(받은 것은 크기와 sum 이 맞으면 건너뛴다). `final` 은
        `(size, mtime_ns)` 가 바뀐 것과 새 것만 다시 받고 없어진 것은 지운다(§4.4)."""
        hid = self.hid
        try:
            self._check_staging()
        except OSError as e:
            self._log(f"handover {hid}: the download folder cannot be trusted — {e}")
            raise _Rollback(CODE_FETCH) from e
        listing = self._a(self.client.handover_files, hid, phase)
        manifest = self._read_manifest()
        want: dict[str, tuple[int, int]] = {}
        for entry in listing:
            rel = _safe_rel(entry.get("path"), windows=self._windows())
            want[rel] = (int(entry.get("size") or 0), int(entry.get("mtime_ns") or 0))
        if self._windows() and windows_name_clash(list(want)) is not None:
            self._log(f"handover {hid}: two source names share one Windows destination")
            raise _Rollback(CODE_FETCH)
        if phase == "copy":
            self._total = sum(size for size, _ in want.values())
            self._done = 0
            self._phase = "copying"
        n = 0
        for rel, (size, mtime) in want.items():
            if self.deps.stopped():  # mutcheck: m13-copy-ignores-stop-per-file
                raise _Stopped
            local = self._checked_dest(rel, create=False)
            have = not _is_link(local) and local.is_file() and local.stat().st_size == size
            if have and phase == "final":
                # mutcheck: m9-final-refetches-all
                skip = manifest.get(rel) == [size, mtime]
            elif have:
                theirs = self._a(self.client.handover_sum, hid, rel).get("sha256")
                skip = _sha256_of(local) == theirs
            else:
                skip = False
            if skip:
                if phase == "copy":
                    self._done += size
            else:
                self._download(rel, local)
            manifest[rel] = [size, mtime]
            n += 1
            if n % 64 == 0:
                write_json_private(self._manifest_path(), manifest)
        landed: dict[tuple[int, tuple[str, ...]], list[str]] = {}
        if self._windows():
            for r in want:
                for i, key in enumerate(_windows_keys(r)):
                    landed.setdefault((i, key), []).append(r)
        for rel in [r for r in manifest if r not in want]:
            # Windows 는 대소문자 · 끝 점으로만 바뀐 이름을 같은 파일로 본다 — 새 이름으로 방금 받은
            # 그 파일을 옛 이름으로 지우지 않는다. 키가 같아도 둘이 한 파일일 때만이다(G1 · K5)
            # mutcheck: win-final-sync-deletes-by-old-spelling
            if not self._is_landed_file(rel, _landed_twins(landed, rel) if landed else []):
                fsops.unlink(self._checked_dest(rel, create=False), missing_ok=True)
            del manifest[rel]
        write_json_private(self._manifest_path(), manifest)
        if phase == "copy":
            self._done = self._total

    def _is_landed_file(self, rel: str, landed: Any) -> bool:
        """옛 이름 `rel` 의 파일이 방금 받은 같은 키의 새 이름 파일과 **한 파일**인가(K5). 같은
        키여도 폴더가 대소문자를 가리지 않을 때만 한 파일이다 — 아니면 옛것은 지운다. 확인하지
        못하면(없음 말고 다른 OSError) 맞다고 치지 않고 멈춘다(P3)."""
        if not landed:
            return False
        old = self._checked_dest(rel, create=False)
        for new in landed:
            try:
                # mutcheck: win-final-sync-spares-a-distinct-file
                if os.path.samefile(old, self._checked_dest(new, create=False)):
                    return True
            except FileNotFoundError:
                continue  # 지울 것이 없다
            except OSError as e:
                # 한 파일인지 모르면 옛 항목과 파일을 두고 멈춘다 — 확인 못 한 옛 파일을 받은 것으로
                # 놓지 않는다(P3). 봉인 앞이라 되돌릴 수 있는 멈춤이다
                self._log(f"handover {self.hid}: cannot tell if {rel} is {new} ({e})")
                # mutcheck: win-final-sync-trusts-an-unverified-twin
                raise _Rollback(CODE_FETCH) from e
        return False

    def _download(self, rel: str, dest: Path) -> None:
        dest = self._checked_dest(rel, create=True)  # 받기 직전에 위의 폴더를 한 단계씩 본다(O3)
        try:
            scratch = self._scratch()
        except OSError as e:
            self._log(f"handover {self.hid}: the download folder cannot be trusted — {e}")
            raise _Rollback(CODE_FETCH) from e
        # 이 이름 공간(`files/`) 밖의 무작위 이름으로 받고 다 받은 뒤 제자리로 옮긴다 — 원본 이름과
        # 부딪히지 않는다(M-e)
        target = dest
        dest = scratch / f"{secrets.token_hex(6)}.dl"  # mutcheck: win-download-beside-the-target

        def count(n: int) -> None:
            if self.deps.stopped():  # mutcheck: m13-copy-ignores-stop-per-chunk
                raise _Stopped  # `.part` 는 남고 다음 러너가 이 파일을 다시 받는다
            if self._phase == "copying":
                self._done += n

        while True:
            try:
                _, got, _ = self.client.handover_fetch(
                    "file", self.hid, dest, path=rel, on_bytes=count
                )
            except ClientError as e:
                if e.status == 0:
                    self._silent()
                    continue
                if e.status == 409 and (e.body or {}).get("code") == ch.CODE_NO_HANDOVER:
                    raise _Rollback(ch.CODE_NO_HANDOVER) from e
                raise _Rollback(CODE_FETCH) from e
            except OSError as e:
                self._log(f"handover {self.hid}: cannot write {rel} — {e.strerror or e}")
                raise _Rollback(CODE_FETCH) from e
            break
        self._ok()
        theirs = self._a(self.client.handover_sum, self.hid, rel).get("sha256")
        # mutcheck: m9-sum-not-checked
        if got != theirs:
            fsops.unlink(dest, missing_ok=True)
            raise _Rollback(CODE_SUM)
        try:
            fsops.replace(dest, target)
        except OSError as e:
            self._log(f"handover {self.hid}: cannot place {rel} — {e.strerror or e}")
            raise _Rollback(CODE_FETCH) from e

    def _do_copy(self) -> None:
        self._await(("copying", "draining", "sealed"))
        self._begin_finishing()
        try:  # 링크를 따라가 권한을 바꾸기 전에 거절한다(O3)
            self._guard_staging()
        except OSError as e:
            self._log(f"handover {self.hid}: the download folder cannot be trusted — {e}")
            raise _Rollback(CODE_FETCH) from e
        # 평문 DB 와 파일을 받는 곳이다 — Windows 는 첫 바이트부터 이 계정만 연다(B3)
        private_folder(self._staging())  # mutcheck: win-staging-folder-is-public
        self._sync_files("copy")  # 들어갈 때 다시 점검한다(R12)
        self._phase = "copied"
        self.deps.stage("copy_done")
        self._set_step(STEP_WAIT_SEAL)

    def _do_wait_seal(self) -> None:
        self._await(("sealed",))
        self._set_step(STEP_FETCH_SEALED)

    # ── 봉인 뒤 ─────────────────────────────────────────────────────────────

    def _fetch_boxes(self) -> dict[str, bytes]:
        hid = self.hid
        got = self._a(self.client.handover_boxes, hid).get("boxes") or {}
        secret = self.state.get("dh_b_secret")
        if not secret or not self.state.get("dh_a"):
            raise _Rollback(CODE_BOX)
        z = ch.dh_shared(int(str(self.state["dh_a"]), 16), int(str(secret), 16))
        key = ch.box_key(self.k, hid, z)
        out: dict[str, bytes] = {}
        for name in ch.BOX_NAMES:
            try:
                out[name] = ch.open_box(key, name, hid, got.get(name) or {})
            except ch.BoxError as e:
                raise _Rollback(CODE_BOX) from e
        return out

    def _do_fetch_sealed(self) -> None:
        self._sync_files("final")
        dest = self._staging() / "rcm.sqlite3"
        while True:
            try:
                _, got, said = self.client.handover_fetch("db", self.hid, dest)
            except ClientError as e:
                if e.status == 0:
                    self._silent()
                    continue
                raise _Rollback(CODE_FETCH) from e
            except OSError as e:
                raise _Rollback(CODE_FETCH) from e
            break
        self._ok()
        if said is not None and said != got:
            fsops.unlink(dest, missing_ok=True)
            raise _Rollback(CODE_SUM)
        self._boxes = self._fetch_boxes()
        self._set_step(STEP_PLACE)

    # ── 놓기 ────────────────────────────────────────────────────────────────

    def _placed(self, n: int, fn: Callable[[], None]) -> None:
        # mutcheck: m9-place-redoes-done-steps
        if n in self.state["place_done"]:
            return
        fn()
        self.state["place_done"].append(n)
        self._save()
        self.deps.stage(f"place:{n}")

    def _do_place(self) -> None:
        if self._boxes is None:
            self._boxes = self._fetch_boxes()
        if self._windows():
            self._check_unpacked_names()  # 아무것도 놓기 전에 풀린 이름 전체를 다시 본다(G1)
        self.server_data_dir.mkdir(parents=True, exist_ok=True)
        # mutcheck: m9-place-marker-last
        self._placed(1, self._place_marker)
        self._placed(2, self._place_aside)
        self._placed(3, self._place_data)
        self._placed(4, self._place_key)
        self._placed(5, self._place_boxes)
        self.state["dh_b_secret"] = None  # 상자를 다시 열 일이 없다 — 같은 쓰기에서 지운다
        self._set_step(STEP_SERVICES)

    def _unpacked_names(self) -> dict[str, list[str]]:
        """받은 파일과 풀린 상자의 이름 — 놓일 모든 이름 공간(G1)."""
        assert self._boxes is not None
        conf = ch.unpack_files(self._boxes[ch.BOX_CONFIG])
        try:
            manifest = json.loads(conf.get("manifest.json", b"{}") or b"{}")
        except ValueError as e:
            raise _Rollback(CODE_PLACE) from e
        includes = [
            f"{int(inc['index'])}/{inc['name']}"
            for inc in manifest.get("includes") or []
            if f"include/{inc['index']}/{inc['name']}" in conf
        ]
        return {
            "files": list(self._read_manifest()),
            "ssh": list(ch.unpack_files(self._boxes[ch.BOX_SSH])),
            "secrets": list(ch.unpack_files(self._boxes[ch.BOX_SECRETS])),
            "creds": list(ch.unpack_files(self._boxes[ch.BOX_CREDS])),
            "includes": includes,
        }

    def _check_unpacked_names(self) -> None:
        try:
            found = windows_destination_problem(self._unpacked_names())
        except (KeyError, TypeError, ValueError) as e:
            self._log(f"handover {self.hid}: the boxes name something unreadable — {e}")
            raise _Rollback(CODE_PLACE) from e
        # mutcheck: win-unpacked-names-not-checked-before-placing
        if found is not None:
            self._log(
                f"handover {self.hid}: {found[0]} cannot be placed on Windows — {found[1]}; "
                "nothing was placed"
            )
            raise _Rollback(CODE_PLACE)

    def _worker_service_label(self) -> str:
        want = (self.config_dir / "worker.toml").resolve()
        for svc in self.deps.scan_services():
            cfg = getattr(svc, "config", None)
            if cfg is not None and Path(cfg) == want:
                return str(svc.name)
        return core_setup.default_label("worker") or "com.remote-ci-monitor.worker"

    def _place_marker(self) -> None:
        """① `handover-in.json` — S-1 이 읽는 표식이다. 가장 먼저 놓는다."""
        from remote_ci_monitor.store import Store

        store = Store(self._staging() / "rcm.sqlite3")
        try:
            row = store.handover_row()
        finally:
            store.close()
        if row is None or row.get("id") != self.hid:
            raise _Rollback(CODE_FETCH)
        write_json_private(
            self.server_data_dir / IN_FILE,
            {
                "id": self.hid,
                "from_url": self.state["from_url"],
                "prior_paused": row.get("prior_paused"),
                "retire_hash": row.get("retire_hash"),
                "self_token_name": row.get("self_token_name"),
                "worker_service": self._worker_service_label(),
                # 은퇴했던 옛 메인이 다시 메인이 되면 live 에서 낡은 되돌리기 알림을 거둔다(D3r)
                "retired_main": self.state.get("retired_main") is not None,
                "confirm_sent": False,
                "retired_proof": None,
                "old_main_last_seen": self.state.get("a_last_seen"),
                "live": False,
            },
        )

    def _place_aside(self) -> None:
        """② B 에 서버의 흔적이 있으면 지우지 않고 폴더째 옮겨 둔다(R19).

        시작을 `aside_started` 로 적어 두므로 도중에 꺼져도 흔적을 다시 판정하지 않는다."""
        data = self.server_data_dir
        cfg = self.config_dir / "server.toml"
        before = data.with_name(data.name + f".before-{self.hid}")
        # mutcheck: m9-aside-retests-traces
        if not self.state.get("aside_started"):
            # mutcheck: m9-place-keeps-handed-over-marker
            if not (
                cfg.is_file() or (data / "rcm.sqlite3").exists() or (data / MARKER_FILE).exists()
            ):
                return
            self.state["aside_started"] = True
            self._save()
        if cfg.is_file():
            # mutcheck: m9-replaced-config-deleted
            _move(cfg, self.config_dir / f"handover-replaced-{self.hid}" / "server.toml")
        if data.exists() and not before.exists():
            fsops.replace(data, before)
        data.mkdir(parents=True, exist_ok=True)
        for name in (IN_FILE, f"{STAGING_PREFIX}{self.hid}"):  # 이 교체의 것은 제자리로
            if (before / name).exists() and not (data / name).exists():
                fsops.replace(before / name, data / name)

    def _no_links(self, dest: Path) -> None:
        """`dest` 와 data_dir 사이에 링크 폴더가 있으면 따라가지 않고 되돌린다."""
        here = dest.parent
        while here != self.server_data_dir and here != here.parent:
            if here.is_symlink():
                self._log(f"handover {self.hid}: {here} is a link — not followed")
                raise _Rollback(CODE_PLACE)
            here = here.parent

    def _place_data(self) -> None:
        """③ 받은 DB 와 파일을 자리로 — 덮어써도 결과가 같다. DB 는 0600 으로 만든다."""
        staging = self._staging()
        data = self.server_data_dir
        db = staging / "rcm.sqlite3"
        if db.exists():
            dest = data / "rcm.sqlite3"
            fsops.unlink(dest, missing_ok=True)  # 링크면 링크 자체를 지운다
            # mutcheck: m9-db-world-readable
            if winapi.IS_WINDOWS:  # 처음부터 이 계정만 여는 새 파일(F22) — 0600 은 Windows 에 없다
                fd = winfiles.create_private(dest)
            else:
                fd = os.open(
                    dest,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0),
                    0o600,
                )
            with os.fdopen(fd, "wb") as out, db.open("rb") as src:
                shutil.copyfileobj(src, out)
                out.flush()
                os.fsync(out.fileno())
        files = staging / "files"
        if files.is_dir():
            for path in sorted(p for p in files.rglob("*") if p.is_file()):
                dest = data / path.relative_to(files)
                # mutcheck: m9-place-follows-links
                self._no_links(dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                fsops.replace(path, dest)

    def _place_key(self) -> None:
        """④ `pair.key` — 임시 파일 → `fsync` → `os.link`(덮어쓰는 rename 으로 물러서지 않는다)."""
        assert self._boxes is not None
        raw = self._boxes[ch.BOX_KEY]
        final = self.server_data_dir / "pair.key"
        if final.exists():
            if final.read_bytes() != raw:
                raise _Rollback(CODE_PLACE)
            return
        tmp = self.server_data_dir / f"pair.key.tmp-{os.getpid()}-{secrets.token_hex(4)}"
        if winapi.IS_WINDOWS:  # 처음부터 이 계정만 여는 새 파일(F22)
            fd = winfiles.create_private(tmp)
        else:
            fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            if not winapi.IS_WINDOWS:
                os.fchmod(fd, 0o600)
            os.write(fd, raw)
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            self.deps.link(tmp, final)
        except FileExistsError:
            pass
        except OSError as e:
            self._log(f"handover {self.hid}: cannot write pair.key here — {e.strerror or e}")
            raise _Rollback(CODE_PLACE) from e
        finally:
            fsops.unlink(tmp, missing_ok=True)

    def _config_file(self, *parts: str) -> Path:
        """설정 폴더 아래에 이 러너가 쓰는 파일 — 되돌릴 때 옮기려고 적어 둔다."""
        path = self.config_dir.joinpath(*parts)
        placed = self.state["placed"]
        if str(path) not in placed:
            placed.append(str(path))
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _place_boxes(self) -> None:
        """⑤ 상자의 `ssh/` · 비밀 · 자격 · 설정을 놓는다."""
        assert self._boxes is not None
        data = self.server_data_dir
        for rel, raw in ch.unpack_files(self._boxes[ch.BOX_SSH]).items():
            dest = data / "ssh" / _safe_rel(rel, windows=self._windows())
            dest.parent.mkdir(parents=True, exist_ok=True)
            write_private(dest, raw)
        for rel, raw in ch.unpack_files(self._boxes[ch.BOX_SECRETS]).items():
            write_private(
                self._config_file("secrets", *_safe_rel(rel, windows=self._windows()).split("/")),
                raw,
            )
        token_files: dict[str, str] = {}
        for repo, raw in ch.unpack_files(self._boxes[ch.BOX_CREDS]).items():
            dest = self._config_file(
                "repo-tokens", f"{_safe_rel(repo, windows=self._windows())}.token"
            )
            write_private(dest, raw)
            token_files[repo] = str(dest)
        conf = ch.unpack_files(self._boxes[ch.BOX_CONFIG])
        manifest = json.loads(conf.get("manifest.json", b"{}") or b"{}")
        includes: dict[str, str] = {}
        for inc in manifest.get("includes") or []:
            raw = conf.get(f"include/{inc['index']}/{inc['name']}")
            if raw is None:
                continue
            # mutcheck: m9-includes-share-a-name
            dest = self._config_file(
                "included", str(int(inc["index"])), _safe_rel(inc["name"], windows=self._windows())
            )
            write_private(dest, raw)
            includes[str(inc["path"])] = str(dest)
        text = conf.get("server.toml", b"[server]\n").decode("utf-8")
        try:
            old = tomllib.loads(text).get("server") or {}
        except ValueError as e:
            raise _Rollback(CODE_PLACE) from e
        a_data = (
            Path(str(old["data_dir"])).expanduser()
            if old.get("data_dir")
            else paths.server_data_dir()
        )
        binaries = old.get("worker_binaries_dir")
        new_bin: str | None = None
        if binaries:
            try:
                new_bin = str(data / Path(str(binaries)).expanduser().relative_to(a_data))
            except ValueError:
                new_bin = str(data / "worker-binaries")
        out = ch.rewrite_server_toml(
            text,
            to_url=str(self.state["to_url"]),
            port=int(self.state["port"]),
            data_dir=str(data),
            lanes=self.lanes,
            a_hosts=[_host_of(str(self.state["from_url"]))],
            shelf_dir=None,
            worker_binaries_dir=new_bin,
            includes=includes,
            token_files=token_files,
        )
        if out.dropped_public_url:
            self._log(
                f"handover {self.hid}: public_url {out.dropped_public_url} is not usable here — "
                "dropped; set it again in server.toml"
            )
        write_private(self._config_file("server.toml"), out.text.encode("utf-8"))

    # ── 서비스 · 대기 ───────────────────────────────────────────────────────

    def _stage_server_service(self, manager: str) -> Path:
        """이 기기의 서버 서비스 파일을 설정 폴더에 만든다 — 서비스 단계와 은퇴 모드 복구가 쓴다."""
        from remote_ci_monitor import install
        from remote_ci_monitor import setup as rcm_setup

        label = self._server_label()
        cfg = self.config_dir / "server.toml"
        rcm, _ = rcm_setup.find_rcm()
        home = install.SYSTEM.home()
        log_file = rcm_setup.service_log_dir(manager, home) / core_setup.log_file_name(label)
        data = rcm_setup._render_service(
            SimpleNamespace(role="coordinator", config=cfg),
            manager,
            rcm=rcm or Path(sys.executable).with_name("rcm"),
            home=home,
            label=label,
            log=log_file,
        )
        staged = self.config_dir / "service" / core_setup.service_file_name(label, manager)
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_bytes(data)
        return staged

    def _bounded(self, call: Callable[[], Any]) -> Any:
        """서비스 단계의 바깥 호출 하나를 시간 안에서만 기다린다. 하트비트가 살아 있어도 멈춘 호출은
        `SERVICES_SECONDS` 가 지나면 `_Rollback` 이다(B2). 기다리는 동안 워커가 멈추는 중이면
        `_Stopped` — 단계를 적어 두었으니 다음에 같은 단계에서 이어 간다.

        호출은 자기 스레드에서 돌고 그 안의 모든 바깥 호출(`schtasks` · `systemctl` · PowerShell)은
        하드 시간 제한이 있어 스레드는 반드시 끝난다. 시간이 끊으면 취소 표시를 세워 다음 바깥
        호출을 시작하지 않게 하고, 되돌림이 그 스레드가 끝나기를 **끝까지** 기다린 뒤에야 파일 ·
        기록에 손댄다(`_settle_services`, X1)."""
        from remote_ci_monitor import install

        box: dict[str, Any] = {}
        cancel = threading.Event()
        self._svc_cancel = cancel

        def body() -> None:
            if cancel.is_set():  # 시간이 끊은 세대는 시작하지도 않는다(R10)
                return
            try:
                with install.cancellable(cancel.is_set):
                    box["value"] = call()
            except BaseException as e:  # noqa: BLE001 — 부르는 쪽에서 다시 던진다
                box["error"] = e

        thread = threading.Thread(target=body, name="rcm-handover-services", daemon=True)
        self._svc_thread = thread
        thread.start()
        deadline = self.deps.mono_fn() + SERVICES_SECONDS
        while True:
            thread.join(0.01)
            if not thread.is_alive():
                break
            if self.deps.mono_fn() >= deadline:  # mutcheck: win-services-step-unbounded
                cancel.set()
                self._log(f"handover {self.hid}: the service step did not finish in time")
                raise _Rollback(CODE_NOT_PENDING)
            if self.deps.wait(1.0):
                cancel.set()
                raise _Stopped
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def _settle_services(self) -> None:
        """되돌림의 첫 일: 서비스 단계의 스레드가 아직 돌면 **끝날 때까지** 기다린다 — 포기하지
        않는다. 바깥 호출마다 하드 시간 제한이 있어 반드시 끝나고, 취소 표시가 서 있으니 새 호출은
        시작하지 않는다. 끝난 뒤에야 작업을 멈추므로 되돌림 뒤에 몰래 뜨거나 복원된 서버를 멈추는
        일이 없다. 기다리는 동안 워커가 멈추면 `_Stopped` — 기록에 되돌림이 적혀 있어 다음 러너가
        이어 가고, 그동안 이 러너의 잠금은 놓지 않는다(X1)."""
        thread = getattr(self, "_svc_thread", None)
        if thread is None or not thread.is_alive():
            return
        self._svc_cancel.set()
        while thread.is_alive():  # mutcheck: win-rollback-does-not-wait-for-the-call
            thread.join(0.01)
            if not thread.is_alive():
                return
            if self.deps.wait(1.0):
                raise _Stopped

    def _services_alive(self) -> bool:
        thread = getattr(self, "_svc_thread", None)
        return thread is not None and thread.is_alive()

    def _do_services(self) -> None:
        from remote_ci_monitor import install

        manager = self.deps.manager()
        label = self._server_label()
        if manager is None:
            self._log(f"handover {self.hid}: no service manager on this computer")
            raise _Rollback(CODE_NOT_PENDING)
        if self._windows():
            self._do_services_windows(label)
            return
        if self.state.get("retired_main") is not None:
            self.state["retired_service_removed"] = True  # 되돌릴 때 다시 올릴 표시 — 지우기 전에
            self._save()
            try:  # 은퇴 모드로 도는 옛 서버를 먼저 내리고 그 포트를 그대로 쓴다(HO159)
                install.remove_service(label, manager=manager)
            except Exception as e:  # noqa: BLE001
                self._log(f"handover {self.hid}: could not remove the retired server — {e}")
        staged = self._stage_server_service(manager)
        try:
            self._bounded(lambda: install.register_service(staged, label=label, manager=manager))
        except _Rollback:
            raise
        except _Stopped:
            raise
        except Exception as e:  # noqa: BLE001
            self._log(f"handover {self.hid}: could not start the server service — {e}")
            raise _Rollback(CODE_NOT_PENDING) from e
        fsops.rmtree(self._staging(), ignore_errors=True)
        self._set_step(STEP_WAIT_PENDING)

    def _do_services_windows(self, label: str) -> None:
        """Windows: 승인을 받지 않는다 — 설치가 미리 등록한 작업을 놓은 설정으로 띄운다(D1). 작업을
        등록하지도 지우지도 않는다. 은퇴 모드로 돌던 옛 서버도 같은 작업이라 멈췄다 다시 뜬다.
        작업 조회 · 규칙 재확인 · 띄우기 모두 시간으로 묶은 스레드에서 돈다(X1)."""
        config = self.config_dir / "server.toml"
        try:
            why = self._bounded(lambda: self.deps.task_problem(label, "serve", config))
        except (_Rollback, _Stopped):
            raise
        except Exception as e:  # noqa: BLE001
            self._log(f"handover {self.hid}: the prepared task cannot be read now — {e}")
            raise _Rollback(CODE_NOT_PENDING) from e
        if why is not None:  # 점검 뒤에 준비가 사라졌다 — 승인으로 물러서지 않고 되돌린다
            self._log(f"handover {self.hid}: the prepared task is not usable now — {why}")
            raise _Rollback(CODE_NOT_PENDING)
        try:  # 점검 뒤에 규칙이 사라졌을 수 있다 — 그 포트로 띄우지 않는다(R6)
            ports = self._bounded(lambda: self.deps.prepared_ports())
        except (_Rollback, _Stopped):
            raise
        except OSError as e:
            self._log(f"handover {self.hid}: the firewall rules cannot be read now — {e}")
            raise _Rollback(CODE_NOT_PENDING) from e
        unprepared_port = int(self.state["port"]) not in ports
        if unprepared_port:  # mutcheck: win-services-step-skips-the-port-recheck
            self._log(f"handover {self.hid}: port {self.state['port']} has no prepared rule now")
            raise _Rollback(CODE_NOT_PENDING)
        if self.state.get("retired_main") is not None:
            self.state["retired_service_removed"] = True  # 되돌릴 때 은퇴 모드로 다시 띄울 표시
        self.state["task_touched"] = True  # 이 교체가 이 작업을 건드렸다 — 되돌릴 때 멈춘다(B1)
        self._save()
        try:
            self._bounded(lambda: self.deps.start_task(label, "serve", config))
        except (_Rollback, _Stopped):
            raise
        except Exception as e:  # noqa: BLE001
            self._log(f"handover {self.hid}: could not start the prepared task — {e}")
            raise _Rollback(CODE_NOT_PENDING) from e
        fsops.rmtree(self._staging(), ignore_errors=True)
        self._set_step(STEP_WAIT_PENDING)

    def _do_wait_pending(self) -> None:
        deadline = self.deps.mono_fn() + PENDING_SECONDS
        url = str(self.state["to_url"])
        while True:
            doc = self.deps.health(url)
            handover = doc.get("handover") if isinstance(doc, dict) else None
            if (
                isinstance(handover, dict)
                and handover.get("state") == "pending"
                and handover.get("id") == self.hid
            ):
                break
            # mutcheck: m9-wait-pending-forever
            if self.deps.mono_fn() >= deadline:
                raise _Rollback(CODE_NOT_PENDING)
            self._sleep(1.0)
        self._set_step(STEP_COMMIT)

    # ── 확인 ────────────────────────────────────────────────────────────────

    def _do_commit(self) -> None:
        data = self.server_data_dir
        if (read_json_file(data / IN_FILE) or {}).get("retired_proof"):
            return
        if not (data / IN_FILE).exists():
            self._commit_without_marker()
            return
        hid = self.hid
        to_url = str(self.state["to_url"])
        # 보낸다는 사실을 보내기 **전에** 남긴다 — 못 남겼으면(`None` 이거나 예외) 보내지 않는다.
        # 보낸 뒤의 지역 오류가 되돌림이 되지 않게 메모리에도 같은 경계를 둔다(C3)
        marked = update_in_file(
            data, confirm_sent=True, old_main_last_seen=self.state.get("a_last_seen")
        )
        unrecorded = marked is None or marked.get("confirm_sent") is not True
        if unrecorded:  # mutcheck: win-confirm-sent-unrecorded
            raise OSError("cannot record that the confirm is about to be sent")
        self._confirm_boundary = True
        self.deps.stage("confirm_marked")
        proof = ch.confirm_proof((data / "pair.key").read_bytes(), hid, to_url)
        said = -UNREACHABLE_LOG_SECONDS
        silent_since: float | None = None  # 답이 없거나 5xx 인 채로 흐른 시간의 시작
        unverified_since: float | None = None  # 증명 없는 거절을 처음 받은 때
        while True:
            try:
                answer = self.client.handover_confirm({"id": hid, "proof": proof})
            except ClientError as e:
                now = self.deps.mono_fn()
                # mutcheck: m9-commit-5xx-rolls-back
                if e.status == 0 or e.status >= 500:
                    if e.status:
                        self._ok()
                    if silent_since is None:
                        silent_since = now
                    # mutcheck: m9-commit-retries-for-ever
                    if now - silent_since >= CONFIRM_GIVE_UP_SECONDS:
                        self._leave_run(f"no answer for {int(now - silent_since)} s")
                        return
                    self._sleep(RETRY_SECONDS)
                    continue
                self._ok()
                silent_since = None
                code = (e.body or {}).get("code")
                if e.status == 409 and code == ch.CODE_NO_HANDOVER:
                    raise _Rollback(ch.CODE_NO_HANDOVER) from e
                # mutcheck: m9-runner-unreachable-rolls-back
                if e.status == 409 and code == "handover_target_unreachable":
                    if now - said >= UNREACHABLE_LOG_SECONDS:
                        said = now
                        self._log(
                            f"the old coordinator cannot reach this machine at {to_url} — waiting "
                            "(a firewall may block incoming connections)"
                        )
                    self._sleep(RETRY_SECONDS)
                    continue
                if e.status == 409 and code == "handover_not_prepared":
                    # 은퇴를 확정하기 전의 확실한 거절이다(A 가 이 교체를 접었다) — 그러나 짝지은
                    # 거절 인증(`reject_verified`)이 있어야 믿는다. 증명이 없으면 다른 모호한 답처럼
                    # 기다리며 다시 묻는다(C2)
                    if e.reject_verified is True:  # mutcheck: win-late-refusal-unverified-trusted
                        self._log(
                            f"handover {hid}: the old coordinator cannot retire — {e.message}"
                        )
                        raise _Rollback(CODE_OLD_NOT_PREPARED) from e
                    self._log(
                        f"handover {hid}: a refusal that cannot be verified — asking again, "
                        "nothing is rolled back"
                    )
                    if unverified_since is None:
                        unverified_since = now
                    if now - unverified_since >= CONFIRM_GIVE_UP_SECONDS:
                        self._leave_run("an unverified refusal for as long as the grace period")
                        return
                    self._sleep(RETRY_SECONDS)
                    continue
                # 확인을 보낸 뒤라 A 는 은퇴했을 수 있다 — 되돌리면 어느 쪽도 못 선다
                # mutcheck: m9-commit-refusal-rolls-back
                self._leave_run(f"the old coordinator answered {e.status} ({code or e.message})")
                return
            self._ok()
            break
        self.deps.stage("confirm_answered")
        self._write_proof(str(answer.get("retired_proof") or ""))
        self._drop_stale_revert()

    def _commit_without_marker(self) -> None:
        """이어 하는 확인 단계인데 받은 표식(`handover-in.json`)이 없다 — 서버가 떠서 거둔 것일 수
        있고, 그러면 은퇴는 이미 확정됐다. 아직 되돌릴 일이 아니다: 증명을 받았다고 이 기록에 적혀
        있으면 끝난 교체로 보고 그대로 마친다. 모르면 되돌리지도 확인을 다시 보내지도 않고 기록을
        남긴 채 멈춘다(M-a)."""
        # mutcheck: win-resumed-commit-trusts-no-evidence
        if self.state.get("proof_written") is True:
            self._log(
                f"handover {self.hid}: the incoming marker is gone and the proof was recorded — "
                "the new server took over; nothing is rolled back"
            )
            return
        # mutcheck: win-resumed-commit-skips-done-record
        if self._new_server_finished():
            self._log(
                f"handover {self.hid}: the incoming marker is gone and the new server recorded "
                "this handover as done — nothing is rolled back"
            )
            return
        self._log(
            f"handover {self.hid}: the incoming marker is gone and nothing here shows the "
            "handover finished — nothing is rolled back and nothing is sent; keeping the run file"
        )
        raise _Stopped

    def _new_server_finished(self) -> bool:
        """새 서버가 이 교체를 끝냈다고 DB 에 적었나(live ② 의 `handover_done`) — 증명을 받았다는
        기록을 못 남기고 죽었어도 그 기록이 남는다(G4). 읽지 못하거나 다른 교체의 것이면 아니다."""
        db = self.server_data_dir / "rcm.sqlite3"
        try:
            # 파일을 보는 일도 이 안에서 한다 — 못 읽으면 모르는 것이다(K3)
            # mutcheck: win-unreadable-db-rolls-a-finished-handover-back
            if not db.is_file():
                return False
            conn = sqlite3.connect(str(db), timeout=2)
            try:
                conn.execute("PRAGMA query_only=1")
                row = conn.execute(
                    "SELECT value FROM server_state WHERE key=?", (ch.KEY_HANDOVER_DONE,)
                ).fetchone()
            finally:
                conn.close()
            doc = json.loads(row[0]) if row else None
        except (sqlite3.Error, OSError, ValueError, TypeError):
            return False
        return isinstance(doc, dict) and doc.get("id") == self.hid

    def _drop_stale_revert(self) -> None:
        """Windows 의 옛 메인이 다시 메인이 됐다 — 지금 쓰는 방화벽 규칙을 걷으라는 은퇴의
        표시를 거둔다. 되돌린 것이 아니므로 `record_reverted` 는 부르지 않는다(R14). live 가 되는 길
        (`handover_go_live`)도 같은 일을 하므로 이 줄이 못 돌아도 어느 길로든 거둔다(D3r)."""
        if not (self._windows() and self.state.get("retired_main") is not None):
            return
        drop_stale_revert(lambda line: self._log(f"handover {self.hid}: {line}"))

    def _write_proof(self, proof: str) -> None:
        """A 가 증명을 돌려줬다 — 은퇴가 확정됐다. 이 파일을 못 써도 되돌리지 않는다(되돌리면 A 는
        은퇴한 채 B 의 DB 만 치워진다). 같은 답으로 `CONFIRM_GIVE_UP_SECONDS` 까지 다시 써 보고,
        그래도 안 되면 실행 파일을 남기고 멈춘다 — 다음 러너가 같은 확인 길로 A 에게 증명을 다시
        받는다(R9)."""
        data = self.server_data_dir
        failing_since: float | None = None
        while True:
            try:
                done = update_in_file(
                    data, retired_proof=proof, old_main_last_seen=self.state.get("a_last_seen")
                )
                if done is None or done.get("retired_proof") != proof:
                    # 읽지 못해 쓰지 못했다(예외가 없다) — 증명을 남기지 못한 것이다(C3)
                    raise OSError("the proof could not be recorded")
                self.state["proof_written"] = True  # 표식이 거둬진 뒤 이어 해도 끝난 교체임을 안다
                with contextlib.suppress(OSError):
                    self._save()
                return
            except OSError as e:
                now = self.deps.mono_fn()
                if failing_since is None:
                    failing_since = now
                    self._log(
                        f"handover {self.hid}: cannot write the retirement proof here "
                        f"({e.strerror or e}) — the old coordinator retired, so nothing is "
                        "rolled back; trying again"
                    )
                if now - failing_since >= CONFIRM_GIVE_UP_SECONDS:
                    self._log(
                        f"handover {self.hid}: still cannot write it — the run file stays, the "
                        "next run asks the old coordinator for the proof again"
                    )
                    raise _Stopped from e  # mutcheck: m9-proof-write-rolls-back
                self._sleep(RETRY_SECONDS)

    def _leave_run(self, why: str) -> None:
        """확인에 증명을 못 받았다. 되돌리지 않고 상태 파일을 남겨 서버가 정하게 한다."""
        self._log(
            f"handover {self.hid}: {why} after the confirm was sent — keeps the run file and "
            "leaves it to the new server to decide"
        )
        update_in_file(self.server_data_dir, old_main_last_seen=self.state.get("a_last_seen"))

    def keep_fresh(self) -> None:
        """확인을 마친 뒤 — B 의 서버가 파일을 지울 때까지 A 를 본 시각을 파일에 적는다."""
        data = self.server_data_dir
        last: Any = None
        while (data / IN_FILE).exists():
            seen = self.state.get("a_last_seen")
            if seen != last:
                last = seen
                update_in_file(data, old_main_last_seen=seen)
            if self.deps.wait(RETRY_SECONDS):
                return
        fsops.unlink(self._run_path, missing_ok=True)

    # ── 되돌림(§4.5 9) ──────────────────────────────────────────────────────

    def _drop_ours(self, data: Path) -> None:
        """이 교체가 `data` 안에 둔 것 — 받는 중인 임시 폴더와 이 교체의 `handover-in.json` — 만
        지운다. 다른 교체의 파일이면 건드리지 않는다."""
        fsops.rmtree(self._staging(), ignore_errors=True)
        doc = read_json_file(data / IN_FILE)
        if doc is not None and doc.get("id") == self.hid:
            fsops.unlink((data / IN_FILE), missing_ok=True)
        with contextlib.suppress(OSError):
            data.rmdir()  # 비었을 때만 지워진다

    def _rb_done(self, step: str) -> bool:
        return step in (self.state.get("rb_done") or [])

    def _rb_mark(self, step: str) -> None:
        """되돌림의 한 걸음을 마쳤다고 곧바로 기록에 적는다 — 이어 하기가 끝난 걸음을 다시 하지
        않는다(X2). 적지 못하면 `OSError` — 다음 이어 하기는 증거로 다시 가려낸다."""
        done = self.state.setdefault("rb_done", [])
        if step not in done:
            done.append(step)
            self._save()

    def _incoming(self, data: Path) -> bool:
        """`data` 가 이 교체가 놓은 폴더인가 — `handover-in.json` 이 이 교체의 것이거나 받는 임시
        폴더가 들어 있다. 되돌림이 이미 돌려놓은 옛 폴더를 다시 치우지 않게 하는 증거다(X2)."""
        doc = read_json_file(data / IN_FILE)
        if doc is not None and doc.get("id") == self.hid:
            return True
        return (data / f"{STAGING_PREFIX}{self.hid}").exists()

    def _restore_local(self, stopped: bool) -> bool:
        """이 교체가 놓은 것을 치우고 옛 것을 돌려놓는다 — 걸음마다 기록하고 이어 해도 같다(X2).
        먼저 받은 `server.toml` 을 쓰이지 않게 하고(X3) 서버가 멈췄다고 **읽은** 뒤에야 DB 를
        옮긴다. 끝났으면 True, 서버가 멈췄는지 확인하지 못해 DB 를 그대로 두었으면 False."""
        hid = self.hid
        data = self.server_data_dir
        before = data.with_name(data.name + f".before-{hid}")
        # ① 받은 설정부터 쓰이지 않게 한다 — DB 를 쓸 수 없게 하기 전에 그 설정으로 뜨는 길을 닫는다
        if not self._rb_done("placed"):
            mine = self.config_dir / f"handover-failed-{hid}"
            for name in self.state.get("placed") or []:
                p = Path(name)
                if p.exists():
                    _move(p, _unique(mine / p.relative_to(self.config_dir)))
            self._rb_mark("placed")
        if not stopped:  # mutcheck: win-rollback-moves-data-of-a-running-server
            self._log(
                f"handover {hid}: the server was not seen stopped — its data stays where it is"
            )
            return False
        # ② 새로 놓은 폴더를 치운다 — 이 교체의 것이라는 증거가 있을 때만(이미 돌려놓은 옛 폴더가
        # 아니다)
        # mutcheck: win-rollback-replays-the-data-step
        if not self._rb_done("data"):
            moved_aside = before.exists()
            # mutcheck: m9-rollback-before-aside-moves-data
            if 2 in self.state["place_done"] or moved_aside:
                # mutcheck: win-rollback-moves-data-without-the-evidence
                if data.exists() and (moved_aside or self._incoming(data)):
                    fsops.replace(data, _unique(data.with_name(data.name + f".failed-{hid}")))
            elif data.exists():
                # ② 앞이다. 폴더는 아직 옛 서버의 것일 수 있어 우리 것만 지우고 옮기지 않는다
                self._drop_ours(data)
            self._rb_mark("data")
        # ③ 옮겨 둔 옛 폴더를 제자리로
        if not self._rb_done("before"):
            if before.exists() and not data.exists():
                fsops.replace(before, data)
            elif before.exists():
                # 제자리에 뜻밖의 폴더가 있다 — 옛 폴더가 돌아오지 못했으니 이 걸음을 마친 것으로
                # 적지도 설정을 돌리지도 않고 복구를 남긴다(H2)
                self._log(
                    f"handover {hid}: the original data folder is still at {before} and "
                    f"{data} already exists — move one of them away by hand; the next worker "
                    "start retries"
                )
                return False  # mutcheck: win-before-step-done-with-the-original-aside
            self._drop_ours(data)  # 옮겨 둔 폴더 안에 있던 이 교체의 파일
            self._rb_mark("before")
        # ④ 옛 설정은 데이터가 돌아온 **뒤에** — 그 전에 설정이 먼저 서면 빈 폴더에 새 DB 를 만든다
        if not self._rb_done("config"):
            replaced = self.config_dir / f"handover-replaced-{hid}" / "server.toml"
            if replaced.is_file():
                _move(replaced, self.config_dir / "server.toml")
            self._rb_mark("config")
        return True

    def _rollback_services_down(self, manager: str | None) -> bool:
        """① 이 교체가 올린 서버를 내린다. POSIX 는 서비스를 지우고, Windows 는 미리 등록된 작업을
        멈추기만 한다 — 있던 작업을 지우지 않는다(B1). 멈췄다고 **읽었으면** True, 못 읽었거나 같은
        이름의 다른 작업이라 멈추지 못했으면 False — 그러면 데이터를 옮기지 않는다(X3)."""
        from remote_ci_monitor import install

        if STEPS.index(self.state["step"]) < STEPS.index(STEP_SERVICES) or self._rb_done("down"):
            return True
        self._settle_services()
        if self._windows():
            if self.state.get("task_touched"):  # mutcheck: win-rollback-deletes-prepared-task
                try:
                    self.deps.end_task(self._server_label(), self.config_dir / "server.toml")
                except Exception as e:  # noqa: BLE001 — 멈췄다고 읽지 못했다
                    self._log(
                        f"handover {self.hid}: could not confirm the server task stopped — {e}"
                    )
                    return False
        elif manager is not None:
            with contextlib.suppress(Exception):
                install.remove_service(self._server_label(), manager=manager)
        with contextlib.suppress(OSError):
            self._rb_mark("down")
        return True

    def _rollback_retired_back(self, manager: str | None, restored: bool) -> bool:
        """④ 은퇴 모드로 돌던 서버를 다시 올린다(R19). 올릴 필요가 없었거나 올렸으면 True, 올리지
        못했으면 False — 되돌림 기록을 남겨 다음 러너가 다시 해 본다."""
        from remote_ci_monitor import install

        if self._rb_done("retired"):
            return True
        # mutcheck: m9-retired-service-not-restored
        if not (
            manager is not None
            and self.state.get("retired_service_removed")
            # mutcheck: m9-retired-service-back-after-failed-restore
            and restored
            # mutcheck: m9-retired-service-needs-the-marker
            and (self.server_data_dir / MARKER_FILE).is_file()
        ):
            return True
        try:
            if self._windows():  # 같은 작업을 옛 설정으로 다시 띄운다
                self.deps.start_task(self._server_label(), "serve", self.config_dir / "server.toml")
            else:
                staged = self._stage_server_service(manager)
                install.register_service(staged, label=self._server_label(), manager=manager)
        except Exception as e:  # noqa: BLE001
            self._log(f"handover {self.hid}: could not put the retired server back — {e}")
            return False
        with contextlib.suppress(OSError):
            self._rb_mark("retired")
        return True

    def _rollback(self, code: str) -> None:
        """① 서버 서비스 ② 받은 설정 · data_dir ③ 옮겨 둔 것 ④ 옛 서버 ⑤ A 에 알림 ⑥ 상태 파일
        ⑦ 평소 워커. 걸음마다 기록하므로 어디서 죽어도 이어 한다. 서버를 멈췄다고 읽지 못했거나
        옛 서버를 못 올렸으면 기록을 남기고 남은 것을 말한 뒤 워커는 평소로 돌아간다(S6)."""
        hid = self.hid
        self._log(f"handover {hid}: rolling back ({code})")
        # 되돌림이 끝나기 전에 죽어도 다음 러너가 이어서 끝낼 수 있게 먼저 적는다(R11)
        self.state["rolling_back"] = code
        with contextlib.suppress(OSError):
            self._save()
        manager = self.deps.manager()
        stopped = self._rollback_services_down(manager)
        restored = False
        try:
            restored = self._restore_local(stopped)
        except OSError as e:  # 못 옮겨도 A 에는 알린다 — A 가 봉인된 채 남지 않게
            self._log(f"handover {hid}: could not restore everything here — {e}")
        back = self._rollback_retired_back(manager, restored)
        try:
            self.client.handover_abort({"id": hid, "code": code})
        except ClientError as e:
            if e.status:
                self._log(f"handover {hid}: the old coordinator answered {e.status} to the abort")
        if not (restored and back):  # mutcheck: win-rollback-drops-the-record-unrestored
            # 되돌리지 못한 것이 남았다 — 기록을 지우지 않는다. 다음 러너가 이어서 한다(R11)
            pending = []
            if not stopped:
                pending.append("the server was not seen stopped")
            if restored and not back:
                pending.append("the retired server is not back up")
            if stopped and not restored:
                pending.append("a local restore step failed")
            self._log(
                f"handover {hid}: not everything is restored ({'; '.join(pending)}) — keeping "
                "the run file; the next worker start retries"
            )
            if self._finishing:  # 워커는 평소로 돌아간다 — 남은 것은 다음 시작이 이어 한다(S6)
                self.deps.restart()
            return
        fsops.unlink(self._run_path, missing_ok=True)
        if self._finishing:
            self.deps.restart()


# ── 옛 메인의 정리(§4.6 ⑦) ───────────────────────────────────────────────────


def _server_section(path: Any) -> dict[str, Any]:
    try:
        doc = tomllib.loads(Path(str(path)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    server = doc.get("server")
    return server if isinstance(server, dict) else {}


def clean_retired_server(path: Path, log: Callable[[str], None] | None = None) -> bool:
    """A 의 워커가 B 에 짝지은 등록을 성공한 뒤 옛 서버의 비밀과 옮긴 파일을 지운다(§4.6 ⑦).

    지우기 전에 옛 서버의 `handed-over.json` 에 `became_sub_at` 이 있는지 보고 없으면 먼저 더한다 —
    더하지 못하면 아무것도 지우지 않는다(HO188). 지우면 `done: true` 로 고친다."""
    say = log or (lambda msg: None)
    doc = read_json_file(Path(path))
    if doc is None or doc.get("v") != 1 or doc.get("done") is True:
        return False
    data = Path(str(doc.get("server_data_dir") or ""))
    marker = read_marker(data) if str(data) else None
    if marker is None:
        say("retired server cleanup: handed-over.json is missing — nothing was removed")
        return False
    ensure_revert_mark(data, say)  # 앞서 못 쓴 「되돌릴 것이 있다」 표시를 마지막으로 다시 써 본다
    # mutcheck: m9-cleanup-skips-sub-mark
    if not marker.get("became_sub_at"):
        try:
            update_marker(data, became_sub_at=iso(datetime.now().astimezone()))
        except OSError as e:
            say(f"retired server cleanup: cannot mark the sub step done ({e}) — nothing removed")
            return False
    server = _server_section(doc.get("server_config")) if doc.get("server_config") else {}
    shelf = server.get("shelf_dir")
    binaries = server.get("worker_binaries_dir")
    shelf_dir = Path(str(shelf)).expanduser() if shelf else None
    bin_dir = Path(str(binaries)).expanduser() if binaries else None
    index = plain_file_index(data, shelf_dir=shelf_dir, worker_binaries_dir=bin_dir)
    # mutcheck: m9-old-main-keeps-secrets
    for name in ("pair.key", "ssh", "handover"):
        target = data / name
        if target.is_dir():
            fsops.rmtree(target, ignore_errors=True)
        else:
            fsops.unlink(target, missing_ok=True)
    for db in data.glob("rcm.sqlite3*"):
        fsops.unlink(db, missing_ok=True)
    for full in index.values():
        if full.is_relative_to(data):  # data_dir 밖의 폴더는 아래의 표식 규칙을 따른다
            fsops.unlink(full, missing_ok=True)
    for top in ("jobs", "blobs", "artifacts", "shelf", "worker-binaries"):
        fsops.rmtree(data / top, ignore_errors=True)
    for outside in (shelf_dir, bin_dir):
        if outside is not None and (outside / ".rcm-shelf").exists():
            fsops.rmtree(outside, ignore_errors=True)
    secrets_dir = doc.get("secrets_dir")
    if secrets_dir:
        fsops.rmtree(Path(str(secrets_dir)), ignore_errors=True)
    doc["done"] = True
    write_json_private(Path(path), doc)
    say("retired server cleanup: the old coordinator's secrets and copied files were removed")
    return True


# ── 뒷길 CLI `rcm become-coordinator`(§4.5 12) ─────────────────────────────────

CLI_POLL_SECONDS = 2.0
CLI_PREFLIGHT_SECONDS = 60.0
NOT_RUNNING = "the worker on this machine is not running — start it first"


def _stdout(text: str) -> None:
    print(text, flush=True)


def _stderr(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _yes(answer: str) -> bool:
    return answer.strip().lower() in ("y", "yes")


def confirmation_problem(args: Any, tty: bool) -> str | None:
    """터미널도 `--yes` 도 없으면 묻지 못한다 — 설정을 읽거나 네트워크에 닿기 전에 막는다."""
    if not getattr(args, "cancel", False) and not getattr(args, "yes", False) and not tty:
        return "rcm: this asks for a confirmation — run it in a terminal or add --yes"
    return None


def run_cli(
    args: Any,
    *,
    server: str,
    worker_token: str = "",
    out: Callable[[str], None] | None = None,
    err: Callable[[str], None] | None = None,
    environ: dict[str, str] | None = None,
    is_tty: bool | None = None,
    getpass_fn: Callable[[str], str] | None = None,
    ask: Callable[[str], str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    make_client: Callable[[str, str], Any] | None = None,
) -> int:
    """B 에서 치는 뒷길. 같은 API 를 부르고 지켜볼 뿐이다 — 실행은 늘 워커 안의 러너가 한다.

    종료: 0 live · 1 거절 · 취소 · 되돌림 · 닿지 않음 · 2 사용법 · 3 모름 · 130 Ctrl-C."""
    import getpass as getpass_mod

    from remote_ci_monitor.client import Client

    say = out or _stdout
    warn = err or _stderr
    env = os.environ if environ is None else environ
    tty = sys.stdin.isatty() if is_tty is None else is_tty
    mk = make_client or (lambda url, token: Client(url, token))
    prompt = ask or input
    cancel = bool(getattr(args, "cancel", False))
    gone = bool(getattr(args, "old_main_gone", False))
    assume_yes = bool(getattr(args, "yes", False))
    if cancel and gone:
        warn("rcm: --cancel and --old-main-gone cannot be used together")
        return 2
    problem = confirmation_problem(args, tty)
    if problem:
        warn(problem)
        return 2
    token = env.get("RCM_TOKEN") or ""
    if not token:
        if not tty:
            warn("rcm: an admin token is needed — set RCM_TOKEN")
            return 2
        token = (getpass_fn or getpass_mod.getpass)("admin token: ")
    admin = mk(server, token)
    try:
        if cancel:
            admin.handover_cancel()
            say("the handover was cancelled")
            return 0
        if gone:
            return _old_main_gone(admin, say, warn, prompt, assume_yes)
        return _watch(
            admin,
            mk(server, worker_token),
            say=say,
            warn=warn,
            prompt=prompt,
            assume_yes=assume_yes,
            sleep=sleep,
            server=server,
        )
    except ClientError as e:
        if e.status == 0:
            warn(f"rcm: cannot reach {server}: {e.message}")
        else:
            warn(f"rcm: {e.message}")
        return 1


def _old_main_gone(
    admin: Any, say: Callable[[str], None], warn: Callable[[str], None], prompt: Any, yes: bool
) -> int:
    doc = admin.handover_get().get("handover") or {}
    if doc.get("state") != ch.PENDING or not doc.get("id"):
        warn("rcm: this server is not waiting to take over from an old coordinator")
        return 1
    say(
        "This starts this machine as the coordinator without the old one. Start it only if the "
        "old coordinator is gone for good — if it comes back there will be two."
    )
    if not yes and not _yes(prompt("start without the old coordinator? [y/N] ")):
        say("nothing was changed")
        return 1
    admin.handover_live(str(doc["id"]))
    say("this machine is the coordinator now")
    return 0


def _missing_lines(item: dict[str, Any]) -> list[str]:
    """거절의 `missing` 한 항목 — 까닭(`name`)과 돌릴 명령(`path`)을 둘 다 적는다(R13)."""
    name, path = item.get("name"), item.get("path")
    if item.get("kind") == "preparation" and name and path:
        return [f"missing on this machine: {name}", f"to fix it, run: {path}"]
    return [f"missing on this machine: {name or path}"]


def _preflight_lines(pre: dict[str, Any]) -> list[str]:
    lines = [f"ready: {'yes' if pre.get('ready') else 'no'}"]
    if pre.get("code"):
        lines.append(f"refused: {pre['code']}")
    for item in pre.get("missing") or []:
        lines.extend(_missing_lines(item))
    if pre.get("to_url"):
        lines.append(f"new address: {pre['to_url']}")
    return lines


def _watch(
    admin: Any,
    worker: Any,
    *,
    say: Callable[[str], None],
    warn: Callable[[str], None],
    prompt: Callable[[str], str],
    assume_yes: bool,
    sleep: Callable[[float], None],
    server: str,
) -> int:
    name = str(worker.whoami().get("name") or "")
    offered = (admin.handover_offer(name).get("handover")) or {}
    hid = str(offered.get("id") or "")
    try:
        waited = 0.0
        pre = offered.get("preflight")
        while not isinstance(pre, dict):
            if waited >= CLI_PREFLIGHT_SECONDS:
                warn(f"rcm: {NOT_RUNNING}")
                with contextlib.suppress(ClientError):
                    admin.handover_cancel(hid)
                return 1
            sleep(CLI_POLL_SECONDS)
            waited += CLI_POLL_SECONDS
            doc = admin.handover_get()
            cur = doc.get("handover")
            if cur is None:  # mutcheck: win-cli-ignores-the-refusal-in-last
                # 대상이 거절해 서버가 이 교체를 접었다 — 결과는 `last` 에 있다(R13)
                done = doc.get("last") or {}
                if done.get("id") == hid and done.get("code"):
                    warn(f"rcm: the handover was refused ({done['code']})")
                    for item in done.get("missing") or []:
                        for line in _missing_lines(item):
                            warn(f"rcm: {line}")
                    return 1
            pre = (cur or {}).get("preflight")
        for line in _preflight_lines(pre):
            say(line)
        if pre.get("ready") is not True:
            with contextlib.suppress(ClientError):
                admin.handover_cancel(hid)
            return 1
        question = f"make this machine the coordinator of {server}? [y/N] "
        if not assume_yes and not _yes(prompt(question)):
            say("nothing was changed")
            with contextlib.suppress(ClientError):
                admin.handover_cancel(hid)
            return 1
        admin.handover_start(hid)
        return _follow(admin, hid, say, warn, sleep)
    except KeyboardInterrupt:
        with contextlib.suppress(ClientError):
            admin.handover_cancel(hid)
        warn("rcm: interrupted — the handover was cancelled")
        return 130


def _follow(
    admin: Any,
    hid: str,
    say: Callable[[str], None],
    warn: Callable[[str], None],
    sleep: Callable[[float], None],
) -> int:
    last_line = ""
    sealed = False
    while True:
        try:
            doc = admin.handover_get()
        except ClientError as e:
            if e.status == 503 and (e.body or {}).get("code") == "handed_over":
                say("the old coordinator handed over — the new one starts when its worker joins")
                return 0
            if e.status == 0:
                warn("rcm: the old coordinator stopped answering")
                return 3 if sealed else 1
            raise
        cur = doc.get("handover")
        if cur is None:
            done = doc.get("last") or {}
            if done.get("id") != hid:
                warn("rcm: the handover is gone and its result is unknown")
                return 3
            warn(f"rcm: the handover ended without a move ({done.get('code') or 'cancelled'})")
            return 1
        state = str(cur.get("state"))
        sealed = sealed or state in (ch.SEALED, ch.RETIRED)
        if state == ch.RETIRED:
            say("the old coordinator retired — the new one starts when its worker joins")
            return 0
        line = (
            f"{state}: {cur.get('phase') or '-'} "
            f"{cur.get('done_bytes') or 0}/{cur.get('total_bytes') or 0}"
        )
        if line != last_line:
            say(line)
            last_line = line
        sleep(CLI_POLL_SECONDS)
