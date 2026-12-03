"""서버 버전 따라가기의 Windows 가지 (`follow.py`, `docs/m5y-workplan.md` §4.11).

`windows_only` 가 없는 시험은 어느 OS 에서나 돈다. `winapi.IS_WINDOWS` 를 바꿔 Windows 가지를 타고,
Windows 가 아니면 접근 목록을 다루는 함수에 가짜를 넣는다. `windows_only` 가 붙은 시험은 진짜
Windows 에서 자기가 띄운 프로세스와 `tmp_path` 만 건드린다.

서버는 `FakeServer` 이고 wheel 은 여기서 만든 파일 네댓 개짜리다.
"""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

import remote_ci_monitor
from follow_helpers import INSTALLED, NEW, OLD, FakeServer, T, entries, leftovers
from remote_ci_monitor import follow, winapi, winfiles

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
        ["icacls", str(tmp_path), "/grant", "*S-1-5-32-545:(OI)(CI)M"],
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
