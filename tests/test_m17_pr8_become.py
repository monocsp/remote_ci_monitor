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
    """대상 B 가 Windows. `registered` 는 올린 서비스(라벨 · 관리자 · 파일 바이트), `removed` 는
    내린 서비스(라벨 · 관리자)다."""
    # 다른 OS 의 호스트: 서버(`srv`)가 먼저 서야 한다 — Windows 인 척하면 `pair.key` 의 접근 목록을
    # 읽으려 든다. 그 뒤에 비공개 쓰기도 가짜로 둔다
    if sys.platform != "win32":
        request.getfixturevalue("fake_private")
    seen = SimpleNamespace(registered=[], removed=[], fail_register=False)
    seen.sid = winapi.user_sid() if sys.platform == "win32" else SID  # 진짜 접근 목록은 진짜 SID
    monkeypatch.setattr(rcm_setup, "find_pythonw", lambda: PYTHONW)
    monkeypatch.setattr(rcm_setup, "_task_account", lambda: seen.sid, raising=False)

    def register(service_file, *, label, manager):
        if seen.fail_register:
            raise install.ServiceError("the task was not registered")
        seen.registered.append((label, manager, Path(service_file).read_bytes()))

    def remove(label, *, manager, from_inside=False):
        seen.removed.append((label, manager))

    monkeypatch.setattr(install, "register_service", register)
    monkeypatch.setattr(install, "remove_service", remove)
    return seen


def windows_bed(tmp_path, srv) -> Bed:  # noqa: F811
    bed = Bed(tmp_path, srv)
    bed.deps.platform = "win32"
    bed.deps.manager = lambda: core.TASK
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
    bed = windows_bed(tmp_path, srv)
    assert bed.run() == "committed"
    assert bed.last().get("code") != "target_windows"
    assert srv.row()["to_url"]


# ── 대상이 Windows 인 정상 길 (WM50) ─────────────────────────────────────────


def count_jobs(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
    finally:
        conn.close()


def test_wm50_a_windows_target_receives_the_queue_the_key_and_registers_a_server_task(
    win_target, srv, tmp_path
):
    seed_files(srv, LOGS)
    srv.queued_job(priority="low")
    srv.queued_job(token="admin", priority="high")
    before = job_rows(srv.store)
    bed = windows_bed(tmp_path, srv)
    assert bed.run() == "committed"
    assert count_jobs(bed.server_data / "rcm.sqlite3") == len(before) == 2
    assert len((bed.server_data / "pair.key").read_bytes()) == 32
    ((label, manager, data),) = win_target.registered
    assert (label, manager) == (core.default_label("coordinator"), core.TASK)
    facts = core.task_facts(data)
    assert facts.command == PYTHONW and facts.user == win_target.sid
    assert facts.arguments == tuple(core.keeper_arguments(bed.config_dir / "server.toml", "serve"))
    assert srv.marker() is not None or srv.row() is not None  # A 는 아직 확인 전이거나 은퇴 뒤다


@windows_only
def test_wm50_real_the_placed_database_and_key_are_private_to_this_account(
    win_target, srv, tmp_path
):
    srv.queued_job()
    bed = windows_bed(tmp_path, srv)
    assert bed.run() == "committed"
    for name in ("rcm.sqlite3", "pair.key"):
        assert winfiles.private_problem(bed.server_data / name) is None, name


def test_wm50_a_failing_task_registration_rolls_back_and_leaves_one_coordinator(
    win_target, srv, tmp_path
):
    win_target.fail_register = True
    bed = windows_bed(tmp_path, srv)
    assert bed.run() == "rolled_back"
    assert srv.marker() is None and not (bed.config_dir / "server.toml").exists()
    assert not (bed.server_data / "rcm.sqlite3").exists()


# ── 옛 메인이 Windows 였던 대상(WM51 의 서비스 쪽) ───────────────────────────────


def test_wm51_a_retired_windows_main_that_becomes_the_main_again_loses_its_server_task_first(
    win_target,
    srv,
    tmp_path,
    fake_services,  # noqa: F811
):
    bed = windows_bed(tmp_path, srv)
    install_retired_main(bed, fake_services, 9411)
    bed.deps.port_free = lambda port: port != 9411
    assert bed.run() == "committed"
    label = core.default_label("coordinator")
    assert win_target.removed == [(label, core.TASK)]
    assert [r[:2] for r in win_target.registered] == [(label, core.TASK)]


# ── 도중에 죽어도 (WM52) ─────────────────────────────────────────────────────


@pytest.mark.parametrize("stage", STAGES)
def test_wm52_a_windows_runner_killed_at_any_boundary_ends_with_exactly_one_coordinator(
    win_target, srv, tmp_path, stage
):
    from remote_ci_monitor.handover import Crash

    seed_files(srv, LOGS)
    jobs = job_rows(srv.store)
    bed = windows_bed(tmp_path, srv)
    bed.crash_at = stage
    with pytest.raises(Crash):
        bed.run()
    bed.resume()
    a_main = srv.marker() is None
    b_main = srv.marker() is not None and (bed.infile() or {}).get("retired_proof") is not None
    b_files = (bed.server_data / "rcm.sqlite3").exists()
    assert a_main != b_main and a_main != b_files
    assert job_rows(srv.store) == jobs  # 잡을 잃지 않았다


def test_wm52_a_killed_windows_runner_leaves_a_silent_target_that_the_admin_can_cancel(
    win_target, srv, tmp_path
):
    from remote_ci_monitor.handover import Crash

    srv.queued_job()
    before = job_rows(srv.store)
    bed = windows_bed(tmp_path, srv)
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
    assert "rcm setup --revert-network" not in " ".join(core.network_unchanged_lines(marked=False))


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
