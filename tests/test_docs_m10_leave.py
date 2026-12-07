"""M10 PR1 — 문서와 PLAN 의 잠금(docs/m10-workplan.md §4.1 · §13)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = (ROOT / "PLAN.md").read_text(encoding="utf-8")


def api_table() -> str:
    start = PLAN.index("## 서버 API")
    return PLAN[start : PLAN.index("\n## ", start + 5)]


def test_lv8_the_plan_lists_both_worker_routes_so_the_anonymous_probe_reaches_them():
    table = api_table()
    assert re.search(r"^\| `GET /worker/device` \| worker", table, re.M)
    assert re.search(r"^\| `POST /worker/leave` \| worker", table, re.M)
    # 두 줄은 세션을 들은 것으로 세지 않는다는 말과 leave_mac 을 적는다
    assert "`leave_mac`" in table and "들은 것으로 세지 않는다" in table
