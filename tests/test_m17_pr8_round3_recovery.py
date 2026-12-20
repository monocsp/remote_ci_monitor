# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 3라운드 — 복구 안내가 정확하다: 거절마다 필요한 `--port` · `--config` 를 싣고(D2r),
활성화가 됐는지 말하며(D1r), 의사가 이전 설정을 읽는다(D4r).

시간은 손으로 밀고 모든 자리는 임시 폴더다. 진짜 작업 스케줄러 · 방화벽에는 닿지 않는다.
"""

from __future__ import annotations

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor.core import setup as core
from test_e2e_handover import install_retired_main, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401

# ── D2r: 준비 명령은 거절마다 필요한 포트와 설정 자리를 싣는다 ─────────────────────────────────


def refusal_text(bed) -> str:
    return " ".join(str(m.get("path")) for m in bed.last().get("missing") or [])


@pytest.mark.parametrize("branch", ["no_rules", "unreadable", "task_problem", "port_missing"])
def test_d2r_every_refusal_of_a_retired_server_carries_its_port_and_a_custom_config(
    win_target, srv, tmp_path, fake_services, branch
):
    bed = windows_bed(tmp_path, srv, win_target)
    install_retired_main(bed, fake_services, 9411)  # 옛 서버는 9411 에서 돌았다
    if branch == "no_rules":
        win_target.ports = []
    elif branch == "unreadable":
        win_target.record_error = OSError("installed.json cannot be trusted")
    elif branch == "task_problem":
        win_target.problem = "no task com.remote-ci-monitor.server is registered"
    else:
        win_target.ports = [8787]
    assert bed.run() == "refused"
    command = refusal_text(bed)
    assert core.PREPARE_MAIN_COMMAND in command
    assert "--port 9411" in command, command  # 옛 포트로만 다시 뜰 수 있다
    assert f'--config "{bed.config_dir / "server.toml"}"' in command, command


def test_d2r_a_plain_target_names_neither_the_default_port_nor_the_default_config(
    win_target, srv, tmp_path
):
    win_target.ports = []
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "refused"
    assert "--port" not in refusal_text(bed)  # 옛 서버가 없으니 기본 포트다


def test_d2r_the_shared_helper_adds_only_what_differs_from_the_defaults(tmp_path):
    default = tmp_path / "default" / "worker.toml"
    other = tmp_path / "other" / "worker.toml"
    plain = core.prepare_command("worker", config=default, default_config=default)
    assert plain == core.PREPARE_WORKER_COMMAND
    moved = core.prepare_command("worker", config=other, default_config=default)
    assert moved == f'{core.PREPARE_WORKER_COMMAND} --config "{other}"'
    both = core.prepare_command(
        "main", config=other, default_config=default, port=9411, default_port=8787
    )
    assert both == f'{core.PREPARE_MAIN_COMMAND} --port 9411 --config "{other}"'
    assert core.prepare_command(
        "main", config=default, default_config=default, port=8787, default_port=8787
    ) == (core.PREPARE_MAIN_COMMAND)


def test_d2r_the_retiring_mains_worker_command_names_its_worker_config(srv):
    from remote_ci_monitor import handover

    worker_conf = handover.worker_config_path(srv.cfg)
    error = handover._not_prepared("no task is registered", srv.cfg)
    assert core.PREPARE_WORKER_COMMAND in error.message
    assert f'--config "{worker_conf}"' in error.message  # 기본이 아닌 자리를 싣는다


# ── D1r: 활성화가 됐는지 말하고, 안 됐으면 맞는 복구를 말한다 ────────────────────────────────

from remote_ci_monitor import install, worker_keeper  # noqa: E402
from remote_ci_monitor.handover import read_marker  # noqa: E402
from test_handover_retire import retire  # noqa: E402
from test_m17_pr8_round1_handover import WORKER, logged, win_main  # noqa: E402,F401


def fail_after(win_main, monkeypatch, *, turned_on: bool) -> None:
    def start(label, *, role, config):
        if turned_on:
            worker_keeper.activate(role, config)  # 표시는 `/Run` 직전에 쓴다
        raise install.ServiceError("the task was not started")

    monkeypatch.setattr(install, "start_prepared_task", start)


def test_d1r_a_task_that_could_not_be_turned_on_is_not_promised_to_start_at_boot(
    win_main, srv, monkeypatch
):
    said = logged(srv)
    fail_after(win_main, monkeypatch, turned_on=False)
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    text = "\n".join(said)
    assert "could not be turned on" in text  # 활성화가 안 됐다고 말한다
    assert "at the next boot" not in text  # 켜지 않은 대기 작업은 부팅 때도 뜨지 않는다
    assert f"schtasks /Run /TN {WORKER}" not in text  # 손으로 `/Run` 해도 뜨지 않는다
    command = f'rcm setup --prepare worker --config "{win_main.conf}"'
    assert command in text  # 작업이 없거나 다르면 이 명령으로 준비한다
    assert "next time this coordinator starts" in text  # 다음 시작 때 다시 해 본다
    assert not read_marker(srv.cfg.data_dir).get("became_sub_at")


def test_d1r_a_task_that_was_turned_on_but_did_not_start_may_start_by_boot_or_by_hand(
    win_main, srv, monkeypatch
):
    said = logged(srv)
    fail_after(win_main, monkeypatch, turned_on=True)
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    text = "\n".join(said)
    assert "turned on" in text and "could not be turned on" not in text
    assert "at the next boot" in text and f"schtasks /Run /TN {WORKER}" in text


# ── D4r: 평범한 doctor 는 서버 작업을 판정하기 전에 서버 설정을 정한다 ──────────────────────────

from remote_ci_monitor import doctor  # noqa: E402
from remote_ci_monitor import setup as rcm_setup  # noqa: E402
from remote_ci_monitor.core import doctor as dc  # noqa: E402
from test_m17_pr8_doctor import FakeTasks, task  # noqa: E402
from test_win_doctor import run_for, windows  # noqa: E402,F401


def standard_config(home, monkeypatch):
    """표준 자리의 `server.toml` — 진짜 `%LOCALAPPDATA%` 가 아니라 임시 홈 안이다."""
    from remote_ci_monitor.config import user_config_dir

    for name in ("LOCALAPPDATA", "APPDATA", "XDG_CONFIG_HOME", "XDG_STATE_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData" / "Local"))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    folder = user_config_dir("server.toml")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "server.toml"
    path.write_text("[server]" + chr(10) + "port = 8787" + chr(10), encoding="utf-8")
    return path


def test_d4r_a_task_for_another_config_is_not_shown_healthy_by_a_plain_doctor(windows, monkeypatch):
    here = standard_config(windows, monkeypatch)
    other = r"C:\somewhere\else\server.toml"
    fake = FakeTasks(task(config=other))  # 등록된 작업은 다른 설정을 가리킨다
    monkeypatch.setattr(install, "SYSTEM", fake.system())
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: False)
    monkeypatch.setattr(doctor, "_same_path", lambda a, b: str(a).lower() == str(b).lower())
    run = run_for(windows)  # `--config` 도 서비스 파일도 없다
    run.role = dc.ROLE_COORDINATOR
    run.windows_rows()
    row = {r["name"]: r for r in run.requirements}["server task"]
    assert row["state"] == "warn" and "another config" in row["detail"], (row, here)


def test_d4r_a_task_for_this_config_is_ok_and_the_config_is_decided_once(windows, monkeypatch):
    here = standard_config(windows, monkeypatch)
    fake = FakeTasks(task(config=str(here)))
    monkeypatch.setattr(install, "SYSTEM", fake.system())
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: False)
    run = run_for(windows)
    run.role = dc.ROLE_COORDINATOR
    run.windows_rows()
    row = {r["name"]: r for r in run.requirements}["server task"]
    assert row["state"] == "ok", row
    assert run.server_config_target(run.service_env())[0] == here
    before = list(run.requirements)
    run.server_config_target(run.service_env())  # 두 번째는 새 줄을 만들지 않는다
    assert run.requirements == before


def retired_main_folder(home, monkeypatch):
    """은퇴한 메인의 설정 폴더 — `server.toml` 의 `data_dir` 에 `handed-over.json` 이 있다."""
    here = standard_config(home, monkeypatch)
    data = home / "retired-data"
    data.mkdir()
    (data / "handed-over.json").write_text('{"v": 1}', encoding="utf-8")
    here.write_text(
        "[server]" + chr(10) + f"data_dir = {str(data)!r}" + chr(10),
        encoding="utf-8",
    )
    worker = here.with_name("worker.toml")
    worker.write_text('server = "http://192.0.2.9:8787"' + chr(10), encoding="utf-8")
    return worker


def test_d1r_a_retired_windows_main_without_a_worker_task_is_told_how_to_prepare_it(
    windows, monkeypatch
):
    worker = retired_main_folder(windows, monkeypatch)
    monkeypatch.setattr(install, "SYSTEM", FakeTasks(None).system())
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: False)
    run = run_for(windows)  # 은퇴한 메인은 워커다
    run.windows_rows()
    row = {r["name"]: r for r in run.requirements}["worker task"]
    assert row["state"] == "warn", row
    assert "rcm setup --prepare worker" in row["install"], row
    assert "worker" in row["detail"]  # 어느 작업이 왜 준비되지 않았는지 말한다
    assert worker.is_file()


def test_d1r_a_plain_worker_machine_gets_no_preparation_row(windows, monkeypatch):
    standard_config(windows, monkeypatch)  # 서버 설정은 있으나 은퇴하지 않았다
    monkeypatch.setattr(install, "SYSTEM", FakeTasks(None).system())
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: False)
    run = run_for(windows)
    run.windows_rows()
    assert "worker task" not in {r["name"] for r in run.requirements}


# ── D3r: 다시 메인이 되면 낡은 되돌리기 알림을 거두고, 되돌린 일은 먼저 기록한다 ──────────────

import json  # noqa: E402
import sys  # noqa: E402

from remote_ci_monitor import winapi  # noqa: E402
from remote_ci_monitor.core import handover as ch  # noqa: E402
from test_handover_retire import b_of  # noqa: E402,F401
from test_m17_pr7_cli import Rev  # noqa: E402
from test_m17_pr7_setup import home  # noqa: E402,F401
from test_m17_pr8_become import fake_private, iso  # noqa: E402,F401


def windows_b(request, monkeypatch):
    if sys.platform != "win32":
        request.getfixturevalue("fake_private")
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(install, "remove_service", lambda label, **kw: None)
    monkeypatch.setattr(handover_mod, "_manager", lambda: None)  # 옛 워커 서비스는 다루지 않는다


def returning_main(b) -> None:
    """이 컴퓨터가 은퇴한 옛 메인이었다고 `handover-in.json` 에 적는다(러너가 쓴다)."""
    doc = json.loads(b.infile_path().read_text())
    b.infile_path().write_text(json.dumps({**doc, "retired_main": True}))


from remote_ci_monitor import handover as handover_mod  # noqa: E402


@pytest.mark.parametrize("path", ["proof", "resume", "self_token"])
def test_d3r_every_live_path_drops_the_reminder_of_a_retired_main_that_is_main_again(
    request, srv, tmp_path, monkeypatch, iso, path
):
    windows_b(request, monkeypatch)
    rcm_setup.mark_revert()  # 옛 은퇴가 남긴 「규칙을 걷어라」
    hid = srv.sealed_and_served()
    b = b_of(
        tmp_path,
        srv,
        hid,
        live=(path == "resume"),
        row_state=ch.PENDING if path == "resume" else "keep",
        start=False,
    )
    try:
        returning_main(b)
        b.app.start()
        if path == "proof":
            secret = (srv.cfg.data_dir / "handover" / hid / "retire.secret").read_bytes()
            doc = json.loads(b.infile_path().read_text())
            b.infile_path().write_text(json.dumps({**doc, "retired_proof": secret.hex()}))
            b.app.tick_pending()
        elif path == "self_token":
            sealed = json.loads(
                (srv.cfg.data_dir / "handover" / hid / "self-worker.json").read_text()
            )
            b.req("POST", "/worker/register", token=sealed["token"], json_body={})
        assert b.store.handover_row() is None  # live 가 됐다
        assert (
            not rcm_setup.revert_wanted()
        )  # 이 컴퓨터는 다시 메인 — 지금 쓰는 규칙을 걷으라 않는다
    finally:
        b.close()


def test_d3r_a_plain_target_that_was_never_a_retired_main_keeps_any_reminder(
    request, srv, tmp_path, monkeypatch, iso
):
    windows_b(request, monkeypatch)
    rcm_setup.mark_revert()  # 다른 까닭의 표시는 건드리지 않는다
    hid = srv.sealed_and_served()
    b = b_of(tmp_path, srv, hid, live=True, row_state=ch.PENDING, start=True)
    try:
        assert b.store.handover_row() is None
        assert rcm_setup.revert_wanted()
    finally:
        b.close()


def test_d3r_a_person_who_undoes_the_retirement_drops_the_reminder_too(
    request, srv, monkeypatch, iso
):
    windows_b(request, monkeypatch)
    monkeypatch.setattr(handover_mod, "_manager", lambda: None)
    hid, _ = retire(srv)
    rcm_setup.mark_revert()
    (srv.cfg.data_dir / "handed-over.json").unlink()  # `handed-over.json` 을 지웠다
    said: list[str] = []
    handover_mod.startup_check(srv.store, srv.cfg, said.append)
    assert hid in "\n".join(said) and "coordinator again" in "\n".join(said)
    assert not rcm_setup.revert_wanted()


def test_d3r_a_revert_whose_record_cannot_be_written_keeps_the_mark_and_fails(
    home, tmp_path, monkeypatch
):
    blocked = tmp_path / "not-a-folder"
    blocked.write_text("x", encoding="utf-8")
    monkeypatch.setattr(rcm_setup, "_revert_done", lambda: blocked / "revert-done")
    rev = Rev()
    assert rev.run() == 1  # 기록하지 못한 채 표시를 지우지 않는다
    assert rev.cleared == 0
    assert "could not be recorded" in rev.err.getvalue()


def test_d3r_the_record_is_written_before_the_mark_is_cleared(home, monkeypatch):
    order: list[str] = []
    real = rcm_setup.record_reverted

    def record():
        order.append("record")
        real()

    monkeypatch.setattr(rcm_setup, "record_reverted", record)
    rev = Rev()
    real_clear = rev.world.clear_revert
    rev.world.clear_revert = lambda: (order.append("clear"), real_clear())[1]
    assert rev.run() == 0
    assert order == ["record", "clear"]
