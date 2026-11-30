"""서버가 Rust 워커 바이너리를 내주고 앞단이 받아 둔다(M5u PR6 · RW20 (a) · RW22 · RW30).

명세는 `docs/m5u-workplan.md` §4.3 · §4.5 · §4.8 과 결정 364 · 365 · 370(오너 Q3 (a) · Q4 (a) ·
Q8 (d))이다.

- 서버: `[server] worker_binaries_dir` 아래 `<버전>/<target>/rcmw` 와 `<버전>/SHA256SUMS` 를
  `GET /worker/binary/<target>`(워커 토큰)로 내준다. 자기 버전의 것만 내주고, 없으면 404
  `no_worker_binary` 다. 같은 판정(`served_binary`)이 서버 머신 `rcm check` 의 `local rcmw` 행을
  낸다.
- 앞단: `rust_binary` 가 없으면 서버의 `rcmw` 를 `$XDG_CACHE_HOME/rcm/workers/<sha256 앞 16자>/rcmw`
  에 받는다. 0700 · 내 소유 폴더만 쓰고, 리다이렉트를 따르지 않고, 크기 상한을 두고, sha256 을
  대조한다. Python 으로 도는 길은 서버의 404 `no_worker_binary` 하나뿐이고, 나머지 문제는 한 줄과
  종료 2 다.

이 파일의 앞단 시험은 진짜 `cli._main` 흐름을 가짜 `execve` 로 돈다
(`tests/test_worker_launch_m5u.py` 와 같은 도구). 바이너리는 이 머신 아키텍처의 머리만 가진 가짜
파일이고 `--version` 은 시험이 정한다. target 은 시험이 `aarch64-apple-darwin` 으로 고정한다 —
판정 자체는 표 시험(RW22 (b))이 본다.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import socket
import stat
import threading
from pathlib import Path

import pytest

from fake_rcm_http import FakeRcm
from remote_ci_monitor import __version__, cli, follow, worker_launch
from remote_ci_monitor import worker_binaries as wb
from remote_ci_monitor.config import ServerConfig
from test_cli_m5p_check import doc, row_of, run, write_config
from test_cli_worker import WORKER, make_server
from test_worker_launch_m5u import Discover, FakeExec, Listener, run_main, write_toml

TARGET = wb.SERVED_TARGETS[0]
NEW = "99.0.1"
OTHER_ARCH = "x86_64" if platform.machine() in ("arm64", "aarch64") else "arm64"


def stage(
    folder: Path,
    data: bytes,
    *,
    version: str = __version__,
    target: str = TARGET,
    sums: str | None = None,
) -> str:
    """`<folder>/<version>/<target>/rcmw` 와 `SHA256SUMS` 를 운영자처럼 둔다. sha256 을 돌려준다."""
    d = folder / version / target
    d.mkdir(parents=True, exist_ok=True)
    (d / "rcmw").write_bytes(data)
    (d / "rcmw").chmod(0o755)
    sha = hashlib.sha256(data).hexdigest()
    text = sums if sums is not None else f"{sha}  {target}/rcmw\n"
    (folder / version / wb.SUMS_NAME).write_text(text)
    return sha


def fake_bytes(arch: str | None = None) -> bytes:
    return worker_launch.header_for(arch or platform.machine()) + b"\0" * 4096


@pytest.fixture
def front(monkeypatch):
    """`cli._main` 흐름의 준비(`test_worker_launch_m5u.flow` 와 같다) — 따라가기 변수 · 토큰 ·
    구현 env 를 지우고 `discover` 를 센다."""
    for name in (*follow.BOOT_ENV, "RCM_SERVER", "RCM_CLIENT_VERSION", follow.ENV_MODE):
        monkeypatch.delenv(name, raising=False)
    for name in ("RCM_WORKER_IMPLEMENTATION", "RCM_WORKER_RUST_BINARY", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    disc = Discover()
    monkeypatch.setattr(cli, "discover", disc)
    return disc


@pytest.fixture
def py_ran(monkeypatch):
    """Python 워커가 돌았는지 — `RemoteWorker.run` 을 센다."""
    from remote_ci_monitor import remote_worker

    ran: list[int] = []

    def fake_run(self):
        ran.append(1)
        return 0

    monkeypatch.setattr(remote_worker.RemoteWorker, "run", fake_run)
    return ran


@pytest.fixture
def check_fake(monkeypatch, tmp_path):
    """`rcm check` 가 부를 가짜 서버(`test_cli_m5p_check.fake` 와 같다)."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    for var in ("XDG_CONFIG_HOME", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    f = FakeRcm()
    monkeypatch.setenv("RCM_SERVER", f.url)
    monkeypatch.setenv("RCM_TOKEN", "alice-token")
    f.route("GET", "/api/whoami", {"name": "alice", "admin": False})
    f.route("GET", "/api/health", {"ok": True, "version": __version__, "shelf": doc()})
    f.route(
        "GET",
        "/api/status",
        {
            "presets": [{"name": "gate", "source_modes": ["tree"], "inputs": []}],
            "display_timezone": "Asia/Seoul",
            "server": {"shelf_storage": doc()},
            "pools": [],
        },
    )
    yield f
    f.close()


