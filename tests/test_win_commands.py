"""Windows 에서 안 하는 명령의 거절과, 하는 명령이 Windows 를 만나는 자리 (docs/m5y-workplan.md
§4.6 · §4.10, 결정 452 · 453).

`on_windows` 픽스처는 `winapi.IS_WINDOWS` 만 켠다. 어느 OS 에서나 돌고, 진짜 Windows API 를 부르기
전에 끝나는 길만 본다. `windows_only` 가 붙은 시험은 진짜 접근 목록 · 콘솔 · 프로세스를 쓴다.
건드리는 것은 `tmp_path` 와 스스로 띄운 프로세스뿐이다.
"""

from __future__ import annotations

import errno
import io
import os
import signal
import subprocess
import sys
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

import remote_ci_monitor
from fake_rcm_http import FakeRcm, RawReply
from remote_ci_monitor import (
    __version__,
    cli,
    doctor,
    follow,
    hostsample,
    mdns,
    remote_worker,
    runner,
    setup,
    submissions,
    winapi,
    winfiles,
    worker_launch,
)
from remote_ci_monitor import config as config_mod
from remote_ci_monitor.config import ConfigError, WorkerConfig
from test_m14_pr1_locks import fake_windows

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")

ELSEWHERE = "run it on macOS or Linux, or inside WSL"


def sentence(what: str, instead: str = ELSEWHERE) -> str:
    return f"rcm: '{what}' is not supported on Windows — {instead} (see docs/usage.md «Windows»)\n"


@pytest.fixture
def home(monkeypatch, tmp_path) -> Path:
    """임시 홈과 빈 작업 폴더. 셸의 `RCM_*` 는 보이지 않는다."""
    folder = tmp_path / "home"
    folder.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    for name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        monkeypatch.setenv(name, str(folder / name.lower()))
    for name in [n for n in os.environ if n.startswith("RCM_")]:
        monkeypatch.delenv(name)
    return folder


@pytest.fixture
def on_windows(monkeypatch) -> None:
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)


@pytest.fixture
def server(home, monkeypatch):
    fake = FakeRcm()
    monkeypatch.setenv("RCM_SERVER", fake.url)
    monkeypatch.setenv("RCM_TOKEN", "a token")
    fake.route("GET", "/api/health", {"ok": True, "version": __version__})
    fake.route("GET", "/api/whoami", {"name": "w", "role": "worker"})
    fake.route("GET", "/worker/spec", {"worker_protocol": 2, "probes": [], "presets": []})
    yield fake
    fake.close()


def run(capsys, argv: list[str]) -> tuple[int, str, str]:
    try:
        code = cli.main(argv)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 2
    got = capsys.readouterr()
    return code, got.out, got.err


def files_under(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


# ── NW30 거절 ────────────────────────────────────────────────────────────────

REFUSED = [
    (["serve", "--config", "server.toml"], "rcm serve", ELSEWHERE),
    (["token", "--config", "server.toml", "list"], "rcm token", ELSEWHERE),
    (["token", "--config", "server.toml", "add", "me"], "rcm token", ELSEWHERE),
    (["gc", "--dry-run", "--config", "server.toml"], "rcm gc --dry-run --config", ELSEWHERE),
    (["check", "--config", "server.toml"], "rcm check --config", ELSEWHERE),
    (["doctor", "--role", "coordinator"], "rcm doctor --role coordinator", ELSEWHERE),
    (
        ["doctor", "--role", "coordinator-worker"],
        "rcm doctor --role coordinator-worker",
        ELSEWHERE,
    ),
    (["setup", "--role", "coordinator", "--yes"], "rcm setup --role coordinator", ELSEWHERE),
    (
        ["setup", "--role", "coordinator-worker", "--yes"],
        "rcm setup --role coordinator-worker",
        ELSEWHERE,
    ),
    (["init", "server"], "rcm init server", ELSEWHERE),
    (
        ["init", "worker", "--service-file", "worker.xml"],
        "rcm init worker --service-file",
        "use rcm setup --role worker, which writes the task that starts the worker at boot",
    ),
]


@pytest.mark.parametrize(
    ("argv", "what", "instead"), REFUSED, ids=[" ".join(argv) for argv, _, _ in REFUSED]
)
def test_nw30_a_coordinator_command_is_refused_before_it_makes_a_file(
    home, on_windows, tmp_path, capsys, argv, what, instead
):
    data = tmp_path / "data"
    Path("server.toml").write_text(
        f"[server]\nport = 1\nadvertise = false\ndata_dir = '{data}'\n", encoding="utf-8"
    )
    assert run(capsys, argv) == (2, "", sentence(what, instead))
    assert files_under(tmp_path) == ["work/server.toml"] and not data.exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["gc", "--dry-run"],
        ["gc"],
        ["check"],
        ["doctor"],
        ["doctor", "--role", "worker"],
        ["setup", "--role", "client"],
        ["init", "client", "--server", "http://192.0.2.10:8790"],
        ["init", "worker"],
        ["worker", "--check"],
        ["top"],
    ],
    ids=" ".join,
)
def test_nw30_the_commands_of_a_client_and_a_worker_are_not_refused(argv):
    assert cli._refused_on_windows(cli.build_parser().parse_args(argv)) is None


