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


def settle(count, what: str, *, quiet: float = 3.0, timeout: float = 60.0) -> int:
    """`count()` 가 `quiet` 초 동안 변하지 않을 때까지 기다리고 그 값을 돌려준다.
    워커가 표식을 보고 멎는 때는 박동이 도는 간격과 부하에 따라 달라서,
    고정된 시간 뒤에 세면 멎기 전의 요청을 센다."""
    deadline = time.monotonic() + timeout
    last, since = count(), time.monotonic()
    while time.monotonic() < deadline:
        time.sleep(0.05)
        now = count()
        if now != last:
            last, since = now, time.monotonic()
        elif time.monotonic() - since >= quiet:
            return last
    raise AssertionError(f"{what} never went quiet")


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


#: `tests/golden/worker/` 의 내용 해시. M13 은 한 바이트도 고치지 않았다. M15 PR4 가 git_ref 골든의
#: `log_bytes` 를 다시 기록했고, M17 R3 이 `allowed.json` 에 Windows 줄을 더했다(F50).
#: LF 체크아웃 기준이다
GOLDEN_WORKER_DIGEST = "".join(
    [
        "f9038b16dbabe460",
        "7ef4ae6c49707a12",
        "14e3f7b53e55859a",
        "646dd8299fd756cb",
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
    started = tmp_path / "job-started"
    fwd = Forward()
    srv = real_server(
        tmp_path,
        [sh("hold", f"touch {started}; sleep 6; echo done > {marker}")],
        public_url=fwd.url,
    )
    fwd.target_port = srv.port
    out = srv.paired_by_exchange("worker")
    jid = srv.queued_job(preset="hold")
    run = start_real(binary, tmp_path, fwd.url, out)
    # 서버의 running 은 claim 때 서므로 워커가 아직 스냅샷을 받는 중일 수 있다 —
    # 잡 프로세스가 직접 남기는 표지로 「정말 돈다」를 본 뒤에 폐기한다
    wait_until(started.exists, "the job process to start", timeout=60)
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


# ── 진짜 서버 + `Tap` 위의 짝지은 Rust 워커(RP55 · RP70 ~ RP72 · RP74 ~ RP77 · RP81 · RP82 ·
#    RP89 · RP189) ─────────────────────────────────────────────────────────────────────────────


def _stack(tmp_path: Path, binary: Path, **kw):
    import pair_golden as pg

    return pg.Stack(tmp_path, "rust", binary, **kw)


def _forward(tap, rec: dict) -> tuple[int, bytes]:
    """이 요청을 진짜 서버에 한 번 보내고 답을 받는다(`Tap` 이 대신 보내는 것과 같다)."""
    import http.client

    drop = {"host", "content-length", "connection"}
    headers = {k: v for k, v in rec["headers"].items() if k not in drop}
    conn = http.client.HTTPConnection("127.0.0.1", tap.target_port, timeout=30)
    conn.request(rec["method"], rec["path"], body=rec["body"] or None, headers=headers)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, data


def _registers(st) -> list[dict]:
    return [r for r in st.tap.snapshot() if r["path"] == "/worker/register"]


def _reasons(st) -> list[str]:
    out = []
    for r in _registers(st):
        try:
            out.append(json.loads(r["reply"]).get("reason", ""))
        except ValueError:
            out.append("")
    return out


def test_rp70_a_proof_older_than_two_minutes_is_retried_with_a_new_challenge(binary, tmp_path):
    import pair_golden as pg
    from test_server import sh

    st = _stack(tmp_path, binary, presets=[sh("ok", "echo ok")])
    try:
        state = {"done": False}

        def skew(tap, rec):
            if rec["path"] == "/worker/register" and not state["done"]:
                state["done"] = True
                st.srv.clock.advance(121)  # hello 와 등록 사이에 서버 시계가 간다(한 번만)
            return None

        st.tap.script = skew
        p = st.worker()
        pg.wait(lambda: any(r["status"] == 200 for r in _registers(st)), "the second registration")
        alive = p.poll() is None
        statuses = [r["status"] for r in _registers(st)]
        challenges = [json.loads(r["body"])["pair_proof"]["challenge"] for r in _registers(st)]
        reasons = _reasons(st)
    finally:
        st.close()
    assert alive and statuses[0] != 200 and statuses[-1] == 200, statuses
    assert "expired" in reasons, reasons
    assert len(set(challenges)) == len(challenges) >= 2, challenges


def test_rp71_a_server_clock_that_goes_back_ten_seconds_does_not_end_the_worker(binary, tmp_path):
    from datetime import timedelta

    import pair_golden as pg
    from test_server import sh

    st = _stack(tmp_path, binary, presets=[sh("ok", "echo ok")])
    try:
        state = {"done": False}

        def back(tap, rec):
            if rec["path"] == "/worker/register" and not state["done"]:
                state["done"] = True
                st.srv.clock.now -= timedelta(seconds=10)
            return None

        st.tap.script = back
        p = st.worker()
        pg.wait(lambda: any(r["status"] == 200 for r in _registers(st)), "a registration")
        alive = p.poll() is None
        challenges = [json.loads(r["body"])["pair_proof"]["challenge"] for r in _registers(st)]
    finally:
        st.close()
    assert alive
    assert len(set(challenges)) == len(challenges), (
        "a retried registration carried an old challenge"
    )


def test_rp72_a_replayed_registration_answer_reused_does_not_end_the_worker(binary, tmp_path):
    import pair_golden as pg
    from test_server import sh

    st = _stack(tmp_path, binary, presets=[sh("ok", "echo ok")])
    try:
        state = {"done": False}

        def twice(tap, rec):
            if rec["path"] == "/worker/register" and not state["done"]:
                state["done"] = True
                _forward(tap, rec)
                status, data = _forward(tap, rec)  # 둘째 답(`reused`)을 워커에 준다
                return status, json.loads(data)
            return None

        st.tap.script = twice
        p = st.worker()
        pg.wait(
            lambda: any(r["status"] == 200 for r in _registers(st)[1:]), "the next registration"
        )
        alive = p.poll() is None
        reasons = _reasons(st)
    finally:
        st.close()
    assert alive
    assert reasons[0] == "reused", reasons


@pytest.mark.slow
def test_rp74_rp75_after_a_15_second_cut_the_first_request_is_a_hello_and_the_job_closes(
    binary, tmp_path
):
    import pair_golden as pg
    from test_server import sh

    started = tmp_path / "job-started"
    st = _stack(tmp_path, binary, presets=[sh("short", f"touch {started}; sleep 4")])
    try:
        p = st.worker()
        st.settle()
        jid = st.srv.queued_job(preset="short")
        pg.wait(started.exists, "the job process to start")
        st.tap.cut = True
        cut_at = time.monotonic()
        pg.wait(lambda: time.monotonic() - cut_at >= 15 and st.tap.cut_hits >= 3, "15 seconds cut")
        mark = len(st.tap.arrivals)
        st.tap.cut = False
        pg.wait(lambda: job_state(st.srv, jid) == "succeeded", "the job to close", 60)
        first = next(a for a in st.tap.arrivals[mark:])
        alive = p.poll() is None
    finally:
        st.close()
    assert first[:2] == ("POST", "/pair/hello"), first  # RP74
    assert alive


@pytest.mark.slow
def test_rp76_an_irreversible_job_stops_by_itself_before_the_server_closes_it(binary, tmp_path):
    import pair_golden as pg
    from test_e2e_worker import is_dead
    from test_server import sh

    pidfile = tmp_path / "ship.pid"
    st = _stack(
        tmp_path,
        binary,
        presets=[sh("ship", f"echo $$ > {pidfile}; exec sleep 300", irreversible=True)],
        worker_timeout_seconds=10,
        disconnect_grace_seconds=45,
    )
    try:
        st.worker()
        st.settle()
        jid = st.srv.queued_job(preset="ship")
        pg.wait(lambda: pidfile.exists() and pidfile.read_text().strip(), "the job pid")
        pid = int(pidfile.read_text())
        st.tap.cut = True
        pg.wait(lambda: is_dead(pid), "the irreversible job to stop by itself", 60)
        server_state = job_state(st.srv, jid)
    finally:
        st.close()
    assert server_state == "running"  # 서버는 아직 닫지 않았다 — 먼저 사라진 것은 프로세스 그룹이다


@pytest.mark.slow
def test_rp77_after_the_server_forgets_the_pairing_every_token_request_follows_a_hello(
    binary, tmp_path
):
    import pair_golden as pg
    from test_server import sh

    st = _stack(tmp_path, binary, presets=[sh("ok", "echo ok")])
    try:
        p = st.worker()
        st.settle()
        # 이 짝짓기 전의 DB — 토큰 행이 없다. `pair.key` 는 그대로라 hello 는 계속 맞다
        conn = st.srv.store._conn()
        conn.execute("DELETE FROM tokens WHERE name=?", (st.out["name"],))
        conn.commit()
        mark = len(st.tap.arrivals)
        pg.wait(
            lambda: sum(1 for a in st.tap.arrivals[mark:] if a[2]) >= 3, "three token requests", 90
        )
        alive = p.poll() is None
        arrivals = list(st.tap.arrivals[mark:])
    finally:
        st.close()
    assert alive
    for i, a in enumerate(arrivals):
        if a[2] and i > 0:
            assert arrivals[i - 1][1] == "/pair/hello", arrivals[max(0, i - 3) : i + 1]


def _toml_and_env(st, data: str = "wd"):
    cfg = st.toml(data)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(st.tmp),
        "XDG_CONFIG_HOME": str(st.tmp / "xdg"),
        "RCM_WORKER_IMPLEMENTATION": "rust",
        "RCM_WORKER_RUST_BINARY": str(st.binary),
    }
    return cfg, env


@pytest.mark.slow
def test_rp55_a_killed_worker_after_a_proved_401_is_a_fail_row_that_says_it_stopped(
    binary, tmp_path
):
    import re

    import pair_golden as pg
    from remote_ci_monitor.core import pairing as cp
    from test_server import sh

    started = tmp_path / "job-started"
    st = _stack(tmp_path, binary, presets=[sh("hold", f"touch {started}; sleep 30")])
    try:
        p = st.worker()
        st.settle()
        st.srv.queued_job(preset="hold")
        pg.wait(started.exists, "the job process to start")
        st.srv.store.revoke_token(st.out["name"], st.srv.clock())
        pair_id, _ = cp.parse_pair_secret(st.out["pair_secret"])

        def terminal():
            status, doc = read_pair_state(tmp_path / "wd", pair_id)
            return status == "ok" and doc.get("last_terminal")

        pg.wait(terminal, "last_terminal in the state file", 60)  # 끝날 때가 아니라 받은 순간
        p.kill()
        p.communicate(timeout=10)
        cfg, env = _toml_and_env(st)
        rcm = Path(sys.executable).parent / "rcm"
        done = subprocess.run(
            [str(rcm), "worker", "--check", "--config", str(cfg), "--data", str(tmp_path / "wd")],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
    finally:
        st.close()
    m = re.search(r"^(ok |FAIL|warn)  worker state\s+(.*)$", done.stdout, re.M)
    assert m, done.stdout
    assert m.group(1).strip() == "FAIL" and m.group(2).startswith("the worker stopped at"), m.group(
        0
    )


# ── 죽은 세션의 큐(RP81 · RP82 · RP89) ──────────────────────────────────────────────────────────


def _leave_a_dead_queue(st, first_impl: str):
    """첫 워커가 끝난 잡의 보고를 디스크에만 남기고 SIGKILL 당한다. (jid, 큐 파일)."""
    import pair_golden as pg

    go = st.tmp / "go"
    first = st.worker("wd", impl=first_impl)
    st.settle()
    jid = st.srv.queued_job(preset="gate")
    pg.wait(lambda: job_state(st.srv, jid) == "running", "the job to run")
    data = st.tmp / "wd"

    def queue():
        return next(iter(data.glob(f"worker-sessions/*/jobs/{jid}/outbox.json")), None)

    def acked() -> bool:
        try:
            return json.loads(queue().read_text()).get("acked") == len(b"before\n")
        except (OSError, ValueError, AttributeError):
            return False

    pg.wait(acked, "the first output line acknowledged")
    st.tap.cut = True  # 끝난 보고가 서버에 닿지 않는다
    go.touch()

    def queued() -> bool:
        try:
            return isinstance(json.loads(queue().read_text()).get("finish"), dict)
        except (OSError, ValueError, AttributeError):
            return False

    pg.wait(queued, "the finish in outbox.json")
    first.kill()
    first.communicate(timeout=10)
    st.tap.cut = False
    return jid, queue()


def gate_preset(tmp_path: Path) -> dict:
    """잡 하나 — `go` 파일이 생길 때까지 돌다가 종료 5 로 끝난다."""
    from test_server import sh

    go = tmp_path / "go"
    return sh("gate", f'echo before; while [ ! -e "{go}" ]; do sleep 0.2; done; exit 5')


def test_rp89_a_python_workers_left_report_is_closed_by_the_rust_worker(binary, tmp_path):
    import pair_golden as pg

    st = _stack(tmp_path, binary, presets=[gate_preset(tmp_path)])
    try:
        jid, _queue = _leave_a_dead_queue(st, "python")
        st.worker("wd", impl="rust")
        pg.wait(lambda: job_state(st.srv, jid) == "failed", "the job to close", 60)
        job = st.srv.store.get_job(jid)
    finally:
        st.close()
    assert job.exit_code == 5  # 앞 워커가 남긴 결과다


@pytest.mark.slow
def test_rp81_a_forged_fence_while_sending_a_dead_queue_keeps_the_queue_until_the_server_is_real(
    binary, tmp_path
):
    import pair_golden as pg

    st = _stack(tmp_path, binary, presets=[gate_preset(tmp_path)])
    try:
        jid, queue = _leave_a_dead_queue(st, "rust")
        state = {"n": 0}

        def forge(tap, rec):
            if rec["path"] == f"/worker/jobs/{jid}/finish" and state["n"] < 2:
                state["n"] += 1
                return 409, {"error": "fenced", "code": "session_fenced"}
            return None

        st.tap.script = forge
        p = st.worker("wd", impl="rust")
        pg.wait(lambda: state["n"] >= 2, "two forged fences", 60)
        kept = queue.exists()
        alive = p.poll() is None
        pg.wait(lambda: job_state(st.srv, jid) == "failed", "the job to close", 90)
        job = st.srv.store.get_job(jid)
    finally:
        st.close()
    assert kept and alive
    assert job.exit_code == 5


@pytest.mark.slow
def test_rp82_a_proved_401_while_sending_a_dead_queue_ends_without_registering_or_touching_it(
    binary, tmp_path
):
    import pair_golden as pg

    st = _stack(tmp_path, binary, presets=[gate_preset(tmp_path)])
    try:
        jid, queue = _leave_a_dead_queue(st, "rust")
        before = queue.read_bytes()
        cfg = st.toml("wd")
        state = {"swapped": False, "at": None}

        def proved_401(tap, rec):
            path = rec["path"].split("?")[0]
            if path == "/pair/hello" and not state["swapped"]:
                state["swapped"] = True  # 다시 짝지은 컴퓨터 — 설정의 토큰이 다른 값이 된다
                cfg.write_text(
                    cfg.read_text().replace(st.out["token"], "other-" + os.urandom(8).hex())
                )
                return None
            if path == f"/worker/jobs/{jid}/finish":
                state["at"] = len(tap.snapshot())
                return st.proved(rec, 401, "token_rejected")
            return None

        st.tap.script = proved_401
        p = st.worker("wd", impl="rust")
        pg.wait(lambda: p.poll() is not None, "the worker to end", 90)
        code = p.returncode
        after_records = st.tap.snapshot()[state["at"] :] if state["at"] is not None else None
        after = queue.read_bytes()
    finally:
        st.close()
    assert state["at"] is not None, "the dead queue was never sent"
    assert code == 0
    assert [r for r in after_records if r["path"] == "/worker/register"] == []
    assert after == before


# ── 앞단이 받는 중에 멈춤 신호(RP189) ───────────────────────────────────────────────────────────


class Dribble:
    """바이너리 본문을 한 바이트씩 흘리는 서버 — hello · spec · health 는 진짜처럼 답한다.
    `released` 가 켜지면 흘리기를 멈춘다. `seen` 은 (method, path)."""

    def __init__(self, coord) -> None:
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        from remote_ci_monitor import __version__, worker_binaries
        from test_pairing_client import Seen

        self.seen: list[tuple[str, str]] = []
        self.released = threading.Event()
        me = self
        hello = coord.hello_route()

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a) -> None:
                pass

            def _send(self, status: int, doc: dict) -> None:
                raw = json.dumps(doc).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _any(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                path = self.path.split("?")[0]
                me.seen.append((self.command, path))
                if path == "/pair/hello":
                    status, headers, raw = hello(
                        None, Seen(self.command, self.path, self.headers, body)
                    )
                    self.send_response(status)
                    for k, v in headers.items():
                        self.send_header(k, v)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                elif path == "/worker/spec":
                    self._send(200, {"worker_protocol": 2})
                elif path == "/api/health":
                    self._send(200, {"ok": True, "version": __version__})
                elif path.startswith(worker_binaries.ROUTE):
                    self.send_response(200)
                    self.send_header(worker_binaries.VERSION_HEADER, __version__)
                    self.send_header(worker_binaries.SHA_HEADER, "0" * 64)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", "100000")
                    self.end_headers()
                    for _ in range(300):
                        if me.released.is_set():
                            return
                        try:
                            self.wfile.write(b"x")
                            self.wfile.flush()
                        except OSError:
                            return
                        time.sleep(0.1)
                else:
                    self._send(404, {"error": "not found"})

            do_GET = do_POST = do_PUT = do_DELETE = _any

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.released.set()
        self.httpd.shutdown()
        self.httpd.server_close()


def test_rp189_a_stop_signal_during_the_binary_download_ends_the_front_end_within_5_seconds(
    tmp_path,
):
    import signal as _signal

    from remote_ci_monitor import worker_binaries

    coord = Coordinator()
    srv = Dribble(coord)
    try:
        target = "aarch64-apple-darwin"
        cfg = tmp_path / "worker.toml"
        cfg.write_text(
            'implementation = "rust"\n'
            f'server = "{srv.url}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
            f'data_dir = "{tmp_path / "wd"}"\n'
        )
        cfg.chmod(0o600)
        boot = tmp_path / "boot.py"
        # 이 시험이 읽는 사본의 `src` 를 앞세운다 — `-I` 는 PYTHONPATH 를 무시하고, 편집 설치는
        # 원본을 가리켜서 변이를 넣은 사본을 자식이 못 본다
        src = Path(worker_binaries.__file__).resolve().parents[1]
        boot.write_text(
            "import sys\n"
            f"sys.path.insert(0, {str(src)!r})\n"
            "from remote_ci_monitor import worker_binaries\n"
            f"worker_binaries.host_target = lambda: {target!r}\n"
            "from remote_ci_monitor import cli\n"
            f"sys.exit(cli.main(['worker', '--config', {str(cfg)!r}]))\n"
        )
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(tmp_path),
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
        }
        proc = subprocess.Popen(
            [sys.executable, "-I", str(boot)],
            env=env,
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            wait_until(
                lambda: any(p.startswith(worker_binaries.ROUTE) for _m, p in srv.seen),
                "the binary request",
            )
            time.sleep(0.5)  # 본문이 멈춘 채 받는 중이다
            assert proc.poll() is None, "the front end ended before the signal"
            sent = time.monotonic()
            proc.send_signal(_signal.SIGTERM)
            proc.wait(timeout=5)
            took = time.monotonic() - sent
        finally:
            srv.released.set()
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=10)
        assert took < 5
        assert [1 for m, p in srv.seen if p == "/worker/register"] == []
    finally:
        srv.close()
