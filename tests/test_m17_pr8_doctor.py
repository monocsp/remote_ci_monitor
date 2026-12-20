# ruff: noqa: F811  # `windows` 는 가져온 픽스처다
"""M17 PR8 — Windows 의 `rcm doctor` 가 서버 작업을 읽고(PR7 의 서비스 모듈로, 가정하지 않고)
은퇴한 메인의 `revert-wanted` 를 알린다(`docs/m17-workplan.md` §4.6 · §4.5, WM99 · 인계 M14).

작업 스케줄러는 가짜다: `install.SYSTEM` 의 `task_xml` · `task_state` · `rcm_python` 이 정해진 답을
준다. 진짜 작업 · UAC · 방화벽에는 닿지 않고, 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import pytest

from remote_ci_monitor import doctor, install
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import doctor as dc
from remote_ci_monitor.core import setup as core
from test_win_doctor import run_for, windows  # noqa: F401 — `windows` 는 픽스처

SID = "S-1-5-21-1-2-3-1001"
PYTHONW = r"C:\Tools\rcm venv\Scripts\pythonw.exe"
LABEL = core.default_label("coordinator")
CONFIG = r"C:\Users\me\AppData\Local\rcm\config\server.toml"


def task(*, command: str = PYTHONW, config: str = CONFIG, role: str = "serve", **kw) -> bytes:
    return core.task_xml(
        command=command,
        arguments=core.keeper_arguments(config, role),
        user=SID,
        label=LABEL,
        role="server",
        **kw,
    )


def staged_argv(config: str = CONFIG) -> list[str]:
    return [PYTHONW, *core.keeper_arguments(config, "serve")]


def row(raw, state="Ready", *, staged=None, rcm_python=True) -> dict:
    return doctor.server_task_requirement(
        LABEL, raw, state, staged_argv=staged, rcm_python=lambda command: rcm_python
    )


def test_wm99_the_row_of_a_registered_task_that_matches_the_file_setup_wrote_is_ok():
    got = row(task(), staged=staged_argv())
    assert got["state"] == "ok" and got["name"] == "server task"
    assert LABEL in got["detail"] and "Ready" in got["detail"]


def test_wm99_a_missing_task_is_reported_with_how_to_register_it():
    got = row(None)
    assert got["state"] == "warn" and "not registered" in got["detail"]
    assert "rcm setup" in got["install"]


def test_wm99_a_disabled_task_is_reported():
    assert row(task(), "Disabled")["state"] == "warn"
    assert "disabled" in row(task(), "Disabled")["detail"]
    text = task().decode("utf-16").replace("<Enabled>true</Enabled>", "<Enabled>false</Enabled>")
    off = row(text.encode("utf-16"))
    assert off["state"] == "warn" and "disabled" in off["detail"]


def test_wm99_a_task_that_starts_another_python_or_another_program_is_reported():
    other = row(task(), staged=staged_argv(), rcm_python=False)
    assert other["state"] == "warn" and "not rcm's Python" in other["detail"]
    moved = row(task(command=r"C:\Other\pythonw.exe"), staged=staged_argv())
    assert moved["state"] == "warn" and "differs from the task file" in moved["detail"]
    worker = row(task(role="worker"), staged=None)
    assert worker["state"] == "warn" and "does not start the server" in worker["detail"]


def test_wm99_a_task_that_cannot_be_read_is_unknown_not_missing():
    assert row(OSError("access is denied"))["state"] == "unknown"
    garbled = row(b"<Task>")
    assert garbled["state"] == "warn" and "cannot be read" in garbled["detail"]


def test_wm99_the_revert_row_says_unchanged_and_names_the_elevated_command():
    got = doctor.revert_requirement(True)
    assert got["state"] == "warn" and got["name"] == "network"
    text = f"{got['detail']} {got['install']}"
    assert "unchanged" in text and "rcm setup --revert-network" in got["install"]
    assert "reverted" not in text.lower()
    assert doctor.revert_requirement(False) is None


class FakeTasks:
    def __init__(self, xml, state="Ready"):
        self.xml, self.state, self.asked = xml, state, []

    def system(self) -> install.System:
        def read(label):
            self.asked.append(label)
            if isinstance(self.xml, BaseException):
                raise self.xml
            return self.xml

        return install.System(
            task_xml=read, task_state=lambda label: self.state, rcm_python=lambda c: True
        )


def test_wm99_a_windows_coordinator_run_reads_the_registered_task_through_the_service_module(
    windows, monkeypatch, tmp_path
):
    fake = FakeTasks(None)
    monkeypatch.setattr(install, "SYSTEM", fake.system())
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: False)
    run = run_for(windows)
    run.role = dc.ROLE_COORDINATOR_WORKER
    run.windows_rows()
    names = {r["name"]: r for r in run.requirements}
    assert fake.asked == [LABEL]  # 가정하지 않고 물었다
    assert names["server task"]["state"] == "warn" and "network" not in names


def test_wm99_a_retired_windows_main_run_shows_the_revert_row(windows, monkeypatch):
    monkeypatch.setattr(install, "SYSTEM", FakeTasks(None).system())
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: True)
    run = run_for(windows)  # 은퇴한 메인은 이제 워커다
    run.windows_rows()
    names = {r["name"]: r for r in run.requirements}
    assert "server task" not in names  # 워커는 서버 작업이 없다
    assert names["network"]["state"] == "warn"
    assert "rcm setup --revert-network" in names["network"]["install"]


def test_wm99_a_posix_run_adds_no_windows_rows(monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "PLATFORM", "linux")
    monkeypatch.setattr(rcm_setup, "revert_wanted", lambda: pytest.fail("asked"))
    run = run_for(tmp_path)
    run.windows_rows()
    assert run.requirements == []