def test_nw30_a_role_doctor_finds_by_itself_is_refused_too(home, on_windows, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "PLATFORM", "win32")
    monkeypatch.setattr(doctor, "infer_roles", lambda environ: ["coordinator"])
    code, out, err = run(capsys, ["doctor"])
    assert (code, out) == (2, "")
    assert sentence("rcm doctor --role coordinator") in err


def test_nw30_a_role_chosen_at_the_prompt_is_refused_too(home, tmp_path):
    out, err = io.StringIO(), io.StringIO()
    world = setup.World(
        platform="win32",
        stdin=io.StringIO("coordinator\n"),
        stdout=out,
        stderr=err,
        interactive=lambda: True,
        # 역할 없는 setup 은 묻기 전에 이 컴퓨터의 서비스를 훑고 망에서 코디네이터를 찾는다.
        # 기본값은 진짜 홈(`~/.config/rcm`)과 진짜 mDNS 를 건드린다
        services=lambda: [],
        search=lambda: mdns.ServerSearch(found=(), error=None),
    )
    args = setup.build_parser().parse_args([])
    assert setup.run(args, world) == 2
    assert sentence("rcm setup --role coordinator") in err.getvalue()
    assert files_under(tmp_path) == []


def test_nw30_the_rust_worker_is_refused(on_windows):
    cfg = WorkerConfig(server="http://192.0.2.10:8787", implementation="rust")
    with pytest.raises(ConfigError) as refused:
        worker_launch.refuse_unsupported(cfg)
    said = sentence('implementation = "rust"', 'use implementation = "python"')
    assert f"rcm: {refused.value}\n" == said
    worker_launch.refuse_unsupported(WorkerConfig(server="http://192.0.2.10:8787"))


def test_nw30_check_config_asks_no_server_before_it_refuses(
    server, on_windows, monkeypatch, capsys
):
    """콘솔 스크립트는 명령을 보기 전에 따라갈 서버를 찾는다. 거절할 명령은 찾지 않는다."""
    monkeypatch.setattr(follow, "install_kind", lambda: "wheel")
    monkeypatch.setattr(sys, "argv", ["rcm", "check", "--config", "server.toml"])
    assert cli.main() == 2
    assert capsys.readouterr().err == sentence("rcm check --config")
    assert server.requests == []


@windows_only
def test_nw30_the_console_script_refuses_on_a_real_windows(home, tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "remote_ci_monitor.cli", "serve"],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True,
        timeout=60,
    )
    err = done.stderr.decode("utf-8").replace("\r\n", "\n")
    assert (done.returncode, done.stdout, err) == (2, b"", sentence("rcm serve"))
    assert files_under(tmp_path) == []


# ── NW27 버전이 다른 서버 ────────────────────────────────────────────────────


