"""메인 교체의 순수 계층 (M9 PR3, `docs/m9-workplan.md` §4.3 · §4.4 · §4.6).

여기에는 입출력도 시계도 DB 도 없다 — 상태 이름, 관문 표, 옮길 파일 목록, 상자와 키 교환, 증명,
설정 다시 쓰기다. 난수와 시각은 부르는 쪽이 넘긴다(결정 311 의 순수 계층 규칙).
"""

from __future__ import annotations

import base64
import fnmatch
import hashlib
import hmac
import json
import os
import re
import secrets
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from remote_ci_monitor.core.pairing import enc, pair_mac, same_mac

# ── 상태 · 종류 ───────────────────────────────────────────────────────────────

KIND_HANDOVER = "handover"
KIND_MERGE = "merge"

OFFERED = "offered"
COPYING = "copying"
DRAINING = "draining"
SEALED = "sealed"
RETIRED = "retired"
PENDING = "pending"
MERGING = "merging"
STATES = (OFFERED, COPYING, DRAINING, SEALED, RETIRED, PENDING, MERGING)

#: `server_state` 의 열쇠들(§4.3 · §4.10)
KEY_HANDOVER = "handover"
KEY_HANDOVER_DONE = "handover_done"
KEY_HANDOVER_LAST = "handover_last"

#: 시간(초) — 리스 · 제안 · 살아난 B 를 보는 간격 · 은퇴 유예(§4.3 6 · §4.6)
LEASE_SECONDS = 120.0
OFFER_SECONDS = 600.0
HELLO_POLL_SECONDS = 30.0
GRACE_SECONDS = 30.0
#: `confirm` 이 `to_url` 에 보내는 hello 의 시한(§4.3 12)
CONFIRM_HELLO_SECONDS = 5.0

#: 점검 거절 코드 · 대상 자격 이유 · 끝난 까닭(§4.10)
REASON_UNPAIRED = "unpaired"
REASON_DOWN = "down"
REASON_BUSY = "busy"
CODE_ADMIN_CANCELLED = "admin_cancelled"
CODE_OFFER_EXPIRED = "offer_expired"
CODE_LEASE_EXPIRED = "lease_expired"
CODE_TARGET_LEFT = "target_left"
CODE_NO_HANDOVER = "no_handover"

#: 상자의 이름 · 라벨(§4.4)
BOX_KEY, BOX_SSH, BOX_CONFIG, BOX_SECRETS, BOX_CREDS = (
    "key_box",
    "ssh_box",
    "config_box",
    "secrets_box",
    "creds_box",
)
BOX_NAMES = (BOX_KEY, BOX_SSH, BOX_CONFIG, BOX_SECRETS, BOX_CREDS)
LABEL_BOX = "rcm-handover-box-v1"
LABEL_TAG = "rcm-handover-tag-v1"
LABEL_CONFIRM = "rcm-handover-confirm-v1"
LABEL_BOX_KEY = "rcm-handover-box-key-v1"

# ── 옮길 파일 ─────────────────────────────────────────────────────────────────

#: 평문 목록에서 빼는 것(§4.4 2) — 이름은 `data_dir` 아래 상대 경로의 첫 마디 · 마지막 마디다
HANDOVER_SKIP_TOP = ("workspaces", "mirrors", "handover")
HANDOVER_SKIP_NAMES = ("rcm.sqlite3*", "*.part", "*.tmp", ".manifest.json.tmp")
HANDOVER_SKIP_FILES = ("handed-over.json", "handover-in.json")
HANDOVER_SKIP_PREFIX = ".handover-"
#: 상자로만 가는 것 — 어떤 경로로도 평문 목록에 들어가지 않는다
SEALED_DATA_PATHS = ("pair.key", "ssh")
SHELF_TOP = "shelf"
BINARIES_TOP = "worker-binaries"


def is_sealed_path(rel: str) -> bool:
    """`pair.key` 와 `ssh/…` — 평문으로 나가면 안 되는 경로다."""
    parts = rel.split("/")
    return parts[0] in SEALED_DATA_PATHS


