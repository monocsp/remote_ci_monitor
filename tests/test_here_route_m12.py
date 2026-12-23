"""M12 PR2 — `GET /api/here` 와 `core/computer.py`(docs/m12-workplan.md §4.1.1 · §4.1.3).

서버는 in-process HTTP(`test_worker_api.WorkerServer`)다. 요청 주소를 바꿔야 하는 시험은 서버가
받아들인 소켓의 상대 주소를 바꿔 끼운다(`peer`) — 실제 소켓은 늘 루프백이라 주소 길을 탈 수 없기
때문이다(명세 §7.1 머리말). 주소는 문서용 대역(RFC 5737)만 쓴다. 호스트 열쇠는 서버의 두 함수
(`host_of` · `local_host_key`)를 고정해 시험이 정한다 — 이 파일의 주제는 능력 보고가 아니다.
"""

from __future__ import annotations

import json
import re
import socket
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from remote_ci_monitor.client import Client
from remote_ci_monitor.core import computer as cc
from remote_ci_monitor.core.pairing import clean_pair_label
from test_worker_api import T0, WorkerServer

LOCAL_LABEL = clean_pair_label(socket.gethostname().split(".")[0][:64])
LOCAL_KEY = "hk-main"
OWN_IP = "192.0.2.10"
A_IP, B_IP, PHONE_IP = "192.0.2.21", "192.0.2.31", "192.0.2.50"
HOSTS = {
    "build-01": "hk-a",
    "linux-01": "hk-b",
    "main-01-w": LOCAL_KEY,
    "mac-a": "hk-1",
    "mac-b": "hk-2",
}
NULL_ANSWER = {"computer": None, "how": None, "guess": False}


def make(tmp_path, **kw: Any) -> WorkerServer:
    srv = WorkerServer(tmp_path, **kw)
    for name in HOSTS:
        srv.worker_token(name)
    srv.app.host_of = lambda w, report=None: HOSTS.get(w)  # type: ignore[method-assign]
    srv.app.local_host_key = lambda: LOCAL_KEY  # type: ignore[method-assign]
    srv.app.pair_ips_fn = lambda: [OWN_IP]
    return srv


@contextmanager
def peer(srv: WorkerServer, addr: str):
    """서버가 받는 연결의 상대 주소를 `addr` 로 보이게 한다."""
    orig = srv.httpd.get_request

    def get_request():
        sock, got = orig()
        return sock, (addr, got[1], *got[2:])

    srv.httpd.get_request = get_request  # type: ignore[method-assign]
    try:
        yield
    finally:
        del srv.httpd.get_request


def paired(srv: WorkerServer, name: str, host: str, kind: str = "client") -> str:
    """짝지은 토큰 하나(kind · paired_host)."""
    if name not in srv.tokens:  # `make` 가 이미 만든 워커 토큰이면 짝지은 호스트만 단다
        srv.tokens[name] = srv.store.add_token(name, now=T0, kind=kind)
    srv.store._conn().execute("UPDATE tokens SET paired_host=? WHERE name=?", (host, name))
    if kind == "worker":
        srv.worker_names.add(name)
    return srv.tokens[name]


def beat(srv: WorkerServer, worker: str, addr: str) -> None:
    """그 워커가 `addr` 에서 등록하고 heartbeat 한 번을 보낸다."""
    with peer(srv, addr):
        srv.registered(worker)
        status, body = srv.heartbeat(worker, jobs=[])
        assert status == 200, body


def here(srv: WorkerServer, token: str | None = None, addr: str | None = None):
    if addr is None:
        return srv.req("GET", "/api/here", token=token)
    with peer(srv, addr):
        return srv.req("GET", "/api/here", token=token)


def info(kind: str, name: str, paired_host: str | None, revoked: bool = False) -> Any:
    return SimpleNamespace(
        kind=kind, name=name, paired_host=paired_host, revoked_at=T0 if revoked else None
    )


