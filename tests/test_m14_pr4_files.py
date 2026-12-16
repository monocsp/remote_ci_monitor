"""M14 PR4 — 서버가 파일을 바꾸고 지우고 만드는 자리의 Windows 갈래 (`docs/m14-workplan.md` §4.1,
F14 · F17 · F18 · F20 · F21, 결정 714 · 715 · 726). WM18 · WM19 · WM21 · WM22 · WM23 · WM24.

`pc` 는 `winapi.IS_WINDOWS` 를 켜고 `winfiles` 의 진짜 Windows API 부름(`make_private_folder` ·
`create_private` · `private_problem` · `owned_by_me` · `replace_problem`)을 가짜로 바꾼다.
어느 OS 에서나 돈다. 시간은 `fsops.CLOCK` · `fsops.SLEEP` 로 민다(진짜 sleep 없음).
`windows_only` 가 붙은 시험은 진짜 핸들 · 접근 목록을 쓴다. 건드리는 것은 `tmp_path` 뿐이다.
"""

from __future__ import annotations

import errno
import io
import os
import subprocess
import sys
import tarfile
import threading
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import fsops, janitor, winapi, winfiles
from remote_ci_monitor import store as store_mod
from remote_ci_monitor import tree_cache as tc
from remote_ci_monitor.config import ConfigError
from remote_ci_monitor.store import DB_VERSION, Store, StoreError
from test_janitor import NOW, finished, make_janitor, touch_dirs
from test_tree_cache_m11 import FILES, FakeTreeClient, cache_for
from test_win_workspace import PlainTree
from test_worker import make_config

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
BINARY = getattr(os, "O_BINARY", 0)
DAY = timedelta(days=1)


def tree_of(workspace: Path) -> dict[str, bytes]:
    """파일 이름은 `/` 로 적는다 — Windows 의 역슬래시가 비교를 가르지 않게."""
    return {
        p.relative_to(workspace).as_posix(): p.read_bytes()
        for p in sorted(workspace.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


class Clock:
    """손으로 미는 시계 — `sleep` 이 시간을 보낸다."""

    def __init__(self) -> None:
        self.now = 500.0
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(fsops, "CLOCK", lambda: fake.now)
    monkeypatch.setattr(fsops, "SLEEP", fake.sleep)
    return fake


@pytest.fixture
def pc(monkeypatch, clock) -> SimpleNamespace:
    """Windows 로 보이는 PC. `folders` 는 접근 목록 판정을 정한다: 이름 → 까닭(없으면 비공개)."""
    seen = SimpleNamespace(problems={}, made=[], created=[])
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)

    def make_private_folder(path):
        seen.made.append(Path(path).name)
        os.mkdir(path)

    def create_private(path):
        seen.created.append(Path(path).name)
        return os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | BINARY, 0o600)

    def private_problem(target):
        return seen.problems.get(Path(target).name) if not isinstance(target, int) else None

    monkeypatch.setattr(winfiles, "make_private_folder", make_private_folder)
    monkeypatch.setattr(winfiles, "create_private", create_private)
    monkeypatch.setattr(winfiles, "private_problem", private_problem)
    monkeypatch.setattr(winfiles, "private_fix", lambda path: f'icacls "{path}" /inheritance:r')
    return seen


def busy(code: int = 32) -> PermissionError:
    """누가 쥐고 있다 — Windows 의 공유 위반."""
    error = PermissionError(errno.EACCES, "in use")
    error.winerror = code  # type: ignore[attr-defined]
    return error


# ── fsops: POSIX 는 그대로, Windows 는 다시 한다 ───────────────────────────────


