"""M5w PR1 — knock 와이어의 순수 계산(docs/m5w-workplan.md §4.2 · §4.4 · §7).

`core/knock.py`(knock id 파생 · 본문 꼴 · MAC 셋과 검증 · TXT 만들기와 읽기 · 이름 정리)와
`core/mdns.py` 의 knock 레코드(`encode_knock_response` · `knock_goodbye` · `knocks_from_records`
· `should_answer_knock` · `asks_for_service`)를 소켓 없이 본다. 소켓 쪽(`Responder.on_query` ·
`KnockResponder` · `search_knocks`)은 `test_mdns_knock.py` 다.

고정 벡터(LF85)의 기대 hex 는 명세 §4.2 의 식을 표준 라이브러리만으로 따로 계산해 적었다.
구현을 불러 만든 값이 아니다. 입력은 엔트로피를 낮춘 자리 표시다.
"""

from __future__ import annotations

import hashlib
import hmac
import struct
import unicodedata
from typing import Any

import pytest

from remote_ci_monitor.core.knock import (
    KNOCK_CLAIM_LABEL,
    KNOCK_ID_LABEL,
    KNOCK_READY_LABEL,
    KNOCK_RESPONSE_LABEL,
    KNOCK_TXT_KEYS,
    clean_knock_name,
    knock_claim_form,
    knock_claim_proof,
    knock_claim_proof_ok,
    knock_id_of,
    knock_instance_label,
    knock_ready_proof,
    knock_request_ok,
    knock_response_mac,
    knock_short,
    knock_txt,
    read_knock_txt,
    verify_knock_ready,
    verify_knock_response,
)
from remote_ci_monitor.core.mdns import (
    CACHE_FLUSH,
    CLASS_IN,
    KNOCK_SERVICE,
    MAX_PACKET,
    SERVICE,
    TTL_OTHER,
    TTL_PTR,
    TYPE_A,
    TYPE_ANY,
    TYPE_PTR,
    TYPE_SRV,
    TYPE_TXT,
    Knock,
    Question,
    Record,
    asks_for_service,
    decode,
    encode_knock_response,
    encode_response,
    knock_goodbye,
    knock_instance_name,
    knocks_from_records,
    should_answer_knock,
)
from remote_ci_monitor.core.pairing import PAIR_NAME_RE, clean_pair_label

# ── 고정 입력(§4.2 예시의 자리 표시 꼴) ─────────────────────────────────────

SECRET = "ab" * 32
CODE_KEY = bytes(range(32))
NONCE = "11" * 32
WINDOW = "0123456789abcdef"
WORKER_NONCE = "22" * 32
SERVER_NONCE = "33" * 32
ISSUED = "placeholder-token"
PAIRED = "00112233445566778899aabbccddeeff:" + "44" * 32

# 명세의 식을 손으로 옮겨 따로 계산한 값(구현을 부르지 않았다)
WANT_ID = "0c066f3d91a4bcc42e38ce5a192c4cc4"
WANT_READY = "76ff095ceaa4e3d59beeb8c02a51059ccab4b25df7c8b73e4b25c1b76b8fa79f"
WANT_READY_CLIENT = "e5f1e966e518e88aa25d2b3e2539dcb2957b9ae2072b0a268c0c2d55bf1a1697"
WANT_CLAIM = "ba0ddc5800f2d4809fbc0b85fa4235a48cb2904d6d95f0b6e0744e3f7858e688"
WANT_RESPONSE = "011fba5c0353d62c653ccd2a416597fddf6ef3bfa2796ebdc1fb1561ab6a9b37"

KID = WANT_ID
OTHER_KID = "ffeeddccbbaa99887766554433221100"


def by_hand_enc(*fields: str) -> bytes:
    """명세 §4.2 「인코딩」을 시험 안에서 다시 쓴 것 — 필드마다 4바이트 길이 + UTF-8."""
    return b"".join(struct.pack(">I", len(f.encode())) + f.encode() for f in fields)


def by_hand_mac(key: bytes, *fields: str) -> str:
    return hmac.new(key, by_hand_enc(*fields), hashlib.sha256).hexdigest()


def txt(**over: str) -> dict[str, str]:
    args: dict[str, Any] = {
        "host_name": "mac-mini",
        "os_name": "macos",
        "version": "0.15.0",
        "role": "worker",
    }
    args.update(over)
    return knock_txt(KID, **args)


def knock_packet(host: str = "mac-mini", kid: str = KID, *, ttl: bool = True, **over: str) -> bytes:
    inst = knock_instance_name(knock_instance_label(host, kid))
    t = knock_txt(
        kid,
        host_name=host,
        os_name=over.get("os_name", "macos"),
        version=over.get("version", "0.15.0"),
        role=over.get("role", "worker"),
    )
    return encode_knock_response(inst, t) if ttl else knock_goodbye(inst, t)