def test_wb31_a_a_client_token_finds_the_computer_of_its_worker_token(tmp_path):
    srv = make(tmp_path)
    try:
        paired(srv, "build-01-client", "build-01")
        paired(srv, "build-01", "build-01", kind="worker")
        beat(srv, "build-01", A_IP)
        status, body = here(srv, "build-01-client", A_IP)
        assert status == 200, body
        assert body == {
            "computer": {"label": "build-01", "local": False, "workers": ["build-01"]},
            "how": "token",
            "guess": False,
        }
    finally:
        srv.close()


def test_wb31_b_an_admin_token_is_never_this_computer_even_with_a_paired_host():
    # 메인이 브라우저에 주는 `<host>-web` 관리자 토큰은 paired_host 를 가진다(F88). 그래도 None 이다
    admin = info("admin", "main-01-web", "main-01")
    mine = info("worker", "main-01-w", "main-01")
    got = cc.computer_of(admin, [admin, mine], {"main-01-w": LOCAL_KEY}, "main-01", LOCAL_KEY)
    assert got is None


def test_wb31_b_the_route_answers_null_for_an_admin_token(tmp_path):
    srv = make(tmp_path)
    try:
        paired(srv, "main-01-web", LOCAL_LABEL, kind="admin")
        status, body = here(srv, "main-01-web", PHONE_IP)
        assert status == 200, body
        assert body == NULL_ANSWER
    finally:
        srv.close()


def test_wb32_two_computers_with_one_host_name_are_not_guessed(tmp_path):
    srv = make(tmp_path)
    try:
        paired(srv, "mac-client", "mac")
        paired(srv, "mac-a", "mac", kind="worker")
        paired(srv, "mac-b", "mac", kind="worker")
        srv.registered("mac-a")
        srv.registered("mac-b")
        status, body = here(srv, "mac-client", PHONE_IP)
        assert status == 200, body
        assert body == NULL_ANSWER
    finally:
        srv.close()


def test_wb32_a_worker_token_of_an_unknown_host_is_not_merged_into_a_known_computer(tmp_path):
    # 호스트 이름은 기기가 보낸 값이다 — 아직 등록하지 않은 같은 이름의 워커 토큰이
    # 한 컴퓨터의 답을 바꾸면 안 된다
    srv = make(tmp_path)
    try:
        paired(srv, "mac-client", "mac")
        paired(srv, "mac-a", "mac", kind="worker")
        paired(srv, "mac-x", "mac", kind="worker")  # 등록하지 않았다: 호스트 열쇠를 모른다
        srv.registered("mac-a")
        status, body = here(srv, "mac-client", PHONE_IP)
        assert status == 200, body
        assert body == NULL_ANSWER
    finally:
        srv.close()


def test_wb33_a_failure_building_the_answer_is_a_null_answer_and_whoami_still_works(tmp_path):
    srv = make(tmp_path)
    try:
        srv.store.list_tokens = lambda: (_ for _ in ()).throw(RuntimeError("db is gone"))  # type: ignore[method-assign]
        status, body = here(srv, "alice")
        assert status == 200, body
        assert body == NULL_ANSWER
        status, me = srv.req("GET", "/api/whoami", token="alice")
        # M19 — `release` 는 `list_tokens` 없이 계산한다
        alice = {"name": "alice-laptop", "admin": False, "kind": "client", "release": []}
        assert (status, me) == (200, alice)
    finally:
        srv.close()


def test_wb34_a_token_paired_on_the_main_computer_is_local(tmp_path):
    srv = make(tmp_path)
    try:
        paired(srv, "main-client", LOCAL_LABEL)
        status, body = here(srv, "main-client")
        assert status == 200, body
        assert body["how"] == "token", body
        assert body["computer"]["local"] is True, body
    finally:
        srv.close()