def test_wm24_posix_fsops_are_the_plain_calls_and_never_retry(monkeypatch, tmp_path, clock):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(winfiles, "replace", lambda *a, **k: pytest.fail("winfiles"))
    monkeypatch.setattr(winfiles, "rename", lambda *a, **k: pytest.fail("winfiles"))
    monkeypatch.setattr(winfiles, "remove_tree", lambda *a, **k: pytest.fail("winfiles"))
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(os, "replace", lambda a, b: calls.append(("replace", str(a), str(b))))
    monkeypatch.setattr(os, "rename", lambda a, b: calls.append(("rename", str(a), str(b))))
    fsops.replace("a", "b")
    fsops.rename("c", "d")
    assert calls == [("replace", "a", "b"), ("rename", "c", "d")]
    folder = tmp_path / "f"
    folder.mkdir()
    (folder / "x").write_text("x")
    fsops.rmtree(folder)
    assert not folder.exists()
    with pytest.raises(FileNotFoundError):
        fsops.rmtree(folder)
    fsops.rmtree(folder, ignore_errors=True)
    with pytest.raises(FileNotFoundError):
        fsops.unlink(folder / "gone")
    fsops.unlink(folder / "gone", missing_ok=True)
    assert clock.slept == []


def test_wm19_replace_retries_a_busy_file_and_gives_up_after_two_seconds(monkeypatch, pc, clock):
    tries = {"n": 0}

    def flaky(src, dst):
        tries["n"] += 1
        if tries["n"] <= 3:
            raise busy()

    monkeypatch.setattr(os, "replace", flaky)
    fsops.replace("a", "b")
    assert tries["n"] == 4 and clock.slept == [winfiles.RETRY_STEP_SECONDS] * 3

    def stuck(src, dst):
        raise busy(5)

    monkeypatch.setattr(os, "replace", stuck)
    monkeypatch.setattr(os.path, "isdir", lambda p: False)
    clock.slept.clear()
    with pytest.raises(PermissionError):
        fsops.replace("a", "b")
    assert 2.0 <= sum(clock.slept) <= 2.1


def test_wm18_unlink_retries_a_busy_file_and_gives_up_after_two_seconds(monkeypatch, pc, clock):
    victim = Path("victim")
    tries = {"n": 0}

    def flaky(self, missing_ok=False):
        tries["n"] += 1
        if tries["n"] <= 2:
            raise busy()

    monkeypatch.setattr(Path, "unlink", flaky)
    fsops.unlink(victim)
    assert tries["n"] == 3 and len(clock.slept) == 2

    def stuck(self, missing_ok=False):
        raise busy(5)

    monkeypatch.setattr(Path, "unlink", stuck)
    clock.slept.clear()
    with pytest.raises(PermissionError):
        fsops.unlink(victim)
    assert 2.0 <= sum(clock.slept) <= 2.1


def test_s1_unlink_of_a_folder_fails_at_once_without_waiting(monkeypatch, tmp_path, pc, clock):
    # Windows 는 폴더에 unlink 를 하면 WinError 5 로 막는다 — 누가 쥔 것이 아니라 폴더라서 막힌
    # 것이니 2 초를 기다려 봐야 소용없다(옛 호출과 같이 바로 실패한다)
    folder = tmp_path / "a-folder"
    folder.mkdir()
    tries = {"n": 0}

    def refuse(self, missing_ok=False):
        tries["n"] += 1
        raise busy(5)

    monkeypatch.setattr(Path, "unlink", refuse)
    with pytest.raises(PermissionError):
        fsops.unlink(folder)
    assert tries["n"] == 1 and clock.slept == []


def test_wm18_rmtree_that_stays_busy_raises_unless_the_caller_ignores_errors(
    monkeypatch, tmp_path, pc, clock
):
    folder = tmp_path / "held"
    folder.mkdir()
    monkeypatch.setattr(winfiles, "remove_tree", lambda path, **k: False)
    with pytest.raises(PermissionError):
        fsops.rmtree(folder)
    fsops.rmtree(folder, ignore_errors=True)  # 다음 청소가 지운다
    assert folder.exists()


# ── WM18 janitor ─────────────────────────────────────────────────────────────


@pytest.fixture
def env(tmp_path):
    cfg = make_config(tmp_path, retention_days_success=1, retention_days_failure=2)
    store = Store(cfg.data_dir / "rcm.sqlite3")
    yield store, cfg
    store.close()