@pytest.fixture
def served(tmp_path, monkeypatch):
    """`worker_binaries_dir` 가 있는 진짜 서버. target 은 이 시험의 것으로 고정한다."""
    home = tmp_path / "home"
    (home / ".local" / "share").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))  # 워커의 기본 data_dir 이 진짜 홈에 가지 않게
    folder = tmp_path / "binaries"
    folder.mkdir()
    srv = make_server(tmp_path / "srv", worker_binaries_dir=str(folder))
    srv.folder = folder  # type: ignore[attr-defined]
    srv.url = f"http://127.0.0.1:{srv.port}"  # type: ignore[attr-defined]
    monkeypatch.setattr(wb, "host_target", lambda: TARGET)
    yield srv
    srv.close()


@pytest.fixture
def versions(monkeypatch):
    """`--version` 의 답을 경로마다 정한다. 기본은 이 설치의 버전."""
    answers: dict[str, str] = {}
    seen: list[str] = []

    def answer(path):
        seen.append(str(path))
        return answers.get(str(path), __version__)

    monkeypatch.setattr(worker_launch, "binary_version", answer)
    return answers


def cache_workers() -> Path:
    return follow.cache_root() / "workers"


def cached_files() -> list[Path]:
    root = cache_workers()
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else []


def rust_toml(tmp_path: Path, url: str, extra: str = "") -> Path:
    return write_toml(tmp_path, f'implementation = "rust"\nserver = "{url}"\n{extra}')


def start(monkeypatch, capsys, cfg: Path, *, token: str) -> tuple[int, str, FakeExec]:
    monkeypatch.setenv("RCM_WORKER_TOKEN", token)
    fake_exec = FakeExec()
    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], fake_exec)
    return code, capsys.readouterr().err, fake_exec


# ── 서버의 라우트 (RW22 · RW20 (a) · RW30) ────────────────────────────────────────────────


def test_rw22_a_the_route_serves_this_version_s_rcmw_with_its_sha256(served):
    data = fake_bytes()
    sha = stage(served.folder, data)
    status, headers, body = served.req("GET", f"/worker/binary/{TARGET}", token=WORKER, raw=True)
    assert status == 200, body
    assert body == data
    h = {k.lower(): v for k, v in headers.items()}
    assert h[wb.SHA_HEADER.lower()] == sha
    assert h[wb.VERSION_HEADER.lower()] == __version__
    assert h["content-length"] == str(len(data))
    assert h["content-type"] == "application/octet-stream"
    status, headers, body = served.req("HEAD", f"/worker/binary/{TARGET}", token=WORKER, raw=True)
    assert status == 200 and body == b""


@pytest.mark.parametrize("case", ["unset", "no_version", "not_in_sums", "server_moved_on"])
def test_rw20_a_rw22_the_route_answers_404_no_worker_binary_when_this_version_has_none(
    served, case
):
    data = fake_bytes()
    if case == "unset":
        served.cfg.server.worker_binaries_dir = ""
        stage(served.folder, data)
    elif case == "not_in_sums":
        stage(served.folder, data, sums=f"{'0' * 64}  other/rcmw\n")
    elif case == "server_moved_on":
        stage(served.folder, data)  # 옛 버전 것만 있다 — 서버는 자기 버전의 것만 내준다
        served.app.version = NEW
    status, _headers, body = served.req("GET", f"/worker/binary/{TARGET}", token=WORKER, raw=True)
    assert status == 404, body
    doc = json.loads(body)
    assert doc["code"] == wb.NO_BINARY_CODE, doc
    if case == "server_moved_on":
        stage(served.folder, data, version=NEW)
        status, headers, body = served.req(
            "GET", f"/worker/binary/{TARGET}", token=WORKER, raw=True
        )
        assert status == 200 and body == data
        assert {k.lower(): v for k, v in headers.items()}[wb.VERSION_HEADER.lower()] == NEW


def test_rw22_the_route_needs_a_worker_token(served):
    stage(served.folder, fake_bytes())
    status, _h, _b = served.req("GET", f"/worker/binary/{TARGET}", raw=True)
    assert status == 401
    status, _h, _b = served.req("GET", f"/worker/binary/{TARGET}", token="alice", raw=True)
    assert status == 403


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "x86_64-apple-darwin", "rcmw"])
def test_rw30_the_route_serves_only_the_published_targets(served, target):
    # Q8 (d) — 증거가 없는 target 의 파일이 폴더에 있어도 내주지 않는다
    stage(served.folder, fake_bytes(), target=target)
    status, _h, body = served.req("GET", f"/worker/binary/{target}", token=WORKER, raw=True)
    assert status == 404, body
    assert json.loads(body)["code"] == wb.NO_BINARY_CODE


def test_rw22_c_sums_are_read_like_sha256sum_writes_them():
    sha = "a" * 64
    text = f"{sha}  aarch64-apple-darwin/rcmw\n{'b' * 64} *other/rcmw\n# note\nbad line\n"
    assert wb.read_sums(text) == {"aarch64-apple-darwin/rcmw": sha, "other/rcmw": "b" * 64}


# ── 서버 머신 `rcm check` 의 `local rcmw` 행 (RW20 (a)) ───────────────────────────────────


