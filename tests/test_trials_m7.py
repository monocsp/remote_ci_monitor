"""M7 PR3 — 시운전: 다른 컴퓨터가 정말 같은 결과를 내는지 증명한다(명세 `docs/m7-workplan.md`
§4.3 · §7.1 의 PK6 · PK9~PK17 · PK61 · PK64 · PK66~PK72 · PK96 · PK101~PK103 · PK106 ·
PK111~PK114 · PK121 · PK122 · PK124 · PK131~PK133).

세 층이다. 위는 순수 규칙(`core/trial.py` — 셈 · 같다는 것 · 시운전하지 않는 프리셋)이고 시계 ·
DB · 소켓이 없다. 가운데는 시험 서버(`test_server_m5n.M5nServer`)와 가짜 워커(보고와 표본을 지어
보내는 HTTP 클라이언트)로 서버가 그 규칙을 판정 · claim · 고리에 쓰는지 본다. 시계는 주입한 것을
손으로 민다 — 짧은 잠이나 벽시계에 기대지 않는다. 아래는 설정 · 알림 · 실패 창 · 중앙값 · 상태
문서처럼 고쳐 쓴 곳마다 하나씩이다. PK6 · PK17 의 진짜 프로세스 시험은
`tests/test_e2e_trials_m7.py` 에 있다.

분배기 컴퓨터는 `COORD` 로 못 박고(`app._local_host_key`) 시운전 대상은 `HOST_B` 의 원격 워커
`build-02`(풀 `mac2`)다. 기준 잡은 DB 에 직접 끝난 잡으로 넣는다 — 시험이 보려는 것은 기준을
고르는 규칙이지 잡을 돌리는 길이 아니다.
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from remote_ci_monitor.config import ConfigError, load_server_config
from remote_ci_monitor.core import trial as tr
from remote_ci_monitor.core.inputs import duration_key
from remote_ci_monitor.core.model import (
    FAILED,
    MODE_GIT_REF,
    MODE_TREE,
    QUEUED,
    HostSample,
    Requester,
    Source,
)
from remote_ci_monitor.core.queue import QueueConfig, medians_from
from remote_ci_monitor.core.reuse import definition_hash, ran_preset
from remote_ci_monitor.store import _ts
from test_server_m5n import HOST_B, HOST_C, M5nServer, ok_probe
from test_server_m5n import PROBES as PROBES_TEXT

COORD = "c00c00c00c00c00c"
SHA = "0123456789abcdef0123456789abcdef01234567"

# ─────────────────────────────────────────────────────────────────────────────
# 1. 순수 규칙 — `core/trial.py`
# ─────────────────────────────────────────────────────────────────────────────


def pure_state(equal: int = 0, **kw: Any) -> tr.TrialState:
    marks = tuple({"trial": 900 + i, "base": 800 + i, "sha": f"{i:040x}"} for i in range(equal))
    base = tr.TrialState.fresh("h", "b", "fp", "d")
    return replace(base, equal=marks, pending={"trial": 905, "base": 830}, **kw)


def count_of(state: tr.TrialState | None, **kw: Any) -> int:
    kw.setdefault("host_key", "h")
    kw.setdefault("base_host", "b")
    kw.setdefault("fingerprint", "fp")
    kw.setdefault("definition", "d")
    return tr.count(state, **kw)


def trial_done(state: str = "succeeded", exit_code: int | None = 0, **kw: Any) -> tr.Finished:
    kw.setdefault("fingerprint_hash", "fp")
    kw.setdefault("host_key", "h")
    return tr.Finished(904, state, exit_code=exit_code, **kw)


def base_done(state: str = "succeeded", exit_code: int | None = 0, **kw: Any) -> tr.Finished:
    kw.setdefault("host_key", "b")
    kw.setdefault("definition", "d")
    return tr.Finished(821, state, exit_code=exit_code, sha="a" * 40, **kw)


def test_pk13_a_different_trial_zeroes_the_count_and_keeps_both_outcomes():
    """PK13 — 기준이 `succeeded`(종료 0), 시운전이 `failed`(종료 1, 스텝 `pytest`)다. 셈은
    9였다. 셈이 0이 되고 `last` 에 두 결과의 상태 · 종료 코드 · 스텝이 있다."""
    state = pure_state(9)
    assert count_of(state) == 9
    new = tr.settle(state, trial=trial_done("failed", 1, failed_step="pytest"), base=base_done())
    assert count_of(new) == 0
    assert new.equal == () and new.pending is None
    assert new.last == {
        "trial": 904,
        "base": 821,
        "result": "different",
        "base_got": {"state": "succeeded", "exit": 0, "step": None},
        "trial_got": {"state": "failed", "exit": 1, "step": "pytest"},
    }


def test_pk13_an_equal_trial_adds_one_and_clears_pending():
    state = pure_state(3)
    new = tr.settle(state, trial=trial_done(), base=base_done())
    assert count_of(new) == 4 and new.pending is None
    assert new.equal[-1] == {"trial": 904, "base": 821, "sha": "a" * 40}


@pytest.mark.parametrize(
    "got",
    [
        ("lost", None, None),
        ("cancelled", None, None),
        ("timed_out", None, None),
        ("failed", None, "commit_missing"),
        ("failed", None, "tool_missing"),
        ("failed", None, "repo_missing"),
        ("failed", None, "preset_missing"),
    ],
    ids=lambda g: f"{g[0]}-{g[2]}",
)
def test_pk15_a_trial_that_proves_nothing_is_not_counted(got):
    """PK15 — 셈이 9인 컴퓨터의 시운전이 `lost` · `cancelled` · `timed_out` · 시작 전 실패로
    끝난다 (따로따로). 모두 셈이 9 그대로이고 `last` 에 `void` 와 이유가 남는다 — 판정은
    `trial_needed` 다."""
    state = pure_state(9)
    state_name, rc, code = got
    new = tr.settle(state, trial=trial_done(state_name, rc, summary_code=code), base=base_done())
    assert count_of(new) == 9 < tr.DEFAULT_TRIAL_RUNS
    assert new.pending is None
    assert new.last is not None and new.last["result"] == "void"
    assert new.last["why"] == (code or state_name)


def test_pk102_a_trial_claimed_under_an_old_fingerprint_is_void_not_one():
    """PK102 — 시운전이 옛 지문으로 claim 됐고 도는 동안 열쇠가 새 지문의 0 이 됐다. 기준과 같게
    끝나도 셈은 0 그대로이고 `last` 에 `void` 와 `fingerprint` 가 있다. 지문이 비어도 같다."""
    state = replace(pure_state(0), fingerprint="new")
    for old in ("old", None, ""):
        new = tr.settle(state, trial=trial_done(fingerprint_hash=old), base=base_done())
        assert count_of(new, fingerprint="new") == 0
        assert new.last is not None
        assert (new.last["result"], new.last["why"]) == ("void", "fingerprint"), old
    ok = tr.settle(state, trial=trial_done(fingerprint_hash="new"), base=base_done())
    assert count_of(ok, fingerprint="new") == 1


def test_pk72_the_same_exit_code_at_another_step_is_different():
    """PK72 — 기준이 스텝 `pytest` 에서 실패했고 시운전은 스텝 `lint` 에서 같은 종료 코드로
    실패한다. 다른 것으로 센다. 같은 스텝이면 같고, 시운전에 스텝이 없으면 모름이라 다르다."""
    base = base_done("failed", 1, failed_step="pytest")
    other = tr.settle(pure_state(5), trial=trial_done("failed", 1, failed_step="lint"), base=base)
    assert count_of(other) == 0
    assert other.last is not None and other.last["trial_got"]["step"] == "lint"
    same = tr.settle(pure_state(5), trial=trial_done("failed", 1, failed_step="pytest"), base=base)
    assert count_of(same) == 6
    unknown = tr.settle(pure_state(5), trial=trial_done("failed", 1, failed_step=None), base=base)
    assert count_of(unknown) == 0


def test_pk133_exit_75_is_a_different_exit_code_not_a_void():
    """PK133 — 기준은 `succeeded`(종료 0), 시운전은 `failed`(종료 75, 스텝 `setup`)다. 셈은
    6이었다. 셈이 0이 되고 `last` 에 두 결과의 종료 코드(0 · 75)가 있다. `void` 가 아니다."""
    new = tr.settle(
        pure_state(6), trial=trial_done("failed", 75, failed_step="setup"), base=base_done()
    )
    assert count_of(new) == 0
    assert new.last is not None and new.last["result"] == "different"
    assert (new.last["base_got"]["exit"], new.last["trial_got"]["exit"]) == (0, 75)


def test_the_count_is_zero_when_the_computer_the_base_or_the_fingerprint_changed():
    """결정 532 — 셈은 지금의 컴퓨터 · 분배기 컴퓨터 · 지문으로 센 것만 센다. 하나라도 다르거나
    모르면 0 이다."""
    state = pure_state(4)
    assert count_of(state) == 4
    assert count_of(state, host_key="other") == 0
    assert count_of(state, base_host="other") == 0
    assert count_of(state, fingerprint="other") == 0
    assert count_of(state, fingerprint=None) == 0
    assert count_of(state, definition="other") == 0  # 프리셋의 정의가 바뀌었다
    assert count_of(state, definition=None) == 0
    assert count_of(None) == 0


def test_the_label_names_the_base_job_and_only_the_trial_requester_reads_as_a_trial():
    label = tr.trial_label(812)
    assert label == "rcm (trial of #812)"
    assert tr.trial_of(tr.TRIAL_REQUESTER, label) == 812
    assert tr.trial_of("alice", label) is None
    assert tr.trial_of(tr.TRIAL_REQUESTER, "rcm (trial of #x)") is None
    assert tr.trial_of(None, None) is None


# ── 시운전하지 않는 프리셋 ────────────────────────────────────────────────────


def mk(name: str = "p", **kw: Any):
    from remote_ci_monitor.core.model import Preset

    kw.setdefault("argv", ("true",))
    kw.setdefault("source_modes", (MODE_GIT_REF,))
    kw.setdefault("repo", "app")
    kw.setdefault("placement", "capable")
    return Preset(name=name, **kw)


def test_the_words_for_a_preset_that_is_never_trialled_come_in_the_specs_order():
    assert tr.untrialable(mk(), check_targets=(), role_names=()) is None
    from remote_ci_monitor.core.model import RetryPolicy

    cases = {
        "tree_only": mk(source_modes=(MODE_TREE,)),
        "irreversible": mk(irreversible=True),
        "local_only": mk(local_only=True),
        "artifacts": mk(artifacts=("out/*",)),
        "keep": mk(keep=True),
        "retry": mk(retry=RetryPolicy(on_exit=75, interval_seconds=60, max_attempts=3)),
        "sample": mk(sample=False),
    }
    for word, preset in cases.items():
        assert tr.untrialable(preset, check_targets=(), role_names=()) == word
    assert tr.untrialable(mk("c"), check_targets={"c"}, role_names=()) == "check_target"
    assert tr.untrialable(mk("c", sample=False), check_targets={"c"}, role_names=()) == (
        "check_target"
    )
    assert tr.untrialable(mk("r"), check_targets=(), role_names={"r"}) == "release_role"
    # 둘 이상이면 앞의 것 하나
    both = mk("x", irreversible=True, keep=True)
    assert tr.untrialable(both, check_targets=(), role_names=()) == "irreversible"
    assert tr.UNTRIALABLE_WORDS == (
        "tree_only",
        "irreversible",
        "local_only",
        "artifacts",
        "keep",
        "retry",
        "sample",
        "check_target",
        "release_role",
    )


def test_a_preset_without_trial_runs_needs_ten_and_zero_means_trust():
    assert tr.DEFAULT_TRIAL_RUNS == 10
    assert tr.trial_runs_needed(mk()) == 10
    assert tr.trial_runs_needed(mk(trial_runs=3)) == 3
    assert tr.trial_runs_needed(mk(trial_runs=0)) == 0


# ─────────────────────────────────────────────────────────────────────────────
# 2. 서버 — 판정 · claim · 고리
# ─────────────────────────────────────────────────────────────────────────────

PRESETS = """
[[presets]]
name = "trialme"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
argv = ["sh", "-c", "echo trial"]

[[presets]]
name = "trusted"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
trial_runs = 0
argv = ["sh", "-c", "echo trusted"]