def test_wm18_a_workspace_a_job_still_holds_is_removed_by_the_retry_and_the_server_lives(
    env, pc, clock, monkeypatch
):
    store, cfg = env
    jid = finished(store, finished_at=NOW - 3 * DAY)
    job_dir, ws = touch_dirs(cfg, jid)
    real = winfiles.remove_tree
    held = {"on": True}

    def late_release(path, **kwargs):
        # 잡의 프로세스가 핸들을 쥐고 있는 동안은 못 지운다
        if held["on"] and Path(path).name == str(jid):
            return False
        return real(path, **kwargs)

    monkeypatch.setattr(winfiles, "remove_tree", late_release)
    jan, rec = make_janitor(store, cfg)
    assert jan.sweep_once(NOW) == 0  # 못 지웠다 — 서버는 죽지 않고 예약을 그대로 둔다
    assert store.get_job(jid).artifacts_purged_at is None and rec.errors
    assert job_dir.exists() or ws.exists()
    held["on"] = False  # 핸들을 놓았다
    assert jan.sweep_once(NOW + timedelta(hours=1)) == 1  # 다음 청소가 지운다
    assert not job_dir.exists() and not ws.exists()
    assert store.get_job(jid).artifacts_purged_at is not None


@windows_only
def test_wm18_a_real_handle_released_late_lets_the_workspace_go(env):
    store, cfg = env
    jid = finished(store, finished_at=NOW - 3 * DAY)
    job_dir, ws = touch_dirs(cfg, jid)
    held = open(ws / "x", "rb")  # 열린 파일이 있는 폴더는 Windows 가 지우지 못한다
    threading.Timer(0.6, held.close).start()
    jan, rec = make_janitor(store, cfg)
    assert jan.sweep_once(NOW) == 1, rec.errors
    assert not ws.exists() and not job_dir.exists()


def test_wm18_remove_under_root_keeps_its_contract_on_windows(pc, tmp_path):
    root = tmp_path / "root"
    inner = root / "a" / "b"
    inner.mkdir(parents=True)
    (inner / "f").write_text("f")
    assert janitor.remove_under_root(root / "a", root.resolve()) is True
    assert janitor.remove_under_root(root / "a", root.resolve()) is False
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(OSError, match="outside its root") as refused:
        janitor.remove_under_root(outside, root.resolve())
    assert refused.value.errno == errno.EXDEV and outside.exists()


# ── WM19 DB 백업 ─────────────────────────────────────────────────────────────


def new_store(tmp_path: Path) -> Store:
    return Store(tmp_path / "db" / "rcm.sqlite3")


def test_wm19_a_backup_another_process_holds_is_replaced_after_the_retry(
    monkeypatch, tmp_path, pc, clock
):
    store = new_store(tmp_path)
    try:
        final = store_mod.backup_path(store.path, DB_VERSION)
        real = os.replace
        tries = {"n": 0}

        def flaky(src, dst):
            tries["n"] += 1
            if tries["n"] <= 2:
                raise busy()
            return real(src, dst)

        monkeypatch.setattr(os, "replace", flaky)
        store._backup_before_migration(DB_VERSION)
        assert final.is_file() and tries["n"] == 3
        assert not final.with_name(final.name + ".tmp").exists()
    finally:
        store.close()


def test_wm19_a_backup_that_stays_held_leaves_the_old_one_and_the_database_untouched(
    monkeypatch, tmp_path, pc, clock
):
    store = new_store(tmp_path)
    try:
        final = store_mod.backup_path(store.path, DB_VERSION)
        final.parent.mkdir(parents=True, exist_ok=True)
        final.write_bytes(b"old backup")
        before = store.path.read_bytes()

        def stuck(src, dst):
            raise busy()

        monkeypatch.setattr(os, "replace", stuck)
        with pytest.raises(StoreError) as refused:
            store._backup_before_migration(DB_VERSION)
        line = str(refused.value)
        assert "migration backup failed" in line and "\n" not in line
        assert "the database was not changed" in line
        assert final.read_bytes() == b"old backup"  # 옛 백업은 그대로다
        assert store.path.read_bytes() == before  # 원본 DB 손상 0
        assert not final.with_name(final.name + ".tmp").exists()
    finally:
        store.close()


