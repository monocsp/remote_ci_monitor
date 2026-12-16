"""메인 교체의 확인 · 은퇴 · 다시 시작 · 대기 B · 은퇴 모드(M9 PR3).

명세는 docs/m9-workplan.md §4.3 12 · §4.6 · §5 의 PR3 행. 시간은 주입한 시계, 단계 사이의 경합은
`handover_stage_hook` 이음매, 서비스 관리자는 `fake_services` 대역이다(실제 launchctl · 8787 없음).
"""

from __future__ import annotations

import hashlib
import http.client
import json
import sqlite3
import threading
import tomllib
from typing import Any

import pytest

from handover_support import (
    TO_URL,
    BServer,
    HandoverServer,
    fake_services,  # noqa: F401
)
from remote_ci_monitor import cli, install
from remote_ci_monitor import handover as handover_mod
from remote_ci_monitor import server as server_mod
from remote_ci_monitor.config import ServerConfig, parse_preset
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core import setup as core_setup
from remote_ci_monitor.handover import (
    Crash,
    pre_serve,
    read_marker,
    startup_check,
    token_refusal,
)
from remote_ci_monitor.retired import serve_retired
from remote_ci_monitor.server import App, serve
from remote_ci_monitor.store import Store
from test_server import PRESETS, TREE_HASH


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path, lanes=2)
    s.services = fake_services
    s.cfg.server.port = 0  # 은퇴 모드가 8787 을 잡지 않게
    s.paired("build-02")
    yield s
    s.close()


def retire(srv: HandoverServer) -> tuple[str, dict[str, Any]]:
    hid = srv.sealed_and_served()
    status, body = srv.confirm("build-02", hid)
    assert status == 200, body
    return hid, body


def stored_hash(srv: HandoverServer, hid: str) -> str:
    """봉인 사본 DB 의 `handover.retire_hash`."""
    conn = sqlite3.connect(srv.cfg.data_dir / "handover" / hid / "rcm.sqlite3")
    try:
        (raw,) = conn.execute("SELECT value FROM server_state WHERE key='handover'").fetchone()
    finally:
        conn.close()
    return json.loads(raw)["retire_hash"]


def hold_draining(srv: HandoverServer) -> str:
    srv.registered("build-03")
    jid = srv.queued_job()
    assert srv.claimed("build-03") == jid
    hid = srv.to_draining()
    assert srv.state() == ch.DRAINING
    return hid


# ── 확인 · 은퇴 ──────────────────────────────────────────────────────────────


def test_ho46_a_confirmed_handover_retires_and_then_answers_503_handed_over(srv):
    hid, body = retire(srv)
    assert body["state"] == ch.RETIRED
    assert srv.marker()["via"] == "confirm"
    status, doc = srv.req("GET", "/api/status")
    assert status == 503
    assert doc["code"] == "handed_over" and doc["to_url"] == TO_URL
    assert srv.app.finish_retirement(hid) is True
    assert srv.app.handover_result == ("retired", None)


def test_ho47_a_cancelled_handover_cannot_be_confirmed(srv):
    hid = srv.to_copying()
    srv.clock.advance(121)
    srv.app.tick_handover()
    status, body = srv.confirm("build-02", hid)
    assert status == 409
    assert srv.marker() is None


def test_ho100_the_confirm_answer_proves_the_stored_hash(srv):
    hid, body = retire(srv)
    assert hashlib.sha256(bytes.fromhex(body["retired_proof"])).hexdigest() == stored_hash(srv, hid)


def test_ho101_the_retire_secret_is_in_no_copy_and_no_list(srv):
    hid = srv.sealed_and_served()
    folder = srv.cfg.data_dir / "handover" / hid
    secrets_ = [(folder / "retire.secret").read_bytes(), (folder / "dh.secret").read_bytes()]
    db = (folder / "rcm.sqlite3").read_bytes()
    for s in secrets_:
        assert s not in db and s.hex().encode() not in db
    status, listing = srv.req(
        "GET", f"/worker/handover/files?id={hid}&phase=final", token="build-02"
    )
    assert status == 200
    assert not any(f["path"].startswith("handover/") for f in listing)


def test_ho153_a_wrong_proof_does_not_retire(srv):
    hid = srv.sealed_and_served()
    status, body = srv.confirm("build-02", hid, proof="0" * 64)
    assert status == 403 and body["code"] == "handover_bad_proof"
    assert srv.marker() is None


