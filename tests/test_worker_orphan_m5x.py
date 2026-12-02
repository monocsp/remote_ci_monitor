"""M5x PR1 — 고아 판정이 방금 끝난 그룹을 「모름」으로 읽지 않는다(docs/m5x-workplan.md §4.1 ·
§4.2 · §4.10 · §4.11, 결정 429 · 430 · 432 · 445 · 446).

창은 셋이다. (a) 리더가 `_pid_alive` 와 `process_start` 사이에 끝나 거둬진다. (b) 리더가 거두지 않은
좀비로 남아 SIGTERM 의 `killpg` 가 EPERM 이다. (c) 리더는 거둬졌고 그룹에 좀비 · 끝나 가는 멤버만
남는다. 판정은 세 창에서 기다림 몫(`_GoneBudget`, 등록 전 판정 한 번에 2 초 하나)으로 기다린 뒤
판정한다. 확인됨은 ESRCH 를 본 뒤에만 나오고, 산 그룹에는 지금처럼 신호를 보내지 않는다.

실제 좀비를 쓰는 시험은 macOS 에서만 돈다 — 좀비만 든 그룹에 `killpg` 가 EPERM 을 주는 동작(M8)에
기대고 Linux 의 답은 재지 않았다(결정 442). 실제 좀비는 리더를 이 시험 세션 안의 자기
그룹(`process_group=0`)으로, 멤버를 `process_group=<리더>` 로 띄워 만든다. setsid 로 만든 그룹에는
멤버를 넣을 수 없다(F33 (2)). 주입 쌍둥이와 진짜 프로세스 시험은 OS 와 무관하다.

시계는 재려는 판정 호출 바로 앞에서 켠다. 창 (a) 모의는 리더를 거둔 뒤에 켠다 — 프로세스 띄우기 ·
`ps` · 잡 폴더 만들기 · 리더 kill · wait 는 창 밖이다. 부하로 느려진 준비가 거짓 빨강을 내지 않게
(P5 E1). 「기다리지 않음」의 증거는 잠듦 감시(`sleeps == []`)이고, 그 시각 상한 2.0 초는 2 초
기다림과만 가른다. 몫을 나누는 XR38 의 상한 6.0 초는 잡마다 2 초(셋이면 6 초 이상)와 가르고, 잠든
시간의 합은 몫 2 초 안이다. 나머지 상한 5.0 초는 grace 30 초 고리로 갔는지만 가른다. 하한(2.0
초)은 규칙 자체의 기다림이다(§7.1).
"""

from __future__ import annotations

import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import remote_worker as rw
from remote_ci_monitor.config import WorkerConfig
from remote_ci_monitor.remote_worker import RemoteWorker

REAL_KILLPG = os.killpg
GRACE = 30.0  # grace 고리로 간 구현은 5 초 안에 돌아올 수 없다(§7.1)
OLD_START = "linux:1" if sys.platform == "linux" else "ps:Mon Jan  1 00:00:00 2001"

darwin_only = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="real zombies: macOS answers EPERM to killpg on a zombie-only group (M8); "
    "Linux is not measured (decision 442)",
)


# ── 도우미 ──────────────────────────────────────────────────────────────────


class KillpgSpy:
    """`os.killpg` 를 감싼다. 신호 0(살아 있나 보기)은 진짜로 보내고, 그 밖의 신호는 기록한다.
    `refuse_term` 이면 SIGTERM 에 EPERM 을 준다(다른 uid 의 멤버를 흉내 낸다). `deliver` 가
    거짓이면 신호를 보내지 않는다 — 가짜 pgid 를 쓰는 주입 시험이 남의 프로세스를 건드리지 않게."""

    def __init__(self, *, refuse_term: bool = False, deliver: bool = True) -> None:
        self.refuse_term = refuse_term
        self.deliver = deliver
        self.sent: list[tuple[int, float]] = []

    def __call__(self, pgid: int, sig: int) -> None:
        if sig != 0:
            self.sent.append((sig, time.monotonic()))
            if self.refuse_term and sig == signal.SIGTERM:
                raise PermissionError(1, "Operation not permitted")
            if not self.deliver:
                raise ProcessLookupError(3, "No such process")
        REAL_KILLPG(pgid, sig)

    def stops(self) -> list[int]:
        return [s for s, _ in self.sent if s in (signal.SIGTERM, signal.SIGKILL)]


