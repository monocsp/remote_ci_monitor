"""M9 PR2: 교체 중에 다시 뜬 Rust 워커(rcmw)는 죽지 않고 기다린다(docs/m9-workplan.md §4.2 의 9 ·
F51 · HO139).

rcmw 의 기동 요청(프로토콜 확인 · whoami · 등록)은 연결 실패(상태 0)만 5초마다 다시 하고 HTTP
상태가 있으면 종료 2 였다 — 503 도. 교체 관문의 503 `{"code": "handing_over"}` 만 연결 실패처럼
기다린다. 운영의 서브가 Rust 라서 Python 만 고치면 교체 중 다시 뜬 운영 워커가 죽는다.

기다림 5초를 시험이 진짜로 자지 않게 `test-knobs` 빌드의 env `RCMW_TEST_REGISTER_RETRY_MS` 로
줄인다 (`tests/conftest.py` 의 `rust_knob_binary` — 릴리스 빌드는 그 env 를 읽지 않는다)."""

from __future__ import annotations

import pytest

import conftest
import rust_tool
from test_e2e_rust_follow_moved import REGISTERED, start_rcmw, stop, wait_until
from test_pairing_client import Recorder, Seen, jbody

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

LINE = "the coordinator is being handed over — waiting"


def handing_over():
    return jbody(503, {"error": "the coordinator is handing over", "code": "handing_over"})


def busy_then(good, times: int):
    seen: list[int] = []

    def route(r: Recorder, s: Seen):
        seen.append(1)
        return handing_over() if len(seen) <= times else good(r, s)

    return route


@pytest.mark.slow
def test_ho139_rcmw_waits_through_three_503_handing_over_on_each_start_request(tmp_path):
    """HO139: rcmw 를 기동 요청에 503 `{"code": "handing_over"}` 를 세 번 주는 대역 서버에 띄운다.
    rcmw 프로세스가 살아 있고 대역 서버 기록에 네 번째 등록 요청이 있다."""
    binary = conftest.rust_knob_binary()
    srv = Recorder()
    try:
        srv.routes[("GET", "/worker/spec")] = busy_then(
            lambda r, s: jbody(
                200, {"worker_protocol": 2, "presets": [], "probes": [], "generation": "g1"}
            ),
            3,
        )
        srv.routes[("GET", "/api/whoami")] = busy_then(
            lambda r, s: jbody(200, {"name": "rs1", "kind": "worker"}), 3
        )
        srv.routes[("POST", "/worker/register")] = busy_then(lambda r, s: jbody(200, REGISTERED), 3)
        srv.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(200, {"timeout_seconds": 60})
        srv.routes[("POST", "/worker/claim")] = lambda r, s: (204, {}, b"")
        proc, mark = start_rcmw(
            binary, tmp_path, srv.url, env_extra={"RCMW_TEST_REGISTER_RETRY_MS": "20"}
        )
        try:
            wait_until(
                lambda: srv.paths().count("POST /worker/register") >= 4, "the fourth registration"
            )
            assert proc.poll() is None, "rcmw ended instead of waiting"
        finally:
            out = stop(proc)
        paths = srv.paths()
        assert paths.count("GET /worker/spec") >= 4 and paths.count("GET /api/whoami") >= 4, paths
        assert out.count(LINE) == 1, out
        assert "panicked" not in out
    finally:
        srv.close()


@pytest.mark.slow
def test_ho139_b_other_refusals_still_end_rcmw_with_2(tmp_path):
    """401 · 403 · 코드 없는 5xx 는 그대로 종료 2 다 — 503 `handing_over` 만 기다린다."""
    binary = conftest.rust_knob_binary()
    srv = Recorder()
    try:
        srv.routes[("GET", "/worker/spec")] = lambda r, s: jbody(503, {"error": "busy"})
        proc, mark = start_rcmw(
            binary, tmp_path, srv.url, env_extra={"RCMW_TEST_REGISTER_RETRY_MS": "20"}
        )
        wait_until(lambda: proc.poll() is not None, "rcmw to end")
        out = stop(proc)
        assert proc.returncode == 2, out
    finally:
        srv.close()
