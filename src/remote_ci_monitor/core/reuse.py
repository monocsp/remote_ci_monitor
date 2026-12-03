"""통과한 일의 재사용 — 순수 규칙(M11 PR1, `docs/m11-workplan.md` §4.1 · §4.2 · §4.5). I/O 가 없다.

재사용은 「같은 프리셋 · 같은 입력 · 서버가 직접 확인한 같은 소스」로 이미 통과한 잡이 있고, 실행
정의와 환경이 같고 유효 기간 안일 때만 그 결과로 답한다. 판정할 수 없으면 돌린다(fail-closed).

- `definition_hash` — 프로세스에 실제로 넘긴 프리셋에서 계산하는 실행 정의의 해시.
- `reuse_verdict` — 후보 한 줄을 여덟 줄 표로 판정한다. 시계 · 지금 지문은 부르는 쪽이 준다.
- `reuse_exclusion` — rcm 이 조용히 재사용에서 빼는 프리셋 · 서버(설정 오류가 아니다).
- `reused_from` — 재사용 잡 문서의 키(`summary_args` 에서 읽는다 — 열을 더하지 않는다).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from remote_ci_monitor.core.capability import LOCAL_WORKER
from remote_ci_monitor.core.model import (
    EXHAUSTED,
    FAILED,
    MODE_GIT_REF,
    SUCCEEDED,
    TIMED_OUT,
    Job,
    Preset,
)

#: 재사용 유효 기간의 상한(시간). 실제 값은 min(168, retention_days_success × 24) — `max_age_hours`
REUSE_MAX_AGE_HOURS = 168
#: 후보 · 「가장 새 판정」에서 빼는 요청자(약속 G②) — 점검 잡과 M7 의 시운전 잡
REUSE_IGNORED_REQUESTERS: tuple[str, ...] = ("rcm:check", "rcm:trial")
#: 재사용 잡의 요약 코드
REUSED_CODE = "reused_result"
#: 판정이 나는 잡 상태 — 취소 · 유실 · 만료는 아무것도 증명하지 않는다(M5n 결정 107)
VERDICT_STATES: tuple[str, ...] = (SUCCEEDED, FAILED, TIMED_OUT, EXHAUSTED)
#: `reused_from` 이 싣는 키 — 원본에서 복사해 요약 인자에 둔다(원본 행이 지워져도 남는다)
REUSED_KEYS: tuple[str, ...] = ("job_id", "requester", "ran_on", "finished_at")

CODE_REUSE = "reuse"


@dataclass(frozen=True)
class Candidate:
    """재사용 후보 — 같은 키로 판정이 난 가장 새 잡 한 줄."""

    state: str
    finished_at: datetime | None
    source_verified: bool
    irreversible: bool | None
    #: 그 잡의 정의 해시. 사건이 없거나 충돌이면 None
    definition: str | None
    fingerprint_hash: str | None
    #: 그 잡이 돈 머신. 로컬 레인 잡은 `@local`
    worker: str = LOCAL_WORKER
    #: 그 잡을 집을 때 머신의 지문이 시간 초과로 앞 값을 이어 쓴 것(`stale`)이 아니었다. 이어 쓴
    #: 값으로 집은 통과는 어느 환경에서 돌았는지 모른다
    environment_known: bool = True


@dataclass(frozen=True)
class Verdict:
    reuse: bool
    code: str


def definition_hash(preset: Preset, repo_url: str | None) -> str:
    """실행 정의의 해시(결정 635). 설명 · 예상 시간 · 그룹 · 우선순위 · 풀 같은 값은 넣지 않는다."""
    doc = {
        "argv": list(preset.argv),
        "env": dict(preset.env),
        "env_passthrough": list(preset.env_passthrough),
        "requires": list(preset.requires),
        "timeout_seconds": preset.timeout_seconds,
        "repo": preset.repo or None,
        "repo_url": repo_url,
    }
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def ran_preset(preset: Preset, job: Job) -> Preset:
    """그 잡이 **실제로 돈** 프리셋 — 정의 사건이 이것의 해시다(결정 635).

    잡이 제출 때 얼려 나르는 값이 프리셋과 갈라지는 곳 둘을 맞춘다. 시간 제한은 잡의
    `timeout_seconds` 로 돈다(대기 중 reload 가 프리셋의 값을 바꿔도). git_ref 잡은 제출 때 정한
    저장소(`source.repo`)를 체크아웃한다. tree 잡의 `source.repo` 는 클라이언트가 보낸 표시용
    글이라 쓰지 않는다. 나머지(argv · env · env_passthrough · requires)는 둘 다 실행 직전의
    프리셋에서 읽으므로 같다."""
    changes: dict[str, Any] = {}
    if job.timeout_seconds:
        changes["timeout_seconds"] = job.timeout_seconds
    if job.source.mode == MODE_GIT_REF and job.source.repo:
        changes["repo"] = job.source.repo
    return replace(preset, **changes) if changes else preset


def max_age_hours(retention_days_success: int) -> float:
    """유효 기간(시간) — 7일과 성공 잡 보존 기간 가운데 짧은 쪽."""
    return float(min(REUSE_MAX_AGE_HOURS, int(retention_days_success) * 24))


def reuse_verdict(
    candidate: Candidate | None,
    *,
    definition: str,
    now: datetime,
    max_age_hours: float,
    fingerprint_of: Callable[[str], str | None],
) -> Verdict:
    """위에서부터 먼저 맞는 줄이 답이다(§4.1). `fingerprint_of(머신)` 은 그 머신의 지금 지문이다.
    모르면 None 이고 그때는 돌린다."""
    c = candidate
    if c is None:
        return Verdict(False, "no_pass")
    if c.state != SUCCEEDED:
        return Verdict(False, "last_verdict_not_passed")
    if not c.source_verified:
        return Verdict(False, "source_unverified")
    if c.irreversible is not False:  # 1 이거나 NULL — 모르면 돌린다(`IS NOT 0`)
        return Verdict(False, "candidate_irreversible")
    if c.definition is None or c.definition != definition:
        return Verdict(False, "definition_changed")
    if c.finished_at is None or c.finished_at < now - timedelta(hours=max_age_hours):
        return Verdict(False, "too_old")
    if c.fingerprint_hash is None or not c.environment_known:
        return Verdict(False, "environment_changed")
    current = fingerprint_of(c.worker)
    if current is None or current != c.fingerprint_hash:
        return Verdict(False, "environment_changed")
    return Verdict(True, CODE_REUSE)


def _release_preset_names(config: Any) -> set[str]:
    names: set[str] = set()
    for repo in getattr(config, "repos", ()):
        profile = getattr(repo, "release", None)
        if profile is not None:
            names.update(n for n in profile.presets.values() if n)
    return names


def reuse_exclusion(preset: Preset, config: Any, mode: str) -> str | None:
    """이 제출을 재사용에서 빼는 낱말, 아니면 None(§4.5 의 표 — 위에서부터 먼저 맞는 줄).

    `mode` 는 그 제출의 소스 모드다 — 같은 프리셋이 tree 로는 재사용되고 git_ref 로는 아닐 수 있다.
    """
    server = config.server
    if preset.reuse is False:
        return "reuse_false"
    if preset.irreversible:
        return "irreversible"
    if preset.local_only:
        return "local_only"
    if preset.keep:
        return "keep"
    if preset.artifacts and preset.artifacts_on != "failure":
        return "artifacts_always"
    if any(preset.name in other.checks for other in config.presets):
        return "check_preset_target"
    if preset.name in _release_preset_names(config):
        return "release_preset"
    if not config.probes:
        return "probes_empty"
    if server.retention_days_success <= 0:
        return "success_logs_off"
    if not server.join_duplicates:
        return "join_duplicates_off"
    if mode == MODE_GIT_REF and preset.reuse is not True:
        return "git_ref_unmarked"
    if preset.concurrency_group and preset.concurrency_scope != "host" and preset.reuse is not True:
        return "shared_group"
    return None


def reused_from(job: Job) -> dict[str, Any] | None:
    """재사용 잡이면 원본을 가리키는 `{job_id, requester, ran_on, finished_at}`, 아니면 None."""
    if job.summary_code != REUSED_CODE:
        return None
    args = job.summary_args or {}
    return {key: args.get(key) for key in REUSED_KEYS}
