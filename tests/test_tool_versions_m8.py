"""M8 PR2 — 코디네이터와 서브의 도구 버전 맞추기(docs/m8-workplan.md §4.4 · IN16~IN25 · IN63 ·
IN94 · IN95 · IN139 · IN140).

앞쪽은 서버다: `/worker/spec` 의 `probes[].reference` 와 도구 키, `/api/machines` 의
`coordinator_match`. 서버는 `test_server_m5n.M5nServer`(in-process HTTP · 주입 시계)이고 설정을
TOML 로 읽는다. 뒤쪽은 `rcm doctor --role worker`: `test_doctor_cli` 의 가짜 서버(`FakeRcm`)에
손으로 쓴 명세를 주고 `to_install` · `versions_unknown` · `probes[name]` 의 새 칸을 본다. 진짜
도구 설치도 네트워크도 없다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

import test_server_m5n as m5n
from remote_ci_monitor import doctor
from remote_ci_monitor.core import capability as cap
from test_doctor_cli import LACK, env, preset, script, spec_doc, srv, svcbin, worker  # noqa: F401
from test_server_m5n import FAKE_TOOL, M5nServer, ok_probe

PY = sys.executable
LOCAL = "@local"
PROBE = "xc"  # 코디네이터와 서브가 같은 이름으로 잰다
REF = "Flutter 3.47.8"

#: `xc` 를 요구하는 프리셋은 mac2 풀의 `qa` 하나뿐이다 — 기본 풀 서브에는 `xc` 가 필요 없다
PRESETS = f"""
[[presets]]
name = "ok"
pool = "default"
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
def coord(tmp_path):
    s = M5nServer(tmp_path, probes=probes_of(), presets=PRESETS)
    s.app.measure_capabilities()  # `@local` 이 `Flutter 3.47.8` 을 잰다
    yield s
    s.close()


def report(s: M5nServer, who: str, pool: str, value: Any = None, **state: Any) -> None:
    """서브 하나가 등록하고 `xc` 를 보고한다. `state` 로 상태를 통째로 준다."""
    body = state or ok_probe(value)
    gen = s.generation(who, pool=pool)
    status, doc = s.report(who, gen, probes={PROBE: body})
    assert status == 200, doc


def machine(s: M5nServer, name: str) -> dict[str, Any]:
    return s.machines()[name]


# ── IN16 · IN17 · 명세의 새 키 ────────────────────────────────────────────────


def test_in16_the_reference_is_the_coordinators_own_local_value_not_a_workers(coord):
    # IN16 — 원격 W 가 3.41.9 를 보고해도 기준값은 `@local` 의 3.47.8 이다
    report(coord, "build-02", "mac2", "Flutter 3.41.9")
    status, spec = coord.spec("build-02")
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


def test_in16_a_local_report_of_an_older_generation_gives_no_reference(coord):
    # IN16 — 설정을 바꾼 직후(세대가 올랐고 새 `@local` 보고는 아직 없다): 옛 프로브로 잰 값은
    # 새 설정의 기준이 아니다. 화면은 잠깐 「비교하지 못함」이고 다시 재면 돌아온다
    assert coord.app.local_references() == {PROBE: REF}
    coord.app.bump_generation()
    assert coord.app.local_references() == {}
    report(coord, "build-02", "mac2", "Flutter 3.41.9")
    assert [p["reference"] for p in coord.spec("build-02")[1]["probes"]] == [None]
    coord.app.measure_capabilities()
    assert coord.app.local_references() == {PROBE: REF}


def test_in16_no_reference_while_the_new_config_is_being_settled(coord):
    # IN16 — 새 설정을 꽂고 세대를 올리기 전의 틈: 보고의 세대는 아직 같지만 프로브는 이미 새
    # 설정의 것이다. 옛 설정의 값을 새 프로브의 기준으로 내주지 않는다(`_fingerprint_of` 와 같다)
    assert coord.app.local_references() == {PROBE: REF}
    coord.app._config_settling = True
    try:
        assert coord.app.local_references() == {}
    finally:
        coord.app._config_settling = False
    assert coord.app.local_references() == {PROBE: REF}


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


def test_in16_the_spec_tools_carry_the_new_keys_and_the_top_level_stays(coord):
    coord.generation("build-02", pool="mac2")
    spec = coord.spec("build-02")[1]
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


def test_in18_the_doctor_reads_a_spec_with_the_new_keys_without_complaint(coord):
    report(coord, "build-02", "mac2", REF)
    spec = coord.spec("build-02")[1]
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


