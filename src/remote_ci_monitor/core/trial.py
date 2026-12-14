"""시운전(M7 PR3) — 다른 컴퓨터가 정말 같은 결과를 내는지 증명하는 순수 규칙(명세 §4.3).

시운전은 분배기 컴퓨터에서 이미 끝난 잡을 같은 커밋으로 다른 컴퓨터에서 한 번 더 돌려 결과를
견주는 잡이다. 이 모듈에는 시계 · DB · 소켓이 없다: 셈의 모양, 같다는 것의 뜻, 끝난 시운전을
세는 규칙, 시운전을 하지 않는 프리셋의 이유만 있다. 잡을 만들고 취소하는 쪽은 `trials.py` 다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from remote_ci_monitor.core.model import (
    FAILED,
    MODE_GIT_REF,
    SUCCEEDED,
    Preset,
)
from remote_ci_monitor.core.outcome import PREFLIGHT_CODES

#: 시운전 잡의 요청자(토큰이 아니다 — 이 이름의 토큰은 없다). 점검의 `rcm:check` 와 같은 꼴이다.
#: 재사용의 후보 · 대상에서 빠지는 이름과 같다(`core/reuse.REUSE_IGNORED_REQUESTERS`)
TRIAL_REQUESTER = "rcm:trial"
#: 프리셋 `trial_runs` 를 적지 않았을 때 필요한 같은 결과의 횟수(결정 527 · 528)
DEFAULT_TRIAL_RUNS = 10
MAX_TRIAL_RUNS = 100
#: 24시간 안에 한 (컴퓨터, 프리셋)에 만들 수 있는 시운전(결정 529)
TRIALS_PER_DAY = 10
#: `[[probes]]` 가 없는 서버의 유지 시운전 — 증명을 마친 뒤 하루 한 번(결정 528)
UPKEEP_TRIALS_PER_DAY = 1
DAY = timedelta(days=1)
#: 기준 잡의 나이 상한
BASE_MAX_AGE = timedelta(days=7)
#: 레인이 「지금 묻는 중」인 시간(초) — 시운전은 묻는 레인에만 만든다(§4.4 조건 8)
ASKED_WITHIN_SECONDS = 10.0
#: 시운전 잡의 환경 변수 — 스크립트가 밖으로 무엇을 올리지 않게 보는 표식(결정 530)
TRIAL_ENV = "RCM_TRIAL"

CODE_TRIAL_NEEDED = "trial_needed"
CODE_TRIAL_UNAVAILABLE = "trial_unavailable"
#: 기준 컴퓨터가 그 프리셋을 설정상 돌지 못해 견줄 것이 없다(`detail.unproven` · `detail.why`)
WHY_NO_BASE = "no_base"

STATE_PREFIX = "trial:"
STATE_VERSION = 1

_LABEL_RE = re.compile(r"^rcm \(trial of #(\d+)\)$")


def trial_label(base_id: int) -> str:
    """시운전 잡의 요청자 표시 — `rcm (trial of #812)`."""
    return f"rcm (trial of #{int(base_id)})"


def trial_of(requester_name: str | None, requester_label: str | None) -> int | None:
    """시운전 잡이면 기준 잡 번호, 아니면 None. 번호는 표시(`trial_label`)에서 읽는다."""
    if requester_name != TRIAL_REQUESTER:
        return None
    m = _LABEL_RE.match(requester_label or "")
    return int(m.group(1)) if m else None


def state_key(worker: str, preset: str) -> str:
    """`server_state` 의 셈 열쇠 — `trial:<워커>:<프리셋>`. 이름에는 `:` 가 없다."""
    return f"{STATE_PREFIX}{worker}:{preset}"


def split_key(key: str) -> tuple[str, str] | None:
    if not key.startswith(STATE_PREFIX):
        return None
    worker, sep, preset = key[len(STATE_PREFIX) :].partition(":")
    return (worker, preset) if sep and worker and preset else None


def trial_runs_needed(preset: Preset) -> int:
    """이 프리셋이 필요로 하는 같은 결과의 횟수. 0 은 증명 없이 믿는다."""
    return DEFAULT_TRIAL_RUNS if preset.trial_runs is None else int(preset.trial_runs)


#: 시운전을 하지 않는 프리셋의 이유 — 앞의 것 하나가 답이다(결정 528)
UNTRIALABLE_WORDS: tuple[str, ...] = (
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

#: 같은 낱말이 설정 오류에서 부딪친 키로 읽히는 이름
UNTRIALABLE_KEYS: dict[str, str] = {
    "tree_only": "source_modes",
    "irreversible": "irreversible",
    "local_only": "local_only",
    "artifacts": "artifacts",
    "keep": "keep",
    "retry": "[presets.retry]",
    "sample": "sample",
    "check_target": "checks",
    "release_role": "[repos.<name>.release.presets]",
}


def untrialable(
    preset: Preset, *, check_targets: Collection[str], role_names: Collection[str]
) -> str | None:
    """시운전을 하지 않는 이유(`UNTRIALABLE_WORDS` 의 하나), 하면 None.

    `check_targets` 는 다른 프리셋의 `checks` 에 쓰인 이름이고 `role_names` 는 저장소 릴리스
    프로파일의 역할에 적힌 이름이다. 점검에 쓰이는 프리셋은 `sample` 이 설정에서 거짓으로
    정해지므로(점검 잡은 표본에 들지 않는다) 그 경우는 `sample` 이 아니라 `check_target` 으로
    말한다."""
    if MODE_GIT_REF not in preset.source_modes:
        return "tree_only"
    if preset.irreversible:
        return "irreversible"
    if preset.local_only:
        return "local_only"
    if preset.artifacts:
        return "artifacts"
    if preset.keep:
        return "keep"
    if preset.retry is not None:
        return "retry"
    is_target = preset.name in check_targets
    if preset.sample is False and not is_target:
        return "sample"
    if is_target:
        return "check_target"
    if preset.name in role_names:
        return "release_role"
    return None


# ── 같다는 것 ─────────────────────────────────────────────────────────────────


def outcome_json(state: str | None, exit_code: int | None, step: str | None) -> dict[str, Any]:
    return {"state": state, "exit": exit_code, "step": step}


def same_outcome(base: Mapping[str, Any], trial: Mapping[str, Any]) -> bool:
    """끝 상태와 종료 코드가 같고, 실패면 멈춘 단계도 같다(결정 531). 로그 글 · 걸린 시간 ·
    실패한 시험 이름의 목록은 견주지 않는다. 실패한 기준에는 단계가 늘 있으므로(`pick_base`)
    시운전의 단계가 없으면 다르다 — 모름을 같음으로 세지 않는다."""
    if base.get("state") != trial.get("state") or base.get("exit") != trial.get("exit"):
        return False
    if base.get("state") == FAILED:
        step = base.get("step")
        return step is not None and step == trial.get("step")
    return True


@dataclass(frozen=True)
class Finished:
    """셈에 필요한 끝난 잡의 칸 — 순수 계층이 `Job` 을 모르게 서버가 이 모양으로 옮겨 준다."""

    job_id: int
    state: str
    exit_code: int | None = None
    failed_step: str | None = None
    summary_code: str | None = None
    fingerprint_hash: str | None = None
    sha: str | None = None
    #: 그 잡이 돈 컴퓨터(`jobs.host_key`) · 돈 원격 워커(로컬 레인이면 None)
    host_key: str | None = None
    worker_name: str | None = None
    #: 집을 때 지문이 이어 쓴 값(`env_stale`)이 아니었다
    env_known: bool = True
    #: 그 잡이 돌 때의 프리셋 정의 해시(M11 사건). 모르면 None
    definition: str | None = None

    def outcome(self) -> dict[str, Any]:
        return outcome_json(self.state, self.exit_code, self.failed_step)


# ── 셈 ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TrialState:
    """`server_state` 의 열쇠 `trial:<워커>:<프리셋>` 하나의 값(명세 §4.3 「어디에 세나」)."""

    host_key: str
    base_host: str
    fingerprint: str
    equal: tuple[dict[str, Any], ...] = ()
    pending: dict[str, Any] | None = None
    made_at: tuple[str, ...] = ()
    last: dict[str, Any] | None = None
    #: 프리셋의 실행 정의 해시(M11 `definition_hash`)
    definition: str = ""
    #: 하루 안에 시운전이 다르게 끝났거나 무효였던 기준 커밋 — `{"sha", "at"}`
    tried: tuple[dict[str, Any], ...] = ()

    @classmethod
    def fresh(
        cls, host_key: str, base_host: str, fingerprint: str, definition: str = ""
    ) -> TrialState:
        return cls(
            host_key=host_key,
            base_host=base_host,
            fingerprint=fingerprint,
            definition=definition,
        )

    def current(
        self,
        host_key: str | None,
        base_host: str | None,
        fingerprint: str | None,
        definition: str | None = None,
    ) -> bool:
        """지금의 컴퓨터 · 분배기 컴퓨터 · 지문 · 프리셋 정의로 센 값인가(결정 532). 하나라도
        다르면 0 이다. 정의는 M11 의 `definition_hash` 다 — 프리셋의 명령 · 환경 · 시간 제한이
        바뀌면 옛 증명은 다른 일의 증명이다."""
        if host_key is None or fingerprint is None or base_host is None or not definition:
            return False  # 모르는 것은 같다고 보지 않는다
        return (
            self.host_key == host_key
            and self.base_host == base_host
            and self.fingerprint == fingerprint
            and self.definition == definition
        )

    def to_json(self) -> str:
        return json.dumps(
            {
                "v": STATE_VERSION,
                "host_key": self.host_key,
                "base_host": self.base_host,
                "fingerprint": self.fingerprint,
                "equal": list(self.equal),
                "pending": self.pending,
                "made_at": list(self.made_at),
                "last": self.last,
                "definition": self.definition,
                "tried": list(self.tried),
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    @classmethod
    def from_json(cls, text: str | None) -> TrialState | None:
        """읽을 수 없는 값은 None — 셈이 없는 것과 같다(0 번)."""
        try:
            raw = json.loads(text or "")
        except ValueError:
            return None
        if not isinstance(raw, dict) or raw.get("v") != STATE_VERSION:
            return None
        host, base, fp = raw.get("host_key"), raw.get("base_host"), raw.get("fingerprint")
        if not all(isinstance(x, str) and x for x in (host, base, fp)):
            return None
        equal = raw.get("equal")
        made = raw.get("made_at")
        pending, last = raw.get("pending"), raw.get("last")
        definition, tried = raw.get("definition"), raw.get("tried")
        return cls(
            host_key=host,  # type: ignore[arg-type]
            base_host=base,  # type: ignore[arg-type]
            fingerprint=fp,  # type: ignore[arg-type]
            equal=tuple(e for e in equal if isinstance(e, dict)) if isinstance(equal, list) else (),
            pending=pending if isinstance(pending, dict) else None,
            made_at=tuple(m for m in made if isinstance(m, str)) if isinstance(made, list) else (),
            last=last if isinstance(last, dict) else None,
            definition=definition if isinstance(definition, str) else "",
            tried=tuple(t for t in tried if isinstance(t, dict)) if isinstance(tried, list) else (),
        )


def count(
    state: TrialState | None,
    *,
    host_key: str | None,
    base_host: str | None,
    fingerprint: str | None,
    definition: str | None = None,
) -> int:
    """지금 지문 · 지금 분배기 컴퓨터로 연속해 같았던 횟수. 열쇠가 없거나 오래되었으면 0."""
    if state is None or not state.current(host_key, base_host, fingerprint, definition):
        return 0
    return len(state.equal)


def recent_made(made_at: Collection[str], now: datetime) -> tuple[str, ...]:
    """24시간 안에 만든 시각만."""
    kept: list[str] = []
    for text in made_at:
        try:
            at = datetime.fromisoformat(text)
        except ValueError:
            continue
        if now - at < DAY:
            kept.append(text)
    return tuple(kept)


#: 무효인 시운전 가운데 기준 커밋 탓인 것 — 커밋을 못 받았다. 컴퓨터 · 정의 · 지문 때문이거나
#: 비켜 취소된 것은 기준 탓이 아니라서 그 기준을 하루 동안 쓰지 못하게 하지 않는다
BASE_VOID_WHYS = frozenset({"commit_missing"})


def recent_tried(tried: Collection[Mapping[str, Any]], now: datetime) -> tuple[dict[str, Any], ...]:
    """24시간 안에 시운전이 다르게 끝났거나 무효였던 기준 커밋(`{"sha", "at"}`)만."""
    kept: list[dict[str, Any]] = []
    for item in tried:
        try:
            at = datetime.fromisoformat(str(item.get("at")))
        except ValueError:
            continue
        if now - at < DAY and isinstance(item.get("sha"), str):
            kept.append(dict(item))
    return tuple(kept)


def void_result(trial: Finished, base: Finished | None, why: str) -> dict[str, Any]:
    return {
        "trial": trial.job_id,
        "base": base.job_id if base is not None else None,
        "result": "void",
        "why": why,
    }


def base_ran_on(base: Finished, base_host: str) -> bool:
    """기준 잡이 그 분배기 컴퓨터에서 돌았나. 옛 행(`host_key` 가 NULL 이고 원격 워커 이름도
    없다)은 로컬 레인이 돌린 잡이라 분배기 컴퓨터의 것이다."""
    if base.host_key is None:
        return base.worker_name is None
    return base.host_key == base_host


def settle(
    state: TrialState,
    *,
    trial: Finished,
    base: Finished | None,
    now: datetime | None = None,
) -> TrialState:
    """끝난 시운전 하나를 센다 — `pending` 을 비우고 셈을 고친 새 값(명세 §4.3 의 표).

    다르게 끝났거나 기준 때문에 무효인(`BASE_VOID_WHYS`) 시운전이면 그 기준 커밋을 하루 동안
    `tried` 에 적는다. 같은 기준이 다시 뽑혀 하루 열 번을 한 기준에 쓰지 않게 한다(검증 1라운드
    8). 컴퓨터 · 정의 · 지문 때문에 무효이거나 비켜 취소된 것은 적지 않는다(검증 2라운드 2).
    `now` 를 안 주면 적지 않는다."""
    new = _settle(state, trial=trial, base=base)
    if now is None:
        return new
    tried = recent_tried(state.tried, now)
    last = new.last or {}
    base_fault = last.get("result") == "different" or (
        last.get("result") == "void" and last.get("why") in BASE_VOID_WHYS
    )
    counted = len(new.equal) > len(state.equal)
    if base is not None and base.sha and not counted and base_fault:
        tried = (*tried, {"sha": base.sha, "at": now.isoformat()})
    return replace(new, tried=tried)


def _settle(state: TrialState, *, trial: Finished, base: Finished | None) -> TrialState:
    """끝난 시운전 하나를 센다 — `pending` 을 비우고 셈을 고친 새 값(명세 §4.3 의 표).

    `state` 는 이미 지금의 컴퓨터 · 지문으로 맞춘 것이다(`trials` 가 맞춘다). 세지 않는 경우는
    `equal` 이 그대로이고 `last` 에 `void` 와 이유가 남는다."""
    cleared = replace(state, pending=None)
    if base is None:
        return replace(cleared, last=void_result(trial, None, "base_unreadable"))
    if trial.state not in (SUCCEEDED, FAILED) or (
        trial.state == FAILED and trial.summary_code in PREFLIGHT_CODES
    ):
        return replace(cleared, last=void_result(trial, base, trial.summary_code or trial.state))
    # 시운전은 그 셈의 컴퓨터에서, 기준은 그 셈의 분배기 컴퓨터에서 돌았을 때만 센다. 끝난 뒤 세기
    # 전에 이름이 다른 컴퓨터로 다시 보고하거나 분배기 컴퓨터가 바뀌어도 옛 시운전이 새 셈의
    # 하나로 세어지지 않는다(결정 532)
    if trial.host_key != state.host_key:
        return replace(cleared, last=void_result(trial, base, "host"))
    if not base_ran_on(base, state.base_host):
        return replace(cleared, last=void_result(trial, base, "base_host"))
    # 집을 때 지문을 이어 쓴 값이면 어느 환경에서 돌았는지 모른다(M11 도 그런 잡을 원본으로 안 쓴다)
    # 기준은 셈의 정의로 돌았어야 한다. 시운전은 정의를 알 때만 견준다(워커가 사건을 남긴다)
    if base.definition != state.definition or (
        trial.definition is not None and trial.definition != state.definition
    ):
        return replace(cleared, last=void_result(trial, base, "definition"))
    if not trial.env_known or not base.env_known:
        return replace(cleared, last=void_result(trial, base, "fingerprint_stale"))
    if not trial.fingerprint_hash or trial.fingerprint_hash != state.fingerprint:
        return replace(cleared, last=void_result(trial, base, "fingerprint"))
    if same_outcome(base.outcome(), trial.outcome()):
        mark = {"trial": trial.job_id, "base": base.job_id, "sha": base.sha}
        return replace(cleared, equal=(*state.equal, mark))
    return replace(
        cleared,
        equal=(),
        last={
            "trial": trial.job_id,
            "base": base.job_id,
            "result": "different",
            "base_got": base.outcome(),
            "trial_got": trial.outcome(),
        },
    )


@dataclass(frozen=True)
class BaseCandidate:
    """기준 잡을 고르는 순수 단계가 보는 칸 — 서버가 DB 에서 읽어 준다(`trials.pick_base`)."""

    job_id: int
    sha: str | None
    ref: str | None
    inputs: Mapping[str, Any]
    state: str
    failed_step: str | None
    requester: str
    summary_code: str | None
    finished_at: datetime | None
    #: 그 잡이 돌 때의 프리셋 정의 해시(M11 사건). 모르면 None
    definition: str | None = None
    #: 집을 때 지문이 이어 쓴 값이 아니었다
    env_known: bool = True
    #: 그 잡보다 뒤에 같은 프리셋으로 낸 잡들의 (번호, sha, ref, 입력)
    later: tuple[tuple[int, str | None, str | None, Mapping[str, Any]], ...] = field(default=())


def is_sha_ref(ref: str | None) -> bool:
    return bool(ref) and re.fullmatch(r"[0-9a-f]{40}", ref or "") is not None  # type: ignore[arg-type]


def is_tip(c: BaseCandidate) -> bool:
    """그 커밋이 이제 「맨 끝」인가(결정 530 의 5). 맨 끝이면 시운전이 머지 근거를 바꿀 수
    있으니 다시 돌리지 않는다. 이름 ref 는 같은 `source.ref` 로, sha ref 는 같은 입력으로 더
    뒤에 다른 sha 의 잡이 있어야 맨 끝이 아니다."""
    for _id, sha, ref, inputs in c.later:
        if sha is None or sha == c.sha:
            continue
        if is_sha_ref(c.ref):
            if dict(inputs) == dict(c.inputs):
                return False
        elif ref == c.ref:
            return False
    return True


def pick_base(
    candidates: Collection[BaseCandidate],
    *,
    used: Collection[str],
    now: datetime,
    ignored_requesters: Collection[str],
    reused_code: str,
    definition: str | None = None,
) -> BaseCandidate | None:
    """시운전의 기준으로 다시 돌릴 잡 하나(명세 §4.3 「무엇을 다시 돌리나」). 아래를 모두
    만족하는 것의 가장 최근 것이다. `candidates` 는 분배기 컴퓨터에서 끝난 `git_ref` 잡이다.

    1. `succeeded` 이거나 멈춘 단계가 있는 `failed` — 멈춘 단계를 모르는 실패는 「같다」를 말할
    수 없다.
    2. 7일 안에 끝났다.
    3. 그 컴퓨터의 지금 셈에 아직 쓰지 않은 sha 다(`used`).
    4. 진짜로 돈 잡이다 — 요청자가 시운전 · 점검이 아니고 재사용된 잡이 아니다.
    5. 그 커밋이 이제 「맨 끝」이 아니다(`is_tip`).
    6. 그 프리셋의 지금 정의(`definition`)로 돌았고, 집을 때 지문을 이어 쓴 값이 아니었다.
    모르면 기준이 아니다.
    """
    best: BaseCandidate | None = None
    for c in candidates:
        if c.sha is None or c.sha in used or c.finished_at is None:
            continue
        if now - c.finished_at > BASE_MAX_AGE:
            continue
        if c.requester in ignored_requesters or c.summary_code == reused_code:
            continue
        if not c.env_known or definition is None or c.definition != definition:
            continue
        if c.state == FAILED:
            if not c.failed_step:
                continue
        elif c.state != SUCCEEDED:
            continue
        if is_tip(c):
            continue
        if best is None or (c.finished_at, c.job_id) > (best.finished_at, best.job_id):  # type: ignore[operator]
            best = c
    return best
