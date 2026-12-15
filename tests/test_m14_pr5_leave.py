"""M14 PR5 — 떠나기가 Windows 워커에서 돈다 (`docs/m14-workplan.md` §4.3 · §4.4, WM25 ~ WM31 · WM98)

`pc` 는 두 가지로 돈다. `fake` 는 `winapi.IS_WINDOWS` 를 켜고 Windows 에만 있는 부품(소유자 검사 ·
비공개 쓰기 · 설정 잠금)을 바꿔 끼워 어느 OS 에서나 돌고(`rcm/ci` 의 변이가 이 짝을 쓴다), `real` 은
진짜 Windows API 를 써서 Windows 에서만 돈다. 서버는 진짜 서버가 아니라 정해진 답을 주는 작은
HTTP 대역이다(진짜 Windows 서버는 PR4 가 연다). 시계는 손으로 밀고 진짜 sleep 은 없다.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import http.server
import json
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import remote_ci_monitor
from remote_ci_monitor import (
    config_lock,
    install,
    leave,
    leave_cleanup,
    leave_marker,
    leave_notifier,
    leave_ssh_flag,
    winapi,
    winfiles,
    winproc,
)

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX behaviour")

T1, T2 = "tok-one-aaaaaaaa", "tok-two-bbbbbbbb"
SHA1 = leave_marker.token_sha256(T1)
SHA2 = leave_marker.token_sha256(T2)
HEX = "0123456789abcdef0123456789abcdef"
FLAG = "ssh-admin-wanted"


# ── 컴퓨터 한 대 ─────────────────────────────────────────────────────────────


class Pc:
    """Windows 워커 한 대 — `%LOCALAPPDATA%\\rcm` 아래의 설정 · 워커 데이터 · 상태."""

    def __init__(self, root: Path, kind: str) -> None:
        self.kind = kind
        self.local = root / "profile" / "AppData" / "Local"
        self.config = self.local / "rcm" / "config" / "worker.toml"
        self.data = self.local / "rcm" / "worker"
        self.state = self.local / "rcm" / "state"
        self.logs: list[str] = []
        self.data.mkdir(parents=True)
        self.state.mkdir(parents=True)
        self.write_config(T1)

    def write_config(self, token: str, *, data: Path | None = None) -> None:
        self.config.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            'server = "http://127.0.0.1:9"',
            f"data_dir = '{data or self.data}'",
            f'token = "{token}"',
            'name = "build-01"',
        ]
        tmp = self.config.with_name("tmp.toml")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, self.config)

    def point_at(self, server: str) -> None:
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(
            text.replace('server = "http://127.0.0.1:9"', f'server = "{server}"'), encoding="utf-8"
        )

    def fill(self, names=leave_cleanup.TAKEN_NAMES) -> None:
        for name in names:
            path = self.data / name
            if name.endswith((".json", ".log", ".lock")):
                path.write_text("x")
            else:
                (path / "inner").mkdir(parents=True)
                (path / "inner" / "file.txt").write_text("source")

    def present(self) -> list[str]:
        return sorted(n for n in leave_cleanup.TAKEN_NAMES if os.path.lexists(self.data / n))

    def pieces(self) -> list[str]:
        return sorted(p.name for p in self.data.glob(".rcm-left-*"))

    def args(self, *, yes: bool = True) -> argparse.Namespace:
        return argparse.Namespace(config=str(self.config), yes=yes, json=False, data=None)

    def clean(self, token_sha256: str = SHA1, **kw: Any):
        return leave_cleanup.clean(
            self.args(),
            token_sha256=token_sha256,
            inside=kw.pop("inside", False),
            platform="win32",
            log=self.logs.append,
            server="http://main",
            name="build-01",
            proven=True,
            **kw,
        )

    def marker(self) -> dict[str, Any] | None:
        return leave_marker.read_marker(self.data)

    def text(self) -> str:
        return "\n".join(self.logs)


@pytest.fixture(params=["fake", "real"])
def pc(request, monkeypatch, tmp_path) -> Pc:
    """`fake` 면 Windows 로 보이는 임시 계정, `real` 이면 진짜 Windows 위의 임시 계정."""
    if request.param == "real" and sys.platform != "win32":
        pytest.skip("real Windows API")
    box = Pc(tmp_path, request.param)
    home = box.local.parents[1]
    for name in [n for n in os.environ if n.startswith(("RCM_", "XDG_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(box.local))
    monkeypatch.setattr(install.SYSTEM, "scan", lambda: [])
    monkeypatch.setattr(winapi, "is_admin_member", lambda: False, raising=False)
    if request.param == "fake":
        fake_windows(monkeypatch)
    return box


def fake_windows(monkeypatch) -> None:
    """Windows 에만 있는 부품을 어느 OS 에서나 도는 것으로 바꾼다."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winfiles, "owned_by_me", lambda path: True)
    monkeypatch.setattr(winfiles, "private_problem", lambda target: None)

    def write_private(path, data, **_kw):
        tmp = Path(f"{path}.tmp-private")
        tmp.write_bytes(data)
        os.replace(tmp, path)

    monkeypatch.setattr(winfiles, "write_private", write_private)

    @contextlib.contextmanager
    def hold(config, **_kw):
        yield

    monkeypatch.setattr(config_lock, "hold", hold)