[[presets]]
name = "treeonly"
placement = "any-capable"
argv = ["true"]

[[presets]]
name = "irrev"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
irreversible = true
argv = ["true"]

[[presets]]
name = "nosample"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
sample = false
argv = ["true"]

[[presets]]
name = "grouped"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
concurrency_group = "ci-group"
concurrency_scope = "global"
argv = ["true"]

[[presets]]
name = "defpool"
placement = "any-capable"
pool = "default"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]

[[presets]]
name = "needslinux"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]
[presets.needs]
os = ["linux"]

[[presets]]
name = "bigdisk"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]
[presets.needs]
disk_gb = 1000

[[presets]]
name = "scripted"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
argv = ["/bin/sh", "{script}"]

[[presets]]
name = "poolpre"
pool = "mac2"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]
"""
NAMES = [
    "trialme",
    "trusted",
    "treeonly",
    "irrev",
    "nosample",
    "grouped",
    "defpool",
    "needslinux",
    "bigdisk",
    "scripted",
    "poolpre",
]
SCRIPT = __file__  # 분배기에 있는 절대 경로


def preset_toml() -> str:
    return PRESETS.replace("{script}", SCRIPT)


@pytest.fixture
def srv(tmp_path):
    s = M5nServer(tmp_path, presets=preset_toml(), tokens=None)
    s.app._local_host_key = COORD
    s.app.measure_capabilities()
    yield s
    s.close()


def now_of(s: M5nServer) -> datetime:
    return s.clock.now


def put_cpu(s: M5nServer, worker: str, busy: tuple[float, ...] = (10.0, 12.0, 11.0), **kw: Any):
    """그 워커가 방금 보낸 CPU 표본 — 창의 항목 셋 · 5초 간격."""
    now = now_of(s)
    n = len(busy)
    history = tuple(
        {
            "at": (now - timedelta(seconds=5 * (n - 1 - i))).isoformat().replace("+00:00", "Z"),
            "cpu_busy": v,
        }
        for i, v in enumerate(busy)
    )
    base: dict[str, Any] = dict(
        name=worker,
        source="worker",
        sampled_at=now,
        interval_seconds=5.0,
        os="darwin",
        cpu={"busy": busy[-1]} if busy else None,
        memory={"total_bytes": 24 * 1024**3, "used_bytes": 8 * 1024**3},
        disk={"free_bytes": 100 * 1024**3, "total_bytes": 200 * 1024**3, "path": "/d"},
        history=history,
    )
    base.update(kw)
    s.app._worker_samples[worker] = HostSample(**base)


def report(
    s: M5nServer,
    worker: str = "build-02",
    *,
    pool: str = "mac2",
    host: str = HOST_B,
    probes: dict[str, Any] | None = None,
    presets: dict[str, Any] | None = None,
    lanes: int = 1,
    accept_any: bool = True,
) -> str:
    gen = s.generation(worker, pool=pool, lanes=lanes)
    body = {
        n: {
            "missing_tools": [],
            "workspace_tools": [],
            "missing_passthrough": [],
            "missing_paths": [],
        }
        for n in NAMES
    }
    for name, value in (presets or {}).items():
        body[name] = {**body[name], **value}
    status, resp = s.report(
        worker,
        gen,
        host_key=host,
        accept_any=accept_any,
        probes=probes,
        presets=None,
        extra={"presets": body, "repos": ["app"]},
    )
    assert status == 200, resp
    return gen


def ask(s: M5nServer, worker: str = "build-02", lane: int = 1) -> int:
    """그 레인이 잡을 달라고 묻는다(204 로 끝나는 물음도 「물은 시각」을 남긴다)."""
    status, _ = s.claim(worker, lane)
    return status


def ready(s: M5nServer, worker: str = "build-02", **kw: Any) -> None:
    """등록 · 보고 · CPU 표본 · 물음 — 시운전이 생길 수 있는 자리를 만든다."""
    report(s, worker, **kw)
    put_cpu(s, worker)
    ask(s, worker)


def local_sample(s: M5nServer, monkeypatch, **over: Any) -> None:
    """분배기(`@local`)의 호스트 표본 — 판정의 `os` · 디스크가 읽는다."""
    fake = HostSample(
        name="coord",
        source="local",
        sampled_at=now_of(s),
        interval_seconds=5.0,
        os=over.pop("os", "darwin"),
        memory={"total_bytes": 24 * 1024**3, "used_bytes": 8 * 1024**3},
        disk={"free_bytes": 500 * 1024**3, "total_bytes": 900 * 1024**3, "path": "/d"},
        **over,
    )
    real = s.app._machine_sample
    monkeypatch.setattr(s.app, "_machine_sample", lambda w: fake if w is None else real(w))


def finished_job(
    s: M5nServer,
    preset: str = "trialme",
    *,
    sha: str,
    ref: str | None = None,
    mode: str = MODE_GIT_REF,
    state: str = "succeeded",
    exit_code: int | None = 0,
    step: str | None = None,
    host: str | None = COORD,
    requester: str = "alice",
    summary_code: str | None = None,
    inputs: dict[str, Any] | None = None,
    age: float = 3600.0,
    record_definition: bool = True,
) -> int:
    """분배기 컴퓨터에서 끝난 잡 하나를 DB 에 넣는다. `age` 는 끝난 지 몇 초인가."""
    p = s.cfg.preset(preset)
    inputs = inputs or {}
    finished = now_of(s) - timedelta(seconds=age)
    source = Source(
        mode=mode,
        repo="app" if mode == MODE_GIT_REF else None,
        ref=ref or sha if mode == MODE_GIT_REF else None,
        sha=sha if mode == MODE_GIT_REF else None,
        base_sha=sha,
        tree_hash=None if mode == MODE_GIT_REF else sha[:16],
    )
    job = s.store.create_job(
        preset=preset,
        inputs=inputs,
        key=duration_key(p, inputs),
        concurrency_group=None,
        source=source,
        requester=Requester(requester, f"{requester}@host"),
        timeout_seconds=p.timeout_seconds,
        join_key=None,
        now=finished - timedelta(seconds=30),
        state=QUEUED,
        pool="default",
        placement="capable",
    )
    s.store._conn().execute(
        "UPDATE jobs SET state=?, started_at=?, finished_at=?, exit_code=?, failed_step=?, "
        "host_key=?, summary_code=? WHERE id=?",
        (
            state,
            _ts(finished - timedelta(seconds=20)),
            _ts(finished),
            exit_code,
            step,
            host,
            summary_code,
            job.id,
        ),
    )
    if record_definition:
        # 진짜 끝난 잡은 워커가 정의 사건을 남긴다 — 지금 설정의 프리셋으로 같은 해시를 만든다
        config = s.app.config
        now_p = config.preset(preset)
        repo = config.repo(now_p.repo) if now_p.repo else None
        ran = ran_preset(now_p, s.store.get_job(job.id))
        s.store.record_definition(
            job.id, definition_hash(ran, repo.url if repo else None), finished
        )
    return job.id


def bases(s: M5nServer, n: int, preset: str = "trialme", **kw: Any) -> list[int]:
    """같은 프리셋 · 입력으로 sha 가 다른 끝난 잡 `n` 개 — 앞의 `n-1` 개가 「맨 끝」이 아니다."""
    return [finished_job(s, preset, sha=f"{i + 1:040x}", age=3600.0 - i, **kw) for i in range(n)]


def trial_jobs(s: M5nServer) -> list[Any]:
    return s.store._jobs(
        "SELECT * FROM jobs WHERE requester_name=? ORDER BY id", (tr.TRIAL_REQUESTER,)
    )


def key_state(s: M5nServer, worker: str = "build-02", preset: str = "trialme") -> tr.TrialState:
    """DB 의 셈 열쇠를 그대로 읽는다 — 메모리 캐시를 거치지 않는다."""
    raw = (
        s.store._conn()
        .execute("SELECT value FROM server_state WHERE key=?", (tr.state_key(worker, preset),))
        .fetchone()
    )
    state = tr.TrialState.from_json(raw["value"] if raw else None)
    assert state is not None, f"no counter for {worker}/{preset}"
    return state


def verdict_of(s: M5nServer, worker: str = "build-02", preset: str = "trialme") -> dict[str, Any]:
    return s.machines()[worker]["presets"][preset]


def run_trial(
    s: M5nServer,
    worker: str = "build-02",
    *,
    outcome: str = "succeeded",
    rc: int | None = 0,
    step: str | None = None,
) -> int:
    """시운전 하나를 만들고(고리) 그 워커가 집어 끝내고(HTTP) 센다(고리). 시운전 잡 번호."""
    put_cpu(s, worker)
    ask(s, worker)
    made = s.app.create_trials()
    assert len(made) == 1, made
    status, body = s.claim(worker)
    assert status == 200 and body["job"]["id"] == made[0], (status, body)
    assert s.finish(worker, made[0], outcome, exit_code=rc)[0] == 200
    if step is not None:
        s.store._conn().execute("UPDATE jobs SET failed_step=? WHERE id=?", (step, made[0]))
    s.app.settle_trials()
    return made[0]


def test_pk14_nine_equal_trials_are_not_enough_and_the_tenth_lets_the_worker_take_real_jobs(srv):
    """PK14 — `trial_runs` 를 적지 않은 `any-capable` 프리셋에서 같은 결과가 아홉 번, 그다음 열
    번째. 아홉 번 뒤 판정은 `trial_needed` 이고 진짜 잡의 claim 은 204, 열 번 뒤 판정은
    `eligible` 이고 진짜 잡을 집는다."""
    bases(srv, 12)
    ready(srv)
    for _ in range(9):
        run_trial(srv)
    v = verdict_of(srv)
    assert (v["state"], v["code"]) == ("unknown", "trial_needed"), v
    assert v["detail"]["equal"] == 9 and v["detail"]["need"] == 10
    real = srv.queued("trialme", git=True)
    assert srv.claim("build-02")[0] == 204
    assert srv.store.get_job(real).state == "queued"
    run_trial(srv)
    v = verdict_of(srv)
    assert (v["state"], v["code"]) == ("eligible", "ok"), v
    assert "unproven" not in v["detail"]
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == real, (status, body)


def test_pk13_a_different_server_trial_resets_the_proof_and_shows_what_differed(srv):
    """PK13(서버) — 셈이 쌓인 워커에서 다르게 끝난 시운전이 셈을 0 으로 돌리고 `rcm machines` 의
    판정에 마지막으로 달랐던 점이 나온다."""
    bases(srv, 6)
    ready(srv)
    for _ in range(3):
        run_trial(srv)
    assert key_state(srv).equal and len(key_state(srv).equal) == 3
    run_trial(srv, outcome="failed", rc=1, step="pytest")
    state = key_state(srv)
    assert state.equal == () and state.pending is None
    assert state.last is not None and state.last["result"] == "different"
    v = verdict_of(srv)
    assert v["code"] == "trial_needed" and v["detail"]["equal"] == 0
    assert v["detail"]["last"]["trial_got"]["step"] == "pytest"


def test_pk61_a_new_fingerprint_takes_the_proof_away_at_the_next_claim(srv):
    """PK61 — 열 번을 채운 다른 컴퓨터가 새 지문을 보고한다(서버는 떠 있다). 그 보고 뒤의 첫
    claim 이 204 이고 셈은 0/10 이다."""
    bases(srv, 12)
    ready(srv)
    for _ in range(10):
        run_trial(srv)
    assert verdict_of(srv)["state"] == "eligible"
    report(srv, probes={"xc": ok_probe("Xc 2")})
    real = srv.queued("trialme", git=True)
    assert srv.claim("build-02")[0] == 204
    assert srv.store.get_job(real).state == "queued"
    v = verdict_of(srv)
    assert (v["code"], v["detail"]["equal"], v["detail"]["need"]) == ("trial_needed", 0, 10)


def test_pk131_a_new_coordinator_computer_starts_every_proof_again(srv, tmp_path):
    """PK131 — 열 번을 채운 다른 컴퓨터의 셈 열쇠가 있는 DB 를 `local_host_key()` 가 다른
    서버(메인 교체 뒤의 새 메인)가 연다. 그 워커의 판정이 `trial_needed` 이고 셈은 0/10 이다.
    노는 조건이 맞으면 시운전이 새로 생긴다."""
    bases(srv, 12)
    ready(srv)
    for _ in range(10):
        run_trial(srv)
    assert verdict_of(srv)["state"] == "eligible"
    srv.app._local_host_key = "d11d11d11d11d11d"  # 새 메인의 컴퓨터
    srv.app.measure_capabilities()
    v = verdict_of(srv)
    assert (v["code"], v["detail"]["equal"]) == ("trial_needed", 0), v
    # 새 분배기 컴퓨터에는 기준이 될 끝난 잡이 없으니 그 컴퓨터에서 돈 잡을 새로 넣어 준다
    bases_on = [
        finished_job(srv, sha=f"{i + 100:040x}", host="d11d11d11d11d11d", age=500.0 - i)
        for i in range(3)
    ]
    assert bases_on
    ready(srv)
    assert len(srv.app.create_trials()) == 1
    assert key_state(srv).base_host == "d11d11d11d11d11d"


def test_pk66_a_trial_that_ends_across_a_restart_is_counted_exactly_once(srv):
    """PK66 — 시운전이 도는 중에 서버가 다시 뜨고, 그 뒤 시운전이 기준과 같게 끝난다. 셈이
    정확히 1 는다. 고리를 두 번 더 돌려도 그대로다."""
    bases(srv, 3)
    ready(srv)
    made = srv.app.create_trials()
    assert len(made) == 1
    assert key_state(srv).pending == {"trial": made[0], "base": key_state(srv).pending["base"]}
    srv.app._trial_states = None  # 다시 뜬 서버는 메모리에 아무것도 없다
    assert srv.claim("build-02")[0] == 200
    assert srv.finish("build-02", made[0], "succeeded", exit_code=0)[0] == 200
    srv.app.settle_trials()
    assert len(key_state(srv).equal) == 1
    srv.app.settle_trials()
    srv.app.settle_trials()
    state = key_state(srv)
    assert len(state.equal) == 1 and state.pending is None


def test_pk10_a_real_submission_never_joins_a_running_trial(srv):
    """PK10 — 프리셋 P · 커밋 C 의 시운전이 기다리거나 도는 동안 세션이 P 를 C 로 낸다. `joined:
    false` 이고 잡 번호가 다르다."""
    bases(srv, 3)
    ready(srv)
    (made,) = srv.app.create_trials()
    sha = srv.store.get_job(made).source.sha
    body = {
        "preset": "trialme",
        "inputs": {},
        "source": {"mode": "git_ref", "ref": sha},
        "requester_label": "alice@host",
        "join": True,
    }
    status, resp = srv.req("POST", "/jobs", token="alice", json_body=body)
    assert status == 201, resp
    assert resp["joined"] is False and int(resp["job_id"]) != made
    mine = int(resp["job_id"])
    assert srv.claim("build-02")[0] == 200  # 시운전이 도는 동안에도
    status, resp = srv.req("POST", "/jobs", token="bob", json_body=body)
    # 두 번째 세션은 첫 진짜 잡에 합류한다 — 시운전에는 어느 길로도 합류하지 않는다
    assert status == 200 and resp["joined"] is True and int(resp["job_id"]) == mine


def test_pk11_no_trial_is_made_without_a_base_a_taker_or_a_recent_enough_job(tmp_path):
    """PK11 — 노는 다른 컴퓨터가 있고 기준 컴퓨터에 성공한 잡이 있다: `accept_any = false` 인
    워커 · `tree` 로 낸 잡뿐인 프리셋 · 8일 지난 잡뿐인 프리셋. 시운전이 하나도 안 생긴다."""
    for case, want in (("no-any", 0), ("tree-jobs", 0), ("too-old", 0), ("control", 1)):
        (tmp_path / case).mkdir()
        s = M5nServer(tmp_path / case, presets=preset_toml())
        try:
            s.app._local_host_key = COORD
            s.app.measure_capabilities()
            if case == "tree-jobs":
                for i in range(4):
                    finished_job(s, sha=f"{i + 1:040x}", mode=MODE_TREE, age=3600.0 - i)
            else:
                bases(s, 4)
            if case == "too-old":
                s.store._conn().execute(
                    "UPDATE jobs SET finished_at=? WHERE preset='trialme'",
                    (_ts(now_of(s) - timedelta(days=8)),),
                )
            ready(s, accept_any=case != "no-any")
            assert len(s.app.create_trials()) == want, case
            assert len(trial_jobs(s)) == want, case
        finally:
            s.close()


def test_pk16_a_busy_stale_or_unknown_machine_or_a_waiting_job_blocks_a_trial(srv):
    """PK16 — 그 워커가 집을 수 있는 대기 잡이 있다 · CPU 가 상한을 넘었다 · 표본이 없다 ·
    표본이 낡았다(따로따로). 네 경우 모두 시운전이 안 생긴다. 넷 다 아니면 하나 생긴다."""
    bases(srv, 4)
    report(srv)
    ask(srv)
    # 표본 없음
    srv.app._worker_samples.pop("build-02", None)
    assert srv.app.create_trials() == []
    # CPU 가 상한(80)을 넘었다
    put_cpu(srv, "build-02", busy=(95.0, 96.0, 97.0))
    assert srv.app.create_trials() == []
    # 낡은 표본 — 만든 지 1분
    put_cpu(srv, "build-02")
    srv.clock.advance(60)
    report(srv)
    ask(srv)
    assert srv.app.create_trials() == []
    # 그 워커가 집을 수 있는 대기 잡(풀 `mac2` 의 잡)
    put_cpu(srv, "build-02")
    waiting = srv.queued("poolpre", git=True)
    assert srv.app.create_trials() == []
    assert srv.cancel(waiting)[0] == 200
    # 넷 다 아니면 하나
    put_cpu(srv, "build-02")
    ask(srv)
    made = srv.app.create_trials()
    assert len(made) == 1
    job = srv.store.get_job(made[0])
    assert job.requester.name == tr.TRIAL_REQUESTER
    assert job.target_worker == "build-02" and job.priority == -1 and job.sample is False


def test_a_trial_is_the_base_job_again_with_its_source_inputs_and_key(srv):
    """결정 530 — 시운전은 기준 잡의 `source`(저장소 · ref · sha · `base_sha`)와 입력 · `key` 를
    그대로 옮긴다. 합류 키가 없고 표본에 들지 않으며 표시가 기준 잡 번호를 말한다."""
    ids = bases(srv, 3)
    ready(srv)
    (made,) = srv.app.create_trials()
    job, base = srv.store.get_job(made), srv.store.get_job(ids[1])  # 맨 끝(ids[2]) 앞의 것
    assert job.source == base.source and job.key == base.key and job.inputs == base.inputs
    assert job.requester.label == f"rcm (trial of #{base.id})"
    assert (job.state, job.placement, job.pool) == ("queued", "pool", "mac2")
    assert job.fingerprint_hash == srv.app.report_of("build-02").fingerprint.hash
    row = srv.store._conn().execute("SELECT join_key FROM jobs WHERE id=?", (made,)).fetchone()
    assert row["join_key"] is None
    assert key_state(srv).pending == {"trial": made, "base": base.id}
    assert len(key_state(srv).made_at) == 1


def test_one_trial_per_computer_per_round_and_never_two_at_once(srv):
    bases(srv, 4)
    bases(srv, 4, preset="grouped")
    ready(srv)
    first = srv.app.create_trials()
    assert len(first) == 1
    assert srv.app.create_trials() == []  # 그 컴퓨터에 시운전이 아직 있다
    assert len(trial_jobs(srv)) == 1


def test_pk64_a_machine_being_removed_gets_no_trial(srv):
    """PK64 — 삭제 중인 기기가 유일하게 놀고 시운전 조건이 다 맞는다(M5z). 시운전이 안 생긴다."""
    from remote_ci_monitor.core.devices import connected_at_text

    bases(srv, 4)
    ready(srv)
    token = srv.store.token_row("build-02")
    step = srv.store.begin_device_removal(
        "build-02",
        connected_at=connected_at_text(token.created_at),
        shown=[],
        by="macmini-admin",
        now=now_of(srv),
        grace_seconds=5,
    )
    assert step.outcome not in ("gone", "changed"), step
    assert srv.store.removal_marks().get("build-02"), "the removal mark must be written"
    ask(srv)
    assert srv.app.create_trials() == []
    assert trial_jobs(srv) == []


def test_pk101_a_machine_that_fails_an_earlier_verdict_line_gets_no_trial(srv, monkeypatch):
    """PK101 — 시운전 조건 1~6 은 다 맞는데 그 워커의 판정이 `os_mismatch` · `script_missing` ·
    `disk_short` 다(따로따로). 세 경우 모두 시운전이 안 생긴다 — 시운전은 `target_worker` 잡이라
    claim 이 판정을 다시 보지 않으므로 만드는 쪽이 막는다."""
    for name in ("needslinux", "scripted", "bigdisk"):
        bases(srv, 4, preset=name)
    ready(srv, presets={"scripted": {"missing_paths": [SCRIPT]}})
    put_cpu(
        srv, "build-02", disk={"free_bytes": 10 * 1024**3, "total_bytes": 2 * 1024**4, "path": "/d"}
    )
    ask(srv)
    shown = {n: verdict_of(srv, preset=n)["code"] for n in ("needslinux", "scripted", "bigdisk")}
    assert shown == {
        "needslinux": "os_mismatch",
        "scripted": "script_missing",
        "bigdisk": "disk_short",
    }
    assert srv.app.create_trials() == []
    assert trial_jobs(srv) == []


def test_pk103_a_failed_base_without_a_step_is_never_the_base(srv):
    """PK103 — 기준 컴퓨터에 `failed` 이고 `failed_step` 이 없는 잡과 `succeeded` 잡이 있다.
    시운전의 기준은 `succeeded` 잡이다. 그 실패 잡으로는 시운전이 안 생긴다."""
    ok = finished_job(srv, sha=f"{1:040x}", age=900)
    finished_job(srv, sha=f"{2:040x}", state="failed", exit_code=1, step=None, age=600)
    finished_job(srv, sha=f"{3:040x}", age=300)  # 맨 끝
    ready(srv)
    (made,) = srv.app.create_trials()
    assert key_state(srv).pending["base"] == ok
    assert srv.store.get_job(made).source.sha == f"{1:040x}"


def test_pk103_with_only_a_stepless_failure_before_the_tip_there_is_no_base(srv):
    """PK103(뒤) — 멈춘 단계를 모르는 실패 잡 하나와 맨 끝의 잡뿐이면 시운전이 안 생긴다."""
    finished_job(srv, sha=f"{2:040x}", state="failed", exit_code=1, step=None, age=600)
    finished_job(srv, sha=f"{3:040x}", age=300)  # 맨 끝
    ready(srv)
    assert srv.app.create_trials() == []


def test_a_failed_base_with_a_step_is_compared_by_exit_code_and_step(srv):
    """결정 530 의 1 — 실패한 잡도 견준다. 성공만 견주면 아무것도 안 하는 머신이 통과한다(Q2)."""
    finished_job(srv, sha=f"{1:040x}", state="failed", exit_code=1, step="pytest", age=900)
    finished_job(srv, sha=f"{2:040x}", age=300)
    ready(srv)
    (made,) = srv.app.create_trials()
    assert srv.store.get_job(made).source.sha == f"{1:040x}"
    assert srv.claim("build-02")[0] == 200
    assert srv.finish("build-02", made, "failed", exit_code=1)[0] == 200
    srv.store._conn().execute("UPDATE jobs SET failed_step='pytest' WHERE id=?", (made,))
    srv.app.settle_trials()
    assert len(key_state(srv).equal) == 1


def test_pk111_a_name_ref_job_at_the_tip_of_its_branch_is_never_the_base(srv):
    """PK111 — 기준 컴퓨터에 같은 프리셋 · 같은 ref 의 `succeeded` 잡 둘(커밋 A 다음 B)이 있다.
    시운전의 기준은 A 다. B(그 ref 의 맨 끝)로는 시운전이 안 생긴다."""
    a = finished_job(srv, sha=f"{1:040x}", ref="feature", age=900)
    b = finished_job(srv, sha=f"{2:040x}", ref="feature", age=300)
    ready(srv)
    (made,) = srv.app.create_trials()
    assert key_state(srv).pending["base"] == a
    assert srv.cancel(made, token="admin")[0] == 200
    srv.app.settle_trials()
    # A 가 후보에서 빠져도(취소로 바꾼다) B 는 그 ref 의 맨 끝이라 후보가 아니다
    srv.store._conn().execute("UPDATE jobs SET state='cancelled' WHERE id=?", (a,))
    ask(srv)
    put_cpu(srv, "build-02")
    assert srv.app.create_trials() == []
    assert srv.store.get_job(b).state == "succeeded"


def test_pk121_a_sha_ref_base_is_found_by_its_input_and_a_different_input_does_not_hide_it(srv):
    """PK121 — 기준 컴퓨터에 sha 로 낸(`source.ref` 가 40 hex) 같은 프리셋 · 같은 입력의
    `succeeded` 잡 둘(커밋 A 다음 B, ref 도 서로 다르다). 시운전의 기준은 A 이고 시운전이 하나
    생긴다. B(그 프리셋 · 입력의 맨 끝)로는 안 생긴다. 입력이 다른 잡은 A 를 「맨 끝이
    아님」으로 만들지 않는다."""
    a = finished_job(srv, sha=f"{1:040x}", age=900)
    finished_job(srv, sha=f"{3:040x}", inputs={"mode": "x"}, age=600)  # 입력이 다르다
    ready(srv)
    assert srv.app.create_trials() == [], "A is still the tip of its own input"
    b = finished_job(srv, sha=f"{2:040x}", age=300)
    ask(srv)
    put_cpu(srv, "build-02")
    (made,) = srv.app.create_trials()
    assert key_state(srv).pending["base"] == a
    assert srv.store.get_job(made).source.sha == f"{1:040x}"
    assert b


def test_pk132_a_trial_or_a_reused_job_is_never_the_base(srv):
    """PK132 — 기준 컴퓨터에 같은 프리셋의 끝난 잡 셋: 요청자 `rcm:trial` 인 잡 · 요약 코드
    `reused_result` 인 `succeeded` 잡 · 진짜로 돈 `succeeded` 잡(셋 다 맨 끝이 아님). 시운전의
    기준은 진짜로 돈 잡이다. 앞의 둘로는 시운전이 안 생긴다. 진짜로 돈 잡이 가장 오래돼야 한다:
    그래야 앞의 둘을 거르지 않는 규칙이 더 새 잡을 고른다."""
    real = finished_job(srv, sha=f"{1:040x}", age=900)
    finished_job(srv, sha=f"{2:040x}", requester=tr.TRIAL_REQUESTER, age=800)
    finished_job(srv, sha=f"{3:040x}", summary_code="reused_result", age=700)
    finished_job(srv, sha=f"{4:040x}", age=100)  # 맨 끝
    ready(srv)
    (made,) = srv.app.create_trials()
    assert key_state(srv).pending["base"] == real
    assert srv.store.get_job(made).source.sha == f"{1:040x}"


def test_pk132_with_only_a_trial_and_a_reused_job_before_the_tip_there_is_no_base(srv):
    """PK132(뒤) — 앞의 둘(시운전 · 재사용)과 맨 끝의 잡뿐이면 시운전이 안 생긴다."""
    finished_job(srv, sha=f"{1:040x}", requester=tr.TRIAL_REQUESTER, age=900)
    finished_job(srv, sha=f"{2:040x}", summary_code="reused_result", age=800)
    finished_job(srv, sha=f"{4:040x}", age=100)  # 맨 끝
    ready(srv)
    assert srv.app.create_trials() == []


def test_pk122_a_moved_branch_is_trialled_at_the_base_commit_without_asking_git(srv, monkeypatch):
    """PK122 — 기준 잡의 ref 가 브랜치 `feature` 이고 그 브랜치가 그 뒤 다른 sha 로 움직였다.
    만든 시운전 잡의 `source`(저장소 · ref · sha)와 입력 · `key` 가 기준 잡과 같고 `git
    ls-remote` 가 한 번도 불리지 않으며, 그 sha 로 돌아 끝난다."""
    import remote_ci_monitor.gitops as gitops
    import remote_ci_monitor.server as server_mod

    def never(*a: Any, **kw: Any):
        raise AssertionError("a trial must not resolve a ref again")

    monkeypatch.setattr(server_mod, "resolve_ref", never, raising=False)
    monkeypatch.setattr(gitops, "resolve_ref", never, raising=False)
    old = finished_job(srv, sha=f"{1:040x}", ref="feature", age=900)
    finished_job(srv, sha=f"{2:040x}", ref="feature", age=300)  # 브랜치가 앞으로 움직였다
    ready(srv)
    (made,) = srv.app.create_trials()
    job, base = srv.store.get_job(made), srv.store.get_job(old)
    assert (job.source.repo, job.source.ref, job.source.sha) == (
        base.source.repo,
        "feature",
        f"{1:040x}",
    )
    assert job.source.base_sha == base.source.base_sha
    assert (job.inputs, job.key) == (base.inputs, base.key)
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["source"]["sha"] == f"{1:040x}"
    assert srv.finish("build-02", made, "succeeded", exit_code=0)[0] == 200
    srv.app.settle_trials()
    assert len(key_state(srv).equal) == 1


def test_pk122_a_branch_that_vanished_closes_the_trial_before_it_starts_and_counts_nothing(srv):
    """PK122(뒤) — 그 브랜치가 지워졌다. 시운전이 시작 전에 닫혀(`commit_missing`) 셈이
    그대로이고 `last` 에 `void` 가 있다."""
    finished_job(srv, sha=f"{1:040x}", ref="feature", age=900)
    finished_job(srv, sha=f"{2:040x}", ref="feature", age=300)
    ready(srv)
    (made,) = srv.app.create_trials()
    assert srv.claim("build-02")[0] == 200
    status, _ = srv.req(
        "POST",
        f"/worker/jobs/{made}/finish",
        token="build-02",
        json_body={
            "outcome": "failed",
            "exit_code": None,
            "summary_code": "commit_missing",
            "summary_args": {"sha": f"{1:040x}"},
        },
    )
    assert status == 200
    srv.app.settle_trials()
    state = key_state(srv)
    assert state.equal == () and state.pending is None
    assert state.last is not None and state.last["result"] == "void"
    assert state.last["why"] == "commit_missing"


# ── 시운전을 하지 않는 프리셋과 증명할 수 없을 때 ────────────────────────────────


def test_pk106_a_preset_a_person_wrote_as_any_capable_but_cannot_be_proven_is_taken_as_before(
    srv,
):
    """PK106 — **사람이 `placement = "any-capable"` 을 적은** 프리셋 셋, `trial_runs` 는 적지
    않음: `irreversible` · `tree` 만 받는 · `sample = false`(따로따로). 제 풀 밖의 다른 컴퓨터가
    도구를 다 갖고 논다. 세 경우 모두 설정 오류가 없고, 그 컴퓨터의 판정은 `eligible` · `ok` 에
    `detail.unproven` 이 까닭이며, 시운전이 0개다. 그 컴퓨터가 진짜 잡을 집는다(오늘과 같다)."""
    for name in ("irrev", "nosample"):
        bases(srv, 4, preset=name)
    ready(srv)
    for name, why in (("irrev", "irreversible"), ("treeonly", "tree_only"), ("nosample", "sample")):
        v = verdict_of(srv, preset=name)
        assert (v["state"], v["code"], v["detail"]) == ("eligible", "ok", {"unproven": why}), name
    assert srv.app.create_trials() == []
    assert trial_jobs(srv) == []
    real = srv.queued("nosample", git=True)
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == real, (status, body)


def test_pk113_a_worker_in_the_presets_own_pool_needs_no_proof(srv):
    """PK113 — `any-capable` 프리셋(`pool = "default"` 표시)과 제 풀(`default`)에 든 다른
    컴퓨터의 원격 워커. 시운전 셈은 0 이다. 그 워커의 판정은 `eligible` 이고 진짜 잡을 집는다.
    그 워커에는 시운전이 생기지 않는다."""
    bases(srv, 4, preset="defpool")
    ready(srv, "mbp", pool="default", host=HOST_C)
    v = verdict_of(srv, "mbp", "defpool")
    assert (v["state"], v["code"], v["detail"]) == ("eligible", "ok", {}), v
    srv.app.create_trials()
    assert [j for j in trial_jobs(srv) if j.target_worker == "mbp"] == []
    real = srv.queued("defpool", git=True)
    status, body = srv.claim("mbp")
    assert status == 200 and body["job"]["id"] == real, (status, body)
    # 같은 프리셋을 다른 풀의 컴퓨터는 증명해야 받는다
    ready(srv, "build-02")
    assert verdict_of(srv, "build-02", "defpool")["code"] == "trial_needed"


def test_pk113_the_coordinators_own_computer_needs_no_proof_even_as_a_remote_worker(srv):
    """증명할 것이 없는 워커 둘 중 하나 — 분배기 컴퓨터의 워커는 원격 이름이어도 같다(결정 527)."""
    bases(srv, 4)
    ready(srv, "build-02", host=COORD)
    v = verdict_of(srv)
    assert (v["state"], v["code"]) == ("eligible", "ok")
    assert srv.app.create_trials() == []


def test_the_trial_runs_zero_trust_path_is_eligible_with_no_trial(srv):
    """프리셋 `trial_runs = 0` — 증명 없이 믿는다(뒷길). 판정이 `unproven` 없는 평범한 `ok` 다."""
    bases(srv, 4, preset="trusted")
    ready(srv)
    v = verdict_of(srv, preset="trusted")
    assert (v["state"], v["code"], v["detail"]) == ("eligible", "ok", {})
    assert srv.app.create_trials() == []


def test_pk124_a_base_computer_that_cannot_run_the_preset_leaves_nothing_to_compare(
    srv, monkeypatch
):
    """PK124(앞) — 사람이 `any-capable` 을 적은 프리셋 L 은 분배기 컴퓨터에서
    `os_mismatch`(분배기는 `darwin`, L 은 `needs.os = ["linux"]`)이고 제 풀 밖의 Linux 컴퓨터는
    도구를 다 갖고 논다. 그 컴퓨터의 판정은 `eligible` · `ok` 에 `detail.unproven` = `no_base`
    이고 시운전 없이 L 의 잡을 집는다."""
    local_sample(srv, monkeypatch, os="darwin")
    report(srv, "build-02")
    put_cpu(srv, "build-02", os="linux")
    ask(srv)
    v = verdict_of(srv, preset="needslinux")
    assert (v["state"], v["code"], v["detail"]) == ("eligible", "ok", {"unproven": "no_base"}), v
    assert verdict_of(srv, "@local", "needslinux")["code"] == "os_mismatch"
    assert srv.app.create_trials() == []
    real = srv.queued("needslinux", git=True)
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == real


def test_pk124_a_base_computer_that_is_unknown_keeps_the_proof_required(srv):
    """PK124(가운데) — 분배기 컴퓨터의 판정이 `unknown`(보고 없음)이면 기준이 없다고 보지
    않는다. 모르면 증명을 기다린다."""
    srv.app.forget_report("@local")
    ready(srv)
    assert verdict_of(srv, "@local", "trialme")["state"] == "unknown"
    v = verdict_of(srv)
    assert (v["state"], v["code"]) == ("unknown", "trial_needed"), v


def test_pk124_one_unknown_worker_on_the_base_computer_is_enough_to_keep_waiting(srv):
    """PK124(끝) — 분배기 컴퓨터의 워커가 둘이고 하나는 `tool_missing`, 하나는 `unknown` 이다.
    하나라도 모르면 기준이 없다고 보지 않고 증명을 기다린다."""
    report(
        srv, "mac2-worker", pool="mac2", host=COORD, presets={"trialme": {"missing_tools": ["x"]}}
    )
    srv.app.forget_report("@local")
    ready(srv)
    assert verdict_of(srv, "@local", "trialme")["code"] == "report_missing"
    assert verdict_of(srv, "mac2-worker", "trialme")["code"] == "tool_missing"
    assert verdict_of(srv)["code"] == "trial_needed"


def test_pk124_only_unfixable_reasons_make_a_missing_base(srv, monkeypatch):
    """분배기 컴퓨터가 스스로 풀리는 까닭(`disk_short`)으로만 못 돌면 기준이 없다고 보지 않는다
    — 디스크가 비는 순간 증명 없이 받던 컴퓨터가 다시 자격을 잃어 오락가락한다."""
    fake = HostSample(
        name="coord",
        source="local",
        sampled_at=now_of(srv),
        interval_seconds=5.0,
        os="darwin",
        disk={"free_bytes": 10 * 1024**3, "total_bytes": 2 * 1024**4, "path": "/d"},
    )
    real = srv.app._machine_sample
    monkeypatch.setattr(srv.app, "_machine_sample", lambda w: fake if w is None else real(w))
    report(srv)
    # 다른 컴퓨터는 디스크가 넉넉하다 — 시운전의 줄까지 간다
    put_cpu(
        srv,
        "build-02",
        disk={"free_bytes": 2000 * 1024**3, "total_bytes": 4096 * 1024**3, "path": "/d"},
    )
    ask(srv)
    assert verdict_of(srv, "@local", "bigdisk")["code"] == "disk_short"
    v = verdict_of(srv, preset="bigdisk")
    assert v["code"] == "trial_needed", v


# ── 비키기와 고리의 조건 ──────────────────────────────────────────────────────


def test_pk68_a_trial_that_holds_a_concurrency_group_gives_way_to_a_real_job(srv):
    """PK68 — 시운전 때문에 같은 `concurrency_group`(범위 `global`)의 진짜 잡이 막혔다. 다른
    레인은 논다. 시운전이 취소되고 진짜 잡이 집힌다."""
    bases(srv, 4, preset="grouped")
    ready(srv, lanes=2)
    (made,) = srv.app.create_trials()
    assert srv.claim("build-02", 1)[0] == 200
    real = srv.queued("grouped", git=True)
    now = now_of(srv)
    local = srv.app.local_claimant(now)
    blocked = srv.store.claim(1, now, pool="default", claimant=local, now_fn=srv.app.now_fn)
    assert blocked is None, "the trial holds the group"
    assert srv.app.tick_trials() == [made]
    assert srv.store.get_job(made).state == "cancelling"
    assert srv.finish("build-02", made, "cancelled")[0] == 200
    done = srv.store.get_job(made)
    assert done.state == "cancelled" and done.cancelled_by == tr.TRIAL_REQUESTER
    taken = srv.store.claim(1, now, pool="default", claimant=local, now_fn=srv.app.now_fn)
    assert taken is not None and taken.id == real


def test_a_trial_in_a_group_nobody_else_waits_for_is_left_alone(srv):
    bases(srv, 4, preset="grouped")
    ready(srv, lanes=2)
    (made,) = srv.app.create_trials()
    assert srv.claim("build-02", 1)[0] == 200
    assert srv.app.tick_trials() == []
    assert srv.store.get_job(made).state == "running"


def test_pk69_at_most_ten_trials_a_day_per_computer_and_preset(srv):
    """PK69 — 24시간 안에 시운전 10개가 만들어졌다(모두 취소됨). 열한 번째가 안 생기고 첫 것이
    24시간을 넘기면 생긴다. 취소된 시운전의 기준은 하루 동안 다시 고르지 않으므로(검증 1라운드 8)
    기준을 열 개보다 많이 둔다."""
    bases(srv, 12)
    ready(srv)
    first = now_of(srv)
    for _ in range(tr.TRIALS_PER_DAY):
        put_cpu(srv, "build-02")
        ask(srv)
        (made,) = srv.app.create_trials()
        assert srv.cancel(made, token="admin")[0] == 200
        srv.app.settle_trials()
        srv.clock.advance(1)
    assert len(trial_jobs(srv)) == tr.TRIALS_PER_DAY
    put_cpu(srv, "build-02")
    ask(srv)
    assert srv.app.create_trials() == []
    assert len(trial_jobs(srv)) == tr.TRIALS_PER_DAY
    # 첫 것이 24시간을 막 넘기는 순간
    srv.clock.advance((first + tr.DAY - now_of(srv)).total_seconds() + 0.5)
    srv.app.measure_capabilities()
    ready(srv)
    assert len(srv.app.create_trials()) == 1


def test_pk70_a_trial_never_enters_the_medians(srv):
    """PK70 — 시운전과 진짜 잡이 같은 프리셋으로 끝난다. 중앙값의 표본 수가 진짜 잡만큼만 는다."""
    bases(srv, 3)
    ready(srv)
    (made,) = srv.app.create_trials()
    assert srv.claim("build-02")[0] == 200
    srv.clock.advance(120)
    assert srv.finish("build-02", made, "succeeded", exit_code=0)[0] == 200
    since = now_of(srv) - timedelta(days=45)
    rows = srv.store.list_sample_rows(since)
    assert len(rows) == 3, "the three real jobs are samples; the trial is not"
    assert all(r.sample for r in rows)
    med = medians_from(
        srv.store.list_samples(since), now_of(srv), QueueConfig(min_job_seconds=0, min_samples=1)
    )
    assert med["trialme"].sample_count == 3


def test_pk71_only_the_trials_claim_carries_rcm_trial(srv):
    """PK71 — 시운전의 claim 응답과 같은 프리셋의 진짜 잡의 claim 응답. 앞의 `preset.env` 에만
    `RCM_TRIAL = "1"` 이 있다."""
    bases(srv, 3)
    ready(srv)
    (made,) = srv.app.create_trials()
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == made
    assert body["preset"]["env"]["RCM_TRIAL"] == "1"
    assert srv.finish("build-02", made, "succeeded", exit_code=0)[0] == 200
    # 같은 프리셋의 진짜 잡: `trial_runs = 0` 이 아니므로 증명한 컴퓨터가 집는다 — 그 컴퓨터를
    # 증명된 것으로
    state = key_state(srv)
    done = replace(
        state,
        equal=tuple(
            {"trial": i, "base": i, "sha": f"{i:040x}"} for i in range(tr.DEFAULT_TRIAL_RUNS)
        ),
        pending=None,
    )
    srv.app.write_trial_state("build-02", "trialme", done)
    real = srv.queued("trialme", git=True)
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == real, (status, body)
    assert "RCM_TRIAL" not in body["preset"]["env"]


def test_pk9_a_finished_trial_never_calls_a_notify_hook_even_after_a_restart(srv):
    """PK9 — 시운전 잡이 끝난다. 프리셋 이름에 맞는 `[[notify]]` 훅이 있다. 훅이 시운전 때문에
    불린 횟수가 0이다. 서버를 다시 띄워도 0이다."""
    from remote_ci_monitor.core.notify import NotifyRule
    from remote_ci_monitor.notify import Notifier

    bases(srv, 3)
    ready(srv)
    (made,) = srv.app.create_trials()
    assert srv.claim("build-02")[0] == 200
    assert srv.finish("build-02", made, "failed", exit_code=1)[0] == 200
    calls: list[Any] = []

    def hook(argv, **kw):
        calls.append(kw)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    srv.cfg.notify = (NotifyRule(name="n", argv=("hook",), presets=frozenset({"trialme"})),)
    job = srv.store.get_job(made)
    assert job.state == FAILED
    first = Notifier(srv.store, srv.cfg, srv.app.bus, now_fn=srv.clock, run=hook)
    assert first.deliver(job) == 0
    # 서버를 다시 띄운다 — 새 실행기의 시작 스캔은 알림 행이 없는 끝난 잡을 모두 훑는다
    second = Notifier(srv.store, srv.cfg, srv.app.bus, now_fn=srv.clock, run=hook)
    second.scan()
    assert second.deliver(job) == 0
    assert [c for c in calls if c["env"]["RCM_JOB_ID"] == str(made)] == []
    # 진짜 잡은 같은 규칙으로 여전히 불린다
    real = finished_job(srv, sha="f" * 40, state="failed", exit_code=1, step="t", age=5)
    assert second.deliver(srv.store.get_job(real)) == 1
    assert [c["env"]["RCM_JOB_ID"] for c in calls][-1] == str(real)


def test_pk96_a_trial_never_enters_the_failure_window_of_a_real_job(srv):
    """PK96 — 같은 프리셋 · 입력의 진짜 잡 셋이 실패 이름 `t1` 을 남겼고, 그 뒤 시운전 둘이
    하나는 `t1` 으로 실패하고 하나는 성공한다. 진짜 잡을 열면 `failures` 에서 `t1` 의 「n 중
    m」이 시운전 전과 같다(창에 시운전이 0개). 시운전 잡을 열면 창의 잡 수가 1 이고 그 잡
    자신이다(진짜 잡이 0개)."""
    real = [
        finished_job(srv, sha=f"{i + 1:040x}", state="failed", exit_code=1, step="t", age=900 - i)
        for i in range(3)
    ]
    conn = srv.store._conn()
    for jid in real:
        conn.execute("INSERT INTO job_failures (job_id, name, seq) VALUES (?, 't1', 0)", (jid,))
    trials = [
        finished_job(
            srv,
            sha=f"{9:040x}",
            state=state,
            exit_code=rc,
            step=step,
            requester=tr.TRIAL_REQUESTER,
            age=100 - i,
        )
        for i, (state, rc, step) in enumerate((("failed", 1, "t"), ("succeeded", 0, None)))
    ]
    conn.execute("INSERT INTO job_failures (job_id, name, seq) VALUES (?, 't1', 0)", (trials[0],))
    opened = srv.store.get_job(real[-1])
    rows, window, unnamed = srv.store.failure_stats(
        opened.id, opened.key, opened.finished_at, window=20
    )
    assert (window, unnamed) == (3, 0), "the window of a real job holds the three real jobs only"
    assert [(r.name, r.seen) for r in rows] == [("t1", 3)]
    later = finished_job(srv, sha=f"{8:040x}", state="failed", exit_code=1, step="t", age=10)
    conn.execute("INSERT INTO job_failures (job_id, name, seq) VALUES (?, 't1', 0)", (later,))
    last = srv.store.get_job(later)
    rows, window, unnamed = srv.store.failure_stats(last.id, last.key, last.finished_at, window=20)
    assert window == 4 and [(r.name, r.seen) for r in rows] == [("t1", 4)], "two trials left out"
    shut = srv.store.get_job(trials[0])
    rows, window, unnamed = srv.store.failure_stats(shut.id, shut.key, shut.finished_at, window=20)
    assert (window, unnamed) == (1, 0)
    assert [(r.name, r.seen, r.first_seen_job_id) for r in rows] == [("t1", 1, trials[0])]


def test_pk114_a_server_without_probes_keeps_proving_once_a_day(tmp_path):
    """PK114 — `[[probes]]` 가 없는 서버에서 열 번을 채운 컴퓨터. 24시간이 지나고 노는 조건이
    맞는다. 유지 시운전이 하나 생긴다. 그것이 다르게 끝나면 셈이 0 이 되고 판정이 `trial_needed`
    다. 프로브가 있는 서버에서는 생기지 않는다."""
    from test_server_m5n import PROBES

    for probes, expect in (("", 1), (PROBES, 0)):
        (tmp_path / f"p{expect}").mkdir()
        s = M5nServer(tmp_path / f"p{expect}", presets=preset_toml(), probes=probes)
        try:
            s.app._local_host_key = COORD
            s.app.measure_capabilities()
            bases(s, 14)
            report(s, probes={} if probes == "" else None)
            put_cpu(s, "build-02")
            ask(s)
            fp = s.app.report_of("build-02").fingerprint.hash
            old = (now_of(s) - timedelta(hours=25)).isoformat()
            marks = tuple(
                {"trial": 900 + i, "base": 800 + i, "sha": f"{i:040x}"} for i in range(10)
            )
            s.app.write_trial_state(
                "build-02",
                "trialme",
                tr.TrialState(
                    HOST_B,
                    COORD,
                    fp,
                    equal=marks,
                    made_at=(old,),
                    definition=s.app.trial_definition(s.app.config.preset("trialme")),
                ),
            )
            assert verdict_of(s)["state"] == "eligible"
            made = s.app.create_trials()
            assert len(made) == expect, (probes, made)
            if expect:
                assert s.claim("build-02")[0] == 200
                assert s.finish("build-02", made[0], "failed", exit_code=1)[0] == 200
                s.app.settle_trials()
                v = verdict_of(s)
                assert (v["code"], v["detail"]["equal"]) == ("trial_needed", 0)
        finally:
            s.close()


# ── 설정 · 상태 문서 ──────────────────────────────────────────────────────────

BASE_TOML = """
[server]
data_dir = "{data}"

