"""M10 PR1 — 알리미와 표식을 지키는 워커의 기동(docs/m10-workplan.md §4.3 · §4.5 · §13).

대체 서버(`Scripted`) · 주입 홈(`Box`) · 주입 시계에서 돈다. 진짜 sleep 도 launchctl 도 없다.
"""

from __future__ import annotations

import argparse
import errno
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import cli, install, leave_marker
from remote_ci_monitor import leave_notifier as ln
from remote_ci_monitor.core import setup as core
from test_leave_cli_m10 import (  # noqa: F401
    CLOSE,
    GET,
    GONE,
    LABEL,
    POST,
    REMOVED,
    REMOVING,
    T1,
    Box,
    Scripted,
    device_doc,
    job,
)

NOW = datetime(2026, 12, 8, 9, 0, 0, tzinfo=UTC)


@pytest.fixture
def home(refuse_real_system) -> Path:  # noqa: F811
    return refuse_real_system


@pytest.fixture
def scripted():
    boxes: list[Scripted] = []

    def make(routes: dict[tuple[str, str], list[Any]]) -> Scripted:
        server = Scripted(routes)
        boxes.append(server)
        return server

    yield make
    for server in boxes:
        server.close()


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def leaving_box(home, monkeypatch, url: str, *, at: datetime = NOW, **kw: Any) -> Box:
    state = kw.pop("state", "leaving")
    box = Box(home, monkeypatch, url, services=kw.pop("services", False), **kw)
    err = leave_marker.write_marker(
        box.data,
        server=url,
        name="build-01",
        token_sha256=leave_marker.token_sha256(T1),
        at=iso(at),
        state=state,
        proven=None,
    )
    assert err is None
    return box


class Stage:
    """알리미 한 번 — `wait` 가 시계를 밀고 `after` 번 기다리면 멈춤을 알린다."""

    def __init__(self, box: Box, *, after: int = 1, **fields: Any):
        self.box = box
        self.after = after
        self.waits: list[float] = []
        self.hooks: list[Any] = []
        self.beats = 0
        base = dict(
            now=lambda: NOW + timedelta(seconds=box.tick.t - 1000),
            wait=self.wait,
            clock=box.tick.monotonic,
            log=box.err.append,
            platform="darwin",
        )
        base.update(fields)
        self.env = ln.Env(**base)

    def wait(self, seconds: float) -> bool:
        self.waits.append(seconds)
        self.box.tick.sleep(seconds)
        for hook in self.hooks:
            hook(len(self.waits))
        return len(self.waits) >= self.after

    def run(self) -> int:
        cfg = cli._worker_config(self.box.args())
        return ln.run(self.box.args(), cfg, self.env)


def wanted(box: Box) -> list[str]:
    return [line for line in box.err if line]


def doc_with(*ids: int) -> tuple[int, dict[str, Any]]:
    return 200, device_doc(jobs=[job(i) for i in ids])


# ── LV80 · LV94 · LV35 — 메인이 돌아오면 사람 입력 없이 보낸다 ─────────────────────


def test_lv80_the_notifier_posts_once_when_the_coordinator_answers_then_cleans_on_the_401(
    home, monkeypatch, scripted
):
    srv = scripted({GET: [doc_with(7, 9), GONE], POST: [REMOVED]})
    box = leaving_box(home, monkeypatch, srv.url)
    code = Stage(box, after=5).run()
    assert code == 0
    assert srv.count(*POST) == 1
    body = [b for m, p, b, _a in srv.requests if (m, p) == POST][0]
    assert sorted(__import__("json").loads(body)["jobs"]) == [7, 9]
    assert not box.config.exists() and box.marker() is None  # 치우고 표식도 지웠다