@pytest.fixture(autouse=True)
def _restore_hooks():
    saved = (
        leave_cleanup.HOOKS.rename,
        leave_cleanup.HOOKS.unlink,
        leave_cleanup.HOOKS.mkdir,
        leave_cleanup.HOOKS.at,
    )
    yield
    (
        leave_cleanup.HOOKS.rename,
        leave_cleanup.HOOKS.unlink,
        leave_cleanup.HOOKS.mkdir,
        leave_cleanup.HOOKS.at,
    ) = saved


# ── 대체 서버 · 시계 ─────────────────────────────────────────────────────────


class Scripted:
    """(메서드, 경로)마다 답 목록을 차례로 주고 마지막 답을 되풀이하는 서버."""

    def __init__(self, routes: dict[tuple[str, str], list[Any]]) -> None:
        self.routes = {k: list(v) for k, v in routes.items()}
        self.requests: list[tuple[str, str, bytes]] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _answer(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                outer.requests.append((self.command, self.path, body))
                queue = outer.routes.get((self.command, self.path.split("?")[0]))
                if not queue:
                    self.send_error(404)
                    return
                status, doc = queue.pop(0) if len(queue) > 1 else queue[0]
                data = json.dumps(doc).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _answer

            def log_message(self, *args: Any) -> None:
                return None

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def count(self, method: str, path: str) -> int:
        return sum(1 for m, p, _b in self.requests if (m, p) == (method, path))

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def scripted():
    boxes: list[Scripted] = []

    def make(routes):
        s = Scripted(routes)
        boxes.append(s)
        return s

    yield make
    for s in boxes:
        s.close()


GET = ("GET", "/worker/device")
POST = ("POST", "/worker/leave")
GONE = (401, {"error": "invalid token"})
REMOVED = (200, {"v": 1, "name": "build-01", "state": "removed", "cancelled": []})


def device_doc(**row: Any) -> dict[str, Any]:
    base = {
        "name": "build-01",
        "kind": "worker",
        "state": "idle",
        "pool": "default",
        "jobs": [],
        "targeted": [],
        "holds": [],
        "pool_waiting": None,
        "closes_in_seconds": None,
        "removing": None,
    }
    base.update(row)
    return {"v": 1, "generated_at": "2026-12-04T00:00:00Z", "device": base}


def job(jid: int) -> dict[str, Any]:
    return {
        "id": jid,
        "preset": "gate",
        "state": "running",
        "requester": "mbp",
        "joiners": 0,
        "irreversible": False,
    }


class Tick:
    def __init__(self) -> None:
        self.t = 1000.0

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


def run_leave(pc: Pc, *, yes: bool = True, tty: bool = False, answers=()):
    tick, queue, asked = Tick(), list(answers), []

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return queue.pop(0)

    spawned: list[list[str]] = []
    env = leave.Env(
        out=lambda line: None,
        err=pc.logs.append,
        isatty=lambda: tty,
        ask=ask,
        clock=tick.monotonic,
        sleep=tick.sleep,
        platform="win32",
        spawn=lambda argv, log: spawned.append(list(argv)),
        stat_mtime=lambda path: None,
        client_toml=lambda: None,
    )
    res = leave.run(pc.args(yes=yes), env)
    return res, asked, spawned


# ── WM25 · WM26: 떠나기가 끝까지 돈다 ────────────────────────────────────────


def test_wm25_a_leave_with_no_job_removes_the_twelve_names_and_the_settings(pc, scripted):
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    pc.point_at(s.url)
    pc.fill()
    assert len(pc.present()) == 12
    res, _asked, _spawned = run_leave(pc)
    assert (res.state, res.exit) == ("removed", 0), pc.text()
    assert s.count(*POST) == 1
    assert pc.present() == [] and pc.pieces() == []
    assert not pc.config.exists() and pc.marker() is None


def test_wm26_a_leave_with_a_running_job_asks_then_cancels_then_cleans(pc, scripted):
    s = scripted(
        {
            GET: [(200, device_doc(jobs=[job(7)])), GONE],
            POST: [
                (
                    202,
                    {
                        "v": 1,
                        "name": "build-01",
                        "state": "removing",
                        "cancelling": [7],
                        "cancelled": [],
                    },
                )
            ],
        }
    )
    pc.point_at(s.url)
    pc.fill()
    res, asked, _spawned = run_leave(pc, yes=False, tty=True, answers=["y"])
    assert asked and "Cancel these 1 jobs" in asked[0], asked
    assert json.loads(s.requests[[r[0] for r in s.requests].index("POST")][2]) == {
        "v": 1,
        "jobs": [7],
    }
    assert (res.state, res.exit, res.cancelled) == ("removed", 0, [7]), pc.text()
    assert pc.present() == [] and pc.pieces() == [] and not pc.config.exists()


def test_wm25_the_marker_is_written_through_winfiles_not_fchmod_or_a_directory_fsync(
    pc, monkeypatch
):
    def never(*_a, **_k):
        raise AssertionError("not on Windows")

    monkeypatch.setattr(os, "fchmod", never, raising=False)
    wrote: list[Path] = []
    real = winfiles.write_private

    def spy(path, data, **kw):
        wrote.append(Path(path))
        return real(path, data, **kw)

    monkeypatch.setattr(winfiles, "write_private", spy)
    err = leave_marker.write_marker(
        pc.data,
        server="http://main",
        name="build-01",
        token_sha256=SHA1,
        at="2026-12-15T00:00:00Z",
        state="leaving",
        proven=None,
        blocked=["C:\\x"],
    )
    assert err is None
    assert wrote == [pc.data / leave_marker.MARKER_NAME]
    doc = pc.marker()
    assert doc is not None and (doc["state"], doc["blocked"]) == ("leaving", ["C:\\x"])
    assert sorted(p.name for p in pc.data.iterdir()) == [leave_marker.MARKER_NAME]


# ── WM27 · WM31: 옮기기가 막히면 제자리에서 지우지 않는다 ────────────────────


def hold_workspaces(pc: Pc, monkeypatch) -> Any:
    """`workspaces` 를 옮길 수 없게 한다. 진짜 Windows 는 안의 파일을 열어 두고, 흉내는 옮기기가
    막힌 오류를 낸다. 놓는 함수를 돌려준다."""
    if pc.kind == "real":
        handle = open(pc.data / "workspaces" / "inner" / "file.txt", "rb")  # noqa: SIM115
        return handle.close
    real = leave_cleanup.HOOKS.rename

    def blocked(src, dst):
        if os.path.basename(src) == "workspaces":
            raise PermissionError(errno.EACCES, "in use")
        real(src, dst)

    leave_cleanup.HOOKS.rename = staticmethod(blocked)

    def release() -> None:
        leave_cleanup.HOOKS.rename = staticmethod(real)

    return release


def test_wm27_a_name_that_cannot_be_moved_is_kept_and_the_marker_stays(pc, monkeypatch):
    pc.fill()
    deleted: list[str] = []
    real_unlink = leave_cleanup.HOOKS.unlink
    leave_cleanup.HOOKS.unlink = staticmethod(lambda p: (deleted.append(str(p)), real_unlink(p)))
    release = hold_workspaces(pc, monkeypatch)
    try:
        res = pc.clean()
        assert res.state == "in_use", (res, pc.text())
        assert str(pc.data / "workspaces") in res.left
        assert "workspaces" in pc.text()
        assert (pc.data / "workspaces" / "inner" / "file.txt").read_text() == "source"
        assert not [d for d in deleted if "workspaces" in d], deleted
        doc = pc.marker()
        assert doc is not None and doc["state"] == "left"
        assert pc.config.exists()
        assert pc.present() == ["workspaces"]  # 나머지 열하나는 옮겨 지웠다
    finally:
        release()
    # 핸들을 놓은 뒤의 다음 기동(`left` 표지)이나 다음 `rcm leave` 가 이어서 치운다
    res = pc.clean()
    assert res.state == "done", (res, pc.text())
    assert pc.present() == [] and pc.pieces() == []
    assert not pc.config.exists() and pc.marker() is None


def test_wm27_no_in_place_delete_is_tried_for_a_name_that_cannot_be_moved(pc, monkeypatch):
    # 변이 `win-leave-deletes-in-place` 가 잡히는 자리: 옮기기가 막히면 `_remove` 를 안 부른다
    pc.fill(names=("jobs",))
    removed: list[Path] = []
    monkeypatch.setattr(leave_cleanup, "_remove", lambda path, *a, **k: removed.append(path))

    def blocked(src, dst):
        raise PermissionError(errno.EACCES, "in use")

    leave_cleanup.HOOKS.rename = staticmethod(blocked)
    stuck = leave_cleanup._take(pc.data, lambda: False, pc.logs.append)
    assert removed == []
    assert [Path(p).name for p, _why in stuck] == ["jobs"]
    assert (pc.data / "jobs" / "inner" / "file.txt").exists()


def test_wm31_posix_still_deletes_in_place_when_the_move_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    data = tmp_path / "data"
    data.mkdir()
    (data / "server-moved.json").write_text("x")

    def blocked(src, dst):
        raise OSError(errno.EXDEV, "cross-device")

    monkeypatch.setattr(leave_cleanup.HOOKS, "rename", staticmethod(blocked))
    stuck = leave_cleanup._take(data, lambda: False, lambda line: None)
    assert not (data / "server-moved.json").exists()
    assert not stuck


# ── WM28: 남의 계정 소유 · 정션 ──────────────────────────────────────────────


def make_piece(data: Path, name: str = f".rcm-left-{HEX}") -> Path:
    piece = data / name
    (piece / "inner").mkdir(parents=True)
    (piece / "inner" / "file.txt").write_text("keep")
    return piece


def test_wm28_a_piece_owned_by_someone_else_is_not_touched(pc, monkeypatch):
    piece = make_piece(pc.data)
    monkeypatch.setattr(winfiles, "owned_by_me", lambda path: False)
    done, left = leave_cleanup.sweep_leftovers(pc.data, log=pc.logs.append)
    assert (piece / "inner" / "file.txt").read_text() == "keep"
    assert done and left == []  # 이 사용자 것이 아니라 세지도 않는다


def test_wm28_a_piece_that_is_a_reparse_point_is_not_touched(pc, monkeypatch):
    piece = make_piece(pc.data)
    monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == piece)
    done, left = leave_cleanup.sweep_leftovers(pc.data, log=pc.logs.append)
    assert (piece / "inner" / "file.txt").read_text() == "keep"
    assert done and left == []


