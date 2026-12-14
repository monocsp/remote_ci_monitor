"""M11 PR1 — 재사용의 순수 규칙 · 실행 정의 · 알림 env.

명세 `docs/m11-workplan.md` §4.1~§4.5, 시나리오는 §7.1 의 SH 행(PR1). 서버 · CLI 를 도는 시험은
`test_reuse_submit_m11.py` · `test_reuse_upload_paths_m11.py` · `test_e2e_reuse_m11.py` 에 있다.

- 판정(`reuse_verdict`)은 순수 함수다 — 시계 · 지금 지문을 주입한다(벽시계 sleep 없음).
- `manifest_tree_hash` 는 진짜 생산자(`client.make_snapshot`)가 낸 해시와 견준다(잠긴 키 집합이
  죽은 소비자를 숨기는 일을 막는다).
"""

from __future__ import annotations

import dataclasses
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from jobfactory import job as make_job
from remote_ci_monitor.client import make_snapshot
from remote_ci_monitor.config import ServerConfig, parse_preset, parse_probes
from remote_ci_monitor.core.manifest import manifest_tree_hash, validate_manifest
from remote_ci_monitor.core.model import Preset
from remote_ci_monitor.core.notify import notify_env
from remote_ci_monitor.core.reuse import (
    REUSE_IGNORED_REQUESTERS,
    REUSE_MAX_AGE_HOURS,
    Candidate,
    definition_hash,
    reuse_exclusion,
    reuse_verdict,
)
from remote_ci_monitor.core.status import recent_json
from test_notify_rules import ENV_KEYS

NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)


# ── manifest_tree_hash ────────────────────────────────────────────────────────


def _tree(
    tmp_path: Path,
    name: str,
    *,
    body: str = "alpha\n",
    exe: bool = True,
    file_name: str = "a.txt",
    link_to: str = "a.txt",
) -> Path:
    """실행 파일 하나 · 보통 파일 하나 · 심볼릭 링크 하나. 바꿀 것 하나만 인자로 뺀다."""
    root = tmp_path / name
    root.mkdir()
    (root / file_name).write_text(body)
    run = root / "run.sh"
    run.write_text("#!/bin/sh\necho hi\n")
    run.chmod(0o755 if exe else 0o644)
    (root / "other.txt").write_text("other\n")
    os.symlink(link_to, root / "link")
    return root


def _server_hash(snap: Any) -> str:
    manifest = validate_manifest(snap.manifest(), max_bytes=10**7)
    return manifest_tree_hash(manifest)


def test_sh3_the_server_side_hash_is_the_client_hash_and_any_change_moves_it(tmp_path):
    base = make_snapshot(_tree(tmp_path, "base"))
    assert _server_hash(base) == base.tree_hash
    variants = {
        "one byte": _tree(tmp_path, "v1", body="alphb\n"),
        "exec bit": _tree(tmp_path, "v2", exe=False),
        "file name": _tree(tmp_path, "v3", file_name="b.txt", link_to="b.txt"),
        "link target": _tree(tmp_path, "v4", link_to="other.txt"),
    }
    for what, root in variants.items():
        snap = make_snapshot(root)
        assert snap.tree_hash != base.tree_hash, what
        assert _server_hash(snap) == snap.tree_hash, what  # 자기 클라이언트 값과는 같다
        assert _server_hash(snap) != base.tree_hash, what


# ── reuse_verdict ─────────────────────────────────────────────────────────────


def cand(**kw: Any) -> Candidate:
    base: dict[str, Any] = {
        "state": "succeeded",
        "finished_at": NOW - timedelta(seconds=60),
        "source_verified": True,
        "irreversible": False,
        "definition": "d1",
        "fingerprint_hash": "fp1",
        "worker": "build-01",
    }
    base.update(kw)
    return Candidate(**base)


def verdict(
    c: Candidate | None,
    *,
    max_age_hours: float = 168,
    fp: Any = "fp1",
    definition: str = "d1",
    now: datetime = NOW,
):
    lookup = fp if callable(fp) else (lambda _worker: fp)
    return reuse_verdict(
        c, definition=definition, now=now, max_age_hours=max_age_hours, fingerprint_of=lookup
    )


