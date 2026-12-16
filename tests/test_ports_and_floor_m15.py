"""RQ19 · RQ21 · RQ47 — 오늘 동작을 잠그는 행(M15 PR6, `src/` 는 바뀌지 않는다).

명세: docs/m15-workplan.md §7 의 RQ19 · RQ21 · RQ47, devplan 4절. 기준 커밋(9043420d)에서 이미
초록인 것이 맞다 — 이 PR 은 문서만 더하고, 이 시험들은 문서가 말하는 동작이 그대로임을 잠근다.
기대값은 기준 커밋에서 한 번 돌려 얻은 값을 상수로 적었다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from fake_rcm_http import free_port
from remote_ci_monitor import cli
from test_cli_check_m14 import fake as fake  # noqa: F401  (fixture)
from test_cli_check_m14 import health, run
from test_server_m3 import make_server

FLOOR = "1.0.0"
TAIL = " — no client wheel from this server (server too old to serve one)"
# 서버가 판을 따라갈 수 없다는 안내 꼬리(`_upgrade_hint`)까지가 기준 커밋의 글자다
RQ47_DETAIL = "v0.9.9 · server v0.9.9 · below min client v1.0.0" + TAIL


def client_row(
    fake_rcm, capsys, monkeypatch, *, mine: str, server: str
) -> tuple[int, dict[str, Any], dict[str, Any]]:
    monkeypatch.setattr(cli, "__version__", mine)
    fake_rcm.route("GET", "/api/health", health(version=server, min_client_version=FLOOR))
    code, out, _ = run(capsys, "--json")
    doc = json.loads(out)
    row = [r for r in doc["rows"] if r["name"] == "client"][0]
    return code, doc, row


# ── RQ21 — 서버가 더 새롭다: 하한 아래는 FAIL(older), 하한 · 하한 위는 warn ──────────────────


def test_rq21_below_floor_with_newer_server_fails_and_says_older(fake, capsys, monkeypatch):
    code, doc, row = client_row(fake, capsys, monkeypatch, mine="0.9.9", server="1.5.0")
    assert row["state"] == "fail"
    assert "older" in row["detail"] and "below min client" not in row["detail"]
    assert row["detail"] == "v0.9.9 · server v1.5.0 · older" + TAIL
    assert code == 1 and doc["exit"] == 1


@pytest.mark.parametrize("mine", ["1.0.0", "1.2.0"])
def test_rq21_at_and_above_floor_with_newer_server_warns_older(fake, capsys, monkeypatch, mine):
    code, doc, row = client_row(fake, capsys, monkeypatch, mine=mine, server="1.5.0")
    assert row["state"] == "warn"
    assert row["detail"] == f"v{mine} · server v1.5.0 · older" + TAIL
    assert code == 0 and doc["exit"] == 0


# ── RQ47 — 서버도 같은 판으로 하한 아래: below min client ────────────────────────────────────


def test_rq47_same_version_below_floor_fails_below_min_client(fake, capsys, monkeypatch):
    code, doc, row = client_row(fake, capsys, monkeypatch, mine="0.9.9", server="0.9.9")
    assert row["state"] == "fail"
    assert row["detail"] == RQ47_DETAIL
    assert code == 1 and doc["exit"] == 1


# ── RQ19 — lanes=2: 같은 고정 포트에 bind 하는 두 잡 ─────────────────────────────────────────

# early 는 bind 한 채로 late 가 실패를 기록할 때까지(최대 20초) 잔다. late 는 early 가 bind 했다는
# 표식을 기다린 뒤 같은 포트에 bind 한다 — 장벽이라 레인 시작 순서와 무관하다.
EARLY_PY = (
    "import os, socket, time\n"
    "s = socket.socket()\n"
    's.bind(("127.0.0.1", int(os.environ["PORT"])))\n'
    "s.listen()\n"
    'print("job=" + os.environ["RCM_JOB_ID"], flush=True)\n'
    'open(os.environ["MARK"] + "/bound", "w").close()\n'
    "end = time.time() + 20\n"
    'while time.time() < end and not os.path.exists(os.environ["MARK"] + "/late.done"):\n'
    "    time.sleep(0.05)\n"
)
LATE_PY = (
    "import os, socket, sys, time\n"
    'print("job=" + os.environ["RCM_JOB_ID"], flush=True)\n'
    "end = time.time() + 20\n"
    'while time.time() < end and not os.path.exists(os.environ["MARK"] + "/bound"):\n'
    "    time.sleep(0.05)\n"
    "s = socket.socket()\n"
    "try:\n"
    '    s.bind(("127.0.0.1", int(os.environ["PORT"])))\n'
    "except OSError as e:\n"
    '    print("bind failed:", e, flush=True)\n'
    '    open(os.environ["MARK"] + "/late.done", "w").close()\n'
    "    sys.exit(3)\n"
)


def test_rq19_two_jobs_on_one_fixed_port_late_one_fails_with_its_own_code(tmp_path: Path):
    marks = tmp_path / "marks"
    marks.mkdir()
    early_py, late_py = tmp_path / "early.py", tmp_path / "late.py"
    early_py.write_text(EARLY_PY)
    late_py.write_text(LATE_PY)
    env = {"MARK": str(marks), "PORT": str(free_port())}

    def preset(name: str, script: Path) -> dict[str, Any]:
        return {
            "name": name,
            "argv": [sys.executable, str(script)],
            "timeout_seconds": 60,
            "env": env,
        }

    s = make_server(
        tmp_path / "srv",
        [preset("early", early_py), preset("late", late_py)],
        workers=False,
        lanes=2,
        admission="always",
    )
    try:
        ids: dict[str, int] = {}
        for n, name in enumerate(("early", "late"), start=1):
            jid = s.submit(preset=name, tree_hash=f"{n:02x}" * 32)[1]["job_id"]
            assert s.upload(jid)[0] == 200
            ids[name] = jid
        s.app.start()
        early = s.wait_terminal(ids["early"], timeout=30)
        late = s.wait_terminal(ids["late"], timeout=30)
        assert early.state == "succeeded", early.state
        assert late.state == "failed"
        assert late.exit_code == 3
        logs = {}
        for name, jid in ids.items():
            status, _, data = s.req("GET", f"/jobs/{jid}/log", token="alice", raw=True)
            assert status == 200
            logs[name] = data.decode()
        assert "Address already in use" in logs["late"]
        assert f"job={ids['early']}" in logs["early"]
        assert f"job={ids['late']}" in logs["late"]
        assert ids["early"] != ids["late"]
    finally:
        s.close()