@windows_only
def test_wm19_a_real_backup_held_open_for_a_moment_is_replaced(tmp_path):
    store = new_store(tmp_path)
    try:
        final = store_mod.backup_path(store.path, DB_VERSION)
        final.parent.mkdir(parents=True, exist_ok=True)
        final.write_bytes(b"old backup")
        held = open(final, "rb")
        threading.Timer(0.5, held.close).start()
        store._backup_before_migration(DB_VERSION)
        assert final.read_bytes() != b"old backup"
    finally:
        store.close()


# ── F14 data_dir ─────────────────────────────────────────────────────────────


def test_f14_a_new_data_dir_is_made_private_and_an_open_one_only_gets_a_warning(pc, tmp_path):
    lines: list[str] = []
    data = tmp_path / "a" / "data"
    from remote_ci_monitor import server

    server.make_data_dir(data, lines.append)
    assert data.is_dir() and pc.made == ["data"] and lines == []
    pc.problems["data"] = "other accounts can open it or own it: S-1-1-0"
    server.make_data_dir(data, lines.append)
    assert len(lines) == 1 and "S-1-1-0" in lines[0] and "icacls" in lines[0]
    assert str(data) in lines[0] and data.is_dir()  # 거절하지 않는다


def test_f14_rcm_token_makes_a_missing_data_dir_private_on_windows(pc, monkeypatch, tmp_path):
    # 1 차 검토 (c): `rcm token` 이 먼저 만든 폴더는 `Store` 가 `mkdir -p` 로 만든 것이라 비공개가
    # 아니다 — `serve` 가 나중에 와도 이미 있는 폴더라 접근 목록을 고치지 않는다
    from remote_ci_monitor import cli

    for name in [n for n in os.environ if n.startswith("RCM_")]:
        monkeypatch.delenv(name)
    data = tmp_path / "new" / "data"
    config = tmp_path / "server.toml"
    config.write_text(
        "\n".join(["[server]", "port = 8791", f"data_dir = '{data}'", ""]), encoding="utf-8"
    )
    assert cli.main(["token", "--config", str(config), "add", "laptop"]) == 0
    assert data.is_dir() and pc.made == ["data"]
    assert (data / "rcm.sqlite3").is_file()


def test_f14_posix_data_dir_is_a_plain_mkdir(monkeypatch, tmp_path):
    from remote_ci_monitor import server

    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(winfiles, "make_private_folder", lambda p: pytest.fail("windows"))
    server.make_data_dir(tmp_path / "x" / "y", lambda line: pytest.fail(line))
    assert (tmp_path / "x" / "y").is_dir()


@windows_only
def test_f14_a_real_data_dir_is_private(tmp_path):
    from remote_ci_monitor import server

    data = tmp_path / "data"
    server.make_data_dir(data, lambda line: pytest.fail(line))
    assert winfiles.private_problem(data) is None


# ── WM21 · F18 tree_cache 의 비공개 폴더 ──────────────────────────────────────


def test_wm21_a_cache_folder_other_accounts_can_open_is_not_used_and_says_why(pc, tmp_path):
    client = FakeTreeClient(links=None)
    cache = cache_for(tmp_path)
    cache.root.mkdir(parents=True)
    pc.problems[cache.root.name] = "other accounts can open it or own it: S-1-5-32-545"
    with pytest.raises(tc.CacheFallback) as refused:
        cache.materialize(client, 7, tmp_path / "ws", cache.plan())
    reason = refused.value.reason
    assert "S-1-5-32-545" in reason and "\n" not in reason and "cache folder" in reason
    assert not any(p.is_file() for p in cache.root.rglob("*"))  # 쓰지 않았다
    assert "blobs" not in client.kinds()


