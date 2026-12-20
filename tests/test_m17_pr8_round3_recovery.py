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
