"""Windows 워커의 세션 폴더 — 고아 판정 · 잠금 · JSON 바꾸기 · 산 판정(docs/m5y-workplan.md §4.3).

위쪽은 어느 OS 에서나 돈다. 프로세스를 보는 API 를 가짜로 바꾸고 시계를 손으로 민다. `windows_only`
시험은 자기가 띄운 프로세스와 `tmp_path` 만 쓴다.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import remote_ci_monitor
from remote_ci_monitor import remote_worker as rw
from remote_ci_monitor import winapi, winfiles, winproc

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
PYTHON = getattr(sys, "_base_executable", sys.executable)
PID = 4242


def api_error(code: int) -> OSError:
    error = PermissionError(13, "fake") if code in (5, 32) else OSError(22, "fake")
    error.winerror = code
    return error


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class Processes:
    """pid 하나를 보는 API. `opens` 는 열 때마다 하나씩 쓰고 마지막 값은 남는다: 핸들이거나 오류."""

    ERROR_INVALID_PARAMETER = winapi.ERROR_INVALID_PARAMETER
    ERROR_ACCESS_DENIED = winapi.ERROR_ACCESS_DENIED
    error_code = staticmethod(winapi.error_code)

    def __init__(self, *opens, created: int = 133) -> None:
        self.opens, self.created = list(opens) or [9], created
        self.sent: list = []

    def open_process(self, pid):
        value = self.opens.pop(0) if len(self.opens) > 1 else self.opens[0]
        if isinstance(value, OSError):
            raise value
        return value

    def process_ended(self, handle):
        return False

    def process_created(self, handle):
        return self.created

    def close_handle(self, handle):
        pass

    def terminate_job(self, *args):
        self.sent.append(("terminate", *args))

    def send_ctrl_break(self, *args):
        self.sent.append(("break", *args))


@pytest.fixture
def windows(monkeypatch):
    """`windows(…)` 이 가짜 프로세스를 넣고 (그 가짜, 시계)를 준다. 보낸 신호는 `sent` 에 남는다."""

    def use(*opens, created: int = 133):
        fake, clock = Processes(*opens, created=created), Clock()
        monkeypatch.setattr(winapi, "IS_WINDOWS", True)
        monkeypatch.setattr(winproc, "winapi", fake)
        monkeypatch.setattr(rw, "time", clock)
        for name in ("kill", "killpg"):
            monkeypatch.setattr(
                rw.os, name, lambda *a, _n=name: fake.sent.append((_n, *a)), raising=False
            )
        return fake, clock

    return use


def dead_job(root: Path, **proc) -> Path:
    folder = root / "jobs" / "5"
    folder.mkdir(parents=True)
    if proc:
        (folder / "proc.json").write_text(json.dumps(proc), encoding="utf-8")
    return folder


def judge(folder: Path) -> tuple[str, list[str]]:
    logs: list[str] = []
    return rw.judge_orphan(folder, 30.0, logs.append), logs


NOT_TOUCHED = [f"orphan #5: cannot verify process {PID} — not touching it"]

# ── 고아 판정 ────────────────────────────────────────────────────────────────


def test_nw1_nw2_a_process_that_took_the_pid_is_left_alone(windows, tmp_path):
    fake, clock = windows(created=200)
    folder = dead_job(tmp_path, pgid=PID, start="win:100")
    assert judge(folder) == (rw.CONFIRMED, [])
    assert fake.sent == []
    assert clock.now == 100.0  # 기다릴 것이 없다


def test_a_job_whose_process_is_gone_is_confirmed(windows, tmp_path):
    fake, clock = windows(api_error(87))
    assert judge(dead_job(tmp_path, pgid=PID, start="win:100")) == (rw.CONFIRMED, [])
    assert (fake.sent, clock.now) == ([], 100.0)


def test_a_job_that_never_started_is_confirmed_and_a_half_started_one_is_not(windows, tmp_path):
    windows(api_error(87))
    assert judge(dead_job(tmp_path / "a"))[0] == rw.CONFIRMED
    assert judge(dead_job(tmp_path / "b", pgid=None, start=None))[0] == rw.UNKNOWN


def unknown_after_the_wait(windows, tmp_path, *opens, start: str | None = "win:133") -> None:
    fake, clock = windows(*opens)
    assert judge(dead_job(tmp_path, pgid=PID, start=start)) == (rw.UNKNOWN, NOT_TOUCHED)
    assert fake.sent == []
    assert 2.0 <= clock.now - 100.0 < 5.0


def test_nw34_a_process_that_cannot_be_opened_is_unknown(windows, tmp_path):
    unknown_after_the_wait(windows, tmp_path, api_error(5))


def test_nw72_an_error_that_says_nothing_is_not_an_absent_process(windows, tmp_path):
    unknown_after_the_wait(windows, tmp_path, api_error(8))


def test_nw73_the_same_process_still_alive_is_unknown(windows, tmp_path):
    unknown_after_the_wait(windows, tmp_path)


def test_a_record_without_a_start_does_not_name_the_live_process(windows, tmp_path):
    unknown_after_the_wait(windows, tmp_path, start=None)


@pytest.mark.parametrize("opened", [api_error(87), 9])
@pytest.mark.parametrize("start", ["linux:1", "ps:Thu Dec  3 10:00:00 2026", "win:", 7])
def test_a_record_of_another_system_says_nothing_about_a_pid_here(windows, tmp_path, start, opened):
    """폴더를 함께 쓰는 다른 컴퓨터의 잡이다. 그 번호가 여기 없다고 그 잡이 끝난 것은 아니다."""
    fake, clock = windows(opened)
    assert judge(dead_job(tmp_path, pgid=PID, start=start)) == (rw.UNKNOWN, NOT_TOUCHED)
    assert (fake.sent, clock.now) == ([], 100.0)  # 기다려도 답이 바뀌지 않는다


@pytest.mark.parametrize("first", [9, api_error(5), api_error(8)])
def test_a_process_that_goes_away_during_the_wait_is_confirmed(windows, tmp_path, first):
    _, clock = windows(first, first, first, first, api_error(87))
    assert judge(dead_job(tmp_path, pgid=PID, start="win:133")) == (rw.CONFIRMED, [])
    assert clock.now < 101.0


def test_the_jobs_of_one_start_share_the_wait(windows, tmp_path):
    _, clock = windows(api_error(5))
    budget = rw._GoneBudget(2)
    for name in "abc":
        folder = dead_job(tmp_path / name, pgid=PID, start="win:133")
        assert rw.judge_orphan(folder, 30.0, lambda m: None, budget) == rw.UNKNOWN
    assert clock.now - 100.0 < 3.0


def test_elsewhere_a_windows_start_is_not_an_identity(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert rw._start_valid("linux:5") and not rw._start_valid("win:5")
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    assert rw._start_valid("win:5")
    assert not rw._start_valid("linux:5") and not rw._start_valid("win:")


# ── 짝짓기 상태 파일을 쓴 프로세스 ────────────────────────────────────────────


@pytest.fixture
def pair_state(monkeypatch):
    """`pair_state` 모듈. PR3 이 머지되기 전의 Windows 에는 `os.geteuid` 가 없어 들여올 수 없다(F1).
    그때만 다른 이름으로 하나 더 읽는다 — 보려는 것은 `writer_alive` 다."""
    if hasattr(os, "geteuid"):
        from remote_ci_monitor import pair_state as module

        return module
    monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
    path = SRC / "remote_ci_monitor" / "pair_state.py"
    made = importlib.util.spec_from_file_location("pair_state_for_this_test", path)
    module = importlib.util.module_from_spec(made)
    monkeypatch.setitem(sys.modules, made.name, module)
    made.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("opens", "created", "alive"),
    [
        (api_error(87), 133, False),  # 죽었다
        (9, 200, False),  # 그 pid 를 다른 프로세스가 쓴다
        (9, 133, True),
    ],
)
def test_nw78_the_writer_of_a_state_file_is_looked_up_without_a_signal(
    windows, pair_state, opens, created, alive
):
    fake, _ = windows(opens, created=created)
    assert pair_state.writer_alive({"pid": PID, "process_start": "win:133"}) is alive
    assert fake.sent == []


@pytest.mark.parametrize("error", [5, 8])
def test_a_writer_whose_start_cannot_be_read_is_not_called_dead(windows, pair_state, error):
    """다른 계정의 워커는 살아 있는 것만 보인다. 죽었다고 하면 「워커가 안 돈다」고 안내한다."""
    doc = {"pid": PID, "process_start": "win:133"}
    windows(api_error(error))
    assert pair_state.writer_alive(doc) is True
    windows(api_error(error), api_error(87))  # 시각을 읽는 사이에 끝났다
    assert pair_state.writer_alive(doc) is False


def test_elsewhere_a_start_that_cannot_be_read_is_what_it_was(pair_state, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(rw, "_pid_alive", lambda pid: True)
    monkeypatch.setattr(rw, "process_start", lambda pid: None)
    assert pair_state.writer_alive({"pid": PID, "process_start": "linux:5"}) is False


# ── JSON 바꾸기 ──────────────────────────────────────────────────────────────


def refuse_times(monkeypatch, times: int, before=lambda: None) -> list[int]:
    """`os.replace` 가 `times` 번 「누가 쥐고 있다」로 막힌다."""
    seen: list[int] = []
    real = os.replace

    def replace(src, dst):
        seen.append(1)
        before()
        if len(seen) <= times:
            raise api_error(5)
        real(src, dst)

    monkeypatch.setattr(rw.os, "replace", replace)
    return seen


@pytest.mark.parametrize("write", [rw._write_json, rw._write_json_unsynced])
def test_nw6_a_report_file_someone_reads_is_replaced_when_they_are_done(
    tmp_path, monkeypatch, write
):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    path = tmp_path / "outbox.json"
    path.write_text('{"acked": 1}', encoding="utf-8")
    during: list[dict] = []
    seen = refuse_times(
        monkeypatch, 3, lambda: during.append(json.loads(path.read_text(encoding="utf-8")))
    )
    assert write(path, {"acked": 2}) is None
    assert json.loads(path.read_text(encoding="utf-8")) == {"acked": 2}
    assert len(seen) == 4 and during == [{"acked": 1}] * 4
    assert [p.name for p in tmp_path.iterdir()] == ["outbox.json"]


def test_elsewhere_a_refused_replace_is_an_error_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    seen = refuse_times(monkeypatch, 9)
    with pytest.raises(PermissionError):
        rw._write_json(tmp_path / "outbox.json", {})
    assert len(seen) == 1 and list(tmp_path.iterdir()) == []


def test_on_windows_locks_and_folders_go_through_winfiles(tmp_path, monkeypatch):
    """macOS 에서 보는 짝: `flock` 과 `rmtree` 는 Windows 의 잠금과 읽기 전용 파일을 모른다."""
    seen: list = []
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    for name in ("try_lock", "unlock", "remove_tree"):
        monkeypatch.setattr(winfiles, name, lambda what, _n=name: seen.append((_n, what)) or 7)
    assert rw.try_lock(tmp_path / "lock") == 7
    old = tmp_path / rw.SESSIONS_DIR / "old"
    old.mkdir(parents=True)
    os.utime(old, (1.0, 1.0))
    rw.sweep_sessions(tmp_path)
    assert seen == [
        ("try_lock", tmp_path / "lock"),
        ("try_lock", old / "lock"),
        ("remove_tree", old),
        ("unlock", 7),
    ]


# ── 여기부터 진짜 Windows ────────────────────────────────────────────────────

SLEEPER = "import time; print('up', flush=True); time.sleep(60)"


def child(code: str, *args: str) -> tuple[subprocess.Popen, str]:
    """60초 뒤 스스로 끝나는 자식과 그것이 찍은 첫 줄."""
    env = {**os.environ, "PYTHONPATH": str(SRC), "PYTHONUTF8": "1"}
    proc = subprocess.Popen([PYTHON, "-c", code, *args], stdout=subprocess.PIPE, text=True, env=env)
    return proc, proc.stdout.readline().strip()


def end(proc: subprocess.Popen) -> None:
    proc.kill()
    proc.wait(timeout=10)
    proc.stdout.close()


@windows_only
def test_nw1_a_real_unrelated_process_survives_the_verdict(tmp_path, monkeypatch):
    kills: list = []
    monkeypatch.setattr(rw.os, "kill", lambda *a: kills.append(a))
    other, _ = child(SLEEPER)
    try:
        folder = dead_job(tmp_path, pgid=other.pid, start="win:1")
        assert judge(folder) == (rw.CONFIRMED, [])
        # 적어 둔 그 프로세스로 보이는 쪽도 아무 말을 안 듣는다
        start = rw.process_start(other.pid)
        (folder / "proc.json").write_text(json.dumps({"pgid": other.pid, "start": start}))
        assert judge(folder)[0] == rw.UNKNOWN
        with pytest.raises(subprocess.TimeoutExpired):
            other.wait(timeout=0.3)
        assert kills == []
    finally:
        end(other)
    assert judge(folder) == (rw.CONFIRMED, [])


LOCKER = """
import sys, time
from pathlib import Path
from remote_ci_monitor import remote_worker
fd = remote_worker.try_lock(Path(sys.argv[1]))
print("locked" if fd is not None else "busy", flush=True)
time.sleep(60)
"""


@windows_only
def test_nw3_one_process_holds_a_session_folder_until_it_is_killed(tmp_path):
    lock = tmp_path / "s" / "lock"
    lock.parent.mkdir()
    first, said = child(LOCKER, str(lock))
    try:
        assert said == "locked"
        second, said = child(LOCKER, str(lock))
        end(second)
        assert said == "busy"
    finally:
        end(first)
    deadline = time.monotonic() + 5.0
    while (fd := rw.try_lock(lock)) is None:
        assert time.monotonic() < deadline, "the lock of a dead process is still held"
        time.sleep(0.02)
    rw._release(fd)


@windows_only
def test_nw6_a_real_reader_only_delays_the_new_content(tmp_path, monkeypatch):
    path = tmp_path / "outbox.json"
    path.write_text('{"acked": 1}', encoding="utf-8")
    reader = path.open(encoding="utf-8")
    real, errors = os.replace, []

    def replace(src, dst):
        try:
            real(src, dst)
        except OSError as e:
            errors.append(winapi.error_code(e))
            if len(errors) == 3:
                assert json.loads(reader.read()) == {"acked": 1}
                reader.close()
            raise

    monkeypatch.setattr(rw.os, "replace", replace)
    assert rw._write_json(path, {"acked": 2}) is None  # 폴더 fsync 는 하지 않고 오류도 아니다
    assert errors == [5, 5, 5]
    assert json.loads(path.read_text(encoding="utf-8")) == {"acked": 2}


@windows_only
def test_nw78_a_real_dead_writer_is_not_alive(pair_state, monkeypatch):
    kills: list = []
    monkeypatch.setattr(rw.os, "kill", lambda *a: kills.append(a))
    writer, _ = child(SLEEPER)
    try:
        doc = {"pid": writer.pid, "process_start": rw.process_start(writer.pid)}
        assert pair_state.writer_alive(doc) is True
    finally:
        end(writer)
    assert pair_state.writer_alive(doc) is False
    assert kills == []


@windows_only
def test_a_real_process_of_another_account_is_not_called_dead(pair_state):
    system = 4
    if winproc.process_start(system) is not None:
        pytest.skip("this account may look at the System process")
    assert pair_state.writer_alive({"pid": system, "process_start": "win:1"}) is True


@windows_only
def test_old_session_folders_go_with_their_read_only_files(tmp_path):
    """청소는 잠근 채로 지우고, 누가 잠근 폴더는 남긴다."""
    base = tmp_path / rw.SESSIONS_DIR
    for name in ("old", "held"):
        (base / name).mkdir(parents=True)
        (base / name / "f").write_text("x")
        os.chmod(base / name / "f", 0o444)
    held = rw.try_lock(base / "held" / "lock")
    for name in ("old", "held"):
        os.utime(base / name, (1.0, 1.0))
    try:
        rw.sweep_sessions(tmp_path)
        assert [p.name for p in base.iterdir()] == ["held"]
    finally:
        rw._release(held)


@windows_only
def test_a_worker_settles_the_session_of_a_dead_one(tmp_path):
    """제 폴더를 만들어 잠그고, 죽은 세션의 잡을 확인하고, 보고한 폴더와 제 폴더를 지운다."""
    from remote_ci_monitor.config import WorkerConfig

    config = WorkerConfig(server="http://fake", token="t", data_dir=str(tmp_path))

    def worker():
        return rw.RemoteWorker(config, client=SimpleNamespace(), log=lambda m: None, environ={})

    first = worker()
    first.prepare_sessions()
    job, _ = child(SLEEPER)
    try:
        first._write_proc(5, job.pid)
        record = json.loads((first._job_dir(5) / "proc.json").read_text(encoding="utf-8"))
        assert record["pgid"] == job.pid and record["start"].startswith("win:")
    finally:
        end(job)
    rw._release(first._session_fd)  # 프로세스가 죽으면 커널이 하는 일
    second = worker()
    second.prepare_sessions()
    assert second.previous_sessions == [first.session_id]
    second._settle_reported(second.previous_sessions)
    second._drop_own_session()
    assert list((tmp_path / rw.SESSIONS_DIR).iterdir()) == []