@pytest.fixture
def spy(monkeypatch) -> KillpgSpy:
    s = KillpgSpy()
    monkeypatch.setattr(rw.os, "killpg", s)
    return s


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _kill_group(pgid: int) -> None:
    try:
        REAL_KILLPG(pgid, signal.SIGKILL)
    except OSError:
        pass


def _kill_pid(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def _until(cond, seconds: float, what: str) -> None:
    deadline = time.monotonic() + seconds
    while not cond():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.01)


def _dead_job(root: Path, proc: dict[str, Any], job_id: int = 5) -> Path:
    d = root / "jobs" / str(job_id)
    d.mkdir(parents=True)
    (d / "proc.json").write_text(json.dumps(proc), encoding="utf-8")
    return d


def _start_of(pid: int) -> str:
    for _ in range(100):
        start = rw.process_start(pid)
        if start:
            return start
        time.sleep(0.02)
    raise AssertionError(f"cannot read the start of {pid}")


def _session_leader(argv: list[str]) -> subprocess.Popen:
    """새 세션 · 새 그룹의 리더. 거두는 것은 부른 쪽이다."""
    return subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL)


def _group_with_member(tmp: Path) -> tuple[subprocess.Popen, int]:
    """산 리더(`sleep 30`)와 같은 그룹의 산 멤버(`sleep 30`)."""
    pidfile = tmp / f"member-{secrets.token_hex(3)}.pid"
    leader = _session_leader(["sh", "-c", f"sleep 30 & echo $! > {pidfile}; exec sleep 30"])
    _until(lambda: pidfile.exists() and pidfile.read_text().strip(), 5, "the member pid")
    return leader, int(pidfile.read_text())


def _leaderless_group(tmp: Path) -> tuple[int, int]:
    """리더(pid = pgid)는 끝나 거둬졌고 산 멤버(`sleep 30`)만 남은 그룹(RL31 (b)). (pgid, 멤버)."""
    pidfile = tmp / f"member-{secrets.token_hex(3)}.pid"
    leader = _session_leader(["sh", "-c", f"sleep 30 & echo $! > {pidfile}; exit 0"])
    leader.wait(10)
    return leader.pid, int(pidfile.read_text())


def _main_thread_sleeps(monkeypatch) -> list[float]:
    """이 스레드가 부른 `time.sleep` 을 센다(다른 스레드의 것은 빼고)."""
    real = time.sleep
    me = threading.get_ident()
    seen: list[float] = []

    def sleep(seconds: float) -> None:
        if threading.get_ident() == me:
            seen.append(seconds)
        real(seconds)

    monkeypatch.setattr(rw.time, "sleep", sleep)
    return seen


def _stat(pid: int) -> str:
    out = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        env=dict(os.environ, LC_ALL="C"),
        check=False,
    )
    return out.stdout.strip()


def _wait_zombie(pid: int) -> None:
    _until(lambda: _stat(pid).startswith("Z"), 5, f"{pid} to become a zombie")


class Reaper:
    """`delay` 초 뒤에 자식을 거두고 그 시각을 남긴다."""

    def __init__(self, child: subprocess.Popen, delay: float) -> None:
        self.child = child
        self.at: float | None = None
        self.timer = threading.Timer(delay, self.reap)
        self.timer.daemon = True

    def start(self) -> Reaper:
        self.timer.start()
        return self

    def reap(self) -> None:
        # 시각을 거두기 앞에 남긴다 — 거둔 뒤에 남기면 판정이 그 저장보다 먼저 돌아올 수 있다
        self.at = time.monotonic()
        self.child.wait()

    def now(self) -> None:
        self.timer.cancel()
        if self.at is None:
            self.reap()
        else:
            self.timer.join(5)


