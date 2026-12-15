"""M13 PR1 — 공유 벡터 `tests/vectors/pairing/pairing.json` 의 Python 쪽(docs/m13-workplan.md §7.1).

벡터는 Python 짝짓기 함수의 실제 답이다(`tests/pair_vectors.py` 가 만든다). 이 파일의 시험이
두 가지를 보장한다. (1) 벡터가 낡지 않았다 — 지금 Python 함수에 입력을 다시 먹이면 같은 답이 나온다.
(2) 벡터가 Python 의 구현을 베끼기만 한 것이 아니다 — 인코딩 · MAC 은 `struct` 와 `hmac` 으로 따로
계산한 값과도 견준다. Rust 의 같은 행(`rust/rcmw/src/pairing.rs` 등의 cargo 시험)은
`tests/test_rust_pairing_m13.py` 가 돌린다.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import struct

import pytest

import pair_vectors as pv
from remote_ci_monitor import client as cl
from remote_ci_monitor import pair_state as ps
from remote_ci_monitor import remote_worker as rw
from remote_ci_monitor.core import pairing as cp

VECTOR = pv.VECTOR


@pytest.fixture(scope="module")
def vec() -> dict:
    return json.loads(VECTOR.read_text(encoding="utf-8"))


def ref_enc(*fields: str) -> bytes:
    """`core.pairing.enc` 를 베끼지 않은 따로 짠 인코딩 — 길이(4바이트 big-endian) + UTF-8."""
    out = b""
    for f in fields:
        raw = f.encode("utf-8")
        out += struct.pack(">I", len(raw)) + raw
    return out


def ref_mac(key: bytes, label: str, *fields: str) -> str:
    return hmac.new(key, ref_enc(label, *fields), hashlib.sha256).hexdigest()


def parsed(raw: str | None):
    """`pair_hello` 가 본문을 읽는 규칙 — 읽을 수 없으면 None."""
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def test_rp1_the_vector_file_is_what_the_generator_writes_now():
    # RP1 — 벡터가 낡으면(Python 함수가 바뀌었는데 파일은 그대로) 여기서 빨갛다
    assert VECTOR.read_text(encoding="utf-8") == pv.render()


def test_rp1_enc_pair_mac_derive_and_register_proof_are_what_python_computes(vec):
    # RP1 — 빈 문자열 · 한글 · 4바이트 문자가 든 입력의 출력이 벡터의 값과 같다
    assert len(vec["enc"]) == 7
    for row in vec["enc"]:
        assert cp.enc(*row["fields"]).hex() == row["want"], row["id"]
        assert ref_enc(*row["fields"]).hex() == row["want"], row["id"]
    ids = {r["id"] for r in vec["enc"]}
    assert {"one-empty-string", "hangul", "four-byte-char"} <= ids
    # §4.2.1 — `enc("rcm-hello-v1", "ab")` 는 22바이트다
    assert (
        next(r for r in vec["enc"] if r["id"] == "hello-ab")["want"]
        == "0000000c72636d2d68656c6c6f2d763100000002" + "6162"
    )
    assert len(vec["pair_mac"]) == 6
    for row in vec["pair_mac"]:
        k = bytes.fromhex(row["k"])
        assert cp.pair_mac(k, row["label"], *row["fields"]) == row["want"], row["id"]
        assert ref_mac(k, row["label"], *row["fields"]) == row["want"], row["id"]
    assert {len(bytes.fromhex(r["k"])) for r in vec["pair_mac"]} >= {16, 32, 64, 100}
    for row in vec["derive_pair_secret"]:
        key = bytes.fromhex(row["k"])
        want = hmac.new(key, ref_enc(cp.LABEL_SECRET, row["pair_id"]), hashlib.sha256).digest()
        assert want.hex() == row["want"], row["id"]
        assert cp.derive_pair_secret(key, row["pair_id"]).hex() == row["want"], row["id"]
        assert cp.format_pair_secret(row["pair_id"], want) == row["text"], row["id"]
    assert len(vec["derive_pair_secret"]) == 4
    for row in vec["parse_pair_secret"]:
        got = cp.parse_pair_secret(row["text"])
        assert (None if got is None else [got[0], got[1].hex()]) == row["want"], row["id"]
    assert sum(1 for r in vec["parse_pair_secret"] if r["want"] is not None) == 1
    assert len(vec["register_proof_mac"]) == 4
    for row in vec["register_proof_mac"]:
        k = bytes.fromhex(row["k"])
        got = cp.register_proof_mac(k, row["pair_id"], row["challenge"], row["session"])
        assert got == row["want"], row["id"]
        want = ref_mac(k, cp.LABEL_REGISTER, row["pair_id"], row["challenge"], row["session"])
        assert want == row["want"], row["id"]


def test_rp3_canonical_dialed_vector_is_what_python_answers(vec):
    # RP3 — m5tc §4.2.1 의 행 + IPv6 zone · IPv4-mapped · `::1.2.3.4` · 앞의 0 · 포트 0 · 65536 ·
    # 사용자 정보 · 끝의 점 · 대문자 호스트
    rows = vec["canonical_dialed"]
    assert len(rows) >= 50
    for row in rows:
        assert cp.canonical_dialed(row["url"]) == row["want"], row["url"]
    table = {r["url"]: r["want"] for r in rows}
    assert table["http://[fe80::1%en0]:8787"] == "http://[fe80::1]:8787"
    assert table["http://[::ffff:192.0.2.10]:8787"] == "http://192.0.2.10:8787"
    assert table["http://[::1.2.3.4]:80"] == "http://[::102:304]:80"
    assert table["http://192.0.2.010:8787"] is None
    assert table["http://h:0"] is None
    assert table["http://h:65536"] is None
    assert table["http://u:p@h"] is None
    assert table["http://example.com."] == "http://example.com:80"
    assert table["HTTP://Build-01.Local.:8787/x?y"] == "http://build-01.local:8787"
    assert table["http://[2001:db8:0:0:1:0:0:1]"] == "http://[2001:db8::1:0:0:1]:80"
    # 닫는 대괄호 뒤의 글자 · 여는 대괄호 앞의 글자 · 대괄호가 겹침 — urlsplit 이 거절한다
    for bad in (
        "http://[::1]x:80",
        "http://[::1]x",
        "http://[::1]]:80",
        "http://a[::1]:80",
        "http://[::1]:80:90",
        "http://[v1.x]:80",
    ):
        assert table[bad] is None, bad
    assert table["http://[::1]:80/x]"] == "http://[::1]:80"


def test_rp4_classify_hello_vector_is_what_python_answers(vec):
    # RP4 — 200 + 맞는 MAC · 틀린 MAC · v 가 2 · true · 1.0 · 챌린지 꼴 · 본문이 배열 · 421 · 0 ·
    # 429 · 500 · 599 · 301 · 404
    rows = vec["classify_hello"]
    assert len(rows) == 37
    for row in rows:
        got = cp.classify_hello(
            row["status"],
            parsed(row["body_raw"]),
            bytes.fromhex(row["k"]),
            row["pair_id"],
            row["nonce"],
            row["dialed"],
        )
        assert got == row["want"], row["id"]
    by = {r["id"]: r["want"] for r in rows}
    assert by["ok"] == "ok"
    assert by["wrong-mac"] == "mismatch"
    assert by["challenge-swapped-for-another-valid-one"] == "mismatch"
    assert by["v-is-true"] == by["v-is-float-one"] == by["v-is-2"] == "other"
    assert by["421-refused-address"] == "refused_address"
    assert by["status-503-with-ok-body"] == "unavailable"
    assert set(by.values()) == {"ok", "mismatch", "refused_address", "unavailable", "other"}


def test_rp5_verify_pair_reject_vector_is_what_python_answers(vec):
    # RP5 — 맞음 한 행 군(셋 모양)만 참이고 나머지는 모두 거짓이다
    rows = vec["verify_pair_reject"]
    assert len(rows) == 19
    for row in rows:
        got = cp.verify_pair_reject(
            bytes.fromhex(row["k"]),
            row["method"],
            row["path"],
            row["status"],
            json.loads(row["body_raw"]),
            row["nonce"],
            sent_body_sha256=row["sent_sha256"],
        )
        assert got is row["want"], row["id"]
    true_ids = [r["id"] for r in rows if r["want"]]
    assert true_ids == [
        "good-403",
        "good-401-no-code-no-reason",
        "good-empty-body-hash",
        "code-not-text-counts-as-empty",
        "dup-mac-last-wins-ok",
        "dup-code-last-wins",
    ]
    # 맞음 행의 보낸 본문은 비어 있지 않다 — 빈 본문의 해시를 늘 쓰는 구현이 맞음을 틀리게 한다
    good = next(r for r in rows if r["id"] == "good-403")
    assert good["sent_sha256"] != cp.body_sha256(b"")
    assert any(r["id"] == "mac-first-32-only" and not r["want"] for r in rows)


def render_sentence(row: dict) -> str:
    fn = row["fn"]
    if fn == "hello":
        return cl.hello_sentence(cl.Hello(row["verdict"], row["status"], row["dialed"]))
    if fn == "pair":
        return rw.pair_sentence(row["kind"], row["dialed"], **row["args"])
    if fn == "finishing":
        return pv._finishing(row["reason"], row["n"])
    return {"a2-none": rw.A2_NONE, "a2-several": rw.A2_SEVERAL}[row["id"]]


def test_rp6_sentence_vector_is_what_python_writes(vec):
    # RP6 — hello 넷 · J6~J13 의 문장 · 찾기 둘 · 끝내는 중 셋, J13 은 제어 문자가 든 서버 글 포함
    rows = vec["sentences"]
    for row in rows:
        assert render_sentence(row) == row["want"], row["id"]
    kinds = [r["fn"] for r in rows]
    assert kinds.count("hello") >= 4
    assert kinds.count("finishing") >= 3
    assert sum(1 for r in rows if r["fn"] == "text") == 2
    pair_kinds = {r["kind"] for r in rows if r["fn"] == "pair"}
    assert pair_kinds == {"J6", "J6'", "J7", "J7-once", "J7'", "J8", "J9", "J9'", "J12'", "J13"}
    # 서버 글의 제어 문자 · bidi · 폭 없는 글자는 문장에 남지 않는다
    dirty = next(r for r in rows if r["id"] == "j13-control-characters")
    assert re.search("[\u0000-\u001f\u007f-\u009f​-‏ -‮]", dirty["want"]) is None
    assert "line onelinetwo evil" in dirty["want"]


def test_rp7_constants_vector_is_what_python_holds(vec):
    # RP7 — §4.3 표의 값 전부와 상태 파일의 60 · 600
    consts = vec["constants"]
    by_module = {
        **{n: getattr(cl, n) for n in consts if hasattr(cl, n)},
        **{n: getattr(rw, n) for n in consts if hasattr(rw, n) and not hasattr(cl, n)},
        **{n: getattr(ps, n) for n in consts if hasattr(ps, n)},
    }
    assert set(by_module) == set(consts)
    for name, value in consts.items():
        assert by_module[name] == value, name
    assert sorted(consts.values()) == sorted(
        [10, 4096, 600, 30, 5, 5, 60, 5, 60, 3, 5, 600, 8, 60, 600]
    )


def test_rp19_the_state_file_vector_is_what_the_python_writer_writes(vec, tmp_path):
    # RP19 — 확인 전 → 확인됨 → 등록 → 다시 시도 → 끝, 단계마다 파일 바이트
    state = vec["state"]
    runs = [
        {k: r[k] for k in ("pid", "created_at", "process_start", "steps")} for r in state["runs"]
    ]
    got = pv.play_state(tmp_path / "data", runs)
    for run, files in zip(state["runs"], got, strict=True):
        for step, text in zip(run["steps"], files, strict=True):
            assert text == step["file"], (run["pid"], step["op"], step["at"])
    for run in state["runs"]:
        for step in run["steps"]:
            doc = json.loads(step["file"])
            # 정렬된 키 · 공백 없는 JSON 한 줄 — 두 구현의 파일이 바이트까지 같다
            assert step["file"] == json.dumps(doc, separators=(",", ":"), sort_keys=True)
            assert set(doc) == set(ps.STATE_KEYS)
            assert len(doc) == 14


def test_rp23_the_python_writer_keeps_last_terminal_until_a_registration(vec):
    # RP23 — Python 쪽 사실: 새 프로세스의 시작은 `last_terminal` 을 옮겨 담고 등록이 성공했을 때만
    # 지운다. 같은 행을 Rust 가 먹는다(cargo `pair_state::tests::rp23_…`)
    first, second = vec["state"]["runs"]
    stopped = json.loads(first["steps"][-1]["file"])["last_terminal"]
    assert stopped["reason"] == "token_rejected"
    docs = [json.loads(s["file"]) for s in second["steps"]]
    assert [d["last_terminal"] for d in docs[:2]] == [stopped, stopped]
    assert docs[2]["last_terminal"] is None
    assert docs[3]["last_terminal"] is None


def test_rp23_b_python_reads_a_hand_edited_state_file_the_way_the_rows_say(vec, tmp_path):
    # RP23 — `v` 는 `!= 1` 로 본다: 1.0 · true 도 받는다. 같은 키는 뒤의 값.
    # 같은 행을 Rust 가 먹는다
    rows = vec["state_read"]
    assert len(rows) == 14
    by = {r["id"]: r for r in rows}
    for i, row in enumerate(rows):
        data = tmp_path / f"d{i}"
        path = ps.state_path(data, pv.STATE_PAIR_ID)
        path.parent.mkdir(parents=True, mode=0o700)
        path.write_text(row["text"], encoding="utf-8")
        path.chmod(0o600)
        status, _ = ps.read_pair_state(data, pv.STATE_PAIR_ID)
        assert status == row["want_status"], row["id"]
    assert by["v-is-1.0"]["want_status"] == by["v-is-true"]["want_status"] == "ok"
    assert by["v-is-1.0"]["want_last_terminal"]["reason"] == "token_rejected"
    assert by["dup-v-last-wins"]["want_status"] == "ok"
    for bad in ("v-is-2", "v-is-string", "v-is-1.5", "no-v", "other-pair-id", "array", "not-json"):
        assert by[bad]["want_status"] == "unreadable", bad
        assert by[bad]["want_last_terminal"] is None, bad
    for dropped in ("terminal-reason-unknown", "terminal-not-an-object", "no-terminal"):
        assert by[dropped]["want_last_terminal"] is None, dropped


def test_rp19_b_an_empty_session_id_writes_null_not_the_hash_of_nothing(vec):
    # RP19 — Python `if session_id` : 빈 문자열은 null 이다. 같은 단계를 Rust 가 먹는다
    second = vec["state"]["runs"][1]
    steps = {(s["op"], s.get("id")): json.loads(s["file"]) for s in second["steps"]}
    assert steps[("session", pv.SESSION)]["session_tag"] == ps.session_tag(pv.SESSION)
    assert steps[("session", "")]["session_tag"] is None