def test_wm21_a_private_cache_folder_is_made_by_winfiles_and_works(pc, tmp_path):
    client = FakeTreeClient(links=None)
    cache = cache_for(tmp_path)
    cache.materialize(client, 7, tmp_path / "ws", cache.plan())
    assert tree_of(tmp_path / "ws") == FILES
    assert pc.made[0] == "tree-cache" and len(pc.made) >= 2  # 뿌리와 샤드 폴더
    assert len(pc.created) == len(client.by_sha)  # blob 의 `.part` 도 비공개로 만든다
    assert all(name.endswith(".part") for name in pc.created)


def test_wm21_a_cache_folder_that_is_a_junction_is_not_followed(pc, monkeypatch, tmp_path):
    cache = cache_for(tmp_path)
    cache.root.mkdir(parents=True)
    monkeypatch.setattr(winfiles, "is_reparse", lambda target: Path(target) == cache.root)
    with pytest.raises(tc.CacheFallback, match="link"):
        cache._private_dir(cache.root)


def test_wm21_posix_still_repairs_the_mode_and_never_asks_the_access_list(monkeypatch, tmp_path):
    if sys.platform == "win32":
        pytest.skip("POSIX mode bits")
    monkeypatch.setattr(winfiles, "private_problem", lambda t: pytest.fail("windows"))
    cache = cache_for(tmp_path)
    cache.root.mkdir(parents=True)
    cache.root.chmod(0o755)
    cache._private_dir(cache.root)
    assert cache.root.stat().st_mode & 0o777 == 0o700


@windows_only
def test_wm21_a_real_cache_folder_everyone_can_read_is_not_used(tmp_path):
    client = FakeTreeClient(links=None)
    cache = cache_for(tmp_path)
    cache.data_dir.mkdir(parents=True)
    winfiles.make_private_folder(cache.root)
    done = subprocess.run(
        ["icacls", str(cache.root), "/grant", "*S-1-1-0:(OI)(CI)R"], capture_output=True, timeout=30
    )
    assert done.returncode == 0, done.stdout
    with pytest.raises(tc.CacheFallback, match="S-1-1-0"):
        cache.materialize(client, 7, tmp_path / "ws", cache.plan())


@windows_only
def test_wm21_a_real_cache_builds_a_workspace_with_the_private_acl(tmp_path):
    client = FakeTreeClient(links=None)
    cache = cache_for(tmp_path)
    cache.materialize(client, 7, tmp_path / "ws", cache.plan())
    assert tree_of(tmp_path / "ws") == FILES
    assert winfiles.private_problem(cache.root) is None
    blobs = [p for p in cache.root.rglob("*") if p.is_file()]
    assert len(blobs) == len(client.by_sha)
    assert all(winfiles.private_problem(p) is None for p in blobs)


# ── WM22 심링크를 담은 스냅샷 ─────────────────────────────────────────────────


def test_wm22_a_snapshot_with_links_goes_through_the_whole_tar_and_the_reason_names_them(
    pc, tmp_path
):
    """Windows 의 링크는 파일용과 폴더용이 달라 캐시 길로 만들지 않는다. 되돌아가기 한 줄이 이유를
    말하고, 전체 tar 길(`extract_tree`)이 링크를 만들지 못하면 그 경로와 이유로 잡을 실패시킨다."""
    client = FakeTreeClient()  # 링크 하나(`latest`)를 담았다
    cache = cache_for(tmp_path)
    with pytest.raises(tc.CacheFallback) as refused:
        cache.materialize(client, 7, tmp_path / "ws", cache.plan())
    assert "symbolic link" in refused.value.reason
    assert not (tmp_path / "ws").exists()