def test_wm28_a_reparse_point_inside_a_piece_is_unlinked_and_never_followed(pc, monkeypatch):
    piece = make_piece(pc.data)
    inner = piece / "inner"
    monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == inner)
    done, left = leave_cleanup.sweep_leftovers(pc.data, log=pc.logs.append)
    assert (inner / "file.txt").read_text() == "keep", "its content was not walked into"
    assert not done or left, "the folder that could not be removed is reported"


@windows_only
def test_wm28_a_junction_piece_leaves_its_target_and_itself_alone(tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "precious.txt").write_text("keep")
    data = tmp_path / "data"
    data.mkdir()
    link = data / f".rcm-left-{HEX}"
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True
    )
    done, left = leave_cleanup.sweep_leftovers(data)
    assert done and left == []
    assert (target / "precious.txt").read_text() == "keep"
    assert os.path.lexists(link)


@windows_only
def test_wm28_a_junction_inside_a_piece_is_removed_as_a_link_only(tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "precious.txt").write_text("keep")
    data = tmp_path / "data"
    piece = data / f".rcm-left-{HEX}"
    piece.mkdir(parents=True)
    (piece / "own.txt").write_text("mine")
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(piece / "link"), str(target)],
        check=True,
        capture_output=True,
    )
    done, left = leave_cleanup.sweep_leftovers(data)
    assert done and left == []
    assert not piece.exists()
    assert (target / "precious.txt").read_text() == "keep"


