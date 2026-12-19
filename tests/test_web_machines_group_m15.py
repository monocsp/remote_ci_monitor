"""M15 PR5 — 웹 머신 절의 컴퓨터 묶기, node 시험을 pytest 의 행 태그에 잇는다(RQ35).

`tools/scenario_trace.py` 는 pytest 가 모으는 파이썬 시험만 센다.
`tests/web/machines_group_m15.test.js` 가 증명하는 행은 여기 한 줄이다.
node 가 없으면 건너뛴다. 문서를 읽지 않는다.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def node_rows():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed — the web half runs in tests/web (node --test)")
    root = Path(__file__).resolve().parent
    out = subprocess.run(
        [node, "--test", "--test-reporter=tap", str(root / "web" / "machines_group_m15.test.js")],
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


def test_rq35_group_machine_rows_counts_computers_by_host_key(node_rows):
    node_row(node_rows, "RQ35")
