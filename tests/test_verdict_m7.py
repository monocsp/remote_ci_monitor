"""M7 PR1 — 돌 수 있나의 판정(명세 `docs/m7-workplan.md` §4.1 · §7.1 의 PK1~PK8 · PK28 ·
PK29 · PK57 · PK62 · PK79~PK82 · PK94).

두 층이다. 위는 순수 함수 `core/capability.verdict` 의 새 줄 여덟(`os_mismatch` ·
`script_missing` · `repo_not_on_machine` · `needs_secrets` · `disk_short` · `memory_short` ·
`gpu_busy` · `facts_missing`)이고 시계 · DB · 소켓이 없다. 아래는 시험 서버
(`test_server_m5n.M5nServer`)와 가짜 워커(보고와 표본을 지어 보내는 HTTP 클라이언트)로 서버가 그
판정을 claim · 큐 · 머신 목록에 같은 답으로 쓰는지 본다. 시계는 주입한 것을 손으로 민다.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from remote_ci_monitor.config import ConfigError, parse_preset
from remote_ci_monitor.core import capability as cap
from remote_ci_monitor.core.model import MODE_GIT_REF, PLACEMENT_CAPABLE, HostSample, Needs, Preset

GEN = "1733300000:0"
NOW = datetime(2026, 12, 4, 12, 0, 0, tzinfo=UTC)
MAX_AGE = 1800.0
GIB = 1024**3
SCRIPT = "/home/owner/.config/rcm/scripts/rcm-ci.sh"


def preset(name: str = "p", **kw: Any) -> Preset:
    kw.setdefault("argv", ("bash", "run.sh"))
    kw.setdefault("placement", PLACEMENT_CAPABLE)
    return Preset(name=name, **kw)


def report(
    facts: cap.PresetFacts | None = None,
    *,
    name: str = "p",
    repos: tuple[str, ...] | None = (),
    checks_fp: bool = True,
) -> cap.CapabilityReport:
    probes: dict[str, cap.ProbeResult] = {"xc": cap.ProbeResult(cap.PROBE_OK, "Xc 1")}
    fp = cap.Fingerprint(
        probes=probes, hash=cap.fingerprint_hash(probes) if checks_fp else None, stale=False
    )
    return cap.CapabilityReport(
        worker="build-02",
        generation=GEN,
        host_key="a1f3c9d2e4b5a6f7",
        accept_any=True,
        fingerprint=fp,
        presets={name: facts if facts is not None else cap.PresetFacts(missing_paths=())},
        measured_at=NOW,
        repos=repos,
    )


def sample(**kw: Any) -> cap.SampleFacts:
    base = dict(
        os="darwin",
        disk_free_bytes=100 * GIB,
        memory_total_bytes=24 * GIB,
        memory_used_bytes=8 * GIB,
        gpu_util_pct=10.0,
        gpu_note_code=None,
    )
    base.update(kw)
    return cap.SampleFacts(**base)  # type: ignore[arg-type]


def judge(
    p: Preset,
    r: cap.CapabilityReport | None = None,
    *,
    inputs: cap.VerdictInputs | None = None,
    records: tuple[cap.CheckRecord, ...] = (),
) -> cap.Verdict:
    return cap.verdict(
        p,
        r if r is not None else report(name=p.name),
        generation=GEN,
        now=NOW,
        max_age_seconds=MAX_AGE,
        check_records=records,
        inputs=inputs,
    )


def with_inputs(**kw: Any) -> cap.VerdictInputs:
    return cap.VerdictInputs(**kw)


NEW_CODES = {
    cap.CODE_OS_MISMATCH,
    cap.CODE_SCRIPT_MISSING,
    cap.CODE_REPO_NOT_ON_MACHINE,
    cap.CODE_NEEDS_SECRETS,
    cap.CODE_DISK_SHORT,
    cap.CODE_MEMORY_SHORT,
    cap.CODE_GPU_BUSY,
    cap.CODE_FACTS_MISSING,
}


# ── 새 줄 여덟의 모양 ─────────────────────────────────────────────────────────


def test_the_eight_codes_have_the_spec_names():
    assert NEW_CODES == {
        "os_mismatch",
        "script_missing",
        "repo_not_on_machine",
        "needs_secrets",
        "disk_short",
        "memory_short",
        "gpu_busy",
        "facts_missing",
    }
    assert cap.PLACEMENT_CODES == frozenset(NEW_CODES)


def test_without_inputs_the_new_lines_are_skipped_so_other_callers_are_unchanged():
    """인자를 주지 않으면(None) 새 줄은 건너뛴다 — 요구가 있어도 기존 호출자의 답은 그대로다."""
    p = preset(needs=Needs(os=("darwin",), disk_gb=20))
    assert judge(p) == cap.Verdict(cap.ELIGIBLE, cap.CODE_OK)


def test_a_preset_without_needs_scripts_or_repo_needs_no_sample_to_be_eligible():
    """요구가 없는 줄은 사실을 몰라도 `facts_missing` 이 되지 않는다."""
    p = preset()
    v = judge(p, inputs=with_inputs(sample=None))
    assert v == cap.Verdict(cap.ELIGIBLE, cap.CODE_OK)


def test_pk3_the_machines_os_is_not_in_needs_os():
    """PK3 — `needs.os = ["darwin"]` 인데 표본의 OS 가 `linux` 다."""
    p = preset(needs=Needs(os=("darwin",)))
    v = judge(p, inputs=with_inputs(sample=sample(os="linux")))
    assert (v.state, v.code) == (cap.INELIGIBLE, "os_mismatch")
    assert v.detail == {"need": ["darwin"], "have": "linux"}
    ok = judge(p, inputs=with_inputs(sample=sample(os="darwin")))
    assert ok == cap.Verdict(cap.ELIGIBLE, cap.CODE_OK)
    both = preset(needs=Needs(os=("darwin", "linux")))
    assert judge(both, inputs=with_inputs(sample=sample(os="linux"))).code == cap.CODE_OK


def test_pk4_script_missing_carries_file_names_only():
    """PK4 — 명령의 스크립트가 워커에 없다고 보고된다. `detail.names` 는 파일 이름뿐이다."""
    p = preset(argv=(SCRIPT,))
    facts = cap.PresetFacts(missing_paths=(SCRIPT,))
    v = judge(p, report(facts), inputs=with_inputs(paths=(SCRIPT,)))
    assert (v.state, v.code) == (cap.INELIGIBLE, "script_missing")
    assert v.detail == {"names": ["rcm-ci.sh"]}
    assert "/" not in json.dumps(v.detail)
    # 없다고 보고한 것이 없으면 갈 수 있다
    ok = judge(p, report(cap.PresetFacts(missing_paths=())), inputs=with_inputs(paths=(SCRIPT,)))
    assert ok == cap.Verdict(cap.ELIGIBLE, cap.CODE_OK)


def test_pk5_a_git_ref_only_preset_needs_its_repo_on_the_worker():
    """PK5 — `git_ref` 만 받는 프리셋의 저장소가 보고의 `repos` 에 없다."""
    p = preset(source_modes=(MODE_GIT_REF,), repo="rcm")
    v = judge(p, report(repos=("app",)), inputs=with_inputs())
    assert (v.state, v.code) == (cap.INELIGIBLE, "repo_not_on_machine")
    assert v.detail == {"repo": "rcm"}
    assert judge(p, report(repos=("app", "rcm")), inputs=with_inputs()).code == cap.CODE_OK
    # `tree` 도 받는 프리셋에는 이 줄을 쓰지 않는다(§2 의 9)
    both = preset(source_modes=("tree", MODE_GIT_REF), repo="rcm")
    assert judge(both, report(repos=("app",)), inputs=with_inputs()).code == cap.CODE_OK


def test_pk1_a_role_preset_is_not_a_remote_candidate_when_any_capable():
    """PK1(순수) — 역할 프리셋이면서 `any-capable` 이고 원격이면 `needs_secrets` 다. `@local` 과
    `pool` 배치는 오늘 그대로다."""
    p = preset()
    v = judge(p, inputs=with_inputs(remote=True, role_preset=True))
    assert (v.state, v.code, v.detail) == (cap.INELIGIBLE, "needs_secrets", {})
    assert judge(p, inputs=with_inputs(remote=False, role_preset=True)).code == cap.CODE_OK
    assert judge(p, inputs=with_inputs(remote=True, role_preset=False)).code == cap.CODE_OK
    pooled = preset(placement="pool")
    assert judge(pooled, inputs=with_inputs(remote=True, role_preset=True)).code != "needs_secrets"


def test_pk7_disk_gb_boundary_is_exact_to_the_byte():
    """PK7 — 빈 디스크가 20 GiB 보다 1바이트 적으면 `disk_short`, 정확히 20 GiB 면 갈 수 있다."""
    p = preset(needs=Needs(disk_gb=20))
    short = judge(p, inputs=with_inputs(sample=sample(disk_free_bytes=20 * GIB - 1)))
    assert (short.state, short.code) == (cap.INELIGIBLE, "disk_short")
    assert short.detail["need_gb"] == 20
    exact = judge(p, inputs=with_inputs(sample=sample(disk_free_bytes=20 * GIB)))
    assert exact == cap.Verdict(cap.ELIGIBLE, cap.CODE_OK)
    low = judge(p, inputs=with_inputs(sample=sample(disk_free_bytes=int(7.5 * GIB))))
    assert low.detail == {"need_gb": 20, "free_gb": 7.5}


def test_pk28_memory_gb_is_total_minus_used_now():
    """PK28 — 남은 메모리(`total − used`)가 7.9 GiB 면 필요량 8 에 못 미친다."""
    p = preset(needs=Needs(memory_gb=8))
    s = sample(memory_total_bytes=24 * GIB, memory_used_bytes=int(24 * GIB - 7.9 * GIB))
    v = judge(p, inputs=with_inputs(sample=s))
    assert (v.state, v.code) == (cap.INELIGIBLE, "memory_short")
    assert v.detail == {"need_gb": 8, "free_gb": 7.9}
    enough = sample(memory_total_bytes=24 * GIB, memory_used_bytes=16 * GIB)
    assert judge(p, inputs=with_inputs(sample=enough)).code == cap.CODE_OK


def test_pk29_gpu_max_percent_needs_a_gpu_below_the_line():
    """PK29 — GPU 가 없는 머신과 사용률 99 인 머신은 둘 다 `gpu_busy` 다. 키가 없는 프리셋은 GPU 와
    상관없이 같은 판정이다."""
    p = preset(needs=Needs(gpu_max_percent=50))
    none = judge(p, inputs=with_inputs(sample=sample(gpu_util_pct=None, gpu_note_code="no_gpu")))
    assert (none.state, none.code) == (cap.INELIGIBLE, "gpu_busy")
    assert none.detail == {"max": 50, "util": None, "note": "no_gpu"}
    busy = judge(p, inputs=with_inputs(sample=sample(gpu_util_pct=99.0)))
    assert (busy.state, busy.code) == (cap.INELIGIBLE, "gpu_busy")
    assert busy.detail == {"max": 50, "util": 99.0}
    assert judge(p, inputs=with_inputs(sample=sample(gpu_util_pct=50.0))).code == cap.CODE_OK
    plain = preset()
    for s in (
        sample(gpu_util_pct=None, gpu_note_code="no_gpu"),
        sample(gpu_util_pct=99.0),
        sample(gpu_util_pct=1.0),
    ):
        assert judge(plain, inputs=with_inputs(sample=s)) == cap.Verdict(cap.ELIGIBLE, cap.CODE_OK)


def test_pk29_a_failed_gpu_sampler_is_unknown_not_busy():
    """GPU 샘플러가 실패했으면 「없다」도 「바쁘다」도 아니다 — 모른다."""
    p = preset(needs=Needs(gpu_max_percent=50))
    v = judge(
        p, inputs=with_inputs(sample=sample(gpu_util_pct=None, gpu_note_code="sampler_failed"))
    )
    assert (v.state, v.code, v.detail) == (cap.UNKNOWN, "facts_missing", {"facts": ["gpu"]})


def test_pk57_an_old_worker_without_the_new_columns_is_unknown_for_what_it_needs():
    """PK57 — 새 칸(`repos` · `missing_paths`)이 없는 옛 워커의 보고. 저장소나 경로가 필요한
    프리셋은 `facts_missing` 이다. 필요하지 않은 프리셋은 오늘과 같다."""
    old_facts = cap.PresetFacts()  # missing_paths = None
    gitp = preset(source_modes=(MODE_GIT_REF,), repo="rcm")
    v = judge(gitp, report(old_facts, repos=None), inputs=with_inputs())
    assert (v.state, v.code, v.detail) == (cap.UNKNOWN, "facts_missing", {"facts": ["repos"]})
    scripted = preset(argv=(SCRIPT,))
    v = judge(scripted, report(old_facts, repos=None), inputs=with_inputs(paths=(SCRIPT,)))
    assert (v.state, v.code, v.detail) == (cap.UNKNOWN, "facts_missing", {"facts": ["paths"]})
    plain = preset()
    assert judge(plain, report(old_facts, repos=None), inputs=with_inputs()).code == cap.CODE_OK
    both = preset(argv=(SCRIPT,), source_modes=(MODE_GIT_REF,), repo="rcm")
    v = judge(both, report(old_facts, repos=None), inputs=with_inputs(paths=(SCRIPT,)))
    assert v.detail == {"facts": ["paths", "repos"]}


def test_pk82_no_sample_or_a_stale_one_with_disk_gb_is_unknown_facts_missing():
    """PK82 — 표본이 없거나 낡은(`sample = None`) 워커와 `needs.disk_gb` 가 있는 프리셋."""
    p = preset(needs=Needs(disk_gb=20))
    v = judge(p, inputs=with_inputs(sample=None))
    assert (v.state, v.code) == (cap.UNKNOWN, "facts_missing")
    assert "disk" in v.detail["facts"]
    # 디스크 칸만 모르는 표본도 같다
    v = judge(p, inputs=with_inputs(sample=sample(disk_free_bytes=None)))
    assert v.detail == {"facts": ["disk"]}
    both = preset(needs=Needs(os=("darwin",), disk_gb=20, memory_gb=8, gpu_max_percent=50))
    v = judge(both, inputs=with_inputs(sample=None))
    assert v.detail == {"facts": ["os", "disk", "memory", "gpu"]}


def test_the_first_hit_in_the_table_order_is_the_answer():
    """먼저 걸리는 하나가 답이다: os → 스크립트 → 저장소 → 비밀 → 디스크 → 메모리 → GPU → 모름."""
    p = preset(
        argv=(SCRIPT,),
        source_modes=(MODE_GIT_REF,),
        repo="rcm",
        needs=Needs(os=("darwin",), disk_gb=500, memory_gb=500, gpu_max_percent=1),
    )
    facts = cap.PresetFacts(missing_paths=(SCRIPT,))
    ins = with_inputs(sample=sample(os="linux"), paths=(SCRIPT,), remote=True, role_preset=True)
    r = report(facts, repos=())
    order = []
    codes = [
        ("os_mismatch", ins),
        ("script_missing", replace(ins, sample=sample(os="darwin"))),
    ]
    for want, i in codes:
        order.append(judge(p, r, inputs=i).code)
        assert order[-1] == want
    r2 = report(cap.PresetFacts(missing_paths=()), repos=())
    assert (
        judge(p, r2, inputs=replace(ins, sample=sample(os="darwin"))).code == "repo_not_on_machine"
    )
    r3 = report(cap.PresetFacts(missing_paths=()), repos=("rcm",))
    assert judge(p, r3, inputs=replace(ins, sample=sample(os="darwin"))).code == "needs_secrets"
    local = replace(ins, sample=sample(os="darwin"), remote=False)
    assert judge(p, r3, inputs=local).code == "disk_short"


def test_the_existing_lines_come_first_for_any_capable_and_the_checks_line_after_the_new_ones():
    """`tool_missing` 은 새 줄보다 앞이고, `any-capable` 의 새 줄은 `checks` 앞이다."""
    p = preset(needs=Needs(os=("darwin",)), checks=("sim-check",))
    ins = with_inputs(sample=sample(os="linux"))
    assert judge(p, inputs=ins).code == "os_mismatch"  # check_needed 보다 앞
    missing = cap.PresetFacts(missing_tools=("flutter",), missing_paths=())
    assert judge(p, report(missing), inputs=ins).code == cap.CODE_TOOL_MISSING


def test_pk62_a_pool_preset_sees_the_new_lines_only_after_its_checks():
    """PK62(순수) — `placement = "pool"` 프리셋은 새 줄을 `checks` 뒤에 본다. 오늘 `check_needed` 로
    걸리던 프리셋은 그대로 걸리고, 새 이유는 「할 수 있다」던 곳에만 정보로 나온다. 새 코드는 모두
    `_TOOL_CODES` 쪽 묶음에 든다."""
    p = preset(placement="pool", argv=(SCRIPT,), checks=("sim-check",), needs=Needs(os=("darwin",)))
    ins = with_inputs(sample=sample(os="linux"), paths=(SCRIPT,))
    r = report(cap.PresetFacts(missing_paths=(SCRIPT,)))
    assert judge(p, r, inputs=ins).code == cap.CODE_CHECK_NEEDED  # 점검이 앞
    passed = (
        cap.CheckRecord(
            preset="sim-check",
            job_id=7,
            job_state="succeeded",
            fingerprint_hash=r.fingerprint.hash,
        ),
    )
    v = judge(p, r, inputs=ins, records=passed)
    assert (v.state, v.code) == (cap.INELIGIBLE, "os_mismatch")
    assert v.code in cap.PLACEMENT_CODES


def test_pk81_script_paths_take_argv0_and_only_existing_absolute_arguments():
    """PK81 — argv[0] 이 절대 경로면 싣고, 뒤 인자는 절대 경로이면서 분배기에 있는 것만 싣는다.
    결과를 쓸 위치처럼 분배기에 없는 경로는 묻지 않는다."""
    present = {"/opt/ci/run.sh", "/etc/hosts"}
    argv = ("/opt/ci/run.sh", "/etc/hosts", "/var/out/result.json", "relative/x.sh", "--flag")
    got = cap.script_paths(argv, lambda p: p in present)
    assert got == ("/opt/ci/run.sh", "/etc/hosts")
    # argv[0] 은 분배기에 없어도 싣는다(그래서 그 머신에도 없으면 script_missing)
    assert cap.script_paths(("/gone/run.sh", "x"), lambda p: False) == ("/gone/run.sh",)
    assert cap.script_paths(("bash", "run.sh"), lambda p: True) == ()
    # 같은 경로는 한 번만, 차례는 선언 순서
    assert cap.script_paths(("/a/b", "/a/b", "/a/c"), lambda p: True) == ("/a/b", "/a/c")


def test_pk2_the_verdict_detail_never_carries_a_path():
    """PK2(순수) — 모든 새 코드의 `detail` 에 `/` 가 한 번도 없다."""
    p = preset(
        argv=(SCRIPT,),
        source_modes=(MODE_GIT_REF,),
        repo="rcm",
        needs=Needs(os=("darwin",), disk_gb=500, memory_gb=500, gpu_max_percent=1),
    )
    seen = set()
    for facts, repos, s, remote in (
        (cap.PresetFacts(missing_paths=(SCRIPT,)), ("rcm",), sample(os="darwin"), False),
        (cap.PresetFacts(missing_paths=()), (), sample(os="darwin"), False),
        (cap.PresetFacts(missing_paths=()), ("rcm",), sample(os="darwin"), False),
        (cap.PresetFacts(missing_paths=()), ("rcm",), sample(os="linux"), False),
    ):
        v = judge(
            p,
            report(facts, repos=repos),
            inputs=with_inputs(sample=s, paths=(SCRIPT,), remote=remote),
        )
        seen.add(v.code)
        assert "/" not in json.dumps(v.detail), v
    assert {"script_missing", "repo_not_on_machine", "os_mismatch", "disk_short"} <= seen


# ── 표본 → 판정이 읽는 사실 ───────────────────────────────────────────────────


def test_sample_facts_reads_os_disk_memory_and_gpu_from_the_host_sample():
    hs = HostSample(
        name="linux-01",
        source="worker",
        sampled_at=NOW,
        interval_seconds=5.0,
        os="linux",
        memory={"total_bytes": 16 * GIB, "used_bytes": 4 * GIB},
        disk={"free_bytes": 50 * GIB, "total_bytes": 100 * GIB, "path": "/data"},
        gpu={"util_pct": 12.5},
    )
    f = cap.sample_facts(hs)
    assert (f.os, f.disk_free_bytes, f.memory_total_bytes, f.memory_used_bytes) == (
        "linux",
        50 * GIB,
        16 * GIB,
        4 * GIB,
    )
    assert (f.gpu_util_pct, f.gpu_note_code) == (12.5, None)
    bare = cap.sample_facts(
        HostSample(name="x", source="worker", sampled_at=NOW, interval_seconds=5.0)
    )
    assert bare == cap.SampleFacts()
    nogpu = cap.sample_facts(
        HostSample(
            name="x", source="worker", sampled_at=NOW, interval_seconds=5.0, gpu_note_code="no_gpu"
        )
    )
    assert nogpu.gpu_note_code == "no_gpu"


# ── `[presets.needs]` 설정 ────────────────────────────────────────────────────


def _parsed(needs: Any) -> Preset:
    return parse_preset({"name": "p", "argv": ["true"], "needs": needs})


def test_needs_table_is_read_into_the_preset():
    p = _parsed({"os": ["darwin"], "disk_gb": 20, "memory_gb": 8, "gpu_max_percent": 50})
    assert p.needs == Needs(os=("darwin",), disk_gb=20, memory_gb=8, gpu_max_percent=50)
    assert parse_preset({"name": "q", "argv": ["true"]}).needs == Needs()


@pytest.mark.parametrize(
    "needs, fragment",
    [
        ("darwin", "needs must be a table"),
        ({"cpu": 4}, "unknown key"),
        ({"os": "darwin"}, "os"),
        ({"os": []}, "os"),
        ({"os": ["mac"]}, "os"),
        ({"disk_gb": 0}, "disk_gb"),
        ({"disk_gb": True}, "disk_gb"),
        ({"memory_gb": -1}, "memory_gb"),
        ({"gpu_max_percent": 101}, "gpu_max_percent"),
        ({"gpu_max_percent": "50"}, "gpu_max_percent"),
    ],
)
def test_needs_table_rejects_a_wrong_shape_naming_the_preset_and_key(needs, fragment):
    with pytest.raises(ConfigError) as e:
        _parsed(needs)
    assert "preset 'p'" in str(e.value) and fragment in str(e.value)


# ── 서버 ─────────────────────────────────────────────────────────────────────
# 시험 서버와 가짜 워커. 설정은 TOML 이고 시계는 주입한다.

from test_server_m5n import (  # noqa: E402 — 위의 순수 시험이 먼저 읽히게 아래에서 들여온다
    HOST_A,
    HOST_B,
    M5nServer,
    ok_probe,
)

NAMES = ["scripted", "needy", "gitonly", "role", "plain", "pooled", "chk", "pooledchk"]
SERVER_SCRIPT = os.path.abspath(__file__)  # 분배기(이 서버)에 실제로 있는 절대 경로


def presets_toml(script: str = SERVER_SCRIPT, argv0: str = "/bin/sh") -> str:
    return f"""