def _zombie_member_group() -> tuple[subprocess.Popen, subprocess.Popen, str]:
    """리더(`sleep 30`, 이 시험 세션 안의 자기 그룹)와 같은 그룹의 거두지 않은 좀비 멤버(M8 (2))."""
    leader = subprocess.Popen(["sleep", "30"], process_group=0)
    member = subprocess.Popen(["true"], process_group=leader.pid)
    _wait_zombie(member.pid)
    return leader, member, _start_of(leader.pid)


def _zombie_leader(*members: str) -> tuple[subprocess.Popen, list[subprocess.Popen], str]:
    """거두지 않은 좀비 리더(시작 문자열은 살아 있을 때 읽은 것)와 산 멤버들."""
    leader = subprocess.Popen(["sleep", "30"], process_group=0)
    start = _start_of(leader.pid)
    alive = [subprocess.Popen([m, "30"], process_group=leader.pid) for m in members]
    os.kill(leader.pid, signal.SIGKILL)
    _wait_zombie(leader.pid)
    return leader, alive, start


def _verify(pgid: int) -> str:
    return f"orphan #5: cannot verify process {pgid} — not touching it"


def _no_signal(pgid: int) -> str:
    return f"orphan #5: cannot signal process group {pgid} — not touching it"


LEADER_GONE = "orphan #5: leader gone but its group is alive — not touching it"


# ── 창 (a): 신원을 읽는 사이 리더가 끝남(결정 429) ──────────────────────────────


def test_xr1_leader_gone_during_the_identity_read_with_a_live_member_is_unknown_after_the_wait(
    tmp_path, monkeypatch, spy
):
    leader, member = _group_with_member(tmp_path)
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": _start_of(leader.pid)})

        def leader_ends_then_none(pid: int) -> None:
            _kill_pid(pid)
            leader.wait()  # 시한을 주면 wait 가 잠들며 돈다
            return None

        monkeypatch.setattr(rw, "process_start", leader_ends_then_none)
        logs: list[str] = []
        began = time.monotonic()
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        took = time.monotonic() - began
        assert verdict == rw.UNKNOWN
        assert 2.0 <= took < 5.0, took
        assert spy.stops() == []
        assert _alive(member), "the member was touched"
        assert logs == [_verify(leader.pid)]
    finally:
        _kill_group(leader.pid)
        leader.wait(5)


def test_xr5_a_live_leader_whose_start_cannot_be_read_is_unknown_without_waiting(
    tmp_path, monkeypatch, spy
):
    # `ps` 실패 · 5 초 시한 초과 · `/proc` 못 읽음은 모두 `process_start` 의 None 이다(F6)
    leader = _session_leader(["sleep", "30"])
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": _start_of(leader.pid)})
        monkeypatch.setattr(rw, "process_start", lambda pid: None)
        logs: list[str] = []
        began = time.monotonic()
        assert rw.judge_orphan(d, GRACE, logs.append) == rw.UNKNOWN
        assert time.monotonic() - began < 2.0  # 산 리더에서는 기다리지 않는다(§4.1)
        assert spy.stops() == []
        assert leader.poll() is None
        assert logs == [_verify(leader.pid)]
    finally:
        _kill_group(leader.pid)
        leader.wait(5)