def test_lv35_the_notifier_sends_the_token_only_to_the_two_worker_routes(
    home, monkeypatch, scripted
):
    srv = scripted({GET: [doc_with(7), GONE], POST: [REMOVED]})
    box = leaving_box(home, monkeypatch, srv.url)
    Stage(box, after=5).run()
    assert set(srv.with_token()) <= {GET, POST} and srv.with_token()


def test_lv94_a_409_is_answered_with_the_new_line_and_never_more_than_three_posts_a_minute(
    home, monkeypatch, scripted
):
    changed = (
        409,
        {
            "error": "changed",
            "code": "device_changed",
            "device": device_doc(jobs=[job(7), job(11)])["device"],
        },
    )
    srv = scripted({GET: [doc_with(7)], POST: [changed]})
    box = leaving_box(home, monkeypatch, srv.url)
    Stage(box, after=1).run()
    posts = [b for m, p, b, _a in srv.requests if (m, p) == POST]
    assert len(posts) == 3
    import json

    assert json.loads(posts[0])["jobs"] == [7]
    assert sorted(json.loads(posts[1])["jobs"]) == [7, 11]


def test_lv80_a_removing_line_or_a_202_is_read_again_at_the_next_turn(home, monkeypatch, scripted):
    srv = scripted(
        {GET: [(200, device_doc(removing={"by": "admin", "at": "x"}))], POST: [REMOVING]}
    )
    box = leaving_box(home, monkeypatch, srv.url)
    stage = Stage(box, after=2)
    assert stage.run() == 0
    assert srv.count(*POST) == 0 and srv.count(*GET) == 2
    assert stage.waits == [60.0, 60.0]
    assert box.config.exists()  # 아직 끝나지 않았다


def test_lv80_a_5xx_or_a_closed_connection_is_waited_out_with_one_line_per_change(
    home, monkeypatch, scripted
):
    srv = scripted({GET: [(503, {"code": "handing_over"}), CLOSE, (500, {})]})
    box = leaving_box(home, monkeypatch, srv.url)
    Stage(box, after=3).run()
    assert srv.count(*POST) == 0 and box.config.exists()
    assert len(wanted(box)) <= 3  # 바뀔 때만 한 줄


# ── LV93 — 30일 포기 ──────────────────────────────────────────────────────────


def test_lv93_a_coordinator_that_never_answers_ends_with_cleanup_after_thirty_days(
    home, monkeypatch, scripted
):
    srv = scripted({GET: [CLOSE]})
    box = leaving_box(home, monkeypatch, srv.url, at=NOW - timedelta(days=29, hours=23))
    seen: list[bool] = []
    stage = Stage(box, after=100)
    stage.hooks.append(lambda n: seen.append(box.config.exists()))
    # 시계를 30분씩 민다 — 29일 23시간에서 30일을 넘기는 데 둘째 차례면 된다
    # 백 번째 기다림에서는 멈춘다 — 포기를 못 하는 알리미가 시험을 붙잡지 못하게 한다
    stage.env.wait = lambda s: (box.tick.sleep(1800), stage.wait(0))[1]
    code = stage.run()
    assert code == 0
    assert seen and seen[0] is True  # 29일 23시간 반에는 설정이 그대로다
    assert not box.config.exists()
    assert sum("never answered" in line for line in box.err) == 1


# ── LV141 — 잠금 ─────────────────────────────────────────────────────────────


def test_lv141_a_lock_that_cannot_be_judged_notifies_without_it_and_says_so_once(
    home, monkeypatch, scripted
):
    srv = scripted({GET: [doc_with(7), GONE], POST: [REMOVED]})
    box = leaving_box(home, monkeypatch, srv.url)
    monkeypatch.setattr(
        leave_marker, "last_lock_errno", errno.errorcode[errno.ENOLCK], raising=False
    )
    stage = Stage(box, after=5, lock=lambda path: ("unknown", None))
    assert stage.run() == 0
    assert srv.count(*POST) == 1
    assert sum("notifying without the lock" in line for line in box.err) == 1


