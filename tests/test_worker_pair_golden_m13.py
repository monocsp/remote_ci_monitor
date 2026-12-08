"""M13 PR2: 짝지은 골든 여덟 시나리오(RP28 Python · RP29 Rust, 결정 696).

골든은 짝지은 Python 워커가 진짜 서버 앞의 `Tap` 에 남긴 요청이다(`tests/pair_golden.py`). 기존
골든(`tests/golden/worker/`)과 그 허용 목록은 고치지 않는다 — 짝지은 워커는 새 폴더에 따로 둔다.
"""

from __future__ import annotations

import pytest

import pair_golden as pg
import rust_tool

RUST = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)


def test_rp28_the_golden_folder_has_the_eight_scenarios_and_no_secret():
    names = sorted(p.stem for p in pg.GOLDEN_DIR.glob("*.jsonl"))
    assert names == sorted(pg.SCENARIOS)
    for p in pg.GOLDEN_DIR.glob("*.jsonl"):
        text = p.read_text()
        assert "pair_secret" not in text.replace('"pair_proof"', "")
        assert "/Users/" not in text and "/home/" not in text
        lines, code = pg.read_golden(p.stem)
        assert lines and isinstance(code, int)


def test_rp28_the_compare_reports_a_missing_an_extra_and_a_reordered_line():
    lines, _ = pg.read_golden("start")
    assert pg.compare(lines, lines) == []
    assert any(x.startswith("missing") for x in pg.compare(lines, lines[:-1]))
    extra = {**lines[-1], "path": "/worker/other"}
    assert any(x.startswith("unexpected") for x in pg.compare(lines, [*lines, extra]))
    swapped = [lines[1], lines[0], *lines[2:]]
    assert any(x.startswith("order") for x in pg.compare(lines, swapped))
    rust = [
        {
            **x,
            "body": {**x["body"], "worker_impl": "rust"},
            "body_keys": [*x["body_keys"], "worker_impl"],
        }
        if x["path"] == "/worker/register"
        else x
        for x in lines
    ]
    assert pg.compare(lines, rust) == [], "worker_impl is the one allowed difference"


def test_rp28_the_named_rust_allowance_drops_only_the_ssh_offer_and_only_for_rust():
    """M10 PR2 · M13 PR4: rcmw sends no POST /worker/ssh until PR4's helper `ssh`."""
    golden, _ = pg.read_golden("start")
    offers = [x for x in golden if x["path"] == "/worker/ssh"]
    assert len(offers) == 1 and pg.RUST_NO_SSH_OFFER is True
    without = [x for x in golden if x["path"] != "/worker/ssh"]
    assert pg.compare(golden, without, impl="rust") == []
    assert any(x.startswith("missing") for x in pg.compare(golden, without)), "Python needs it"
    assert any(x.startswith("missing") for x in pg.compare(golden, without[:-1], impl="rust"))
    # rcmw 가 보내기 시작하면 허용을 걷어야 한다 — 걷을 때까지 이 시험이 빨갛다
    sent = pg.compare(golden, golden, impl="rust")
    assert sent and "RUST_NO_SSH_OFFER" in sent[0]


@pytest.mark.slow
@pytest.mark.parametrize("scenario", pg.SCENARIOS)
def test_rp28_a_paired_python_worker_matches_its_golden(scenario, tmp_path):
    golden, code = pg.read_golden(scenario)
    lines, got = pg.run_scenario(scenario, tmp_path, "python")
    assert pg.compare(golden, lines) == []
    assert got == code
    assert not any("worker_impl" in x.get("body_keys", []) for x in lines)


@RUST
@pytest.mark.slow
@pytest.mark.parametrize("scenario", pg.SCENARIOS)
def test_rp29_a_paired_rust_worker_matches_the_same_golden(scenario, tmp_path, request):
    golden, code = pg.read_golden(scenario)
    binary = rust_tool.release_binary(request)
    lines, got = pg.run_scenario(scenario, tmp_path, "rust", binary)
    assert pg.compare(golden, lines, impl="rust") == []
    assert got == code
    assert any(
        x.get("body", {}).get("worker_impl") == "rust"
        for x in lines
        if isinstance(x.get("body"), dict)
    )