def labels(name: str) -> bytes:
    out = b"".join(bytes([len(p.encode())]) + p.encode() for p in name.rstrip(".").split("."))
    return out + b"\x00"


def raw_answer(service: str, instance: str, items: list[bytes], *, ttl: int = 120) -> bytes:
    """손으로 만든 응답 — 임의 서비스의 PTR + TXT(항목 바이트 그대로). 디코더만 지난다."""
    rdata = b"".join(bytes([len(i)]) + i for i in items)
    ptr = labels(service) + struct.pack("!HHIH", TYPE_PTR, CLASS_IN, ttl, len(labels(instance)))
    ptr += labels(instance)
    rec = labels(instance) + struct.pack("!HHIH", TYPE_TXT, CLASS_IN | CACHE_FLUSH, ttl, len(rdata))
    return struct.pack("!6H", 0, 0x8400, 0, 2, 0, 0) + ptr + rec + rdata


def knock_items(kid: str = KID, name: bytes = b"mac-mini") -> list[bytes]:
    return [
        b"v=1",
        b"id=" + kid.encode(),
        b"name=" + name,
        b"os=macos",
        b"ver=0.15.0",
        b"role=worker",
    ]


def records_of(packet: bytes) -> list[Record]:
    assert len(packet) > 12, "not a DNS answer"
    return decode(packet)[1]


BIDI_AND_CONTROL = (
    {chr(c) for c in range(0x20)}
    | {chr(c) for c in range(0x7F, 0xA0)}
    | {
        "​",
        "‎",
        "‏",
        "‪",
        "‫",
        "‬",
        "‭",
        "‮",
        "⁦",
        "⁧",
        "⁨",
        "⁩",
        "﻿",
    }
)


# ── LF85 고정 벡터 ──────────────────────────────────────────────────────────


def test_lf85_fixed_vectors_for_the_knock_id_and_the_three_macs():
    """`knock_id_of` · ready proof · claim proof · 응답 MAC 이 명세의 라벨 · 필드 순서로 계산한
    고정 hex 와 같다(변이 `knock-ready-mac-skips-kind` · `knock-id-not-derived` 가 여기서 빨개진다).
    """
    assert knock_id_of(SECRET) == WANT_ID
    assert knock_short(WANT_ID) == "0c066f"
    assert knock_ready_proof(CODE_KEY, KID, NONCE, WINDOW, "worker", "default") == WANT_READY
    assert knock_ready_proof(CODE_KEY, KID, NONCE, WINDOW, "client", None) == WANT_READY_CLIENT
    claim = knock_claim_proof(CODE_KEY, KID, WINDOW, "worker", "mac-mini", WORKER_NONCE)
    assert claim == WANT_CLAIM
    response = knock_response_mac(
        CODE_KEY,
        knock_id=KID,
        window_id=WINDOW,
        kind="worker",
        host_name="mac-mini",
        worker_nonce=WORKER_NONCE,
        server_nonce=SERVER_NONCE,
        name="mac-mini",
        pool="default",
        presets_count=3,
        token=ISSUED,
        pair_secret=PAIRED,
    )
    assert response == WANT_RESPONSE


def test_lf85_the_vectors_follow_the_spec_labels_and_field_order():
    """기대 hex 가 어디서 왔는지: 명세의 라벨 넷과 필드 순서를 시험 안에서 다시 계산한 값이다."""
    assert (KNOCK_ID_LABEL, KNOCK_READY_LABEL, KNOCK_CLAIM_LABEL, KNOCK_RESPONSE_LABEL) == (
        "rcm-knock-id-v1",
        "rcm-knock-ready-v1",
        "rcm-knock-claim-v1",
        "rcm-knock-response-v1",
    )
    assert hashlib.sha256(by_hand_enc("rcm-knock-id-v1", SECRET)).hexdigest()[:32] == WANT_ID
    ready = by_hand_mac(CODE_KEY, "rcm-knock-ready-v1", KID, NONCE, WINDOW, "worker", "default")
    assert ready == WANT_READY
    claim = by_hand_mac(
        CODE_KEY, "rcm-knock-claim-v1", KID, WINDOW, "worker", "mac-mini", WORKER_NONCE
    )
    assert claim == WANT_CLAIM