def test_ho169_an_unreachable_new_coordinator_blocks_the_retirement(srv):
    hid = srv.sealed_and_served()
    srv.hello.verdict = "none"
    status, body = srv.confirm("build-02", hid)
    assert status == 409 and body["code"] == "handover_target_unreachable"
    assert srv.marker() is None
    assert srv.state() == ch.SEALED


def test_ho179_a_cancel_during_the_reach_check_beats_the_confirm(srv):
    hid = srv.sealed_and_served()

    def cancel_now() -> None:
        status, _ = srv.api("DELETE", "/api/handover")
        assert status == 200

    srv.hello.before = cancel_now
    status, body = srv.confirm("build-02", hid)
    assert status == 409 and body["code"] == "no_handover"
    assert srv.marker() is None and srv.row() is None


def test_ho179_a_cancel_whose_folder_outlives_the_row_still_beats_the_confirm(srv, monkeypatch):
    # 취소는 행을 지운 **뒤에** 폴더를 지운다(`rmtree(ignore_errors=True)`). 폴더가 남아도(지우다
    # 꺼짐 · 지우기 실패) confirm 은 다시 읽은 행만 보고 409 를 내야 한다 — `retire.secret` 이
    # 사라졌다는 사실에 기대면 안 된다
    hid = srv.sealed_and_served()
    monkeypatch.setattr(handover_mod.fsops.shutil, "rmtree", lambda *a, **k: None)

    def cancel_now() -> None:
        status, _ = srv.api("DELETE", "/api/handover")
        assert status == 200

    srv.hello.before = cancel_now
    status, body = srv.confirm("build-02", hid)
    assert (srv.cfg.data_dir / "handover" / hid / "retire.secret").exists()
    assert status == 409 and body["code"] == "no_handover"
    assert srv.marker() is None and srv.row() is None


def race(srv: HandoverServer, hid: str, other, lock_stage: str):
    """confirm 이 잠금 안(① 앞)에서 멈춘 사이에 다른 요청이 잠금을 기다리게 한 뒤 은퇴를 푼다."""
    waiting = threading.Event()
    result: dict[str, Any] = {}

    def run_other() -> None:
        result["other"] = other()

    t = threading.Thread(target=run_other)

    def hook(name: str) -> None:
        if name == lock_stage:
            waiting.set()
        elif name == "retire_locked":
            t.start()  # 다른 요청은 confirm 이 잠금을 쥔 **뒤에** 시작한다
            assert waiting.wait(10), "the other request never reached the lock"

    srv.app.handover_stage_hook = hook
    status, body = srv.confirm("build-02", hid)
    t.join(10)
    return status, body, result["other"]


def test_ho186_an_abort_that_waits_for_the_lock_loses_to_the_retirement(srv):
    hid = srv.sealed_and_served()
    status, body, (a_status, a_body) = race(
        srv,
        hid,
        lambda: srv.req("POST", "/worker/handover/abort", token="build-02", json_body={"id": hid}),
        "lock_wait:abort",
    )
    assert status == 200, body
    assert a_status == 409 and a_body["code"] == "handover_retired"
    folder = srv.cfg.data_dir / "handover" / hid
    assert srv.marker() is not None and (folder / "retire.secret").exists()


def test_ho187_a_delete_that_waits_for_the_lock_loses_to_the_retirement(srv):
    hid = srv.sealed_and_served()
    status, body, (d_status, d_body) = race(
        srv, hid, lambda: srv.api("DELETE", "/api/handover"), "lock_wait:delete"
    )
    assert status == 200, body
    assert d_status == 409 and d_body["code"] == "handover_retired"
    assert hashlib.sha256(bytes.fromhex(body["retired_proof"])).hexdigest() == stored_hash(srv, hid)


# ── 살아난 B 를 봄 · 리스 ────────────────────────────────────────────────────


def test_ho141_a_silent_target_after_the_database_left_keeps_the_seal(srv):
    srv.sealed_and_served()
    srv.hello.verdict = "none"
    srv.clock.advance(121)
    srv.app.tick_handover()
    assert srv.state() == ch.SEALED
    status, body = srv.submit()
    assert status == 409 and body["code"] == "handing_over"


