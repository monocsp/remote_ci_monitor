# ruff: noqa: F811  # 픽스처(`windows`)를 가져와 인자로 받는다
"""M17 PR8 1라운드 — Windows 의 `rcm doctor`(D-1 ~ D-5).

작업 스케줄러는 가짜다(`install.SYSTEM` 의 `task_xml` · `task_state` · `rcm_python`). 진짜 작업 ·
UAC · 방화벽에는 닿지 않고 모든 자리(HOME · USERPROFILE · XDG)는 임시 폴더다.
"""

from __future__ import annotations

import json
from pathlib import Path

from remote_ci_monitor import doctor, install
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import doctor as dc
from remote_ci_monitor.core import setup as core
from test_m17_pr8_doctor import CONFIG, LABEL, PYTHONW, SID, FakeTasks, row, staged_argv, task
from test_win_doctor import run_for, windows  # noqa: F401 — `windows` 는 픽스처

SENTINEL = "SENTINEL-TOKEN-4f9a"


def xml_for(config: str, role: str, label: str, *, standby=False) -> bytes:
    return core.task_xml(
        command=PYTHONW,
        arguments=core.keeper_arguments(config, role, standby=standby),
        user=SID,
        label=label,
        role="server" if role == "serve" else "worker",
    )


# ── D-1: 서버 작업 파일을 서버로 읽는다 ───────────────────────────────────────────────


def test_d1_a_server_task_file_reads_as_the_server_and_a_worker_one_as_the_worker(tmp_path):
    server = tmp_path / "server.xml"
    server.write_bytes(xml_for(CONFIG, "serve", LABEL))
    got = doctor.read_service_file(server)
    assert got.command == "serve" and got.label == "server"
    assert got.launch["config"] == CONFIG  # 설정 인자가 그대로다
    worker = tmp_path / "worker.xml"
    worker.write_bytes(xml_for(CONFIG, "worker", "com.remote-ci-monitor.worker"))
    assert doctor.read_service_file(worker).command == "worker"


def test_d1_a_standby_task_file_reads_the_same_way(tmp_path):
    path = tmp_path / "server.xml"
    path.write_bytes(xml_for(CONFIG, "serve", LABEL, standby=True))
    assert doctor.read_service_file(path).command == "serve"


def staged_server(tmp_path, name: str, raw: bytes) -> Path:
    config = tmp_path / "cfg" / "server.toml"
    (config.parent / "service").mkdir(parents=True)
    (config.parent / "service" / name).write_bytes(raw)
    return config


def run_server_role(windows, monkeypatch, tmp_path, config: Path, registered, *, state="Ready"):
    fake = FakeTasks(registered, state)
    monkeypatch.setattr(install, "SYSTEM", fake.system())
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: False)
    run = run_for(windows)
    run.role = dc.ROLE_COORDINATOR_WORKER
    run._service_file = doctor.pick_service_file(
        None, run.role, home=windows, config_dir=config.parent, config_file=config
    )
    run.windows_rows()
    return fake, {r["name"]: r for r in run.requirements}


def test_d1_the_staged_file_is_found_for_a_server_role_and_a_matching_task_is_ok(
    windows, monkeypatch, tmp_path
):
    raw = xml_for(CONFIG, "serve", LABEL)
    config = staged_server(tmp_path, f"{LABEL}.xml", raw)
    fake, rows = run_server_role(windows, monkeypatch, tmp_path, config, raw)
    assert fake.asked == [LABEL] and rows["server task"]["state"] == "ok"


def test_d1_a_registered_task_that_differs_from_the_staged_file_is_a_warning(
    windows, monkeypatch, tmp_path
):
    config = staged_server(tmp_path, f"{LABEL}.xml", xml_for(CONFIG, "serve", LABEL))
    other = xml_for(r"C:\elsewhere\server.toml", "serve", LABEL)
    _, rows = run_server_role(windows, monkeypatch, tmp_path, config, other)
    assert rows["server task"]["state"] == "warn" and "differs" in rows["server task"]["detail"]


def test_d1_a_custom_label_comes_from_the_staged_file_name(windows, monkeypatch, tmp_path):
    raw = xml_for(CONFIG, "serve", "my.custom.server")
    config = staged_server(tmp_path, "my.custom.server.xml", raw)
    fake, rows = run_server_role(windows, monkeypatch, tmp_path, config, raw)
    assert fake.asked == ["my.custom.server"] and rows["server task"]["state"] == "ok"


