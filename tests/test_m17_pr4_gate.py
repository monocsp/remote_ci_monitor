"""M17 PR4 — Windows 에서 코디네이터 명령 관문이 서버 명령을 연다 (`docs/m17-workplan.md` §4.1).

`on_windows` 는 `winapi.IS_WINDOWS` 만 켠다. 어느 OS 에서나 돌고 진짜 Windows API 를 부르지
않는다. 건드리는 것은 `tmp_path` 뿐이다.
"""

from __future__ import annotations

import pytest

from remote_ci_monitor import cli, doctor, winapi

#: PR4 가 여는 명령 — 예전에는 모두 종료 2 로 거절했다
OPENED = [
    ["serve", "--config", "server.toml"],
    ["token", "--config", "server.toml", "list"],
    ["token", "--config", "server.toml", "add", "me"],
    ["gc", "--dry-run", "--config", "server.toml"],
    ["check", "--config", "server.toml"],
    ["doctor", "--role", "coordinator"],
    ["doctor", "--role", "coordinator-worker"],
    ["init", "server"],
]
#: 남는 거절 — `init worker --service-file` 은 PR7, 서버 역할의 `setup` 도 PR7 이 연다
STILL_REFUSED = [
    (["init", "worker", "--service-file", "worker.xml"], "rcm init worker --service-file"),
    (["setup", "--role", "coordinator", "--yes"], "rcm setup --role coordinator"),
    (["setup", "--role", "coordinator-worker", "--yes"], "rcm setup --role coordinator-worker"),
]


@pytest.fixture
def on_windows(monkeypatch) -> None:
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)


@pytest.mark.parametrize("argv", OPENED, ids=" ".join)
def test_wm11_the_windows_gate_lets_every_coordinator_command_through(argv, on_windows):
    # WM11 의 단위 짝 — 연 명령이 다시 거절되면 변이 win-coordinator-command-refused-again 이 잡힌다
    assert cli._refused_on_windows(cli.build_parser().parse_args(argv)) is None


@pytest.mark.parametrize(("argv", "what"), STILL_REFUSED, ids=[w for _, w in STILL_REFUSED])
def test_wm11_the_windows_gate_still_refuses_what_pr7_opens(argv, what, on_windows):
    refused = cli._refused_on_windows(cli.build_parser().parse_args(argv))
    assert (refused or "").startswith(f"'{what}'")


def test_wm11_main_runs_serve_on_windows_instead_of_refusing(on_windows, monkeypatch, capsys):
    seen: list[str] = []
    monkeypatch.setattr(cli, "cmd_serve", lambda args: seen.append(args.command) or 0)
    monkeypatch.setattr(winapi, "enable_ansi", lambda fd: None, raising=False)
    assert cli._main(["serve", "--config", "server.toml"], follow_enabled=False) == 0
    assert seen == ["serve"]
    assert "not supported on Windows" not in capsys.readouterr().err


def test_wm11_doctor_reaches_its_coordinator_checks_on_windows(
    on_windows, monkeypatch, tmp_path, capsys
):
    """서버 역할의 `doctor` 가 「not supported」 로 멈추지 않고 점검까지 간다. 점검 자체는 가짜다 —
    진짜 홈의 설정을 읽지 않는다."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(doctor, "PLATFORM", "win32")
    monkeypatch.setattr(doctor, "infer_roles", lambda environ: ["coordinator"])

    def reached(*args, **kwargs):
        raise doctor.DoctorUsage("reached the checks")

    monkeypatch.setattr(doctor, "_Run", reached)
    assert cli.main(["doctor"]) == 2
    err = capsys.readouterr().err
    assert "reached the checks" in err and "not supported on Windows" not in err