def test_ho141_the_database_served_after_the_tick_read_the_row_keeps_the_seal(srv, monkeypatch):
    # 5초 고리가 행을 읽은 뒤(아직 `db_served_at` 없음) 같은 순간에 B 가 봉인 DB 를 받아 갔다.
    # 리스 만료의 트랜잭션이 행을 다시 읽어 `db_served_at` 을 보고 취소하지 않아야 한다(§4.3 6)
    srv.sealed_and_served()
    srv.hello.verdict = "none"
    stale = {**srv.app._row(), "db_served_at": None}
    monkeypatch.setattr(srv.app, "_row", lambda: dict(stale))
    srv.clock.advance(121)
    srv.app.tick_handover()
    monkeypatch.undo()
    assert srv.state() == ch.SEALED
    status, body = srv.submit()
    assert status == 409 and body["code"] == "handing_over"


def test_ho142_a_sealed_coordinator_retires_when_it_sees_the_new_one_alive(srv):
    srv.sealed_and_served()
    srv.clock.advance(121)
    srv.app.tick_handover()
    assert srv.marker()["via"] == "seen_target"
    assert srv.hello.calls


# ── 서브가 된다(⑥) ───────────────────────────────────────────────────────────


def test_ho105_ho106_the_retired_coordinator_becomes_a_worker_of_the_new_one(srv):
    fake_calls = srv.services
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    conf = srv.cfg.data_dir.with_name(srv.cfg.data_dir.name + "-config") / "worker.toml"
    doc = tomllib.loads(conf.read_text())
    assert doc["server"] == TO_URL and doc["lanes"] == 2
    assert fake_calls.words("bootstrap")
    # 서버 서비스는 끄지도 멈추지도 않는다(약속 O) — 내리는 말은 있더라도 워커 라벨 하나에만 닿는다
    worker_label = core_setup.default_label("worker")
    stopping = [c for c in fake_calls.calls if {"bootout", "disable", "stop"} & set(c)]
    assert all(worker_label in " ".join(c) for c in stopping), stopping
    assert not any("remove" in " ".join(c) for c in fake_calls.calls)
    assert "became_sub_at" in srv.marker()


def test_ho146_a_failing_service_install_makes_the_server_exit_nonzero(srv):
    hid, _ = retire(srv)
    srv.services.fail_bootstrap = True
    assert srv.app.finish_retirement(hid) is False
    assert srv.app.handover_result == ("exit", 1)


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_ho145_a_coordinator_killed_after_the_marker_finishes_retiring_on_restart(srv):
    hid = srv.sealed_and_served()

    def die(name: str) -> None:
        if name == "retire_marker_written":
            raise Crash()

    srv.app.handover_stage_hook = die
    with pytest.raises(Exception):  # noqa: B017 — 연결이 끊긴다
        srv.confirm("build-02", hid)
    assert srv.marker() is not None and srv.state() == ch.SEALED
    pre = pre_serve(srv.cfg, lambda: srv.pair_key, lambda m: None)
    assert pre.retired is not None
    assert srv.state() == ch.RETIRED
    conf = srv.cfg.data_dir.with_name(srv.cfg.data_dir.name + "-config") / "worker.toml"
    assert conf.exists() and srv.services.words("bootstrap")


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_ho144_a_coordinator_killed_between_the_copy_and_the_worker_file_cancels(srv):
    srv.registered("build-03")
    hid = srv.to_copying()

    def die(name: str) -> None:
        if name == "seal_copied":
            raise Crash()

    srv.app.handover_stage_hook = die
    with pytest.raises(Exception):  # noqa: B017
        srv.progress("build-02", hid, "copied")
    row = srv.row()
    assert row["state"] == ch.SEALED and not row["db_served_at"]
    name = row["self_token_name"]
    srv.app.handover_recover()
    assert srv.row() is None
    assert srv.store.token_row(name) is None
    assert srv.store.get_paused() is None


@pytest.mark.parametrize("stage", ["offered", "copying", "draining", "sealed"])
def test_ho167_a_restarted_coordinator_keeps_its_state_and_pause(srv, stage):
    if stage == "offered":
        srv.offer("build-02")
    elif stage == "copying":
        srv.to_copying()
    elif stage == "draining":
        hold_draining(srv)
    else:
        srv.to_sealed()
    before = (srv.state(), srv.store.get_paused())
    again = App(srv.cfg, srv.store, now_fn=srv.clock, mono_fn=srv.clock.mono, pair_key=srv.pair_key)
    again.handover_recover()
    assert (srv.state(), srv.store.get_paused()) == before


