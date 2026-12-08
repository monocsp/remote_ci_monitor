"""스키마 v1 — json.dumps 가능 · null + *_error · pools 한 개 · position/log_tail 규칙 · 키 집합."""

import json

from jobfactory import CFG, GATE, MEDIANS, NOW, PRESETS, QA, ago, default_workers, job
from remote_ci_monitor import SCHEMA_VERSION
from remote_ci_monitor.core.model import (
    FAILED,
    QUEUED,
    RUNNING,
    HostSample,
    Paused,
    Pool,
    ServerInfo,
    StatusModel,
    Transition,
    WorkerInfo,
)
from remote_ci_monitor.core.queue import compute_queue
from remote_ci_monitor.core.status import iso, parse_iso, status_json

ROW_KEYS = {
    "id",
    "position",
    "priority",
    "pool",
    "preset",
    "key",
    "inputs",
    "concurrency_group",
    "requester",
    "joiners",
    "link",  # 호출자가 붙인 링크(v22) — 추가 키라 schema_version 은 그대로
    # M5n — 배치 · 대기 표시 풀 · 판정(키 추가만)
    "placement",
    "display_pool",
    "target_worker",
    "concurrency_scope",
    "host_key",
    "placement_detail",
    # M5t-a 결정 248 f — 시작한 잡이 돈 머신(원격 `worker`, 로컬은 이 머신 이름, 모르면 null)
    "ran_on",
    "superseded_by",  # M5o — 새 잡에 밀려 취소 중이면 그 잡(키 추가만)
    "trial_of",  # M7 PR3 — 시운전 잡이면 기준 잡 번호, 아니면 null(키 추가만)
    "state",
    "reason",
    "lane",
    "ahead_job_id",
    "blocked_by",
    "cancel",
    "source",
    "created_at",
    "queued_at",
    "started_at",
    "estimate",
    "progress",
    "log_tail",
    "url",
    # M5p — 제출 때 얼린 keep 과 보관 상태 `{state, url, reason_code}` | null(키 추가만)
    "keep",
    "shelf",
    # M5s — 마지막 「사람이 할 일」 표식 `{code, note, at}` | null(키 추가만)
    "action",
    # M5s — 예약에서 온 잡의 시각과 시작 마감. 즉시 실행이면 null(키 추가만)
    "not_before",
    "start_deadline",
    # M5s — 반복 사슬(결정 211 · 228). 사슬이 없으면 chain_id 가 null(키 추가만)
    "chain_id",
    "attempt",
    "retry_of",
    "retried_as",
    "max_attempts",
    # M7 §4.5 — 큐 계산이 놓은 레인 `{worker, lane}`(놓지 못했으면 null)과 어디로 보낼지의 판단
    # (`any-capable` 행만, 아니면 null). 키 추가만 — schema_version 은 1 그대로
    "expected_lane",
    "routing_choice",
}
ESTIMATE_KEYS = {
    "confidence",
    "expected_seconds",
    "source",
    "sample_count",
    "elapsed_seconds",
    "waited_seconds",
    "remaining_seconds",
    "wait_seconds",
    "overdue",
    "stuck",
    "finish_at",
    "shared",  # M5f — 같은 풀의 다른 잡과 머신을 나눠 쓰는 중인가
    # 멈춤 판정이 단계 실측으로 바뀌면서 더한 셋. **키 추가만 — 스키마 v1 그대로다.**
    # 키를 더하는 것과 `reason` 열거값을 더하는 것은 공짜다(CHANGELOG 머리말·CONTRIBUTING).
    # `estimate.stuck` 의 **뜻**은 그대로이고 바뀐 것은 그 판단의 **근거**다.
    "quiet",
    "stuck_code",
    "step_expected_seconds",
}
RECENT_KEYS = {
    "pool",
    "id",
    "preset",
    "key",
    "inputs",
    "requester",
    "joiners",
    "link",  # 호출자가 붙인 링크(v22) — 추가 키라 schema_version 은 그대로
    # M5n — 배치 · 돈 곳(키 추가만)
    "placement",
    "display_pool",
    "target_worker",
    "host_key",
    "worker",
    # M5t-a 결정 248 f — 돈 머신의 이름. `worker` 의 null(로컬) 관례는 그대로(키 추가만)
    "ran_on",
    "superseded_by",  # M5o — 새 잡에 밀려 취소됐으면 그 잡(키 추가만)
    "trial_of",  # M7 PR3 — 시운전 잡이면 기준 잡 번호, 아니면 null(키 추가만)
    "state",
    "exit_code",
    "job_seconds",
    "waited_seconds",
    "created_at",
    "started_at",
    "finished_at",
    "summary",
    # M5d-0(결정 37): 서버가 만든 요약이면 코드와 원시 인자가 함께 온다.
    # 키 추가만 — 스키마 v1 그대로.
    "summary_code",
    "summary_args",
    "failed_step",
    "last_step",  # M5h — 「끝났을 때 어디였나」
    "cancelled_by",
    "timeout_seconds",
    "source",
    "transitions",
    "url",
    # M5p — 제출 때 얼린 keep 과 보관 상태 `{state, url, reason_code}` | null(키 추가만)
    "keep",
    "shelf",
    # M5s — 마지막 「사람이 할 일」 표식 `{code, note, at}` | null(키 추가만)
    "action",
    # M5s — 예약에서 온 잡의 시각과 시작 마감. 즉시 실행이면 null(키 추가만)
    "not_before",
    "start_deadline",
    # M5s — 반복 사슬(결정 211 · 228). 사슬이 없으면 chain_id 가 null(키 추가만)
    "chain_id",
    "attempt",
    "retry_of",
    "retried_as",
    "max_attempts",
    # M5t-b — 서버가 그 잡의 로그를 빠짐없이 받았나(참 · 거짓 · 모름 null, 키 추가만)
    "log_complete",
    # M11 — 다시 돌리지 않고 통과한 잡의 결과로 답한 잡이면 그 원본 `{job_id, …}`, 아니면 null
    "reused_from",
    # M7 §4.5 — 끝난 행은 놓을 레인이 없다(null). 어디로 보냈을지의 기록은 있으면 싣는다
    "expected_lane",
    "routing_choice",
}
POOL_KEYS = {
    "name",
    "lanes",
    "queue",
    "queue_error",
    "recent",
    "recent_count",
    "recent_error",
    "medians",
    "medians_error",
    "hosts",
    "hosts_error",
    # M5d-0(결정 37): 실패의 종류를 코드로도 말한다. 원문은 위의 `*_error` 에 남는다.
    "queue_error_code",
    "recent_error_code",
    "medians_error_code",
    "hosts_error_code",
    # M5s — 예약 잡(시각순, 큐 표와 따로)과 그 조회 실패(관례대로 `*_error` · `*_error_code`)
    "scheduled",
    "scheduled_error",
    "scheduled_error_code",
    # M5z — 그 풀로 갈 수 있는 프리셋 수. 못 셌으면 null(키 추가만)
    "presets_count",
}