def test_rw20_a_local_rcmw_row_is_absent_warn_or_ok(tmp_path):
    cfg = ServerConfig()
    assert wb.local_rcmw_row(cfg) is None  # 키가 없으면 행이 없다 — Rust 를 안 쓰는 서버
    folder = tmp_path / "binaries"
    cfg.server.worker_binaries_dir = str(folder)
    assert wb.local_rcmw_row(cfg) == (
        "local rcmw",
        None,
        f"no rcmw {__version__} for {TARGET} in {folder} — Rust workers will run the Python worker",
    )
    stage(folder, fake_bytes())
    assert wb.local_rcmw_row(cfg) == ("local rcmw", True, f"{__version__} · {TARGET} · {folder}")


def test_rw20_a_rcm_check_warns_with_the_route_and_keeps_its_exit_code(
    check_fake, tmp_path, capsys, monkeypatch
):
    # 라우트와 행이 같은 폴더 · 같은 함수로 판정한다: 404 일 때 warn, 놓으면 함께 ok/200
    plain = write_config(tmp_path)
    base_code, out, _ = run(capsys, ["check", "--config", str(plain)])
    assert row_of(out, "local rcmw") is None, out
    folder = tmp_path / "binaries"
    folder.mkdir()
    cfg = write_config(tmp_path, extra=f'worker_binaries_dir = "{folder}"')
    srv = make_server(tmp_path / "srv", worker_binaries_dir=str(folder))
    try:
        code, out, _ = run(capsys, ["check", "--config", str(cfg)])
        row = row_of(out, "local rcmw")
        assert row is not None and row[0] == "warn", out
        assert f"no rcmw {__version__} for {TARGET} in {folder}" in row[1]
        assert code == base_code, out  # warn 은 실패가 아니다
        assert srv.req("GET", f"/worker/binary/{TARGET}", token=WORKER, raw=True)[0] == 404
        stage(folder, fake_bytes())
        code, out, _ = run(capsys, ["check", "--config", str(cfg)])
        assert row_of(out, "local rcmw") == ("ok", f"{__version__} · {TARGET} · {folder}"), out
        assert code == base_code
        assert srv.req("GET", f"/worker/binary/{TARGET}", token=WORKER, raw=True)[0] == 200
    finally:
        srv.close()


# ── 앞단이 받아 두고 exec 한다 (RW22 · Q3 (a)) ─────────────────────────────────────────────


def test_rw22_the_front_fetches_the_served_rcmw_into_a_0700_cache_and_execs_it(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran
):
    data = fake_bytes()
    sha = stage(served.folder, data)
    cfg = rust_toml(tmp_path, served.url)
    token = served.tokens[WORKER]
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=token)
    want = cache_workers() / sha[:16] / "rcmw"
    assert code == 0, err
    assert [c[0] for c in fake_exec.calls] == [str(want)], err
    assert want.read_bytes() == data
    for d in (follow.cache_root(), cache_workers(), want.parent):
        assert stat.S_IMODE(os.stat(d).st_mode) == 0o700, d
    assert os.access(want, os.X_OK)
    assert cached_files() == [want]  # 받다 남은 임시 파일이 없다
    assert py_ran == []
    assert token not in err
    first = os.stat(want)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=token)
    assert code == 0 and [c[0] for c in fake_exec.calls] == [str(want)], err
    assert (os.stat(want).st_ino, os.stat(want).st_mtime_ns) == (first.st_ino, first.st_mtime_ns)


def test_rw22_worker_check_fetches_and_shows_the_served_rcmw(
    monkeypatch, tmp_path, capsys, front, served, versions
):
    data = fake_bytes()
    sha = stage(served.folder, data)
    cfg = rust_toml(tmp_path, served.url, 'pool = "linux"\n')
    monkeypatch.setenv("RCM_WORKER_TOKEN", served.tokens[WORKER])
    code = cli.main(["worker", "--config", str(cfg), "--check"])
    out = capsys.readouterr().out
    want = cache_workers() / sha[:16] / "rcmw"
    assert f"ok   rust binary   {want} · v{__version__}" in out, out
    assert code == 0, out


def test_rw20_a_q4_a_404_no_worker_binary_runs_the_python_worker_with_one_line(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran
):
    cfg = rust_toml(tmp_path, served.url)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    line = f"rcm: no rcmw {__version__} for {TARGET} on the server — running the Python worker"
    assert err.count(line) == 1, err
    assert fake_exec.calls == []
    assert py_ran == [1]
    assert code == 0
    assert cached_files() == []


def test_rw22_c_a_wrong_sha256_leaves_nothing_and_stops_with_exit_2(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran
):
    # 결정 362 · 365 — sha256 이 틀리면 캐시에 아무것도 남지 않고, Python 으로 물러나지 않는다
    stage(served.folder, fake_bytes(), sums=f"{'0' * 64}  {TARGET}/rcmw\n")
    cfg = rust_toml(tmp_path, served.url)
    token = served.tokens[WORKER]
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=token)
    assert code == 2, err
    assert "sha256" in err and "does not match" in err, err
    assert fake_exec.calls == [] and py_ran == []
    assert cached_files() == []
    assert "Traceback" not in err and token not in err