# ── WM29: 메인이 지웠다 — 워커가 검증된 401 을 받고 스스로 치운다 ─────────────


class FakeWorker:
    session_id = "0" * 32
    terminal_reason = "token_rejected"
    signalled = False

    def release_session_locks(self) -> None:
        pass

    def release_leave(self) -> None:
        pass


def test_wm29_a_worker_that_got_a_verified_401_cleans_itself_up(pc):
    pc.fill()
    cfg = SimpleNamespace(
        token=T1, data_path=pc.data, name="build-01", server="http://main", path=pc.config
    )
    code = leave_notifier.clean_inside(
        pc.args(), cfg, FakeWorker(), leave_notifier.Env(log=pc.logs.append, platform="win32")
    )
    assert code == 0, pc.text()
    assert pc.present() == [] and pc.pieces() == []
    assert not pc.config.exists() and pc.marker() is None


# ── WM30: 알리미가 죽어도 다음 기동이 이어 간다 ──────────────────────────────


def test_wm30_the_next_start_continues_from_a_leaving_marker_without_a_second_job(pc):
    err = leave_marker.write_marker(
        pc.data,
        server="http://main",
        name="build-01",
        token_sha256=SHA1,
        at="2026-12-15T00:00:00Z",
        state="leaving",
        proven=None,
    )
    assert err is None
    cfg = SimpleNamespace(token=T1, data_path=pc.data, pair_secret="", wants_discovery=False)
    env = leave_notifier.Env(
        log=pc.logs.append,
        server=lambda c: None,
        wait=lambda seconds: True,
        lock=lambda path: ("mine", None),
        beat=lambda path: None,
        platform="win32",
    )
    assert leave_notifier.run(pc.args(), cfg, env) == 0
    doc = pc.marker()
    assert doc is not None and doc["state"] == "leaving"
    assert "no coordinator" in pc.text()


