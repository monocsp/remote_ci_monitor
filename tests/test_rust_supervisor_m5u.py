"""`rcmw supervise` 가 Python 감독자의 argv 계약을 그대로 지킨다(M5u PR2 · RW6 · F4 · F5 · F51).

`tests/test_job_supervisor_m5tb.py` 의 argv 계약 시험 일곱(`run_sup` · `spawn_parent` 로 띄우는
`:130` · `:145` · `:156` · `:164` · `:174` · `:242` · `:264`)을 같은 단언으로
`[rcmw, "supervise", …]` 에 건다. 그 파일은 한 줄도 바꾸지 않는다. 시작 확인과 Popen 창의 훅
(`:204` · `:212`)은 명령 줄로 닿지 않으므로 cargo 의 `#[cfg(test)]` 시험(`rl52_a_…` · `rl51_a_…`)이
맡고, 여기서는 그 시험이 실제로 돌았는지(N > 0) 본다(§7.2). 감독자를 감싸는 러너 쪽은 PR3 이다.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any

import pytest

import rust_tool
from remote_ci_monitor import job_supervisor

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

MARK = job_supervisor.NOT_STARTED_MARKER


@pytest.fixture
def rcmw(request) -> str:
    return str(rust_tool.release_binary(request))


# ── test_job_supervisor_m5tb.py 의 도우미와 같은 것 ──────────────────────────────


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # 좀비는 죽은 것으로 본다
        out = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False
        ).stdout.strip()
    except OSError:
        return True
    return bool(out) and not out.startswith("Z")


def wait_dead(pid: int, seconds: float) -> float | None:
    """죽을 때까지 기다린 초. 그 안에 안 죽으면 None."""
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        if not alive(pid):
            return time.monotonic() - began
        time.sleep(0.02)
    return None


def read_pid(path: Path, seconds: float = 5.0) -> int:
    for _ in range(int(seconds / 0.02)):
        if path.exists() and path.read_text().strip():
            return int(path.read_text().strip())
        time.sleep(0.02)
    raise AssertionError(f"no pid in {path}")


def kill_quietly(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def py_cmd(tmp_path: Path, name: str, body: str) -> list[str]:
    p = tmp_path / f"{name}.py"
    p.write_text(textwrap.dedent(body), encoding="utf-8")
    return [sys.executable, str(p)]


#: 자식 하나를 남기는 명령 — `test_job_supervisor_m5tb.LEAVES_A_TERM_IGNORING_CHILD` 와 같다
LEAVES_A_TERM_IGNORING_CHILD = """
    import os, signal, sys, time
    pid = os.fork()
    if pid == 0:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        fd = os.open(os.devnull, os.O_WRONLY)
        os.dup2(fd, 1); os.dup2(fd, 2)
        open({pidfile!r}, "w").write(str(os.getpid()))
        while True:
            time.sleep(0.1)
    signal.signal(signal.SIGTERM, lambda *a: os._exit(0))
    while True:
        time.sleep(0.1)
