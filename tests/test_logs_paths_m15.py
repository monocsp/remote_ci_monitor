"""M15 PR4 — 같은 git_ref 잡의 로그는 어디서 돌았든 같은 바이트이고, `rcm logs N` 은 끝까지 읽는다.

명세 `docs/m15-workplan.md` §4.5, 행 RQ18 · RQ31 · RQ32 · RQ64 · RQ65 · RQ66 · RQ67, 결정 737 · 738.

- 자재화 줄(`[rcm] fetching …`, `[rcm] checked out <sha7>`)은 원격 워커(Python · Rust)도
  서버 잡 로그로 보낸다(RQ32 · RQ64 · RQ66. Rust 쪽은 cargo 시험을 감싸는 RQ32 · RQ67).
- `rcm logs N`(`--follow` 없이)은 4 MiB 에서 끊지 않고, 빈 읽기 또는 앞으로 가지 않는 다음
  offset 에서 멈춘다(RQ31 · RQ65).
- 찾기 줄 `server: found …` 는 stderr 이고 `rcm logs` 의 stdout 은 로그 바이트뿐이다(RQ18.
  오늘 동작을 잠그는 행이라 기준 커밋에서도 초록이다. RQ65 (a) 도 같다).

모든 단언은 서버가 받은 것(서버 데이터 폴더의 `jobs/N/log.txt`)이나 CLI 의 stdout · stderr ·
종료 코드 · 요청 기록으로 한다. 워커 내부(`_materialize`, `_RemoteObserver`)는 부르지 않는다.

구현 전의 빨간 까닭: 원격 잡의 서버 로그에 `[rcm]` 줄이 없다(RQ32 · RQ64 · RQ66),
`rcm logs` 가 4 MiB 에서 끊고 작은 로그도 한 번만 읽는다(RQ31), 같은 offset 이 돌아와도
한 번 더 읽지 않는다(RQ65 b), `worker::tests::rq32_` 라는 cargo 시험이 아직 없다(RQ32 Rust).
"""

from __future__ import annotations

import http.client
import json
import subprocess
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import rust_tool
from gitrepo import HELLO, build_remote
from remote_ci_monitor import cli
from remote_ci_monitor import client as client_mod
from test_e2e_worker import (
    DEPLOY_SCRIPT,
    RCM,
    WORKER_TOML,
    Stack,
    WorkerProc,
    last_json,
    needs_git,
    rcm,
)

needs_cargo = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

#: 4 MiB(서버가 한 번에 주는 상한) + 1 KiB
BIG = 4 * 1024 * 1024 + 1024
#: 기준 커밋 `9043420d` 에서 `printf 'one\ntwo\n'` 잡의 `rcm logs N` stdout — 한 번 돌려 얻은 바이트
SMALL_AT_BASE = b"one\ntwo\n"

BIG_ARGV = ["sh", "-c", f"head -c {BIG} /dev/zero | tr '\\0' a"]
SMALL_ARGV = ["sh", "-c", "printf 'one\\ntwo\\n'"]

EXTRA_PRESETS = (
    "\n[[presets]]\n"
    'name = "big"\n'
    f"argv = {json.dumps(BIG_ARGV)}\n"
    "timeout_seconds = 60\n"
    "\n[[presets]]\n"
    'name = "small"\n'
    f"argv = {json.dumps(SMALL_ARGV)}\n"
    "timeout_seconds = 60\n"
    "\n[[presets]]\n"
    'name = "empty"\n'
    'argv = ["true"]\n'
    "timeout_seconds = 60\n"
)

HERE_PRESET = (
    "\n[[presets]]\n"
    'name = "deploy-here"\n'
    f"argv = {json.dumps(['sh', '-c', DEPLOY_SCRIPT])}\n"
    'source_modes = ["git_ref"]\n'
    'repo = "app"\n'
    "timeout_seconds = 60\n"
)


# ── 대역 서버 ────────────────────────────────────────────────────────────────────────────────

Reply = tuple[int, dict[str, str], bytes]


