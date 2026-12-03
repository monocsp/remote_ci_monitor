"""작업 없는 풀의 한 줄(M5z PR2, 명세 docs/m5z-workplan.md §4.9 · 결정 513).

두 가지를 본다. `/api/status` 의 새 키 `pools[].presets_count` 와, **진짜 서버가 준 문서**를 웹의
순수 함수 `emptyPoolsHtml`(`web/app.js`)에 넣었을 때 나오는 줄이다. 손으로 만든 문서로 문구를 잠그는
쪽은 tests/web/empty_pool.test.js 이고 화면에 놓이는 자리는 tests/test_web_browser_empty_pool.py 다.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import __version__
from remote_ci_monitor.config import parse_preset
from remote_ci_monitor.core.admission import Hold
from remote_ci_monitor.core.model import SUCCEEDED
from test_server import PRESETS, Server, sh
from test_server_m5n import M5nServer
from test_status_schema import POOL_KEYS

ROOT = Path(__file__).resolve().parent.parent
APP_JS = ROOT / "src" / "remote_ci_monitor" / "web" / "app.js"
NO_PRESETS = "이 풀로 갈 프리셋이 없습니다"

#: linux 로 갈 수 있는 것은 `lin` · `anywhere` 둘이다. `here` 는 `local_only` 라서 어느 원격 머신도
#: 받지 못하고, 나머지(PRESETS)는 기본 풀에만 간다.
LINUX_PRESETS = [
    *PRESETS,
    sh("lin", "echo linux", pool="linux"),
    sh("anywhere", "echo any", placement="any-capable"),
    sh("here", "echo here", placement="any-capable", local_only=True),
]

#: M5z 전의 `pools[]` 키. 이 목록은 고치지 않는다 — M5z 가 더한 키가 하나뿐임을 여기에 견준다.
POOL_KEYS_BEFORE = {
    "name",
    "lanes",
    "queue",
    "queue_error",
    "queue_error_code",
    "scheduled",
    "scheduled_error",
    "scheduled_error_code",
    "recent",
    "recent_count",
    "recent_error",
    "recent_error_code",
    "medians",
    "medians_error",
    "medians_error_code",
    "hosts",
    "hosts_error",
    "hosts_error_code",
}


def register(srv: Server, name: str, *, pool: str = "linux", lanes: int = 1) -> None:
    """워커 프로토콜 2 로 등록한다 — 진짜 워커가 보내는 본문의 뼈대."""
    srv.tokens[name] = srv.store.add_token(name, now=datetime.now(UTC), kind="worker")
    body = {
        "pool": pool,
        "lanes": lanes,
        "host_name": f"{name}.local",
        "version": __version__,
        # 세션 id 는 워커마다 다르다 — 남의 세션이면 403 이다
        "worker_session_id": hashlib.sha256(name.encode()).hexdigest()[:32],
    }
    status, got = srv.req("POST", "/worker/register", token=name, json_body=body)
    assert status == 200, got


def status_doc(srv: Server) -> dict[str, Any]:
    status, body = srv.req("GET", "/api/status")
    assert status == 200, body
    return body


def linux_pool(doc: dict[str, Any]) -> dict[str, Any]:
    (pool,) = [p for p in doc["pools"] if p["name"] == "linux"]
    return pool


_NODE = """
const rcm = require(process.argv[1]);
require("assert").equal(typeof rcm.emptyPoolsHtml, "function", "rcm.emptyPoolsHtml is missing");
const doc = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(rcm.emptyPoolsHtml(doc, "Asia/Seoul", Date.parse(doc.generated_at), "ko"));
"""
_LINE = re.compile(r'<div class="pool-empty" data-empty-pool="([^"]*)">(.*?)</div>')


def lines(doc: dict[str, Any]) -> dict[str, str]:
    """그 문서로 웹이 그리는 줄 — 풀 이름 → 보이는 글."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed — the web half runs in tests/web (node --test)")
    out = subprocess.run(
        [node, "-e", _NODE, str(APP_JS)],
        input=json.dumps(doc),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert out.returncode == 0, out.stderr[-800:]
    found = _LINE.findall(out.stdout)
    assert len(found) == out.stdout.count("data-empty-pool"), out.stdout
    got = {pool: html.unescape(re.sub(r"<[^>]*>", "", body)) for pool, body in found}
    assert len(got) == len(found), f"two lines for one pool: {out.stdout}"
    return got


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    try:
        s.cfg.presets = tuple(parse_preset(p) for p in LINUX_PRESETS)
        yield s
    finally:
        s.close()


# ── 상태 문서 ────────────────────────────────────────────────────────────────


def test_dv53_presets_count_leaves_out_what_a_remote_machine_cannot_take(srv):
    register(srv, "build-01")
    assert linux_pool(status_doc(srv)).get("presets_count") == 2
    # 같은 수를 짝짓기 창이 이미 말한다 — 거르는 규칙은 하나다(결정 294)
    assert srv.app.pair_presets_count("linux") == 2
    # `local_only` 하나만 남기면 0 이다. 못 센 것(null)과 다른 값이다
    srv.cfg.presets = tuple(p for p in srv.cfg.presets if p.name == "here")
    assert linux_pool(status_doc(srv)).get("presets_count") == 0


def test_dv54_a_count_that_raises_is_null_and_the_status_still_answers(srv, monkeypatch):
    register(srv, "build-01")

    def boom(pool: str) -> list[Any]:
        raise RuntimeError("presets unreadable")

    monkeypatch.setattr(srv.app, "spec_presets_for_pool", boom)
    status, doc = srv.req("GET", "/api/status")
    assert status == 200, doc
    assert [p.get("presets_count", "missing") for p in doc["pools"]] == [None, None]
    assert linux_pool(doc)["queue"] == []  # 다른 값은 그대로다


def test_dv55_the_schema_version_stays_and_one_pool_key_is_new(srv):
    register(srv, "build-01")
    doc = status_doc(srv)
    assert doc["schema_version"] == 1
    assert len(doc["pools"]) == 2
    for pool in doc["pools"]:
        assert set(pool) - POOL_KEYS_BEFORE == {"presets_count"}
        assert POOL_KEYS_BEFORE - set(pool) == set()
        assert set(pool) == POOL_KEYS


# ── 진짜 문서 → 웹의 줄 ──────────────────────────────────────────────────────


def test_dv56_an_idle_worker_gives_its_pool_one_line(srv):
    register(srv, "build-01", lanes=2)
    assert lines(status_doc(srv)) == {"linux": "linux · build-01 대기 · 작업 없음"}


def test_dv57_a_silent_worker_is_down_with_the_time_it_was_last_heard(srv):
    # 서버의 시계를 손으로 민다 — 12:00(서울)에 등록하고 3분 동안 조용하다
    heard = datetime(2026, 12, 3, 3, 0, tzinfo=UTC)
    srv.app.now_fn = lambda: heard
    register(srv, "build-01")
    assert lines(status_doc(srv)) == {"linux": "linux · build-01 대기 · 작업 없음"}
    srv.app.now_fn = lambda: heard + timedelta(minutes=3)
    assert lines(status_doc(srv)) == {
        "linux": "linux · build-01 끊김, 마지막 소식 12:00 · 작업 없음"
    }


def test_dv58_a_worker_with_every_lane_held_waits_for_load(srv):
    register(srv, "build-01", lanes=2)
    now = datetime.now(UTC)
    held = (Hold("cpu_busy", {"cpu_busy": 92.0}), now)
    # claim 경로가 남기는 것과 같은 자리 · 같은 모양이다(`App.hold_of` 가 읽는다)
    srv.app._hold[("build-01", 2)] = held
    assert lines(status_doc(srv)) == {"linux": "linux · build-01 대기 · 작업 없음"}
    srv.app._hold[("build-01", 1)] = held
    doc = status_doc(srv)
    assert [w["state"] for w in doc["server"]["workers"] if w["worker"]] == ["held", "held"]
    assert lines(doc) == {"linux": "linux · build-01 부하로 대기 · 작업 없음"}


def test_dv59_a_paused_server_says_so_in_the_line(srv):
    register(srv, "build-01")
    assert lines(status_doc(srv)) == {"linux": "linux · build-01 대기 · 작업 없음"}
    assert srv.req("POST", "/pause", token="admin", json_body={})[0] == 200
    assert lines(status_doc(srv)) == {"linux": "linux · build-01 대기 · 일시정지 · 작업 없음"}


def test_dv60_seven_workers_fold_and_the_down_one_stays(srv):
    heard = datetime(2026, 12, 3, 3, 0, tzinfo=UTC)
    srv.app.now_fn = lambda: heard
    register(srv, "build-07")
    srv.app.now_fn = lambda: heard + timedelta(minutes=3)
    for n in range(1, 7):
        register(srv, f"build-0{n}")
    (line,) = lines(status_doc(srv)).values()
    assert line == (
        "linux · build-01 대기 · build-02 대기 · build-03 대기 · build-04 대기 · build-05 대기"
        " · build-07 끊김, 마지막 소식 12:00 · +1 · 작업 없음"
    )


def test_dv61_only_a_counted_zero_says_no_preset_goes_there(srv):
    register(srv, "build-01")
    doc = status_doc(srv)
    said = {}
    for key, count in (("zero", 0), ("two", 2), ("null", None)):
        linux_pool(doc)["presets_count"] = count
        said[key] = NO_PRESETS in lines(doc)["linux"]
    del linux_pool(doc)["presets_count"]  # 옛 서버
    said["missing"] = NO_PRESETS in lines(doc)["linux"]
    assert said == {"zero": True, "two": False, "null": False, "missing": False}


def test_dv63_a_pool_known_only_from_its_history_has_no_line(srv):
    """작업만 돌았고 지금 등록된 워커가 없는 풀 — `pools[]` 에는 있지만 줄은 없다."""
    status, body = srv.submit(preset="lin")
    assert status == 201, body
    assert srv.upload(body["job_id"])[0] == 200
    now = datetime.now(UTC)
    claimed = srv.store.claim(1, now, pool="linux")
    assert claimed is not None and claimed.id == body["job_id"]
    assert srv.store.finish(claimed.id, SUCCEEDED, now=now, exit_code=0)
    srv.app._mark_dirty()  # 저장소를 직접 만졌다 — 상태 스냅샷을 다시 읽게 한다
    doc = status_doc(srv)
    pool = linux_pool(doc)
    assert pool["queue"] == [] and [j["id"] for j in pool["recent"]] == [claimed.id]
    assert lines(doc) == {}
    register(srv, "build-01")  # 워커가 생기면 그때부터 줄이 있다
    assert lines(status_doc(srv)) == {"linux": "linux · build-01 대기 · 작업 없음"}


def test_a_running_any_capable_job_is_in_the_pool_that_took_it_and_the_line_is_gone(tmp_path):
    """기본 풀에서 기다리던 any-capable 작업을 linux 워커가 집으면 그 작업은 `linux` 의 큐에 있다.
    일하는 워커의 풀을 「작업 없음」이라고 말하지 않는다."""
    s = M5nServer(tmp_path)
    try:
        s.reported("build-02", pool="linux")  # 도구 보고까지 해야 any-capable 작업을 받는다
        job = s.queued("anywhere")

        def queues(doc: dict[str, Any]) -> dict[str, list[tuple[int, str]]]:
            return {p["name"]: [(r["id"], r["state"]) for r in p["queue"]] for p in doc["pools"]}

        doc = status_doc(s)
        assert queues(doc) == {"default": [(job, "queued")], "linux": []}
        assert lines(doc) == {"linux": "linux · build-02 대기 · 작업 없음"}
        assert s.claimed("build-02") == job
        doc = status_doc(s)
        assert queues(doc) == {"default": [], "linux": [(job, "running")]}
        assert lines(doc) == {}
    finally:
        s.close()