def model(
    *,
    queue=None,
    queue_error=None,
    recent=(),
    recent_error=None,
    hosts=(),
    hosts_error=None,
    medians=MEDIANS,
    medians_error=None,
    paused=None,
    workers=None,
):
    wk = workers or default_workers([412])
    server = ServerInfo(
        version="0.1.0",
        uptime_seconds=8123,
        lanes=len(wk),
        paused=paused,
        last_error=None,
        workers=tuple(wk),
    )
    pool = Pool(
        name="default",
        lanes=len(wk),
        queue=None if queue is None else tuple(queue),
        queue_error=queue_error,
        recent=None if recent is None else tuple(recent),
        recent_error=recent_error,
        recent_count=8,
        medians=medians,
        medians_error=medians_error,
        hosts=None if hosts is None else tuple(hosts),
        hosts_error=hosts_error,
    )
    return StatusModel(
        generated_at=NOW,
        display_timezone=None,
        server=server,
        presets=(GATE, QA),
        pools=(pool,),
        base_url="http://macmini:8787",
    )


def sample_rows():
    jobs = [job(412, state=RUNNING, created_min=2, started_min=1), job(413, created_min=1)]
    return compute_queue(
        jobs,
        workers=default_workers([412]),
        paused=False,
        medians=MEDIANS,
        presets=PRESETS,
        cfg=CFG,
        now=NOW,
    )