@pytest.fixture
def windows_account(monkeypatch, tmp_path):
    """Windows 가지를 탄다(`test_win_workspace.windows` 와 같다). 긴 경로는 꺼진 것으로 둔다."""
    from remote_ci_monitor import gitops, winproc

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "long_paths_enabled", lambda: False)
    if sys.platform != "win32":
        monkeypatch.setattr(winfiles, "opened_inside", lambda fd, root: True)
        monkeypatch.setattr(winapi, "exclusive_bind", lambda sock: None)  # 진짜 서버가 뜨는 시험
        monkeypatch.setattr(winproc, "spawn", PlainTree)
        monkeypatch.setattr(gitops, "git_command", lambda env: "git", raising=False)


def test_wm22_a_job_whose_account_cannot_make_links_fails_naming_the_path(
    windows_account, monkeypatch, tmp_path
):
    """개발자 모드가 꺼진 계정의 진짜 모양: `os.symlink` 가 WinError 1314 로 실패한다. `tarfile` 은
    오류 없이 복사본을 만들므로(M5a) `extract_tree` 가 링크가 아님을 알아채야 한다. 서버의 로컬
    레인이 실제로 잡을 받아 풀게 하고 본다: 잡은 failed, 로그는 그 경로와 「symbolic link」 를
    말하고, 서버는 계속 답한다."""
    from test_server import Server

    def no_privilege(*args, **kwargs):
        raise OSError(1, "A required privilege is not held by the client", None, 1314)

    monkeypatch.setattr(os, "symlink", no_privilege)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        data = b"hello\n"
        member = tarfile.TarInfo("src/main.py")
        member.size = len(data)
        tf.addfile(member, io.BytesIO(data))
        link = tarfile.TarInfo("latest")
        link.type = tarfile.SYMTYPE
        link.linkname = "src/main.py"
        tf.addfile(link)
    tar = buf.getvalue()

    server = Server(tmp_path, workers=True)
    try:
        jid = server.submit(size=len(tar))[1]["job_id"]
        assert server.upload(jid, data=tar)[0] == 200
        job = server.wait_terminal(jid)
        assert job.state == "failed", (job.state, job.summary)
        assert job.summary_code == "snapshot_rejected"
        status, _, log = server.req("GET", f"/jobs/{jid}/log", token="alice", raw=True)
        text = log.decode("utf-8", "replace")
        assert status == 200 and "latest" in text and "symbolic link" in text, text
        assert server.req("GET", "/api/health")[1]["ok"] is True  # 서버는 살아 있다
    finally:
        server.close()


# ── WM23 릴리스 드라이버 ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("name", "pathext", "ok"),
    [
        ("release.cmd", ".COM;.EXE;.BAT;.CMD", True),
        ("release.CMD", ".com;.exe;.bat;.cmd", True),
        ("release.exe", ".COM;.EXE;.BAT;.CMD", True),
        ("release.ps1", ".COM;.EXE;.BAT;.CMD", False),
        ("release", ".COM;.EXE;.BAT;.CMD", False),
        ("release.ps1", ".COM;.EXE;.PS1", True),  # 이 컴퓨터가 `.ps1` 을 실행 확장자로 둔다
        ("release.cmd", None, True),  # `PATHEXT` 가 없으면 Windows 의 기본 넷
    ],
)
def test_wm23_a_windows_driver_needs_a_pathext_extension(tmp_path, pc, name, pathext, ok):
    from remote_ci_monitor import server

    path = tmp_path / name
    path.write_bytes(b"@echo off\r\n")
    assert server.driver_runnable(path, pathext=pathext) is ok


def test_wm23_a_folder_or_a_missing_file_is_never_a_driver(tmp_path, pc):
    from remote_ci_monitor import server

    (tmp_path / "dir.cmd").mkdir()
    assert server.driver_runnable(tmp_path / "dir.cmd", pathext=".CMD") is False
    assert server.driver_runnable(tmp_path / "none.cmd", pathext=".CMD") is False


