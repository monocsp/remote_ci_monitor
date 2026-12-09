"""M13 PR1 — `pairing.rs` · `gate.rs` · `pair_state.rs` 의 cargo 시험이 돌고 통과했는지 본다
(docs/m13-workplan.md §7.1, RP1 ~ RP24).

cargo 시험은 시나리오 추적에 잡히지 않는다(m5u F35). 그래서 RP 행마다 이 래퍼가
`cargo test --locked -- <이름 접두>` 를 돌리고 「N passed」 가 그 접두의 시험 수와 같은지 단언한다.
0 은 실패다 — 필터가 아무것도 고르지 않은 것을 통과로 세지 않는다. 수는 하한이 아니라 실제 수다:
시험이 빠지거나 이름이 바뀌어 덜 돌면 빨갛고, 접두에 시험을 더하면 여기 수도 고친다.

공유 벡터 `tests/vectors/pairing/pairing.json` 의 Python 쪽은 `tests/test_pairing_vectors_m13.py` 가
본다. 이 파일의 RP20 은 Rust 가 쓴 상태 파일을 Python 의 읽는 쪽(`read_pair_state` ·
`judge_pair_state`)이 읽는 시험이다.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

import rust_tool
from remote_ci_monitor import pair_state as ps

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

PAIR_ID = "00112233445566778899aabbccddeeff"


def ran(request, prefix: str, expected: int) -> None:
    passed, output = rust_tool.cargo_test(prefix, request)
    assert passed == expected, f"{prefix}: {passed} passed, expected {expected}\n{output[-3000:]}"


def test_rp1_enc_pair_mac_derive_and_register_proof_match_the_vector(request):
    ran(request, "pairing::tests::rp1_", 4)


def test_rp2_hmac_sha256_matches_rfc_4231_cases_1_2_3_4_6_7(request):
    ran(request, "pairing::tests::rp2_", 2)


def test_rp3_canonical_dialed_matches_the_vector(request):
    # 이름이 `rp3_` 로 시작하는 시험은 셋이다: 표(canonical_dialed)와 userinfo 가리기 둘(b · c)
    ran(request, "pairing::tests::rp3_canonical_dialed_", 1)


def test_rp3_b_c_redact_userinfo_matches_the_vector(request):
    ran(request, "pairing::tests::rp3_b_", 1)
    ran(request, "pairing::tests::rp3_c_", 1)


def test_rp4_classify_hello_matches_the_vector(request):
    ran(request, "pairing::tests::rp4_", 1)


def test_rp5_verify_pair_reject_matches_the_vector(request):
    ran(request, "pairing::tests::rp5_", 2)


def test_rp6_log_sentences_match_the_vector(request):
    ran(request, "pairing::tests::rp6_", 1)


def test_rp7_constants_match_the_vector(request):
    ran(request, "gate::tests::rp7_", 1)


def test_rp8_a_gate_in_front_of_a_wrong_mac_server_sends_no_token(request):
    ran(request, "gate::tests::rp8_", 4)


def test_rp9_two_hellos_carry_different_nonces(request):
    ran(request, "gate::tests::rp9_", 1)


def test_rp10_hello_waits_5_10_20_40_60_60_seconds(request):
    ran(request, "gate::tests::rp10_", 1)


def test_rp11_a_passed_hello_puts_the_wait_back_to_5_seconds(request):
    ran(request, "gate::tests::rp11_", 1)


def test_rp12_a_verified_ip_url_is_asked_again_at_600_not_599_seconds(request):
    ran(request, "gate::tests::rp12_", 1)


def test_rp13_a_changed_address_set_makes_the_next_request_start_with_a_hello(request):
    ran(request, "gate::tests::rp13_", 1)


def test_rp14_an_ip_url_never_resolves_a_name(request):
    ran(request, "gate::tests::rp14_", 1)


def test_rp15_a_failed_connection_makes_the_next_request_start_with_a_hello(request):
    ran(request, "gate::tests::rp15_", 1)


def test_rp16_a_dribbling_hello_ends_at_the_whole_deadline(request):
    ran(request, "gate::tests::rp16_", 1)


def test_rp17_a_hello_body_is_read_to_4097_bytes_and_no_further(request):
    ran(request, "gate::tests::rp17_", 1)


def test_rp18_eight_threads_make_one_hello(request):
    ran(request, "gate::tests::rp18_", 1)


def test_rp19_the_rust_state_file_is_the_python_state_file_byte_for_byte(request):
    ran(request, "pair_state::tests::rp19_", 3)


def test_rp20_python_reads_the_state_file_rust_wrote_as_ok(request, tmp_path, monkeypatch):
    # RP20 — cargo 시험이 이 폴더에 「확인됨 · 등록됨」 상태 파일을 쓰고 Python 의 읽는 쪽이 읽는다
    data = tmp_path / "data"
    monkeypatch.setenv("RCM_M13_RP20_OUT", str(data))
    ran(request, "pair_state::tests::rp20_", 1)
    status, doc = ps.read_pair_state(data, PAIR_ID)
    assert status == "ok" and doc is not None, status
    assert doc["server_identity"] == "verified" and doc["registration"] == "registered"
    now = datetime(2026, 1, 5, 10, 0, 30, tzinfo=UTC)
    judged = ps.judge_pair_state(doc, now, alive=True)
    assert judged.state == "ok", judged
    assert judged.json_state == "ok"
    assert judged.bucket is None
    # 다른 시각에서 읽으면 오래됨이다 — 위의 ok 가 시각을 건너뛴 것이 아니다
    stale = ps.judge_pair_state(doc, datetime(2026, 1, 5, 11, 0, 0, tzinfo=UTC), alive=True)
    assert stale.state != "ok"
    assert (Path(data) / "pair-state").stat().st_mode & 0o777 == 0o700
    assert os.stat(ps.state_path(data, PAIR_ID)).st_mode & 0o777 == 0o600


def test_rp21_a_new_folder_is_0700_and_the_file_0600(request):
    ran(request, "pair_state::tests::rp21_", 1)


def test_rp22_a_link_in_place_of_the_folder_is_not_written_through(request):
    ran(request, "pair_state::tests::rp22_", 1)


def test_rp23_last_terminal_survives_a_new_process_until_its_registration(request):
    ran(request, "pair_state::tests::rp23_", 2)


def test_rp24_a_failed_write_leaves_the_previous_bytes(request):
    ran(request, "pair_state::tests::rp24_", 3)
