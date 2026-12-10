"""워커 와이어 · 디스크 골든의 시험(M5u §4.1 · RW10 · §8).

- 대조기(`tests/worker_golden.compare`)가 키 집합 · 값 · 순서의 차이를 잡고,
  `rust_only_keys` 는 Rust 를 대조할 때만 뺀다.
- 커밋된 골든(`tests/golden/worker/`)이 열 시나리오를 다 갖고 RW10 이 못 박는 자리를 담는다.
- 지금의 Python 워커를 시나리오마다 진짜 서버 앞의 녹화기로 다시 돌려 골든과 같은지 본다(`slow`).
  골든이 낡으면 빨갛고, 버전을 올리거나 다른 머신에서 돌려도 초록이다(값은 타입만 본다).
- 디스크 골든을 Python 이 읽고 다시 쓰면 같은 바이트다.
- 골든과 벡터에 개인정보(홈 경로 · 호스트 이름 · 사용자 이름 · 토큰 · 사설 IP · 자리표 밖의
  긴 hex)가 없다(§8).
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import worker_golden as wg
from home_isolation import isolated_home_env, points_outside
from remote_ci_monitor import __version__
from remote_ci_monitor import remote_worker as rw
from remote_ci_monitor.config import WorkerConfig

VECTORS_DIR = wg.ROOT / "tests" / "vectors" / "worker"


@pytest.fixture(scope="module")
def allowed():
    return wg.load_allowed()


@pytest.fixture(scope="module")
def success():
    return wg.read_golden("success")


def _line(lines, method, path):
    return next(x for x in lines if (x["method"], x["path"]) == (method, path))


def _record(method, target, headers, body: bytes | None):
    return {
        "method": method,
        "target": target,
        "headers": headers,
        "body": body,
        "body_len": len(body or b""),
        "body_sha256": None,
        "trailing_bytes": 0,
        "complete": True,
        "status": 200,
    }


# ── 대조기 ──────────────────────────────────────────────────────────────────


def test_rw10_the_golden_compares_equal_to_itself(success, allowed):
    assert wg.compare(success, copy.deepcopy(success), allowed) == []


def test_rw10_an_extra_body_key_from_python_is_a_difference(success, allowed):
    # RW10: 키 집합이 골든과 같아야 한다 — Python 이 `worker_impl` 을 보내면 빨갛다
    actual = copy.deepcopy(success)
    reg = _line(actual, "POST", "/worker/register")
    reg["body"]["worker_impl"] = "rust"
    reg["body_keys"].append("worker_impl")
    problems = wg.compare(success, actual, allowed)
    assert any("key shape not in the golden" in p for p in problems), problems


def test_rw10_rust_only_keys_are_dropped_only_for_a_rust_run(success, allowed):
    # RW10: Rust 만 보내는 등록 키 `worker_impl` 은 `rust_only_keys` 로 Rust 대조에서만 허용된다
    actual = copy.deepcopy(success)
    reg = _line(actual, "POST", "/worker/register")
    reg["body"]["worker_impl"] = "rust"
    reg["body_keys"].append("worker_impl")
    assert wg.compare(success, actual, allowed, impl="rust") == []
    other = copy.deepcopy(success)
    claim = _line(other, "POST", "/worker/claim")
    claim["body"]["worker_impl"] = "rust"
    claim["body_keys"].append("worker_impl")
    assert wg.compare(success, other, allowed, impl="rust") != []  # 등록 밖에서는 허용 없음


def test_rw10_a_missing_body_key_is_a_difference(success, allowed):
    actual = copy.deepcopy(success)
    claim = _line(actual, "POST", "/worker/claim")
    del claim["body"]["claim_seq"]
    claim["body_keys"].remove("claim_seq")
    problems = wg.compare(success, actual, allowed)
    assert any("golden key shape not sent" in p for p in problems), problems


def test_rw10_a_missing_header_is_a_difference(success, allowed):
    # 본문 없는 라우트의 `X-RCM-Worker-Session` 헤더를 빼면 빨갛다
    actual = copy.deepcopy(success)
    tree = next(x for x in actual if x["path"].endswith("/tree"))
    tree["header_names"].remove("x-rcm-worker-session")
    del tree["headers"]["x-rcm-worker-session"]
    problems = wg.compare(success, actual, allowed)
    assert any("/tree" in p and "key shape" in p for p in problems), problems


def test_rw10_key_order_in_the_body_is_compared(success, allowed):
    actual = copy.deepcopy(success)
    reg = _line(actual, "POST", "/worker/register")
    reg["body_keys"] = list(reversed(reg["body_keys"]))
    assert wg.compare(success, actual, allowed) != []


def test_rw10_a_changed_value_is_a_difference(success, allowed):
    actual = copy.deepcopy(success)
    _line(actual, "POST", "/worker/register")["body"]["worker_protocol"] = 3
    problems = wg.compare(success, actual, allowed)
    assert any("values not in the golden" in p for p in problems), problems


def test_rw10_a_missing_or_extra_route_is_a_difference(success, allowed):
    actual = [x for x in copy.deepcopy(success) if x["path"] != "/worker/capabilities"]
    assert "missing route: POST /worker/capabilities" in wg.compare(success, actual, allowed)
    extra = copy.deepcopy(success) + [{**copy.deepcopy(success[0]), "path": "/worker/new"}]
    assert "unexpected route: GET /worker/new" in wg.compare(success, extra, allowed)


def test_rw10_the_order_of_a_jobs_reports_is_compared(success, allowed):
    actual = copy.deepcopy(success)
    phases = [i for i, x in enumerate(actual) if x["path"].endswith("/phase")]
    a, b = phases[0], phases[1]
    actual[a], actual[b] = actual[b], actual[a]
    problems = wg.compare(success, actual, allowed)
    assert any("order differs" in p for p in problems), problems


def test_rw10_registering_first_is_compared(success, allowed):
    actual = copy.deepcopy(success)
    reg = next(i for i, x in enumerate(actual) if x["path"] == "/worker/register")
    actual.insert(0, actual.pop(reg))
    problems = wg.compare(success, actual, allowed)
    assert any("start order differs" in p for p in problems), problems


# ── 정규화 ──────────────────────────────────────────────────────────────────


def test_rw10_typed_values_hide_machine_values_but_keep_keys_and_order(allowed):
    # RW10 · F68: 등록의 `host_name` · `version` · `host` 아홉 값은 타입만, 키 이름과 순서는 대조
    keys = list(rw.HOST_KEYS)

    def reg(host: dict, name: str, version: str) -> dict:
        body = {
            "worker_session_id": "0" * 32,
            "pool": "linux",
            "lanes": 1,
            "host_name": name,
            "version": version,
            "worker_protocol": 2,
            "previous_sessions": [],
            "unverified_sessions": [],
            "host": host,
        }
        headers = [("User-Agent", f"rcm/{version}"), ("Content-Type", "application/json")]
        return _record("POST", "/worker/register", headers, json.dumps(body).encode())

    a = {k: f"a-{k}" for k in keys}
    b = {k: f"b-{k}" for k in keys}
    la = wg.normalize([reg(a, "mac-a", "0.12.0")], allowed)
    lb = wg.normalize([reg(b, "linux-b", "9.9.9")], allowed)
    assert wg.compare(la, lb, allowed) == []
    assert list(la[0]["body"]["host"]) == keys
    assert la[0]["headers"]["user-agent"] == "<rcm/version>"
    shuffled = dict(reversed(list(b.items())))
    lc = wg.normalize([reg(shuffled, "x", "0.12.0")], allowed)
    assert wg.compare(la, lc, allowed) != []


def _heartbeat(cpu):
    body = {
        "worker_session_id": "0" * 32,
        "jobs": [],
        "seq": 1,
        "claims_settled": 0,
        "host_sample": {"cpu": cpu, "load": [1.0]},
    }
    headers = [("Content-Type", "application/json")]
    return _record("POST", "/worker/heartbeat", headers, json.dumps(body).encode())


def test_rw10_a_star_path_keeps_the_inner_key_names(allowed):
    # P3 LOW: `body.host_sample.*` 가 안쪽 dict 를 `<dict>` 로 납작하게 하면 `cpu` 안의 키 이름을
    # 대조하지 않는다. 안쪽 dict 는 키 이름 · 순서를 남기고 값만 타입으로 바꾼다
    a = wg.normalize([_heartbeat({"busy": 0.5, "cores": [0.1]})], allowed)
    b = wg.normalize([_heartbeat({"busy": 0.9, "cores": [0.7, 0.2]})], allowed)
    assert wg.compare(a, b, allowed) == []
    assert a[0]["body"]["host_sample"]["cpu"] == {"busy": "<float>", "cores": "<list>"}
    renamed = wg.normalize([_heartbeat({"busy_pct": 0.5, "cores": [0.1]})], allowed)
    assert wg.compare(a, renamed, allowed) != []


def test_rw12_b_a_large_body_line_keeps_its_length_and_hash_as_types(allowed):
    # RW12 (b) · P3 LOW: 녹화기가 들지 않은 큰 본문(64 KiB 초과)의 줄은 `body` 없이 `body_len` ·
    # `body_sha256` 만 싣고 둘은 타입으로 본다. 같은 라우트에 작은 본문이 오면 다르다
    headers = [("Content-Type", "application/x-tar"), ("X-RCM-Worker-Session", "0" * 32)]
    big = _record("PUT", "/worker/jobs/1/artifacts", headers, None)
    big["body_len"] = 70_000
    big["body_sha256"] = "ab" * 32
    (line,) = wg.normalize([big], allowed)
    assert line["body_keys"] == [] and "body" not in line
    assert (line["body_len"], line["body_sha256"]) == ("<int>", "<sha256>")
    other = dict(big, body_len=9_000_000, body_sha256="cd" * 32)
    assert wg.compare([line], wg.normalize([other], allowed), allowed) == []
    small = wg.normalize([_record("PUT", "/worker/jobs/1/artifacts", headers, b"x" * 10)], allowed)
    assert wg.compare([line], small, allowed) != []


def test_rw10_the_allowed_file_has_the_two_branches(allowed):
    assert allowed["rust_only_keys"] == {"POST /worker/register": ["worker_impl"]}
    typed = set(allowed["typed_values"])
    for path in (
        "headers.user-agent",
        "body.worker_session_id",
        "body.finished_at",
        "body.version",
        "body.host_name",
        "body.host.*",
        "body.host_sample.*",
        "body.presets.*.*",
        "body.host_key",
    ):
        assert path in typed, path


LINUX_GPU = {
    "util_pct": "<int>",
    "mem_used_bytes": "<int>",
    "mem_total_bytes": "<int>",
    "source": "<str>",
}


def _linux(lines, *, host=None, memory=None, sample=None):
    """골든(macOS) 줄을 Linux 워커가 보내는 꼴로 바꾼 사본. 인자는 그 위에 덮을 값이다."""
    out = copy.deepcopy(lines)
    for line in out:
        body = line.get("body")
        if not isinstance(body, dict):
            continue
        if "host" in body:
            body["host"].update({"os_like": "<str>", "rosetta": "<null>"} | (host or {}))
        if "host_sample" in body:
            body["host_sample"]["memory"].update({"compressed_bytes": "<null>"} | (memory or {}))
            body["host_sample"].update({"gpu": dict(LINUX_GPU)} | (sample or {}))
    return out


NO_GPU = {"gpu": "<null>", "gpu_note": "<str>", "gpu_note_code": "<str>"}


@pytest.mark.parametrize(
    "changes",
    [{}, {"host": {"os_like": "<null>"}}, {"sample": NO_GPU}],
    ids=["nvidia", "no-id-like", "no-gpu"],
)
def test_rw10_a_linux_worker_matches_the_golden_recorded_on_macos(success, allowed, changes):
    # 첫 Linux 전체 실행: Linux 에 없는 값(Rosetta · 압축 메모리)과 있는 값(ID_LIKE · GPU 메모리
    # 크기)이 macOS 골든과 달라 열한 시나리오가 빨갰다. 배포판은 ID_LIKE 가, 머신은 GPU 가 없을 수
    # 있다
    actual = _linux(success, **changes)
    assert wg.compare(success, actual, allowed, platform="linux") == []
    assert wg.compare(success, actual, allowed) != []  # macOS 의 대조는 그대로 엄격하다


@pytest.mark.parametrize(
    "changes",
    [
        {"host": {"rosetta": "<bool>"}},  # Linux 는 Rosetta 를 모른다고 보낸다
        {"host": {"os_like": "<list>"}},
        {"host": {"arch": "<null>"}},  # 표에 없는 칸은 골든과 그대로 견준다
        {"memory": {"compressed_bytes": "<int>"}},
        {"memory": {"used_bytes": "<null>"}},
        {"sample": {"gpu": LINUX_GPU | {"mem_total_bytes": "<null>"}}},
        {"sample": {"gpu": LINUX_GPU | {"mem_total_bytes": "<str>"}}},
        {"sample": {"gpu": LINUX_GPU | {"name": "<str>"}}},
        {"sample": {"gpu": dict(reversed(LINUX_GPU.items()))}},  # 안쪽 키의 순서
        {"sample": {"gpu_note": "<str>"}},  # GPU 값이 있으면 이유가 없다
        {"sample": NO_GPU | {"gpu_note_code": "<null>"}},  # GPU 가 없으면 이유가 있다
    ],
)
def test_rw10_another_form_from_a_linux_worker_is_still_a_difference(success, allowed, changes):
    actual = _linux(success, **changes)
    problems = wg.compare(success, actual, allowed, platform="linux")
    assert any("values not in the golden" in p for p in problems), problems


def test_rw10_a_linux_worker_that_sends_the_macos_forms_is_a_difference(success, allowed):
    assert wg.compare(success, success, allowed, platform="linux") != []


def test_rw10_the_version_is_asserted_separately():
    # 등록 `version` 과 User-Agent 꼬리는 도는 빌드의 버전과 같아야 한다
    body = json.dumps({"version": "0.0.1"}).encode()
    rec = _record("POST", "/worker/register", [("User-Agent", "rcm/0.0.1")], body)
    assert wg.version_problems([rec], "0.0.1") == []
    assert wg.version_problems([rec], __version__) != []


# ── 커밋된 골든 ──────────────────────────────────────────────────────────────


def test_rw10_every_scenario_has_a_golden_that_starts_by_registering():
    # RW10 의 열 시나리오 + 표식 잡(finish 의 `group_gone`, P3 LOW)
    assert len(wg.SCENARIOS) == 11 and wg.SCENARIOS[-1] == "irreversible"
    for name in wg.SCENARIOS:
        lines = wg.read_golden(name)
        assert [x["n"] for x in lines] == list(range(len(lines))), name
        start = [wg.route(x) for x in lines[:3]]
        # 등록 전 spec 도 설정의 풀을 묻는다(M5t-c PR3 §13 「PR3」 13번, M5u F71) — 질의는 등록
        # 본문의 `pool` 과 같다
        pool = lines[2]["body"]["pool"]
        assert pool == "linux", name
        spec = f"GET /worker/spec?pool={pool}"
        assert start == [spec, "GET /api/whoami", "POST /worker/register"], name


def _pair_wire(lines) -> list[str]:
    """짝지은 워커만 보내는 와이어(M5t-c PR3: `POST /pair/hello` · `X-RCM-Pair-Nonce` · 등록의
    `pair_proof`)가 나온 자리."""
    hits = []
    for x in lines:
        r = wg.route(x)
        if x["path"].startswith("/pair/"):
            hits.append(f"route {r}")
        if any(h.startswith("x-rcm-pair-") for h in x["header_names"]):
            hits.append(f"pair header on {r}")
        if any(k.startswith("pair_") for k in x["body_keys"]):
            hits.append(f"pair key on {r}")
    return hits


def test_rw10_the_golden_records_only_the_unpaired_worker(success):
    # RW10 · 결정 379 · 390: Rust 는 짝짓기를 옮기지 않고 `pair_secret` 을 기동 전에 거절한다.
    # 그래서 Rust 와 대조할 골든은 짝짓지 않은 워커의 와이어뿐이다
    for name in wg.SCENARIOS:
        assert _pair_wire(wg.read_golden(name)) == [], name
    hello = copy.deepcopy(_line(success, "POST", "/worker/register"))
    hello["path"] = "/pair/hello"
    reg = copy.deepcopy(_line(success, "POST", "/worker/register"))
    reg["header_names"] = sorted([*reg["header_names"], "x-rcm-pair-nonce"])
    reg["body_keys"] = [*reg["body_keys"], "pair_proof"]
    assert _pair_wire([hello, reg]) == [
        "route POST /pair/hello",
        "pair header on POST /worker/register",
        "pair key on POST /worker/register",
    ]


def test_rw10_the_golden_locks_sessions_headers_and_body_keys():
    # RW10 의 「못 박을 것」
    no_session = {"/worker/spec", "/api/health", "/api/whoami"}
    seen_routes: set[str] = set()
    for name in wg.SCENARIOS:
        for x in wg.read_golden(name):
            r = wg.route(x)
            seen_routes.add(r.split("/worker/jobs/")[0] + ("job" if "/jobs/" in r else ""))
            h = x["headers"]
            assert h["connection"] == "close" and h["authorization"] == "<bearer>", (name, r)
            assert h["user-agent"] == "<rcm/version>", (name, r)
            path = x["path"].split("?")[0]
            if path in no_session:
                assert "x-rcm-worker-session" not in h and x["body"] == "<empty>", (name, r)
                continue
            if isinstance(x["body"], dict):
                assert x["body_keys"][0] == "worker_session_id", (name, r)
                assert x["body"]["worker_session_id"] == "<hex32>", (name, r)
            else:
                assert h["x-rcm-worker-session"] == "<hex32>", (name, r)
            if path.endswith("/log"):
                assert h["x-rcm-log-offset"] == "<digits>", (name, r)
            body = x["body"] if isinstance(x["body"], dict) else {}
            if path == "/worker/register":
                assert x["body_keys"][1:] == [
                    "pool",
                    "lanes",
                    "host_name",
                    "version",
                    "worker_protocol",
                    "previous_sessions",
                    "unverified_sessions",
                    "host",
                ]
                assert body["worker_protocol"] == 2 and list(body["host"]) == list(rw.HOST_KEYS)
            if path == "/worker/heartbeat":
                assert x["body_keys"][1:4] == ["jobs", "seq", "claims_settled"]
                assert set(x["body_keys"][4:]) <= {"host_sample"}
            if path == "/worker/claim":
                assert x["body_keys"][1:] == ["lane", "wait_seconds", "claim_seq"]
            if path.endswith("/finish"):
                assert x["body_keys"][1:3] == ["outcome", "exit_code"]
                if "finished_at" in body:
                    assert body["finished_at"] == "<isoZ>"
    for route in ("POST /worker/register", "POST /worker/heartbeat", "POST /worker/claim"):
        assert route in seen_routes
    golden = {n: wg.read_golden(n) for n in wg.SCENARIOS}
    dead = [x for x in golden["dead_session_queue"] if x["path"] == "/worker/register"]
    assert any(x["body"]["previous_sessions"] == ["<hex32>"] for x in dead)
    assert any(x["method"] == "PUT" for x in golden["artifacts"])
    fenced = [x for x in golden["fencing"] if x["path"].endswith("/finish")]
    assert any(x["body"].get("summary_code") == "worker_replaced" for x in fenced)


@pytest.mark.slow
@pytest.mark.parametrize("scenario", wg.SCENARIOS)
def test_rw10_the_python_worker_still_matches_the_golden(scenario, tmp_path, allowed, monkeypatch):
    # RW10: 지금 Python 워커가 녹화한 골든과 같다. 다르면 `tools/worker_golden.py --record` 로
    # 같은 PR 에서 다시 녹화한다(§4.10). 이름대로 선택기(`RCM_TEST_WORKER_IMPL=rust`)와 상관없이
    # Python 워커로 돈다 — Rust 판 대조는 `test_e2e_worker_impl_m5u.py` 의 짝 시험이다
    import conftest

    monkeypatch.setenv(conftest.PRODUCT_IMPL_ENV, "python")
    monkeypatch.delenv(conftest.PRODUCT_BINARY_ENV, raising=False)
    rec = wg.run_scenario(scenario, tmp_path)
    registers = [r for r in rec.records if r["target"] == "/worker/register"]
    assert registers, rec.records
    # Rust 만 등록에 `worker_impl` 을 싣는다(Q9 (a)) — 없으면 Python 워커가 돌았다
    assert not any("worker_impl" in json.loads(r["body"]) for r in registers), registers
    assert wg.version_problems(rec.records, __version__) == []
    assert wg.connection_problems(rec.records) == []
    golden = wg.read_golden(scenario)
    assert wg.compare(golden, rec.lines, allowed, platform=rec.platform) == []
    # 디스크 · 횟수 · 순서까지 — `--check` 와 같은 함수다(P3 MED1 · MED2)
    assert wg.recording_problems(rec, allowed) == []


# ── 디스크 골든 ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("state", sorted(wg.DISK_STATES))
def test_rw10_the_disk_golden_is_what_python_reads_and_writes_back(state, tmp_path):
    # §4.1 의 2: 바이트 꼴은 Python 이 쓰는 json.dumps(sort_keys=True) 다. 읽어 다시 쓰면 같다
    files = wg.read_disk_golden(state)
    assert set(files) == {"owner.json", "ok_at.json"} | {f"jobs/1/{n}" for n in wg.JOB_FILES}
    src = wg.DISK_DIR / state
    ob = rw.JobOutbox.load(src / "jobs" / "1")
    assert ob is not None
    out = tmp_path / "jobs" / "1"
    out.mkdir(parents=True)
    ob.folder = out
    ob.save()
    assert (out / "outbox.json").read_bytes() == files["jobs/1/outbox.json"]
    assert files["jobs/1/stream.log"].startswith(b"before\n")
    if state == "finish_queued":
        assert ob.finish is not None and ob.finish["exit_code"] == 5
    else:
        assert ob.finish is None and ob.acked == 7


@pytest.mark.parametrize("state", sorted(wg.DISK_STATES))
def test_rw10_the_disk_golden_is_what_the_python_producers_write(state, tmp_path, monkeypatch):
    # §4.1 의 2 · P3 MED1: `_write_json` 을 되울리지 않고 실제 생산자를 골든의 값으로 돌린다 —
    # `prepare_sessions`(owner.json, remote_worker.py:2095) · `_write_claim`(:2208) ·
    # `_write_proc`(:2216) · `mark_ok`(ok_at.json, :2267). 쓴 바이트가 골든과 같다
    files = wg.read_disk_golden(state)
    claim = json.loads(files["jobs/1/claim.json"])
    proc = json.loads(files["jobs/1/proc.json"])
    cfg = WorkerConfig(server=wg.OWNER_SERVER, token="t", data_dir=str(tmp_path / "data"))
    w = rw.RemoteWorker(cfg, log=lambda message: None)
    monkeypatch.setattr(w, "_token_name", lambda: "build-02")
    w.prepare_sessions()
    try:
        folder = w.session_dir
        assert folder is not None
        w._write_claim(1, claim["irreversible"], claim["disconnect_grace_seconds"])
        monkeypatch.setattr(rw, "process_start", lambda pid: proc["start"])
        w._write_proc(1, proc["pgid"])
        w.mark_ok(wg.DISK_WALL_EPOCH, 10_000.0)
        for name in ("owner.json", "ok_at.json", "jobs/1/claim.json", "jobs/1/proc.json"):
            assert (folder / name).read_bytes() == files[name], name
    finally:
        os.close(w._session_fd)


def test_rw10_a_placeholder_replaces_only_a_value_of_the_producers_form():
    # P3 MED1: 자리표가 값의 꼴까지 지우면 Rust 가 다른 꼴(`…Z` · 정수 pgid)을 써도 디스크 골든이
    # 같아 보인다. 생산자의 꼴인 값만 자리표로 바꾸고, 다른 꼴은 그대로 남아 대조에서 빨갛다
    good = json.dumps({"wall": "2026-11-29T01:02:03.456789+00:00"}).encode()
    assert wg.normalize_disk("ok_at.json", good, {}) == wg.read_disk_golden("running")["ok_at.json"]
    for other in ("2026-11-29T01:02:03.456789Z", "2026-11-29 01:02:03", 1767571200):
        raw = json.dumps({"wall": other}).encode()
        assert json.loads(wg.normalize_disk("ok_at.json", raw, {}))["wall"] == other
    raw = json.dumps({"pgid": "4242", "start": "ps:x"}).encode()
    assert json.loads(wg.normalize_disk("proc.json", raw, {}))["pgid"] == "4242"


S0, S1 = "a" * 32, "b" * 32


def _req(method, path, body=None, session=None):
    headers = [("User-Agent", f"rcm/{__version__}"), ("Connection", "close")]
    raw = None
    if body is not None:
        headers.append(("Content-Type", "application/json"))
        raw = json.dumps(body).encode()
    elif session is not None:
        headers.append(("X-RCM-Worker-Session", session))
    return _record(method, path, headers, raw)


def _start(session):
    return [
        _req("GET", "/worker/spec?pool=linux"),
        _req("POST", "/worker/register", {"worker_session_id": session, "version": __version__}),
        _req("POST", "/worker/capabilities", {"worker_session_id": session}),
        _req("POST", "/worker/heartbeat", {"worker_session_id": session, "jobs": []}),
    ]


def _job(session, *steps):
    out = [_req("POST", "/worker/claim", {"worker_session_id": session})]
    for step in steps:
        if step == "tree":
            out.append(_req("GET", "/worker/jobs/1/tree", session=session))
        elif step == "log":
            out.append(_req("POST", "/worker/jobs/1/log", {"worker_session_id": session}))
        elif step.startswith("finish="):
            body = {"worker_session_id": session, "outcome": step.split("=")[1]}
            out.append(_req("POST", "/worker/jobs/1/finish", body))
        else:
            body = {"worker_session_id": session, "phase": step}
            out.append(_req("POST", "/worker/jobs/1/phase", body))
    return out


def _fake_records(scenario):
    """시나리오가 서버에 남기는 요청 — 시간에 기대는 줄(heartbeat · claim · log 수)은 하나씩만."""
    if scenario == "fencing":
        return [
            *_start(S0),
            *_job(S0, "materializing", "tree", "executing"),
            *_start(S1),
            *_job(S0, "finish=lost")[1:],
        ]
    if scenario == "dead_session_queue":
        return [
            *_start(S0),
            *_job(S0, "tree", "materializing", "executing", "log", "log"),
            *_job(S0, "finish=failed")[1:],
            *_start(S1),
        ]
    raise AssertionError(scenario)


def _check(monkeypatch, capsys, scenario, records, disk=None):
    """`tools/worker_golden.py --check` 를 녹화 대신 주어진 기록으로 돌린다(종료 코드, 출력)."""
    tool = _load_tool()
    if disk is None:
        disk = {s: wg.read_disk_golden(s) for s, sc in wg.DISK_STATES.items() if sc == scenario}
    rec = wg.Recording(scenario, records, wg.read_golden(scenario), disk, __version__)
    monkeypatch.setattr(wg, "run_scenario", lambda name, tmp: rec)
    code = tool.main(["--check", "--scenario", scenario])
    return code, capsys.readouterr().out


def _load_tool():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "worker_golden_tool", wg.ROOT / "tools" / "worker_golden.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rw10_check_compares_the_disk_too(monkeypatch, capsys):
    # P3 MED1: `--check` 가 녹화한 디스크(`rec.disk`)를 디스크 골든과 견준다 — 한 바이트가 달라도
    # 빨갛고, 같으면 초록이다
    scenario = "dead_session_queue"
    code, out = _check(monkeypatch, capsys, scenario, _fake_records(scenario))
    assert code == 0, out
    disk = {s: dict(wg.read_disk_golden(s)) for s in wg.DISK_STATES}
    disk["finish_queued"]["jobs/1/outbox.json"] = disk["finish_queued"][
        "jobs/1/outbox.json"
    ].replace(b'"exit_code": 5', b'"exit_code": 6')
    code, out = _check(monkeypatch, capsys, scenario, _fake_records(scenario), disk)
    assert code == 1 and "finish_queued" in out and "outbox.json" in out, out
    del disk["running"]
    code, out = _check(monkeypatch, capsys, scenario, _fake_records(scenario), disk)
    assert code == 1 and "running" in out, out


def test_rw10_counts_and_order_that_do_not_depend_on_time_are_compared(monkeypatch, capsys):
    # RW10 「요청마다 … 순서가 골든과 같다」 · P3 MED2: 같은 줄을 한 번만 남기는 줄 대조는 횟수를
    # 못 본다. 시간에 기대지 않는 횟수 · 순서를 따로 본다 — finish 를 두 번 보내도, 둘째 세션의
    # 등록을 빼도, finish 뒤에 로그를 보내도, finish 와 등록의 차례가 바뀌어도 빨갛다
    base = _fake_records("fencing")
    code, out = _check(monkeypatch, capsys, "fencing", base)
    assert code == 0, out
    finish = base[-1]
    code, out = _check(monkeypatch, capsys, "fencing", [*base, finish])
    assert code == 1 and "finish" in out, out
    second = [
        r for r in base if not (r["target"] == "/worker/register" and S1.encode() in r["body"])
    ]
    code, out = _check(monkeypatch, capsys, "fencing", second)
    assert code == 1 and "register" in out, out
    late_log = [*base, _req("POST", "/worker/jobs/1/log", {"worker_session_id": S0})]
    code, out = _check(monkeypatch, capsys, "fencing", late_log)
    assert code == 1 and "after its finish" in out, out
    early = [*base[:-1]]
    at = next(i for i, r in enumerate(early) if r["target"] == "/worker/register" and i > 1)
    early.insert(at, finish)
    code, out = _check(monkeypatch, capsys, "fencing", early)
    assert code == 1 and "order" in out, out


def test_rw10_the_count_rules_hold_for_any_recording():
    # P3 MED2: 순서 골든이 없어도(새 시나리오를 처음 녹화할 때도) 맞아야 하는 규칙 — `--record` 도
    # 이것을 보고 어긋난 녹화는 쓰지 않는다
    base = _fake_records("fencing")
    assert wg.rule_problems(base) == []
    finish = base[-1]
    assert wg.rule_problems([*base, finish]) == ["job 1: 2 finish requests (want 1)"]
    assert wg.rule_problems(base[:-1]) == ["job 1: 0 finish requests (want 1)"]
    put = _req("PUT", "/worker/jobs/1/artifacts", session=S0)
    assert wg.rule_problems([*base[:-1], put, put, finish]) == [
        "job 1: 2 artifact uploads (want at most 1)"
    ]
    late = _req("POST", "/worker/jobs/1/phase", {"worker_session_id": S0, "phase": "executing"})
    assert wg.rule_problems([*base, late]) == ["job 1: POST phase after its finish"]


def test_rw10_record_refuses_to_write_private_values(monkeypatch, capsys):
    # §8 · P3 LOW: `--record` 는 쓰기 전에 `private_hits` 를 돌리고, 걸리면 그 시나리오를 쓰지
    # 않고 종료 1 이다
    tool = _load_tool()
    lines = copy.deepcopy(wg.read_golden("success"))
    _line(lines, "POST", "/worker/register")["body"]["pool"] = "/Users/someone/pool"
    records = [*_start(S0), *_job(S0, "materializing", "tree", "executing", "finish=succeeded")]
    rec = wg.Recording("success", records, lines, {}, __version__)
    monkeypatch.setattr(wg, "run_scenario", lambda name, tmp: rec)
    written: list = []
    monkeypatch.setattr(wg, "write_recording", lambda r: written.append(r) or [])
    code = tool.main(["--record", "--scenario", "success"])
    err = capsys.readouterr().err
    assert code == 1 and written == [], err
    assert "home or temp path" in err, err


def test_rw10_the_sequence_golden_locks_what_each_scenario_does():
    # P3 MED2: 시나리오마다 그 시나리오만의 줄이 순서 골든에 있다. heartbeat · claim · log ·
    # spec 수는 시간에 따라 달라 담지 않는다(`tests/worker_golden.py` 모듈 설명)
    seq = {n: wg.read_sequence(n) for n in wg.SCENARIOS}
    for name, doc in seq.items():
        assert set(doc) == {"sessions", "order", "counts"}, name
        assert doc["sessions"][0][:2] == ["register", "capabilities"], name
        for job, counts in doc["counts"].items():
            assert counts["POST finish"] == 1, (name, job)
            assert counts["POST phase"] == 2, (name, job)
            assert "POST log" not in counts, (name, job)
    # 서버 재시작 뒤에는 다시 등록하지 않고(세션이 서버 DB 에 남는다) 능력 보고를 다시 보낸다
    restart = seq["server_restart"]["sessions"]
    assert len(restart) == 1 and restart[0].count("capabilities") == 2
    assert restart[0].count("register") == 1
    assert seq["fencing"]["order"] == ["register s0", "register s1", "job 1 finish s0"]
    assert seq["fencing"]["sessions"][1] == ["register", "capabilities"]
    assert seq["dead_session_queue"]["order"] == ["register s0", "job 1 finish s0", "register s1"]
    assert seq["artifacts"]["counts"]["1"]["PUT artifacts"] == 1
    assert "GET tree" not in seq["git_ref"]["counts"]["1"]  # git_ref 은 스냅샷을 받지 않는다
    outcomes = {n: [s for s in d["sessions"][0] if "finish=" in s] for n, d in seq.items()}
    assert outcomes["timeout"] == ["job 1 finish=timed_out"]
    assert outcomes["failure"] == ["job 1 finish=failed"]
    assert outcomes["cancel"] == outcomes["partition"] == ["job 1 finish=cancelled"]
    gone = [x for x in wg.read_golden("irreversible") if x["path"].endswith("/finish")]
    assert [x["body"]["group_gone"] for x in gone] == [True]  # RW10 「finish 의 group_gone」


def test_rw10_private_hits_find_what_must_not_be_committed():
    host = "build-mac.example.lan"
    assert wg.private_hits('{"p": "/Users/someone/x"}') != []
    assert wg.private_hits('{"p": "/home/someone/x"}') != []
    assert wg.private_hits('{"h": "Build-Mac"}', hostnames=[host]) != []
    assert wg.private_hits('{"u": "someone"}', users=["someone"]) != []
    assert wg.private_hits('{"s": "' + "ab" * 16 + '"}') != []
    assert wg.private_hits('{"a": "192.168.0.7"}') != []
    assert wg.private_hits('{"t": "Bearer abcdefghijklmnop"}') != []
    assert wg.private_hits('{"s": "' + wg.SESSION_PLACEHOLDER + '", "a": "127.0.0.1"}') == []


def test_rw10_private_hits_look_at_values_and_skip_the_known_fixed_words():
    # §8 · P3 MED3: 사용자 이름 `root` · `runner` 나 짧은 호스트 이름 `linux` · `build` 는 정상
    # 환경에 흔하다. 골든의 키(`host.root`, `header_names` · `body_keys` 의 칸)와 고정 낱말(풀 이름
    # `linux`, 워커 이름 `build-02`, 모듈 `runner`, 벡터의 `<root>`)에 걸리면 거짓 빨강이다
    line = {
        "header_names": ["root", "runner"],
        "body_keys": ["root", "build"],
        "body": {"host": {"root": "<bool>"}, "pool": "linux", "name": "build-02"},
        "input": {"module": "runner", "path": "<root>/usr/bin/git", "platform": "linux"},
        "about": "runner.build_env — builds the env",
    }
    common = {"users": ["root", "runner"], "hostnames": ["linux", "build"]}
    assert wg.private_hits(json.dumps(line), **common) == []
    assert wg.private_hits(json.dumps(line) + "\n" + json.dumps(line) + "\n", **common) == []
    # 값 자리의 이 머신 이름은 여전히 잡는다 — 짧은 이름도, 대소문자가 달라도
    assert wg.private_hits(json.dumps({"p": "made on CI-Mac-7"}), hostnames=["ci-mac-7.lan"])
    assert wg.private_hits(json.dumps({"u": "/opt/alice/x"}), users=["alice"]) != []
    assert wg.private_hits("before\nalice was here\n", users=["alice"]) != []  # JSON 이 아닌 파일
    # 키에만 있는 이름은 값이 아니다
    assert wg.private_hits(json.dumps({"alice": 1}), users=["alice"]) == []


def test_rw10_the_committed_golden_passes_on_a_machine_with_common_names():
    # P3 MED3: CI 러너처럼 사용자가 `runner` · `root`, 호스트가 `linux` · `build` 인 머신에서도
    # 커밋된 골든 · 벡터는 깨끗하다
    found = {}
    for p in _committed_files():
        text = p.read_text(encoding="utf-8", errors="replace")
        hits = wg.private_hits(
            text,
            hostnames=["linux", "build", "localhost"],
            users=["root", "runner"],
            hex_runs=p.is_relative_to(wg.GOLDEN_DIR),
        )
        if hits:
            found[p.relative_to(wg.ROOT).as_posix()] = hits
    assert found == {}


def _committed_files() -> list[Path]:
    out = []
    for folder in (wg.GOLDEN_DIR, VECTORS_DIR):
        out += [p for p in sorted(folder.rglob("*")) if p.is_file()]
    return out


def test_rw10_the_golden_and_the_vectors_carry_no_private_values():
    # §8: 이 머신의 홈 경로 · 호스트 이름 · 사용자 이름 · 토큰 값 · 사설 IP 가 없다
    me = wg.this_machine()
    files = _committed_files()
    assert any(p.suffix == ".jsonl" for p in files) and any(p.parent == VECTORS_DIR for p in files)
    found = {}
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        hits = wg.private_hits(text, hex_runs=p.is_relative_to(wg.GOLDEN_DIR), **me)
        if hits:
            found[p.relative_to(wg.ROOT).as_posix()] = hits
    assert found == {}


# ── 워커 구현 선택기(conftest · §4.1) ──────────────────────────────────────────


def test_the_worker_selector_is_python_by_default_and_takes_rust():
    # RW26 — PR4 부터 `rust` 를 고를 수 있다. 모르는 값은 여전히 세션 오류다
    import conftest

    assert conftest.worker_impl({}) == "python"
    assert conftest.worker_impl({"RCM_TEST_WORKER_IMPL": " Python "}) == "python"
    assert conftest.worker_impl({"RCM_TEST_WORKER_IMPL": "rust"}) == "rust"
    with pytest.raises(pytest.UsageError, match="expected one of python, rust"):
        conftest.worker_impl({"RCM_TEST_WORKER_IMPL": "go"})


def selector_child_env(tmp_path: Path, binary: Path) -> dict[str, str]:
    """고른 바이너리를 가리키는 자식 pytest 의 환경 — 진짜 홈 · XDG 폴더는 보지 않는다."""
    return {
        **isolated_home_env(tmp_path),
        "RCM_TEST_WORKER_IMPL": "rust",
        "RCM_WORKER_RUST_BINARY": str(binary),
    }


def test_the_selector_child_env_keeps_off_the_real_home(tmp_path):
    env = selector_child_env(tmp_path, tmp_path / "rcmw")
    assert points_outside(env, tmp_path) == []
    assert env["RCM_TEST_WORKER_IMPL"] == "rust"


@pytest.mark.parametrize("broken", ["missing", "not_executable", "wrong_arch"])
def test_the_selector_ends_the_session_with_an_error_instead_of_skipping(tmp_path, broken):
    # RW26 (b) — 「Python 으로 몰래 물러나 통과」를 막는다. rust 를 골랐는데 바이너리가 없거나
    # 돌 수 없으면 시험이 하나도 돌지 않고 세션 오류다(skip 이 아니다)
    binary = tmp_path / "rcmw"
    if broken == "not_executable":
        binary.write_bytes(b"\xcf\xfa\xed\xfe")
    elif broken == "wrong_arch":  # 셸 스크립트 — 어느 아키텍처의 실행 파일도 아니다
        binary.write_text("#!/bin/sh\necho 0.0.0\n")
        binary.chmod(0o755)
    env = selector_child_env(tmp_path, binary)
    node = (
        "tests/test_request_recorder_m5u.py::"
        "test_rw12_b_bytes_after_the_body_are_counted_as_trailing"
    )
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:randomly", "-p", "no:xdist", node],
        cwd=wg.ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    text = out.stdout + out.stderr
    assert out.returncode not in (0, 5), text
    assert "the Rust worker binary" in text, text
    assert "passed" not in text and "skipped" not in text, text


def test_rw10_the_golden_comparison_uses_the_selected_worker(worker_impl, success, allowed):
    # RW10 · RW26 — 골든 대조는 선택기가 이 세션에 고른 구현으로 한다(Python 판은 python, Rust 판은
    # rust). 고른 구현은 서버 · 워커 하위 프로세스가 받는 제품 env 에도 그대로 실려 있다 — Rust 판은
    # `RCM_WORKER_IMPLEMENTATION=rust` 와 바이너리 자리, Python 판은 둘 다 없다
    import conftest

    chosen = (os.environ.get(conftest.WORKER_IMPL_ENV) or "python").strip().lower()
    assert worker_impl == chosen
    if worker_impl == "rust":
        assert os.environ.get(conftest.PRODUCT_IMPL_ENV) == "rust"
        assert Path(os.environ[conftest.PRODUCT_BINARY_ENV]).is_file()
    else:
        assert conftest.PRODUCT_IMPL_ENV not in os.environ
        assert conftest.PRODUCT_BINARY_ENV not in os.environ
    assert wg.compare(success, copy.deepcopy(success), allowed, impl=worker_impl) == []