def test_knock_id_is_32_lowercase_hex_and_not_a_prefix_of_the_secret():
    assert knock_id_of(SECRET) != SECRET[:32]
    for secret in ("00" * 32, "ff" * 32, "0123456789abcdef" * 4):
        kid = knock_id_of(secret)
        assert len(kid) == 32 and set(kid) <= set("0123456789abcdef")
    assert knock_id_of("00" * 32) != knock_id_of("ff" * 32)


# ── 본문 꼴 검사 ────────────────────────────────────────────────────────────


def request(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "v": 1,
        "knock_secret": SECRET,
        "host_name": "mac-mini",
        "os": "macos",
        "version": "0.15.0",
        "role": "worker",
        "nonce": NONCE,
    }
    body.update(over)
    return body


def test_knock_request_shape_takes_exactly_the_spec_keys():
    assert knock_request_ok(request())
    assert knock_request_ok(request(host_name="", os="wsl", role="client", version="1+g.dirty-x"))
    assert knock_request_ok(request(host_name="한" * 64))


@pytest.mark.parametrize(
    "bad",
    [
        {"knock_id": KID},
        {"v": 2},
        {"v": True},
        {"v": "1"},
        {"knock_secret": "AB" * 32},
        {"knock_secret": "ab" * 31},
        {"host_name": "x" * 65},
        {"host_name": "\ud800"},
        {"host_name": None},
        {"os": "windows"},
        {"os": None},
        {"version": ""},
        {"version": "1" * 33},
        {"version": "0.15 beta"},
        {"role": "admin"},
        {"nonce": "11" * 31},
    ],
    ids=lambda d: next(iter(d)) + "=" + repr(next(iter(d.values())))[:12],
)
def test_knock_request_shape_refuses_extra_keys_and_wrong_values(bad):
    assert not knock_request_ok(request(**bad))


def test_knock_request_shape_refuses_a_missing_key_and_a_non_object():
    for key in request():
        body = request()
        del body[key]
        assert not knock_request_ok(body), key
    for body in (None, [], "x", 1):
        assert not knock_request_ok(body)


def claim(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "v": 1,
        "knock_secret": SECRET,
        "window_id": WINDOW,
        "host_name": "mac-mini",
        "worker_nonce": WORKER_NONCE,
        "proof": WANT_CLAIM,
    }
    body.update(over)
    return body


def mismatch(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"v": 1, "knock_secret": SECRET, "window_id": WINDOW, "mismatch": True}
    body.update(over)
    return body


def test_claim_form_tells_a_claim_from_a_mismatch_report():
    assert knock_claim_form(claim()) == "claim"
    assert knock_claim_form(mismatch()) == "mismatch"


@pytest.mark.parametrize(
    "body",
    [
        claim(mismatch=True),
        mismatch(proof=WANT_CLAIM),
        mismatch(mismatch=False),
        mismatch(mismatch=1),
        claim(window_id="0123456789ABCDEF"),
        claim(window_id="0123"),
        claim(proof="00" * 31),
        claim(knock_id=KID),
        claim(v=2),
        mismatch(knock_secret="x"),
        {},
        None,
    ],
)
def test_claim_form_is_none_for_mixed_or_malformed_bodies(body):
    assert knock_claim_form(body) is None


# ── 검증 ────────────────────────────────────────────────────────────────────


def ready(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "v": 1,
        "state": "ready",
        "window_id": WINDOW,
        "kind": "worker",
        "pool": "default",
        "proof": WANT_READY,
    }
    body.update(over)
    return body


def test_verify_ready_takes_only_the_proof_of_this_code_key_and_nonce():
    assert verify_knock_ready(CODE_KEY, KID, NONCE, ready())
    assert verify_knock_ready(
        CODE_KEY, KID, NONCE, ready(kind="client", pool=None, proof=WANT_READY_CLIENT)
    )
    other_key = bytes(32)
    assert not verify_knock_ready(other_key, KID, NONCE, ready())
    assert not verify_knock_ready(CODE_KEY, OTHER_KID, NONCE, ready())
    assert not verify_knock_ready(CODE_KEY, KID, "99" * 32, ready())
    assert not verify_knock_ready(CODE_KEY, KID, NONCE, ready(kind="client"))
    assert not verify_knock_ready(CODE_KEY, KID, NONCE, ready(pool="other"))
    assert not verify_knock_ready(CODE_KEY, KID, NONCE, ready(state="waiting"))
    assert not verify_knock_ready(CODE_KEY, KID, NONCE, {"v": 1, "state": "waiting"})
    assert not verify_knock_ready(CODE_KEY, KID, NONCE, ready(proof=WANT_READY.upper()))
    assert not verify_knock_ready(CODE_KEY, KID, NONCE, None)