[[repos]]
name = "app"
url = "{url}"
{extra_repo}

{presets}
"""


def load(tmp_path, presets: str, extra_repo: str = ""):
    path = tmp_path / "server.toml"
    path.write_text(
        BASE_TOML.format(
            data=tmp_path / "data",
            url=tmp_path / "nowhere.git",
            presets=presets,
            extra_repo=extra_repo,
        ),
        encoding="utf-8",
    )
    return load_server_config(path, check_tools=False)


def preset_block(extra: str = "", name: str = "t", modes: str = '["git_ref"]') -> str:
    repo = 'repo = "app"\n' if "git_ref" in modes else ""
    return (
        f'[[presets]]\nname = "{name}"\nplacement = "any-capable"\nsource_modes = {modes}\n'
        f'{repo}argv = ["true"]\ntrial_runs = 10\n{extra}\n'
    )


@pytest.mark.parametrize(
    ("key", "block", "extra_repo"),
    [
        ("irreversible", preset_block("irreversible = true"), ""),
        ("local_only", preset_block("local_only = true"), ""),
        ("artifacts", preset_block('artifacts = ["out/*"]'), ""),
        # `keep` 은 `artifacts` 없이 못 적는다 — 둘이 함께면 앞의 `artifacts` 가 부딪친 키다
        ("artifacts", preset_block('artifacts = ["out/*"]\nkeep = true'), ""),
        ("retry", preset_block("[presets.retry]\non_exit = 75"), ""),
        ("source_modes", preset_block(modes='["tree"]'), ""),
        ("sample", preset_block("sample = false"), ""),
        (
            "checks",
            preset_block()
            + '[[presets]]\nname = "user"\nsource_modes = ["git_ref"]\nrepo = "app"\n'
            'checks = ["t"]\nargv = ["true"]\n',
            "",
        ),
        ("release", preset_block(), '[repos.release.presets]\nupload = "t"\n'),
    ],
    ids=[
        "irreversible",
        "local_only",
        "artifacts",
        "keep",
        "retry",
        "tree",
        "sample",
        "check",
        "role",
    ],
)
def test_pk67_trial_runs_on_a_preset_that_is_never_trialled_is_a_config_error(
    tmp_path, key, block, extra_repo
):
    """PK67 — `trial_runs = 10` 을 `irreversible` · `local_only` · `artifacts` · `keep` ·
    `[presets.retry]` · `git_ref` 를 받지 않는 · `sample = false` · 점검으로 쓰이는 · 역할
    프리셋에 **적는다**(따로따로). 아홉 경우 모두 설정 오류이고 글이 프리셋과 부딪친 키를
    댄다."""
    with pytest.raises(ConfigError) as err:
        load(tmp_path, block, extra_repo)
    message = str(err.value)
    assert "trial_runs" in message and key in message, message
    assert "preset 't'" in message, message


def test_pk67_a_server_without_probes_may_write_trial_runs(tmp_path):
    """`[[probes]]` 가 없는 설정에 적은 것은 오류가 아니다."""
    cfg = load(tmp_path, preset_block())
    assert not cfg.probes
    assert cfg.preset("t").trial_runs == 10


@pytest.mark.parametrize("bad", ["-1", "101", "true", '"10"', "2.5"])
def test_trial_runs_outside_zero_to_one_hundred_is_refused(tmp_path, bad):
    block = preset_block().replace("trial_runs = 10", f"trial_runs = {bad}")
    with pytest.raises(ConfigError, match="trial_runs"):
        load(tmp_path, block)


def test_trial_runs_zero_is_allowed_even_on_a_preset_that_is_never_trialled(tmp_path):
    cfg = load(
        tmp_path, preset_block("irreversible = true").replace("trial_runs = 10", "trial_runs = 0")
    )
    assert cfg.preset("t").trial_runs == 0


def test_the_status_documents_name_the_base_job_of_a_trial_only(srv):
    """`trial_of` — 큐 행 · 최근 행 · 잡 문서의 새 열쇠. 시운전이면 기준 잡 번호, 아니면 null."""
    ids = bases(srv, 3)
    ready(srv)
    (made,) = srv.app.create_trials()
    base = key_state(srv).pending["base"]
    assert base in ids
    status, doc = srv.req("GET", f"/jobs/{made}", token="alice")
    assert status == 200 and doc["trial_of"] == base
    status, doc = srv.req("GET", f"/jobs/{ids[0]}", token="alice")
    assert status == 200 and doc["trial_of"] is None
    snap = srv.status()
    rows = [r for p in snap["pools"] for r in (p["queue"] or [])]
    assert [r["trial_of"] for r in rows if r["id"] == made] == [base]
    assert srv.claim("build-02")[0] == 200
    assert srv.finish("build-02", made, "succeeded", exit_code=0)[0] == 200
    recent = [r for p in srv.status()["pools"] for r in (p["recent"] or [])]
    assert {r["id"]: r["trial_of"] for r in recent}[made] == base


def test_the_machines_document_carries_the_count_and_the_last_difference_without_a_path(srv):
    """`/api/machines` 의 그 머신 · 프리셋 판정에 `trial_needed` 의 `detail` 이 나온다 — 셈과
    마지막 으로 달랐던 점. 경로 · 이름 말고는 싣지 않는다."""
    bases(srv, 4)
    ready(srv)
    run_trial(srv)
    run_trial(srv, outcome="failed", rc=1, step="pytest")
    v = verdict_of(srv)
    assert set(v["detail"]) == {"equal", "need", "last"}
    assert v["detail"]["last"]["result"] == "different"
    assert "/" not in json.dumps(v["detail"])


def test_the_cli_says_the_count_what_differed_and_why_a_machine_is_taken_without_proof():
    """`rcm machines --machine` — `trial 4/10` 과 마지막으로 달랐던 점, 증명 없이 받는 까닭이
    코드 그대로가 아니라 말로 나온다(PK12 의 `trial 0/1` 이 읽는 글이다)."""
    from remote_ci_monitor.core.render_text import verdict_text

    assert verdict_text("trial_needed", {"equal": 4, "need": 10, "last": None}, "unknown") == (
        "trial 4/10"
    )
    last = {
        "trial": 904,
        "base": 821,
        "result": "different",
        "base_got": {"state": "succeeded", "exit": 0, "step": None},
        "trial_got": {"state": "failed", "exit": 1, "step": "pytest"},
    }
    said = verdict_text("trial_needed", {"equal": 0, "need": 10, "last": last}, "unknown")
    assert said == "trial 0/10 · last: #821 succeeded, trial #904 failed at pytest"
    assert verdict_text("trial_needed", {}, "unknown") == "trial —/—"
    assert verdict_text("trial_unavailable", {"why": "irreversible"}, "ineligible") == (
        "cannot be proven (irreversible)"
    )
    assert verdict_text("ok", {"unproven": "no_base"}, "eligible") == (
        "eligible, taken without proof (no_base)"
    )
    assert verdict_text("ok", {}, "eligible") == "eligible"
    # 굳이 말하지 않는 값을 지어내지 않는다
    assert "None" not in verdict_text("trial_needed", {"equal": None, "need": None}, "unknown")


def test_machines_detail_lists_an_unproven_machine_with_its_reason(srv):
    from remote_ci_monitor import cli

    ready(srv)
    lines = cli._machine_detail(srv.machines()["build-02"])
    text = "\n".join(lines)
    assert "taken without proof (tree_only)" in text  # `treeonly` 프리셋
    assert "trial 0/10" in text  # `trialme`


def test_a_machine_that_is_not_reported_has_no_proof_and_no_error(srv):
    """보고가 없는 워커의 판정은 오늘의 코드 그대로다 — 시운전의 줄이 새로 막지 않는다."""
    srv.generation("mbp", pool="mac2")
    assert verdict_of(srv, "mbp")["code"] == "report_missing"


# ─────────────────────────────────────────────────────────────────────────────
# 3. 검증 1라운드의 지적(review-1.md) — 한 지적에 시험 하나 이상
# ─────────────────────────────────────────────────────────────────────────────


def make_server(tmp_path, monkeypatch, *, lanes=None, admission=None, **kw: Any) -> M5nServer:
    """`HEAD`(서버 설정의 머리)의 한 줄을 바꾼 시험 서버. 분배기 컴퓨터는 `COORD` 다."""
    import test_server_m5n as m5n

    head = m5n.HEAD
    if lanes is not None:
        head = head.replace("lanes = 1", f"lanes = {lanes}")
    if admission is not None:
        head = head.replace('admission = "always"', f'admission = "{admission}"')
    monkeypatch.setattr(m5n, "HEAD", head)
    kw.setdefault("presets", preset_toml())
    kw.setdefault("tokens", None)
    s = M5nServer(tmp_path, **kw)
    s.app._local_host_key = COORD
    s.app.measure_capabilities()
    return s


def with_trial_runs(n: int) -> str:
    return preset_toml().replace('name = "trialme"', f'name = "trialme"\ntrial_runs = {n}')


def test_h1_a_coordinator_that_takes_no_any_capable_job_is_no_base(tmp_path, monkeypatch):
    """# H1 — `local_accept_any = false` 인 서버: 분배기 컴퓨터가 그 프리셋의 잡을 받지 않으니
    기준 잡이 영영 안 생긴다. 다른 컴퓨터가 증명을 기다리면 잡이 영영 선다. 기준이 없는 것이다
    — 증명 없이 받는다(`unproven: no_base`)."""
    s = make_server(tmp_path, monkeypatch, extra="local_accept_any = false")
    try:
        ready(s)
        v = verdict_of(s)
        assert (v["state"], v["code"], v["detail"]) == ("eligible", "ok", {"unproven": "no_base"})
        real = s.queued("trialme", git=True)
        status, body = s.claim("build-02")
        assert status == 200 and body["job"]["id"] == real
    finally:
        s.close()


def test_h1_a_coordinator_without_lanes_and_a_worker_that_takes_no_any_is_no_base(
    tmp_path, monkeypatch
):
    """# H1 — `lanes = 0` 이고 분배기 컴퓨터의 워커가 `accept_any = false` 다. 그 컴퓨터는 그
    프리셋의 잡을 받지 않는다."""
    s = make_server(tmp_path, monkeypatch, lanes=0)
    try:
        report(s, "mac2-worker", pool="mac2", host=COORD, accept_any=False)
        ready(s, pool="linux")
        v = verdict_of(s)
        assert (v["state"], v["code"], v["detail"]) == ("eligible", "ok", {"unproven": "no_base"})
        real = s.queued("trialme", git=True)
        status, body = s.claim("build-02")
        assert status == 200 and body["job"]["id"] == real
    finally:
        s.close()


def test_h1_a_coordinator_that_does_take_it_still_needs_the_proof(srv):
    """# H1(거울) — 분배기 컴퓨터가 받으면 기준이 있다. 증명을 기다린다."""
    ready(srv)
    assert verdict_of(srv)["code"] == "trial_needed"