def test_in95_each_machine_gets_one_of_five_words(coord):
    five_machines(coord)
    got = {n: machine(coord, n)["fingerprint"]["probes"][PROBE] for n in coord.machines()}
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


def test_in95_a_remote_probe_the_pool_does_not_need_is_not_needed_even_when_equal(coord):
    report(coord, "mbp", "default", REF)
    assert (
        machine(coord, "mbp")["fingerprint"]["probes"][PROBE]["coordinator_match"] == "not_needed"
    )


def test_in95_the_machine_row_keys_are_the_same_with_the_new_word(coord):
    report(coord, "build-02", "mac2", REF)
    row = machine(coord, "build-02")
    assert set(row["fingerprint"]) == {"hash", "measured_at", "stale", "changed_at", "probes"}


# ══ 서브: `rcm doctor --role worker` 의 새 칸 ═══════════════════════════════════
#
# 가짜 서버(`FakeRcm`)가 손으로 쓴 명세를 준다. 서비스 PATH 의 폴더(`svcbin`)에 도구와 프로브의
# 프로그램을 두고 `PLATFORM` 을 바꿔 OS 갈래를 본다. 도구를 실제로 설치하지 않는다 — doctor 는
# 방법을 **싣기만** 한다(실행은 PR4).

LACK2 = "rcm-m8-lack2"


def tool(name: str, **kw: Any) -> dict[str, Any]:
    """`/worker/spec` 의 `tools[]` 한 칸 — 새 키가 모두 있는 꼴(`capabilities.worker_spec`)."""
    return {
        "name": name,
        "docs": kw.pop("docs", ""),
        "install": kw.pop("install", {}),
        "install_argv": kw.pop("install_argv", {}),
        "install_admin": kw.pop("install_admin", []),
        "version_probe": kw.pop("version_probe", name),
        "version_capture": kw.pop("version_capture", None),
        "bin_dirs": kw.pop("bin_dirs", {}),
        **kw,
    }


def probe(name: str, program: Path, reference: Any = "absent") -> dict[str, Any]:
    out: dict[str, Any] = {"name": name, "argv": [str(program)], "timeout_seconds": 5}
    if reference != "absent":
        out["reference"] = reference
    return out


def item(doc: dict[str, Any], name: str) -> dict[str, Any]:
    return next(i for i in doc["to_install"] if i["tool"] == name)


def versions(doc: dict[str, Any]) -> dict[str, str]:
    return {u["probe"]: u["why"] for u in doc["versions_unknown"]}


class Sub:
    """서브 하나 — 명세를 정하고 진단을 돈다."""

    def __init__(self, runner: Any, fake: Any, bins: Path):
        self.worker, self.fake, self.svcbin = runner, fake, bins

    def spec(self, *presets: dict[str, Any], probes=(), tools=()) -> None:
        self.fake.route(
            "GET", "/worker/spec", spec_doc(*presets, probes=list(probes), tools=list(tools))
        )

    def tool(self, name: str, output: str | None = "td 1.0") -> Path:
        """서비스 PATH 에 있는 프로그램 — `output` 이 None 이면 exit 1 이다."""
        body = f"echo '{output}'" if output is not None else "exit 1"
        return script(self.svcbin / name, body)

    def run(self, capsys):
        return self.worker(capsys)


@pytest.fixture
def sub(request, monkeypatch):
    """`test_doctor_cli` 의 고정물(`worker` · `srv` · `svcbin`)을 이름으로 불러 쓴다."""
    monkeypatch.setattr(doctor, "PLATFORM", "darwin")
    get = request.getfixturevalue
    return Sub(get("worker"), get("srv"), get("svcbin"))


def test_in19_missing_tools_are_listed_with_the_text_and_the_steps_of_the_config(sub, capsys):
    steps = {"darwin": [["brew", "install", "lack"], ["lack", "use", "{version}"]]}
    sub.spec(
        preset("lint", requires=(LACK, LACK2)),
        # 도구가 없으니 그 프로브도 이 컴퓨터에 없다
        probes=[probe("lack", sub.svcbin / "rcm-m8-no-lack", reference="Lack 4.5.6")],
        tools=[
            tool(
                LACK,
                docs="https://example.invalid/lack",
                install={"darwin": "brew install lack, then lack use <version>"},
                install_argv=steps,
                version_probe="lack",
                version_capture="Lack ([0-9.]+)",
                bin_dirs={"darwin": ["~/lack/{version}/bin"]},
            ),
            tool(
                LACK2,
                install={"darwin": "brew install lack2"},
                install_argv={"darwin": [["brew", "install", "lack2"]]},
            ),
        ],
    )
    code, doc = sub.run(capsys)
    assert code == 1, doc  # 빠진 도구가 있는 풀 프리셋은 지금처럼 종료 1 이다
    assert [(i["tool"], i["reason"]) for i in doc["to_install"]] == [
        (LACK, "missing"),
        (LACK2, "missing"),
    ]
    first = item(doc, LACK)
    assert first["presets"] == ["lint"]
    assert first["install"] == "brew install lack, then lack use <version>"
    assert first["docs"] == "https://example.invalid/lack"
    assert first["coordinator"] == "Lack 4.5.6" and first["here"] is None
    assert first["method"] == {
        "steps": [["brew", "install", "lack"], ["lack", "use", "4.5.6"]],
        "admin": False,
        "bin_dirs": ["~/lack/4.5.6/bin"],
    }
    assert item(doc, LACK2)["method"]["steps"] == [["brew", "install", "lack2"]]