def test_server_claim_proof_check_binds_the_derived_id_and_the_window_kind():
    assert knock_claim_proof_ok(CODE_KEY, KID, "worker", claim())
    assert not knock_claim_proof_ok(CODE_KEY, OTHER_KID, "worker", claim())
    assert not knock_claim_proof_ok(CODE_KEY, KID, "client", claim())
    assert not knock_claim_proof_ok(bytes(32), KID, "worker", claim())
    assert not knock_claim_proof_ok(CODE_KEY, KID, "worker", claim(host_name="other"))


def response_body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "v": 1,
        "name": "mac-mini",
        "kind": "worker",
        "pool": "default",
        "presets_count": 3,
        "token": ISSUED,
        "pair_secret": PAIRED,
        "server_nonce": SERVER_NONCE,
        "mac": WANT_RESPONSE,
    }
    body.update(over)
    return body


def check(body: Any, *, kind: str = "worker", window: str = WINDOW) -> bool:
    return verify_knock_response(
        CODE_KEY,
        knock_id=KID,
        window_id=window,
        kind=kind,
        host_name="mac-mini",
        worker_nonce=WORKER_NONCE,
        body=body,
    )


def test_verify_response_needs_the_mac_and_the_ready_kind():
    assert check(response_body())
    assert not check(response_body(), kind="client")
    assert not check(response_body(), window="fedcba9876543210")
    assert not check(response_body(token="another-token"))
    assert not check(response_body(name="other"))
    assert not check(response_body(presets_count=4))
    assert not check(response_body(presets_count=True))
    assert not check(response_body(pool=None))
    assert not check(response_body(pair_secret="nope"))
    assert not check(response_body(server_nonce="x"))
    assert not check(response_body(mac="00" * 32))
    body = response_body()
    del body["mac"]
    assert not check(body)
    assert not check(None)


LONE = "\udc80"  # 짝 없는 서로게이트 — UTF-8 로 인코딩되지 않는다


def outcome(fn: Any, *args: Any, **kw: Any) -> Any:
    """부른 결과, 예외가 나면 그 종류 이름(빨강이 단언에서 보이게)."""
    try:
        return fn(*args, **kw)
    except Exception as e:  # noqa: BLE001 — 시험이 예외를 값으로 읽는다
        return type(e).__name__


@pytest.mark.parametrize("field", ["token", "name", "pool"])
def test_verify_response_is_false_not_an_exception_for_a_lone_surrogate(field):
    """P3 1라운드 MED: 서버(또는 위장 서버)가 보낸 응답의 어느 칸에 UTF-8 로 인코딩되지 않는
    문자열이 있어도 검증은 예외 없이 False 다. 기기는 그 값을 MAC 에 넣기 전에 거른다."""
    assert outcome(check, response_body(**{field: f"mac{LONE}mini"})) is False


def test_verify_response_is_false_for_a_lone_surrogate_in_its_own_inputs():
    """기기 자신의 값(호스트 이름은 OS 가 준 것이라 서로게이트가 섞일 수 있다)에 있어도 False."""
    assert (
        outcome(
            verify_knock_response,
            CODE_KEY,
            knock_id=KID,
            window_id=WINDOW,
            kind="worker",
            host_name=f"mac{LONE}",
            worker_nonce=WORKER_NONCE,
            body=response_body(),
        )
        is False
    )


@pytest.mark.parametrize(
    "body",
    [
        claim(host_name=f"mac{LONE}"),
        claim(window_id=f"{WINDOW[:-1]}{LONE}"),
        claim(worker_nonce=LONE),
        claim(proof=LONE),
        {"v": 1},
        None,
    ],
    ids=["host_name", "window_id", "worker_nonce", "proof", "missing-keys", "not-an-object"],
)
def test_server_claim_proof_check_is_false_not_an_exception_for_any_body(body):
    """서버의 claim 증명 검사도 바깥 본문을 MAC 에 넣는다. 꼴 검사를 건너뛰고 불러도 예외 없이
    False 다."""
    assert outcome(knock_claim_proof_ok, CODE_KEY, KID, "worker", body) is False


@pytest.mark.parametrize(
    "over",
    [{"window_id": LONE}, {"kind": LONE}, {"pool": LONE}, {"proof": LONE}, {"state": LONE}],
    ids=["window_id", "kind", "pool", "proof", "state"],
)
def test_verify_ready_is_false_not_an_exception_for_a_lone_surrogate(over):
    assert outcome(verify_knock_ready, CODE_KEY, KID, NONCE, ready(**over)) is False
    assert outcome(verify_knock_ready, CODE_KEY, KID, f"{NONCE[:-1]}{LONE}", ready()) is False


# ── LF43 TXT ────────────────────────────────────────────────────────────────