[[presets]]
name = "scripted"
placement = "any-capable"
argv = ["{argv0}", "{script}", "/nowhere/result.json"]

[[presets]]
name = "needy"
placement = "any-capable"
argv = ["true"]
[presets.needs]
os = ["darwin"]
disk_gb = 20
memory_gb = 8
gpu_max_percent = 50

[[presets]]
name = "gitonly"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]

[[presets]]
name = "role"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]

[[presets]]
name = "plain"
placement = "any-capable"
argv = ["true"]

[[presets]]
name = "pooled"
pool = "mac2"
argv = ["/bin/sh", "{script}"]

[[presets]]
name = "chk"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]

[[presets]]
name = "pooledchk"
pool = "mac2"
checks = ["chk"]
argv = ["/bin/sh", "{script}"]
"""


ROLE_REPOS = """
[repos.release.presets]
upload = "role"
"""


def server_toml_extra() -> str:
    return ""


def facts_for(**over: Any) -> dict[str, Any]:
    out = {
        n: {
            "missing_tools": [],
            "workspace_tools": [],
            "missing_passthrough": [],
            "missing_paths": [],
        }
        for n in NAMES
    }
    for name, value in over.items():
        out[name] = {**out[name], **value}
    return out


def host_sample(now: datetime, **over: Any) -> HostSample:
    base: dict[str, Any] = dict(
        name="w",
        source="worker",
        sampled_at=now,
        interval_seconds=5.0,
        os="darwin",
        memory={"total_bytes": 24 * GIB, "used_bytes": 8 * GIB},
        disk={"free_bytes": 100 * GIB, "total_bytes": 200 * GIB, "path": "/d"},
        gpu={"util_pct": 10.0},
    )
    base.update(over)
    return HostSample(**base)


@pytest.fixture
def srv(tmp_path):
    s = M5nServer(tmp_path, presets=presets_toml(), repo_url=str(tmp_path / "nowhere.git"))
    yield s
    s.close()


def put_sample(srv: M5nServer, worker: str, **over: Any) -> None:
    srv.app._worker_samples[worker] = host_sample(srv.app.now_fn(), name=worker, **over)


def report_worker(
    srv: M5nServer,
    worker: str = "build-02",
    *,
    pool: str = "default",
    host_key: str = HOST_B,
    repos: list[str] | None = ("app",),  # type: ignore[assignment]
    presets: dict[str, Any] | None = None,
    new_columns: bool = True,
) -> str:
    gen = srv.generation(worker, pool=pool)
    body_presets = facts_for(**(presets or {}))
    if not new_columns:
        for item in body_presets.values():
            item.pop("missing_paths", None)
    # 옛 워커는 `repos` 키를 안 보낸다 — 고정물이 기본으로 싣는 키를 null 로 덮어 뺀다
    old = repos is None or not new_columns
    extra: dict[str, Any] = {"repos": None} if old else {"repos": list(repos or ())}
    status, body = srv.report(
        worker, gen, host_key=host_key, presets=None, extra={"presets": body_presets, **extra}
    )
    assert status == 200, body
    return gen


def verdict_of(srv: M5nServer, worker: str, preset_name: str) -> dict[str, Any]:
    return srv.machines()[worker]["presets"][preset_name]


def test_pk1_a_role_preset_on_a_remote_worker_is_needs_secrets_and_claim_is_204(tmp_path):
    """PK1 — 저장소 릴리스 프로파일의 역할에 적힌 프리셋이 `any-capable` 이다. 도구가 다 있고 노는
    원격 워커의 판정은 `ineligible` · `needs_secrets` 이고 claim 은 204 다."""
    s = M5nServer(tmp_path, presets=presets_toml() + ROLE_REPOS)
    try:
        report_worker(s)
        put_sample(s, "build-02")
        v = verdict_of(s, "build-02", "role")
        assert (v["state"], v["code"]) == ("ineligible", "needs_secrets"), v
        jid = s.queued("role", git=True)
        status, body = s.claim("build-02")
        assert status == 204, body
        assert s.store.get_job(jid).state == "queued"
        # 프로파일에 없는 같은 모양의 프리셋은 그 워커가 받는다
        assert verdict_of(s, "build-02", "plain")["state"] == "eligible"
    finally:
        s.close()


def test_pk2_public_reads_never_show_paths_urls_or_user_names(tmp_path):
    """PK2 — 워커가 OS · 경로 · 저장소 · 디스크를 보고한 뒤 토큰 없이 `/api/machines` 와
    `/api/status` 를 읽는다(`read_auth = "none"`). 두 본문에 `/Users/` · `/home/` · 가짜 사용자
    이름 · 저장소 URL 이 0번 나온다."""
    s = M5nServer(
        tmp_path,
        presets=presets_toml(argv0="/Users/fakeuser/.config/rcm/scripts/secret-ci.sh"),
        extra='read_auth = "none"',
        repo_url="https://git.example.com/fakeuser/private-app.git",
    )
    try:
        report_worker(
            s,
            presets={
                "scripted": {"missing_paths": ["/Users/fakeuser/.config/rcm/scripts/secret-ci.sh"]},
            },
        )
        put_sample(s, "build-02", os="linux")
        s.queued("scripted")
        texts = []
        for path in ("/api/machines", "/api/status"):
            status, doc = s.req("GET", path)
            assert status == 200, doc
            texts.append(json.dumps(doc))
        joined = "\n".join(texts)
        for leak in ("/Users/", "/home/", "fakeuser", "git.example.com", "private-app"):
            assert leak not in joined, leak
        # 판정은 있다 — 이름만으로
        status, doc = s.req("GET", "/api/machines")
        v = {m["id"]: m for m in doc["machines"]}["build-02"]["presets"]["scripted"]
        assert v["code"] == "script_missing" and v["detail"] == {"names": ["secret-ci.sh"]}, v
    finally:
        s.close()


def test_pk3_an_os_mismatch_worker_gets_no_job_and_claim_is_204(srv):
    """PK3(서버) — 표본의 OS 가 `linux` 인 워커는 `os_mismatch` 이고 claim 은 204 다."""
    report_worker(srv)
    put_sample(srv, "build-02", os="linux")
    v = verdict_of(srv, "build-02", "needy")
    assert (v["code"], v["detail"]) == ("os_mismatch", {"need": ["darwin"], "have": "linux"})
    jid = srv.queued("needy")
    status, body = srv.claim("build-02")
    assert status == 204, body
    assert srv.store.get_job(jid).state == "queued"
    put_sample(srv, "build-02", os="darwin")
    assert srv.claim("build-02")[0] == 200


def test_pk4_a_worker_that_lacks_the_script_does_not_take_the_job(srv):
    """PK4(서버) — 스크립트가 분배기에는 있고 워커는 `missing_paths` 로 없다고 보고한다. 판정은
    `script_missing` 이고 `detail.names` 는 파일 이름뿐이다. claim 은 204 다."""
    name = os.path.basename(SERVER_SCRIPT)
    report_worker(srv, presets={"scripted": {"missing_paths": [SERVER_SCRIPT]}})
    v = verdict_of(srv, "build-02", "scripted")
    assert (v["state"], v["code"], v["detail"]) == (
        "ineligible",
        "script_missing",
        {"names": [name]},
    )
    jid = srv.queued("scripted")
    assert srv.claim("build-02")[0] == 204
    assert srv.store.get_job(jid).state == "queued"


def test_pk4_a_name_the_spec_never_asked_for_is_dropped_by_the_server(srv):
    """워커가 명세에 없는 경로를 `missing_paths` 에 보내면 서버가 버린다."""
    report_worker(srv, presets={"scripted": {"missing_paths": ["/not/in/the/spec.sh"]}})
    assert verdict_of(srv, "build-02", "scripted")["state"] == "eligible"


def test_pk81_the_spec_carries_only_paths_the_coordinator_has(srv):
    """PK81(서버) — 명령의 뒤 인자가 분배기에도 없는 절대 경로(결과를 쓸 자리)면 명세의 `paths` 에
    없다. `argv[0]` 과 분배기에 있는 인자만 있다. 판정은 오늘과 같다."""
    srv.generation("build-02", pool="default")
    status, spec = srv.spec("build-02")
    assert status == 200, spec
    by_name = {p["name"]: p for p in spec["presets"]}
    assert by_name["scripted"]["paths"] == ["/bin/sh", SERVER_SCRIPT]
    assert "/nowhere/result.json" not in json.dumps(spec)
    assert by_name["plain"]["paths"] == []


def test_pk5_a_worker_without_the_repo_is_not_a_candidate_and_no_repo_missing_job(srv):
    """PK5(서버) — `git_ref` 만 받는 프리셋과 `repos` 에 그 저장소가 없는 워커. 판정은
    `repo_not_on_machine` 이고 그 워커는 잡을 집지 않는다 — `repo_missing` 으로 끝난 잡이 0개다."""
    report_worker(srv, repos=["other"])
    v = verdict_of(srv, "build-02", "gitonly")
    assert (v["state"], v["code"], v["detail"]) == (
        "ineligible",
        "repo_not_on_machine",
        {"repo": "app"},
    )
    jid = srv.queued("gitonly", git=True)
    assert srv.claim("build-02")[0] == 204
    assert srv.store.get_job(jid).state == "queued"  # `repo_missing` 으로 끝난 잡이 아니다
    assert srv.store.get_job(jid).summary_code != "repo_missing"


def test_pk57_an_old_worker_without_repos_gets_facts_missing_and_claim_is_204(srv):
    """PK57(서버) — 새 칸이 없는 옛 워커의 보고. 저장소나 경로가 필요한 `any-capable` 프리셋은
    `facts_missing` 이고 claim 은 204 다. 필요 없는 프리셋은 오늘과 같이 받는다."""
    report_worker(srv, repos=None, new_columns=False)
    v = verdict_of(srv, "build-02", "gitonly")
    assert (v["state"], v["code"], v["detail"]) == (
        "unknown",
        "facts_missing",
        {"facts": ["repos"]},
    )
    v = verdict_of(srv, "build-02", "scripted")
    assert (v["state"], v["code"], v["detail"]) == (
        "unknown",
        "facts_missing",
        {"facts": ["paths"]},
    )
    assert verdict_of(srv, "build-02", "plain")["state"] == "eligible"
    jid = srv.queued("gitonly", git=True)
    assert srv.claim("build-02")[0] == 204
    assert srv.store.get_job(jid).state == "queued"
    plain = srv.queued("plain")
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == plain, body


def test_pk82_a_stale_sample_with_disk_gb_is_facts_missing_and_a_fresh_one_decides(srv):
    """PK82(서버) — 표본이 없거나 낡은 워커. 새 표본이 오면 그 표본으로 판정한다."""
    report_worker(srv)
    v = verdict_of(srv, "build-02", "needy")
    assert (v["state"], v["code"]) == ("unknown", "facts_missing")
    assert v["detail"]["facts"] == ["os", "disk", "memory", "gpu"]
    put_sample(srv, "build-02")
    assert verdict_of(srv, "build-02", "needy")["state"] == "eligible"
    srv.clock.advance(3600)
    report_worker(srv)  # 같은 세대로 다시 보고 — 표본은 한 시간 전 것이다
    assert verdict_of(srv, "build-02", "needy")["code"] == "facts_missing"


def test_pk79_a_job_blocked_only_by_memory_waits_as_held_by_load(srv):
    """PK79 — `needs.memory_gb` 때문에만 갈 곳이 없는 대기 잡의 `reason` 은 `held_by_load` 이고
    `no_capable_machine` 이 아니다. 풀리면 그 워커가 집는다."""
    report_worker(srv)
    put_sample(srv, "build-02", memory={"total_bytes": 24 * GIB, "used_bytes": 20 * GIB})
    assert verdict_of(srv, "build-02", "needy")["code"] == "memory_short"
    jid = srv.queued("needy")
    assert srv.row(jid)["reason"] == "held_by_load"
    put_sample(srv, "build-02")
    assert srv.claim("build-02")[0] == 200


def test_pk79_a_job_blocked_by_an_unfixable_reason_stays_no_capable_machine(srv):
    report_worker(srv)
    put_sample(srv, "build-02", os="linux")
    jid = srv.queued("needy")
    assert srv.row(jid)["reason"] == "no_capable_machine"


def test_pk62_a_pool_preset_with_checks_is_still_claimed_by_a_worker_the_new_lines_reject(srv):
    """PK62(서버) — `checks` 가 있는 `pool` 프리셋과, 새 판정으로는 못 도는(스크립트 없음) 워커.
    점검은 통과했다. 그 워커가 오늘처럼 풀 잡을 집는다 — 새 이유는 정보로만 나오고 새 코드는
    `_TOOL_CODES` 쪽 묶음이다(`m7-pool-jobs-gated-by-new-codes`)."""
    report_worker(srv, pool="mac2", presets={"pooledchk": {"missing_paths": [SERVER_SCRIPT]}})
    pooled = srv.queued("pooledchk")
    assert srv.claim("build-02")[0] == 204  # 점검이 먼저다 — 오늘 `check_needed` 로 걸리는 그대로
    assert verdict_of(srv, "build-02", "pooledchk")["code"] == "check_needed"
    check = srv.queued("chk", machine="build-02", git=True)
    assert srv.claimed("build-02") == check
    assert srv.finish("build-02", check, "succeeded", exit_code=0)[0] == 200
    v = verdict_of(srv, "build-02", "pooledchk")
    assert (v["state"], v["code"]) == ("ineligible", "script_missing"), v
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == pooled, body


def test_pk8_one_code_names_the_reason_on_every_surface(srv):
    """PK8 — 도구가 없고 OS 도 안 맞는 워커. 코드는 하나(`tool_missing`)이고 머신 목록 · 제출 응답의
    `placement.blocked[]` · CLI 의 글이 같은 이유를 말한다."""
    from remote_ci_monitor.core.render_text import blocked_notes_text, verdict_text

    report_worker(srv, presets={"needy": {"missing_tools": ["flutter"]}})
    put_sample(srv, "build-02", os="linux")
    v = verdict_of(srv, "build-02", "needy")
    assert v["code"] == "tool_missing" and v["detail"] == {"tools": ["flutter"]}
    status, body = srv.post_job("needy")
    assert status == 201, body
    blocked = [b for b in body["placement"]["blocked"] if b["worker"] == "build-02"]
    assert [(b["worker"], b["code"], b["detail"]) for b in blocked] == [
        ("build-02", "tool_missing", {"tools": ["flutter"]})
    ]
    shown = blocked_notes_text(
        [{"display_name": "build-02", **b, "state": "ineligible"} for b in blocked]
    )
    assert shown == "build-02: flutter missing"
    assert verdict_text(v["code"], v["detail"], v["state"]) == "flutter missing"


def test_pk94_an_rcm_ci_shaped_preset_runs_on_the_coordinator_and_its_host_but_not_the_linux_box(
    tmp_path,
):
    """PK94 — `rcm-ci` 꼴의 `any-capable` 프리셋(그룹 범위 `pool`)과 대기 잡 다섯. 로컬 레인 둘
    (풀 `default`), 같은 컴퓨터의 원격 워커(풀 `mac2`) 레인 하나, 스크립트가 없는 다른 컴퓨터(풀
    `linux`). 어느 순간에도 `running` 인 그 프리셋의 잡이 둘을 넘지 않고, 하나는 로컬 레인 ·
    하나는 `mac2` 다. `linux` 워커는 하나도 집지 않는다."""
    toml = f"""
