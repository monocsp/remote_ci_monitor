"""M13 PR3 — 세션 폴더의 주인은 늘 설정의 글이다(RP196)와 이어 닫는 작은 것들.

주인은 `sha256("<설정의 글>\\n<server_name>")` 과 토큰 이름이다. 두 구현이 같은 벡터
`tests/vectors/pairing/owner.json` 을 먹는다. Rust 쪽은 `session::tests` 의 `rp196_` 이다.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

import rust_tool
from remote_ci_monitor import client as cl
from remote_ci_monitor import remote_worker as rw
from remote_ci_monitor import worker_launch
from remote_ci_monitor.config import WorkerConfig

VECTOR = Path(__file__).parent / "vectors" / "pairing" / "owner.json"
CASES = json.loads(VECTOR.read_text(encoding="utf-8"))["cases"]
NAME = json.loads(VECTOR.read_text(encoding="utf-8"))["token_name"]
PAIR = f"{'ab' * 16}.{'0b' * 32}"


def config_for(case: dict, tmp_path: Path) -> WorkerConfig:
    """앞단이 `cmd_worker` 를 지난 뒤의 설정 — 설정의 글은 `configured_server`, 붙을 주소는
    `server`, 찾은 서버면 `discovered_server`."""
    spec = case["config"]
    cfg = WorkerConfig(
        server=spec["server"],
        token="tok",
        pair_secret=PAIR,
        data_dir=str(tmp_path / "wd"),
        implementation="rust",
    )
    cfg.configured_server = spec["configured_server"]  # type: ignore[attr-defined]
    cfg.discovered_server = spec["discovered"]  # type: ignore[attr-defined]
    cfg.moved_applied = True  # type: ignore[attr-defined]
    cfg.moved_skipped = False  # type: ignore[attr-defined]
    return cfg


def of(text: str) -> dict[str, str]:
    """벡터의 글 하나로 셈한 주인."""
    cfg = WorkerConfig(server=text, token="t")
    return rw.owner_of(cfg, NAME, server=text)


def unique(owners: list[dict[str, str]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for o in owners:
        if o not in out:
            out.append(o)
    return out


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_rp196_the_python_owner_is_the_config_text_and_the_moved_address_is_also_taken(
    case, tmp_path
):
    cfg = config_for(case, tmp_path)
    owner = rw.owner_of(cfg, NAME)
    taken = [owner, *rw.owner_alternates(cfg, NAME, owner)]
    assert [owner] == unique([of(t) for t in case["write"]]), case["id"]
    assert taken == unique([of(t) for t in case["accept"]]), case["id"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_rp196_the_front_end_hands_the_config_text_to_the_binary(case, tmp_path):
    # 넘기기 문서의 `configured_server` 는 설정의 글이다 — 찾은 서버면 `auto`, 옮긴 주소가 아니다
    cfg = config_for(case, tmp_path)
    doc = worker_launch.handoff(
        cfg, once=False, following=False, follow_tail=None, follow_argv=["worker"]
    )
    assert doc["configured_server"] == case["configured_server"], case["id"]
    assert doc["server"] == case["server"], case["id"]


def test_rp196_the_vector_names_the_rust_half():
    # 두 구현이 한 표를 먹는다 — cargo 쪽 시험 이름이 이 파일의 짝이다
    text = VECTOR.read_text(encoding="utf-8")
    assert "rp196_" in text and "session::tests" in text


@pytest.mark.slow
@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
def test_rp196_the_rust_half_reads_the_same_vector(request):
    passed, output = rust_tool.cargo_test("session::tests::rp196_", request)
    assert passed >= 1, output[-3000:]


# ── 시계가 거꾸로 간 파일(메모 LOW 1) ─────────────────────────────────────────────────────────────


def moved_doc(at: float, chain: int) -> dict:
    return {
        "v": 1,
        "from": "http://192.0.2.10:8787",
        "to": "http://192.0.2.20:8787",
        "pair_id": None,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at)),
        "chain": chain,
    }


def test_pr3_low1_a_stamp_from_the_future_does_not_keep_the_chain_alive_forever():
    # 시계가 거꾸로 갔다(WSL): `at` 이 한참 뒤면 「600초 안」으로 읽혀 사슬이 안 잊힌다
    now = 1_800_000_000.0
    assert cl.moved_chain(moved_doc(now - 100, 3), now) == 3
    assert cl.moved_chain(moved_doc(now - 100 - cl.MOVE_CHAIN_RESET_SECONDS - 5, 3), now) == 0
    assert cl.moved_chain(moved_doc(now + 100, 3), now) == 3  # 조금 앞선 시계는 600초 안이다
    assert cl.moved_chain(moved_doc(now + cl.MOVE_CHAIN_RESET_SECONDS + 5, 3), now) == 0