def test_lv141_a_held_lock_means_another_notifier_and_this_one_exits_without_asking(
    home, monkeypatch, scripted
):
    srv = scripted({GET: [doc_with(7)]})
    box = leaving_box(home, monkeypatch, srv.url)
    assert Stage(box, lock=lambda path: ("held", None)).run() == 0
    assert srv.requests == [] and box.config.exists()


# ── 박동 ─────────────────────────────────────────────────────────────────────


def test_lv148_the_beater_moves_the_mtime_and_logs_a_failure_once(tmp_path):
    lines: list[str] = []
    calls: list[Path] = []
    fail = [False]

    def beat(path: Path):
        calls.append(path)
        return OSError(errno.EIO, "boom") if fail[0] else None

    beater = ln.Beater(tmp_path / "left.lock", log=lines.append, beat=beat)
    beater.tick()
    fail[0] = True
    beater.tick()
    beater.tick()
    assert len(calls) == 3 and len(lines) == 1 and "left.lock" in lines[0]


def test_lv148_the_beater_loop_beats_at_once_and_then_every_five_seconds(tmp_path):
    waits: list[float] = []
    beats: list[int] = []

    class Stop:
        def wait(self, seconds: float) -> bool:
            waits.append(seconds)
            return len(waits) >= 3

    beater = ln.Beater(tmp_path / "left.lock", log=print, beat=lambda p: beats.append(1))
    beater.run(Stop())
    assert waits == [5.0, 5.0, 5.0] and len(beats) == 3


# ── 기동 — LV33 · LV78 · LV81 · LV82 ────────────────────────────────────────


def args_of(box: Box, **kw: Any) -> argparse.Namespace:
    ns = box.args()
    ns.check = kw.get("check", False)
    ns.once = False
    ns.follow_enabled = False
    return ns


def test_lv33_a_left_marker_with_a_system_service_exits_zero_and_asks_nobody(
    home, monkeypatch, scripted, tmp_path, capsys
):
    srv = scripted({GET: [doc_with(7)]})
    box = leaving_box(home, monkeypatch, srv.url, state="left")
    place = tmp_path / "system" / "agents"
    place.mkdir(parents=True)
    sys_file = place / f"{LABEL}.plist"
    sys_file.write_bytes(
        __import__("test_install_service_m8").worker_service_bytes(home, core.LAUNCHD)
    )
    monkeypatch.setattr(
        install.SYSTEM,
        "scan",
        lambda: [
            core.RcmService(
                LABEL, sys_file, (LABEL,), config=box.config, entry=sys_file, data_dir=box.data
            )
        ],
    )
    before = box.config_bytes()
    assert cli.cmd_worker(args_of(box)) == 0
    assert srv.requests == [] and box.config_bytes() == before
    err = capsys.readouterr().err
    # LV78 — 파일의 경로 · 관리자 · 기동마다 종료 0
    assert str(sys_file) in err and "administrator" in err and "exits 0 at every start" in err


@pytest.mark.parametrize("state", ["leaving", "left"])
def test_lv82_a_rust_worker_with_a_marker_never_looks_for_the_binary(
    home, monkeypatch, scripted, state
):
    srv = scripted({GET: [doc_with(7)]})
    box = leaving_box(home, monkeypatch, srv.url, state=state, impl="rust")
    seen: list[str] = []

    def no_binary(*a: Any, **k: Any):
        seen.append("find_binary")
        raise AssertionError("looked for the Rust binary")

    monkeypatch.setattr(cli.worker_launch, "find_binary", no_binary, raising=False)
    monkeypatch.setattr(cli.worker_launch, "run_rust", no_binary)
    monkeypatch.setattr(ln, "run", lambda args, cfg, env=None, **kw: 0)
    assert cli.cmd_worker(args_of(box)) == 0
    assert seen == [] and srv.requests == []