def test_ho71_a_person_who_removes_the_marker_gets_the_coordinator_back(srv):
    hid, _ = retire(srv)
    (srv.cfg.data_dir / "handed-over.json").unlink()
    assert pre_serve(srv.cfg, lambda: srv.pair_key, lambda m: None).retired is None
    startup_check(srv.store, srv.cfg, lambda m: None)
    assert srv.row() is None and srv.store.get_paused() is None
    status, _ = srv.submit()
    assert status == 201
    assert srv.store.handover_last()["outcome"] == "undone"


def write_config(tmp_path, srv: HandoverServer):
    path = tmp_path / "token-cfg.toml"
    path.write_text(f'[server]\ndata_dir = "{srv.cfg.data_dir}"\n')
    return path


def test_ho60_rcm_token_refuses_while_a_handover_drains(srv, tmp_path):
    hold_draining(srv)
    cfg = write_config(tmp_path, srv)
    before = len(srv.store.list_tokens())
    assert cli.main(["token", "--config", str(cfg), "add", "x"]) == 2
    assert cli.main(["token", "--config", str(cfg), "revoke", "alice-laptop"]) == 2
    assert len(srv.store.list_tokens()) == before
    assert token_refusal(srv.cfg.data_dir, srv.store)


# ── 은퇴 모드 ────────────────────────────────────────────────────────────────


def start_serve(cfg: ServerConfig):
    """`serve(cfg)` 를 스레드에서 돌린다 — `(스레드, 포트, 멈춤, 결과)`."""
    ready = threading.Event()
    stop = threading.Event()
    box: dict[str, Any] = {}

    def on_ready(port: int) -> None:
        box["port"] = port
        ready.set()

    def run() -> None:
        try:
            box["rc"] = serve(cfg, ready=on_ready, stop=stop)
        except BaseException as e:  # noqa: BLE001
            box["error"] = e
        ready.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert ready.wait(30), box
    return t, box, stop


def call(port: int, method: str, path: str, body: Any = None, token: str | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    hdrs = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs = {"Content-Type": "application/json", "Content-Length": str(len(data))}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    conn.request(method, path, body=data, headers=hdrs)
    resp = conn.getresponse()
    payload = resp.read()
    conn.close()
    return resp.status, payload


def retired_a(srv: HandoverServer):
    """⑥ 까지 끝낸 옛 메인의 data_dir — 서버를 내리고 은퇴 모드로 다시 띄울 준비."""
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid)
    srv.httpd.shutdown()
    srv.httpd.server_close()
    return hid


def test_ho1_ho149_ho150_ho183_a_restarted_retired_coordinator_serves_the_retired_mode(srv):
    hid = retired_a(srv)
    jobs = srv.jobs_count()
    t, box, stop = start_serve(srv.cfg)
    try:
        port = box["port"]
        status, body = call(port, "POST", "/jobs", {"preset": "ok"}, token=srv.tokens["alice"])
        assert status == 503 and json.loads(body)["code"] == "handed_over"
        status, page = call(port, "GET", "/")
        assert status == 200 and TO_URL.encode() in page  # HO149
        good = srv.confirm_body(hid)
        status, body = call(port, "POST", "/worker/handover/confirm", good)  # HO150
        assert status == 200
        proof = json.loads(body)["retired_proof"]
        assert hashlib.sha256(bytes.fromhex(proof)).hexdigest() == stored_hash(srv, hid)
        bad = srv.confirm_body(hid, proof="0" * 64)  # HO183
        status, body = call(port, "POST", "/worker/handover/confirm", bad)
        assert status == 403 and b"retired_proof" not in body
    finally:
        stop.set()
        t.join(20)
    assert box.get("rc") == 0
    assert srv.jobs_count() == jobs