def test_lf43_knock_txt_has_exactly_the_six_keys_and_fits_a_packet():
    """키는 정확히 `v · id · name · os · ver · role`(이 순서), 항목마다 255 바이트 이하, 가장 긴
    값으로도 패킷이 512 바이트 이하다(변이 `knock-txt-extra-key` 가 여기서 빨개진다)."""
    t = txt(host_name="mac-mini.local")
    assert list(t) == ["v", "id", "name", "os", "ver", "role"] == list(KNOCK_TXT_KEYS)
    assert t == {
        "v": "1",
        "id": KID,
        "name": "mac-mini",
        "os": "macos",
        "ver": "0.15.0",
        "role": "worker",
    }
    assert SECRET not in "".join(t.values())
    widest = {
        "host_name": "\U0001d538" * 64 + "-" + "a" * 70,
        "os_name": "macos",
        "version": "9" * 32,
        "role": "client",
    }
    t = txt(**widest)
    assert list(t) == list(KNOCK_TXT_KEYS)
    assert all(len(f"{k}={v}".encode()) <= 255 for k, v in t.items())
    inst = knock_instance_name(knock_instance_label("a" * 200, KID))
    packet = encode_knock_response(inst, t)
    assert len(packet) <= MAX_PACKET
    assert len(knock_goodbye(inst, t)) <= MAX_PACKET
    got = knocks_from_records(records_of(packet))
    assert [k.knock_id for k in got] == [KID]


def test_knock_txt_refuses_values_outside_the_wire():
    with pytest.raises(ValueError):
        knock_txt(SECRET, host_name="m", os_name="macos", version="1", role="worker")
    with pytest.raises(ValueError):
        txt(os_name="windows")
    with pytest.raises(ValueError):
        txt(version="0.15 beta")
    with pytest.raises(ValueError):
        txt(role="admin")


def test_knock_response_is_ptr_then_txt_with_the_spec_ttls_and_no_srv_or_a():
    inst = knock_instance_name(knock_instance_label("mac-mini", KID))
    assert inst == "mac-mini-0c066f._rcm-knock._tcp.local."
    rs = records_of(encode_knock_response(inst, txt()))
    assert [(r.rtype, r.name, r.ttl) for r in rs] == [
        (TYPE_PTR, KNOCK_SERVICE, TTL_PTR),
        (TYPE_TXT, inst, TTL_OTHER),
    ]
    assert rs[0].data == inst
    assert rs[1].data == (
        "v=1",
        f"id={KID}",
        "name=mac-mini",
        "os=macos",
        "ver=0.15.0",
        "role=worker",
    )
    bye = records_of(knock_goodbye(inst, txt()))
    assert [(r.rtype, r.ttl) for r in bye] == [(TYPE_PTR, 0), (TYPE_TXT, 0)]
    assert bye[1].data == rs[1].data
    legacy = encode_knock_response(inst, txt(), query_id=0x1234)
    assert struct.unpack("!H", legacy[:2])[0] == 0x1234


# ── LF42 호스트 이름 ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "host",
    ["맥미니", "my mac book", "chan's mac", "a" * 70, "한" * 40 + "-pc", "mac.mini.local", ""],
)
def test_lf42_odd_host_names_encode_within_one_label_and_one_packet(host):
    """한글 · 공백 · 작은따옴표 · 64 바이트 넘는 이름: 인코딩에 예외가 없고 512 바이트 안,
    인스턴스 라벨은 63 바이트 이하, 라벨은 `clean_pair_label` 규칙(비면 `rcm`)이다."""
    label = knock_instance_label(host, KID)
    assert len(label.encode()) <= 63
    assert label.endswith("-" + knock_short(KID))
    stem = label[: -len(knock_short(KID)) - 1]
    clean = clean_pair_label(host.split(".", 1)[0])
    assert stem == "rcm" if not clean else clean.startswith(stem)
    assert PAIR_NAME_RE.fullmatch(label)
    t = txt(host_name=host)
    packet = encode_knock_response(knock_instance_name(label), t)
    assert len(packet) <= MAX_PACKET
    got = knocks_from_records(records_of(packet))
    assert len(got) == 1 and got[0].knock_id == KID
    assert got[0].name == clean_knock_name(host.split(".", 1)[0])
    assert clean_pair_label(got[0].name) == clean


# ── LF31 깨진 필드 ──────────────────────────────────────────────────────────


