"""M8 PR2 — 코디네이터와 서브의 도구 버전 맞추기(docs/m8-workplan.md §4.4 · IN16~IN25 · IN63 ·
IN94 · IN95 · IN139 · IN140).

앞쪽은 서버다: `/worker/spec` 의 `probes[].reference` 와 도구 키, `/api/machines` 의
`coordinator_match`. 서버는 `test_server_m5n.M5nServer`(in-process HTTP · 주입 시계)이고 설정을
TOML 로 읽는다. 뒤쪽은 `rcm doctor --role worker`: `test_doctor_cli` 의 가짜 서버(`FakeRcm`)에
손으로 쓴 명세를 주고 `to_install` · `versions_unknown` · `probes[name]` 의 새 칸을 본다. 진짜
도구 설치도 네트워크도 없다.
"""

from __future__ import annotations

import sys
from typing import Any

import pytest

import test_server_m5n as m5n
from remote_ci_monitor import doctor
from remote_ci_monitor.core import capability as cap
from test_server_m5n import FAKE_TOOL, M5nServer, ok_probe

PY = sys.executable
LOCAL = "@local"
PROBE = "xc"  # 코디네이터와 서브가 같은 이름으로 잰다
REF = "Flutter 3.47.8"

#: `xc` 를 요구하는 프리셋은 mac2 풀의 `qa` 하나뿐이다 — 기본 풀 서브에는 `xc` 가 필요 없다
PRESETS = f"""
[[presets]]
name = "ok"
argv = ["sh", "-c", "echo ok"]

[[presets]]
name = "qa"
pool = "mac2"
requires = ["{FAKE_TOOL}"]
argv = ["sh", "-c", "echo qa"]

[[tools]]
name = "{FAKE_TOOL}"
docs = "https://example.invalid/faketool"
version_probe = "{PROBE}"
version_capture = 'Flutter ([0-9.]+)'
install_argv = {{ darwin = [["brew", "install", "faketool"], ["faketool", "use", "{{version}}"]] }}
install_admin = ["linux"]
bin_dirs = {{ darwin = ["~/faketool/{{version}}/bin"] }}

[[tools]]
name = "plain"
"""


def probes_of(value: str = REF) -> str:
    return f"""
[[probes]]
name = "{PROBE}"
argv = ["{PY}", "-c", "print({value!r})"]
"""


@pytest.fixture(autouse=True)
def _own_presets(monkeypatch):
    """보고가 싣는 프리셋 사실은 이 설정의 프리셋 이름이다(`facts` 가 전 이름에 빈 사실을 깐다)."""
    monkeypatch.setattr(m5n, "PRESET_NAMES", ["ok", "qa"])


@pytest.fixture
def srv(tmp_path):
    s = M5nServer(tmp_path, probes=probes_of(), presets=PRESETS)
    s.app.measure_capabilities()  # `@local` 이 `Flutter 3.47.8` 을 잰다
    yield s
    s.close()


def report(s: M5nServer, worker: str, pool: str, value: Any = None, **probe: Any) -> None:
    """서브 하나가 등록하고 `xc` 를 보고한다. `probe` 로 상태를 통째로 준다."""
    body = probe or ok_probe(value)
    gen = s.generation(worker, pool=pool)
    status, doc = s.report(worker, gen, probes={PROBE: body})
    assert status == 200, doc


def machine(s: M5nServer, name: str) -> dict[str, Any]:
    return s.machines()[name]


# ── IN16 · IN17 · 명세의 새 키 ────────────────────────────────────────────────


def test_in16_the_reference_is_the_coordinators_own_local_value_not_a_workers(srv):
    # IN16 — 원격 W 가 3.41.9 를 보고해도 기준값은 `@local` 의 3.47.8 이다
    report(srv, "build-02", "mac2", "Flutter 3.41.9")
    status, spec = srv.spec("build-02")
    assert status == 200, spec
    assert spec["probes"] == [
        {
            "name": PROBE,
            "argv": [PY, "-c", f"print({REF!r})"],
            "timeout_seconds": 10,
            "reference": REF,
        }
    ]