def test_h2_a_trial_gives_way_when_its_own_load_keeps_the_free_lane_shut(tmp_path, monkeypatch):
    """# H2 — 레인 둘, `admission = "load"`. 레인 1 에 시운전이 돌고 그 CPU 가 상한을 넘겨 레인 2 가
    열리지 않는다. 풀 잡이 기다린다. 노는 레인이 있어도 열리지 않으면 막는 것이다 — 시운전이
    취소된다."""
    s = make_server(tmp_path, monkeypatch, admission="load")
    try:
        bases(s, 3)
        ready(s, lanes=2)
        (made,) = s.app.create_trials()
        assert s.claim("build-02", 1)[0] == 200
        s.clock.advance(45)
        s.generation("build-02", pool="mac2", lanes=2)
        put_cpu(s, "build-02", (95.0, 96.0, 97.0))
        s.queued("poolpre", git=True)
        assert s.claim("build-02", 2)[0] == 204  # 부하 때문에 열리지 않는다
        assert s.app.tick_trials() == [made]
    finally:
        s.close()


def test_h2_a_trial_stays_when_the_free_lane_is_open_even_in_cooldown(tmp_path, monkeypatch):
    """# H2(거울) — 노는 레인이 열려 있으면 비키지 않는다. 쿨다운 몇 초는 막는 것이 아니다."""
    s = make_server(tmp_path, monkeypatch, admission="load")
    try:
        bases(s, 3)
        ready(s, lanes=2)
        (made,) = s.app.create_trials()
        assert s.claim("build-02", 1)[0] == 200  # 방금 집었으니 쿨다운이다
        put_cpu(s, "build-02")
        s.queued("poolpre", git=True)
        assert s.app.tick_trials() == []
        assert s.store.get_job(made).state == "running"
    finally:
        s.close()