def test_in20_a_tool_without_a_way_for_this_os_is_listed_without_inventing_one(sub, capsys):
    sub.spec(
        preset("lint", requires=(LACK, LACK2)),
        tools=[tool(LACK, install_argv={"linux": [["apt-get", "install", "lack"]]})],
    )
    code, doc = sub.run(capsys)
    assert code == 1, doc
    # LACK: 다른 OS 의 단계뿐이다 · LACK2: `[[tools]]` 에 없다 — 둘 다 방법이 null 이다
    for name in (LACK, LACK2):
        got = item(doc, name)
        assert got["reason"] == "missing" and got["method"] is None and got["install"] is None
        assert "method_refused" not in got


# M17 PR9a(결정 779): Windows 의 설치기는 허용 표에 있는 winget id 의 단계만 싣는다 —
# 이 시험이 보는 것은 `any` 키 선택이므로 `any` 단계를 표에 있는 한 줄로 준다
NODE_STEP = ("winget", "install", "--id", "OpenJS.NodeJS.LTS", "-e", "--source", "winget")


def test_in21_a_windows_worker_takes_the_any_key_when_there_is_no_windows_line(
    sub, monkeypatch, capsys
):
    monkeypatch.setattr(doctor, "PLATFORM", "win32")
    # Windows 의 서비스 PATH 는 레지스트리에서 읽는다. 읽지 못하면(Windows 가 아닌 컴퓨터) 도구를
    # 찾지 않고 목록이 빈다 — 이 시험이 보는 것은 설치 방법의 키이므로 PATH 를 정해 준다
    monkeypatch.setattr(doctor, "registry_paths", lambda: (str(sub.svcbin), ""))
    sub.spec(
        preset("lint", requires=(LACK, LACK2)),
        tools=[
            tool(
                LACK,
                install={"darwin": "brew install lack"},
                install_argv={"darwin": [["brew", "install", "lack"]]},
            ),
            tool(
                LACK2,
                install={"any": "see the docs"},
                install_argv={"any": [list(NODE_STEP)]},
            ),
        ],
    )
    code, doc = sub.run(capsys)
    assert doc["to_install"], (code, doc)
    got = item(doc, LACK)
    assert got["install"] is None and got["method"] is None
    other = item(doc, LACK2)
    assert other["install"] == "see the docs"
    assert other["method"] == {"steps": [list(NODE_STEP)], "admin": False, "bin_dirs": []}


def test_in22_a_differing_version_is_listed_with_both_values_by_version_probe(sub, capsys):
    # 도구 `rcm-m8-xcodebuild` 와 프로브 `xcode` 는 이름이 다르다 — `version_probe` 가 잇는다
    sub.tool("rcm-m8-xcodebuild")
    sub.spec(
        preset("build", requires=("rcm-m8-xcodebuild",)),
        probes=[probe("xcode", sub.tool("rcm-m8-xc-probe", "Xcode 26.5"), reference="Xcode 27.2")],
        tools=[tool("rcm-m8-xcodebuild", version_probe="xcode")],
    )
    code, doc = sub.run(capsys)
    assert code == 0, doc
    (got,) = doc["to_install"]
    assert (got["tool"], got["reason"], got["presets"]) == (
        "rcm-m8-xcodebuild",
        "differs",
        ["build"],
    )
    assert (got["here"], got["coordinator"]) == ("Xcode 26.5", "Xcode 27.2")
    assert got["method"] is None  # 한 명령으로 맞출 수 없는 도구다 — 사람이 맞춘다
    assert doc["probes"]["xcode"]["reference"] == "Xcode 27.2"
    assert doc["probes"]["xcode"]["applies"] is True


