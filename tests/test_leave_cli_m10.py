"""M10 PR1 — 서브의 라우트 둘과 `rcm leave`(docs/m10-workplan.md §4.1 · §4.2 · §13).

앞 절반은 서버의 `GET /worker/device` · `POST /worker/leave`(LV1 ~ LV11 · LV178)이고 서버는
in-process HTTP(`test_devices_m5z.DeviceServer`)다. 시계는 손으로 밀고 진짜 sleep 은 없다.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from typing import Any

import pytest

from remote_ci_monitor.core.model import CANCELLED, CANCELLING, RUNNING
from test_devices_m5z import BUILD, LINUX, MBP, DeviceServer
from test_pairing_server import raw_request, ref_mac

NONCE_HEADER = "X-RCM-Pair-Nonce"


@pytest.fixture
def ds(tmp_path):
    s = DeviceServer(tmp_path)
    yield s
    s.close()


def get_device(ds: DeviceServer, token: str | None, **kw: Any):
    return raw_request(ds, "GET", "/worker/device", token=token, nonce=kw.get("nonce"))


def leave(ds: DeviceServer, token: str | None, body: Any, *, nonce: str | None = None):
    """`POST /worker/leave` 를 날 바이트로 — (상태, 머리, 본문, 보낸 바이트)."""
    sent = body if isinstance(body, bytes) else json.dumps(body).encode()
    status, headers, doc = raw_request(
        ds,
        "POST",
        "/worker/leave",
        token=token,
        nonce=nonce,
        body=sent,
        headers={"Content-Type": "application/json"},
    )
    return status, headers, doc, sent


def shown(ds: DeviceServer) -> tuple[int, int]:
    """LV1 의 상태 — `build-01` 이 #N 을 돌리고 #M 이 `build-01` 을 지정해 기다린다."""
    ds.registered(BUILD, pool=LINUX)
    running = ds.running_on(BUILD)
    waiting = ds.put(target=BUILD)
    return running, waiting


def test_lv1_the_device_line_of_the_token_is_the_m5z_row(ds):
    n, m = shown(ds)
    status, _h, doc = get_device(ds, ds.tokens[BUILD])
    assert status == 200
    assert set(doc) == {"v", "generated_at", "device"} and doc["v"] == 1
    assert [j["id"] for j in doc["device"]["jobs"]] == [n]
    assert [j["id"] for j in doc["device"]["targeted"]] == [m]
    assert doc["device"] == ds.device(BUILD)


def test_lv2_a_leave_with_the_shown_jobs_cancels_them(ds):
    n, m = shown(ds)
    status, _h, doc, _s = leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [n, m]})
    assert status == 202 and doc["state"] == "removing"
    assert doc["cancelling"] == [n] and doc["cancelled"] == [m]
    job = ds.store.get_job(m)
    assert (job.state, job.summary_code) == (CANCELLED, "cancelled_before_start")
    assert ds.state_of(n) == CANCELLING


def test_lv3_the_job_the_worker_stops_is_cancelled_by_the_device_name_and_the_token_goes(ds):
    n, m = shown(ds)
    assert leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [n, m]})[0] == 202
    ds.clock.advance(1)
    assert ds.finish(BUILD, n, "cancelled")[0] == 200
    ds.clock.advance(1)
    ds.tick()
    job = ds.store.get_job(n)
    assert (job.state, job.cancelled_by) == (CANCELLED, BUILD)
    assert ds.revoked_at(BUILD) >= job.finished_at
    assert ds.store.get_job(m).cancelled_by == BUILD