def test_status_is_json_serializable_with_expected_shape():
    failed = job(
        411,
        "gate:fast",
        FAILED,
        created_min=9,
        started_min=8,
        finished_min=6,
        exit_code=1,
        summary="2 tests failed",
        failed_step="test",
        timeout_seconds=1200,
        transitions=(Transition("queued", ago(minutes=9)), Transition("failed", ago(minutes=6))),
    )
    host = HostSample(
        name="macmini",
        source="local",
        sampled_at=ago(seconds=4),
        interval_seconds=5,
        os="darwin",
        cores=10,
        load=(3.48, 3.1, 2.9),
        cpu={"user": 17.0, "sys": 4.0, "idle": 79.0, "busy": 21.0},
        memory={"total_bytes": 24 * 10**9, "used_bytes": 14 * 10**9, "compressed_bytes": None},
        gpu={
            "util_pct": 13,
            "mem_used_bytes": 594411520,
            "mem_total_bytes": None,
            "source": "ioreg",
        },
    )
    doc = status_json(
        model(queue=sample_rows(), recent=[failed], hosts=[host]), log_tails={412: ["[test] 3/9"]}
    )
    text = json.dumps(doc)  # 실패하면 여기서 터진다
    back = json.loads(text)
    assert back["schema_version"] == SCHEMA_VERSION
    assert back["generated_at"] == "2026-09-04T00:52:12Z"
    assert set(back) == {
        "schema_version",
        "generated_at",
        "display_timezone",
        "server",
        "presets",
        "pools",
        "irreversible_holds",  # M5t-b §4.8 — 열린 그룹 홀드(없으면 []) · 키 추가만
        "handover",  # M9 §4.3 13 — 교체 요약(없으면 null) · 키 추가만
        "coordinators_seen",  # M9 PR6 §4.8 1 — 같은 망의 다른 메인(안 찾았으면 null) · 키 추가만
    }
    assert back["irreversible_holds"] == []
    assert set(back["server"]) == {
        "version",
        "uptime_seconds",
        "lanes",
        "snapshot_cache",
        "notify_failures",
        "paused",
        "last_error",
        "last_error_code",  # M5d-0(결정 37) — 키 추가만
        "sse_connections",
        "workers",
        "generation",  # M5n — 능력 보고의 세대와 머신 요약(키 추가만)
        "machines",
    }
    assert set(back["server"]["workers"][0]) == {
        "lane",
        "state",
        "job_id",
        "error",
        "since",
        "worker",  # M5b-2 추가 키
        "display_name",
        "pool",  # M5b-4
        "hold_code",  # M5f — 부하 게이트가 막고 있으면 왜 · 얼마나 · 얼마부터
        "hold_detail",
        "held_since",
        "host_key",  # M5n — 이 레인이 도는 물리 컴퓨터
    }
    assert len(back["pools"]) == 1
    pool = back["pools"][0]
    assert set(pool) == POOL_KEYS
    rows = pool["queue"]
    assert [set(r) for r in rows] == [ROW_KEYS, ROW_KEYS]
    assert set(rows[0]["estimate"]) == ESTIMATE_KEYS
    assert set(pool["recent"][0]) == RECENT_KEYS
    assert set(back["presets"][0]) == {
        "name",
        "description",
        "source_modes",
        "repo",
        "priority",
        "pool",
        "pools",
        "concurrency_group",
        "expected_seconds",
        "timeout_seconds",
        "inputs",
        "placement",  # M5n — 설정 문자열(`pool` · `any-capable`) · 키 추가만
        "checks",
        "concurrency_scope",
        "sample",
        # M5p — 글롭이 있나(`--keep` 을 걸 수 있나)와 늘 보관하나(키 추가만)
        "has_artifacts",
        "keep",
        # M5s — `[presets.retry]` 또는 null(키 추가만)
        "retry",
    }
    assert pool["medians"]["gate:full"] == {"seconds": 400, "wait_seconds": 80, "sample_count": 7}
    h = pool["hosts"][0]
    assert h["age_seconds"] == 4 and h["stale"] is False and h["memory"]["compressed_bytes"] is None


def test_position_is_null_for_running_and_log_tail_only_when_given():
    doc = status_json(model(queue=sample_rows()), log_tails={412: ["line"]})
    rows = doc["pools"][0]["queue"]
    assert (
        rows[0]["state"] == "running"
        and rows[0]["position"] is None
        and rows[0]["log_tail"] == ["line"]
    )
    assert rows[1]["state"] == "queued" and rows[1]["position"] == 1 and rows[1]["log_tail"] is None
    assert rows[1]["progress"] is None  # 0/0 금지
    assert rows[0]["progress"] is None or rows[0]["progress"]["timing"] == "as_received"
    assert rows[0]["url"] == "http://macmini:8787/#/jobs/412"