def test_nw27_a_worker_that_does_not_follow_ends_when_the_versions_differ(
    server, home, monkeypatch, capsys
):
    said = f"worker version {__version__}, server 9.9.9 — install the same release"
    server.route("GET", "/api/health", {"ok": True, "version": "9.9.9"})
    server.route("POST", "/worker/register", {"error": said, "server_version": "9.9.9"}, 409)
    monkeypatch.setattr(follow, "install_kind", lambda: "wheel")
    monkeypatch.setenv("RCM_CLIENT_VERSION", "installed")
    monkeypatch.setenv("RCM_WORKER_TOKEN", "a token")
    keep_signals(monkeypatch)
    argv = ["rcm", "worker", "--server", server.url]
    monkeypatch.setattr(sys, "argv", argv)
    assert cli.main() == 2
    assert said in capsys.readouterr().err, [r.path for r in server.requests]
    assert [p for p in home.rglob("clients/*") if p.is_dir()] == []


# ── Ctrl-Break ───────────────────────────────────────────────────────────────


def keep_signals(monkeypatch) -> dict[int, object]:
    """`rcm worker` 가 거는 신호 처리기를 이 프로세스에 걸지 않고 모은다."""
    handlers: dict[int, object] = {}
    monkeypatch.setattr(signal, "signal", lambda num, handler: handlers.update({num: handler}))
    return handlers


def test_ctrl_break_stops_a_worker_like_sigterm(server, home, monkeypatch, capsys):
    """작업 스케줄러가 아니라 사람이 콘솔에서 멈출 때다. 처리기가 없으면 프로세스가 바로 끝나 잡이
    `lost` 로 보고되지 않는다."""
    monkeypatch.setattr(signal, "SIGBREAK", 21, raising=False)
    monkeypatch.setenv("RCM_WORKER_TOKEN", "a token")
    handlers = keep_signals(monkeypatch)
    stopped = []
    installed: dict[str, object] = {}

    class Worker:
        restart_for = None
        signalled = False

        def __init__(self, *args, **kwargs) -> None:
            pass

        def run(self) -> int:
            # 1.0.0 부터 `cmd_worker` 는 돌아올 때 옛 처리기를 되돌린다 — 걸려 있는 동안 본다
            installed["term"] = handlers[signal.SIGTERM]
            installed["break"] = handlers[21]
            handlers[21](21, None)
            return 0

        def stop(self) -> None:
            stopped.append(True)

    monkeypatch.setattr(remote_worker, "RemoteWorker", Worker)
    assert run(capsys, ["worker", "--server", server.url])[0] == 0
    assert stopped == [True]
    assert callable(installed["break"]) and installed["break"] is installed["term"]


@windows_only
def test_ctrl_break_ends_a_real_worker_with_0(server, home):
    """진짜 워커를 자기 콘솔에 띄우고 Ctrl-Break 를 보낸다."""
    registered = threading.Event()

    def register(body):
        registered.set()
        return {"ok": True, "heartbeat_seconds": 1, "claim_wait_seconds": 1}

    server.route("POST", "/worker/register", register)
    worker = subprocess.Popen(
        [sys.executable, "-m", "remote_ci_monitor.cli", "worker", "--server", server.url],
        env={
            **os.environ,
            "PYTHONPATH": str(SRC),
            "RCM_WORKER_TOKEN": "a token",
            "RCM_CLIENT_VERSION": "installed",
        },
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=winapi.CREATE_NO_WINDOW,
    )
    try:
        assert registered.wait(60), [r.path for r in server.requests]
        subprocess.run(
            [sys.executable, "-c", BREAK, str(worker.pid)],
            env={**os.environ, "PYTHONPATH": str(SRC)},
            creationflags=winapi.CREATE_NO_WINDOW,
            timeout=60,
        )
        _, err = worker.communicate(timeout=60)
    finally:
        worker.kill()
        worker.wait()
    assert worker.returncode == 0, err
    assert b"signal 21: stopping" in err


