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
import time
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
    paths,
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
ORIGINAL_OWNED_BY_ME = winfiles.owned_by_me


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


STRANGER = "S-1-5-21-9-9-9-500"


def someone_else_owns(monkeypatch) -> None:
    """모든 조각의 소유자가 남(Administrators 도 아님)이다 — 승격된 실행기에서도 같은 결과가 나온다."""
    monkeypatch.setattr(winfiles, "owned_by_me", lambda path: False)
    monkeypatch.setattr(
        winapi, "read_sddl", lambda target: f"O:{STRANGER}G:{STRANGER}D:", raising=False
    )
    monkeypatch.setattr(winapi, "full_sid", lambda text: text, raising=False)


def test_wm28_a_piece_owned_by_someone_else_is_not_touched(pc, monkeypatch):
    piece = make_piece(pc.data)
    someone_else_owns(monkeypatch)
    done, left = leave_cleanup.sweep_leftovers(pc.data, log=pc.logs.append)
    assert (piece / "inner" / "file.txt").read_text() == "keep"
    assert done and left == [str(piece)], "left alone, but never counted as cleaned"
    assert "another account" in pc.text()


def test_wm28_a_piece_that_is_a_reparse_point_is_not_touched(pc, monkeypatch):
    piece = make_piece(pc.data)
    monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == piece)
    done, left = leave_cleanup.sweep_leftovers(pc.data, log=pc.logs.append)
    assert (piece / "inner" / "file.txt").read_text() == "keep"
    assert done and left == [str(piece)]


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
    done, left = leave_cleanup.sweep_leftovers(data, log=lambda line: None)
    assert done and left == [str(link)]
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
    monkeypatch.setattr(
        winapi, "open_shared", lambda p: os.open(p, os.O_RDWR | os.O_CREAT), raising=False
    )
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


# ── P3 1라운드 ───────────────────────────────────────────────────────────────


def real_notifier_child(log: Path, pid_file: Path) -> None:
    """진짜 알리미를 띄우는 길(`leave._spawn`)로 로그를 쥔 자식을 띄운다. pid 는 파일로 받는다."""
    code = "; ".join(
        [
            "import os, sys, time",
            "open(sys.argv[1], 'w').write(str(os.getpid()))",
            "print('up', file=sys.stderr, flush=True)",
            "time.sleep(60)",
        ]
    )
    leave._spawn([sys.executable, "-c", code, str(pid_file)], log)


def stop_child(pid_file: Path) -> None:
    if pid_file.exists():
        subprocess.run(["taskkill", "/F", "/PID", pid_file.read_text()], capture_output=True)


# F1 ---------------------------------------------------------------------------


@windows_only
def test_pr5_f1_a_running_notifier_that_holds_its_log_does_not_block_the_move(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    log = data / "leave-notifier.log"
    pid_file = tmp_path / "pid.txt"
    real_notifier_child(log, pid_file)
    try:
        for _ in range(500):  # 자식이 로그에 첫 줄을 쓸 때까지(진짜 시계 한도 10초)
            if log.exists() and log.stat().st_size:
                break
            time.sleep(0.02)
        unmoved = leave_cleanup._take(data, lambda: False, lambda line: None)
        assert unmoved == [], unmoved
        assert not log.exists()
    finally:
        stop_child(pid_file)


def test_pr5_f1_the_notifier_log_is_opened_with_shared_delete_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    opened: list[Path] = []

    def open_shared(path):
        opened.append(Path(path))
        return os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))

    seen: dict[str, Any] = {}
    monkeypatch.setattr(winapi, "open_shared", open_shared, raising=False)
    monkeypatch.setattr(leave.subprocess, "Popen", lambda argv, **kw: seen.update(kw))
    leave._spawn(["rcm", "worker"], tmp_path / "n.log")
    assert opened == [tmp_path / "n.log"]
    assert isinstance(seen["stdout"], int) and seen["stderr"] == seen["stdout"]


# F2 ---------------------------------------------------------------------------