def test_wb49_computer_by_addr_follows_the_heard_address_and_refuses_what_is_ambiguous():
    heard = {
        "build-01": A_IP,
        "linux-01": B_IP,
        "nat-02": "192.0.2.40",
        "nat-03": "192.0.2.40",
        "old-01": "192.0.2.60",
    }
    hosts = {"build-01": "A", "linux-01": "B", "nat-02": "C", "nat-03": "D", "old-01": "E"}
    alive = {"build-01", "linux-01", "nat-02", "nat-03"}  # old-01 은 끊겼다

    def by(addr: str) -> Any:
        return cc.computer_by_addr(addr, heard, [OWN_IP], hosts, LOCAL_KEY, "main-01", alive)

    build = {"label": "build-01", "local": False, "workers": ["build-01"]}
    assert by(A_IP) == build  # (a)
    assert by("::ffff:" + A_IP) == build  # (b) IPv4 를 담은 IPv6
    assert by("192.0.2.40") is None  # (c) 한 주소에 컴퓨터 둘
    assert by("127.0.0.1") is None and by("::1") is None  # (d) 루프백
    mine = by(OWN_IP)  # (e)
    assert mine is not None and mine["local"] is True and mine["label"] == "main-01"
    assert by("192.0.2.60") is None  # (f) 끊긴 워커
    assert by(PHONE_IP) is None  # (g)
    assert by("not-an-ip") is None  # (h)


def test_wb49_the_route_answers_from_the_heartbeat_address_and_refills_after_a_restart(tmp_path):
    srv = make(tmp_path)
    try:
        beat(srv, "build-01", A_IP)
        status, body = here(srv, None, A_IP)
        assert status == 200, body
        assert body == {
            "computer": {"label": "build-01", "local": False, "workers": ["build-01"]},
            "how": "address",
            "guess": True,
        }
        # (i) 적을 때 IPv4 를 담은 IPv6 도 같은 꼴로 — 쓰는 쪽과 읽는 쪽이 둘 다 바뀐다
        beat(srv, "linux-01", "::ffff:" + B_IP)
        status, body = here(srv, None, B_IP)
        assert body["computer"] == {"label": "linux-01", "local": False, "workers": ["linux-01"]}
        # 서버 재시작 — 주소 기억이 비면 답이 없고, heartbeat 한 번이 지나면 다시 맞는다
        srv.app._heard_addrs.clear()
        assert here(srv, None, A_IP)[1] == NULL_ANSWER
        with peer(srv, A_IP):
            assert srv.heartbeat("build-01", jobs=[])[0] == 200
        assert here(srv, None, A_IP)[1]["computer"]["workers"] == ["build-01"]
    finally:
        srv.close()


def test_wb57_a_token_answer_the_address_does_not_confirm_is_a_guess(tmp_path):
    srv = make(tmp_path)
    try:
        paired(srv, "build-01-client", "build-01")
        paired(srv, "build-01", "build-01", kind="worker")
        beat(srv, "build-01", A_IP)
        beat(srv, "linux-01", B_IP)
        seen = {}
        for label, addr in (("a", A_IP), ("b", PHONE_IP), ("c", B_IP)):
            status, body = here(srv, "build-01-client", addr)
            assert status == 200, body
            assert body["how"] == "token" and body["computer"]["workers"] == ["build-01"], body
            seen[label] = body["guess"]
        # (a) 같은 컴퓨터를 가리킨다 · (b) 어느 워커와도 맞지 않는다(휴대폰)
        # (c) 다른 컴퓨터를 가리킨다
        assert seen == {"a": False, "b": True, "c": True}
    finally:
        srv.close()


BASIC_PATHS = ("/api/status", "/api/whoami", "/api/here")


