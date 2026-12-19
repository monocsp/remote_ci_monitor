"""M5t-c PR3: 짝지은 워커의 판정 표 J1~J14 · J12′ 와 상태 전이(docs/m5tc-workplan.md §4.3).

진짜 워커 코드(`RemoteWorker` + `WorkerClient` + `PairGate`)를 루프백 기록 서버(`Recorder`)에 붙여
돌린다. 서버는 짝지은 코디네이터 흉내(`Coordinator`)가 진짜와 같은 hello · 거절 MAC 을 계산하거나,
위장 서버처럼 MAC 을 달지 못한다. 기다림은 주입한 `wait_fn` 이 가짜 시계를 민다 — 진짜 잠은 없다
(rcm-ci 가 병렬로 돌린다, 2026-11-20).

앞 절들은 등록 응답을 기록 서버가 정한다. 맨 끝 두 절은 진짜 서버(`PairServer` — PR1 의 창 · 교환 ·
hello 와 PR2 의 등록 증명 · 묶인 풀 검사 · 거절 MAC)에 붙는다: PI15 · PI23 (f), PI13 (a)(b)(c) ·
PI23 (a) 의 거절 · PI52(본문만 바꾸는 루프백 중계), 그리고 짝지은 워커 한 바퀴.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest

import remote_ci_monitor.client as rc
import remote_ci_monitor.remote_worker as rw
from remote_ci_monitor import pair_state as ps
from remote_ci_monitor.config import WorkerConfig
from remote_ci_monitor.core import pairing as cp
from test_pairing_client import (
    Coordinator,
    FakeClock,
    Names,
    Recorder,
    Seen,
    Ticker,
    impostor_hello,
    jbody,
)

# ════════════════════════════════════════════════════════════════════════════
# 도우미
# ════════════════════════════════════════════════════════════════════════════


class Harness:
    """짝지은 워커 하나 + 가짜 시계 + 기다림 기록. `max_waits` 번 기다리면 `stopping` 을 켠다."""

    def __init__(self, tmp_path, rec: Recorder, coord: Coordinator, *, max_waits: int = 40, **kw):
        self.clock = FakeClock()
        self.waits: list[float] = []
        self.logs: list[str] = []
        self.max_waits = max_waits
        self.cfg = WorkerConfig(
            server=kw.pop("server", rec.url),
            token=coord.token,
            pair_secret=coord.pair_secret,
            data_dir=str(tmp_path / "data"),
            name="w1",
            pool=kw.pop("pool", "default"),
        )
        client = rc.WorkerClient(
            self.cfg.server,
            coord.token,
            pair_secret=coord.pair_secret,
            clock=self.clock,
            pool=self.cfg.pool,  # `rcm worker` 가 만드는 것과 같게
            resolve=kw.pop("resolve", None),
            recheck_wait=kw.pop("recheck_wait", None),
        )
        self.w = rw.RemoteWorker(
            self.cfg,
            client=client,
            log=self.logs.append,
            mono_fn=self.clock,
            now_fn=lambda: datetime.fromtimestamp(self.clock.t, UTC),
            wait_fn=self.wait,
            **kw,
        )

    def wait(self, seconds: float) -> bool:
        self.waits.append(seconds)
        self.clock.advance(seconds)
        if len(self.waits) >= self.max_waits:
            self.w.stopping.set()
        return self.w.stopping.is_set()

    def state(self) -> dict[str, Any]:
        return self.w.pair_state.snapshot()

    def count(self, needle: str) -> int:
        return sum(1 for line in self.logs if needle in line)


def ok_register(rec: Recorder, s: Seen):
    return jbody(200, {"name": "w1", "pool": "default", "lanes": 1, "heartbeat_seconds": 5})


def spec_ok(rec: Recorder, s: Seen):
    return jbody(200, {"worker_protocol": 2, "presets": [], "probes": []})


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def coord():
    return Coordinator()


def real(rec: Recorder, coord: Coordinator) -> None:
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()


# ════════════════════════════════════════════════════════════════════════════
# PI1 (a) · PI36 (a) · PI19 (c) — 위장 서버: hello 만, 끝없이, 물러서며
# ════════════════════════════════════════════════════════════════════════════


def test_pi1_a_paired_worker_sends_only_hello_to_an_impostor_and_never_exits(tmp_path, rec, coord):
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    rec.routes[("GET", "/worker/spec")] = spec_ok
    rec.routes[("POST", "/worker/register")] = ok_register
    h = Harness(tmp_path, rec, coord, max_waits=20)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.check_protocol()
    assert ei.value.message == "stopped before registering"  # 멈춤 말고는 끝나지 않는다(J2)
    assert set(rec.paths()) == {"POST /pair/hello"}
    assert rec.with_authorization() == []
    # hello 물러섬 5 → 10 → 20 → 40 → 60초
    assert h.waits[:6] == [5.0, 10.0, 20.0, 40.0, 60.0, 60.0]
    # 같은 (주소, 판정)의 경고는 처음 한 줄 뒤 10분마다 한 줄(가짜 시계: 75 + 60 × 15 = 975초)
    assert h.count("could not prove it is the coordinator") == 2
    st = h.state()
    assert (st["server_identity"], st["reason"]) == ("failing", "hello_bad_mac")


def test_pi1_a_the_real_server_at_that_address_is_verified_again_without_a_human(
    tmp_path, rec, coord
):
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    rec.routes[("GET", "/worker/spec")] = spec_ok
    h = Harness(tmp_path, rec, coord, max_waits=3)
    with pytest.raises(rw.WorkerExit):
        h.w.check_protocol()
    real(rec, coord)
    h.w.stopping.clear()
    h.max_waits = 100
    h.w.check_protocol()  # J1 → 토큰 요청이 나간다
    assert rec.paths()[-2:] == ["POST /pair/hello", "GET /worker/spec"]
    assert len(rec.with_authorization()) == 1
    assert h.count("verified again") == 1
    assert h.state()["server_identity"] == "verified"


def test_g5_a_userinfo_in_server_never_reaches_the_log_or_the_state_file(tmp_path, rec, coord):
    """P6 G5: `server` 에 사용자 정보(`http://user:pass@host`)가 있으면 정규형 `dialed` 가 없어
    hello 는 J5 다. 그 J5 문장 · 경고 키 · 상태 파일의 `dialed` 에 원래 주소가 들어가지 않는다 —
    사용자 정보는 `***` 로 지운다. 상태 파일은 0600 이다. 비밀은 실행 중에 만든다."""
    import secrets as _secrets
    import stat

    user, password = "rcm" + _secrets.token_hex(4), _secrets.token_hex(12)
    server = rec.url.replace("://", f"://{user}:{password}@")
    rec.routes[("GET", "/worker/spec")] = spec_ok
    h = Harness(tmp_path, rec, coord, server=server, max_waits=3)

    def log(line: str) -> None:
        h.logs.append(line)
        if line.startswith("register: "):
            h.w.stopping.set()  # 연결 실패 길(진짜 5초 잠)이면 시험이 매달리지 않게 끊는다

    h.w.log = log
    with pytest.raises(rw.WorkerExit):
        h.w.check_protocol()
    assert not any(line.startswith("register: ") for line in h.logs), h.logs  # J5 의 hello 물러섬
    h.w.pair_state.write()
    path = ps.state_path(h.cfg.data_path, coord.pair_id)
    raw = path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    for secret in (password, user):
        assert secret not in raw
        assert not any(secret in line for line in h.logs), h.logs
        assert not any(secret in k[0] for k in h.w._pair_warned), h.w._pair_warned
    st = h.state()
    assert st["dialed"] == rec.url.replace("://", "://***@"), st
    assert st["reason"] == "hello_unrecognized"
    assert h.count("cannot verify the server at http://***@127.0.0.1") >= 1, h.logs
    assert rec.seen == []  # 정규형이 없는 주소에는 hello 도 보내지 않는다


@pytest.mark.parametrize(
    "answer,reason,identity",
    [
        (
            lambda r, s: jbody(421, {"code": "host_not_this_server"}),
            "hello_wrong_address",
            "failing",
        ),
        (lambda r, s: jbody(503, {"error": "busy"}), "hello_no_answer", "unknown"),
        (lambda r, s: jbody(404, {"error": "not found"}), "hello_unrecognized", "unknown"),
        (lambda r, s: jbody(200, {"v": 2}), "hello_unrecognized", "unknown"),
    ],
    ids=["J3", "J4", "J5-404", "J5-v2"],
)
def test_pi36_abfg_hello_failures_never_exit_and_send_no_token(
    tmp_path, rec, coord, answer, reason, identity
):
    rec.routes[("POST", "/pair/hello")] = answer
    h = Harness(tmp_path, rec, coord, max_waits=8)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.check_protocol()
    assert ei.value.code == 0 and ei.value.message == "stopped before registering"
    assert rec.with_authorization() == []
    st = h.state()
    assert (st["server_identity"], st["reason"]) == (identity, reason)


# ════════════════════════════════════════════════════════════════════════════
# 등록 증명 보내기 · PI36 (c)~(i) · PI45 · PI13 (d) · PI53 — 거절의 판정
# ════════════════════════════════════════════════════════════════════════════


def test_register_sends_a_proof_bound_to_a_fresh_hello_challenge(tmp_path, rec, coord):
    challenges: list[str] = []
    hello = coord.hello_route()

    def spy(r: Recorder, s: Seen):
        ans = hello(r, s)
        challenges.append(json.loads(ans[2])["challenge"])
        return ans

    rec.routes[("POST", "/pair/hello")] = spy
    rec.routes[("POST", "/worker/register")] = ok_register
    h = Harness(tmp_path, rec, coord)
    h.w.register()
    h.w.register()
    regs = [s for s in rec.seen if s.path == "/worker/register"]
    assert rec.paths() == ["POST /pair/hello", "POST /worker/register"] * 2  # 등록마다 새 hello
    for s, c in zip(regs, challenges, strict=True):
        proof = json.loads(s.body)["pair_proof"]
        assert proof["challenge"] == c
        want = cp.register_proof_mac(coord.k, coord.pair_id, c, h.w.session_id)
        assert proof["mac"] == want
    assert h.state()["registration"] == "registered"


def test_pi36_c_a_verified_401_at_start_exits_0_with_j6(tmp_path, rec, coord):
    real(rec, coord)
    rec.routes[("POST", "/worker/register")] = lambda r, s: coord.reject(
        s, 401, {"error": "invalid or revoked token"}
    )
    h = Harness(tmp_path, rec, coord)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.code == 0
    assert h.count("rejected this worker's token and proved it") == 1
    st = h.state()
    assert st["registration"] == "failed" and st["reason"] == "token_rejected"
    assert st["reject_verified"] is True
    assert st["last_terminal"]["reason"] == "token_rejected"


@pytest.mark.parametrize("how", ["no_mac", "bad_mac", "replayed", "other_k", "other_path"])
def test_pi45_a_forged_401_never_exits_and_keeps_retrying(tmp_path, rec, coord, how):
    real(rec, coord)
    first: list[Seen] = []
    other = Coordinator()

    def forged(r: Recorder, s: Seen):
        doc = {"error": "invalid or revoked token"}
        if how == "no_mac":
            return jbody(401, doc)
        if how == "bad_mac":
            return jbody(401, {**doc, "pair_reject_mac": "0" * 64})
        if how == "replayed":
            first.append(s)
            if len(first) == 1:
                return jbody(401, doc)
            return coord.reject(first[0], 401, doc)  # 앞선 요청의 nonce 로 계산한 진짜 MAC
        if how == "other_k":
            return coord.reject(s, 401, doc, k=other.k)
        return coord.reject(s, 401, doc, path="/worker/claim")

    rec.routes[("POST", "/worker/register")] = forged
    h = Harness(tmp_path, rec, coord, max_waits=6)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.message == "stopped before registering"
    regs = [s for s in rec.seen if s.path == "/worker/register"]
    assert len(regs) >= 3
    nonces = [s.headers["X-RCM-Pair-Nonce"] for s in regs]
    assert len(set(nonces)) == len(nonces)  # 요청마다 새 nonce
    # 등록 재시도 물러섬 — 사이의 hello 가 J1 이어도 간격이 줄지 않는다
    assert h.waits[:4] == [5.0, 10.0, 20.0, 40.0]
    st = h.state()
    assert (st["registration"], st["reason"], st["reject_verified"]) == (
        "retrying",
        "token_rejected",
        False,
    )
    assert st["last_terminal"] is None
    assert h.count("answered 401 without proof") == 1  # 10분 안에는 한 줄


def test_pi36_e_one_verified_bad_mac_retries_and_registration_resets_the_count(
    tmp_path, rec, coord
):
    real(rec, coord)
    answers = ["bad", "ok", "bad", "bad", "ok"]

    def reg(r: Recorder, s: Seen):
        a = answers.pop(0)
        if a == "ok":
            return ok_register(r, s)
        doc = {"error": "bad pairing proof", "code": "pair_proof_invalid", "reason": "bad_mac"}
        return coord.reject(s, 403, doc)

    rec.routes[("POST", "/worker/register")] = reg
    h = Harness(tmp_path, rec, coord)
    h.w.register()
    assert h.waits == [5.0]  # J7 의 1번째 뒤 고정 5초
    h.w.register()  # 셈은 0 에서 다시 — 두 번 더 받아도 끝나지 않는다
    assert h.waits == [5.0, 5.0, 5.0]
    assert h.state()["registration"] == "registered"


def test_pi36_e_three_verified_bad_macs_exit_0_with_j7(tmp_path, rec, coord):
    real(rec, coord)
    doc = {"error": "bad pairing proof", "code": "pair_proof_invalid", "reason": "bad_mac"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: coord.reject(s, 403, doc)
    h = Harness(tmp_path, rec, coord)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.code == 0
    assert len([s for s in rec.seen if s.path == "/worker/register"]) == 3
    assert h.count("rejected this worker's pairing proof 3 times") == 1
    assert h.state()["last_terminal"]["reason"] == "proof_bad_mac"


def test_pi36_e_unverified_bad_macs_are_not_counted(tmp_path, rec, coord):
    real(rec, coord)
    doc = {"error": "bad pairing proof", "code": "pair_proof_invalid", "reason": "bad_mac"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(403, doc)
    h = Harness(tmp_path, rec, coord, max_waits=6)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.message == "stopped before registering"
    assert len([s for s in rec.seen if s.path == "/worker/register"]) == 6
    st = h.state()
    assert (st["reason"], st["reject_verified"]) == ("proof_bad_mac", False)


@pytest.mark.parametrize("why", ["expired", "reused"])
def test_pi36_h_expired_or_reused_proof_registers_again(tmp_path, rec, coord, why):
    real(rec, coord)
    answers = ["no", "ok"]

    def reg(r: Recorder, s: Seen):
        if answers.pop(0) == "ok":
            return ok_register(r, s)
        return jbody(403, {"error": "x", "code": "pair_proof_invalid", "reason": why})

    rec.routes[("POST", "/worker/register")] = reg
    h = Harness(tmp_path, rec, coord)
    h.w.register()
    assert h.count(f"rejected the pairing proof ({why})") == 1
    assert rec.paths().count("POST /pair/hello") == 2  # 다시 등록하기 전에 새 hello


def test_pi13_a_verified_pool_mismatch_exits_0_naming_the_pool(tmp_path, rec, coord):
    real(rec, coord)
    doc = {"error": "x", "code": "pool_mismatch", "reason": "gpu", "bound_pool": "gpu"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: coord.reject(s, 409, doc)
    h = Harness(tmp_path, rec, coord)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.code == 0  # 종료 2 는 서비스가 되살린다(340)
    assert h.count("""bound to pool 'gpu' and proved it — set pool = "gpu" """.strip()) == 1
    assert h.state()["last_terminal"]["reason"] == "pool_mismatch"


def test_pi13_d_pool_mismatch_without_mac_retries(tmp_path, rec, coord):
    real(rec, coord)
    doc = {"error": "x", "code": "pool_mismatch", "reason": "../evil", "bound_pool": "gpu"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(409, doc)
    h = Harness(tmp_path, rec, coord, max_waits=4)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.message == "stopped before registering"
    assert h.count("bound to pool another pool, without proof") == 1  # 이름 규칙 밖은 싣지 않는다
    st = h.state()
    assert (st["registration"], st["reason"], st["reject_verified"]) == (
        "retrying",
        "pool_mismatch",
        False,
    )


@pytest.mark.parametrize(
    "status,doc",
    [
        (400, {"error": "bad request"}),
        (403, {"error": "this token needs a pairing proof", "code": "pair_proof_required"}),
        (403, {"error": "worker tokens only"}),
        (409, {"error": "lane busy", "code": "lane_busy"}),
        (409, {"error": "protocol 2 required", "code": "protocol_required"}),
    ],
    ids=["400", "proof_required", "403", "409", "protocol_unverified"],
)
def test_pi36_i_other_registration_4xx_retry_in_process_not_exit_2(
    tmp_path, rec, coord, status, doc
):
    real(rec, coord)
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(status, doc)
    h = Harness(tmp_path, rec, coord, max_waits=3)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.code == 0 and ei.value.message == "stopped before registering"
    assert h.count("the coordinator refused registration") == 1
    assert h.count("the server said (not verified)") == 1
    st = h.state()
    assert (st["registration"], st["reason"]) == ("retrying", "registration_refused")


def test_pi53_c_a_verified_protocol_required_still_exits_3(tmp_path, rec, coord):
    real(rec, coord)
    doc = {"error": "protocol 2 required", "code": "protocol_required"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: coord.reject(s, 409, doc)
    h = Harness(tmp_path, rec, coord)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.code == rw.EXIT_PROTOCOL


def test_pi53_a_an_unproved_session_fenced_at_register_retries(tmp_path, rec, coord):
    real(rec, coord)
    doc = {"error": "fenced", "code": "session_fenced"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(409, doc)
    h = Harness(tmp_path, rec, coord, max_waits=3)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.message == "stopped before registering"
    assert not h.w.fenced.is_set()
    st = h.state()
    assert (st["reason"], st["reject_verified"]) == ("fenced", False)
    assert h.count("answered 409 session_fenced without proof") == 1


def test_pi53_d_a_proved_session_fenced_at_register_exits_0(tmp_path, rec, coord):
    real(rec, coord)
    doc = {"error": "fenced", "code": "session_fenced"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: coord.reject(s, 409, doc)
    h = Harness(tmp_path, rec, coord)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.code == 0 and ei.value.message == rw.FENCED
    assert h.state()["last_terminal"]["reason"] == "fenced"


# ════════════════════════════════════════════════════════════════════════════
# 도는 중: heartbeat · claim 의 거절 (J6 · J6′ · J10 · J12 · J12′)
# ════════════════════════════════════════════════════════════════════════════


def registered(tmp_path, rec, coord, **kw) -> Harness:
    real(rec, coord)
    rec.routes[("POST", "/worker/register")] = ok_register
    h = Harness(tmp_path, rec, coord, **kw)
    h.w.register()
    return h


def test_pi53_a_an_unproved_fence_in_heartbeat_does_not_stop_jobs(tmp_path, rec, coord):
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(
        409, {"error": "fenced", "code": "session_fenced"}
    )
    assert h.w.heartbeat_once() is False
    assert not h.w.fenced.is_set() and not h.w.stopping.is_set()
    st = h.state()
    assert (st["registration"], st["reason"], st["reject_verified"]) == (
        "retrying",
        "fenced",
        False,
    )
    assert not h.w.pair.verified()  # 「확인 전」 — 다음 토큰 요청 앞에 hello


def test_pi53_d_a_proved_fence_in_heartbeat_stops_like_m5tb(tmp_path, rec, coord):
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: coord.reject(
        s, 409, {"error": "fenced", "code": "session_fenced"}
    )
    h.w.heartbeat_once()
    assert h.w.fenced.is_set() and h.w.stopping.is_set()
    assert h.state()["last_terminal"]["reason"] == "fenced"


def test_pi19_a_a_proved_401_while_running_starts_finishing(tmp_path, rec, coord):
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: coord.reject(
        s, 401, {"error": "invalid or revoked token"}
    )
    h.w.heartbeat_once()
    assert h.w.finishing == "token_rejected"
    assert not h.w.stopping.is_set()  # 도는 잡은 끝까지 — 바로 멈추지 않는다
    sent = len(rec.with_authorization())
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(200, {})
    h.w.heartbeat_once()
    assert len(rec.with_authorization()) == sent  # 끝내는 중에는 토큰 0(R19)
    assert h.state()["last_terminal"]["reason"] == "token_rejected"


def test_pi19_b_an_unproved_401_in_heartbeat_keeps_working(tmp_path, rec, coord):
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(401, {"error": "bad token"})
    h.w.heartbeat_once()
    assert h.w.finishing is None and not h.w.stopping.is_set()
    st = h.state()
    assert (st["reason"], st["reject_verified"]) == ("token_rejected", False)


@pytest.mark.parametrize(
    "refusal",
    [
        (401, {"error": "invalid or revoked token"}),
        (409, {"error": "fenced", "code": "session_fenced"}),
    ],
    ids=["J6'", "J12'"],
)
def test_g6_a_unproved_heartbeat_refusals_back_off_5_to_60_seconds(tmp_path, rec, coord, refusal):
    """P6 G6 · J6′ · J12′ 표(§4.3): MAC 없는 401 · 409 `session_fenced` 가 이어지면 heartbeat 은
    그 요청을 등록 재시도 물러섬(5 → 10 → 20 → 40 → 60초)으로 다시 보낸다 — heartbeat 주기(5초)
    마다 hello + 요청을 되풀이하지 않는다. 같은 종류의 요청이 2xx 를 받으면 5초로 되돌린다.
    시계는 손으로 민다."""
    status, doc = refusal
    h = registered(tmp_path, rec, coord)
    hellos: list[float] = []
    hello = coord.hello_route()

    def timed_hello(r: Recorder, s: Seen):
        hellos.append(h.clock.t)
        return hello(r, s)

    rec.routes[("POST", "/pair/hello")] = timed_hello
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(status, doc)
    beats: list[float] = []
    for _ in range(60):  # 5분
        before = rec.paths().count("POST /worker/heartbeat")
        h.w.heartbeat_once()
        if rec.paths().count("POST /worker/heartbeat") > before:
            beats.append(h.clock.t)
        h.clock.advance(5)
    gaps = [b - a for a, b in zip(beats, beats[1:], strict=False)]
    assert gaps[:6] == [5.0, 10.0, 20.0, 40.0, 60.0, 60.0], gaps
    assert len(hellos) == len(beats) - 1, (hellos, beats)  # 첫 요청은 등록의 J1 뒤라 hello 없음
    assert not h.w.stopping.is_set() and h.w.finishing is None
    # 2xx 가 물러섬을 되돌린다 — 그 뒤 거절은 다시 5초다
    h.clock.advance(60)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(200, {})
    assert h.w.heartbeat_once() is True
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(status, doc)
    h.w.heartbeat_once()
    sent = rec.paths().count("POST /worker/heartbeat")
    h.clock.advance(5)
    h.w.heartbeat_once()
    assert rec.paths().count("POST /worker/heartbeat") == sent + 1


def test_g6_b_unproved_claim_refusals_back_off_5_to_60_seconds(tmp_path, rec, coord):
    """P6 G6: 레인의 claim 도 J6′ 뒤에는 등록 재시도 물러섬으로 기다린다 — 오늘의 2~4초 물러섬으로
    hello + claim 을 되풀이하지 않는다. 레인의 기다림(`stopping.wait`)은 시험이 시계를 미는
    가짜다."""
    import threading

    h = registered(tmp_path, rec, coord, rand_fn=lambda: 0.0)
    rec.routes[("POST", "/worker/claim")] = lambda r, s: jbody(
        401, {"error": "invalid or revoked token"}
    )
    waits: list[float] = []

    class Stop(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            waits.append(float(timeout or 0))
            h.clock.advance(float(timeout or 0))
            if len(waits) >= 6:
                self.set()
            return self.is_set()

    h.w.stopping = Stop()
    h.w._lane_loop(1)
    assert waits == [5.0, 10.0, 20.0, 40.0, 60.0, 60.0], waits
    assert rec.paths().count("POST /worker/claim") == 6


def test_pi36_j10_a_503_after_verification_sends_no_new_hello(tmp_path, rec, coord):
    h = registered(tmp_path, rec, coord)
    hellos = rec.paths().count("POST /pair/hello")
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(503, {"error": "busy"})
    h.w.heartbeat_once()
    h.w.heartbeat_once()
    assert rec.paths().count("POST /pair/hello") == hellos
    assert rec.paths().count("POST /worker/heartbeat") == 2


def test_pi49_b_a_running_worker_hellos_again_when_its_servers_name_moves(tmp_path, rec, coord):
    """J14 를 워커가 도는 길로 — 등록의 J1 이 관문의 다시 풀기 스레드를 띄우고, 그 스레드가
    30초마다 이름을 푼다. 주소가 바뀌면 다음 heartbeat 앞에 hello 가 있고, 그 hello 가 J1 이 아니면
    토큰은 나가지 않는다(PI49 b · c). 시험은 `recheck_addresses()` 를 부르지 않는다."""
    url = rec.url.replace("127.0.0.1", "localhost")
    names, ticker = Names("127.0.0.1"), Ticker()
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(200, {})
    h = registered(tmp_path, rec, coord, server=url, resolve=names, recheck_wait=ticker)
    try:
        ticker.arrived(1)  # 등록의 J1 뒤 첫 풀기 — 그때의 집합
        h.w.heartbeat_once()
        ticker.tick()
        h.w.heartbeat_once()
        assert rec.paths().count("POST /pair/hello") == 1
        names.answer = {"192.0.2.9"}
        rec.routes[("POST", "/pair/hello")] = impostor_hello  # 바뀐 주소의 장치
        ticker.tick()
        sent = len(rec.with_authorization())
        h.w.heartbeat_once()
        assert rec.paths()[-1] == "POST /pair/hello"
        assert len(rec.with_authorization()) == sent  # J2 — 토큰 0
        assert not h.w.stopping.is_set()  # 끝내지 않는다(PI49 c)
        assert h.state()["reason"] == "hello_bad_mac"
        assert set(names.threads) == {"rcm-pair-recheck"}
    finally:
        ticker.close()
        h.w.pair.stop()


@pytest.mark.parametrize(
    "refusal",
    [
        (409, {"error": "fenced", "code": "session_fenced"}, "fenced"),
        (401, {"error": "invalid or revoked token"}, "token_rejected"),
    ],
    ids=["J12'", "J6'"],
)
def test_pi53_a_an_unproved_refusal_of_a_dead_sessions_finish_keeps_the_result(
    tmp_path, rec, coord, monkeypatch, refusal
):
    """P3 1라운드 MED 4: 죽은 세션 D 의 보고 보내기도 J12′ · J6′ 를 지난다(343). MAC 이
    검증되지 않은 409 `session_fenced` · 401 이 D 의 끝난 결과를 버리거나 큐를 멈추지 않는다 —
    「확인 전」 으로 돌아가 같은 finish 를 다시 보내고, 원래 결과(성공)가 서버에 닿는다."""
    import test_worker_outbox_m5tb as tb

    monkeypatch.setattr(rw, "BACKOFF_START_SECONDS", 0.001)
    monkeypatch.setattr(rw, "BACKOFF_MAX_SECONDS", 0.002)
    monkeypatch.setattr(rw, "LOG_FLUSH_SECONDS", 0.01)
    status, doc, reason = refusal
    clock = tb.WClock()
    fake = tb.FakeServer(clock)
    w1 = tb.wworker(tmp_path, fake, clock)
    w1.prepare_sessions()
    tb.ended_queue(w1, 7, b"done\n")
    tb.die(w1)
    real(rec, coord)
    fake.pair = rc.PairGate(rec.url, coord.pair_secret)  # 짝지은 워커의 관문(IP — 이름 풀이 0)
    fake.script["finish"] = [rc.ClientError(status, doc["error"], doc)]  # MAC 없음
    w2 = tb.restart(tmp_path, fake, clock)
    assert w2.pair is fake.pair
    w2.send_dead_queues()
    finishes = [c for c in fake.calls if c[0] == "finish"]
    assert [c[3] for c in finishes] == [tb.SUCCEEDED, tb.SUCCEEDED], fake.calls
    assert not w2.fenced.is_set() and w2.finishing is None
    assert any("without proof from the coordinator" in line for line in w2.logs), w2.logs


def test_pi19_a_a_proved_401_on_a_dead_sessions_report_ends_before_registering(
    tmp_path, rec, coord, monkeypatch
):
    """P3 1라운드 MED 4 의 짝: D 의 보고가 MAC 이 검증된 401(J6)을 받으면 그 큐는 디스크에 남고
    (다음 짝지은 프로세스가 보낸다), 기동 중인 이 프로세스는 등록하지 않고 끝난다(0) — 끝내는
    중의 토큰 0(R19)을 등록이 「연결 실패」 로 끝없이 다시 하지 않는다."""
    import test_worker_outbox_m5tb as tb

    monkeypatch.setattr(rw, "BACKOFF_START_SECONDS", 0.001)
    monkeypatch.setattr(rw, "BACKOFF_MAX_SECONDS", 0.002)
    monkeypatch.setattr(rw, "LOG_FLUSH_SECONDS", 0.01)
    clock = tb.WClock()
    fake = tb.FakeServer(clock)
    w1 = tb.wworker(tmp_path, fake, clock)
    w1.prepare_sessions()
    tb.ended_queue(w1, 7, b"done\n")
    tb.die(w1)
    real(rec, coord)  # 등록이 hello 까지 가면(변이) J1 로 답해 등록 요청이 나간다 — 매달리지 않는다
    fake.pair = rc.PairGate(rec.url, coord.pair_secret)
    proved = rc.ClientError(401, "invalid or revoked token", {"error": "invalid or revoked token"})
    proved.reject_verified = True
    fake.script["finish"] = [proved]
    w2 = tb.restart(tmp_path, fake, clock)
    w2.send_dead_queues()
    assert w2.terminal_reason == "token_rejected"
    with pytest.raises(rw.WorkerExit) as ei:
        w2.register()
    assert ei.value.code == 0
    assert [c for c in fake.calls if c[0] == "register"] == []
    kept = json.loads((w1._job_dir(7) / rw.OUTBOX_FILE).read_text())
    assert kept["finish"]["outcome"] == tb.SUCCEEDED and not kept.get("done")  # 디스크에 남는다


def test_pi19_a_a_proved_401_on_one_of_two_dead_queues_ends_the_start_and_keeps_both(
    tmp_path, rec, coord, monkeypatch
):
    """P3 2라운드 HIGH 2: 죽은 세션의 큐가 둘이다. 큐 A(#7)의 finish 가 MAC 이 검증된 401(J6)을
    받아 끝내는 중이 되면, 503 뒤 물러서던 큐 B(#8)도 멈춘다 — 등록 대기 300초를 세지 않는
    「연결 실패」(`PairClosed`)로 끝없이 다시 하지 않는다. 기동은 등록 없이 끝나고(0) 두 큐는
    디스크에 남는다. 진짜 `WorkerClient` · 관문 · 기록 서버이고, 단조 시계는 손으로만 민다(300초
    상한이 끝낸 것이 아니다). B 의 물러섬은 60초라 끝내는 중을 보지 않으면 그 사이 멈추지 않는다."""
    import threading

    import test_worker_outbox_m5tb as tb

    monkeypatch.setattr(rw, "BACKOFF_START_SECONDS", 60.0)
    monkeypatch.setattr(rw, "BACKOFF_MAX_SECONDS", 60.0)
    monkeypatch.setattr(rw, "LOG_FLUSH_SECONDS", 0.01)
    real(rec, coord)
    rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w1"})
    h1 = Harness(tmp_path, rec, coord)
    h1.w.prepare_sessions()
    for jid in (7, 8):
        tb.ended_queue(h1.w, jid, b"done\n")
        rec.routes[("POST", f"/worker/jobs/{jid}/log")] = lambda r, s: jbody(200, {"offset": 5})
    tb.die(h1.w)
    b_refused = threading.Event()

    def finish_b(r: Recorder, s: Seen):
        b_refused.set()
        return jbody(503, {"error": "busy"})

    def finish_a(r: Recorder, s: Seen):
        b_refused.wait(10)  # B 가 물러서기 시작한 뒤에 J6
        return coord.reject(s, 401, {"error": "invalid or revoked token"})

    rec.routes[("POST", "/worker/jobs/7/finish")] = finish_a
    rec.routes[("POST", "/worker/jobs/8/finish")] = finish_b
    h2 = Harness(tmp_path, rec, coord)
    h2.w.prepare_sessions()
    started = h2.clock.t
    t = threading.Thread(target=h2.w.send_dead_queues, daemon=True)
    t.start()
    t.join(10)  # 안전 한도 — 고친 길은 B 의 물러섬을 기다리지 않고 곧 끝난다
    stuck = t.is_alive()
    if stuck:
        h2.w.stopping.set()
        t.join(5)
    assert not stuck, h2.logs
    assert h2.clock.t == started
    assert h2.w.terminal_reason == "token_rejected"
    with pytest.raises(rw.WorkerExit) as ei:
        h2.w.register()
    assert ei.value.code == 0
    assert "POST /worker/register" not in rec.paths()
    for jid in (7, 8):
        kept = json.loads((h1.w._job_dir(jid) / rw.OUTBOX_FILE).read_text())
        assert kept["finish"]["outcome"] == tb.SUCCEEDED and not kept.get("done")


def test_pi19_a_a_closed_gate_is_not_a_connection_failure_for_a_dead_queue(tmp_path, rec, coord):
    """P3 2라운드 HIGH 2 의 둘째 자리: 끝내는 중의 관문(`PairClosed`, 상태 0)은 연결 실패가
    아니다. 죽은 세션의 큐는 그 자리에서 멈추고 디스크에 남는다 — 실패로 세며 다시 하지 않는다."""
    import test_worker_outbox_m5tb as tb

    real(rec, coord)
    rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w1"})
    h1 = Harness(tmp_path, rec, coord)
    h1.w.prepare_sessions()
    tb.ended_queue(h1.w, 7, b"done\n")
    tb.die(h1.w)
    h2 = Harness(tmp_path, rec, coord)
    h2.w.prepare_sessions()
    (sender,) = h2.w.dead_queues()
    assert sender._refused("finish", rc.PairClosed("token rejected")) is True
    assert sender.halt.is_set()
    assert (sender.failures, sender.answered) == (0, False)
    assert not any("retrying" in line for line in h2.logs), h2.logs
    kept = json.loads((h1.w._job_dir(7) / rw.OUTBOX_FILE).read_text())
    assert kept["finish"]["outcome"] == tb.SUCCEEDED and not kept.get("done")


def test_reregister_into_finishing_says_the_finishing_sentence_not_an_empty_reason(
    tmp_path, rec, coord
):
    """P3 1라운드 LOW 8: 보고의 409 `not_registered` → 재등록이 검증된 J9 를 받아 끝내는 중이
    되면(`PairFinishing`), 그 줄은 빈 이유(`…: `)가 아니라 §4.3 「끝내는 중(되풀이)」 문장이다."""
    h = registered(tmp_path, rec, coord)
    h.w._observers[7] = object()  # 도는 잡 하나
    doc = {"error": "pool", "code": "pool_mismatch", "reason": "mac2"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: coord.reject(s, 409, doc)
    h.w._reregister("#7 log")
    assert h.w.finishing == "pool_mismatch"
    assert not any(line.endswith(": ") for line in h.logs), h.logs
    assert (
        h.count(
            "stopping: this worker's token is bound to another pool — waiting for 1 running job(s);"
            " cancel requests cannot reach this worker now"
        )
        == 1
    ), h.logs


@pytest.mark.parametrize("when", ["backoff", "hello"])
def test_g1_a_reregistering_lane_ends_in_finishing_when_another_thread_gets_a_proved_401(
    tmp_path, rec, coord, when
):
    """P6 G1: 레인 1 의 claim 이 409 `not_registered` 를 받아 재등록한다. 그 등록 루프가 도는
    동안 다른 스레드가 끝내는 중이 된다 — `backoff`: 등록이 MAC 없는 401(J6′)로 등록 재시도
    물러섬에 있을 때 heartbeat 이 MAC 이 검증된 401(J6)을 받는다. `hello`: 등록 직전의 hello 와
    등록 요청 사이에 끝내는 중이 되어 관문이 닫힌다(`PairClosed`). 어느 쪽이든 재등록은 끝내는
    중을 보고 바로 끝난다(`PairFinishing`, 종료 0 의 길) — hello 를 더 보내지 않고, 닫힌 관문을
    연결 실패로 보고 5초마다 다시 하지 않는다. 레인은 끝내는 중으로 빠지고 워커 전체를 멈추지
    않는다(도는 잡은 끝까지 돈다, R19). 옛 길은 진짜 5초를 자므로, 그 다시 하기 줄이 나오면
    시험이 멈춤을 켜서 매달리지 않게 한다."""
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/claim")] = lambda r, s: jbody(
        409, {"error": "worker not registered", "code": "not_registered"}
    )
    hellos_at_finishing: list[int] = []
    if when == "backoff":
        rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(
            401, {"error": "invalid or revoked token"}
        )
        rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: coord.reject(
            s, 401, {"error": "invalid or revoked token"}
        )
        inner = h.wait

        def wait(seconds: float) -> bool:
            if h.w.finishing is None:
                h.w.heartbeat_once()  # 다른 스레드의 검증된 J6
                hellos_at_finishing.append(rec.paths().count("POST /pair/hello"))
            return inner(seconds)

        h.w._wait = wait
    else:
        hello = coord.hello_route()

        def finishing_hello(r: Recorder, s: Seen):
            ans = hello(r, s)
            if h.w.finishing is None:
                h.w._begin_finishing("token_rejected")  # 다른 스레드가 그 사이에 받은 J6
                hellos_at_finishing.append(rec.paths().count("POST /pair/hello"))
            return ans

        rec.routes[("POST", "/pair/hello")] = finishing_hello

    def log(line: str) -> None:
        h.logs.append(line)
        if line.startswith("register: "):
            h.w.stopping.set()  # 옛 길(진짜 5초 잠)을 끊는다

    h.w.log = log
    h.w._lane_loop(1)
    assert h.w.finishing == "token_rejected"
    assert hellos_at_finishing, h.logs
    assert rec.paths().count("POST /pair/hello") == hellos_at_finishing[0], rec.paths()
    assert rec.paths().count("POST /worker/register") == (2 if when == "backoff" else 1)
    assert not any(line.startswith("register: ") for line in h.logs), h.logs
    assert not h.w.stopping.is_set(), h.logs
    assert h.w.exit_code == 0


# ════════════════════════════════════════════════════════════════════════════
# 다시 찾기 검증(310) · A2 — PI4 · PI41
# ════════════════════════════════════════════════════════════════════════════


@pytest.fixture
def others():
    made: list[Recorder] = []

    def make() -> Recorder:
        r = Recorder()
        made.append(r)
        return r

    yield make
    for r in made:
        r.close()


def test_pi4_a_rediscovery_moves_only_to_the_candidate_that_proves_itself(
    tmp_path, rec, coord, others
):
    fake, moved = others(), others()
    fake.routes[("POST", "/pair/hello")] = impostor_hello
    real(moved, coord)
    rec.routes[("POST", "/pair/hello")] = lambda r, s: "drop"
    h = Harness(tmp_path, rec, coord, discover=lambda: [fake.url, moved.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h.w._connection_failed()
    assert h.w.client.server == moved.url
    assert h.count(f"server moved: {rec.url} → {moved.url}") == 1
    assert fake.with_authorization() == [] and set(fake.paths()) == {"POST /pair/hello"}


def test_pi1_b_rediscovery_finding_only_an_impostor_does_not_move(tmp_path, rec, coord, others):
    fake = others()
    fake.routes[("POST", "/pair/hello")] = impostor_hello
    h = Harness(tmp_path, rec, coord, discover=lambda: [fake.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h.w._connection_failed()
    assert h.w.client.server == rec.url
    assert h.count("server moved") == 0
    assert fake.with_authorization() == []


def test_pi4_c_two_proving_servers_are_ambiguous_and_nine_candidates_get_eight_hellos(
    tmp_path, rec, coord, others
):
    a, b = others(), others()
    real(a, coord)
    real(b, coord)
    h = Harness(tmp_path, rec, coord, discover=lambda: [a.url, b.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h.w._connection_failed()
    assert h.w.client.server == rec.url
    assert h.count("a copied data_dir is not supported") == 1
    assert h.state()["reason"] == "discovery_ambiguous"
    many = [others() for _ in range(9)]
    h2 = Harness(tmp_path / "2", rec, coord, discover=lambda: [m.url for m in many])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h2.w._connection_failed()
    assert [len(m.seen) for m in many] == [1] * 8 + [0]


@pytest.mark.parametrize("made_by", ["rcm worker", "RemoteWorker", "moved", "rediscovered"])
def test_pi16_b_every_worker_client_asks_the_spec_of_its_configs_pool(
    tmp_path, rec, coord, others, made_by
):
    """§13 「PR2」 4번 · §4.5 「질의 `pool`」: `rcm worker` 가 만드는 클라이언트, `RemoteWorker` 가
    스스로 만드는 것(짝지은 `auto`), 다시 찾아 옮긴 뒤 만드는 것(짝지은 · 짝짓지 않은 길) 모두
    `/worker/spec?pool=<설정의 풀>` 을 묻는다 — 등록 전 서버가 `default` 로 거르지 않게."""
    from remote_ci_monitor import cli

    target = others()
    target.routes[("GET", "/worker/spec")] = spec_ok
    real(target, coord)  # 짝지은 클라이언트는 hello J1 뒤에만 spec 을 묻는다
    cfg = WorkerConfig(
        server=target.url,
        token=coord.token,
        pair_secret=coord.pair_secret,
        data_dir=str(tmp_path / "data"),
        name="w1",
        pool="mac2",
    )
    if made_by == "rcm worker":
        client = cli._worker_client(cfg)
    elif made_by == "RemoteWorker":
        client = rw.RemoteWorker(cfg, log=lambda m: None).client
    elif made_by == "moved":
        h = Harness(tmp_path, rec, coord, pool="mac2", discover=lambda: [target.url])
        h.w._move_to(target.url)
        client = h.w.client
    else:
        cfg.pair_secret = ""
        w = rw.RemoteWorker(cfg, log=lambda m: None, rediscover=lambda: target.url)
        w.client = rc.WorkerClient(rec.url, coord.token, pool="mac2")
        for _ in range(rw.REDISCOVER_AFTER_FAILURES):
            w._connection_failed()
        client = w.client
    assert client.server == target.url
    client.spec()
    assert "GET /worker/spec?pool=mac2" in [f"{s.method} {s.path}" for s in target.seen]


def test_pi4_a_moving_to_another_server_moves_the_follow_gate_too(tmp_path, rec, coord, others):
    """P3 1라운드 LOW 6: 서버를 옮기면(`_move_to`) 따라가기(health · wheel)의 관문도 새 서버의
    것이다 — 옛 서버의 관문이 남으면 따라가기가 옛 주소에 hello 하고 토큰을 싣는다. 옛 관문의
    다시 풀기는 멈춘다."""
    from remote_ci_monitor import follow

    moved = others()
    real(moved, coord)
    h = Harness(tmp_path, rec, coord)
    old = h.w.pair
    follow.set_pair_gate(old)
    try:
        h.w._move_to(moved.url)
        assert h.w.pair is not old and h.w.pair.server == moved.url
        assert follow._PAIR_GATE is h.w.pair
        assert old._recheck_stopped
    finally:
        follow.set_pair_gate(None)


def test_pi4_a_after_moving_follow_sends_no_token_to_the_old_server(tmp_path, rec, coord, others):
    """P3 2라운드 HIGH 1: 서버를 옮긴 뒤(`_move_to`) 따라가기의 관문은 새 서버의 것이다. 그런데
    따라가기 ②(`_worker_follow_409`)는 `cfg.server` 로 요청한다 — 그 값이 옛 서버면 새 서버의
    J1 으로 옛 서버에 토큰이 나간다. 관문은 자기가 확인한 서버로 가는 요청에만 토큰을 싣고,
    옮기면 따라가기가 읽는 서버 값도 새 서버다."""
    from remote_ci_monitor import follow

    moved = others()
    real(rec, coord)
    real(moved, coord)
    for r in (rec, moved):
        r.routes[("GET", "/api/health")] = lambda r, s: jbody(200, {"ok": True, "version": "x"})
    h = Harness(tmp_path, rec, coord)
    follow.set_pair_gate(h.w.pair)
    try:
        h.w._move_to(moved.url)
        try:  # 옛 서버로 가는 따라가기 요청 — 새 서버의 관문은 그 요청에 토큰을 싣지 않는다
            follow.server_info(rec.url, coord.token, root=tmp_path / "c1", now=0.0, ttl=0)
        except follow.FollowError:
            pass
        assert rec.with_authorization() == []
        assert h.cfg.server == moved.url  # 따라가기 ② 가 읽는 서버
        try:  # 본문은 이 시험의 관심이 아니다(버전 형식) — 토큰이 새 서버로 갔나만 본다
            follow.server_info(h.cfg.server, coord.token, root=tmp_path / "c2", now=0.0, ttl=0)
        except follow.FollowError:
            pass
        assert [s.path for s in moved.with_authorization()] == ["/api/health"]
    finally:
        follow.set_pair_gate(None)
        h.w.pair.stop()


def test_pi41_a2_paired_auto_with_no_proving_server_keeps_trying(tmp_path, rec, coord, others):
    fake = others()
    fake.routes[("POST", "/pair/hello")] = impostor_hello
    h = Harness(tmp_path, rec, coord, server="auto", discover=lambda: [fake.url], max_waits=4)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.find_paired_server()
    assert ei.value.message == "stopped before registering"
    assert h.waits == [5.0, 10.0, 20.0, 40.0]
    st = h.state()
    assert (st["server_identity"], st["reason"]) == ("unknown", "discovery_none")
    real(fake, coord)
    h.w.stopping.clear()
    h.w.find_paired_server()
    assert h.w.client.server == fake.url


def test_g4_a_paired_auto_worker_writes_its_state_file_while_it_looks_for_the_server(
    tmp_path, rec, coord, others
):
    """P6 G4 · A2(§4.3 「auto 표」): 짝지은 `auto` 워커가 증명하는 서버를 찾는 동안에도 상태
    파일은 이 프로세스의 것이다 — `unknown` · `discovery_none`, 지난 프로세스의 `last_terminal`
    은 그대로 옮긴다. `rcm worker --check` · doctor 가 읽는 것은 메모리가 아니라 그 파일이다. 옛
    길은 찾기 단계가 끝나야 파일을 시작해, 그 사이에는 지난 프로세스의 끝난 파일이 보였다. 찾기를
    멈추면 `exited` 를 쓴다. 쓰는 스레드 대신 시작한 쓰기가 바뀔 때마다 그 자리에서 쓴다 — 스레드가
    깨어 쓰는 때를 기다리지 않는다."""
    import os

    class SyncWriter(ps.PairStateWriter):
        started = False

        def start(self, *, thread: bool = True) -> None:
            super().start(thread=False)
            self.started = True

        def update(self, **fields: Any) -> None:
            super().update(**fields)
            if self.started:
                self.write()  # 시작한 쓰기의 스레드가 깨어 하는 일

    prev = ps.PairStateWriter(tmp_path / "data", coord.pair_id, pid=os.getpid() + 100000)
    prev.start(thread=False)
    prev.terminal("token_rejected")
    prev.close(0, "token_rejected")
    fake = others()
    fake.routes[("POST", "/pair/hello")] = impostor_hello
    writer = SyncWriter(tmp_path / "data", coord.pair_id)
    h = Harness(
        tmp_path,
        rec,
        coord,
        server="auto",
        discover=lambda: [fake.url],
        max_waits=2,
        pair_state=writer,
    )
    seen: list[dict[str, Any]] = []
    inner = h.wait

    def wait(seconds: float) -> bool:
        if not seen:
            status, doc = ps.read_pair_state(h.cfg.data_path, coord.pair_id)
            assert status == "ok"
            seen.append(doc)
        return inner(seconds)

    h.w._wait = wait
    with pytest.raises(rw.WorkerExit):
        h.w.find_paired_server()
    (doc,) = seen
    assert doc["pid"] == os.getpid() and doc["exited"] is None, doc
    assert (doc["server_identity"], doc["reason"]) == ("unknown", "discovery_none")
    assert doc["last_terminal"]["reason"] == "token_rejected"
    j = ps.judge_pair_state(doc, datetime.now(UTC), alive=ps.writer_alive(doc))
    assert "a new process" in j.text and "no server on this network proves" in j.text, j.text
    status, after = ps.read_pair_state(h.cfg.data_path, coord.pair_id)
    assert after["exited"]["reason"] == "stopped" and after["exited"]["code"] == 0


# ════════════════════════════════════════════════════════════════════════════
# 상태 파일 수명(PI39) · 비밀 0(PI17)
# ════════════════════════════════════════════════════════════════════════════


def test_pi39_d_a_j7_exit_at_start_leaves_last_terminal_and_exited(tmp_path, rec, coord):
    real(rec, coord)
    rec.routes[("GET", "/worker/spec")] = spec_ok
    rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w1"})
    doc = {"error": "bad pairing proof", "code": "pair_proof_invalid", "reason": "bad_mac"}
    rec.routes[("POST", "/worker/register")] = lambda r, s: coord.reject(s, 403, doc)
    h = Harness(tmp_path, rec, coord)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.run()
    assert ei.value.code == 0
    status, got = ps.read_pair_state(h.cfg.data_path, coord.pair_id)
    assert status == "ok"
    assert got["last_terminal"]["reason"] == "proof_bad_mac"
    assert got["exited"]["reason"] == "proof_bad_mac" and got["exited"]["code"] == 0
    raw = ps.state_path(h.cfg.data_path, coord.pair_id).read_text()
    for secret in (coord.token, coord.pair_secret, coord.k.hex(), h.w.session_id):
        assert secret not in raw
        assert not any(secret in line for line in h.logs)
    for s in rec.seen:
        nonce = s.headers.get("X-RCM-Pair-Nonce")
        if nonce:
            assert nonce not in raw


# ════════════════════════════════════════════════════════════════════════════
# CLI — A1 · A3 · A4 · A7 · A8 (PI3 · PI41), `rcm worker --check` 의 행, `rcm init worker`(PI42)
# ════════════════════════════════════════════════════════════════════════════

A1 = 'server = "auto" needs a paired worker'
A7 = 'server = "auto" with a token needs a paired client'


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.chdir(tmp_path)
    for var in ("XDG_CONFIG_HOME", "RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


@pytest.fixture
def mdns(monkeypatch):
    from remote_ci_monitor import cli
    from test_cli_discover import FakeDiscover

    def use(*results) -> FakeDiscover:
        fake = FakeDiscover(results)
        monkeypatch.setattr(cli, "discover", fake)
        return fake

    return use


def cli_run(capsys, argv: list[str]) -> tuple[int, str, str]:
    from remote_ci_monitor import cli

    try:
        code = cli.main(argv)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 2
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def toml(path, text: str):
    path.write_text(text)
    path.chmod(0o600)
    return path


def row_of(out: str, name: str) -> tuple[str, str] | None:
    import re

    m = re.search(rf"^(ok |FAIL|warn)  {re.escape(f'{name:<13}')} (.*)$", out, re.M)
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def found_at(rec: Recorder, name: str = "macmini"):
    from test_cli_discover import found

    return found(name, "127.0.0.1", rec.httpd.server_address[1])


@pytest.mark.parametrize("check", [False, True], ids=["worker", "worker--check"])
def test_pi3_a_unpaired_auto_worker_is_refused_before_any_mdns_query(
    home, mdns, capsys, monkeypatch, check
):
    fake = mdns()

    class NoWorker:
        # 거절이 빠지면 워커가 「auto」 주소로 끝없이 다시 시도한다 — 시험이 매달리지 않게
        # 바로 끝낸다
        def __init__(self, *a: Any, **kw: Any) -> None:
            raise rw.WorkerExit(0, "a worker was made")

    monkeypatch.setattr(rw, "RemoteWorker", NoWorker)
    cfg = toml(home / "worker.toml", 'server = "auto"\ntoken = "t-1"\n')
    argv = ["worker", "--config", str(cfg), "--data", str(home / "wd")]
    code, out, err = cli_run(capsys, argv + (["--check"] if check else []))
    assert code == 2
    assert A1 in err and "rcm setup --role worker --pair" in err
    assert not fake.called  # 질의 0(A1 · A3)


def test_pi3_b_unpaired_client_with_a_token_and_auto_is_refused_before_mdns(home, mdns, capsys):
    fake = mdns()
    cfg = toml(home / "client.toml", 'server = "auto"\ntoken = "t-1"\n')
    code, out, err = cli_run(capsys, ["jobs", "--client-config", str(cfg)])
    assert code == 2 and A7 in err, err
    assert not fake.called


def test_pi41_a8_tokenless_auto_client_still_discovers(home, mdns, capsys):
    fake = mdns()
    cfg = toml(home / "client.toml", 'server = "auto"\n')
    cli_run(capsys, ["jobs", "--client-config", str(cfg)])
    assert fake.called  # 오늘대로 찾는다(따라가기만 없다, 300)


def worker_toml(home, coord: Coordinator, server: str) -> Any:
    return toml(
        home / "worker.toml",
        f'server = "{server}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n',
    )


def test_pi1_a_worker_check_against_an_impostor_fails_identity_and_sends_no_token(
    home, rec, coord, capsys
):
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    cfg = worker_toml(home, coord, rec.url)
    code, out, err = cli_run(
        capsys, ["worker", "--check", "--config", str(cfg), "--data", str(home / "wd")]
    )
    assert code == 1
    state, detail = row_of(out, "server identity")
    assert state == "FAIL" and "could not prove it is the coordinator" in detail
    assert row_of(out, "token") == ("warn", "— skipped: server not verified")
    assert rec.with_authorization() == []
    assert row_of(out, "worker state")[0] == "warn"  # 이 설정으로 돈 워커가 아직 없다


def test_worker_check_against_the_real_coordinator_verifies_then_uses_the_token(
    home, rec, coord, capsys
):
    real(rec, coord)
    rec.routes[("GET", "/api/health")] = lambda r, s: jbody(200, {"ok": True, "version": "x"})
    rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w1", "kind": "worker"})
    rec.routes[("GET", "/worker/spec")] = spec_ok
    cfg = worker_toml(home, coord, rec.url)
    code, out, err = cli_run(
        capsys, ["worker", "--check", "--config", str(cfg), "--data", str(home / "wd")]
    )
    assert row_of(out, "server identity")[0] == "ok", out + err
    assert row_of(out, "token")[0] == "ok", out + err
    assert rec.paths()[0] == "POST /pair/hello"


def test_pi26_unpaired_worker_check_warns_not_paired(home, rec, capsys):
    rec.routes[("GET", "/api/health")] = lambda r, s: jbody(200, {"ok": True, "version": "x"})
    cfg = toml(home / "worker.toml", f'server = "{rec.url}"\ntoken = "t-1"\n')
    code, out, err = cli_run(
        capsys, ["worker", "--check", "--config", str(cfg), "--data", str(home / "wd")]
    )
    state, detail = row_of(out, "server identity")
    assert state == "warn" and detail.startswith("not paired")
    assert row_of(out, "worker state") is None


def test_pi41_a4_paired_auto_check_with_only_an_impostor_fails_without_asking(
    home, rec, coord, mdns, capsys, monkeypatch
):
    from remote_ci_monitor import doctor

    monkeypatch.setattr(doctor, "ask", lambda q: pytest.fail("A4 does not ask"))
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    mdns(found_at(rec))
    cfg = worker_toml(home, coord, "auto")
    code, out, err = cli_run(
        capsys, ["worker", "--check", "--config", str(cfg), "--data", str(home / "wd")]
    )
    assert code == 1
    assert row_of(out, "server identity") == (
        "FAIL",
        "no server on this network proves this worker's identity",
    )
    assert rec.with_authorization() == []


def test_pi41_a4_paired_auto_check_picks_the_proving_server_without_asking(
    home, rec, coord, mdns, capsys, monkeypatch
):
    from remote_ci_monitor import doctor

    monkeypatch.setattr(doctor, "ask", lambda q: pytest.fail("A4 does not ask"))
    real(rec, coord)
    mdns(found_at(rec))
    cfg = worker_toml(home, coord, "auto")
    code, out, err = cli_run(
        capsys, ["worker", "--check", "--config", str(cfg), "--data", str(home / "wd")]
    )
    assert row_of(out, "server identity")[0] == "ok", out + err


def test_pi1_shelf_get_with_the_configs_own_url_hellos_before_the_token(home, rec, coord, capsys):
    """P3 1라운드 HIGH 2: `rcm shelf get <URL>` 의 URL 이 설정의 서버와 같으면 토큰을 싣는다. 짝지은
    설정이면 그 토큰도 hello 를 지난 뒤에만 — 그 주소의 위장 서버는 hello 만 받는다."""
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    rec.routes[("GET", "/api/health")] = lambda r, s: jbody(200, {"ok": True, "version": "x"})
    rec.routes[("GET", "/api/shelf/412")] = lambda r, s: jbody(404, {"error": "not found"})
    cfg = toml(
        home / "client.toml",
        f'server = "{rec.url}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n',
    )
    argv = ["shelf", "get", f"{rec.url}/shelf/412/", "--output", str(home / "out")]
    code, out, err = cli_run(capsys, argv + ["--client-config", str(cfg)])
    assert rec.with_authorization() == [], rec.paths()
    assert code == 2 and "could not prove it is the coordinator" in err, err


@pytest.mark.parametrize("server", ["", "auto"], ids=["empty", "auto"])
def test_pi41_a2_a_paired_worker_with_an_empty_server_looks_for_it_like_auto(
    home, rec, coord, mdns, capsys, monkeypatch, server
):
    """P3 1라운드 MED 3: `server` 가 빈(기본값) 짝지은 워커는 `auto` 와 같다(A2) — 후보 hello 로
    서버를 찾는다. 「no server configured」 로 종료 3 이 아니다."""
    from remote_ci_monitor import follow

    real(rec, coord)
    mdns(found_at(rec))
    ran: list[str] = []

    def run(self: Any) -> int:
        ran.append(self.client.server)
        return 0

    monkeypatch.setattr(rw.RemoteWorker, "run", run)
    monkeypatch.setattr(follow, "_PAIR_GATE", None)
    monkeypatch.setattr("signal.signal", lambda *a: None)
    cfg = worker_toml(home, coord, server)
    code, out, err = cli_run(capsys, ["worker", "--config", str(cfg), "--data", str(home / "wd")])
    assert (code, ran) == (0, [rec.url]), err
    assert rec.paths()[0] == "POST /pair/hello"


def test_worker_restores_sigint_and_sigterm_handlers_when_it_returns(
    home, rec, coord, mdns, capsys, monkeypatch
):
    """`rcm worker` 가 끝나고 돌아오면 SIGINT · SIGTERM 처리기는 들어올 때 그대로다 — 같은
    프로세스의 다음 시험(`signal.default_int_handler` 를 보는 것)이 새 처리기를 물려받지 않는다."""
    import signal

    from remote_ci_monitor import follow

    real(rec, coord)
    mdns(found_at(rec))
    monkeypatch.setattr(rw.RemoteWorker, "run", lambda self: 0)
    monkeypatch.setattr(follow, "_PAIR_GATE", None)
    # 시험이 끝나면 pytest 가 처리기를 되돌려 주지 않으니, 샌 처리기는 여기서 치운다
    before = {n: signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM)}
    try:
        cfg = worker_toml(home, coord, "auto")
        code, _out, err = cli_run(
            capsys, ["worker", "--config", str(cfg), "--data", str(home / "wd")]
        )
        after = {n: signal.getsignal(n) for n in before}
    finally:
        for n, old in before.items():
            signal.signal(n, old)
    assert code == 0, err
    assert after == before


def test_pi24_c_paired_client_against_an_impostor_exits_2_before_sending_anything(
    home, rec, coord, capsys
):
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    cfg = toml(
        home / "client.toml",
        f'server = "{rec.url}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n',
    )
    code, out, err = cli_run(capsys, ["jobs", "--client-config", str(cfg)])
    assert code == 2, err
    assert "could not prove it is the coordinator" in err and "nothing was sent" in err
    assert set(rec.paths()) == {"POST /pair/hello"}
    assert rec.with_authorization() == []


def test_pi42_a_init_worker_says_pair_first_and_writes_the_unfinished_template(home, capsys, mdns):
    fake = mdns()
    path = home / "w.toml"
    code, out, err = cli_run(capsys, ["init", "worker", "--path", str(path)])
    assert code == 0 and out.strip() == str(path)
    lines = err.splitlines()
    assert lines[0] == (
        "worker.toml is not finished: pair this machine first — on the coordinator: rcm pair"
        " --worker; here: rcm setup --role worker --pair --server <URL it printed> --force"
    )
    assert lines[1] == (
        "or write the coordinator's URL in server and use a token from rcm token add <name>"
        " --worker (RCM_WORKER_TOKEN, or token in this file)"
    )
    assert (path.stat().st_mode & 0o777) == 0o600
    assert 'server = "auto"' in path.read_text()
    # (c) 그 파일 그대로 `rcm worker` — A1 · 종료 2 · 질의 0
    code, out, err = cli_run(capsys, ["worker", "--config", str(path), "--data", str(home / "wd")])
    assert code == 2 and A1 in err and not fake.called


def test_pi42_b_template_and_example_are_the_same_bytes_and_say_pair_first():
    from pathlib import Path

    import remote_ci_monitor

    tpl = Path(remote_ci_monitor.__file__).parent / "templates" / "worker.toml"
    ex = Path(__file__).resolve().parents[1] / "examples" / "worker.toml"
    assert tpl.read_bytes() == ex.read_bytes()
    text = tpl.read_text()
    assert text.startswith(
        "# rcm worker configuration — another computer that runs jobs for the build machine.\n"
        "# Pair first — it writes this file with the token and pair_secret:\n"
        "#   on the coordinator:  rcm pair --worker [--pool P]\n"
        "#   on this machine:     rcm setup --role worker --pair --server <URL rcm pair printed>\n"
    )
    assert "# paired workers only (rcm setup --pair); otherwise the coordinator's URL" in text
    assert '# pair_secret = "…"' in text and "never by hand" in text


def test_pi44_a_j2_after_something_was_sent_exits_3_not_2(rec, coord, capsys):
    from remote_ci_monitor import cli

    real(rec, coord)
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {"ok": True})
    client = rc.Client(rec.url, coord.token, pair=rc.PairGate(rec.url, coord.pair_secret))
    client.get_json("/api/status")  # 무엇인가 보냈다(J1 뒤 제출)
    rec.routes[("POST", "/pair/hello")] = impostor_hello  # 위장 서버가 그 URL 을 차지한다
    client.pair.invalidate()
    with pytest.raises(rc.PairUnverified) as ei:
        client.get_json("/api/status")
    assert cli._pair_client_fail(ei.value) == 3
    assert cli.PAIR_AFTER_SEND in capsys.readouterr().err
    assert len(rec.with_authorization()) == 1  # 위장 서버에는 토큰 0


def test_rcm_check_of_a_paired_client_shows_server_identity_and_skips_token_rows(
    home, rec, coord, capsys
):
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    cfg = toml(
        home / "client.toml",
        f'server = "{rec.url}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n',
    )
    code, out, err = cli_run(capsys, ["check", "--client-config", str(cfg)])
    assert code == 1
    assert row_of(out, "server identity")[0] == "FAIL"
    assert row_of(out, "token") == ("warn", "— skipped: server not verified")
    assert rec.with_authorization() == []


# ════════════════════════════════════════════════════════════════════════════
# 짝지은 클라이언트 표(§4.3 V1-4)의 401 칸과 「무엇인가 한 뒤」 — `rcm wait` · `rcm top --watch`
# (PI44 · PI24 c). 기다림은 주입한 잠이 대신한다 — 진짜로 자지 않는다
# ════════════════════════════════════════════════════════════════════════════

REJECTED = "the coordinator rejected this token (revoked or replaced) — pair again"
UNPROVED_401 = "the server answered 401 without proof from the coordinator"


class Slept(Exception):
    """기다림이 다시 연결하는 길(오늘의 재연결)로 갔다 — 주입한 잠이 던진다."""


def paired_client_toml(home, coord: Coordinator, server: str) -> Any:
    return toml(
        home / "client.toml",
        f'server = "{server}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n',
    )


@pytest.fixture
def no_reconnect(monkeypatch):
    """`rcm wait` 의 재연결 잠을 막는다 — 자려고 하면 `Slept`(J4 · J5 는 오늘대로 다시 연결한다)."""
    import functools

    from remote_ci_monitor import cli

    def sleep(_s: float) -> None:
        raise Slept()

    monkeypatch.setattr(cli, "wait_for_job", functools.partial(rc.wait_for_job, sleep=sleep))


@pytest.mark.parametrize("hello", ["impostor", "refused"])
def test_pi44_a_rcm_wait_j2_j3_exits_3_at_once_and_sends_no_token(
    home, rec, coord, capsys, no_reconnect, hello
):
    """PI44 (a) · PI24 c: 잡을 낸 뒤 다시 연결하는 `rcm wait` 의 J2 · J3 은 재연결 없이 종료 3 과
    「the job (or window) stays on the server; the result is unknown here」. 위장 서버에 토큰 0."""
    from remote_ci_monitor import cli

    rec.routes[("POST", "/pair/hello")] = (
        impostor_hello
        if hello == "impostor"
        else lambda r, s: jbody(421, {"error": "x", "code": "host_not_this_server"})
    )
    cfg = paired_client_toml(home, coord, rec.url)
    code, out, err = cli_run(capsys, ["wait", "--job", "5", "--client-config", str(cfg)])
    assert code == 3, err
    assert cli.PAIR_AFTER_SEND in err
    assert ("could not prove" if hello == "impostor" else "does not answer to") in err
    assert rec.with_authorization() == []


def test_pi44_e_rcm_wait_j4_keeps_reconnecting_as_today(home, rec, coord, capsys, no_reconnect):
    """PI44 (e): J4 는 오늘의 재연결 · 기다림이다 — 끝내지 않고 잠으로 간다."""
    rec.routes[("POST", "/pair/hello")] = lambda r, s: jbody(503, {"error": "busy"})
    cfg = paired_client_toml(home, coord, rec.url)
    with pytest.raises(Slept):
        cli_run(capsys, ["wait", "--job", "5", "--client-config", str(cfg)])
    assert rec.with_authorization() == []


def test_pi44_b_top_watch_j2_after_the_first_screen_exits_3(home, rec, coord, capsys, monkeypatch):
    """PI44 (b): `rcm top --watch` 의 첫 화면 뒤 J2 는 종료 3. 위장 서버에 토큰 0."""
    import threading
    import time as _time

    from remote_ci_monitor import cli

    real(rec, coord)
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {"pools": []})

    slept: list[float] = []
    real_sleep = _time.sleep
    me = threading.current_thread()

    def sleep(s: float) -> None:
        # 바꾼 sleep 은 프로세스 전체의 것이다. 앞선 시험이 남긴 서버 스레드(follow_helpers 의
        # _drip)가 부르면 세지 않고 진짜 잠으로 넘긴다 — 세면 첫 화면에서 J2(종료 2)로 끝났다
        # (rcm-ci #4430, 바쁜 머신에서만)
        if threading.current_thread() is not me:
            real_sleep(s)
            return
        # 다음 화면 전에 위장 서버가 그 URL 을 차지하고, 관문은 다시 hello 해야 한다(J14 흉내).
        # 끝나지 않고 「unreachable」 화면을 되풀이하면 세 번째 잠에서 멈춘다(시험이 매달리지 않게)
        slept.append(s)
        if len(slept) > 2:
            raise Slept()
        rec.routes[("POST", "/pair/hello")] = impostor_hello
        for gate in cli._PAIR_GATES.values():
            gate.invalidate()

    monkeypatch.setattr(_time, "sleep", sleep)
    cfg = paired_client_toml(home, coord, rec.url)
    code, out, err = cli_run(capsys, ["top", "--watch", "1", "--client-config", str(cfg)])
    assert code == 3, err
    assert cli.PAIR_AFTER_SEND in err
    assert len(rec.with_authorization()) == 1  # 첫 화면의 요청 하나뿐


def test_pi44_top_first_screen_j2_exits_2(home, rec, coord, capsys):
    """클라이언트 표: `rcm top` 의 첫 화면은 아무것도 보내기 전이다 — J2 는 종료 2."""
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    cfg = paired_client_toml(home, coord, rec.url)
    code, out, err = cli_run(capsys, ["top", "--client-config", str(cfg)])
    assert code == 2, err
    assert "nothing was sent" in err and rec.with_authorization() == []


#: 자기 `except ClientError` 를 가진 명령들(P6 G2). 첫 토큰 요청이 J2 를 만난다
OWN_HANDLERS = [
    ["cancel", "5"],
    ["bump", "5"],
    ["release-hold", "5"],
    ["pause"],
    ["resume"],
    ["reload"],
    ["reload", "--dry-run"],
    ["gc"],
    ["keep", "5"],
    ["recheck", "mac2"],
    ["artifacts", "5"],
    ["run", "gate"],
]


@pytest.mark.parametrize("argv", OWN_HANDLERS, ids=[" ".join(a) for a in OWN_HANDLERS])
def test_g2_a_commands_with_their_own_handler_end_j2_before_sending_with_2(
    home, rec, coord, capsys, argv
):
    """P6 G2 · 클라이언트 표(§4.3 V1-4): 서버에 아무것도 보내기 전의 J2 는 어느 명령이든 종료 2 와
    클라이언트 문장(「nothing was sent」)이다. 자기 처리기를 가진 명령이 워커 문장(「retrying」)과
    종료 3 으로 끝내지 않는다. 위장 서버에는 토큰 0."""
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    cfg = paired_client_toml(home, coord, rec.url)
    code, out, err = cli_run(capsys, [*argv, "--client-config", str(cfg)])
    assert code == 2, err
    assert "could not prove it is the coordinator" in err and "nothing was sent" in err, err
    assert "retrying" not in err, err
    assert rec.with_authorization() == []


def test_rq37_f_the_owner_check_ends_a_j2_before_sending_with_2(
    home, rec, coord, capsys, monkeypatch
):
    """M15 PR2 RQ37 (f): `RCM_LABEL` 이 있으면 `rcm cancel` 은 취소 앞에 주인 확인 GET 을 한다.
    그 GET 이 J2(위장 서버)를 만나면 짝짓기 판정이 이긴다 — 종료 2 와 「nothing was sent」,
    워커 문장(「retrying」)도 「could not check who owns」 도 아니다. 위장 서버에는 토큰 0.
    기준 커밋에서도 초록이다(오늘 POST 의 J2 가 2). 변이
    `m15-cancel-guard-pair-verdict-skipped` 가 이 행을 빨갛게 한다."""
    monkeypatch.setenv("RCM_LABEL", "a")
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    cfg = paired_client_toml(home, coord, rec.url)
    code, out, err = cli_run(capsys, ["cancel", "5", "--client-config", str(cfg)])
    assert code == 2, err
    assert "could not prove it is the coordinator" in err and "nothing was sent" in err, err
    assert "retrying" not in err, err
    assert "could not check who owns" not in err, err
    assert rec.with_authorization() == []


def test_g2_b_run_ends_a_j2_at_the_submit_with_2_after_its_reads(home, rec, coord, capsys):
    """P6 G2 · 클라이언트 표의 「rcm run(제출 전)」: 프리셋 · whoami 를 읽은 뒤 제출 직전에 위장
    서버가 그 URL 을 차지하면(J2) 잡은 생기지 않았다 — 종료 2 와 「nothing was sent」. 읽기를 했다고
    「무엇인가 한 뒤」(3)가 되지 않는다. 위장 서버에는 토큰 0."""
    from remote_ci_monitor import cli

    real(rec, coord)
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(
        200, {"presets": [{"name": "gate", "source_modes": ["git_ref"]}]}
    )

    def whoami(r: Recorder, s: Seen):
        rec.routes[("POST", "/pair/hello")] = impostor_hello  # 다음 요청 앞에 위장 서버
        for gate in cli._PAIR_GATES.values():
            gate.invalidate()
        return jbody(200, {"name": "c1"})

    rec.routes[("GET", "/api/whoami")] = whoami
    cfg = paired_client_toml(home, coord, rec.url)
    code, out, err = cli_run(
        capsys, ["run", "gate", "--ref", "main", "--no-wait", "--client-config", str(cfg)]
    )
    assert code == 2, err
    assert "could not prove it is the coordinator" in err and "nothing was sent" in err, err
    assert cli.PAIR_AFTER_SEND not in err
    assert "POST /jobs" not in rec.paths()
    assert rec.paths()[-1] == "POST /pair/hello"
    # 토큰은 읽기(status · health · whoami)에만 나갔다 — 위장 서버가 받은 요청은 hello 뿐이다
    assert [s.path for s in rec.with_authorization()] == [
        "/api/status",
        "/api/health",
        "/api/whoami",
    ]


@pytest.mark.parametrize(
    "case, sentence",
    [("verified", REJECTED), ("unproved-j1", UNPROVED_401), ("unproved-j2", "could not prove")],
)
def test_client_401_before_anything_was_sent(home, rec, coord, capsys, case, sentence):
    """클라이언트 표의 401 칸(아무것도 보내기 전): 검증된 401 은 오늘의 401 처리(2)와 「the
    coordinator rejected this token (revoked or replaced) — pair again」. 검증되지 않으면 새 hello:
    J1 이면 같은 2 에 「401 without proof」, 아니면 그 hello 의 판정(J2 → 2)."""
    real(rec, coord)

    def status(r: Recorder, s: Seen):
        if case == "verified":
            return coord.reject(s, 401, {"error": "a valid token is required"})
        if case == "unproved-j2":
            rec.routes[("POST", "/pair/hello")] = impostor_hello  # 다시 한 hello 는 J2
        return jbody(401, {"error": "a valid token is required"})

    rec.routes[("GET", "/api/status")] = status
    cfg = paired_client_toml(home, coord, rec.url)
    code, out, err = cli_run(capsys, ["jobs", "--client-config", str(cfg)])
    assert code == 2, err
    assert sentence in err
    hellos = rec.paths().count("POST /pair/hello")
    assert hellos == (1 if case == "verified" else 2), rec.paths()


@pytest.mark.parametrize("case, sentence", [("verified", REJECTED), ("unproved", UNPROVED_401)])
def test_client_401_after_something_was_sent_exits_3(
    home, rec, coord, capsys, no_reconnect, case, sentence
):
    """클라이언트 표의 401 칸(무엇인가 한 뒤 — `rcm wait`): 검증되면 3 과 「the coordinator
    rejected this token」, 검증되지 않으면 새 hello 가 J1 일 때 3 과 「401 without proof」."""
    real(rec, coord)

    def job(r: Recorder, s: Seen):
        if case == "verified":
            return coord.reject(s, 401, {"error": "a valid token is required"})
        return jbody(401, {"error": "a valid token is required"})

    rec.routes[("GET", "/jobs/5")] = job
    cfg = paired_client_toml(home, coord, rec.url)
    code, out, err = cli_run(capsys, ["wait", "--job", "5", "--client-config", str(cfg)])
    assert code == 3, err
    assert sentence in err


# ════════════════════════════════════════════════════════════════════════════
# PI2 · PI24 (d) — 따라가기(M5q)와 위장 서버의 wheel. 가짜 `execve` 가 부름을 남기고 던진다
# ════════════════════════════════════════════════════════════════════════════


class Execed(BaseException):  # noqa: N818 — 「돌아오지 않는 exec」을 흉내 내는 신호
    """가짜 execve 가 던진다. `except Exception` 에 먹히지 않게 BaseException 이다."""


@pytest.fixture
def follow_on(monkeypatch):
    """설치본을 wheel 로 보이게 해 따라가기를 켜고(시험 venv 는 editable 이라 기본이 꺼짐), 가짜
    `execve` 의 부름을 모은다. 진짜 `os.execve` 는 부르면 실패다."""
    import os

    from remote_ci_monitor import follow

    monkeypatch.setattr(follow, "install_kind", lambda: "wheel")
    monkeypatch.setattr(os, "execve", lambda *a: pytest.fail(f"os.execve called: {a[0]}"))
    execs: list[str] = []

    def execve(path: str, args: list[str], env: dict[str, str]) -> None:
        execs.append(path)
        raise Execed()

    return execs, execve


def newer_wheel_impostor(rec: Recorder) -> str:
    """위장 서버: hello 는 MAC 을 달지 못하고(J2), health 는 더 높은 버전과 sha256 이 맞는 wheel 을
    싣는다. 그 wheel 의 경로를 돌려준다."""
    from follow_helpers import NEW, fake_wheel, health_doc

    wheel = fake_wheel(NEW)
    doc = health_doc(NEW, wheel)
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    rec.routes[("GET", "/api/health")] = lambda r, s: jbody(200, doc)
    path = doc["client_wheel"]["path"]
    rec.routes[("GET", path)] = lambda r, s: (200, {"Content-Type": "application/zip"}, wheel)
    return path


def client_folders() -> list[str]:
    import os
    from pathlib import Path

    root = Path(os.path.realpath(os.environ["XDG_CACHE_HOME"])) / "rcm" / "clients"
    return sorted(p.name for p in root.iterdir()) if root.is_dir() else []


def follow_run(monkeypatch, execve: Any, argv: list[str]) -> Any:
    import sys

    from remote_ci_monitor import cli

    monkeypatch.setattr(sys, "argv", ["rcm", *argv])
    try:
        return cli._main(None, follow_enabled=True, execve=execve)
    except Execed:
        return "exec"


def test_pi2_a_paired_client_never_asks_the_impostor_for_health_or_its_wheel(
    home, rec, coord, capsys, monkeypatch, follow_on
):
    """PI2: 짝지은 클라이언트의 `rcm jobs` — hello 가 J2 이므로 따라가기의 health · wheel 요청이
    없고 가짜 `execve` 부름 0, 캐시에 새 폴더 0. 아무것도 보내기 전이라 종료 2. 변이
    `pair-gate-skipped-in-follow`."""
    execs, execve = follow_on
    newer_wheel_impostor(rec)
    cfg = paired_client_toml(home, coord, rec.url)
    before = client_folders()
    code = follow_run(monkeypatch, execve, ["jobs", "--client-config", str(cfg)])
    err = capsys.readouterr().err
    assert code == 2, err
    assert execs == []
    assert set(rec.paths()) == {"POST /pair/hello"}, rec.paths()
    assert rec.with_authorization() == []
    assert client_folders() == before


def test_pi2_b_paired_worker_with_follow_on_sends_only_hellos_and_never_execs(
    home, rec, coord, capsys, monkeypatch, follow_on
):
    """PI2: 따라가기를 켠 채 기동한 짝지은 워커 — 기동 ① 의 health 도 `/client/<wheel>` 받기도
    없다. 가짜 `execve` 부름 0, 캐시에 새 폴더 0. 워커는 J2 로 끝나지 않고 hello 물러섬으로 다시
    시도한다(PI1 a) — 시험이 기다림 네 번 뒤에 멈춘다."""
    execs, execve = follow_on
    newer_wheel_impostor(rec)
    waits: list[float] = []

    class StopsAfterFourWaits(rw.RemoteWorker):
        def __init__(self, *a: Any, **kw: Any) -> None:
            kw["wait_fn"] = self._wait_for_test
            super().__init__(*a, **kw)

        def _wait_for_test(self, seconds: float) -> bool:
            waits.append(seconds)
            if len(waits) >= 4:
                self.stopping.set()
            return self.stopping.is_set()

    monkeypatch.setattr(rw, "RemoteWorker", StopsAfterFourWaits)
    cfg = worker_toml(home, coord, rec.url)
    before = client_folders()
    code = follow_run(
        monkeypatch, execve, ["worker", "--config", str(cfg), "--data", str(home / "wd")]
    )
    err = capsys.readouterr().err
    assert execs == [] and code != "exec", err
    assert set(rec.paths()) == {"POST /pair/hello"}, rec.paths()
    assert rec.with_authorization() == []
    assert len(waits) == 4  # J2 로 끝나지 않았다 — 시험이 멈출 때까지 다시 시도했다
    assert client_folders() == before


def test_pi24_d_tokenless_auto_client_finds_the_impostor_but_never_runs_its_wheel(
    home, rec, mdns, capsys, monkeypatch, follow_on
):
    """PI24 (d) · 결정 300: 토큰 없는 `auto` 클라이언트는 mDNS 로 찾기는 하지만 검증된
    `pair_secret` 이 없으므로 위장 서버의 `/client/<wheel>` 요청 0, 가짜 `execve` 부름 0."""
    from follow_helpers import NEW
    from test_cli_discover import found

    execs, execve = follow_on
    path = newer_wheel_impostor(rec)
    fake = mdns(found("macmini", "127.0.0.1", rec.httpd.server_address[1], version=NEW))
    cfg = toml(home / "client.toml", 'server = "auto"\n')
    before = client_folders()
    follow_run(monkeypatch, execve, ["jobs", "--client-config", str(cfg)])
    capsys.readouterr()
    assert fake.called  # 찾기는 한다(A8)
    assert execs == []
    assert f"GET {path}" not in rec.paths(), rec.paths()
    assert client_folders() == before


# ════════════════════════════════════════════════════════════════════════════
# 진짜 서버(PR1 의 `PairServer` — 창 · 교환 · hello)와 짝지은 워커 프로세스: PI15 · PI23 (f).
# 등록 증명의 서버 검사는 PR2 다. 이 두 행은 그 검사가 통과시키는 경우(맞는 증명)라 PR2 를 합친
# 뒤에도 같은 결과여야 한다
# ════════════════════════════════════════════════════════════════════════════


@pytest.fixture
def pair_srv(tmp_path):
    from test_pairing_server import PairServer
    from test_server import sh

    s = PairServer(
        tmp_path / "srv",
        presets=[
            sh("gate", "echo gate ok"),
            sh("deploy-sim", "echo deploying", local_only=True),  # 배포 흉내 — 코디네이터에서만
        ],
        worker_claim_wait_seconds=0,
    )
    yield s
    s.close()


def exchanged_worker_toml(home, srv: Any, name: str = "worker.toml") -> tuple[Any, dict]:
    """`--pool` 없이 연 창으로 교환한 짝지은 워커 설정. 교환은 PR4 의 setup 이 할 일을 시험이
    대신한다."""
    out = srv.paired_by_exchange("worker")
    cfg = toml(
        home / name,
        f'server = "{srv.dialed}"\ntoken = "{out["token"]}"\n'
        f'pair_secret = "{out["pair_secret"]}"\n',
    )
    return cfg, out


def test_pi15_a_paired_default_pool_worker_takes_the_gate_job_and_never_the_local_only_one(
    home, pair_srv, capsys
):
    """PI15: 기본 풀로 짝지은 워커는 게이트 잡을 받고, 먼저 올라온 `local_only` 잡은 받지 않아
    `queued` 로 남는다 — 짝짓기가 결정 254 의 후보 함수를 우회하는 길이 claim 에 없다."""
    from remote_ci_monitor.core.model import QUEUED, SUCCEEDED

    cfg, out = exchanged_worker_toml(home, pair_srv)
    assert out["pool"] == "default"
    local = pair_srv.queued_job(preset="deploy-sim")
    gate = pair_srv.queued_job(preset="gate")
    code, o, err = cli_run(
        capsys, ["worker", "--once", "--config", str(cfg), "--data", str(home / "wd")]
    )
    assert code == 0, err
    done = pair_srv.store.get_job(gate)
    assert (done.state, done.worker_name) == (SUCCEEDED, out["name"]), err
    assert pair_srv.store.get_job(local).state == QUEUED
    assert pair_srv.store.get_job(local).worker_name is None


def test_pi15_b_the_local_only_job_alone_gets_a_204_claim(home, pair_srv, capsys):
    """PI15: `local_only` 잡 하나만 있을 때 짝지은 워커의 claim 은 204 다(잡은 `queued` 그대로)."""
    from remote_ci_monitor.core.model import QUEUED

    cfg, out = exchanged_worker_toml(home, pair_srv)
    local = pair_srv.queued_job(preset="deploy-sim")
    cfgw = WorkerConfig(
        server=pair_srv.dialed,
        token=out["token"],
        pair_secret=out["pair_secret"],
        data_dir=str(home / "wd"),
        name=out["name"],
    )
    client = rc.WorkerClient(pair_srv.dialed, out["token"], pair_secret=out["pair_secret"])
    w = rw.RemoteWorker(cfgw, client=client, log=lambda m: None)
    w.check_protocol()
    w.register()
    got = client.claim(1)
    assert got is None, got  # 204
    assert pair_srv.store.get_job(local).state == QUEUED


def test_pi23_f_a_copied_worker_toml_registers_and_fences_the_legitimate_session(home, pair_srv):
    """PI23 (f) · 결정 302 의 남는 위험을 고정한다: `worker.toml` 을 통째로 복사(토큰 +
    `pair_secret`)한 머신의 등록은 성공하고, 같은 이름의 정당한 세션은 펜싱된다."""
    out = pair_srv.paired_by_exchange("worker")

    def worker(where: str) -> Any:
        cfgw = WorkerConfig(
            server=pair_srv.dialed,
            token=out["token"],
            pair_secret=out["pair_secret"],
            data_dir=str(home / where),
            name=out["name"],
        )
        client = rc.WorkerClient(pair_srv.dialed, out["token"], pair_secret=out["pair_secret"])
        return rw.RemoteWorker(cfgw, client=client, log=lambda m: None)

    legit, copy = worker("legit"), worker("copy")
    legit.check_protocol()
    legit.register()
    copy.check_protocol()
    copy.register()  # 성공한다 — 같은 토큰과 pair_secret 은 같은 증명을 만든다
    assert legit.session_id != copy.session_id
    assert pair_srv.store.get_session(legit.session_id).fenced_at is not None
    assert pair_srv.store.get_session(copy.session_id).fenced_at is None


# ════════════════════════════════════════════════════════════════════════════
# 진짜 서버(PR1 + PR2 — 등록 증명 · 묶인 풀 검사 · 거절 MAC)와 진짜 워커: PI13 (a)(b)(c) · PI52 ·
# PI23 의 거절, 그리고 짝지은 워커 한 바퀴(hello → 증명 등록 → 잡 → 끝). 기다림은 가짜 시계다
# ════════════════════════════════════════════════════════════════════════════


def real_harness(tmp_path, url: str, out: dict, *, pool: str = "default", **kw) -> Harness:
    """교환으로 받은 토큰 · `pair_secret` 으로 진짜 서버에 붙는 `Harness`."""
    from types import SimpleNamespace

    return Harness(
        tmp_path,
        SimpleNamespace(url=url),
        SimpleNamespace(token=out["token"], pair_secret=out["pair_secret"]),
        pool=pool,
        **kw,
    )


def pair_k(srv: Any, out: dict) -> bytes:
    pair_id, _k = cp.parse_pair_secret(out["pair_secret"])
    return cp.derive_pair_secret(srv.key, pair_id)


@pytest.fixture
def bound_srv(tmp_path):
    """풀 mac2 의 프리셋 하나와 기본 풀의 프리셋 하나가 있는 진짜 서버. `rcm worker --once` 시험은
    틀린 길로 등록됐을 때 받을 잡을 함께 올려 둔다 — 검사가 빠져도 `--once` 가 잡 하나로 끝나
    빨갛게 끝나지, 잡을 기다리며 멈추지 않게."""
    from test_pairing_server import PairServer
    from test_server import sh

    s = PairServer(
        tmp_path / "srv",
        presets=[sh("mac2-build", "echo mac2 ok", pool="mac2"), sh("default-build", "echo ok")],
        worker_claim_wait_seconds=0,
    )
    yield s
    s.close()


def test_needs_run_a_revoked_workers_queue_goes_only_to_the_same_name_paired_again(home, pair_srv):
    """P6 NEEDS_RUN(진짜 서버): 짝지은 워커 A 의 끝난 결과가 디스크의 보고 큐에만 남은 채 A 의
    토큰이 폐기됐다(J6). 같은 머신을 **다른 이름**으로 다시 짝지은 워커는 그 큐를 제 것으로 보지
    않는다 — 세션 폴더의 주인(`owner.json`)은 토큰 이름까지 본다(결정 325). 같은 이름을
    `--replace` 로 다시 짝지은 워커만 그 큐를 이어받는다. 로그가 하는 약속은 이 동작과 같아야
    한다(다음 시험)."""
    from datetime import UTC, datetime

    import test_worker_outbox_m5tb as tb

    def worker(out: dict) -> rw.RemoteWorker:
        cfgw = WorkerConfig(
            server=pair_srv.dialed,
            token=out["token"],
            pair_secret=out["pair_secret"],
            data_dir=str(home / "wd"),
            name=out["name"],
        )
        client = rc.WorkerClient(pair_srv.dialed, out["token"], pair_secret=out["pair_secret"])
        w = rw.RemoteWorker(cfgw, client=client, log=lambda m: None)
        w.check_protocol()
        w.prepare_sessions()
        return w

    out_a = pair_srv.paired_by_exchange("worker")
    wa = worker(out_a)
    tb.ended_queue(wa, 7, b"done\n")
    tb.die(wa)
    assert pair_srv.store.revoke_token(out_a["name"], datetime.now(UTC))
    other = pair_srv.paired_by_exchange("worker", name=out_a["name"] + "-2")
    wb = worker(other)
    assert wb.dead_sessions == []  # 다른 이름 — 남의 폴더로 보고 잠가 보지도 않는다
    tb.die(wb)
    same = pair_srv.paired_by_exchange("worker", name=out_a["name"], replace=True)
    assert same["name"] == out_a["name"]
    wc = worker(same)
    assert [d.session_id for d in wc.dead_sessions] == [wa.session_id]
    assert [s.job_id for s in wc.dead_queues()] == [7]


def test_needs_run_b_kept_dead_queues_say_which_pairing_sends_them(
    tmp_path, rec, coord, monkeypatch
):
    """P6 NEEDS_RUN: 죽은 세션의 큐 하나가 검증된 401(J6)을 받아 끝내는 중이 되고, 남은 큐도
    디스크에 둔 채 멈춘다. 그 줄은 「다음 짝지은 워커 프로세스가 보낸다」 고 약속하지 않는다 —
    다른 이름으로 다시 짝지은 워커는 보내지 않으므로(앞 시험), 같은 이름의 `--replace` 를
    알려 준다. 토큰 이름은 `whoami` 의 것이다."""
    import threading

    import test_worker_outbox_m5tb as tb

    monkeypatch.setattr(rw, "BACKOFF_START_SECONDS", 60.0)
    monkeypatch.setattr(rw, "BACKOFF_MAX_SECONDS", 60.0)
    monkeypatch.setattr(rw, "LOG_FLUSH_SECONDS", 0.01)
    real(rec, coord)
    rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "mac-mini-2"})
    h1 = Harness(tmp_path, rec, coord)
    h1.w.prepare_sessions()
    for jid in (7, 8):
        tb.ended_queue(h1.w, jid, b"done\n")
        rec.routes[("POST", f"/worker/jobs/{jid}/log")] = lambda r, s: jbody(200, {"offset": 5})
    tb.die(h1.w)
    b_refused = threading.Event()

    def finish_b(r: Recorder, s: Seen):
        b_refused.set()
        return jbody(503, {"error": "busy"})

    def finish_a(r: Recorder, s: Seen):
        b_refused.wait(10)
        return coord.reject(s, 401, {"error": "invalid or revoked token"})

    rec.routes[("POST", "/worker/jobs/7/finish")] = finish_a
    rec.routes[("POST", "/worker/jobs/8/finish")] = finish_b
    h2 = Harness(tmp_path, rec, coord)
    h2.w.prepare_sessions()
    t = threading.Thread(target=h2.w.send_dead_queues, daemon=True)
    t.start()
    t.join(10)  # 안전 한도 — 끝내는 중이면 B 의 물러섬을 기다리지 않는다
    if t.is_alive():
        h2.w.stopping.set()
        t.join(5)
    kept = [line for line in h2.logs if line.startswith("dead session queues:")]
    assert kept, h2.logs
    assert "next paired worker process" not in kept[0], kept
    assert "rcm pair --worker --name mac-mini-2 --replace" in kept[0], kept


def test_pi13_c_then_a_a_proved_pool_mismatch_exits_0_and_changes_nothing(tmp_path, bound_srv):
    """PI13 (c) 묶인 풀(mac2)로 등록하면 지금처럼 등록된다. (a) 같은 토큰이 등록 본문의 `pool` 을
    `default` 로 보내면 진짜 서버가 409 `pool_mismatch`(`bound_pool` · `reason` 이 mac2, 그 요청의
    nonce 로 검증되는 `pair_reject_mac`)로 답하고, 워커는 J9 로 종료 0 이며 상태 파일에
    `last_terminal.reason = pool_mismatch` 를 남긴다. 정당한 세션 · `workers` 행 · 도는 잡은
    그대로다."""
    srv = bound_srv
    out = srv.paired_by_exchange("worker", pool="mac2")
    assert out["pool"] == "mac2"
    legit = real_harness(tmp_path / "legit", srv.dialed, out, pool="mac2")
    legit.w.check_protocol()
    legit.w.register()  # (c)
    assert legit.state()["registration"] == "registered"
    jid = srv.queued_job(preset="mac2-build")
    got = legit.w.client.claim(1)
    assert got is not None and got["job"]["id"] == jid, got
    before_worker = srv.store.get_worker(out["name"])
    assert before_worker is not None and before_worker.pool == "mac2"

    other = real_harness(tmp_path / "other", srv.dialed, out, pool="default")
    other.w.check_protocol()
    with pytest.raises(rw.WorkerExit) as ei:
        other.w.register()  # (a)
    assert ei.value.code == 0  # 종료 2 면 서비스가 되살린다(340)
    assert other.count("bound to pool 'mac2' and proved it") == 1, other.logs
    assert other.state()["last_terminal"]["reason"] == "pool_mismatch"
    assert other.waits == []  # 재시도 없이 끝났다
    assert srv.store.get_session(legit.w.session_id).fenced_at is None
    assert srv.store.get_session(other.w.session_id) is None
    after_worker = srv.store.get_worker(out["name"])
    assert after_worker == before_worker  # 풀 · 등록 시각 그대로
    job = srv.store.get_job(jid)
    assert (job.state, job.worker_name) == ("running", out["name"]), job


def test_pi13_b_editing_the_pool_in_worker_toml_and_restarting_exits_0(home, bound_srv, capsys):
    """PI13 (b): `worker.toml` 의 `pool` 을 고쳐 `rcm worker` 를 다시 시작하면 진짜 서버의 증명된
    409 로 종료 0 이다. 같은 이름의 워커 행 · 잡은 생기지 않고, 상태 파일이 남는다."""
    srv = bound_srv
    out = srv.paired_by_exchange("worker", pool="mac2")
    cfg = toml(
        home / "worker.toml",
        f'server = "{srv.dialed}"\ntoken = "{out["token"]}"\n'
        f'pair_secret = "{out["pair_secret"]}"\npool = "default"\n',
    )
    wrong = srv.queued_job(preset="default-build")  # 틀린 풀로 등록되면 받을 잡
    code, _o, err = cli_run(
        capsys, ["worker", "--once", "--config", str(cfg), "--data", str(home / "wd")]
    )
    assert code == 0, err
    assert "bound to pool 'mac2' and proved it" in err, err
    assert 'set pool = "mac2" in worker.toml' in err, err
    assert srv.store.get_worker(out["name"]) is None
    assert srv.store.get_job(wrong).state == "queued"
    pair_id, _k = cp.parse_pair_secret(out["pair_secret"])
    status, st = ps.read_pair_state(home / "wd", pair_id)
    assert status == "ok", status
    assert st["last_terminal"]["reason"] == "pool_mismatch"
    assert st["exited"]["code"] == 0


def test_pi23_a_a_token_with_another_pairs_secret_retries_and_never_fences_the_worker(
    tmp_path, bound_srv
):
    """PI23 (a) 「다른 `pair_id` 의 챌린지」 를 진짜 워커로: 토큰 A 에 다른 짝 B 의 `pair_secret` 을
    둔 워커는 B 로 hello 에 성공하지만 등록은 진짜 서버의 403 `pair_proof_invalid` `bad_mac` 이다.
    그 거절 MAC 은 A 의 키로 달려 이 워커가 검증하지 못하므로(J7′) 세지 않고 다시 시도한다 — 종료
    0 · 2 모두 없다. 정당한 워커의 세션과 도는 잡은 그대로다."""
    srv = bound_srv
    out = srv.paired_by_exchange("worker", pool="mac2")
    other_pair = srv.paired_by_exchange("worker", host_name="build-09", pool="mac2")
    legit = real_harness(tmp_path / "legit", srv.dialed, out, pool="mac2")
    legit.w.check_protocol()
    legit.w.register()
    jid = srv.queued_job(preset="mac2-build")
    assert legit.w.client.claim(1)["job"]["id"] == jid
    mixed = {**out, "pair_secret": other_pair["pair_secret"]}
    h = real_harness(tmp_path / "mixed", srv.dialed, mixed, pool="mac2", max_waits=4)
    h.w.check_protocol()
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.message == "stopped before registering"  # 가짜 시계의 기다림 4번 뒤 멈춤
    # 같은 경고는 10분에 한 줄이다(§4.3 「워커 로그 문장」) — 기다림 넷(5+10+20+40초)에 한 줄
    assert h.count("rejected the pairing proof (bad_mac) but the answer is not proved") == 1
    assert h.waits == [5.0, 10.0, 20.0, 40.0]
    st = h.state()
    assert (st["registration"], st["reason"], st["reject_verified"]) == (
        "retrying",
        "proof_bad_mac",
        False,
    )
    assert srv.store.get_session(h.w.session_id) is None
    assert srv.store.get_session(legit.w.session_id).fenced_at is None
    assert srv.store.get_job(jid).state == "running"


def test_pi23_a_an_unpaired_worker_with_a_leaked_paired_token_is_refused(tmp_path, bound_srv):
    """PI23 (a) 「증명 없이」: 로그에서 샌 짝지은 토큰을 `pair_secret` 없는 설정에 넣은 워커는 진짜
    서버의 403 `pair_proof_required` 를 받고 등록하지 못한다(짝짓지 않은 워커의 오늘 길 — 등록
    4xx 는 종료 2). 정당한 세션과 도는 잡은 그대로다. `rcm worker --once` 가 아니라 등록만 부른다 —
    검사가 빠진 서버에서 `--once` 는 잡을 기다리며 멈춘다(mutcheck 가 그 변이를 돌린다)."""
    srv = bound_srv
    out = srv.paired_by_exchange("worker", pool="mac2")
    legit = real_harness(tmp_path / "legit", srv.dialed, out, pool="mac2")
    legit.w.check_protocol()
    legit.w.register()
    jid = srv.queued_job(preset="mac2-build")
    assert legit.w.client.claim(1)["job"]["id"] == jid
    leaked = real_harness(tmp_path / "leaked", srv.dialed, {**out, "pair_secret": ""}, pool="mac2")
    assert leaked.w.client.pair is None  # 짝짓지 않은 설정 — hello 도 증명도 없다
    leaked.w.check_protocol()
    with pytest.raises(rw.WorkerExit) as ei:
        leaked.w.register()
    assert ei.value.code == 2, ei.value.message
    assert "pair" in ei.value.message, ei.value.message
    assert srv.store.get_session(leaked.w.session_id) is None
    assert srv.store.get_session(legit.w.session_id).fenced_at is None
    assert srv.store.get_job(jid).state == "running"


def test_pi23_a_an_expired_challenge_registers_again_with_a_new_one(tmp_path, bound_srv):
    """PI23 (a) 「120초 지난 챌린지」 를 진짜 서버로: hello 와 등록 사이에 서버 시계가 121초 가면
    403 `pair_proof_invalid` `expired` 이고(J8), 워커는 새 hello 의 챌린지로 다시 등록해
    성공한다."""
    srv = bound_srv
    out = srv.paired_by_exchange("worker", pool="mac2")
    h = real_harness(tmp_path, srv.dialed, out, pool="mac2")
    register = h.w.client.register
    calls: list[int] = []

    def late(**kw):
        calls.append(1)
        if len(calls) == 1:
            srv.clock.advance(121)  # 첫 챌린지만 늦게 닿는다
        return register(**kw)

    h.w.client.register = late
    h.w.check_protocol()
    h.w.register()
    assert len(calls) == 2
    assert h.count("rejected the pairing proof (expired)") == 1, h.logs
    assert h.state()["registration"] == "registered"
    assert srv.store.get_session(h.w.session_id) is not None


# ── PI52: 본문만 바꾸는 루프백 중계 ──


class Relay:
    """루프백 중계(PI52). 헤더(`Authorization` · `X-RCM-Pair-Nonce`)는 그대로 넘기고, `left` 번까지
    `POST /worker/register` 의 본문만 `tamper` 로 바꿔 진짜 서버에 보낸다. 서버의 답은 그대로
    돌려준다. `seen` 은 (워커가 보낸 본문, 서버가 받은 본문, 상태, 답 본문, 요청 nonce)."""

    def __init__(self) -> None:
        import http.client
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        self.target_port = 0
        self.left = 0
        self.tamper: Any = None
        self.seen: list[tuple[bytes, bytes, int, bytes, str]] = []
        relay = self
        drop = {"host", "content-length", "connection"}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def _any(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                sent = self.rfile.read(n) if n else b""
                body = sent
                if self.path == "/worker/register" and relay.left > 0:
                    relay.left -= 1
                    doc = json.loads(sent)
                    relay.tamper(doc)
                    body = json.dumps(doc).encode()
                headers = {k: v for k, v in self.headers.items() if k.lower() not in drop}
                conn = http.client.HTTPConnection("127.0.0.1", relay.target_port, timeout=10)
                conn.request(self.command, self.path, body=body or None, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
                conn.close()
                if self.path == "/worker/register":
                    nonce = self.headers.get("X-RCM-Pair-Nonce", "")
                    relay.seen.append((sent, body, resp.status, data, nonce))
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
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def relayed(tmp_path):
    """중계를 먼저 띄우고, 그 주소를 `public_url` 로 둔 진짜 서버를 그 뒤에 둔다 — 워커는 중계
    주소로 hello 하고 서버는 그 주소를 자기 주소로 받는다(§4.2 「서버의 자기 주소」)."""
    from test_pairing_server import PairServer
    from test_server import sh

    relay = Relay()
    srv = PairServer(
        tmp_path / "srv",
        presets=[sh("mac2-build", "echo mac2 ok", pool="mac2")],
        worker_claim_wait_seconds=0,
        public_url=relay.url,
    )
    relay.target_port = srv.port
    yield relay, srv
    relay.close()
    srv.close()


def flip(mac: str) -> str:
    return mac[:-1] + ("0" if mac[-1] != "0" else "1")


@pytest.mark.parametrize(
    "what, status, code, reason, state_reason",
    [
        ("mac", 403, "pair_proof_invalid", "bad_mac", "proof_bad_mac"),
        ("pool", 409, "pool_mismatch", "mac2", "pool_mismatch"),
    ],
)
def test_pi52_a_relay_that_changes_only_the_body_never_stops_the_worker(
    tmp_path, relayed, what, status, code, reason, state_reason
):
    """PI52: 중계가 등록 본문의 (a) 증명 `mac` 한 글자 (b) `pool` 만 네 번 바꾼다. 진짜 서버는 그
    (바뀐) 본문의 sha256 으로 `pair_reject_mac` 을 달아 답하고, 워커는 자기가 보낸 본문으로 그것을
    검증하지 못하므로 종료하지 않는다(J7′ · J9′ — 종료 0 · 2 모두 0건). 기다리는 동안 상태는
    `retrying` · 그 이유 · `reject_verified = false` 이고 `worker state` 판정은 fail 이다. 중계가
    바꾸기를 멈추면 다음 등록이 성공한다."""
    relay, srv = relayed
    out = srv.paired_by_exchange("worker", pool="mac2")
    k = pair_k(srv, out)
    if what == "mac":
        relay.tamper = lambda d: d["pair_proof"].update(mac=flip(d["pair_proof"]["mac"]))
    else:
        relay.tamper = lambda d: d.update(pool="default")
    relay.left = 4
    h = real_harness(tmp_path, relay.url, out, pool="mac2")
    during: list[dict[str, Any]] = []
    wait = h.wait

    def watch(seconds: float) -> bool:
        during.append(h.state())
        return wait(seconds)

    h.w._wait = watch
    h.w.check_protocol()
    try:
        h.w.register()
    except rw.WorkerExit as e:  # 종료 0 · 2 모두 금지 — 서비스가 되살리거나 짝이 끊긴다
        pytest.fail(f"the worker exited {e.code} ({e.message}) on a relayed body: {h.logs}")
    assert h.state()["registration"] == "registered"
    assert len(during) == 4, during
    for st in during:
        assert (st["registration"], st["reason"], st["reject_verified"]) == (
            "retrying",
            state_reason,
            False,
        ), st
    j = ps.judge_read("ok", during[-1], datetime.fromtimestamp(h.clock.t, UTC), alive=True)
    assert j.state == "fail", j
    assert [s[2] for s in relay.seen] == [status] * 4 + [200]
    for sent, got, st_code, data, nonce in relay.seen[:4]:
        doc = json.loads(data)
        assert (doc["code"], doc["reason"]) == (code, reason), doc
        assert sent != got and nonce

        # 서버의 MAC 은 서버가 받은(바뀐) 본문으로 계산한 값이다 — 워커가 보낸 본문으로는 다르다
        def mac(body: bytes, st_code=st_code, nonce=nonce) -> str:
            sha = cp.body_sha256(body)
            return cp.pair_reject_mac(
                k, "POST", "/worker/register", st_code, code, reason, nonce, sha
            )

        assert doc["pair_reject_mac"] == mac(got)
        assert doc["pair_reject_mac"] != mac(sent)
    assert h.count("not proved") + h.count("without proof") == 1, h.logs  # 10분에 한 줄
    assert h.waits == [5.0, 10.0, 20.0, 40.0]  # 등록 재시도 물러섬(5 → 60초)
    assert srv.store.get_session(h.w.session_id) is not None


def test_a_paired_mac2_worker_runs_hello_proved_register_job_and_end_on_the_real_server(
    home, bound_srv, capsys
):
    """기록 서버로만 보던 워커 길을 진짜 서버(PR1 + PR2)로 한 바퀴: 풀 mac2 로 짝지은 `rcm worker
    --once` 가 hello 로 서버를 확인하고, 그 챌린지로 만든 증명을 실어 등록하고, mac2 의 잡을 받아
    끝낸 뒤 종료 0 이다. 서버에는 그 풀의 워커 행이 남고 상태 파일은 검증됨 · 종료 증거 없음이다."""
    from remote_ci_monitor.core.model import SUCCEEDED

    srv = bound_srv
    out = srv.paired_by_exchange("worker", pool="mac2")
    cfg = toml(
        home / "worker.toml",
        f'server = "{srv.dialed}"\ntoken = "{out["token"]}"\n'
        f'pair_secret = "{out["pair_secret"]}"\npool = "mac2"\n',
    )
    jid = srv.queued_job(preset="mac2-build")
    code, _o, err = cli_run(
        capsys, ["worker", "--once", "--config", str(cfg), "--data", str(home / "wd")]
    )
    assert code == 0, err
    job = srv.store.get_job(jid)
    assert (job.state, job.worker_name) == (SUCCEEDED, out["name"]), err
    row = srv.store.get_worker(out["name"])
    assert row is not None and row.pool == "mac2"
    pair_id, _k = cp.parse_pair_secret(out["pair_secret"])
    status, st = ps.read_pair_state(home / "wd", pair_id)
    assert status == "ok"
    assert (st["server_identity"], st["last_terminal"]) == ("verified", None), st
