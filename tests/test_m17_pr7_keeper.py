"""M17 PR7 — 지킴이의 서버 역할(`docs/m17-workplan.md` §4.5, WM41).

`pythonw -m remote_ci_monitor.worker_keeper --role serve --config <server.toml>` 이
`rcm serve` 를 띄우고 죽으면 10 초 뒤 다시 띄운다. 종료 0 은 다시 띄우지 않는다. 워커의
인자는 한 글자도 바뀌지 않는다(작업을 견줄 때 쓰는 글이라서다). 시간은 손으로 미는 시계로만
움직인다.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from m17_pr7_support import Clock, Spawner
from remote_ci_monitor import winapi, winproc, worker_keeper
from remote_ci_monitor.core import setup as core

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows job objects")
CONFIG = r"C:\cfg\server.toml"


def keep(tmp_path, spawner: Spawner, role="serve", **kw) -> int:
    kw.setdefault("environ", {"USERPROFILE": str(tmp_path)})
    return worker_keeper.run(
        CONFIG,
        role=role,
        spawn=spawner,
        clock=spawner.clock,
        sleep=spawner.clock.sleep,
        **kw,
    )


def log_text(home: Path, name: str) -> str:
    return (home / ".local" / "share" / "rcm-worker" / name).read_text(encoding="utf-8")


def test_wm41_the_server_role_runs_rcm_serve_with_the_config(tmp_path):
    spawner = Spawner(Clock(), [])
    assert keep(tmp_path, spawner, python=r"C:\v\Scripts\python.exe") == 0
    (argv,), (kwargs,) = spawner.argv, spawner.kwargs
    assert argv == [
        r"C:\v\Scripts\python.exe",
        "-m",
        "remote_ci_monitor.cli",
        "serve",
        "--config",
        CONFIG,
    ]
    assert kwargs["creationflags"] == winapi.CREATE_NO_WINDOW
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert spawner.closed == 1  # 남은 프로세스는 커널이 끝낸다


def test_wm41_a_server_that_died_is_started_again_after_ten_seconds(tmp_path):
    spawner = Spawner(Clock(), [(0.0, 1)])
    assert keep(tmp_path, spawner) == 0
    (wait,) = spawner.waits()
    assert 10.0 <= wait <= 12.0


def test_wm41_a_server_that_ended_with_0_stays_down(tmp_path):
    spawner = Spawner(Clock(), [(3600.0, 0), (0.0, 0)])
    assert keep(tmp_path, spawner) == 0
    assert len(spawner.started) == 1


def test_wm41_a_server_that_keeps_failing_is_started_again_every_ten_seconds(tmp_path):
    # R5(결정): 명세 §4.5 는 서버 지킴이의 기다림을 10초로 못 박는다 — 늘리지 않는다
    spawner = Spawner(Clock(), [(5.0, 2)] * 8)
    assert keep(tmp_path, spawner) == 0
    assert spawner.waits() == [10] * 8


def test_wm41_a_worker_that_keeps_failing_waits_longer_up_to_five_minutes(tmp_path):
    spawner = Spawner(Clock(), [(5.0, 2)] * 8)
    assert keep(tmp_path, spawner, role="worker", python="py") == 0
    assert spawner.waits() == [10, 20, 40, 80, 160, 300, 300, 300]


def test_wm41_the_server_log_is_server_log_and_says_server(tmp_path):
    spawner = Spawner(Clock(), [(0.0, 3)], output=b"listening on 8787\n")
    assert keep(tmp_path, spawner) == 0
    text = log_text(tmp_path, "server.log")
    assert "starting the server" in text and "server exited with 3" in text
    assert "listening on 8787" in text
    assert not (tmp_path / ".local" / "share" / "rcm-worker" / "worker.log").exists()


def test_wm41_the_worker_role_is_what_it_was(tmp_path):
    spawner = Spawner(Clock(), [])
    assert keep(tmp_path, spawner, role="worker", python="py") == 0
    assert spawner.argv == [["py", "-m", "remote_ci_monitor.cli", "worker", "--config", CONFIG]]
    assert "worker exited with 0" in log_text(tmp_path, "worker.log")


def test_wm41_an_unknown_role_starts_nothing(tmp_path):
    spawner = Spawner(Clock(), [])
    with pytest.raises(ValueError, match="role"):
        keep(tmp_path, spawner, role="both")
    assert spawner.started == []


def test_wm41_the_command_line_takes_the_role_and_the_worker_default_is_unchanged(monkeypatch):
    seen = []
    monkeypatch.setattr(worker_keeper, "run", lambda config, **kw: seen.append((config, kw)) or 0)
    assert worker_keeper.main(["--config", CONFIG]) == 0
    assert worker_keeper.main(["--role", "serve", "--config", CONFIG]) == 0
    assert seen == [(CONFIG, {"role": "worker"}), (CONFIG, {"role": "serve"})]
    with pytest.raises(SystemExit) as stop:
        worker_keeper.main(["--role", "both", "--config", CONFIG])
    assert stop.value.code == 2


def test_wm41_the_task_arguments_name_the_role_and_the_worker_ones_are_byte_identical():
    assert core.keeper_arguments(CONFIG) == ["-m", core.KEEPER_MODULE, "--config", CONFIG]
    assert core.keeper_arguments(CONFIG, "worker") == core.keeper_arguments(CONFIG)
    assert core.keeper_arguments(CONFIG, "serve") == [
        "-m",
        core.KEEPER_MODULE,
        "--role",
        "serve",
        "--config",
        CONFIG,
    ]
    with pytest.raises(ValueError, match="role"):
        core.keeper_arguments(CONFIG, "both")


def test_wm41_the_task_says_which_role_it_starts():
    xml = core.task_xml(
        command=r"C:\v\pythonw.exe", arguments=["-m", "x"], user="S-1-5-1", label="l"
    )
    assert b"remote_ci_monitor worker (l)" in xml.replace(b"\x00", b"")
    xml = core.task_xml(
        command=r"C:\v\pythonw.exe", arguments=["-m", "x"], user="S-1-5-1", label="l", role="server"
    )
    assert b"remote_ci_monitor server (l)" in xml.replace(b"\x00", b"")


@windows_only
def test_wm41_a_real_server_that_cannot_start_is_logged_and_tried_again(tmp_path):
    """진짜 프로세스 하나: 없는 설정으로 `rcm serve` 를 띄우면 곧 0 이 아닌 코드로 끝난다.
    지킴이는 그 출력을 `server.log` 에 옮기고 10 초 뒤 다시 띄우려 한다(시계는 손으로 민다)."""
    clock = Clock()
    ran = []

    class Enough(Exception):
        pass

    def sleep(seconds):
        ran.append(seconds)
        raise Enough

    gone = tmp_path / "no-such-server.toml"
    env = {"USERPROFILE": str(tmp_path), "SystemRoot": str(Path(winapi.system_folder()).parent)}
    with pytest.raises(Enough):
        worker_keeper.run(
            str(gone),
            role="serve",
            environ={
                **env,
                "PATH": "",
                "HOME": str(tmp_path),
                "RCM_SERVER_DATA_DIR": str(tmp_path),
            },
            spawn=winproc.spawn,
            clock=clock,
            sleep=sleep,
            python=sys.executable,
        )
    assert ran == [10.0]
    text = (tmp_path / ".local" / "share" / "rcm-worker" / "server.log").read_text(encoding="utf-8")
    assert "starting the server" in text and "server exited with" in text


#: 진짜 지킴이를 자기 프로세스로 띄워 자식(잠자는 파이썬 하나)을 시키는 작은 대본
_DRIVER = """
import os, sys
from remote_ci_monitor import winproc, worker_keeper
config, home = sys.argv[1], sys.argv[2]
def spawn(argv, **kw):
    tree = winproc.spawn([sys.executable, "-c", "import time; time.sleep(600)"], **kw)
    print(tree.proc.pid, flush=True)
    return tree