ADMINS = "S-1-5-32-544"


def owned_by(monkeypatch, owner: str, me: str = "S-1-5-21-1-2-3-1001") -> None:
    """진짜 `owned_by_me` 의 판정을 가짜 SDDL 로 돌린다 — 모든 이름의 소유자가 `owner` 다."""
    monkeypatch.setattr(winfiles, "owned_by_me", ORIGINAL_OWNED_BY_ME)
    monkeypatch.setattr(winapi, "read_sddl", lambda target: f"O:{owner}G:{owner}D:", raising=False)
    monkeypatch.setattr(winapi, "user_sid", lambda: me, raising=False)
    monkeypatch.setattr(winapi, "full_sid", lambda text: text, raising=False)


def test_pr5_f2_an_elevated_run_sweeps_the_pieces_it_made_itself(pc, monkeypatch):
    if pc.kind == "real":
        pytest.skip("the owner is faked")
    # 승격된 셸이 만든 폴더는 소유자가 Administrators 다 — 그래도 이번 실행이 만든 조각이다
    pc.fill()
    owned_by(monkeypatch, ADMINS)
    res = pc.clean()
    assert res.state == "done", (res, pc.text())
    assert pc.present() == [] and pc.pieces() == []
    assert not pc.config.exists()


def test_pr5_f2_a_foreign_piece_is_logged_and_keeps_the_result_from_done(pc, monkeypatch):
    piece = make_piece(pc.data)
    someone_else_owns(monkeypatch)
    res = pc.clean()
    assert res.state == "in_use", (res, pc.text())
    assert str(piece) in res.left
    assert piece.name in pc.text() and "another account" in pc.text()
    assert (piece / "inner" / "file.txt").read_text() == "keep"
    assert pc.config.exists() and pc.marker() is not None


# F3 ---------------------------------------------------------------------------


@pytest.mark.parametrize("where", ["server", "inside_server", "link"])
def test_wm28_the_cleanup_refuses_a_data_folder_that_is_not_a_worker_place(pc, monkeypatch, where):
    server_data = pc.local / "rcm" / "data"
    server_data.mkdir(parents=True)
    (server_data / "rcm.db").write_text("precious")
    (server_data / "jobs").mkdir()
    (server_data / "jobs" / "keep.txt").write_text("precious")
    target = {
        "server": server_data,
        "inside_server": server_data / "sub",
        "link": pc.data,
    }[where]
    target.mkdir(parents=True, exist_ok=True)
    if where == "link":
        monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == pc.data)
    (target / "jobs").mkdir(exist_ok=True)
    (target / "jobs" / "keep.txt").write_text("precious")
    pc.write_config(T1, data=target)
    res = pc.clean()
    assert res.state == "blocked", (res, pc.text())
    assert (target / "jobs" / "keep.txt").read_text() == "precious"
    assert (server_data / "rcm.db").read_text() == "precious"
    assert pc.config.exists() and leave_marker.read_marker(target) is None
    assert pc.text(), "the refusal is said"


# F4 ---------------------------------------------------------------------------


def test_pr5_f4_a_missing_is_admin_member_still_writes_the_flag_and_says_maybe(
    pc, monkeypatch, scripted
):
    monkeypatch.delattr(winapi, "is_admin_member", raising=False)
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    pc.point_at(s.url)
    res, _asked, _spawned = run_leave(pc)
    assert res.state == "removed", pc.text()
    assert flag_file(pc).is_file() and flag_file(pc).stat().st_size == 0
    assert "may be an administrator" in pc.text()


def test_pr5_f4_a_known_admin_is_said_plainly(pc, monkeypatch, scripted):
    monkeypatch.setattr(winapi, "is_admin_member", lambda: True, raising=False)
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    pc.point_at(s.url)
    run_leave(pc)
    assert "this account is an administrator" in pc.text()
    assert "may be" not in pc.text()


# F5 ---------------------------------------------------------------------------