class Stub:
    """요청을 기록하고 `route(path)` 가 돌려준 (상태, 머리글, 본문)으로 답하는 HTTP 서버."""

    def __init__(self, route: Callable[[str], Reply]):
        self.requests: list[tuple[str, str]] = []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                stub.requests.append(("GET", self.path))
                status, headers, body = route(self.path)
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: Any) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def count(self, prefix: str) -> int:
        return sum(1 for _, p in self.requests if p.startswith(prefix))


def jreply(doc: Any, status: int = 200) -> Reply:
    return status, {"Content-Type": "application/json"}, json.dumps(doc).encode()


def chunk(body: bytes, nxt: int | None, more: bool = False) -> Reply:
    headers = {"Content-Type": "text/plain"}
    if nxt is not None:
        headers["X-RCM-Next-Offset"] = str(nxt)
        headers["X-RCM-More"] = "1" if more else "0"
    return 200, headers, body


@pytest.fixture
def stubs():
    made: list[Stub] = []

    def make(route: Callable[[str], Reply]) -> Stub:
        stub = Stub(route)
        made.append(stub)
        return stub

    yield make
    for stub in made:
        stub.close()


@pytest.fixture
def clean_client(monkeypatch, tmp_path):
    """개발자의 client.toml · RCM_* 가 끼어들지 않는 CLI 환경(in-process)."""
    home = tmp_path / "clienthome"
    home.mkdir()
    cwd = tmp_path / "clientcwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("HOME", str(home))
    for var in ("XDG_CONFIG_HOME", "RCM_LABEL", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    return home


def main_args(argv: list[str]) -> int:
    try:
        return cli.main(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2


# ── RQ18 — 찾기 줄은 stderr, `rcm logs` stdout 은 로그 바이트뿐 (오늘 동작을 잠근다) ─────────────

FOUND = "server: found lab ({ip}:{port}) on this network"


def test_rq18_found_line_goes_to_stderr_once_and_logs_stdout_is_only_log_bytes(
    stubs, clean_client, monkeypatch, capsysbinary
):
    """RQ18 — 기준 커밋에서도 초록이다(오늘의 동작을 잠그는 행).

    짝지지 않은 `auto` 는 토큰이 있으면 찾기 전에 거절되므로(A7) 「찾기 줄이 뜨고 로그도
    받는」 명령은 없다. 그래서 세 가지를 따로 잠근다.
    (1) 서버를 직접 준 `rcm logs` — stdout 은 로그 바이트뿐이고 불완전 안내 줄은 stderr,
        재사용 잡은 종료 2 와 기존 문구.
    (2) `auto` + 토큰 없음 — 찾기 줄은 명령마다 stderr 에 한 번, stdout 에는 없다.
    (3) `auto` + 토큰 — 거절문은 stderr 이고 stdout 은 비었다."""

    def route(path: str) -> Reply:
        if path == "/jobs/7/log?offset=0":
            return chunk(b"line-a\nline-b\n", 14)
        if path == "/jobs/7/log?offset=14":
            return chunk(b"", 14)
        if path.split("?")[0] == "/jobs/7":
            return jreply({"id": 7, "state": "succeeded", "log_complete": False})
        if path.startswith("/jobs/8/log"):
            return jreply(
                {"error": "reused", "code": "log_reused", "reused_from": {"job_id": 5}}, 404
            )
        if path == "/api/status":
            return jreply({"presets": [], "pools": [], "server": {"workers": []}})
        return jreply({}, 404)

    stub = stubs(route)
    monkeypatch.setenv("RCM_TOKEN", "tok-for-the-stub")

    # (1) 서버를 직접 준다
    monkeypatch.setenv("RCM_SERVER", stub.url)
    capsysbinary.readouterr()
    code = main_args(["logs", "7"])
    cap = capsysbinary.readouterr()
    assert code == 0, cap.err
    assert cap.out == b"line-a\nline-b\n"
    assert b"server: found" not in cap.out and b"server: found" not in cap.err
    assert b"#7 log incomplete" in cap.err and b"#7 log incomplete" not in cap.out
    code = main_args(["logs", "8"])
    cap = capsysbinary.readouterr()
    assert code == 2 and cap.out == b""
    assert b"job #8 reused #5's result; its log is job #5's" in cap.err

    # (2) auto + 토큰 없음 — 찾기 줄은 명령마다 stderr 에 한 번
    found = SimpleNamespace(
        name="lab",
        host="lab.local.",
        port=stub.port,
        ips=("127.0.0.1",),
        address=stub.url,
        version="0.0.0",
        lanes=1,
    )
    monkeypatch.setattr(cli, "discover", lambda *a, **k: [found])
    monkeypatch.setenv("RCM_SERVER", "auto")
    monkeypatch.delenv("RCM_TOKEN")
    line = FOUND.format(ip="127.0.0.1", port=stub.port).encode()
    for argv in (["logs", "7"], ["presets"]):
        code = main_args(argv)
        cap = capsysbinary.readouterr()
        assert cap.err.count(line) == 1, (argv, cap.err)
        assert b"server: found" not in cap.out, (argv, cap.out)
        if argv[0] == "logs":
            assert code == 2 and cap.out == b""  # 토큰이 없어 로그를 받지 않는다
        else:
            assert code == 0, cap.err

    # (3) auto + 토큰 — 짝지지 않은 클라이언트는 찾기 전에 거절된다
    monkeypatch.setenv("RCM_TOKEN", "tok-for-the-stub")
    code = main_args(["logs", "7"])
    cap = capsysbinary.readouterr()
    assert code == 2 and cap.out == b""
    assert b"needs a paired client" in cap.err


# ── RQ31 — `rcm logs N` 은 끝난 잡의 로그를 4 MiB 에서 끊지 않고 끝까지 읽는다 ───────────────────


class LogLab:
    """서버 하나(워커 없음, 로컬 레인) + 요청 기록. 프리셋은 이 파일의 것을 덧붙인다."""

    def __init__(self, tmp_path: Path, extra: str = "", *, repo_url: str | None = None):
        self.stack = Stack(tmp_path, repo_url=repo_url)
        cfg = self.stack.server.config
        cfg.write_text(cfg.read_text() + extra)
        self.tree = tmp_path / "tree"
        self.tree.mkdir()
        (self.tree / "a.txt").write_text("hello\n")

    def run_job(self, preset: str) -> int:
        jid = self.stack.submit(self.tree, preset)
        assert self.stack.wait_terminal(jid, 60)["state"] == "succeeded"
        return jid

    def log_file(self, jid: int) -> Path:
        return self.stack.server.data_dir / "jobs" / str(jid) / "log.txt"


def record_requests(monkeypatch) -> list[tuple[str, str]]:
    seen: list[tuple[str, str]] = []
    original = client_mod.Client._request

    def spy(self, method, path, *args, **kwargs):
        seen.append((method, path))
        return original(self, method, path, *args, **kwargs)

    monkeypatch.setattr(client_mod.Client, "_request", spy)
    return seen


def logs_via_cli(monkeypatch, capsysbinary, lab_env: dict[str, str], jid: int):
    for key in ("RCM_SERVER", "RCM_TOKEN", "HOME"):
        monkeypatch.setenv(key, lab_env[key])
    for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        if var in lab_env:
            monkeypatch.setenv(var, lab_env[var])
    monkeypatch.delenv("RCM_LABEL", raising=False)
    capsysbinary.readouterr()
    seen = record_requests(monkeypatch)
    code = main_args(["logs", str(jid)])
    cap = capsysbinary.readouterr()
    reads = [p for m, p in seen if m == "GET" and p.startswith(f"/jobs/{jid}/log")]
    return code, cap.out, cap.err, reads


@pytest.mark.slow
def test_rq31_logs_reads_a_finished_log_past_4_mib_to_the_end(tmp_path, monkeypatch, capsysbinary):
    lab = LogLab(tmp_path, EXTRA_PRESETS)
    try:
        lab.stack.server.start()
        jid = lab.run_job("big")
        on_disk = lab.log_file(jid).read_bytes()
        assert len(on_disk) >= BIG, len(on_disk)  # 잡 끝 줄이 몇 바이트 더 붙는다
        code, out, err, reads = logs_via_cli(monkeypatch, capsysbinary, lab.stack.env, jid)
        assert code == 0, err
        assert len(out) == len(on_disk), f"stdout stopped at {len(out)} of {len(on_disk)} bytes"
        assert out == on_disk
        assert len(reads) == 3, reads
    finally:
        lab.stack.teardown()


@pytest.mark.slow
def test_rq31_small_and_empty_logs_end_after_one_more_read(tmp_path, monkeypatch, capsysbinary):
    lab = LogLab(tmp_path, EXTRA_PRESETS)
    try:
        lab.stack.server.start()
        small = lab.run_job("small")
        code, out, err, reads = logs_via_cli(monkeypatch, capsysbinary, lab.stack.env, small)
        assert code == 0, err
        assert out == SMALL_AT_BASE
        small_reads = reads
        empty = lab.run_job("empty")
        code, out, err, reads = logs_via_cli(monkeypatch, capsysbinary, lab.stack.env, empty)
        assert EMPTY_AT_BASE_CODE == code and out == EMPTY_AT_BASE_OUT, (code, out, err)
        assert len(reads) == EMPTY_AT_BASE_READS, reads
        assert len(small_reads) == 2, small_reads  # 바이트가 있는 읽기, 그리고 빈 읽기
    finally:
        lab.stack.teardown()


#: 기준 커밋에서 `true` 잡의 `rcm logs N` — 한 번 돌려 얻은 상수
EMPTY_AT_BASE_CODE = 0
EMPTY_AT_BASE_OUT = b""
EMPTY_AT_BASE_READS = 1


# ── RQ32 · RQ64 — 원격 워커가 자재화 줄을 서버 로그로 보낸다 ─────────────────────────────────────


def git_stack(tmp_path: Path, make_stack, *, extra: str = "") -> tuple[Any, Stack, Path]:
    remote = build_remote(tmp_path)
    st = make_stack(repo_url=remote.url)
    if extra:
        cfg = st.server.config
        cfg.write_text(cfg.read_text() + extra)
    worker_toml = tmp_path / "worker.toml"
    worker_toml.write_text(WORKER_TOML.format(url=remote.url))
    return remote, st, worker_toml


def server_log(st: Stack, jid: int) -> str:
    return (st.server.data_dir / "jobs" / str(jid) / "log.txt").read_text()


@pytest.fixture
def make_stack(tmp_path: Path):
    made: list[Stack] = []

    def factory(*, repo_url: str | None = None) -> Stack:
        st = Stack(tmp_path, repo_url=repo_url)
        made.append(st)
        return st

    yield factory
    for st in made:
        st.teardown()


@needs_git
@pytest.mark.slow
def test_rq32_python_worker_sends_the_materialize_lines_to_the_server(make_stack, tmp_path):
    remote, st, worker_toml = git_stack(tmp_path, make_stack)
    st.start(worker_config=worker_toml)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    out = rcm("run", "deploy", "--ref", "main", "--timeout", "30", env=st.env, cwd=cwd)
    assert out.returncode == 0, out.stderr
    body = last_json(out.stdout)
    jid = body["id"]
    assert body["state"] == "succeeded", body
    sha7 = remote.main[:7]
    log = server_log(st, jid)
    assert log.startswith("[rcm] fetching main from app\n"), log[:300]
    assert log.count(f"[rcm] checked out {sha7}\n") == 1, log[:400]
    assert log.index(f"[rcm] checked out {sha7}\n") < log.index(HELLO), log[:400]
    # 워커 쪽 파일에도 같은 줄이 있다(오늘처럼)
    mine = sorted(st.worker_data.glob(f"**/jobs/{jid}/log.txt"))
    assert mine, f"no worker-side log under {st.worker_data}"
    text = mine[0].read_text()
    assert "[rcm] fetching main from app\n" in text
    assert f"[rcm] checked out {sha7}\n" in text


@needs_cargo
@pytest.mark.slow
def test_rq32_rust_worker_sends_the_materialize_lines_to_the_server(request):
    """cargo 시험 `worker::tests::rq32_worker_git_ref_lines_reach_the_server` 를 돌린다.
    그 시험은 구현자가 `worker.rs` 에 쓴다. 그 이름의 시험이 없으면 통과가 0 이다."""
    passed, output = rust_tool.cargo_test("worker::tests::rq32_", request)
    assert passed >= 1, f"worker::tests::rq32_: {passed} passed\n{output[-3000:]}"


def bytes_of(*argv: str, env: dict[str, str], timeout: float = 60) -> bytes:
    done = subprocess.run([*RCM, *argv], env=env, capture_output=True, timeout=timeout, text=False)
    assert done.returncode == 0, done.stderr
    return done.stdout


@needs_git
@pytest.mark.slow
def test_rq64_local_and_remote_git_ref_logs_are_the_same_on_every_read_path(make_stack, tmp_path):
    remote, st, worker_toml = git_stack(tmp_path, make_stack, extra=HERE_PRESET)
    st.start(worker_config=worker_toml)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    sha7 = remote.main[:7]
    firsts: dict[str, str] = {}
    for preset in ("deploy-here", "deploy"):
        out = rcm("run", preset, "--ref", "main", "--timeout", "30", env=st.env, cwd=cwd)
        assert out.returncode == 0, (preset, out.stderr)
        body = last_json(out.stdout)
        assert body["state"] == "succeeded", body
        jid = str(body["id"])
        on_disk = (st.server.data_dir / "jobs" / jid / "log.txt").read_bytes()
        first = bytes_of("logs", jid, env=st.env)
        again = bytes_of("logs", jid, env=st.env)
        followed = bytes_of("logs", jid, "--follow", env=st.env)
        assert first == again == followed == on_disk, (preset, on_disk[:300])
        text = on_disk.decode()
        firsts[preset] = text.splitlines()[0]
        assert text.count(f"[rcm] checked out {sha7}\n") == 1, (preset, text[:400])
        assert text.index(f"[rcm] checked out {sha7}\n") < text.index(HELLO), (preset, text[:400])
    assert firsts == {
        "deploy-here": "[rcm] fetching main from app",
        "deploy": "[rcm] fetching main from app",
    }


# ── RQ65 — `rcm logs N` 의 멈춤 조건 ────────────────────────────────────────────────────────────


def test_rq65_logs_stops_when_the_offset_header_is_missing(
    stubs, clean_client, monkeypatch, capsysbinary
):
    """(a) 머리글 없는 서버 — 요청한 offset 이 돌아오므로 한 번 읽고 끝난다. 오늘도 1번이라 기준
    커밋에서 초록이다."""

    served: set[str] = set()

    def route(path: str) -> Reply:
        # 한 번 답한 경로(+offset)를 또 읽으면 500 — 멈춤 조건이 빠진 변이는 종료 2 로 끝난다
        if path.startswith("/jobs/7/log"):
            if path in served:
                return jreply({"error": "boom"}, 500)
            served.add(path)
        if path == "/jobs/7/log?offset=0":
            return chunk(b"chunk-1\n", None)
        if path.startswith("/jobs/7/log"):
            return jreply({"error": "boom"}, 500)
        if path.split("?")[0] == "/jobs/7":
            return jreply({"id": 7, "state": "succeeded"})
        return jreply({}, 404)

    stub = stubs(route)
    monkeypatch.setenv("RCM_SERVER", stub.url)
    monkeypatch.setenv("RCM_TOKEN", "t")
    code = main_args(["logs", "7"])
    cap = capsysbinary.readouterr()
    assert code == 0, cap.err
    assert stub.count("/jobs/7/log") == 1, stub.requests
    assert cap.out == b"chunk-1\n"


def test_rq65_logs_stops_when_the_next_offset_does_not_move(
    stubs, clean_client, monkeypatch, capsysbinary
):
    """(b) 첫 응답은 바르고 둘째 응답의 다음 offset 이 요청한 offset(8)과 같다 — 둘째 조각을 찍고
    멈춘다. 셋째 요청(500)에 닿으면 안 된다."""

    served: set[str] = set()

    def route(path: str) -> Reply:
        if path.startswith("/jobs/7/log"):
            if path in served:
                return jreply({"error": "boom"}, 500)
            served.add(path)
        if path == "/jobs/7/log?offset=0":
            return chunk(b"chunk-1\n", 8)
        if path == "/jobs/7/log?offset=8":
            return chunk(b"chunk-2\n", 8)
        if path.startswith("/jobs/7/log"):
            return jreply({"error": "boom"}, 500)
        if path.split("?")[0] == "/jobs/7":
            return jreply({"id": 7, "state": "succeeded"})
        return jreply({}, 404)

    stub = stubs(route)
    monkeypatch.setenv("RCM_SERVER", stub.url)
    monkeypatch.setenv("RCM_TOKEN", "t")
    code = main_args(["logs", "7"])
    cap = capsysbinary.readouterr()
    reads = [p for _, p in stub.requests if p.startswith("/jobs/7/log")]
    assert reads == ["/jobs/7/log?offset=0", "/jobs/7/log?offset=8"], reads
    assert cap.out == b"chunk-1\nchunk-2\n"
    assert code == 0, cap.err


# ── RQ66 — 자재화 줄이 가도 저장소 비밀은 서버로 가지 않는다 ──────────────────────────────────────


class RecordingProxy:
    """워커와 진짜 서버 사이에서 요청(줄 · 머리글 · 본문)을 적고 그대로 넘긴다."""

    def __init__(self, upstream_port: int):
        self.log: list[str] = []
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def _pass(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                proxy.log.append(
                    f"{self.requestline}\n{self.headers}\n{body.decode('utf-8', 'replace')}"
                )
                conn = http.client.HTTPConnection("127.0.0.1", upstream_port, timeout=60)
                headers = {k: v for k, v in self.headers.items() if k.lower() != "host"}
                conn.request(self.command, self.path, body=body or None, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
                self.send_response(resp.status)
                for k, v in resp.getheaders():
                    if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                conn.close()

            do_GET = do_POST = do_PUT = do_DELETE = _pass  # noqa: N815

            def log_message(self, *args: Any) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class ViaProxy:
    """`WorkerProc` 가 서버 대신 쓰는 얇은 껍데기 — 주소만 프록시이고 나머지는 진짜 서버다."""

    def __init__(self, server: Any, url: str):
        self._server = server
        self.url = url
        self.env = server.env
        self.port = server.port

    def get(self, path: str, token: str | None = None):
        return self._server.get(path, token)


APP2 = (
    "\n[[repos]]\n"
    'name = "app2"\n'
    'url = "{url}"\n'
    "\n[[presets]]\n"
    'name = "deploy2"\n'
    'pool = "linux"\n'
    f"argv = {json.dumps(['sh', '-c', DEPLOY_SCRIPT])}\n"
    'source_modes = ["git_ref"]\n'
    'repo = "app2"\n'
    "timeout_seconds = 60\n"
)


@needs_git
@pytest.mark.slow
def test_rq66_python_worker_sends_no_repo_secret_with_the_materialize_lines(make_stack, tmp_path):
    remote = build_remote(tmp_path)
    st = make_stack(repo_url=remote.url)
    cfg = st.server.config
    cfg.write_text(cfg.read_text() + APP2.format(url=remote.url))
    # 비밀은 이어 붙여 만든다(gitleaks 가 시험 파일의 리터럴을 잡지 않게)
    secret1 = "pass" + "word-in-the-url-z"
    secret2 = "tok" + "en-in-a-file-y"
    user = "x-access-token"
    token_file = tmp_path / "token"
    token_file.write_text(secret2)
    cred_url = f"file://{user}:{secret1}@localhost{remote.bare}"
    worker_toml = tmp_path / "worker.toml"
    worker_toml.write_text(
        f'[[repos]]\nname = "app"\nurl = "{cred_url}"\n'
        # token_file 은 https 주소에만 허용된다 — 닿지 않는 주소라 그 잡의 git 은 실패하지만
        # 자재화 줄과 비밀이 서버로 가지 않는 것은 실패해도 같다
        f'\n[[repos]]\nname = "app2"\nurl = "https://localhost:9/app2.git"\n'
        f'token_file = "{token_file}"\n'
    )
    st.server.start()
    proxy = RecordingProxy(st.server.port)
    try:
        worker = WorkerProc(
            ViaProxy(st.server, proxy.url),  # type: ignore[arg-type]
            st.worker_token,
            st.worker_data,
            tmp_path / "worker-p.log",
            config=worker_toml,
        )
        st.workers.append(worker)
        worker.start(st.client_token)
        cwd = tmp_path / "cwd"
        cwd.mkdir()
        jobs: dict[str, int] = {}
        for preset in ("deploy", "deploy2"):
            out = rcm(
                *("run", preset, "--ref", "main", "--no-wait", "--no-join"),
                env=st.env,
                cwd=cwd,
            )
            assert out.returncode == 0, (preset, out.stdout, out.stderr)
            jobs[preset] = int(last_json(out.stdout)["job_id"])
            done = st.wait_terminal(jobs[preset], 60)
            if preset == "deploy":
                assert done["state"] == "succeeded", (done, worker.log_text()[-2000:])
        assert "[rcm] fetching main from app\n" in server_log(st, jobs["deploy"])
        assert "[rcm] fetching main from app2\n" in server_log(st, jobs["deploy2"])
        assert proxy.log, "the proxy saw no request"
        for item in proxy.log:
            for needle in (secret1, secret2, user):
                assert needle not in item, f"{needle} left the worker:\n{item[:500]}"
        for path in (st.server.data_dir / "jobs").rglob("*"):
            if path.is_file():
                text = path.read_bytes().decode("utf-8", "replace")
                for needle in (secret1, secret2, user):
                    assert needle not in text, f"{needle} is in {path}"
    finally:
        proxy.close()


@needs_git
@pytest.mark.slow
def test_rq66_failing_fetch_with_credentials_in_the_url_leaks_nothing_to_the_server_log(
    make_stack, tmp_path
):
    """URL 에 비밀이 든 저장소의 가져오기가 실패해도 `[git] <stderr>` 줄이 서버 잡 로그와
    `rcm logs` 스트림에 비밀을 싣지 않는다."""
    remote = build_remote(tmp_path)
    st = make_stack(repo_url=remote.url)
    cfg = st.server.config
    cfg.write_text(cfg.read_text() + APP2.format(url=remote.url))
    secret = "pass" + "word-in-the-failing-url-q"
    user = "x-access-token"
    bad_url = f"file://{user}:{secret}@localhost{tmp_path}/no-such-repo.git"
    worker_toml = tmp_path / "worker.toml"
    worker_toml.write_text(
        f'[[repos]]\nname = "app"\nurl = "{remote.url}"\n'
        f'\n[[repos]]\nname = "app2"\nurl = "{bad_url}"\n'
    )
    st.start(worker_config=worker_toml)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    out = rcm(*("run", "deploy2", "--ref", "main", "--no-wait", "--no-join"), env=st.env, cwd=cwd)
    assert out.returncode == 0, (out.stdout, out.stderr)
    jid = int(last_json(out.stdout)["job_id"])
    done = st.wait_terminal(jid, 60)
    assert done["state"] != "succeeded", done
    text = server_log(st, jid)
    assert "[rcm] fetching main from app2\n" in text, text[:400]
    streamed = rcm("logs", str(jid), env=st.env, cwd=cwd)
    for needle in (secret, user):
        assert needle not in text, f"{needle} is in the server job log:\n{text[:800]}"
        assert needle not in streamed.stdout, f"{needle} is in the log stream"
    for path in (st.server.data_dir / "jobs").rglob("*"):
        if path.is_file():
            body = path.read_bytes().decode("utf-8", "replace")
            for needle in (secret, user):
                assert needle not in body, f"{needle} is in {path}"


# ── RQ67 — Rust 자격 시험 둘이 자재화 줄 전송 뒤에도 통과한다 ─────────────────────────────────────


@needs_cargo
@pytest.mark.slow
def test_rq67_rust_credential_tests_see_the_materialize_line(request):
    """`worker::tests::rw17_worker_c_` 둘(`…token_file_never_reaches_the_server` ·
    `…credential_in_the_url_never_leaves_git`). 단언을 더하는 일은 구현자가 `worker.rs` 에 한다.
    더하기 전에도 초록이다(plan §4)."""
    passed, output = rust_tool.cargo_test("worker::tests::rw17_worker_c_", request)
    assert passed >= 2, f"worker::tests::rw17_worker_c_: {passed} passed\n{output[-3000:]}"
