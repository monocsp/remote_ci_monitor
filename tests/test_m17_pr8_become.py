# ruff: noqa: F811  # 픽스처(`srv` · `fake_services`)를 가져와 인자로 받는다
"""M17 PR8 — Windows 컴퓨터가 메인 교체의 대상이 되고(WM50 · WM53) 옛 메인이 되어도 된다(WM51) —
도중에 죽어도 메인은 하나이고 잡을 잃지 않는다(WM52). `docs/m17-workplan.md` §4.6, F4.

옛 메인 A 는 진짜 HTTP 서버 + 주입 시계(`HandoverServer`), 대상 B 의 러너는 진짜 `WorkerClient`
로 말한다(`test_e2e_handover.Bed`). B 가 Windows 인 척하는 것은 `win_target` 이다: 러너의 플랫폼을
`win32` 로, 서비스 관리자를 작업 스케줄러(`TASK`)로 하고 `install` 의 등록 · 제거를 기록한다 —
진짜 작업 스케줄러 · UAC · 방화벽에는 닿지 않는다. Windows 가 아닌 호스트에서는 `winfiles` 의
비공개 쓰기도 가짜다. 모든 자리(HOME · USERPROFILE · LOCALAPPDATA · APPDATA · ProgramData · XDG)는
임시 폴더다.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import install, winapi, winfiles
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core import setup as core
from test_e2e_handover import (  # noqa: F401 — `srv` 는 픽스처
    LOGS,
    STAGES,
    Bed,
    install_retired_main,
    job_rows,
    seed_files,
    srv,
)
from test_m17_pr7_setup import PYTHONW, SID
from test_m17_pr8_files import pc as fake_private  # noqa: F401 — 가짜 비공개 쓰기
from test_m17_pr8_round1_prepare import FakeTasks

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")


@pytest.fixture
def iso(tmp_path, monkeypatch) -> None:
    """윈도 사용자 폴더도 임시 폴더다 — 진짜 `%LOCALAPPDATA%\rcm` 에 닿지 않는다."""
    for name, sub in (
        ("APPDATA", "roaming"),
        ("LOCALAPPDATA", "local"),
        ("ProgramData", "programdata"),
        ("XDG_STATE_HOME", "xdg-state"),
        ("XDG_CACHE_HOME", "xdg-cache"),
    ):
        monkeypatch.setenv(name, str(tmp_path / sub))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))


@pytest.fixture
def win_target(request, monkeypatch, iso, fake_services, srv) -> SimpleNamespace:  # noqa: F811
    """대상 B 가 Windows. 메인 교체는 승인을 받지 않는다(M17 PR8 D1): 설치가 미리 준비한 작업을
    `started`(라벨 · 역할 · 설정) 로 띄우고 `ended`(라벨)로 멈춘다. `register_service` ·
    `remove_service` · 승인(UAC)은 부르면 시험이 깨진다 — 그 기록(`registered` · `removed`)은 늘
    비어 있어야 한다."""
    # 다른 OS 의 호스트: 서버(`srv`)가 먼저 서야 한다 — Windows 인 척하면 `pair.key` 의 접근 목록을
    # 읽으려 든다. 그 뒤에 비공개 쓰기도 가짜로 둔다
    if sys.platform != "win32":
        request.getfixturevalue("fake_private")
    seen = SimpleNamespace(
        registered=[],
        removed=[],
        started=[],
        ended=[],
        fail_start=False,
        problem=None,
        ports=list(range(8787, 8987)),
        record_error=None,
        elevated=[],  # 승인(UAC)을 부르려던 흔적 — 늘 비어 있어야 한다(R1)
        sched=FakeTasks(),  # 진짜 작업 스케줄러에 닿지 않는다 — 부른 schtasks 가 여기 남는다
    )
    seen.sid = winapi.user_sid() if sys.platform == "win32" else SID  # 진짜 접근 목록은 진짜 SID
    monkeypatch.setattr(rcm_setup, "find_pythonw", lambda: PYTHONW)
    monkeypatch.setattr(rcm_setup, "_task_account", lambda: seen.sid, raising=False)

    def register(service_file, *, label, manager):
        seen.registered.append((label, manager))
        raise AssertionError("a handover registered a service — it must start the prepared task")

    def remove(label, *, manager, from_inside=False):
        seen.removed.append((label, manager))
        raise AssertionError("a handover removed a service — it must never delete a task")

    def forbidden(*a, **k):
        seen.elevated.append(a)
        raise AssertionError("a handover asked for the administrator step")

    def start(label, role, config):
        if seen.fail_start:
            raise install.ServiceError("the task was not started")
        seen.started.append((label, role, Path(config)))

    def end(label, config):
        seen.ended.append(label)

    def ports():
        if seen.record_error is not None:
            raise seen.record_error
        return list(seen.ports)

    sched = seen.sched
    for name, value in (  # 이미 가짜인 `scan` 은 두고, 작업 스케줄러에 닿는 것만 바꾼다
        ("run", sched.run),
        ("task_xml", sched.xml),
        (
            "task_state",
            lambda label: sched.state.get(label, "Ready" if label in sched.tasks else None),
        ),
        ("sid", lambda: seen.sid),
        ("account_sid", lambda name: seen.sid),
        ("rcm_python", lambda command: True),
        ("pythonw", lambda: PYTHONW),
        ("system_folder", lambda: r"C:\Windows\System32"),
        ("sleep", lambda seconds: None),
    ):
        monkeypatch.setattr(install.SYSTEM, name, value)
    monkeypatch.setattr(install, "register_service", register)
    monkeypatch.setattr(install, "remove_service", remove)
    monkeypatch.setattr(install.SYSTEM, "elevate", forbidden)
    monkeypatch.setattr(install.SYSTEM, "run_elevated", forbidden)
    seen.deps = dict(
        prepared_ports=ports,
        task_problem=lambda label, role, config: seen.problem,
        start_task=start,
        end_task=end,
    )
    return seen


def windows_bed(tmp_path, srv, target) -> Bed:  # noqa: F811
    bed = Bed(tmp_path, srv)
    bed.deps.platform = "win32"
    bed.deps.manager = lambda: core.TASK
    for name, fn in target.deps.items():
        setattr(bed.deps, name, fn)
    return bed


# ── 서비스 파일: 작업 스케줄러에는 작업 XML 을 준다 ───────────────────────────────


@pytest.mark.parametrize(("role", "kind"), [("coordinator", "serve"), ("worker", "worker")])
def test_wm50_the_task_manager_gets_a_task_xml_and_not_a_systemd_unit(
    win_target, tmp_path, role, kind
):
    cfg = tmp_path / "cfg" / f"{kind}.toml"
    label = "com.example.rcm-test"
    data = rcm_setup._render_service(
        SimpleNamespace(role=role, config=cfg),
        core.TASK,
        rcm=Path("rcm.exe"),
        home=tmp_path,
        label=label,
        log=tmp_path / "rcm.log",
    )
    facts = core.task_facts(data)
    assert (facts.command, facts.user) == (PYTHONW, win_target.sid)
    assert facts.arguments == tuple(core.keeper_arguments(cfg, kind))
    assert (facts.logon, facts.run_level) == ("S4U", "LeastPrivilege")
    assert b"[Unit]" not in data


# ── 대상 점검 (WM53) ─────────────────────────────────────────────────────────


def test_wm53_a_windows_target_is_not_refused_as_target_windows(win_target, srv, tmp_path):
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "committed"
    assert bed.last().get("code") != "target_windows"
    assert srv.row()["to_url"]


# ── 대상이 Windows 인 정상 길 (WM50) ─────────────────────────────────────────


def submit_body() -> dict:
    """`srv.submit` 와 같은 tree 잡 본문 — 새 메인의 서버에 직접 낸다."""
    from test_server import TREE_HASH

    source = {
        "mode": "tree",
        "repo": "org/app",
        "base_sha": "abc123f",
        "dirty": True,
        "tree_hash": TREE_HASH,
        "bytes": 10,
    }
    return {
        "preset": "ok",
        "inputs": {},
        "source": source,
        "requester_label": "alice@host",
        "join": False,
    }


def count_jobs(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
    finally:
        conn.close()


def test_wm50_a_windows_target_receives_the_queue_the_key_and_starts_its_prepared_server_task(
    win_target, srv, tmp_path, monkeypatch
):
    seed_files(srv, LOGS)
    srv.queued_job(priority="low")
    srv.queued_job(token="admin", priority="high")
    before = job_rows(srv.store)
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "committed"
    assert count_jobs(bed.server_data / "rcm.sqlite3") == len(before) == 2
    assert len((bed.server_data / "pair.key").read_bytes()) == 32
    # 승인 없이: 설치가 미리 등록한 작업을 놓은 설정으로 띄운다(D1) — 등록도 삭제도 없다
    config = bed.config_dir / "server.toml"
    assert win_target.started == [(core.default_label("coordinator"), "serve", config)]
    assert win_target.registered == [] and win_target.removed == []
    assert win_target.elevated == []  # 승인을 부르려던 흔적도 없다(T1)
    assert srv.marker() is not None or srv.row() is not None  # A 는 아직 확인 전이거나 은퇴 뒤다
    # 끝까지: 새 메인이 살아나는 길(옛 워커 작업 정리)까지 간 뒤에도 등록 · 삭제 · 승인이 없다(T1)
    from remote_ci_monitor import handover as handover_mod
    from test_e2e_handover import StartedB

    monkeypatch.setattr(handover_mod, "_manager", lambda: core.TASK)
    b = StartedB(bed, srv, monkeypatch)
    try:
        b.go_live()
        assert win_target.registered == [] and win_target.removed == []
        assert win_target.elevated == []
        assert b.req("POST", "/jobs", token="alice", json_body=submit_body())[0] == 201
    finally:
        b.close()


@windows_only
def test_wm50_real_the_placed_database_and_key_are_private_to_this_account(
    win_target, srv, tmp_path
):
    srv.queued_job()
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "committed"
    for name in ("rcm.sqlite3", "pair.key"):
        assert winfiles.private_problem(bed.server_data / name) is None, name


def test_wm50_a_prepared_task_that_does_not_start_rolls_back_and_leaves_one_coordinator(
    win_target, srv, tmp_path
):
    win_target.fail_start = True
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "rolled_back"
    assert srv.marker() is None and not (bed.config_dir / "server.toml").exists()
    assert not (bed.server_data / "rcm.sqlite3").exists()


# ── 옛 메인이 Windows 였던 대상(WM51 의 서비스 쪽) ───────────────────────────────


def test_wm51_a_retired_windows_main_that_becomes_the_main_again_has_its_server_task_restarted(
    win_target,
    srv,
    tmp_path,
    fake_services,  # noqa: F811
):
    bed = windows_bed(tmp_path, srv, win_target)
    install_retired_main(bed, fake_services, 9411)
    win_target.ports.append(9411)  # 그 포트의 규칙도 설치가 만들어 두었다
    bed.deps.port_free = lambda port: port != 9411
    assert bed.run() == "committed"
    label = core.default_label("coordinator")
    # 은퇴 모드로 돌던 작업은 지우지 않는다(D2) — 멈췄다 새 설정으로 다시 띄운다
    assert win_target.removed == [] and win_target.registered == []
    assert win_target.started == [(label, "serve", bed.config_dir / "server.toml")]


# ── 도중에 죽어도 (WM52) ─────────────────────────────────────────────────────


@pytest.mark.parametrize("stage", STAGES)
def test_wm52_a_windows_runner_killed_at_any_boundary_ends_with_exactly_one_coordinator(
    win_target, srv, tmp_path, monkeypatch, stage
):
    """어느 경계에서 죽어도 메인은 하나이고, 살아남은 메인에 **같은 잡이 같은 모습으로** 있다.
    알아볼 수 있는 잡(우선순위 · 요청자가 다르고 하나는 취소됨)을 심고 행 전체를 견준다. 새 메인이
    섰으면 대기(pending)에서 살아(live) 나서도 같다."""
    from remote_ci_monitor.handover import Crash
    from test_e2e_handover import StartedB

    seed_files(srv, LOGS)
    srv.queued_job(priority="low")
    srv.queued_job(token="admin", priority="high")
    srv.queued_job(priority="normal")
    gone = srv.queued_job()
    srv.cancel(gone)
    jobs = job_rows(srv.store)
    assert len(jobs) == 4 and {r["priority"] for r in jobs} >= {-1, 0, 1}
    bed = windows_bed(tmp_path, srv, win_target)
    bed.crash_at = stage
    with pytest.raises(Crash):
        bed.run()
    bed.resume()
    a_main = srv.marker() is None
    b_main = srv.marker() is not None and (bed.infile() or {}).get("retired_proof") is not None
    b_files = (bed.server_data / "rcm.sqlite3").exists()
    assert a_main != b_main and a_main != b_files
    if a_main:
        assert job_rows(srv.store) == jobs  # 옛 메인이 그대로 메인이다 — 행 전체가 같다
        assert srv.submit()[0] == 201  # 표식이 아니라 일을 받는지로 스스로 증명한다(T2)
        return
    from remote_ci_monitor import handover as handover_mod

    # 진짜 Windows 갈래로 간다 — `finish_live_services` 가 작업 스케줄러 갈래를 타야 지움 · 등록 ·
    # 승인을 부르는지 보인다. 부르면 대역이 `AssertionError` 를 내고 기록이 남는다(T1)
    monkeypatch.setattr(handover_mod, "_manager", lambda: core.TASK)
    b = StartedB(bed, srv, monkeypatch)
    try:
        assert b.store.handover_row()["state"] == ch.PENDING  # 새 메인은 대기로 선다
        assert job_rows(b.store) == jobs
        # 옛 메인은 은퇴했으니 일을 받지 않는다 — 표식을 믿지 않고 직접 묻는다(T2). 대기 B 도
        # 따로 물어 둘 다 받는 순간이 없음을 본다
        assert srv.submit()[0] != 201
        assert b.req("POST", "/jobs", token="alice", json_body=submit_body())[0] == 409
        b.go_live()  # pending → live
        assert win_target.removed == [] and win_target.registered == []
        assert win_target.elevated == []
        assert b.store.handover_row() is None
        live = job_rows(b.store)  # 살아난 B 의 레인이 대기 중인 잡을 집을 수 있다 — 상태만 앞서간다
        assert [{k: v for k, v in r.items() if k != "state"} for r in live] == [
            {k: v for k, v in r.items() if k != "state"} for r in jobs
        ]
        # 상태는 원래 상태마다 허용된 길로만 바뀐다(T2) — 취소된 잡은 그대로, 대기 잡은 대기이거나
        # 레인이 집은 뒤의 상태다. 상태를 통째로 빼고 견주지 않는다
        allowed = {
            "cancelled": {"cancelled"},
            "queued": {"queued", "running", "succeeded", "failed"},
        }
        for before, after in zip(jobs, live, strict=True):
            assert after["state"] in allowed[before["state"]], (before["state"], after["state"])
        assert [r["state"] for r in live if r["id"] == gone] == ["cancelled"]
        # 새 메인은 살아난 뒤 스스로 일을 받는다 — 그리고 옛 메인과 둘 다 받는 순간은 없다
        assert b.req("POST", "/jobs", token="alice", json_body=submit_body())[0] == 201
        assert srv.submit()[0] != 201
    finally:
        b.close()


def test_wm52_a_killed_windows_runner_leaves_a_silent_target_that_the_admin_can_cancel(
    win_target, srv, tmp_path
):
    from remote_ci_monitor.handover import Crash

    srv.queued_job()
    before = job_rows(srv.store)
    bed = windows_bed(tmp_path, srv, win_target)
    bed.crash_at = "step:place"  # DB 를 받은 뒤 · 서버를 올리기 전에 프로세스가 죽는다
    with pytest.raises(Crash):
        bed.run()
    assert srv.state() == ch.SEALED
    srv.clock.advance(ch.LEASE_SECONDS + 1)
    view = srv.app.handover_get()["handover"]
    assert view["target_silent"] is True  # 시한이 지났다 — 웹이 되돌리기 · 취소를 보인다
    assert srv.marker() is None  # 옛 메인은 아직 메인이다
    status, _ = srv.submit()
    assert status == 409  # 봉인된 동안 새 잡을 받지 않는다 — 두 메인이 잡을 주지 않는다
    status, body = srv.api("DELETE", "/api/handover")
    assert status == 200, body
    status, _ = srv.submit()
    assert status == 201  # 취소하면 옛 메인이 다시 받는다
    assert job_rows(srv.store)[: len(before)] == before


# ── 옛 메인이 Windows 일 때 은퇴가 남기는 것(WM99) ───────────────────────────────


def test_wm99_the_retirement_of_a_windows_main_writes_the_mark_and_says_it_changed_nothing(
    win_target,
    srv,
    monkeypatch,  # noqa: F811
):
    from remote_ci_monitor import handover
    from test_handover_retire import retire

    said: list[str] = []
    marks: list[str] = []
    srv.app.log = said.append
    monkeypatch.setattr(handover, "become_sub", lambda *a, **k: None)  # 서비스는 건드리지 않는다
    monkeypatch.setattr(rcm_setup, "mark_revert", lambda: marks.append("marked"))
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    text = chr(10).join(said)
    assert marks == ["marked"]  # 승격 없이는 규칙 · 범주를 못 바꾼다 — 표시만 쓴다
    assert "unchanged" in text and core.REVERT_NETWORK_COMMAND in text
    assert "reverted" not in text.lower()


def test_wm99_the_wording_never_claims_a_revert_and_names_the_elevated_command():
    lines = core.network_unchanged_lines(marked=True)
    text = " ".join(lines).lower()
    assert "unchanged" in text and "rcm setup --revert-network" in text
    assert "reverted" not in text and "were removed" not in text
    # 표시를 못 써도 명령은 말한다(C3) — 표시가 없다는 말은 따로 한다
    unmarked = " ".join(core.network_unchanged_lines(marked=False))
    assert "rcm setup --revert-network" in unmarked and "could not be written" in unmarked


def test_wm99_the_mark_is_written_where_the_next_setup_looks_for_it(iso, tmp_path):
    assert rcm_setup.revert_wanted() is False
    rcm_setup.mark_revert()
    assert rcm_setup.revert_wanted() is True
    rcm_setup.mark_revert()  # 두 번 써도 같다
    assert rcm_setup.revert_wanted() is True
    rcm_setup.clear_revert()
    assert rcm_setup.revert_wanted() is False


def test_wm99_a_posix_retirement_writes_no_mark(srv, monkeypatch, fake_services):  # noqa: F811
    from remote_ci_monitor import handover
    from test_handover_retire import retire

    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(rcm_setup, "mark_revert", lambda: pytest.fail("marked"))
    monkeypatch.setattr(handover, "become_sub", lambda *a, **k: None)
    srv.app.log = lambda text: None
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
