"""Python 앞단이 Rust 워커(`rcmw run`)를 고르고 넘기는 길(M5u 결정 362 · 363 · 388 · 390 · 393).

형태 A(오너 Q5 (a)) 만이다. `rcm worker` 가 지금처럼 `worker.toml` · env · 플래그를 풀고 검사한
뒤 `implementation = "rust"` 면 —

1. 서버를 찾기 전에 Rust 가 모르는 설정을 거절한다(`refuse_unsupported`, `cli._worker_config`
   안 `load_worker_config` 바로 뒤의 한 줄). 빈 `server` · `auto`, `RUST_REFUSED_KEYS` 의 값,
   `https://` 서버 — 처음 걸린 하나만 말하고 종료 2. 그 머신은 Python 워커로 돈다.
2. 따라가기 ① 뒤에 바이너리를 찾고 검사한다(`check_binary`). 경로 · 실행 비트 · 아키텍처 ·
   `--version` 이 하나라도 틀리면 종료 2 와 한 줄이고 Python 으로 물러나지 않는다(결정 362).
3. 풀린 설정을 JSON 한 문서로 이름 없는 0600 임시 파일에 쓰고 그 fd 만 상속시켜 같은 PID 로
   `rcmw run --handoff-fd <n> -- <원래 argv>` 를 exec 한다. 토큰은 argv · 디스크 경로에 없다.

세 키 집합(`HANDOFF_KEYS` · `FRONT_KEYS` · `RUST_REFUSED_KEYS`)은 `WorkerConfig` 의 필드를 빈틈
없이 겹침 없이 나눈다 — `tests/test_worker_launch_m5u.py` 가 잠근다. 필드를 더하는 PR 은 셋 중
하나에 넣어야 머지된다(§4.10). Rust 가 아는 넘기기 키는 벡터
`tests/vectors/worker/handoff_keys.json` 이고 Rust 는 모르는 키가 있으면 종료 2 로 끝난다.
"""

from __future__ import annotations

import dataclasses
import json
import os
import platform
import struct
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from remote_ci_monitor import __version__, follow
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
        "host",
        "repos",
    }
)
#: 앞단만 쓰는 필드 — 넘기지도 거절하지도 않는다
FRONT_KEYS = frozenset({"implementation", "rust_binary", "path"})
#: Rust 가 아직 모르는 필드 — 기본값이 아니면 관문이 거절한다(결정 390). `pair_secret` 은 M5t-c
#: PR3 이 M5u PR4 보다 먼저 머지돼 PR4 가 넣었다(§4.10 표의 첫 줄)
RUST_REFUSED_KEYS = frozenset({"pair_secret"})
#: 넘기기 문서의 설정 밖 키 — 앞단이 잰 Python 버전, `--once`, 따라가기 상태, 다시 실행 방법
FRONT_STATE_KEYS = ("python", "once", "following", "follow_tail", "restart")
#: `[[repos]]` 한 항목에서 넘기는 키(스토어 `release` 프로파일은 워커가 쓰지 않는다)
REPO_KEYS = ("name", "url", "token_file")
#: `restart` 의 키(결정 393)
RESTART_KEYS = ("argv", "drop_env", "stamp_env")

REFUSED_TAIL = 'is not supported by the Rust worker yet — use implementation = "python"'
#: `rcmw --version` 을 기다리는 시한
VERSION_TIMEOUT_SECONDS = 10.0


class LaunchError(Exception):
    """바이너리를 쓸 수 없다 — 부르는 쪽이 한 줄과 종료 2 로 끝낸다."""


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
    if cfg.wants_discovery:
        raise ConfigError(f'server = "{cfg.server}" {REFUSED_TAIL}')
    defaults = WorkerConfig()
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


def normalize_arch(machine: str) -> str:
    """`platform.machine()` 의 이름을 바이너리 머리의 이름으로(aarch64 → arm64, amd64 → x86_64)."""
    m = machine.lower()
    return {"aarch64": "arm64", "amd64": "x86_64", "x64": "x86_64"}.get(m, m)


def header_for(arch: str) -> bytes:
    """이 플랫폼의 실행 파일 머리(시험용 — 가짜 바이너리를 만든다)."""
    arch = normalize_arch(arch)
    if sys.platform == "darwin":
        cpu = {v: k for k, v in _MACHO_CPU.items()}[arch]
        return struct.pack("<IIII", _MACHO_64, cpu, 0, 2)
    machine = {v: k for k, v in _ELF_MACHINE.items()}[arch]
    return b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\0" * 8 + struct.pack("<HH", 2, machine)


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
    return set()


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