def test_the_eight_rows_in_the_order_of_the_table():
    assert verdict(None).code == "no_pass"
    assert verdict(cand(state="failed")).code == "last_verdict_not_passed"
    assert verdict(cand(source_verified=False)).code == "source_unverified"
    assert verdict(cand(irreversible=True)).code == "candidate_irreversible"
    assert verdict(cand(definition="other")).code == "definition_changed"
    assert verdict(cand(definition=None)).code == "definition_changed"
    assert verdict(cand(finished_at=NOW - timedelta(hours=169))).code == "too_old"
    assert verdict(cand(fingerprint_hash=None)).code == "environment_changed"
    assert verdict(cand(), fp=None).code == "environment_changed"
    assert verdict(cand(), fp="fp2").code == "environment_changed"
    ok = verdict(cand())
    assert ok.reuse is True
    # 위에서부터 먼저 맞는 줄이 답이다 — 실패한 잡이 정의도 바뀌었으면 앞의 줄이 말한다
    both = verdict(cand(state="failed", definition="other"))
    assert both.code == "last_verdict_not_passed" and both.reuse is False


def test_sh13_the_age_limit_runs_on_the_server_clock_of_the_finish():
    """3599초 전은 REUSE, 3601초 전은 RUN `too_old`. 워커 시계는 이 함수에 들어오지 않는다."""
    fresh = verdict(cand(finished_at=NOW - timedelta(seconds=3599)), max_age_hours=1)
    stale = verdict(cand(finished_at=NOW - timedelta(seconds=3601)), max_age_hours=1)
    assert fresh.reuse is True
    assert (stale.reuse, stale.code) == (False, "too_old")
    assert REUSE_MAX_AGE_HOURS == 168


@pytest.mark.parametrize("state", ["failed", "timed_out", "exhausted"])
def test_sh60_a_failing_newest_verdict_is_never_a_pass(state):
    got = verdict(cand(state=state))
    assert (got.reuse, got.code) == (False, "last_verdict_not_passed")


def test_sh61_unverified_source_and_frozen_irreversible_mark_block_the_candidate():
    assert verdict(cand(source_verified=False)).code == "source_unverified"
    assert verdict(cand(irreversible=True)).code == "candidate_irreversible"
    # NULL(claim 전 · 옛 잡)은 설정 표로 되짚지 않고 돌린다(`IS NOT 0`)
    assert verdict(cand(irreversible=None)).code == "candidate_irreversible"


def test_a_candidate_that_ran_under_a_carried_probe_value_is_never_reused():
    """N1(기원 쪽) — 이어 쓴 프로브 값으로 집은 통과는 환경을 모른다."""
    got = verdict(cand(environment_known=False))
    assert (got.reuse, got.code) == (False, "environment_changed")


def test_a_report_dated_in_the_future_is_stale_beyond_a_small_margin():
    """서버 시계가 뒤로 가 나이가 음수인 보고는 신선해 보인다 — 작은 여유를 넘으면 낡은 것."""
    from types import SimpleNamespace

    from remote_ci_monitor.core.capability import report_staleness

    def stale(shift: float):
        report = SimpleNamespace(generation="g", measured_at=NOW + timedelta(seconds=shift))
        return report_staleness(report, generation="g", now=NOW, max_age_seconds=1800)  # type: ignore[arg-type]

    assert stale(0) is None and stale(10) is None  # 시계 어긋남 정도는 여유
    assert stale(3600)["reason"] == "clock"  # type: ignore[index]


def test_the_ignored_requesters_are_the_check_job_and_the_trial_job():
    assert REUSE_IGNORED_REQUESTERS == ("rcm:check", "rcm:trial")


# ── definition_hash ───────────────────────────────────────────────────────────

BASE_PRESET = Preset(
    name="gate",
    argv=("sh", "-c", "echo gate"),
    env={"A": "1"},
    env_passthrough=("TOKEN",),
    requires=("git",),
    timeout_seconds=600,
)


def test_ran_preset_is_the_preset_with_what_the_job_froze_at_submission():
    """HIGH #2 — 정의는 실제로 돈 것이다: 시간 제한은 제출 때 얼린 값, git_ref 의 저장소는 그 잡이
    체크아웃한 저장소(`source.repo`)다. tree 잡의 `source.repo` 는 표시용 글이라 쓰지 않는다."""
    from remote_ci_monitor.core.model import Source
    from remote_ci_monitor.core.reuse import ran_preset

    preset = dataclasses.replace(BASE_PRESET, repo="app")
    tree = make_job(1, timeout_seconds=77)
    assert ran_preset(preset, tree).timeout_seconds == 77
    assert ran_preset(preset, tree).repo == "app"
    assert (
        ran_preset(preset, dataclasses.replace(tree, timeout_seconds=None)).timeout_seconds == 600
    )
    git = dataclasses.replace(
        tree, source=Source(mode="git_ref", repo="old-app", ref="main", sha="a" * 40)
    )
    assert ran_preset(preset, git).repo == "old-app"


