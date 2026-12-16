"""서버 버전 따라가기의 Windows 가지 (`follow.py` · `winhop.py`, `docs/m5y-workplan.md` §4.11).

`windows_only` 가 없는 시험은 어느 OS 에서나 돈다. `winapi.IS_WINDOWS` 를 바꿔 Windows 가지를 타고,
Windows 가 아니면 접근 목록을 다루는 함수에 가짜를 넣는다. `windows_only` 가 붙은 시험은 진짜
Windows 에서 자기가 띄운 프로세스와 `tmp_path` 만 건드린다.

서버는 `FakeServer` 이고 wheel 은 여기서 만든 파일 네댓 개짜리다.
"""

from __future__ import annotations

import ast
import io
import json
import os
import signal
import stat
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

import remote_ci_monitor
from follow_helpers import INSTALLED, NEW, OLD, FakeServer, T, entries, fake_wheel, leftovers, sha
from remote_ci_monitor import cli as rcm_cli
from remote_ci_monitor import follow, winapi, winfiles, winhop
from remote_ci_monitor.config import parse_preset
from remote_ci_monitor.remote_worker import RemoteWorker
from test_cli_worker import WORKER as NAME
from test_cli_worker import make_server

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")

FOLLOW = follow.Setting(follow.MODE_FOLLOW, None, "default")
REG = (stat.S_IFREG | 0o644) << 16

#: 한 줄을 찍고 stdin 이 닫힐 때까지 도는 `cli.py`
HOLD_CLI = """
import sys

def main(argv=None):
    import remote_ci_monitor
    print("cached", remote_ci_monitor.__version__, flush=True)
    sys.stdin.read()
    return 0
"""


def small_wheel(
    version: str, *, cli: str = HOLD_CLI, hop: bool = True, extra: tuple[str, ...] = ()
) -> bytes:
    """따라갈 수 있는 가장 작은 wheel. `hop=False` 는 Windows 를 모르는 옛 버전이다."""
    files = {
        "remote_ci_monitor/__init__.py": f'__version__ = "{version}"\n',
        "remote_ci_monitor/cli.py": cli,
        f"remote_ci_monitor-{version}.dist-info/METADATA": f"Name: x\nVersion: {version}\n",
        **dict.fromkeys(extra, "evil = 1\n"),
    }
    if hop:
        files["remote_ci_monitor/winhop.py"] = "\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = REG
            zf.writestr(info, text)
    return buf.getvalue()


class Clock:
    """손으로 미는 시계. `sleep` 이 시간을 민다."""

    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def busy() -> OSError:
    """백신이 잡고 있을 때 Windows 가 내는 오류(WinError 5)."""
    error = PermissionError(13, "held by another process")
    error.winerror = 5
    return error


@pytest.fixture
def windows(monkeypatch):
    """Windows 가지를 탄다. 진짜 Windows 면 접근 목록도 진짜다."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(follow, "_os_name", lambda: "nt")
    if sys.platform != "win32":
        monkeypatch.setattr(winfiles, "private_problem", lambda target: None)
        monkeypatch.setattr(winfiles, "replace_problem", lambda path: None, raising=False)
        monkeypatch.setattr(winfiles, "make_private_folder", lambda path: os.mkdir(path, 0o700))


class Machine:
    """따라가는 컴퓨터 하나: 자기 캐시와 다시 실행한 기록."""

    def __init__(self, tmp: Path) -> None:
        self.environ = {"HOME": str(tmp / "home"), "XDG_CACHE_HOME": str(tmp / "cache")}
        self.root = follow.cache_root(self.environ)
        self.clients = self.root / "clients"
        self.runs: list[tuple[str, list[str], dict[str, str]]] = []

    def execve(self, exe, argv, env) -> None:
        self.runs.append((exe, list(argv), dict(env)))

    def follow(self, srv: FakeServer) -> tuple[follow.FollowState, list[str]]:
        err = io.StringIO()
        state = follow.maybe_follow(
            ["jobs"],
            setting=FOLLOW,
            server=srv.url,
            token=None,
            discovered=False,
            fresh=True,
            environ=self.environ,
            execve=self.execve,
            err=err,
            installed=INSTALLED,
        )
        return state, err.getvalue().splitlines()

    def went_to(self) -> list[str]:
        """다시 실행한 버전들. 가짜 `execve` 는 돌아오므로 그 뒤의 경고 줄은 보지 않는다."""
        return [env[follow.ENV_FOLLOWED] for _, _, env in self.runs]


@pytest.fixture
def machine(tmp_path) -> Machine:
    return Machine(tmp_path)


@pytest.fixture
def serve():
    made: list[FakeServer] = []

    def make(version: str, wheel: bytes, **opts) -> FakeServer:
        made.append(FakeServer(version, wheel, **opts))
        return made[-1]

    yield make
    for srv in made:
        if srv.client_hold is not None:
            srv.client_hold.set()
        srv.close()


def not_following(reason: str) -> str:
    return f"rcm: not following server v{NEW}: {reason} — running installed v{INSTALLED}"


def fetch(srv: FakeServer, root: Path) -> follow.CacheEntry:
    info = follow.parse_health(srv.key, srv.health, now=T)
    return follow.fetch(srv.key, None, info, root=root)


# ── 무엇을 따라가나 ───────────────────────────────────────────────────────────


def test_windows_follows_a_server_that_knows_windows(windows, machine, serve):
    srv = serve(NEW, small_wheel(NEW))
    machine.follow(srv)
    assert machine.went_to() == [NEW]
    exe, argv, _ = machine.runs[0]
    assert (exe, argv) == (sys.executable, [sys.executable, "-P", "-c", follow.BOOT, "jobs"])


def test_nw96_a_version_without_winhop_is_not_started(windows, machine, serve):
    srv = serve(NEW, small_wheel(NEW, hop=False))
    for _ in range(2):  # 받은 때와, 캐시에 있는 다음 때
        state, lines = machine.follow(srv)
        assert lines == [not_following("not supported on this platform")]
        assert (state.warn, state.followed) == ("platform", False)
    assert machine.runs == []
    assert srv.client_count == 1, "받아 둔 wheel 을 다시 받았다"


def test_elsewhere_a_version_without_winhop_is_followed(machine, serve, monkeypatch):
    """macOS 와 Linux 는 이 파일을 보지 않는다 — 옛 서버로도 내려간다(M5q 결정 155)."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    entry = follow.CacheEntry(OLD, "0" * 64, machine.clients / "x", T)
    entry.path.mkdir(parents=True)
    (entry.path / follow.MARKER).write_text("{}")
    with pytest.raises(follow.FollowError) as e:
        follow.exec_into(entry, [], environ={}, installed=INSTALLED, execve=machine.execve)
    assert e.value.code == "exec_failed"  # 가짜 execve 가 돌아왔다
    assert machine.went_to() == [OLD]