def is_skipped(rel: str) -> bool:
    """`HANDOVER_SKIP` 에 드는 상대 경로인가(§4.4 2)."""
    parts = rel.split("/")
    if (
        parts[0] in HANDOVER_SKIP_TOP or rel in HANDOVER_SKIP_FILES
    ):  # mutcheck: m9-skip-list-ignored
        return True
    if any(p.startswith(HANDOVER_SKIP_PREFIX) for p in parts):
        return True
    return any(fnmatch.fnmatchcase(parts[-1], pat) for pat in HANDOVER_SKIP_NAMES)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _walk(root: Path) -> Iterable[tuple[str, Path]]:
    """`root` 아래의 보통 파일 `(상대 경로, 절대 경로)` — 심링크는 따르지 않는다."""
    if not root.is_dir():
        return
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        for name in sorted(files):
            full = Path(base) / name
            if full.is_symlink() or not full.is_file():
                continue
            yield full.relative_to(root).as_posix(), full


def plain_file_index(
    data_dir: Path,
    *,
    shelf_dir: Path | None = None,
    worker_binaries_dir: Path | None = None,
) -> dict[str, Path]:
    """B 로 평문으로 옮길 파일 전부 — `상대 경로 → A 의 절대 경로`(§4.4 2 · 3 · 4).

    `data_dir` 의 모든 파일에서 `HANDOVER_SKIP` 과 `SEALED_DATA_PATHS` 를 뺀 것이다. 보관함과 워커
    바이너리 폴더가 `data_dir` 밖이면 그 폴더 전체를 `shelf/…` · `worker-binaries/…` 로 싣는다.
    받기 라우트는 이 함수의 결과만 쓴다 — 목록에 없는 경로는 어떤 이름으로도 나가지 않는다."""
    out: dict[str, Path] = {}
    outside: dict[str, Path] = {}
    if shelf_dir is not None and not _inside(shelf_dir, data_dir):
        outside[SHELF_TOP] = shelf_dir
    if worker_binaries_dir is not None and not _inside(worker_binaries_dir, data_dir):
        outside[BINARIES_TOP] = worker_binaries_dir
    for rel, full in _walk(data_dir):
        # mutcheck: m9-secrets-in-plain
        if is_sealed_path(rel) or is_skipped(rel) or rel.split("/")[0] in outside:
            continue
        out[rel] = full
    for top, folder in outside.items():
        for rel, full in _walk(folder):
            if is_skipped(rel) or is_sealed_path(rel):
                continue
            out[f"{top}/{rel}"] = full
    return dict(sorted(out.items()))


def plain_file_list(
    data_dir: Path,
    *,
    shelf_dir: Path | None = None,
    worker_binaries_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """`plain_file_index` 의 `[{path, size, mtime_ns}]` — `files?phase=` 가 주는 모양이다."""
    out: list[dict[str, Any]] = []
    for rel, full in plain_file_index(
        data_dir, shelf_dir=shelf_dir, worker_binaries_dir=worker_binaries_dir
    ).items():
        try:
            st = full.stat()
        except OSError:  # 목록을 만드는 사이에 사라졌다 — 없는 파일이다
            continue
        out.append({"path": rel, "size": st.st_size, "mtime_ns": st.st_mtime_ns})
    return out


# ── 키 교환(RFC 3526 의 2048비트 MODP 군) ─────────────────────────────────────

MODP_2048 = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74"
    "020BBEA63B139B22514A08798E3404DDEF9519B3CD3A431B302B0A6DF25F1437"
    "4FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF05"
    "98DA48361C55D39A69163FA8FD24CF5F83655D23DCA3AD961C62F356208552BB"
    "9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF695581718"
    "3995497CEA956AE515D2261898FA051015728E5A8AACAA68FFFFFFFFFFFFFFFF",
    16,
)
MODP_GENERATOR = 2


def new_dh_secret() -> int:
    """비밀 지수 — 256비트 난수다(§4.4). 0 이나 1 이 나오지 않게 아래를 막는다."""
    while True:
        a = secrets.randbits(256)
        if a > 1:
            return a


def dh_public(secret: int) -> int:
    return pow(MODP_GENERATOR, secret, MODP_2048)


def dh_public_ok(value: Any) -> bool:
    """받은 공개값이 `2 ≤ x ≤ p − 2` 인 정수인가(§4.4) — 아니면 거절한다."""
    return isinstance(value, int) and not isinstance(value, bool) and 2 <= value <= MODP_2048 - 2


def dh_shared(public: int, secret: int) -> int:
    return pow(public, secret, MODP_2048)


