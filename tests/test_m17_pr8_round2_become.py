# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 2라운드 — 대상 쪽(러너)의 실패 안전: 준비는 지금 읽고(R6), 실패하면 되돌린다.

옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient` 다(`test_m17_pr8_become` 와
같은 뼈대). 시간은 손으로 밀고 진짜 기다림이 없다. 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, install
from test_e2e_handover import srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401

# ── R6: 준비된 포트는 실행 직전에 다시 읽는다 ──────────────────────────────────────────


def test_r6_a_port_whose_rule_vanishes_after_the_check_is_not_started(win_target, srv, tmp_path):
    bed = windows_bed(tmp_path, srv, win_target)
    full = list(win_target.ports)
    answers = iter([full])
    bed.deps.prepared_ports = lambda: next(answers, [])  # 점검 때는 있었고 그 뒤에는 없다
    assert bed.run() == "rolled_back"
    assert win_target.started == []  # 규칙이 없는 포트로 서버를 띄우지 않는다
    assert bed.last()["code"] == become.CODE_NOT_PENDING
    assert srv.marker() is None  # 옛 메인이 그대로 메인이다


def test_r6_the_default_dependency_reads_the_live_rules(iso, monkeypatch):
    monkeypatch.setattr(install, "prepared_ports_live", lambda *a, **k: [9100], raising=False)
    assert become.RunnerDeps().prepared_ports() == [9100]