def test_lv81_check_says_left_or_leaving_and_sends_nothing(home, monkeypatch, scripted, capsys):
    srv = scripted({GET: [doc_with(7)]})
    box = leaving_box(home, monkeypatch, srv.url)
    assert cli.cmd_worker(args_of(box, check=True)) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out and "left" in out and "is leaving" in out
    assert srv.requests == []
    leave_marker.remove_marker(box.data)
    leave_marker.write_marker(
        box.data,
        server=srv.url,
        name="build-01",
        token_sha256=leave_marker.token_sha256(T1),
        at=iso(NOW),
        state="left",
        proven=None,
    )
    assert cli.cmd_worker(args_of(box, check=True)) == 1
    assert "this worker left" in capsys.readouterr().out
    assert srv.requests == []


def test_lv34_a_marker_of_another_token_is_ignored_at_start(home, monkeypatch, scripted):
    srv = scripted({})
    box = leaving_box(home, monkeypatch, srv.url)
    box.config.write_text(box.config.read_text().replace(T1, "tok-new-cccccccc"))
    seen: list[str] = []
    monkeypatch.setattr(ln, "run", lambda *a, **k: seen.append("notifier") or 0)
    ns = args_of(box, check=True)
    # --check 가 서버에 닿으려 하지만 표식은 무시된다 — 알리미로 가지 않는다
    cli.cmd_worker(ns)
    assert seen == []


@pytest.mark.parametrize("state", ["leaving", "left"])
def test_lv81_doctor_names_the_marker_in_the_problems_and_sends_nothing(
    home, monkeypatch, scripted, capsys, state
):
    import json

    srv = scripted({GET: [doc_with(7)]})
    box = leaving_box(home, monkeypatch, srv.url, state=state)
    code = cli.main(["doctor", "--role", "worker", "--config", str(box.config), "--json"])
    doc = json.loads(capsys.readouterr().out)
    assert code == 1 and doc["exit"] == 1
    want = "is leaving" if state == "leaving" else "this worker left"
    assert any(want in line for line in doc["problems"]), doc["problems"]
    assert doc["server"]["state"] == "not checked"
    assert srv.requests == []


# ── 도는 워커: 표식을 보고 · 401 로 끝나면 안에서 치운다(§4.4 · §4.5 · §13 11 · 12) ─────────


from remote_ci_monitor import remote_worker as rw  # noqa: E402
from remote_ci_monitor.config import WorkerConfig  # noqa: E402


class Gate:
    """`token_closed` 를 받아 적는 클라이언트 대역."""

    token_closed = None
    pair = None
    session_id = ""


def running_worker(box: Box) -> rw.RemoteWorker:
    cfg = WorkerConfig(
        server=box.url if hasattr(box, "url") else "http://127.0.0.1:9",
        token=T1,
        data_dir=str(box.data),
        name="build-01",
    )
    return rw.RemoteWorker(cfg, client=Gate(), log=lambda line: None)


def put_marker(box: Box, state: str) -> None:
    err = leave_marker.write_marker(
        box.data,
        server="http://127.0.0.1:9",
        name="build-01",
        token_sha256=leave_marker.token_sha256(T1),
        at=iso(NOW),
        state=state,
        proven=None,
    )
    assert err is None


def test_lv117_a_running_worker_that_sees_leaving_stops_its_jobs_and_keeps_beating(
    home, monkeypatch
):
    box = Box(home, monkeypatch, "http://127.0.0.1:9", services=False)
    worker = running_worker(box)
    worker.leave_check()
    assert worker.leave_state is None  # 표식이 없다
    put_marker(box, "leaving")
    worker.leave_check()
    assert worker.leave_state == "leaving"
    assert worker.stopping.is_set()  # 도는 잡은 메인의 취소와 같은 길(SIGTERM · grace · KILL)
    assert worker.finishing == "leaving"
    assert worker.client.token_closed == "leaving"
    assert leave_marker.notifier_lock(box.data / leave_marker.LOCK_NAME)[0] == "held"
    worker.release_leave()