"""


def run_sup(rcmw: str, args: list[str], cwd: Path, **kw: Any) -> subprocess.CompletedProcess:
    return subprocess.run(
        [rcmw, "supervise", *args],
        cwd=cwd,
        capture_output=True,
        timeout=20,
        start_new_session=True,  # 러너처럼 새 그룹의 리더로 — 감독자의 killpg 가 시험에 닿지 않게
        **kw,
    )


def spawn_parent(
    rcmw: str,
    tmp_path: Path,
    cmd: list[str],
    grace: int,
    *,
    env: dict[str, str] | None = None,
) -> subprocess.Popen:
    """감독자의 부모 노릇을 하는 프로세스 — 시험이 `kill -9` 해서 워커의 죽음을 흉내 낸다.
    `env` 는 부모 · 감독자 · 명령이 받는다."""
    script = tmp_path / "parent.py"
    script.write_text(
        textwrap.dedent(
            f"""
            import os, subprocess, sys, time
            subprocess.Popen(
                [{rcmw!r}, "supervise", "--parent", str(os.getpid()),
                 "--grace", "{grace}", "--", *{cmd!r}],
                start_new_session=True,
            )
            time.sleep(60)
            """
        ),
        encoding="utf-8",
    )
    return subprocess.Popen([sys.executable, str(script)], cwd=tmp_path, env=env)


def kill_group_of(pid: int) -> None:
    """`pid` 가 든 그룹(감독자의 그룹)을 SIGKILL — 하한만 보는 시험의 뒷정리."""
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def alive_after(pid: int, began: float, seconds: float) -> tuple[bool, float]:
    """`began` 에서 `seconds` 뒤에 `pid` 가 살아 있나와 실제로 본 때(초). 부하로 늦게 보면 그
    값이 커진다 — 시험은 하한(grace)과 넉넉히 떨어진 때를 고른다."""
    time.sleep(max(0.0, began + seconds - time.monotonic()))
    return alive(pid), time.monotonic() - began


# ── argv 계약 일곱(같은 단언) ─────────────────────────────────────────────────


def test_rw6_c_rl52_a_wrong_parent_starts_nothing_and_exits_125_with_the_marker(rcmw, tmp_path):
    # RW6 (c) — `test_job_supervisor_m5tb.py:130`
    flag = tmp_path / "ran"
    out = run_sup(rcmw, ["--parent", "1", "--grace", "1", "--", "touch", str(flag)], tmp_path)
    assert out.returncode == 125
    assert out.stdout.startswith(f"{MARK}parent_gone\n".encode())
    assert not flag.exists()


@pytest.mark.parametrize(
    "argv, code",
    [
        (["/nonexistent/rcm-no-such-tool"], "launch_executable_missing"),
        (None, "launch_permission_denied"),
    ],
)
def test_rw6_c_rl52_a_command_that_cannot_start_says_so_with_the_runners_code(
    rcmw, tmp_path, argv, code
):
    # RW6 (c) · (f) 시작 실패는 표지 + 125 로만 — `:145`
    if argv is None:
        f = tmp_path / "not-executable"
        f.write_text("#!/bin/sh\n", encoding="utf-8")
        f.chmod(0o644)
        argv = [str(f)]
    out = run_sup(rcmw, ["--parent", str(os.getpid()), "--grace", "1", "--", *argv], tmp_path)
    assert out.returncode == 125
    assert out.stdout == f"{MARK}{code}\n".encode()


def test_rw6_d_rl52_a_command_that_exits_125_itself_keeps_its_125(rcmw, tmp_path):
    # RW6 (d) — `:156`
    out = run_sup(
        rcmw,
        ["--parent", str(os.getpid()), "--grace", "1", "--", "sh", "-c", "echo hi; exit 125"],
        tmp_path,
    )
    assert out.returncode == 125 and out.stdout == b"hi\n"


def test_rw6_d_rl43_the_command_exit_code_and_signal_pass_through(rcmw, tmp_path):
    # RW6 (d) — `:164`
    me = str(os.getpid())
    assert (
        run_sup(
            rcmw, ["--parent", me, "--grace", "1", "--", "sh", "-c", "exit 7"], tmp_path
        ).returncode
        == 7
    )
    killed = run_sup(
        rcmw, ["--parent", me, "--grace", "1", "--", "sh", "-c", "kill -9 $$"], tmp_path
    )
    assert killed.returncode == -9


def test_rw6_c_rl52_bad_arguments_are_a_launch_failure_not_a_crash(rcmw, tmp_path):
    # RW6 (c) — `:174`
    out = run_sup(rcmw, ["--parent", "x", "--", "true"], tmp_path)
    assert out.returncode == 125 and out.stdout == f"{MARK}launch_failed\n".encode()


@pytest.mark.parametrize("ignores_term", [False, True])
def test_rw6_a_rl43_the_worker_dying_ends_the_command_group(rcmw, tmp_path, ignores_term):
    """(a) 명령이 SIGTERM 을 따르면 0.25 + ε 안에, 무시하면 0.31 + grace 안에 그룹이 사라진다
    — `:242`."""
    pidfile = tmp_path / "cmd.pid"
    trap = "trap '' TERM; " if ignores_term else ""
    cmd = ["sh", "-c", f"{trap}echo $$ > {pidfile}; while :; do sleep 0.1; done"]
    parent = spawn_parent(rcmw, tmp_path, cmd, grace=1)
    try:
        pid = read_pid(pidfile)
        parent.kill()
        parent.wait()
        took = wait_dead(pid, 6)
        assert took is not None, "the command outlived its dead worker"
        # 명세의 상한은 (a) 0.25 + ε · (b) 0.31 + grace(1)다. 부하 여유는 m5tb 시험과 같다
        assert took < (4.0 if ignores_term else 3.0)
    finally:
        parent.kill()
        if pidfile.exists():
            kill_quietly(int(pidfile.read_text()))


def test_rw6_e_rl51_the_supervisor_sweeps_a_term_ignoring_child_after_the_command_ends(
    rcmw, tmp_path
):
    """(e) 워커가 죽은 채: 명령은 SIGTERM 에 곧 끝나지만 SIGTERM 을 무시하는 자식이 남는다.
    감독자가 첫 SIGTERM + grace + 0.5 안에 그룹을 SIGKILL 한다 — `:264`."""
    child = tmp_path / "child.pid"
    cmd = py_cmd(tmp_path, "leaver", LEAVES_A_TERM_IGNORING_CHILD.format(pidfile=str(child)))
    parent = spawn_parent(rcmw, tmp_path, cmd, grace=1)
    pid = read_pid(child)
    try:
        parent.kill()
        parent.wait()
        took = wait_dead(pid, 6)
        assert took is not None, "the child outlived the sweep"
        assert took < 0.31 + 1 + 0.5 + 2.0
    finally:
        kill_quietly(pid)


# ── 엣지 감사(P5 r1)의 GAP ─────────────────────────────────────────────────────


def _ignore_sigchld() -> None:
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)


def test_rw6_d_g2_an_inherited_ignored_sigchld_keeps_the_command_status(rcmw, tmp_path):
    """G2 — 띄운 쪽이 SIGCHLD 를 SIG_IGN 으로 물려주면(exec 뒤에도 남는다) 커널이 끝난 자식을
    바로 거두고 `waitpid` 는 ECHILD 를 낸다. 그 상태를 0 으로 읽으면 실패한 명령이 성공이 된다.
    감독자는 시작 때 SIGCHLD 를 기본으로 되돌리므로 종료 코드와 신호가 그대로 넘어가고, 명령도
    기본 처분을 받는다."""
    me = str(os.getpid())
    for script, want in (("exit 7", 7), ("kill -9 $$", -9), ("exit 0", 0)):
        out = run_sup(
            rcmw,
            ["--parent", me, "--grace", "1", "--", "sh", "-c", script],
            tmp_path,
            preexec_fn=_ignore_sigchld,
        )
        assert out.returncode == want, (script, out)
    probe = py_cmd(
        tmp_path, "sigchld", "import signal; print(signal.getsignal(signal.SIGCHLD).name)"
    )
    out = run_sup(
        rcmw, ["--parent", me, "--grace", "1", "--", *probe], tmp_path, preexec_fn=_ignore_sigchld
    )
    assert (out.returncode, out.stdout) == (0, b"SIG_DFL\n"), out


def test_rw6_c_g3_a_supervisor_that_does_not_lead_its_group_starts_nothing(rcmw, tmp_path):
    """G3 — 감독자는 자기 그룹의 우두머리여야 한다(러너가 새 세션으로 띄운다). 아니면
    `killpg(getpgrp())` 가 부른 쪽의 그룹(워커 포함)을 친다. 그래서 명령을 띄우지 않고 표지
    `not_group_leader` 와 125 로 끝난다. 띄우는 쪽은 자기 세션에서 돌아 이 시험의 그룹에는 어떤
    경우에도 닿지 않는다."""
    flag = tmp_path / "ran"
    launcher = tmp_path / "launcher.py"
    launcher.write_text(
        textwrap.dedent(
            f"""
            import os, subprocess, sys
            done = subprocess.run(
                [{rcmw!r}, "supervise", "--parent", str(os.getpid()), "--grace", "1",
                 "--", "touch", {str(flag)!r}],
            )
            sys.exit(done.returncode)
            """
        ),
        encoding="utf-8",
    )
    out = subprocess.run(
        [sys.executable, str(launcher)],
        cwd=tmp_path,
        capture_output=True,
        timeout=20,
        start_new_session=True,
    )
    assert (out.returncode, out.stdout) == (125, f"{MARK}not_group_leader\n".encode()), out
    assert not flag.exists()


#: 하한 시험의 grace 와 보는 때(초). SIGTERM 과 함께(또는 다음 0.25초 박자에) SIGKILL 하는
#: 감독자는 워커가 죽고 0.6초 안에 그룹을 죽인다. 바른 감독자는 첫 SIGTERM + 5초까지 둔다 —
#: 1초에 보면 부하로 4초 늦어도 판정이 같다
LOWER_BOUND_GRACE = 5
LOWER_BOUND_AT = 1.0


@pytest.mark.parametrize("leaves_child", [False, True])
def test_rw6_a_e_g1_a_term_ignoring_group_lives_until_the_grace_ends(rcmw, tmp_path, leaves_child):
    """G1 — 유예의 하한. 워커가 죽은 뒤 SIGTERM 을 무시하는 명령(`leaves_child=False`, 부모 감시
    고리의 SIGKILL)과 명령이 끝나고 남긴 자식(`True`, 명령 끝 뒤 쓸기의 SIGKILL)은 첫 SIGTERM +
    grace 전에는 살아 있다. 상한은 `test_rw6_a_…` · `test_rw6_e_…` 가 본다."""
    if leaves_child:
        pidfile = tmp_path / "child.pid"
        cmd = py_cmd(tmp_path, "leaver", LEAVES_A_TERM_IGNORING_CHILD.format(pidfile=str(pidfile)))
    else:
        pidfile = tmp_path / "cmd.pid"
        cmd = ["sh", "-c", f"trap '' TERM; echo $$ > {pidfile}; while :; do sleep 0.1; done"]
    parent = spawn_parent(rcmw, tmp_path, cmd, grace=LOWER_BOUND_GRACE)
    pid = read_pid(pidfile)
    try:
        parent.kill()
        parent.wait()
        lives, seen_at = alive_after(pid, time.monotonic(), LOWER_BOUND_AT)
        assert lives, f"killed {seen_at:.2f}s after the worker died, grace {LOWER_BOUND_GRACE}s"
    finally:
        parent.kill()
        kill_group_of(pid)
        kill_quietly(pid)


@pytest.mark.parametrize("ignores_term", [False, True])
def test_rw6_d_g4_a_cancel_sigterm_ends_the_group_with_the_commands_signal(
    rcmw, tmp_path, ignores_term
):
    """G4 — 부모는 살아 있고 러너가 취소로 그룹에 SIGTERM 을 보낸다(`killpg`). SIGTERM 을 따르는
    명령이면 감독자도 곧 SIGTERM 으로 끝난다(-15). 무시하는 명령이면 첫 SIGTERM + grace 전에는
    살아 있고, 그 뒤 감독자가 그룹을 SIGKILL 해 감독자도 SIGKILL 로 끝난다(-9)."""
    pidfile = tmp_path / "cmd.pid"
    trap = "trap '' TERM; " if ignores_term else ""
    cmd = ["sh", "-c", f"{trap}echo $$ > {pidfile}; while :; do sleep 0.1; done"]
    grace = 3
    sup = subprocess.Popen(
        [rcmw, "supervise", "--parent", str(os.getpid()), "--grace", str(grace), "--", *cmd],
        cwd=tmp_path,
        start_new_session=True,
    )
    try:
        pid = read_pid(pidfile)
        os.killpg(sup.pid, signal.SIGTERM)
        began = time.monotonic()
        if ignores_term:
            lives, seen_at = alive_after(pid, began, 1.0)
            assert lives, f"killed {seen_at:.2f}s after the cancel, grace {grace}s"
        code = sup.wait(timeout=grace + 6)
        took = time.monotonic() - began
        assert code == (-signal.SIGKILL if ignores_term else -signal.SIGTERM), code
        assert took < (grace + 3.0 if ignores_term else 3.0), took
        assert wait_dead(pid, 3) is not None, "the command outlived its supervisor"
    finally:
        kill_group_of(sup.pid)
        sup.kill()
        sup.wait()


def _ps_stand_in(bin_dir: Path, kind: str) -> None:
    """`PATH` 하나뿐인 폴더 — 명령이 쓰는 `sh` · `sleep` 과 `ps` 대역(`fails`: 1 로 끝남,
    `hangs`: 끝나지 않음, `missing`: 없음)."""
    bin_dir.mkdir()
    for tool in ("sh", "sleep"):
        (bin_dir / tool).symlink_to(f"/bin/{tool}")
    body = {"fails": "exit 1\n", "hangs": "exec sleep 30\n"}.get(kind)
    if body is not None:
        ps = bin_dir / "ps"
        ps.write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
        ps.chmod(0o755)


@pytest.mark.parametrize("kind", ["fails", "missing", "hangs"])
def test_rw6_e_g5_a_ps_that_cannot_count_the_group_means_members_are_left(rcmw, tmp_path, kind):
    """G5 — 명령 끝 뒤 쓸기에서 `ps` 를 못 돌리거나(없음) 실패하거나 5초 안에 안 끝나면 감독자는
    그룹에 멤버가 남았다고 본다(안전한 쪽). 취소의 SIGTERM 에 명령이 곧 끝나도 감독자는 첫
    SIGTERM + grace 까지 남았다가 그룹을 SIGKILL 해 SIGKILL 로 끝난다(-9). 「남지 않았다」로
    읽으면 명령과 같은 SIGTERM 으로 곧 끝난다(-15) — `hangs` 는 끝나는 때가 같아 신호로 가른다."""
    bin_dir = tmp_path / "bin"
    _ps_stand_in(bin_dir, kind)
    pidfile = tmp_path / "cmd.pid"
    cmd = ["sh", "-c", f"echo $$ > {pidfile}; while :; do sleep 0.1; done"]
    grace = 3
    sup = subprocess.Popen(
        [rcmw, "supervise", "--parent", str(os.getpid()), "--grace", str(grace), "--", *cmd],
        cwd=tmp_path,
        env={**os.environ, "PATH": str(bin_dir)},
        start_new_session=True,
    )
    try:
        pid = read_pid(pidfile)
        os.killpg(sup.pid, signal.SIGTERM)
        began = time.monotonic()
        assert wait_dead(pid, 3) is not None, "the command ignored the cancel"
        time.sleep(max(0.0, began + 1.0 - time.monotonic()))
        assert sup.poll() is None, f"the supervisor ended at once: ps {kind}"
        # 상한: grace 뒤의 박자, `hangs` 면 `ps` 의 5초 상한 뒤
        assert sup.wait(timeout=grace + 8) == -signal.SIGKILL, f"ps {kind}"
    finally:
        kill_group_of(sup.pid)
        sup.kill()
        sup.wait()


# ── (f) 잡 env 는 명령에 그대로, 감독자의 동작은 그대로 ──────────────────────────


#: 잡 env 가 감독자의 동작을 바꾸려는 값들(RW6 (f)). Python 감독자는 `-I` 로 `PYTHON*` 을 버린다
HOSTILE_ENV = {
    "RCM_TEST_LOG_BATCH_BYTES": "1",
    "RCM_SUPERVISOR_POLL_SECONDS": "60",
    "RUST_BACKTRACE": "full",
    "RUST_LOG": "trace",
    "LD_PRELOAD": "/nonexistent/librcm-hostile.so",
    "LD_LIBRARY_PATH": "/nonexistent",
    # macOS 의 로더 env. 없는 라이브러리를 끼우는 `DYLD_INSERT_LIBRARIES` 는 넣지 않는다 — dyld 가
    # 감독자의 코드보다 먼저 프로세스를 끝내므로 감독자가 어떻게 할 수 있는 값이 아니다
    "DYLD_LIBRARY_PATH": "/nonexistent",
    "DYLD_FALLBACK_LIBRARY_PATH": "/nonexistent",
    "DYLD_FRAMEWORK_PATH": "/nonexistent",
}


def test_rw6_f_the_job_env_reaches_the_command_and_changes_nothing_in_the_supervisor(
    rcmw, tmp_path
):
    env = {**os.environ, **HOSTILE_ENV}
    # 시작 확인은 그대로 — 표지 바이트와 125
    out = run_sup(rcmw, ["--parent", "1", "--grace", "1", "--", "true"], tmp_path, env=env)
    assert (out.returncode, out.stdout) == (125, f"{MARK}parent_gone\n".encode())
    # 명령은 잡 env 를 하나도 잃지 않고 받는다
    dump = tmp_path / "env.json"
    cmd = py_cmd(
        tmp_path, "dump", f"import json, os; json.dump(dict(os.environ), open({str(dump)!r}, 'w'))"
    )
    out = run_sup(
        rcmw, ["--parent", str(os.getpid()), "--grace", "1", "--", *cmd], tmp_path, env=env
    )
    assert out.returncode == 0, out
    seen = json.loads(dump.read_text())
    assert {k: seen.get(k) for k in HOSTILE_ENV} == HOSTILE_ENV
    # 시험 훅은 명령 줄로 닿지 않는다 — 모르는 플래그는 미시작
    for flag in ("--before-check", "--before-popen", "--poll"):
        out = run_sup(rcmw, [flag, "x", "--parent", "1", "--grace", "1", "--", "true"], tmp_path)
        assert (out.returncode, out.stdout) == (125, f"{MARK}launch_failed\n".encode()), flag


def test_rw6_f_a_hostile_job_env_does_not_change_the_supervisors_timing(rcmw, tmp_path):
    """RW6 (f) 의 시간 단언 — 잡 env 의 `RCM_SUPERVISOR_POLL_SECONDS=60` 은 감독자의 박자(0.25초)를
    바꾸지 않는다. 그 env 를 받은 감독자도 워커가 죽으면 3초 안에 명령의 그룹을 끝낸다. 박자가
    60초가 되었다면 60초 동안 아무도 끝내지 않는다."""
    pidfile = tmp_path / "cmd.pid"
    cmd = ["sh", "-c", f"echo $$ > {pidfile}; while :; do sleep 0.1; done"]
    parent = spawn_parent(rcmw, tmp_path, cmd, grace=1, env={**os.environ, **HOSTILE_ENV})
    try:
        pid = read_pid(pidfile)
        parent.kill()
        parent.wait()
        took = wait_dead(pid, 6)
        assert took is not None and took < 3.0, took
    finally:
        parent.kill()
        if pidfile.exists():
            kill_group_of(int(pidfile.read_text()))


#: 명령이 fd 3 이상을 하나라도 가졌나 — 열린 것의 목록을 표준 출력에 JSON 으로
FD_PROBE = """
import json, os
held = []
for fd in range(3, 256):
    try:
        os.fstat(fd)
    except OSError:
        continue
    held.append(fd)