def test_xr8_leader_gone_during_the_identity_read_and_the_group_empty_is_confirmed_at_once(
    tmp_path, monkeypatch, spy
):
    leader = _session_leader(["sleep", "30"])
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": _start_of(leader.pid)})
        read_at: list[float] = []

        def leader_ends_then_none(pid: int) -> None:
            _kill_pid(pid)
            leader.wait()  # 시한을 주면 wait 가 잠들며 돈다
            read_at.append(time.monotonic())  # 시계는 리더를 거둔 뒤 켠다(E1)
            return None

        monkeypatch.setattr(rw, "process_start", leader_ends_then_none)
        sleeps = _main_thread_sleeps(monkeypatch)
        logs: list[str] = []
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        took = time.monotonic() - read_at[0]
        assert verdict == rw.CONFIRMED
        # 그룹이 이미 없으면 기다림은 잠들지 않는다(§4.2). 증거는 sleeps 이고,
        # 상한은 2 초 기다림과만 가른다
        assert took < 2.0, took
        assert sleeps == []
        assert spy.stops() == []
        assert not any("cannot verify process" in m for m in logs), logs
    finally:
        _kill_group(leader.pid)


def test_xr37_injected_leader_gone_during_the_read_and_a_member_that_ends_is_confirmed(
    tmp_path, monkeypatch
):
    # 주입 쌍둥이(OS 무관): 리더는 첫 검사에서 살고 그 뒤 없다. 그룹은 신원 읽기가 돌아온 0.3 초
    # 뒤까지 산다(좀비 · 끝나 가는 멤버)
    s = KillpgSpy(deliver=False)
    monkeypatch.setattr(rw.os, "killpg", s)
    looks = {"pid": 0}
    read_at: list[float] = []

    def pid_alive(pid: int) -> bool:
        looks["pid"] += 1
        return looks["pid"] == 1

    def start_then_none(pid: int) -> None:
        read_at.append(time.monotonic())
        return None

    monkeypatch.setattr(rw, "_pid_alive", pid_alive)
    monkeypatch.setattr(rw, "process_start", start_then_none)
    monkeypatch.setattr(
        rw, "_group_alive", lambda pgid: not read_at or time.monotonic() < read_at[0] + 0.3
    )
    d = _dead_job(tmp_path, {"pgid": 4242, "start": OLD_START})
    logs: list[str] = []
    began = time.monotonic()
    verdict = rw.judge_orphan(d, GRACE, logs.append)
    done = time.monotonic()
    assert verdict == rw.CONFIRMED
    assert done >= read_at[0] + 0.3, "confirmed before the member ended"
    assert done - began < 5.0
    assert s.stops() == []
    assert not any("cannot verify process" in m for m in logs), logs


@darwin_only
def test_xr37_real_zombie_member_left_after_the_leader_ends_during_the_read_is_confirmed(
    tmp_path, monkeypatch, spy
):
    leader, member, start = _zombie_member_group()
    reaper = Reaper(member, 0.3)
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": start})

        def leader_ends_then_none(pid: int) -> None:
            leader.kill()
            leader.wait()
            reaper.start()
            return None

        monkeypatch.setattr(rw, "process_start", leader_ends_then_none)
        logs: list[str] = []
        began = time.monotonic()
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        done = time.monotonic()
        assert verdict == rw.CONFIRMED
        assert reaper.at is not None and reaper.at <= done, "confirmed before the member was reaped"
        assert done - began < 5.0
        assert spy.stops() == []
        assert not any("cannot verify process" in m for m in logs), logs
    finally:
        reaper.now()
        _kill_pid(leader.pid)
        leader.wait(5)


# ── 창 (b): 좀비 리더와 EPERM(결정 430 · 432) ────────────────────────────────────


def test_xr3_a_live_group_whose_sigterm_is_refused_is_unknown_after_the_wait(tmp_path, monkeypatch):
    s = KillpgSpy(refuse_term=True)
    monkeypatch.setattr(rw.os, "killpg", s)
    leader, member = _group_with_member(tmp_path)
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": _start_of(leader.pid)})
        logs: list[str] = []
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        done = time.monotonic()
        assert verdict == rw.UNKNOWN
        assert [sig for sig, _ in s.sent] == [signal.SIGTERM]
        took = done - s.sent[0][1]
        assert 2.0 <= took < 5.0, took
        assert _alive(member) and leader.poll() is None
        assert logs == [_no_signal(leader.pid)]
    finally:
        _kill_group(leader.pid)
        leader.wait(5)


