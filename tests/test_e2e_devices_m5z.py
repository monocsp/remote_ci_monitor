"""M5z PR1 e2e(DV21) — 진짜 서버와 진짜 워커에서 기기를 지운다(docs/m5z-workplan.md §4.6).

삭제는 작업을 취소로 닫으므로 그 작업을 기다리던 다른 사람의 명령은 종료 코드 2 로 끝나야 한다.
서버와 워커를 띄우고 치우는 일은 `test_e2e_worker` 의 것이다.
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from typing import Any

from test_e2e_worker import (  # noqa: F401 — 픽스처도 들여온다
    RCM,
    WORKER,
    E2EServer,
    last_json,
    make_stack,
    rcm,
    stack,
    tree,
    wait_until,
)


def post(server: E2EServer, path: str, token: str, body: dict[str, Any]) -> tuple[int, Any]:
    req = urllib.request.Request(server.url + path, data=json.dumps(body).encode(), method="POST")
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def row_of(server: E2EServer, admin: str, name: str) -> dict[str, Any] | None:
    status, doc = server.get("/api/devices", admin)
    assert status == 200, (status, doc)
    return next((d for d in doc["devices"] if d["name"] == name), None)


def test_dv21_a_person_waiting_for_the_cancelled_job_gets_exit_code_2(stack, tree):  # noqa: F811
    admin = stack.server.token("boss", admin=True)
    desk = stack.server.client_env(stack.server.token("desk"))
    stack.start()
    jid = stack.submit(tree, "slowl")
    stack.wait_state(jid, ("running",), 15)
    stack.wait_pid(jid)
    joined = rcm("run", "slowl", "--no-wait", env=desk, cwd=tree)
    assert joined.returncode == 0, joined.stderr
    assert int(last_json(joined.stdout)["job_id"]) == jid
    waiter = subprocess.Popen(
        [*RCM, "wait", "--job", str(jid)],
        env=desk,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        row = row_of(stack.server, admin, WORKER)
        assert row is not None and [j["id"] for j in row["jobs"]] == [jid]
        assert row["jobs"][0]["joiners"] == 1
        assert waiter.poll() is None
        body = {"name": WORKER, "connected_at": row["connected_at"], "jobs": [jid]}
        status, doc = post(stack.server, "/api/devices/remove", admin, body)
        assert (status, doc.get("cancelling")) == (202, [jid])
        out, err = waiter.communicate(timeout=30)
        assert waiter.returncode == 2, (out, err)
        # 워커가 멈췄다고 보고한 뒤에야 토큰이 폐기되고 줄이 없어진다
        wait_until(lambda: row_of(stack.server, admin, WORKER) is None, 20, "the device to go")
        job = stack.job(jid)
        assert (job["state"], job["cancelled_by"]) == ("cancelled", "boss")
    finally:
        if waiter.poll() is None:
            waiter.kill()
            waiter.communicate(timeout=10)