print(json.dumps(held))
"""


def test_rw6_f_the_command_gets_fds_0_1_2_only(rcmw, tmp_path):
    """명령은 0 · 1 · 2 만 받는다(Python `Popen(close_fds=True)` 와 같다, m5u F17). 감독자가
    close-on-exec 없이 물려받은 fd(여기서는 파이프 둘)는 명령에 닿지 않는다."""
    r, w = os.pipe()
    try:
        out = run_sup(
            rcmw,
            [
                "--parent",
                str(os.getpid()),
                "--grace",
                "1",
                "--",
                *py_cmd(tmp_path, "fds", FD_PROBE),
            ],
            tmp_path,
            pass_fds=(r, w),
        )
    finally:
        os.close(r)
        os.close(w)
    assert out.returncode == 0, out
    assert json.loads(out.stdout) == [], out.stdout


# ── 훅 둘과 상수는 cargo 시험이 맡는다(N ≥ 기대 수, §7.2) ─────────────────────────


@pytest.mark.parametrize(
    "prefix, expected",
    [
        ("supervise::tests::rl52_a_", 2),  # 시작 확인 전 SIGTERM · 틀린 부모 — `:204` · `:130`
        ("supervise::tests::rl51_a_", 1),  # Popen 창의 SIGTERM — `:212`
        ("supervise::tests::rl52_constants_", 1),  # 상수 대조 — `:113`
        ("supervise::tests::rl52_parse_", 4),  # argv 읽기 — `:174`
        ("supervise::tests::rw6_d_wait_", 2),  # 거둔 상태를 모를 때 — P3 1라운드 LOW
        ("supervise::tests::rw6_f_fds_", 2),  # 명령이 물려받는 fd — P3 1라운드 LOW
        ("supervise::tests::rw6_clock_", 1),  # Python 과 같은 단조 시계 — P3 1라운드 LOW
    ],
)
@pytest.mark.slow
def test_rw6_rw27_the_cargo_supervisor_tests_ran_and_passed(request, prefix, expected):
    """접두어마다 cargo 시험이 기대 수만큼 돌고 통과했다. 「0 보다 크다」만 보면 시험 하나가
    `#[ignore]` 로 빠지거나 이름이 바뀌어 필터를 벗어나도 초록이다(변이
    `rs-supervisor-cargo-test-dropped`)."""
    passed, output = rust_tool.cargo_test(prefix, request)
    assert passed >= expected, output[-3000:]
