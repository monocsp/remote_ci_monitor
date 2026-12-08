"""M13 PR2: 짝지은 `implementation = "rust"` 워커(진짜 `rcmw`)가 짝지은 Python 워커처럼 구는지.

서버는 루프백 기록 서버(`Recorder`)와 짝지은 코디네이터의 신원(`Coordinator`)이다 — hello 와 거절
MAC 을 진짜처럼 계산한다. `rcmw` 는 넘기기 문서(`pair_secret` 포함)로 띄운다. 시계는 진짜이므로
물러서는 걸음이 길어지는 행은 처음 몇 번만 본다(표의 횟수와 다르면 각 시험에 적었다).

cargo 시험(RP51 · RP60 · RP80)은 아래 감싸기가 `cargo test` 의 이름 접두어로 돈다.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import rust_tool
from remote_ci_monitor import worker_launch
from remote_ci_monitor.config import WorkerConfig
from remote_ci_monitor.pair_state import read_pair_state
from test_pairing_client import Coordinator, Recorder, impostor_hello, jbody

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = Path(__file__).resolve().parents[1]
REGISTERED = {
    "name": "w1",
    "pool": "default",
    "lanes": 1,
    "heartbeat_seconds": 5,
    "claim_wait_seconds": 0,
    "worker_timeout_seconds": 60,
}
PROVED_J6 = "rejected this worker's token and proved it"


# ── cargo 시험 감싸기 ───────────────────────────────────────────────────────────────────────────


def ran(request, prefix: str, expected: int) -> None:
    passed, output = rust_tool.cargo_test(prefix, request)
    assert passed >= expected, f"{prefix}: {passed} passed, expected {expected}\n{output[-3000:]}"


@pytest.mark.slow
def test_rp51_the_handoff_debug_never_prints_the_pair_secret(request):
    """RP51 — `{:?}` 로 찍은 넘기기 문서에 `pair_secret` 값이 없고 `<redacted>` 가 있다."""
    ran(request, "handoff::tests::rp51_", 1)


@pytest.mark.slow
def test_rp60_unproved_refusals_are_spaced_5_10_20_40_60_60_seconds(request):
    """RP60 — 손으로 미는 시계로 본 물러섬 간격."""
    ran(request, "worker::tests::rp60_", 1)


@pytest.mark.slow
def test_rp80_a_backing_off_lane_ends_when_another_thread_gets_a_proved_401(request):
    """RP80 — 물러서는 동안 다른 스레드가 검증된 401 을 받으면 등록 0건 · 종료 0."""
    ran(request, "worker::tests::rp80_", 1)


# ── 도우미 ──────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def coord():
    return Coordinator()


def serve_a_worker(rec: Recorder, coord: Coordinator | None) -> None:
    """등록 · heartbeat · claim 을 받는 코디네이터. `coord` 가 없으면 hello 는 위장이다."""
    rec.routes[("POST", "/pair/hello")] = coord.hello_route() if coord else impostor_hello
    rec.routes[("GET", "/worker/spec")] = lambda r, s: jbody(
        200, {"worker_protocol": 2, "presets": [], "probes": [], "generation": "g1"}
    )
    rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w1", "kind": "worker"})
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(200, REGISTERED)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(200, {"timeout_seconds": 60})
    rec.routes[("POST", "/worker/claim")] = lambda r, s: (204, {}, b"")


class Run:
    def __init__(self, proc: subprocess.Popen, data: Path, coord: Coordinator | None):
        self.proc = proc
        self.data = data
        self.coord = coord

    def state(self) -> dict | None:
        if self.coord is None:
            return None
        status, doc = read_pair_state(self.data, self.coord.pair_id)
        return doc if status == "ok" else None

    def output(self) -> str:
        """멈춘 뒤의 출력."""
        return stop(self.proc)


def start(
    binary: Path,
    tmp_path: Path,
    rec: Recorder,
    coord: Coordinator | None,
    *,
    lanes: int = 1,
    token: str | None = None,
) -> Run:
    data = tmp_path / "wd"
    cfg = WorkerConfig(
        server=rec.url,
        token=token or (coord.token if coord else "tok-unpaired"),
        pair_secret=coord.pair_secret if coord else "",
        data_dir=str(data),
        name="w1",
        lanes=lanes,
        implementation="rust",
    )
    doc = worker_launch.handoff(
        cfg, once=False, following=False, follow_tail=None, follow_argv=["worker"]
    )
    fd = worker_launch.handoff_fd(doc)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)}
    try:
        proc = subprocess.Popen(
            [str(binary), "run", "--handoff-fd", str(fd), "--", "worker"],
            pass_fds=(fd,),
            env=env,
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    finally:
        os.close(fd)
    return Run(proc, data, coord)


def wait_until(cond, what: str, *, timeout: float = 25.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def stop(proc: subprocess.Popen) -> str:
    if proc.poll() is None:
        proc.terminate()
    try:
        out, _ = proc.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate(timeout=10)
    return out or ""


def count(rec: Recorder, path: str) -> int:
    return sum(1 for s in rec.seen if s.path.split("?")[0] == path)


@pytest.fixture
def binary(request):
    return rust_tool.release_binary(request)


def registered(rec: Recorder) -> bool:
    return count(rec, "/worker/register") >= 1


def proved(coord: Coordinator, status: int, doc: dict):
    return lambda r, s: coord.reject(s, status, doc)


# ── 등록 · 위장 서버(RP26 · RP30 ~ RP34) ───────────────────────────────────────────────────────


def test_rp26_the_registration_carries_a_proof_bound_to_the_hello_before_it(
    binary, tmp_path, rec, coord
):
    challenges: list[str] = []
    hello = coord.hello_route()

    def spy(r, s):
        ans = hello(r, s)
        challenges.append(json.loads(ans[2])["challenge"])
        return ans

    serve_a_worker(rec, coord)
    rec.routes[("POST", "/pair/hello")] = spy
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: registered(rec), "the registration")
    finally:
        out = run.output()
    reg = next(s for s in rec.seen if s.path == "/worker/register")
    body = json.loads(reg.body)
    before = sum(1 for s in rec.seen[: rec.seen.index(reg)] if s.path == "/pair/hello")
    assert body["pair_proof"]["challenge"] == challenges[before - 1], out
    assert list(body)[list(body).index("pair_proof") + 1] == "worker_impl", list(body)
    assert body["worker_impl"] == "rust"
    idx = rec.seen.index(reg)
    assert rec.seen[idx - 1].path == "/pair/hello"


def test_rp30_a_wrong_mac_server_never_gets_an_authorization_header(binary, tmp_path, rec, coord):
    serve_a_worker(rec, None)  # 위장 hello: 형식은 맞고 MAC 이 틀리다
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: count(rec, "/pair/hello") >= 1, "the first hello")
        time.sleep(1.5)
        alive = run.proc.poll() is None
    finally:
        out = run.output()
    assert alive, out
    assert rec.with_authorization() == []
    assert registered(rec) is False


def test_rp31_a_421_hello_is_a_wrong_address_in_the_state_file(binary, tmp_path, rec, coord):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/pair/hello")] = lambda r, s: jbody(
        421, {"error": "host_not_this_server", "code": "host_not_this_server"}
    )
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(
            lambda: (run.state() or {}).get("reason") == "hello_wrong_address", "the state file"
        )
        st = run.state()
    finally:
        run.output()
    assert st["server_identity"] == "failing"
    assert rec.with_authorization() == []


def test_rp32_a_503_hello_is_no_answer_and_the_process_lives(binary, tmp_path, rec, coord):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/pair/hello")] = lambda r, s: jbody(503, {"error": "down"})
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: (run.state() or {}).get("reason") == "hello_no_answer", "the state file")
        st = run.state()
        alive = run.proc.poll() is None
    finally:
        run.output()
    assert st["server_identity"] == "unknown"
    assert alive


def test_rp33_a_hello_redirect_is_not_followed(binary, tmp_path, rec, coord):
    other = Recorder()
    try:
        serve_a_worker(rec, coord)
        rec.routes[("POST", "/pair/hello")] = lambda r, s: (
            302,
            {"Location": other.url + "/pair/hello"},
            b"",
        )
        run = start(binary, tmp_path, rec, coord)
        try:
            wait_until(lambda: count(rec, "/pair/hello") >= 1, "the hello")
            time.sleep(1.0)
        finally:
            run.output()
        assert other.seen == []
        assert rec.with_authorization() == []
    finally:
        other.close()


def test_rp34_the_same_worker_registers_when_the_real_coordinator_comes_back(
    binary, tmp_path, rec, coord
):
    # RP34 — 첫 hello 만 위장이고 그 뒤는 진짜다: 같은 프로세스가 물러선 뒤 손 없이 등록한다
    serve_a_worker(rec, coord)
    real = coord.hello_route()
    calls = {"n": 0}

    def first_impostor(r, s):
        calls["n"] += 1
        return impostor_hello(r, s) if calls["n"] == 1 else real(r, s)

    rec.routes[("POST", "/pair/hello")] = first_impostor
    run = start(binary, tmp_path, rec, coord)
    pid = run.proc.pid
    try:
        wait_until(lambda: registered(rec), "the registration", timeout=30)
        alive = run.proc.poll() is None
    finally:
        run.output()
    assert alive and run.proc.pid == pid
    assert rec.with_authorization() != []  # 진짜가 돌아온 뒤에야 토큰이 나갔다
    first_auth = next(i for i, s in enumerate(rec.seen) if s in rec.with_authorization())
    assert any(s.path == "/pair/hello" for s in rec.seen[:first_auth])


# ── 비밀이 새지 않는다(RP48 · RP49) ────────────────────────────────────────────────────────────


def _process_text(pid: int) -> str:
    """도는 프로세스의 인자와 env — macOS 는 `ps eww`, Linux 는 `/proc`."""
    if sys.platform == "darwin":
        return subprocess.run(
            ["/bin/ps", "eww", "-p", str(pid)], capture_output=True, text=True
        ).stdout
    base = Path(f"/proc/{pid}")
    return (base / "cmdline").read_bytes().decode(errors="replace") + (
        base / "environ"
    ).read_bytes().decode(errors="replace")


def _secrets(coord: Coordinator) -> list[str]:
    return [coord.pair_secret, coord.k.hex(), coord.token]


def test_rp48_no_secret_is_in_the_arguments_or_the_environment_of_the_running_process(
    binary, tmp_path, rec, coord
):
    serve_a_worker(rec, coord)
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: registered(rec), "the registration")
        text = _process_text(run.proc.pid)
    finally:
        run.output()
    for secret in _secrets(coord):
        assert secret not in text


def test_rp49_the_log_and_the_state_file_hold_no_secret_after_the_refusals(
    binary, tmp_path, rec, coord
):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(401, {"error": "no"})
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: count(rec, "/worker/heartbeat") >= 1, "a refused heartbeat")
        time.sleep(0.5)
        files = "".join(p.read_text() for p in (run.data / "pair-state").glob("*.json"))
    finally:
        out = run.output()
    nonces = [
        s.headers.get("X-RCM-Pair-Nonce") for s in rec.seen if s.headers.get("X-RCM-Pair-Nonce")
    ]
    for secret in [*_secrets(coord), *nonces]:
        assert secret not in out and secret not in files


# ── 도는 중의 거절(RP56 ~ RP58 · RP61) ─────────────────────────────────────────────────────────


def test_rp56_rp57_an_unproved_heartbeat_401_keeps_the_worker_and_says_retrying(
    binary, tmp_path, rec, coord
):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(401, {"error": "no"})
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(
            lambda: (run.state() or {}).get("registration") == "retrying", "retrying in the state"
        )
        st = run.state()
        alive = run.proc.poll() is None
    finally:
        run.output()
    assert alive
    assert st["reject_verified"] is False and st["last_terminal"] is None  # RP57


@pytest.mark.slow
def test_rp58_a_replayed_proved_refusal_is_not_counted_as_proved(binary, tmp_path, rec, coord):
    # RP58 — 첫 거절은 검증된 bad_mac 이고(1/3), 그 MAC 을 다음 요청들에 그대로 다시 준다. 그것은
    # 새 nonce 에 맞지 않아 검증되지 않으므로 셈에 들지 않는다 — 셋째 등록이 지나도 끝나지 않는다
    serve_a_worker(rec, coord)
    first: list = []

    def replay(r, s):
        if not first:
            first.append(coord.reject(s, 403, BAD_MAC))
        return first[0]

    rec.routes[("POST", "/worker/register")] = replay
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: count(rec, "/worker/register") >= 3, "three registrations", timeout=40)
        time.sleep(0.5)
        alive = run.proc.poll() is None
        st = run.state()
    finally:
        run.output()
    assert alive and st["last_terminal"] is None


def test_rp61_an_unproved_session_fenced_heartbeat_does_not_stop_the_worker(
    binary, tmp_path, rec, coord
):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(
        409, {"error": "fenced", "code": "session_fenced"}
    )
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: count(rec, "/worker/heartbeat") >= 1, "a fenced heartbeat")
        time.sleep(1.0)
        alive = run.proc.poll() is None
    finally:
        run.output()
    assert alive


# ── 등록의 거절(RP63 ~ RP69) ───────────────────────────────────────────────────────────────────


def _register_answers(coord: Coordinator, answers: list):
    """등록 요청마다 차례대로 답한다. `answers` 의 원소는 (status, doc, proved) 또는 None(성공)."""
    seq = iter(answers)

    def route(r, s):
        got = next(seq, None)
        if got is None:
            return jbody(200, REGISTERED)
        status, doc, with_mac = got
        return coord.reject(s, status, doc) if with_mac else jbody(status, doc)

    return route


BAD_MAC = {"error": "bad proof", "code": "pair_proof_invalid", "reason": "bad_mac"}


@pytest.mark.slow
def test_rp63_two_proved_bad_macs_then_a_success_register_the_worker(binary, tmp_path, rec, coord):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/register")] = _register_answers(
        coord, [(403, BAD_MAC, True), (403, BAD_MAC, True)]
    )
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(
            lambda: count(rec, "/worker/register") >= 3, "the third registration", timeout=40
        )
        time.sleep(0.5)
        alive = run.proc.poll() is None
    finally:
        run.output()
    assert alive


@pytest.mark.slow
def test_rp64_three_proved_bad_macs_end_the_worker_with_exit_0_and_the_reason(
    binary, tmp_path, rec, coord
):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/register")] = proved(coord, 403, BAD_MAC)
    run = start(binary, tmp_path, rec, coord)
    try:
        code = run.proc.wait(timeout=40)
        st = run.state()
    finally:
        run.output()
    assert code == 0
    assert st["last_terminal"]["reason"] == "proof_bad_mac"
    assert count(rec, "/worker/register") == 3


@pytest.mark.slow
def test_rp65_unproved_bad_macs_are_not_counted(binary, tmp_path, rec, coord):
    # RP65 — 표는 네 번이지만 물러섬이 5 · 10 · 20초라 셋째 거절까지(≈15초)만 본다
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(403, BAD_MAC)
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: count(rec, "/worker/register") >= 3, "three refusals", timeout=40)
        alive = run.proc.poll() is None
        st = run.state()
    finally:
        run.output()
    assert alive and st["last_terminal"] is None


def test_rp66_a_proved_pool_mismatch_ends_with_exit_0_naming_the_pool(binary, tmp_path, rec, coord):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/register")] = proved(
        coord, 409, {"error": "pool", "code": "pool_mismatch", "reason": "ci-mac"}
    )
    run = start(binary, tmp_path, rec, coord)
    try:
        code = run.proc.wait(timeout=20)
    finally:
        out = run.output()
    assert code == 0
    assert "ci-mac" in out


def test_rp67_an_unproved_pool_mismatch_keeps_the_worker(binary, tmp_path, rec, coord):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(
        409, {"error": "pool", "code": "pool_mismatch", "reason": "ci-mac"}
    )
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: count(rec, "/worker/register") >= 1, "a registration")
        time.sleep(1.0)
        alive = run.proc.poll() is None
    finally:
        run.output()
    assert alive


def test_rp68_a_proved_protocol_required_is_exit_3(binary, tmp_path, rec, coord):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/register")] = proved(
        coord, 409, {"error": "old", "code": "protocol_required"}
    )
    run = start(binary, tmp_path, rec, coord)
    try:
        code = run.proc.wait(timeout=20)
    finally:
        run.output()
    assert code == 3


def test_rp69_an_unproved_protocol_required_keeps_the_worker(binary, tmp_path, rec, coord):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(
        409, {"error": "old", "code": "protocol_required"}
    )
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: count(rec, "/worker/register") >= 1, "a registration")
        time.sleep(1.0)
        alive = run.proc.poll() is None
    finally:
        run.output()
    assert alive


# ── claim 의 거절 · 레인(RP78 · RP79) ──────────────────────────────────────────────────────────


def test_rp78_503_on_claim_after_verification_sends_no_new_hello(binary, tmp_path, rec, coord):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/claim")] = lambda r, s: jbody(503, {"error": "busy"})
    run = start(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: count(rec, "/worker/claim") >= 1, "the first claim")
        before = count(rec, "/pair/hello")
        wait_until(lambda: count(rec, "/worker/claim") >= 4, "three more claims", timeout=40)
        after = count(rec, "/pair/hello")
    finally:
        run.output()
    assert after == before  # 503 은 연결 실패가 아니라 hello 를 다시 부르지 않는다


def test_rp79_four_lanes_with_a_proved_401_say_the_finishing_line_exactly_once(
    binary, tmp_path, rec, coord
):
    serve_a_worker(rec, coord)
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(200, {**REGISTERED, "lanes": 4})
    rec.routes[("POST", "/worker/claim")] = proved(
        coord, 401, {"error": "invalid or revoked token"}
    )
    run = start(binary, tmp_path, rec, coord, lanes=4)
    try:
        wait_until(lambda: count(rec, "/worker/claim") >= 1, "a claim")
        time.sleep(1.5)
        out = stop(run.proc)
    finally:
        pass
    assert out.count(PROVED_J6) == 1, out


# ── 짝짓지 않은 Rust 워커(RP83 · RP84) ─────────────────────────────────────────────────────────


def test_rp84_an_unpaired_rust_worker_sends_no_hello_and_no_nonce_header(binary, tmp_path, rec):
    serve_a_worker(rec, None)
    run = start(binary, tmp_path, rec, None)
    try:
        wait_until(lambda: count(rec, "/worker/claim") >= 1, "a claim")
    finally:
        run.output()
    assert count(rec, "/pair/hello") == 0
    assert not [s for s in rec.seen if s.headers.get("X-RCM-Pair-Nonce")]


def _golden_digest() -> str:
    base = ROOT / "tests" / "golden" / "worker"
    digest = hashlib.sha256()
    for path in sorted(p for p in base.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(base)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


#: 이 PR 이 시작할 때(`7febfe5`) `tests/golden/worker/` 의 내용 해시 — 한 바이트도 고치지 않았다
GOLDEN_WORKER_DIGEST = "".join(
    [
        "37e40ce999a1e372",
        "a919be26620a580b",
        "014b668846221372",
        "9fa8373d63c9d530",
    ]
)


def test_rp83_the_unpaired_golden_files_are_not_edited():
    # RP83 — 짝짓지 않은 골든 열한 시나리오의 대조는 `tests/test_e2e_worker_impl_m5u.py` 가 돈다.
    # 여기서는 그 골든 파일의 바이트가 이 PR 에서 바뀌지 않았음을 해시로 잠근다
    assert GOLDEN_WORKER_DIGEST, "fill the digest"
    assert _golden_digest() == GOLDEN_WORKER_DIGEST


# ── 진짜 서버(`PairServer`, 주입 시계)에 붙은 짝지은 Rust 워커(RP25 ~ RP27 · RP50 · RP52 ~ RP54 ·
#    RP59 · RP62 · RP73 · RP88) ─────────────────────────────────────────────────────────────────


class Forward:
    """루프백 중계 — 진짜 서버로 그대로 넘기고 모든 요청을 적는다. `seen` 은
    (method, path, Authorization 이 있었나, 상태)."""

    def __init__(self) -> None:
        import http.client
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        self.target_port = 0
        self.seen: list[tuple[str, str, bool, int]] = []
        fwd = self
        drop = {"host", "content-length", "connection"}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a) -> None:
                pass

            def _any(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                headers = {k: v for k, v in self.headers.items() if k.lower() not in drop}
                conn = http.client.HTTPConnection("127.0.0.1", fwd.target_port, timeout=15)
                conn.request(self.command, self.path, body=body or None, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
                conn.close()
                has_auth = any(k.lower() == "authorization" for k in self.headers)
                fwd.seen.append((self.command, self.path.split("?")[0], has_auth, resp.status))
                self.send_response(resp.status)
                skip = drop | {"transfer-encoding", "date", "server"}
                for k, v in resp.getheaders():
                    if k.lower() not in skip:
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = _any

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def real_server(tmp_path: Path, presets: list, *, public_url: str | None = None):
    from test_pairing_server import PairServer

    kw = {"presets": presets, "worker_claim_wait_seconds": 0}
    if public_url:
        kw["public_url"] = public_url
    return PairServer(tmp_path / "srv", **kw)


def start_real(
    binary: Path,
    tmp_path: Path,
    url: str,
    out: dict,
    *,
    data: str = "wd",
    pool: str = "default",
) -> Run:
    from remote_ci_monitor.core import pairing as cp

    pair_id, _ = cp.parse_pair_secret(out["pair_secret"])
    holder = Coordinator()
    holder.pair_id = pair_id
    holder.pair_secret = out["pair_secret"]
    holder.token = out["token"]
    cfg = WorkerConfig(
        server=url,
        token=out["token"],
        pair_secret=out["pair_secret"],
        data_dir=str(tmp_path / data),
        name=out["name"],
        pool=pool,
        implementation="rust",
    )
    doc = worker_launch.handoff(
        cfg, once=False, following=False, follow_tail=None, follow_argv=["worker"]
    )
    fd = worker_launch.handoff_fd(doc)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)}
    try:
        proc = subprocess.Popen(
            [str(binary), "run", "--handoff-fd", str(fd), "--", "worker"],
            pass_fds=(fd,),
            env=env,
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    finally:
        os.close(fd)
    return Run(proc, tmp_path / data, holder)


def job_state(srv, jid: int) -> str:
    job = srv.store.get_job(jid)
    return job.state if job else "none"


def test_rp25_rp27_a_paired_rust_worker_runs_a_job_and_the_server_shows_rust(binary, tmp_path):
    from test_server import sh

    srv = real_server(tmp_path, [sh("ok", "echo ok")])
    try:
        out = srv.paired_by_exchange("worker")
        jid = srv.queued_job(preset="ok")
        run = start_real(binary, tmp_path, srv.dialed, out)
        try:
            wait_until(lambda: job_state(srv, jid) == "succeeded", "the job", timeout=60)
            status, doc = srv.req("GET", "/api/machines", token="alice")
        finally:
            run.output()
        assert status == 200

        def impls(node):
            if isinstance(node, dict):
                if node.get("id") == out["name"] and "worker_impl" in node:
                    yield node["worker_impl"]
                for v in node.values():
                    yield from impls(v)
            elif isinstance(node, list):
                for v in node:
                    yield from impls(v)

        assert "rust" in list(impls(doc)), doc
    finally:
        srv.close()


def test_rp50_a_job_of_a_paired_rust_worker_has_no_secret_and_no_extra_fd(binary, tmp_path):
    from test_server import sh

    report = tmp_path / "probe.json"
    script = tmp_path / "probe.py"
    script.write_text(
        "import fcntl, json, os, sys\n"
        "fds = []\n"
        "for fd in range(256):\n"
        "    try:\n"
        "        fcntl.fcntl(fd, fcntl.F_GETFD)\n"
        "        fds.append(fd)\n"
        "    except OSError:\n"
        "        pass\n"
        "json.dump({'fds': fds, 'env': dict(os.environ)}, open(sys.argv[1], 'w'))\n"
    )
    srv = real_server(tmp_path, [sh("probe", f"{sys.executable} {script} {report}")])
    try:
        out = srv.paired_by_exchange("worker")
        jid = srv.queued_job(preset="probe")
        run = start_real(binary, tmp_path, srv.dialed, out)
        try:
            wait_until(lambda: job_state(srv, jid) == "succeeded", "the job", timeout=60)
        finally:
            run.output()
        got = json.loads(report.read_text())
        assert got["fds"] == [0, 1, 2], got["fds"]
        blob = json.dumps(got["env"])
        assert out["pair_secret"] not in blob and out["token"] not in blob
        assert out["pair_secret"].split(":")[1] not in blob
    finally:
        srv.close()


def _revoked_run(binary, tmp_path):
    """잡이 도는 중에 토큰을 폐기한다. (srv, fwd, run, marker, jid, revoked 시각의 fwd.seen 길이)"""
    from test_server import sh

    marker = tmp_path / "job-finished"
    fwd = Forward()
    srv = real_server(
        tmp_path,
        [sh("hold", f"sleep 6; echo done > {marker}")],
        public_url=fwd.url,
    )
    fwd.target_port = srv.port
    out = srv.paired_by_exchange("worker")
    jid = srv.queued_job(preset="hold")
    run = start_real(binary, tmp_path, fwd.url, out)
    wait_until(lambda: job_state(srv, jid) == "running", "the job to run", timeout=60)
    srv.store.revoke_token(out["name"], srv.clock())
    return srv, fwd, run, marker, jid


@pytest.mark.slow
def test_rp52_rp53_rp54_a_revoked_token_finishes_the_running_job_and_then_the_worker_exits_0(
    binary, tmp_path
):
    srv, fwd, run, marker, jid = _revoked_run(binary, tmp_path)
    try:
        # RP52 — 잡 프로세스는 신호를 받지 않고 제 종료로 끝난다(표지 파일이 생긴다)
        try:
            wait_until(marker.exists, "the job to finish by itself", timeout=60)
        except AssertionError:
            run.proc.terminate()
            tail = run.output()[-3000:]
            raise AssertionError(f"job state {job_state(srv, jid)}\n{tail}") from None
        # RP54 — 잡이 끝나면 워커가 종료 0 이다
        code = run.proc.wait(timeout=60)
    finally:
        run.output()
        srv.close()
        fwd.close()
    assert code == 0
    first_401 = next(
        i for i, r in enumerate(fwd.seen) if r[1].startswith("/worker/") and r[3] == 401
    )
    after = fwd.seen[first_401 + 1 :]
    # RP53 — 검증된 401 뒤에는 이 토큰이 실린 요청이 0건이다
    assert [r for r in after if r[2]] == [], after
    # RP54 — 그 사이 등록 요청도 0건이다
    assert [r for r in after if r[1] == "/worker/register"] == []


@pytest.mark.slow
def test_rp59_a_relay_that_changes_the_proof_never_ends_the_worker(binary, tmp_path):
    from test_pairing_worker_e2e import Relay, flip
    from test_server import sh

    relay = Relay()
    srv = real_server(tmp_path, [sh("ok", "echo ok")], public_url=relay.url)
    relay.target_port = srv.port
    try:
        out = srv.paired_by_exchange("worker")
        relay.tamper = lambda d: d["pair_proof"].update(mac=flip(d["pair_proof"]["mac"]))
        relay.left = 4
        run = start_real(binary, tmp_path, relay.url, out)
        try:
            # 「세 번 넘게」 — 바뀐 본문의 거절 MAC 은 보낸 본문으로 맞지 않아 셈에 들지 않는다
            wait_until(lambda: len(relay.seen) >= 4, "four tampered registrations", timeout=90)
            alive = run.proc.poll() is None
            st = run.state()
        finally:
            run.output()
        assert alive
        assert st["last_terminal"] is None and st["reject_verified"] is False
    finally:
        relay.close()
        srv.close()


@pytest.mark.slow
def test_rp62_a_second_worker_on_the_same_token_fences_the_first_with_a_proved_409(
    binary, tmp_path
):
    from test_server import sh

    srv = real_server(tmp_path, [sh("ok", "echo ok")])
    try:
        out = srv.paired_by_exchange("worker")
        first = start_real(binary, tmp_path, srv.dialed, out, data="wd1")
        try:
            wait_until(lambda: srv.store.get_worker(out["name"]) is not None, "the first worker")
            second = start_real(binary, tmp_path, srv.dialed, out, data="wd2")
            try:
                code = first.proc.wait(timeout=60)
                st = first.state()
            finally:
                second.output()
        finally:
            first.output()
    finally:
        srv.close()
    assert code == 0
    assert st["last_terminal"]["reason"] == "fenced"


def test_rp73_a_server_clock_an_hour_ahead_does_not_stop_the_first_registration(binary, tmp_path):
    from test_server import sh

    srv = real_server(tmp_path, [sh("ok", "echo ok")])
    try:
        out = srv.paired_by_exchange("worker")
        srv.clock.advance(3600)  # 서버 시계가 워커보다 한 시간 앞이다
        run = start_real(binary, tmp_path, srv.dialed, out)
        try:
            wait_until(lambda: srv.store.get_worker(out["name"]) is not None, "the registration")
            alive = run.proc.poll() is None
        finally:
            run.output()
        assert alive
    finally:
        srv.close()


@pytest.mark.slow
def test_rp88_python_rust_python_on_the_same_worker_toml_register_three_times(binary, tmp_path):
    from test_server import sh

    srv = real_server(tmp_path, [sh("ok", "echo ok")])
    try:
        out = srv.paired_by_exchange("worker")
        toml = tmp_path / "worker.toml"
        toml.write_text(
            f'server = "{srv.dialed}"\ntoken = "{out["token"]}"\n'
            f'pair_secret = "{out["pair_secret"]}"\n'
        )
        toml.chmod(0o600)
        before = hashlib.sha256(toml.read_bytes()).hexdigest()
        rcm = Path(sys.executable).parent / "rcm"
        base = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(tmp_path),
            "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
        }
        rust = {"RCM_WORKER_IMPLEMENTATION": "rust", "RCM_WORKER_RUST_BINARY": str(binary)}
        for env_extra in ({}, rust, {}):
            jid = srv.queued_job(preset="ok")
            done = subprocess.run(
                [
                    str(rcm),
                    "worker",
                    "--once",
                    "--config",
                    str(toml),
                    "--data",
                    str(tmp_path / "wd"),
                ],
                env={**base, **env_extra},
                capture_output=True,
                text=True,
                timeout=120,
            )
            assert done.returncode == 0, done.stderr[-2000:]
            assert job_state(srv, jid) == "succeeded", done.stderr[-2000:]
        assert hashlib.sha256(toml.read_bytes()).hexdigest() == before
    finally:
        srv.close()
