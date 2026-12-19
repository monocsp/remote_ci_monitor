"""WM83 이 짝지은 워커를 시험하는 시험에 묶여 있는가 — 라운드 2 의 F3.

`scenario_trace` 는 시험 이름의 행 ID 로 계획과 시험을 잇는다. WM83 은 「짝지은」 Windows rcmw
워커의 떠나기 · SSH · 메인 되기라서, 이름에 `wm83` 이 든 시험 가운데
짝지은 워커를 쓰는 것이 있어야 한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

E2E = Path(__file__).resolve().parent / "test_e2e_rcmw_win_m17.py"


def test_f3_wm83_is_tied_to_a_test_that_runs_a_paired_worker():
    tree = ast.parse(E2E.read_text(encoding="utf-8"))
    tied = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_") and "wm83" in n.name
    ]
    assert tied, "no test is named for WM83"
    paired = [n.name for n in tied if "paired" in n.name]
    assert paired, (
        f"WM83 is tied only to {[n.name for n in tied]}: none of them runs a paired worker"
    )
    for name in paired:
        node = next(n for n in tied if n.name == name)
        assert any(
            isinstance(k, ast.keyword)
            and k.arg == "paired"
            and getattr(k.value, "value", None) is True
            for c in ast.walk(node)
            if isinstance(c, ast.Call)
            for k in c.keywords
        ), f"{name} never calls leave_run(..., paired=True)"
