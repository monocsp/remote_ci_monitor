# ruff: noqa: E501 — 한국어 단언 문장과 긴 시험 이름이 한 줄이다
"""M12 PR3 — 진짜 서버가 낸 상태 문서를 진짜 화면 코드가 읽는다(생산자 → 소비자, 흉내 없음).

잠근 키 집합만 보는 시험은 한쪽이 다른 쪽을 잘못 읽어도 초록이다(M5e 의 원격 산출물 수집이 통째로 죽어 있었다).
여기서는 서버를 띄우고, 원격 워커를 `/worker/register` 로 등록하고, 지정 작업 · 풀 작업을 `POST /jobs` 로
올린 뒤, `GET /api/status` 가 준 JSON 을 그대로 `app.js` 의 `boardModel` 에 넣는다.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from test_server import TAR, Server

APP = Path(__file__).resolve().parents[1] / "src" / "remote_ci_monitor" / "web" / "app.js"
NODE = shutil.which("node")

# 표준 입력의 상태 문서로 `boardModel` 을 부르고, 모형과 글(한국어)을 JSON 으로 낸다
SCRIPT = r"""
globalThis.window = globalThis;
const rcm = require(process.argv[1]);
let raw = "";
process.stdin.on("data", (d) => { raw += d; });
process.stdin.on("end", () => {
  const st = JSON.parse(raw);
  const m = rcm.boardModel(st, "ko", null);
  const html = rcm.boardHtml(m, { lang: "ko", nowMs: Date.parse(st.generated_at), narrow: false, open: {}, admin: false, memo: {} });
  process.stdout.write(JSON.stringify({ model: m, head: rcm.boardHead(m, "ko"), html: html }));
});
"""


def board_of(status: dict) -> dict:
    assert NODE, "node is required"
    out = subprocess.run(
        [NODE, "-e", SCRIPT, str(APP)],
        input=json.dumps(status),
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    return json.loads(out.stdout)


def post_job(srv: Server, token: str, preset: str, tree_hash: str, **extra):
    body = {
        "preset": preset,
        "inputs": {},
        "source": {
            "mode": "tree",
            "repo": "org/app",
            "base_sha": "abc123f",
            "dirty": True,
            "tree_hash": tree_hash,
            "bytes": len(TAR),
        },
        "requester_label": f"{token}@host",
        **extra,
    }
    status, doc = srv.req("POST", "/jobs", token=token, json_body=body)
    assert status in (200, 201, 202), (status, doc)
    return doc["job_id"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_wb16_wb17_wb19_a_real_status_document_becomes_one_card_per_worker_and_counts_every_waiting_job_once(
    tmp_path,
):
    from remote_ci_monitor import __version__

    srv = Server(tmp_path, workers=False)  # 큐에 쌓이기만 한다 — 실행하는 쪽이 없다
    try:
        srv.tokens["build-02"] = srv.store.add_token(
            "build-02", admin=False, now=datetime.now(UTC), kind="worker"
        )
        reg = {
            "pool": "default",
            "lanes": 2,
            "host_name": "build-02.local",
            "version": __version__,
            "worker_session_id": "d" * 32,
        }
        assert srv.req("POST", "/worker/register", token="build-02", json_body=reg)[0] == 200
        ids = []
        for i in range(3):  # 풀 작업(함께 기다린다)
            ids.append(post_job(srv, "alice", "ok", format(i + 1, "064x")))
        targeted = post_job(srv, "admin", "ok", "f" * 64, machine="build-02")
        for jid in ids + [targeted]:
            assert srv.upload(jid, token="alice" if jid in ids else "admin")[0] in (200, 201, 204)
        status, doc = srv.req("GET", "/api/status", token="alice")
        assert status == 200
        workers = doc["server"]["workers"]
        assert any(w.get("worker") == "build-02" for w in workers), (
            workers
        )  # 진짜 생산자가 원격 레인을 냈다

        got = board_of(doc)
        model = got["model"]
        names = [c["name"] for c in model["cards"]]
        assert "build-02" in names and len(names) == 2, names
        card = next(c for c in model["cards"] if c["name"] == "build-02")
        assert len(card["lanes"]) == 2
        # 지정 작업은 그 워커 카드에만, 나머지는 풀 머리 줄에 — 진짜 행의 `target_worker` · `placement` 를 읽었다
        assert card["assigned"]["ids"] == [targeted], (card["assigned"], doc["pools"][0]["queue"])
        waiting = [
            r["id"]
            for p in doc["pools"]
            for r in p["queue"]
            if r["state"] not in ("running", "cancelling")
        ]
        shared = [i for p in model["pools"] for i in (p["shared"] or {"ids": []})["ids"]]
        counted = (
            card["assigned"]["ids"]
            + shared
            + model["floor"]["any"]["ids"]
            + model["floor"]["noMachine"]["ids"]
            + model["floor"]["targetAbsent"]["ids"]
        )
        assert sorted(counted) == sorted(waiting) and len(set(counted)) == len(counted), (
            counted,
            waiting,
        )
        assert model["head"]["waiting"] == len(waiting)
        assert (
            "워커 2대" in got["head"]
            and "undefined" not in got["html"]
            and "NaN" not in got["html"]
        )
        assert f'data-board-goto="{targeted}"' in got["html"]
    finally:
        srv.close()


# ── 진짜 워커를 kill -9 로 죽인다(WB9 · WB16 의 e2e) ──────────────────────────────

import os  # noqa: E402
import signal  # noqa: E402

from test_e2e_worker import (  # noqa: E402, F401  (픽스처를 들여온다)
    kill_group,
    make_stack,
    remote_lanes,
    stack,
    tree,
    wait_until,
)


@pytest.mark.slow
@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_wb9_wb16_a_killed_real_worker_is_a_disconnected_card_with_its_grace_job(stack, tree):  # noqa: F811
    worker = stack.start()
    jid = stack.submit(tree, "longl")
    stack.wait_state(jid, ("running",), 15)
    pid = stack.wait_pid(jid)
    try:
        os.kill(worker.proc.pid, signal.SIGKILL)  # 워커만 — 잡은 고아로 남는다(진짜 크래시처럼)
        assert worker.wait_exit(5) == -signal.SIGKILL
        wait_until(
            lambda: [w["state"] for w in remote_lanes(stack.status())] == ["down"],
            40,
            "the killed worker's lane to go down",
        )
        doc = stack.status()
        row = next(r for p in doc["pools"] for r in p["queue"] if r["id"] == jid)
        got = board_of(doc)
        card = next(c for c in got["model"]["cards"] if not c["local"])
        assert card["state"] == "down" and len(card["lanes"]) == 1
        # 끊긴 동안 기다리는 작업은 어느 경우에도 그 카드의 것이다 — 조건 없이 본다
        assert jid in card["running"], (row["reason"], card["running"])
        assert f'data-board-goto="{jid}"' in got["html"]
        if row["reason"] == "worker_unreachable_grace":  # 유예 안이면 그 줄이 끊긴 레인에 붙는다
            assert card["lanes"][0]["row"]["id"] == jid and card["lanes"][0]["grace"] is True
            assert "끊겨 기다림" in got["html"]
        assert "다시 켜지면 저절로 이어집니다" in got["html"] and "연결 끊김" in got["html"]
        line = got["html"].split("data-board-lane")[1].split("</div>")[0]
        assert "data-tick" not in line  # 유예 줄은 스스로 세지 않는다
    finally:
        kill_group(pid)