def test_nw107_elsewhere_the_same_process_goes_on(machine, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setitem(sys.modules, "remote_ci_monitor.winhop", None)  # 들여오면 ImportError
    monkeypatch.setattr(os, "execve", machine.execve)
    entry = follow.CacheEntry(NEW, "0" * 64, machine.clients / "x", T)
    monkeypatch.setattr(follow, "scan_cache", lambda *a, **k: [entry])
    monkeypatch.setattr(follow, "check_cache_safe", lambda root: None)
    entry.path.mkdir(parents=True)
    (entry.path / follow.MARKER).write_text("{}")
    follow.maybe_follow(
        ["jobs"],
        setting=follow.Setting(follow.MODE_PIN, NEW, "env"),
        server="http://127.0.0.1:1",
        token=None,
        discovered=False,
        fresh=True,
        environ=machine.environ,
        err=io.StringIO(),
        os_name="posix",
    )
    assert machine.went_to() == [NEW]


# ── 캐시 폴더 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("folder", ["rcm", "clients"])
@pytest.mark.parametrize(
    "problem",
    [
        "other accounts can open it or own it: S-1-5-32-545",
        "its access list cannot be read (WinError 5)",
    ],
)
def test_nw99_a_cache_others_can_write_is_not_used(
    windows, machine, serve, monkeypatch, folder, problem
):
    srv = serve(NEW, small_wheel(NEW))
    bad = machine.root if folder == "rcm" else machine.clients
    monkeypatch.setattr(
        winfiles, "private_problem", lambda path: problem if Path(path) == bad else None
    )
    state, lines = machine.follow(srv)
    assert state.warn == "cache_unsafe"
    assert lines == [
        not_following(f"{bad}: {problem}"),
        f"rcm: remove {machine.root} — rcm makes it again for this account only",
    ]
    assert srv.client_count == 0 and machine.runs == []


def test_nw99_a_cached_version_others_can_write_is_not_started(
    windows, machine, serve, monkeypatch
):
    srv = serve(NEW, small_wheel(NEW))
    kept = fetch(srv, machine.root).path
    monkeypatch.setattr(
        winfiles, "private_problem", lambda path: "open" if Path(path) == kept else None
    )
    assert follow.scan_cache(machine.root) == []
    machine.follow(srv)
    assert machine.runs == []


def test_a_cache_below_a_folder_others_can_replace_is_not_used(
    windows, machine, serve, monkeypatch
):
    """뿌리가 비공개여도 부모를 바꿀 수 있으면 검사한 뒤에 통째로 바꿔칠 수 있다."""
    parent = machine.root.parent
    monkeypatch.setattr(
        winfiles, "replace_problem", lambda path: "why" if Path(path) == parent else None
    )
    srv = serve(NEW, small_wheel(NEW))
    state, lines = machine.follow(srv)
    assert state.warn == "cache_unsafe"
    assert lines == [not_following(f"{parent}: why")], "캐시를 지워도 고쳐지지 않는다"
    assert srv.client_count == 0 and machine.runs == []


@pytest.mark.parametrize("folder", ["rcm", "clients"])
def test_a_cache_folder_that_is_a_link_is_not_used(windows, machine, serve, monkeypatch, folder):
    link = machine.root if folder == "rcm" else machine.clients
    real = winfiles.is_reparse
    monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == link or real(path))
    srv = serve(NEW, small_wheel(NEW))
    state, lines = machine.follow(srv)
    assert (state.warn, state.warn_text) == ("cache_unsafe", f"{link} is a link")
    assert lines[1:] == [f"rcm: remove {machine.root} — rcm makes it again for this account only"]
    assert srv.client_count == 0 and machine.runs == []


@windows_only
@pytest.mark.parametrize(("rights", "warn"), [("M", "cache_unsafe"), ("RX", "exec_failed")])
def test_a_real_parent_is_judged_by_who_can_replace_the_cache(machine, serve, rights, warn):
    machine.root.parent.mkdir()
    subprocess.run(
        ["icacls", str(machine.root.parent), "/grant", f"*S-1-5-32-545:(OI)(CI){rights}"],
        check=True,
        capture_output=True,
    )
    state, _ = machine.follow(serve(NEW, small_wheel(NEW)))
    assert state.warn == warn  # 가짜 execve 는 돌아오므로 띄운 뒤에는 `exec_failed` 다
    assert machine.went_to() == ([NEW] if warn == "exec_failed" else [])


@windows_only
def test_a_real_junction_in_place_of_the_versions_is_not_used(machine, serve, tmp_path):
    import _winapi

    winfiles.make_private_folder(tmp_path / "elsewhere")
    machine.root.parent.mkdir()
    winfiles.make_private_folder(machine.root)
    _winapi.CreateJunction(str(tmp_path / "elsewhere"), str(machine.clients))
    srv = serve(NEW, small_wheel(NEW))
    assert machine.follow(srv)[0].warn_text == f"{machine.clients} is a link"
    assert srv.client_count == 0 and list((tmp_path / "elsewhere").iterdir()) == []


def test_a_junction_among_the_versions_is_not_one_of_them(windows, machine, serve, monkeypatch):
    srv = serve(NEW, small_wheel(NEW))
    kept = fetch(srv, machine.root).path
    real = winfiles.is_reparse
    monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == kept or real(path))
    assert follow.scan_cache(machine.root) == []


@windows_only
def test_nw99_a_real_folder_open_to_users_is_not_used(machine, serve):
    srv = serve(NEW, small_wheel(NEW))
    machine.clients.mkdir(parents=True)
    for folder in (machine.root, machine.clients):
        me = f"*{winapi.user_sid()}:(OI)(CI)F"
        subprocess.run(
            ["icacls", str(folder), "/inheritance:r", "/grant:r", me]
            + (["/grant", "*S-1-5-32-545:(OI)(CI)R"] if folder == machine.clients else []),
            check=True,
            capture_output=True,
        )
    state, _ = machine.follow(srv)
    assert state.warn == "cache_unsafe"
    assert "S-1-5-32-545" in (state.warn_text or "")
    assert srv.client_count == 0 and machine.runs == []


@windows_only
def test_the_cache_is_private_from_the_first_write(tmp_path, machine, serve):
    """첫 파일은 health 기록이다. 그때 만든 폴더도 부모의 허용을 물려받지 않는다."""
    subprocess.run(
        ["icacls", str(tmp_path), "/grant", "*S-1-5-32-545:(OI)(CI)RX"],
        check=True,
        capture_output=True,
    )
    srv = serve(NEW, small_wheel(NEW))
    follow.server_info(srv.key, None, root=machine.root, now=T, ttl=0)
    assert (machine.root / follow.RECORD).is_file()
    assert winfiles.private_problem(machine.root) is None
    entry = fetch(srv, machine.root)
    for path in (machine.clients, entry.path, entry.path / "remote_ci_monitor" / "cli.py"):
        assert winfiles.private_problem(path) is None


# ── 받아서 푼 것 ─────────────────────────────────────────────────────────────


def slow_to_free(monkeypatch, times: int) -> Clock:
    """푼 폴더를 옮기는 이름 바꾸기가 `times` 번 막힌다. 기다림은 가짜 시계가 센다."""
    clock, real_rename, real = Clock(), os.rename, winfiles.rename
    left = [times]

    def rename(src, dst):
        if Path(src).name == "tree" and left[0] > 0:
            left[0] -= 1
            raise busy()
        real_rename(src, dst)

    monkeypatch.setattr(os, "rename", rename)
    monkeypatch.setattr(
        winfiles, "rename", lambda src, dst: real(src, dst, clock=clock, sleep=clock.sleep)
    )
    return clock


