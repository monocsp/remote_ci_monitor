"""M13 PR8 — M13 이 모두 들어간 빌드의 얼린 계약(RP165, docs/M13-workplan.md §4.13 · F26).

M13 은 서버와 기기가 주고받는 것에 새 것을 더하지 않는다. DB 판은 27, `/api/status` 의
`schema_version` 은 1, 워커 프로토콜은 Python 워커와 Rust 워커가 모두 2 다. 짝지은 Rust 서브가
새 열이나 새 라우트에 기대면 이 값들이 움직이므로 한곳에서 함께 본다.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from remote_ci_monitor import SCHEMA_VERSION, remote_worker, remote_workers
from remote_ci_monitor.store import DB_VERSION
from test_server import Server

ROOT = Path(__file__).resolve().parent.parent


def test_rp165_the_contract_numbers_are_the_ones_m13_froze(tmp_path):
    """# RP165: DB 판 28(M19 가 27 에서 올렸다) · `/api/status` 의 schema_version 1 · 워커
    프로토콜 2."""
    assert DB_VERSION == 28
    assert SCHEMA_VERSION == 1
    assert remote_worker.WORKER_PROTOCOL == 2
    assert remote_workers.WORKER_PROTOCOL == 2
    srv = Server(tmp_path, workers=False)
    try:
        status, doc = srv.req("GET", "/api/status", token="alice")
        assert status == 200 and doc["schema_version"] == 1
        assert srv.store._conn().execute("PRAGMA user_version").fetchone()[0] == 28
    finally:
        srv.close()


def test_rp165_the_rust_worker_says_the_same_protocol_number():
    """# RP165: 두 구현의 프로토콜 숫자가 같다 — Rust 쪽이 hello 에 싣는 값을 소스에서 읽는다."""
    source = (ROOT / "rust" / "rcmw" / "src" / "client.rs").read_text()
    sent = re.findall(r'\("worker_protocol",\s*Value::Int\((\d+)\)\)', source)
    assert sent == ["2"], sent


# ── 실기 대본 `scripts/acceptance/m13_live.sh` 의 안전 검사(서버를 띄우지 않는다) ──────────────

LIVE = ROOT / "scripts" / "acceptance" / "m13_live.sh"


def _live(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    full = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], **env}
    return subprocess.run(
        ["bash", str(LIVE), *args],
        capture_output=True,
        text=True,
        timeout=20,
        env=full,
        check=False,
    )


def test_the_live_script_lists_every_row_it_judges():
    done = _live("--list")
    assert done.returncode == 0, done.stderr
    ids = [line.split("|")[0] for line in done.stdout.splitlines()]
    assert ids == ["RP163", "RP164", "RP165", "RP160", "RP158", "H2", "CLEANUP"], ids


def test_the_live_script_refuses_the_production_port_and_ports_outside_the_test_range():
    for port in ("8787", "8788", "8000", "99999", "abc"):
        done = _live(M13_PORT=port)
        assert done.returncode == 2, (port, done.stderr)
        assert "is not a test port" in done.stderr, done.stderr


def test_the_live_script_never_removes_a_folder_or_touches_the_service_manager():
    body = LIVE.read_text(encoding="utf-8")
    code = "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("#"))
    for word in ("rm -r", "launchctl", "systemctl", "sudo"):
        assert word not in code, word