def test_sh33_the_definition_hash_sees_what_runs_and_nothing_else():
    base = definition_hash(BASE_PRESET, "git@example.com:org/app.git")
    assert len(base) == 64
    same = [
        dataclasses.replace(BASE_PRESET, description="a different text"),
        dataclasses.replace(BASE_PRESET, expected_seconds=99),
        dataclasses.replace(BASE_PRESET, concurrency_group="cpu"),
        dataclasses.replace(BASE_PRESET, reuse=True),
    ]
    for p in same:
        assert definition_hash(p, "git@example.com:org/app.git") == base, p
    other = [
        dataclasses.replace(BASE_PRESET, argv=("sh", "-c", "echo other")),
        dataclasses.replace(BASE_PRESET, env={"A": "2"}),
        dataclasses.replace(BASE_PRESET, env_passthrough=("TOKEN", "MORE")),
        dataclasses.replace(BASE_PRESET, requires=("git", "node")),
        dataclasses.replace(BASE_PRESET, timeout_seconds=601),
        dataclasses.replace(BASE_PRESET, repo="app"),
    ]
    hashes = {definition_hash(p, "git@example.com:org/app.git") for p in other}
    hashes.add(definition_hash(BASE_PRESET, "git@example.com:org/other.git"))
    assert len(hashes) == 7 and base not in hashes


# ── 알림 env ──────────────────────────────────────────────────────────────────


def _reused_row() -> dict[str, Any]:
    j = make_job(
        412,
        state="succeeded",
        finished_min=1,
        exit_code=0,
        summary="passed in job #409, not run again",
        summary_code="reused_result",
        summary_args={
            "job_id": 409,
            "requester": "alice@laptop",
            "ran_on": "build-01",
            "finished_at": "2026-12-03T10:00:00Z",
        },
    )
    return recent_json(j)


def _plain_row() -> dict[str, Any]:
    j = make_job(413, state="succeeded", started_min=3, finished_min=1, exit_code=0)
    return recent_json(j)


def test_sh83_a_reused_job_and_a_plain_job_notify_with_the_same_keys():
    reused = notify_env(_reused_row(), "rule")
    plain = notify_env(_plain_row(), "rule")
    assert set(reused) == set(plain) == ENV_KEYS
    assert reused["RCM_REUSED_FROM"] == "409"
    assert plain["RCM_REUSED_FROM"] == ""
    assert reused["RCM_STATE"] == "succeeded" and reused["RCM_EXIT_CODE"] == "0"
    assert reused["RCM_MACHINE"] == ""  # 돌지 않았다
    assert reused["RCM_SUMMARY"] == "passed in job #409, not run again"


# ── reuse_exclusion ───────────────────────────────────────────────────────────


def _cfg(*presets: dict[str, Any], probes: bool = True, **server: Any) -> ServerConfig:
    cfg = ServerConfig()
    cfg.presets = tuple(parse_preset(p) for p in presets)
    if probes:
        cfg.probes = parse_probes([{"name": "tool", "argv": ["true"]}])
    for k, v in server.items():
        setattr(cfg.server, k, v)
    return cfg


def sh(name: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "argv": ["sh", "-c", "true"], **extra}


def excl(cfg: ServerConfig, name: str, mode: str = "tree") -> str | None:
    preset = cfg.preset(name)
    assert preset is not None
    return reuse_exclusion(preset, cfg, mode)


def test_the_plain_tree_preset_is_the_only_one_that_reuses_by_default():
    cfg = _cfg(
        sh("gate"),
        sh("off", reuse=False),
        sh("irrev", irreversible=True),
        sh("local", local_only=True),
        sh("keeps", artifacts=["out/*"], keep=True, artifacts_on="failure"),
        sh("arts", artifacts=["out/*"]),
        sh("chk", source_modes=["git_ref"], repo="app"),
        sh("scenario", checks=["chk"]),
        sh("deploy", source_modes=["git_ref"], repo="app", concurrency_group="deploy"),
        sh("deploy-on", source_modes=["git_ref"], repo="app", reuse=True),
        sh("qa", concurrency_group="devices"),
        sh("qa-global", concurrency_group="devices", concurrency_scope="global"),
        sh("qa-host", concurrency_group="cpu", concurrency_scope="host"),
        sh("qa-on", concurrency_group="devices", reuse=True),
    )
    assert excl(cfg, "gate") is None
    assert excl(cfg, "off") == "reuse_false"
    assert excl(cfg, "irrev") == "irreversible"
    assert excl(cfg, "local") == "local_only"
    assert excl(cfg, "keeps") == "keep"
    assert excl(cfg, "arts") == "artifacts_always"
    assert excl(cfg, "chk", "git_ref") == "check_preset_target"
    assert excl(cfg, "deploy", "git_ref") == "git_ref_unmarked"
    assert excl(cfg, "deploy-on", "git_ref") is None
    assert excl(cfg, "qa") == "shared_group"
    assert excl(cfg, "qa-global") == "shared_group"
    assert excl(cfg, "qa-host") is None
    assert excl(cfg, "qa-on") is None


