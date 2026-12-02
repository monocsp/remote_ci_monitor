"""knock 와이어의 순수 계산(M5w · docs/m5w-workplan.md §4.2 · 결정 397 · 407 · 420).

입출력도 시계도 보지 않는다. 기기 비밀 · nonce · 코드는 부르는 쪽(기기의 `knock_client`, 서버의
`pairing`)이 만든다. 새 암호 계산은 없다. `core/pairing.py` 의 `enc` · `pair_mac` 위에 새 라벨만
더한다(F48).

- `knock_id_of`: 기기 비밀(hex 64자)에서 공개 이름표 knock id(hex 32자)를 파생한다(결정 420).
- 본문 꼴 검사: `POST /pair/knock` 신청, `POST /pair/knock/claim` 의 claim 과 mismatch 보고.
- MAC 셋: ready proof(서버 → 기기) · claim proof(기기 → 서버) · 응답 MAC(서버 → 기기)과 검증.
- mDNS TXT: 만들기(`knock_txt`) · 읽기(`read_knock_txt`) · 인스턴스 라벨 · 이름 정리.

기기 비밀 · 코드 · 코드 키 · 토큰은 어디에도 찍지 않는다. 부르는 쪽의 일이다.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from remote_ci_monitor.core.doctor import clean_text
from remote_ci_monitor.core.pairing import (
    PAIR_HOST_NAME_MAX,
    PAIR_ID_RE,
    PAIR_KINDS,
    PAIR_NAME_RE,
    WINDOW_ID_RE,
    _hex64,
    _is_one,
    _opt_text,
    clean_pair_label,
    enc,
    host_name_ok,
    pair_mac,
    parse_pair_secret,
    same_mac,
)
from remote_ci_monitor.core.progress import clean_line

#: 용도 라벨(§4.2 「새 라벨」 · §4.7 얼린 계약). `enc` 의 첫 필드다
KNOCK_ID_LABEL = "rcm-knock-id-v1"
KNOCK_READY_LABEL = "rcm-knock-ready-v1"
KNOCK_CLAIM_LABEL = "rcm-knock-claim-v1"
KNOCK_RESPONSE_LABEL = "rcm-knock-response-v1"

#: knock id 는 hex 32자(`PAIR_ID_RE` 꼴), 표지 `short` 는 그 앞 6자
KNOCK_ID_LENGTH = 32
KNOCK_SHORT_LENGTH = 6
#: 신청 본문 · TXT 의 `os` 와 `role` 값 집합
KNOCK_OS = ("macos", "linux", "wsl", "other")
KNOCK_ROLES = PAIR_KINDS
#: 신청 본문의 `version` · TXT 의 `ver`
KNOCK_VERSION_RE = re.compile(r"^[0-9A-Za-z.+-]{1,32}$")
KNOCK_VERSION_MAX = 32
#: 이름은 64 코드 포인트까지(교환의 `host_name` 상한과 같다)
KNOCK_NAME_MAX = PAIR_HOST_NAME_MAX
#: TXT 키는 정확히 이 여섯, 이 순서(§4.2 「TXT 키」)
KNOCK_TXT_KEYS = ("v", "id", "name", "os", "ver", "role")
KNOCK_TXT_VERSION = "1"
#: TXT 항목 하나의 상한(DNS 문자열 길이 바이트)
KNOCK_TXT_ITEM_MAX = 255
#: TXT `name` 값의 바이트 상한. 가장 긴 다른 값(라벨 63바이트 · `ver` 32자 · `os=macos` ·
#: `role=client`)과 함께여도 패킷이 512 바이트 안에 든다: 헤더 12 + PTR 120 + TXT 머리 97 +
#: 다른 TXT 항목 98 + `name=` 항목 머리 6 = 333, 512 − 333 = 179
KNOCK_TXT_NAME_MAX_BYTES = 179
#: 인스턴스 라벨 `<라벨>-<short>` 는 DNS 라벨 하나라 63바이트까지
KNOCK_INSTANCE_LABEL_MAX = 63
#: 읽은 인스턴스 이름의 바이트 상한(RFC 1035 §2.3.4 의 이름 상한, P6 GAP N-1)
KNOCK_INSTANCE_NAME_MAX = 255
KNOCK_FALLBACK_LABEL = "rcm"

#: 이름에서 `clean_line` 뒤에 한 번 더 지우는 글자(P6 GAP E-f2 · T15). `clean_line` 은 다른 입구도
#: 쓰므로 그대로 두고 knock 쪽에서 거른다. 범주 Cc · Cf · Cs(soft hyphen · 태그 · interlinear
#: annotation · 몽골 모음 구분자 등)는 범주로 지운다. 범주는 글자 · 기호 · 결합 표시인데 화면에
#: 아무것도 그리지 않는 채움 · 변이 선택자는 아래 범위로 지운다(Unicode 의 Default_Ignorable 가운데
#: Cf 가 아닌 것과 점자 빈칸). 남기면 「mac<U+00AD>mini」 가 다른 기기 이름과 똑같아 보이고, 채움
#: 문자만으로 된 이름은 빈칸처럼 보인다
_INVISIBLE_CATEGORIES = frozenset({"Cc", "Cf", "Cs"})
_INVISIBLE_RANGES = (
    (0x034F, 0x034F),  # 결합 문자소 결합자
    (0x115F, 0x1160),  # 한글 초성 · 중성 채움
    (0x17B4, 0x17B5),  # 크메르 내재 모음
    (0x180B, 0x180F),  # 몽골 자유 변이 선택자 · 모음 구분자
    (0x2800, 0x2800),  # 점자 빈칸
    (0x3164, 0x3164),  # 한글 채움
    (0xFE00, 0xFE0F),  # 변이 선택자
    (0xFFA0, 0xFFA0),  # 반각 한글 채움
    (0xE0000, 0xE0FFF),  # 태그 · 변이 선택자 보충 · 무시 기본값으로 예약된 영역
)

#: `enc` 가 MAC 칸에서 내는 예외. 짝 없는 서로게이트는 UTF-8 로 인코딩되지 않고(UnicodeEncodeError),
#: 문자열이 아닌 칸은 TypeError 다. 바깥 값을 MAC 에 넣는 검증 함수는 이 둘을 거짓으로 읽는다
_UNENCODABLE = (UnicodeEncodeError, TypeError)

_REQUEST_KEYS = frozenset({"v", "knock_secret", "host_name", "os", "version", "role", "nonce"})
_CLAIM_KEYS = frozenset({"v", "knock_secret", "window_id", "host_name", "worker_nonce", "proof"})
_MISMATCH_KEYS = frozenset({"v", "knock_secret", "window_id", "mismatch"})
_READY_KEYS = ("v", "state", "window_id", "kind", "pool", "proof")
_RESPONSE_KEYS = (
    "v",
    "name",
    "kind",
    "pool",
    "presets_count",
    "token",
    "pair_secret",
    "server_nonce",
    "mac",
)


# ── knock id ───────────────────────────────────────────────────────────────


def knock_id_of(knock_secret: str) -> str:
    """knock id = `sha256(enc("rcm-knock-id-v1", knock_secret))` 의 소문자 hex 앞 32자(결정 420).

    knock id 는 공개 이름표이고, 그 값으로 기기 비밀을 만들 수는 없다."""
    return hashlib.sha256(enc(KNOCK_ID_LABEL, knock_secret)).hexdigest()[:KNOCK_ID_LENGTH]


def knock_short(knock_id: str) -> str:
    """양쪽 화면에 보이는 짧은 표지 — knock id 의 앞 6자."""
    return knock_id[:KNOCK_SHORT_LENGTH]


# ── 본문 꼴 검사 ────────────────────────────────────────────────────────────


def _secret_ok(v: Any) -> bool:
    return _hex64(v)


def _window_id_ok(v: Any) -> bool:
    return isinstance(v, str) and WINDOW_ID_RE.fullmatch(v) is not None


def version_ok(v: Any) -> bool:
    """`version`: `^[0-9A-Za-z.+-]{1,32}$`."""
    return isinstance(v, str) and KNOCK_VERSION_RE.fullmatch(v) is not None


def knock_request_ok(body: Any) -> bool:
    """`POST /pair/knock` 본문의 꼴(§4.2 「직접 신청」). 키 집합이 정확히
    `v · knock_secret · host_name · os · version · role · nonce` 여야 한다. `knock_id` 키가 있으면
    거짓이다. knock id 는 서버가 기기 비밀에서 파생한다."""
    return (
        isinstance(body, dict)
        and set(body) == _REQUEST_KEYS
        and _is_one(body["v"])
        and _secret_ok(body["knock_secret"])
        and host_name_ok(body["host_name"])
        and isinstance(body["os"], str)
        and body["os"] in KNOCK_OS
        and version_ok(body["version"])
        and isinstance(body["role"], str)
        and body["role"] in KNOCK_ROLES
        and _hex64(body["nonce"])
    )


def knock_claim_form(body: Any) -> str | None:
    """`POST /pair/knock/claim` 본문이 어느 꼴인가(§4.2 「claim」). `"claim"` 은 (가) 코드 키
    증명을 실은 claim, `"mismatch"` 는 (나) 기기가 코드가 다르다고 알리는 보고, 둘이 섞였거나 꼴이
    틀리면 None 이다(서버는 창을 찾기 전에 400 `bad_knock_request` 로 답한다)."""
    if not isinstance(body, dict):
        return None
    keys = set(body)
    if keys == _CLAIM_KEYS:
        ok = (
            _is_one(body["v"])
            and _secret_ok(body["knock_secret"])
            and _window_id_ok(body["window_id"])
            and host_name_ok(body["host_name"])
            and _hex64(body["worker_nonce"])
            and _hex64(body["proof"])
        )
        return "claim" if ok else None
    if keys == _MISMATCH_KEYS:
        ok = (
            _is_one(body["v"])
            and _secret_ok(body["knock_secret"])
            and _window_id_ok(body["window_id"])
            and body["mismatch"] is True
        )
        return "mismatch" if ok else None
    return None


# ── MAC 셋 ──────────────────────────────────────────────────────────────────


def knock_ready_proof(
    code_key: bytes, knock_id: str, nonce: str, window_id: str, kind: str, pool: str | None
) -> str:
    """ready 답의 `proof` — 서버가 코드를 안다는 증명. 기기가 claim proof 를 보내기 **전에**
    받는다(결정 397). `pool` 이 None 이면 빈 문자열."""
    return pair_mac(code_key, KNOCK_READY_LABEL, knock_id, nonce, window_id, kind, _opt_text(pool))


def knock_claim_proof(
    code_key: bytes, knock_id: str, window_id: str, kind: str, host_name: str, worker_nonce: str
) -> str:
    """claim 의 `proof` — 기기가 코드를 보내지 않고 코드 키로 만든 증명(m5tc 301 과 같은 규칙)."""
    return pair_mac(code_key, KNOCK_CLAIM_LABEL, knock_id, window_id, kind, host_name, worker_nonce)


def knock_response_mac(
    code_key: bytes,
    *,
    knock_id: str,
    window_id: str,
    kind: str,
    host_name: str,
    worker_nonce: str,
    server_nonce: str,
    name: str,
    pool: str | None,
    presets_count: int | None,
    token: str,
    pair_secret: str,
) -> str:
    """claim 200 의 `mac` — 두 nonce 와 전체 페이로드를 덮는다. null 칸은 빈 문자열."""
    return pair_mac(
        code_key,
        KNOCK_RESPONSE_LABEL,
        knock_id,
        window_id,
        kind,
        host_name,
        worker_nonce,
        server_nonce,
        name,
        _opt_text(pool),
        _opt_text(presets_count),
        token,
        pair_secret,
    )


def _pool_ok(kind: str, pool: Any) -> bool:
    """worker 창에는 풀 이름이 있고 client 창에는 없다(교환 응답 검사와 같은 규칙)."""
    if kind == "worker":
        return isinstance(pool, str) and PAIR_NAME_RE.fullmatch(pool) is not None
    return pool is None


def verify_knock_ready(code_key: bytes, knock_id: str, nonce: str, body: Any) -> bool:
    """기기가 claim 하기 **전에** 보는 ready 답 검사(§4.2 「기기의 검증」). 꼴이 맞고 `proof` 가
    자기 코드 키로 계산한 값과 같을 때만 참이다. 거짓이면 기기는 claim proof 를 보내지 않는다.
    예외는 내지 않는다(인코딩되지 않는 값도 거짓)."""
    if not isinstance(body, dict) or any(k not in body for k in _READY_KEYS):
        return False
    if not _is_one(body["v"]) or body["state"] != "ready":
        return False
    window_id, kind, pool = body["window_id"], body["kind"], body["pool"]
    if not _window_id_ok(window_id) or kind not in KNOCK_ROLES or not _pool_ok(kind, pool):
        return False
    try:
        want = knock_ready_proof(code_key, knock_id, nonce, window_id, kind, pool)
    except _UNENCODABLE:
        return False
    return same_mac(body["proof"], want)


def knock_claim_proof_ok(code_key: bytes, knock_id: str, kind: str, body: Any) -> bool:
    """서버의 claim 증명 검사. `body` 는 `knock_claim_form` 이 `"claim"` 이라고 한 본문이어야 하고,
    그렇지 않으면 여기서도 거짓이다(꼴 검사를 건너뛰고 불러도 예외가 나지 않는다). `knock_id` 는
    본문의 기기 비밀에서 파생한 값, `kind` 는 그 창의 kind 다."""
    if knock_claim_form(body) != "claim":
        return False
    try:
        want = knock_claim_proof(
            code_key, knock_id, body["window_id"], kind, body["host_name"], body["worker_nonce"]
        )
    except _UNENCODABLE:
        return False
    return same_mac(body["proof"], want)


def verify_knock_response(
    code_key: bytes,
    *,
    knock_id: str,
    window_id: str,
    kind: str,
    host_name: str,
    worker_nonce: str,
    body: Any,
) -> bool:
    """기기가 저장하기 **전에** 보는 claim 200 검사(§4.2 「기기의 검증」). `kind` 는 ready 답의
    kind 다. 하나라도 어긋나면 거짓이고, MAC 이 틀린 것과 같이 다룬다. 어떤 응답에도 예외 없이
    bool 을 돌려준다. UTF-8 로 인코딩되지 않는 칸(짝 없는 서로게이트)도 거짓이다.

    꼴 검사는 `core.pairing.verify_exchange_response` 와 같은 규칙이다. 그 함수는 교환의 MAC
    라벨에 묶여 있어 knock MAC 으로는 부를 수 없다."""
    if not isinstance(body, dict) or any(k not in body for k in _RESPONSE_KEYS):
        return False
    if not _is_one(body["v"]) or body["kind"] != kind:
        return False
    name, pool, count = body["name"], body["pool"], body["presets_count"]
    if not isinstance(name, str) or not PAIR_NAME_RE.fullmatch(name):
        return False
    if not _pool_ok(kind, pool):
        return False
    if kind == "worker":
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            return False
    elif count is not None:
        return False
    token, secret = body["token"], body["pair_secret"]
    if not isinstance(token, str) or not token or parse_pair_secret(secret) is None:
        return False
    if not _hex64(body["server_nonce"]) or not _hex64(body["mac"]):
        return False
    try:
        want = knock_response_mac(
            code_key,
            knock_id=knock_id,
            window_id=window_id,
            kind=kind,
            host_name=host_name,
            worker_nonce=worker_nonce,
            server_nonce=body["server_nonce"],
            name=name,
            pool=pool,
            presets_count=count,
            token=token,
            pair_secret=secret,
        )
    except _UNENCODABLE:  # token 등에 짝 없는 서로게이트: MAC 이 틀린 것과 같다
        return False
    return hmac.compare_digest(body["mac"], want)


# ── 이름 · 인스턴스 라벨 ────────────────────────────────────────────────────


def _visible(ch: str) -> bool:
    cp = ord(ch)
    if unicodedata.category(ch) in _INVISIBLE_CATEGORIES:
        return False
    return not any(lo <= cp <= hi for lo, hi in _INVISIBLE_RANGES)


def _drop_invisible(text: str) -> str:
    """`clean_line` 이 남긴 보이지 않는 글자를 지우고 앞뒤 공백을 다시 걷는다. 채움 문자를 지운 뒤
    공백만 남으면 빈 문자열이다."""
    return "".join(ch for ch in text if _visible(ch)).strip()


def clean_knock_name(text: Any) -> str:
    """TXT · 목록에 싣는 이름 — 제어 문자 · bidi 제어 · 폭 없는 글자(`clean_line`, F39)와 보이지
    않는 서식 문자 · 채움 · 변이 선택자(`_INVISIBLE_RANGES`, P6 GAP E-f2)를 지우고 64 코드
    포인트로 자른다. 지운 뒤 비면 빈 이름이다. 기기는 TXT 를 만들 때, 서버는 읽은 값을 표시하기
    전에 이 규칙으로 정리한다. None 은 빈 문자열이다."""
    if text is None:
        return ""
    return _drop_invisible(clean_line(str(text)))[:KNOCK_NAME_MAX]


def clean_knock_instance(text: Any) -> str:
    """읽은 knock 인스턴스 이름(`Knock.instance`)을 소비자(서버 로그 · 웹 목록)에 싣는 꼴로
    정리한다(P6 GAP N-1). 받은 DNS 이름은 UTF-8 이 아닌 바이트가 U+FFFD 로 읽힌 그대로라 제어 ·
    bidi 글자가 들 수 있다. 이름과 같은 규칙(`clean_line` + 보이지 않는 글자)으로 지우고 DNS 이름
    상한 `KNOCK_INSTANCE_NAME_MAX` 바이트로 자른다. 표시용이며 이 값으로 레코드를 짝짓지 않는다."""
    if text is None:
        return ""
    return _fit_bytes(_drop_invisible(clean_line(str(text))), KNOCK_INSTANCE_NAME_MAX)


def _fit_bytes(text: str, limit: int) -> str:
    """UTF-8 바이트가 `limit` 안에 들도록 뒤에서 코드 포인트 단위로 자른다."""
    text = text[:limit]  # 코드 포인트 하나는 1 바이트 이상이다. 긴 입력을 먼저 줄인다
    while len(text.encode("utf-8")) > limit:
        text = text[:-1]
    return text


def knock_instance_label(host_name: str, knock_id: str) -> str:
    """mDNS 인스턴스 라벨 `<라벨>-<short>`(§4.2 「mDNS 서비스」). 라벨은 호스트 이름 첫 조각의
    `clean_pair_label` 이고, `-<short>` 를 붙여도 DNS 라벨 하나(63바이트) 안에 들도록 자른다.
    `clean_pair_label` 은 `.` 을 남기는데, 라벨 안의 `.` 은 DNS 이름을 쪼개므로 `-` 로 바꾼다.
    남는 글자가 없으면(한글만 있는 이름 등) `rcm` 이다."""
    room = KNOCK_INSTANCE_LABEL_MAX - KNOCK_SHORT_LENGTH - 1
    first = str(host_name).split(".", 1)[0]
    label = clean_pair_label(first).replace(".", "-")[:room].rstrip("-")
    return f"{label or KNOCK_FALLBACK_LABEL}-{knock_short(knock_id)}"


# ── TXT ─────────────────────────────────────────────────────────────────────


def knock_txt(
    knock_id: str, *, host_name: str, os_name: str, version: str, role: str
) -> dict[str, str]:
    """기기의 knock TXT(§4.2 「TXT 키」). 키는 정확히 `v · id · name · os · ver · role` 이고 이
    순서다. 사용자 이름 · 경로 · 토큰 · 코드 · 기기 비밀은 싣지 않는다. 이름은 호스트 이름의 첫
    조각을 정리해 64 코드 포인트, `KNOCK_TXT_NAME_MAX_BYTES` 바이트 안으로 줄인다. 다른 값이
    꼴에 맞지 않으면 `ValueError` 다. 기기가 자기 값을 잘못 넘긴 것이다."""
    if not isinstance(knock_id, str) or PAIR_ID_RE.fullmatch(knock_id) is None:
        raise ValueError("knock id is not 32 lowercase hex characters")
    if os_name not in KNOCK_OS:
        raise ValueError(f"unknown os {os_name!r}")
    if not version_ok(version):
        raise ValueError("version does not match ^[0-9A-Za-z.+-]{1,32}$")
    if role not in KNOCK_ROLES:
        raise ValueError(f"unknown role {role!r}")
    first = str(host_name).split(".", 1)[0]
    name = _fit_bytes(clean_knock_name(first), KNOCK_TXT_NAME_MAX_BYTES)
    return {
        "v": KNOCK_TXT_VERSION,
        "id": knock_id,
        "name": name,
        "os": os_name,
        "ver": version,
        "role": role,
    }


def _txt_item_ok(item: Any) -> bool:
    """TXT 항목 하나가 읽을 만한가. 255 바이트를 넘거나, UTF-8 이 아니었던 바이트(디코더가 U+FFFD
    로 바꾼다)가 있거나, 인코딩할 수 없는 문자열이면 깨진 항목이다."""
    if not isinstance(item, str) or "�" in item:
        return False
    try:
        return len(item.encode("utf-8")) <= KNOCK_TXT_ITEM_MAX
    except UnicodeEncodeError:
        return False


def read_knock_txt(items: Iterable[Any]) -> dict[str, str] | None:
    """knock TXT 를 읽는다(§4.2 「읽기」). `v == "1"` 이고 `id` 가 hex 32자일 때만 dict
    `{id, name, os, version, role}`, 아니면 None. 깨진 항목과 모르는 키는 버리고, 같은 키가
    여러 번 오면 처음 것만 쓴다(RFC 6763 §6.4). 값은 다시 정리한다. 이름은 `clean_knock_name`,
    판은 정리 뒤 꼴이 맞을 때만, `os` · `role` 은 아는 값일 때만 싣고 아니면 빈 문자열이다.
    예외는 내지 않는다."""
    kv: dict[str, str] = {}
    for item in items:
        if not _txt_item_ok(item):
            continue
        key, sep, value = item.partition("=")
        if not sep or key not in KNOCK_TXT_KEYS or key in kv:
            continue
        kv[key] = value
    knock_id = kv.get("id", "")
    if kv.get("v") != KNOCK_TXT_VERSION or PAIR_ID_RE.fullmatch(knock_id) is None:
        return None
    version = clean_text(kv.get("ver", ""), KNOCK_VERSION_MAX)
    os_name = kv.get("os", "")
    role = kv.get("role", "")
    return {
        "id": knock_id,
        "name": clean_knock_name(kv.get("name", "")),
        "os": os_name if os_name in KNOCK_OS else "",
        "version": version if version_ok(version) else "",
        "role": role if role in KNOCK_ROLES else "",
    }


__all__ = [
    "KNOCK_CLAIM_LABEL",
    "KNOCK_ID_LABEL",
    "KNOCK_ID_LENGTH",
    "KNOCK_INSTANCE_NAME_MAX",
    "KNOCK_NAME_MAX",
    "KNOCK_OS",
    "KNOCK_READY_LABEL",
    "KNOCK_RESPONSE_LABEL",
    "KNOCK_ROLES",
    "KNOCK_SHORT_LENGTH",
    "KNOCK_TXT_ITEM_MAX",
    "KNOCK_TXT_KEYS",
    "KNOCK_TXT_NAME_MAX_BYTES",
    "KNOCK_VERSION_RE",
    "clean_knock_instance",
    "clean_knock_name",
    "knock_claim_form",
    "knock_claim_proof",
    "knock_claim_proof_ok",
    "knock_id_of",
    "knock_instance_label",
    "knock_ready_proof",
    "knock_request_ok",
    "knock_response_mac",
    "knock_short",
    "knock_txt",
    "read_knock_txt",
    "verify_knock_ready",
    "verify_knock_response",
    "version_ok",
]