# P6 GAP E-f2: `clean_line` 의 고정 목록 밖에서 보이지 않는 글자. 범주 Cf(soft hyphen · 태그 ·
# interlinear annotation · 몽골 모음 구분자)와, 범주는 글자 · 기호 · 결합 표시지만 화면에 아무것도
# 그리지 않는 채움 · 변이 선택자. 이것들이 남으면 「mac<U+00AD>mini」 가 다른 기기 이름과 똑같아
# 보이고, 채움 문자만으로 된 이름은 빈칸처럼 보인다(T15 표시 위장)
INVISIBLE = (
    "\u00ad",  # soft hyphen
    "\U000e0000",  # 태그 영역 시작(미할당, 무시 기본값)
    "\U000e0001",  # 언어 태그
    "\U000e0041",  # 태그 라틴 대문자 A
    "\U000e007f",  # 태그 끝
    "\ufff9",  # interlinear annotation anchor
    "\ufffa",
    "\ufffb",
    "\u3164",  # 한글 채움
    "\uffa0",  # 반각 한글 채움
    "\u115f",  # 한글 초성 채움
    "\u1160",  # 한글 중성 채움
    "\u2800",  # 점자 빈칸
    "\u034f",  # 결합 문자소 결합자
    "\u17b4",  # 크메르 내재 모음
    "\u180e",  # 몽골 모음 구분자
    "\u180b",  # 몽골 자유 변이 선택자
    "\ufe00",  # 변이 선택자 1
    "\ufe0f",  # 변이 선택자 16
    "\U000e0100",  # 변이 선택자 보충 17
    "\U000e01ef",  # 변이 선택자 보충 256
)


def assert_clean(name: str) -> None:
    assert len(name) <= 64
    assert not set(name) & BIDI_AND_CONTROL
    assert not set(name) & set(INVISIBLE)
    assert all(unicodedata.category(ch) not in {"Cc", "Cf", "Cs"} for ch in name)
    assert name == name.strip()


def test_lf31_hostile_names_are_cleaned_when_written_and_when_read():
    """이름 5,000자 · 제어 · bidi · 보이지 않는 글자: 만든 TXT 와 읽은 행의 이름 모두 그런 글자가
    없는 64 코드 포인트 이하(변이 `knock-name-not-cleaned` · `knock-name-keeps-invisible` 가 여기서
    빨개진다)."""
    hostile = "‮evil\x1b[31m\x00​" + "".join(INVISIBLE) + "x" * 5000
    t = txt(host_name=hostile)
    assert list(t) == list(KNOCK_TXT_KEYS)
    assert_clean(t["name"])
    assert t["name"].startswith("evil[31m")
    assert len(f"name={t['name']}".encode()) <= 255
    inst = "evil-0c066f._rcm-knock._tcp.local."
    # 보이지 않는 글자 스물한 개가 66 바이트라 `name=` 항목이 255 바이트 안에 들게 줄였다
    raw = "‮evil\x1b[31m⁦" + "".join(INVISIBLE) + "y" * 150
    assert len(f"name={raw}".encode()) <= 255
    rec = [
        Record(KNOCK_SERVICE, TYPE_PTR, 120, inst),
        Record(inst, TYPE_TXT, 120, ("v=1", f"id={KID}", f"name={raw}", "os=macos")),
    ]
    got = knocks_from_records(rec)
    assert len(got) == 1
    assert_clean(got[0].name)
    assert got[0].name == ("evil[31m" + "y" * 150)[:64]


@pytest.mark.parametrize("ch", INVISIBLE, ids=[f"U+{ord(c):04X}" for c in INVISIBLE])
def test_gap_e_f2_invisible_characters_leave_the_name_when_written_and_when_read(ch):
    """P6 GAP E-f2 · T15: 보이지 않는 글자 하나가 끼면 다른 기기 이름과 똑같아 보인다. 쓸 때
    (`knock_txt`)와 읽을 때(`read_knock_txt` · 패킷에서 `knocks_from_records`) 모두 그 글자를
    지워 「mac<글자>mini」 는 「macmini」 다. 그 글자만으로 된 이름은 지운 뒤 비므로 빈 이름이다
    (변이 `knock-name-keeps-invisible` 가 여기서 빨개진다)."""
    assert clean_knock_name(f"mac{ch}mini") == "macmini"
    assert txt(host_name=f"mac{ch}mini")["name"] == "macmini"
    assert txt(host_name=ch * 3)["name"] == ""
    assert txt(host_name=f" {ch} {ch} ")["name"] == ""
    read = read_knock_txt(["v=1", f"id={KID}", f"name=mac{ch}mini"])
    assert read is not None and read["name"] == "macmini"
    read = read_knock_txt(["v=1", f"id={KID}", f"name={ch}{ch}"])
    assert read is not None and read["name"] == ""
    inst = "m-0c066f._rcm-knock._tcp.local."
    item = f"name=mac{ch}mini".encode()
    packet = raw_answer(KNOCK_SERVICE, inst, [*knock_items()[:2], item, *knock_items()[3:]])
    got = knocks_from_records(records_of(packet))
    assert [k.name for k in got] == ["macmini"]


