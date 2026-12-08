"""M13 PR8 — M13 이 모두 들어간 빌드의 얼린 계약(RP165, docs/M13-workplan.md §4.13 · F26).

M13 은 서버와 기기가 주고받는 것에 새 것을 더하지 않는다. DB 판은 27, `/api/status` 의
`schema_version` 은 1, 워커 프로토콜은 Python 워커와 Rust 워커가 모두 2 다. 짝지은 Rust 서브가
새 열이나 새 라우트에 기대면 이 값들이 움직이므로 한곳에서 함께 본다.
"""

from __future__ import annotations

import re
from pathlib import Path

from remote_ci_monitor import SCHEMA_VERSION, remote_worker, remote_workers
from remote_ci_monitor.store import DB_VERSION
from test_server import Server

ROOT = Path(__file__).resolve().parent.parent


def test_rp165_the_contract_numbers_are_the_ones_m13_froze(tmp_path):
    """# RP165: DB 판 27 · `/api/status` 의 schema_version 1 · 워커 프로토콜 2."""
    assert DB_VERSION == 27
    assert SCHEMA_VERSION == 1
    assert remote_worker.WORKER_PROTOCOL == 2
    assert remote_workers.WORKER_PROTOCOL == 2
    srv = Server(tmp_path, workers=False)
    try:
        status, doc = srv.req("GET", "/api/status", token="alice")
        assert status == 200 and doc["schema_version"] == 1
        assert srv.store._conn().execute("PRAGMA user_version").fetchone()[0] == 27
    finally:
        srv.close()


def test_rp165_the_rust_worker_says_the_same_protocol_number():
    """# RP165: 두 구현의 프로토콜 숫자가 같다 — Rust 쪽이 hello 에 싣는 값을 소스에서 읽는다."""
    source = (ROOT / "rust" / "rcmw" / "src" / "client.rs").read_text()
    sent = re.findall(r'\("worker_protocol",\s*Value::Int\((\d+)\)\)', source)
    assert sent == ["2"], sent