def box_key(k: bytes, handover_id: str, z: int) -> bytes:
    """`K_box = HMAC-SHA256(K, enc("rcm-handover-box-key-v1", id, z_hex))`(§4.4).

    K 만 아는 사람(짝짓기 교환을 엿본 사람)은 `z` 를 모르므로 이 키를 만들 수 없다."""
    return hmac.new(k, enc(LABEL_BOX_KEY, handover_id, format(z, "x")), hashlib.sha256).digest()


# ── 상자 ─────────────────────────────────────────────────────────────────────


class BoxError(ValueError):
    """상자의 꼬리표가 틀렸거나 모양이 깨졌다 — 평문을 돌려주지 않는다."""


def _stream(key: bytes, label: str, box_id: str, nonce_hex: str, length: int) -> bytes:
    out = bytearray()
    i = 0
    while len(out) < length:
        out += hmac.new(
            key, enc(LABEL_BOX, label, box_id, nonce_hex, str(i)), hashlib.sha256
        ).digest()
        i += 1
    return bytes(out[:length])


def _tag(key: bytes, label: str, box_id: str, nonce_hex: str, ciphertext_hex: str) -> str:
    return pair_mac(key, LABEL_TAG, label, box_id, nonce_hex, ciphertext_hex)


def seal_box(
    k_box: bytes, label: str, box_id: str, nonce: bytes, plaintext: bytes
) -> dict[str, str]:
    """작은 파일 묶음을 잠근다 — `{nonce, ct, tag}`(16진). `nonce` 는 부르는 쪽이 난수로 준다."""
    nonce_hex = nonce.hex()
    stream = _stream(k_box, label, box_id, nonce_hex, len(plaintext))
    ct = bytes(a ^ b for a, b in zip(plaintext, stream, strict=True))
    return {
        "nonce": nonce_hex,
        "ct": ct.hex(),
        "tag": _tag(k_box, label, box_id, nonce_hex, ct.hex()),
    }


def open_box(k_box: bytes, label: str, box_id: str, box: Mapping[str, Any]) -> bytes:
    """상자를 연다. 꼬리표를 **먼저** 본다 — 틀리면 평문을 만들지 않고 `BoxError`."""
    nonce_hex, ct_hex, tag = box.get("nonce"), box.get("ct"), box.get("tag")
    if not (isinstance(nonce_hex, str) and isinstance(ct_hex, str) and isinstance(tag, str)):
        raise BoxError("the box is malformed")
    # mutcheck: m9-key-box-tag-not-checked
    if not same_mac(tag, _tag(k_box, label, box_id, nonce_hex, ct_hex)):
        raise BoxError("the box tag does not match")
    try:
        ct = bytes.fromhex(ct_hex)
    except ValueError as e:
        raise BoxError("the box is malformed") from e
    stream = _stream(k_box, label, box_id, nonce_hex, len(ct))
    return bytes(a ^ b for a, b in zip(ct, stream, strict=True))


def pack_files(files: Mapping[str, bytes]) -> bytes:
    """`{이름: 바이트}` 를 상자에 넣을 한 덩어리로 — JSON, 값은 base64."""
    doc = {name: base64.b64encode(data).decode("ascii") for name, data in files.items()}
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()


def unpack_files(blob: bytes) -> dict[str, bytes]:
    try:
        doc = json.loads(blob.decode("utf-8"))
        return {str(k): base64.b64decode(v, validate=True) for k, v in doc.items()}
    except (ValueError, AttributeError, TypeError) as e:
        raise BoxError("the box content is malformed") from e


# ── 증명 ─────────────────────────────────────────────────────────────────────


def confirm_proof(pair_key: bytes, handover_id: str, to_url: str) -> str:
    """confirm 의 `proof` — B 가 `key_box` 를 열어 `pair.key` 를 가졌다는 증명(§4.3 12)."""
    return pair_mac(pair_key, LABEL_CONFIRM, handover_id, to_url)


def confirm_proof_ok(pair_key: bytes, handover_id: str, to_url: str, proof: Any) -> bool:
    return same_mac(proof, confirm_proof(pair_key, handover_id, to_url))


def retire_hash(secret: bytes) -> str:
    """은퇴 비밀 R 의 해시 — 행에는 이것만 적는다(§4.6)."""
    return hashlib.sha256(secret).hexdigest()


def retired_proof_ok(proof: Any, expected_hash: str) -> bool:
    """대기 B 가 파일의 `retired_proof`(R 의 16진)를 행의 `retire_hash` 와 견준다."""
    if not isinstance(proof, str) or not isinstance(expected_hash, str):
        return False
    try:
        raw = bytes.fromhex(proof)
    except ValueError:
        return False
    return hmac.compare_digest(retire_hash(raw), expected_hash)