def test_in16_a_local_probe_that_did_not_answer_gives_no_reference(tmp_path):
    # IN16 — 값이 아닌 것(없음 · 오류)은 기준이 아니다
    probes = '[[probes]]\nname = "xc"\nargv = ["rcm-m8-no-such-program"]\n'
    s = M5nServer(tmp_path, probes=probes, presets=PRESETS)
    try:
        s.app.measure_capabilities()
        report(s, "build-02", "mac2", "Flutter 3.41.9")
        assert [p["reference"] for p in s.spec("build-02")[1]["probes"]] == [None]
    finally:
        s.close()


def test_in17_a_coordinator_without_local_lanes_has_no_reference(tmp_path, monkeypatch):
    # IN17 — 레인 0: 서버가 스스로 재지 않으므로 모든 프로브의 reference 는 null 이다
    monkeypatch.setattr(m5n, "HEAD", m5n.HEAD.replace("lanes = 1", "lanes = 0"))
    s = M5nServer(tmp_path, probes=probes_of(), presets=PRESETS)
    try:
        s.app.measure_capabilities()
        report(s, "build-02", "mac2", "Flutter 3.41.9")
        spec = s.spec("build-02")[1]
        assert [(p["name"], p["reference"]) for p in spec["probes"]] == [(PROBE, None)]
    finally:
        s.close()


def test_in16_the_spec_tools_carry_the_new_keys_and_the_top_level_stays(srv):
    srv.generation("build-02", pool="mac2")
    spec = srv.spec("build-02")[1]
    assert set(spec) == {
        "generation",
        "probe_interval_seconds",
        "probes",
        "presets",
        "tools",
        "worker_protocol",
    }
    tools = {t["name"]: t for t in spec["tools"]}
    assert tools[FAKE_TOOL] == {
        "name": FAKE_TOOL,
        "docs": "https://example.invalid/faketool",
        "install": {},
        "install_argv": {
            "darwin": [["brew", "install", "faketool"], ["faketool", "use", "{version}"]]
        },
        "install_admin": ["linux"],
        "version_probe": PROBE,
        "version_capture": "Flutter ([0-9.]+)",
        "bin_dirs": {"darwin": ["~/faketool/{version}/bin"]},
    }
    # 키를 안 쓴 도구는 빈 값이고, 프로브 이름은 도구 이름이다
    assert tools["plain"] == {
        "name": "plain",
        "docs": "",
        "install": {},
        "install_argv": {},
        "install_admin": [],
        "version_probe": "plain",
        "version_capture": None,
        "bin_dirs": {},
    }


# ── IN18 · 옛 doctor 파서가 새 명세를 읽는다 ─────────────────────────────────


def test_in18_the_doctor_reads_a_spec_with_the_new_keys_without_complaint(srv):
    report(srv, "build-02", "mac2", REF)
    spec = srv.spec("build-02")[1]
    assert spec["probes"][0]["reference"] == REF and spec["tools"][0]["install_argv"]
    assert doctor.shape_problem(spec, doctor.ANSWER_SHAPES["/worker/spec"]) is None
    parsed = doctor.parse_spec(spec)
    assert [p.name for p in parsed.probes] == [PROBE]
    assert [p.name for p in parsed.presets] == ["qa"]
    old = {
        **spec,
        "probes": [{k: v for k, v in p.items() if k != "reference"} for p in spec["probes"]],
    }
    old["tools"] = [{k: t[k] for k in ("name", "docs", "install")} for t in spec["tools"]]
    assert parsed.hints == doctor.parse_spec(old).hints
    assert parsed.presets == doctor.parse_spec(old).presets


# ── IN95 · /api/machines 의 coordinator_match ────────────────────────────────