def test_in23_an_unknown_reference_is_never_listed_as_a_difference_or_as_the_same(sub, capsys):
    sub.tool("rcm-m8-tool")
    sub.spec(
        preset("build", requires=("rcm-m8-tool",)),
        probes=[probe("ver", sub.tool("rcm-m8-ver"), reference=None)],
        tools=[tool("rcm-m8-tool", version_probe="ver")],
    )
    code, doc = sub.run(capsys)
    assert code == 0, doc
    assert doc["to_install"] == []
    assert versions(doc) == {"ver": "no_coordinator_value"}
    assert doc["probes"]["ver"]["reference"] is None


def test_in24_a_spec_without_references_is_an_older_server(sub, capsys):
    sub.tool("rcm-m8-tool")
    sub.tool("rcm-m8-tool2")
    sub.spec(
        preset("build", requires=("rcm-m8-tool", "rcm-m8-tool2")),
        probes=[
            probe("one", sub.tool("rcm-m8-one")),  # `reference` 키가 아예 없다
            probe("two", sub.tool("rcm-m8-two")),
        ],
        tools=[tool("rcm-m8-tool", version_probe="one"), tool("rcm-m8-tool2", version_probe="two")],
    )
    code, doc = sub.run(capsys)
    assert code == 0, doc
    assert versions(doc) == {"one": "old_server", "two": "old_server"}
    assert doc["to_install"] == []


def test_in25_the_exit_code_ignores_to_install_and_versions_unknown(sub, capsys):
    sub.tool("rcm-m8-tool")

    def run(reference: Any):
        sub.spec(
            preset("build", requires=("rcm-m8-tool",)),
            probes=[probe("ver", sub.tool("rcm-m8-ver", "td 1.0"), reference=reference)],
            tools=[tool("rcm-m8-tool", version_probe="ver")],
        )
        return sub.run(capsys)

    same = run("td 1.0")
    assert same[1]["to_install"] == [] and same[1]["versions_unknown"] == []
    differs = run("td 2.0")
    assert [i["reason"] for i in differs[1]["to_install"]] == ["differs"]
    unknown = run(None)
    assert [u["why"] for u in unknown[1]["versions_unknown"]] == ["no_coordinator_value"]
    assert same[0] == differs[0] == unknown[0] == 0
    assert same[1]["summary"] == differs[1]["summary"] == unknown[1]["summary"]
    assert same[1]["problems"] == differs[1]["problems"] == unknown[1]["problems"] == []
    assert same[1]["undecided"] == differs[1]["undecided"] == unknown[1]["undecided"] == []


def test_in63_the_unknown_list_names_a_missing_reference_and_a_probe_that_failed_here(sub, capsys):
    for n in ("a", "b", "c"):
        sub.tool(f"rcm-m8-t{n}")
    sub.spec(
        preset("build", requires=("rcm-m8-ta", "rcm-m8-tb", "rcm-m8-tc")),
        probes=[
            probe("pa", sub.tool("rcm-m8-pa", "td 1.0"), reference=None),
            probe("pb", sub.tool("rcm-m8-pb", None), reference="td 1.0"),
            probe("pc", sub.tool("rcm-m8-pc", "td 1.0"), reference="td 1.0"),
        ],
        tools=[
            tool("rcm-m8-ta", version_probe="pa"),
            tool("rcm-m8-tb", version_probe="pb"),
            tool("rcm-m8-tc", version_probe="pc"),
        ],
    )
    _code, doc = sub.run(capsys)
    assert versions(doc) == {"pa": "no_coordinator_value", "pb": "here_error"}
    assert doc["to_install"] == []  # 같은 것 · 못 견준 것은 설치 목록이 아니다


def test_in139_a_probe_no_preset_of_this_computer_needs_does_not_apply(sub, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "PLATFORM", "linux")
    sub.tool("rcm-m8-java")
    sub.spec(
        preset("build", requires=("rcm-m8-java",)),  # 이 서브의 풀은 java 만 요구한다
        probes=[
            probe("xcode", sub.svcbin / "rcm-m8-no-xcode", reference="Xcode 27.2"),
            probe("cocoapods", sub.svcbin / "rcm-m8-no-pod", reference="1.16.2"),
            probe("java", sub.tool("rcm-m8-jp", "openjdk 17"), reference="openjdk 17"),
        ],
        tools=[
            tool("rcm-m8-xcodebuild", version_probe="xcode"),
            tool("rcm-m8-pod", version_probe="cocoapods"),
            tool("rcm-m8-java", version_probe="java"),
        ],
    )
    code, doc = sub.run(capsys)
    assert code == 0, doc
    assert {n: p["applies"] for n, p in doc["probes"].items()} == {
        "xcode": False,
        "cocoapods": False,
        "java": True,
    }
    assert doc["to_install"] == [] and doc["versions_unknown"] == []