def test_wm23_posix_keeps_the_execute_bit_rule(monkeypatch, tmp_path):
    """갈래가 POSIX 동작을 바꾸지 않는다(WM24): 실행 비트가 있는 일반 파일만이다."""
    if sys.platform == "win32":
        pytest.skip("POSIX mode bits")
    from remote_ci_monitor import server

    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    plain, runnable = tmp_path / "plain.cmd", tmp_path / "run"
    plain.write_text("x")
    runnable.write_text("x")
    runnable.chmod(0o755)
    assert server.driver_runnable(plain) is False
    assert server.driver_runnable(runnable) is True


# ── F21 들인 설정 파일 ────────────────────────────────────────────────────────


def stat_of(path: Path) -> os.stat_result:
    return path.stat()


def test_f21_an_included_file_open_to_others_is_refused_by_its_access_list(
    pc, monkeypatch, tmp_path
):
    from remote_ci_monitor import config

    path = tmp_path / "more.toml"
    path.write_text("[[presets]]\nname = 'x'\nargv = ['cmd']\n")
    path.chmod(0o666)  # Windows 의 가짜 모드는 아무 말도 하지 않는다
    monkeypatch.setattr(winfiles, "owned_by_me", lambda p: True)
    monkeypatch.setattr(winfiles, "replace_problem", lambda p: None)
    config._check_include_stat(path, stat_of(path))  # 접근 목록이 괜찮으면 받는다
    monkeypatch.setattr(
        winfiles, "replace_problem", lambda p: "other accounts can replace it: S-1-1-0"
    )
    with pytest.raises(ConfigError, match="S-1-1-0") as refused:
        config._check_include_stat(path, stat_of(path))
    assert "icacls" in str(refused.value)


def test_f21_an_included_file_that_is_not_mine_is_refused(pc, monkeypatch, tmp_path):
    from remote_ci_monitor import config

    path = tmp_path / "more.toml"
    path.write_text("")
    monkeypatch.setattr(winfiles, "owned_by_me", lambda p: False)
    monkeypatch.setattr(winfiles, "replace_problem", lambda p: None)
    with pytest.raises(ConfigError, match="owned by the user running rcm"):
        config._check_include_stat(path, stat_of(path))


@windows_only
def test_f21_a_real_included_file_in_my_own_folder_is_accepted(tmp_path):
    from remote_ci_monitor import config

    path = tmp_path / "more.toml"
    path.write_text("[[presets]]\nname = 'x'\nargv = ['cmd']\n")
    config._check_include_stat(path, stat_of(path))


# ── F7 로그 자리 ─────────────────────────────────────────────────────────────


def test_f7_a_windows_main_logs_under_the_windows_logs_place(pc, monkeypatch, tmp_path):
    from remote_ci_monitor import paths
    from remote_ci_monitor import setup as rcm_setup
    from remote_ci_monitor.core import setup as core_setup

    home = tmp_path / "profile"
    local = home / "AppData" / "Local"
    local.mkdir(parents=True)
    for name in [n for n in os.environ if n.startswith(("RCM_", "XDG_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    paths.reset_notices()
    where = rcm_setup.service_log_dir(core_setup.TASK, home)
    assert where == paths.logs_dir(home=home) and "AppData" in str(where)
    # 다른 서비스 관리자는 그대로다
    assert rcm_setup.service_log_dir(core_setup.LAUNCHD, home) == core_setup.log_dir(
        core_setup.LAUNCHD, home
    )


def test_f7_posix_log_dirs_are_what_core_says(monkeypatch, tmp_path):
    from remote_ci_monitor import setup as rcm_setup
    from remote_ci_monitor.core import setup as core_setup

    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    for manager in (core_setup.LAUNCHD, core_setup.SYSTEMD, core_setup.TASK):
        assert rcm_setup.service_log_dir(manager, tmp_path) == core_setup.log_dir(manager, tmp_path)


def test_f7_the_service_callers_use_the_routed_place():
    root = Path(__file__).resolve().parents[1] / "src" / "remote_ci_monitor"
    for name in ("become.py", "coordinators.py", "handover.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "core_setup.log_dir(" not in text, name
        assert "rcm_setup.service_log_dir(" in text, name