def test_nw100_a_move_that_is_refused_for_a_moment_is_tried_again(
    windows, machine, serve, monkeypatch
):
    clock = slow_to_free(monkeypatch, 3)
    machine.follow(serve(NEW, small_wheel(NEW)))
    assert machine.went_to() == [NEW]
    assert clock.slept == [0.02] * 3


def test_a_move_that_stays_refused_runs_the_installed_version(windows, machine, serve, monkeypatch):
    clock = slow_to_free(monkeypatch, 10**6)
    state, lines = machine.follow(serve(NEW, small_wheel(NEW)))
    assert lines == [not_following("cannot unpack: held by another process")]
    assert state.warn == "unpack" and machine.runs == []
    assert 2.0 <= sum(clock.slept) < 2.1
    assert leftovers(machine.clients) == [] and entries(machine.clients) == []


def test_a_rename_onto_something_that_is_there_is_not_waited_for(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "file").touch()
    clock = Clock()
    with pytest.raises(OSError):
        winfiles.rename(tmp_path / "a", tmp_path / "b", clock=clock, sleep=clock.sleep)
    assert clock.slept == []
    winfiles.rename(tmp_path / "a", tmp_path / "c", clock=clock, sleep=clock.sleep)
    assert (tmp_path / "c").is_dir()


@pytest.mark.parametrize(
    "name", ["C:evil.py", "cli.py:hidden", "nul.py", "sub/COM1", "trailing.py.", "a?.py"]
)
def test_nw102_a_wheel_name_windows_reads_differently_is_refused(
    windows, machine, serve, tmp_path, name, monkeypatch
):
    monkeypatch.chdir(tmp_path)  # `C:evil.py` 는 그 드라이브의 현재 폴더에 생긴다
    srv = serve(NEW, small_wheel(NEW, extra=(f"remote_ci_monitor/{name}",)))
    state, lines = machine.follow(srv)
    assert state.warn == "unpack" and "unsafe entry" in (state.warn_text or "")
    assert machine.runs == []
    assert entries(machine.clients) == [] and leftovers(machine.clients) == []
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == [follow.RECORD]