def test_in140_a_probe_that_fails_on_this_computer_is_a_here_error_not_a_match(sub, capsys):
    sub.tool("rcm-m8-tool")
    sub.spec(
        preset("build", requires=("rcm-m8-tool",)),
        probes=[probe("ver", sub.tool("rcm-m8-ver", None), reference="td 1.0")],
        tools=[tool("rcm-m8-tool", version_probe="ver")],
    )
    _code, doc = sub.run(capsys)
    assert versions(doc) == {"ver": "here_error"}
    assert doc["to_install"] == []
    assert doc["probes"]["ver"]["state"] == "broken"


def test_in19_a_filled_step_is_checked_again_and_a_refused_one_is_named(sub, capsys):
    # 서브는 받은 단계를 `{version}` 을 채운 뒤 다시 검사한다(약속 E · IN114) — 서버가 거절했어야 할
    # 단계가 와도 실행 후보가 되지 않는다
    steps = {"darwin": [["sudo", "brew", "install", "lack"]]}
    sub.spec(preset("lint", requires=(LACK,)), tools=[tool(LACK, install_argv=steps)])
    _code, doc = sub.run(capsys)
    got = item(doc, LACK)
    assert got["method"] is None and "sudo" in got["method_refused"]
    # 채운 값이 꼴에 안 맞으면(맨 앞의 `-`) 실행하지 않고 까닭을 댄다
    steps = {"darwin": [["brew", "install", "lack@{version}"]]}
    sub.spec(
        preset("lint", requires=(LACK,)),
        probes=[probe("lack", sub.tool("rcm-m8-probe"), reference="Lack -rf")],
        tools=[tool(LACK, install_argv=steps, version_probe="lack", version_capture="Lack (.+)")],
    )
    _code, doc = sub.run(capsys)
    got = item(doc, LACK)
    assert got["method"] is None and "version" in got["method_refused"]


# ══ 격리 검토 1라운드(batch-2): 이어 쓴 값 · 빈 출력 · 없는 프로브 · 홈 가리기 ══════════════════


def stale_timeout(s: M5nServer, who: str) -> None:
    """측정은 성공했는데 다음 측정이 시한을 넘겼다 — 서버는 앞 값을 `stale` 로 이어 쓴다."""
    gen = s.generation(who, pool="mac2")
    status, doc = s.report(who, gen, probes={PROBE: {"state": "timeout", "value": None}})
    assert status == 200, doc


def test_in140_a_timed_out_probe_carrying_its_old_value_is_not_a_match(coord):
    # Opus #2 · Sonnet T2: 앞 값을 이어 쓴 것은 이번에 잰 값이 아니다 — `same` 이 아니다
    report(coord, "build-02", "mac2", REF)
    assert machine(coord, "build-02")["fingerprint"]["probes"][PROBE]["coordinator_match"] == "same"
    stale_timeout(coord, "build-02")
    got = machine(coord, "build-02")["fingerprint"]
    assert got["stale"] is True  # 실제 경로: 이어 쓴 값이다
    assert got["probes"][PROBE]["value"] == REF
    assert got["probes"][PROBE]["coordinator_match"] == "uncompared"


def test_in16_a_carried_local_value_is_not_the_reference(coord):
    # `@local` 의 이어 쓴 값도 기준이 아니다
    from remote_ci_monitor.core.capability import (
        CapabilityReport,
        ProbeResult,
        settle_fingerprint,
    )

    app = coord.app
    before = app.report_of(LOCAL)
    assert before is not None and app.local_references() == {PROBE: REF}
    held = settle_fingerprint(
        {PROBE: ProbeResult(cap.PROBE_TIMEOUT, None)}, before.fingerprint.probes
    )
    assert held.probes[PROBE].stale is True
    app._accept_report(
        LOCAL,
        lambda previous: CapabilityReport(
            worker=LOCAL,
            generation=app.generation,
            host_key=before.host_key,
            accept_any=before.accept_any,
            fingerprint=held,
            presets=before.presets,
            measured_at=before.measured_at,
        ),
        display_name="local",
    )
    assert app.local_references() == {}
    report(coord, "build-02", "mac2", REF)
    assert coord.spec("build-02")[1]["probes"][0]["reference"] is None
    assert machine(coord, "build-02")["fingerprint"]["probes"][PROBE]["coordinator_match"] == (
        "uncompared"
    )