def test_ho151_the_retired_mode_ends_with_zero_when_the_worker_config_is_gone(srv):
    hid = retired_a(srv)
    conf = srv.cfg.data_dir.with_name(srv.cfg.data_dir.name + "-config") / "worker.toml"
    conf.unlink()
    marker = read_marker(srv.cfg.data_dir)
    assert marker["id"] == hid
    waits: list[float] = []

    def wait(seconds: float) -> bool:
        waits.append(seconds)
        return len(waits) >= 3  # 고쳐지지 않은 서버가 무한히 돌지 않게 — 시계는 손으로 민다

    assert serve_retired(srv.cfg, marker, wait_fn=wait) == 0
    assert waits == []  # 첫 점검에서 곧바로 끝났다 — 한 번도 기다리지 않았다


def bare_config(tmp_path, name: str = "x") -> ServerConfig:
    cfg = ServerConfig()
    cfg.server.data_dir = str(tmp_path / name / "data")
    cfg.server.port = 0
    cfg.server.admission = "always"
    cfg.presets = tuple(parse_preset(p) for p in PRESETS)
    cfg.data_dir.mkdir(parents=True)
    return cfg


def test_ho185_a_marker_with_became_sub_and_no_worker_config_exits_zero_without_a_database(
    tmp_path,
):
    cfg = bare_config(tmp_path)
    marker = cfg.data_dir / "handed-over.json"
    marker.write_text(
        json.dumps({"v": 1, "kind": "handover", "id": "x1", "to_url": TO_URL, "became_sub_at": "t"})
    )
    stop = threading.Event()
    # 메인으로 떠 버리면(고쳐지지 않은 서버) 뜨자마자 멈춘다 — 시험이 멈추지 않는 일이 없게
    rc = serve(cfg, ready=lambda port: stop.set(), stop=stop)
    assert rc == 0 and not stop.is_set()
    assert not (cfg.data_dir / "rcm.sqlite3").exists()
    assert not list(cfg.data_dir.glob("handed-over.json.stale-*"))


def test_ho180_a_stale_marker_is_set_aside_and_the_server_starts_as_the_coordinator(tmp_path):
    cfg = bare_config(tmp_path)
    store = Store(cfg.data_dir / "rcm.sqlite3")
    secret = store.add_token("alice-laptop", admin=False, now=server_mod._utcnow())
    store.close()
    (cfg.data_dir / "handed-over.json").write_text(
        json.dumps({"v": 1, "kind": "handover", "id": "x2", "to_url": TO_URL})
    )
    t, box, stop = start_serve(cfg)
    try:
        status, body = call(
            box["port"],
            "POST",
            "/jobs",
            {
                "preset": "ok",
                "inputs": {},
                "source": {
                    "mode": "tree",
                    "repo": "org/app",
                    "base_sha": "abc123f",
                    "dirty": True,
                    "tree_hash": TREE_HASH,
                    "bytes": 10,
                },
                "requester_label": "a@h",
                "join": False,
            },
            token=secret,
        )
        assert status == 201, body
    finally:
        stop.set()
        t.join(20)
    assert (cfg.data_dir / "handed-over.json.stale-x2").exists()
    assert not (cfg.data_dir / "handed-over.json").exists()


# ── 대기 B ───────────────────────────────────────────────────────────────────


class FakeResponder:
    def __init__(self) -> None:
        self.started = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        pass


@pytest.fixture
def responders(monkeypatch):
    made: list[FakeResponder] = []

    def make(self, name, host):
        r = FakeResponder()
        made.append(r)
        return r

    monkeypatch.setattr(server_mod, "advertise_enabled", lambda s: True)
    monkeypatch.setattr(App, "_make_responder", make)
    return made


def b_of(tmp_path, srv, hid, **kw) -> BServer:
    return BServer(tmp_path, srv, hid, **kw)


def b_submit(b: BServer):
    body = {
        "preset": "ok",
        "inputs": {},
        "source": {
            "mode": "tree",
            "repo": "org/app",
            "base_sha": "abc123f",
            "dirty": True,
            "tree_hash": TREE_HASH,
            "bytes": 10,
        },
        "requester_label": "a@h",
        "join": False,
    }
    return b.req("POST", "/jobs", token="alice", json_body=body)


def test_ho51_ho52_ho168_a_pending_coordinator_takes_no_job_and_does_not_advertise(
    srv, tmp_path, responders
):
    hid = srv.to_sealed()
    srv.serve_db("build-02", hid)
    b = b_of(tmp_path, srv, hid, start=True)
    try:
        status, body = b_submit(b)
        assert status == 409 and body["code"] == "handing_over"
        assert b.store.handover_row()["state"] == ch.PENDING
        assert not any(r.started for r in responders)
        assert b.app.handover_summary()["state"] == ch.PENDING
    finally:
        b.close()


