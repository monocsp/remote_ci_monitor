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