def test_h2_a_trial_gives_way_when_the_load_is_not_known(tmp_path, monkeypatch):
    """# H2 — 시운전의 부하인지 사람의 부하인지 모른다(표본이 없다). 모르면 비킨다."""
    s = make_server(tmp_path, monkeypatch, admission="load")
    try:
        bases(s, 3)
        ready(s, lanes=2)
        (made,) = s.app.create_trials()
        assert s.claim("build-02", 1)[0] == 200
        s.clock.advance(45)
        s.generation("build-02", pool="mac2", lanes=2)
        s.app._worker_samples.pop("build-02", None)
        s.queued("poolpre", git=True)
        assert s.app.tick_trials() == [made]
    finally:
        s.close()


def test_m3_a_trial_that_ran_on_another_computer_than_the_counter_is_void(tmp_path):
    """# M3 — 시운전은 컴퓨터 B 에서 끝났는데 같은 이름이 컴퓨터 C 로 다시 보고했다. 셈은 C 의
    것이다. B 에서 돈 시운전이 C 의 하나로 세지면 안 된다."""
    s = M5nServer(tmp_path, presets=with_trial_runs(1), probes="", tokens=None)
    try:
        s.app._local_host_key = COORD
        s.app.measure_capabilities()
        bases(s, 3)
        report(s, probes={})
        put_cpu(s, "build-02")
        ask(s)
        (made,) = s.app.create_trials()
        assert s.claim("build-02")[0] == 200
        assert s.finish("build-02", made, "succeeded", exit_code=0)[0] == 200
        report(s, host=HOST_C, probes={})
        s.app.settle_trials()
        assert key_state(s).equal == ()
        assert key_state(s).last["why"] == "host"
        assert verdict_of(s)["code"] == "trial_needed"
    finally:
        s.close()