@darwin_only
def test_xr6_zombie_leader_with_a_live_member_is_stopped_and_confirmed(tmp_path, spy):
    leader, (member,), start = _zombie_leader("sleep")
    member_reaper = Reaper(member, 0.0).start()  # 멤버는 끝나는 대로 거둔다
    reaper = Reaper(leader, 0.3).start()
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": start})
        logs: list[str] = []
        assert rw.judge_orphan(d, GRACE, logs.append) == rw.CONFIRMED
        assert spy.stops()[:1] == [signal.SIGTERM]
        assert logs == [f"orphan #5: stopped process group {leader.pid}"]
    finally:
        _kill_pid(member.pid)
        member_reaper.now()
        reaper.now()


@darwin_only
def test_xr10_zombie_leader_alone_is_confirmed_once_it_is_reaped(tmp_path, spy):
    leader, _, start = _zombie_leader()
    reaper = Reaper(leader, 0.3)
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": start})
        logs: list[str] = []
        began = time.monotonic()
        reaper.start()
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        done = time.monotonic()
        assert verdict == rw.CONFIRMED
        assert reaper.at is not None and reaper.at <= done, "confirmed before the zombie was reaped"
        assert done - began < 5.0
        assert not any("not touching it" in m for m in logs), logs
    finally:
        reaper.now()


@darwin_only
def test_xr12_a_leader_that_ends_on_sigterm_and_is_reaped_later_is_confirmed(tmp_path, spy):
    leader = subprocess.Popen(["sleep", "30"], process_group=0)
    reaped: list[float] = []

    def reap_after_it_ends() -> None:
        _until(lambda: _stat(leader.pid).startswith("Z"), 10, "the leader to end")
        time.sleep(0.3)
        reaped.append(time.monotonic())  # 거두기 앞에 남긴다
        leader.wait()

    watcher = threading.Thread(target=reap_after_it_ends, daemon=True)
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": _start_of(leader.pid)})
        watcher.start()
        logs: list[str] = []
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        done = time.monotonic()
        assert verdict == rw.CONFIRMED
        assert spy.stops() == [signal.SIGTERM]
        assert done - spy.sent[0][1] < 5.0
        assert reaped and reaped[0] <= done
        assert logs == [f"orphan #5: stopped process group {leader.pid}"]
    finally:
        _kill_pid(leader.pid)
        watcher.join(15)
        leader.wait(5)


@darwin_only
def test_xr31_a_zombie_leader_nobody_reaps_in_the_wait_is_unknown(tmp_path, spy):
    leader, _, start = _zombie_leader()
    reaper = Reaper(leader, 6.0).start()
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": start})
        logs: list[str] = []
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        done = time.monotonic()
        assert verdict == rw.UNKNOWN
        assert reaper.at is None, "the zombie was reaped before the verdict"
        assert spy.stops() == [signal.SIGTERM]
        took = done - spy.sent[0][1]
        assert 2.0 <= took < 5.0, took
        assert logs == [_no_signal(leader.pid)]
    finally:
        reaper.now()


# ── 창 (c): 리더는 거둬졌고 좀비 · 끝나 가는 멤버만(결정 445) ──────────────────────