def test_pr5_f5_the_flag_ignores_xdg_state_home(pc, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(winapi, "is_admin_member", lambda: True, raising=False)
    assert pc.clean().state == "done"
    assert flag_file(pc).is_file()
    assert not (tmp_path / "xdg").exists()


def test_pr5_f5_an_install_that_is_moving_does_not_stop_the_leave(pc, monkeypatch):
    def moving(**_kw):
        raise paths.Moving

    monkeypatch.setattr(paths, "state_dir", moving)
    monkeypatch.setattr(winapi, "is_admin_member", lambda: True, raising=False)
    res = pc.clean()
    assert res.state == "done", (res, pc.text())
    assert "moving" in pc.text()


# F6 ---------------------------------------------------------------------------


def admin(monkeypatch) -> None:
    monkeypatch.setattr(winapi, "is_admin_member", lambda: True, raising=False)


def test_pr5_f6_a_stopped_sweep_carries_the_admin_note(pc, monkeypatch):
    admin(monkeypatch)
    pc.fill()
    halt = threading.Event()
    leave_cleanup.HOOKS.at = staticmethod(lambda point: halt.set() if point == "taken" else None)
    res = pc.clean(stop=halt.is_set)
    assert res.state == "stopped", (res, pc.text())
    assert res.admin_key


def test_pr5_f6_a_config_that_changed_before_the_finish_carries_the_admin_note(pc, monkeypatch):
    admin(monkeypatch)
    pc.fill()

    def swap(point: str) -> None:
        if point == "taken":
            pc.write_config(T2)

    leave_cleanup.HOOKS.at = staticmethod(swap)
    res = pc.clean()
    assert res.state == "other_token", (res, pc.text())
    assert res.admin_key


def test_pr5_f6_a_lock_lost_before_the_finish_carries_the_admin_note(pc, monkeypatch):
    admin(monkeypatch)
    pc.fill()
    calls = []

    @contextlib.contextmanager
    def hold(config, **_kw):
        calls.append(config)
        if len(calls) == 2:  # 옮기기 잠금까지는 되고 마무리 잠금이 안 된다
            raise config_lock.CannotLock(Path(config), "EACCES")
        yield

    monkeypatch.setattr(config_lock, "hold", hold)
    res = pc.clean(inside=True)
    assert res.state == "cannot_lock", (res, pc.text())
    assert res.admin_key


def test_pr5_f6_left_start_with_an_in_use_result_says_what_stays(pc):
    marker = {"server": "http://main", "at": "2026-12-15T00:00:00Z", "name": "b", "proven": True}
    cfg = SimpleNamespace(token=T1, path=pc.config)
    result = leave_cleanup.CleanResult("in_use", left=[str(pc.data / "jobs")], kept=[str(pc.data)])
    env = leave_notifier.Env(log=pc.logs.append, clean=lambda *a, **k: result)
    assert leave_notifier.left_start(pc.args(), cfg, marker, env) == 0
    assert "left part of this computer's worker data in place" in pc.text()
    assert "needs an administrator" not in pc.text()


def test_pr5_f6_report_clean_says_the_admin_line(pc):
    marker = {"server": "http://main", "at": "x", "blocked": [], "state": "left", "proven": None}
    result = leave_cleanup.CleanResult("done", admin_key="admin")
    leave_notifier.report_clean(result, marker, pc.logs.append)
    assert "administrator" in pc.text()


# F7 ---------------------------------------------------------------------------


@windows_only
def test_pr5_f7_the_notifier_outlives_the_command_that_started_it(tmp_path):
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from remote_ci_monitor import leave\n"
        "argv = [sys.executable, '-c', 'import time; time.sleep(60)']\n"
        "p = leave._spawn(argv, Path(sys.argv[1]))\n"
        "print(p.pid, flush=True)\n"
    )
    env = {**os.environ, "PYTHONPATH": str(SRC), "PYTHONUTF8": "1"}
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path / "n.log")],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    pid = int(done.stdout.strip())
    try:
        assert winproc.look_up(pid).state == winproc.ALIVE
    finally:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


