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


def test_rw10_the_version_is_asserted_separately():
    # 등록 `version` 과 User-Agent 꼬리는 도는 빌드의 버전과 같아야 한다
    body = json.dumps({"version": "0.0.1"}).encode()
    rec = _record("POST", "/worker/register", [("User-Agent", "rcm/0.0.1")], body)
    assert wg.version_problems([rec], "0.0.1") == []
    assert wg.version_problems([rec], __version__) != []


# ── 커밋된 골든 ──────────────────────────────────────────────────────────────


def test_rw10_every_scenario_has_a_golden_that_starts_by_registering():
    assert len(wg.SCENARIOS) == 10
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
def test_rw10_the_python_worker_still_matches_the_golden(scenario, tmp_path, allowed):
    # RW10: 지금 Python 워커가 녹화한 골든과 같다. 다르면 `tools/worker_golden.py --record` 로
    # 같은 PR 에서 다시 녹화한다(§4.10)
    rec = wg.run_scenario(scenario, tmp_path)
    assert wg.version_problems(rec.records, __version__) == []
    assert wg.connection_problems(rec.records) == []
    assert wg.compare(wg.read_golden(scenario), rec.lines, allowed) == []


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
    for name in ("jobs/1/claim.json", "jobs/1/proc.json", "ok_at.json"):
        rw._write_json(tmp_path / name, json.loads(files[name]))
        assert (tmp_path / name).read_bytes() == files[name], name
    cfg = WorkerConfig(server=wg.OWNER_SERVER)
    assert json.loads(files["owner.json"]) == rw.owner_of(cfg, "build-02")
    assert files["jobs/1/stream.log"].startswith(b"before\n")
    if state == "finish_queued":
        assert ob.finish is not None and ob.finish["exit_code"] == 5
    else:
        assert ob.finish is None and ob.acked == 7


# ── 개인정보(§8) ─────────────────────────────────────────────────────────────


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


def test_the_worker_selector_is_python_by_default_and_refuses_rust_before_pr4():
    import conftest

    assert conftest.worker_impl({}) == "python"
    assert conftest.worker_impl({"RCM_TEST_WORKER_IMPL": " Python "}) == "python"
    with pytest.raises(pytest.UsageError, match="M5u PR4"):
        conftest.worker_impl({"RCM_TEST_WORKER_IMPL": "rust"})
    with pytest.raises(pytest.UsageError, match="expected one of python"):
        conftest.worker_impl({"RCM_TEST_WORKER_IMPL": "go"})


def test_the_selector_ends_the_session_with_an_error_instead_of_skipping():
    # 「Python 으로 몰래 물러나 통과」를 막는다 — rust 를 고르면 시험이 하나도 돌지 않고 오류다
    env = {**os.environ, "RCM_TEST_WORKER_IMPL": "rust"}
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
    assert "M5u PR4" in text and "passed" not in text and "skipped" not in text, text


def test_rw10_the_golden_comparison_uses_the_selected_worker(worker_impl, success, allowed):
    assert worker_impl == "python"
    assert wg.compare(success, copy.deepcopy(success), allowed, impl=worker_impl) == []