def test_rw22_c_a_binary_over_the_size_limit_is_refused(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran
):
    stage(served.folder, fake_bytes())
    monkeypatch.setattr(wb, "MAX_BINARY_BYTES", 100)
    cfg = rust_toml(tmp_path, served.url)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    assert code == 2, err
    assert "larger than 100 bytes" in err, err
    assert fake_exec.calls == [] and py_ran == [] and cached_files() == []


@pytest.mark.parametrize("mode", [0o777, 0o755, 0o750])
def test_rw22_c_a_cache_folder_that_is_not_0700_is_refused(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran, mode
):
    stage(served.folder, fake_bytes())
    workers = cache_workers()
    workers.mkdir(parents=True)
    workers.chmod(mode)
    cfg = rust_toml(tmp_path, served.url)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    assert code == 2, err
    assert f"{workers} is not 0700" in err, err
    assert fake_exec.calls == [] and py_ran == [] and cached_files() == []


def test_rw22_d_a_served_binary_for_another_arch_stops_with_exit_2(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran
):
    stage(served.folder, fake_bytes(OTHER_ARCH))
    cfg = rust_toml(tmp_path, served.url)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    assert code == 2, err
    assert f"is built for {OTHER_ARCH}" in err, err
    assert fake_exec.calls == [] and py_ran == []


def test_rw22_d_a_cached_binary_without_the_exec_bit_stops_with_exit_2(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran
):
    sha = stage(served.folder, fake_bytes())
    cfg = rust_toml(tmp_path, served.url)
    token = served.tokens[WORKER]
    assert start(monkeypatch, capsys, cfg, token=token)[0] == 0
    cached = cache_workers() / sha[:16] / "rcmw"
    cached.chmod(0o600)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=token)
    assert code == 2, err
    assert "is not executable" in err, err
    assert fake_exec.calls == [] and py_ran == []


def test_rw21_a_served_rcmw_of_another_version_is_not_fetched(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran
):
    # 따라가지 않는 앞단(설치본 고정)이 다른 버전의 서버를 만났다 — 그 버전의 rcmw 는 이 앞단이
    # 넘기는 문서와 맞지 않는다. 받지 않고 Python 의 409 문장 · 꼬리와 같은 꼴로 종료 2
    stage(served.folder, fake_bytes(), version=NEW)
    served.app.version = NEW
    monkeypatch.setenv(follow.ENV_MODE, "installed")
    cfg = rust_toml(tmp_path, served.url)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    assert code == 2, err
    want = (
        f"rcm: worker version {__version__}, server {NEW} — install the same release · "
        f"not following ({follow.ENV_MODE}=installed)"
    )
    assert want in err, err
    assert fake_exec.calls == [] and py_ran == [] and cached_files() == []


# ── 가짜 서버: 잘린 받기 · 리다이렉트 (RW22 (c)) ─────────────────────────────────────────


class Canned:
    """요청 머리를 읽고 정한 바이트를 보낸 뒤 닫는 TCP 자리. 받은 요청 줄을 남긴다."""

    def __init__(self, answer: bytes) -> None:
        self.answer = answer
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.requests: list[bytes] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(5)
                head = b""
                try:
                    while b"\r\n\r\n" not in head:
                        piece = conn.recv(4096)
                        if not piece:
                            break
                        head += piece
                    self.requests.append(head.split(b"\r\n", 1)[0])
                    conn.sendall(self.answer)
                except OSError:
                    pass

    def close(self) -> None:
        self._stop.set()
        self._thread.join(2)
        self.sock.close()


HEALTH = json.dumps({"ok": True, "version": __version__}).encode()


def canned_binary(body: bytes, *, length: int, sha: str) -> bytes:
    head = (
        "HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n"
        f"Content-Length: {length}\r\n{wb.SHA_HEADER}: {sha}\r\n"
        f"{wb.VERSION_HEADER}: {__version__}\r\nConnection: close\r\n\r\n"
    )
    return head.encode() + body


def test_rw22_c_a_truncated_download_stops_with_exit_2(
    monkeypatch, tmp_path, capsys, front, versions, py_ran
):
    monkeypatch.setattr(wb, "host_target", lambda: TARGET)
    data = fake_bytes()
    full = hashlib.sha256(data).hexdigest()
    srv = Canned(canned_binary(data[:1000], length=len(data), sha=full))
    try:
        cfg = rust_toml(tmp_path, srv.url)
        code, err, fake_exec = start(monkeypatch, capsys, cfg, token="tok-truncated")
    finally:
        srv.close()
    assert code == 2, err
    assert f"truncated: got 1000 of {len(data)} bytes" in err, err
    assert fake_exec.calls == [] and py_ran == [] and cached_files() == []
    assert "Traceback" not in err and "tok-truncated" not in err


def test_rw22_c_a_redirect_is_not_followed_and_the_token_stays(
    monkeypatch, tmp_path, capsys, front, versions, py_ran
):
    monkeypatch.setattr(wb, "host_target", lambda: TARGET)
    other = Listener()
    answer = (
        f"HTTP/1.1 302 Found\r\nLocation: {other.url}/worker/binary/{TARGET}\r\n"
        "Content-Length: 0\r\nConnection: close\r\n\r\n"
    ).encode()
    srv = Canned(answer)
    try:
        cfg = rust_toml(tmp_path, srv.url)
        code, err, fake_exec = start(monkeypatch, capsys, cfg, token="tok-redirect")
        assert other.connections == 0  # 토큰이 다른 자리로 가지 않았다
    finally:
        srv.close()
        other.close()
    assert code == 2, err
    assert "answered 302" in err and "does not follow redirects" in err, err
    assert fake_exec.calls == [] and py_ran == [] and cached_files() == []
    assert "tok-redirect" not in err


