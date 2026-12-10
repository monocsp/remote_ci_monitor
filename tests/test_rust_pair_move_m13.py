"""M13 PR3 — 짝지은 Rust 워커의 다시 찾기 · 옮기기 · 도우미의 cargo 시험을 pytest 에서 부른다.

실제 시험은 `rust/rcmw/src/worker.rs` · `helper.rs` · `runner.rs` · `session.rs` 의 `tests` 모듈이다
(주소 지도로 문서용 주소 `192.0.2.x` 를 시험 서버에 잇고, 도우미 대역은 셸이다). 여기서는 그 이름의
접두어로 cargo 를 돌려 하나 이상 통과했는지만 본다. 한 줄 요약은 각 함수의 주석에 있다.
"""

from __future__ import annotations

import pytest

import rust_tool

pytestmark = [
    pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON),
    pytest.mark.slow,
]


def cargo(request, *filters: str) -> None:
    for f in filters:
        passed, output = rust_tool.cargo_test(f, request)
        assert passed >= 1, f"{f}: {output[-3000:]}"


def test_rp94_to_rp99_the_rediscovery_rule(request):
    # RP94 연결 실패 다섯 번 뒤 도우미로 찾아 증명한 하나로 옮긴다 · RP95 넷까지는 안 띄운다 ·
    # RP96 증명 못 한 주소는 토큰 0건 · RP97 둘이면 옮기지 않고 auto 만 이유를 쓴다 ·
    # RP98 후보는 여덟까지 · RP99 고정 루프백은 열 번 실패해도 안 찾는다
    cargo(
        request,
        "worker::tests::rp94_",
        "worker::tests::rp95_",
        "worker::tests::rp95_b_",
        "worker::tests::rp96_",
        "worker::tests::rp97_",
        "worker::tests::rp98_",
        "worker::tests::rp99_",
        "worker::tests::rp99_b_",
    )


def test_rp100_to_rp105_the_in_process_move(request):
    # RP100 증명한 B 로 hello 부터 옮기고 등록한다 · RP101 pid 와 세션 id 가 그대로다 ·
    # RP102 server-moved.json 은 0600, from 은 설정의 글, pair_id 가 이 워커의 것 ·
    # RP104 위장 서버에는 토큰 0건 · 파일 없음 · RP105 같은 주소를 5초 뒤 다시 본다
    cargo(
        request,
        "worker::tests::rp100_",
        "worker::tests::rp102_",
        "worker::tests::rp104_d_",
        "worker::tests::rp105_",
        "worker::tests::rp105_b_",
    )


def test_rp108_to_rp113_the_helper_process(request):
    # RP108 멈춘 도우미가 heartbeat 를 잡지 않는다 · RP109 시한에 끝난다 ·
    # RP110 100 KiB 쓰레기는 버린다 ·
    # RP112 멈출 때 도우미와 그 자식이 없다 · RP113 도우미를 띄우는 동안 뜨는 잡에 fd 가 새지 않는다
    cargo(
        request,
        "worker::tests::rp107_b_",
        "worker::tests::rp108_",
        "helper::tests::rp109_",
        "helper::tests::rp109_b_",
        "helper::tests::rp110_",
        "helper::tests::rp110_b_",
        "helper::tests::rp112_",
        "runner::tests::rp113_",
    )


def test_pr3_the_moved_chain_forgets_a_stamp_from_the_future(request):
    cargo(request, "worker::tests::pr3_low1_")


def test_pr3_review3_a_move_during_a_hello_sends_the_token_nowhere(request):
    # 리뷰 3 #9 — 옮김과 겹친 토큰 요청은 A 에도 B 에도 나가지 않는다
    cargo(request, "gate::tests::pr3_low9_")


def test_pr3_review4_a_request_that_raced_a_move_is_not_a_lost_contact(request):
    cargo(request, "gate::tests::pr3_r5_")
