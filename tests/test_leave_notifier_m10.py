"""M10 PR1 — 알리미와 표식을 지키는 워커의 기동(docs/m10-workplan.md §4.3 · §4.5 · §13).

대체 서버(`Scripted`) · 주입 홈(`Box`) · 주입 시계에서 돈다. 진짜 sleep 도 launchctl 도 없다.
"""

from __future__ import annotations

import argparse
import errno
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
    stage.env.wait = lambda s: (box.tick.sleep(1800), stage.wait(0) and False)[1]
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