def test_lv4_a_job_claimed_between_the_get_and_the_post_is_a_409(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.registered("build-02")
    ds.running_on(BUILD)
    row = ds.device(BUILD)
    ds.put(target=BUILD)
    status, _h, doc, _s = leave(
        ds, ds.tokens[BUILD], {"v": 1, "jobs": [j["id"] for j in row["jobs"]]}
    )
    assert status == 409 and doc["code"] == "device_changed"
    assert doc["device"]["targeted"], "the new row is in the answer"
    assert ds.revoked_at(BUILD) is None and ds.marks() == {}


@pytest.mark.parametrize(
    "body",
    [
        {"v": 1, "jobs": [], "name": "build-01"},
        {"v": 1},
        {"v": 1, "jobs": ["1"]},
        {"v": 2, "jobs": []},
        {"jobs": []},
        {"v": True, "jobs": []},
        {"v": 1, "jobs": [True]},
        [],
        b"not json",
    ],
)
def test_lv5_any_other_body_is_a_400_that_changes_nothing(ds, body):
    n, m = shown(ds)
    status, _h, doc, _s = leave(ds, ds.tokens[BUILD], body)
    assert status == 400 and doc.get("code") == "bad_device_request", (status, doc)
    assert ds.state_of(n) == RUNNING and ds.revoked_at(BUILD) is None and ds.marks() == {}


def test_lv6_jobs_of_other_devices_in_the_body_change_nothing(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.registered("build-02", pool=LINUX)
    other = ds.running_on("build-02")
    before = ds.store.get_job(other)
    status, _h, doc, _s = leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [other]})
    assert status == 409 or status == 200, (status, doc)
    after = ds.store.get_job(other)
    assert (after.state, after.cancel) == (before.state, before.cancel)


@pytest.mark.parametrize("who", ["client", "admin", "driver"])
def test_lv7_only_a_worker_token_may_call_the_routes(ds, who):
    token = {
        "client": ds.tokens[MBP],
        "admin": ds.tokens["admin"],
        "driver": ds.store.add_token("store-driver:app:1", admin=False, now=ds.clock.now),
    }[who]
    n, _m = shown(ds)
    assert get_device(ds, token)[0] == 403
    assert leave(ds, token, {"v": 1, "jobs": [n]})[0] == 403
    assert ds.state_of(n) == RUNNING and ds.revoked_at(BUILD) is None


@pytest.mark.parametrize("body", [b"", b"not json", b'{"v":1,"jobs":[]}'])
def test_lv8_without_a_token_both_routes_are_a_401_not_a_400(ds, body):
    assert get_device(ds, None)[0] == 401
    status, _h, _doc, _s = leave(ds, None, body)
    assert status == 401


def test_lv9_a_paired_workers_answers_carry_the_leave_mac_when_a_nonce_comes(ds):
    w = ds.pair_worker("paired-01")
    name = w["name"]
    ds.registered(name, pair_proof=ds.proof(w, ds.session(name)))
    n = ds.running_on(name, preset="ok")
    token, k = w["token"], w["k"]
    row = ds.device(name)
    ids = [j["id"] for j in row["jobs"]]
    # 409: 보인 것과 다른 목록
    nonce = secrets.token_hex(32)
    status, _h, doc, sent = leave(ds, token, {"v": 1, "jobs": []}, nonce=nonce)
    assert status == 409
    want = ref_mac(
        k,
        "rcm-leave-v1",
        "POST",
        "/worker/leave",
        "409",
        "device_changed",
        nonce,
        hashlib.sha256(sent).hexdigest(),
    )
    assert doc["leave_mac"] == want
    # 202
    nonce = secrets.token_hex(32)
    status, _h, doc, sent = leave(ds, token, {"v": 1, "jobs": ids}, nonce=nonce)
    assert status == 202 and doc["cancelling"] == [n]
    assert doc["leave_mac"] == ref_mac(
        k,
        "rcm-leave-v1",
        "POST",
        "/worker/leave",
        "202",
        "removing",
        nonce,
        hashlib.sha256(sent).hexdigest(),
    )
    # nonce 가 없으면 키도 없다
    status, _h, doc, _s = leave(ds, token, {"v": 1, "jobs": ids})
    assert status == 202 and "leave_mac" not in doc
    # GET 은 MAC 을 달지 않는다
    assert "leave_mac" not in get_device(ds, token, nonce=secrets.token_hex(32))[2]


