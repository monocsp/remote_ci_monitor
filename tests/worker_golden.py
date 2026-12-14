"""워커 와이어 · 디스크 골든의 정규화 · 대조 · 녹화(M5u §4.1 · RW10 · F68).

정본은 이 sha 의 Python 워커가 실제로 하는 일이다. 녹화는 진짜 `rcm serve` 와 진짜 `rcm worker`
사이(서버 바로 앞)에 `tests/request_recorder.py` 의 `RequestRecorder` 를 두고 시나리오를 돌린다.
고장 중계가 필요한 시나리오는 워커 → `TcpRelay` → 녹화기 → 서버 순이다.

**한 줄.** 기록의 요청 하나를 `method` · `path`(질의 포함) · 정렬한 `header_names`(소문자) ·
`headers`(이름 → 정규화한 값) · 순서를 지킨 `body_keys` · 정규화한 `body` 로 바꾼다. JSON 이 아닌
본문은 `"<bytes>"`(빈 본문은 `"<empty>"`), 녹화기가 들지 않은 큰 본문은 `body` 대신 `body_len` ·
`body_sha256` 만 싣는다. 같은 줄은 처음 나온 한 번만 남는다(heartbeat 처럼 되풀이되는 요청이
시간에 따라 몇 번 오든 같은 골든이 되게).

**허용 차이**는 `tests/golden/worker/allowed.json` 의 네 갈래다.

- `typed_values` — 값을 보지 않고 타입만 보는 자리의 경로 목록. 경로는 줄 문서 안의 점 경로이고
  (`body.host.os`, `headers.user-agent`) `*` 는 그 층의 아무 키 · 아무 목록 칸이다. 그 자리의 값은
  `type_name` 의 이름으로 바뀐다. 그 값이 dict 면 안쪽 키 이름 · 순서는 남기고 안쪽 값만 타입으로
  바꾼다(`host_sample.cpu` 의 키도 대조한다). 키 이름과 순서는 계속 대조한다.
- `rust_only_keys` — 라우트(`"POST /worker/register"`)마다 Rust 만 보내는 본문 최상위 키. Rust 를
  대조할 때만 실제 쪽에서 뺀다. Python 이 그 키를 보내면 다른 키와 같이 빨갛다.
- `nullable_values` — 경로(`*` 없이) → 그 자리의 타입 이름. 대조할 때 양쪽의 그 자리가 `<null>`
  이면 그 타입 이름으로 읽는다. 기계에 따라 못 읽는 값이다: 가상 머신의 `ioreg` 에는
  `Device Utilization %` 가 없어 `host_sample.gpu.util_pct` 가 null 이다(v0.14.0 릴리스 스모크,
  dev-lite SG). 다른 꼴(`<str>` · `<float>`)은 그대로 다르다.
- `platform_values` — 골든은 macOS 에서 녹화한다. 다른 플랫폼이 그 자리에 무엇을 보내는지를
  `sys.platform` 이름마다 적는다. Linux 에는 Rosetta 와 압축 메모리가 없고(`<null>`), 배포판은
  `ID_LIKE` 를 내며, `nvidia-smi` 는 GPU 메모리의 전체 크기도 낸다. 항목마다 객체의 경로(`at`)와 그
  객체가 가질 수 있는 꼴(`any_of`)이 있고, 한 꼴의 키는 함께 맞아야 한다(GPU 가 없으면 이유 두 칸이
  있다). 그 플랫폼에서는 이 꼴만 맞다 — macOS 의 꼴을 보내면 다르다. macOS 의 대조는 이 표를 보지
  않는다. 골든을 Linux 에서 다시 녹화하지 않는다.

**대조**(`compare`)는 셋을 본다. (1) 라우트(`method path`) 집합이 같다. (2) 라우트마다 키 모양
(`header_names` · `body_keys`)의 집합이 같다. (3) 라우트마다 값 — 두 줄에 함께 있는 키의 정규화한
값이 같은 짝이 양쪽에 있다. 그리고 순서 둘: 첫 등록까지의 줄이 같은 순서이고, 잡마다 그 잡의
라우트가 처음 나온 순서가 같다.

**횟수와 순서**(`sequence_of` · `sequence_problems` · `rule_problems`). 줄 대조는 같은 줄을 한 번만
남기므로 횟수를 못 본다. 그래서 기록 전체(중복 포함)에서 시간에 기대지 않는 것만 따로 잠근다.
순서 골든은 `tests/golden/worker/sequence.json` 의 시나리오마다 세 칸이다.

- `sessions` — 세션(처음 나온 차례 `s0` · `s1`)마다 그 세션 id 로 온 `register` · `capabilities` ·
  잡의 `phase=<단계>` · `PUT artifacts` · `finish=<결과>` 의 순서.
- `order` — 세션을 가로지르는 `register sN` 과 `job N finish sN` 의 순서(펜싱은 둘째 등록 뒤에
  첫 세션의 finish, 죽은 세션 큐는 finish 뒤에 둘째 등록).
- `counts` — 잡마다 `POST phase` · `GET tree` · `PUT artifacts` · `POST finish` 의 수.

그리고 어느 기록에나 맞아야 하는 규칙: 잡마다 finish 하나, 산출물 PUT 은 많아야 하나, finish 뒤
그 잡의 log · phase 없음. 시간에 따라 수가 달라지는 heartbeat · claim · log · spec(능력 보고마다
다시 묻는다) · whoami 는 수도 순서도 보지 않는다 — 한 줄씩의 키 · 값은 줄 대조가 본다. `tree` 는
레인 스레드가 보내서 보내는 스레드의 phase 와 다투므로 수만 본다.

`version` 은 타입만 보는 대신 `version_problems` 가 따로 단언한다 — 등록 본문의 `version` 과
`User-Agent` 의 꼬리가 도는 빌드의 버전과 같아야 한다(Python 은 `__version__`, Rust 는
`rcmw --version`).

**디스크 골든**(`tests/golden/worker/disk/<상태>/`)은 Python 세션 폴더의 파일을 그 상태에서 떠
온 것이다. 기계마다 다른 값(pid · 시작 시각 · 세션 id · 서버 주소의 해시 · 시각)은
`DISK_PLACEHOLDERS` 의 고정값으로 바꾸고, 바이트 꼴은 Python 이 쓰는 그대로
`json.dumps(sort_keys=True)` 다. 자리표는 그 값이 생산자의 꼴(`DISK_FORMS`)일 때만 넣는다 — 다른
꼴은 그대로 남아 대조에서 빨갛다. `--check` 와 slow 시험은 녹화한 디스크를 이 골든과 바이트로
견준다(`disk_problems`).

**개인정보**(§8): `private_hits` 가 홈 경로(`/Users/` · `/home/`) · 이 머신의 호스트 이름 · 사용자
이름 · 토큰 꼴 값 · 사설 IP · 자리표 밖의 32자 이상 hex 를 찾는다. `--record` 는 쓰기 전에 이것을
돌려 걸리면 쓰지 않는다.

녹화하는 명령은 `./.venv/bin/python tools/worker_golden.py --record` 다(도움말에 순서가 있다).
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_DIR = ROOT / "tests" / "golden" / "worker"
ALLOWED_PATH = GOLDEN_DIR / "allowed.json"
DISK_DIR = GOLDEN_DIR / "disk"

#: 녹화하는 시나리오(§4.1 의 열 — 순서가 파일 이름 순서다)
SCENARIOS = (
    "success",
    "failure",
    "cancel",
    "timeout",
    "artifacts",
    "partition",
    "server_restart",
    "fencing",
    "dead_session_queue",
    "git_ref",
    "irreversible",  # 표식 잡 — finish 의 `group_gone`(RW10, P3 LOW)
)
#: 골든을 녹화한 머신의 `sys.platform`
RECORDED_ON = "darwin"
SEQUENCE_PATH = GOLDEN_DIR / "sequence.json"
#: 디스크 골든의 상태 — 폴더 이름 → 그 상태를 떠 오는 시나리오
DISK_STATES = {"running": "dead_session_queue", "finish_queued": "dead_session_queue"}
#: 세션 폴더에서 떠 오는 파일(§4.1 의 2)
SESSION_FILES = ("owner.json", "ok_at.json")
JOB_FILES = ("claim.json", "proc.json", "outbox.json", "stream.log")

HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ISO_Z_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$")
#: `datetime.isoformat()` 의 UTC 꼴 — `ok_at.json` 의 `wall`(remote_worker.py `_iso_exact`)
ISO_UTC_OFFSET_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{6})?\+00:00$")
JOB_PATH_RE = re.compile(r"^/worker/jobs/(\d+)/")
JOB_ROUTE_RE = re.compile(r"^/worker/jobs/(\d+)/([a-z_]+)$")

#: 디스크 골든의 자리표 — 기계마다 다른 값을 이 값으로 바꾼다. hex 자리표는 `private_hits` 가
#: 「자리표 밖의 hex」에서 뺀다
SESSION_PLACEHOLDER = "5e55" * 8
DEAD_SESSION_PLACEHOLDER = "dead" * 8
OWNER_SERVER = "http://127.0.0.1:8790"
#: `ok_at.json` 자리표의 시각 — 생산자 `mark_ok` 에 이 값을 주면 `DISK_PLACEHOLDERS["wall"]` 을 쓴다
DISK_WALL_EPOCH = 1767571200.5
DISK_PLACEHOLDERS: dict[str, Any] = {
    "pgid": 4242,
    "start": "ps:Mon Jan  5 00:00:00 2026",
    "ended_at": 1767571200.0,
    "wall": "2026-01-05T00:00:00.500000+00:00",
    "finished_at": "2026-01-05T00:00:00Z",
    "server_sha256": hashlib.sha256(f"{OWNER_SERVER}\n".encode()).hexdigest(),
}
#: 자리표를 넣는 값의 꼴 — 생산자가 쓰는 꼴이 아니면 자리표로 덮지 않는다(P3 MED1). `start` 는
#: 플랫폼마다 꼴이 다르다(macOS `ps:` · Linux `/proc` stat)
DISK_FORMS: dict[str, Any] = {
    "pgid": int,
    "start": str,
    "ended_at": float,
    "wall": ISO_UTC_OFFSET_RE,
    "finished_at": ISO_Z_RE,
    "server_sha256": SHA256_RE,
}
PLACEHOLDER_HEX = frozenset(
    {SESSION_PLACEHOLDER, DEAD_SESSION_PLACEHOLDER, DISK_PLACEHOLDERS["server_sha256"]}
)


# ── 정규화 ──────────────────────────────────────────────────────────────────


def type_name(value: Any) -> str:
    """타입만 보는 자리의 이름. 문자열은 꼴을 더 본다 — 세션 id(32자 소문자 hex) · `…Z` 시각 ·
    Bearer 토큰 · `rcm/<버전>` 은 꼴이 계약이다(RW10)."""
    if value is None:
        return "<null>"
    if isinstance(value, bool):
        return "<bool>"
    if isinstance(value, int):
        return "<int>"
    if isinstance(value, float):
        return "<float>"
    if isinstance(value, list):
        return "<list>"
    if isinstance(value, dict):
        return "<dict>"
    if isinstance(value, str):
        if HEX32_RE.match(value):
            return "<hex32>"
        if SHA256_RE.match(value):
            return "<sha256>"
        if ISO_Z_RE.match(value):
            return "<isoZ>"
        if value.startswith("Bearer ") and len(value) > len("Bearer "):
            return "<bearer>"
        if value.startswith("rcm/") and len(value) > len("rcm/"):
            return "<rcm/version>"
        if value.isdigit():
            return "<digits>"
        return "<str>"
    return f"<{type(value).__name__}>"


def _deep_type(value: Any) -> Any:
    """타입만 보는 자리의 값. dict 는 안쪽 키 이름 · 순서를 남기고 값만 바꾼다(P3 LOW)."""
    if isinstance(value, dict):  # mutcheck: m5u-golden-flattens-inner-dict
        return {k: _deep_type(v) for k, v in value.items()}
    return type_name(value)


def _typed(value: Any, rest: list[str]) -> Any:
    """`rest` 경로가 가리키는 자리를 타입 이름으로 바꾼 사본."""
    if not rest:
        return _deep_type(value)
    head, tail = rest[0], rest[1:]
    if isinstance(value, dict):
        return {k: (_typed(v, tail) if head in ("*", k) else v) for k, v in value.items()}
    if isinstance(value, list) and head == "*":
        return [_typed(v, tail) for v in value]
    return value


def apply_typed(doc: dict[str, Any], paths: Iterable[str]) -> dict[str, Any]:
    for path in paths:
        doc = _typed(doc, path.split("."))
    return doc


def load_allowed(path: Path = ALLOWED_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_request(record: dict[str, Any], typed: Iterable[str]) -> dict[str, Any]:
    """녹화기 기록 하나 → 골든 한 줄(`n` 없이)."""
    headers = {name.lower(): value for name, value in record["headers"]}
    body: Any
    keys: list[str] = []
    line: dict[str, Any] = {
        "method": record["method"],
        "path": record["target"],
        "header_names": sorted(headers),
        "headers": dict(sorted(headers.items())),
    }
    raw = record["body"]
    if raw is None and record["body_len"]:  # mutcheck: m5u-golden-drops-large-body-hash
        line["body_keys"] = []
        line["body_len"] = record["body_len"]
        line["body_sha256"] = record["body_sha256"]
    else:
        body = "<empty>" if not raw else "<bytes>"
        ctype = headers.get("content-type", "")
        if raw and ctype.startswith("application/json"):
            try:
                body = json.loads(raw)
            except ValueError:
                body = "<not-json>"
        if isinstance(body, dict):
            keys = list(body)
        line["body_keys"] = keys
        line["body"] = body
    return apply_typed(line, typed)


def line_id(line: dict[str, Any]) -> str:
    return json.dumps({k: v for k, v in line.items() if k != "n"}, ensure_ascii=True)


def normalize(records: Iterable[dict[str, Any]], allowed: dict[str, Any]) -> list[dict[str, Any]]:
    """기록 → 골든 줄들. 같은 줄은 처음 나온 한 번만, 나온 순서대로 `n` 을 단다."""
    typed = allowed["typed_values"]
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rec in records:
        line = normalize_request(rec, typed)
        key = line_id(line)
        if key in seen:
            continue
        seen.add(key)
        out.append({"n": len(out), **line})
    return out


def route(line: dict[str, Any]) -> str:
    return f"{line['method']} {line['path']}"


def _shape(line: dict[str, Any]) -> str:
    return json.dumps([line["header_names"], line["body_keys"]])


def _drop_rust_only(line: dict[str, Any], allowed: dict[str, Any]) -> dict[str, Any]:
    names = allowed.get("rust_only_keys", {}).get(route(line), [])
    if not names or not isinstance(line.get("body"), dict):
        return line
    body = {k: v for k, v in line["body"].items() if k not in names}
    return {**line, "body": body, "body_keys": [k for k in line["body_keys"] if k not in names]}


def _values_match(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """두 줄에 함께 있는 키의 값이 같은가(키 집합은 `_shape` 가 따로 본다)."""
    for field_name in ("headers", "body"):
        x, y = a.get(field_name), b.get(field_name)
        if isinstance(x, dict) and isinstance(y, dict):
            for k in x.keys() & y.keys():
                if json.dumps(x[k]) != json.dumps(y[k]):
                    return False
        elif json.dumps(x) != json.dumps(y):
            return False
    for field_name in ("body_len", "body_sha256"):
        if field_name in a and field_name in b and a[field_name] != b[field_name]:
            return False
    return True


def _first_register(lines: list[dict[str, Any]]) -> list[str]:
    out = []
    for line in lines:
        out.append(route(line))
        if route(line) == "POST /worker/register":
            break
    return out


def _job_orders(lines: list[dict[str, Any]]) -> dict[str, list[str]]:
    """잡마다 보내는 스레드가 낸 라우트(phase · log · artifacts · finish)가 처음 나온 순서. 스냅샷
    GET 은 레인 스레드가 phase 와 함께 보내므로 순서에서 뺀다."""
    orders: dict[str, list[str]] = {}
    for line in lines:
        m = JOB_PATH_RE.match(line["path"])
        if not m or line["path"].endswith("/tree"):
            continue
        step = route(line)
        body = line.get("body")
        if isinstance(body, dict) and isinstance(body.get("phase"), str):
            step += f" phase={body['phase']}"
        seq = orders.setdefault(m.group(1), [])
        if step not in seq:
            seq.append(step)
    return orders


def _null_as(value: Any, rest: list[str], kind: str) -> Any:
    """`rest` 경로의 값이 `<null>` 이면 `kind` 로 바꾼 사본(경로가 없으면 그대로)."""
    if not rest:
        return kind if value == "<null>" else value  # mutcheck: sg-golden-refuses-null-gpu-value
    head, tail = rest[0], rest[1:]
    if isinstance(value, dict):
        return {k: (_null_as(v, tail, kind) if k == head else v) for k, v in value.items()}
    return value


def _fold_nullable(line: dict[str, Any], allowed: dict[str, Any]) -> dict[str, Any]:
    for path, kind in allowed.get("nullable_values", {}).items():
        line = _null_as(line, path.split("."), kind)
    return line


def _at(line: dict[str, Any], rest: list[str], change: Callable[[dict], dict]) -> dict[str, Any]:
    """`rest` 경로의 객체를 `change` 로 바꾼 사본. 그 경로가 없거나 객체가 아니면 그대로다."""
    if not rest:
        return change(line)
    inner = line.get(rest[0])
    if not isinstance(inner, dict):
        return line
    return {**line, rest[0]: _at(inner, rest[1:], change)}


def _for_platform(
    line: dict[str, Any], allowed: dict[str, Any], platform: str, *, golden: bool
) -> dict[str, Any]:
    """`platform_values` 의 자리를 `<플랫폼>` 으로 바꾼 사본. 골든은 늘 바꾸고, 실제 줄은 값이 그
    플랫폼의 꼴일 때만 바꾼다 — 다른 꼴은 그대로 남아 골든과 다르다."""
    for entry in allowed.get("platform_values", {}).get(platform, []):
        forms = entry["any_of"]

        def mark(obj: dict[str, Any], forms: list[dict[str, Any]] = forms) -> dict[str, Any]:
            got = {k: obj.get(k) for k in forms[0]}
            same = any(json.dumps(got) == json.dumps(form) for form in forms)
            if not (golden or same):  # mutcheck: linux-golden-accepts-any-form
                return obj
            return {k: (f"<{platform}>" if k in got else v) for k, v in obj.items()}

        line = _at(line, entry["at"].split("."), mark)
    return line


def compare(
    golden: list[dict[str, Any]],
    actual: list[dict[str, Any]],
    allowed: dict[str, Any],
    *,
    impl: str = "python",
    platform: str = RECORDED_ON,
) -> list[str]:
    """골든과 실제 줄의 차이(빈 목록이면 같다). `platform` 은 실제 줄을 낸 머신의 `sys.platform`."""
    golden = [_for_platform(line, allowed, platform, golden=True) for line in golden]
    actual = [_for_platform(line, allowed, platform, golden=False) for line in actual]
    if impl == "rust":
        actual = [_drop_rust_only(line, allowed) for line in actual]
    golden = [_fold_nullable(line, allowed) for line in golden]
    actual = [_fold_nullable(line, allowed) for line in actual]
    problems: list[str] = []
    g_routes = {route(x) for x in golden}
    a_routes = {route(x) for x in actual}
    for r in sorted(g_routes - a_routes):
        problems.append(f"missing route: {r}")
    for r in sorted(a_routes - g_routes):
        problems.append(f"unexpected route: {r}")
    for r in sorted(g_routes & a_routes):
        gl = [x for x in golden if route(x) == r]
        al = [x for x in actual if route(x) == r]
        g_shapes = {_shape(x) for x in gl}
        a_shapes = {_shape(x) for x in al}
        if g_shapes != a_shapes:  # mutcheck: m5u-golden-allows-any-key
            for s in sorted(g_shapes - a_shapes):
                problems.append(f"{r}: golden key shape not sent: {s}")
            for s in sorted(a_shapes - g_shapes):
                problems.append(f"{r}: key shape not in the golden: {s}")
        for a in al:
            if not any(_values_match(a, g) for g in gl):
                problems.append(f"{r}: values not in the golden: {line_id(a)}")
        for g in gl:
            if not any(_values_match(a, g) for a in al):
                problems.append(f"{r}: golden values not sent: {line_id(g)}")
    if _first_register(golden) != _first_register(actual):
        problems.append(
            f"start order differs: golden {_first_register(golden)} "
            f"actual {_first_register(actual)}"
        )
    g_jobs, a_jobs = _job_orders(golden), _job_orders(actual)
    for job in sorted(g_jobs.keys() | a_jobs.keys(), key=int):
        if g_jobs.get(job) != a_jobs.get(job):
            problems.append(f"job {job} order differs: {g_jobs.get(job)} != {a_jobs.get(job)}")
    return problems


def version_problems(records: Iterable[dict[str, Any]], version: str) -> list[str]:
    """등록 `version` 과 `User-Agent` 의 꼬리가 도는 빌드의 버전과 같은가(§4.1)."""
    problems: list[str] = []
    registers = 0
    for rec in records:
        headers = {n.lower(): v for n, v in rec["headers"]}
        ua = headers.get("user-agent")
        if ua is not None and ua != f"rcm/{version}":
            problems.append(f"{rec['method']} {rec['target']}: User-Agent {ua!r}")
        if (rec["method"], rec["target"]) == ("POST", "/worker/register") and rec["body"]:
            registers += 1
            got = json.loads(rec["body"]).get("version")
            if got != version:
                problems.append(f"register version {got!r} != {version!r}")
    if registers == 0:
        problems.append("no register request was recorded")
    return problems


def connection_problems(records: Iterable[dict[str, Any]]) -> list[str]:
    """한 연결에 요청 하나(`trailing_bytes` 0 · 결정 387)이고 `Connection: close` 를 단다."""
    problems = []
    for rec in records:
        if rec["trailing_bytes"]:
            problems.append(f"{rec['method']} {rec['target']}: {rec['trailing_bytes']} bytes after")
        headers = {n.lower(): v for n, v in rec["headers"]}
        if headers.get("connection", "").lower() != "close":
            problems.append(
                f"{rec['method']} {rec['target']}: Connection {headers.get('connection')!r}"
            )
    return problems


# ── 파일 ────────────────────────────────────────────────────────────────────


def golden_path(scenario: str) -> Path:
    return GOLDEN_DIR / f"{scenario}.jsonl"


def dump_lines(lines: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(line, ensure_ascii=True) + "\n" for line in lines)


def read_golden(scenario: str) -> list[dict[str, Any]]:
    text = golden_path(scenario).read_text(encoding="utf-8")
    return [json.loads(x) for x in text.splitlines() if x.strip()]


# ── 개인정보(§8) ─────────────────────────────────────────────────────────────

HEX_RUN_RE = re.compile(r"[0-9a-fA-F]{32,}")
PRIVATE_IP_RE = re.compile(
    r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|169\.254)\.\d{1,3}\.\d{1,3}\b"
)
TOKEN_RE = re.compile(r"Bearer [A-Za-z0-9_\-]{8,}|rcm_[A-Za-z0-9_\-]{16,}")


#: 골든 · 벡터가 일부러 쓰는 고정 낱말(소문자). 이 머신의 사용자 · 호스트 이름이 우연히 이것과
#: 같아도(`root` · `runner` · `linux`) 걸지 않는다(P3 MED3). 모듈 이름과 `HOST_KEYS` 는
#: `fixed_words` 가 더한다
FIXED_WORDS = frozenset(
    {
        "localhost",
        "linux",  # 녹화 프리셋의 풀 · 벡터의 플랫폼
        "darwin",
        "macos",
        "build-02",  # 녹화 워커의 토큰 이름
        "app",  # git_ref 시나리오의 저장소 이름
        "main",
        "root",  # `HOST_KEYS` 의 하나 · 벡터의 `<root>` 자리
    }
)
_NAME_EDGE = r"A-Za-z0-9_\-"


def fixed_words() -> frozenset[str]:
    """`FIXED_WORDS` + `src/remote_ci_monitor` 의 모듈 이름(`runner` · `remote_worker` …)."""
    src = ROOT / "src" / "remote_ci_monitor"
    stems = {p.stem.lower() for p in src.rglob("*.py")}
    return FIXED_WORDS | stems


def _documents(text: str) -> list[Any]:
    """글 → JSON 문서들. JSON 하나 · JSON 줄들 · 그 밖의 글(그 글 하나를 값으로 본다)."""
    try:
        return [json.loads(text)]
    except ValueError:
        pass
    docs: list[Any] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        try:
            docs.append(json.loads(raw))
        except ValueError:
            return [text]
    return docs


def _values(doc: Any, out: list[str]) -> None:
    """문서의 값 자리 글. dict 의 키와 키 이름 목록(`header_names` · `body_keys`)은 값이 아니다."""
    if isinstance(doc, dict):
        for k, v in doc.items():
            if k in ("header_names", "body_keys") and isinstance(v, list):
                continue
            _values(v, out)
    elif isinstance(doc, list):
        for v in doc:
            _values(v, out)
    elif isinstance(doc, str):
        out.append(doc)


def _name_hits(values: list[str], name: str, fixed: frozenset[str]) -> bool:
    """값 자리에 `name` 이 낱말로(앞뒤가 글자 · 숫자 · `_` · `-` 가 아니게) 있는가. 고정 낱말이면
    보지 않는다."""
    if not name or name.lower() in fixed:  # mutcheck: m5u-private-hits-flag-fixed-words
        return False
    pattern = re.compile(rf"(?<![{_NAME_EDGE}]){re.escape(name)}(?![{_NAME_EDGE}])", re.IGNORECASE)
    return any(pattern.search(v) for v in values)


def private_hits(
    text: str,
    *,
    hostnames: Iterable[str] = (),
    users: Iterable[str] = (),
    hex_runs: bool = True,
) -> list[str]:
    """골든 글에 들어가면 안 되는 것(§8). 빈 목록이면 깨끗하다. `hex_runs` 가 거짓이면 긴 hex 는
    보지 않는다 — 벡터의 `owner_sha` 기대값은 고정 입력의 sha256 이다.

    호스트 · 사용자 이름은 값 자리에서만 낱말로 찾는다. 키 이름과 `fixed_words` 의 고정 낱말은
    빼므로 사용자가 `root` 이거나 호스트가 `linux` 인 머신에서도 거짓 빨강이 없다(P3 MED3). 홈
    경로 · 사설 IP · 토큰 · 긴 hex 는 글 전체에서 찾는다."""
    hits: list[str] = []
    for marker in ("/Users/", "/home/", "/private/var/folders/"):
        if marker in text:
            hits.append(f"home or temp path {marker!r}")
    fixed = fixed_words()
    values: list[str] = []
    for doc in _documents(text):
        _values(doc, values)
    for name in hostnames:
        name = name.strip()
        if _name_hits(values, name, fixed):
            hits.append(f"host name {name!r}")
        short = name.split(".")[0]
        if short != name and _name_hits(values, short, fixed):
            hits.append(f"host name {short!r}")
    for user in users:
        if user and len(user) >= 3 and _name_hits(values, user, fixed):
            hits.append(f"user name {user!r}")
    for m in HEX_RUN_RE.finditer(text if hex_runs else ""):
        if m.group(0).lower() not in PLACEHOLDER_HEX:
            hits.append(f"hex run {m.group(0)[:8]}… outside the placeholders")
    for m in PRIVATE_IP_RE.finditer(text):
        hits.append(f"private address {m.group(0)}")
    for m in TOKEN_RE.finditer(text):
        hits.append(f"token-looking value {m.group(0)[:12]}…")
    return hits


def this_machine() -> dict[str, list[str]]:
    """이 머신의 호스트 이름 · 사용자 이름(시험이 골든에서 찾는다)."""
    names = {socket.gethostname()}
    try:
        names.add(os.uname().nodename)
    except AttributeError:
        pass
    users = set()
    try:
        users.add(getpass.getuser())
    except (KeyError, OSError):
        pass
    for key in ("USER", "LOGNAME"):
        if os.environ.get(key):
            users.add(os.environ[key])
    return {"hostnames": sorted(n for n in names if n), "users": sorted(users)}


# ── 디스크 골든 ──────────────────────────────────────────────────────────────


def _fits(key: str, value: Any) -> bool:
    """`value` 가 생산자가 그 키에 쓰는 꼴인가(`DISK_FORMS`)."""
    form = DISK_FORMS[key]
    if isinstance(form, type):
        return isinstance(value, form) and not isinstance(value, bool)
    return isinstance(value, str) and form.match(value) is not None


def _placeholders(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: (
                DISK_PLACEHOLDERS[k]
                if k in DISK_PLACEHOLDERS and v is not None and _fits(k, v)
                else _placeholders(v)
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_placeholders(v) for v in value]
    return value


def normalize_disk(name: str, raw: bytes, sessions: dict[str, str]) -> bytes:
    """세션 폴더 파일 하나 → 디스크 골든 바이트. JSON 은 기계마다 다른 값을 자리표로 바꾸고
    Python 이 쓰는 꼴(`json.dumps(sort_keys=True)`)로 다시 쓴다. `stream.log` 는 그대로다."""
    if not name.endswith(".json"):
        return raw
    text = json.dumps(_placeholders(json.loads(raw)), sort_keys=True)
    for real, placeholder in sessions.items():
        text = text.replace(real, placeholder)
    return text.encode("utf-8")


def read_disk_golden(state: str) -> dict[str, bytes]:
    folder = DISK_DIR / state
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def disk_problems(scenario: str, disk: dict[str, dict[str, bytes]]) -> list[str]:
    """그 시나리오가 떠 오는 디스크 상태마다 녹화한 파일이 디스크 골든과 같은 바이트인가."""
    problems: list[str] = []
    for state, source in sorted(DISK_STATES.items()):
        if source != scenario:
            continue
        got = disk.get(state)
        if got is None:
            problems.append(f"disk {state}: not recorded")
            continue
        want = read_disk_golden(state)
        for name in sorted(want.keys() - got.keys()):
            problems.append(f"disk {state}: {name} not written")
        for name in sorted(got.keys() - want.keys()):
            problems.append(f"disk {state}: {name} not in the golden")
        for name in sorted(want.keys() & got.keys()):
            if want[name] != got[name]:  # mutcheck: m5u-check-ignores-disk
                problems.append(f"disk {state}: {name} differs: {got[name][:200]!r}")
    return problems


# ── 횟수와 순서(P3 MED2) ─────────────────────────────────────────────────────

#: 세션 순서에 넣는 잡 라우트(나머지는 시간에 따라 수가 달라지거나 다른 스레드와 다툰다)
SESSION_STEPS = ("POST phase", "PUT artifacts", "POST finish")
#: 잡마다 수를 세는 라우트(log 는 묶음 크기 · 시간에 따라 수가 달라 뺀다)
COUNTED = ("POST phase", "GET tree", "PUT artifacts", "POST finish")


def _json_body(rec: dict[str, Any]) -> dict[str, Any]:
    headers = {n.lower(): v for n, v in rec["headers"]}
    raw = rec["body"]
    if not raw or not headers.get("content-type", "").startswith("application/json"):
        return {}
    try:
        body = json.loads(raw)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def session_of(rec: dict[str, Any]) -> str | None:
    """요청의 세션 id — 본문의 `worker_session_id`, 없으면 `X-RCM-Worker-Session`."""
    sid = _json_body(rec).get("worker_session_id")
    if isinstance(sid, str):
        return sid
    headers = {n.lower(): v for n, v in rec["headers"]}
    return headers.get("x-rcm-worker-session")


def sequence_of(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """기록(중복 포함, 서버에 닿은 순서) → 순서 골든 한 칸(`sessions` · `order` · `counts`)."""
    seen: list[str] = []
    sessions: list[list[str]] = []
    order: list[str] = []
    counts: dict[str, dict[str, int]] = {}
    for rec in records:
        sid = session_of(rec)
        if sid is None:
            continue
        if sid not in seen:
            seen.append(sid)
            sessions.append([])
        s = seen.index(sid)
        path = rec["target"]
        if (rec["method"], path) == ("POST", "/worker/register"):
            sessions[s].append("register")
            order.append(f"register s{s}")
            continue
        if (rec["method"], path) == ("POST", "/worker/capabilities"):
            sessions[s].append("capabilities")
            continue
        m = JOB_ROUTE_RE.match(path)
        if not m:
            continue
        job, kind = m.group(1), f"{rec['method']} {m.group(2)}"
        if kind in COUNTED:
            per = counts.setdefault(job, {})
            per[kind] = per.get(kind, 0) + 1
        if kind not in SESSION_STEPS:
            continue
        body = _json_body(rec)
        if kind == "POST phase":
            sessions[s].append(f"job {job} phase={body.get('phase')}")
        elif kind == "POST finish":
            sessions[s].append(f"job {job} finish={body.get('outcome')}")
            order.append(f"job {job} finish s{s}")
        else:
            sessions[s].append(f"job {job} {kind}")
    # 수의 키는 `COUNTED` 순서로 — 다시 녹화할 때 레인 스레드의 차례로 파일이 흔들리지 않게
    ordered = {job: {k: per[k] for k in COUNTED if k in per} for job, per in counts.items()}
    return {"sessions": sessions, "order": order, "counts": ordered}


def rule_problems(records: Iterable[dict[str, Any]]) -> list[str]:
    """어느 기록에나 맞아야 하는 횟수 규칙: 잡마다 finish 하나, 산출물 PUT 많아야 하나, finish 뒤
    그 잡의 log · phase 없음."""
    problems: list[str] = []
    finished: set[str] = set()
    finishes: dict[str, int] = {}
    puts: dict[str, int] = {}
    jobs: list[str] = []
    for rec in records:
        m = JOB_ROUTE_RE.match(rec["target"])
        if not m:
            continue
        job, kind = m.group(1), m.group(2)
        if job not in jobs:
            jobs.append(job)
        if kind in ("log", "phase") and job in finished:
            problems.append(f"job {job}: {rec['method']} {kind} after its finish")
        if kind == "finish":
            finished.add(job)
            finishes[job] = finishes.get(job, 0) + 1
        if (rec["method"], kind) == ("PUT", "artifacts"):
            puts[job] = puts.get(job, 0) + 1
    for job in jobs:
        if finishes.get(job, 0) != 1:  # mutcheck: m5u-golden-allows-any-finish-count
            problems.append(f"job {job}: {finishes.get(job, 0)} finish requests (want 1)")
        if puts.get(job, 0) > 1:
            problems.append(f"job {job}: {puts[job]} artifact uploads (want at most 1)")
    return problems


def sequence_problems(golden: dict[str, Any] | None, actual: dict[str, Any]) -> list[str]:
    if golden is None:
        return ["no sequence golden for this scenario"]
    problems: list[str] = []
    gs, ac = golden["sessions"], actual["sessions"]
    if len(gs) != len(ac):
        problems.append(f"sessions: golden {len(gs)} actual {len(ac)}")
    for i, (g, a) in enumerate(zip(gs, ac, strict=False)):
        if g != a:
            problems.append(f"session s{i} steps differ: golden {g} actual {a}")
    if golden["order"] != actual["order"]:  # mutcheck: m5u-golden-ignores-session-order
        problems.append(
            f"register/finish order differs: golden {golden['order']} actual {actual['order']}"
        )
    if golden["counts"] != actual["counts"]:
        problems.append(
            f"per-job counts differ: golden {golden['counts']} actual {actual['counts']}"
        )
    return problems


def read_sequences() -> dict[str, Any]:
    if not SEQUENCE_PATH.is_file():
        return {}
    return json.loads(SEQUENCE_PATH.read_text(encoding="utf-8")).get("scenarios", {})


def read_sequence(scenario: str) -> dict[str, Any] | None:
    return read_sequences().get(scenario)


SEQUENCE_ABOUT = (
    "M5u RW10 / P3 MED2 — per scenario, what does not depend on time in the full recording "
    "(duplicates kept): `sessions` lists per worker session (first seen = s0) its register, "
    "capabilities, job phase, artifact PUT and finish requests in arrival order; `order` is the "
    "cross-session order of registers and finishes; `counts` counts per job POST phase, GET tree, "
    "PUT artifacts, POST finish. Heartbeat, claim, log, spec and whoami counts depend on time "
    "and are not here. Written by tools/worker_golden.py --record."
)


def recording_problems(
    rec: Recording, allowed: dict[str, Any], *, impl: str = "python", version: str | None = None
) -> list[str]:
    """녹화 하나를 골든 전부와 견준다 — 버전 · 연결 · 줄 · 횟수 규칙 · 순서 · 디스크.
    `--check` 와 slow 시험이 같은 이 함수를 쓴다."""
    problems = version_problems(rec.records, version or rec.version)
    problems += connection_problems(rec.records)
    problems += compare(
        read_golden(rec.scenario), rec.lines, allowed, impl=impl, platform=rec.platform
    )
    problems += rule_problems(rec.records)
    problems += sequence_problems(read_sequence(rec.scenario), sequence_of(rec.records))
    problems += disk_problems(rec.scenario, rec.disk)
    return problems


# ── 녹화 하네스 ──────────────────────────────────────────────────────────────

#: 시나리오의 프리셋(서버 설정에 덧붙인다). 잡은 heartbeat(1초) 하나 이상을 넘게 돌아 「잡이 있는
#: heartbeat」 줄이 늘 생긴다
GOLDEN_TOML = """
[[presets]]
name = "gold_ok"
pool = "linux"
argv = ["sh", "-c", "sleep 2; echo ::rcm::summary::built ok"]
timeout_seconds = 60

