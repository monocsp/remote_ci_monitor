"""Rust 워커가 서버가 내준 `rcmw` 로 서버 버전을 따라간다.

M5u PR6 · RW20 · RW21 · RL12 (b) · RL32.

`tests/test_e2e_worker_m5q.py` 의 여섯과 `tests/test_e2e_worker_outbox_m5tb.py` 의 RL12 (b) 는
설치본 wheel 따라가기를 쓰므로 Rust 선택기로 돌 수 없다(F53). 여기의 시험이 같은 시나리오를 Rust
의 길로 대신한다(`tests/conftest.py` 의 `RUST_REPLACED`). 그 길은 이렇다. 드레인(또는 기동 등록의
버전 409) 뒤 Rust 가 넘기기 문서의 `restart` 로 같은 PID 를 설치본 앞단으로 exec 한다. 앞단이 ①
에서 새 버전 wheel 을 따라가고, 새 버전 앞단이 서버가 내준 새 `rcmw` 를 받아 다시 exec 한다.

- 서버는 pytest 안의 진짜 `WorkerServer`(m5q 의 `Stack`)다. `[server] worker_binaries_dir` 에 버전
  마다 `rcmw` 와 `SHA256SUMS` 를 둔다. 둘째 · 셋째 버전의 `rcmw` 는 `rust/` 를 대상 폴더 안에 떠서
  `Cargo.toml` · `Cargo.lock` 의 `rcmw` 버전만 바꿔 릴리스 프로필로 빌드한다(`versioned_rcmw`).
- 워커 env 에는 `RCM_WORKER_RUST_BINARY` 가 없다(§4.1 의 예외). env 가 따라가기 캐시를 이기므로
  두면 둘째 버전 서버 앞에서 옛 바이너리로 종료 2 가 난다. 「진짜 Rust」 확인의 기대 파일은
  서버가 내준 캐시 파일 `$XDG_CACHE_HOME/rcm/workers/<sha256 앞 16자>/rcmw` 이고 sha256 은 서버가
  준 값이다.
- 서버가 내주는 `rcmw` 는 `SERVED_TARGETS`(macOS Apple silicon)뿐이다. 다른 머신의 Rust 워커는
  `rust_binary` 가 없으면 종료 2 로 멈춘다. 그래서 그 밖의 머신에서는 `stack` 을 쓰는 시험을
  건너뛴다. 그 멈춤은 `tests/test_worker_binaries_m5u.py` 가 어느 머신에서나 본다.
- 감독자 흉내 · 프리셋 · 대기 도우미는 m5q 의 것을 그대로 쓴다. 워커 로그에 `panicked at` 과
  `Traceback` 이 없어야 한다.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

import rust_tool
from follow_helpers import INSTALLED, NEW, NEW2, child_env, entries, make_bootloader
from remote_ci_monitor import follow, remote_worker
from remote_ci_monitor import worker_binaries as wb
from remote_ci_monitor.core.model import QUEUED, SUCCEEDED
from remote_ci_monitor.server import ApiError
from test_cli_worker import WORKER
from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV, check_real_worker
from test_e2e_worker_m5q import (
    DRAINING,
    FALLBACK,
    Stack,
    Supervisor,
    add_presets,
    assert_remove_line_once,
    command_of,
    job_log,
    wait_for,
)

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

TARGET = wb.SERVED_TARGETS[0]
#: Rust 워커가 기동할 때 남기는 첫 줄의 머리(`rust/rcmw/src/worker.rs` — Python 과 같은 꼴)
BANNER = "[rcm worker] rcm worker build-02 · pool linux"


# ── 버전마다의 rcmw ─────────────────────────────────────────────────────────────────────


def _patched(text: str, pattern: str, version: str) -> str:
    out, n = re.subn(pattern, lambda m: m.group(1) + version + '"', text, count=1, flags=re.M)
    assert n == 1, pattern
    return out


#: 이 프로세스가 판마다 빌드해 둔 몫 — 판 하나에 cargo 한 번
_VERSIONED: dict[str, Path] = {}


def versioned_rcmw(version: str) -> Path:
    """`version` 을 `--version` 과 등록 `version` 으로 내는 릴리스 프로필 `rcmw`.

    설치본 버전이면 `rust_tool.release_binary()` 그대로다. 다른 버전은 `rust/`(대상 폴더 빼고)를
    `<target>/rcm-version-src-<v>/` 에 떠서 `rcmw/Cargo.toml` 과 `Cargo.lock` 의 `rcmw` 항목 버전만
    바꾸고 `--locked` 로 빌드한다. 툴체인은 `rust/` 의 `rust-toolchain.toml` 이다(cargo 는 `rust/`
    에서 돈다). 빌드는 대상 폴더의 잠금 아래이고, 그 잠금 안에서 이 프로세스 몫의 하드 링크를 떠
    준다 — 다른 xdist 워커의 빌드가 파일을 다시 놓아도 이 경로는 그대로다.

    판마다 프로세스 안에서 한 번만 빌드한다(`_VERSIONED`). 끝난 프로세스의 몫
    (`rcm-pytest-held-versions/<pid>/`)은 `rust_tool._hold` 처럼 지우고, 빌드에만 쓰는 사본
    `rcm-version-src-<v>/` 는 빌드 뒤에 지운다(P6-1 P3-L (e))."""
    if version == INSTALLED:
        return rust_tool.release_binary()
    if version in _VERSIONED:
        return _VERSIONED[version]
    target = rust_tool.target_dir()
    src = target / f"rcm-version-src-{version}"
    out = target / f"rcm-version-{version}"
    with rust_tool.build_lock():
        held_dir = target / "rcm-pytest-held-versions"
        for entry in held_dir.iterdir() if held_dir.is_dir() else ():
            pid = int(entry.name) if entry.name.isdigit() else os.getpid()
            if pid != os.getpid() and not rust_tool._alive(pid):
                shutil.rmtree(entry, ignore_errors=True)
        shutil.copytree(
            rust_tool.RUST_DIR, src, ignore=shutil.ignore_patterns("target"), dirs_exist_ok=True
        )
        toml = src / "rcmw" / "Cargo.toml"
        toml.write_text(_patched(toml.read_text(), r'^(version = ")[^"]+"', version))
        lock = src / "Cargo.lock"
        lock.write_text(_patched(lock.read_text(), r'(name = "rcmw"\nversion = ")[^"]+"', version))
        rust_tool._checked(
            (
                "build",
                "--release",
                "--locked",
                "--manifest-path",
                str(src / "Cargo.toml"),
                "--target-dir",
                str(out),
            )
        )
        built = out / "release" / "rcmw"
        mine = target / "rcm-pytest-held-versions" / str(os.getpid()) / version
        mine.mkdir(parents=True, exist_ok=True)
        held = mine / "rcmw"
        held.unlink(missing_ok=True)
        try:
            os.link(built, held)
        except OSError:
            shutil.copy2(built, held)
        shutil.rmtree(src, ignore_errors=True)
    _VERSIONED[version] = held
    return held


# ── 하네스 ──────────────────────────────────────────────────────────────────────────────


class RustStack(Stack):
    """m5q 의 `Stack` 에 `worker_binaries_dir` 와 Rust 구현 env 를 더한 것."""

    def __init__(self, tmp: Path, boot: Any):
        super().__init__(tmp, boot)
        self.binaries = tmp / "binaries"
        self.binaries.mkdir()
        self.srv.cfg.server.worker_binaries_dir = str(self.binaries)
        self.shas: dict[str, str] = {}
        #: 받아들인 등록마다 (워커 이름, 본문) — 세션 id 와 `previous_sessions` 를 본다
        self.bodies: list[tuple[str, dict[str, Any]]] = []
        counted = self.srv.app.worker_register

        def register(token: Any, body: Any) -> Any:
            out = counted(token, body)
            if isinstance(body, dict):
                self.bodies.append((token.name, dict(body)))
            return out

        self.srv.app.worker_register = register  # type: ignore[method-assign]

    def sessions_of(self, name: str, version: str) -> list[dict[str, Any]]:
        """`name` 이 `version` 으로 받아들여진 등록 본문들."""
        return [b for n, b in self.bodies if n == name and b.get("version") == version]

    def spawn_python(self, log: Path, name: str) -> subprocess.Popen:
        """같은 서버 · 같은 풀의 Python 워커(설치본 앞단, 구현 env 없음). 다른 머신처럼 자기
        HOME · 캐시 · data_dir 를 쓴다."""
        env = child_env(
            self.tmp / f"py-{name}",
            self.boot,
            RCM_WORKER_TOKEN=self.srv.tokens[name],
            PYTHONUNBUFFERED="1",
        )
        argv = self.argv()
        argv[argv.index("--data") + 1] = str(self.tmp / f"worker-data-{name}")
        f = log.open("ab")
        p = subprocess.Popen(argv, env=env, stdout=f, stderr=subprocess.STDOUT, cwd=str(self.tmp))
        f.close()
        self.procs.append(p)
        return p

    def serve(self, version: str) -> str:
        """`version` 의 `rcmw` 를 서버 폴더에 둔다(운영자가 릴리스 자산을 놓듯이). sha256 을
        돌려준다."""
        data = versioned_rcmw(version).read_bytes()
        d = self.binaries / version / TARGET
        d.mkdir(parents=True, exist_ok=True)
        (d / "rcmw").write_bytes(data)
        (d / "rcmw").chmod(0o755)
        sha = hashlib.sha256(data).hexdigest()
        (self.binaries / version / wb.SUMS_NAME).write_text(f"{sha}  {TARGET}/rcmw\n")
        self.shas[version] = sha
        return sha

    def env(self) -> dict[str, str]:
        env = super().env()
        env[WORKER_IMPL_ENV] = "rust"
        env.pop(WORKER_BINARY_ENV, None)  # 서버가 내준 캐시가 이겨야 한다(§4.1 의 예외)
        return env

    @property
    def cache(self) -> Path:
        return Path(os.path.realpath(self.tmp / "cache")) / "rcm" / wb.CACHE_DIR

    def cached(self, version: str) -> Path:
        return self.cache / self.shas[version][:16] / "rcmw"

    @property
    def binary_gets(self) -> int:
        return sum(1 for p in self.paths if p.startswith(wb.ROUTE))

    def assert_rust(self, pid: int, version: str) -> None:
        """그 pid 가 서버가 내준 `version` 의 캐시 파일로 돈다 — 진짜 Rust(RW26 (c)). 그 파일의
        sha256 은 서버가 준 값이다."""
        want = self.cached(version)
        assert hashlib.sha256(want.read_bytes()).hexdigest() == self.shas[version]
        check_real_worker(pid, {WORKER_IMPL_ENV: "rust", WORKER_BINARY_ENV: str(want)})
        cmd = command_of(pid)
        assert "rcmw run --handoff-fd" in cmd and f"worker --server {self.url}" in cmd, cmd


def clean_log(text: str) -> None:
    assert "panicked at" not in text and "Traceback" not in text, text[-4000:]


def assert_previous_session(stack: RustStack, name: str = WORKER) -> None:
    """RW21 — 따라간 뒤 서버가 내준 새 rcmw 가 새 세션이고, 드레인 전 세션은 새 등록의
    `previous_sessions` 에 오른다."""
    old = stack.sessions_of(name, INSTALLED)
    new = stack.sessions_of(name, NEW)
    assert len(old) == 1 and len(new) == 1, stack.bodies
    before, after = old[0]["worker_session_id"], new[0]["worker_session_id"]
    assert before != after, stack.bodies
    assert before in new[0].get("previous_sessions", []), new[0]


def _dead_pid() -> int:
    """막 끝나 거둔 자식의 pid — 살아 있지 않다."""
    p = subprocess.Popen(["/usr/bin/true"])
    p.wait()
    assert not rust_tool._alive(p.pid)
    return p.pid


def test_rw21_versioned_rcmw_builds_each_version_once_and_clears_what_dead_runs_left(
    monkeypatch, tmp_path
):
    # P6-1 P3-L (e) — 판마다 프로세스 안에서 한 번만 빌드하고(부를 때마다 cargo 를 다시 돌지
    # 않는다), 끝난 프로세스의 `rcm-pytest-held-versions/<pid>/` 와 빌드에만 쓰는
    # `rcm-version-src-<v>/` 는 남기지 않는다(`rust_tool._hold` 와 같은 규칙). cargo 는 가짜다
    rust = tmp_path / "rust"
    (rust / "rcmw").mkdir(parents=True)
    (rust / "rcmw" / "Cargo.toml").write_text('[package]\nname = "rcmw"\nversion = "0.0.1"\n')
    (rust / "Cargo.lock").write_text('[[package]]\nname = "rcmw"\nversion = "0.0.1"\n')
    target = tmp_path / "target"
    builds: list[tuple[str, ...]] = []

    def fake_cargo(args: tuple[str, ...]) -> None:
        out = Path(args[args.index("--target-dir") + 1]) / "release"
        out.mkdir(parents=True, exist_ok=True)
        (out / "rcmw").write_bytes(b"rcmw " + args[args.index("--manifest-path") + 1].encode())
        builds.append(args)

    monkeypatch.setattr(rust_tool, "RUST_DIR", rust)
    monkeypatch.setattr(rust_tool, "target_dir", lambda: target)
    monkeypatch.setattr(rust_tool, "_checked", fake_cargo)
    monkeypatch.setitem(globals(), "_VERSIONED", {})
    dead = target / "rcm-pytest-held-versions" / str(_dead_pid())
    (dead / "99.9.1").mkdir(parents=True)
    (dead / "99.9.1" / "rcmw").write_bytes(b"old")
    first = versioned_rcmw("99.9.1")
    second = versioned_rcmw("99.9.1")
    other = versioned_rcmw("99.9.2")
    assert first == second and first != other
    assert len(builds) == 2, builds  # 판마다 한 번
    assert first.read_bytes().startswith(b"rcmw ") and os.getpid() == int(first.parent.parent.name)
    assert not dead.exists(), "a dead run's hold stays"
    assert sorted(p.name for p in target.glob("rcm-version-src-*")) == []


@pytest.fixture(scope="module")
def bootloader(tmp_path_factory):
    return make_bootloader(tmp_path_factory.mktemp("boot") / "venv")


@pytest.fixture
def stack(tmp_path, bootloader):
    here = wb.host_target()
    if here not in wb.SERVED_TARGETS:
        pytest.skip(
            "a Rust worker follows the server only with the rcmw the server hands out, and that is "
            f"published for {', '.join(wb.SERVED_TARGETS)} only (docs/configuration.md); "
            f"this machine is {here}"
        )
    s = RustStack(tmp_path, bootloader)
    yield s
    s.close()


# ── m5q 여섯의 Rust 판 ─────────────────────────────────────────────────────────────────


@pytest.mark.slow
def test_rw21_rust_follows_on_start_in_the_same_process(stack, tmp_path):
    # m5q `test_worker_follows_on_start_in_the_same_process` 의 Rust 판 — 서버가 처음부터 새
    # 버전이다. 설치본 앞단이 ① 에서 새 wheel 을 따라가고, 새 앞단이 서버가 내준 새 rcmw 를 받아
    # 같은 PID 로 exec 한다
    stack.serve(NEW)
    stack.bump(NEW)
    log = tmp_path / "worker.log"
    p = stack.spawn(log)
    stack.wait_registered(NEW)
    assert p.poll() is None, log.read_text()
    stack.assert_rust(p.pid, NEW)
    assert stack.registers == [NEW]
    assert stack.health == 1, stack.paths  # m5q 와 같다 — ① 의 한 번
    assert stack.client == 1 and stack.binary_gets == 1, stack.paths
    text = log.read_text()
    assert f"rcm: following server v{NEW} (installed v{INSTALLED})" in text
    assert BANNER in text
    clean_log(text)


@pytest.mark.slow
def test_rw21_rl32_rust_follows_a_409_in_the_same_process(stack, tmp_path):
    # m5q `test_worker_follows_a_409_in_the_same_process` 의 Rust 판 — ① 은 같은 버전을 봤고
    # Rust 의 기동 등록 직전에 서버가 올라갔다. Rust 가 `restart` 로 설치본을 exec 하고, 설치본이
    # 따라간 새 앞단이 새 rcmw 를 받는다
    stack.serve(INSTALLED)
    stack.serve(NEW)
    stack.before_register.append(lambda: stack.bump(NEW))
    log = tmp_path / "worker.log"
    p = stack.spawn(log)
    stack.wait_registered(NEW)
    assert p.poll() is None, log.read_text()
    stack.assert_rust(p.pid, NEW)
    assert stack.registers == [INSTALLED, NEW]
    assert stack.health == 2, stack.paths  # m5q 와 같다 — 첫 ① · 409 뒤 설치본의 ①
    assert stack.client == 1 and stack.binary_gets == 2, stack.paths
    text = log.read_text()
    assert f"[rcm worker] register: server runs v{NEW} — following" in text
    assert "install the same release" not in text
    clean_log(text)


@pytest.mark.slow
def test_rw21_rl32_followed_rust_restarts_through_the_installed_rcm_on_a_409(stack, tmp_path):
    # m5q `test_followed_child_restarts_through_the_installed_rcm_on_a_409` 의 Rust 판 — 따라간
    # 새 앞단이 띄운 rcmw 의 등록 직전에 서버가 또 바뀐다. Rust 가 설치본으로 exec 하고, 설치본이 ①
    # 부터 해서 셋째 버전의 앞단과 rcmw 가 된다. 감독자 없이 같은 프로세스다
    stack.serve(NEW)
    stack.serve(NEW2)
    stack.bump(NEW)
    stack.before_register.append(lambda: stack.bump(NEW2))
    log = tmp_path / "worker.log"
    p = stack.spawn(log)
    stack.wait_registered(NEW2)
    assert p.poll() is None, log.read_text()
    stack.assert_rust(p.pid, NEW2)
    assert stack.registers == [NEW, NEW2]
    assert stack.client == 2, stack.paths
    text = log.read_text()
    assert f"[rcm worker] register: server runs v{NEW2} — following" in text
    assert "install the same release" not in text
    clean_log(text)


@pytest.mark.slow
def test_rw21_rust_front_does_not_enter_a_broken_cache_again(stack, tmp_path):
    # m5q `test_broken_cache_is_not_entered_again` 의 Rust 판 — 표지는 있고 코드가 깨진 폴더.
    # 첫 실행은 BOOT 가 `.bad` 를 남기고 설치본으로 돌아간다. 설치본 앞단은 서버가 내주는 rcmw 가
    # 다른 버전이라 받지 않고 Python 의 409 와 같은 문장으로 종료 2. 다음 실행은 그 폴더로 들어가지
    # 않고 이유를 말한다. wheel 도 rcmw 도 다시 받지 않고 트레이스백 · 패닉이 없다
    stack.serve(NEW)
    stack.bump(NEW)
    root = Path(os.path.realpath(tmp_path / "cache")) / "rcm"
    health = stack.srv.app.health()[1]
    key = follow.normalize_server(stack.url)
    entry = follow.fetch(key, None, follow.parse_health(key, health, now=time.time()), root=root)
    (entry.path / "remote_ci_monitor" / "cli.py").unlink()
    fetched_before = stack.client
    first = stack.run()
    assert first.returncode == 2, first.stdout + first.stderr
    assert FALLBACK in first.stderr
    assert "· not following: the cached client did not load" in first.stderr
    assert (entry.path / ".bad").exists()
    remove = f"rcm: remove {entry.path} to fetch it again"
    assert_remove_line_once(first.stderr, remove)
    second = stack.run()
    assert second.returncode == 2, second.stdout + second.stderr
    assert FALLBACK not in second.stderr
    assert f"· not following: the cached client v{NEW} did not load before" in second.stderr
    assert_remove_line_once(second.stderr, remove)
    assert "— following" not in second.stderr
    for r in (first, second):
        assert "Traceback" not in r.stderr and "panicked at" not in r.stderr
        assert f"worker version {INSTALLED}, server {NEW} — install the same release" in r.stderr
    assert stack.client == fetched_before
    assert len(entries(stack.clients)) == 1
    # 다른 버전의 rcmw 는 머리만 보고 받지 않는다 — 캐시에 바이너리가 없다
    assert not any(p.is_file() for p in stack.cache.rglob("*")) if stack.cache.is_dir() else True


@pytest.mark.slow
def test_rw21_a_rust_drain_restarts_in_the_same_process_without_losing_the_job(stack, tmp_path):
    # m5q `test_drain_restarts_in_the_same_process_without_losing_the_job` 의 Rust 판 — 서버가
    # 올라가면 Rust 가 도는 잡을 끝까지 보고한 뒤 같은 PID 로 설치본을 exec 하고, 설치본이 따라간
    # 새 앞단이 새 rcmw 를 받아 새 버전으로 등록한다. 감독자가 띄운 횟수는 1. 드레인 뒤에 넣은 잡은
    # 다시 뜬 Rust 가 집고, 그 잡의 환경에 따라가기 변수와 재실행 시각이 없다. 300초 창 안의 다음
    # 버전 변경은 드레인하지 않는다(RW21 (c))
    marks = tmp_path / "marks"
    marks.mkdir()
    add_presets(stack, marks)
    stack.serve(INSTALLED)
    stack.serve(NEW)
    log = tmp_path / "worker.log"
    sup = Supervisor(stack, log)
    try:
        stack.wait_registered(INSTALLED)
        p = sup.spawned[0]
        stack.assert_rust(p.pid, INSTALLED)
        jid = stack.srv.queued_job(preset="hold")
        wait_for(lambda: (marks / f"started.{jid}").exists(), "hold started", log)
        stack.bump(NEW)
        wait_for(lambda: DRAINING in log.read_text(), "draining", log)
        nxt = stack.srv.queued_job(preset="envdump")
        # 드레인 중에는 새 잡을 집지 않는다 — heartbeat 두 번(1초 주기) 뒤에도 큐에 있다
        beats = sum(1 for x in stack.paths if x == "/worker/heartbeat")
        wait_for(
            lambda: sum(1 for x in stack.paths if x == "/worker/heartbeat") >= beats + 2,
            "two heartbeats while draining",
            log,
        )
        assert stack.srv.store.get_job(nxt).state == QUEUED
        (marks / f"go.{jid}").touch()
        stack.wait_registered(NEW)
        wait_for(lambda: stack.srv.store.get_job(nxt).state == SUCCEEDED, "next job", log)
        job = stack.srv.store.get_job(jid)
        assert job.state == SUCCEEDED, (job.state, job.summary)
        assert job.summary != remote_worker.STOP_SUMMARY
        assert stack.registers == [INSTALLED, NEW]
        assert_previous_session(stack)
        assert len(sup.spawned) == 1 and p.poll() is None, log.read_text()
        stack.assert_rust(p.pid, NEW)
        text = log.read_text()
        order = [
            f"[rcm worker] server runs v{NEW} — {DRAINING}",
            f"[rcm worker] drained — restarting through the installed rcm for v{NEW}",
            f"rcm: following server v{NEW} (installed v{INSTALLED})",
        ]
        at = [text.index(line) for line in order]
        assert at == sorted(at), text
        assert text.count(BANNER) == 2, text
        env = job_log(stack, nxt)
        assert "RCM_JOB_ID=" in env
        assert "RCM_WORKER_RESTARTED_AT" not in env and "RCM_FOLLOWED" not in env
        stack.bump(NEW2)
        wait_for(
            lambda: f"server runs v{NEW2} — not draining: restarted" in log.read_text(),
            "suppressed inside the window",
            log,
        )
        assert log.read_text().count(DRAINING) == 1
        clean_log(log.read_text())
    finally:
        sup.close()


@pytest.mark.slow
def test_rw21_d_rust_follows_the_server_back_down(stack, tmp_path):
    # m5q `test_worker_follows_the_server_back_down` 의 Rust 판 — 새 버전으로 도는 Rust 는 서버와
    # 같으면 드레인하지 않는다. 서버가 설치본 버전으로 내려가면 드레인하고, 다시 실행한 설치본
    # 앞단이 ① 에서 서버와 같음을 보고 설치본 버전의 rcmw 를 받아 그 버전으로 등록한다
    stack.serve(INSTALLED)
    stack.serve(NEW)
    stack.bump(NEW)
    log = tmp_path / "worker.log"
    p = stack.spawn(log)
    stack.wait_registered(NEW)
    stack.assert_rust(p.pid, NEW)
    beats = sum(1 for x in stack.paths if x == "/worker/heartbeat")
    wait_for(
        lambda: sum(1 for x in stack.paths if x == "/worker/heartbeat") >= beats + 2,
        "two heartbeats on the same version",
        log,
    )
    assert DRAINING not in log.read_text()
    stack.bump(INSTALLED)
    stack.wait_registered(INSTALLED)
    assert p.poll() is None, log.read_text()
    stack.assert_rust(p.pid, INSTALLED)
    assert stack.registers == [NEW, INSTALLED]
    assert stack.client == 1, stack.paths
    text = log.read_text()
    assert f"[rcm worker] server runs v{INSTALLED} — {DRAINING}" in text
    clean_log(text)


# ── RL12 (b) 의 Rust 판 ─────────────────────────────────────────────────────────────────


@pytest.mark.slow
def test_rl12_b_rw21_b_rust_drain_exec_report_is_sent_before_the_new_image_registers(
    stack, tmp_path
):
    """`test_e2e_worker_outbox_m5tb.py` RL12 (b) 의 Rust 판 — 드레인 중 끝난 잡의 finish 가 서버
    오류로 60초 안에 못 가면 Rust 는 큐를 디스크에 둔 채 같은 PID 로 설치본을 exec 한다. 새 앞단이
    받은 새 rcmw 가 등록 전에 옛 세션의 큐를 보내고, 잡은 진짜 결과로 닫힌다."""
    marks = tmp_path / "marks"
    marks.mkdir()
    add_presets(stack, marks)
    stack.serve(INSTALLED)
    stack.serve(NEW)
    app = stack.srv.app
    finish, register = app.worker_finish, app.worker_register
    failing = {"on": False}
    events: list[tuple[str, float, Any]] = []

    def worker_finish(token: str, job_id: int, body: Any) -> Any:
        if failing["on"]:
            events.append(("finish", time.monotonic(), 503))
            raise ApiError(503, "busy")
        out = finish(token, job_id, body)
        events.append(("finish", time.monotonic(), 200))
        return out

    def worker_register(token: str, body: Any) -> Any:
        events.append(("register", time.monotonic(), body.get("version")))
        return register(token, body)

    app.worker_finish = worker_finish  # type: ignore[method-assign]
    app.worker_register = worker_register  # type: ignore[method-assign]
    log = tmp_path / "worker.log"
    sup = Supervisor(stack, log)
    try:
        stack.wait_registered(INSTALLED)
        p = sup.spawned[0]
        stack.assert_rust(p.pid, INSTALLED)
        jid = stack.srv.queued_job(preset="hold")
        wait_for(lambda: (marks / f"started.{jid}").exists(), "hold started", log)
        failing["on"] = True
        stack.bump(NEW)
        wait_for(lambda: DRAINING in log.read_text(), "draining", log)
        (marks / f"go.{jid}").touch()
        anyway = f"job #{jid} still not reported — restarting anyway"
        wait_for(lambda: anyway in log.read_text(), "the drain limit", log, timeout=120)
        failing["on"] = False
        stack.wait_registered(NEW, timeout=60)
        job = stack.srv.store.get_job(jid)
        assert job.state == SUCCEEDED and job.exit_code == 0, (job.state, job.summary, events)
        ok = [at for kind, at, st in events if kind == "finish" and st == 200]
        new_reg = [at for kind, at, v in events if kind == "register" and v == NEW]
        assert len(ok) == 1 and new_reg and ok[0] < new_reg[0], events
        assert any(st == 503 for kind, _, st in events if kind == "finish"), events
        assert_previous_session(stack)
        assert len(sup.spawned) == 1 and p.poll() is None, log.read_text()
        stack.assert_rust(p.pid, NEW)
        beats = sum(1 for x in stack.paths if x == "/worker/heartbeat")
        wait_for(
            lambda: sum(1 for x in stack.paths if x == "/worker/heartbeat") >= beats + 2,
            "the new session's heartbeats",
            log,
        )
        assert stack.srv.store.get_job(jid).state == SUCCEEDED
        clean_log(log.read_text())
    finally:
        sup.close()


# ── Q4 (a): 서버에 그 버전의 rcmw 가 없으면 Python 워커로 (RW20 (a)) ─────────────────


@pytest.mark.slow
def test_rw20_a_rust_drains_then_runs_the_python_worker_when_the_server_has_no_rcmw(
    stack, tmp_path
):
    # 결정 365 — 서버를 올렸는데 그 버전의 rcmw 가 없다. 도는 잡은 드레인으로 끝까지 보고되고(lost
    # 0), 같은 PID 가 설치본 → 새 앞단으로 이어진 뒤 서버의 404 `no_worker_binary` 를 듣고 한 줄을
    # 남기고 Python 워커로 같은 서버 버전에 등록한다. 감독자가 띄운 횟수는 1, 등록 고리가 없다
    marks = tmp_path / "marks"
    marks.mkdir()
    add_presets(stack, marks)
    stack.serve(INSTALLED)
    log = tmp_path / "worker.log"
    sup = Supervisor(stack, log)
    try:
        stack.wait_registered(INSTALLED)
        p = sup.spawned[0]
        stack.assert_rust(p.pid, INSTALLED)
        jid = stack.srv.queued_job(preset="hold")
        wait_for(lambda: (marks / f"started.{jid}").exists(), "hold started", log)
        stack.bump(NEW)
        wait_for(lambda: DRAINING in log.read_text(), "draining", log)
        (marks / f"go.{jid}").touch()
        stack.wait_registered(NEW)
        line = f"rcm: no rcmw {NEW} for {TARGET} on the server — running the Python worker"
        wait_for(lambda: line in log.read_text(), "the Python line", log)
        job = stack.srv.store.get_job(jid)
        assert job.state == SUCCEEDED, (job.state, job.summary)
        nxt = stack.srv.queued_job(preset="envdump")
        wait_for(lambda: stack.srv.store.get_job(nxt).state == SUCCEEDED, "next job", log)
        assert stack.registers == [INSTALLED, NEW]
        assert len(sup.spawned) == 1 and p.poll() is None, log.read_text()
        # 같은 PID 가 이제 파이썬이다 — 따라간 새 앞단(BOOT) 그대로
        assert " -P -c " in command_of(p.pid)
        text = log.read_text()
        assert text.count(line) == 1, text
        clean_log(text)
    finally:
        sup.close()


# ── RW20 (c): 한 서버에 두 구현이 섞여 붙는다 ──────────────────────────────────────────

#: 같은 서버의 Python 워커 이름(토큰은 `WorkerServer` 가 만든다)
PY_WORKER = "build-03"


@pytest.mark.slow
def test_rw20_c_python_and_rust_workers_on_one_server_share_the_pool_and_the_decisions(
    stack, tmp_path
):
    # RW20 (c) 「구현이 달라도 같은 풀 · 같은 판정이다」. 같은 서버 버전에 Rust 워커(build-02,
    # 서버가 내준 rcmw)와 Python 워커(build-03, 설치본)가 같은 풀 linux 로 붙는다. 서버는 둘의
    # 등록을 같은 버전으로 받고, 같은 풀의 잡을 둘이 하나씩 집는다. 서버가 올라가면 둘 다 새 잡을
    # 집지 않고 도는 잡을 끝까지 보고한 뒤, 같은 PID 로 새 버전에 다시 등록한다. 드레인 뒤에 넣은
    # 잡은 다시 뜬 쪽이 집는다
    marks = tmp_path / "marks"
    marks.mkdir()
    add_presets(stack, marks)
    stack.serve(INSTALLED)
    stack.serve(NEW)
    logs = {WORKER: tmp_path / "rust.log", PY_WORKER: tmp_path / "python.log"}
    procs = {
        WORKER: stack.spawn(logs[WORKER]),
        PY_WORKER: stack.spawn_python(logs[PY_WORKER], PY_WORKER),
    }
    both = tmp_path / "both.log"

    def version_of(name: str) -> str | None:
        row = stack.srv.store.get_worker(name)
        return row.version if row is not None else None

    def dump() -> None:
        both.write_text("".join(f"── {n}\n{p.read_text()}" for n, p in logs.items()))

    def waiting(cond: Any, what: str, timeout: float = 45) -> None:
        def check() -> bool:
            dump()
            return bool(cond())

        wait_for(check, what, both, timeout=timeout)

    waiting(lambda: all(version_of(n) == INSTALLED for n in logs), f"both registered v{INSTALLED}")
    for name in logs:
        row = stack.srv.store.get_worker(name)
        assert row is not None and row.pool == "linux" and row.version == INSTALLED, row
    stack.assert_rust(procs[WORKER].pid, INSTALLED)
    assert "rcmw" not in command_of(procs[PY_WORKER].pid)
    # 같은 풀의 잡 둘을 둘이 하나씩 집는다(레인 1 씩)
    jobs = [stack.srv.queued_job(preset="hold") for _ in range(2)]
    waiting(lambda: all((marks / f"started.{j}").exists() for j in jobs), "both holds started")
    takers = {stack.srv.store.get_job(j).worker_name for j in jobs}
    assert takers == {WORKER, PY_WORKER}, takers
    # 서버가 올라간다 — 같은 판정: 둘 다 드레인한다
    stack.bump(NEW)
    waiting(lambda: all(DRAINING in p.read_text() for p in logs.values()), "both draining")
    nxt = stack.srv.queued_job(preset="envdump")
    beats = sum(1 for x in stack.paths if x == "/worker/heartbeat")
    waiting(
        lambda: sum(1 for x in stack.paths if x == "/worker/heartbeat") >= beats + 4,
        "heartbeats while both drain",
    )
    assert stack.srv.store.get_job(nxt).state == QUEUED  # 드레인 중에는 어느 쪽도 집지 않는다
    for j in jobs:
        (marks / f"go.{j}").touch()
    waiting(lambda: all(version_of(n) == NEW for n in logs), f"both registered v{NEW}", 60)
    for j in jobs:
        job = stack.srv.store.get_job(j)
        assert job.state == SUCCEEDED, (j, job.state, job.summary)
        assert job.summary != remote_worker.STOP_SUMMARY
    waiting(
        lambda: stack.srv.store.get_job(nxt).state == SUCCEEDED, "the job queued while draining"
    )
    for name, p in procs.items():
        assert p.poll() is None, (name, logs[name].read_text())  # 같은 PID 다
        row = stack.srv.store.get_worker(name)
        assert row is not None and row.pool == "linux" and row.version == NEW, row
        text = logs[name].read_text()
        assert f"[rcm worker] server runs v{NEW} — {DRAINING}" in text, text
        assert "install the same release" not in text
        clean_log(text)
    stack.assert_rust(procs[WORKER].pid, NEW)
    assert " -P -c " in command_of(procs[PY_WORKER].pid)  # Python 은 따라간 BOOT 로 돈다
    assert sorted(stack.registers) == sorted([INSTALLED, INSTALLED, NEW, NEW]), stack.registers
    assert_previous_session(stack, WORKER)
    assert_previous_session(stack, PY_WORKER)