# ── target 판정 (RW22 (b) · RW30) ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "plat, machine, translated, want",
    [
        ("darwin", "arm64", False, "aarch64-apple-darwin"),
        ("darwin", "x86_64", True, "aarch64-apple-darwin"),  # Rosetta 아래 — 기계는 arm64
        ("darwin", "x86_64", False, "x86_64-apple-darwin"),
        ("darwin", "x86_64", None, "x86_64-apple-darwin"),
        ("linux", "x86_64", None, "x86_64-unknown-linux-gnu"),
        ("linux", "aarch64", None, "aarch64-unknown-linux-gnu"),
        ("linux", "arm64", None, "aarch64-unknown-linux-gnu"),
        ("freebsd", "amd64", None, None),
        ("linux", "riscv64", None, None),
    ],
)
def test_rw22_b_the_target_follows_uname_and_rosetta(plat, machine, translated, want):
    assert wb.target_for(plat, machine, translated) == want


def test_rw30_only_macos_arm64_is_published():
    assert wb.SERVED_TARGETS == ("aarch64-apple-darwin",)


def test_rw30_a_machine_with_no_published_target_stops_with_exit_2(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran
):
    monkeypatch.setattr(wb, "host_target", lambda: "x86_64-unknown-linux-gnu")
    stage(served.folder, fake_bytes(), target="x86_64-unknown-linux-gnu")
    cfg = rust_toml(tmp_path, served.url)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    assert code == 2, err
    assert "no rcmw is published for x86_64-unknown-linux-gnu" in err, err
    assert fake_exec.calls == [] and py_ran == [] and cached_files() == []


# ── 404 `no_worker_binary` 밖의 실패는 Python 으로 물러나지 않는다 (RW22 (c) · 결정 362 · 365) ──


def json_answer(status: int, body: bytes) -> bytes:
    head = (
        f"HTTP/1.1 {status} X\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    )
    return head.encode() + body


class Routed(Canned):
    """경로마다 답이 다른 `Canned` — `/api/health` 는 이 버전의 health, 바이너리 라우트는 시험이
    정한 바이트, 그 밖은 404."""

    def __init__(self, binary_answer: bytes) -> None:
        self.binary_answer = binary_answer
        super().__init__(b"")

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            with conn:
                conn.settimeout(5)
                head = b""
                try:
                    while b"\r\n\r\n" not in head:
                        piece = conn.recv(4096)
                        if not piece:
                            break
                        head += piece
                    line = head.split(b"\r\n", 1)[0]
                    self.requests.append(line)
                    conn.sendall(self._answer(line))
                except OSError:
                    pass

    def _answer(self, line: bytes) -> bytes:
        if f" {wb.ROUTE}".encode() in line:
            return self.binary_answer
        if b" /api/health" in line:
            return json_answer(200, HEALTH)
        return json_answer(404, b'{"error":"not found"}')

    @property
    def binary_requests(self) -> int:
        return sum(1 for r in self.requests if f" {wb.ROUTE}{TARGET} ".encode() in r)


#: 바이너리 라우트의 실패 — 서버의 404 `no_worker_binary` 가 아닌 것은 모두 종료 2 다
NOT_NO_BINARY = {
    "500": json_answer(500, b'{"error":"internal error"}'),
    "503": json_answer(503, b'{"error":"busy"}'),
    "401": json_answer(401, b'{"error":"unauthorized"}'),
    "403": json_answer(403, b'{"error":"forbidden"}'),
    # 라우트가 없는 서버의 404 — 코드가 없다
    "404_plain": json_answer(404, b'{"error":"not found"}'),
    "404_other_code": json_answer(404, b'{"error":"no such job","code":"no_such_job"}'),
    # 코드 키가 아니라 글에 든 이름
    "404_text": json_answer(404, b'{"error":"no_worker_binary"}'),
    "404_html": json_answer(404, b"<html>no_worker_binary</html>"),
    "404_list": json_answer(404, b'["no_worker_binary"]'),
    # 답 없이 끊김
    "hangup": b"",
}


@pytest.mark.parametrize("case", sorted(NOT_NO_BINARY))
def test_rw22_c_q4_a_only_404_no_worker_binary_falls_back_other_failures_stop_with_exit_2(
    monkeypatch, tmp_path, capsys, front, versions, py_ran, case
):
    # 「Python 으로 도는 길은 하나뿐」 — 5xx · 401 · 403 · 다른 코드의 404 · 끊김은 Python 워커로
    # 물러나지 않고 한 줄과 종료 2 다. 서버에 바이너리 라우트를 실제로 물은 뒤의 판정이다
    monkeypatch.setattr(wb, "host_target", lambda: TARGET)
    srv = Routed(NOT_NO_BINARY[case])
    try:
        cfg = rust_toml(tmp_path, srv.url)
        code, err, fake_exec = start(monkeypatch, capsys, cfg, token="tok-failure")
        asked = srv.binary_requests
    finally:
        srv.close()
    assert asked >= 1, srv.requests
    assert code == 2, err
    assert py_ran == [], err
    assert "running the Python worker" not in err, err
    assert f"cannot get it from {srv.url}" in err, err
    assert fake_exec.calls == [] and cached_files() == []
    assert "Traceback" not in err and "tok-failure" not in err


def test_rw22_c_q4_a_an_unreachable_server_stops_with_exit_2_not_python(
    monkeypatch, tmp_path, capsys, front, versions, py_ran
):
    monkeypatch.setattr(wb, "host_target", lambda: TARGET)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    sock.close()  # 아무도 듣지 않는 자리 — 연결 거절
    cfg = rust_toml(tmp_path, url)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token="tok-unreachable")
    assert code == 2, err
    assert py_ran == [] and "running the Python worker" not in err, err
    assert f"cannot get it from {url}: cannot reach the server" in err, err
    assert fake_exec.calls == [] and cached_files() == []
    assert "Traceback" not in err and "tok-unreachable" not in err