#: 그 프로세스의 콘솔에 붙어 Ctrl-Break 를 보낸다. 시험을 도는 콘솔에는 보내지 않는다
BREAK = """
import ctypes, sys
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.FreeConsole()
assert k.AttachConsole(int(sys.argv[1])), ctypes.get_last_error()
assert k.GenerateConsoleCtrlEvent(1, 0), ctypes.get_last_error()
"""


# ── NW68 `rcm shelf get` ─────────────────────────────────────────────────────


def shelf(server: FakeRcm, *names: str) -> None:
    health = {"ok": True, "version": __version__, "shelf": {"enabled": True}}
    server.route("GET", "/api/health", health)
    listed = [
        {"path": name, "url": "/shelf/7/f/x", "sha256": "0" * 64, "size": 1} for name in names
    ]
    server.route("GET", "/api/shelf/7", {"job_id": 7, "state": "active", "files": listed})
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        for name in names:
            archive.writestr(name, b"x")
    server.route("GET", "/shelf/7.zip", RawReply(body.getvalue()))


@pytest.mark.parametrize(
    "name", ["C:evil.txt", "out/a:stream", "NUL", "out/con.txt", "trailing./a", "a ", "q?.txt"]
)
def test_nw68_a_name_windows_takes_for_something_else_is_refused(
    server, on_windows, tmp_path, capsys, name
):
    shelf(server, "good.txt", name)
    code, out, err = run(capsys, ["shelf", "get", "7", "--output", str(tmp_path / "got")])
    assert (code, out) == (3, ""), err
    assert f"Windows cannot hold {name!r} from the shelf: " in err
    assert err.endswith(" — nothing was written\n")
    assert files_under(tmp_path) == []
    assert server.calls("GET", "/shelf/7.zip") == []


def test_nw68_two_names_of_one_windows_file_are_refused(server, on_windows, tmp_path, capsys):
    shelf(server, "out/Log.txt", "out/log.txt")
    code, _, err = run(capsys, ["shelf", "get", "7", "--output", str(tmp_path / "got")])
    assert code == 3
    assert "'out/Log.txt' and 'out/log.txt' are one file on Windows — nothing was written" in err
    assert files_under(tmp_path) == []