# ── D-2: 은퇴한 메인은 평범한 `rcm doctor` 에서 워커이고 표시를 알린다 ───────────────────


def test_d2_a_retired_main_with_both_configs_is_a_worker_not_an_ambiguous_machine(
    windows, monkeypatch, tmp_path
):
    cfg = tmp_path / "xdg" / "rcm"
    cfg.mkdir(parents=True)
    data = tmp_path / "data"
    data.mkdir()
    (data / "handed-over.json").write_text(
        json.dumps({"v": 1, "kind": "handover", "id": "h1", "to_url": "http://x:1", "at": "t"})
    )
    (cfg / "server.toml").write_text(
        f'[server]\nport = 8787\nlanes = 0\ndata_dir = "{data.as_posix()}"\n', encoding="utf-8"
    )
    (cfg / "worker.toml").write_text('server = "http://x:1"\ntoken = "t"\n', encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for name in ("RCM_WORKER_TOKEN", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    assert doctor.infer_roles({}) == [dc.ROLE_WORKER]


def test_d2_a_server_config_that_is_not_retired_still_counts_as_a_server(
    windows, monkeypatch, tmp_path
):
    cfg = tmp_path / "xdg" / "rcm"
    cfg.mkdir(parents=True)
    (cfg / "server.toml").write_text(
        f'[server]\nlanes = 0\ndata_dir = "{(tmp_path / "data").as_posix()}"\n', encoding="utf-8"
    )
    (cfg / "worker.toml").write_text('server = "http://x:1"\ntoken = "t"\n', encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for name in ("RCM_WORKER_TOKEN", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    assert doctor.infer_roles({}) == [dc.ROLE_COORDINATOR, dc.ROLE_WORKER]


# ── D-3: 남의 작업의 인자 · 프로그램은 어디에도 찍지 않는다 ────────────────────────────


def test_d3_the_arguments_and_program_of_an_unrelated_task_are_never_printed():
    foreign = core.task_xml(
        command=r"C:\Evil\pythonw.exe",
        arguments=["-m", "other_tool", "--token", SENTINEL],
        user=SID,
        label=LABEL,
        role="server",
    )
    for staged in (None, staged_argv()):
        got = row(foreign, staged=staged, rcm_python=False)
        shown = json.dumps(got) + " ".join(str(v) for v in got.values())
        assert SENTINEL not in shown and r"C:\Evil" not in shown
        assert got["state"] == "warn" and "does not start the server" in got["detail"]


def test_d3_an_rcm_keeper_of_another_python_does_not_print_the_program_either():
    got = row(
        core.task_xml(
            command=r"C:\Other\Secret-Path\pythonw.exe",
            arguments=core.keeper_arguments(CONFIG, "serve"),
            user=SID,
            label=LABEL,
            role="server",
        ),
        rcm_python=False,
    )
    assert "Secret-Path" not in json.dumps(got) and "not rcm's Python" in got["detail"]


# ── D-4: 상태를 못 읽으면 괜찮다고 하지 않는다 ────────────────────────────────────────


def test_d4_a_registered_task_whose_state_cannot_be_read_is_unknown_never_ok():
    got = row(task(), state=None, staged=staged_argv())
    assert got["state"] == "unknown"
    # 읽지 못한 것과 모르는 값은 다른 말이다. 뒤 검사(모르는 상태)가 `None` 도 unknown 으로
    # 받아 주므로 말까지 봐야 앞 검사를 지운 변이가 초록으로 남지 않는다
    assert "cannot be read" in got["detail"], got["detail"]
    assert row(task(), state="Ready", staged=staged_argv())["state"] == "ok"


# ── D-5: 서버 작업의 표준 라벨은 코디네이터 역할로 푼다 ─────────────────────────────────


def test_d5_without_a_staged_file_the_standard_server_label_is_asked(windows, monkeypatch):
    fake = FakeTasks(None)
    monkeypatch.setattr(install, "SYSTEM", fake.system())
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: False)
    run = run_for(windows)
    run.role = dc.ROLE_COORDINATOR
    run.windows_rows()
    assert fake.asked == [core.default_label(dc.ROLE_COORDINATOR)] == [LABEL]
