"""Rust 워커(`rcmw run`)의 git_ref · 산출물 · 호스트 사실 · 드레인 cargo 시험이 돌고 통과했는지
본다.

M5u PR5 · RW17 · RW18 · RW19 · RW21 · RL12 (b) · RL22. cargo 시험은 시나리오 추적에 잡히지 않는다
(m5u F35). 그래서 RW 행마다 이 래퍼가 `cargo test --locked -- <이름 접두>` 를 돌리고 「N passed」
가 기대 수 이상인지 단언한다(§7.2). 0 은 실패다 — 필터가 아무것도 고르지 않은 것을 통과로 세지
않는다.
"""

from __future__ import annotations

import pytest

import rust_tool

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)


def ran(request, prefix: str, expected: int) -> None:
    passed, output = rust_tool.cargo_test(prefix, request)
    assert passed >= expected, f"{prefix}: {passed} passed, expected {expected}\n{output[-3000:]}"


@pytest.mark.slow
def test_rw21_the_drain_state_machine_is_pythons(request):
    """RW21 (a)(c)(d)(e) · RW34 — 새 서버 버전을 들으면 드레인(새 claim 0)하고 살아 있는 레인이
    모두 잡 없이 기다릴 때만 마친다, 다시 실행한 지 300초 안이면 heartbeat 으로는 드레인하지 않고
    한 줄(레인 409 는 창과 무관), 서버가 돌아오면 취소 · 셋째 버전은 목표를 바꿈, `--once` 는 ③ 을
    무시하고 다시 실행하지 않음, 고정 워커는 꼬리 한 줄, 신호가 드레인을 이김, 줄은 `log_contract`
    바이트."""
    ran(request, "drain::tests::rw", 10)


@pytest.mark.slow
def test_rw21_rl12_b_the_rust_worker_drains_and_execs_its_restart(request):
    """RW21 (a)(b)(e) · RL12 (b) — 도는 잡이 있는 동안 heartbeat 이 새 서버 버전을 알리면 그 잡은
    끝까지 돌아 finish 를 보내고(그 뒤 claim 0), 레인이 모두 잡 없이 기다리면 넘기기 문서의
    `restart` 로 exec 한다(`drop_env` 를 지우고 `RCM_WORKER_RESTARTED_AT` 을 넣은 env, 「stopped」
    없음, 실패는 종료 1). 드레인 중 레인은 제 잡의 큐를 60초까지만 기다리고 큐는 디스크에 남긴다.
    신호가 드레인을 이긴다. 따라가는 워커의 레인 재등록 버전 409 는 종료가 아니라 드레인이다(④)."""
    ran(request, "worker::tests::rw21_drain_", 4)