def test_lv117_the_second_look_at_the_same_marker_does_nothing_more(home, monkeypatch):
    box = Box(home, monkeypatch, "http://127.0.0.1:9", services=False)
    put_marker(box, "leaving")
    worker = running_worker(box)
    worker.leave_check()
    worker.leave_check()
    assert worker.leave_state == "leaving"
    worker.release_leave()


def test_lv33_a_running_worker_that_sees_left_waits_for_its_jobs_without_stopping_them(
    home, monkeypatch
):
    box = Box(home, monkeypatch, "http://127.0.0.1:9", services=False)
    put_marker(box, "left")
    worker = running_worker(box)
    worker.leave_check()
    assert worker.leave_state == "left"
    assert worker.client.token_closed == "left"
    assert worker.finishing == "left" and not worker.stopping.is_set()


def test_lv117_a_marker_of_another_token_is_not_seen_by_a_running_worker(home, monkeypatch):
    box = Box(home, monkeypatch, "http://127.0.0.1:9", services=False)
    leave_marker.write_marker(
        box.data,
        server="http://127.0.0.1:9",
        name="build-01",
        token_sha256=leave_marker.token_sha256("tok-other-dddddddd"),
        at=iso(NOW),
        state="leaving",
        proven=None,
    )
    worker = running_worker(box)
    worker.leave_check()
    assert worker.leave_state is None and worker.finishing is None


def test_lv13_the_start_removes_leftover_pieces_in_a_thread_without_asking_the_marker(
    home, monkeypatch
):
    box = Box(home, monkeypatch, "http://127.0.0.1:9", services=False)
    piece = box.data / (".rcm-left-" + "ab" * 16)
    (piece / "workspaces" / "1").mkdir(parents=True)
    (piece / "workspaces" / "1" / "src.txt").write_text("x")
    keep = box.data / "my-own-notes"
    keep.mkdir()
    worker = running_worker(box)
    thread = worker.start_sweep()
    thread.join(5)
    assert not piece.exists() and keep.exists()


def test_lv170_the_start_does_not_wait_for_the_sweep_before_it_goes_on_to_register(
    home, monkeypatch
):
    """조각이 많아도 등록 · heartbeat 가 늦지 않는다 — 치우기는 스레드이고 시작은 기다리지 않는다
    (§13 11)."""
    import threading

    box = Box(home, monkeypatch, "http://127.0.0.1:9", services=False)
    release = threading.Event()

    def slow_sweep(data, *, stop, log):
        release.wait(3)  # 시험이 풀어 줄 때까지 — 변이로 시작이 기다리면 이 상한에서 풀린다
        return 0, []

    monkeypatch.setattr(rw.leave_cleanup, "sweep_leftovers", slow_sweep)
    worker = running_worker(box)
    seen: dict[str, Any] = {}

    class Reached(Exception):
        pass

    real_start = worker.start_sweep

    def start_sweep() -> Any:
        seen["thread"] = real_start()
        return seen["thread"]

    def next_step() -> None:
        seen["sweeping"] = seen["thread"].is_alive()  # 등록으로 가는 길의 첫 걸음에 닿았다
        release.set()
        raise Reached

    monkeypatch.setattr(worker, "check_protocol", lambda: None)
    monkeypatch.setattr(worker, "prepare_sessions", lambda: None)
    monkeypatch.setattr(worker, "start_sweep", start_sweep)
    monkeypatch.setattr(worker, "send_dead_queues", next_step)
    with pytest.raises(Reached):
        worker._run()
    seen["thread"].join(5)
    assert seen["sweeping"] is True


class J6Worker(rw.RemoteWorker):
    """`run()` 이 검증된 401(J6)로 끝난 것처럼 돌려주는 워커 — 진짜 서버는 없다."""

    hook: Any = None

    def run(self) -> int:
        if J6Worker.hook is not None:
            J6Worker.hook(self)
        self.terminal_reason = "token_rejected"
        self.finishing = "token_rejected"
        return 0