def test_wb15_the_answers_carry_no_secrets_or_addresses(tmp_path):
    srv = make(tmp_path)
    try:
        paired(srv, "build-01-client", "build-01")
        paired(srv, "build-01", "build-01", kind="worker")
        paired(srv, "other-client", "secret-host")
        beat(srv, "build-01", A_IP)
        secrets_ = [t for t in srv.tokens.values()]
        for who in (None, "alice", "build-01-client", "build-01", "admin"):
            for path in BASIC_PATHS:
                if path == "/api/whoami" and who is None:
                    continue  # whoami 는 토큰이 꼭 필요하다
                with peer(srv, A_IP):
                    status, headers, payload = srv.req("GET", path, token=who, raw=True)
                assert status == 200, (who, path, status, payload)
                text = payload.decode()
                for secret in secrets_:
                    assert secret not in text, (who, path)
                assert not re.search(r"\b[0-9a-f]{64}\b", text), (who, path)
                for word in ("pair_id", "paired_addr", "192.0.2.", "127.0.0.1"):
                    assert word not in text, (who, path, word)
                if path == "/api/here":
                    assert "secret-host" not in text and "other-client" not in text, (who, text)
                    assert headers.get("Cache-Control") == "no-store", headers
    finally:
        srv.close()


def test_wb15_read_auth_basic_closes_all_three_to_anonymous(tmp_path):
    srv = make(tmp_path, read_auth="basic")
    try:
        for path in BASIC_PATHS:
            status, _, _ = srv.req("GET", path, raw=True)
            assert status == 401, (path, status)
        assert srv.req("GET", "/api/here", token="alice")[0] == 200
    finally:
        srv.close()


def test_wb30_the_old_documents_and_their_consumers_are_unchanged(tmp_path, monkeypatch, capsys):
    srv = make(tmp_path)
    try:
        # 소비자: `rcm top --json` 이 읽는 문서는 스키마 1 그대로다(진짜 서버 → 진짜 CLI)
        from remote_ci_monitor.cli import main

        (tmp_path / "home").mkdir()
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{srv.port}")
        monkeypatch.setenv("RCM_TOKEN", srv.tokens["alice"])
        assert main(["top", "--json"]) == 0
        top = json.loads(capsys.readouterr().out)
        assert top["schema_version"] == 1 and "here" not in top and "computer" not in top
        status, me = srv.req("GET", "/api/whoami", token="alice")
        assert status == 200
        assert set(me) == {"name", "admin", "kind", "release"}, me  # M19 가 `release` 를 더했다
        client = Client(f"http://127.0.0.1:{srv.port}", srv.tokens["alice"])
        alice = {"name": "alice-laptop", "admin": False, "kind": "client", "release": []}
        assert client.whoami() == alice
        status, doc = srv.req("GET", "/api/status", token="alice")
        assert status == 200 and doc["schema_version"] == 1
        assert {"schema_version", "generated_at", "server", "presets", "pools"} <= set(doc)
        assert "computer" not in doc and "here" not in doc
        # M19 가 27 에서 올렸다
        assert srv.store._conn().execute("PRAGMA user_version").fetchone()[0] == 28
        # 새 라우트는 읽기만 받는다
        assert srv.req("POST", "/api/here", token="alice", json_body={})[0] == 405
        assert json.dumps(srv.req("GET", "/api/here", token="alice")[1])
    finally:
        srv.close()


@pytest.mark.parametrize("bad", ["", "not-an-ip", None])
def test_wb49_h_an_unreadable_address_is_no_answer(bad):
    assert cc.computer_by_addr(bad, {"w": A_IP}, [OWN_IP], {"w": "A"}, LOCAL_KEY, "m") is None


# ── 웹 단위 시험을 시나리오 추적에 잇는다 ─────────────────────────────────────────
#
# `tools/scenario_trace.py` 는 pytest 가 모으는 파이썬 시험만 센다. `tests/web/computer.test.js` 가
# 증명하는 행은 여기 한 줄씩 있고, node 가 그 행의 시험을 통과시켰는지를 본다.


