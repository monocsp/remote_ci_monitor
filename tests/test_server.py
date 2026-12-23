"""서버 — in-process HTTP: 401 · 합류 · 413 · tar 탈출 거부 · 로그 인증 · 취소 권한 · hardening."""

import http.client
import io
import json
import socket
import tarfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from remote_ci_monitor.config import ServerConfig, parse_preset
from remote_ci_monitor.server import App, make_server
from remote_ci_monitor.store import Store

TREE_HASH = "9f" * 32


def sh(name, script, **extra):
    # M7 PR7: 배치를 하나도 안 적으면 자동 프리셋이다(결정 548). 이 고정 프리셋들은 오늘의 풀 배치를
    # 잠그므로 풀을 적는다 — 풀이나 `placement` 를 따로 준 시험은 그 값이 이긴다
    base: dict = {"name": name, "argv": ["sh", "-c", script], "timeout_seconds": 60}
    if not {"placement", "pool", "pools"} & set(extra):
        base["pool"] = "default"
    return {**base, **extra}


PRESETS = [
    sh("ok", "echo '::rcm::step::a'; cat hello.txt; echo '::rcm::summary::green'; exit 0"),
    sh("bad", "echo '::rcm::step::t'; exit 2"),
    sh("slow", "echo '::rcm::step::wait'; echo line1; echo line2; sleep 20"),
    sh(
        "gate",
        "echo scope=$RCM_INPUT_SCOPE",
        inputs=[
            {"name": "scope", "type": "choice", "choices": ["full", "fast"], "default": "full"}
        ],
    ),
]


def make_tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


TAR = make_tar({"hello.txt": b"hello\n"})


