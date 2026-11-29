"""`rcm machines` 가 다른 풀의 프리셋을 「보고 없음」으로 보이지 않는다(dev-lite 카드 OP).

2026-11-29 v0.13.0 운영 반영 뒤 본 것: 0.13.0 부터 워커는 제 풀의 spec 만 받는다(M5t-c 결정
294). 그래서 다른 풀 프리셋의 검사 보고를 보내지 않고, 서버는 그 프리셋을 `unknown ·
report_missing` 으로 보였다. 운영 `mac2-worker` 에서 31개 중 21개가 「no report」였다. 배치는
그대로였다 — 표시만 거짓이었다. 그 머신은 그 프리셋을 받을 수 없다. 「모름」이 아니다.

- 서버는 `tests/test_server_m5n.py` 의 `M5nServer` 를 쓴다. 워커 `build-02` 는 풀 `mac2` 다.
- 받을 수 있나는 `/worker/spec` 이 거르는 규칙과 같다: any-capable 이거나 그 풀이 프리셋의
  `pool` · `pools` 에 있다.
"""

from __future__ import annotations

from typing import Any

import pytest

from remote_ci_monitor.core.render_text import presets_summary, verdict_text
from test_server_m5n import HOST_B, PRESETS, M5nServer, ok_probe

#: `PRESETS` 에 더하는 둘 — 기본 풀이지만 `pools` 로 mac2 도 받는 것 · 서버 레인에만 도는 것
EXTRA = """
[[presets]]
name = "multi"
pools = ["mac2"]
argv = ["true"]

[[presets]]
name = "homeonly"
local_only = true
argv = ["true"]
"""
#: 풀 mac2 의 원격 머신이 받을 수 없는 프리셋(기본 풀 · `pools` 에 mac2 없음 · any-capable 아님)
OTHER_POOL = ("ok", "simcheck")
#: 풀 mac2 의 원격 머신이 받을 수 있는 프리셋(같은 풀 · `pools` · any-capable)
MAC2_TAKES = ("needtool", "multi", "capgate", "anywhere", "scenario")


@pytest.fixture
def srv(tmp_path):
    s = M5nServer(tmp_path, presets=PRESETS + EXTRA)
    yield s
    s.close()


def report_spec_only(srv: M5nServer, worker: str, generation: str) -> None:
    """0.13 워커처럼 — `/worker/spec` 이 준 프리셋만 보고한다."""
    status, spec = srv.spec(worker)
    assert status == 200, spec
    names = [p["name"] for p in spec["presets"]]
    body: dict[str, Any] = {
        "generation": generation,
        "host_key": HOST_B,
        "accept_any": True,
        "fingerprint": {"xc": ok_probe("Xc 1")},
        "presets": {
            n: {"missing_tools": [], "workspace_tools": [], "missing_passthrough": []}
            for n in names
        },
    }
    status, resp = srv.req("POST", "/worker/capabilities", token=worker, json_body=body)
    assert status == 200, resp


def test_op1_a_preset_of_another_pool_is_other_pool_not_report_missing(srv):
    gen = srv.generation("build-02", pool="mac2")
    report_spec_only(srv, "build-02", gen)
    presets = srv.machines()["build-02"]["presets"]
    for name in OTHER_POOL:
        assert presets[name] == {"state": "ineligible", "code": "other_pool", "detail": {}}, name


def test_op1_before_any_report_another_pools_preset_is_other_pool(srv):
    srv.generation("build-02", pool="mac2")  # 등록만 — 보고 전
    presets = srv.machines()["build-02"]["presets"]
    for name in OTHER_POOL:
        assert (presets[name]["state"], presets[name]["code"]) == ("ineligible", "other_pool")


def test_op1_a_local_only_preset_stays_local_only_on_another_pool(srv):
    # `local_only` 는 풀보다 먼저다 — 어느 원격 머신도 후보가 아니다(M5t-a 결정 254)
    gen = srv.generation("build-02", pool="mac2")
    report_spec_only(srv, "build-02", gen)
    assert srv.machines()["build-02"]["presets"]["homeonly"]["code"] == "local_only"


def test_op2_presets_the_pool_takes_keep_report_missing_without_a_report(srv):
    # OP2 — 같은 풀 · `pools` · any-capable 은 지금처럼 「보고 없음」(받을 수 있는데 모른다)
    srv.generation("build-02", pool="mac2")
    presets = srv.machines()["build-02"]["presets"]
    for name in MAC2_TAKES:
        assert presets[name] == {"state": "unknown", "code": "report_missing", "detail": {}}, name


def test_op2_presets_the_pool_takes_are_judged_from_the_report(srv):
    # OP2 — 보고가 있으면 받을 수 있는 프리셋은 그 보고로 판정한다(다른 풀 코드를 안 받는다)
    gen = srv.generation("build-02", pool="mac2")
    report_spec_only(srv, "build-02", gen)
    presets = srv.machines()["build-02"]["presets"]
    for name in ("needtool", "multi", "capgate", "anywhere"):
        assert presets[name]["code"] != "other_pool", (name, presets[name])
    assert presets["multi"]["state"] == "eligible", presets["multi"]


def test_op1_the_server_lanes_are_not_judged_by_pool(srv):
    # 로컬 레인은 모든 프리셋을 재서 보고한다 — 풀 판정을 얹지 않는다(바뀌는 것은 원격만)
    local = srv.machines()["@local"]["presets"]
    assert all(v["code"] != "other_pool" for v in local.values()), local


def test_op4_the_text_of_other_pool_is_short():
    assert verdict_text("other_pool", {}, "ineligible") == "other pool"


def test_op1_op4_the_summary_does_not_count_other_pool_as_no_report():
    verdicts = {
        f"p{i}": {"state": "ineligible", "code": "other_pool", "detail": {}} for i in range(21)
    }
    verdicts["a"] = {"state": "eligible", "code": "ok", "detail": {}}
    verdicts["b"] = {"state": "eligible", "code": "ok", "detail": {}}
    verdicts["c"] = {"state": "unknown", "code": "report_missing", "detail": {}}
    assert presets_summary(verdicts) == "2/24 ok · 21 other pool · 1 no report"


def test_op1_a_report_that_judged_the_other_pools_preset_keeps_its_verdict(srv):
    # spec 을 거르기 전의 워커는 모든 프리셋을 보고했다 — 그 판정은 그대로 둔다. `/api/status` 의
    # `eligible_count` 와 doctor 의 any-capable 힌트(TD20)가 그 값을 읽는다
    gen = srv.generation("build-02", pool="mac2")
    status, body = srv.report("build-02", gen)  # 설정의 프리셋 전부
    assert status == 200, body
    assert srv.machines()["build-02"]["presets"]["ok"]["code"] == "ok"