def test_rw20_a_q4_a_the_one_fallback_is_a_404_whose_code_is_no_worker_binary(
    monkeypatch, tmp_path, capsys, front, versions, py_ran
):
    # 위 표의 짝 — 같은 가짜 서버가 404 `{"code": "no_worker_binary"}` 로 답하면 Python 워커다
    monkeypatch.setattr(wb, "host_target", lambda: TARGET)
    body = json.dumps({"error": "no worker binary", "code": wb.NO_BINARY_CODE}).encode()
    srv = Routed(json_answer(404, body))
    try:
        cfg = rust_toml(tmp_path, srv.url)
        code, err, fake_exec = start(monkeypatch, capsys, cfg, token="tok-fallback")
    finally:
        srv.close()
    line = f"rcm: no rcmw {__version__} for {TARGET} on the server — running the Python worker"
    assert err.count(line) == 1, err
    assert code == 0 and py_ran == [1] and fake_exec.calls == []


# ── 캐시 폴더: 뿌리 · workers/ · <sha16>/ 의 권한과 소유 (RW22 (c)) ─────────────────────


def _cache_dirs(sha: str, make: tuple[str, ...] = ("root", "workers", "leaf")) -> dict[str, Path]:
    """뿌리 · `workers/` · `<sha16>/` 의 경로. `make` 의 것은 0700 으로 미리 만든다."""
    d = {
        "root": follow.cache_root(),
        "workers": cache_workers(),
        "leaf": cache_workers() / sha[:16],
    }
    for name in make:
        d[name].mkdir(parents=True, exist_ok=True)
        d[name].chmod(0o700)
    return d


@pytest.mark.parametrize(
    "where, mode, says",
    [
        ("root", 0o777, "is writable by others"),
        ("root", 0o770, "is writable by others"),
        ("leaf", 0o755, "is not 0700"),
        ("leaf", 0o777, "is not 0700"),
        ("leaf", 0o750, "is not 0700"),
    ],
)
def test_rw22_c_the_cache_root_and_the_sha_folder_are_checked_too(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran, where, mode, says
):
    sha = stage(served.folder, fake_bytes())
    d = _cache_dirs(sha)
    d[where].chmod(mode)
    cfg = rust_toml(tmp_path, served.url)
    try:
        code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    finally:
        d[where].chmod(0o700)
    assert code == 2, err
    assert f"{d[where]} {says}" in err, err
    assert fake_exec.calls == [] and py_ran == [] and cached_files() == []


@pytest.mark.parametrize("where", ["root", "workers", "leaf"])
def test_rw22_c_a_cache_folder_of_another_user_is_refused(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran, where
):
    # 「0700 · 내 소유」 의 둘째 반 — 폴더의 소유자가 내가 아니면 권한이 0700 이어도 쓰지 않는다.
    # 남의 uid 는 그 경로의 stat 만 바꿔 흉내 낸다(시험 머신에 다른 사용자를 만들 수 없다)
    sha = stage(served.folder, fake_bytes())
    d = _cache_dirs(sha)
    victim = str(d[where])
    real_stat, real_lstat = os.stat, os.lstat

    def foreign(fn):
        def wrapped(path, *args, **kwargs):
            st = fn(path, *args, **kwargs)
            if isinstance(path, (str, os.PathLike)) and os.fspath(path) == victim:
                fields = list(st[:10])
                fields[4] = os.geteuid() + 1  # st_uid
                return os.stat_result(fields)
            return st

        return wrapped

    with monkeypatch.context() as m:
        m.setattr(os, "stat", foreign(real_stat))
        m.setattr(os, "lstat", foreign(real_lstat))
        cfg = rust_toml(tmp_path, served.url)
        code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    assert code == 2, err
    assert f"{victim} belongs to another user" in err, err
    assert fake_exec.calls == [] and py_ran == [] and cached_files() == []