def test_nw68_other_systems_keep_these_names(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    names = ["C:evil.txt", "NUL", "out/Log.txt", "out/log.txt"]
    files = [{"path": n, "url": "/x", "sha256": "0" * 64, "size": 1} for n in names]
    assert list(cli._shelf_entries({"files": files})) == names


# ── NW71 · NW76 비공개 파일 ──────────────────────────────────────────────────


def test_nw71_init_writes_through_the_private_path(on_windows, monkeypatch, tmp_path):
    written = []
    monkeypatch.setattr(winfiles, "write_private", lambda path, data: written.append((path, data)))
    cli.write_private(tmp_path / "rcm" / "client.toml", b"x", 0o644)
    assert written == [(tmp_path / "rcm" / "client.toml", b"x")]


@pytest.fixture
def open_folder(tmp_path) -> Path:
    """다른 계정도 여는 폴더. 그냥 만든 파일은 이 접근 목록을 물려받는다."""
    folder = tmp_path / "open"
    folder.mkdir()
    subprocess.run(
        ["icacls", str(folder), "/grant", "*S-1-5-32-545:(OI)(CI)R"],
        check=True,
        capture_output=True,
    )
    (folder / "probe").write_bytes(b"")
    assert winfiles.private_problem(folder / "probe") is not None
    return folder


@windows_only
@pytest.mark.parametrize("kind", ["client", "worker"])
def test_nw71_the_files_of_init_are_private(home, open_folder, capsys, kind):
    path = open_folder / f"{kind}.toml"
    argv = ["init", kind, "--server", "http://192.0.2.10:8790", "--path", str(path)]
    code, _, err = run(capsys, argv)
    assert code == 0, err
    assert winfiles.private_problem(path) is None


@windows_only
def test_nw76_setup_without_pairing_writes_a_private_worker_config(home, open_folder, capsys):
    path = open_folder / "worker.toml"
    argv = ["setup", "--role", "worker", "--yes", "--server", "http://192.0.2.10:8790"]
    argv += ["--lanes", "1", "--pool", "win", "--label", "com.example.rcm-worker-test"]
    argv += ["--config", str(path)]
    code, _, err = run(capsys, argv)
    assert code == 0, err
    assert winfiles.private_problem(path) is None


# ── 취소 토큰 파일을 남이 열 수 있을 때 ──────────────────────────────────────

SID = "S-1-5-21-1-2-3-1001"


@pytest.fixture
def open_state(monkeypatch, home) -> Path:
    """`rcm` 이 읽지도 쓰지도 않는 상태 파일. 이유 글자에는 경로와 SID 가 있다."""
    path = home / "state" / "submissions.json"
    fix = f'other accounts can open it or own it: {SID} — run icacls "{path}" /inheritance:r'

    def refuse(*args, **kwargs):
        raise config_mod.NotPrivateError(errno.EACCES, fix, str(path))

    monkeypatch.setattr(submissions, "remember", refuse)
    monkeypatch.setattr(submissions, "find", lambda *a, **k: None)
    monkeypatch.setattr(submissions, "refusal", lambda path=None: fix)
    return path


def test_the_warning_of_run_names_no_path_and_no_account(open_state, capsys):
    """`rcm run` 의 stderr 는 CI 로그에 남기 쉽다."""
    client = SimpleNamespace(server="http://192.0.2.10:8787", token="a token", label="me@pc")
    resp = {"submission": {"id": "s1", "cancel_token": "secret", "role": "cancel_job"}}
    assert cli._keep_submission(client, 8, resp) == "secret"
    err = capsys.readouterr().err
    assert "the file is not private to this account; `rcm cancel` says how to fix it" in err
    assert SID not in err and str(open_state) not in err and "icacls" not in err


def test_cancel_prints_the_line_that_fixes_the_file(server, open_state, capsys):
    server.route("POST", "/jobs/8/cancel", {"job_id": 8, "state": "cancelling"})
    code, _, err = run(capsys, ["cancel", "8"])
    assert code == 0, err
    assert f"the rcm state file was not read: other accounts can open it or own it: {SID}" in err
    assert f'icacls "{open_state}"' in err


# ── 프로브의 도구 찾기 ───────────────────────────────────────────────────────


def test_a_probe_does_not_take_the_wsl_launcher_for_bash(on_windows, monkeypatch):
    """잡은 `System32\\bash.exe` 를 건너뛴다. 프로브가 재면 지문이 다른 시스템의 것이 된다."""
    launcher = "C:\\Windows\\System32\\bash.exe"
    monkeypatch.setattr(os.path, "isfile", lambda path: path == launcher)
    monkeypatch.setattr(runner, "_is_file", lambda path: path == launcher)
    started = []

    def spawn(argv, **kwargs):
        started.append(argv)
        raise FileNotFoundError(errno.ENOENT, "fake")

    monkeypatch.setattr(hostsample.winproc, "spawn", spawn)
    probe = SimpleNamespace(argv=["bash", "--version"], timeout_seconds=1)
    hostsample._run_windows_probe(probe, {"PATH": "C:\\Windows\\System32"})
    assert started == []


# ── 안내 줄 ──────────────────────────────────────────────────────────────────


def test_the_next_steps_of_init_name_no_posix_command(home, on_windows, monkeypatch, capsys):
    # `init` 이 설정 잠금을 쥔다 — Windows 가 아닌 곳에서는 `msvcrt` 가 없으니 가짜 잠금을 끼운다
    fake_windows(monkeypatch)
    monkeypatch.setattr(winfiles, "write_private", lambda path, data: None)
    where = ["--server", "http://192.0.2.10:8790"]
    code, _, err = run(capsys, ["init", "client", *where])
    assert code == 0 and 'put token = "<token from rcm token add>" in that file' in err
    assert "export " not in err
    code, _, err = run(capsys, ["init", "worker", *where])
    assert code == 0 and "`rcm setup --role worker` also writes the task file" in err
    assert "--service-file" not in err