class Server:
    def __init__(self, tmp_path: Path, *, workers: bool, **server_overrides):
        cfg = ServerConfig()
        cfg.server.data_dir = str(tmp_path / "data")
        cfg.server.grace_seconds = 1
        cfg.server.max_snapshot_bytes = 10_000
        for k, v in server_overrides.items():
            setattr(cfg.server, k, v)
        cfg.presets = tuple(parse_preset(p) for p in PRESETS)
        self.cfg = cfg
        self.store = Store(cfg.data_dir / "rcm.sqlite3")
        now = datetime.now(UTC)
        self.tokens = {
            "alice": self.store.add_token("alice-laptop", admin=False, now=now),
            "bob": self.store.add_token("bob-desk", admin=False, now=now),
            "admin": self.store.add_token("macmini-admin", admin=True, now=now),
        }
        self.app = App(cfg, self.store)
        self.httpd = make_server(self.app, bind="127.0.0.1", port=0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.1}
        )
        self.thread.daemon = True
        self.thread.start()
        if workers:
            self.app.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.app.shutdown()
        self.store.close()

    def req(self, method, path, *, token=None, json_body=None, body=None, headers=None, raw=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        hdrs = dict(headers or {})
        if token:
            hdrs["Authorization"] = f"Bearer {self.tokens.get(token, token)}"
        data = body
        if json_body is not None:
            data = json.dumps(json_body).encode()
            hdrs["Content-Type"] = "application/json"
        if data is not None and "Content-Length" not in hdrs and "Transfer-Encoding" not in hdrs:
            hdrs["Content-Length"] = str(len(data))
        conn.request(method, path, body=data, headers=hdrs)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        if raw:
            return resp.status, dict(resp.getheaders()), payload
        try:
            return resp.status, json.loads(payload) if payload else None
        except json.JSONDecodeError:
            return resp.status, payload

    def submit(
        self,
        token="alice",
        preset="ok",
        inputs=None,
        tree_hash=TREE_HASH,
        size=None,
        join=None,
        link=None,
    ):
        body = {
            "preset": preset,
            "inputs": inputs or {},
            "source": {
                "mode": "tree",
                "repo": "org/app",
                "base_sha": "abc123f",
                "dirty": True,
                "tree_hash": tree_hash,
                "bytes": size if size is not None else len(TAR),
            },
            "requester_label": f"{token}@host",
        }
        if join is not None:
            body["join"] = join
        if link is not None:
            body["link"] = link
        return self.req("POST", "/jobs", token=token, json_body=body)

    def upload(self, job_id, token="alice", data=TAR, **kw):
        return self.req("PUT", f"/jobs/{job_id}/tree", token=token, body=data, **kw)

    def wait_terminal(self, job_id, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            j = self.store.get_job(job_id)
            if j.is_terminal:
                return j
            time.sleep(0.05)
        raise AssertionError(f"job {job_id} did not finish: {self.store.get_job(job_id).state}")

    def wait_state(self, job_id, state, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            j = self.store.get_job(job_id)
            if j.state == state and (state != "running" or j.phase == "executing"):
                return j
            time.sleep(0.05)
        raise AssertionError(f"job {job_id} not {state}: {self.store.get_job(job_id).state}")


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    yield s
    s.close()


@pytest.fixture
def live(tmp_path):
    s = Server(tmp_path, workers=True)
    yield s
    s.close()


# ── 인증 · 건강 ───────────────────────────────────────────────────────────────


def test_health_and_whoami(srv):
    status, body = srv.req("GET", "/api/health")
    assert status == 200 and body["ok"] is True and body["db"] is True
    assert srv.req("GET", "/api/whoami")[0] == 401
    assert srv.req("GET", "/api/whoami", token="garbage")[0] == 401
    status, body = srv.req("GET", "/api/whoami", token="admin")
    # M19 — `release` 는 golive 역할이 있는 설정 저장소들이다. 이 서버의 설정에는 없다
    admin = {"name": "macmini-admin", "admin": True, "kind": "admin", "release": []}
    assert status == 200 and body == admin


def test_writes_require_token_and_errors_are_one_line(srv):
    status, body = srv.req("POST", "/jobs", json_body={"preset": "ok"})
    assert status == 401 and set(body) == {"error"}
    status, headers, _ = srv.req("POST", "/jobs", json_body={"preset": "ok"}, raw=True)
    assert headers.get("WWW-Authenticate", "").startswith("Bearer")
    assert srv.req("PUT", "/jobs/1/tree", body=b"x")[0] == 401
    assert srv.req("POST", "/jobs/1/cancel", json_body={})[0] == 401
    assert srv.req("GET", "/jobs/1/log")[0] == 401


def test_submit_validation(srv):
    assert srv.submit(preset="nope")[1]["error"] == "unknown preset 'nope'"
    status, body = srv.submit(preset="gate", inputs={"scope": "huge"})
    assert status == 400 and "'huge' is not one of" in body["error"]
    status, body = srv.submit(tree_hash="short")
    assert status == 400 and "tree_hash" in body["error"]
    status, body = srv.submit(size=10**9)
    assert status == 413 and ".rcmignore" in body["error"]
    status, body = srv.req(
        "POST",
        "/jobs",
        token="alice",
        body=b"{not json",
        headers={"Content-Type": "application/json"},
    )
    assert status == 400 and body["error"] == "body is not valid JSON"


def test_submit_creates_uploading_job_with_upload_path(srv):
    status, body = srv.submit()
    assert status == 201
    assert body["joined"] is False and body["state"] == "uploading"
    assert body["upload"] == f"/jobs/{body['job_id']}/tree"
    assert body["url"].endswith(f"/#/jobs/{body['job_id']}")
    status, view = srv.req("GET", f"/jobs/{body['job_id']}")
    assert status == 200 and view["state"] == "uploading" and view["position"] == 1
    assert view["reason"] == "uploading" and view["requester"] == {
        "name": "alice-laptop",
        "label": "alice@host",
    }


def test_join_same_tree_and_inputs_adds_joiner(srv):
    first = srv.submit()[1]
    status, second = srv.submit(token="bob")
    assert status == 200 and second["joined"] is True and second["job_id"] == first["job_id"]
    status, again = srv.submit(token="alice")  # 같은 사람이 다시 넣어도 새 잡은 없다
    assert again["joined"] is True
    view = srv.req("GET", f"/jobs/{first['job_id']}")[1]
    assert [j["name"] for j in view["joiners"]] == ["bob-desk"]
    other = srv.submit(token="bob", tree_hash="ab" * 32)[1]  # 다른 트리는 새 잡
    assert other["joined"] is False and other["job_id"] != first["job_id"]
    nojoin = srv.submit(token="bob", join=False)[1]
    assert nojoin["joined"] is False


def test_upload_requires_content_length_and_rejects_chunked_and_too_big(srv):
    jid = srv.submit()[1]["job_id"]
    status, body = srv.req(
        "PUT",
        f"/jobs/{jid}/tree",
        token="alice",
        body=b"x",
        headers={"Transfer-Encoding": "chunked"},
    )
    assert status == 411
    status, body = srv.upload(jid, data=b"x" * 20_000)
    assert status == 413 and "exceeds" in body["error"]
    j = srv.store.get_job(jid)
    assert j.state == "cancelled" and j.summary == "snapshot 20 KB exceeds 10 KB"
    assert srv.upload(jid)[0] == 409  # 이미 cancelled
    jid2 = srv.submit(token="bob", tree_hash="cd" * 32)[1]["job_id"]
    assert srv.upload(jid2, token="alice")[0] == 403


def test_upload_then_worker_runs_job_to_success(live):
    jid = live.submit()[1]["job_id"]
    status, body = live.upload(jid)
    assert status == 200 and body == {"job_id": jid, "state": "queued", "bytes": len(TAR)}
    j = live.wait_terminal(jid)
    assert j.state == "succeeded" and j.summary == "green"
    status, view = live.req("GET", f"/jobs/{jid}")
    assert view["state"] == "succeeded" and view["exit_code"] == 0 and view["summary"] == "green"
    assert [t["state"] for t in view["transitions"]] == [
        "uploading",
        "queued",
        "running",
        "succeeded",
    ]
    assert view["job_seconds"] is not None and view["waited_seconds"] is not None


def test_failed_job_reports_exit_code_and_the_last_step(live):
    """M5h 결정 63 — `bad` 프리셋은 실패를 선언하지 않으므로 `failed_step` 은 null 이고
    `last_step` 이 「어디였나」를 말한다. 선언한 잡은 `tests/test_server_m5h.py` 가 잠근다."""
    jid = live.submit(preset="bad")[1]["job_id"]
    live.upload(jid)
    j = live.wait_terminal(jid)
    assert j.state == "failed" and j.exit_code == 2
    assert j.failed_step is None and j.last_step == "t"
    view = live.req("GET", f"/jobs/{jid}")[1]
    assert view["failed_step"] is None and view["last_step"] == "t"
    assert view["summary"] == "exit 2"


def test_tar_escape_is_rejected_and_left_as_failed(live):
    jid = live.submit()[1]["job_id"]
    evil = make_tar({"../../escape.txt": b"x"})
    assert live.upload(jid, data=evil)[0] == 200  # 저장만 하고 풀지 않는다
    j = live.wait_terminal(jid)
    assert j.state == "failed" and j.exit_code is None
    assert j.summary_code == "snapshot_rejected"
    # 까닭은 닫힌 열쇠, 멤버는 **이름 하나** — 어느 파일인지는 남기되 경로는 안 싣는다
    assert j.summary_args == {"kind": "escapes_workspace", "member": "escape.txt"}
    assert j.summary == "snapshot rejected: member escapes the workspace: escape.txt"
    assert not list(live.cfg.data_dir.parent.glob("escape.txt"))


def test_interrupted_upload_is_cancelled_not_deleted(live):
    jid = live.submit()[1]["job_id"]
    s = socket.create_connection(("127.0.0.1", live.port), timeout=5)
    head = (
        f"PUT /jobs/{jid}/tree HTTP/1.1\r\nHost: x\r\n"
        f"Authorization: Bearer {live.tokens['alice']}\r\n"
        f"Content-Length: {len(TAR) + 5000}\r\n\r\n"
    ).encode()
    s.sendall(head + TAR[:100])
    time.sleep(0.2)
    s.close()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and live.store.get_job(jid).state == "uploading":
        time.sleep(0.05)
    j = live.store.get_job(jid)
    assert j.state == "cancelled" and j.summary.startswith("upload interrupted after")
    assert not (live.app.job_dir(jid) / "tree.tar.gz.part").exists()


def test_log_tail_and_log_endpoint_need_owner_or_admin(live):
    jid = live.submit(preset="slow")[1]["job_id"]
    live.submit(token="bob", preset="slow")  # bob 합류
    live.upload(jid)
    live.wait_state(jid, "running")
    time.sleep(0.5)
    assert live.req("GET", f"/jobs/{jid}")[1]["log_tail"] is None  # 토큰 없음
    view = live.req("GET", f"/jobs/{jid}?tail=2", token="alice")[1]
    assert view["state"] == "running" and view["position"] is None
    assert view["log_tail"] == ["line1", "line2"]
    assert (
        view["progress"]["current_name"] == "wait" and view["progress"]["timing"] == "as_received"
    )
    assert live.req("GET", f"/jobs/{jid}", token="bob")[1]["log_tail"] is not None  # 합류자
    # 로그 스트림
    status, headers, data = live.req("GET", f"/jobs/{jid}/log", token="alice", raw=True)
    assert status == 200 and b"line1\nline2\n" in data and headers["X-RCM-More"] == "1"
    nxt = int(headers["X-RCM-Next-Offset"])
    status, headers, data = live.req(
        "GET", f"/jobs/{jid}/log?offset={nxt}", token="alice", raw=True
    )
    assert status == 200 and data == b""
    other = live.store.add_token("carol-x", admin=False, now=datetime.now(UTC))
    assert live.req("GET", f"/jobs/{jid}/log", token=other)[0] == 403
    assert live.req("GET", f"/jobs/{jid}/log", token="admin")[0] == 200
    # 상태 모델의 log_tail 도 토큰 조건
    doc = live.req("GET", "/api/status")[1]
    assert doc["pools"][0]["queue"][0]["log_tail"] is None
    doc = live.req("GET", "/api/status", token="alice")[1]
    assert doc["pools"][0]["queue"][0]["log_tail"][-2:] == ["line1", "line2"]  # 기본 5줄
    assert (
        live.req("POST", f"/jobs/{jid}/cancel", token="alice", json_body={})[1]["state"]
        == "cancelling"
    )
    j = live.wait_terminal(jid)
    assert j.state == "cancelled"


def test_cancel_permissions_and_joiner_leaves(srv):
    jid = srv.submit()[1]["job_id"]
    srv.submit(token="bob")
    other = srv.store.add_token("carol-x", admin=False, now=datetime.now(UTC))
    assert srv.req("POST", f"/jobs/{jid}/cancel", token=other, json_body={})[0] == 403
    status, body = srv.req("POST", f"/jobs/{jid}/cancel", token="bob", json_body={})
    assert status == 200 and body == {"left": True, "job_id": jid, "job_state": "uploading"}
    assert srv.store.get_job(jid).joiners == () and srv.store.get_job(jid).state == "uploading"
    status, body = srv.req("POST", f"/jobs/{jid}/cancel", token="alice", json_body={})
    assert status == 200 and body == {"job_id": jid, "state": "cancelled"}
    status, body = srv.req("POST", f"/jobs/{jid}/cancel", token="admin", json_body={})
    assert status == 409 and body["state"] == "cancelled"
    assert srv.req("POST", "/jobs/999/cancel", token="admin", json_body={})[0] == 404
    jid2 = srv.submit(token="bob", tree_hash="ef" * 32)[1]["job_id"]
    assert (
        srv.req("POST", f"/jobs/{jid2}/cancel", token="admin", json_body={})[1]["state"]
        == "cancelled"
    )
    assert srv.store.get_job(jid2).cancelled_by == "macmini-admin"


def test_listen_backlog_holds_a_burst_of_connections(tmp_path):
    """연결이 한꺼번에 몰려도 accept 전까지 커널이 붙잡아 둔다 — 기본 백로그 5 는 넘치는 연결을
    끊었다(macOS: 클라이언트가 BrokenPipe/ConnectionReset). accept 를 멈춘 채 40 개가 요청을
    보내 두고, 그 다음에 서버를 돌려 40 개 모두 답을 받는지 본다."""
    cfg = ServerConfig()
    cfg.server.data_dir = str(tmp_path / "data")
    cfg.server.max_concurrent_requests = 64  # 동시 처리 상한(32 → 503)이 아니라 백로그만 본다
    store = Store(cfg.data_dir / "rcm.sqlite3")
    app = App(cfg, store)
    httpd = make_server(app, bind="127.0.0.1", port=0)  # 바인드 + listen 만, 아직 accept 안 함
    socks: list[socket.socket] = []
    thread = None
    try:
        for _ in range(40):
            s = socket.create_connection(httpd.server_address[:2], timeout=5)
            s.sendall(b"GET /api/health HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
            socks.append(s)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05})
        thread.daemon = True
        thread.start()
        heads = []
        for s in socks:
            try:
                heads.append(s.recv(12))
            except OSError as e:
                heads.append(type(e).__name__.encode())
        assert heads == [b"HTTP/1.1 200"] * 40, heads
    finally:
        for s in socks:
            s.close()
        if thread is not None:
            httpd.shutdown()
        httpd.server_close()
        app.shutdown()
        store.close()


def test_pause_resume_admin_only_and_visible_in_status(live):
    assert live.req("POST", "/pause", token="alice", json_body={})[0] == 403
    assert live.req("POST", "/pause", json_body={})[0] == 401
    status, body = live.req("POST", "/pause", token="admin", json_body={})
    assert status == 200 and body["paused"]["by"] == "macmini-admin"
    assert body["paused"]["at"].endswith("Z")  # 다른 시각과 같은 UTC·초 단위 표기
    jid = live.submit()[1]["job_id"]
    up = live.upload(jid)
    assert up[0] == 200, up
    # 정지 중이라 워커가 집지 않는다 — 1 초 재우고 한 번 보던 것은 ubuntu 3.11 CI 에서 가끔 빈
    # 큐를 읽었다(재현 못 함). 행이 보일 때까지 보되, 큐 오류는 시간 문제가 아니라 바로 실패시키고,
    # 끝내 안 보이면 잡 상태와 함께 실패한다 — 다음에는 원인이 로그에 남는다.
    deadline = time.monotonic() + 10
    while True:
        doc = live.req("GET", "/api/status")[1]
        pool = doc["pools"][0]
        assert pool["queue_error"] is None, pool["queue_error"]
        if pool["queue"] or time.monotonic() > deadline:
            break
        time.sleep(0.1)
    assert doc["server"]["paused"]["by"] == "macmini-admin"
    assert pool["queue"], (live.store.get_job(jid).state, pool["recent"])
    time.sleep(0.5)  # 정지가 정말 집기를 막는지 — 조금 더 기다려도 아직 queued 다
    assert live.store.get_job(jid).state == "queued"
    row = pool["queue"][0]
    assert (
        row["state"] == "queued"
        and row["reason"] == "paused"
        and row["estimate"]["finish_at"] is None
    )
    assert live.req("POST", "/resume", token="admin", json_body={})[1] == {"paused": None}
    assert live.wait_terminal(jid).state == "succeeded"


def test_local_lane_that_passed_the_pause_check_does_not_claim_after_a_pause(tmp_path):
    """레인은 `get_paused` 를 본 뒤 admit(부하 판정)을 거쳐 claim 한다. 그 틈에 정지 · 제출 ·
    업로드가 끼면 옛 코드는 정지 중에 잡을 집었다(위 시험이 가끔 `succeeded` 를 본 원인). 틈을
    이벤트로 벌려 결정적으로 재현한다. claim 이 트랜잭션 안에서 정지를 다시 봐야 잡이 queued 로
    남는다."""
    s = Server(tmp_path, workers=False)
    entered, go = threading.Event(), threading.Event()
    claimed = []
    real_admit = s.app._admit_local

    def admit_after_the_pause_check(lane, now, claim):
        entered.set()
        go.wait(20)
        job, hold = real_admit(lane, now, claim)
        claimed.append(job)
        return job, hold

    s.app._admit_local = admit_after_the_pause_check  # start() 가 레인에 넘기기 전에 바꾼다
    try:
        s.app.start()
        assert entered.wait(10)  # 레인이 「정지 아님」을 읽고 admit 안에 서 있다
        assert s.req("POST", "/pause", token="admin", json_body={})[0] == 200
        jid = s.submit()[1]["job_id"]
        assert s.upload(jid)[0] == 200
        go.set()
        deadline = time.monotonic() + 10
        while not claimed and time.monotonic() < deadline:
            time.sleep(0.02)
        assert claimed and claimed[0] is None, claimed
        assert s.store.get_job(jid).state == "queued"
        assert s.req("POST", "/resume", token="admin", json_body={})[0] == 200
        assert s.wait_terminal(jid).state == "succeeded"
    finally:
        go.set()
        s.close()


def test_status_schema_v1_shape_and_etag(srv):
    status, headers, raw = srv.req("GET", "/api/status", raw=True)
    assert status == 200 and headers["Content-Type"].startswith("application/json")
    doc = json.loads(raw)
    assert doc["schema_version"] == 1 and len(doc["pools"]) == 1
    pool = doc["pools"][0]
    assert (
        pool["queue"] == []
        and pool["recent"] == []
        and pool["hosts"] == []
        and pool["medians"] == {}
    )
    assert pool["queue_error"] is None and pool["hosts_error"] is None
    assert doc["server"]["workers"] == [
        {
            "lane": 1,
            "state": "idle",
            "job_id": None,
            "error": None,
            "since": doc["server"]["workers"][0]["since"],
            "worker": None,  # 로컬 레인 (M5b-2 추가 키)
            "display_name": None,
            "pool": "default",  # M5b-4
            "hold_code": None,  # M5f — 도는 레인은 셋 다 null
            "hold_detail": None,
            "held_since": None,
            # M5n — 이 레인이 도는 호스트(하드웨어 신원의 해시, 키 추가만)
            "host_key": doc["server"]["workers"][0]["host_key"],
        }
    ]
    assert doc["server"]["workers"][0]["host_key"]  # 모르는 값이어도 `worker:@local` 이다
    assert [p["name"] for p in doc["presets"]] == ["ok", "bad", "slow", "gate"]
    assert doc["presets"][3]["inputs"][0]["choices"] == ["full", "fast"]
    etag = headers["ETag"]
    status, headers2, raw2 = srv.req(
        "GET", "/api/status", headers={"If-None-Match": etag}, raw=True
    )
    assert status in (200, 304)  # generated_at 이 초 단위라 같은 초면 304


def test_read_auth_basic_requires_token(tmp_path):
    s = Server(tmp_path, workers=False, read_auth="basic")
    try:
        assert s.req("GET", "/api/status")[0] == 401
        assert s.req("GET", "/api/status", token="alice")[0] == 200
        assert s.req("GET", "/api/health")[0] == 200  # health 는 항상 열려 있다
    finally:
        s.close()


def test_hardening_404_405_400_413(srv):
    assert srv.req("GET", "/nope")[0] == 404
    assert srv.req("GET", "/jobs")[0] == 405
    assert srv.req("POST", "/api/status", json_body={})[0] == 405
    assert srv.req("GET", "/jobs/../etc")[0] == 400
    assert srv.req("GET", "/jobs/abc")[0] == 404
    assert srv.req("GET", "/jobs/1?tail=999")[0] == 400
    big = b"{" + b'"a":"' + b"x" * 70_000 + b'"}'
    assert (
        srv.req(
            "POST", "/jobs", token="alice", body=big, headers={"Content-Type": "application/json"}
        )[0]
        == 413
    )
    status, body = srv.req(
        "POST", "/jobs", token="alice", body=b"", headers={"Content-Type": "application/json"}
    )
    assert status == 400 and "unknown preset" in body["error"]
    status, body = srv.req("GET", "/")
    assert status == 200 and b"<!doctype html>" in body.lower()  # M2: 정적 UI


def test_recent_and_medians_appear_after_jobs_finish(live):
    for _ in range(2):
        jid = live.submit(tree_hash="00" * 32)[1]["job_id"]
        live.upload(jid)
        live.wait_terminal(jid)
    doc = live.req("GET", "/api/status")[1]
    pool = doc["pools"][0]
    assert [r["id"] for r in pool["recent"]] == [2, 1]  # 끝난 잡은 합류 대상이 아니다
    assert pool["recent"][0]["state"] == "succeeded"
    jid = live.submit(tree_hash="01" * 32)[1]["job_id"]
    live.upload(jid)
    live.wait_terminal(jid)
    pool = live.req("GET", "/api/status")[1]["pools"][0]
    assert [r["id"] for r in pool["recent"]] == [jid, 2, 1]
    assert pool["medians"] == {}  # 30초 미만 잡은 표본이 아니다


def test_shutdown_marks_running_job_lost(tmp_path):
    s = Server(tmp_path, workers=True)
    jid = s.submit(preset="slow")[1]["job_id"]
    s.upload(jid)
    s.wait_state(jid, "running")
    t0 = time.monotonic()
    s.close()
    j = s.store.get_job(jid) if False else Store(s.cfg.data_dir / "rcm.sqlite3").get_job(jid)
    assert j.state == "lost" and j.summary == "server stopped while running"
    assert time.monotonic() - t0 < 15


def test_job_urls_use_the_request_host_when_public_url_is_empty(tmp_path):
    """사용자 검사: bind 0.0.0.0 의 bind:port url 은 다른 컴퓨터에서 안 열린다 — Host 를 쓴다."""
    s = Server(tmp_path, workers=False)
    try:
        body = {
            "preset": "ok",
            "inputs": {},
            "source": {"mode": "tree", "tree_hash": TREE_HASH, "bytes": len(TAR)},
            "requester_label": "alice@host",
        }
        status, resp = s.req(
            "POST",
            "/jobs",
            token="alice",
            json_body=body,
            headers={"Host": "macmini.tail1234.ts.net:8787"},
        )
        assert status == 201, resp
        assert resp["url"].startswith("http://macmini.tail1234.ts.net:8787/#/jobs/")
        job = s.req("GET", f"/jobs/{resp['job_id']}", headers={"Host": "10.0.0.5:8787"})[1]
        assert job["url"].startswith("http://10.0.0.5:8787/#/jobs/")
        # 이상한 Host 는 무시하고 bind:port 로
        job = s.req("GET", f"/jobs/{resp['job_id']}", headers={"Host": "evil host/../x"})[1]
        assert job["url"].startswith("http://127.0.0.1:")
    finally:
        s.close()


# ── keep-alive: 이른 반환도 본문을 먹고 나간다 (C 단계 격리 검증 2026-09-20 · 계획서 §16-1) ──


def send_raw(sock, method, path, *, body=b"", token=None, extra=""):
    """생 HTTP 요청 하나. `Content-Length` 는 **실제로 보내는 만큼** 적는다."""
    head = f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
    if token:
        head += f"Authorization: Bearer {token}\r\n"
    head += f"Content-Length: {len(body)}\r\n{extra}\r\n"
    sock.sendall(head.encode() + body)


def read_raw(fp):
    """응답 하나 — 첫 줄 · 헤더 · `Content-Length` 만큼의 본문. 소켓을 공유하므로 직접 읽는다
    (`http.client` 는 앞질러 읽어 다음 응답의 바이트까지 자기 버퍼에 담는다)."""
    status = fp.readline().decode("latin-1").rstrip("\r\n")
    headers = {}
    while True:
        line = fp.readline().decode("latin-1").rstrip("\r\n")
        if not line:
            break
        k, _, v = line.partition(":")
        headers[k.strip().lower()] = v.strip()
    n = int(headers.get("content-length") or 0)
    return status, headers, (fp.read(n) if n else b"")


@pytest.mark.parametrize(
    ("method", "path", "token", "body", "want"),
    [
        # 토큰 없는 쓰기 — `require_client_token` 이 본문을 읽기 전에 401
        ("POST", "/jobs", None, b'{"preset":"ok"}', "401"),
        # admin 아닌 토큰 — `require_admin` 이 본문을 읽기 전에 403
        ("POST", "/pause", "alice", b'{"why":"deploy"}', "403"),
        # JSON 상한 초과 — `_json_body` 가 한 바이트도 읽기 전에 413
        ("POST", "/jobs", "alice", b'{"pad":"' + b"x" * (64 * 1024) + b'"}', "413"),
    ],
    ids=["401", "403", "413"],
)
def test_an_early_refusal_reads_the_body_so_the_next_request_is_whole(
    srv, method, path, token, body, want
):
    """이른 반환이 본문을 남기면 keep-alive 의 **다음 요청**이 그 바이트 안에서 파싱된다.

    C 단계 격리 검증이 살아 있는 서버에 생 소켓으로 잡았다: 본문 있는 `PUT …/listing` 이
    401 을 받은 뒤, 같은 연결의 `GET /api/health` 가
    `501 Unsupported method ('{"ios":{"subtitle":"abcde"}}GET')` 로 돌아왔다. 브라우저에서는
    토큰이 중간에 죽고 «다시 저장» 을 누르면 두 번째 답이 401 이 아니라 400/501 HTML 이었다.
    401 하나만 고치면 다음 이른 반환이 같은 구멍을 다시 낸다 — 401·403·413 을 한 소켓에서
    함께 잠근다.
    """
    sock = socket.create_connection(("127.0.0.1", srv.port), timeout=5)
    fp = sock.makefile("rb")
    try:
        send_raw(sock, method, path, body=body, token=srv.tokens.get(token))
        status, headers, _ = read_raw(fp)
        assert status.split()[1] == want, status
        assert headers.get("connection") != "close", status  # 연결은 살아 있어야 한다
        send_raw(sock, "GET", "/api/health")
        status, _headers, payload = read_raw(fp)
        assert status.split()[1] == "200", status  # 501/400 이면 앞 본문이 남았다는 뜻
        assert json.loads(payload)["ok"] is True
    finally:
        fp.close()
        sock.close()


def test_a_body_it_cannot_swallow_is_refused_without_reading_it(srv):
    """먹을 수 없는 본문은 **읽지 않고** 답하고 연결을 닫는다.

    선언만 50 MB 인 요청은 413 이어야지, 삼키겠다고 50 MB 를 기다리면 안 된다. chunked 는
    끝을 알 수 없으니 411 이고 역시 안 읽는다. 둘 다 본문을 한 바이트도 안 보내고 부른다 —
    서버가 기다리면 소켓 타임아웃(5초)으로 이 시험이 깨진다.
    """
    for extra, want in (
        ("Content-Length: 50000000\r\n", "413"),
        ("Transfer-Encoding: chunked\r\n", "411"),
    ):
        sock = socket.create_connection(("127.0.0.1", srv.port), timeout=5)
        fp = sock.makefile("rb")
        try:
            head = (
                "POST /jobs HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                f"Authorization: Bearer {srv.tokens['alice']}\r\n{extra}\r\n"
            )
            sock.sendall(head.encode())
            status, headers, _ = read_raw(fp)
            assert status.split()[1] == want, status
            assert headers.get("connection") == "close", (status, headers)
            assert fp.read(1) == b""  # 서버가 닫았다 — 이 소켓으로 다음 요청은 없다
        finally:
            fp.close()
            sock.close()


# ── 요청 스레드의 DB 연결 누수 (실배치: 252개 핸들 → 'Too many open files' → 전부 500) ────────


def test_request_threads_close_their_db_connection(srv):
    """요청마다 새 스레드·새 연결이 생긴다. 끝나면 닫혀야 한다 — 50번 부른 뒤 열린 연결 수가
    요청 수만큼 늘어 있으면 안 된다(살아 있는 상시 스레드 몫만 남는다)."""
    import gc

    for _ in range(50):
        assert srv.req("GET", "/api/health")[0] == 200
        assert srv.req("GET", "/api/status")[0] == 200
    gc.collect()
    assert srv.app.store.open_connections <= 4, srv.app.store.open_connections


# ── 500 로그 (실배치 2026-09-08: 로그에 `OperationalError` 만 314줄, 원인 추적이 늦었다) ──────


def _boom(exc: Exception):
    """`/api/status` 를 부르면 그 예외를 던지는 서버 앱을 만든다."""

    def raise_it(*a, **kw):
        raise exc

    return raise_it


def test_500_log_says_what_the_error_was_not_just_its_class(srv, capsys):
    """예외 이름만으로는 「database is locked」와 「unable to open database file」이 안 갈린다.

    사고 내내 로그가 `OperationalError` 만 남겨서 어느 쪽인지 알 수 없었다. 원인 문구가 로그에
    있어야 다음 사고에서 첫 줄부터 방향이 잡힌다.
    """
    import sqlite3

    srv.app.status = _boom(sqlite3.OperationalError("unable to open database file"))
    assert srv.req("GET", "/api/status")[0] == 500
    log = capsys.readouterr().err
    assert "OperationalError" in log
    assert "unable to open database file" in log, log


def test_the_public_last_error_still_says_only_the_class(srv, capsys):
    """`/api/status.last_error` 는 `read_auth = none` 이면 인증 없이 읽힌다 — 로그와 다르다.

    로그는 서버를 가진 사람만 보지만 이 칸은 화면에 뜬다. 예외 문구에는 경로나 남의 입력이
    실릴 수 있으니 공개면은 넓히지 않는다: 로그엔 자세히, 공개엔 종류만.
    """
    import sqlite3

    srv.app.status = _boom(sqlite3.OperationalError("unable to open database file"))
    assert srv.req("GET", "/api/status")[0] == 500
    capsys.readouterr()
    err = srv.app.last_error
    assert err is not None and "OperationalError" in err
    assert "unable to open database file" not in err, err


def test_absolute_paths_are_scrubbed_from_the_log_and_the_public_field(srv, capsys):
    """예외 문구의 **절대 경로**는 로그에서도 `<path>` 로 지워진다.

    `_safe()` 는 경로 지우개지 비밀 지우개가 아니다 — 경로 밖에 맨몸으로 있는 토큰은 못 지운다
    (아래 `test_safe_does_not_pretend_to_scrub_secrets_outside_paths` 가 그 한계를 적어 둔다).
    그러니 자세한 문구는 **로그에만** 두고 공개되는 `last_error` 는 예외 이름까지만 낸다.
    """
    secret = "rcm_" + "z" * 20  # 토큰처럼 생긴 값
    srv.app.status = _boom(RuntimeError(f"open /Users/rcm/.config/rcm/{secret}.toml failed"))
    assert srv.req("GET", "/api/status")[0] == 500
    log = capsys.readouterr().err
    assert secret not in log, log
    assert "/Users/rcm" not in log, log
    assert "<path>" in log, log
    assert secret not in (srv.app.last_error or "")


def test_the_500_body_is_still_one_line_with_nothing_in_it(srv):
    import sqlite3

    srv.app.status = _boom(sqlite3.OperationalError("database is locked"))
    status, body = srv.req("GET", "/api/status")
    assert status == 500 and body == {"error": "internal error"}


def test_safe_does_not_pretend_to_scrub_secrets_outside_paths():
    """`_safe()` 의 한계를 문서 대신 테스트로 적어 둔다 — 이걸 비밀 지우개로 믿으면 안 된다.

    경로 안에 있으면 지워지지만 맨몸으로 있는 토큰·헤더 값·Windows 경로는 그대로 남는다.
    그래서 자세한 문구가 가는 곳은 로그뿐이고, 인증 없이 읽히는 `last_error` 에는 안 간다.
    """
    from remote_ci_monitor.server import _safe

    token = "rcm_" + "A1b2C3d4" * 2
    assert token not in _safe(f"open /Users/rcm/.config/{token}.toml")  # 경로 안 → 지워진다
    assert token in _safe(f"bad token {token}")  # 맨몸 → 남는다. 이게 오늘의 한계다
    assert token in _safe(f"Authorization: Bearer {token}")
    assert "C:\\Users\\alice" in _safe("open C:\\Users\\alice\\rcm.toml")


def test_safe_keeps_an_error_on_one_line(srv, capsys):
    """예외 문구의 개행이 로그 줄을 위조하지 못하게 한다.

    바뀌기 전에는 500 로그가 예외 **이름**만 실어서 개행이 들어갈 수 없었다. 이제 문구까지
    실으므로, 문구 안의 `\n` 이 그대로 나가면 진짜 `[rcm] error:` 줄처럼 생긴 두 번째 줄을
    만들어 낼 수 있다 — 로그를 읽는 사람도, 로그를 긁는 경보도 속는다.
    """
    from remote_ci_monitor.server import _safe

    forged = "boom\n[rcm] error: worker lane 1 down: FORGED ENTRY"
    assert "\n" not in _safe(forged) and "\r" not in _safe("a\rb")
    assert "\x1b" not in _safe("a\x1b[2Jb") and "\x00" not in _safe("a\x00b")
    assert "FORGED ENTRY" in _safe(forged)  # 지우는 게 아니라 한 줄로 접는 것이다

    srv.app.status = _boom(RuntimeError(forged))
    assert srv.req("GET", "/api/status")[0] == 500
    lines = [ln for ln in capsys.readouterr().err.splitlines() if ln.strip()]
    assert len(lines) == 1, lines