def test_m3_a_base_that_ran_under_the_old_coordinator_is_not_counted_under_the_new(tmp_path):
    """# M3 — 시운전이 끝난 뒤 세기 전에 분배기 컴퓨터가 바뀌었다. 옛 분배기의 기준은 새 분배기의
    기준이 아니다."""
    s = M5nServer(tmp_path, presets=with_trial_runs(1), tokens=None)
    try:
        s.app._local_host_key = COORD
        s.app.measure_capabilities()
        bases(s, 3)
        ready(s)
        (made,) = s.app.create_trials()
        assert s.claim("build-02")[0] == 200
        assert s.finish("build-02", made, "succeeded", exit_code=0)[0] == 200
        s.app._local_host_key = "d11d11d11d11d11d"
        s.app.measure_capabilities()
        s.app.settle_trials()
        assert key_state(s).equal == ()
        assert key_state(s).last["why"] == "base_host"
        assert verdict_of(s)["code"] == "trial_needed"
    finally:
        s.close()


def test_m3_a_base_row_without_host_or_worker_counts_as_the_coordinator(srv):
    """# M3(거울) — 옛 행(`host_key` NULL · `worker_name` NULL)은 분배기 컴퓨터의 로컬 레인 잡이다.
    그런 기준으로 센 시운전은 센다."""
    bases(srv, 4, host=None)
    ready(srv)
    run_trial(srv)
    assert len(key_state(srv).equal) == 1