def test_pr5_f7_a_job_that_forbids_breakaway_falls_back_to_a_plain_start(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    flags: list[int] = []

    def popen(argv, **kw):
        flags.append(kw["creationflags"])
        if kw["creationflags"] & leave.CREATE_BREAKAWAY_FROM_JOB:
            raise PermissionError(errno.EACCES, "access denied")
        return SimpleNamespace(pid=1)

    monkeypatch.setattr(leave.subprocess, "Popen", popen)
    monkeypatch.setattr(
        winapi, "open_shared", lambda p: os.open(p, os.O_RDWR | os.O_CREAT), raising=False
    )
    leave._spawn(["rcm", "worker"], tmp_path / "n.log")
    assert len(flags) == 2
    assert (
        flags[0] & leave.CREATE_BREAKAWAY_FROM_JOB
        and not flags[1] & leave.CREATE_BREAKAWAY_FROM_JOB
    )
    assert flags[1] & winapi.CREATE_NEW_PROCESS_GROUP


# F8 ---------------------------------------------------------------------------


def test_pr5_f8_a_link_that_cannot_be_removed_is_reported_not_forgotten(pc, monkeypatch):
    piece = make_piece(pc.data)
    inner = piece / "inner"
    monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == inner)
    monkeypatch.setattr(winfiles, "_remove_link", lambda path: None)  # 지우지 못했다
    done, left = leave_cleanup.sweep_leftovers(pc.data, log=pc.logs.append)
    assert done and left == [str(piece)]
    assert "cannot remove" in pc.text()


def test_pr5_f8_the_read_only_flag_is_cleared_before_a_link_is_removed(pc, monkeypatch):
    piece = make_piece(pc.data)
    inner = piece / "inner"
    seen: list[Path] = []
    monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == inner)
    monkeypatch.setattr(winfiles, "_remove_link", lambda path: seen.append(Path(path)))
    leave_cleanup.sweep_leftovers(pc.data, log=pc.logs.append)
    assert seen == [inner], "the link goes through winfiles, which clears read-only first"


def test_pr5_f8_a_config_copy_that_cannot_be_removed_is_kept_and_said(pc, monkeypatch):
    real = os.unlink

    def unlink(path, *a, **k):
        if ".worker.toml.rcm-left-" in os.fspath(path):
            raise PermissionError(errno.EACCES, "in use")
        return real(path, *a, **k)

    monkeypatch.setattr(os, "unlink", unlink)
    res = pc.clean()
    monkeypatch.undo()
    assert any(".worker.toml.rcm-left-" in k for k in res.kept), (res, pc.text())
    assert ".worker.toml.rcm-left-" in pc.text()
    assert not pc.config.exists()


# ── P3 2라운드 ───────────────────────────────────────────────────────────────

CHILD_CLEAN = """
import argparse, json, sys
from pathlib import Path
from remote_ci_monitor import leave_cleanup, leave_marker

config, result, token = sys.argv[1:4]
res = leave_cleanup.clean(
    argparse.Namespace(config=config, data=None),
    token_sha256=leave_marker.token_sha256(token),
    inside=True,
    platform="win32",
    log=lambda line: print(line, file=sys.stderr, flush=True),
    server="http://main",
    name="build-01",
    proven=True,
)
Path(result).write_text(json.dumps({"state": res.state, "left": res.left, "kept": res.kept}))
"""


