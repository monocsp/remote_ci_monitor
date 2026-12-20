# ruff: noqa: F811  # `windows` 는 가져온 픽스처다
"""M17 PR8 2라운드 — `rcm doctor` 의 서버 작업 행은 엄격한 지킴이 줄과 아는 상태만 건강하다고 한다
(R17), 은퇴한 서버의 역할 제외는 어느 OS 에서도 같다(R18).

작업 스케줄러는 가짜다. 진짜 작업 · UAC · 방화벽에는 닿지 않고 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import json

import pytest

from remote_ci_monitor import doctor
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import doctor as dc
from remote_ci_monitor.core import setup as core
from test_m17_pr8_doctor import CONFIG, LABEL, PYTHONW, SID, row, task
from test_win_doctor import run_for, windows  # noqa: F401 — `windows` 는 픽스처


def raw_task(arguments: list[str]) -> bytes:
    return core.task_xml(command=PYTHONW, arguments=arguments, user=SID, label=LABEL, role="server")


# ── R17 ──────────────────────────────────────────────────────────────────────


def test_r17_a_task_whose_arguments_only_mention_serve_is_not_healthy():
    for words in (
        ["-m", core.KEEPER_MODULE, "serve", "--bogus"],  # 지킴이 줄이 아니다
        ["-m", core.KEEPER_MODULE, "--role", "serve", "--config", CONFIG, "--extra"],
        ["-m", core.KEEPER_MODULE, "--role", "serve"],  # 설정이 없다
    ):
        got = row(raw_task(words))
        assert got["state"] == "warn" and "does not start the server" in got["detail"], words


def test_r17_a_worker_keeper_line_is_not_a_healthy_server_task():
    worker = core.keeper_arguments(CONFIG, "worker")  # 지킴이 줄이 맞지만 서버가 아닌 워커다
    got = row(raw_task(worker))
    assert got["state"] == "warn" and "does not start the server" in got["detail"], got


def test_r17_a_standby_server_task_prepared_for_a_handover_is_still_a_server_task():
    standby = core.keeper_arguments(CONFIG, "serve", standby=True)
    assert row(raw_task(standby))["state"] == "ok"


@pytest.mark.parametrize("state", ["Unknown", "Weird", ""])
def test_r17_a_scheduler_state_rcm_does_not_know_is_unknown_not_ok(state):
    got = row(task(), state)
    assert got["state"] == "unknown", got


@pytest.mark.parametrize("state", ["Ready", "Running", "Queued"])
def test_r17_the_states_the_scheduler_documents_for_a_live_task_are_ok(state):
    assert row(task(), state)["state"] == "ok"


def test_r17_a_task_pointing_at_another_config_than_the_one_checked_is_reported():
    got = doctor.server_task_requirement(
        LABEL,
        task(config=r"C:\other\server.toml"),
        "Ready",
        staged_argv=None,
        rcm_python=lambda c: True,
        config=CONFIG,
    )
    assert got["state"] == "warn" and "another config" in got["detail"]
    same = doctor.server_task_requirement(
        LABEL, task(), "Ready", staged_argv=None, rcm_python=lambda c: True, config=CONFIG
    )
    assert same["state"] == "ok"


# ── R18 ──────────────────────────────────────────────────────────────────────


def retired_machine(tmp_path, monkeypatch) -> None:
    cfg = tmp_path / "xdg" / "rcm"
    cfg.mkdir(parents=True)
    data = tmp_path / "data"
    data.mkdir()
    marker = {"v": 1, "kind": "handover", "id": "h1", "to_url": "http://x:1", "at": "t"}
    (data / "handed-over.json").write_text(json.dumps(marker))
    server = ["[server]", "port = 8787", "lanes = 0", f'data_dir = "{data.as_posix()}"']
    (cfg / "server.toml").write_text("\n".join(server) + "\n", encoding="utf-8")
    worker = ['server = "http://x:1"', 'token = "t"']
    (cfg / "worker.toml").write_text("\n".join(worker) + "\n", encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    for name in ("RCM_WORKER_TOKEN", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG"):
        monkeypatch.delenv(name, raising=False)


def test_r18_the_retired_server_exclusion_is_the_same_on_a_posix_host(tmp_path, monkeypatch):
    """결정: 은퇴한 서버를 역할에서 빼는 것은 OS 를 가리지 않는다 — POSIX 에서도 옳은 읽기다."""
    monkeypatch.setattr(doctor, "PLATFORM", "linux")
    retired_machine(tmp_path, monkeypatch)
    assert doctor.infer_roles({}) == [dc.ROLE_WORKER]


def test_r18_a_windows_machine_that_stays_ambiguous_still_shows_the_revert_reminder(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(doctor, "PLATFORM", "win32")
    retired_machine(tmp_path, monkeypatch)
    monkeypatch.setenv("RCM_TOKEN", "x")  # 클라이언트 설정이 더해져 역할이 여럿이다
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: True)
    said: list[str] = []
    ctx = doctor.Context(
        environ=dict(__import__("os").environ),
        discover=lambda seconds: [],
        ls_remote=lambda url, git, env: None,
        worker_service_path="/usr/bin",
        out=said.append,
        err=said.append,
    )
    code, _ = doctor.run(doctor.Options(role=None), ctx)
    text = "\n".join(said)
    assert code == dc.EXIT_USAGE and "several roles" in text
    assert "unchanged" in text and core.REVERT_NETWORK_COMMAND in text