[[presets]]
name = "ci"
placement = "any-capable"
concurrency_group = "rcm-ci"
concurrency_scope = "pool"
argv = ["/bin/sh", "{SERVER_SCRIPT}"]
"""
    s = M5nServer(tmp_path, presets=toml)
    try:
        ci = {"ci": {"missing_tools": [], "workspace_tools": [], "missing_passthrough": []}}

        def rep(worker: str, host_key: str, pool: str, missing: list[str]) -> None:
            gen = s.generation(worker, pool=pool)
            body = {"ci": {**ci["ci"], "missing_paths": missing}}
            status, resp = s.report(
                worker, gen, host_key=host_key, presets=None, extra={"presets": body, "repos": []}
            )
            assert status == 200, resp

        # 로컬 레인의 `@local` 보고는 서버가 스스로 만든다
        s.app.measure_capabilities()
        rep("build-02", s.app.local_host_key(), "mac2", [])
        rep("mbp", HOST_A, "linux", [SERVER_SCRIPT])
        jobs = [s.queued("ci") for _ in range(5)]
        now = s.app.now_fn()
        local = s.store.claim(
            1,
            now,
            pool="default",
            claimant=s.app.local_claimant(now),
            now_fn=s.app.now_fn,
        )
        assert local is not None and local.id == jobs[0]
        status, body = s.claim("build-02")
        assert status == 200, body
        assert s.claim("mbp")[0] == 204
        # 같은 풀에서 하나씩 돌고 있으니 레인 둘째와 같은 풀 워커는 더 못 집는다
        again = s.store.claim(
            2,
            now,
            pool="default",
            claimant=s.app.local_claimant(now),
            now_fn=s.app.now_fn,
        )
        assert again is None
        running = [j for j in jobs if s.store.get_job(j).state == "running"]
        assert len(running) == 2
        pools = {s.store.get_job(j).pool for j in running}
        assert pools == {"default", "mac2"}
    finally:
        s.close()


def test_the_local_report_names_its_repos_and_paths(srv):
    """`@local` 의 보고도 새 칸을 낸다 — 그 보고의 `repos` 는 서버 설정의 저장소다. 스크립트가 이
    컴퓨터에 있으면 `missing_paths` 는 비어 있다."""
    srv.app.measure_capabilities()
    rep = srv.app.report_of("@local")
    assert rep is not None and rep.repos == ("app",)
    assert rep.presets["scripted"].missing_paths == ()


def test_the_remote_reports_repos_and_missing_paths_are_validated(srv):
    gen = srv.generation("build-02", pool="default")
    bad = {"generation": gen, "host_key": HOST_B, "fingerprint": {"xc": ok_probe("Xc 1")}}
    for patch in ({"repos": "app"}, {"repos": [1]}, {"presets": {"plain": {"missing_paths": "x"}}}):
        status, body = srv.req(
            "POST", "/worker/capabilities", token="build-02", json_body=bad | patch
        )
        assert status == 400, (patch, body)
    assert re.search(r"repos|missing_paths", json.dumps(body))


def test_pk2_the_machines_doc_still_has_only_the_old_keys_per_preset(srv):
    """새 칸은 보고에만 있고 `/api/machines` 의 머신 문서 열쇠는 그대로다."""
    report_worker(srv)
    doc = srv.machines()["build-02"]
    assert {"repos", "missing_paths", "paths"}.isdisjoint(doc), sorted(doc)


def test_a_remote_lane_remembers_the_monotonic_time_it_last_asked(srv):
    """§4.1 끝의 「물은 시각」 — `_try_claim` 의 맨 앞에서 (워커, 레인)마다 적는다. 일이 없어 204 로
    끝난 물음도 센다. 한 번도 안 물은 레인은 None 이고 다른 레인의 시각을 빌리지 않는다."""
    report_worker(srv)
    assert srv.app.lane_asked_at("build-02", 1) is None
    first = srv.app.mono_fn()
    assert srv.claim("build-02")[0] == 204
    assert srv.app.lane_asked_at("build-02", 1) == first
    srv.clock.advance(7)
    assert srv.claim("build-02")[0] == 204
    assert srv.app.lane_asked_at("build-02", 1) == first + 7
    assert srv.app.lane_asked_at("build-02", 2) is None
    assert srv.app.lane_asked_at("mbp", 1) is None


def test_the_cli_says_each_new_reason_with_the_numbers_the_server_sent():
    """`rcm machines` · `rcm run` 의 한 줄(`verdict_text`)이 새 코드 여덟을 코드 그대로가 아니라
    말로 내고, 웹의 영어 글(`place.*`)과 같은 문장이다(PK8 — 어느 표면이든 같은 이유)."""
    from remote_ci_monitor.core.render_text import verdict_text

    cases = [
        ("os_mismatch", {"need": ["darwin"], "have": "linux"}, "needs darwin, is linux"),
        ("script_missing", {"names": ["rcm-ci.sh"]}, "script rcm-ci.sh missing"),
        ("repo_not_on_machine", {"repo": "app"}, "no app repo"),
        ("needs_secrets", {}, "needs secrets (runs on the server only)"),
        ("disk_short", {"need_gb": 20, "free_gb": 7.5}, "disk 7.5 GB free, needs 20 GB"),
        ("memory_short", {"need_gb": 8, "free_gb": 3.1}, "memory 3.1 GB free, needs 8 GB"),
        ("gpu_busy", {"max": 50, "util": 99}, "GPU 99% busy (max 50%)"),
        ("gpu_busy", {"max": 50, "util": None, "note": "no_gpu"}, "no GPU"),
        ("facts_missing", {"facts": ["disk", "memory"]}, "unknown: disk, memory"),
    ]
    for code, detail, want in cases:
        assert verdict_text(code, detail, "ineligible") == want, code
    # 모르는 값은 지어내지 않는다 — 칸이 비면 `—`
    assert verdict_text("disk_short", {}, "ineligible") == "disk — free, needs —"
    assert verdict_text("script_missing", {}, "ineligible") == "script — missing"


# ══ 2라운드 — 격리 검토 1라운드의 지적(`batch-2-in.md` §3) ═══════════════════════════════════
# 지적 번호는 그 파일의 번호다. 시계는 주입한 것을 손으로 민다.

GIB2 = 1024**3
ALL_CODES = sorted(cap.PLACEMENT_CODES)

POOLED_CASES = {
    # 코드: (프리셋 줄, 보고의 저장소, 보고의 없는 경로, 표본을 줄까, 표본 덮어쓰기)
    "os_mismatch": ('[presets.needs]\nos = ["linux"]\n', ["app"], [], True, {}),
    "script_missing": ("", ["app"], [SERVER_SCRIPT], True, {}),
    "repo_not_on_machine": ("", [], [], True, {}),
    "needs_secrets": ("", ["app"], [], True, {}),
    "disk_short": ("[presets.needs]\ndisk_gb = 500\n", ["app"], [], True, {}),
    "memory_short": ("[presets.needs]\nmemory_gb = 100\n", ["app"], [], True, {}),
    "gpu_busy": ("[presets.needs]\ngpu_max_percent = 5\n", ["app"], [], True, {}),
    "facts_missing": ("[presets.needs]\ndisk_gb = 1\n", ["app"], [], False, {}),
}


def pooled_toml(code: str, extra: str) -> str:
    argv = f'["/bin/sh", "{SERVER_SCRIPT}"]' if code == "script_missing" else '["true"]'
    role = '\n[repos.release.presets]\nupload = "pp"\n' if code == "needs_secrets" else ""
    return f"""