def test_ho168_a_restarted_pending_b_without_live_stays_pending(srv, tmp_path, responders):
    # S-2 — 행이 이미 `pending` 인 B 를 `live: false` 로 다시 켠다. 증명 없이 live 가 되면 안 된다
    hid = srv.to_sealed()
    srv.serve_db("build-02", hid)
    b = b_of(tmp_path, srv, hid, row_state=ch.PENDING, start=True)
    try:
        assert b.infile_path().exists()
        assert b.store.handover_row()["state"] == ch.PENDING
        status, body = b_submit(b)
        assert status == 409 and body["code"] == "handing_over"
        assert not any(r.started for r in responders)
    finally:
        b.close()


def test_ho53_ho110_the_retired_proof_decides_when_b_goes_live(srv, tmp_path, monkeypatch):
    removed: list[str] = []
    monkeypatch.setattr(install, "remove_service", lambda label, **kw: removed.append(label))
    hid = srv.sealed_and_served()
    b = b_of(tmp_path, srv, hid, start=True)
    try:
        doc = json.loads(b.infile_path().read_text())
        b.infile_path().write_text(json.dumps({**doc, "retired_proof": "0" * 64}))
        b.app.tick_pending()
        assert b.store.handover_row()["state"] == ch.PENDING  # HO53
        secret = (srv.cfg.data_dir / "handover" / hid / "retire.secret").read_bytes()
        b.infile_path().write_text(json.dumps({**doc, "retired_proof": secret.hex()}))
        b.app.tick_pending()
        assert b.store.handover_row() is None  # HO110
        assert b_submit(b)[0] == 201
        assert removed == ["test.rcm.b-worker"]  # HO117
        assert not b.infile_path().exists()
        assert b.store.handover_done()["id"] == hid
    finally:
        b.close()


def test_ho103_the_old_coordinators_worker_token_makes_b_live(srv, tmp_path, monkeypatch):
    monkeypatch.setattr(install, "remove_service", lambda label, **kw: None)
    hid = srv.sealed_and_served()
    sealed = json.loads((srv.cfg.data_dir / "handover" / hid / "self-worker.json").read_text())
    b = b_of(tmp_path, srv, hid, start=True)
    try:
        status, _ = b.req("POST", "/worker/register", token=sealed["token"], json_body={})
        assert status == 503  # 이 요청은 받지 않는다 — 그러나 B 는 live 가 된다
        assert b.store.handover_row() is None
    finally:
        b.close()


def test_ho147_a_restart_with_live_true_finishes_going_live(srv, tmp_path, monkeypatch):
    monkeypatch.setattr(install, "remove_service", lambda label, **kw: None)
    hid = srv.sealed_and_served()
    b = b_of(tmp_path, srv, hid, live=True, row_state=ch.PENDING, start=True)
    try:
        assert b.store.handover_row() is None
        assert b_submit(b)[0] == 201
    finally:
        b.close()


def test_ho148_a_restart_with_live_true_and_no_row_removes_the_old_worker_service(
    srv, tmp_path, monkeypatch
):
    removed: list[str] = []
    monkeypatch.setattr(install, "remove_service", lambda label, **kw: removed.append(label))
    hid = srv.sealed_and_served()
    b = b_of(tmp_path, srv, hid, live=True, row_state=None, start=True)
    try:
        assert removed == ["test.rcm.b-worker"]
        assert not b.infile_path().exists()
    finally:
        b.close()


@pytest.mark.parametrize("length", ["abc", "-1"])
def test_review1_low4_a_bad_content_length_in_the_retired_mode_gets_400(srv, length):
    retired_a(srv)
    t, box, stop = start_serve(srv.cfg)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", box["port"], timeout=15)
        conn.putrequest("POST", "/jobs")
        conn.putheader("Content-Length", length)
        conn.endheaders()
        try:
            resp = conn.getresponse()
        except http.client.HTTPException as e:
            pytest.fail(f"the retired mode gave no answer: {e!r}")
        assert resp.status == 400
        resp.read()
        conn.close()
        status, _ = call(box["port"], "GET", "/")  # 서버는 그대로 산다
        assert status == 200
    finally:
        stop.set()
        t.join(20)
