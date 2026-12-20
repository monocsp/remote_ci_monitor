# ruff: noqa: F811  # 픽스처(`srv` · `iso` …)를 가져와 인자로 받는다
"""M17 PR8 1라운드 — 옛 메인 A 쪽(Windows): 은퇴가 승인 없이 준비된 워커 작업을 띄우고(D1, C2),
되돌릴 것이 있다는 표시를 어느 길에서도 남기며(C1 · C3 · C5), 서버만 돌던 컴퓨터도 쓸 수 있는 워커
설정을 쓴다(B4). 옛 메인은 진짜 HTTP 서버 + 주입 시계(`test_handover_retire` 의 `srv`)다.
시간은 손으로 밀고 모든 자리(HOME · LOCALAPPDATA · ProgramData …)는 임시 폴더다.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from handover_support import TO_URL, fake_services  # noqa: F401
from remote_ci_monitor import handover as handover_mod
from remote_ci_monitor import install, winapi, winfiles
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.become import clean_retired_server
from remote_ci_monitor.core import setup as core
from remote_ci_monitor.handover import pre_serve, read_marker
from test_handover_retire import retire, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso  # noqa: F401

WORKER = core.default_label("worker")


@pytest.fixture
def win_main(request, monkeypatch, iso, fake_services, srv) -> SimpleNamespace:
    """옛 메인이 Windows. 은퇴는 승인을 받지 않는다 — 준비된 워커 작업을 `started` 로 띄운다.
    `register_service` · `remove_service` · 승인(UAC)은 부르면 시험이 깨진다."""
    import sys

    if sys.platform != "win32":
        request.getfixturevalue("fake_private")
    seen = SimpleNamespace(started=[], problem=None, fail_start=False, mark_seen=[], marks=0)

    def forbidden(*a, **k):
        raise AssertionError("a handover registered, removed or elevated at handover time")

    def start(label, *, role, config):
        seen.mark_seen.append(rcm_setup.revert_wanted())  # 활성화 전에 표시가 이미 있나
        if seen.fail_start:
            raise install.ServiceError("the task was not started")
        seen.started.append((label, role, Path(config)))

    monkeypatch.setattr(handover_mod, "_manager", lambda: core.TASK)
    monkeypatch.setattr(install, "register_service", forbidden)
    monkeypatch.setattr(install, "remove_service", forbidden)
    monkeypatch.setattr(install.SYSTEM, "elevate", forbidden)
    monkeypatch.setattr(install.SYSTEM, "run_elevated", forbidden)
    monkeypatch.setattr(install, "start_prepared_task", start)
    monkeypatch.setattr(
        install, "prepared_task_problem", lambda label, *, role, config: seen.problem
    )
    srv.app.handover_windows_problem = lambda: seen.problem
    seen.srv = srv
    seen.conf = srv.cfg.data_dir.with_name(srv.cfg.data_dir.name + "-config") / "worker.toml"
    return seen


def logged(srv) -> list[str]:
    said: list[str] = []
    srv.app.log = said.append
    return said


# ── 은퇴가 준비된 워커 작업을 승인 없이 띄운다(D1) ──────────────────────────────────


def test_d1_a_windows_main_retires_by_starting_its_prepared_worker_task(win_main, srv):
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    assert win_main.started == [(WORKER, "worker", win_main.conf)]
    marker = read_marker(srv.cfg.data_dir)
    assert marker is not None and marker.get("became_sub_at")
    assert tomllib.loads(win_main.conf.read_text(encoding="utf-8"))["server"] == TO_URL


def test_d1_an_activation_that_fails_does_not_end_the_server_and_says_how_to_recover(win_main, srv):
    said = logged(srv)
    win_main.fail_start = True
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True  # 1 로 끝나 지킴이가 되풀이해 띄우는 길이 아니다
    assert srv.app.handover_result == ("retired", None)
    text = "\n".join(said)
    # 3라운드 D1r: 켜지지 않은 작업은 부팅이나 `/Run` 으로 안 뜬다 — 약속하지 않고 준비 명령을 준다
    assert "could not be turned on" in text and core.PREPARE_WORKER_COMMAND in text
    assert f"schtasks /Run /TN {WORKER}" not in text
    marker = read_marker(srv.cfg.data_dir)
    assert marker is not None and not marker.get("became_sub_at")  # 다음에 다시 해 본다
    win_main.fail_start = False
    pre = pre_serve(srv.cfg, lambda: srv.pair_key, lambda m: None)
    assert pre.exit is None and pre.retired is not None
    assert win_main.started == [(WORKER, "worker", win_main.conf)]
    assert read_marker(srv.cfg.data_dir).get("became_sub_at")


def test_d1_a_main_that_is_not_prepared_cannot_even_be_offered_a_handover(win_main, srv):
    win_main.problem = "no task com.remote-ci-monitor.worker is registered"
    status, body = srv.api("POST", "/api/handover", {"target": "build-02"})
    assert status == 409 and body["code"] == "handover_not_prepared"
    assert win_main.problem in body["error"] and core.PREPARE_WORKER_COMMAND in body["error"]
    assert srv.row() is None


def test_d1_the_preparation_is_checked_again_before_the_retirement_is_committed(win_main, srv):
    hid = srv.sealed_and_served()
    win_main.problem = "the task was removed meanwhile"
    status, body = srv.confirm("build-02", hid)
    assert status == 409 and body["code"] == "handover_not_prepared"
    assert srv.marker() is None  # 은퇴를 확정하지 않았다 — 옛 메인이 그대로 메인이다


def test_d1_a_posix_main_is_never_asked_about_a_worker_task(srv, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(install, "prepared_task_problem", lambda *a, **k: pytest.fail("asked"))
    assert handover_mod.retirement_unprepared(srv.cfg) is None


def test_d2_a_retired_windows_main_keeps_its_server_task_and_a_restart_comes_back_retired(
    win_main, srv, monkeypatch
):  # WM51
    """은퇴한 Windows 메인의 서버 작업은 지우지 않는다 — 은퇴 모드로 계속 돈다. 지우거나 끄는 길
    (`remove_service` · 승격)은 이 픽스처에서 부르면 시험이 깨진다. 다시 시작해도 은퇴 모드다."""
    removed: list[str] = []
    monkeypatch.setattr(
        install.SYSTEM, "run", lambda argv: removed.append(" ".join(argv)) or (0, "")
    )
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    assert not any("/Delete" in line or "/Change" in line or "/End" in line for line in removed)
    marker = read_marker(srv.cfg.data_dir)
    assert marker is not None
    # 서버 작업이 다시 `rcm serve` 를 띄워도 새 메인으로 서지 않고 은퇴 모드로 돈다
    pre = pre_serve(srv.cfg, lambda: srv.pair_key, lambda m: None)
    assert pre.exit is None and pre.retired is not None
    assert read_marker(srv.cfg.data_dir) is not None  # 표시를 지우지 않았다


# ── 되돌릴 것이 있다는 표시(C1 · C3 · C5) ──────────────────────────────────────────


def test_c1_the_mark_is_written_when_the_retirement_is_confirmed_before_the_worker_starts(
    win_main, srv
):
    assert rcm_setup.revert_wanted() is False
    hid, _ = retire(srv)
    assert rcm_setup.revert_wanted() is True  # 유예 중에 죽어도 표시는 있다
    assert srv.app.finish_retirement(hid) is True
    assert win_main.mark_seen == [True]  # 워커 활성화 앞에 있었다


def test_c1_a_failed_activation_still_leaves_the_mark(win_main, srv):
    win_main.fail_start = True
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    assert rcm_setup.revert_wanted() is True


def test_c1_a_restart_after_the_sub_step_writes_a_mark_that_could_not_be_written_before(
    win_main, srv, monkeypatch
):
    real = rcm_setup.mark_revert

    def broken():
        raise OSError("the state folder is read-only")

    monkeypatch.setattr(rcm_setup, "mark_revert", broken)
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    assert rcm_setup.revert_wanted() is False and "revert_noted" not in read_marker(
        srv.cfg.data_dir
    )
    monkeypatch.setattr(rcm_setup, "mark_revert", real)
    pre_serve(srv.cfg, lambda: srv.pair_key, lambda m: None)  # 은퇴 모드로 다시 뜬다
    assert rcm_setup.revert_wanted() is True
    assert read_marker(srv.cfg.data_dir).get("revert_noted") is True


def test_c1_the_cleanup_repairs_a_missing_mark_too(win_main, srv):
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    marker = handover_mod.read_marker(srv.cfg.data_dir)
    marker.pop("revert_noted", None)
    handover_mod.write_json_private(handover_mod.marker_path(srv.cfg.data_dir), marker)
    rcm_setup.clear_revert()
    srv.store.close()  # Windows 는 열린 DB 를 지우지 못한다
    worker_data = srv.cfg.data_dir.with_name(srv.cfg.data_dir.name + "-worker")
    assert clean_retired_server(worker_data / handover_mod.RETIRED_SERVER_FILE) is True
    assert rcm_setup.revert_wanted() is True


def test_c1_a_mark_the_user_cleared_after_the_revert_is_not_written_again(win_main, srv):
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    rcm_setup.clear_revert()  # `rcm setup --revert-network` 이 끝났다
    pre_serve(srv.cfg, lambda: srv.pair_key, lambda m: None)
    pre_serve(srv.cfg, lambda: srv.pair_key, lambda m: None)
    assert rcm_setup.revert_wanted() is False


def test_c3_the_command_is_always_printed_and_a_failed_mark_is_said_separately(
    win_main, srv, monkeypatch
):
    said = logged(srv)

    def broken():
        raise OSError("the state folder is read-only")

    monkeypatch.setattr(rcm_setup, "mark_revert", broken)
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    text = "\n".join(said)
    assert core.REVERT_NETWORK_COMMAND in text  # 표시를 못 써도 명령은 말한다
    assert "could not write the revert-wanted mark" in text
    assert "unchanged" in text and "reverted" not in text.lower()


def test_c3_the_wording_names_the_command_with_and_without_the_mark():
    marked = " ".join(core.network_unchanged_lines(marked=True))
    unmarked = " ".join(core.network_unchanged_lines(marked=False))
    assert core.REVERT_NETWORK_COMMAND in marked and core.REVERT_NETWORK_COMMAND in unmarked
    assert "next `rcm setup`" in marked and "mark could not be written" in unmarked
    assert "mark could not be written" not in marked


def test_c5_the_mark_is_an_empty_file(win_main):
    rcm_setup.mark_revert()
    path = rcm_setup._revert_mark()
    assert path.read_bytes() == b""
    assert rcm_setup.revert_wanted() is True


# ── 서버만 돌던 컴퓨터가 은퇴해도 워커 설정은 쓸 수 있다(B4) ─────────────────────────


def test_b4_a_coordinator_only_main_writes_a_worker_with_at_least_one_lane(srv):
    srv.cfg.server.lanes = 0
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    conf = srv.cfg.data_dir.with_name(srv.cfg.data_dir.name + "-config") / "worker.toml"
    assert tomllib.loads(conf.read_text(encoding="utf-8"))["lanes"] == 1


def test_b4_a_main_with_lanes_keeps_them(srv):
    hid, _ = retire(srv)  # 시험의 서버는 lanes = 2
    assert srv.app.finish_retirement(hid) is True
    conf = srv.cfg.data_dir.with_name(srv.cfg.data_dir.name + "-config") / "worker.toml"
    assert tomllib.loads(conf.read_text(encoding="utf-8"))["lanes"] == 2


# ── 비공개 폴더는 이미 있어도 본다(B3) ────────────────────────────────────────────


@pytest.fixture
def pc_folder(monkeypatch):
    """Windows 로 보이는 PC — 비공개 폴더 만들기가 이미 있다고 답한다."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    box = SimpleNamespace(problem=None, made=[])

    def make(path):
        box.made.append(str(path))
        raise FileExistsError(str(path))

    monkeypatch.setattr(winfiles, "make_private_folder", make)
    monkeypatch.setattr(winfiles, "private_problem", lambda path: box.problem)
    return box


def test_b3_an_existing_folder_that_is_private_is_accepted(pc_folder, tmp_path):
    folder = tmp_path / "staging"
    folder.mkdir()
    handover_mod.private_folder(folder)
    assert pc_folder.made == [str(folder)]


def test_b3_an_existing_folder_that_others_can_open_is_refused_not_trusted(pc_folder, tmp_path):
    folder = tmp_path / "staging"
    folder.mkdir()
    pc_folder.problem = "other accounts can open it or own it: BUILTIN\\Users"
    with pytest.raises(OSError, match="not private"):
        handover_mod.private_folder(folder)