# ── 행 ───────────────────────────────────────────────────────────────────────

ROW_VERSION = 2


def new_row(
    *,
    handover_id: str,
    target_name: str,
    target_pair_id: str | None,
    by: str,
    now: float,
    retire_hash_hex: str,
) -> dict[str, Any]:
    """`POST /api/handover` 가 만드는 `offered` 행(§4.3 1). 시각은 에포크 초다."""
    return {
        "v": ROW_VERSION,
        "kind": KIND_HANDOVER,
        "id": handover_id,
        "state": OFFERED,
        "target_name": target_name,
        "target_pair_id": target_pair_id,
        "to_url": None,
        "started_at": now,
        "by": by,
        "lease_until": now + LEASE_SECONDS,
        "offer_until": now + OFFER_SECONDS,
        "db_served_at": None,
        "target_unreachable": False,
        "prior_paused": None,
        "retire_hash": retire_hash_hex,
        "self_token_name": None,
        "preflight": None,
    }


def lease_expired(row: Mapping[str, Any], now: float) -> bool:
    until = row.get("lease_until")
    return isinstance(until, int | float) and now > until


def offer_expired(row: Mapping[str, Any], now: float) -> bool:
    until = row.get("offer_until")
    return row.get("state") == OFFERED and isinstance(until, int | float) and now > until


# ── 관문 표(§4.3 7) ───────────────────────────────────────────────────────────

PASS = "pass"
REFUSE = "refuse"
#: 은퇴 유예 중인 대상의 heartbeat — 응답에 `handover: {state: "retired", retired_proof}`
TARGET_RETIRED_HEARTBEAT = "target_retired_heartbeat"
#: 대기 B 에 A 의 자기 토큰으로 온 요청 — live 가 된 뒤 503 `handing_over`
SELF_TOKEN_LIVE = "self_token_live"

HANDING_OVER = "handing_over"
HANDED_OVER = "handed_over"


@dataclass(frozen=True)
class Verdict:
    """관문의 판정 — `pass` · `refuse`(status · code) · 두 특별 갈래."""

    kind: str
    status: int = 0
    code: str = ""


_PASS = Verdict(PASS)


def _refuse(status: int, code: str) -> Verdict:
    return Verdict(REFUSE, status, code)


_JOB_ID_RE = re.compile(r"^/jobs/(\d+)(/[a-z/-]+)?$")


def is_worker_path(path: str) -> bool:
    return path == "/worker" or path.startswith("/worker/")


def _api_write_allowed(
    state: str, method: str, path: str, job_uploading: Callable[[int], bool]
) -> bool:
    if state == DRAINING:
        if path == "/api/handover" or path.startswith("/api/handover/"):
            return True
        if method == "POST" and path == "/pair/hello":
            return True
        if method == "POST" and path == "/api/eta":
            return True
        m = _JOB_ID_RE.match(path)
        if not m:
            return False
        sub = m.group(2) or ""
        if method == "POST" and sub in ("/cancel", "/release-hold"):
            return True
        if (method, sub) in (("POST", "/tree/manifest"), ("PUT", "/tree")):
            return job_uploading(int(m.group(1)))
        return False
    if state == SEALED:
        if path == "/api/handover" or path.startswith("/api/handover/"):
            return True
        return method == "POST" and path == "/pair/hello"
    if state == PENDING:
        return method == "POST" and path in ("/api/handover/live", "/pair/hello")
    if state == MERGING:
        if method == "DELETE" and path == "/api/handover":
            return True
        if method == "POST" and path == "/pair/hello":
            return True
        m = _JOB_ID_RE.match(path)
        return bool(m and method == "POST" and (m.group(2) or "") == "/cancel")
    return True  # offered · copying — 그대로