@pytest.mark.parametrize("where", ["workers", "leaf"])
def test_rw22_c_a_symlink_in_place_of_a_cache_folder_is_refused(
    monkeypatch, tmp_path, capsys, front, served, versions, py_ran, where
):
    # 링크가 가리키는 폴더가 0700 · 내 소유여도 링크 자체는 받지 않는다 — 링크는 바꿔칠 수 있다
    sha = stage(served.folder, fake_bytes())
    d = _cache_dirs(sha, ("root",) if where == "workers" else ("root", "workers"))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o700)
    d[where].symlink_to(elsewhere, target_is_directory=True)
    cfg = rust_toml(tmp_path, served.url)
    code, err, fake_exec = start(monkeypatch, capsys, cfg, token=served.tokens[WORKER])
    assert code == 2, err
    assert f"{d[where]} is not a folder" in err, err
    assert fake_exec.calls == [] and py_ran == []
    assert list(elsewhere.iterdir()) == []


# ── 크기 상한은 받은 바이트에도 걸린다 (RW22 (c)) ───────────────────────────────────────


def chunked(data: bytes, piece: int = 512) -> bytes:
    out = b""
    for i in range(0, len(data), piece):
        part = data[i : i + piece]
        out += f"{len(part):x}\r\n".encode() + part + b"\r\n"
    return out + b"0\r\n\r\n"