def test_lv9_a_200_removed_answer_carries_the_mac_too(ds):
    w = ds.pair_worker("paired-01")
    name = w["name"]
    ds.registered(name, pair_proof=ds.proof(w, ds.session(name)))
    nonce = secrets.token_hex(32)
    status, _h, doc, sent = leave(ds, w["token"], {"v": 1, "jobs": []}, nonce=nonce)
    assert (status, doc["state"]) == (200, "removed")
    assert doc["leave_mac"] == ref_mac(
        w["k"],
        "rcm-leave-v1",
        "POST",
        "/worker/leave",
        "200",
        "removed",
        nonce,
        hashlib.sha256(sent).hexdigest(),
    )


def test_lv10_a_removal_the_admin_began_answers_202_and_cancels_each_job_once(ds):
    n, m = shown(ds)
    assert ds.remove()[0] == 202
    status, _h, doc, _s = leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [n, m]})
    assert status == 202
    assert ds.store.get_job(n).cancel is not None


def test_lv11_a_worker_without_jobs_is_removed_and_its_next_heartbeat_is_a_401(ds):
    ds.registered(BUILD, pool=LINUX)
    status, _h, doc, _s = leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": []})
    assert (status, doc["state"]) == (200, "removed")
    assert ds.heartbeat(BUILD)[0] == 401


def test_lv178_reading_the_device_line_does_not_count_as_hearing_the_worker(ds):
    ds.registered(BUILD, pool=LINUX)
    n = ds.running_on(BUILD)
    assert leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [n]})[0] == 202
    for _ in range(12):  # 알리미는 60초마다 읽는다. 시계를 유예(600초) 너머로 민다
        ds.clock.advance(60)
        assert get_device(ds, ds.tokens[BUILD])[0] == 200 or ds.revoked_at(BUILD) is not None
        ds.tick()
    job = ds.store.get_job(n)
    assert job.state == "lost", job.state
    assert ds.revoked_at(BUILD) is not None
    assert get_device(ds, ds.tokens[BUILD])[0] == 401


# ── 끊는 중의 토큰 관문(LV137) ───────────────────────────────────────────────


class Recorder:
    """아무 경로에나 200 `{}` 로 답하며 받은 요청을 적는 대체 서버."""

    def __init__(self) -> None:
        import http.server
        import threading

        seen: list[tuple[str, str, str | None]] = []
        self.seen = seen

        class Handler(http.server.BaseHTTPRequestHandler):
            def _answer(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                if n:
                    self.rfile.read(n)
                seen.append((self.command, self.path, self.headers.get("Authorization")))
                body = b"{}"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = _answer

            def log_message(self, *args: Any) -> None:
                return None

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def recorder():
    r = Recorder()
    yield r
    r.close()


def test_lv137_a_closing_client_sends_the_token_only_to_the_allowed_routes(recorder):
    from remote_ci_monitor.client import Client, PairClosed

    c = Client(recorder.url, "secret-token-x")
    c.token_closed = "leaving"
    c.get_json("/worker/handover/x")
    c.get_json("/worker/device")
    assert [p for _m, p, _a in recorder.seen] == ["/worker/handover/x", "/worker/device"]
    before = len(recorder.seen)
    with pytest.raises(PairClosed):
        c.post_json("/worker/claim", {})
    with pytest.raises(PairClosed):
        c.get_json("/worker/jobs/1/tree")
    assert len(recorder.seen) == before, "a closed route sends nothing"


def test_lv137_a_left_client_sends_nothing_with_the_token(recorder):
    from remote_ci_monitor.client import Client, PairClosed

    c = Client(recorder.url, "secret-token-x")
    c.token_closed = "left"
    for path in ("/worker/device", "/worker/leave", "/worker/handover/x"):
        with pytest.raises(PairClosed):
            c.get_json(path)
    assert recorder.seen == []


def test_lv137_an_open_client_is_not_gated(recorder):
    from remote_ci_monitor.client import Client

    c = Client(recorder.url, "secret-token-x")
    c.get_json("/worker/claim")
    assert recorder.seen[0][1] == "/worker/claim"