def test_failed_sections_are_null_plus_error_not_empty():
    doc = status_json(
        model(
            queue=None,
            queue_error="database locked",
            recent=None,
            recent_error="db",
            hosts=None,
            hosts_error="sampler crashed",
            medians=None,
            medians_error="db",
        )
    )
    pool = doc["pools"][0]
    assert pool["queue"] is None and pool["queue_error"] == "database locked"
    assert pool["recent"] is None and pool["recent_error"] == "db"
    assert pool["hosts"] is None and pool["hosts_error"] == "sampler crashed"
    assert pool["medians"] is None and pool["medians_error"] == "db"
    ok = status_json(model(queue=[], recent=[], hosts=[], medians={}))["pools"][0]
    assert ok["queue"] == [] and ok["recent"] == [] and ok["hosts"] == [] and ok["medians"] == {}
    assert ok["queue_error"] is None


def test_paused_and_worker_down_are_visible_in_server():
    wk = [WorkerInfo(lane=1, state="down", error="ENOSPC", since=ago(minutes=1))]
    doc = status_json(
        model(queue=[], paused=Paused(by="macmini-admin", at=ago(minutes=2)), workers=wk)
    )
    assert doc["server"]["paused"] == {
        "by": "macmini-admin",
        "at": iso(ago(minutes=2)),
        "reason": None,  # M9 §4.3 8 — 사람이 건 정지는 reason 이 null 이다
    }
    assert doc["server"]["workers"][0]["state"] == "down"
    assert doc["server"]["workers"][0]["error"] == "ENOSPC"


def test_iso_roundtrip_and_naive_is_utc():
    from datetime import datetime

    assert iso(datetime(2026, 9, 4, 0, 52, 12, 999)) == "2026-09-04T00:52:12Z"
    assert parse_iso("2026-09-04T00:52:12Z") == NOW
    assert iso(None) is None and parse_iso(None) is None


def test_queued_job_without_started_has_null_numbers():
    doc = status_json(
        model(
            queue=compute_queue(
                [job(5, state=QUEUED, created_min=1)],
                workers=default_workers([]),
                paused=True,
                medians={},
                presets=PRESETS,
                cfg=CFG,
                now=NOW,
            )
        )
    )
    est = doc["pools"][0]["queue"][0]["estimate"]
    assert (
        est["elapsed_seconds"] is None and est["wait_seconds"] is None and est["finish_at"] is None
    )
    assert est["source"] == "preset" and est["expected_seconds"] == 480


def test_quiet_does_not_lower_the_eta_confidence():
    """조용한 잡의 ETA 신뢰도 배지는 오늘 그대로다 — `confidence(overdue=)` 에 `quiet` 를 안 섞는다.

    「출력이 조용하다」는 **예상 시간이 덜 맞는다**는 말이 아니다. 섞으면 조용해질 때마다
    배지가 `overdue` 로 바뀐다.
    """
    from dataclasses import replace

    from remote_ci_monitor.core.status import queue_row_json

    row = sample_rows()[0]  # running · measured · sample_count 7
    loud = queue_row_json(row)["estimate"]
    assert loud["quiet"] is False and loud["confidence"] == "high"
    quiet = replace(row, estimate=replace(row.estimate, quiet=True))
    out = queue_row_json(quiet)["estimate"]
    assert out["quiet"] is True and out["confidence"] == "high"


#: 예약 행(M5s `pools[].scheduled[]` · 예약 잡의 `GET /jobs/<id>`). 순번 · ETA 는 없다(지어내지
#: 않는다). `reason` · `action` 은 반복 사슬의 표식이다(결정 233 — 서버가 채운다, 키 추가만)
SCHEDULED_KEYS = {
    "id",
    "pool",
    "preset",
    "key",
    "inputs",
    "priority",
    "concurrency_group",
    "requester",
    "joiners",
    "link",
    "state",
    "source",
    "created_at",
    "not_before",
    "start_deadline",
    "started_at",
    "finished_at",
    "url",
    "placement",
    "display_pool",
    "target_worker",
    "keep",
    "shelf",
    "chain_id",
    "attempt",
    "retry_of",
    "retried_as",
    "max_attempts",
    "reason",
    "action",
    "ran_on",  # M5t-a 결정 248 f — 예약 잡은 시작 전이라 늘 null
}


def test_a_scheduled_row_has_exactly_the_locked_keys():
    from remote_ci_monitor.core.model import SCHEDULED
    from remote_ci_monitor.core.status import scheduled_json

    doc = scheduled_json(job(7, state=SCHEDULED, created_min=1))
    assert set(doc) == SCHEDULED_KEYS
    assert doc["reason"] is None and doc["action"] is None  # 순수 층은 표식을 모른다
    json.dumps(doc)
