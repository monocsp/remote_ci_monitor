"""시험이 Rust 작업 공간(`rust/`)을 빌드하고 cargo 시험을 돌리는 도구(M5u §4.6 · §7.2 · 결정 369).

cargo 는 `PATH` 에서만 찾는다. 운영 프리셋 `rcm-ci` 는 cargo 가 든 PATH 를 준다.

- `RCM_REQUIRE_RUST` 가 비어 있지 않고 `0` 이 아니면(rcm-ci 는 `1`) cargo 가 없을 때 이 모듈을
  들여오는 순간 `RustRequired` 를 낸다. Rust 시험 모듈은 맨 위에서 이 모듈을 들여오므로 skip 이
  아니라 수집 오류로 끝난다.
- `RCM_SKIP_RUST` 가 비어 있지 않고 `0` 이 아니면(rcm-ci 가 Rust 와 상관없는 변경에서 켠다) cargo 가
  있든 없든 `AVAILABLE` 이 거짓이다. `RCM_REQUIRE_RUST` 와 함께 있어도 수집 오류가 아니다 — 요구는
  「cargo 가 사라진 머신이 초록이 되지 않게」이고, 이 손잡이는 「이 판은 Rust 를 시험하지 않는다」를
  스크립트가 증명하고 켠 것이다. 이유(`SKIP_REASON`)가 달라 요약의 빨간 구역(cargo 없음)에
  들지 않는다.
- 그 env 가 없으면 `AVAILABLE` 이 거짓이고, Rust 시험 모듈은 맨 위의
  `pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)` 한 줄로
  건너뛴다. 본문 안의 `pytest.skip()` 은 쓰지 않는다(F63).

빌드는 세션마다 한 번이다. xdist 워커 여럿이 같은 대상 폴더를 쓰므로 `flock`(`build_lock()`)
으로 줄을 세운다. `release/rcmw` 를 놓는 cargo(`release_binary()` 의 빌드와 `test_rw27_rw30`
의 세 명령)는 그 잠금 아래에서 돈다. cargo 는 바뀐 것이 없어도 빌드마다 `release/rcmw` 를
지우고 새 inode 로 다시 놓는다. 그래서 `release_binary()` 는 그 자리가 아니라 같은 잠금 아래에서
떠 둔 이 프로세스 몫의 하드 링크(`rcm-pytest-held/<pid>/rcmw`)를 준다. 다른 워커의 빌드는 그
링크를 지우거나 바꾸지 못한다(P2-4).
빌드를 하거나 기다린 시험은 그 시간이 setup 에 들어가므로 `slow` 표식을 그 자리에서 단다
(`tests/conftest.py` 의 시간 예산, F32). 대상 폴더는 `CARGO_TARGET_DIR` 이 있으면 그것
(rcm-ci 의 데운 캐시), 없으면 `rust/target` 이다.
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

IS_WINDOWS = sys.platform == "win32"
#: Windows 의 빌드 잠금이 쥐는 한 바이트 자리 — 데이터 밖이라 잠금 파일을 읽고 쓰는 데 걸리지 않는다
#: (`rcmw::os::LOCK_BYTE_OFFSET` 과 같은 값, M17 결정 776)
WINDOWS_LOCK_OFFSET = 1 << 40

ROOT = Path(__file__).resolve().parents[1]
RUST_DIR = ROOT / "rust"
MANIFEST = RUST_DIR / "Cargo.toml"
REQUIRE_ENV = "RCM_REQUIRE_RUST"
SKIP_ENV = "RCM_SKIP_RUST"
#: cargo 가 없어 건너뛴 이유. 첫머리를 `tests/conftest.py` 의 `RUST_SKIP_MARK` 가 센다
CARGO_SKIP_REASON = (
    "cargo is not on PATH — the Rust tests are skipped (set RCM_REQUIRE_RUST=1 to make this a "
    "failure; rcm-ci does)"
)
#: 손잡이로 건너뛴 이유. 첫머리를 `tests/conftest.py` 의 `RUST_KNOB_MARK` 가 센다
KNOB_SKIP_REASON = (
    "Rust tests skipped by RCM_SKIP_RUST=1 — rcm-ci found no change the Rust tests depend on "
    "(RCM_CI_RUST=on or plan=full runs them)"
)
#: cargo 빌드 한 번 · cargo 시험 한 판의 상한(초). 차가운 릴리스 빌드도 이 안에 끝난다
CARGO_TIMEOUT_SECONDS = 600
#: libtest 가 시험 바이너리마다 찍는 결과 줄
_RESULT_RE = re.compile(r"^test result: (\w+)\. (\d+) passed; (\d+) failed", re.M)


class RustRequired(RuntimeError):
    """`RCM_REQUIRE_RUST` 가 켜졌는데 cargo 가 없다 — Rust 시험을 건너뛰지 않고 실패로 만든다."""


#: cargo 가 `release/` 에 놓는 파일 이름 — Windows 에서는 `.exe` 가 붙는다(M17 R3)
BINARY_NAME = "rcmw.exe" if sys.platform == "win32" else "rcmw"


def required(environ: Mapping[str, str]) -> bool:
    return environ.get(REQUIRE_ENV, "") not in ("", "0")


def skipped(environ: Mapping[str, str]) -> bool:
    """`RCM_SKIP_RUST` 가 켜졌는가 — Rust 시험을 건너뛰라는 말(`RCM_REQUIRE_RUST` 보다 앞선다)."""
    return environ.get(SKIP_ENV, "") not in ("", "0")


def find_cargo(environ: Mapping[str, str]) -> str | None:
    """cargo 의 경로. 없으면 None. `RCM_REQUIRE_RUST` 가 켜졌는데 없으면 `RustRequired`.

    `RCM_SKIP_RUST` 가 켜졌으면 cargo 가 있어도 None 이고 `RustRequired` 도 내지 않는다."""
    if skipped(environ):
        return None
    cargo = shutil.which("cargo", path=environ.get("PATH", ""))
    if cargo is None and required(environ):
        raise RustRequired(
            f"{REQUIRE_ENV}={environ.get(REQUIRE_ENV)!r} but cargo is not on PATH — the Rust "
            "tests are required here, so this is a collection error, not a skip"
        )
    return cargo


CARGO = find_cargo(os.environ)
AVAILABLE = CARGO is not None
SKIP_REASON = KNOB_SKIP_REASON if skipped(os.environ) else CARGO_SKIP_REASON


def target_dir() -> Path:
    """cargo 의 대상 폴더(절대 경로). `CARGO_TARGET_DIR` 의 `~` 는 펼치고 상대 경로는 pytest 의
    cwd 기준으로 읽는다 — cargo 는 둘 다 하지 않으므로(`~` 는 글자 그대로, 상대 경로는 cargo 의
    cwd `rust/` 기준) `cargo()` 가 이 값을 cargo 에 넘긴다(P3 1라운드 v2)."""
    explicit = os.environ.get("CARGO_TARGET_DIR")
    if explicit:
        return Path(explicit).expanduser().absolute()
    return RUST_DIR / "target"


def cargo(*args: str, timeout: float = CARGO_TIMEOUT_SECONDS) -> subprocess.CompletedProcess:
    """`cargo <args>` 를 `rust/` 에서 돌린다. 출력은 글로 모은다(stdout + stderr). 대상 폴더는
    `target_dir()` 그대로다."""
    if CARGO is None:
        raise RustRequired(SKIP_REASON)
    return subprocess.run(
        [CARGO, *args],
        cwd=RUST_DIR,
        env={**os.environ, "CARGO_TARGET_DIR": str(target_dir())},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


@dataclass
class TreeRun:
    """`Tree.finish()` 의 결과. `returncode` 가 None 이면 시한에 걸렸다. `survivors` 는 정리한
    뒤에도 살아 있는 자손(`"<pid> <명령>"`) — 비어 있어야 한다."""

    returncode: int | None
    stdout: str
    stderr: str
    survivors: list[str] = field(default_factory=list)


def _processes() -> list[tuple[int, int, int, str, str]]:
    """`ps` 로 읽은 (pid, ppid, pgid, stat, 명령) 전부.

    `ps` 가 실패했거나 그 목록에 이 프로세스조차 없으면 `RuntimeError` 다. 빈 목록으로 읽으면
    정리할 것도 남은 것도 0 이 되어 `survivors == []` 가 거짓으로 통과한다."""
    done = subprocess.run(
        ["ps", "-A", "-o", "pid=,ppid=,pgid=,stat=,command="],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    rows = []
    for line in done.stdout.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4 and all(p.isdigit() for p in parts[:3]):
            command = parts[4] if len(parts) == 5 else ""
            rows.append((int(parts[0]), int(parts[1]), int(parts[2]), parts[3], command))
    if done.returncode != 0 or os.getpid() not in {row[0] for row in rows}:
        raise RuntimeError(
            f"ps could not list the processes (exit {done.returncode}, {len(rows)} rows, "
            f"this process not among them): {done.stderr.strip()[:200]}"
        )
    return rows


def _tree_of(root: int, *, reaped: bool = False) -> dict[int, int]:
    """그룹 `root` 의 프로세스(부모를 잃고 1 에 붙은 것도)와 그 모두의 자손(새 세션으로 나간
    것도) — pid → pgid. 우두머리 `root` 자신은 뺀다.

    `reaped` 면 우두머리는 이미 거뒀고 그 pid 는 다른 프로세스에게 다시 쓰였을 수 있다. 그때는
    `root` 를 부모로 둔 것을 따라가지 않는다(우리 고아는 부모 1 에 붙는다). 그룹이 남아 있는
    동안에는 그 번호가 pid 로 다시 쓰이지 않는다. 그러니 pid 가 `root` 인 프로세스가 보이면 우리
    그룹은 이미 비었고 그 번호는 남의 것이다 — 아무것도 고르지 않는다."""
    rows = _processes()
    children: dict[int, list[int]] = {}
    pgid_of: dict[int, int] = {}
    for pid, ppid, pgid, _stat, _command in rows:
        children.setdefault(ppid, []).append(pid)
        pgid_of[pid] = pgid
    if reaped and root in pgid_of:
        return {}
    found = {pid: pgid for pid, pgid in pgid_of.items() if pgid == root and pid != root}
    todo = [*found] if reaped else [root, *found]
    while todo:
        for pid in children.get(todo.pop(), []):
            if pid not in found and pid != root:
                found[pid] = pgid_of[pid]
                todo.append(pid)
    return found


def _alive_of(pids: dict[int, int]) -> list[str]:
    """`pids`(pid → 본 때의 pgid) 가운데 아직 살아 있는 것(좀비는 죽은 것으로 본다). 그룹이
    달라졌으면 죽은 뒤 다시 쓰인 pid 로 보고 세지 않는다."""
    return [
        f"{pid} {command}"
        for pid, _ppid, pgid, stat, command in _processes()
        if pids.get(pid) == pgid and not stat.startswith("Z")
    ]


#: 새 세션으로 띄운 자식의 pid 를 남길 폴더 — `scripts/mutcheck.py` 가 변이마다 정하고 pytest 가
#: 시간을 넘기면 그 그룹도 죽인다(`tests/test_e2e_worker.py` 의 `SessionProc` 와 같은 약속)
SESSION_PIDS_ENV = "RCM_TEST_SESSION_PIDS"
#: 죽인 자손이 사라지기를 기다리는 상한(초). SIGKILL 은 곧바로 듣고 고아는 1 이 거둔다
REAP_SECONDS = 15.0


class Tree:
    """시험이 띄운 자식 하나와 그 자손. `finish(timeout)` 이 기다리고 정리한다.

    자식은 새 세션 · 새 그룹의 우두머리다. 그래서 자식 pytest 의 xdist 워커, cargo, cargo 시험
    바이너리는 부모를 잃어도 그 그룹에 남는다. 시한에 걸리면 그 그룹과, 그 그룹에서 새 세션으로
    나간 자손(러너의 잡 · 감독자)의 그룹까지 SIGKILL 하고 다 사라질 때까지 기다린다. 자식이
    정상으로 끝나도 그룹에 남은 것은 같은 식으로 거둔다. `subprocess.run(timeout=…)` 은 바로
    아래 자식만 죽인다 — rcm-ci 잡 4527 에서 cargo 시험 바이너리와 감독자 셋이 7시간 넘게 남았다.

    새 세션은 pytest 의 그룹 밖이라 mutcheck 의 시한 정리(killpg)가 닿지 않는다. 그래서
    `SESSION_PIDS_ENV` 폴더에 pid 를 적고 거둔 뒤에 지운다(`SessionProc` 와 같다)."""

    def __init__(self, argv: list[str], *, cwd: Path, env: Mapping[str, str] | None = None):
        if IS_WINDOWS:
            self._win = _windows_tree(argv, cwd, env)
            self.proc = self._win.proc
            self.pgid = self.proc.pid
            self._mark = None
            return
        self._win = None
        self.proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env=None if env is None else dict(env),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        # 새 세션의 우두머리라 그룹 번호는 자기 pid 다. 거둔 뒤에는 이 번호와 그때 본 자손만 쓴다
        self.pgid = self.proc.pid
        self._mark: Path | None = None
        folder = (env if env is not None else os.environ).get(SESSION_PIDS_ENV)
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            self._mark = Path(folder) / str(self.proc.pid)
            self._mark.touch()

    def finish(self, timeout: float) -> TreeRun:
        if self._win is not None:
            return self._finish_windows(timeout)
        try:
            out, err = self.proc.communicate(timeout=timeout)
        except BaseException as e:
            # 파이프를 물려받은 자손이 살아 있으면 communicate 가 끝나지 않는다 — 먼저 죽인다.
            # 시한에 걸린 communicate 는 자식을 거두지 않는다. 그 pid 는 아직 우리 자식의 것이다
            seen = self._kill(reaped=self.proc.returncode is not None)
            out, err = self.proc.communicate()
            survivors = self._reap(seen)
            if not isinstance(e, subprocess.TimeoutExpired):
                raise
            return TreeRun(None, out, err, survivors)
        # communicate 가 자식을 거뒀다. 그 pid 는 이제 남의 것일 수 있다
        return TreeRun(self.proc.returncode, out, err, self._reap(self._kill(reaped=True)))

    def _finish_windows(self, timeout: float) -> TreeRun:
        """Windows: 자식은 Job Object(`KILL_ON_JOB_CLOSE`)의 트리다. 시한에 걸리면 트리 전체를
        끝내고, 정상으로 끝나도 남은 자손은 끝낸다. `survivors` 는 끝낸 뒤에도 Job 에 남은 수다."""
        tree = self._win
        assert tree is not None
        timed_out = False
        try:
            out, err = self.proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            tree.terminate()
            out, err = self.proc.communicate()
        except BaseException:
            tree.terminate()
            tree.close()
            raise
        tree.terminate()
        emptied = tree.wait_empty(REAP_SECONDS)
        left = [] if emptied else [f"{tree.pid} job still has {tree.active()} processes"]
        tree.close()
        return TreeRun(None if timed_out else self.proc.returncode, out, err, left)

    def _kill(self, *, reaped: bool) -> dict[int, int]:
        """자식의 그룹과 자손을 SIGKILL 하고 본 것(pid → pgid)을 돌려준다. 이 pytest 의 그룹은
        건드리지 않는다. `reaped` 면 자식은 이미 거뒀다. 그때는 그 그룹에 남은 것이 보일 때만 그
        그룹에 신호한다(`_tree_of`)."""
        seen = _tree_of(self.pgid, reaped=reaped)
        mine = os.getpgrp()
        groups = set(seen.values()) if reaped else {self.pgid, *seen.values()}
        for pgid in groups:
            if pgid > 1 and pgid != mine:
                with contextlib.suppress(OSError):
                    os.killpg(pgid, signal.SIGKILL)
        for pid in seen:
            if pid != os.getpid():
                with contextlib.suppress(OSError):
                    os.kill(pid, signal.SIGKILL)
        return seen

    def _reap(self, seen: dict[int, int]) -> list[str]:
        """본 자손이 사라질 때까지(`REAP_SECONDS` 상한) 기다리고 그래도 남은 것을 돌려준다."""
        self.proc.wait()
        if self._mark is not None:
            self._mark.unlink(missing_ok=True)
            self._mark = None
        began = time.monotonic()
        while True:
            left = _alive_of(seen)
            if not left or time.monotonic() - began > REAP_SECONDS:
                return left
            time.sleep(0.05)


def _windows_tree(argv: list[str], cwd: Path, env: Mapping[str, str] | None):
    """Windows 의 `Tree` 몫: 파이프를 쥔 자식을 `winproc.spawn`(Job Object)으로 띄운다."""
    from remote_ci_monitor import winproc

    return winproc.spawn(
        argv,
        cwd=cwd,
        env=None if env is None else dict(env),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def run_tree(
    argv: list[str], *, cwd: Path, timeout: float, env: Mapping[str, str] | None = None
) -> TreeRun:
    """`argv` 를 돌리고 끝나거나 `timeout` 초가 지나면 정리한다(`Tree`)."""
    return Tree(argv, cwd=cwd, env=env).finish(timeout)


def passed_count(output: str) -> int:
    """libtest 결과 줄의 「N passed」 합. 한 줄이라도 ok 가 아니면 -1."""
    total = 0
    for status, passed, _failed in _RESULT_RE.findall(output):
        if status != "ok":
            return -1
        total += int(passed)
    return total


_BUILT: dict[str, Path] = {}
#: 이 프로세스 몫의 하드 링크를 두는 대상 폴더 안의 폴더 — `<pid>/<바이너리 이름>`
HELD_DIR = "rcm-pytest-held"
_HELD: dict[str, Path] = {}


@contextmanager
def build_lock() -> Iterator[None]:
    """대상 폴더의 빌드 잠금(`.rcm-pytest.lock` 의 flock). 그 폴더에 바이너리를 놓는 cargo 는 이
    잠금 아래에서 돈다."""
    folder = target_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".rcm-pytest.lock", "w") as lock:
        if IS_WINDOWS:
            with _windows_lock(lock.fileno()):
                yield
            return
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def _windows_lock(fd: int) -> Iterator[None]:
    """`fd` 의 `WINDOWS_LOCK_OFFSET` 한 바이트를 잠근다. `msvcrt` 의 기다리는 잠금은 10 초 뒤
    포기하므로 안 기다리는 잠금을 다시 해 본다(찬 잠금 — EACCES · EDEADLK — 일 때만). 프로세스가
    죽으면 커널이 푼다."""
    while True:
        os.lseek(fd, WINDOWS_LOCK_OFFSET, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            break
        except OSError as e:
            if e.errno not in (errno.EACCES, errno.EDEADLK):
                raise  # 잠금이 찬 것이 아니라 fd · 권한이 잘못이다 — 영원히 돌지 않는다
            time.sleep(0.05)
    try:
        yield
    finally:
        os.lseek(fd, WINDOWS_LOCK_OFFSET, os.SEEK_SET)
        with contextlib.suppress(OSError):
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


def _checked(args: tuple[str, ...]) -> None:
    """`cargo <args>` 를 돌린다. 실패면 AssertionError(출력 꼬리와 함께). 빌드 잠금은 부르는 쪽이
    쥐고 있다."""
    done = cargo(*args)
    if done.returncode != 0:
        tail = "\n".join(done.stdout.splitlines()[-20:] + done.stderr.splitlines()[-20:])
        raise AssertionError(f"cargo {' '.join(args)} failed (exit {done.returncode})\n{tail}")


def _locked(key: str, args: tuple[str, ...]) -> None:
    """대상 폴더의 잠금을 잡고 `cargo <args>` 를 돌린다. 실패면 AssertionError(출력 꼬리와 함께)."""
    with build_lock():
        _checked(args)


def _mark_slow(request: object | None) -> None:
    if request is not None:  # 이 시험이 빌드 시간을 낸다 — 시간 예산 밖으로(F32)
        import pytest

        request.node.add_marker(pytest.mark.slow)  # type: ignore[attr-defined]


def _once(key: str, args: tuple[str, ...], request: object | None) -> None:
    if key in _BUILT:
        return
    _mark_slow(request)
    _locked(key, args)
    _BUILT[key] = target_dir()


def _alive(pid: int) -> bool:
    if IS_WINDOWS:  # `os.kill(pid, 0)` 은 Windows 에서 그 프로세스를 끝낸다 — 열어서 본다
        from remote_ci_monitor import winproc

        return winproc.look_up(pid).state != winproc.GONE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _hold(built: Path) -> Path:
    """`built` 의 이 프로세스 몫(`<target>/rcm-pytest-held/<pid>/<이름>`, 같은 inode 의 하드 링크).
    빌드 잠금 아래에서 부른다. 끝난 프로세스의 몫은 지운다(pid 가 다시 쓰이면 남을 뿐 해는 없다).
    하드 링크는 쓰는 fd 를 열지 않는다. 같은 폴더 아래라 링크가 안 되는 일은 드물고, 그때는
    복사한다."""
    held = target_dir() / HELD_DIR
    me = os.getpid()
    if held.is_dir():
        for entry in held.iterdir():
            if entry.name.isdigit() and int(entry.name) != me and not _alive(int(entry.name)):
                shutil.rmtree(entry, ignore_errors=True)
    mine = held / str(me)
    mine.mkdir(parents=True, exist_ok=True)
    path = mine / built.name
    path.unlink(missing_ok=True)
    try:
        os.link(built, path)
    except OSError:
        shutil.copy2(built, path)
    return path


def release_binary(request: object | None = None) -> Path:
    """`cargo build --release --locked` 로 만든 `rcmw` 의 이 프로세스 몫(세션에 한 번 빌드).

    cargo 가 다시 놓는 `release/rcmw` 를 그대로 주면 다른 워커의 빌드가 그 파일을 지우는 순간
    이 프로세스의 실행 · 확인과 겹친다(`FileNotFoundError` · 「no rcmw at」, P2-4). 그래서 빌드와
    같은 잠금 아래에서 하드 링크를 떠 그 경로를 준다."""
    if "release" not in _HELD:
        _mark_slow(request)
        with build_lock():
            _checked(("build", "--release", "--locked"))
            built = target_dir() / "release" / BINARY_NAME
            assert built.is_file(), f"no rcmw at {built}"
            _HELD["release"] = _hold(built)  # mutcheck: m5u-release-binary-not-held
    return _HELD["release"]


def cargo_test(filter_prefix: str, request: object | None = None) -> tuple[int, str]:
    """`cargo test --locked -- <filter_prefix>` 의 (passed 합, 출력). 시험 바이너리 빌드는 세션에
    한 번이다(`--no-run`)."""
    _once("test", ("test", "--locked", "--no-run"), request)
    done = cargo("test", "--locked", "--", filter_prefix)
    output = done.stdout + done.stderr
    if done.returncode != 0:
        return -1, output
    return passed_count(output), output