def test_m4_a_changed_preset_definition_takes_the_proof_away(srv):
    """# M4 — 열 번을 채운 뒤 프리셋의 `argv` 를 바꾸고 reload 했다. 증명은 옛 정의의 것이다 —
    판정은 `trial_needed` 이고 셈은 0 이다."""
    bases(srv, 13)
    ready(srv)
    for _ in range(10):
        run_trial(srv)
    assert verdict_of(srv)["state"] == "eligible"
    srv.write(PROBES_TEXT + preset_toml().replace("echo trial", "echo changed"))
    srv.app.reload_config()
    ready(srv)
    v = verdict_of(srv)
    assert v["code"] == "trial_needed", v
    assert v["detail"]["equal"] == 0
    real = srv.queued("trialme", git=True)
    assert srv.claim("build-02")[0] == 204
    assert srv.store.get_job(real).state == "queued"


def test_m4_a_base_that_ran_an_old_definition_is_never_the_base(srv):
    """# M4 — 정의가 바뀐 뒤 옛 정의로 돈 기준 잡은 고르지 않는다. 새 정의로 돈 잡이 생기면 그것을
    고른다."""
    old = bases(srv, 4)
    srv.write(PROBES_TEXT + preset_toml().replace("echo trial", "echo changed"))
    srv.app.reload_config()
    ready(srv)
    assert srv.app.create_trials() == []
    new = [finished_job(srv, sha=f"{i + 900:040x}", age=500.0 - i) for i in range(3)]
    put_cpu(srv, "build-02")
    ask(srv)
    (made,) = srv.app.create_trials()
    picked = key_state(srv).pending["base"]
    assert picked in new and picked not in old
    assert srv.store.get_job(made).source.sha == srv.store.get_job(picked).source.sha


def test_m4_a_base_without_a_recorded_definition_is_never_the_base(srv):
    """# M4 — 정의 사건이 없는 기준은 정의를 모른다. 모름을 같음으로 세지 않는다."""
    bases(srv, 4, record_definition=False)
    ready(srv)
    assert srv.app.create_trials() == []


def test_m5_a_failed_check_on_the_coordinator_leaves_no_base(tmp_path, monkeypatch):
    """# M5 — 분배기 컴퓨터가 그 프리셋의 점검(`checks`)에서 실패했다(`check_failed`). 그 컴퓨터는
    그 프리셋을 못 돈다. 점검을 통과한 다른 컴퓨터가 증명을 영영 기다리지 않는다."""
    presets = (
        preset_toml()
        + """
[[presets]]
name = "chk"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]

[[presets]]
name = "checked"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
checks = ["chk"]
argv = ["true"]
"""
    )
    monkeypatch.setattr(sys.modules[__name__], "NAMES", [*NAMES, "chk", "checked"])
    s = make_server(tmp_path, monkeypatch, presets=presets)
    try:
        ready(s)
        for worker, state, rc in (("@local", "failed", 1), ("build-02", "succeeded", 0)):
            fp = s.app.report_of(worker).fingerprint.hash
            job = s.store.create_job(
                preset="chk",
                inputs={},
                key="chk",
                concurrency_group=None,
                source=Source(mode=MODE_GIT_REF, repo="app", ref="HEAD", sha="a" * 40),
                requester=Requester("rcm:check", "rcm"),
                timeout_seconds=60,
                join_key=None,
                now=now_of(s),
                state=QUEUED,
                pool="default",
                placement="pool",
                target_worker=worker,
                sample=False,
                fingerprint_hash=fp,
            )
            s.store._conn().execute(
                "UPDATE jobs SET state=?, finished_at=?, exit_code=? WHERE id=?",
                (state, _ts(now_of(s)), rc, job.id),
            )
            s.store.record_machine_check(worker, "chk", fp, job.id, now_of(s), auto=True)
        assert verdict_of(s, "@local", "checked")["code"] == "check_failed"
        v = verdict_of(s, "build-02", "checked")
        assert (v["state"], v["detail"]) == ("eligible", {"unproven": "no_base"}), v
        real = s.queued("checked", git=True)
        status, body = s.claim("build-02")
        assert status == 200 and body["job"]["id"] == real
    finally:
        s.close()


def test_m6_a_worker_that_is_only_not_alive_for_a_while_keeps_the_proof_required(
    tmp_path, monkeypatch
):
    """# M6 · R3-1 — `lanes = 0` 이고 분배기 컴퓨터의 워커가 잠깐 살아 있지 않다(짧은 재시작 ·
    heartbeat 한 번 놓침). 그동안 다른 컴퓨터가 증명 없이 받으면 자격이 오락가락한다 — 증명을
    기다린다. 그 워커가 잊히는 기간(7일)을 넘겨 안 보이면 그때 기준이 없다."""
    s = make_server(tmp_path, monkeypatch, lanes=0)
    try:
        report(s, "mac2-worker", pool="mac2", host=COORD)
        ready(s, pool="linux")
        s.clock.advance(120)  # worker_timeout_seconds(60)를 넘겼다 — 한 바퀴 동안 살아 있지 않다
        ready(s, pool="linux")
        v = verdict_of(s)
        assert (v["state"], v["code"]) == ("unknown", "trial_needed"), v
        real = s.queued("trialme", git=True)
        assert s.claim("build-02")[0] == 204
        assert s.store.get_job(real).state == "queued"
        report(s, "mac2-worker", pool="mac2", host=COORD)  # 돌아왔다
        assert verdict_of(s)["code"] == "trial_needed"
        s.clock.advance(8 * 86400)  # 잊히는 기간을 넘겨 안 보였다
        ready(s, pool="linux")
        v = verdict_of(s)
        assert (v["state"], v["detail"]) == ("eligible", {"unproven": "no_base"}), v
        assert s.store.get_job(real).state == "running"  # 위 `ready` 의 물음이 집었다
    finally:
        s.close()


def test_m7_no_base_is_judged_before_an_unknown_fingerprint(tmp_path, monkeypatch):
    """# M7 — 분배기가 못 도는 프리셋(`needs.os = ["linux"]`)을 지문을 못 구한 Linux 컴퓨터가
    받는다. 지문 검사가 먼저면 프로브가 답할 때까지 선다."""
    s = make_server(tmp_path, monkeypatch)
    try:
        local_sample(s, monkeypatch, os="darwin")
        report(s, "build-02", probes={"xc": {"state": "timeout", "value": None}})
        put_cpu(s, "build-02", os="linux")
        ask(s)
        v = verdict_of(s, preset="needslinux")
        assert (v["state"], v["detail"]) == ("eligible", {"unproven": "no_base"}), v
        # 기준이 있는 프리셋은 지문을 모르면 그대로 모름이다
        assert verdict_of(s, preset="trialme")["code"] == "fingerprint_unknown"
    finally:
        s.close()


@pytest.mark.parametrize("outcome", ["different", "commit_missing"])
def test_m8_a_base_that_ended_differently_or_void_is_not_picked_again_for_a_day(srv, outcome):
    """# M8 — 시운전이 기준과 다르게 끝났거나 기준 때문에 무효로 끝난다(커밋을 못 받음). 같은 기준
    커밋을 다음에 또 고르지 않는다(하루). 24시간 뒤에는 다시 고를 수 있다."""
    bases(srv, 8)
    ready(srv)
    picked = []
    for _ in range(4):
        put_cpu(srv, "build-02")
        ask(srv)
        (made,) = srv.app.create_trials()
        picked.append(key_state(srv).pending["base"])
        assert srv.claim("build-02")[0] == 200
        body = {"outcome": "failed", "exit_code": 1 if outcome == "different" else None}
        if outcome == "commit_missing":
            body.update(summary_code="commit_missing", summary_args={"sha": "0" * 40})
        status, _ = srv.req("POST", f"/worker/jobs/{made}/finish", token="build-02", json_body=body)
        assert status == 200
        if outcome == "different":
            srv.store._conn().execute("UPDATE jobs SET failed_step='pytest' WHERE id=?", (made,))
        srv.app.settle_trials()
    assert len(set(picked)) == 4, picked
    srv.clock.advance(25 * 3600)
    report(srv)
    put_cpu(srv, "build-02")
    ask(srv)
    (made,) = srv.app.create_trials()
    assert key_state(srv).pending["base"] in picked


def test_r3_2_trials_that_gave_way_do_not_use_up_the_bases(srv):
    """# R3-2 — 진짜 잡에 비켜 취소된 시운전은 기준 탓이 아니다. 세 번 비켜도 네 번째 시운전이 같은
    기준으로 만들어진다(기준이 셋뿐이다)."""
    bases(srv, 4)
    ready(srv)
    picked = []
    for _ in range(4):
        put_cpu(srv, "build-02")
        ask(srv)
        made = srv.app.create_trials()
        assert len(made) == 1, (picked, key_state(srv).tried)
        picked.append(key_state(srv).pending["base"])
        assert srv.store.request_cancel(made[0], tr.TRIAL_REQUESTER, now_of(srv), 10) is not None
        srv.app.settle_trials()
    assert len(set(picked)) <= 3 and key_state(srv).tried == ()


