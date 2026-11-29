"""Rust 워커(`rcmw run`)의 cargo 시험이 돌고 통과했는지 보고, 바이너리를 앞단과 이어 돌린다.

M5u PR4 · RW10 · RW11 · RW12 · RW21 · RW23 · RW32 (d) · RW35 · RL13 · RL32. cargo 시험은 시나리오
추적에 잡히지 않는다(m5u F35). 그래서 RW 행마다 이 래퍼가 `cargo test --locked -- <이름 접두>`
를 돌리고 「N passed」 가 기대 수 이상인지 단언한다(§7.2). 0 은 실패다.

이 판의 `rcmw run` 은 기동까지다(넘기기 · 기동 등록의 거절 표 · 버전 409 의 다시 실행). 잡 고리는
다음 라운드가 잇는다 — 그때 e2e 매트릭스(`RCM_TEST_WORKER_IMPL=rust`)가 켜진다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import rust_tool

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = Path(__file__).resolve().parents[1]


def ran(request, prefix: str, expected: int) -> None:
    passed, output = rust_tool.cargo_test(prefix, request)
    assert passed >= expected, f"{prefix}: {passed} passed, expected {expected}\n{output[-3000:]}"


@pytest.mark.slow
def test_rw32_d_the_handoff_reader_refuses_what_it_does_not_know(request):
    """RW32 (d) · RW23 — 넘기기 문서의 키 목록이 벡터 `handoff_keys` 와 같고, 모르는 키 ·
    빠진 키 · 틀린 타입은 거절(조용히 무시 0), fd 는 읽고 닫는다."""
    ran(request, "handoff::tests::rw", 6)


@pytest.mark.slow
def test_rw21_the_restart_is_the_handoff_argv_with_the_follow_env_dropped(request):
    """RW21 · 결정 393 — `restart.argv` 로 exec, env 에서 `drop_env` 를 지우고 `stamp_env` 에
    지금을 넣음(Python dict 갱신 순서), 300초 창은 Python `follow.restarted_at` 과 같음."""
    ran(request, "restart::tests::rw21_", 3)


@pytest.mark.slow
def test_rw12_the_http_client_opens_a_connection_per_request_and_never_follows(request):
    """RW12 (a)(b)(d) · RW11 — 요청마다 새 연결 + `Connection: close`, 본문은
    `Content-Length` 로(흐름도), 길이 · EOF · chunked 답, 짧은 답은 오류, 시한, 3xx 는 따르지
    않고 `Location` 으로 가는 연결 0."""
    ran(request, "http::tests::rw1", 8)


@pytest.mark.slow
def test_rw10_rw11_the_worker_client_speaks_pythons_wire(request):
    """RW10 · RW11 — JSON 본문이 Python `json.dumps` 바이트, 세션 id 32자 hex, 등록 키 순서
    + `worker_impl`(Q9 (a)), 오류의 상태 · 문장 · 본문, 2xx 인데 JSON 아님 → 502, 3xx 문장,
    닿지 않음 → 0, `?pool=` 인코딩, `https://` 는 클라이언트가 아님."""
    ran(request, "client::tests::rw", 7)


@pytest.mark.slow
def test_rw11_rl13_rl32_the_start_registration_is_pythons(request):
    """RW11 · RL13 · RL32 · RW35 — 벡터 `refused` 의 register 행(401 · 403 · 짝짓기 거절 ·
    `pool_mismatch` · `protocol_required` 3 · 펜싱 0 · 버전 409), 버전 409 에 따라가면
    `restart` exec(실패는 종료 1), 아니면 종료 2, 300초 창, 틀린 `server_version`, 닿지 않으면
    5초마다, 3xx 는 거절로 끝남."""
    ran(request, "worker::tests::rw11_", 3)
    ran(request, "worker::tests::rl13_", 2)
    ran(request, "worker::tests::rl32_", 3)
    ran(request, "worker::tests::rw21_", 1)


@pytest.mark.slow
def test_rw35_the_rust_worker_registers_with_worker_impl_rust(request):
    """RW35 (보내는 쪽, PR4) — Rust 워커의 등록 본문 끝에 `"worker_impl": "rust"`, 등록
    `version` 은 `rcmw --version`. 서버가 읽고 보이는 쪽은 PR7 이다."""
    ran(request, "worker::tests::rw35_", 1)
    ran(request, "client::tests::rw10_register_", 1)


# ── 바이너리를 앞단과 이어서 ──────────────────────────────────────────────────


class _Recorder(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, status: int, answer: dict):
        self.seen: list[tuple[str, str, dict, bytes]] = []
        self.status = status
        self.answer = answer
        super().__init__(("127.0.0.1", 0), _Handler)


class _Handler(BaseHTTPRequestHandler):
    def _any(self) -> None:
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        srv: _Recorder = self.server  # type: ignore[assignment]
        srv.seen.append((self.command, self.path, dict(self.headers), body))
        data = json.dumps(srv.answer).encode()
        self.send_response(srv.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = _any
    do_POST = _any

    def log_message(self, *_a) -> None:
        pass


@pytest.fixture
def recorder():
    servers: list[_Recorder] = []

    def make(status: int, answer: dict) -> _Recorder:
        srv = _Recorder(status, answer)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return srv

    yield make
    for srv in servers:
        srv.shutdown()
        srv.server_close()


def _clean_env(tmp_path: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("RCM_")}
    env["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
    env["PYTHONPATH"] = str(ROOT / "src")
    return env


@pytest.mark.slow
def test_rw32_d_rcmw_run_exits_2_on_an_unknown_handoff_key_before_any_request(
    request, recorder, tmp_path
):
    """RW32 (d) — 바이너리 그대로: 모르는 키가 든 넘기기 문서면 서버에 요청 0건으로 종료 2."""
    binary = rust_tool.release_binary(request)
    srv = recorder(200, {})
    keys = json.loads((ROOT / "tests/vectors/worker/handoff_keys.json").read_text())["keys"]
    doc = {k: None for k in keys}
    doc.update(
        server=f"http://127.0.0.1:{srv.server_port}",
        token="t",
        pair_secret="x",
    )
    with tempfile.TemporaryFile() as fh:
        fh.write(json.dumps(doc).encode())
        fh.seek(0)
        fd = fh.fileno()
        done = subprocess.run(
            [str(binary), "run", "--handoff-fd", str(fd), "--", "worker"],
            pass_fds=(fd,),
            capture_output=True,
            timeout=20,
            check=False,
        )
    assert done.returncode == 2, done.stderr
    assert b"pair_secret" in done.stderr
    assert srv.seen == []


@pytest.mark.slow
def test_rw23_rcm_worker_execs_rcmw_which_registers_with_the_token_from_the_fd(
    request, recorder, tmp_path
):
    """RW23 — 진짜 `rcm worker` → 같은 PID 로 `rcmw run`: Rust 가 넘기기 fd 의 토큰으로
    등록하고(`worker_impl: "rust"`, 등록 `version` = `rcmw --version`), 401 이면 Python 과 같은
    `rcm: … — set RCM_WORKER_TOKEN` 과 종료 2."""
    binary = rust_tool.release_binary(request)
    srv = recorder(401, {"error": "unauthorized"})
    token = "tok-from-the-fd"
    cfg = tmp_path / "worker.toml"
    cfg.write_text(
        f'implementation = "rust"\nrust_binary = "{binary}"\n'
        f'server = "http://127.0.0.1:{srv.server_port}"\npool = "mac"\n'
        f'data_dir = "{tmp_path / "data"}"\n'
    )
    env = _clean_env(tmp_path)
    env["RCM_WORKER_TOKEN"] = token
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "remote_ci_monitor.cli",
            "worker",
            "--config",
            str(cfg),
            "--no-follow",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 2, done.stderr
    assert "rcm: unauthorized — set RCM_WORKER_TOKEN" in done.stderr
    registers = [s for s in srv.seen if s[1] == "/worker/register"]
    assert len(registers) == 1, srv.seen
    _, _, headers, body = registers[0]
    assert headers.get("Authorization") == f"Bearer {token}"
    sent = json.loads(body)
    assert sent["worker_impl"] == "rust"
    version = subprocess.run(
        [str(binary), "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert sent["version"] == version
    assert sent["pool"] == "mac"
    assert list(sent)[:8] == [
        "worker_session_id",
        "pool",
        "lanes",
        "host_name",
        "version",
        "worker_protocol",
        "previous_sessions",
        "unverified_sessions",
    ]