def binary_head(sha: str, *, length: int | None) -> bytes:
    lines = [
        "HTTP/1.1 200 OK",
        "Content-Type: application/octet-stream",
        f"{wb.SHA_HEADER}: {sha}",
        f"{wb.VERSION_HEADER}: {__version__}",
        "Transfer-Encoding: chunked",
        "Connection: close",
    ]
    if length is not None:
        lines.append(f"Content-Length: {length}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


@pytest.mark.parametrize("declared", [None, 100], ids=["no_length", "lying_length"])
def test_rw22_c_a_stream_past_the_cap_is_refused_whatever_the_length_says(
    monkeypatch, tmp_path, capsys, front, versions, py_ran, declared
):
    # 상한이 선언한 길이에만 걸리면 길이를 빼거나 속인 서버가 상한 넘게 흘려 넣는다. 본문은
    # chunked 라 http.client 가 Content-Length 를 보지 않고 끝까지 읽는다 — sha256 은 그 본문 전체의
    # 것이라 sha256 대조로는 걸러지지 않는다. 상한은 MAX_BINARY_BYTES(여기서 1000), 본문은
    # 4 KiB 넘게
    monkeypatch.setattr(wb, "host_target", lambda: TARGET)
    monkeypatch.setattr(wb, "MAX_BINARY_BYTES", 1000)
    data = fake_bytes()
    assert len(data) > 4000
    sha = hashlib.sha256(data).hexdigest()
    srv = Routed(binary_head(sha, length=declared) + chunked(data))
    try:
        cfg = rust_toml(tmp_path, srv.url)
        code, err, fake_exec = start(monkeypatch, capsys, cfg, token="tok-stream")
        asked = srv.binary_requests
    finally:
        srv.close()
    assert asked >= 1, srv.requests
    assert code == 2, err
    if declared is None:
        assert "the server's answer has no Content-Length" in err, err
    else:
        assert f"the server sent more than the {declared} bytes it announced" in err, err
    assert py_ran == [] and fake_exec.calls == [] and cached_files() == [], err
    assert "Traceback" not in err and "tok-stream" not in err


def test_rw22_c_the_read_loop_stops_past_the_declared_length(tmp_path):
    # 위 시험의 아래층 — 응답 객체가 선언보다 많이 내주면 받기가 그 조각에서 멈추고 임시 파일이
    # 남지 않는다. 읽은 바이트는 선언 + 한 조각을 넘지 않는다
    folder = tmp_path / "leaf"
    folder.mkdir(mode=0o700)
    data = b"x" * (wb.CHUNK * 4)
    pos = {"n": 0}

    class Resp:
        def read1(self, n: int) -> bytes:
            at = pos["n"]
            pos["n"] += n
            return data[at : at + n]

    with pytest.raises(wb.FetchError, match="more than the 100 bytes it announced"):
        wb._download(Resp(), folder, 100, hashlib.sha256(data).hexdigest())
    assert pos["n"] <= wb.CHUNK
    assert list(folder.iterdir()) == []


# ── 문서 잠금 (RW22 「무결성과 신뢰 모델을 문서가 말한다」 · 결정 365 · 371) ───────────────

ROOT = Path(__file__).resolve().parents[1]
DOC_HEAD = "### The worker binary the server hands out: `worker_binaries_dir`"


def _doc_section() -> str:
    text = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
    assert text.count(DOC_HEAD) == 1, "the worker_binaries_dir subsection is gone or doubled"
    body = text.split(DOC_HEAD, 1)[1]
    end = re.search(r"^#{1,3} |^\*\*Following the server's version\.\*\*", body, re.M)
    return body[: end.start()] if end else body


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_rw22_docs_say_the_layout_the_route_and_the_cache_the_code_uses():
    sec = _doc_section()
    flat = _flat(sec)
    assert '[server]\nworker_binaries_dir = "' in sec
    assert f"`GET {wb.ROUTE}{TARGET}`" in sec, "the route the server answers"
    assert f"`404` with the code `{wb.NO_BINARY_CODE}`" in flat
    assert f"{wb.SUMS_NAME}" in sec and f"{TARGET}/{wb.BINARY_NAME}" in sec
    assert f"$XDG_CACHE_HOME/rcm/{wb.CACHE_DIR}/<first 16 characters of the sha256>/rcmw" in flat
    # 내주는 target 은 Q8 (d) 의 하나 — 문서도 그 하나만 말한다
    assert wb.SERVED_TARGETS == (TARGET,) and "Only macOS on Apple silicon" in flat


def test_rw22_docs_say_the_trust_model_and_the_integrity_limits():
    flat = _flat(_doc_section())
    # 신뢰 모델(F25): 서버가 준 코드를 실행하고, sha256 은 깨짐을 잡을 뿐 만든 이를 증명하지 않는다
    assert "the worker runs code its server hands out" in flat
    assert "it does not prove who built the file" in flat
    assert "signature" not in flat.lower()  # 「서명 검증」 을 약속하지 않는다
    # 크기 상한은 코드의 값 그대로다
    assert wb.MAX_BINARY_BYTES == 64 * 1024 * 1024
    assert "refuses an answer over 64 MiB" in flat
    for rule in (
        "its own and `0700`",
        "a short download",
        "a sha256 that does not match",
        "does not follow a redirect, so the token never goes to another host",
        "stops the worker with exit 2 and one line; it does not fall back to the Python worker",
    ):
        assert rule in flat, rule


def test_rw20_a_rw22_docs_quote_the_fallback_line_and_the_check_rows_as_printed(tmp_path):
    flat = _flat(_doc_section())
    # Q4 (a) 의 줄 — 문서의 예 버전을 이 설치의 버전으로 바꾸면 앞단이 찍는 줄과 같다
    m = re.search(
        r"`rcm: no rcmw (\d+\.\d+\.\d+) for (\S+) on the server — running the Python worker`", flat
    )
    assert m is not None, "the Python fallback line"
    assert m.group(2) == TARGET
    # 404 `no_worker_binary` 만이 그 줄의 길이다
    assert f"The one exception is the server's `404 {wb.NO_BINARY_CODE}`" in flat
    # `rcm check` 의 두 행은 `local_rcmw_row` 의 글 틀과 같다
    sec = _doc_section()
    cfg = ServerConfig()
    cfg.server.worker_binaries_dir = str(tmp_path / "b")
    name, ok, warn = wb.local_rcmw_row(cfg)  # type: ignore[misc]
    assert ok is None
    doc_warn = re.search(r"^warn\s+local rcmw\s+(.+)$", sec, re.M)
    doc_ok = re.search(r"^ok\s+local rcmw\s+(.+)$", sec, re.M)
    assert name == "local rcmw" and doc_warn and doc_ok, sec
    want_warn = warn.replace(__version__, m.group(1)).replace(
        str(tmp_path / "b"), "/…/worker-binaries"
    )
    assert doc_warn.group(1).strip() == want_warn
    stage(tmp_path / "b", fake_bytes())
    _, ok, text = wb.local_rcmw_row(cfg)  # type: ignore[misc]
    assert ok is True
    want_ok = text.replace(__version__, m.group(1)).replace(
        str(tmp_path / "b"), "/…/worker-binaries"
    )
    assert doc_ok.group(1).strip() == want_ok
    assert "the exit code does not change" in flat and "there is no row when" in flat


def test_rw22_the_example_and_the_template_carry_the_key_and_the_changelog_names_it():
    key = '# worker_binaries_dir = "~/.local/share/rcm/worker-binaries"'
    texts = [
        (ROOT / "examples" / "server.toml").read_text(encoding="utf-8"),
        (ROOT / "src" / "remote_ci_monitor" / "templates" / "server.toml").read_text(
            encoding="utf-8"
        ),
    ]
    blocks = []
    for text in texts:
        assert text.count(key) == 1
        at = text.index(key)
        blocks.append(text[at : text.index("\n\n", at)])
    assert blocks[0] == blocks[1], "the example and the template say the same"
    assert f"<version>/{TARGET}/rcmw and <version>/{wb.SUMS_NAME}" in blocks[0]
    assert "Unset: Rust workers run the Python worker" in blocks[0]
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = changelog.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    assert "`[server] worker_binaries_dir`" in unreleased
    assert "docs/configuration.md#the-worker-binary-the-server-hands-out-worker_binaries_dir" in (
        unreleased
    )


def test_rw22_plan_s_dependency_rule_is_the_q10_a_sentence():
    # RW22 「PLAN 결정 8 의 『런타임 의존성 0』 이 Q10 (a) 의 문장으로 갱신된다」(결정 371, E2)
    plan = (ROOT / "PLAN.md").read_text(encoding="utf-8")
    assert "**의존성 원칙**: Python 패키지(wheel)는 런타임 의존성 0 그대로다" in plan, (
        "PLAN's dependency rule"
    )
    assert (
        "원격 워커의 Rust 바이너리 `rcmw` 는 별도 산출물이고 `rust/Cargo.lock` 에 고정한 "
        "허용 목록의 크레이트만 정적으로 넣는다(M5u 결정 368 · 371)" in plan
    )
    assert re.search(r"^\| 8 \| 언어·런타임 \| [^\n]*원격 워커 바이너리는 Rust", plan, re.M)