[[presets]]
name = "gold_fail"
pool = "linux"
argv = ["sh", "-c", "sleep 2; echo nope; exit 1"]
timeout_seconds = 60

[[presets]]
name = "gold_tmo"
pool = "linux"
argv = ["sh", "-c", "sleep 30"]
timeout_seconds = 3

[[presets]]
name = "gold_long"
pool = "linux"
argv = ["sh", "-c", '{pid_line}; exec sleep 300']
timeout_seconds = 600
[presets.env]
RCM_MARK_DIR = "{marks}"

[[presets]]
name = "gold_art"
pool = "linux"
argv = ["sh", "-c", "mkdir -p out; echo artifact > out/a.txt; sleep 2"]
artifacts = ["out/*"]
timeout_seconds = 60

[[presets]]
name = "gold_irr"
pool = "linux"
irreversible = true
argv = ["sh", "-c", "sleep 2; echo shipped"]
timeout_seconds = 60

[[presets]]
name = "gold_gated"
pool = "linux"
argv = ["sh", "-c", '{gated}']
timeout_seconds = 300
[presets.env]
RCM_MARK_DIR = "{marks}"
"""
GATED = (
    'echo before; while [ ! -e "$RCM_MARK_DIR/go.$RCM_JOB_ID" ]; do sleep 0.1; done;'
    " echo after; exit 5"
)
DEPLOY_TOML = """
[[repos]]
name = "app"
url = "{url}"