def check_binary(cfg: WorkerConfig, *, machine: str | None = None) -> Path:
    """띄울 `rcmw` 경로. 쓸 수 없으면 `LaunchError`(한 줄) — Python 으로 물러나지 않는다.

    찾는 순서는 `rust_binary`(env 가 파일보다 먼저 — `load_worker_config` 가 적용했다) 하나다.
    서버가 내주는 바이너리의 캐시(PR6)는 아직 없다. PATH 는 보지 않는다(§4.3)."""
    if not cfg.rust_binary:
        raise LaunchError(
            'implementation = "rust" needs rust_binary (or RCM_WORKER_RUST_BINARY) — '
            "the path of the rcmw binary"
        )
    path = Path(cfg.rust_binary).expanduser().absolute()
    if not path.exists():
        raise LaunchError(f"rust_binary {path} does not exist")
    if not path.is_file() or not os.access(path, os.X_OK):
        raise LaunchError(f"rust_binary {path} is not executable")
    here = normalize_arch(machine or platform.machine())
    archs = binary_archs(path)
    if here not in archs:
        built = ", ".join(sorted(archs)) or "an unknown platform"
        raise LaunchError(f"rust_binary {path} is built for {built}, this machine is {here}")
    got = binary_version(path)
    if got != __version__:
        raise LaunchError(
            f"rust_binary {path} reports version {got or '(none)'}, this rcm is {__version__}"
        )
    return path


#: `rcm worker --check` 표의 바이너리 행 이름
CHECK_ROW = "rust binary"


def binary_row(cfg: WorkerConfig) -> tuple[str, bool, str]:
    """`rcm worker --check` 의 바이너리 행 — 시작과 같은 `check_binary` 다(P3 1라운드 #2).

    시작이 종료 2 로 거절할 바이너리는 점검도 지나지 않는다: FAIL 과 그 한 줄. 쓸 수 있으면 ok 와
    경로 · 버전이다. 행 하나만 더하고, 종료 코드는 `--check` 의 규칙(FAIL 이 있으면 1) 그대로다.
    경로 · target · sha256 을 늘어놓는 구현 행은 PR7 의 몫이다."""
    try:
        path = check_binary(cfg)
    except LaunchError as e:
        return (CHECK_ROW, False, str(e))
    return (CHECK_ROW, True, f"{path} · v{__version__}")


# ── 넘기기 ────────────────────────────────────────────────────────────────────


def handoff(
    cfg: WorkerConfig,
    *,
    once: bool,
    following: bool,
    follow_tail: str | None,
    follow_argv: Sequence[str],
) -> dict[str, Any]:
    """넘기기 문서. 키는 `HANDOFF_KEYS` ∪ `FRONT_STATE_KEYS` 와 같다.

    `data_dir` 은 `~` 를 푼 경로다(Rust 는 HOME 을 다시 풀지 않는다). `following` 은 「서버 버전이
    바뀌면 드레인하고 다시 실행하나」(`_worker_follow_policy` 의 첫 값)이고 `follow_tail` 은
    따라가지 않는 이유 꼬리다. `restart` 는 다시 실행할 방법이다(결정 393) — Rust 는 인터프리터
    경로도 `RESTART` 도 모르므로 앞단이 실어 준다."""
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
    return doc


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
) -> None:
    """같은 PID 로 `rcmw run` 을 exec 한다. 꼬리 `follow_argv` 는 `ps` · `pgrep -f "worker
    --server …"` 에 워커로 보이게 둔다 — Rust 는 읽지 않는다. env 는 앞단의 env 그대로다(드레인
    뒤 다시 뜬 앞단이 `RCM_WORKER_TOKEN` 을 다시 읽는다). 진짜 exec 는 돌아오지 않는다. 실패는
    `OSError` 를 그대로 올리고, 돌아오면(가짜) 넘긴 fd 를 닫는다."""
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
) -> int | None:
    """`cmd_worker` 의 Rust 갈래 — 따라가기 ① 뒤 바이너리 검사, 넘기기, exec. 돌아오면 종료 코드.

    None 은 「Python 워커로 돈다」이다. 지금은 그 길이 없다 — 서버가 그 버전의 바이너리가 없다고
    404 `no_worker_binary` 로 답한 때만 열린다(Q4 (a), PR6). 그 밖의 바이너리 문제는 종료 2 이고
    물러나지 않는다(결정 362)."""
    state = None
    if getattr(args, "follow_enabled", False):
        try:
            state = follow_start(args, cfg)
        except ConfigError as e:
            err(str(e))
            return 2
    following, tail = follow_policy(state)
    try:
        binary = check_binary(cfg)
    except LaunchError as e:
        err(str(e))
        return 2  # mutcheck: m5u-impl-falls-back-to-python
    doc = handoff(
        cfg,
        once=bool(getattr(args, "once", False)),
        following=following,
        follow_tail=tail,
        follow_argv=args.follow_argv,
    )
    try:
        exec_rust(binary, doc, args.follow_argv, environ=os.environ, execve=args.follow_execve)
    except OSError as e:
        err(f"cannot start {binary}: {e.strerror or e}")
        return 1
    return 0  # 가짜 execve 가 돌아온 경우(시험)