@pytest.fixture
def j6(monkeypatch):
    J6Worker.hook = None
    monkeypatch.setattr(rw, "RemoteWorker", J6Worker)
    yield J6Worker
    J6Worker.hook = None


def test_lv98_a_worker_that_ends_on_a_proved_401_removes_its_service_and_settings_from_inside(
    home, monkeypatch, scripted, j6
):
    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=True)
    (box.data / "workspaces" / "5").mkdir(parents=True)
    names: list[str] = []
    j6.hook = lambda w: names.append("run")
    assert cli.cmd_worker(args_of(box)) == 0
    assert names == ["run"]
    assert not box.config.exists() and not box.service.exists()
    assert box.marker() is None and not (box.data / "workspaces").exists()
    calls = box.fake.names()
    assert not any("bootout" in c for c in calls)  # 안에서는 내리지 않는다
    assert sum(1 for c in calls if c.startswith("launchctl disable")) == 1


def _handed_over_worker(home, monkeypatch, scripted, *, lane_alive: bool):
    """`leaving` 을 본 워커가 `hand_over` 로 알리미가 된다 — 자기 세션 잠금을 아직 쥐고 있다.
    `lane_alive` 면 레인 스레드 하나가 `run()` 의 join 시간 안에 끝나지 않았다. 돌려주는 값은
    (종료 코드, 작업 폴더, 설정 파일)이다."""
    import fcntl
    import threading
    from types import SimpleNamespace

    srv = scripted({GET: [GONE]})
    box = leaving_box(home, monkeypatch, srv.url)
    sid = "d" * 32
    session = box.data / "worker-sessions" / sid
    session.mkdir(parents=True)
    fd = os.open(session / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    job = box.data / "workspaces" / "9"
    job.mkdir(parents=True)
    release = threading.Event()
    lane = threading.Thread(target=lambda: release.wait(30), daemon=True)
    lane.start()
    threads = [lane] if lane_alive else []
    if not lane_alive:
        release.set()
        lane.join(5)
    worker = SimpleNamespace(
        release_session_locks=lambda: None,
        _leave_halt=None,
        leave_lock=None,
        session_id=sid,
        _threads=threads,
    )
    cfg = cli._worker_config(box.args())
    try:
        code = ln.hand_over(box.args(), cfg, worker)
    finally:
        release.set()
        os.close(fd)
    return code, job, box.config


def test_lv128_a_lane_that_outlived_the_join_keeps_the_workspace_and_the_settings(
    home, monkeypatch, scripted
):
    """`run()` 은 레인을 기다리다 시간이 지나면 돌아온다 — 아직 도는 잡의 작업 폴더는 지우지 않는다.
    치우기가 자기 세션을 「남」으로 읽어 `live_worker` 로 멈추고, `left` 기동이 나중에 끝낸다."""
    code, job, config = _handed_over_worker(home, monkeypatch, scripted, lane_alive=True)
    assert code == 0
    assert job.exists() and config.exists()


def test_lv128_when_every_lane_has_ended_the_own_session_is_left_out_and_all_goes(
    home, monkeypatch, scripted
):
    code, job, config = _handed_over_worker(home, monkeypatch, scripted, lane_alive=False)
    assert code == 0
    assert not job.exists() and not config.exists()


def test_lv163_the_dead_session_locks_are_let_go_before_the_cleanup_starts(
    home, monkeypatch, scripted
):
    """같은 프로세스가 죽은 세션 폴더를 다시 잠그려 해도 `flock` 은 연 파일마다라 막힌다 — 치우기를
    부르기 앞에 그 잠금과 박동을 놓는다(§13 12)."""
    from types import SimpleNamespace

    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=False)
    order: list[str] = []

    def fake_clean(_args, **kw):
        order.append("clean")
        return SimpleNamespace(state="done", left=[], blocked=[], kept=[])

    monkeypatch.setattr(ln.leave_cleanup, "clean", fake_clean)
    worker = SimpleNamespace(
        release_session_locks=lambda: order.append("locks"),
        release_leave=lambda: order.append("leave"),
        session_id="b" * 32,
        signalled=False,
    )
    cfg = cli._worker_config(box.args())
    assert ln.clean_inside(box.args(), cfg, worker) == 0
    assert order[-1] == "clean" and "locks" in order[:-1] and "leave" in order[:-1], order


