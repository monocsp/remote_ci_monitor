"""M17 PR7 — Windows 에서 열린 두 명령: `rcm init worker --service-file` 과
`rcm setup --revert-network`(`docs/m17-workplan.md` §4.5, WM11 · WM126 · WM178).

바깥 세계는 가짜다. 진짜 UAC · 작업 스케줄러 · 방화벽은 건드리지 않고 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest

from remote_ci_monitor import cli, elevated, setup, winapi
from remote_ci_monitor.core import setup as core

SID = "S-1-5-21-1-2-3-1001"
PYTHONW = r"C:\Tools\rcm venv\Scripts\pythonw.exe"


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(h))
    for name, sub in (
        ("XDG_CONFIG_HOME", "xdg-config"),
        ("XDG_STATE_HOME", "xdg-state"),
        ("LOCALAPPDATA", "local"),
        ("APPDATA", "roaming"),
        ("ProgramData", "programdata"),
    ):
        monkeypatch.setenv(name, str(tmp_path / sub))
    for name in ("RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return h


# ── init worker --service-file ───────────────────────────────────────────────


@pytest.fixture
def on_windows(monkeypatch) -> None:
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(cli, "write_private", lambda path, data, mode: path.write_bytes(data))
    monkeypatch.setattr(winapi, "user_sid", lambda: SID)
    monkeypatch.setattr(setup, "find_pythonw", lambda: PYTHONW)


def test_wm11_init_worker_service_file_writes_the_boot_task_on_windows(
    home, tmp_path, on_windows, capsys
):
    target = tmp_path / "out" / "worker.xml"
    target.parent.mkdir()
    config = tmp_path / "worker.toml"
    argv = ["init", "worker", "--path", str(config), "--service-file", str(target)]
    assert cli._main(argv, follow_enabled=False) == 0
    facts = core.task_facts(target.read_bytes())
    assert facts.command == PYTHONW and facts.user == SID
    assert facts.arguments == tuple(core.keeper_arguments(config.absolute()))
    assert (facts.logon, facts.run_level) == ("S4U", "LeastPrivilege")
    out = capsys.readouterr()
    assert str(target) in out.out
    assert f"schtasks /Create /TN 'com.remote-ci-monitor.worker' /XML '{target}'" in out.err
    assert not config.exists()  # 서비스 파일만 쓴다


def test_wm11_init_worker_service_file_does_not_overwrite_without_force(
    home, tmp_path, on_windows, capsys
):
    target = tmp_path / "worker.xml"
    target.write_text("mine", encoding="utf-8")
    argv = ["init", "worker", "--path", str(tmp_path / "w.toml"), "--service-file", str(target)]
    assert cli._main(argv, follow_enabled=False) == 2
    assert target.read_text(encoding="utf-8") == "mine"
    assert "refusing to overwrite" in capsys.readouterr().err


def test_wm11_init_worker_service_file_without_pythonw_writes_nothing(
    home, tmp_path, on_windows, monkeypatch, capsys
):
    monkeypatch.setattr(setup, "find_pythonw", lambda: None)
    target = tmp_path / "worker.xml"
    argv = ["init", "worker", "--path", str(tmp_path / "w.toml"), "--service-file", str(target)]
    assert cli._main(argv, follow_enabled=False) == 2
    assert not target.exists() and "pythonw.exe" in capsys.readouterr().err


def test_wm11_init_worker_service_file_for_a_store_python_writes_nothing(
    home, tmp_path, on_windows, monkeypatch, capsys
):
    monkeypatch.setattr(
        setup.sys,
        "base_prefix",
        r"C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.12",
    )
    target = tmp_path / "worker.xml"
    argv = ["init", "worker", "--path", str(tmp_path / "w.toml"), "--service-file", str(target)]
    assert cli._main(argv, follow_enabled=False) == 2
    assert not target.exists()


# ── setup --revert-network ───────────────────────────────────────────────────


class Rev:
    def __init__(self, *, elevated_now=False, outcome=None, platform="win32", marked=True):
        self.out, self.err = io.StringIO(), io.StringIO()
        self.requests: list[tuple[str, elevated.Request]] = []
        self.cleared = 0
        self.outcome = outcome or (
            lambda req: elevated.Outcome(0, ["removed firewall rule rcm-mdns"])
        )

        def elevate(req):
            self.requests.append(("uac", req))
            return self.outcome(req)

        def here(req):
            self.requests.append(("here", req))
            return self.outcome(req)

        def clear():
            self.cleared += 1

        self.world = setup.World(
            platform=platform,
            stdin=io.StringIO(""),
            stdout=self.out,
            stderr=self.err,
            interactive=lambda: False,
            elevate=elevate,
            run_here=here,
            is_elevated=lambda: elevated_now,
            revert_wanted=lambda: marked,
            clear_revert=clear,
        )

    def run(self, *extra: str) -> int:
        args = setup.build_parser().parse_args(["--revert-network", *extra])
        return setup.run(args, self.world)


def test_wm126_revert_network_asks_for_one_revert_and_clears_the_mark(home):
    rev = Rev()
    assert rev.run() == 0, rev.err.getvalue()
    ((how, req),) = rev.requests
    assert how == "uac" and req.mode == "revert" and req.user_sid == ""
    assert req.tasks == () and req.port is None and req.network == ()
    assert re.fullmatch(r"[0-9a-f]{32}", req.run_id) and elevated.problem(req) is None
    assert "removed firewall rule rcm-mdns" in rev.err.getvalue()
    assert rev.cleared == 1


def test_wm126_an_already_elevated_window_reverts_here_without_a_prompt(home):
    rev = Rev(elevated_now=True)
    assert rev.run() == 0
    assert [how for how, _ in rev.requests] == ["here"]


def test_wm126_a_failed_revert_keeps_the_mark_and_exits_1(home):
    rev = Rev(outcome=lambda req: elevated.Outcome(1, ["cannot read rule rcm-mdns"], failed=["x"]))
    assert rev.run() == 1
    assert rev.cleared == 0 and "cannot read rule rcm-mdns" in rev.err.getvalue()


def test_wm178_another_administrator_is_refused_with_its_line_and_exit_1(home):
    line = "run this from the account that runs the rcm worker; the record names another account"
    rev = Rev(outcome=lambda req: elevated.Outcome(1, [line], failed=[line]))
    assert rev.run() == 1
    assert "run this from the account that runs the rcm worker" in rev.err.getvalue()
    assert rev.cleared == 0


def test_wm45_a_no_at_the_prompt_changes_nothing_and_exits_1(home):
    line = "the administrator rights were refused, so nothing was changed"
    rev = Rev(outcome=lambda req: elevated.Outcome(1, [line], refused=True))
    assert rev.run() == 1
    assert line in rev.err.getvalue() and rev.cleared == 0


def test_wm126_revert_network_is_for_windows_only(home):
    rev = Rev(platform="darwin")
    assert rev.run() == 2
    assert rev.requests == [] and "Windows" in rev.err.getvalue()


def test_wm126_revert_network_takes_no_role(home):
    rev = Rev()
    assert rev.run("--role", "coordinator") == 2
    assert rev.requests == []


def test_wm126_revert_network_is_in_the_setup_help():
    text = setup.build_parser().format_help()
    assert "--revert-network" in text


@pytest.mark.parametrize(
    "extra",
    [
        ["--yes"],
        ["--bind", "192.0.2.10"],
        ["--port", "9000"],
        ["--label", "x"],
        ["--force", "config"],
        ["--data-dir", "d"],
        ["--config", "c.toml"],
        ["--no-advertise"],
    ],
    ids=lambda e: e[0],
)
def test_wm126_revert_network_takes_no_other_setup_option(home, extra):
    rev = Rev()
    assert rev.run(*extra) == 2
    assert rev.requests == [] and rev.cleared == 0
    assert "--revert-network takes no other option" in rev.err.getvalue()