env = dict(os.environ, USERPROFILE=home)
worker_keeper.run(config, role="serve", environ=env, spawn=spawn)
"""


@windows_only
def test_wm41_ending_the_keeper_like_schtasks_end_ends_its_child_through_the_job_object(tmp_path):
    """`schtasks /End` 는 지킴이에 TerminateProcess 를 한다. 지킴이가 띄운 자식은 지킴이의 Job
    Object 에 있어서 그때 함께 끝나야 한다(`rcm serve` 가 남아 포트를 쥐지 않는다). 진짜 작업
    스케줄러는 건드리지 않고, 서버 대신 잠자는 파이썬이 자식이다."""
    import signal
    import threading
    import time

    source = str(Path(winproc.__file__).resolve().parent.parent)  # 시험이 읽는 바로 그 소스
    keeper = subprocess.Popen(
        [sys.executable, "-c", _DRIVER, str(tmp_path / "server.toml"), str(tmp_path)],
        env={**os.environ, "PYTHONPATH": source},
        stdout=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
    )
    answer: list[str] = []
    reader = threading.Thread(target=lambda: answer.append(keeper.stdout.readline()), daemon=True)
    reader.start()
    reader.join(30)
    child = int(answer[0]) if answer and answer[0].strip().isdigit() else 0
    try:
        assert child, "the keeper did not start its child"
        assert winproc.look_up(child).state == winproc.ALIVE
        keeper.terminate()  # Windows 에서 TerminateProcess — `schtasks /End` 와 같다
        keeper.wait(30)
        deadline = time.monotonic() + 30  # 커널이 Job Object 를 닫아 자식을 끝내는 것을 기다린다
        while winproc.look_up(child).state != winproc.GONE and time.monotonic() < deadline:
            time.sleep(0.05)
        assert winproc.look_up(child).state == winproc.GONE
    finally:
        if keeper.poll() is None:
            keeper.kill()
        if child and winproc.look_up(child).state != winproc.GONE:
            os.kill(child, signal.SIGTERM)
        keeper.stdout.close()