def test_xr34_injected_leaderless_group_that_ends_in_the_wait_is_confirmed(tmp_path, monkeypatch):
    # 주입 쌍둥이(OS 무관): 리더는 없고 그룹은 판정 시작 0.3 초 뒤까지 산다
    s = KillpgSpy(deliver=False)
    monkeypatch.setattr(rw.os, "killpg", s)
    began = time.monotonic()
    monkeypatch.setattr(rw, "_pid_alive", lambda pid: False)
    monkeypatch.setattr(rw, "_group_alive", lambda pgid: time.monotonic() < began + 0.3)
    d = _dead_job(tmp_path, {"pgid": 4242, "start": OLD_START})
    logs: list[str] = []
    verdict = rw.judge_orphan(d, GRACE, logs.append)
    took = time.monotonic() - began
    assert verdict == rw.CONFIRMED
    assert 0.3 <= took < 5.0, took
    assert s.stops() == []
    assert LEADER_GONE not in logs


@darwin_only
def test_xr34_real_zombie_member_left_by_a_reaped_leader_is_confirmed(tmp_path, spy):
    leader, member, start = _zombie_member_group()
    leader.kill()
    leader.wait(5)
    reaper = Reaper(member, 0.3)
    try:
        d = _dead_job(tmp_path, {"pgid": leader.pid, "start": start})
        logs: list[str] = []
        began = time.monotonic()
        reaper.start()
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        done = time.monotonic()
        assert verdict == rw.CONFIRMED
        assert reaper.at is not None and reaper.at <= done, "confirmed before the member was reaped"
        assert done - began < 5.0
        assert spy.stops() == []
        assert LEADER_GONE not in logs
    finally:
        reaper.now()


def test_xr36_a_leaderless_group_with_a_live_member_is_unknown_after_the_wait(tmp_path, spy):
    pgid, member = _leaderless_group(tmp_path)
    try:
        d = _dead_job(tmp_path, {"pgid": pgid, "start": OLD_START})
        logs: list[str] = []
        began = time.monotonic()
        verdict = rw.judge_orphan(d, GRACE, logs.append)
        took = time.monotonic() - began
        assert verdict == rw.UNKNOWN
        assert 2.0 <= took < 5.0, took
        assert spy.stops() == []
        assert _alive(member), "the member was touched"
        assert logs == [LEADER_GONE]
    finally:
        _kill_group(pgid)


# ── 등록 전 판정의 기다림 몫(결정 446) ────────────────────────────────────────


class _Who:
    """whoami · register 만 하는 대역."""

    server = "http://srv"

    def __init__(self) -> None:
        self.session_id = ""

    def whoami(self) -> dict[str, Any]:
        return {"name": "build-02", "kind": "worker", "admin": False}


def _worker(tmp_path: Path, logs: list[str]) -> RemoteWorker:
    config = WorkerConfig(
        server="http://srv",
        token="t",
        data_dir=str(tmp_path / "w"),
        lanes=1,
        grace_seconds=int(GRACE),
    )
    w = RemoteWorker(config, client=_Who(), log=logs.append)
    w.config.data_path.mkdir(parents=True, exist_ok=True)
    return w


def _dead_session(w: RemoteWorker, jobs: dict[int, dict[str, Any]]) -> Path:
    d = w.config.data_path / rw.SESSIONS_DIR / secrets.token_hex(16)
    d.mkdir(parents=True)
    (d / "lock").write_text("", encoding="utf-8")
    owner = rw.owner_of(w.config, "build-02")
    (d / "owner.json").write_text(json.dumps(owner), encoding="utf-8")
    for jid, proc in jobs.items():
        _dead_job(d, proc, jid)
    return d