def test_in140_an_empty_probe_output_is_no_value(tmp_path):
    # Sonnet T3: 아무것도 안 찍은 프로브는 값이 없다 — 기준값도 이 컴퓨터의 값도 아니다
    probes = f'[[probes]]\nname = "{PROBE}"\nargv = ["{PY}", "-c", "pass"]\n'
    s = M5nServer(tmp_path, probes=probes, presets=PRESETS)
    try:
        s.app.measure_capabilities()
        assert machine(s, "@local")["fingerprint"]["probes"][PROBE]["value"] == ""
        report(s, "build-02", "mac2", REF)
        report(s, "mac2-worker", "mac2", "")
        assert s.spec("build-02")[1]["probes"][0]["reference"] is None
        got = {
            n: machine(s, n)["fingerprint"]["probes"][PROBE] for n in ("build-02", "mac2-worker")
        }
        assert got["build-02"]["coordinator_match"] == "uncompared"
        assert got["mac2-worker"]["coordinator_match"] == "uncompared"
    finally:
        s.close()
    m = cap.probe_match
    assert m(True, "", cap.PROBE_OK, "x") == "uncompared"
    assert m(True, "x", cap.PROBE_OK, "") == "uncompared"
    assert m(True, "", cap.PROBE_OK, "") == "uncompared"


def test_in140_a_probe_empty_on_the_sub_or_the_coordinator_is_listed_as_unknown(sub, capsys):
    sub.tool("rcm-m8-tool")
    sub.spec(
        preset("build", requires=("rcm-m8-tool",)),
        probes=[probe("ver", script(sub.svcbin / "rcm-m8-quiet", "exit 0"), reference="td 1.0")],
        tools=[tool("rcm-m8-tool", version_probe="ver")],
    )
    _code, doc = sub.run(capsys)
    assert versions(doc) == {"ver": "here_error"} and doc["to_install"] == []
    sub.spec(
        preset("build", requires=("rcm-m8-tool",)),
        probes=[probe("ver", sub.tool("rcm-m8-ver", "td 1.0"), reference="")],
        tools=[tool("rcm-m8-tool", version_probe="ver")],
    )
    _code, doc = sub.run(capsys)
    assert versions(doc) == {"ver": "no_coordinator_value"}
    assert doc["probes"]["ver"]["reference"] is None


def test_in63_an_applying_probe_missing_while_its_tool_is_present_is_listed(sub, capsys):
    # Opus #7: 두 목록이 함께 비어 「설치할 것 없음」 으로 읽히는 일이 없다
    sub.tool("rcm-m8-tool")
    sub.spec(
        preset("build", requires=("rcm-m8-tool",)),
        probes=[probe("ver", sub.svcbin / "rcm-m8-no-such-probe", reference="td 1.0")],
        tools=[tool("rcm-m8-tool", version_probe="ver")],
    )
    _code, doc = sub.run(capsys)
    assert doc["probes"]["ver"]["state"] == "missing"
    assert versions(doc) == {"ver": "here_error"}
    assert doc["to_install"] == []


def test_in22_the_main_value_is_masked_like_the_local_one(sub, capsys, monkeypatch):
    # Opus #9: 같은 사용자 이름이면 홈 경로가 든 값이 서버와 doctor 에서 같은 낱말이다.
    # 프로브 값은 120 자에서 잘리므로 홈 경로가 짧아야 한다(임시 폴더 이름이 길면 잘린다)
    import shutil
    import tempfile

    home = tempfile.mkdtemp(prefix="h", dir="/tmp")
    try:
        monkeypatch.setenv("HOME", home)
        _masked_main_value(sub, capsys, home)
    finally:
        shutil.rmtree(home, ignore_errors=True)


def _masked_main_value(sub, capsys, home: str) -> None:
    text = f"td {home}/bin 1.0"
    sub.tool("rcm-m8-tool")
    sub.spec(
        preset("build", requires=("rcm-m8-tool",)),
        probes=[
            probe(
                "ver",
                script(sub.svcbin / "rcm-m8-home", 'echo "td $HOME/bin 1.0"'),
                reference=text,
            )
        ],
        tools=[tool("rcm-m8-tool", version_probe="ver")],
    )
    _code, doc = sub.run(capsys)
    assert doc["to_install"] == [] and doc["versions_unknown"] == []
    assert doc["probes"]["ver"]["value"] == "td ~/bin 1.0"
    assert doc["probes"]["ver"]["reference"] == "td ~/bin 1.0"  # 메인의 홈 경로가 출력에 없다
    assert home not in json.dumps(doc["probes"])