@windows_only
def test_wm30_a_killed_notifier_releases_the_lock_and_the_beat_works_while_held(tmp_path):
    lock = tmp_path / leave_marker.LOCK_NAME
    code = (
        "import sys, time\n"
        "from remote_ci_monitor import leave_marker\n"
        "kind, fd = leave_marker.notifier_lock(sys.argv[1])\n"
        "print(kind, flush=True)\n"
        "time.sleep(60)\n"
    )
    env = {**os.environ, "PYTHONPATH": str(SRC), "PYTHONUTF8": "1"}
    child = subprocess.Popen(
        [sys.executable, "-c", code, str(lock)], stdout=subprocess.PIPE, env=env, text=True
    )
    try:
        assert child.stdout.readline().strip() == "mine"
        assert leave_marker.notifier_lock(lock) == ("held", None)
        assert leave_marker.beat(lock) is None, "the heartbeat works while the lock is held"
    finally:
        child.kill()
        child.wait(timeout=10)
    # 죽은 프로세스의 잠금은 커널이 거두는데 그 시각은 정해져 있지 않다 — 풀릴 때까지 본다
    fd = winfiles.wait_lock(lock, 10)
    leave_marker.release_lock(fd)


# ── WM98: 반쯤 끝난 떠나기 뒤 새 짝짓기 ──────────────────────────────────────


def test_wm98_a_cleanup_left_over_from_the_old_connection_leaves_the_new_files_alone(
    pc, monkeypatch
):
    pc.fill()
    release = hold_workspaces(pc, monkeypatch)
    try:
        assert pc.clean().state == "in_use"
    finally:
        release()
    # 새로 짝지었다: 새 토큰의 설정 · 새 파일
    pc.write_config(T2)
    (pc.data / "jobs").mkdir(exist_ok=True)
    (pc.data / "jobs" / "new.txt").write_text("new connection")
    res = pc.clean(SHA1)  # 남은 치우기(`left` 표지는 옛 토큰의 것)
    assert res.state == "other_token", (res, pc.text())
    assert (pc.data / "jobs" / "new.txt").read_text() == "new connection"
    assert pc.config.exists() and 'token = "tok-two-bbbbbbbb"' in pc.config.read_text()
    assert (pc.data / "workspaces" / "inner" / "file.txt").exists()