@windows_only
def test_pr5_u1_a_notifier_that_cleans_up_while_holding_its_own_log_ends_done(
    tmp_path, monkeypatch
):
    """진짜 자식이 `leave._spawn` 으로 뜨고 자기 로그(stdout · stderr)를 쥔 채 치우기를 돈다."""
    box = Pc(tmp_path, "real")
    box.fill()
    script = tmp_path / "child_clean.py"
    script.write_text(CHILD_CLEAN, encoding="utf-8")
    result = tmp_path / "result.json"
    monkeypatch.setenv("PYTHONPATH", str(SRC))
    monkeypatch.setenv("PYTHONUTF8", "1")
    monkeypatch.setenv("LOCALAPPDATA", str(box.local))
    monkeypatch.setenv("USERPROFILE", str(box.local.parents[1]))
    for name in [n for n in os.environ if n.startswith(("RCM_", "XDG_"))]:
        monkeypatch.delenv(name)
    proc = leave._spawn(
        [sys.executable, str(script), str(box.config), str(result), T1],
        box.data / leave_marker.NOTIFIER_LOG_NAME,
    )
    assert proc is not None
    proc.wait(timeout=60)
    doc = json.loads(result.read_text())
    assert doc["state"] == "done", (doc, (box.data / "leave-notifier.log").exists())
    assert box.pieces() == [] and box.present() == []
    assert not box.config.exists()


# R2-1 -------------------------------------------------------------------------


def plant_coordinator_data(pc: Pc, where: str, monkeypatch) -> Path:
    """서버 data 를 만들고 워커 설정의 data_dir 을 그 자리로 돌린다. 그 자리를 돌려준다."""
    if where == "default":
        target = pc.local / "rcm" / "data"
    elif where == "env":  # RCM_SERVER_DATA_DIR 가 기본이 아닌 자리를 가리킨다
        target = pc.local.parent / "coordinator-data"
        monkeypatch.setenv("RCM_SERVER_DATA_DIR", str(target))
    else:  # server.toml 의 data_dir 이 기본이 아닌 자리를 가리킨다
        target = pc.local.parent / "coordinator-data"
        (pc.config.parent / "server.toml").write_text(
            f"[server]\ndata_dir = '{target}'\n", encoding="utf-8"
        )
    (target / "jobs").mkdir(parents=True)
    (target / "jobs" / "keep.txt").write_text("precious")
    pc.write_config(T1, data=target)
    return target


@pytest.mark.parametrize("where", ["default", "server_toml", "env"])
def test_wm28_r21_leaving_refuses_a_data_folder_that_is_the_coordinators(pc, where, monkeypatch):
    target = plant_coordinator_data(pc, where, monkeypatch)
    res, _asked, spawned = run_leave(pc)
    assert (res.state, res.why, res.exit) == ("failed", "data_dir_refused", 1), (res, pc.text())
    assert leave_marker.read_marker(target) is None
    assert not (target / leave_marker.NOTIFIER_LOG_NAME).exists()
    assert spawned == []
    assert (target / "jobs" / "keep.txt").read_text() == "precious"
    assert pc.config.exists() and "coordinator" in pc.text()


@pytest.mark.parametrize("where", ["default", "server_toml", "env"])
def test_wm28_r21_the_cleanup_compares_with_the_configured_coordinator_data(pc, where, monkeypatch):
    target = plant_coordinator_data(pc, where, monkeypatch)
    res = pc.clean()
    assert res.state == "blocked", (res, pc.text())
    assert (target / "jobs" / "keep.txt").read_text() == "precious"
    assert leave_marker.read_marker(target) is None


def test_wm28_r21_an_install_that_is_moving_refuses_both_ways(pc, monkeypatch):
    def moving(**_kw):
        raise paths.Moving

    pc.fill()
    monkeypatch.setattr(paths, "server_data_dir", moving)
    res = pc.clean()
    assert res.state == "blocked" and "moving" in pc.text()
    assert pc.present() and pc.marker() is None
    pc.logs.clear()
    res, _asked, spawned = run_leave(pc)
    assert (res.state, res.why) == ("failed", "data_dir_refused"), (res, pc.text())
    assert "moving" in pc.text() and spawned == []


# R2-2 -------------------------------------------------------------------------