def gate(
    state: str | None,
    method: str,
    path: str,
    *,
    is_target: bool = False,
    is_self_token: bool = False,
    job_uploading: Callable[[int], bool] = lambda _id: False,
) -> Verdict:
    """요청 하나가 교체 상태에서 어떻게 답받는지 — §4.3 7 의 표 한 곳이 정본이다.

    503 은 `/worker/*` 에만, 409 는 API 에만 쓴다. 예외는 교체 라우트(`/worker/handover/*`)가
    스스로 거절할 때다. `state` 가 `retired` 이고 `retired_mode` 가 아니면 은퇴 유예 30초다.
    은퇴 모드 서버(`retired.py`)는 `RETIRED` 로 같은 표를 쓴다."""
    if method == "HEAD":
        method = "GET"
    if state is None or state in (OFFERED, COPYING):
        return _PASS
    worker = is_worker_path(path)
    if state == RETIRED:
        if worker:
            if path == "/worker/heartbeat" and is_target:
                return Verdict(TARGET_RETIRED_HEARTBEAT)
            if path == "/worker/handover/confirm":
                return _PASS
            return _refuse(503, HANDED_OVER)
        if method == "GET" and path in ("/api/health", "/api/handover"):
            return _PASS
        return _refuse(503, HANDED_OVER)
    if state == PENDING:
        if worker:
            if is_self_token:
                return Verdict(SELF_TOKEN_LIVE)
            if path.startswith("/worker/handover/"):
                return _refuse(404, "not_found")
            return _refuse(503, HANDING_OVER)
        if method == "GET":
            return _PASS
        if _api_write_allowed(PENDING, method, path, job_uploading):
            return _PASS
        return _refuse(409, HANDING_OVER)
    if worker:
        if state == SEALED and not (
            path == "/worker/heartbeat" or path.startswith("/worker/handover/")
        ):
            # mutcheck: m9-worker-gate-409
            return _refuse(503, HANDING_OVER)
        return _PASS
    if method == "GET":
        return _PASS
    if _api_write_allowed(state, method, path, job_uploading):
        return _PASS
    return _refuse(409, HANDING_OVER)


def retired_mode_gate(method: str, path: str) -> Verdict:
    """은퇴 모드 서버의 표(`/worker/*` 와 API 는 503, 웹 경로의 GET 은 안내 쪽, confirm 은 증명)."""
    if method == "HEAD":
        method = "GET"
    if path == "/worker/handover/confirm":
        return _PASS
    if is_worker_path(path) or path.startswith("/api/") or path in ("/jobs", "/gc", "/reload"):
        return _refuse(503, HANDED_OVER)
    if method != "GET" or path.startswith(("/jobs/", "/pair")):
        return _refuse(503, HANDED_OVER)
    return _PASS


# ── B 의 server.toml 다시 쓰기(§4.4 「B 의 server.toml 다시 쓰기」) ──────────────────


def _toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return _toml_str(str(value))


_SECTION_RE = re.compile(r"^\s*\[")


def _section_span(lines: list[str], header: str) -> tuple[int, int] | None:
    """`[header]` 의 `(머리 줄, 끝 줄 다음)` — 없으면 None."""
    pat = re.compile(rf"^\s*\[{re.escape(header)}\]\s*(#.*)?$")
    for i, line in enumerate(lines):
        if pat.match(line):
            end = len(lines)
            for j in range(i + 1, len(lines)):
                if _SECTION_RE.match(lines[j]):
                    end = j
                    break
            return i, end
    return None


def _set_key(lines: list[str], span: tuple[int, int], key: str, value: str | None) -> None:
    """섹션 안의 `key = …` 한 줄을 바꾼다 — `value` 가 None 이면 지운다."""
    head, end = span
    pat = re.compile(rf"^\s*{re.escape(key)}\s*=")
    for i in range(head + 1, end):
        if pat.match(lines[i]):
            if value is None:
                del lines[i]
            else:
                lines[i] = f"{key} = {value}"
            return
    if value is not None:
        lines.insert(head + 1, f"{key} = {value}")


def _top_region(lines: list[str]) -> int:
    for i, line in enumerate(lines):
        if _SECTION_RE.match(line):
            return i
    return len(lines)


def _replace_include(lines: list[str], mapping: Mapping[str, str]) -> None:
    """최상위 `include = [...]` 의 각 항목을 `mapping` 으로 바꾼다 — 여러 줄이어도 한 줄로 쓴다."""
    top = _top_region(lines)
    start = next((i for i in range(top) if re.match(r"^\s*include\s*=", lines[i])), None)
    if start is None:
        return
    end = start
    depth = 0
    seen = False
    in_str = False
    for i in range(start, top):
        for ch in lines[i].split("=", 1)[1] if i == start else lines[i]:
            if ch == '"':
                in_str = not in_str
            elif not in_str:
                if ch == "[":
                    depth += 1
                    seen = True
                elif ch == "]":
                    depth -= 1
        end = i
        if seen and depth <= 0:
            break
    try:
        old = tomllib.loads("\n".join(lines[start : end + 1]))["include"]
    except (tomllib.TOMLDecodeError, KeyError):
        return
    new = [mapping.get(str(p), str(p)) for p in old]
    lines[start : end + 1] = ["include = [" + ", ".join(_toml_str(p) for p in new) + "]"]