# ── 알리미를 띄우기 · 멈춤 신호 ──────────────────────────────────────────────


def test_pr5_the_notifier_is_started_detached_and_not_in_a_kill_on_close_job(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    seen: dict[str, Any] = {}

    def popen(argv, **kw):
        seen.update(kw, argv=argv)
        return SimpleNamespace(pid=1)

    def no_tree(*_a, **_k):
        raise AssertionError("a winproc job dies with `rcm leave`; the notifier must outlive it")

    monkeypatch.setattr(leave.subprocess, "Popen", popen)
    monkeypatch.setattr(winproc, "spawn", no_tree)
    leave._spawn(["rcm", "worker"], tmp_path / "n.log")
    flags = seen["creationflags"]
    assert flags & winapi.CREATE_NEW_PROCESS_GROUP and flags & winapi.CREATE_NO_WINDOW
    assert not seen.get("start_new_session")
    assert seen["stdin"] is subprocess.DEVNULL


def test_pr5_the_notifier_is_still_started_in_a_new_session_on_posix(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    seen: dict[str, Any] = {}
    monkeypatch.setattr(leave.subprocess, "Popen", lambda argv, **kw: seen.update(kw))
    leave._spawn(["rcm", "worker"], tmp_path / "n.log")
    assert seen["start_new_session"] is True and "creationflags" not in seen


@pytest.mark.parametrize("kind", ["cleanup", "notifier"])
def test_pr5_ctrl_break_is_a_stop_like_sigterm(monkeypatch, kind):
    if not hasattr(signal, "SIGBREAK"):
        monkeypatch.setattr(signal, "SIGBREAK", signal.SIGUSR2, raising=False)
    before = signal.getsignal(signal.SIGBREAK)
    stop = leave._Stopper(None) if kind == "cleanup" else leave_notifier._Stop()
    with stop.installed():
        handler = signal.getsignal(signal.SIGBREAK)
        assert callable(handler) and handler is not before
        handler(signal.SIGBREAK, None)
    assert signal.getsignal(signal.SIGBREAK) is before
    if kind == "cleanup":
        assert stop.code == 128 + signal.SIGBREAK
    else:
        assert stop.event.is_set()


# ── 관리자 계정이면 `ssh-admin-wanted` 표시(§4.4, 결정 746) ──────────────────


def flag_file(pc: Pc) -> Path:
    return pc.state / FLAG


def test_pr5_a_leave_by_an_admin_account_leaves_an_empty_ssh_admin_wanted_flag(
    pc, monkeypatch, scripted
):
    monkeypatch.setattr(winapi, "is_admin_member", lambda: True, raising=False)
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    pc.point_at(s.url)
    pc.fill()
    res, _asked, _spawned = run_leave(pc)
    assert res.state == "removed", pc.text()
    assert flag_file(pc).is_file() and flag_file(pc).stat().st_size == 0
    assert "administrator" in pc.text() and "next" in pc.text()
    assert not pc.config.exists() and pc.present() == []


def test_pr5_a_leave_by_a_non_admin_account_writes_no_flag(pc, scripted):
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    pc.point_at(s.url)
    res, _asked, _spawned = run_leave(pc)
    assert res.state == "removed", pc.text()
    assert not flag_file(pc).exists()


def test_pr5_an_unknown_account_kind_counts_as_admin(pc, monkeypatch):
    def broken() -> bool:
        raise OSError("token cannot be read")

    monkeypatch.setattr(winapi, "is_admin_member", broken, raising=False)
    assert pc.clean().state == "done"
    assert flag_file(pc).is_file() and flag_file(pc).stat().st_size == 0


def test_pr5_the_flag_helper_writes_nothing_on_posix(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(winapi, "is_admin_member", lambda: True, raising=False)
    assert leave_ssh_flag.write_if_admin() is False
    assert list(tmp_path.iterdir()) == []