def five_machines(s: M5nServer) -> None:
    for name in ("w-c", "w-d"):
        s.worker_token(name)
    report(s, "build-02", "mac2", REF)  # A 같다
    report(s, "mac2-worker", "mac2", "Flutter 3.41.9")  # B 다르다
    report(s, "w-c", "mac2", state="error", value="exit 1")  # C 오류
    report(s, "w-d", "mac2", state="missing", value=None)  # D 없다
    report(s, "mbp", "default", "Flutter 3.41.9")  # E 이 풀에는 `xc` 가 필요 없다


def test_in95_each_machine_gets_one_of_five_words(srv):
    five_machines(srv)
    got = {n: machine(srv, n)["fingerprint"]["probes"][PROBE] for n in srv.machines()}
    assert LOCAL in got and "coordinator_match" not in got[LOCAL]  # `@local` 자신은 키가 없다
    assert {n: p["coordinator_match"] for n, p in got.items() if n != LOCAL} == {
        "build-02": "same",
        "mac2-worker": "differs",
        "w-c": "uncompared",
        "w-d": "missing",
        "mbp": "not_needed",
    }
    # 키만 더했다 — 값과 앞 값은 그대로다
    assert got["mac2-worker"] == {
        "state": "ok",
        "value": "Flutter 3.41.9",
        "previous": None,
        "coordinator_match": "differs",
    }


def test_in95_without_local_lanes_every_applying_machine_is_uncompared(tmp_path, monkeypatch):
    monkeypatch.setattr(m5n, "HEAD", m5n.HEAD.replace("lanes = 1", "lanes = 0"))
    s = M5nServer(tmp_path, probes=probes_of(), presets=PRESETS)
    try:
        s.app.measure_capabilities()
        five_machines(s)
        got = {
            n: m["fingerprint"]["probes"][PROBE].get("coordinator_match")
            for n, m in s.machines().items()
            if PROBE in m["fingerprint"]["probes"]
        }
        assert got == {
            "build-02": "uncompared",
            "mac2-worker": "uncompared",
            "w-c": "uncompared",
            "w-d": "uncompared",
            "mbp": "not_needed",
        }
    finally:
        s.close()


def test_in95_the_match_is_the_pure_function_of_the_core():
    # IN95 — 다섯 낱말의 규칙은 `core/capability.probe_match` 하나다(doctor 와 같이 쓴다)
    m = cap.probe_match
    assert m(True, "A", cap.PROBE_OK, "A") == "same"
    assert m(True, "A", cap.PROBE_OK, "B") == "differs"
    assert m(True, "A", cap.PROBE_MISSING, None) == "missing"
    assert m(True, "A", cap.PROBE_ERROR, "exit 1") == "uncompared"
    assert m(True, "A", cap.PROBE_TIMEOUT, None) == "uncompared"
    assert m(True, None, cap.PROBE_OK, "A") == "uncompared"
    assert m(False, "A", cap.PROBE_OK, "B") == "not_needed"
    assert cap.applying_probes([["/opt/bin/faketool", "plain"]], {"faketool": "xc"}) == {
        "xc",
        "plain",
    }
    assert cap.applying_probes([], {"faketool": "xc"}) == frozenset()


# ── 막은 시험의 짝: 서버를 한 번 더 부르는 곳 ─────────────────────────────────


def test_in95_a_remote_probe_the_pool_does_not_need_is_not_needed_even_when_equal(srv):
    report(srv, "mbp", "default", REF)
    assert machine(srv, "mbp")["fingerprint"]["probes"][PROBE]["coordinator_match"] == "not_needed"


def test_in95_the_machine_row_keys_are_the_same_with_the_new_word(srv):
    report(srv, "build-02", "mac2", REF)
    row = machine(srv, "build-02")
    assert set(row["fingerprint"]) == {"hash", "measured_at", "stale", "changed_at", "probes"}