def test_pr5_r22_a_piece_an_earlier_elevated_run_left_is_swept_by_an_admin_account(pc, monkeypatch):
    if pc.kind == "real":
        pytest.skip("the owner is faked")
    admin(monkeypatch)
    piece = make_piece(pc.data)  # 첫 실행이 남긴 조각 — 소유자는 Administrators 다
    owned_by(monkeypatch, ADMINS)
    res = pc.clean()  # 둘째 실행(빈 `made`)
    assert res.state == "done", (res, pc.text())
    assert not piece.exists() and pc.pieces() == []


def test_pr5_r22_the_same_piece_is_kept_and_named_for_an_account_that_is_not_an_admin(
    pc, monkeypatch
):
    if pc.kind == "real":
        pytest.skip("the owner is faked")
    piece = make_piece(pc.data)
    owned_by(monkeypatch, ADMINS)  # `is_admin_member` 는 거짓이다
    res = pc.clean()
    assert res.state == "in_use" and str(piece) in res.left, (res, pc.text())
    assert "Administrators" in pc.text() and "another account" not in pc.text()
    assert (piece / "inner" / "file.txt").read_text() == "keep"


def test_pr5_r22_a_link_is_not_swept_even_when_the_owner_is_the_administrators(pc, monkeypatch):
    if pc.kind == "real":
        pytest.skip("the owner is faked")
    admin(monkeypatch)
    piece = make_piece(pc.data)
    owned_by(monkeypatch, ADMINS)
    monkeypatch.setattr(winfiles, "is_reparse", lambda path: Path(path) == piece)
    res = pc.clean()
    assert res.state == "in_use" and str(piece) in res.left, (res, pc.text())
    assert (piece / "inner" / "file.txt").read_text() == "keep"


# R2-3 -------------------------------------------------------------------------


def test_pr5_r23_a_symlink_named_like_a_piece_is_reported_not_forgotten(pc, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "precious.txt").write_text("keep")
    link = pc.data / f".rcm-left-{HEX}"
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not create symbolic links")
    done, left = leave_cleanup.sweep_leftovers(pc.data, log=pc.logs.append)
    assert done and left == [str(link)], (left, pc.text())
    assert (target / "precious.txt").read_text() == "keep"
    assert "link" in pc.text()


# R2-4 -------------------------------------------------------------------------


def test_pr5_r24_a_skipped_piece_is_not_a_reason_to_run_leave_again(pc, monkeypatch, scripted):
    make_piece(pc.data)
    monkeypatch.setattr(winfiles, "owned_by_me", lambda path: False)
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    pc.point_at(s.url)
    res, _asked, _spawned = run_leave(pc)
    assert res.state == "removed", pc.text()
    assert "does not remove itself" in pc.text() and "remove it yourself" in pc.text()
    assert "run `rcm leave` again after it ends" not in pc.text()


def test_pr5_r24_a_name_that_could_not_be_moved_still_says_run_again(pc, monkeypatch, scripted):
    pc.fill()
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    pc.point_at(s.url)
    release = hold_workspaces(pc, monkeypatch)
    try:
        res, _asked, _spawned = run_leave(pc)
    finally:
        release()
    assert res.state == "removed", pc.text()
    assert "run `rcm leave` again after it ends" in pc.text()
    assert "does not remove itself" not in pc.text()


# N3 ---------------------------------------------------------------------------


@pytest.mark.parametrize("broken", ["garbage", "folder"])
def test_pr5_n3_an_unreadable_server_toml_is_said_and_the_cleanup_goes_on(pc, broken):
    server_toml = pc.config.parent / "server.toml"
    if broken == "garbage":
        server_toml.write_bytes(b"[server" + bytes([10]) + b"data_dir = = =")
    else:
        server_toml.mkdir()
    pc.fill()
    res = pc.clean()
    assert res.state == "done", (res, pc.text())
    assert "could not be read" in pc.text() and "data_dir was not compared" in pc.text()
    assert str(server_toml) in pc.text()


def test_pr5_n3_no_server_toml_at_all_is_not_worth_a_line(pc):
    pc.fill()
    res = pc.clean()
    assert res.state == "done", (res, pc.text())
    assert "could not be read" not in pc.text()
