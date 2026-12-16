"""Python 앞단이 Rust 워커(`rcmw run`)를 고르고 넘기는 길(M5u 결정 362 · 363 · 388 · 390 · 393).

형태 A(오너 Q5 (a)) 만이다. `rcm worker` 가 지금처럼 `worker.toml` · env · 플래그를 풀고 검사한
뒤 `implementation = "rust"` 면 —

1. 서버를 찾기 전에 Rust 가 모르는 설정을 거절한다(`refuse_unsupported`, `cli._worker_config`
   안 `load_worker_config` 바로 뒤의 한 줄). 빈 `server` · `auto`, `RUST_REFUSED_KEYS` 의 값,
   `https://` 서버 — 처음 걸린 하나만 말하고 종료 2. 그 머신은 Python 워커로 돈다.
2. 따라가기 ① 뒤에 바이너리를 찾고 검사한다(`find_binary`). `rust_binary`(env 가 파일보다 먼저)가
   있으면 그 파일, 없으면 서버가 내주는 `rcmw` 를 캐시에 받은 것이다(`worker_binaries.fetch`,
   PR6). 경로 · 실행 비트 · 아키텍처 · `--version` · sha256 · 크기 · 캐시 폴더 권한이 하나라도
   틀리면 종료 2 와 한 줄이고 Python 으로 물러나지 않는다(결정 362). Python 으로 도는 길은 서버가
   404 `no_worker_binary` 로 답한 때 하나다(Q4 (a), 결정 365).
3. 풀린 설정을 JSON 한 문서로 이름 없는 0600 임시 파일에 쓰고 그 fd 만 상속시켜 같은 PID 로
   `rcmw run --handoff-fd <n> -- <원래 argv>` 를 exec 한다. 토큰은 argv · 디스크 경로에 없다.

세 키 집합(`HANDOFF_KEYS` · `FRONT_KEYS` · `RUST_REFUSED_KEYS`)은 `WorkerConfig` 의 필드를 빈틈
없이 겹침 없이 나눈다 — `tests/test_worker_launch_m5u.py` 가 잠근다. 필드를 더하는 PR 은 셋 중
하나에 넣어야 머지된다(§4.10). Rust 가 아는 넘기기 키는 벡터
`tests/vectors/worker/handoff_keys.json` 이고 Rust 는 모르는 키가 있으면 종료 2 로 끝난다.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import os
import platform
import secrets
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from remote_ci_monitor import (
    __version__,
    follow,
    winapi,
    winproc,
    worker_binaries,
    worker_helper,
)
from remote_ci_monitor.client import (
    MOVE_CHAIN_MAX,
    MOVE_CHAIN_RESET_SECONDS,
    SERVER_MOVED_FILE,
    apply_moved_to_config,
    move_chain_full,
    moved_target,
    redact_userinfo,
    remember_move,
    same_server,
)
from remote_ci_monitor.config import ConfigError, WorkerConfig

#: 풀린 설정 가운데 Rust 에 넘기는 필드(F62). 토큰 · `server_name` 포함
HANDOFF_KEYS = frozenset(
    {
        "server",
        "token",
        "pool",
        "lanes",
        "name",
        "data_dir",
        "grace_seconds",
        "keep_workspace_on_failure",
        "git_fetch_timeout_seconds",
        "server_name",
        "accept_any",
        "tree_cache_max_bytes",  # M11 PR2 — Rust 는 받기만 한다(캐시는 PR4)
        "host",
        "repos",
        "pair_secret",  # M13 PR2 — 짝지은 워커의 비밀. Rust 가 관문을 연다(`Debug` 는 가린다)
    }
)
#: 앞단만 쓰는 필드 — 넘기지도 거절하지도 않는다
FRONT_KEYS = frozenset({"implementation", "rust_binary", "path", "ssh_port", "ssh_authorized_keys"})
#: Rust 가 아직 모르는 필드 — 기본값이 아니면 관문이 거절한다(결정 390). M13 PR2 가 `pair_secret` 을
#: 넘기기 키로 옮겨 지금은 비어 있다. 새 필드가 생기면 여기에 먼저 넣는다
RUST_REFUSED_KEYS: frozenset[str] = frozenset()
#: 넘기기 문서의 설정 밖 키 — 앞단이 잰 Python 버전, `--once`, 따라가기 상태, 다시 실행 방법
#: `helper`(M13 PR3)는 도우미를 띄울 명령(`{argv, tail}`)이고 `configured_server` 는 설정의 글이다 —
#: 찾은 서버면 `auto`. 둘 다 `WorkerConfig` 의 필드가 아니라 앞단이 정해 싣는다
FRONT_STATE_KEYS = (
    "python",
    "once",
    "following",
    "follow_tail",
    "restart",
    "helper",
    "configured_server",
)

#: 앞단이 `--server` · 환경 변수로 한 번 준 주소로 바이너리를 띄울 때 싣는 env(값 `1`). 그 주소는
#: 설정의 글이 아니라 바이너리도 `server-moved.json` 을 읽지도 쓰지도 않는다. 넘기기 문서의 키
#: 목록은 벡터가 잠그므로 문서에 키를 더하지 않고 env 로 알린다(Rust 쪽의 같은 이름은
#: `rust/rcmw/src/worker.rs`)
ONE_TIME_SERVER_ENV = "RCM_WORKER_SERVER_ONE_TIME"
#: `[[repos]]` 한 항목에서 넘기는 키(스토어 `release` 프로파일은 워커가 쓰지 않는다)
REPO_KEYS = ("name", "url", "token_file")
#: `restart` 의 키(결정 393)
RESTART_KEYS = ("argv", "drop_env", "stamp_env")

#: Windows 앞단의 인계 문서에만 들어가는 키(M17 R2, 결정 783) — 벡터의 `windows_keys`
WINDOWS_KEYS = ("session_lock_by_front",)
#: Windows `rcmw` 가 앞단에 알리는 종료 코드(벡터의 `windows_exit_codes`) — 다른 종료 코드와
#: 겹치지 않는다(0 · 1 · 2 · 3 · 125 · NTSTATUS 크래시 코드)
FRONT_EXIT_RESTART = 70
FRONT_EXIT_LEAVING = 71
FRONT_EXIT_LEFT = 72

REFUSED_TAIL = 'is not supported by the Rust worker yet — use implementation = "python"'
#: `rcmw --version` 을 기다리는 시한
VERSION_TIMEOUT_SECONDS = 10.0


class LaunchError(Exception):
    """바이너리를 쓸 수 없다 — 부르는 쪽이 한 줄과 종료 2 로 끝낸다."""


class HandingOver(LaunchError):
    """서버가 교체 중이라(503 `handing_over`) 바이너리를 내주지 않는다 — 기다렸다가 다시 받는다."""


class MovedAway(LaunchError):
    """옛 메인이 새 메인으로 옮겨 갔다고 알렸다(503 `handed_over` + `to_url`)."""

    def __init__(self, to: str):
        super().__init__(f"the coordinator moved to {to}")
        self.to = to


#: 짝지은 설정이 바이너리를 못 받을 때의 물러섬(5 → 60초, §4.2 6)
RETRY_START_SECONDS = 5.0
RETRY_MAX_SECONDS = 60.0


def _worker_exit_type() -> type[Exception]:
    from remote_ci_monitor.remote_worker import WorkerExit

    return WorkerExit


#: 교체 중에 바이너리를 다시 받기까지(기동 요청과 같은 5초)와 그 잠 — 시험이 갈아 끼운다
HANDOVER_WAIT_SECONDS = 5.0
_launch_sleep = time.sleep


def key_set_problems(cls: type = WorkerConfig) -> list[str]:
    """세 집합 밖에 있거나 둘 이상에 든 필드 이름(정렬). 빈 목록이 맞는 상태다."""
    sets = (HANDOFF_KEYS, FRONT_KEYS, RUST_REFUSED_KEYS)
    out = []
    for f in dataclasses.fields(cls):
        if sum(f.name in s for s in sets) != 1:
            out.append(f.name)
    return sorted(out)


def refuse_unsupported(cfg: WorkerConfig) -> None:
    """관문(결정 390). `implementation` 이 `"rust"` 가 아니면 아무것도 하지 않는다.

    이 자리에서 `cfg.server` 는 파일이나 플래그가 준 원래 값(끝의 `/` 만 뗀 것)이다 — 서버
    찾기 갈래보다 앞이라 mDNS 질의 · 부모가 넘긴 `RCM_SERVER` 읽기 · 요청이 0건이다."""
    if getattr(cfg, "implementation", "python") != "rust":  # mutcheck: m5u-paired-config-runs-rust
        return
    # 짝지은 `auto` 는 받는다(M13 PR3) — 앞단이 hello 를 통과한 서버를 찾아 넘긴다. 짝짓지 않은
    # `auto` 는 증명 없이 토큰을 아무 응답자에게 보내게 되므로 지금처럼 거절한다
    if cfg.wants_discovery and not cfg.pair_secret:  # mutcheck: m13-paired-auto-refused
        raise ConfigError(f'server = "{cfg.server}" {REFUSED_TAIL}')
    defaults = WorkerConfig()  # mutcheck: win-rust-worker-refused-again
    for name in sorted(RUST_REFUSED_KEYS):
        if getattr(cfg, name) != getattr(defaults, name):
            raise ConfigError(f"{name} {REFUSED_TAIL}")
    # Rust 워커에는 TLS 가 없다(Q11 (a), 결정 377)
    if cfg.server.strip().lower().startswith("https://"):  # mutcheck: m5u-gate-allows-https
        raise ConfigError(f'server = "{cfg.server}" {REFUSED_TAIL}')


# ── 바이너리 검사 ─────────────────────────────────────────────────────────────

_MACHO_64 = 0xFEEDFACF  # 작은 끝
_MACHO_FAT = 0xCAFEBABE  # 큰 끝
_MACHO_CPU = {0x0100000C: "arm64", 0x01000007: "x86_64"}
_ELF_MACHINE = {183: "arm64", 62: "x86_64"}
_PE_MACHINE = {0xAA64: "arm64", 0x8664: "x86_64"}


def normalize_arch(machine: str) -> str:
    """`platform.machine()` 의 이름을 바이너리 머리의 이름으로(aarch64 → arm64, amd64 → x86_64)."""
    m = machine.lower()
    return {"aarch64": "arm64", "amd64": "x86_64", "x64": "x86_64"}.get(m, m)


def macho_header_for(arch: str) -> bytes:
    """Mach-O 64 비트 실행 파일 머리(시험용)."""
    cpu = {v: k for k, v in _MACHO_CPU.items()}[normalize_arch(arch)]
    return struct.pack("<IIII", _MACHO_64, cpu, 0, 2)


def elf_header_for(arch: str) -> bytes:
    """ELF 64 비트 실행 파일 머리(시험용)."""
    machine = {v: k for k, v in _ELF_MACHINE.items()}[normalize_arch(arch)]
    return b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\0" * 8 + struct.pack("<HH", 2, machine)


def pe_header_for(arch: str) -> bytes:
    """PE(Windows) 실행 파일 머리(시험용): `MZ` · `e_lfanew` · `PE\0\0` · 기계 번호."""
    machine = {v: k for k, v in _PE_MACHINE.items()}[normalize_arch(arch)]
    head = bytearray(0x40)
    head[:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    return bytes(head) + b"PE\0\0" + struct.pack("<H", machine)


def header_for(arch: str) -> bytes:
    """이 플랫폼의 실행 파일 머리(시험용 — 가짜 바이너리를 만든다)."""
    if sys.platform == "darwin":
        return macho_header_for(arch)
    if sys.platform == "win32":
        return pe_header_for(arch)
    return elf_header_for(arch)


def binary_archs(path: Path) -> set[str]:
    """실행 파일 머리가 말하는 아키텍처들. 알아볼 수 없으면 빈 집합."""
    try:
        with path.open("rb") as fh:
            head = fh.read(4096)
    except OSError:
        return set()
    if len(head) >= 8 and struct.unpack_from("<I", head)[0] == _MACHO_64:
        name = _MACHO_CPU.get(struct.unpack_from("<I", head, 4)[0])
        return {name} if name else set()
    if len(head) >= 8 and struct.unpack_from(">I", head)[0] == _MACHO_FAT:
        count = struct.unpack_from(">I", head, 4)[0]
        out = set()
        for i in range(min(count, 32)):
            at = 8 + 20 * i
            if at + 4 > len(head):
                break
            name = _MACHO_CPU.get(struct.unpack_from(">I", head, at)[0])
            if name:
                out.add(name)
        return out
    if len(head) >= 20 and head[:4] == b"\x7fELF":
        name = _ELF_MACHINE.get(struct.unpack_from("<H", head, 18)[0])
        return {name} if name else set()
    pe = _pe_machine(head) if winapi.IS_WINDOWS else None  # POSIX 는 PE 를 받지 않는다
    if pe is not None:
        name = _PE_MACHINE.get(pe)
        return {name} if name else set()
    return set()


def _pe_machine(head: bytes) -> int | None:
    """PE 파일이면 머리의 기계 번호, 아니면 None. `MZ` 와 `e_lfanew` 가 가리키는 `PE` 표지를
    본다."""
    if len(head) < 0x40 or head[:2] != b"MZ":
        return None
    (offset,) = struct.unpack_from("<I", head, 0x3C)
    if offset < 0x40 or offset + 6 > len(head) or head[offset : offset + 4] != b"PE\0\0":
        return None
    return int(struct.unpack_from("<H", head, offset + 4)[0])


def is_pe_file(path: Path) -> bool:
    """Windows 실행 파일(PE)인가."""
    try:
        with path.open("rb") as fh:
            head = fh.read(4096)
    except OSError:
        return False
    return _pe_machine(head) is not None


def binary_version(path: Path) -> str | None:
    """`<rcmw> --version` 의 한 줄. 돌지 않거나 실패하면 None."""
    try:
        done = subprocess.run(
            [str(path), "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=VERSION_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", "replace").strip()


#: `rust_binary` 도 서버의 `rcmw` 도 못 쓸 때의 줄 머리
NEEDS_BINARY = (
    'implementation = "rust" needs rust_binary (or RCM_WORKER_RUST_BINARY) or the rcmw the '
    "server hands out"
)


def stat_state(path: Path) -> tuple[str, str]:
    """`path` 의 상태 — `("file", "")` · `("other", "")`(폴더 등) · `("missing", "")` ·
    `("unreadable", 까닭)`. `Path.exists()` 는 EACCES · EPERM 을 올리므로 쓰지 않는다 — 접근할 수
    없는 폴더 아래의 경로가 트레이스백이 아니라 한 줄이 되게(P6 G2)."""
    try:
        st = path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return ("missing", "")
    except (OSError, ValueError) as e:  # mutcheck: m5u-binary-stat-raises
        return ("unreadable", getattr(e, "strerror", None) or type(e).__name__)
    return ("file" if stat.S_ISREG(st.st_mode) else "other", "")


def check_file(path: Path, label: str, *, machine: str | None = None) -> Path:
    """`path` 를 띄울 수 있나 — 있음 · 읽힘 · 실행 비트 · 아키텍처 · `--version`. 아니면
    `LaunchError`."""
    state, why = stat_state(path)
    if state == "missing":
        raise LaunchError(f"{label} {path} does not exist")
    if state == "unreadable":
        raise LaunchError(f"{label} {path} cannot be read: {why}")
    if state != "file" or not os.access(path, os.X_OK):
        raise LaunchError(f"{label} {path} is not executable")
    here = normalize_arch(machine or worker_binaries.host_arch())
    if winapi.IS_WINDOWS and not is_pe_file(path):  # mutcheck: rcmw-win-pe-header-unchecked
        raise LaunchError(f"{label} {path} is built for another platform, this machine is Windows")
    archs = binary_archs(path)
    if here not in archs:
        built = ", ".join(sorted(archs)) or "an unknown platform"
        raise LaunchError(f"{label} {path} is built for {built}, this machine is {here}")
    got = binary_version(path)
    if got != __version__:
        raise LaunchError(
            f"{label} {path} reports version {got or '(none)'}, this rcm is {__version__}"
        )
    return path


def check_binary(cfg: WorkerConfig, *, machine: str | None = None) -> Path:
    """`rust_binary` 의 경로를 검사해 준다. 없으면 `LaunchError` — 서버의 `rcmw` 는
    `find_binary` 가 받는다. PATH 는 보지 않는다(§4.3)."""
    if not cfg.rust_binary:
        raise LaunchError(f"{NEEDS_BINARY} — the path of the rcmw binary")
    path = Path(cfg.rust_binary).expanduser().absolute()
    return check_file(path, "rust_binary", machine=machine)


def version_refused(served: str, state: Any, tail: str | None) -> str:
    """서버가 다른 버전의 `rcmw` 를 내줄 때의 줄 — 등록의 버전 409 와 같은 문장과 꼬리다
    (`cli._worker_follow_409` 의 따라가지 않는 갈래). 줄이 둘이면 줄바꿈으로 잇는다."""
    msg = f"worker version {__version__}, server {served} — install the same release"
    boot = follow.booted()
    if boot is not None and not boot.get("loaded"):
        # BOOT 가 그 폴더에 `.bad` 를 남겼다 — 치우는 안내를 먼저(cli 의 같은 갈래와 같은 순서)
        path = boot.get(follow.ENV_FOLLOWED_PATH)
        head = f"remove {path} to fetch it again\n" if path else ""
        return f"{head}{msg} · not following: {follow.reason_text('boot_failed')}"
    if tail:
        return f"{msg} · {tail}"
    if state is not None and getattr(state, "warn", None):
        return f"{msg} · not following: {state.warn_text}"
    return msg


def served_target() -> str:
    """서버가 `rcmw` 를 내줄 수 있는 이 머신의 target. 배포 target 이 아니면 `LaunchError` —
    서버에 묻지 않고도 시작이 멈출 것을 안다(Q8 (d) · RW30). doctor 도 같은 판정을 쓴다(P6 G1)."""
    target = worker_binaries.host_target()
    if target not in worker_binaries.SERVED_TARGETS:
        # Q8 (d) · RW30 — 증거가 없는 target 은 목록에 없다. 서버에 묻지 않는다
        published = ", ".join(worker_binaries.SERVED_TARGETS)
        raise LaunchError(
            f"{NEEDS_BINARY} — no rcmw is published for {target or 'this platform'} (only "
            f'{published}); set rust_binary or use implementation = "python"'
        )
    return target


def find_binary(cfg: WorkerConfig, *, state: Any = None, tail: str | None = None) -> Path:
    """띄울 `rcmw`(§4.3). `rust_binary`(env 가 파일보다 먼저)가 있으면 그 파일이고, 없으면 서버가
    내주는 이 버전의 `rcmw` 를 캐시에 받은 것이다(PR6, Q3 (a)). 쓸 수 없으면 `LaunchError`(한
    줄) — Python 으로 물러나지 않는다. 서버가 404 `no_worker_binary` 로 답하면
    `worker_binaries.NoServedBinary` 를 그대로 올린다(Q4 (a) — 부르는 쪽이 Python 워커로 돈다)."""
    if cfg.rust_binary:
        return check_binary(cfg)
    target = served_target()
    try:
        path = worker_binaries.fetch(
            cfg.server, cfg.token or None, target, root=follow.cache_root(), version=__version__
        )
    except worker_binaries.VersionMismatch as e:
        raise LaunchError(version_refused(follow.clean(e.served), state, tail)) from None
    except worker_binaries.FetchError as e:
        if e.status == 503:  # mutcheck: m9-front-end-binary-503-exits
            if e.body.get("code") == "handing_over":
                raise HandingOver(str(e)) from None
            to = moved_target(e.body)
            if to is not None:
                raise MovedAway(to) from None
        if e.retry and cfg.pair_secret:  # mutcheck: rs-paired-fetch-failure-exits-2
            raise  # 짝지은 설정은 물러서며 다시 한다 — `run_rust` · `binary_row` 가 받는다
        raise LaunchError(f"{NEEDS_BINARY} — cannot get it from {cfg.server}: {e}") from None
    return check_file(path, "rcmw", machine=None)


#: `rcm worker --check` 표의 바이너리 행 이름
CHECK_ROW = "rust binary"


class BinaryRow(tuple):
    """`binary_row` 의 행 — 표의 다른 행과 같은 (이름, 통과, 한 줄) 세 칸이고, 통과했으면 `path` 가
    찾은 바이너리다. 구현 행이 그 파일의 경로 · sha256 을 말한다: 서버가 내준 `rcmw` 는 설정에
    경로가 없고 캐시에 있다(P6 G1)."""

    path: Path | None

    def __new__(cls, row: tuple[str, bool, str], path: Path | None = None) -> BinaryRow:
        self = super().__new__(cls, row)
        self.path = path
        return self


def binary_row(cfg: WorkerConfig) -> BinaryRow:
    """`rcm worker --check` 의 바이너리 행 — 시작과 같은 `check_binary` 다(P3 1라운드 #2).

    시작이 종료 2 로 거절할 바이너리는 점검도 지나지 않는다: FAIL 과 그 한 줄. 쓸 수 있으면 ok 와
    경로 · 버전이다. 행 하나만 더하고, 종료 코드는 `--check` 의 규칙(FAIL 이 있으면 1) 그대로다.
    경로 · target · sha256 을 늘어놓는 구현 행은 PR7 의 몫이다."""
    try:
        path = find_binary(cfg)
    except LaunchError as e:
        return BinaryRow((CHECK_ROW, False, " · ".join(str(e).splitlines())))
    except worker_binaries.FetchError as e:
        # 짝지은 설정의 다시 해 볼 실패 — 시작은 물러서며 다시 하지만 점검은 FAIL 한 줄이다
        return BinaryRow(
            (CHECK_ROW, False, f"{NEEDS_BINARY} — cannot get it from {cfg.server}: {e}")
        )
    except worker_binaries.NoServedBinary as e:
        # 시작은 Python 워커로 돈다(Q4 (a)) — 고른 구현이 돌지 않으니 점검에서는 실패로 말한다
        return BinaryRow(
            (
                CHECK_ROW,
                False,
                f"{NEEDS_BINARY} — no rcmw {e.version} for {e.target} on the server, so the start "
                "runs the Python worker",
            )
        )
    return BinaryRow((CHECK_ROW, True, f"{path} · v{__version__}"), path)


# ── 넘기기 ────────────────────────────────────────────────────────────────────


def handoff(
    cfg: WorkerConfig,
    *,
    once: bool,
    following: bool,
    follow_tail: str | None,
    follow_argv: Sequence[str],
    windows: bool | None = None,
) -> dict[str, Any]:
    """넘기기 문서. 키는 `HANDOFF_KEYS` ∪ `FRONT_STATE_KEYS` 와 같다.

    `data_dir` 은 `~` 를 푼 경로다(Rust 는 HOME 을 다시 풀지 않는다). `following` 은 「서버 버전이
    바뀌면 드레인하고 다시 실행하나」(`_worker_follow_policy` 의 첫 값)이고 `follow_tail` 은
    따라가지 않는 이유 꼬리다. `restart` 는 다시 실행할 방법이다(결정 393) — Rust 는 인터프리터
    경로도 `RESTART` 도 모르므로 앞단이 실어 준다."""
    # 메인이 옮겨 갔으면 파일의 `to` 로 시작한다(M9 PR2, §4.2 8) — rcmw 는 그 파일로 `server` 를
    # 정하지 않고 짝짓기도 하지 않으므로 앞단이 시작할 때의 규칙을 적용해 `server` 를 정해 넘긴다.
    # `cmd_worker` 가 이미 적용했으면 같은 결과를 돌려주고 아무것도 다시 하지 않는다
    apply_moved_to_config(cfg, cfg.data_path / SERVER_MOVED_FILE)
    doc: dict[str, Any] = {}
    for name in sorted(HANDOFF_KEYS - {"host", "repos", "data_dir"}):
        doc[name] = getattr(cfg, name)
    doc["data_dir"] = str(cfg.data_path)
    doc["host"] = dataclasses.asdict(cfg.host)
    doc["repos"] = [{k: getattr(r, k) for k in REPO_KEYS} for r in cfg.repos]
    doc["python"] = platform.python_version()
    doc["once"] = bool(once)
    doc["following"] = bool(following)
    doc["follow_tail"] = follow_tail
    doc["restart"] = {
        "argv": [sys.executable, "-P", "-c", follow.RESTART, *follow_argv],
        "drop_env": list(follow.BOOT_ENV),
        "stamp_env": follow.ENV_WORKER_RESTARTED_AT,
    }
    # 도우미를 띄울 명령(§4.6) — `rcmw` 가 `+ [종류, "--", *꼬리]` 를 붙인다. 꼬리는 원래 인자라
    # 토큰도 비밀도 없다(토큰은 플래그로 줄 수 없고 비밀은 설정 파일 · env 에서 다시 읽힌다)
    doc["helper"] = {"argv": worker_helper.helper_argv(), "tail": list(follow_argv)}
    doc["configured_server"] = configured_server_text(cfg)
    if winapi.IS_WINDOWS if windows is None else windows:
        # Windows 는 앞단이 세션 잠금을 쥐고 rcmw 는 그 잠금을 다시 잡지 않는다(결정 783)
        doc["session_lock_by_front"] = True  # mutcheck: rcmw-win-front-omits-lock-key
    return doc


def configured_server_text(cfg: WorkerConfig) -> str:
    """세션 폴더의 주인과 `server-moved.json` 의 `from` 이 되는 설정의 글(§4.7). 찾은 서버(짝지은
    `auto`)면 `auto` 이고 그 밖에는 설정에 적힌 글이다 — 찾거나 옮긴 주소가 아니다. `remote_worker.
    owner_of` 와 같은 규칙이라 두 구현의 주인이 늘 같다."""
    if getattr(cfg, "discovered_server", False):
        return "auto"
    return str(getattr(cfg, "configured_server", None) or cfg.server)


def handoff_fd(doc: Mapping[str, Any]) -> int:
    """문서를 이름 없는 0600 임시 파일에 쓰고 상속되는 fd 를 돌려준다. 파이프는 쓰지 않는다 —
    exec 전에 버퍼를 넘으면 앞단이 막힌다(§4.4)."""
    data = json.dumps(doc, sort_keys=True).encode("utf-8")
    with tempfile.TemporaryFile() as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
        fd = os.dup(fh.fileno())
    os.lseek(fd, 0, os.SEEK_SET)
    os.set_inheritable(fd, True)
    return fd


def exec_rust(
    binary: Path,
    doc: Mapping[str, Any],
    follow_argv: Sequence[str],
    *,
    environ: Mapping[str, str],
    execve: Callable[..., Any] = os.execve,
) -> int | None:
    """같은 PID 로 `rcmw run` 을 exec 한다. 꼬리 `follow_argv` 는 `ps` · `pgrep -f "worker
    --server …"` 에 워커로 보이게 둔다 — Rust 는 읽지 않는다. env 는 앞단의 env 그대로다(드레인
    뒤 다시 뜬 앞단이 `RCM_WORKER_TOKEN` 을 다시 읽는다). 진짜 exec 는 돌아오지 않는다. 실패는
    `OSError` 를 그대로 올리고, 돌아오면(가짜) 넘긴 fd 를 닫는다."""
    if winapi.IS_WINDOWS:
        # Windows 는 제자리에서 바꾸지 않는다 — 이 프로세스가 앞단으로 남아 자식을 띄운다(결정 772)
        return run_front(binary, doc, follow_argv, environ=environ, execve=execve)
    fd = handoff_fd(doc)  # mutcheck: m5u-handoff-token-in-argv
    argv = [str(binary), "run", "--handoff-fd", str(fd), "--", *follow_argv]
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass
    try:
        execve(str(binary), argv, dict(environ))
    finally:
        os.close(fd)


def run_rust(
    args: Any,
    cfg: WorkerConfig,
    *,
    follow_start: Callable[[Any, Any], Any],
    follow_policy: Callable[[Any], tuple[bool, str | None]],
    err: Callable[[str], None],
    worker: Any = None,
    clock: Callable[[], float] = time.time,
) -> int | None:
    """`_run_rust` 를 감싼다 — 짝지은 설정이면 exec 로 넘기지 않고 끝나는 모든 길에서 상태 파일에
    `exited` 를 쓴다(리뷰 4 MED 2). `None`(Python 워커로 계속)은 같은 상태 파일을 이어 쓰므로
    닫지 않는다."""
    if worker is None:
        return _run_rust(
            args,
            cfg,
            follow_start=follow_start,
            follow_policy=follow_policy,
            err=err,
            worker=None,
            clock=clock,
        )
    worker.open_pair_state()
    code: int | None = 1  # 예외로 나가면 1
    try:
        code = _run_rust(
            args,
            cfg,
            follow_start=follow_start,
            follow_policy=follow_policy,
            err=err,
            worker=worker,
            clock=clock,
        )
        return code
    finally:
        if code is not None:  # mutcheck: m13-front-exits-without-exited
            worker.close_pair_state(code)


def _run_rust(
    args: Any,
    cfg: WorkerConfig,
    *,
    follow_start: Callable[[Any, Any], Any],
    follow_policy: Callable[[Any], tuple[bool, str | None]],
    err: Callable[[str], None],
    worker: Any = None,
    clock: Callable[[], float] = time.time,
) -> int | None:
    """`cmd_worker` 의 Rust 갈래 — 따라가기 ① 뒤 바이너리 검사, 넘기기, exec. 돌아오면 종료 코드.

    None 은 「Python 워커로 돈다」이다. 서버가 그 버전의 바이너리가 없다고 404
    `no_worker_binary` 로 답한 때만이다(Q4 (a), 결정 365) — 한 줄을 남긴다. 그 밖의 바이너리
    문제는 종료 2 이고 물러나지 않는다(결정 362)."""
    if worker is not None:
        # 짝지은 설정(M13 PR2, §4.2 5) — 따라가기와 바이너리 받기는 토큰을 싣는다. 서버가
        # 증명한 뒤에만 그 길로 간다. `check_protocol` 이 J2 ~ J13 을 판정하고, 물러서며
        # 기다리고, 검증된 401 이면 종료 0
        if getattr(args, "follow_enabled", False) or not cfg.rust_binary:
            try:
                worker.check_protocol()  # mutcheck: rs-front-end-skips-the-gate
            except _worker_exit_type() as e:
                if e.message:
                    err(e.message)
                return e.code
    state = None
    if getattr(args, "follow_enabled", False):
        try:
            state = follow_start(args, cfg)
        except ConfigError as e:
            err(str(e))
            return 2
    following, tail = follow_policy(state)
    # 설정의 글을 먼저 붙잡는다 — 아래에서 `cfg.server` 를 옮긴 곳으로 바꿔도 넘기기가 그것을
    # 「사람이 고친 server」로 읽어 파일을 지우지 않게(`cmd_worker` 가 이미 했으면 그대로다)
    apply_moved_to_config(cfg, cfg.data_path / SERVER_MOVED_FILE)
    skipped = bool(getattr(cfg, "moved_skipped", False))
    hops = 0
    hopped_at = 0.0
    said = False
    said_chain = False
    retry_wait = RETRY_START_SECONDS
    said_self = False
    moved_path = cfg.data_path / SERVER_MOVED_FILE
    while True:
        try:
            binary = find_binary(cfg, state=state, tail=tail)
            break
        except worker_binaries.FetchError as e:
            # 짝지은 설정의 다시 해 볼 실패(find_binary 가 짝지은 설정만 올린다) — 5초부터 60초까지
            err(f"cannot get the rcmw from {cfg.server}: {e} — retrying in {retry_wait:.0f}s")
            _launch_sleep(retry_wait)
            retry_wait = min(retry_wait * 2, RETRY_MAX_SECONDS)
            if worker is not None:
                worker.pair.invalidate()  # 다음 요청 앞에 hello 가 선다
        except worker_binaries.NoServedBinary as e:
            err(f"no rcmw {e.version} for {e.target} on the server — running the Python worker")
            return None
        except HandingOver:
            # 교체 중이다 — 종료 2 가 아니라 기다렸다가 다시 받는다(M9 PR2, 서비스 밖의 워커도 산다)
            if not said:
                said = True
                err("the coordinator is being handed over — waiting")
            _launch_sleep(HANDOVER_WAIT_SECONDS)
        except MovedAway as m:
            if same_server(m.to, cfg.server):
                if not said_self:
                    said_self = True
                    err(f"{cfg.server} announced its own address as the new coordinator — waiting")
                _launch_sleep(HANDOVER_WAIT_SECONDS)  # 자기 자신을 가리킨다 — 옮김이 아니다
                continue
            # 짝지은 기기는 알림의 주소가 같은 신원을 증명해야 옮긴다(M9 결정 310). 아니면 토큰도
            # 파일도 exec 도 없이 기다렸다가 다시 묻는다
            proved = worker is None or worker.pair.hello_at(m.to).verdict == "ok"
            if not proved:  # mutcheck: m13-front-follows-an-unproved-move
                err(
                    f"{redact_userinfo(m.to)} was announced as the new coordinator but does not"
                    " prove its identity — not following it"
                )
                _launch_sleep(HANDOVER_WAIT_SECONDS)
                continue
            # 한 번 준 주소는 파일을 읽지도 쓰지도 않는다 — 사슬은 이 실행의 `hops` 만 센다. 아니면
            # 파일의 `chain` 이 앞단이 다시 뜬 횟수를 건넨다(exec 마다 `hops` 는 0 에서 시작한다)
            if m.to.startswith("https://"):
                err(f"not following the coordinator to {m.to}")
                return 2
            if hops and clock() - hopped_at > MOVE_CHAIN_RESET_SECONDS:
                hops = 0  # 오래된 사슬은 잊는다 — 임시로 서로를 가리킨 서버를 영영 못 따르지 않게
            if hops >= MOVE_CHAIN_MAX or (not skipped and move_chain_full(moved_path, clock())):
                # 방금 세 번 옮겼다 — 따르지 않는다. 종료 2 가 아니라 기다린다: 사슬이 오래되면
                # 잊히고 서버가 다른 답을 줄 수도 있다(Rust 워커 · Python 워커와 같다). 줄은 한 번
                if not said_chain:  # mutcheck: m13-front-exits-at-the-chain-limit
                    said_chain = True
                    times = hops or MOVE_CHAIN_MAX
                    err(f"not following the coordinator to {m.to}: moved {times} times — waiting")
                _launch_sleep(HANDOVER_WAIT_SECONDS)
                continue
            err(f"server moved: {cfg.server} → {m.to}")
            if not skipped:
                try:
                    remember_move(
                        moved_path,
                        configured=getattr(cfg, "configured_server", None) or cfg.server,
                        current=cfg.server,
                        to=m.to,
                        pair_id=None,
                        at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(clock())),
                    )
                except OSError as oe:
                    err(f"cannot remember the move: {oe.strerror or oe}")
            cfg.server = m.to
            if worker is not None:
                # 클라이언트 · 관문 · 따라가기의 관문이 다 새 서버의 것이다 — 아니면 토큰 요청이
                # `PairElsewhere` 로 막혀 못 받고, Python 워커로 이어 가도 옛 서버로 간다
                worker._move_to(m.to)  # mutcheck: m13-front-keeps-the-old-gate-after-a-move
            hops += 1
            hopped_at = clock()
        except LaunchError as e:
            for line in str(e).splitlines():
                err(line)
            return 2  # mutcheck: m5u-impl-falls-back-to-python
    doc = handoff(
        cfg,
        once=bool(getattr(args, "once", False)),
        following=following,
        follow_tail=tail,
        follow_argv=args.follow_argv,
    )
    if worker is not None:
        worker.release_pair_state()  # 스레드를 멈춘다 — `exited` 는 쓰지 않고 `rcmw` 가 이어 쓴다
    try:
        # 부모에게 물려받은 표지는 지우고 이 실행이 한 번 준 주소일 때만 싣는다
        environ = {k: v for k, v in os.environ.items() if k != ONE_TIME_SERVER_ENV}
        if skipped:
            environ[ONE_TIME_SERVER_ENV] = "1"
        ended = exec_rust(binary, doc, args.follow_argv, environ=environ, execve=args.follow_execve)
        if ended is not None:
            return ended  # Windows: 앞단이 `rcmw` 의 종료를 읽고 돌아왔다
    except OSError as e:
        err(f"cannot start {binary}: {e.strerror or e}")
        if worker is not None:
            worker.close_pair_state(1, after_release=True)  # 넘기기 전에 놓았어도 `exited` 는 쓴다
        return 1
    return 0  # 가짜 execve 가 돌아온 경우(시험)


# ── Windows 앞단 (M17 R2) ─────────────────────────────────────────────────────
#
# Windows 에서는 `execve` 로 제자리에서 바꾸지 않는다(결정 772). 이 프로세스(앞단)가 남아 `rcmw`
# 를 Job Object 안의 자식으로 띄우고 끝나기를 기다린다. 앞단이 어떻게 죽든 커널이 `rcmw` 와 잡을
# 끝낸다.
#
# - 인계 문서는 상속 핸들 하나로 준다(`--handoff-handle <n>`). 그 핸들과 표준 입출력만 상속한다.
# - 워커 세션 잠금은 앞단이 쥔다. `rcmw` 가 재시작 · 따라가기 · 떠나기로 끝나고 새로 뜨는 사이에도
#   치우기 · 알리미가 「살아 있음」으로 본다(결정 776 · 783). 잠금은 `data_dir` 아래 세션 폴더 하나
#   (이름은 `data_dir` 에서 정해진다)의 `lock` 이고, 같은 `data_dir` 의 앞단은 하나뿐이다.
# - `rcmw` 의 종료 코드 `restart` · `leaving` · `left` 에서만 잠금을 놓고 설치본을 다시 띄운다
#   (그러면 떠나기 표식을 보고 알리미나 치우기가 된다). 그 밖의 코드(충돌 · 강제 종료)에서는 놓지
#   않고 그 코드로 끝난다 — 프로세스가 끝나면 OS 가 푼다.
# - 잠금을 놓기 전에 Job 이 비기를 10초 기다리고, 남아 있으면 `TerminateJobObject` 로 끝내고 5초 더
#   본다. 그래도 남으면 잠금을 놓지 않고 이유를 찍고 종료 1 이다.
# - 세션 파일 `rcmw.json` 에 `rcmw` 의 pid 와 생성 시각을 적는다. 앞단이 강제로 죽은 뒤 새 앞단은
#   잠금을 쥔 다음 그 pid 의 생성 시각이 같을 때만 끝나기를 10초 기다린다(pid 재사용 · 재부팅이면
#   기다리지 않는다).

#: 앞단이 잠금을 기다리는 시한 · Job 이 비기를 기다리는 시한 · 옛 rcmw 가 끝나기를 기다리는 시한(초)
FRONT_LOCK_SECONDS = 10.0
JOB_EMPTY_SECONDS = 10.0
JOB_KILLED_EMPTY_SECONDS = 5.0
OLD_RCMW_SECONDS = 10.0
#: 기다리는 동안 다시 보는 간격과 자식을 기다리는 한 번의 길이(신호를 보려고 짧게 끊는다)
FRONT_POLL_SECONDS = 0.05
FRONT_WAIT_SLICE = 0.2
#: 이 코드들에서만 잠금을 놓는다
RELEASE_CODES = (FRONT_EXIT_RESTART, FRONT_EXIT_LEAVING, FRONT_EXIT_LEFT)
FRONT_STATE_FILE = "rcmw.json"
#: 따라가기 재시작의 틈(잠금을 놓은 뒤 새 앞단이 다시 쥘 때까지)을 알리는 표식. 놓기 직전에
#: 적고(`{pid, at}`) 새 앞단이 잠금을 쥔 다음 지운다. 이 시간보다 오래된 표식은 버려진 것으로
#: 보고 무시한다(초)
RESTARTING_FILE = "restarting"
RESTART_MARKER_SECONDS = 60.0


@dataclasses.dataclass
class FrontOps:
    """앞단이 OS 에 닿는 자리 — 시험이 가짜로 바꾼다."""

    mkdir: Callable[[Path], None]
    lock: Callable[[Path, float], Any]
    unlock: Callable[[Any], None]
    look_up: Callable[[int], Any]
    spawn: Callable[..., Any]
    read_state: Callable[[Path], dict[str, Any] | None]
    write_state: Callable[[Path, dict[str, Any]], None]
    remove_folder: Callable[[Path], None]
    signals: Any
    say: Callable[[str], None]
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    #: pid 의 프로세스 신원(`win:<생성 FILETIME>`) — 세션 파일에 적는다
    start_of: Callable[[int], str | None] = winproc.process_start
    #: 파일 하나를 지운다(없어도 된다) · 벽시계(표식의 `at`)
    remove_state: Callable[[Path], None] = lambda path: None
    wall: Callable[[], float] = time.time


#: 앞단 폴더 안 인계 문서 파일의 이름 머리(`_handoff_handle`)
HANDOFF_FILE_PREFIX = "handoff-"


def front_folder(data_path: Path) -> Path:
    """앞단이 잠금을 두는 세션 폴더. 이름은 `data_dir` 에서 정해져(32자 hex) 앞단마다 같다 — 주인
    파일이 없어 다른 워커가 이어받지 않고, 쥐고 있는 동안은 청소가 건드리지 않는다.
    `data_dir` 는 진짜 경로로 푼다 — 링크로 닿는 같은 폴더는 한 잠금이다(`data_dir` 하나에
    앞단 하나)."""
    real = os.path.realpath(str(data_path))  # mutcheck: rcmw-win-front-key-ignores-links
    key = os.path.normcase(real)
    name = hashlib.sha256(("rcm-rcmw-front:" + key).encode("utf-8")).hexdigest()[:32]
    return Path(data_path) / "worker-sessions" / name


def restart_env(
    environ: Mapping[str, str], restart: Mapping[str, Any], now: float
) -> dict[str, str]:
    """다시 띄울 env — `drop_env` 를 지우고 `stamp_env` 에 지금(epoch 초)을 넣는다. Rust
    `restart::restart_env` 와 같은 결과다."""
    drop = set(restart.get("drop_env", ()))
    out = {k: v for k, v in environ.items() if k not in drop}
    out[str(restart["stamp_env"])] = str(int(now))
    return out


def rcmw_argv(binary: Path, handle: int, follow_argv: Sequence[str]) -> list[str]:
    """`rcmw run --handoff-handle <n> -- <원래 argv>`. 문서는 핸들 하나로 간다 — 토큰은 argv 에
    없다."""
    return [str(binary), "run", "--handoff-handle", str(handle), "--", *follow_argv]


class Signals:
    """Ctrl-C · Ctrl-Break 를 세는 처리기. 앞단은 신호로 죽지 않고 `rcmw` 에 멈추라고 전한다."""

    def __init__(self) -> None:
        self.count = 0
        self._saved: dict[int, Any] = {}

    def _on(self, _number: int, _frame: Any) -> None:
        self.count += 1

    def install(self) -> None:
        names = ("SIGINT", "SIGBREAK", "SIGTERM")
        for name in names:
            number = getattr(signal, name, None)
            if number is None:
                continue
            try:
                self._saved[number] = signal.signal(number, self._on)
            except (OSError, ValueError):  # 주 스레드가 아니면 못 단다
                continue

    def restore(self) -> None:
        for number, old in self._saved.items():
            with contextlib.suppress(OSError, ValueError):
                signal.signal(number, old)
        self._saved.clear()


def _say(text: str) -> None:
    with contextlib.suppress(OSError, ValueError, AttributeError):
        sys.stderr.write(f"rcm: {text}\n")
        sys.stderr.flush()


def _read_state(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


@contextlib.contextmanager
def _handoff_handle(folder: Path, data: bytes) -> Iterator[int]:
    """인계 문서를 앞단 폴더(비공개)의 파일로 쓰고 상속할 수 있는 읽기 핸들 하나를 준다. 파일은
    `O_TEMPORARY` 로 열어 마지막 핸들(앞단의 것과 자식이 상속한 것)이 닫히면 사라진다 — 자식이 읽지
    못하고 죽어도 남지 않는다. 그 사이에 앞단이 죽어 남은 파일은 폴더가 비공개이고, 다음 앞단이
    `handoff-` 로 시작하는 낡은 파일을 먼저 지운다."""
    from remote_ci_monitor import winfiles

    # 앞단은 폴더의 잠금을 쥔 하나뿐이라 있는 파일은 낡은 것이다
    with contextlib.suppress(OSError):
        # `write_private` 의 임시 이름(`.handoff-….json.<덧붙임>`)도 같이 쓸어낸다
        for stale in (
            *folder.glob(f"{HANDOFF_FILE_PREFIX}*"),
            *folder.glob(f".{HANDOFF_FILE_PREFIX}*"),
        ):
            with contextlib.suppress(OSError):
                stale.unlink()
    path = folder / f"{HANDOFF_FILE_PREFIX}{secrets.token_hex(8)}.json"
    winfiles.write_private(path, data)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_BINARY | os.O_TEMPORARY)  # type: ignore[attr-defined]
    except BaseException:
        with contextlib.suppress(OSError):
            path.unlink()
        raise
    try:
        import msvcrt

        handle = msvcrt.get_osfhandle(fd)  # type: ignore[attr-defined]
        os.set_handle_inheritable(handle, True)  # type: ignore[attr-defined]
        yield handle
    finally:
        os.close(fd)
        with contextlib.suppress(OSError):  # 자식이 아직 쥐고 있으면 그 핸들이 닫힐 때 지워진다
            path.unlink()


def _real_spawn(binary: Path, follow_argv: Sequence[str], doc: Mapping[str, Any], env: Any) -> Any:
    """`rcmw` 를 멈춘 채 만들어 새 Job 에 넣고 재개한다. 인계 문서는 앞단 폴더의 비공개 파일을 연
    핸들 하나로 주고(그 핸들과 표준 입출력만 상속), 자식이 읽고 닫으면 파일이 사라진다."""
    from remote_ci_monitor import winhop

    data = json.dumps(doc, sort_keys=True).encode("utf-8")
    folder = front_folder(Path(str(doc["data_dir"])))
    with _handoff_handle(folder, data) as handle:
        startup = subprocess.STARTUPINFO(lpAttributeList={"handle_list": [handle]})  # type: ignore
        return winproc.spawn(
            rcmw_argv(binary, handle, follow_argv),
            env=dict(env),
            startupinfo=startup,
            stdin=winhop._inherited(0),
            stdout=winhop._inherited(1),
            stderr=winhop._inherited(2),
        )


def _real_mkdir(folder: Path) -> None:
    from remote_ci_monitor import winfiles

    folder.parent.mkdir(parents=True, exist_ok=True)
    try:
        winfiles.make_private_folder(folder)
    except FileExistsError:
        # 이미 있는 폴더는 내가 만든 진짜 폴더일 때만 쓴다 — 링크(정션)나 남의 폴더에는 잠금도
        # 인계 문서도 두지 않는다
        if not folder.is_dir() or winfiles.is_reparse(folder) or not winfiles.owned_by_me(folder):
            raise


def _real_remove_state(path: Path) -> None:
    with contextlib.suppress(OSError):
        Path(path).unlink()


def _real_write_state(path: Path, doc: dict[str, Any]) -> None:
    from remote_ci_monitor import winfiles

    winfiles.write_private(path, json.dumps(doc).encode("utf-8"))


def real_front_ops() -> FrontOps:
    """진짜 Windows 위의 앞단 자리."""
    from remote_ci_monitor import winfiles

    return FrontOps(
        mkdir=_real_mkdir,
        lock=lambda path, seconds: winfiles.wait_lock(path, seconds),
        unlock=winfiles.unlock,
        look_up=winproc.look_up,
        spawn=_real_spawn,
        read_state=_read_state,
        write_state=_real_write_state,
        remove_folder=lambda folder: shutil.rmtree(folder, ignore_errors=True),
        signals=Signals(),
        say=_say,
        remove_state=_real_remove_state,
    )


def _wait_old_rcmw(state: Mapping[str, Any] | None, ops: FrontOps) -> str | None:
    """잠금을 쥔 뒤 세션 파일의 옛 `rcmw` 가 끝나기를 기다린다. 기다릴 것이 없거나 끝났으면 None,
    `OLD_RCMW_SECONDS` 뒤에도 같은 프로세스가 살아 있으면 그 줄(앞단이 종료 1 로 끝난다).

    pid 는 다시 쓰이므로 생성 시각이 같을 때만 같은 프로세스다. 열 수 없거나(없음) 생성 시각이
    다르면 이미 끝난 것이다(pid 재사용 · 재부팅). 생성 시각을 못 읽은 산 프로세스(접근 거부 포함)와
    세션 파일에 적힌 시각이 없는 경우는 같은 것으로 본다 — 두 `rcmw` 가 동시에 사는 것보다 기다리는
    쪽이 안전하다."""
    if not state:
        return None
    pid, start = state.get("pid"), state.get("start")
    if not isinstance(pid, int) or isinstance(pid, bool):
        return None
    deadline = ops.clock() + OLD_RCMW_SECONDS
    while True:
        seen = ops.look_up(pid)
        if seen.state == winproc.GONE:
            return None
        # mutcheck: rcmw-win-front-waits-on-reused-pid
        if seen.start is not None and start is not None and seen.start != start:
            return None
        if ops.clock() >= deadline:
            return (
                f"the previous rcmw (pid {pid}) is still running after "
                f"{OLD_RCMW_SECONDS:.0f} seconds — not starting another"
            )
        ops.sleep(FRONT_POLL_SECONDS)


def _wait_child(tree: Any, ops: FrontOps) -> int:
    """자식이 끝날 때까지 기다린다. 첫 신호는 공손한 멈춤(Ctrl-Break, 못 보내면 바로 끝낸다), 둘째
    부터는 트리를 바로 끝낸다."""
    handled = 0
    while True:
        try:
            return int(tree.proc.wait(timeout=FRONT_WAIT_SLICE))
        except subprocess.TimeoutExpired:
            pass
        got = ops.signals.count
        if got > handled:
            if got >= 2 or handled >= 1:
                tree.terminate()
            elif not tree.ask_to_stop():
                tree.terminate()
            handled = got


def _drain_job(tree: Any, ops: FrontOps) -> bool:
    """Job 의 프로세스가 0 이 되기를 10초 기다리고, 남으면 `TerminateJobObject` 로 끝낸 뒤 5초 더
    본다. 비었으면 참."""
    if tree.wait_empty(JOB_EMPTY_SECONDS, clock=ops.clock, sleep=ops.sleep):
        return True
    tree.terminate()
    return bool(tree.wait_empty(JOB_KILLED_EMPTY_SECONDS, clock=ops.clock, sleep=ops.sleep))


def run_front(
    binary: Path,
    doc: Mapping[str, Any],
    follow_argv: Sequence[str],
    *,
    environ: Mapping[str, str],
    execve: Callable[..., Any],
    ops: FrontOps | None = None,
) -> int:
    """앞단. 잠금을 쥐고 `rcmw` 를 띄워 기다리고 그 종료 코드를 읽는다. 돌려주는 값이 이 프로세스의
    종료 코드다(설치본을 다시 띄운 뒤에는 0)."""
    ops = ops or real_front_ops()
    folder = front_folder(Path(str(doc["data_dir"])))
    ops.mkdir(folder)
    # 따라가기로 다시 뜬 앞단(env 에 재시작 도장이 있다)이 아니면 재시작의 틈에 끼어들지 않는다
    restarted = str(doc["restart"]["stamp_env"]) in environ
    if not restarted:
        gap = _wait_restart_gap(folder / RESTARTING_FILE, ops)
        if gap:
            ops.say(gap)
            return 1
    try:
        held = ops.lock(folder / "lock", FRONT_LOCK_SECONDS)
    except TimeoutError:
        ops.say(
            "another rcm worker already holds this computer's worker lock — "
            "not starting a second one"
        )
        return 1
    except OSError as e:
        ops.say(f"cannot lock the worker session folder {folder}: {e.strerror or e}")
        return 1
    try:
        if ops.read_state(folder / RESTARTING_FILE) is not None:
            ops.remove_state(
                folder / RESTARTING_FILE
            )  # 잠금을 쥐었다 — 틈은 끝났다(낡은 표식도 여기서 지운다)
        waited = _wait_old_rcmw(ops.read_state(folder / FRONT_STATE_FILE), ops)
        if waited:
            ops.say(waited)
            return 1
        tree = ops.spawn(binary, follow_argv, doc, environ)
    except BaseException:
        ops.unlock(held)
        raise
    with contextlib.suppress(OSError):
        ops.write_state(
            folder / FRONT_STATE_FILE,
            {"pid": tree.proc.pid, "start": ops.start_of(tree.proc.pid)},
        )
    return _after_start(tree, held, folder, doc, environ, execve, ops)


def _marker_fresh(marker: Mapping[str, Any] | None, now: float) -> bool:
    """`restarting` 표식이 살아 있나 — `at` 이 60초 안이다. 읽을 수 없거나 낡았거나 먼
    미래면 버려진 것이다."""
    if not isinstance(marker, Mapping):
        return False
    at = marker.get("at")
    if not isinstance(at, int | float) or isinstance(at, bool):
        return False
    return -RESTART_MARKER_SECONDS < now - float(at) < RESTART_MARKER_SECONDS


def _marker_writer_gone(
    marker: Mapping[str, Any] | None, look_up: Callable[[int], Any] | None
) -> bool:
    """표식을 쓴 앞단이 이미 없고 다시 띄우러 가지도 않았다. Windows 의 exec 은 새 프로세스를
    띄우고 옛 프로세스가 끝나므로(pid 가 바뀐다) 다시 띄우러 가는 앞단은 표식에 `exec` 를 적어
    두고 간다 — 그 표식은 쓴 쪽의 pid 가 사라져도 틈이다."""
    if look_up is None or not isinstance(marker, Mapping) or marker.get("exec"):
        return False
    pid = marker.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool):
        return False
    return bool(look_up(pid).state == winproc.GONE)


def _marker_live(
    marker: Mapping[str, Any] | None, now: float, look_up: Callable[[int], Any] | None
) -> bool:
    gone = _marker_writer_gone(marker, look_up)  # mutcheck: rcmw-win-marker-of-gone-pid-stays
    return _marker_fresh(marker, now) and not gone


def restart_in_progress(
    folder: Path, now: float, look_up: Callable[[int], Any] | None = None
) -> bool:
    """이 앞단 폴더가 따라가기 재시작의 틈에 있나(치우기가 「살아 있는 워커」로 본다). 낡은
    표식과 쓴 앞단이 사라진 표식은 지운다. `look_up` 을 주지 않으면 Windows 에서만 pid 를 본다."""
    marker = _read_state(Path(folder) / RESTARTING_FILE)
    if marker is None:
        return False
    if look_up is None and winapi.IS_WINDOWS:
        look_up = winproc.look_up
    if _marker_live(marker, now, look_up):
        return True
    with contextlib.suppress(OSError):
        (Path(folder) / RESTARTING_FILE).unlink()
    return False


def _wait_restart_gap(marker: Path, ops: FrontOps) -> str | None:
    """재시작 표식이 살아 있는 동안 잠금을 기다릴 때처럼(`FRONT_LOCK_SECONDS`) 기다린다.
    끝났으면(없거나 낡았다) None, 끝내 안 끝나면 그 줄(앞단이 종료 1 로 끝난다)."""
    deadline = ops.clock() + FRONT_LOCK_SECONDS
    while _marker_live(ops.read_state(marker), ops.wall(), ops.look_up):
        if ops.clock() >= deadline:
            return "another rcm worker is restarting on this computer — not starting a second one"
        ops.sleep(FRONT_POLL_SECONDS)
    return None


def _after_start(
    tree: Any,
    held: Any,
    folder: Path,
    doc: Mapping[str, Any],
    environ: Mapping[str, str],
    execve: Callable[..., Any],
    ops: FrontOps,
) -> int:
    ops.signals.install()
    try:
        code = _wait_child(tree, ops)
    finally:
        ops.signals.restore()
    emptied = _drain_job(tree, ops)
    with contextlib.suppress(Exception):
        tree.close()
    if code not in RELEASE_CODES:  # mutcheck: rcmw-win-front-releases-on-crash-code
        if not emptied:
            ops.say(
                f"rcmw ended with code {code} but its job still has running processes after "
                f"{JOB_EMPTY_SECONDS:.0f} + {JOB_KILLED_EMPTY_SECONDS:.0f} seconds — "
                "the worker lock stays held until this process ends"
            )
        return code
    if not emptied:
        ops.say(
            "rcmw's job still has running processes after TerminateJobObject — the worker lock "
            "is kept and nothing is started"
        )
        return 1
    mark = {"pid": os.getpid(), "at": ops.wall()}
    mark_file = folder / RESTARTING_FILE
    if code == FRONT_EXIT_RESTART:
        # 잠금을 놓는 순간부터 새 앞단이 쥘 때까지의 틈 — 치우기와 둘째 앞단이 이 표식을
        # 본다. 폴더는 둔다
        try:
            ops.write_state(mark_file, mark)
        except OSError as e:
            ops.say(f"cannot write the restart mark: {e.strerror or e}")
        ops.unlock(held)
    else:
        ops.unlock(held)
        ops.remove_folder(folder)
    restart = doc["restart"]
    argv = list(restart["argv"])
    env = restart_env(environ, restart, time.time())
    if code == FRONT_EXIT_RESTART:  # 이 프로세스는 곧 사라진다 — 쓴 쪽이 없어져도 틈이다
        going = {**mark, "exec": True}
        with contextlib.suppress(OSError):
            ops.write_state(mark_file, going)  # mutcheck: rcmw-win-marker-exec-not-written
    try:
        execve(argv[0], argv, env)
    except OSError as e:
        ops.say(f"restart failed: {e.strerror or e}")
        if code == FRONT_EXIT_RESTART:  # 이어받을 앞단이 없다 — 표식을 남기지 않는다
            with contextlib.suppress(OSError):
                ops.remove_state(mark_file)  # mutcheck: rcmw-win-failed-reexec-keeps-marker
        return 1
    return 0