def test_gap_n1_knock_instance_is_cleaned_like_a_name_and_capped():
    """P6 GAP N-1: `Knock.instance` 는 받은 DNS 이름(UTF-8 이 아닌 바이트는 U+FFFD)이다. 소비자
    (서버 로그 · 웹 목록)가 쓰는 칸이므로 읽을 때 이름과 같은 규칙으로 제어 · bidi · 보이지 않는
    글자를 지우고, DNS 이름 상한 255 바이트로 자른다. TXT 와 짝짓는 것은 정리 전의 이름이다."""
    hostile = "\u202eevil\x1b[2j" + "".join(INVISIBLE) + "\u200b-0c066f._rcm-knock._tcp.local."
    rec = [
        Record(KNOCK_SERVICE, TYPE_PTR, 120, hostile),
        Record(hostile, TYPE_TXT, 120, tuple(i.decode() for i in knock_items())),
    ]
    got = knocks_from_records(rec)
    assert len(got) == 1 and got[0].knock_id == KID
    assert got[0].instance == "evil[2j-0c066f._rcm-knock._tcp.local."
    # 패킷으로 온 제어 바이트 · UTF-8 아닌 바이트 · bidi · soft hyphen 이 든 라벨
    label = "\u202ebox\x07\u00ad".encode() + b"\xff-0c066f"
    service = labels(KNOCK_SERVICE)
    name = bytes([len(label)]) + label + service
    txt_rdata = b"".join(bytes([len(i)]) + i for i in knock_items())
    packet = struct.pack("!6H", 0, 0x8400, 0, 2, 0, 0)
    packet += service + struct.pack("!HHIH", TYPE_PTR, CLASS_IN, 120, len(name)) + name
    packet += name + struct.pack("!HHIH", TYPE_TXT, CLASS_IN, 120, len(txt_rdata)) + txt_rdata
    got = knocks_from_records(records_of(packet))
    assert len(got) == 1
    assert got[0].instance == "box\ufffd-0c066f._rcm-knock._tcp.local."
    for k in got:
        assert not set(k.instance) & (BIDI_AND_CONTROL | set(INVISIBLE))
        assert all(unicodedata.category(ch) not in {"Cc", "Cf", "Cs"} for ch in k.instance)
    long_inst = "x" * 1000 + "._rcm-knock._tcp.local."
    got = knocks_from_records(
        [
            Record(KNOCK_SERVICE, TYPE_PTR, 120, long_inst),
            Record(long_inst, TYPE_TXT, 120, tuple(i.decode() for i in knock_items())),
        ]
    )
    assert len(got) == 1 and len(got[0].instance.encode()) <= 255


def test_lf31_broken_txt_items_are_dropped_without_an_exception():
    """255 바이트 넘는 항목 · UTF-8 아닌 항목 · 모르는 값은 버리고, 나머지로 행을 읽는다.
    예외는 없다."""
    inst = "m-0c066f._rcm-knock._tcp.local."
    rec = [
        Record(KNOCK_SERVICE, TYPE_PTR, 120, inst),
        Record(
            inst,
            TYPE_TXT,
            120,
            (
                "v=1",
                f"id={KID}",
                "name=" + "z" * 300,  # 255 바이트를 넘는 항목 — 깨진 항목
                "name=second",
                "os=windows",
                "ver=0.15 beta",
                "role=admin",
                "noequals",
                "\ud800=x",
            ),
        ),
    ]
    got = knocks_from_records(rec)
    assert got == [
        Knock(KID, "second", "", "", "", inst, gone=False),
    ]
    packet = raw_answer(KNOCK_SERVICE, inst, [*knock_items(name=b"\xff\xfe-bad"), b"os=\xc3"])
    got = knocks_from_records(records_of(packet))
    assert len(got) == 1 and got[0].name == "" and got[0].os == "macos"


def test_read_knock_txt_needs_v1_and_a_hex32_id():
    assert read_knock_txt(["v=1", f"id={KID}"]) == {
        "id": KID,
        "name": "",
        "os": "",
        "version": "",
        "role": "",
    }
    assert read_knock_txt(["v=2", f"id={KID}"]) is None
    assert read_knock_txt([f"id={KID}"]) is None
    assert read_knock_txt(["v=1", f"id={KID.upper()}"]) is None
    assert read_knock_txt(["v=1", "id=" + SECRET]) is None
    assert read_knock_txt(["v=1", "v=2", f"id={KID}", f"id={OTHER_KID}"])["id"] == KID
    assert read_knock_txt([]) is None


