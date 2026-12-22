"""WM174 — 옮기기가 `enabling` 에서 멈췄고 켜져 있던 작업이 아직 꺼져 있으면, 어느 명령이든
「설치기를 다시 실행해 끝내라」 는 줄을 stderr 에 말하고 하던 일은 그대로 한다."""

from __future__ import annotations

import json

import pytest

from remote_ci_monitor import cli, paths, win_move, winapi

W = "com.remote-ci-monitor.worker"


@pytest.fixture
def local(tmp_path, monkeypatch):
    root = tmp_path / "local"
    (root / paths.ROOT_NAME).mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(root))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    # 설정 탐색의 옛 자리 `~/.config/rcm` 이 운영 설정이 있는 컴퓨터(맥미니)에서 실제 홈을 열지 않게
    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # MAC1
    # 개발자 셸이 운영 설정 · 데이터 폴더를 가리키고 있어도 따라가지 않는다
    for name in ("XDG_CONFIG_HOME", "RCM_CONFIG", "RCM_SERVER_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(paths.winapi, "IS_WINDOWS", True)
    return root


def mark(local, phase="enabling", on=True):
    doc = {"v": 1, "phase": phase, "tasks": {W: on}, "names": []}
    (local / paths.ROOT_NAME / ".moving.json").write_text(json.dumps(doc))


def test_wm174_a_command_says_to_run_the_installer_again_when_the_task_is_still_off(
    local, monkeypatch, capsys
):
    mark(local)
    monkeypatch.setattr(cli, "_task_state", lambda label: "Disabled")
    assert cli.main(["--no-follow", "version", "--json"]) == 0
    assert win_move.FINISH_LINE in capsys.readouterr().err


def test_wm174_nothing_is_said_when_the_task_is_on_or_the_phase_is_another(
    local, monkeypatch, capsys
):
    monkeypatch.setattr(cli, "_task_state", lambda label: "Disabled")
    mark(local, phase="waiting")
    cli.main(["--no-follow", "version", "--json"])
    mark(local, phase="enabling")
    monkeypatch.setattr(cli, "_task_state", lambda label: "Ready")
    cli.main(["--no-follow", "version", "--json"])
    assert win_move.FINISH_LINE not in capsys.readouterr().err


def test_wm174_a_task_that_cannot_be_read_says_nothing_and_the_command_goes_on(
    local, monkeypatch, capsys
):
    mark(local)

    def broken(label):
        raise OSError("no scheduler")

    monkeypatch.setattr(cli, "_task_state", broken)
    assert cli.main(["--no-follow", "version", "--json"]) == 0
    assert win_move.FINISH_LINE not in capsys.readouterr().err