def test_lv163_the_exited_state_is_never_written_after_the_cleanup(home, monkeypatch, scripted):
    """짝지은 워커의 `exited` 는 `run()` 이 돌아오며 쓴다 — 치운 뒤에 쓰면 지운 `pair-state/` 가
    되살아난다. 안의 치우기는 상태 파일을 다시 쓰지 않는다."""
    from types import SimpleNamespace

    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=False)
    order: list[str] = []

    def fake_clean(_args, **kw):
        order.append("clean")
        return SimpleNamespace(state="done", left=[], blocked=[], kept=[])

    monkeypatch.setattr(ln.leave_cleanup, "clean", fake_clean)
    worker = SimpleNamespace(
        release_session_locks=lambda: None,
        release_leave=lambda: None,
        close_pair_state=lambda code: order.append("exited"),
        session_id="c" * 32,
        signalled=False,
    )
    cfg = cli._worker_config(box.args())
    assert ln.clean_inside(box.args(), cfg, worker) == 0
    assert order == ["clean"], order


def test_lv99_a_worker_whose_config_already_holds_another_token_removes_nothing(
    home, monkeypatch, scripted, j6
):
    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=False)
    (box.data / "workspaces" / "5").mkdir(parents=True)

    def paired_again(worker: rw.RemoteWorker) -> None:
        box.config.write_text(box.config.read_text().replace(T1, "tok-new-eeeeeeee"))

    j6.hook = paired_again
    assert cli.cmd_worker(args_of(box)) == 0
    assert box.config.exists() and (box.data / "workspaces" / "5").exists()
    assert box.marker() is None


def test_lv128_nothing_is_removed_until_the_running_job_has_ended(home, monkeypatch, scripted, j6):
    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=False)
    job_dir = box.data / "workspaces" / "9"
    job_dir.mkdir(parents=True)
    seen: list[tuple[bool, bool]] = []
    j6.hook = lambda w: seen.append((box.config.exists(), job_dir.exists()))
    assert cli.cmd_worker(args_of(box)) == 0
    assert seen == [(True, True)]  # run() 안에서는 둘 다 그대로였다
    assert not box.config.exists() and not job_dir.exists()


def test_lv128_the_worker_that_begins_finishing_on_a_proved_401_removes_nothing_itself(
    home, monkeypatch, scripted
):
    """검증된 401 은 새 claim 을 막을 뿐이다 — 치우기는 도는 잡이 모두 끝난 뒤 `run()` 이 돌아와서
    한다. 끝내기 시작하는 순간에는 설정도 작업 폴더도 그대로다."""
    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=False)
    job_dir = box.data / "workspaces" / "9"
    job_dir.mkdir(parents=True)
    worker = running_worker(box)
    worker.config.path = box.config
    worker._begin_finishing("token_rejected")
    assert worker.finishing == "token_rejected"
    assert box.config.exists() and job_dir.exists()


def test_lv162_a_marker_that_cannot_be_written_does_not_stop_the_cleanup_after_a_proved_401(
    home, monkeypatch, scripted, j6
):
    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=False)
    (box.data / "workspaces" / "5").mkdir(parents=True)
    monkeypatch.setattr(
        leave_marker, "write_marker", lambda *a, **k: OSError(errno.ENOSPC, "no space")
    )
    assert cli.cmd_worker(args_of(box)) == 0
    assert not box.config.exists() and not (box.data / "workspaces").exists()


