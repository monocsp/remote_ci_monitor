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


def post_leave(ds: DeviceServer, token: str | None, body: Any, *, nonce: str | None = None):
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
    status, _h, doc, _s = post_leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [n, m]})
    assert status == 202 and doc["state"] == "removing"
    assert doc["cancelling"] == [n] and doc["cancelled"] == [m]
    job = ds.store.get_job(m)
    assert (job.state, job.summary_code) == (CANCELLED, "cancelled_before_start")
    assert ds.state_of(n) == CANCELLING


def test_lv3_the_job_the_worker_stops_is_cancelled_by_the_device_name_and_the_token_goes(ds):
    n, m = shown(ds)
    assert post_leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [n, m]})[0] == 202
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
    status, _h, doc, _s = post_leave(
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
    status, _h, doc, _s = post_leave(ds, ds.tokens[BUILD], body)
    assert status == 400 and doc.get("code") == "bad_device_request", (status, doc)
    assert ds.state_of(n) == RUNNING and ds.revoked_at(BUILD) is None and ds.marks() == {}


def test_lv6_jobs_of_other_devices_in_the_body_change_nothing(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.registered("build-02", pool=LINUX)
    other = ds.running_on("build-02")
    before = ds.store.get_job(other)
    status, _h, doc, _s = post_leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [other]})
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
    assert post_leave(ds, token, {"v": 1, "jobs": [n]})[0] == 403
    assert ds.state_of(n) == RUNNING and ds.revoked_at(BUILD) is None


@pytest.mark.parametrize("body", [b"", b"not json", b'{"v":1,"jobs":[]}'])
def test_lv8_without_a_token_both_routes_are_a_401_not_a_400(ds, body):
    assert get_device(ds, None)[0] == 401
    status, _h, _doc, _s = post_leave(ds, None, body)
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
    status, _h, doc, sent = post_leave(ds, token, {"v": 1, "jobs": []}, nonce=nonce)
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
    status, _h, doc, sent = post_leave(ds, token, {"v": 1, "jobs": ids}, nonce=nonce)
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
    status, _h, doc, _s = post_leave(ds, token, {"v": 1, "jobs": ids})
    assert status == 202 and "leave_mac" not in doc
    # GET 은 MAC 을 달지 않는다
    assert "leave_mac" not in get_device(ds, token, nonce=secrets.token_hex(32))[2]


def test_lv9_a_200_removed_answer_carries_the_mac_too(ds):
    w = ds.pair_worker("paired-01")
    name = w["name"]
    ds.registered(name, pair_proof=ds.proof(w, ds.session(name)))
    nonce = secrets.token_hex(32)
    status, _h, doc, sent = post_leave(ds, w["token"], {"v": 1, "jobs": []}, nonce=nonce)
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
    status, _h, doc, _s = post_leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [n, m]})
    assert status == 202
    assert ds.store.get_job(n).cancel is not None


def test_lv11_a_worker_without_jobs_is_removed_and_its_next_heartbeat_is_a_401(ds):
    ds.registered(BUILD, pool=LINUX)
    status, _h, doc, _s = post_leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": []})
    assert (status, doc["state"]) == (200, "removed")
    assert ds.heartbeat(BUILD)[0] == 401


def test_lv178_reading_the_device_line_does_not_count_as_hearing_the_worker(ds):
    ds.registered(BUILD, pool=LINUX)
    n = ds.running_on(BUILD)
    assert post_leave(ds, ds.tokens[BUILD], {"v": 1, "jobs": [n]})[0] == 202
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


# ══════════════════════════════════════════════════════════════════════════════
# `rcm leave` — 엔진(`leave.run`)을 대체 서버 · 서비스 대역 · 주입 홈에서 돌린다
# ══════════════════════════════════════════════════════════════════════════════

import argparse  # noqa: E402
import errno  # noqa: E402
import http.server  # noqa: E402
import threading  # noqa: E402
from pathlib import Path  # noqa: E402

from m10_system_guard import refuse_real_system  # noqa: E402, F401
from remote_ci_monitor import install, leave, leave_marker  # noqa: E402
from remote_ci_monitor import setup as rcm_setup  # noqa: E402
from remote_ci_monitor.core import setup as core  # noqa: E402
from test_install_service_m8 import LABEL, Fake, planted  # noqa: E402