[[presets]]
name = "gold_deploy"
pool = "linux"
argv = ["sh", "-c", "cat hello.txt; sleep 2"]
source_modes = ["git_ref"]
repo = "app"
timeout_seconds = 60
"""
WORKER_TOML = """\
[[repos]]
name = "app"
url = "{url}"
"""


@dataclass
class Recording:
    scenario: str
    records: list[dict[str, Any]]
    lines: list[dict[str, Any]]
    disk: dict[str, dict[str, bytes]] = field(default_factory=dict)
    version: str = ""
    platform: str = RECORDED_ON  # 워커가 돈 머신의 `sys.platform`


def _wait(pred: Callable[[], Any], timeout: float, what: str) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        got = pred()
        if got:
            return got
        time.sleep(0.05)
    raise AssertionError(f"timed out after {timeout}s waiting for {what}")


class GoldenStack:
    """서버 하나 + 녹화기 + (필요하면) 중계 + `build-02` 워커들.
    `tests/test_e2e_worker_grace_m5tb.py` 의 `Grace` 를 쓴다 — 시험 파일의 하네스를 그대로 빌려
    와 녹화와 e2e 가 같은 서버 설정을 본다."""

    def __init__(self, tmp: Path, *, relay: bool = False, repo_url: str | None = None):
        from test_e2e_worker import PID_LINE
        from test_e2e_worker_grace_m5tb import Grace

        self.grace = Grace(tmp)
        self.tmp = tmp
        config = self.grace.server.config
        # 산출물 프리셋은 취소 뒤 예산이 heartbeat 두 번보다 짧아야 한다(config 검사)
        config.write_text(
            config.read_text().replace(
                "disconnect_grace_seconds = 90\n",
                "disconnect_grace_seconds = 90\nartifact_cancel_timeout_seconds = 1\n",
                1,
            )
        )
        with config.open("a") as f:
            f.write(GOLDEN_TOML.format(pid_line=PID_LINE, marks=self.grace.marks, gated=GATED))
            if repo_url is not None:
                f.write(DEPLOY_TOML.format(url=repo_url))
        # 골든이 녹화하는 스냅샷 받기는 `GET …/tree` 다. 워커 캐시(M11 PR2)는 기본으로 켜져서
        # manifest 와 blob 을 부르므로 이 워커들은 캐시를 끈다. 최상위 키라서 `[[repos]]` 앞에 둔다
        self.worker_config: Path | None = tmp / "worker.toml"
        text = "tree_cache_max_bytes = 0\n"
        if repo_url is not None:
            text += WORKER_TOML.format(url=repo_url)
        self.worker_config.write_text(text)
        self.grace.server.start()
        from request_recorder import RequestRecorder
        from tcp_relay import TcpRelay

        self.recorder = RequestRecorder(self.grace.server.port)
        self.relay = TcpRelay(self.recorder.port) if relay else None
        self.workers: list[Any] = []

    @property
    def url(self) -> str:
        return self.relay.url if self.relay is not None else self.recorder.url

    def worker(self, n: int | None = None, *, data_dir: Path | None = None) -> Any:
        from test_e2e_worker_grace_m5tb import GWorker

        g = self.grace
        w = GWorker(
            g.server, "build-02", g.tokens["build-02"], self.tmp, self.url, n or len(self.workers)
        )
        if data_dir is not None:
            w.data_dir = data_dir
            w.argv[w.argv.index("--data") + 1] = str(data_dir)
        if self.worker_config is not None:
            w.argv += ["--config", str(self.worker_config)]
        self.workers.append(w)
        g.workers.append(w)
        w.start(g.client, timeout=30)
        return w

    def settle(self, since: int = 0) -> None:
        """등록 뒤 첫 능력 보고와 호스트 표본이 실린 heartbeat 이 서버에 닿을 때까지 — 그래야
        시나리오마다 그 줄이 늘 골든에 있다."""

        def seen() -> bool:
            recs = self.recorder.snapshot()[since:]
            caps = any(r["target"] == "/worker/capabilities" and r["complete"] for r in recs)
            sample = any(
                r["target"] == "/worker/heartbeat" and r["body"] and b'"host_sample"' in r["body"]
                for r in recs
            )
            return caps and sample

        _wait(seen, 30, "the first capabilities report and a heartbeat with a host sample")

    def submit(self, preset: str, *extra: str) -> int:
        from test_e2e_worker import last_json, rcm

        g = self.grace
        out = rcm("run", preset, "--no-wait", "--no-join", *extra, env=g.env, cwd=g.tree)
        assert out.returncode == 0, out.stderr
        return int(last_json(out.stdout)["job_id"])

    def cancel(self, jid: int) -> None:
        from test_e2e_worker import rcm

        out = rcm("cancel", str(jid), env=self.grace.env)
        assert out.returncode == 0, out.stderr

    def heartbeat_with(self, jid: int, since: int = 0) -> None:
        """잡 `jid` 가 실린 heartbeat 이 서버에 닿을 때까지."""
        needle = f'"jobs": [{jid}]'.encode()

        def seen() -> bool:
            return any(
                r["target"] == "/worker/heartbeat" and r["body"] and needle in r["body"]
                for r in self.recorder.snapshot()[since:]
            )

        _wait(seen, 30, f"a heartbeat carrying job #{jid}")

    def stop_workers(self) -> None:
        for w in self.workers:
            if w.proc is not None and w.proc.poll() is None:
                w.signal(signal.SIGTERM)
                w.wait_exit(30)

    def close(self) -> None:
        self.grace.teardown()
        if self.relay is not None:
            self.relay.close()
        self.recorder.close()


def _session_ids(data_dir: Path) -> list[str]:
    base = data_dir / "worker-sessions"
    if not base.is_dir():
        return []
    return sorted(
        (p.name for p in base.iterdir() if p.is_dir()), key=lambda n: (base / n).stat().st_mtime
    )


def _grab_disk(data_dir: Path, jid: int, sessions: dict[str, str]) -> dict[str, bytes]:
    """세션 폴더(가장 새 것)의 `SESSION_FILES` 와 잡 폴더의 `JOB_FILES` 를 떠 온다."""
    sid = _session_ids(data_dir)[-1]
    folder = data_dir / "worker-sessions" / sid
    out: dict[str, bytes] = {}
    for name in SESSION_FILES:
        p = folder / name
        if p.is_file():
            out[name] = normalize_disk(name, p.read_bytes(), sessions)
    for name in JOB_FILES:
        p = folder / "jobs" / str(jid) / name
        if p.is_file():
            out[f"jobs/{jid}/{name}"] = normalize_disk(name, p.read_bytes(), sessions)
    return out


def _scenario_success(st: GoldenStack) -> None:
    st.worker()
    st.settle()
    jid = st.submit("gold_ok")
    st.heartbeat_with(jid)
    assert st.grace.wait_exit(jid, 60) == 0


def _scenario_failure(st: GoldenStack) -> None:
    st.worker()
    st.settle()
    jid = st.submit("gold_fail")
    st.heartbeat_with(jid)
    assert st.grace.wait_exit(jid, 60) == 1


def _scenario_cancel(st: GoldenStack) -> None:
    st.worker()
    st.settle()
    jid = st.submit("gold_long")
    st.grace.pid(jid)
    st.heartbeat_with(jid)
    st.cancel(jid)
    assert st.grace.wait_exit(jid, 60) == 2
    assert st.grace.job(jid)["state"] == "cancelled"


def _scenario_timeout(st: GoldenStack) -> None:
    st.worker()
    st.settle()
    jid = st.submit("gold_tmo")
    st.heartbeat_with(jid)
    assert st.grace.wait_exit(jid, 60) == 2
    assert st.grace.job(jid)["state"] == "timed_out"


def _scenario_artifacts(st: GoldenStack) -> None:
    st.worker()
    st.settle()
    jid = st.submit("gold_art")
    st.heartbeat_with(jid)
    assert st.grace.wait_exit(jid, 60) == 0
    _wait(
        lambda: any(r["method"] == "PUT" for r in st.recorder.snapshot()),
        30,
        "the artifact upload",
    )


def _scenario_partition(st: GoldenStack) -> None:
    assert st.relay is not None
    st.worker()
    st.settle()
    jid = st.submit("gold_long")
    st.grace.pid(jid)
    st.heartbeat_with(jid)
    st.relay.pause()
    time.sleep(4)  # 분단 — heartbeat 기한(15초) 안쪽
    st.relay.resume()
    mark = len(st.recorder.snapshot())
    st.heartbeat_with(jid, since=mark)
    st.cancel(jid)
    assert st.grace.wait_exit(jid, 60) == 2


def _scenario_server_restart(st: GoldenStack) -> None:
    st.worker()
    st.settle()
    jid = st.submit("gold_long")
    st.grace.pid(jid)
    st.heartbeat_with(jid)
    st.grace.server.stop()
    time.sleep(2)
    st.grace.server.start()
    mark = len(st.recorder.snapshot())
    st.heartbeat_with(jid, since=mark)
    st.cancel(jid)
    assert st.grace.wait_exit(jid, 60) == 2


def _scenario_fencing(st: GoldenStack) -> None:
    first = st.worker()
    st.settle()
    jid = st.submit("gold_long")
    st.grace.pid(jid)
    st.heartbeat_with(jid)
    st.worker(data_dir=st.tmp / "wdata-second")  # 같은 토큰 · 다른 data 폴더
    assert first.wait_exit(30) == 0
    done = st.grace.wait_state(jid, ("lost",), 30)
    assert done["summary_code"] == "worker_replaced", done


def _scenario_dead_session_queue(st: GoldenStack, disk: dict[str, dict[str, bytes]]) -> None:
    assert st.relay is not None
    old = st.worker()
    st.settle()
    jid = st.submit("gold_gated")
    st.grace.wait_state(jid, ("running",), 30)
    st.heartbeat_with(jid)
    job_dir = lambda: next(iter(old.data_dir.glob(f"worker-sessions/*/jobs/{jid}")), None)  # noqa: E731
    _wait(
        lambda: (
            (d := job_dir()) is not None
            and (d / "stream.log").is_file()
            and (d / "stream.log").read_bytes() == b"before\n"
        ),
        30,
        "the first output line on disk",
    )
    sid = _session_ids(old.data_dir)[-1]
    sessions = {sid: SESSION_PLACEHOLDER}
    _wait(
        lambda: json.loads((job_dir() / "outbox.json").read_text()).get("acked") == 7, 30, "acked"
    )
    disk["running"] = _grab_disk(old.data_dir, jid, sessions)
    st.relay.stop()  # 연결 거부 — finish 는 서버에 닿지 않는다
    (st.grace.marks / f"go.{jid}").touch()

    def queued() -> bool:
        try:
            doc = json.loads((job_dir() / "outbox.json").read_text())
        except (OSError, ValueError):
            return False
        return isinstance(doc.get("finish"), dict)

    _wait(queued, 30, "the finish in outbox.json")
    disk["finish_queued"] = _grab_disk(old.data_dir, jid, sessions)
    assert old.proc is not None
    os.kill(old.proc.pid, signal.SIGKILL)
    old.proc.wait(10)
    st.relay.resume()
    st.worker(data_dir=old.data_dir)
    assert st.grace.wait_exit(jid, 60) == 1
    assert st.grace.job(jid)["exit_code"] == 5


def _scenario_git_ref(st: GoldenStack) -> None:
    st.worker()
    st.settle()
    jid = st.submit("gold_deploy", "--ref", "main")
    st.heartbeat_with(jid)
    assert st.grace.wait_exit(jid, 60) == 0


def _scenario_irreversible(st: GoldenStack) -> None:
    # 표식 잡 — 리더가 끝나면 그룹을 거두고 finish 에 `group_gone: true` 를 싣는다(결정 330)
    st.worker()
    st.settle()
    jid = st.submit("gold_irr")
    st.heartbeat_with(jid)
    assert st.grace.wait_exit(jid, 60) == 0


def run_scenario(scenario: str, tmp: Path) -> Recording:
    """시나리오 하나를 진짜 서버 · 진짜 Python 워커로 돌려 녹화한다."""
    from remote_ci_monitor import __version__

    tmp.mkdir(parents=True, exist_ok=True)
    repo_url = None
    if scenario == "git_ref":
        from gitrepo import build_remote

        repo_url = build_remote(tmp).url
    relay = scenario in ("partition", "dead_session_queue")
    (tmp / "stack").mkdir(exist_ok=True)
    st = GoldenStack(tmp / "stack", relay=relay, repo_url=repo_url)
    disk: dict[str, dict[str, bytes]] = {}
    try:
        if scenario == "dead_session_queue":
            _scenario_dead_session_queue(st, disk)
        else:
            globals()[f"_scenario_{scenario}"](st)
        st.stop_workers()
        records = [r for r in st.recorder.snapshot() if r["complete"]]
    finally:
        st.close()
    allowed = load_allowed()
    lines = normalize(records, allowed)
    return Recording(scenario, records, lines, disk, __version__, sys.platform)


def write_recording(rec: Recording) -> list[Path]:
    """골든 파일을 쓴다(`tools/worker_golden.py --record`)."""
    written = [golden_path(rec.scenario), SEQUENCE_PATH]
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    golden_path(rec.scenario).write_text(dump_lines(rec.lines), encoding="utf-8")
    scenarios = read_sequences()
    scenarios[rec.scenario] = sequence_of(rec.records)
    ordered = {name: scenarios[name] for name in SCENARIOS if name in scenarios}
    SEQUENCE_PATH.write_text(
        json.dumps({"about": SEQUENCE_ABOUT, "scenarios": ordered}, indent=1) + "\n",
        encoding="utf-8",
    )
    for state, files in rec.disk.items():
        folder = DISK_DIR / state
        if folder.exists():
            shutil.rmtree(folder)
        for name, data in files.items():
            p = folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            written.append(p)
    return written


def recording_texts(rec: Recording) -> dict[str, str]:
    """`--record` 가 쓸 글(골든 파일 이름 → 글) — 쓰기 전에 `private_hits` 가 읽는다."""
    out = {
        golden_path(rec.scenario).name: dump_lines(rec.lines),
        SEQUENCE_PATH.name: json.dumps(sequence_of(rec.records)),
    }
    for state, files in rec.disk.items():
        for name, data in files.items():
            out[f"disk/{state}/{name}"] = data.decode("utf-8", "replace")
    return out


def scratch_dir() -> Path:
    """녹화용 임시 폴더 — 이름은 무작위다."""
    import tempfile

    return Path(tempfile.mkdtemp(prefix=f"rcm-golden-{secrets.token_hex(3)}-"))


def python_path() -> None:
    """`tools/worker_golden.py` 가 시험 도우미를 들여오게 `tests/` 와 `src/` 를 경로 앞에 둔다."""
    for p in (ROOT / "tests", ROOT / "src"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