def test_lv98_a_worker_that_ends_for_another_reason_removes_nothing(
    home, monkeypatch, scripted, j6
):
    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=False)
    j6.hook = lambda w: setattr(w, "_skip", True)

    def other(self: rw.RemoteWorker) -> int:
        self.terminal_reason = "fenced"
        return 0

    monkeypatch.setattr(J6Worker, "run", other)
    assert cli.cmd_worker(args_of(box)) == 0
    assert box.config.exists()


def test_lv117_a_worker_that_stopped_for_leaving_continues_as_the_notifier_with_its_lock(
    home, monkeypatch, scripted, j6
):
    srv = scripted({})
    box = Box(home, monkeypatch, srv.url, services=False)
    seen: dict[str, Any] = {}

    def enter(worker: rw.RemoteWorker) -> None:
        put_marker(box, "leaving")
        worker.leave_check()
        seen["state"] = worker.leave_state

    def fake_run(
        args: Any, cfg: Any, env: Any = None, *, lock: Any = None, own_session: Any = None
    ) -> int:
        seen["lock"] = lock
        if lock and lock[1] is not None:
            os.close(lock[1])
        return 0

    j6.hook = enter
    monkeypatch.setattr(J6Worker, "run", lambda self: (enter(self), 0)[1])
    monkeypatch.setattr(ln, "run", fake_run)
    assert cli.cmd_worker(args_of(box)) == 0
    assert seen["state"] == "leaving" and seen["lock"][0] == "mine"
    assert box.config.exists()  # 알리미가 돌고 있으니 아직 치우지 않았다


class StopAfter:
    """`stopping` 대역 — 처음 `wait` 는 거짓(한 바퀴 돈다), 그다음은 참이다. 진짜 기다림은 없다."""

    def __init__(self) -> None:
        self.waits = 0
        self.flag = False

    def wait(self, timeout: float | None = None) -> bool:
        self.waits += 1
        return self.waits > 1 or self.flag

    def set(self) -> None:
        self.flag = True

    def is_set(self) -> bool:
        return self.flag


def test_lv117_the_heartbeat_loop_looks_at_the_marker_on_every_turn(home, monkeypatch):
    box = Box(home, monkeypatch, "http://127.0.0.1:9", services=False)
    put_marker(box, "leaving")
    worker = running_worker(box)
    worker.stopping = StopAfter()  # type: ignore[assignment]
    worker._heartbeat_loop()
    assert worker.leave_state == "leaving"
    assert worker.client.token_closed == "leaving"
    worker.release_leave()


def test_lv35_the_notifier_a_worker_becomes_cleans_with_the_workers_own_session(
    home, monkeypatch, scripted
):
    """도는 워커가 `leaving` 을 보고 알리미가 되면 그 프로세스의 세션 잠금이 아직 쥐어져 있다 —
    치우기가 그것을 「도는 다른 워커」로 읽어 멈추지 않게 자기 세션을 뺀다."""
    from types import SimpleNamespace

    srv = scripted({GET: [GONE]})
    box = leaving_box(home, monkeypatch, srv.url)
    seen: dict[str, Any] = {}

    def fake_clean(_args, **kw):
        seen.update(kw)
        return SimpleNamespace(state="done", left=[], blocked=[], kept=[])

    monkeypatch.setattr(ln.leave_cleanup, "clean", fake_clean)
    worker = SimpleNamespace(
        release_session_locks=lambda: None,
        _leave_halt=None,
        leave_lock=None,
        session_id="a" * 32,
    )
    cfg = cli._worker_config(box.args())
    assert ln.hand_over(box.args(), cfg, worker) == 0
    assert seen.get("own_session") == "a" * 32, seen
