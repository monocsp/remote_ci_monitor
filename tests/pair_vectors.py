"""M13 PR1 — 공유 벡터 `tests/vectors/pairing/pairing.json` 을 Python 에서 다시 만드는 도구.

벡터는 Python 쪽 짝짓기 함수(`core/pairing.py` · `client.py` · `remote_worker.py` ·
`pair_state.py`)가 실제로 내는 답이다. 이 모듈이 그 답을 그 함수들로 계산해 `build()` 가 하나의
문서로 돌려주고, `tests/test_pairing_vectors_m13.py` 가 파일이 `build()` 와 바이트까지 같은지 본다
(벡터가 낡으면 빨갛다). Rust 는 같은 파일을 먹는다(`pairing.rs` · `gate.rs` · `pair_state.rs` 의
cargo 시험). 두 구현이 한 표를 먹으니 갈라지면 어느 쪽이든 빨갛다.

L17 — 비밀처럼 보이는 글을 쓰지 않는다. 키는 `0b` 를 되풀이한 시험 값이고 칸 이름은 `k` · `want`
이다. 다시 쓰려면 이 파일을 실행한다.

    ./.venv/bin/python tests/pair_vectors.py          # 파일을 다시 쓴다
    ./.venv/bin/python tests/pair_vectors.py --check  # 낡았으면 종료 1
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from remote_ci_monitor import client as cl
from remote_ci_monitor import pair_state as ps
from remote_ci_monitor import remote_worker as rw
from remote_ci_monitor.core import pairing as cp

ROOT = Path(__file__).resolve().parents[1]
VECTOR = ROOT / "tests" / "vectors" / "pairing" / "pairing.json"

#: 시험 입력만 — 실제 키는 운영체제 난수다(L17)
PAIR_KEY = bytes.fromhex("0b" * 32)
PAIR_ID = "00112233445566778899aabbccddeeff"
OTHER_ID = "ffeeddccbbaa99887766554433221100"
NONCE = "ab" * 32
OTHER_NONCE = "cd" * 32
DIALED = "http://192.0.2.10:8787"
NOW = 1764115200
RAND = bytes.fromhex("0011223344556677")
SESSION = "00" * 15 + "01"
BODY_SENT = b'{"worker_session_id": "x", "jobs": []}'
BODY_OTHER = b'{"worker_session_id": "x", "jobs": [1]}'


def _flip(mac: str) -> str:
    """마지막 글자 하나만 바꾼다(소문자 hex 로 남는다)."""
    return mac[:-1] + ("0" if mac[-1] != "0" else "1")


def _enc_rows() -> list[dict[str, Any]]:
    rows = [
        ("empty-list", []),
        ("one-empty-string", [""]),
        ("hello-ab", ["rcm-hello-v1", "ab"]),
        ("hangul", ["rcm-pair-request-v1", "worker", "빌드-01"]),
        ("four-byte-char", ["x", "😀", "𝒳"]),
        ("embedded-nul-and-newline", ["a\u0000b", "c\nd"]),
        ("long-field", ["l" * 300]),
    ]
    return [{"id": i, "fields": f, "want": cp.enc(*f).hex()} for i, f in rows]


def _mac_rows() -> list[dict[str, Any]]:
    rows = [
        ("short-key", PAIR_KEY[:16], "rcm-hello-v1", ["a", "b"]),
        ("key-32", PAIR_KEY, "rcm-hello-v1", [PAIR_ID, NONCE, DIALED, "1.2.3"]),
        ("hangul-fields", PAIR_KEY, cp.LABEL_REGISTER, ["빌드-01", "", "😀"]),
        (
            "key-longer-than-a-block",
            bytes.fromhex("0b" * 100),
            "rcm-pair-reject-v1",
            ["POST", "/x"],
        ),
        ("key-exactly-a-block", bytes.fromhex("0b" * 64), "rcm-pair-reject-v1", ["POST", "/x"]),
        ("no-fields", PAIR_KEY, "rcm-hello-v1", []),
    ]
    return [
        {"id": i, "k": k.hex(), "label": label, "fields": f, "want": cp.pair_mac(k, label, *f)}
        for i, k, label, f in rows
    ]


def _derive_rows() -> list[dict[str, Any]]:
    out = []
    for i, key, pid in (
        ("example", PAIR_KEY, PAIR_ID),
        ("other-id", PAIR_KEY, OTHER_ID),
        ("range-key", bytes(range(32)), PAIR_ID),
        ("long-key", bytes.fromhex("0b" * 100), PAIR_ID),
    ):
        k = cp.derive_pair_secret(key, pid)
        out.append(
            {
                "id": i,
                "k": key.hex(),
                "pair_id": pid,
                "want": k.hex(),
                "text": cp.format_pair_secret(pid, k),
            }
        )
    return out


def _parse_secret_rows() -> list[dict[str, Any]]:
    good = cp.format_pair_secret(PAIR_ID, cp.derive_pair_secret(PAIR_KEY, PAIR_ID))
    texts = [
        ("good", good),
        ("upper-hex", good.upper()),
        ("short-id", good[1:]),
        ("short-mac", good[:-1]),
        ("no-colon", good.replace(":", "")),
        ("two-colons", good + ":00"),
        ("trailing-newline", good + "\n"),
        ("empty", ""),
        ("non-hex", good[:-1] + "g"),
    ]
    out = []
    for i, t in texts:
        parsed = cp.parse_pair_secret(t)
        out.append(
            {"id": i, "text": t, "want": None if parsed is None else [parsed[0], parsed[1].hex()]}
        )
    return out


def _register_rows() -> list[dict[str, Any]]:
    k = cp.derive_pair_secret(PAIR_KEY, PAIR_ID)
    c = cp.make_challenge(PAIR_KEY, PAIR_ID, NOW, RAND)
    out = []
    for i, kk, pid, challenge, session in (
        ("example", k, PAIR_ID, c, SESSION),
        ("other-session", k, PAIR_ID, c, "11" * 16),
        ("empty-session", k, PAIR_ID, c, ""),
        ("other-id", k, OTHER_ID, c, SESSION),
    ):
        out.append(
            {
                "id": i,
                "k": kk.hex(),
                "pair_id": pid,
                "challenge": challenge,
                "session": session,
                "want": cp.register_proof_mac(kk, pid, challenge, session),
            }
        )
    return out


_CANONICAL = [
    "http://192.0.2.10",
    "HTTP://Build-01.Local.:8787/x?y",
    "https://rcm.example.ts.net",
    "http://[::ffff:192.0.2.10]:8787",
    "http://[fe80::1%en0]:8787",
    "http://192.0.2.010:8787",
    "ftp://h",
    "http://u:p@h",
    "http://h:0",
    "http://h:65535",
    "http://h:65536",
    "http://h:99999999999999999999",
    "http://[::1.2.3.4]:80",
    "http://[::102:304]:80",
    "http://[2001:DB8:0:0:0:0:0:1]:8787",
    "http://[2001:db8:0:0:1:0:0:1]",
    "http://[2001:db8:0:1:0:0:0:1]",
    "http://[0:0:0:0:0:0:0:0]",
    "http://[1:0:0:0:0:0:0:0]",
    "http://[0:0:0:0:0:0:0:1]",
    "http://[1:0:3:4:5:6:7:0]",
    "http://[1:2:3:4:5:6:7:8]:9",
    "http://[::1]",
    "http://[::1",
    "http://::1",
    "http://[1.2.3.4]:80",
    "http://[::ffff:1.2.3.4%x]:80",
    "http://[fe80::1%25en0]:80",
    "http://example.com.",
    "http://EXAMPLE.COM:8787",
    "http://h:8787?x#f",
    "http://h#frag",
    "http://h:abc",
    "http://h:",
    "http://h:0080",
    "http://",
    "",
    "http:///x",
    "http:h",
    "h:80",
    "http://a_b.local:80",
    "http://-x-:1",
    "http://h ost",
    "http://1.2.3",
    "http://256.1.1.1",
    "http://1.2.3.4.",
    "http://0.0.0.0:1",
    "http://127.0.0.1:8787/",
    "http://192.0.2.10:8787@h",
    "https://[::1]:443",
    "HTTPS://H",
    "http://h\tost",
    "http://ho\nst:80",
    "http://h:1:2",
    "http://..",
    "http://a..b:80",
    "http://\u00e9.example:80",
    # 닫는 대괄호 뒤 · 여는 대괄호 앞 글자(Python 3.11.4+ urlsplit 이 거절한다)
    "http://[::1]x:80",
    "http://[::1]x",
    "http://[::1]]:80",
    "http://a[::1]:80",
    "http://[::1]:80:90",
    "http://[v1.x]:80",
    "http://[::1]:80/x]",
]


def _canonical_rows() -> list[dict[str, Any]]:
    return [{"url": u, "want": cp.canonical_dialed(u)} for u in _CANONICAL]


def _hello_rows() -> list[dict[str, Any]]:
    k = cp.derive_pair_secret(PAIR_KEY, PAIR_ID)
    c = cp.make_challenge(PAIR_KEY, PAIR_ID, NOW, RAND)
    c2 = cp.make_challenge(PAIR_KEY, PAIR_ID, NOW + 1, RAND)
    good = cp.hello_mac(k, PAIR_ID, NONCE, DIALED, c)

    def body(**kw: Any) -> str:
        doc = {"v": 1, "challenge": c, "mac": good}
        doc.update(kw)
        return json.dumps(doc)

    refused = json.dumps({"error": "x", "code": "host_not_this_server"})
    mac_key = '"mac": "'
    rows: list[tuple[str, int, str | None]] = [
        ("ok", 200, body()),
        ("wrong-mac", 200, body(mac=_flip(good))),
        ("v-is-2", 200, body(v=2)),
        ("v-is-true", 200, body(v=True)),
        ("v-is-float-one", 200, body().replace('"v": 1,', '"v": 1.0,')),
        ("v-is-string-one", 200, body(v="1")),
        ("no-v", 200, json.dumps({"challenge": c, "mac": good})),
        ("challenge-malformed", 200, body(challenge="1.2.3")),
        ("challenge-not-text", 200, body(challenge=5)),
        ("challenge-swapped-for-another-valid-one", 200, body(challenge=c2)),
        ("mac-upper", 200, body(mac=good.upper())),
        ("mac-63", 200, body(mac=good[:-1])),
        ("mac-not-text", 200, body(mac=None)),
        ("body-array", 200, json.dumps([1, 2])),
        ("body-null", 200, "null"),
        ("body-not-json", 200, "<html>"),
        ("body-unparsed", 200, None),
        ("dup-v-last-wins-ok", 200, body().replace('"v": 1,', '"v": 2, "v": 1,')),
        ("dup-v-last-wins-bad", 200, body().replace('"v": 1,', '"v": 1, "v": 2,')),
        (
            "dup-mac-last-wins-ok",
            200,
            body().replace(mac_key, f'{mac_key}{_flip(good)}", {mac_key}'),
        ),
        (
            "dup-mac-last-wins-bad",
            200,
            body().replace(mac_key, f'{mac_key}{good}", {mac_key}{_flip(good)}", "x": "'),
        ),
        ("421-refused-address", 421, refused),
        ("421-other-code", 421, json.dumps({"code": "x"})),
        ("421-code-not-text", 421, json.dumps({"code": 5})),
        ("421-body-array", 421, json.dumps(["host_not_this_server"])),
        ("421-unparsed", 421, None),
        ("status-0", 0, None),
        ("status-199", 199, None),
        ("status-201", 201, body()),
        ("status-301", 301, None),
        ("status-400", 400, None),
        ("status-404", 404, None),
        ("status-429", 429, None),
        ("status-500", 500, None),
        ("status-503-with-ok-body", 503, body()),
        ("status-599", 599, None),
        ("status-600", 600, None),
    ]
    out = []
    for i, status, raw in rows:
        doc: Any
        if raw is None:
            doc = None
        else:
            try:
                doc = json.loads(raw)
            except ValueError:
                doc = None
        out.append(
            {
                "id": i,
                "status": status,
                "body_raw": raw,
                "k": k.hex(),
                "pair_id": PAIR_ID,
                "nonce": NONCE,
                "dialed": DIALED,
                "want": cp.classify_hello(status, doc, k, PAIR_ID, NONCE, DIALED),
            }
        )
    return out


def _reject_rows() -> list[dict[str, Any]]:
    k = cp.derive_pair_secret(PAIR_KEY, PAIR_ID)
    other_k = cp.derive_pair_secret(PAIR_KEY, OTHER_ID)
    sha = cp.body_sha256(BODY_SENT)
    sha_empty = cp.body_sha256(b"")
    path = "/worker/register"

    def mac(status: int, code: str, reason: str, nonce: str = NONCE, sent: str = sha) -> str:
        return cp.pair_reject_mac(k, "POST", path, status, code, reason, nonce, sent)

    def doc403(**kw: Any) -> str:
        d = {
            "error": "pairing proof rejected (bad_mac)",
            "code": "pair_proof_invalid",
            "reason": "bad_mac",
            "pair_reject_mac": mac(403, "pair_proof_invalid", "bad_mac"),
        }
        d.update(kw)
        return json.dumps(d)

    good = mac(403, "pair_proof_invalid", "bad_mac")
    mac_key = '"pair_reject_mac": "'
    rows: list[tuple[str, bytes, int, str, str, str]] = [
        ("good-403", k, 403, doc403(), NONCE, sha),
        (
            "good-401-no-code-no-reason",
            k,
            401,
            json.dumps({"error": "no", "pair_reject_mac": mac(401, "", "")}),
            NONCE,
            sha,
        ),
        (
            "good-empty-body-hash",
            k,
            403,
            json.dumps({"code": "c", "pair_reject_mac": mac(403, "c", "", sent=sha_empty)}),
            NONCE,
            sha_empty,
        ),
        (
            "code-not-text-counts-as-empty",
            k,
            403,
            json.dumps({"code": 5, "reason": ["x"], "pair_reject_mac": mac(403, "", "")}),
            NONCE,
            sha,
        ),
        ("other-nonce", k, 403, doc403(), OTHER_NONCE, sha),
        ("other-sent-body", k, 403, doc403(), NONCE, cp.body_sha256(BODY_OTHER)),
        ("other-key", other_k, 403, doc403(), NONCE, sha),
        ("other-status", k, 409, doc403(), NONCE, sha),
        ("mac-first-32-only", k, 403, doc403(pair_reject_mac=good[:32] + "0" * 32), NONCE, sha),
        ("mac-63", k, 403, doc403(pair_reject_mac=good[:-1]), NONCE, sha),
        ("mac-upper", k, 403, doc403(pair_reject_mac=good.upper()), NONCE, sha),
        ("mac-not-text", k, 403, doc403(pair_reject_mac=7), NONCE, sha),
        (
            "no-mac-key",
            k,
            403,
            json.dumps({"code": "pair_proof_invalid", "reason": "bad_mac"}),
            NONCE,
            sha,
        ),
        ("body-array", k, 403, json.dumps([good]), NONCE, sha),
        ("code-changed-by-a-middlebox", k, 403, doc403(code="other"), NONCE, sha),
        ("reason-changed-by-a-middlebox", k, 403, doc403(reason="expired"), NONCE, sha),
        # 같은 키가 두 번이면 `json.loads` 는 뒤의 값을 쓴다
        (
            "dup-mac-last-wins-ok",
            k,
            403,
            doc403().replace(mac_key, f'{mac_key}{_flip(good)}", {mac_key}'),
            NONCE,
            sha,
        ),
        (
            "dup-mac-last-wins-bad",
            k,
            403,
            doc403().replace(mac_key, f'{mac_key}{good}", {mac_key}{_flip(good)}", "x": "'),
            NONCE,
            sha,
        ),
        (
            "dup-code-last-wins",
            k,
            403,
            doc403().replace('"code": "pair', '"code": "other", "code": "pair'),
            NONCE,
            sha,
        ),
    ]
    out = []
    for i, key, status, raw, nonce, sent in rows:
        want = cp.verify_pair_reject(
            key, "POST", path, status, json.loads(raw), nonce, sent_body_sha256=sent
        )
        out.append(
            {
                "id": i,
                "k": key.hex(),
                "method": "POST",
                "path": path,
                "status": status,
                "body_raw": raw,
                "nonce": nonce,
                "sent_sha256": sent,
                "want": want,
            }
        )
    return out


def _finishing(reason: str | None, n: int) -> str:
    said: list[str] = []
    stub = SimpleNamespace(
        _lock=threading.Lock(),
        _observers=[None] * n,
        finishing=reason,
        _pair_warn=lambda key, text: said.append(text),
    )
    rw.RemoteWorker._say_finishing(stub)  # type: ignore[arg-type]
    return said[0]


def _sentence_rows() -> list[dict[str, Any]]:
    d = DIALED
    rows: list[dict[str, Any]] = []

    def hello(i: str, verdict: str, status: int) -> None:
        h = cl.Hello(verdict, status, d)
        rows.append(
            {
                "id": i,
                "fn": "hello",
                "verdict": verdict,
                "status": status,
                "dialed": d,
                "want": cl.hello_sentence(h),
            }
        )

    hello("hello-mismatch", "mismatch", 200)
    hello("hello-refused-address", "refused_address", 421)
    hello("hello-unavailable-status", "unavailable", 503)
    hello("hello-unavailable-no-answer", "unavailable", 0)
    hello("hello-other", "other", 200)
    hello("hello-other-redirect", "other", 301)

    def pair(i: str, kind: str, **kw: Any) -> None:
        rows.append(
            {
                "id": i,
                "fn": "pair",
                "kind": kind,
                "dialed": d,
                "args": kw,
                "want": rw.pair_sentence(kind, d, **kw),
            }
        )

    pair("j6", "J6")
    pair("j6-unproved", "J6'")
    pair("j7", "J7")
    pair("j7-once-1", "J7-once", n=1)
    pair("j7-once-2", "J7-once", n=2)
    pair("j7-unproved", "J7'")
    pair("j8-expired", "J8", why="expired")
    pair("j8-reused", "J8", why="reused")
    pair("j9", "J9", pool="linux")
    pair("j9-pool-with-spaces", "J9", pool="li nux")
    pair("j9-pool-null", "J9", pool=None)
    pair("j9-pool-too-long", "J9", pool="p" * 65)
    pair("j9-unproved", "J9'", pool="linux")
    pair("j9-unproved-bad-pool", "J9'", pool="-x")
    pair("j12-unproved", "J12'")
    pair("j13-plain", "J13", status=400, code="bad_request", error="no such pool")
    pair("j13-no-code-no-error", "J13", status=422, code=None, error=None)
    pair("j13-empty-code", "J13", status=409, code="", error="")
    pair(
        "j13-control-characters",
        "J13",
        status=400,
        code="co\u001bde\u0007",
        error="line one\nline\ttwo \u202eevil\u202c \u200bzero\u2028sep \u0085nel \x7f del\u00a0",
    )
    pair("j13-code-only-controls", "J13", status=400, code="\u001b\u0007", error="x")
    pair("j13-long-error", "J13", status=400, code="c" * 100, error="e" * 300)
    pair("j13-hangul", "J13", status=500, code="오류", error="서버가 거절했다 😀")

    rows.append({"id": "a2-none", "fn": "text", "want": rw.A2_NONE})
    rows.append({"id": "a2-several", "fn": "text", "want": rw.A2_SEVERAL})
    for reason in ("token_rejected", "proof_bad_mac", "pool_mismatch", "fenced"):
        rows.append(
            {
                "id": f"finishing-{reason}",
                "fn": "finishing",
                "reason": reason,
                "n": 2,
                "want": _finishing(reason, 2),
            }
        )
    return rows


def _number(v: float) -> int | float:
    return int(v) if float(v) == int(v) else v


def _constants() -> dict[str, int | float]:
    names = {
        cl: (
            "PAIR_HELLO_DEADLINE_SECONDS",
            "PAIR_RESPONSE_MAX_BYTES",
            "PAIR_REHELLO_SECONDS",
            "PAIR_RESOLVE_RECHECK_SECONDS",
            "PAIR_RESOLVE_DEADLINE_SECONDS",
            "PAIR_HELLO_BACKOFF_START",
            "PAIR_HELLO_BACKOFF_MAX",
        ),
        rw: (
            "PAIR_RETRY_START_SECONDS",
            "PAIR_RETRY_MAX_SECONDS",
            "PAIR_BAD_MAC_LIMIT",
            "PAIR_BAD_MAC_RETRY_SECONDS",
            "PAIR_WARN_REPEAT_SECONDS",
            "PAIR_DISCOVERY_MAX",
        ),
        ps: ("PAIR_STATE_REFRESH_SECONDS", "PAIR_STATE_WARN_SECONDS"),
    }
    return {n: _number(getattr(mod, n)) for mod, ns in names.items() for n in ns}


# ── 상태 파일 ───────────────────────────────────────────────────────────────

#: 한 번의 시험이 쓰는 pair_id — 파일 이름이 된다
STATE_PAIR_ID = PAIR_ID

#: 프로세스(run) 하나가 차례로 하는 일. 모든 run 이 같은 `data_dir` 을 쓴다. 단계마다 시각을
#: 정하고 끝에 파일 바이트를 적는다. 두 번째 run 은 첫 run 이 남긴 `last_terminal` 을 이어받는다
STATE_RUNS: list[dict[str, Any]] = [
    {
        "pid": 4242,
        "created_at": "2026-01-01T00:00:00Z",
        "process_start": "linux:123456",
        "steps": [
            {"op": "start", "at": "2026-01-05T10:00:00Z"},
            {
                "op": "update",
                "at": "2026-01-05T10:00:05Z",
                "fields": {
                    "dialed": DIALED,
                    "server_identity": "failing",
                    "reason": "hello_bad_mac",
                },
            },
            {
                "op": "update",
                "at": "2026-01-05T10:00:10Z",
                "fields": {"server_identity": "verified", "reason": None},
            },
            {"op": "session", "at": "2026-01-05T10:00:10Z", "id": SESSION},
            {"op": "registered", "at": "2026-01-05T10:00:11Z"},
            {
                "op": "update",
                "at": "2026-01-05T10:01:11Z",
                "fields": {
                    "registration": "retrying",
                    "reason": "token_rejected",
                    "reject_verified": False,
                },
            },
            {"op": "terminal", "at": "2026-01-05T10:02:00Z", "reason": "token_rejected"},
            {"op": "close", "at": "2026-01-05T10:02:01Z", "code": 0, "reason": "token_rejected"},
        ],
    },
    {
        "pid": 4343,
        "created_at": "2026-01-05T10:04:00Z",
        "process_start": None,
        "steps": [
            {"op": "start", "at": "2026-01-05T10:05:00Z"},
            {
                "op": "update",
                "at": "2026-01-05T10:05:01Z",
                "fields": {"dialed": DIALED, "server_identity": "verified"},
            },
            {"op": "registered", "at": "2026-01-05T10:05:02Z"},
            {"op": "session", "at": "2026-01-05T10:05:03Z", "id": SESSION},
            # 빈 세션 id 는 `session_tag` 를 null 로 둔다(Python `if session_id`)
            {"op": "session", "at": "2026-01-05T10:05:04Z", "id": ""},
            {"op": "close", "at": "2026-01-05T10:05:05Z", "code": 0, "reason": "stopped"},
        ],
    },
]


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def play_state(data_path: Path, runs: list[dict[str, Any]]) -> list[list[str]]:
    """`PairStateWriter` 로 `runs` 를 차례로 하고 단계마다 파일 글을 모은다(run 마다 한 목록)."""
    out: list[list[str]] = []
    path = ps.state_path(data_path, STATE_PAIR_ID)
    for run in runs:
        clock = {"now": _at(run["created_at"])}

        def wall(clock: dict[str, datetime] = clock) -> datetime:
            return clock["now"]

        w = ps.PairStateWriter(
            data_path,
            STATE_PAIR_ID,
            now_fn=wall,
            pid=run["pid"],
            process_start=run["process_start"],
        )
        files: list[str] = []
        for step in run["steps"]:
            clock["now"] = _at(step["at"])
            op = step["op"]
            if op == "start":
                w.start(thread=False)
            elif op == "update":
                w.update(**step["fields"])
            elif op == "session":
                w.set_session(step["id"])
            elif op == "registered":
                w.registered()
            elif op == "terminal":
                w.terminal(step["reason"])
            elif op == "close":
                w.close(step["code"], step["reason"])
            else:
                raise ValueError(op)
            if op != "close":
                w.tick()
            files.append(path.read_text(encoding="utf-8"))
        out.append(files)
    return out


def _state() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="rcm-pair-vectors-") as tmp:
        files = play_state(Path(tmp) / "data", STATE_RUNS)
    runs = []
    for run, texts in zip(STATE_RUNS, files, strict=True):
        steps = [{**s, "file": t} for s, t in zip(run["steps"], texts, strict=True)]
        runs.append(
            {
                "pid": run["pid"],
                "created_at": run["created_at"],
                "process_start": run["process_start"],
                "steps": steps,
            }
        )
    return {"pair_id": STATE_PAIR_ID, "runs": runs}


_READ_TERMINAL = {"reason": "token_rejected", "at": "2026-01-05T10:02:00Z", "pid": 4242}


def _read_doc(**kw: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "v": 1,
        "pair_id": STATE_PAIR_ID,
        "last_terminal": _READ_TERMINAL,
    }
    doc.update(kw)
    return doc


def _read_rows() -> list[dict[str, Any]]:
    """손으로 고친 · 다른 도구가 쓴 상태 파일을 시작할 때 어떻게 읽나(`read_pair_state` 와
    `PairStateWriter.start` 의 `last_terminal` 옮기기). `v` 는 `!= 1` 로 보므로 `1.0` ·
    `true` 도 받는다."""
    rows: list[tuple[str, str]] = [
        ("v-is-1", json.dumps(_read_doc())),
        ("v-is-1.0", json.dumps(_read_doc()).replace('"v": 1,', '"v": 1.0,')),
        ("v-is-true", json.dumps(_read_doc(v=True))),
        ("v-is-2", json.dumps(_read_doc(v=2))),
        ("v-is-string", json.dumps(_read_doc(v="1"))),
        ("v-is-1.5", json.dumps(_read_doc(v=1.5))),
        ("no-v", json.dumps({"pair_id": STATE_PAIR_ID, "last_terminal": _READ_TERMINAL})),
        ("other-pair-id", json.dumps(_read_doc(pair_id=OTHER_ID))),
        ("array", json.dumps([1])),
        ("not-json", "{"),
        (
            "dup-v-last-wins",
            json.dumps(_read_doc()).replace('"v": 1,', '"v": 2, "v": 1.0,'),
        ),
        (
            "terminal-reason-unknown",
            json.dumps(_read_doc(last_terminal={**_READ_TERMINAL, "reason": "stopped"})),
        ),
        ("terminal-not-an-object", json.dumps(_read_doc(last_terminal="x"))),
        ("no-terminal", json.dumps({"v": 1, "pair_id": STATE_PAIR_ID})),
    ]
    out = []
    with tempfile.TemporaryDirectory(prefix="rcm-pair-vectors-") as tmp:
        for i, (rid, text) in enumerate(rows):
            data = Path(tmp) / f"data{i}"
            path = ps.state_path(data, STATE_PAIR_ID)
            path.parent.mkdir(parents=True, mode=0o700)
            path.write_text(text, encoding="utf-8")
            path.chmod(0o600)
            status, _ = ps.read_pair_state(data, STATE_PAIR_ID)
            w = ps.PairStateWriter(
                data, STATE_PAIR_ID, now_fn=lambda: _at("2026-01-05T10:10:00Z"), pid=7
            )
            w.start(thread=False)
            carried = json.loads(path.read_text(encoding="utf-8"))["last_terminal"]
            out.append(
                {"id": rid, "text": text, "want_status": status, "want_last_terminal": carried}
            )
    return out


REDACT_URLS = (
    "http://192.0.2.10:8787",
    "http://192.0.2.10:8787/x",
    "http://alice@192.0.2.10:8787",
    "http://alice:secret@192.0.2.10:8787",
    "http://alice:pa/ss@h:8787",  # 비밀번호의 `/` — 첫 `/` 에서 끊으면 뒷부분이 남는다
    "http://alice:pa?ss@192.0.2.10:8787",
    "http://alice:pa#ss@192.0.2.10:8787",
    "http://alice:p@ss@192.0.2.10:8787",
    "http://alice:pa/ss/word@192.0.2.10:8787/x",
    "alice:pa/ss@192.0.2.10:8787",
)


def _redact_rows() -> list[dict[str, Any]]:
    """`redact_userinfo` — 로그 · 경고 키 · 상태 파일에 싣는 주소의 사용자 정보(M13 PR2)."""
    from remote_ci_monitor.client import redact_userinfo

    return [{"url": url, "want": redact_userinfo(url)} for url in REDACT_URLS]


def build() -> dict[str, Any]:
    return {
        "note": (
            "M13 PR1 shared vector — generated by tests/pair_vectors.py from the Python functions; "
            "keys are repeated 0b bytes (test values only)"
        ),
        "enc": _enc_rows(),
        "pair_mac": _mac_rows(),
        "derive_pair_secret": _derive_rows(),
        "parse_pair_secret": _parse_secret_rows(),
        "register_proof_mac": _register_rows(),
        "canonical_dialed": _canonical_rows(),
        "classify_hello": _hello_rows(),
        "verify_pair_reject": _reject_rows(),
        "sentences": _sentence_rows(),
        "constants": _constants(),
        "state": _state(),
        "state_read": _read_rows(),
        "redact_userinfo": _redact_rows(),
    }


def render() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=1) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        current = VECTOR.read_text(encoding="utf-8") if VECTOR.is_file() else ""
        if current != text:
            print(f"{VECTOR} is stale — run tests/pair_vectors.py", file=sys.stderr)
            return 1
        return 0
    VECTOR.parent.mkdir(parents=True, exist_ok=True)
    VECTOR.write_text(text, encoding="utf-8")
    print(f"wrote {VECTOR}")
    return 0


__all__ = ["VECTOR", "build", "play_state", "render"]

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