@pytest.fixture(scope="module")
def node_rows():
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed — the web half runs in tests/web (node --test)")
    root = Path(__file__).resolve().parent
    out = subprocess.run(
        [node, "--test", "--test-reporter=tap", str(root / "web" / "computer.test.js")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    rows = {}
    for line in out.stdout.splitlines():
        m = re.match(r"^(not ok|ok) \d+ - (.*)$", line)
        if m:
            rows[m.group(2)] = m.group(1) == "ok"
    assert rows, out.stdout + out.stderr
    return rows


def node_row(rows: dict[str, bool], tag: str) -> None:
    hits = {n: ok for n, ok in rows.items() if re.search(rf"\b{tag}\b", n)}
    assert hits, f"no node test carries {tag}: {sorted(rows)}"
    assert all(hits.values()), f"node test failed for {tag}: {hits}"


def test_wb1_the_host_column_follows_a_remote_computer_node_row(node_rows):
    node_row(node_rows, "WB1")


def test_wb2_the_host_column_follows_the_local_computer_node_row(node_rows):
    node_row(node_rows, "WB2")


def test_wb3_an_unknown_computer_shows_the_server_with_its_owner_node_row(node_rows):
    node_row(node_rows, "WB3")


def test_wb4_the_order_of_the_ways_to_know_the_computer_node_row(node_rows):
    node_row(node_rows, "WB4")


def test_wb5_a_computer_without_a_sample_never_shows_the_main_numbers_node_row(node_rows):
    node_row(node_rows, "WB5")


def test_wb6_an_unreadable_host_list_is_unavailable_node_row(node_rows):
    node_row(node_rows, "WB6")


def test_wb10_a_worker_on_the_main_computer_is_one_computer_node_row(node_rows):
    node_row(node_rows, "WB10")


def test_wb11_the_pressure_memory_is_keyed_by_source_and_name_node_row(node_rows):
    node_row(node_rows, "WB11")


def test_wb13_only_other_computers_trouble_is_not_all_clear_node_row(node_rows):
    node_row(node_rows, "WB13")


def test_wb14_my_jobs_are_a_union_counted_once_node_row(node_rows):
    node_row(node_rows, "WB14")


def test_wb36_a_missing_picked_computer_falls_back_node_row(node_rows):
    node_row(node_rows, "WB36")


def test_wb37_no_token_keeps_this_computers_jobs_and_a_tail_node_row(node_rows):
    node_row(node_rows, "WB37")


def test_wb42_the_host_label_keeps_its_owner_node_row(node_rows):
    node_row(node_rows, "WB42")


def test_wb44_an_unreadable_queue_is_unknown_node_row(node_rows):
    node_row(node_rows, "WB44")


def test_wb47_a_token_answer_for_a_missing_worker_is_no_answer_node_row(node_rows):
    node_row(node_rows, "WB47")


def test_wb50_an_address_guess_is_marked_and_picking_removes_it_node_row(node_rows):
    node_row(node_rows, "WB50")


def test_wb53_a_picked_main_follows_its_name_node_row(node_rows):
    node_row(node_rows, "WB53")


def test_wb54_not_asked_and_no_answer_are_different_node_row(node_rows):
    node_row(node_rows, "WB54")


def test_wb55_a_long_owner_name_is_shortened_node_row(node_rows):
    node_row(node_rows, "WB55")


def test_wb56_the_hash_value_is_returned_as_written_node_row(node_rows):
    node_row(node_rows, "WB56")


def test_wb57_the_token_guess_follows_the_server_node_row(node_rows):
    node_row(node_rows, "WB57")


def test_wb58_the_answer_is_asked_again_when_the_workers_change_node_row(node_rows):
    node_row(node_rows, "WB58")


def test_wb59_a_computer_that_runs_no_jobs_keeps_todays_summary_node_row(node_rows):
    node_row(node_rows, "WB59")


def test_wb60_the_wait_for_the_first_answer_has_a_deadline_node_row(node_rows):
    node_row(node_rows, "WB60")