def test_r3_2_only_a_different_result_or_a_void_the_base_caused_parks_the_commit():
    """# R3-2 — `tried` 에 들어가는 것은 다르게 끝난 결과와 기준 때문에 무효인 것(커밋을 못 받음)
    뿐이다. 컴퓨터 · 분배기 컴퓨터 · 정의 · 낡은 지문 · 취소 · 유실은 기준 탓이 아니다."""
    now = datetime(2026, 12, 4, 12, 0)

    def tried_after(trial: tr.Finished, base: tr.Finished) -> int:
        return len(tr.settle(pure_state(2), trial=trial, base=base, now=now).tried)

    assert tried_after(trial_done("failed", 1, failed_step="x"), base_done()) == 1  # 다름
    assert tried_after(trial_done("failed", None, summary_code="commit_missing"), base_done()) == 1
    assert tried_after(trial_done(), base_done()) == 0  # 같음
    assert tried_after(trial_done("cancelled", None), base_done()) == 0
    assert tried_after(trial_done("lost", None), base_done()) == 0
    assert tried_after(trial_done("failed", None, summary_code="tool_missing"), base_done()) == 0
    assert tried_after(trial_done(host_key="other"), base_done()) == 0
    assert tried_after(trial_done(), base_done(host_key="elsewhere")) == 0
    assert tried_after(trial_done(), base_done(definition="old")) == 0
    assert tried_after(trial_done(), base_done(env_known=False)) == 0
    assert tried_after(trial_done(fingerprint_hash="old"), base_done()) == 0


def test_r3_3_the_giving_way_check_reads_the_same_gate_as_the_claim(tmp_path, monkeypatch):
    """# R3-3 — 워커는 자기 부하 게이트 설정이 없다. 원격 레인의 게이트는 서버의 `[server]
    admission*` 로 서버가 판정한다(`admit`). 비킬지 보는 판단은 그 판정과 같은 답이어야 한다."""
    s = make_server(tmp_path, monkeypatch, admission="load")
    try:
        bases(s, 3)
        ready(s, lanes=2)
        s.app.create_trials()
        assert s.claim("build-02", 1)[0] == 200
        view = next(v for v in s.app.machine_views(now_of(s)) if v.id == "build-02")
        for busy, expect_open in (((95.0, 96.0, 97.0), False), ((10.0, 12.0, 11.0), True)):
            s.clock.advance(45)
            s.generation("build-02", pool="mac2", lanes=2)
            put_cpu(s, "build-02", busy)
            s.app._last_admit.pop("build-02", None)
            gate = s.app._decide_admission(2, "build-02", now_of(s))
            assert (gate is None) == expect_open
            assert s.app._free_lane_opens(view, now_of(s)) == expect_open
    finally:
        s.close()


def test_m9_a_trial_queued_for_a_worker_that_went_away_is_cancelled(srv):
    """# M9 — 시운전을 만든 뒤 그 워커가 사라졌다. 기다리는 시운전은 영영 안 끝나고 그 워커를
    잊는 것도 막는다. 닫는다."""
    bases(srv, 3)
    ready(srv)
    (made,) = srv.app.create_trials()
    assert srv.app.tick_trials() == []  # 워커가 살아 있는 동안은 그대로다
    srv.clock.advance(3600)
    assert srv.app.tick_trials() == [made]
    job = srv.store.get_job(made)
    assert job.state == "cancelled" and job.cancelled_by == tr.TRIAL_REQUESTER
    assert "build-02" in srv.store.forget_workers(now_of(srv))


def test_m10_no_trial_is_made_while_the_server_is_paused(srv):
    """# M10 — 정지(`rcm pause`) 중에는 만들지 않는다(결정 529 의 6). 풀면 만든다."""
    bases(srv, 3)
    ready(srv)
    srv.store.set_paused("admin", now_of(srv))
    assert srv.app.create_trials() == []
    assert trial_jobs(srv) == []
    srv.store.clear_paused()
    assert len(srv.app.create_trials()) == 1


def test_m10_a_lane_that_asked_eleven_seconds_ago_is_not_asking(srv):
    """# M10 — 노는 레인이 10초 안에 물은 때만 만든다(결정 529 의 1). 11초 전이면 안 만들고 9초
    전이면 만든다."""
    bases(srv, 3)
    ready(srv)
    srv.clock.advance(11)
    put_cpu(srv, "build-02")
    assert srv.app.create_trials() == []
    ask(srv)
    srv.clock.advance(9)
    put_cpu(srv, "build-02")
    assert len(srv.app.create_trials()) == 1


def test_l11_a_pool_scope_group_job_the_trial_does_not_block_does_not_cancel_it(
    tmp_path, monkeypatch
):
    """# L11 — `concurrency_scope = "pool"` 그룹의 대기 잡이 다른 풀의 것이다. 시운전(풀 `mac2`)이
    막는 잡이 아니므로 취소하지 않는다."""
    presets = preset_toml().replace('concurrency_scope = "global"', 'concurrency_scope = "pool"')
    s = make_server(tmp_path, monkeypatch, presets=presets)
    try:
        bases(s, 4, preset="grouped")
        ready(s, lanes=2)
        (made,) = s.app.create_trials()
        assert s.claim("build-02", 1)[0] == 200
        s.queued("grouped", git=True)
        assert s.app.tick_trials() == []
        assert s.store.get_job(made).state == "running"
    finally:
        s.close()


def test_l12_recent_tree_jobs_do_not_hide_the_git_bases(tmp_path, monkeypatch):
    """# L12 — 기준 후보의 80줄 한도는 `git_ref` 를 거른 뒤에 센다. 최근 `tree` 잡 81개가 있어도
    기준이 있다."""
    presets = preset_toml().replace(
        'name = "trialme"\nplacement = "any-capable"\nsource_modes = ["git_ref"]',
        'name = "trialme"\nplacement = "any-capable"\nsource_modes = ["git_ref", "tree"]',
    )
    s = make_server(tmp_path, monkeypatch, presets=presets)
    try:
        bases(s, 3)
        for i in range(81):
            finished_job(s, sha=f"{i + 500:040x}", mode=MODE_TREE, age=1000.0 - i)
        ready(s)
        assert len(s.app.create_trials()) == 1
    finally:
        s.close()


def test_l13_one_failing_computer_does_not_stop_the_trials_of_the_others(tmp_path, monkeypatch):
    """# L13 — 한 컴퓨터의 셈을 읽다 예외가 나도 다른 컴퓨터의 시운전은 만들어진다."""
    s = make_server(tmp_path, monkeypatch)
    try:
        bases(s, 5)
        ready(s)
        ready(s, "mac2-worker", host=HOST_C)
        real = s.app.trial_count

        def boom(worker, preset, rep):
            if worker == "build-02":
                raise ValueError("bad row")
            return real(worker, preset, rep)

        monkeypatch.setattr(s.app, "trial_count", boom)
        made = s.app.sweep_trials()
        assert [j.target_worker for j in trial_jobs(s)] == ["mac2-worker"], made
    finally:
        s.close()


def test_l14_a_trial_claimed_under_a_carried_over_fingerprint_is_void(srv):
    """# L14 — 시운전이 낡은 지문을 이어 쓴 채 집혔다(`env_stale` 사건). 어느 환경에서 돌았는지
    모르므로 기준과 같게 끝나도 세지 않는다."""
    from remote_ci_monitor.store import EVENT_ENV_STALE

    bases(srv, 4)
    ready(srv)
    (made,) = srv.app.create_trials()
    assert srv.claim("build-02")[0] == 200
    srv.store._event(srv.store._conn(), made, EVENT_ENV_STALE, {}, _ts(now_of(srv)))
    assert srv.finish("build-02", made, "succeeded", exit_code=0)[0] == 200
    srv.app.settle_trials()
    assert key_state(srv).equal == ()
    assert key_state(srv).last["why"] == "fingerprint_stale"


def test_l14_a_base_that_ran_under_a_carried_over_fingerprint_is_never_the_base(srv):
    """# L14 — 기준 잡이 낡은 지문으로 돌았다. 어느 환경의 결과인지 모르므로 기준이 아니다."""
    from remote_ci_monitor.store import EVENT_ENV_STALE

    ids = bases(srv, 3)
    for i in ids:
        srv.store._event(srv.store._conn(), i, EVENT_ENV_STALE, {}, _ts(now_of(srv)))
    ready(srv)
    assert srv.app.create_trials() == []


def test_pure_a_base_with_an_unknown_environment_or_another_definition_is_skipped():
    """# L14 · M4 — `pick_base` 는 환경을 모르는 기준과 정의가 다른 기준을 건너뛴다."""
    now = datetime(2026, 12, 4, 12, 0)
    tip = tr.BaseCandidate(
        job_id=9, sha="9" * 40, ref="main", inputs={}, state="succeeded", failed_step=None,
        requester="alice", summary_code=None, finished_at=now - timedelta(hours=1),
        definition="d",
    )  # fmt: skip

    def mkc(job_id: int, **kw: Any) -> tr.BaseCandidate:
        c = replace(
            tip,
            job_id=job_id,
            sha=f"{job_id:040x}",
            finished_at=now - timedelta(hours=2),
            later=((9, tip.sha, "main", {}),),
            **kw,
        )
        return c

    common = dict(
        used=(), now=now, ignored_requesters=(), reused_code="reused_result", definition="d"
    )
    assert tr.pick_base([mkc(1)], **common).job_id == 1
    assert tr.pick_base([mkc(1, env_known=False)], **common) is None
    assert tr.pick_base([mkc(1, definition="other")], **common) is None
    assert tr.pick_base([mkc(1, definition=None)], **common) is None
    assert tr.pick_base([mkc(1)], **{**common, "definition": None}) is None


def test_pure_a_trial_or_base_that_ran_another_definition_is_void_and_the_base_host_is_checked():
    """# M4 · M3 — 세기는 기준이 셈의 정의로 돌았는지, 알 수 있는 시운전이 그 정의로 돌았는지,
    기준이 셈의 메인 컴퓨터에서 돌았는지 본다. 모르는 기준 정의는 다르다. 컴퓨터도 워커도 없는
    옛 기준은
    메인의 것이다."""
    state = pure_state(2)
    old_base = tr.settle(state, trial=trial_done(), base=base_done(definition="old"))
    assert (old_base.last or {}).get("why") == "definition" and len(old_base.equal) == 2
    unknown_base = tr.settle(state, trial=trial_done(), base=base_done(definition=None))
    assert (unknown_base.last or {}).get("why") == "definition"
    old_trial = tr.settle(state, trial=trial_done(definition="old"), base=base_done())
    assert (old_trial.last or {}).get("why") == "definition"
    assert len(tr.settle(state, trial=trial_done(definition="d"), base=base_done()).equal) == 3
    other_host = tr.settle(state, trial=trial_done(), base=base_done(host_key="elsewhere"))
    assert (other_host.last or {}).get("why") == "base_host"
    legacy = base_done(host_key=None, worker_name=None)
    assert len(tr.settle(state, trial=trial_done(), base=legacy).equal) == 3
    remote_legacy = base_done(host_key=None, worker_name="mbp")
    assert (tr.settle(state, trial=trial_done(), base=remote_legacy).last or {}).get("why") == (
        "base_host"
    )


def test_supersede_all_never_cancels_a_running_trial(srv):
    """# 검증이 모른다고 남긴 것 — `supersede = "all"` 은 도는 옛 잡도 치운다. 도는 시운전은 치우지
    않는다: 요청자가 사람이 아니고(규칙 6) 머신을 지정한 잡이다(규칙 8). 각각 풀면 치운다."""
    from remote_ci_monitor.core.supersede import superseded_by

    bases(srv, 3)
    ready(srv)
    (made,) = srv.app.create_trials()
    assert srv.claim("build-02")[0] == 200
    trial = srv.store.get_job(made)
    assert trial.state == "running"
    person = Requester("alice-laptop", "alice@host")
    new = replace(
        trial,
        id=made + 100,
        requester=person,
        target_worker=None,
        state=QUEUED,
        source=replace(trial.source, sha="f" * 40),
    )
    assert superseded_by(new, [trial], "all") == []
    assert superseded_by(new, [replace(trial, requester=person)], "all") == []  # 규칙 8
    assert superseded_by(new, [replace(trial, target_worker=None)], "all") == []  # 규칙 6
    assert superseded_by(new, [replace(trial, requester=person, target_worker=None)], "all") == [
        made
    ]