def test_xr38_three_dead_sessions_with_leaderless_live_groups_share_one_two_second_wait(
    tmp_path, monkeypatch, spy
):
    logs: list[str] = []
    w = _worker(tmp_path, logs)
    groups = [_leaderless_group(tmp_path) for _ in range(3)]
    try:
        folders = [_dead_session(w, {5: {"pgid": pgid, "start": OLD_START}}) for pgid, _ in groups]
        sleeps = _main_thread_sleeps(monkeypatch)
        began = time.monotonic()
        w.prepare_sessions()
        took = time.monotonic() - began
        assert 2.0 <= took < 6.0, took  # 잡마다 2 초면 6 초 이상
        assert sum(sleeps) < 2.1, sum(sleeps)  # 잠든 시간의 합은 부하와 무관하게 몫 안이다
        assert sorted(w.unverified_sessions) == sorted(f.name for f in folders)
        assert all(d.verdicts == {5: rw.UNKNOWN} for d in w.dead_sessions)
        assert spy.stops() == []
        assert all(_alive(member) for _, member in groups), "a member was touched"
        assert logs.count(LEADER_GONE) == 3, logs
        unknown = [
            m
            for m in logs
            if m.endswith(
                ": process identity unknown — keeping its group held, checking again later"
            )
        ]
        assert sorted(unknown) == sorted(
            f"dead session {f.name[:8]}: process identity unknown — keeping its group held, "
            "checking again later"
            for f in folders
        )
    finally:
        for pgid, _ in groups:
            _kill_group(pgid)


def test_xr38_a_spent_budget_looks_once_and_still_confirms_a_group_already_gone(
    tmp_path, monkeypatch, spy
):
    # 몫을 다 쓴 뒤의 잡은 기다리지 않고 한 번만 본다(§4.11). 그룹이 남으면 지금처럼 모름이고,
    # 이미 없으면 확인됨이다(안전한 쪽)
    pgid, member = _leaderless_group(tmp_path)
    leader = _session_leader(["sleep", "30"])
    try:
        budget = rw._GoneBudget(2)
        live = _dead_job(tmp_path, {"pgid": pgid, "start": OLD_START}, 5)
        # 창 (a) 의 잡도 시계 앞에 만든다 — `ps` 는 창 밖이다(E1)
        gone = _dead_job(tmp_path, {"pgid": leader.pid, "start": _start_of(leader.pid)}, 6)
        logs: list[str] = []
        assert rw.judge_orphan(live, GRACE, logs.append, budget) == rw.UNKNOWN
        assert budget.left == 0.0
        sleeps = _main_thread_sleeps(monkeypatch)
        logs.clear()
        began = time.monotonic()
        assert rw.judge_orphan(live, GRACE, logs.append, budget) == rw.UNKNOWN
        assert time.monotonic() - began < 2.0
        assert logs == [LEADER_GONE]
        # 창 (a): 신원을 읽는 사이 리더가 끝났고 그룹도 없다 — 한 번 보고 확인됨
        read_at: list[float] = []

        def leader_ends_then_none(pid: int) -> None:
            _kill_pid(pid)
            leader.wait()  # 시한을 주면 wait 가 잠들며 돈다
            read_at.append(time.monotonic())  # 시계는 리더를 거둔 뒤 켠다(E1)
            return None

        monkeypatch.setattr(rw, "process_start", leader_ends_then_none)
        assert rw.judge_orphan(gone, GRACE, logs.append, budget) == rw.CONFIRMED
        assert time.monotonic() - read_at[0] < 2.0
        assert sleeps == []
        assert spy.stops() == []
        assert _alive(member)
    finally:
        _kill_group(pgid)
        _kill_group(leader.pid)


def test_xr38_the_recheck_after_registering_gets_a_fresh_two_second_wait(tmp_path, spy):
    logs: list[str] = []
    w = _worker(tmp_path, logs)
    pgid, member = _leaderless_group(tmp_path)
    try:
        _dead_session(w, {5: {"pgid": pgid, "start": OLD_START}})
        w.prepare_sessions()  # 몫 2 초를 이 잡이 다 쓴다
        (dead,) = w.dead_sessions
        began = time.monotonic()
        verdict = w.recheck(dead, 5)
        took = time.monotonic() - began
        assert verdict == rw.UNKNOWN
        assert 2.0 <= took < 5.0, took  # 재확인은 잡마다 새 2 초 몫(F35)
        assert logs[-1] == f"dead session {dead.session_id[:8]} job #5: still unknown"
        assert spy.stops() == []
        assert _alive(member)
    finally:
        _kill_group(pgid)