def test_server_wide_words_win_over_reuse_true():
    pre = sh("gate", reuse=True)
    assert excl(_cfg(pre, probes=False), "gate") == "probes_empty"
    assert excl(_cfg(pre, retention_days_success=0), "gate") == "success_logs_off"
    assert excl(_cfg(pre, join_duplicates=False), "gate") == "join_duplicates_off"
    assert excl(_cfg(sh("gate")), "gate") is None


def test_the_same_preset_is_judged_per_submission_mode():
    cfg = _cfg(sh("both", source_modes=["tree", "git_ref"], repo="app"))
    assert excl(cfg, "both", "tree") is None
    assert excl(cfg, "both", "git_ref") == "git_ref_unmarked"


def test_a_preset_reuse_key_must_be_a_bool():
    from remote_ci_monitor.config import ConfigError

    with pytest.raises(ConfigError, match="reuse"):
        parse_preset(sh("p", reuse="yes"))


# ── 실행 정의를 기록하는 두 자리(§4.2) ────────────────────────────────────────


def test_sh31_the_local_lane_records_the_definition_of_the_preset_it_really_runs(tmp_path):
    """claim 한 뒤 `execute` 가 프리셋을 읽기 전에 reload 가 `argv` 를 바꾼다 — 사건의 해시는 실제로
    띄운 프리셋의 것이다(claim 때 표를 되짚지 않는다)."""
    from remote_ci_monitor.core.model import QUEUED, Requester, Source
    from remote_ci_monitor.store import Store
    from remote_ci_monitor.worker import Worker

    cfg = ServerConfig()
    cfg.server.data_dir = str(tmp_path / "data")
    original = parse_preset(sh("p"))
    changed = dataclasses.replace(original, argv=("sh", "-c", "echo reloaded"))
    cfg.presets = (original,)
    store = Store(cfg.data_dir / "rcm.sqlite3")
    try:
        job = store.create_job(
            preset="p",
            inputs={},
            key="p",
            concurrency_group=None,
            source=Source(mode="tree", tree_hash="9f" * 32, bytes=0),
            requester=Requester(name="alice-laptop", label="alice@laptop"),
            timeout_seconds=60,
            join_key="jk",
            now=NOW,
            state=QUEUED,
        )
        claimed = store.claim(1, NOW)
        assert claimed is not None and claimed.id == job.id
        cfg.presets = (changed,)  # claim 과 execute 사이의 reload
        Worker(1, store, cfg, now_fn=lambda: NOW, environ={}).execute(claimed)
        got = store.definition_of(job.id)
        # 잡은 제출 때 얼린 시간 제한(60초)으로 돈다 — 그 값이 정의에 든다(프리셋의 1200초가 아니다)
        ran = dataclasses.replace(changed, timeout_seconds=60)
        assert got == definition_hash(ran, None)
        assert got != definition_hash(original, None)
        assert got != definition_hash(changed, None)
    finally:
        store.close()


def test_sh32_two_claim_answers_around_a_reload_leave_a_conflict_that_never_reuses(tmp_path):
    """같은 원격 잡의 claim 응답이 두 번 만들어지고 그 사이 reload 가 `argv` 를 바꾼다 — 정의 읽기는
    None(충돌)이고 판정은 RUN `definition_changed` 다."""
    from test_worker_api import WORKER_PRESETS, WorkerServer

    srv = WorkerServer(tmp_path)
    try:
        jid = srv.queued_job()
        job = srv.store.get_job(jid)
        srv.app._claim_payload(job)
        assert srv.store.definition_of(jid) is not None  # 첫 응답은 정의를 남긴다
        changed = [dict(p) for p in WORKER_PRESETS]
        changed[0] = {**changed[0], "argv": ["sh", "-c", "echo reloaded"]}
        srv.cfg.presets = tuple(parse_preset(p) for p in changed)
        srv.app._claim_payload(job)
        assert srv.store.definition_of(jid) is None  # 충돌
        got = verdict(cand(definition=srv.store.definition_of(jid)))
        assert (got.reuse, got.code) == (False, "definition_changed")
    finally:
        srv.close()