# ── LF18 다른 서비스는 knock 이 아니다 ─────────────────────────────────────


def test_lf18_answers_of_other_services_are_never_knocks():
    """(a) `_airplay._tcp` · `_http._tcp` 답, (b) 다른 코디네이터의 `_rcm._tcp` 답, (c) knock 을
    모르는 0.14.2 서버의 답 — TXT 가 knock 꼴이어도 셋 다 `knocks_from_records` 에 없다
    (변이 `knock-records-accept-rcm-service` 가 여기서 빨개진다)."""
    assert [k.knock_id for k in knocks_from_records(records_of(knock_packet()))] == [KID]
    for service in ("_airplay._tcp.local.", "_http._tcp.local."):
        inst = f"mac-mini-0c066f.{service}"
        assert knocks_from_records(records_of(raw_answer(service, inst, knock_items()))) == []
    coordinator = encode_response(
        "build-02._rcm._tcp.local.",
        "build-02.local.",
        8787,
        ["192.0.2.20"],
        {"v": "1", "id": KID, "name": "build-02", "os": "macos", "ver": "1", "role": "worker"},
    )
    assert knocks_from_records(records_of(coordinator)) == []
    old_server = encode_response(
        "macmini._rcm._tcp.local.",
        "macmini.local.",
        8787,
        ["192.0.2.10"],
        {"v": "0.14.2", "name": "macmini", "lanes": "2"},
    )
    assert knocks_from_records(records_of(old_server)) == []


def test_knocks_from_records_marks_a_goodbye_and_keeps_the_first_of_one_id():
    gone = knocks_from_records(records_of(knock_packet(ttl=False)))
    assert len(gone) == 1 and gone[0].gone is True
    alive = knocks_from_records(records_of(knock_packet()))
    assert alive[0].gone is False
    assert alive[0] == Knock(
        KID,
        "mac-mini",
        "macos",
        "0.15.0",
        "worker",
        "mac-mini-0c066f._rcm-knock._tcp.local.",
    )
    twice = records_of(knock_packet()) + records_of(knock_packet("other-host"))
    assert [k.name for k in knocks_from_records(twice)] == ["mac-mini"]
    # TXT 없는 PTR 은 읽지 않는다
    assert (
        knocks_from_records([Record(KNOCK_SERVICE, TYPE_PTR, 120, "x._rcm-knock._tcp.local.")])
        == []
    )


# ── 질의 판정 ───────────────────────────────────────────────────────────────

INSTANCE = "mac-mini-0c066f._rcm-knock._tcp.local."


@pytest.mark.parametrize(
    ("name", "qtype", "want"),
    [
        (KNOCK_SERVICE, TYPE_PTR, True),
        (KNOCK_SERVICE, TYPE_ANY, True),
        (KNOCK_SERVICE.upper(), TYPE_PTR, True),
        (INSTANCE, TYPE_TXT, True),
        (INSTANCE, TYPE_ANY, True),
        (INSTANCE, TYPE_SRV, False),
        (KNOCK_SERVICE, TYPE_TXT, False),
        (SERVICE, TYPE_PTR, False),
        (SERVICE, TYPE_ANY, False),
        ("other-0c066f._rcm-knock._tcp.local.", TYPE_TXT, False),
        ("mac-mini.local.", TYPE_A, False),
    ],
)
def test_should_answer_knock_matrix(name, qtype, want):
    assert should_answer_knock([Question(name, qtype)], INSTANCE) is want


@pytest.mark.parametrize(
    ("questions", "want"),
    [
        ([(SERVICE, TYPE_PTR)], True),
        ([(SERVICE, TYPE_ANY)], True),
        ([(SERVICE.upper(), TYPE_PTR)], True),
        ([("macmini.local.", TYPE_A), (SERVICE, TYPE_PTR)], True),
        ([("macmini._rcm._tcp.local.", TYPE_SRV)], False),
        ([("macmini._rcm._tcp.local.", TYPE_TXT)], False),
        ([("macmini._rcm._tcp.local.", TYPE_ANY)], False),
        ([("macmini.local.", TYPE_A)], False),
        ([("macmini.local.", TYPE_ANY)], False),
        ([(SERVICE, TYPE_SRV)], False),
        ([(KNOCK_SERVICE, TYPE_PTR)], False),
        ([], False),
    ],
)
def test_asks_for_service_counts_only_service_ptr_and_any(questions, want):
    assert asks_for_service([Question(n, t) for n, t in questions]) is want