[[presets]]
name = "chk"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]

[[presets]]
name = "pp"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
checks = ["chk"]
argv = {argv}
{extra}{role}"""


@pytest.mark.parametrize("code", ALL_CODES)
def test_r2_1_an_any_capable_job_placed_by_pool_is_judged_in_pool_order_checks_first(
    tmp_path, code
):
    """검토 1(HIGH) — `rcm run --pool` 으로 낸 any-capable 프리셋의 잡은 풀의 잡이다. 풀의 차례로
    판정한다: `checks` 가 먼저다. 점검이 실패한 머신은 새 코드 여덟 어느 것이 앞에 걸려도 그 잡을
    집지 않는다(결정 520 — 풀 잡은 점검으로만 막는다). `gated` · 큐의 이유 · 제출 응답 모두."""
    extra, repos, missing, with_sample, _ = POOLED_CASES[code]
    s = M5nServer(tmp_path, presets=pooled_toml(code, extra), repo_url=str(tmp_path / "x.git"))
    try:
        gen = s.generation("build-02", pool="default")
        facts = {"missing_tools": [], "workspace_tools": [], "missing_passthrough": []}
        body = {
            "chk": {**facts, "missing_paths": []},
            "pp": {**facts, "missing_paths": list(missing)},
        }
        assert (
            s.report("build-02", gen, host_key=HOST_B, extra={"presets": body, "repos": repos})[0]
            == 200
        )
        if with_sample:
            put_sample(s, "build-02")
        # 점검이 앞서지 않는 any-capable 의 차례에서는 새 코드가 먼저 보인다
        assert verdict_of(s, "build-02", "pp")["code"] == code
        check = s.queued("chk", machine="build-02", git=True)
        assert s.claimed("build-02") == check
        assert s.finish("build-02", check, "failed", exit_code=1)[0] == 200
        jid = s.queued("pp", git=True, pool="default")
        status, got = s.claim("build-02")
        assert status == 204, (code, got)  # 점검이 실패했다 — 그 워커는 풀 잡도 집지 않는다
        assert s.store.get_job(jid).state == "queued"
        notes = {n["worker"]: n["code"] for n in s.row(jid)["placement_detail"]}
        assert notes["build-02"] == "check_failed", (code, notes)  # 풀의 차례의 이유가 큐에 나온다
        status, resp = s.post_job("pp", git=True, pool="default")
        assert status == 201, resp
        placement = resp["placement"]
        assert placement["mode"] == "pool", placement
        mine = [b["code"] for b in placement["blocked"] if b["worker"] == "build-02"]
        assert mine == ["check_failed"], placement
    finally:
        s.close()


# ── 검토 2(HIGH, Sonnet F1) — 워커가 보낸 수 ─────────────────────────────────────────────

HOSTILE = [10**400, -(10**400), -1, True, "7", float("inf"), float("nan"), 2**63, 1e308, 101]
FIELDS = {
    "memory.total_bytes": "memory_total_bytes",
    "memory.used_bytes": "memory_used_bytes",
    "disk.free_bytes": "disk_free_bytes",
    "gpu.util_pct": "gpu_util_pct",
}


@pytest.mark.parametrize("bad", HOSTILE, ids=[repr(b)[:14] for b in HOSTILE])
@pytest.mark.parametrize("field", sorted(FIELDS))
def test_r2_2_sample_facts_drops_a_number_that_makes_no_sense_instead_of_raising(field, bad):
    """검토 2 — 들어온 표본의 칸이 상식 밖이면(아주 큰 수 · 음수 · 불리언 · 글 · 무한 · 100 넘는
    사용률) 그 칸만 모름(None)이다. 예외가 나서 상태 문서가 죽으면 안 된다."""
    if bad == 101 and field != "gpu.util_pct":
        pytest.skip("101 is a sensible byte count; only a utilisation is capped at 100")
    group, key = field.split(".")
    sample = HostSample(
        name="w",
        source="worker",
        sampled_at=NOW,
        interval_seconds=5.0,
        os="darwin",
        memory={"total_bytes": 24 * GIB2, "used_bytes": 8 * GIB2},
        disk={"free_bytes": 100 * GIB2},
        gpu={"util_pct": 10.0},
    )
    doc = {
        "memory": dict(sample.memory or {}),
        "disk": dict(sample.disk or {}),
        "gpu": dict(sample.gpu or {}),
    }
    doc[group][key] = bad
    hostile = replace(sample, memory=doc["memory"], disk=doc["disk"], gpu=doc["gpu"])
    facts = cap.sample_facts(hostile)
    assert getattr(facts, FIELDS[field]) is None, (field, bad)
    # 다른 칸은 그대로다
    others = {k: v for k, v in FIELDS.items() if k != field}
    assert all(getattr(facts, a) is not None for a in others.values())


@pytest.mark.parametrize("bad", [5, True, ["x"], None])
def test_r2_2_a_non_text_os_is_unknown(bad):
    sample = HostSample(name="w", source="worker", sampled_at=NOW, interval_seconds=5.0, os=bad)
    assert cap.sample_facts(sample).os is None


def test_r2_2_the_sample_reader_discards_an_absurd_number_as_unknown():
    """들어오는 자리(`hostparse.sample_from_json`) — 말이 되는 범위 밖의 바이트 수 · 사용률은 모름
    (None)으로 버린다. 표본 전체를 버리지 않고, 수가 아닌 값(NaN · 불리언)은 전부터 거절이다."""
    from datetime import timedelta  # noqa: F401  (표본 시각은 서버가 정한다)

    from remote_ci_monitor.core.hostparse import sample_from_json

    doc = {
        "interval_seconds": 5,
        "os": "darwin",
        "memory": {"total_bytes": 10**400, "used_bytes": -5},
        "disk": {"free_bytes": 2**64},
        "gpu": {"util_pct": 1000},
        "cpu": {"busy": 12.5},
    }
    got = sample_from_json(doc, name="w", source="worker", sampled_at=NOW)
    assert got.memory == {"total_bytes": None, "used_bytes": None}
    assert got.disk == {"free_bytes": None}
    assert got.gpu == {"util_pct": None}
    assert got.cpu == {"busy": 12.5}
    with pytest.raises(ValueError):
        sample_from_json(
            {"memory": {"total_bytes": float("nan")}}, name="w", source="worker", sampled_at=NOW
        )


def hostile_heartbeat(srv: M5nServer, **sample: Any):
    doc = {"interval_seconds": 5, "os": "darwin"}
    doc.update(sample)
    return srv.heartbeat("build-02", host_sample=doc)


@pytest.mark.parametrize(
    "sample",
    [
        {"gpu": {"util_pct": 10**400}},
        {"disk": {"free_bytes": -(10**400)}},
        {"memory": {"total_bytes": 10**400, "used_bytes": 10**400}},
        {"gpu": {"util_pct": 10**308}, "disk": {"free_bytes": 10**308}},
    ],
)
def test_r2_2_a_huge_number_in_a_heartbeat_sample_does_not_break_the_status_documents(srv, sample):
    """검토 2 · Sonnet F1(HIGH) — 아주 큰 수가 든 표본이 와도 `/api/machines` · `/api/status` 는 200
    이다(500 이면 `rcm run` · `rcm top` 이 서버를 못 읽는다). 그 값이 필요한 프리셋만 모름이다."""
    report_worker(srv)
    assert hostile_heartbeat(srv, **sample)[0] == 200
    for path in ("/api/machines", "/api/status"):
        status, doc = srv.req("GET", path, token="alice")
        assert status == 200, (path, doc)
    v = verdict_of(srv, "build-02", "needy")
    assert v["code"] == "facts_missing", v
    assert verdict_of(srv, "build-02", "plain")["state"] == "eligible"


def test_r2_2_a_verdict_that_fails_makes_only_that_preset_unknown_and_the_document_goes_out(
    srv, monkeypatch
):
    """검토 2 — 한 워커의 한 프리셋 판정이 예외를 내면 그 프리셋만 모름이다. 머신 목록 · 상태 문서는
    나가고 나머지 프리셋의 판정은 그대로다(`capabilities._guarded` 와 같은 방식)."""
    report_worker(srv)
    real = cap.verdict

    def broken(preset, *args, **kw):
        if preset.name == "needy":
            raise OverflowError("boom")
        return real(preset, *args, **kw)

    monkeypatch.setattr(cap, "verdict", broken)
    for path in ("/api/machines", "/api/status"):
        assert srv.req("GET", path, token="alice")[0] == 200, path
    assert verdict_of(srv, "build-02", "needy")["state"] == "unknown"
    assert verdict_of(srv, "build-02", "plain")["state"] == "eligible"
    assert srv.claim("build-02")[0] == 204  # 일이 없다 — 예외 없이 끝난다


# ── 검토 3 — `[presets.needs]` 의 위 값 ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "needs, key",
    [
        ({"disk_gb": float("inf")}, "disk_gb"),
        ({"memory_gb": float("inf")}, "memory_gb"),
        ({"disk_gb": 1e400}, "disk_gb"),
        ({"disk_gb": 1_000_001}, "disk_gb"),
        ({"memory_gb": 1_000_001}, "memory_gb"),
        ({"gpu_max_percent": float("inf")}, "gpu_max_percent"),
    ],
)
def test_r2_3_needs_numbers_have_an_upper_bound_and_must_be_finite(needs, key):
    """검토 3 — 유한하고 말이 되는 위 값이 있다(디스크 · 메모리는 1,000,000 GiB, 한 컴퓨터가 가질 수
    없는 크기다). 어기면 프리셋과 열쇠를 댄 `ConfigError` — `Infinity` 가 JSON 에 실리지 않는다."""
    with pytest.raises(ConfigError) as e:
        parse_preset({"name": "p", "argv": ["true"], "needs": needs})
    assert "preset 'p'" in str(e.value) and key in str(e.value)


def test_r2_3_the_upper_bound_itself_is_accepted():
    p = parse_preset(
        {"name": "p", "argv": ["true"], "needs": {"disk_gb": 1_000_000, "memory_gb": 1_000_000}}
    )
    assert p.needs.disk_gb == 1_000_000


# ── 검토 4 — 워커가 보낸 글의 제어 글자 ──────────────────────────────────────────────────


def test_r2_4_the_os_a_worker_sends_is_stripped_of_control_characters():
    dirty = "darwin\x1b]0;PWNED\x07"
    sample = HostSample(name="w", source="worker", sampled_at=NOW, interval_seconds=5.0, os=dirty)
    facts = cap.sample_facts(sample)
    assert facts.os is not None and "\x1b" not in facts.os and "\x07" not in facts.os
    p = preset(needs=Needs(os=("linux",)))
    v = judge(p, inputs=with_inputs(sample=facts))
    assert v.code == "os_mismatch" and "\x1b" not in json.dumps(v.detail, ensure_ascii=False)
    assert all(ord(ch) >= 32 for ch in v.detail["have"])


def test_r2_4_no_control_character_reaches_the_machines_document(srv):
    report_worker(srv)
    assert hostile_heartbeat(srv, os="darwin\x1b]0;PWNED\x07")[0] == 200
    text = json.dumps(srv.machines_doc(), ensure_ascii=False)
    assert "\\u001b" not in text and "\\u0007" not in text and "\x1b" not in text


# ── 검토 5 — `render_text` 의 겹친 정의 ──────────────────────────────────────────────────


def test_r2_5_render_text_defines_no_function_twice():
    """새 함수가 옛 함수의 이름을 가려 `rcm top` 의 메모리 줄이 `2.1e+10 GB` 가 됐다. 같은 파일에
    같은 이름의 `def` 가 둘 있으면 빨갛다."""
    import ast
    from pathlib import Path

    import remote_ci_monitor.core.render_text as rt

    tree = ast.parse(Path(rt.__file__).read_text(encoding="utf-8"))
    names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    assert sorted({n for n in names if names.count(n) > 1}) == []


# ── 검토 6 — `held_by_load` 는 저절로 풀리는 이유만 ────────────────────────────────────────


def note(code: str, **detail: Any):
    from remote_ci_monitor.core.model import PlacementNote

    state = "unknown" if code == "report_missing" else "ineligible"
    return PlacementNote("w" + code, "n" + code, state, code, detail)


def test_r2_6_only_reasons_that_free_themselves_read_as_held_by_load():
    from remote_ci_monitor.capabilities import CapabilitiesMixin

    why = CapabilitiesMixin._why_none
    assert why([note("memory_short", need_gb=8, free_gb=3.1)]) == "held_by_load"
    assert why([note("gpu_busy", max=50, util=99)]) == "held_by_load"
    # GPU 가 없음 · 필요한 메모리가 그 컴퓨터의 전체보다 큼은 저절로 풀리지 않는다
    assert why([note("gpu_busy", max=50, util=None, note="no_gpu")]) == "no_capable_machine"
    assert (
        why([note("memory_short", need_gb=500, free_gb=3.1, exceeds_total=True)])
        == "no_capable_machine"
    )
    # 사람이 할 일이 있는 다른 컴퓨터의 `check_failed` 가 앞선다
    mixed = [
        note("memory_short", need_gb=8, free_gb=3.1),
        note("check_failed", check="c", job_id=3),
    ]
    assert why(mixed) == "check_failed"


def test_r2_6_a_memory_need_above_the_machines_total_says_so_in_the_detail(srv):
    report_worker(srv)
    put_sample(srv, "build-02", memory={"total_bytes": 4 * GIB2, "used_bytes": 1 * GIB2})
    v = verdict_of(srv, "build-02", "needy")
    assert v["code"] == "memory_short" and v["detail"].get("exceeds_total") is True
    jid = srv.queued("needy")
    assert srv.row(jid)["reason"] == "no_capable_machine"
    # 전체는 충분한데 지금만 모자라면 이 키가 없다 — 스스로 풀린다
    put_sample(srv, "build-02", memory={"total_bytes": 24 * GIB2, "used_bytes": 20 * GIB2})
    v = verdict_of(srv, "build-02", "needy")
    assert v["code"] == "memory_short" and "exceeds_total" not in v["detail"]


def test_r2_6_the_no_gpu_job_stays_no_capable_machine(srv):
    report_worker(srv)
    put_sample(srv, "build-02", gpu=None, gpu_note_code="no_gpu", gpu_note="none")
    jid = srv.queued("needy")
    assert srv.row(jid)["reason"] == "no_capable_machine"


def test_r2_6_a_held_by_load_row_names_the_machines_reason_in_the_cli():
    from remote_ci_monitor.core.render_text import _plain_reason_text

    row = {
        "reason": "held_by_load",
        "state": "queued",
        "placement_detail": [
            {
                "worker": "w",
                "display_name": "linux-01",
                "state": "ineligible",
                "code": "memory_short",
                "detail": {"need_gb": 8, "free_gb": 3.1},
            }
        ],
    }
    out = _plain_reason_text(row)
    assert out.startswith("held by load") and "linux-01: memory 3.1 GB free, needs 8 GB" in out, out


def test_r2_6_rcm_run_says_held_by_load_not_no_capable_machine(capsys):
    from remote_ci_monitor import cli

    resp = {
        "placement": {
            "mode": "any-capable",
            "eligible_now": [],
            "blocked": [
                {"worker": "w", "code": "memory_short", "detail": {"need_gb": 8, "free_gb": 3.1}}
            ],
        }
    }
    cli._no_capable_line("gate", resp)
    err = capsys.readouterr().err
    assert "held by load" in err and "no capable machine" not in err, err
    hard = {
        "placement": {
            "mode": "any-capable",
            "eligible_now": [],
            "blocked": [
                {
                    "worker": "w",
                    "code": "os_mismatch",
                    "detail": {"need": ["darwin"], "have": "linux"},
                }
            ],
        }
    }
    cli._no_capable_line("gate", hard)
    assert "no capable machine" in capsys.readouterr().err


def test_r2_8_a_job_pinned_with_machine_gets_no_capable_machine_warning(srv):
    """제출 응답의 `placement.mode` 는 그 잡이 실제로 놓이는 배치다 — `--machine` 으로 낸 잡은 풀의
    잡이라 `pool` 이고, CLI 는 그것에 「돌 수 있는 머신 없음」을 붙이지 않는다."""
    report_worker(srv)
    put_sample(srv, "build-02", os="linux")
    status, resp = srv.post_job("needy", token="admin", machine="build-02")
    assert status == 201 and resp["placement"]["mode"] == "pool", resp
    status, resp = srv.post_job("needy")
    assert resp["placement"]["mode"] == "any-capable", resp


# ── 검토 7 — 워커의 `rcm doctor` ─────────────────────────────────────────────────────────


def doctor_row(entry_extra: dict[str, Any], facts_extra: dict[str, Any]):
    from remote_ci_monitor.core import doctor as dc

    entry = {
        "name": "gate",
        "requires": [],
        "placement": "any-capable",
        "pool": "default",
        "pools": [],
        "checks": [],
        **entry_extra,
    }
    facts = {"missing_tools": [], "workspace_tools": [], **facts_extra}
    return dc.classify_preset(
        entry, facts, pool="default", accept_any=True, hints={}, os_name="linux", unreachable={}
    )


def test_r2_7_doctor_does_not_call_a_preset_ready_when_a_script_is_missing_here():
    from remote_ci_monitor.core import doctor as dc

    row = doctor_row({"paths": ["/Users/me/x.sh"]}, {"missing_paths": ["/Users/me/x.sh"]})
    assert row.applies == dc.APPLIES_NOT_COMING and row.code == "script_missing", row
    assert "x.sh" in (row.warn or "") and "/Users/me" not in (row.warn or "")
    ready = doctor_row({"paths": ["/bin/sh"]}, {"missing_paths": []})
    assert ready.applies == dc.APPLIES_CAPABLE and ready.state == dc.READY


def test_r2_7_doctor_does_not_call_a_git_ref_preset_ready_without_its_repo():
    from remote_ci_monitor.core import doctor as dc

    entry = {"source_modes": ["git_ref"], "repo": "rcm"}
    row = doctor_row(entry, {"repos": ["app"]})
    assert row.applies == dc.APPLIES_NOT_COMING and row.code == "repo_not_on_machine", row
    assert doctor_row(entry, {"repos": ["app", "rcm"]}).state == dc.READY
    # 서버나 이 판이 말하지 않은 칸은 준비됨을 막지 않는다(모름은 거절이 아니다)
    assert doctor_row(entry, {}).state == dc.READY
    assert (
        doctor_row({"source_modes": ["tree", "git_ref"], "repo": "rcm"}, {"repos": []}).state
        == dc.READY
    )


def test_r2_7_the_worker_doctor_reads_paths_and_the_repos_it_has():
    """`rcm doctor` 의 명세 읽기가 `paths` · `source_modes` · `repo` 를 판정 쪽으로 넘긴다."""
    from remote_ci_monitor import doctor as wd

    spec = {
        "generation": "g1",
        "presets": [
            {
                "name": "gate",
                "requires": [],
                "env_passthrough": [],
                "env": {},
                "placement": "any-capable",
                "pool": "default",
                "pools": [],
                "checks": [],
                "source_modes": ["git_ref"],
                "repo": "rcm",
                "paths": ["/bin/sh"],
                "unreachable_checks": [],
            }
        ],
    }
    parsed = wd.parse_spec(spec)
    entry = parsed.presets[0].entry()
    assert entry["paths"] == ["/bin/sh"]
    assert entry["source_modes"] == ["git_ref"] and entry["repo"] == "rcm"


# ── 낮은 지적(`batch-2-in.md` §3 의 8) ───────────────────────────────────────────────────


def test_r2_8_a_disabled_or_missing_gpu_sampler_is_unknown_not_no_gpu():
    """검토 4(LOW) — `[host] gpu = "off"`(note `disabled`) 와 nvidia-smi 가 없는 Linux(`no_sampler`)
    는 GPU 가 없다는 뜻이 아니다. 그 표본은 `gpu_busy` 가 아니라 `facts_missing` 이다."""
    p = preset(needs=Needs(gpu_max_percent=50))
    off = HostSample(
        name="w",
        source="worker",
        sampled_at=NOW,
        interval_seconds=5.0,
        gpu_note="disabled",
        gpu_note_code="no_gpu",
    )
    v = judge(p, inputs=with_inputs(sample=cap.sample_facts(off)))
    assert (v.code, v.detail) == ("facts_missing", {"facts": ["gpu"]})
    nosmi = replace(off, gpu_note="nvidia-smi not found", gpu_note_code="no_sampler")
    assert judge(p, inputs=with_inputs(sample=cap.sample_facts(nosmi))).code == "facts_missing"
    none = replace(off, gpu_note="no GPU", gpu_note_code="no_gpu")
    assert judge(p, inputs=with_inputs(sample=cap.sample_facts(none))).code == "gpu_busy"


def test_r2_8_a_worker_with_many_repos_is_not_cut_at_64():
    from remote_ci_monitor.capabilities import report_from_json

    names = [f"repo{i}" for i in range(100)]
    body = {"generation": GEN, "host_key": "a1f3c9d2e4b5a6f7", "repos": names, "presets": {}}
    rep = report_from_json(
        "w", body, generation=GEN, preset_names=set(), probe_names=set(), previous=None, now=NOW
    )
    assert rep.repos == tuple(names)


def test_r2_8_a_path_the_report_never_answered_is_unknown_not_present():
    """검토 6(LOW) — 보고가 답한 경로 목록(`asked_paths`)과 지금 명세의 목록이 다르면 새로 늘어난
    경로는 「없다고 답하지 않음」이 아니라 모름이다."""
    p = preset(argv=(SCRIPT, "/opt/b.sh"))
    facts = cap.PresetFacts(missing_paths=(), asked_paths=(SCRIPT,))
    v = judge(p, report(facts), inputs=with_inputs(paths=(SCRIPT, "/opt/b.sh")))
    assert (v.state, v.code, v.detail) == (cap.UNKNOWN, "facts_missing", {"facts": ["paths"]})
    same = cap.PresetFacts(missing_paths=(), asked_paths=(SCRIPT, "/opt/b.sh"))
    assert judge(p, report(same), inputs=with_inputs(paths=(SCRIPT, "/opt/b.sh"))).code == "ok"


def test_r2_8_a_trailing_slash_path_keeps_a_readable_name():
    p = preset(argv=("/opt/data/",))
    facts = cap.PresetFacts(missing_paths=("/opt/data/",))
    v = judge(p, report(facts), inputs=with_inputs(paths=("/opt/data/",)))
    assert v.detail == {"names": ["data"]}


def test_r2_8_one_byte_short_is_shown_rounded_down():
    p = preset(needs=Needs(disk_gb=20, memory_gb=8))
    v = judge(p, inputs=with_inputs(sample=sample(disk_free_bytes=20 * GIB - 1)))
    assert v.detail["free_gb"] == 19.9, v.detail
    v = judge(
        p,
        inputs=with_inputs(
            sample=sample(memory_total_bytes=24 * GIB, memory_used_bytes=24 * GIB - 8 * GIB + 1)
        ),
    )
    assert v.code == "memory_short" and v.detail["free_gb"] == 7.9, v.detail


def test_r2_8_a_negative_zero_never_prints():
    from remote_ci_monitor.core.render_text import verdict_text

    assert (
        verdict_text("disk_short", {"need_gb": 20, "free_gb": -0.0}, "ineligible")
        == "disk 0 GB free, needs 20 GB"
    )


# ── 제안 9 — 상태를 읽거나 claim 할 때마다 파일 시스템을 보지 않는다 ─────────────────────────


def test_r2_9_status_claim_and_machines_do_not_touch_the_file_system_for_paths(srv, monkeypatch):
    """경로의 있음은 재는 루프(`measure_capabilities`)와 설정 다시 읽기에서만 본다 — 멈춘 네트워크
    폴더가 claim · 상태를 막지 않게."""
    srv.app.measure_capabilities()
    report_worker(srv)
    seen: list[str] = []
    real = os.path.exists

    def watch(path):
        if str(path) == SERVER_SCRIPT:
            seen.append(str(path))
        return real(path)

    monkeypatch.setattr(os.path, "exists", watch)
    srv.queued("scripted")
    srv.claim("build-02")
    srv.machines_doc()
    srv.req("GET", "/api/status", token="alice")
    srv.spec("build-02")
    assert seen == [], "the path was looked up while serving a request"
    srv.app.measure_capabilities()
    assert seen, "the measuring loop must look the paths up"


# ══ 3라운드 — 마지막 좁은 고침(`batch-3-in.md` §3) ═══════════════════════════════════════════
# 번호는 그 파일의 번호다.


def test_r3_1_a_failed_verdict_does_not_open_the_check_gate_of_a_pool_preset(tmp_path, monkeypatch):
    """검토 1(MED) — 판정이 실패해도 점검은 통과가 아니다. `checks` 가 있는 풀 프리셋의
    점검이 실패했는데 판정이 예외를 내면 그 워커는 풀 잡을 집지 않는다(전에는 `facts_missing` 이
    `_TOOL_CODES` 라 게이트가 열렸다)."""
    s = M5nServer(tmp_path, presets=presets_toml(), repo_url=str(tmp_path / "x.git"))
    try:
        report_worker(s, pool="mac2")
        pooled = s.queued("pooledchk")
        check = s.queued("chk", machine="build-02", git=True)
        assert s.claimed("build-02") == check
        assert s.finish("build-02", check, "failed", exit_code=1)[0] == 200
        real = cap.verdict

        def broken(preset, *args, **kw):
            if preset.name == "pooledchk":
                raise OverflowError("boom")
            return real(preset, *args, **kw)

        monkeypatch.setattr(cap, "verdict", broken)
        assert s.claim("build-02")[0] == 204
        assert s.store.get_job(pooled).state == "queued"
    finally:
        s.close()


def test_r3_2_the_generation_moves_only_when_the_path_list_really_changed(srv, tmp_path):
    """검토 2(MED) · 4라운드 1 — 경로가 **늘었을 때만**, 그리고 판정이 경로를 쓰는
    any-capable 프리셋에서만 세대를 올려 워커가 다음 heartbeat 에 다시 재게 한다. 바뀌지 않은 채
    다시 재거나 경로가 줄기만 하면 올리지 않는다 — 올리면 모든 워커의 보고가 낡아 재사용과
    기준값이 잠깐 모름이 된다. 풀 프리셋의 경로는 판정이 안 쓰니 늘어도 올리지 않는다."""
    later = tmp_path / "later.sh"
    pooled = tmp_path / "pooled.sh"
    toml = f"""