T1 = "tok-one-aaaaaaaa"
CLOSE = "close"  # 연결을 응답 없이 끊는다


class Scripted:
    """대체 서버 — (메서드, 경로)마다 답 목록을 차례로 주고 마지막 답을 되풀이한다.

    답은 `(상태, 본문)` · `CLOSE` · 값을 돌려주는 함수다. 받은 요청을 모두 적는다."""

    def __init__(self, routes: dict[tuple[str, str], list[Any]]):
        self.routes = {k: list(v) for k, v in routes.items()}
        self.requests: list[tuple[str, str, bytes, str | None]] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _answer(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                outer.requests.append(
                    (self.command, self.path, body, self.headers.get("Authorization"))
                )
                queue = outer.routes.get((self.command, self.path.split("?")[0]))
                if not queue:
                    self.send_error(404)
                    return
                item = queue.pop(0) if len(queue) > 1 else queue[0]
                if callable(item):
                    item = item()
                if item == CLOSE:
                    self.connection.close()
                    self.close_connection = True
                    return
                status, doc = item
                data = json.dumps(doc).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _answer

            def log_message(self, *args: Any) -> None:
                return None

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def count(self, method: str, path: str) -> int:
        return sum(1 for m, p, _b, _a in self.requests if (m, p) == (method, path))

    def with_token(self) -> list[tuple[str, str]]:
        return [(m, p) for m, p, _b, a in self.requests if a]

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def device_doc(**row: Any) -> dict[str, Any]:
    base = {
        "name": "build-01",
        "kind": "worker",
        "state": "idle",
        "pool": "default",
        "jobs": [],
        "targeted": [],
        "holds": [],
        "pool_waiting": None,
        "closes_in_seconds": None,
        "removing": None,
    }
    base.update(row)
    return {"v": 1, "generated_at": "2026-12-04T00:00:00Z", "device": base}


def two_jobs() -> dict[str, Any]:
    return device_doc(jobs=[job(7), job(9)])["device"]


def job(jid: int, **kw: Any) -> dict[str, Any]:
    out = {
        "id": jid,
        "preset": "gate",
        "state": "running",
        "requester": "mbp",
        "joiners": 0,
        "irreversible": False,
    }
    out.update(kw)
    return out


class Tick:
    """주입 시계 — `sleep` 이 시계를 밀고 걸어 둔 함수들을 부른다."""

    def __init__(self) -> None:
        self.t = 1000.0
        self.hooks: list[Any] = []

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds
        for hook in list(self.hooks):
            hook(seconds)


class Box:
    """워커 컴퓨터 하나 — 주입 홈의 `worker.toml` · 데이터 · 서비스 대역."""

    def __init__(
        self,
        home: Path,
        monkeypatch,
        server: str,
        *,
        token: str = T1,
        pair_secret: str | None = None,
        services: bool = True,
        impl: str = "python",
    ):
        self.home = home
        self.config = home / ".config" / "rcm" / "worker.toml"
        self.data = home / ".local" / "share" / "rcm-worker"
        self.data.mkdir(parents=True)
        self.config.parent.mkdir(parents=True)
        lines = [f'server = "{server}"', f'data_dir = "{self.data}"', f'token = "{token}"']
        lines.append('name = "build-01"')
        if pair_secret:
            lines.append(f'pair_secret = "{pair_secret}"')
        if impl != "python":
            lines.append(f'implementation = "{impl}"')
        self.config.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.config.chmod(0o600)
        self.fake = Fake(home)
        self.tick = Tick()
        self.notifier = False  # 알리미가 살아 박동하나
        self.beat_every = 5
        self.dies_after: float | None = None
        self.started_at: float | None = None
        self.restarted_at: list[float] = []
        real = self.fake.run

        def run(argv):
            words = list(argv)
            if words[:2] == ["launchctl", "kickstart"] or words[:3] == [
                "systemctl",
                "--user",
                "restart",
            ]:
                self.restarted_at.append(self.tick.t)
                self.restart_hook()
            return real(argv)

        self.fake.run = run
        monkeypatch.setattr(install, "SYSTEM", self.fake.system())
        monkeypatch.setattr(
            rcm_setup, "SYSTEM_SERVICE_PLACES", (home.parent / "system" / "agents",)
        )
        self.service = planted(home, core.LAUNCHD) if services else None
        self.fake.loaded = {LABEL} if services else set()
        self.out: list[str] = []
        self.err: list[str] = []
        self.asked: list[str] = []
        self.spawned: list[list[str]] = []

    def stat_mtime(self, path: Any) -> float | None:
        if not self.notifier:
            return None
        age = self.tick.t - (self.started_at or 0.0)
        if self.dies_after is not None and age >= self.dies_after:
            return float(int(self.started_at + self.dies_after) // 1)
        return float(int(age) // self.beat_every * self.beat_every) + 1.0

    def spawn(self, argv: list[str], log: Any) -> None:
        self.spawned.append(list(argv))
        self.notifier = True
        self.started_at = self.tick.t

    def restart_hook(self) -> None:
        """서비스 다시 시작 호출이 부르면 알리미가 뜬다."""
        self.notifier = True
        self.started_at = self.tick.t

    def args(self, *, yes: bool = True, as_json: bool = False, config: Path | None = None):
        return argparse.Namespace(
            config=str(config or self.config), yes=yes, json=as_json, data=None
        )

    def env(self, *, tty: bool = False, answers: list[Any] | None = None, **kw: Any):
        queue = list(answers or [])

        def ask(prompt: str) -> str:
            self.asked.append(prompt)
            if not queue:
                raise AssertionError(f"asked with no answer left: {prompt}")
            item = queue.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item

        fields: dict[str, Any] = {
            "out": self.out.append,
            "err": self.err.append,
            "isatty": lambda: tty,
            "ask": ask,
            "clock": self.tick.monotonic,
            "sleep": self.tick.sleep,
            "platform": "darwin",
            "spawn": self.spawn,
            "stat_mtime": self.stat_mtime,
            "client_toml": lambda: None,
        }
        fields.update(kw)
        return leave.Env(**fields)

    def run(self, *, yes: bool = True, tty: bool = False, answers=None, as_json=False, **kw):
        return leave.run(
            self.args(yes=yes, as_json=as_json), self.env(tty=tty, answers=answers, **kw)
        )

    def text(self) -> str:
        return "\n".join(self.err)

    def config_bytes(self) -> bytes:
        return self.config.read_bytes()

    def marker(self) -> dict | None:
        return leave_marker.read_marker(self.data)

    def restarts(self) -> list[list[str]]:
        return [c for c in self.fake.calls if "kickstart" in c or "restart" in c]


@pytest.fixture
def home(refuse_real_system) -> Path:  # noqa: F811
    return refuse_real_system


@pytest.fixture
def scripted():
    boxes: list[Scripted] = []

    def make(routes: dict[tuple[str, str], list[Any]]) -> Scripted:
        s = Scripted(routes)
        boxes.append(s)
        return s

    yield make
    for s in boxes:
        s.close()


GET = ("GET", "/worker/device")
POST = ("POST", "/worker/leave")
REMOVED = (200, {"v": 1, "name": "build-01", "state": "removed", "cancelled": [7]})
REMOVING = (
    202,
    {"v": 1, "name": "build-01", "state": "removing", "cancelling": [7], "cancelled": []},
)
GONE = (401, {"error": "invalid token"})


def test_lv12_the_question_comes_with_the_jobs_and_what_is_removed(home, monkeypatch, scripted):
    s = scripted({GET: [(200, device_doc(jobs=[job(7)]))], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)

    def ask_check(prompt: str) -> str:
        assert s.count(*POST) == 0, "no POST before the answer"
        box.asked.append(prompt)
        return "n"

    res = box.run(yes=False, tty=True, ask=ask_check)
    text = box.text() + "\n" + "\n".join(box.asked)
    for word in ("#7", "gate", "running", "mbp", "settings and service are removed"):
        assert word in text, word
    assert res.state == "declined" and res.exit == 2 and s.count(*POST) == 0


def test_lv13_irreversible_holds_waiting_and_the_closing_time_are_said(home, monkeypatch, scripted):
    row = device_doc(
        jobs=[job(7, irreversible=True)],
        holds=[{"job_id": 790, "group": "store"}],
        pool_waiting=2,
        closes_in_seconds=540,
    )
    s = scripted({GET: [(200, row)], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    box.run(yes=False, tty=True, answers=["n"])
    text = box.text() + "\n" + "\n".join(box.asked)
    assert "irreversible" in text and "rcm release-hold 790" in text
    assert "2 waiting" in text and "not cancelled" in text and "9 min" in text


@pytest.mark.parametrize("how", ["n", "interrupt", "no_tty"])
def test_lv14_lv15_declining_changes_nothing_and_sends_no_post(home, monkeypatch, scripted, how):
    s = scripted({GET: [(200, device_doc(jobs=[job(7)]))], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    before = (box.config_bytes(), box.service.read_bytes())
    if how == "no_tty":
        res = box.run(yes=False, tty=False)
        assert res.state == "usage" and s.requests == []
    else:
        answer = "n" if how == "n" else KeyboardInterrupt()
        res = box.run(yes=False, tty=True, answers=[answer])
        assert res.state == "declined"
    assert res.exit == 2 and s.count(*POST) == 0
    assert (box.config_bytes(), box.service.read_bytes()) == before
    assert box.marker() is None and box.fake.calls == []


def test_lv16_a_409_is_shown_again_with_a_tty_and_refused_with_yes(home, monkeypatch, scripted):
    changed = (
        409,
        {
            "error": "changed",
            "code": "device_changed",
            "device": device_doc(jobs=[job(7), job(9)])["device"],
        },
    )
    s = scripted({GET: [(200, device_doc(jobs=[job(7)]))], POST: [changed]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=False, tty=True, answers=["y", "n"])
    assert s.count(*POST) == 1 and res.state == "declined"
    assert "#9" in "\n".join(box.asked) + box.text()


def test_lv16_with_yes_a_409_is_a_refusal_that_does_not_say_nothing_changed(
    home, monkeypatch, scripted
):
    changed = (
        409,
        {
            "error": "changed",
            "code": "device_changed",
            "device": device_doc(jobs=[job(7), job(9)])["device"],
        },
    )
    s = scripted({GET: [(200, device_doc(jobs=[job(7)]))], POST: [changed]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True)
    assert (res.state, res.code, res.exit) == ("refused", "device_changed", 1)
    assert s.count(*POST) == 1 and box.marker() is None
    text = box.text()
    assert "did not remove this connection" in text and "may already be cancelled" in text
    assert "nothing changed" not in text.lower()


def test_lv17_without_jobs_the_question_has_no_cancel_word(home, monkeypatch, scripted):
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=False, tty=True, answers=["y"])
    asked = "\n".join(box.asked)
    assert "cancel" not in asked.lower() and "[y/N]" in asked
    assert json.loads(s.requests[-1][2]) == {"v": 1, "jobs": []}
    assert res.state == "removed"


def test_lv73_a_removal_in_progress_is_waited_for_without_asking(home, monkeypatch, scripted):
    removing = device_doc(removing={"by": "admin", "at": "2026-12-04T00:00:00Z"})
    s = scripted({GET: [(200, removing), GONE], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=False, tty=True)
    assert box.asked == [] and s.count(*POST) == 0
    assert "already being removed" in box.text()
    assert res.state == "removed" and res.exit == 0 and not box.config.exists()


def test_lv74_an_unpaired_worker_ends_on_a_401_after_a_2xx_and_says_it_is_unsigned(
    home, monkeypatch, scripted
):
    s = scripted({GET: [(200, device_doc(jobs=[job(7)])), GONE], POST: [REMOVING]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True)
    assert (res.state, res.proven, res.exit) == ("removed", False, 0)
    assert "not signed" in box.text() and not box.config.exists()


def test_lv75_an_unpaired_worker_whose_first_read_is_a_401_leaves_without_a_post(
    home, monkeypatch, scripted
):
    s = scripted({GET: [GONE], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True)
    assert (res.state, res.proven, res.exit) == ("removed_earlier", False, 0)
    assert s.count(*POST) == 0 and not box.config.exists()


def test_lv30_an_old_coordinator_without_the_route_ends_in_leaving(home, monkeypatch, scripted):
    s = scripted({GET: [(404, {"error": "not found"})], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    before = box.config_bytes()
    res = box.run(yes=True)
    assert (res.state, res.why, res.exit) == ("leaving", "old_coordinator", 3)
    assert s.count(*POST) == 0 and box.config_bytes() == before
    assert box.marker()["state"] == "leaving"


def test_lv25_an_unreachable_server_and_a_5xx_end_in_leaving_with_no_post(
    home, monkeypatch, scripted
):
    s = scripted({GET: [(503, {"error": "busy"})], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True)
    assert (res.state, res.why) == ("leaving", "server_error")
    assert s.count(*POST) == 0 and box.marker()["state"] == "leaving"


def test_lv25_an_unreachable_server_sends_no_request_with_the_token(home, monkeypatch):
    box = Box(home, monkeypatch, "http://127.0.0.1:9")
    before = box.config_bytes()
    res = box.run(yes=True)
    assert (res.state, res.why, res.exit) == ("leaving", "unreachable", 3)
    assert box.config_bytes() == before and box.marker()["state"] == "leaving"


def test_lv125_a_handover_in_progress_is_a_refusal_that_leaves_no_marker(
    home, monkeypatch, scripted
):
    busy = (503, {"error": "handing over", "code": "handing_over"})
    s = scripted({GET: [busy], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    before = box.config_bytes()
    res = box.run(yes=True)
    assert (res.state, res.code, res.exit) == ("refused", "handing_over", 1)
    assert box.marker() is None and box.fake.calls == [] and box.config_bytes() == before


def test_lv125_a_post_that_meets_a_handover_is_a_refusal_too(home, monkeypatch, scripted):
    busy = (503, {"error": "handing over", "code": "handing_over"})
    s = scripted({GET: [(200, device_doc())], POST: [busy]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True)
    assert (res.state, res.code) == ("refused", "handing_over")
    assert box.marker() is None and box.fake.calls == []


def test_lv92_a_404_after_the_post_is_followed_by_the_next_401(home, monkeypatch, scripted):
    gone = (404, {"error": "no such device", "code": "no_such_device"})
    s = scripted({GET: [(200, device_doc()), GONE], POST: [gone]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True)
    assert (res.state, res.exit) == ("removed", 0) and not box.config.exists()


def test_lv24_a_server_that_stays_away_for_a_minute_ends_the_wait_in_leaving(
    home, monkeypatch, scripted
):
    state = {"away": False}

    def get() -> Any:
        return CLOSE if state["away"] else (200, device_doc(jobs=[job(7)]))

    s = scripted({GET: [get], POST: [REMOVING]})
    box = Box(home, monkeypatch, s.url)
    before = box.config_bytes()

    def after_post(_seconds: float) -> None:
        state["away"] = s.count(*POST) > 0

    box.tick.hooks.append(after_post)
    res = box.run(yes=True)
    assert (res.state, res.why, res.exit) == ("leaving", "wait_timeout", 3)
    assert box.marker()["state"] == "leaving" and box.config_bytes() == before


def test_lv24_a_server_back_within_a_minute_keeps_the_wait_going(home, monkeypatch, scripted):
    state = {"phase": 0}

    def get() -> Any:
        if state["phase"] == 1:
            return CLOSE
        if state["phase"] == 2:
            return GONE
        return (200, device_doc(jobs=[job(7)]))

    s = scripted({GET: [get], POST: [REMOVING]})
    box = Box(home, monkeypatch, s.url)
    start = {}

    def hook(_seconds: float) -> None:
        if s.count(*POST) == 0:
            return
        start.setdefault("t", box.tick.t)
        waited = box.tick.t - start["t"]
        state["phase"] = 1 if waited < 55 else 2

    box.tick.hooks.append(hook)
    res = box.run(yes=True)
    assert (res.state, res.exit) == ("removed", 0)


@pytest.mark.parametrize("what", ["close", "5xx", "interrupt"])
def test_lv72_no_answer_after_the_post_ends_in_leaving(home, monkeypatch, scripted, what):
    post = {"close": [CLOSE], "5xx": [(500, {"error": "boom"})], "interrupt": [REMOVED]}[what]
    s = scripted({GET: [(200, device_doc(jobs=[job(7)]))], POST: post})
    box = Box(home, monkeypatch, s.url)
    before = box.config_bytes()
    if what == "interrupt":
        from remote_ci_monitor.client import Client

        real = Client.post_json

        def interrupted(self, path, obj=None, **kw):
            if path == "/worker/leave":
                real(self, path, obj, **kw)
                raise KeyboardInterrupt
            return real(self, path, obj, **kw)

        monkeypatch.setattr(Client, "post_json", interrupted)
    res = box.run(yes=True)
    want = "server_error" if what == "5xx" else "no_answer_after_send"
    assert (res.state, res.why, res.exit) == ("leaving", want, 3)
    assert box.marker()["state"] == "leaving" and box.config_bytes() == before


def test_lv79_a_left_marker_is_cleaned_again_without_any_request(home, monkeypatch, scripted):
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    err = leave_marker.write_marker(
        box.data,
        server=s.url,
        name="build-01",
        token_sha256=leave_marker.token_sha256(T1),
        at="2026-12-04T00:00:00Z",
        state="left",
        proven=True,
    )
    assert err is None
    res = box.run(yes=True)
    assert (res.state, res.exit) == ("removed_earlier", 0)
    assert s.requests == [] and not box.config.exists()


def test_lv38_no_secret_value_reaches_the_output(home, monkeypatch, scripted, capsys):
    s = scripted({GET: [(200, device_doc(jobs=[job(7)]))], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True, as_json=True)
    blob = json.dumps(res.doc()) + box.text() + "\n".join(box.out) + "\n".join(box.asked)
    assert T1 not in blob


def test_lv84_the_json_has_ten_keys_in_every_state(home, monkeypatch, scripted):
    s = scripted({GET: [(200, device_doc(jobs=[job(7)]))], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True, as_json=True)
    assert set(res.doc()) == set(leave.JSON_KEYS) and len(leave.JSON_KEYS) == 10
    assert res.state == "removed" and res.cancelled == [7]
    # 사람이 읽는 줄 하나가 아니라 stdout 의 JSON 한 줄이다
    assert len(box.out) == 1 and json.loads(box.out[0]) == res.doc()
    states = {
        "removed": 0,
        "removed_earlier": 0,
        "refused": 1,
        "failed": 1,
        "declined": 2,
        "usage": 2,
        "leaving": 3,
    }
    assert {k: leave.Result(k).exit for k in states} == states


def test_lv31_without_a_worker_config_nothing_is_opened(home, monkeypatch, scripted):
    s = scripted({GET: [(200, device_doc())]})
    box = Box(home, monkeypatch, s.url)
    db = box.data / "rcm.sqlite3"
    db.write_bytes(b"not a database")
    before = (db.read_bytes(), db.stat().st_mtime_ns)
    missing = home / ".config" / "rcm" / "nothing.toml"
    res = leave.run(box.args(config=missing), box.env())
    assert (res.state, res.exit) == ("usage", 2)
    assert (db.read_bytes(), db.stat().st_mtime_ns) == before and s.requests == []


def test_lv77_a_paired_auto_worker_needs_exactly_one_server_that_proves_itself(
    home, monkeypatch, scripted
):
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    box = Box(home, monkeypatch, "auto", pair_secret="a" * 32 + ":" + "b" * 64)
    for how in ("none", "ambiguous"):
        res = box.run(yes=True, pick=lambda urls, secret, how=how: (None, how))
        assert (res.state, res.why, res.server) == ("leaving", "not_found", "auto")
        assert s.with_token() == []
        assert box.marker()["server"] == "auto"


def test_lv77_an_unpaired_auto_worker_is_refused_before_any_search(home, monkeypatch, scripted):
    box = Box(home, monkeypatch, "auto")
    searched: list[str] = []
    res = box.run(yes=True, candidates=lambda: searched.append("mdns") or [])
    assert (res.state, res.exit) == ("usage", 2) and searched == []
    assert "needs a paired worker" in box.text()


def test_lv83_a_leaving_end_says_lost_release_hold_and_that_it_tells_the_coordinator(
    home, monkeypatch, scripted
):
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True)
    text = box.text()
    assert res.state == "leaving" and res.notifier == "service"
    assert (
        "lost" in text and "rcm release-hold" in text and f"tells {s.url} when it answers" in text
    )


def test_lv101_a_rust_service_that_already_beats_is_not_restarted_and_its_files_stay(
    home, monkeypatch, scripted
):
    # LV101 · RP118 (M13 PR4) — 표식을 아는 rcmw 가 이미 박동하면 서비스 다시 시작이 0건이다
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url, impl="rust")
    box.restart_hook()  # 살아 있는 rcmw 가 표식을 보고 박동을 시작했다
    res = box.run(yes=True)
    assert (res.notifier, res.exit) == ("service", 3)
    assert len(box.restarts()) == 0
    assert box.service.exists() and box.config.exists()


def test_rp121_a_rust_service_without_a_beat_is_restarted_once(home, monkeypatch, scripted):
    # RP121 — 표식을 모르는 옛 rcmw(박동 없음)가 도는 서비스는 지금 정해진 대로 한 번 다시 시작한다
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url, impl="rust")
    res = box.run(yes=True)
    assert res.notifier == "service" and len(box.restarts()) == 1
    assert box.service.exists() and box.config.exists()


def test_rp119_a_hand_started_rust_worker_that_beats_is_the_notifier_with_no_stop_line(
    home, monkeypatch, scripted
):
    # RP119 — 서비스 없이 손으로 띄운 짝지은 rcmw 가 박동하면 notifier 가 process 이고
    # 「stop the rcmw」 줄이 없다
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url, impl="rust", services=False)
    box.restart_hook()
    res = box.run(yes=True)
    assert (res.notifier, res.exit) == ("process", 3)
    assert "stop the rcmw" not in box.text()
    assert box.spawned == []


def test_lv126_without_a_service_or_a_worker_a_notifier_process_is_started(
    home, monkeypatch, scripted
):
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url, services=False)
    res = box.run(yes=True)
    assert (res.state, res.notifier, res.exit) == ("leaving", "process", 3)
    assert len(box.spawned) == 1
    assert box.spawned[0][-2:] == ["--config", str(box.config)]
    assert "run `rcm leave` again" in box.text()


@pytest.mark.parametrize("how", ["spawn_fails", "no_beat", "one_beat_then_dead"])
def test_lv127_a_notifier_that_cannot_be_seen_is_null_and_nothing_is_promised(
    home, monkeypatch, scripted, how
):
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url, services=False)
    kw: dict[str, Any] = {}
    if how == "spawn_fails":

        def boom(argv, log):
            raise OSError(errno.ENOENT, "no such executable")

        kw["spawn"] = boom
    elif how == "no_beat":
        kw["spawn"] = lambda argv, log: None
    else:
        box.dies_after = 1.0
    res = box.run(yes=True, **kw)
    text = box.text()
    assert (res.state, res.notifier) == ("leaving", None)
    assert f"tells {s.url}" not in text and "nothing is running on this computer" in text


def test_lv127_two_changes_within_four_seconds_are_not_two_beats(home, monkeypatch, scripted):
    """파일을 만들고 곧바로 고친 것은 박동이 아니다 — 알리미가 있다고 말하려면 첫 바뀜에서 4초 이상
    뒤의 바뀜이 하나 더 있어야 한다(§4.2 7b)."""
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url, services=False)
    base = box.tick.t

    def quick(path: Any) -> float | None:
        return float(min(int(box.tick.t - base), 4))  # 1초마다 한 번씩 셋 바뀐 뒤 멈춘다

    res = box.run(yes=True, stat_mtime=quick)
    text = box.text()
    assert (res.state, res.notifier) == ("leaving", None)
    assert f"tells {s.url}" not in text and "nothing is running on this computer" in text


def test_lv129_a_stopped_service_is_restarted_after_ten_quiet_seconds(home, monkeypatch, scripted):
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url)
    real = box.fake.run
    started = {}

    def run(argv):
        if list(argv)[:2] == ["launchctl", "kickstart"]:
            started["at"] = box.tick.t
            box.restart_hook()
        return real(argv)

    box.fake.run = run
    install.SYSTEM.run = run
    t0 = box.tick.t
    res = box.run(yes=True)
    assert res.notifier == "service" and len(box.restarts()) == 1
    assert started["at"] - t0 >= 10


def test_lv141_a_beat_that_cannot_be_read_is_null_with_its_own_sentence(
    home, monkeypatch, scripted
):
    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url, services=False)

    def unreadable(path: Any) -> float | None:
        raise OSError(errno.EACCES, "denied")

    res = box.run(yes=True, stat_mtime=unreadable)
    text = box.text()
    assert res.notifier is None and "cannot tell whether a notifier runs here" in text
    assert "EACCES" in text and f"tells {s.url}" not in text


def test_lv37_only_the_service_that_reads_this_config_is_removed_by_the_command(
    home, monkeypatch, scripted
):
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    res = box.run(yes=True)
    assert res.state == "removed"
    assert not box.service.exists() and not box.config.exists()
    assert [c for c in box.fake.calls if c[:2] == ["launchctl", "bootout"]]


def test_lv36_the_client_toml_of_the_computer_stays_and_the_end_line_says_so(
    home, monkeypatch, scripted
):
    s = scripted({GET: [(200, device_doc())], POST: [REMOVED]})
    box = Box(home, monkeypatch, s.url)
    client_toml = box.config.parent / "client.toml"
    client_toml.write_text('server = "x"\ntoken = "client-token-yyyyyyyy"\n')
    res = box.run(yes=True, client_toml=lambda: client_toml)
    assert res.keeps[-1] == str(client_toml) and client_toml.exists()
    assert "client" in box.text() and "stays" in box.text()


# ── 명령줄 ──────────────────────────────────────────────────────────────────


def test_lv84_the_command_takes_three_flags_and_exits_with_the_result_code(
    home, monkeypatch, scripted, capsys
):
    from remote_ci_monitor import cli

    s = scripted({GET: [(503, {"error": "busy"})]})
    box = Box(home, monkeypatch, s.url, services=False)
    box.notifier = True  # 알리미가 이미 박동한다
    box.started_at = box.tick.t
    # cli.main 은 `leave.Env()` 를 만든다. 기본값의 시계 · sleep 은 정의할 때 잡힌 진짜이고
    # `_spawn` 은 새 세션의 진짜 `rcm worker` 를 띄워 시험 뒤에도 고아로 남겼다 — 바깥만 가짜로
    real_env = leave.Env
    monkeypatch.setattr(
        leave,
        "Env",
        lambda: real_env(
            clock=box.tick.monotonic,
            sleep=box.tick.sleep,
            spawn=box.spawn,
            stat_mtime=box.stat_mtime,
            platform="darwin",
        ),
    )
    code = cli.main(["leave", "--config", str(box.config), "--yes", "--json"])
    assert box.spawned == []  # 알리미가 이미 박동하므로 새로 띄우지 않는다
    out = capsys.readouterr().out.strip().splitlines()
    assert code == 3
    doc = json.loads(out[-1])
    assert set(doc) == set(leave.JSON_KEYS) and doc["state"] == "leaving"


def test_lv84_the_help_says_what_the_command_does(capsys):
    from remote_ci_monitor import cli

    with pytest.raises(SystemExit):
        cli.main(["leave", "--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert "--config" in out and "--yes" in out and "--json" in out
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    top = " ".join(capsys.readouterr().out.split())
    assert "leave the coordinator this worker is connected to" in top
    assert "remove this computer's worker settings and service" in top


def test_lv84_an_unknown_flag_is_an_argparse_error_without_json(capsys):
    from remote_ci_monitor import cli

    with pytest.raises(SystemExit) as e:
        cli.main(["leave", "--local-only"])
    assert e.value.code == 2