def test_in94_a_pathological_capture_does_not_stop_the_sub(sub, capsys):
    # Sonnet T12: 되풀이 안의 되풀이는 서브에서도 실행하지 않는다
    steps = {"darwin": [["brew", "install", "lack@{version}"]]}
    sub.spec(
        preset("lint", requires=(LACK,)),
        probes=[probe("lack", sub.svcbin / "rcm-m8-no-lack", reference="a" * 60)],
        tools=[tool(LACK, install_argv=steps, version_probe="lack", version_capture="(a+)+b")],
    )
    _code, doc = sub.run(capsys)
    got = item(doc, LACK)
    assert got["method"] is None and "version_capture" in got["method_refused"]


# ══ 격리 검토 2라운드(batch-3) ═══════════════════════════════════════════════════════════════════


def test_in140_a_held_over_probe_is_marked_stale_in_the_machines_document(coord):
    # Opus F3 · Sonnet N8: 화면이 이 컴퓨터를 탓할지 가르려면 프로브마다 이어 쓴 값인지 알아야 한다
    report(coord, "build-02", "mac2", REF)
    assert "stale" not in machine(coord, "build-02")["fingerprint"]["probes"][PROBE]
    stale_timeout(coord, "build-02")
    got = machine(coord, "build-02")["fingerprint"]["probes"][PROBE]
    assert got["stale"] is True and got["coordinator_match"] == "uncompared"


def test_in140_invisible_characters_are_not_a_value(tmp_path):
    # Sonnet N10: 폭 없는 글자만 찍은 프로브는 빈 출력이다
    script_text = 'import sys; sys.stdout.write("\\u200b \\ufeff\\n")'
    probes = f'[[probes]]\nname = "{PROBE}"\nargv = ["{PY}", "-c", \'{script_text}\']\n'
    s = M5nServer(tmp_path, probes=probes, presets=PRESETS)
    try:
        s.app.measure_capabilities()
        assert machine(s, "@local")["fingerprint"]["probes"][PROBE]["value"] == ""
        report(s, "build-02", "mac2", "​")
        assert machine(s, "build-02")["fingerprint"]["probes"][PROBE]["value"] == ""
        assert s.spec("build-02")[1]["probes"][0]["reference"] is None
    finally:
        s.close()


def test_in22_the_reference_is_masked_when_the_service_path_is_unknown_too():
    # Opus F5: 서비스 PATH 를 몰라 일찍 돌아오는 길도 메인의 홈 경로를 가린다
    home = "/Users/someone"
    ctx = doctor.Context(
        environ={"HOME": home},
        discover=lambda _t: [],
        ls_remote=lambda *_a: None,
        worker_service_path="",
    )
    run = doctor._Run(doctor.Options(role="worker"), ctx, "worker", home)
    run.path_known = False
    spec = doctor.parse_spec(
        {
            "generation": "1:0",
            "probes": [
                {
                    "name": "ver",
                    "argv": ["x"],
                    "timeout_seconds": 5,
                    "reference": f"td {home}/bin 1.0",
                }
            ],
            "presets": [],
            "tools": [],
        }
    )
    run.measure(spec, {}, pool="default", accept_any=True)
    assert run.probes["ver"]["reference"] == "td ~/bin 1.0"


def test_in140_a_value_a_worker_sends_is_trimmed_and_cleaned_again_by_the_server():
    # Opus G3: 워커(특히 Rust)가 앞뒤 빈칸이나 보이지 않는 글자를 남겨도 서버가 같게 다듬는다
    from remote_ci_monitor.capabilities import _probe_from_json

    got = _probe_from_json("xc", {"state": "ok", "value": " ​ Flutter 3.47.8 ﻿ "})
    assert got.value == "Flutter 3.47.8"
    assert _probe_from_json("xc", {"state": "ok", "value": "​ ﻿"}).value == ""


# ══ 격리 검토 4라운드(batch-5) ═══════════════════════════════════════════════════════════════════


def test_in95_a_cut_at_120_characters_is_trimmed_so_the_same_output_reads_same(tmp_path):
    # Opus H1: 120 번째 글자가 빈칸이면 코디네이터는 끝의 빈칸을 남기고 워커는 서버가 다듬어
    # 같은 출력이 `differs` 였다. 자른 뒤에도 다듬는다
    text = "a" * 119 + " tail"  # 한 줄 124 자 — 120 자에서 자르면 119 자 뒤의 빈칸에서 끝난다
    probes = f'[[probes]]\nname = "{PROBE}"\nargv = ["{PY}", "-c", "print({text!r})"]\n'
    s = M5nServer(tmp_path, probes=probes, presets=PRESETS)
    try:
        s.app.measure_capabilities()
        local = machine(s, "@local")["fingerprint"]["probes"][PROBE]["value"]
        assert local == "a" * 119
        # 같은 출력을 워커가 정규화해 보낸다(같은 함수, 같은 규칙)
        sent = cap.normalize_probe_output(text + "\n", 0).value
        assert sent == local
        report(s, "build-02", "mac2", sent)
        assert machine(s, "build-02")["fingerprint"]["probes"][PROBE]["coordinator_match"] == "same"
    finally:
        s.close()