[[presets]]
name = "late"
placement = "any-capable"
argv = ["/bin/sh", "{SERVER_SCRIPT}", "{later}"]

[[presets]]
name = "poolp"
pool = "default"
argv = ["/bin/sh", "{SERVER_SCRIPT}", "{pooled}"]
"""
    srv.write(toml)
    assert srv.req("POST", "/reload", token="admin")[0] == 200
    app = srv.app
    app.refresh_preset_paths()
    g0 = app.generation
    for _ in range(3):
        app.refresh_preset_paths()
    assert app.generation == g0, "a refresh that found nothing new moved the generation"
    later.write_text("x")
    app.refresh_preset_paths()
    g1 = app.generation
    assert g1 != g0, "a new path on the coordinator did not move the generation"
    app.refresh_preset_paths()
    assert app.generation == g1
    later.unlink()
    app.refresh_preset_paths()
    assert app.generation == g1, "a path that only left the list moved the generation"
    pooled.write_text("x")
    app.refresh_preset_paths()
    assert app.generation == g1, "a pool preset's new path moved the generation"


def test_r3_2_a_path_that_left_the_list_does_not_block_and_is_not_reported():
    """검토 2 — 보고가 답한 경로가 지금 목록을 모두 덮으면(목록에서 빠지기만 했으면) 막지 않는다.
    빠진 경로의 「없음」은 쓰지 않는다. 지금 목록에 보고가 안 물은 경로가 있을 때만 모름이다."""
    p = preset(argv=(SCRIPT,))
    gone = "/opt/gone.sh"
    covered = cap.PresetFacts(missing_paths=(gone,), asked_paths=(SCRIPT, gone))
    v = judge(p, report(covered), inputs=with_inputs(paths=(SCRIPT,)))
    assert v == cap.Verdict(cap.ELIGIBLE, cap.CODE_OK), v
    grown = cap.PresetFacts(missing_paths=(), asked_paths=(SCRIPT,))
    v = judge(p, report(grown), inputs=with_inputs(paths=(SCRIPT, "/opt/new.sh")))
    assert (v.code, v.detail) == ("facts_missing", {"facts": ["paths"]})


HOSTILE_SAMPLES = [
    {"interval_seconds": 10**400},
    {"interval_seconds": -(10**400)},
    {"load": [10**400, 1, 1]},
    {"load": [1, -(10**400), 1]},
    {"cores": 10**400},
    {"cpu": {"busy": 10**400}},
    {"cpu": {"user": -(10**400), "busy": 5}},
    {"cpu": {"busy": 1e308}},
    {"history": [{"cpu_busy": 10**400}]},
    {"history": [{"cpu_busy": -1}, {"cpu_busy": 1e308}]},
]


@pytest.mark.parametrize(
    "extra", HOSTILE_SAMPLES, ids=[str(i) for i in range(len(HOSTILE_SAMPLES))]
)
def test_r3_3_the_sample_reader_never_raises_on_a_huge_number(extra):
    """검토 3(MED) — `cpu` · `cpu_busy` · `load` · `interval_seconds` · `cores` 도 말이 되는 범위
    밖이면 모름이다. 예외(OverflowError)로 heartbeat 가 500 이 되지 않는다."""
    from remote_ci_monitor.core.hostparse import sample_from_json

    doc = {"os": "darwin", **extra}
    got = sample_from_json(doc, name="w", source="worker", sampled_at=NOW)
    assert got.interval_seconds > 0
    if "cpu" in extra:
        assert all(v is None or 0 <= v <= 100 for v in (got.cpu or {}).values())
    if "load" in extra:
        assert got.load is None or all(0 <= x < 1e6 for x in got.load)


@pytest.mark.parametrize(
    "extra", HOSTILE_SAMPLES, ids=[str(i) for i in range(len(HOSTILE_SAMPLES))]
)
def test_r3_3_a_heartbeat_with_any_hostile_sample_is_not_a_500(srv, extra):
    report_worker(srv)
    assert srv.heartbeat("build-02", host_sample={"os": "darwin", **extra})[0] == 200
    for path in ("/api/machines", "/api/status"):
        assert srv.req("GET", path, token="alice")[0] == 200, path


def test_r3_3_cpu_state_and_the_gate_do_not_raise_on_a_huge_number():
    """검토 3 — `cpu_state` 와 `decide` 가 같은 값에 예외를 내지 않는다(PR2 · PR3 이 부른다)."""
    from remote_ci_monitor.core import admission

    cfg = admission.AdmissionConfig(
        policy="load", cpu_max_percent=80.0, samples=3, cooldown_seconds=30.0, stale_seconds=15.0
    )
    hist = tuple({"at": "2026-12-04T12:00:00Z", "cpu_busy": 10**400} for _ in range(3))
    s = HostSample(
        name="w",
        source="worker",
        sampled_at=NOW,
        interval_seconds=5.0,
        cpu={"busy": 10**400},
        history=hist,
    )
    assert admission.cpu_state(sample=s, now=NOW, cfg=cfg).state == admission.CPU_UNKNOWN
    hold = admission.decide(lane=2, sample=s, now=NOW, last_admit_at=None, cfg=cfg)
    assert hold is not None and hold.code == admission.HOLD_NO_SAMPLE


def test_r3_4_the_error_text_of_a_failed_verdict_does_not_say_coordinator_match(srv, monkeypatch):
    """낮은 지적 4 — 판정 실패의 오류 글(공개 `last_error`)이 「coordinator match」가 아니다."""
    report_worker(srv)
    real = cap.verdict

    def broken(preset, *args, **kw):
        if preset.name == "needy":
            raise OverflowError("boom")
        return real(preset, *args, **kw)

    monkeypatch.setattr(cap, "verdict", broken)
    assert srv.req("GET", "/api/machines", token="alice")[0] == 200
    err = srv.app._last_error or ""
    assert "verdict" in err and "coordinator match" not in err, err


def test_r3_4_a_lane_hold_does_not_hide_the_machines_own_reason():
    """낮은 지적 6 — 레인이 CPU 로 막혀 있어도 잡이 기다리는 컴퓨터의 까닭(메모리)을 같이 보인다."""
    from remote_ci_monitor.core.render_text import _plain_reason_text

    row = {
        "reason": "held_by_load",
        "state": "queued",
        "placement_detail": [
            {
                "worker": "w",
                "display_name": "linux-01",
                "state": "ineligible",
                "code": "memory_short",
                "detail": {"need_gb": 8, "free_gb": 3.1},
            }
        ],
    }
    workers = [{"state": "held", "hold_code": "cpu_busy", "hold_detail": {"cpu_busy": 91}}]
    out = _plain_reason_text(row, workers)
    assert "cpu 91%" in out and "linux-01: memory 3.1 GB free, needs 8 GB" in out, out


def test_r3_4_rcm_run_words_a_failed_check_as_check_failed(capsys):
    """낮은 지적 7 — 큐가 `check failed` 라고 하는 때 `rcm run` 도 그렇게 말한다(PK8: 같은 이유)."""
    from remote_ci_monitor import cli

    def run(blocked):
        cli._no_capable_line(
            "gate", {"placement": {"mode": "any-capable", "eligible_now": [], "blocked": blocked}}
        )
        return capsys.readouterr().err

    mem = {"worker": "a", "code": "memory_short", "detail": {"need_gb": 8, "free_gb": 3.1}}
    failed = {"worker": "b", "code": "check_failed", "detail": {"check": "c", "job_id": 3}}
    recheck = {"worker": "b", "code": "check_needed", "detail": {"check": "c", "recheck": True}}
    assert "check failed" in run([mem, failed])
    assert "check failed" in run([failed])
    assert "check failed" in run([mem, recheck])
    assert "held by load" in run([mem])
    assert "no capable machine" in run(
        [{"worker": "a", "code": "os_mismatch", "detail": {"need": ["darwin"], "have": "linux"}}]
    )


def test_r3_4_doctor_keeps_a_readable_name_for_a_path_that_ends_in_a_slash():
    """낮은 지적 9 — 워커 doctor 도 끝이 `/` 인 경로의 이름을 비우지 않는다."""
    row = doctor_row({"paths": ["/opt/data/"]}, {"missing_paths": ["/opt/data/"]})
    assert "data" in (row.warn or "") and "script  missing" not in (row.warn or ""), row.warn


def test_r3_4_big_numbers_print_without_an_exponent_and_a_too_big_need_is_worded():
    """Sonnet NS2 — `1e+06 GB` 가 아니라 `1000000 GB`, 필요한 메모리가 전체보다 큼은 글로(CLI)."""
    from remote_ci_monitor.core.render_text import verdict_text

    out = verdict_text("disk_short", {"need_gb": 1_000_000, "free_gb": 7.5}, "ineligible")
    assert out == "disk 7.5 GB free, needs 1000000 GB", out
    big = verdict_text(
        "memory_short", {"need_gb": 100, "free_gb": 3.1, "exceeds_total": True}, "ineligible"
    )
    assert "more than" in big and "100 GB" in big, big


def test_r3_4_doctor_marks_the_other_reasons_the_server_would_refuse():
    """Sonnet R2-5b — 워커가 스스로 아는 것만: 운영체제(`needs.os`)와 비밀이 필요한 역할 프리셋."""
    from remote_ci_monitor.core import doctor as dc

    row = doctor_row({"needs_os": ["darwin"]}, {})  # os_name 은 linux
    assert row.applies == dc.APPLIES_NOT_COMING and row.code == "os_mismatch", row
    assert doctor_row({"needs_os": ["linux", "darwin"]}, {}).state == dc.READY
    role = doctor_row({"role": True}, {})
    assert role.applies == dc.APPLIES_NOT_COMING and role.code == "needs_secrets", role
    assert doctor_row({"role": False}, {}).state == dc.READY


def test_r3_4_the_spec_tells_the_worker_the_os_and_the_role(srv):
    """위의 두 칸은 서버가 명세에 싣는다 — 요구가 없으면 `needs_os` 는 빈 목록, `role` 은 거짓."""
    srv.generation("build-02", pool="default")
    status, spec = srv.spec("build-02")
    assert status == 200
    by_name = {p["name"]: p for p in spec["presets"]}
    assert by_name["needy"]["needs_os"] == ["darwin"] and by_name["needy"]["role"] is False
    assert by_name["plain"]["needs_os"] == [] and by_name["plain"]["role"] is False


def test_r4_2_numbers_keep_the_digits_the_verdict_used():
    """4라운드 2 — 글이 판정과 모순되지 않는다: 50.04 % 가 한도 50 을 넘어 「50% busy (max 50%)」로,
    0.04 GB 가 「0 GB」로 찍히지 않는다. 지수 없이 쓰고 정수는 소수점이 없다."""
    from remote_ci_monitor.core.render_text import verdict_text

    gpu = verdict_text("gpu_busy", {"max": 50, "util": 50.04}, "ineligible")
    assert gpu == "GPU 50.04% busy (max 50%)", gpu
    tiny = verdict_text("disk_short", {"need_gb": 0.04, "free_gb": 0.0}, "ineligible")
    assert tiny == "disk 0 GB free, needs 0.04 GB", tiny
    assert verdict_text("disk_short", {"need_gb": 1e-7, "free_gb": 0}, "ineligible").endswith(
        "needs 0.0000001 GB"
    )
    assert verdict_text("disk_short", {"need_gb": 1_000_000, "free_gb": 19.9}, "ineligible") == (
        "disk 19.9 GB free, needs 1000000 GB"
    )