def _replace_token_files(lines: list[str], mapping: Mapping[str, str]) -> None:
    """`[[repos]]` 의 `token_file` 을 저장소 이름으로 찾아 바꾼다."""
    i = 0
    while i < len(lines):
        if re.match(r"^\s*\[\[repos\]\]\s*(#.*)?$", lines[i]):
            j = i + 1
            while j < len(lines) and not _SECTION_RE.match(lines[j]):
                j += 1
            name = None
            for k in range(i + 1, j):
                m = re.match(r'^\s*name\s*=\s*"([^"]*)"', lines[k])
                if m:
                    name = m.group(1)
            if name in mapping:
                for k in range(i + 1, j):
                    if re.match(r"^\s*token_file\s*=", lines[k]):
                        lines[k] = f"token_file = {_toml_str(mapping[name])}"
            i = j
        else:
            i += 1


@dataclass(frozen=True)
class Rewritten:
    """`rewrite_server_toml` 의 결과 — 새 글과, B 에서 못 쓰는 `public_url`(있으면)."""

    text: str
    dropped_public_url: str | None


def _host_of(url: str) -> str:
    rest = url.split("://", 1)[-1].split("/", 1)[0].rsplit("@", 1)[-1]
    if rest.startswith("["):
        return rest[1:].split("]", 1)[0].lower()
    return rest.rsplit(":", 1)[0].lower() if rest.count(":") == 1 else rest.lower()


def rewrite_server_toml(
    text: str,
    *,
    to_url: str,
    port: int,
    data_dir: str,
    lanes: int,
    a_hosts: Sequence[str] = (),
    shelf_dir: str | None = None,
    worker_binaries_dir: str | None = None,
    includes: Mapping[str, str] | None = None,
    token_files: Mapping[str, str] | None = None,
) -> Rewritten:
    """A 의 `server.toml` 글을 B 의 것으로 — 프리셋 · 알림 · 프로브는 한 글자도 건드리지 않는다.

    `bind = "0.0.0.0"` · `advertise = true`, `port` · `data_dir` · `lanes` 는 B 의 값이다.
    `public_url` 은 호스트가 A 의 주소나 이름(`a_hosts`)이면 B 의 `to_url` 로 바꾸고 아니면 지운다
    (`dropped_public_url` 에 원래 값). `shelf_dir` · `worker_binaries_dir` 는 `None` 이면 지우고
    문자열이면 그 경로로 쓴다. include 와 저장소의 `token_file` 은 호출자가 준 표대로 고친다."""
    lines = text.split("\n")
    span = _section_span(lines, "server")
    if span is None:
        if lines and lines[-1] == "":
            lines.pop()
        lines += ["", "[server]"]
        span = (len(lines) - 1, len(lines))
    current = tomllib.loads(text).get("server", {}) if text.strip() else {}
    old_public = current.get("public_url") if isinstance(current, dict) else None
    dropped: str | None = None
    public_value: str | None = None
    if isinstance(old_public, str) and old_public:
        if _host_of(old_public) in {h.lower() for h in a_hosts}:
            public_value = to_url
        else:
            dropped = old_public
    sets: list[tuple[str, str | None]] = [
        ("bind", _toml_str("0.0.0.0")),
        ("advertise", _toml_literal(True)),
        ("port", _toml_literal(int(port))),
        ("data_dir", _toml_str(data_dir)),
        ("lanes", _toml_literal(int(lanes))),
        ("shelf_dir", None if shelf_dir is None else _toml_str(shelf_dir)),
        (
            "worker_binaries_dir",
            None if worker_binaries_dir is None else _toml_str(worker_binaries_dir),
        ),
        ("public_url", None if public_value is None else _toml_str(public_value)),
    ]
    for key, value in sets:
        span = _section_span(lines, "server") or span
        _set_key(lines, span, key, value)
    if includes:
        _replace_include(lines, includes)
    if token_files:
        _replace_token_files(lines, token_files)
    return Rewritten("\n".join(lines), dropped)
