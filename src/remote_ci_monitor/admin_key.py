"""관리자 계정의 SSH 키 한 줄을 `administrators_authorized_keys` 에 넣고 빼는 일(M17 §4.4, RH6 ·
RF1).

Windows OpenSSH 는 Administrators 그룹 계정의 키를
`%ProgramData%\\ssh\\administrators_authorized_keys`
에서만 읽는다. 이 파일은 승격해야 고칠 수 있고, 사용자 파일로 돌리면 승격 없이 도는 아무 프로세스나
키를 넣어 관리자 전체 토큰을 얻는다(UAC 우회). 그래서 **승격된 단계만** 쓴다 — 설치기의 승격 단계와
`rcm setup --apply-ssh-key` 가 이 모듈을 부른다.

받는 키는 승격 앞에 설치기가 메인에서 받아 **데이터로** 넘긴 것이다(RF1). 승격된 쪽은 사용자가 쓸
수 있는
파일의 내용을 믿지 않는다 — 키 줄은 `ssh-ed25519 <base64>` 한 줄뿐이고(옵션 · 따옴표 · 줄바꿈이
있으면
거절한다, WM160), 지문은 키에서 다시 계산해 넘어온 것과 맞춘다. 줄은 `restrict,pty,expiry-time` 으로
rcm 이 직접 만든다(만료는 30일, 결정 785). 파일에서 rcm 줄은 하나뿐이고 다른 줄은 바이트 그대로
둔다.
쓴 뒤에는 접근 목록을 SYSTEM · Administrators 로 상속 없이 다시 주고 **다시 읽어** 줄과 접근 목록을
확인한다. 어긋나면 실패다(WM176).

세계가 해야 하는 것: `read()`(문자열 또는 None), `write(text)`, `protect()`(접근 목록을 다시 줌),
`protected()`(읽은 접근 목록이 정확히 SYSTEM · Administrators 인가: True · False · None=못 읽음),
`now()`, `confirm(text)`(승격된 콘솔의 「이 키를 넣을까요」, 기본 예).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from . import winapi
from .core import sshfiles as sf

ADMIN_FILE = "administrators_authorized_keys"
#: 관리자 키 줄의 만료(일, 결정 785). 관리자가 아닌 계정의 `EXPIRY_DAYS`(7)와 다르다
EXPIRY_DAYS = 30
_SERVER = re.compile(r"[^\x00-\x1f\x7f\s]{1,300}")


@dataclass(frozen=True)
class Key:
    """승격 앞에 받아 데이터로 넘어온 키 — 사용자가 쓸 수 있는 곳에서 온 값이다."""

    public_key: str
    fingerprint: str
    server: str
    user: str
    pair_id: str


@dataclass
class Result:
    ok: bool = True
    lines: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    record: dict[str, str] | None = None
    """쓴 줄을 `installed.json` 의 `ssh.admin_key` 로 적을 값(13.9)"""
    declined: bool = False


def key_problem(key: Key) -> str | None:
    """키 줄이 받을 만하지 않은 까닭 한 줄(WM160). 키는 옵션 없는 `ssh-ed25519 <base64>` 한
    줄이다."""
    if not isinstance(key.public_key, str) or not sf.public_key_ok(key.public_key):
        return "the key is not a single ssh-ed25519 line without options"
    if sf.PAIR_ID_RE.fullmatch(key.pair_id or "") is None:
        return "the pairing id is not 32 hex digits"
    if sf.key_fingerprint(key.public_key) != key.fingerprint:
        return "the fingerprint is not the key's"
    if sf.USER_RE.fullmatch(key.user or "") is None:
        return "the account name is not one the main computer takes"
    if not isinstance(key.server, str) or _SERVER.fullmatch(key.server) is None:
        return "the main computer's address is not plain text"
    return None


def _iso(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def apply(
    world: Any, key: Key, previous_pair: str | None = None, previous_fingerprint: str | None = None
) -> Result:
    """키 줄 하나를 넣거나 바꾼다. 다른 줄은 바이트 그대로 둔다(WM167). 바꿀 줄은 기록한 짝 · 지문의
    것(없으면 같은 짝의 것)이고 CRLF 든 LF 든 그 줄의 범위를 `managed_span` 으로 찾는다(R3-4)."""
    res = Result()
    why = key_problem(key)
    if why is not None:  # mutcheck: win-admin-key-line-not-validated
        res.ok = False
        res.lines.append(f"the key was not written: {why}")
        return res
    if not world.confirm(
        f"Put this key into the administrators' key file?\n  fingerprint {key.fingerprint}\n"
        f"  main computer {key.server}\n  account {key.user}\n"
    ):
        res.ok = False
        res.declined = True
        res.lines.append("the key was not written: it was declined")
        return res
    now: datetime = world.now()
    expires = now + timedelta(days=EXPIRY_DAYS)
    line = sf.authorized_line(key.public_key, key.pair_id, expires)
    try:
        text = world.read() or ""
        span = (  # 짝이 달라도 rcm 줄은 하나뿐이다
            managed_span(text, previous_pair or key.pair_id, previous_fingerprint)
            or managed_span(text, key.pair_id)
            or managed_span(text)
        )
        if span is None:
            updated = sf.add_line(text, line)
        else:
            taken = text[span[0] : span[1]]
            eol = (
                chr(13) + chr(10)
                if taken.endswith(chr(13) + chr(10))
                else (chr(10) if taken.endswith(chr(10)) else "")
            )
            updated = text[: span[0]] + line + eol + text[span[1] :]
    except (OSError, ValueError) as e:  # 읽지 못했거나 UTF-8 이 아니다 — 아무것도 쓰지 않았다
        res.ok = False
        res.lines.append(
            f"cannot read the administrators' key file ({_why(e)}); nothing was written"
        )
        return res
    try:
        world.write(updated)
    except (OSError, ValueError) as e:
        res.ok = False
        if isinstance(e, winapi.MayHaveHappened):  # 썼는지 모른다 — 바뀌지 않았다고 말하지 않는다
            res.changed.append("may have written the rcm line into the administrators' key file")
        res.lines.append(f"cannot write the administrators' key file ({_why(e)})")
        return res
    # 쓴 것은 바로 장부에 — 뒤의 어떤 확인이 실패해도 바뀐 것은 바뀐 것이다(P-d, MED-2)
    res.changed.append("wrote the rcm line into the administrators' key file")
    try:
        world.protect()
        back = world.read() or ""
        guarded = world.protected()
    except (OSError, ValueError) as e:
        res.ok = False
        res.lines.append(
            f"the rcm line was written, but the key file cannot be checked afterwards ({_why(e)})"
        )
        return res
    if (previous_fingerprint or previous_pair) and previous_fingerprint != key.fingerprint:
        if managed_span(back, previous_pair, previous_fingerprint) is not None:
            res.ok = False
            res.lines.append("the previous rcm key line is still in the administrators' key file")
            return res
    if sf.find_line(back.replace(chr(13) + chr(10), chr(10)), key.pair_id) != line:
        res.ok = False
        res.lines.append("the rcm line is not in the administrators' key file after writing it")
    if guarded is not True:  # mutcheck: win-admin-key-acl-unchecked
        res.ok = False
        res.lines.append(
            "the administrators' key file does not belong to SYSTEM and Administrators alone "
            "after writing it"
            if guarded is False
            else "the access list of the administrators' key file cannot be read back"
        )
    if res.ok:
        res.lines.append("put the key into the administrators' key file")
        res.record = {
            "fingerprint": key.fingerprint,
            "pair_id": key.pair_id,
            "inserted_at": _iso(now),
            "expires_at": _iso(expires),
        }
    return res


def _why(error: BaseException) -> str:
    if isinstance(error, OSError):
        return error.strerror or str(error)
    return str(error) or type(error).__name__


def managed_span(
    text: str, pair_id: str | None = None, fingerprint: str | None = None
) -> tuple[int, int] | None:
    """기록한 짝 · 지문의 rcm 줄이 차지한 글자 범위 `[시작, 끝)`(그 줄의 줄바꿈까지). 줄은 LF 로
    나누고 줄 끝의 CR 은 그 줄의 줄바꿈으로 센다 — CRLF 로 저장된 줄도 알아본다(R4). 없으면 None."""
    start = 0
    for raw in text.split("\n"):
        end = start + len(raw)
        has_newline = end < len(text)
        body = raw[:-1] if raw.endswith("\r") else raw
        got = sf.parse_line(body)
        if (
            got is not None
            and (pair_id is None or got.pair_id == pair_id)
            and (fingerprint is None or sf.key_fingerprint(got.public_key) == fingerprint)
        ):
            return start, end + (1 if has_newline else 0)
        start = end + 1
    return None


def remove(world: Any, pair_id: str | None = None, fingerprint: str | None = None) -> Result:
    """rcm 줄만 뺀다 — 설치기를 다시 실행하면 남은 줄이 빠진다(WM157). 다른 줄은 바이트 그대로다.
    `pair_id` · `fingerprint` 가 있으면(기록한 것) 그 짝과 그 키의 줄만 뺀다 — rcm 처럼 보이는 첫
    줄이 아니다(MED-14). 뺀 줄이 아직 보이면 성공이 아니다."""
    res = Result()
    try:
        text = world.read()
        span = managed_span(text or "", pair_id, fingerprint)
        if text is not None and span is None and pair_id is not None and fingerprint is not None:
            if managed_span(text, pair_id) is not None:  # 같은 짝의 줄인데 다른 키다
                res.ok = False
                res.lines.append(
                    "the administrators' key file has a line of this pairing with another key; "
                    "rcm leaves it and keeps its record"
                )
                return res
        if text is None or span is None:
            res.lines.append("the administrators' key file has no rcm line")
            return res
        updated = text[: span[0]] + text[span[1] :]
    except (OSError, ValueError) as e:
        res.ok = False
        res.lines.append(
            f"cannot read the administrators' key file ({_why(e)}); nothing was changed"
        )
        return res
    try:
        world.write(updated)
    except (OSError, ValueError) as e:
        res.ok = False
        if isinstance(e, winapi.MayHaveHappened):
            res.changed.append("may have taken the rcm line out of the administrators' key file")
        res.lines.append(f"cannot change the administrators' key file ({_why(e)})")
        return res
    res.changed.append("took the rcm line out of the administrators' key file")
    try:
        world.protect()
        back = world.read() or ""
        guarded = world.protected()
    except (OSError, ValueError) as e:
        res.ok = False
        res.lines.append(
            f"the rcm line was taken out, but the key file cannot be checked afterwards ({_why(e)})"
        )
        return res
    if managed_span(back, pair_id, fingerprint) is not None or guarded is not True:
        res.ok = False
        res.lines.append("the rcm line could not be taken out of the administrators' key file")
        return res
    res.lines.append("took the rcm line out of the administrators' key file")
    return res