def test_elsewhere_the_wheel_names_stay_as_they_were(machine, serve, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    member = zipfile.ZipInfo("remote_ci_monitor/nul.py")
    member.external_attr = REG
    allowed = ("remote_ci_monitor", "x.dist-info")
    assert follow._member_ok(member, allowed, set()) is True


# ── 받는 중에 끊김 · 청소 ─────────────────────────────────────────────────────

FETCHER = """
import json, sys, time
from pathlib import Path
from remote_ci_monitor import follow
key, root, health = sys.argv[1], Path(sys.argv[2]), json.loads(sys.argv[3])
info = follow.parse_health(key, health, now=time.time())
follow.fetch(key, None, info, root=root)
"""


def child_env(**extra: str) -> dict[str, str]:
    return {**os.environ, "PYTHONPATH": str(SRC), **extra}


def wait_until(ready, seconds: float = 30.0) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if ready():
            return True
        time.sleep(0.01)
    return False


@windows_only
def test_nw101_a_fetch_that_was_killed_is_done_again(machine, serve):
    held = serve(NEW, small_wheel(NEW), client_hold=threading.Event())
    python = getattr(sys, "_base_executable", sys.executable)
    argv = [python, "-c", FETCHER, held.key, str(machine.root), json.dumps(held.health)]
    with subprocess.Popen(argv, env=child_env()) as proc:
        try:
            assert wait_until(lambda: held.client_count or proc.poll() is not None)
            assert held.client_count == 1, "the fetch did not start"
        finally:
            proc.kill()
    left = leftovers(machine.clients)
    assert len(left) == 1 and left[0].startswith(".tmp-")
    assert follow.scan_cache(machine.root, include_bad=True) == []
    machine.follow(serve(NEW, small_wheel(NEW)))
    assert machine.went_to() == [NEW]
    (entry,) = follow.scan_cache(machine.root)
    assert machine.runs[0][2][follow.ENV_FOLLOWED_PATH] == str(entry.path)


def boot(path: Path, preamble: str = "", **environ: str) -> subprocess.Popen:
    """BOOT 로 그 폴더를 띄운다 — 다시 실행한 프로세스가 처음 하는 일과 같다."""
    env = child_env(
        RCM_FOLLOWED=NEW, RCM_FOLLOWED_PATH=str(path), RCM_FOLLOWED_FROM=INSTALLED, **environ
    )
    return subprocess.Popen(
        [sys.executable, "-P", "-c", preamble + follow.BOOT],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )


@windows_only
def test_nw98_a_version_in_use_is_kept_until_its_process_ends(machine, serve):
    old = fetch(serve(OLD, small_wheel(OLD)), machine.root).path
    new = fetch(serve(NEW, small_wheel(NEW)), machine.root).path
    os.utime(old / follow.MARKER, (T, T))
    before = sorted(p.relative_to(old) for p in old.rglob("*"))
    with boot(old) as proc:
        try:
            assert proc.stdout.readline().split() == ["cached", OLD]
            assert follow.prune(machine.root, keep=1, protect=new) == []
            after = {p.relative_to(old) for p in old.rglob("*")}
            assert set(before) <= after, "쓰는 중인 폴더에서 파일이 사라졌다"
        finally:
            proc.stdin.close()
        assert proc.wait(timeout=30) == 0
    assert follow.prune(machine.root, keep=1, protect=new) == [old]
    assert not old.exists() and new.is_dir() and leftovers(machine.clients) == []


def test_nw98_a_folder_that_cannot_be_renamed_is_in_use(windows, machine, serve, monkeypatch):
    """`fcntl` 이 없으면 이름을 바꿔 보고 막힌 폴더를 그대로 둔다. `.lock` 을 스스로 열지 않는다."""
    old = fetch(serve(OLD, small_wheel(OLD)), machine.root).path
    new = fetch(serve(NEW, small_wheel(NEW)), machine.root).path
    os.utime(old / follow.MARKER, (T, T))
    files = {p.relative_to(old) for p in old.rglob("*")}
    real, held = os.rename, [True]

    def rename(src, dst):
        if Path(src) == old and held[0]:
            raise busy()
        real(src, dst)

    monkeypatch.setattr(follow, "fcntl", None)
    monkeypatch.setattr(os, "rename", rename)
    assert follow.prune(machine.root, keep=1, protect=new) == []
    assert {p.relative_to(old) for p in old.rglob("*")} == files
    held[0] = False
    assert follow.prune(machine.root, keep=1, protect=new) == [old]
    assert not old.exists() and new.is_dir() and leftovers(machine.clients) == []


def test_nw97_a_broken_version_falls_back_without_fcntl(tmp_path):
    """`fcntl` 이 없는 파이썬에서도 BOOT 는 트레이스백 없이 설치본으로 돌아간다."""
    cached, installed = tmp_path / "cached", tmp_path / "installed"
    for root, cli in ((cached, "def main(:\n"), (installed, "def main():\n    print('mine')\n")):
        (root / "remote_ci_monitor").mkdir(parents=True)
        (root / "remote_ci_monitor" / "__init__.py").touch()
        (root / "remote_ci_monitor" / "cli.py").write_text(cli)
    (cached / follow.MARKER).write_text("{}")
    no_fcntl = "import sys\nsys.modules['fcntl'] = None\n"
    with boot(cached, no_fcntl, PYTHONPATH=str(installed)) as proc:
        out, err = proc.communicate(timeout=60)
    assert "Traceback" not in err
    assert (proc.returncode, out.split()) == (0, ["mine"])
    assert "rcm: follow: the cached client did not load" in err
    assert (cached / follow.BAD).exists()


def test_a_good_version_is_started_without_fcntl(machine, serve):
    path = fetch(serve(NEW, small_wheel(NEW)), machine.root).path
    with boot(path, "import sys\nsys.modules['fcntl'] = None\n") as proc:
        out, err = proc.communicate(timeout=60)
    assert (proc.returncode, out.split(), err) == (0, ["cached", NEW], "")
    assert (path / follow.LOCK).exists() and not (path / follow.BAD).exists()


# ── 앞단과 자식: 어느 OS 에서나 ────────────────────────────────────────────────


class Left(BaseException):
    """`os._exit` 자리. 진짜처럼 돌아오지 않는다."""

    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


class Front:
    """가짜 자식을 띄우는 앞단. `story` 는 자식마다의 (종료 코드, 파이프에 쓴 것)이다."""

    def __init__(self, monkeypatch) -> None:
        self.story: list = []
        self.started: list[tuple[list[str], dict[str, str]]] = []
        self.alive = self.most = 0
        front = self

        class Child:
            def __init__(self, argv, env) -> None:
                if isinstance(front.story[0], BaseException):
                    raise front.story.pop(0)
                front.started.append((list(argv), dict(env)))
                front.alive += 1
                front.most = max(front.most, front.alive)

            def finish(self):
                front.alive -= 1
                return front.story.pop(0)

        def leave(code: int) -> None:
            raise Left(code)

        monkeypatch.setattr(winhop, "_Child", Child)
        monkeypatch.setattr(os, "_exit", leave)

    def execve(self, *argv: str, **env: str) -> int:
        """설치본이 다시 실행한다. 돌아오지 않고 이 코드로 끝난다."""
        with pytest.raises(Left) as left:
            winhop.execve("python", ["python", *argv], env)
        return left.value.code


@pytest.fixture
def hop(monkeypatch):
    """이 프로세스는 아직 앞단도 자식도 아니다. 신호 처리기는 시험 뒤에 되돌린다."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winhop, "_child", False)
    monkeypatch.setattr(winhop, "_pipe", None)
    monkeypatch.delenv(winhop.ENV_HANDLE, raising=False)
    before = {n: signal.getsignal(n) for n in winhop._console_signals()}
    yield monkeypatch
    for number, handler in before.items():
        signal.signal(number, handler)


@pytest.fixture
def front(hop) -> Front:
    return Front(hop)


def order(*argv: str, v: object = 1, **env: str) -> bytes:
    """자식이 넘기는 글. 앞단은 오래된 설치본이라 이 꼴은 얼어 있다."""
    return json.dumps({"v": v, "argv": ["python", *argv], "env": env}).encode()


def test_nw92_three_versions_run_one_after_another(front):
    front.story = [(0, order("2", A="b")), (0, order("3")), (0, order("4")), (3221225477, b"")]
    code = front.execve("1", T="t")
    assert code & 0xFFFFFFFF == 3221225477 and code < 1 << 31, "os._exit 가 받을 수 없는 값이다"
    assert front.started == [
        (["python", "1"], {"T": "t"}),
        (["python", "2"], {"A": "b"}),
        (["python", "3"], {}),
        (["python", "4"], {}),
    ]
    assert front.most == 1


@pytest.mark.parametrize("code", [0, 1, 3, 130])
def test_the_front_ends_with_the_code_of_its_child(front, code):
    front.story = [(code, b"")]
    assert front.execve("jobs") == code


@pytest.mark.parametrize(
    "said",
    [
        order("2", v=2),
        order("2", v=None),
        order("2")[:-5],
        b"garbage",
        b"[1]",
        json.dumps({"v": 1, "argv": [], "env": {}}).encode(),
        json.dumps({"v": 1, "argv": ["python", 2], "env": {}}).encode(),
        json.dumps({"v": 1, "argv": ["python"], "env": {"A": None}}).encode(),
        json.dumps({"v": 1, "argv": ["python"]}).encode(),
        None,  # 앞 자식의 트리가 남았거나 파이프를 끝까지 못 읽었다
    ],
)
def test_nw122_an_order_the_front_does_not_know_is_not_run(front, capsys, said):
    front.story = [(0, said), (0, b"")]
    assert front.execve("1", RCM_WORKER_TOKEN="sekrit") == 1
    assert len(front.started) == 1
    err = capsys.readouterr().err
    assert err.startswith("rcm: cannot restart: ") and err.count("\n") == 1
    assert "sekrit" not in err


class Ending:
    """끝난 자식 하나: 트리와 파이프 읽기가 손으로 미는 시계의 정한 초에 끝난다."""

    def __init__(self, *, empty_at: float, read_at: float, said: bytes) -> None:
        self.clock = Clock()
        self.empty_at, self.read_at = self.clock.now + empty_at, self.clock.now + read_at
        self.calls: list[str] = []
        self.proc = self
        self.child = winhop._Child.__new__(winhop._Child)
        self.child._tree, self.child._reader, self.child._said = self, self, said

    # 프로세스와 트리
    def wait(self) -> int:
        return 7

    def terminate(self) -> None:
        self.calls.append("terminate")

    def wait_empty(self, seconds: float) -> bool:
        assert self.calls == ["terminate"], "끝내라고 하기 전에 비기를 기다렸다"
        return self._until(self.empty_at, seconds)

    def __enter__(self) -> Ending:
        return self

    def __exit__(self, *exc: object) -> None:
        self.calls.append("close")

    # 파이프를 읽는 스레드
    def join(self, seconds: float) -> None:
        assert self.calls == ["terminate", "close"]
        self._until(self.read_at, seconds)

    def is_alive(self) -> bool:
        return self.clock.now < self.read_at

    def _until(self, at: float, seconds: float) -> bool:
        self.clock.now = max(self.clock.now, min(at, self.clock.now + seconds))
        return self.clock.now >= at


@pytest.mark.parametrize(
    ("empty_at", "read_at", "said", "result"),
    [
        (0, 0, order("2"), order("2")),
        (4, 8, order("2"), order("2")),
        (60, 0, order("2"), None),  # 앞 자식의 프로세스가 남았다
        (0, 60, order("2"), None),  # 파이프를 끝까지 못 읽었다
        (0, 0, b"", b""),
        (60, 0, b"", b""),  # 이어 띄울 것이 없으면 남은 것은 종료 코드를 바꾸지 않는다
    ],
    ids=["order", "slow", "not-empty", "still-writing", "nothing", "nothing-not-empty"],
)
def test_nw92_the_next_child_waits_for_the_end_of_the_last(empty_at, read_at, said, result):
    ending = Ending(empty_at=empty_at, read_at=read_at, said=said)
    assert ending.child.finish() == (7, result)


@pytest.mark.parametrize(
    ("said", "why"),
    [
        (None, "could not see the last process of rcm end and read what it asked for"),
        (order("2")[:20], "the last process of rcm ended before it said what to start"),
        (order("2", v=2), "the installed rcm does not understand the running version"),
    ],
)
def test_the_front_says_only_what_it_knows(front, capsys, said, why):
    front.story = [(0, said)]
    assert front.execve("1") == 1
    assert capsys.readouterr().err == f"rcm: cannot restart: {why}\n"


def test_a_child_that_died_while_writing_keeps_its_code(front):
    front.story = [(9, order("2")[:20])]
    assert front.execve("1") == 9


def test_a_first_child_that_cannot_start_leaves_the_installed_version_running(front):
    handlers = [signal.getsignal(n) for n in winhop._console_signals()]
    front.story = [FileNotFoundError(2, "no python")]
    with pytest.raises(FileNotFoundError):
        winhop.execve("python", ["python"], {})
    assert [signal.getsignal(n) for n in winhop._console_signals()] == handlers


def test_a_later_child_that_cannot_start_ends_the_front(front, capsys):
    """설치본은 이때도 워커로 이어지지 않는다. 지킴이가 다시 띄운다."""
    front.story = [(0, order("2")), PermissionError(13, "refused")]
    assert front.execve("1") == 1
    assert capsys.readouterr().err == "rcm: cannot restart: refused\n"


def test_nw94_the_front_ignores_ctrl_c_and_ctrl_break(front):
    front.story = [(5, b"")]
    assert front.execve("worker") == 5
    assert {signal.getsignal(n) for n in winhop._console_signals()} == {signal.SIG_IGN}


def become_child(monkeypatch, handle: str = "640") -> list:
    """앞단이 띄운 프로세스가 된다. 핸들 성질을 바꾼 기록을 돌려준다."""
    inherit: list = []
    monkeypatch.setenv(winhop.ENV_HANDLE, handle)
    monkeypatch.setattr(
        os, "set_handle_inheritable", lambda *args: inherit.append(args), raising=False
    )
    winhop.adopt()
    return inherit


def test_nw103_the_child_keeps_the_pipe_to_itself(hop):
    assert winhop.is_child() is False
    assert become_child(hop) == [(640, False)]
    assert winhop.ENV_HANDLE not in os.environ
    assert winhop.is_child() is True


def test_a_process_nobody_started_is_not_a_child(hop):
    winhop.adopt()
    assert winhop.is_child() is False


def test_the_child_hands_over_and_ends(front, hop):
    become_child(hop)
    wrote: list = []
    hop.setattr(winhop, "_write", lambda handle, data: wrote.append((handle, data)))
    assert front.execve("-c", "code", "worker", TOKEN="t", BAD="\udc80") == 0
    ((handle, data),) = wrote
    assert handle == 640 and front.started == []
    assert json.loads(data) == {
        "v": 1,
        "argv": ["python", "-c", "code", "worker"],
        "env": {"TOKEN": "t", "BAD": "\udc80"},
    }
    assert winhop._read_order(data) == (
        ["python", "-c", "code", "worker"],
        {"TOKEN": "t", "BAD": "\udc80"},
    )


def test_nw137_a_child_that_cannot_write_gets_an_os_error(front, hop):
    become_child(hop)

    def broken(handle, data):
        raise BrokenPipeError(32, "gone")

    hop.setattr(winhop, "_write", broken)
    for _ in range(2):  # 다시 불러도 닫힌 핸들 번호에 쓰지 않는다
        with pytest.raises(OSError):
            winhop.execve("python", ["python"], {})
    assert front.started == []


def test_a_child_with_an_unusable_pipe_does_not_become_a_front(front, hop):
    """그러면 프로세스가 갈아탈 때마다 하나씩 는다."""
    become_child(hop, "not a number")
    assert winhop.is_child() is True and winhop.ENV_HANDLE not in os.environ
    with pytest.raises(OSError):
        winhop.execve("python", ["python"], {})
    assert front.started == []


# ── 워커의 앞단 ───────────────────────────────────────────────────────────────


def start_worker(folder: Path, argv: list[str], **kw) -> None:
    """`rcm worker` 의 시작 순서: 앞단이 되어 보고, 아니면 데이터 폴더를 연다."""
    follow.become_worker_front(argv, **{"setting": FOLLOW, "environ": {}, **kw})
    folder.mkdir()


def test_nw91_the_front_of_a_worker_starts_one_child_and_opens_nothing(front, tmp_path):
    front.story = [(0, b"")]
    environ = {"RCM_WORKER_TOKEN": "t", "RCM_FOLLOWED": "1", "RCM_FOLLOWED_PATH": "x"}
    with pytest.raises(Left) as left:
        start_worker(tmp_path / "data", ["worker", "--config", "w.toml"], environ=environ)
    assert left.value.code == 0
    argv = [sys.executable, "-P", "-c", follow.RESTART, "worker", "--config", "w.toml"]
    # 다시 실행한 시각을 남기지 않는다. 남기면 처음 300 초 동안 서버를 따라가지 않는다
    assert front.started == [(argv, {"RCM_WORKER_TOKEN": "t"})]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("why", ["child", "installed", "posix", "booted", "no python"])
def test_a_worker_without_a_front_does_its_own_work(front, hop, tmp_path, why):
    setting = FOLLOW
    if why == "child":
        become_child(hop)
    elif why == "installed":
        setting = follow.Setting(follow.MODE_INSTALLED, None, "flag")
    elif why == "posix":
        hop.setattr(winapi, "IS_WINDOWS", False)
    elif why == "booted":
        hop.setattr(remote_ci_monitor, "_follow_boot", {"loaded": True}, raising=False)
    else:
        hop.setattr(sys, "executable", "")
    start_worker(tmp_path / "data", ["worker"], setting=setting)
    assert front.started == [] and (tmp_path / "data").is_dir()


IMPORT_PROBE = """
import ctypes, ctypes.wintypes, sys  # 이들이 스스로 여는 것은 세지 않는다
opened = []
sys.addaudithook(lambda event, args: opened.append(args) if event == "ctypes.dlopen" else None)
import remote_ci_monitor.follow
import remote_ci_monitor.winhop
print("opened", len(opened))
"""


def test_importing_the_modules_opens_no_dll():
    done = subprocess.run(
        [sys.executable, "-c", IMPORT_PROBE], env=child_env(), capture_output=True, text=True
    )
    assert done.stdout.strip() == "opened 0", done.stderr


def test_the_function_that_restarts_is_the_one_of_this_system(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    assert follow.reexec() is winhop.execve
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert follow.reexec() is os.execve


# ── 앞단과 자식: 진짜 프로세스 ─────────────────────────────────────────────────

#: 설치본을 대신하는 프로그램. `cli` 가 열리기 전이라 `winhop` 만 부른다
INSTALLED_PROGRAM = """
import os, sys
from remote_ci_monitor import winhop
winhop.adopt()
print("front", os.getpid(), flush=True)
winhop.execve(sys.executable, [sys.executable, *sys.argv[1:]], dict(os.environ))
print("the installed version went on", flush=True)
"""

#: 네 번째까지 갈아타고 접근 위반 코드로 끝나는 워커. 저마다 도는 동안 잠금을 쥔다
HOPPER = """
import os, sys
from remote_ci_monitor import winfiles, winhop
winhop.adopt()
turn = int(sys.argv[1])
lock = winfiles.try_lock("running.lock")
said = {"pid": os.getpid(), "turn": turn, "alone": lock is not None}
said["big"] = len(os.environ.get("BIG", "")), os.environ.get("ODD", "").encode("utf-8").hex()
said["env"] = winhop.ENV_HANDLE in os.environ
print(said, flush=True)
if turn < 4:
    env = {**os.environ, "BIG": "x" * 20000, "ODD": "\\uac00 \\u2014"}
    winhop.execve(sys.executable, [sys.executable, sys.argv[0], str(turn + 1)], env)
os._exit(3221225477 - 2**32)
"""

#: 잡을 하나 돌리고 stdin 이 닫힐 때까지 도는 워커. 잡은 물려받을 수 있는 핸들을 다 물려받는다
WORKER = """
import os, subprocess, sys, time
from remote_ci_monitor import winhop, winproc
handle = os.environ[winhop.ENV_HANDLE]
winhop.adopt()
JOB = '''
import msvcrt, os, sys, time
handle = int(sys.argv[1])
if handle not in [msvcrt.get_osfhandle(fd) for fd in range(3)]:  # 번호는 겹칠 수 있다
    try:
        os.write(msvcrt.open_osfhandle(handle, 1), b"evil")
    except OSError:
        pass
print(os.getpid(), int("RCM_HOP_HANDLE" in os.environ), flush=True)
time.sleep(60)
'''
job = winproc.spawn(
    [sys.executable, "-c", JOB, handle], stdout=subprocess.PIPE, text=True, close_fds=False
)
print("worker", os.getpid(), job.proc.stdout.readline().strip(), flush=True)
sys.stdin.read()
job.terminate()
os._exit(7)
"""


@pytest.fixture
def program(tmp_path):
    """설치본을 띄우는 함수. 시험이 끝나면 띄운 것을 끝낸다 — 자식은 앞단과 함께 끝난다."""
    made: list[subprocess.Popen] = []

    def start(source: str, *args: str) -> subprocess.Popen:
        (tmp_path / "installed.py").write_text(INSTALLED_PROGRAM, encoding="utf-8")
        (tmp_path / "child.py").write_text(source, encoding="utf-8")
        argv = [sys.executable, "installed.py", "child.py", *args]
        made.append(
            subprocess.Popen(
                argv,
                cwd=tmp_path,
                env=child_env(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
                errors="replace",
            )
        )
        return made[-1]

    yield start
    for proc in made:
        proc.kill()
        proc.wait(timeout=30)
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            pipe.close()


@windows_only
def test_nw92_a_real_worker_changes_version_three_times(program):
    proc = program(HOPPER, "1")
    out, _ = proc.communicate(timeout=60)
    assert proc.returncode == 3221225477
    first, *turns = out.splitlines()
    assert first.startswith("front ")
    said = [ast.literal_eval(line) for line in turns]
    assert [s["turn"] for s in said] == [1, 2, 3, 4]
    assert all(s["alone"] for s in said), "자식이 한순간에 둘이었다"
    assert not any(s["env"] for s in said)
    assert len({s["pid"] for s in said}) == 4
    odd = "가 —".encode().hex()
    assert [s["big"] for s in said] == [(0, "")] + [(20000, odd)] * 3


@windows_only
def test_nw93_a_killed_front_takes_the_worker_and_its_job_with_it(program):
    proc = program(WORKER)
    front = int(proc.stdout.readline().split()[1])
    _, worker, job, _ = proc.stdout.readline().split()
    pids = [int(worker), int(job)]
    handles = [winapi.open_process(pid) for pid in (front, *pids)]
    try:
        assert not any(winapi.process_ended(h) for h in handles)
        os.kill(front, signal.SIGTERM)  # Windows 에서는 바로 끝내기다
        assert wait_until(lambda: all(winapi.process_ended(h) for h in handles), 5.0)
    finally:
        for handle in handles:
            winapi.close_handle(handle)


@windows_only
def test_nw103_a_real_job_has_neither_the_variable_nor_the_pipe(program):
    proc = program(WORKER)
    proc.stdout.readline()
    *_, in_env = proc.stdout.readline().split()
    proc.stdin.close()
    assert in_env == "0"
    # 잡이 앞단의 파이프에 썼다면 앞단은 그 글을 몰라서 설명 한 줄을 낸다
    assert proc.wait(timeout=30) == 7
    assert proc.stderr.read() == ""


#: 자기 숨은 콘솔에서 앞단을 띄우고 콘솔 전체에 신호를 보내는 프로그램. pytest 의 콘솔에는 아무것도
#: 보내지 않는다. Ctrl-C 를 무시하는 성질은 물려받으므로 먼저 끈다
CONSOLE = """
import ctypes, signal, subprocess, sys
signal.signal(signal.SIGINT, signal.SIG_IGN)
signal.signal(signal.SIGBREAK, signal.SIG_IGN)
kernel32 = ctypes.WinDLL("kernel32")
assert kernel32.SetConsoleCtrlHandler(None, False)
front = subprocess.Popen(
    [sys.executable, "installed.py", "child.py"], stdout=subprocess.PIPE, text=True
)
front.stdout.readline()
assert front.stdout.readline().strip() == "ready"
assert kernel32.GenerateConsoleCtrlEvent(int(sys.argv[1]), 0)
print("code", front.wait(timeout=30), front.stdout.read().split(), flush=True)
"""

#: Ctrl-C 는 3, Ctrl-Break 는 5 로 끝나는 프로그램. 처리기를 건 뒤에 `ready` 를 찍는다
LISTENER = """
import os, signal, time
from remote_ci_monitor import winhop
winhop.adopt()
signal.signal(signal.SIGINT, lambda *a: os._exit(3))
signal.signal(signal.SIGBREAK, lambda *a: os._exit(5))
print("ready", flush=True)
for _ in range(600):
    time.sleep(0.1)
"""


@windows_only
@pytest.mark.parametrize(("event", "code"), [(1, 5), (0, 3)], ids=["ctrl-break", "ctrl-c"])
def test_nw94_the_front_outlives_a_signal_to_the_whole_console(tmp_path, event, code):
    (tmp_path / "installed.py").write_text(INSTALLED_PROGRAM, encoding="utf-8")
    (tmp_path / "child.py").write_text(LISTENER, encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-c", CONSOLE, str(event)],
        cwd=tmp_path,
        env=child_env(),
        creationflags=winapi.CREATE_NO_WINDOW,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.stdout.split() == ["code", str(code), "[]"], done.stderr


@windows_only
def test_nw137_a_real_pipe_nobody_reads_is_an_os_error(hop):
    import msvcrt

    reading, writing = os.pipe()
    handle = own_handle(msvcrt.get_osfhandle(writing))
    os.close(reading)
    os.close(writing)
    hop.setenv(winhop.ENV_HANDLE, str(handle))
    winhop.adopt()
    with pytest.raises(OSError):
        winhop.execve("python", ["python"], {"BIG": "x" * 100_000})


def own_handle(handle: int) -> int:
    """fd 와 따로 사는 핸들. 자식은 fd 없이 번호만 물려받는다."""
    import _winapi

    me = _winapi.GetCurrentProcess()
    return _winapi.DuplicateHandle(me, handle, me, 0, False, _winapi.DUPLICATE_SAME_ACCESS)


@windows_only
def test_a_real_followed_version_is_started_through_the_front(machine, serve, tmp_path):
    """받기부터 종료 코드까지: 설치본이 받아서 BOOT 로 띄우고 자식의 코드로 끝난다."""
    srv = serve(NEW, small_wheel(NEW, cli=HOLD_CLI.replace("return 0", "return 42")))
    program = f"""
import sys
from remote_ci_monitor import follow
follow.maybe_follow(
    sys.argv[1:], setting=follow.Setting("follow", None, "default"), server={srv.url!r},
    token=None, discovered=False, fresh=True,
)
print("the installed version went on")
"""
    with subprocess.Popen(
        [sys.executable, "-c", program, "jobs"],
        env=child_env(**machine.environ),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    ) as proc:
        assert proc.stdout.readline().split() == ["cached", NEW]
        (entry,) = follow.scan_cache(machine.root)
        with pytest.raises(OSError):
            os.rename(entry.path, entry.path.with_name("moved"))  # 열린 `.lock` 이 막는다
        out, err = proc.communicate(timeout=60)
    assert (proc.returncode, out) == (42, "")
    assert err.startswith(f"rcm: following server v{NEW}") and err.count("\n") == 1


# ── 진짜 `cli` 로 ────────────────────────────────────────────────────────────

#: 시작하면 제 번호의 파일에 한 줄을 적고 `go.<번호>` 가 생길 때까지 도는 잡
HOLD_JOB = """
import os, pathlib, time
marks, job = pathlib.Path({marks!r}), os.environ["RCM_JOB_ID"]
with open(marks / ("ran." + job), "a") as f:
    f.write(str(os.getpid()) + chr(10))
while not (marks / ("go." + job)).exists():
    time.sleep(0.05)
"""


class Coordinator:
    """이 프로세스 안의 진짜 서버. 버전을 바꾸면 그 버전의 wheel 을 준다. 받은 요청의 경로가 `paths`
    에 온 순서대로 남는다."""

    def __init__(self, tmp: Path) -> None:
        self.srv = make_server(tmp, worker_claim_wait_seconds=1, worker_heartbeat_seconds=1)
        self.url = f"http://127.0.0.1:{self.srv.port}"
        self.marks = tmp / "marks"
        self.marks.mkdir()
        self.data = tmp / "worker-data"
        hold = {
            "name": "hold",
            "argv": [sys.executable, "-c", HOLD_JOB.format(marks=str(self.marks))],
            "pool": "linux",
            "timeout_seconds": 120,
        }
        self.srv.cfg.presets = (*self.srv.cfg.presets, parse_preset(hold))
        self.paths: list[str] = []
        paths, base = self.paths, self.srv.httpd.RequestHandlerClass

        def parse_request(handler) -> bool:
            ok = base.parse_request(handler)
            paths.append(handler.path)
            return ok

        self.srv.httpd.RequestHandlerClass = type(
            "Counting", (base,), {"parse_request": parse_request}
        )

    def become(self, version: str) -> None:
        wheel, app = fake_wheel(version), self.srv.app
        app.version, app._wheel = version, (wheel, sha(wheel))
        app._wheel_error, app._wheel_done = None, True

    def count(self, path: str) -> int:
        return sum(p.startswith(path) for p in self.paths)

    def hold(self) -> int:
        return self.srv.queued_job(preset="hold")

    def state(self, job: int) -> str:
        return self.srv.store.get_job(job).state

    def started(self, job: int) -> bool:
        return (self.marks / f"ran.{job}").exists()

    def release(self, job: int) -> None:
        (self.marks / f"go.{job}").touch()

    def registered(self) -> str | None:
        row = self.srv.store.get_worker(NAME)
        return row.version if row else None

    def argv(self) -> list[str]:
        return ["worker", "--server", self.url, "--pool", "linux", "--data", str(self.data)]


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    """Windows 는 `HOME` 이 아니라 `USERPROFILE` 을 본다. 셸의 `RCM_*` 는 보이지 않는다."""
    folder = tmp_path / "home"
    folder.mkdir()
    for name in [n for n in os.environ if n.startswith("RCM_")]:
        monkeypatch.delenv(name)
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(follow, "install_kind", lambda: "wheel")
    monkeypatch.chdir(folder)
    return folder


@pytest.fixture
def no_work(monkeypatch) -> list[str]:
    """워커 일은 하지 않고 시작한 것만 적는다."""
    ran: list[str] = []
    monkeypatch.setattr(RemoteWorker, "run", lambda self: ran.append("worker") or 0)
    monkeypatch.setattr(rcm_cli, "_worker_check", lambda *a, **k: ran.append("check") or 0)
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    return ran


@pytest.fixture
def coordinator(tmp_path, home, monkeypatch):
    if (
        sys.platform != "win32"
    ):  # 흉내 낸 Windows 안의 진짜 서버 — 다른 OS 의 소켓에는 그 옵션이 없다
        monkeypatch.setattr(winapi, "exclusive_bind", lambda sock: None)
    made = Coordinator(tmp_path)
    monkeypatch.setenv("RCM_WORKER_TOKEN", made.srv.tokens[NAME])
    yield made
    for job in range(1, 10):
        made.release(job)
    made.srv.close()


def test_nw91_rcm_worker_becomes_the_front_before_it_asks_or_opens_anything(
    front, coordinator, no_work, monkeypatch
):
    front.story = [(7, b"")]
    monkeypatch.setattr(sys, "argv", ["rcm", *coordinator.argv()])
    with pytest.raises(Left) as left:
        rcm_cli.main()
    assert left.value.code == 7
    ((argv, env),) = front.started
    assert argv == [sys.executable, "-P", "-c", follow.RESTART, *coordinator.argv()]
    assert follow.ENV_WORKER_RESTARTED_AT not in env
    assert coordinator.paths == [] and not coordinator.data.exists()


@pytest.mark.parametrize(
    ("extra", "work"), [("--check", "check"), ("--no-follow", "worker")], ids=["check", "no-follow"]
)
def test_a_worker_that_does_not_follow_has_no_front(
    front, coordinator, no_work, monkeypatch, extra, work
):
    monkeypatch.setattr(sys, "argv", ["rcm", *coordinator.argv(), extra])
    assert rcm_cli.main() == 0
    assert no_work == [work] and front.started == []


def test_a_worker_whose_front_cannot_start_a_child_ends_with_1(
    front, coordinator, no_work, monkeypatch, capsys
):
    front.story = [PermissionError(13, "refused")]
    monkeypatch.setattr(sys, "argv", ["rcm", *coordinator.argv()])
    assert rcm_cli.main() == 1
    assert capsys.readouterr().err == "rcm: cannot start the worker: refused\n"
    assert no_work == [] and not coordinator.data.exists()


def test_the_warning_about_the_setting_is_said_once(
    front, coordinator, no_work, monkeypatch, capsys
):
    """앞단은 설정을 보기만 한다. 경고는 워커 일을 하는 프로세스가 한 번 낸다."""
    monkeypatch.setenv("RCM_CLIENT_VERSION", "wrong")
    monkeypatch.setattr(sys, "argv", ["rcm", *coordinator.argv(), "--no-follow"])
    assert rcm_cli.main() == 0
    assert no_work == ["worker"] and front.started == []
    assert capsys.readouterr().err.count("wrong") == 1


def test_nw103_rcm_takes_the_pipe_before_anything_else(hop, monkeypatch):
    seen = []
    hop.setenv(winhop.ENV_HANDLE, "640")
    hop.setattr(os, "set_handle_inheritable", lambda *a: None, raising=False)
    monkeypatch.setattr(rcm_cli, "_main", lambda *a, **k: seen.append(winhop.is_child()) or 0)
    rcm_cli.main(["version"])  # 다른 프로그램 안에서 부른 것은 앞단의 자식이 아니다
    rcm_cli.main()
    assert seen == [False, True] and winhop.ENV_HANDLE not in os.environ


@pytest.mark.parametrize("name", ["nt", "posix"])
def test_check_says_that_windows_follows_too(home, monkeypatch, name):
    monkeypatch.setattr(follow, "_os_name", lambda: name)
    row = rcm_cli._worker_version_row({"version": NEW})
    assert row[1] is None and row[2].endswith("registering follows the server version")


class Execed(BaseException):
    """`execve` 자리. 진짜처럼 돌아오지 않는다."""


def test_nw95_a_windows_worker_finishes_its_job_before_it_changes_version(
    coordinator, monkeypatch, capsys
):
    """도는 중에 서버의 버전이 바뀐다: 새 잡을 안 받고, 잡을 보고한 뒤에만 갈아탄다."""
    monkeypatch.setattr(follow, "_os_name", lambda: "nt")
    monkeypatch.setattr(winhop, "_child", True)  # 워커 일을 하는 것은 앞단의 자식이다
    workers: list[RemoteWorker] = []
    real = RemoteWorker.__init__

    def init(self, *args, **kwargs) -> None:
        real(self, *args, **kwargs)
        workers.append(self)

    monkeypatch.setattr(RemoteWorker, "__init__", init)
    c, at_exec, failed = coordinator, [], []
    job = c.hold()

    def execve(exe, argv, env) -> None:
        at_exec.append((argv, env, c.state(job), c.state(other[0])))
        raise Execed

    other: list[int] = []

    def story() -> None:
        try:
            assert wait_until(lambda: c.started(job)), "the job did not start"
            c.become(NEW)
            # 잡이 없는 레인이 기다리기 시작했다 — 이 뒤로 claim 은 없어야 한다
            assert wait_until(lambda: workers[0]._idle_lanes), "the worker did not drain"
            other.append(c.hold())
            claims, beats = c.count("/worker/claim"), c.count("/worker/heartbeat")
            assert wait_until(lambda: c.count("/worker/heartbeat") >= beats + 2)
            assert (c.count("/worker/claim"), c.state(other[0])) == (claims, "queued")
            assert at_exec == []
        except BaseException as e:
            failed.append(e)
            other.append(job)
            workers[0].stop()
        finally:
            c.release(job)

    before = {n: signal.getsignal(n) for n in (*winhop._console_signals(), signal.SIGTERM)}
    monkeypatch.setattr(sys, "argv", ["rcm", *c.argv(), "--lanes", "2"])
    thread = threading.Thread(target=story, daemon=True)
    thread.start()
    try:
        with pytest.raises(Execed):
            rcm_cli._main(None, follow_enabled=True, execve=execve)
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
        thread.join(60)
        assert failed == [], capsys.readouterr().err
    ((argv, env, done, waiting),) = at_exec
    assert (done, waiting) == ("succeeded", "queued")
    assert argv[3] == follow.RESTART and follow.ENV_WORKER_RESTARTED_AT in env


RCM = (sys.executable, "-m", "remote_ci_monitor.cli")


def followed_env(home: Path, **extra: str) -> dict[str, str]:
    """시험 venv 는 editable 이라 따라가라고 말해 준다."""
    cache = {"XDG_CACHE_HOME": str(home / "cache"), "XDG_CONFIG_HOME": str(home / "config")}
    return child_env(**{"RCM_CLIENT_VERSION": "follow", "PYTHONUNBUFFERED": "1", **cache, **extra})


@windows_only
@pytest.mark.parametrize("version", [INSTALLED, NEW])
def test_a_real_client_ends_the_same_way_when_it_followed(tmp_path, home, coordinator, version):
    coordinator.become(version)
    tokens = coordinator.srv.tokens
    env = followed_env(home, RCM_SERVER=coordinator.url, RCM_TOKEN=tokens["alice"])
    got = []
    for args in (["version", "--json"], ["jobs", "--json"], ["logs", "987654"], ["nonsense"]):
        done = subprocess.run([*RCM, *args], env=env, capture_output=True, timeout=60)
        assert b"Traceback" not in done.stderr, done.stderr
        got.append((done.returncode, done.stderr.decode("utf-8").count("following server v")))
    codes, said = zip(*got, strict=True)
    assert codes == (0, 0, 2, 2)
    # `version` 은 따라가지 않고, 다음 명령이 받고, 그다음은 말없이 캐시를 쓴다
    assert said == ((0, 1, 0, 0) if version == NEW else (0, 0, 0, 0))


@windows_only
def test_a_real_worker_follows_up_and_back_down_without_losing_the_job(tmp_path, home, coordinator):
    """앞단은 그대로이고 일하는 프로세스는 늘 하나다. 잡은 한 번만 돌고 남는 프로세스가 없다."""
    c, log = coordinator, tmp_path / "worker.log"
    c.become(NEW)
    python = getattr(sys, "_base_executable", sys.executable)  # 핸들이 곧 앞단이다(M1b)
    with open(log, "wb") as out:
        front = subprocess.Popen(
            [python, *RCM[1:], *c.argv()],
            env=followed_env(home, __PYVENV_LAUNCHER__=sys.executable),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=out,
            creationflags=winapi.CREATE_NO_WINDOW,
        )

    def text() -> str:
        return log.read_text(encoding="utf-8", errors="replace")

    handles = []
    try:
        assert wait_until(lambda: c.registered() == NEW, 60), text()
        job = c.hold()
        assert wait_until(lambda: c.started(job)), text()
        handles.append(winapi.open_process(int((c.marks / f"ran.{job}").read_text())))
        c.become(INSTALLED)
        assert wait_until(lambda: "draining: no new claims" in text()), text()
        assert c.state(job) == "running"
        c.release(job)
        assert wait_until(lambda: c.registered() == INSTALLED, 60), text()
        assert c.state(job) == "succeeded" and front.poll() is None
        assert winapi.process_ended(handles[0])
        after = c.hold()
        assert wait_until(lambda: c.started(after)), text()
        handles.append(winapi.open_process(int((c.marks / f"ran.{after}").read_text())))
        assert [len((c.marks / f"ran.{n}").read_text().split()) for n in (job, after)] == [1, 1]
        assert c.count("/client/") == 1 and c.count("/worker/register") == 2, c.paths
        assert [w.name for w in c.srv.store.list_workers()] == [NAME]
    finally:
        front.kill()
        front.wait(30)
        ended = wait_until(lambda: all(winapi.process_ended(h) for h in handles), 10.0)
        for handle in handles:
            winapi.close_handle(handle)
    assert ended, "a process of a job outlived the front"
    assert "Traceback" not in text()
