"""GPU 값을 못 읽는 머신의 heartbeat 도 워커 골든과 같다(dev-lite SG).

v0.14.0 `Release` 의 `rcmw-smoke`(GitHub macos 러너)가 `success` 골든 대조에서 빨갰다. 러너의
`ioreg` 에는 `Device Utilization %` 가 없어 heartbeat 의 `host_sample.gpu.util_pct` 가 `null` 이었고
골든(맥미니에서 녹화)은 `<int>` 였다. 두 구현 모두 그 키가 없으면 `null` 을 보낸다
(`core/hostparse.py` `parse_ioreg_gpu` · `rust/rcmw/src/host.rs` `parse_ioreg_gpu`). `In use system
memory` 가 없으면 `mem_used_bytes` 도 같다. 그래서 `allowed.json` 의 `nullable_values` 자리는
`<null>` 을 그 자리의 타입과 같게 본다. 다른 꼴(문자열 · 실수)과 다른 칸의 `null` 은 여전히 다르다.
"""

from __future__ import annotations

import copy
import json

import pytest

import worker_golden as wg
from remote_ci_monitor.core import hostparse as hp


@pytest.fixture(scope="module")
def allowed():
    return wg.load_allowed()


@pytest.fixture(scope="module")
def success():
    return wg.read_golden("success")


def _with_sample(lines, part: str, **changes):
    """골든 줄의 사본 — `host_sample` 이 있는 줄마다 `host_sample[part]` 의 값을 바꾼다."""
    out = copy.deepcopy(lines)
    touched = 0
    for line in out:
        body = line.get("body")
        if isinstance(body, dict) and isinstance(body.get("host_sample"), dict):
            body["host_sample"][part].update(changes)
            touched += 1
    assert touched, "the golden has no heartbeat with a host_sample"
    return out


@pytest.mark.parametrize("impl", ["python", "rust"])
def test_sg1_a_heartbeat_without_gpu_utilization_matches_the_golden(success, allowed, impl):
    # SG1 — 러너가 보낸 그대로: `util_pct` 만 `<null>`, 나머지는 골든과 같다
    actual = _with_sample(success, "gpu", util_pct="<null>")
    assert wg.compare(success, actual, allowed, impl=impl) == []
    # 골든을 GPU 사용률이 없는 머신에서 녹화했어도 사용률을 읽는 머신이 같다
    assert wg.compare(actual, success, allowed, impl=impl) == []


def test_sg1_a_raw_heartbeat_with_a_null_utilization_matches_one_with_a_number(allowed):
    # SG1 — 녹화기 기록에서 시작해도 같다(정규화 → 대조)
    def heartbeat(util):
        body = {
            "worker_session_id": "0" * 32,
            "jobs": [],
            "seq": 1,
            "claims_settled": 0,
            "host_sample": {
                "gpu": {
                    "util_pct": util,
                    "mem_used_bytes": 1000,
                    "mem_total_bytes": None,
                    "source": "ioreg",
                },
            },
        }
        return {
            "method": "POST",
            "target": "/worker/heartbeat",
            "headers": [("Content-Type", "application/json")],
            "body": json.dumps(body).encode(),
            "body_len": 1,
            "body_sha256": None,
            "trailing_bytes": 0,
            "complete": True,
            "status": 200,
        }

    with_number = wg.normalize([heartbeat(17)], allowed)
    without = wg.normalize([heartbeat(None)], allowed)
    assert without[0]["body"]["host_sample"]["gpu"]["util_pct"] == "<null>"
    assert wg.compare(with_number, without, allowed) == []
    as_text = wg.normalize([heartbeat("17%")], allowed)
    assert wg.compare(with_number, as_text, allowed) != []


def test_sg2_a_heartbeat_without_gpu_memory_matches_the_golden(success, allowed):
    # SG2 — `In use system memory` 가 없는 가속기: `mem_used_bytes` 가 `<null>`
    actual = _with_sample(success, "gpu", mem_used_bytes="<null>")
    assert wg.compare(success, actual, allowed) == []
    both = _with_sample(success, "gpu", util_pct="<null>", mem_used_bytes="<null>")
    assert wg.compare(success, both, allowed) == []


@pytest.mark.parametrize(
    ("part", "changes"),
    [
        ("gpu", {"util_pct": "<str>"}),  # 「17%」 같은 글
        ("gpu", {"util_pct": "<float>"}),
        ("gpu", {"mem_used_bytes": "<str>"}),
        ("gpu", {"mem_total_bytes": "<int>"}),  # 맥 `ioreg` 는 늘 null — 허용 목록 밖
        ("gpu", {"source": "<null>"}),
        ("memory", {"used_bytes": "<null>"}),  # GPU 가 아닌 칸은 느슨하게 하지 않는다
    ],
)
def test_sg3_another_form_or_another_null_is_still_a_difference(success, allowed, part, changes):
    # SG3 — `<null>` 만 그 자리의 타입과 같다. 다른 꼴과 다른 칸의 null 은 여전히 빨갛다
    actual = _with_sample(success, part, **changes)
    problems = wg.compare(success, actual, allowed)
    assert any("values not in the golden" in p for p in problems), problems


def test_sg3_a_renamed_gpu_key_is_still_a_difference(success, allowed):
    # SG3 — 안쪽 키 이름은 계속 대조한다(`util_pct` → `util`)
    actual = copy.deepcopy(success)
    for line in actual:
        body = line.get("body")
        if isinstance(body, dict) and isinstance(body.get("host_sample"), dict):
            gpu = body["host_sample"]["gpu"]
            renamed = {("util" if k == "util_pct" else k): v for k, v in gpu.items()}
            body["host_sample"]["gpu"] = renamed
    assert wg.compare(success, actual, allowed) != []


def test_sg4_the_allowed_file_names_exactly_the_two_gpu_values(allowed):
    # SG4 — 허용은 이 두 자리뿐이고, 둘 다 파서가 실제로 null 을 낸다(아래 SG5)
    assert allowed.get("nullable_values") == {
        "body.host_sample.gpu.util_pct": "<int>",
        "body.host_sample.gpu.mem_used_bytes": "<int>",
    }


def test_sg5_the_parser_sends_null_where_the_golden_allows_it():
    # SG5 — 근거: 가속기가 사용률이나 메모리 한쪽만 알리면 다른 쪽은 None(Rust 도 같은 규칙,
    # `rust/rcmw/src/host.rs` `parse_ioreg_gpu`)
    only_memory = '"PerformanceStatistics" = {"In use system memory"=4096}'
    gpu, note = hp.parse_ioreg_gpu(only_memory)
    assert note is None and gpu is not None
    assert (gpu["util_pct"], gpu["mem_used_bytes"]) == (None, 4096)
    only_util = '"PerformanceStatistics" = {"Device Utilization %"=12}'
    gpu, note = hp.parse_ioreg_gpu(only_util)
    assert note is None and gpu is not None
    assert (gpu["util_pct"], gpu["mem_used_bytes"]) == (12, None)