def test_in95_normalize_trims_after_the_cut():
    got = cap.normalize_probe_output("a" * 119 + " tail\n", 0)
    assert got.value == "a" * 119
    two = cap.normalize_probe_output("b" * 60 + "\n" + "c" * 80 + "\n", 0)
    assert two.value is not None and len(two.value) <= 120 and not two.value.endswith(" ")


def test_in91_the_version_is_searched_in_the_first_120_characters_only(sub):
    # Opus H3: 값은 최대 120 자다 — 서브는 기준값의 앞 120 자만 훑는다(검색 비용의 상한)
    from remote_ci_monitor.config import described_programs

    info = {
        "install_argv": {"darwin": [["brew", "install", "x@{version}"]]},
        "install_admin": [],
        "version_probe": "lack",
        "version_capture": r"Lack ([0-9.]+)",
        "bin_dirs": {},
    }
    described = described_programs([], [])
    near, why = doctor.plan_method(info, "Lack 4.5.6", "darwin", described)
    assert near is not None and near["steps"] == [["brew", "install", "x@4.5.6"]], why
    far, why = doctor.plan_method(info, "x" * 125 + "Lack 4.5.6", "darwin", described)
    assert far is None and "version" in why


# ── 한 칸을 못 구해도 문서 전체는 나간다 ─────────────────────────────────────────


def _boom(*_a: Any, **_k: Any) -> Any:
    raise RuntimeError("presets unreadable")


def _record_errors(app: Any, monkeypatch) -> list[tuple[str, str | None]]:
    seen: list[tuple[str, str | None]] = []
    monkeypatch.setattr(
        app, "record_error", lambda msg, *, detail=None: seen.append((msg, detail)), raising=False
    )
    return seen


def _matches(s: M5nServer) -> dict[str, str]:
    return {
        n: m["fingerprint"]["probes"][PROBE]["coordinator_match"]
        for n, m in s.machines().items()
        if n != LOCAL
    }


def test_in95_a_failing_applicability_makes_only_the_match_unknown_and_is_recorded_once(
    coord, monkeypatch
):
    # 프리셋을 읽지 못하면 그 값만 모름이고 `/api/machines` 는 200 이다. 까닭은 한 번만 남는다
    five_machines(coord)
    seen = _record_errors(coord.app, monkeypatch)
    monkeypatch.setattr(coord.app, "spec_presets_for_pool", _boom)
    for _ in range(2):
        got = _matches(coord)
        assert got and set(got.values()) == {"uncompared"}
        assert machine(coord, "mac2-worker")["fingerprint"]["probes"][PROBE]["value"] == (
            "Flutter 3.41.9"
        )
    assert len(seen) == 1 and "RuntimeError" in seen[0][0], seen


def test_in95_a_failing_reference_read_makes_the_match_unknown_and_the_spec_reference_null(
    coord, monkeypatch
):
    five_machines(coord)
    seen = _record_errors(coord.app, monkeypatch)
    monkeypatch.setattr(coord.app, "local_references", _boom)
    got = _matches(coord)
    assert got and set(got.values()) == {"uncompared"}
    status, spec = coord.spec("build-02")
    assert status == 200, spec
    assert [(p["name"], p["reference"]) for p in spec["probes"]] == [(PROBE, None)]
    assert spec["presets"] and spec["tools"]  # 나머지 칸은 그대로다
    assert seen and all("RuntimeError" in m for m, _ in seen), seen


def test_in95_a_cause_that_went_away_is_recorded_again_when_it_comes_back(coord, monkeypatch):
    five_machines(coord)
    seen = _record_errors(coord.app, monkeypatch)
    real = coord.app.spec_presets_for_pool
    monkeypatch.setattr(coord.app, "spec_presets_for_pool", _boom)
    coord.machines()
    monkeypatch.setattr(coord.app, "spec_presets_for_pool", real)
    assert machine(coord, "build-02")["fingerprint"]["probes"][PROBE]["coordinator_match"] == "same"
    monkeypatch.setattr(coord.app, "spec_presets_for_pool", _boom)
    coord.machines()
    assert len(seen) == 2, seen
