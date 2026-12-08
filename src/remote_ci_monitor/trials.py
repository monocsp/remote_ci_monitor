"""시운전 — 다른 컴퓨터가 정말 같은 결과를 내는지 서버가 스스로 증명한다(M7 PR3, 명세 §4.3).

`App` 에 섞는 믹스인이다(`CapabilitiesMixin` 과 같은 모양). 규칙은 순수 계층(`core/trial.py`)에
있고 여기는 그 규칙에 무엇을 넣을지만 정한다:

- 판정의 마지막 줄(`_trial_line`): `any-capable` 프리셋을 제 풀 밖의 다른 컴퓨터가 받으려면
  같은 결과가 연속해 필요한 횟수만큼 쌓여야 한다. 증명할 수 없으면(하지 않는 프리셋 · 기준
  없음) 오늘처럼 받는다.
- 만들기(`create_trials`): 노는 레인이 묻고 있는 다른 컴퓨터에 분배기 컴퓨터에서 이미 끝난 잡을 같은
  커밋으로 한 번 더 돌린다. 컴퓨터마다 한 바퀴에 하나다.
- 세기(`settle_trials`): 끝난 시운전을 기준과 견줘 `server_state` 의 셈 하나에 센다.
- 비키기(`yield_trials`): 진짜 잡이 오면 시운전을 취소한다 — 시운전은 사람의 일을 늦추지 않는다.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from remote_ci_monitor.core import capability as cap
from remote_ci_monitor.core import devices as device_rules
from remote_ci_monitor.core import trial as tr
from remote_ci_monitor.core.admission import (
    CPU_BUSY,
    CPU_OK,
    CPU_UNKNOWN,
    cpu_state,
)
from remote_ci_monitor.core.admission import decide as decide_admission
from remote_ci_monitor.core.capability import CapabilityReport, Verdict
from remote_ci_monitor.core.model import (
    CANCELLING,
    MODE_GIT_REF,
    PLACEMENT_CAPABLE,
    PLACEMENT_POOL,
    PRIORITY_LOW,
    QUEUED,
    Job,
    Preset,
    Requester,
    Source,
)
from remote_ci_monitor.core.reuse import (
    REUSE_IGNORED_REQUESTERS,
    REUSED_CODE,
    definition_hash,
)
from remote_ci_monitor.janitor import WORKER_FORGET_DAYS
from remote_ci_monitor.store import EVENT_ENV_STALE, TargetGone

#: 분배기 컴퓨터가 스스로 풀리지 않는 까닭으로 못 돌 때 쓰는 판정 코드(명세 §4.3 「증명할 수 없을
#: 때」)
_UNFIXABLE = frozenset(
    {
        cap.CODE_TOOL_MISSING,
        cap.CODE_OS_MISMATCH,
        cap.CODE_SCRIPT_MISSING,
        cap.CODE_REPO_NOT_ON_MACHINE,
        # 그 컴퓨터의 점검이 실패했다 — 그 프리셋을 못 돈다. 다른 컴퓨터까지 멈추지 않는다
        cap.CODE_CHECK_FAILED,
    }
)
_CPU_ORDER = {CPU_OK: 0, CPU_UNKNOWN: 1, CPU_BUSY: 2}


class TrialsMixin:
    """`App` 에 섞는다 — `self.store` · `self.config` · `self.now_fn` · `self.mono_fn` 과
    `CapabilitiesMixin` 의 `machine_views` · `host_of` · `_verdict` · `claimant_for` 를 쓴다."""

    def _trials_init(self) -> None:
        self._trial_lock = threading.RLock()
        #: 셈 열쇠 → 값. None 이면 아직 읽지 않았다(서버가 다시 떠도 DB 에서 다시 읽는다)
        self._trial_states: dict[str, tr.TrialState | None] | None = None
        #: (설정 객체, 프리셋 이름 → 시운전하지 않는 이유). reload 로 설정이 바뀌면 다시 센다
        self._trial_untrial: tuple[Any, dict[str, str | None]] | None = None
        #: (설정 객체, 프리셋 이름 → 실행 정의 해시)
        self._trial_defs: tuple[Any, dict[str, str]] | None = None
        #: 이미 로그에 남긴 실패(같은 실패를 30초마다 되풀이해 적지 않는다)
        self._trial_warned: set[str] = set()

    # ── 셈 ──────────────────────────────────────────────────────────────────

    def _trial_cache(self) -> dict[str, tr.TrialState | None]:
        with self._trial_lock:
            if self._trial_states is None:
                self._trial_states = {
                    key: tr.TrialState.from_json(raw)
                    for key, raw in self.store.trial_state_rows().items()  # type: ignore[attr-defined]
                }
            return self._trial_states

    def trial_state_of(self, worker: str, preset: str) -> tr.TrialState | None:
        return self._trial_cache().get(tr.state_key(worker, preset))

    def write_trial_state(self, worker: str, preset: str, state: tr.TrialState) -> None:
        """셈 열쇠 하나를 쓴다. 쓰는 곳은 이 고리 몇 개뿐이다 — 읽는 쪽은 메모리의 사본을 본다."""
        key = tr.state_key(worker, preset)
        with self._trial_lock:
            self.store.write_trial_state(key, state.to_json())  # type: ignore[attr-defined]
            self._trial_cache()[key] = state

    def trial_definition(self, preset: Preset) -> str:
        """그 프리셋의 지금 실행 정의 해시(M11 `definition_hash`) — 설정이 다시 읽힐 때까지 한 번만
        센다."""
        config = self.config  # type: ignore[attr-defined]
        with self._trial_lock:
            cached = self._trial_defs
            if cached is None or cached[0] is not config:
                cached = (config, {})
                self._trial_defs = cached
            found = cached[1].get(preset.name)
        if found is None:
            repo = config.repo(preset.repo) if preset.repo else None
            found = definition_hash(preset, repo.url if repo else None)
            cached[1][preset.name] = found
        return found

    def trial_count(self, worker: str, preset: Preset, report: CapabilityReport) -> tuple[int, Any]:
        """(지금 지문 · 분배기 컴퓨터 · 정의로 연속해 같았던 횟수, 마지막으로 달랐던 점)."""
        state = self.trial_state_of(worker, preset.name)
        host = self.host_of(worker, report)  # type: ignore[attr-defined]
        base = self.local_host_key()  # type: ignore[attr-defined]
        fp = report.fingerprint.hash
        defn = self.trial_definition(preset)
        n = tr.count(state, host_key=host, base_host=base, fingerprint=fp, definition=defn)
        current = state is not None and state.current(host, base, fp, defn)
        return n, (state.last if current and state is not None else None)

    def _untrialable(self, preset: Preset) -> str | None:
        """그 프리셋을 시운전하지 않는 이유(`core/trial.UNTRIALABLE_WORDS`), 하면 None."""
        config = self.config  # type: ignore[attr-defined]
        with self._trial_lock:
            cached = self._trial_untrial
            if cached is None or cached[0] is not config:
                targets = frozenset(c for p in config.presets for c in p.checks)
                roles = frozenset(
                    name
                    for repo in config.repos
                    if repo.release is not None
                    for name in repo.release.presets.values()
                )
                words = {
                    p.name: tr.untrialable(p, check_targets=targets, role_names=roles)
                    for p in config.presets
                }
                cached = (config, words)
                self._trial_untrial = cached
        if preset.name in cached[1]:
            return cached[1][preset.name]
        return tr.untrialable(preset, check_targets=(), role_names=())

    # ── 판정의 마지막 줄 ────────────────────────────────────────────────────

    def _trial_line(
        self,
        preset: Preset,
        view: Any,
        report: CapabilityReport | None,
        now: datetime,
        v: Verdict,
        placement: str | None = None,
    ) -> Verdict:
        """앞의 모든 줄을 지나 `eligible` 인 (워커, 프리셋)에 시운전의 줄을 얹는다(명세 §4.3 의
        표).

        증명할 것이 없는 워커는 그대로다: 풀로 놓인 잡 · 로컬 · 분배기 컴퓨터의 워커 · 제 풀의
        워커 · `trial_runs = 0`. 나머지는 증명한 컴퓨터만 `eligible` 이다. 증명할 수
        없으면(시운전을 하지 않는 프리셋 · 분배기 컴퓨터가 설정상 못 돌아 견줄 것이 없음) 사람이
        `any-capable` 을 적은 한 줄이 동의라서 오늘처럼 받는다 — `detail.unproven` 이
        까닭이다."""
        if v.state != cap.ELIGIBLE or v.code != cap.CODE_OK:
            return v
        if (placement or preset.placement) != PLACEMENT_CAPABLE or report is None:
            return v
        if view.kind == "local":
            return v
        need = tr.trial_runs_needed(preset)
        if need <= 0:
            return v
        # 제 풀의 워커는 오늘도 그 프리셋의 잡을 받는다 — 증명을 요구하면 올리는 순간 일을 잃는다
        if view.pool in (preset.pool, *preset.pools):
            return v
        host = self.host_of(view.id, report)  # type: ignore[attr-defined]
        base = self.local_host_key()  # type: ignore[attr-defined]
        if host is None or host == base:
            return v  # 분배기 컴퓨터가 곧 기준이다
        why = self._untrialable(preset)
        n, last = 0, None
        if why is None:
            fp = report.fingerprint.hash
            if fp is not None:
                n, last = self.trial_count(view.id, preset, report)
                if n >= need:
                    return v
            # 기준이 없으면 지문을 몰라도 기다릴 것이 없다 — 프로브가 답할 때까지 서지 않는다
            if self._no_base(preset, now):
                why = tr.WHY_NO_BASE
            elif fp is None:
                return Verdict(cap.UNKNOWN, cap.CODE_FINGERPRINT_UNKNOWN)
        if why is not None:
            if preset.auto:
                # rcm 이 스스로 고른 배치는 증명된 곳으로만 보낸다(M7 PR7). 사람이 `any-capable` 을
                # 적은 프리셋만 그 한 줄이 동의라서 오늘처럼 증명 없이 받는다
                return Verdict(cap.INELIGIBLE, tr.CODE_TRIAL_UNAVAILABLE, {"why": why})
            return Verdict(cap.ELIGIBLE, cap.CODE_OK, {"unproven": why})
        return Verdict(cap.UNKNOWN, tr.CODE_TRIAL_NEEDED, {"equal": n, "need": need, "last": last})

    def _no_base(self, preset: Preset, now: datetime) -> bool:
        """분배기 컴퓨터가 그 프리셋을 설정상 돌지 못해 견줄 기준이 없나(명세 §4.3). 그 컴퓨터의
        워커 가운데 `eligible` 이 하나도 없고, 하나 이상이 스스로 풀리지 않는 까닭으로
        `ineligible` 이고, `unknown` 이 하나도 없을 때다. 모르면 증명을 기다린다 — 그때도 기준이
        없다고 보면 디스크가 비는 순간 증명 없이 받던 컴퓨터가 자격을 잃어 오락가락한다.

        기준이 될 수 있는 워커는 그 프리셋을 실제로 받는 워커뿐이다(검증 1라운드 1):
        `any-capable` 을 받지 않는 컴퓨터(`local_accept_any = false` · `accept_any = false`)와
        레인이 없는 로컬은 그 잡을 돌리지 않아 기준 잡이 영영 안 생긴다. 잠깐 살아 있지 않은
        워커(짧은 재시작 · heartbeat 한 번 놓침)는 빼지 않는다 — 그 낡은 보고는 `unknown` 이라
        증명을 기다린다. 서버가 그 워커를 잊는 기간(`WORKER_FORGET_DAYS`)을 넘겨 안 보이거나
        지워졌으면 그때 뺀다(검증 2라운드 1). 하나도 안 남으면(분배 전용 서버 포함) 견줄 잡이
        영영 안 생기므로 기준이 없다."""
        base = self.local_host_key()  # type: ignore[attr-defined]
        views = self.machines_for(preset, self.machine_views(now))  # type: ignore[attr-defined]
        seen = {w.name: w.last_seen_at for w in self._workers()}  # type: ignore[attr-defined]
        forget = timedelta(days=WORKER_FORGET_DAYS)
        mine = [
            v
            for v in views
            if self.host_of(v.id, v.report) == base  # type: ignore[attr-defined]
            and (v.alive or (v.id in seen and now - seen[v.id] < forget))
            and self._accepts_any(v, preset)  # type: ignore[attr-defined]
        ]
        if not mine:
            return True
        unfixable = False
        for view in mine:
            verdict = self._verdict(  # type: ignore[attr-defined]
                preset,
                view,
                view.report,
                self._records(view.id, view.report),
                now,  # type: ignore[attr-defined]
            )
            if verdict.state in (cap.ELIGIBLE, cap.UNKNOWN):
                return False
            if verdict.code in _UNFIXABLE:
                unfixable = True
        return unfixable

    # ── 만들기 ──────────────────────────────────────────────────────────────

    def sweep_trials(self) -> list[int]:
        """고리 한 바퀴(`check_sweep_seconds`) — 끝난 것을 세고, 비키고, 새로 만든다."""
        self.settle_trials()
        self.yield_trials()
        return self.create_trials()

    def tick_trials(self) -> list[int]:
        """5초 janitor 가 부른다 — 진짜 잡이 오면 시운전이 비킨다. 셈은 쓰지 않는다."""
        return self.yield_trials()

    def create_trials(self) -> list[int]:
        """시운전을 만든다. 컴퓨터마다 한 바퀴에 많아야 하나이고 아래가 모두 참일 때만이다(결정
        529): 그 워커가 살아 있고 노는 레인이 10초 안에 물었다 · 컴퓨터의 CPU 가 비었다 · 그
        워커가 집을 수 있는 대기 잡도 같은 그룹의 잡도 없다 · 그 컴퓨터에 시운전이 없다 ·
        24시간에 열 개 미만 · 서버가 정지가 아니다 · 판정이 `trial_needed` 다(앞의 모든 줄을
        지났다)."""
        if self.store.get_paused() is not None:  # type: ignore[attr-defined]
            return []
        now = self.now_fn()  # type: ignore[attr-defined]
        base = self.local_host_key()  # type: ignore[attr-defined]
        by_host: dict[str, list[Any]] = {}
        for view in self.machine_views(now):  # type: ignore[attr-defined]
            if view.kind != "remote" or not view.alive or view.report is None:
                continue
            host = self.host_of(view.id, view.report)  # type: ignore[attr-defined]
            if host is None or host == base:
                continue
            by_host.setdefault(host, []).append(view)
        if not by_host:
            return []
        busy = {j.target_worker for j in self.store.active_trial_jobs()}  # type: ignore[attr-defined]
        marks = self.store.removal_marks()  # type: ignore[attr-defined]
        made: list[int] = []
        for host, views in by_host.items():
            if any(v.id in busy for v in views):
                continue  # 그 컴퓨터에 시운전이 기다리거나 돈다
            if self._computer_cpu(views, now) != CPU_OK:
                continue  # 표본을 믿지 못하면 unknown 이라 만들지 않는다
            try:
                job = self._create_on(host, views, base, now, marks)
            except Exception as e:  # 한 컴퓨터의 실패가 다른 컴퓨터의 시운전을 막지 않는다
                self._trial_failed(f"create on {host[:8]}", e)
                continue
            if job is not None:
                made.append(job.id)
        return made

    def _trial_failed(self, what: str, e: BaseException) -> None:
        """시운전의 한 단계가 실패했다 — 다른 단계는 계속한다. 같은 실패는 로그에 한 번만 적는다."""
        key = f"{what}:{type(e).__name__}"
        if key in self._trial_warned:
            return
        self._trial_warned.add(key)
        self.log(f"trial {what} failed: {type(e).__name__}: {e}")  # type: ignore[attr-defined]

    def _computer_cpu(self, views: list[Any], now: datetime) -> str:
        """그 컴퓨터 워커들의 `cpu_state` 가운데 가장 나쁜 것(결정 534)."""
        worst = CPU_OK
        for view in views:
            sample = self._machine_sample(view.id)  # type: ignore[attr-defined]
            cfg = self.admission_config(remote=True)  # type: ignore[attr-defined]
            state = cpu_state(sample=sample, now=now, cfg=cfg).state
            if _CPU_ORDER[state] > _CPU_ORDER[worst]:
                worst = state
        return worst

    def _device_is_going(self, worker: str, marks: dict[str, str]) -> bool:
        """지우는 중인 기기인가(M5z) — 표시가 지금 토큰의 것일 때만이다."""
        raw = marks.get(worker)
        if raw is None:
            return False
        token = self.store.token_row(worker)  # type: ignore[attr-defined]
        return (
            device_rules.live_mark(raw, token.created_at if token is not None else None) is not None
        )

    def _asking_idle_lane(self, view: Any) -> bool:
        """놀고 있고 최근 10초 안에 잡을 달라고 물은 레인이 있나(§4.4 조건 8)."""
        busy = self.store.busy_lanes(view.id)  # type: ignore[attr-defined]
        mono = self.mono_fn()  # type: ignore[attr-defined]
        for lane in range(1, int(view.lanes or 1) + 1):
            if lane in busy:
                continue
            asked = self.lane_asked_at(view.id, lane)  # type: ignore[attr-defined]
            if asked is not None and 0 <= mono - asked <= tr.ASKED_WITHIN_SECONDS:
                return True
        return False

    def _made_today(self, host: str, preset: str, base: str, now: datetime) -> tuple[str, ...]:
        """그 (컴퓨터, 프리셋)에 24시간 안에 만든 시운전의 시각 — 컴퓨터의 워커마다 열쇠가
        따로다. 분배기 컴퓨터가 바뀌기 전(M9 의 메인 교체)에 만든 것은 세지 않는다: 새 메인은
        처음부터 다시 증명한다(결정 532 · 묶음 사이 약속 H)."""
        out: list[str] = []
        for key, state in self._trial_cache().items():
            parts = tr.split_key(key)
            if state is None or parts is None or parts[1] != preset or state.host_key != host:
                continue
            if state.base_host == base:
                out.extend(tr.recent_made(state.made_at, now))
        return tuple(out)

    def _create_on(
        self, host: str, views: list[Any], base: str, now: datetime, marks: dict[str, str]
    ) -> Job | None:
        shares = self.store.repo_share_map()  # type: ignore[attr-defined]
        for preset in self.config.presets:  # type: ignore[attr-defined]
            if preset.placement != PLACEMENT_CAPABLE:
                continue
            # 결정 529 의 조건 8(M7 PR7): 자동 프리셋의 시운전은 저장소의 코드를 다른 컴퓨터로
            # 보내는 일이라 그 저장소의 스위치가 켜져 있어야 한다. 열쇠가 없으면 꺼짐이다
            if preset.auto and not shares.get(preset.repo, False):
                continue
            need = tr.trial_runs_needed(preset)
            if need <= 0 or self._untrialable(preset) is not None:
                continue
            for view in views:
                job = self._create_one(preset, view, host, base, need, now, marks)
                if job is not None:
                    return job
        return None

    def _create_one(
        self,
        preset: Preset,
        view: Any,
        host: str,
        base: str,
        need: int,
        now: datetime,
        marks: dict[str, str],
    ) -> Job | None:
        report: CapabilityReport = view.report
        fp = report.fingerprint.hash
        if fp is None or view.pool in (preset.pool, *preset.pools) or not report.accept_any:
            return None
        if self._device_is_going(view.id, marks) or not self._asking_idle_lane(view):
            return None
        n, _last = self.trial_count(view.id, preset, report)
        verdict = self._verdict(  # type: ignore[attr-defined]
            preset,
            view,
            report,
            self._records(view.id, report),
            now,  # type: ignore[attr-defined]
        )
        today = self._made_today(host, preset.name, base, now)
        if n >= need:
            # 증명을 마친 뒤에는 쉰다. `[[probes]]` 가 없는 서버만 하루 한 번 유지 시운전을 한다 —
            # 지문이 늘 같아 도구가 바뀐 것을 모른다(결정 528)
            probes = self.config.probes  # type: ignore[attr-defined]
            if probes or verdict.code != cap.CODE_OK:
                return None
            if "unproven" in verdict.detail or len(today) >= tr.UPKEEP_TRIALS_PER_DAY:
                return None
        elif verdict.code != tr.CODE_TRIAL_NEEDED or len(today) >= tr.TRIALS_PER_DAY:
            return None
        group = preset.concurrency_group
        if group and self.store.group_jobs(group):  # type: ignore[attr-defined]
            return None
        claimant = self.claimant_for(view.id, view.pool, now, gate=False)  # type: ignore[attr-defined]
        if self.store.waiting_for_worker(  # type: ignore[attr-defined]
            view.id,
            view.pool,
            claimant.takes_capable,
            choosy=claimant.choosy,
            open_ids=claimant.open_ids,
            unshared=claimant.unshared,
        ):
            return None  # 진짜 일이 먼저다
        state = self.trial_state_of(view.id, preset.name)
        host_key = self.host_of(view.id, report)  # type: ignore[attr-defined]
        defn = self.trial_definition(preset)
        if state is None or not state.current(host_key, base, fp, defn):
            # 지문이 바뀐 것이 시운전을 끝없이 돌리는 길이 되면 안 되므로 만든 시각은 남긴다. 분배기
            # 컴퓨터가 바뀐 것은 새 출발이다
            kept = state.made_at if state is not None and state.base_host == base else ()
            state = replace(tr.TrialState.fresh(host_key or host, base, fp, defn), made_at=kept)
        # 이 셈에 이미 센 커밋과, 하루 안에 다르게 끝났거나 무효였던 커밋은 다시 고르지 않는다
        used = {m.get("sha") for m in state.equal}
        used |= {t.get("sha") for t in tr.recent_tried(state.tried, now)}
        picked = tr.pick_base(
            self.store.trial_base_candidates(  # type: ignore[attr-defined]
                preset.name, base_host=base, since=now - tr.BASE_MAX_AGE
            ),
            used=used,
            now=now,
            ignored_requesters=REUSE_IGNORED_REQUESTERS,
            reused_code=REUSED_CODE,
            definition=defn,
        )
        if picked is None:
            return None
        base_job = self.store.get_job(picked.job_id)  # type: ignore[attr-defined]
        if base_job is None:
            return None
        job = self._submit_trial(preset, view, base_job, fp, now)
        if job is None:
            return None
        made = (*tr.recent_made(state.made_at, now), now.isoformat())
        self.write_trial_state(
            view.id,
            preset.name,
            replace(state, pending={"trial": job.id, "base": base_job.id}, made_at=made),
        )
        self.log(  # type: ignore[attr-defined]
            f"trial #{job.id} of #{base_job.id} ({preset.name}) on {view.id}: "
            f"{n}/{need} equal so far"
        )
        return job

    def _submit_trial(
        self, preset: Preset, view: Any, base_job: Job, fp: str, now: datetime
    ) -> Job | None:
        """기준 잡의 `source`(저장소 · ref · sha · `base_sha`)와 입력 · `key` 를 그대로 옮긴
        시운전 잡. ref 를 다시 풀지 않는다 — 그 ref 의 지금 머리를 돌리면 기준과 다른 커밋을
        견주게 된다."""
        src = base_job.source
        source = Source(
            mode=MODE_GIT_REF,
            repo=src.repo,
            ref=src.ref,
            sha=src.sha,
            base_sha=src.base_sha,
            dirty=src.dirty,
            branch=src.branch,
        )
        try:
            job = self.store.create_job(  # type: ignore[attr-defined]
                preset=preset.name,
                inputs=dict(base_job.inputs),
                key=base_job.key,
                concurrency_group=preset.concurrency_group,
                source=source,
                requester=Requester(name=tr.TRIAL_REQUESTER, label=tr.trial_label(base_job.id)),
                timeout_seconds=preset.timeout_seconds,
                join_key=None,
                now=now,
                state=QUEUED,
                priority=PRIORITY_LOW,
                pool=view.pool,
                placement=PLACEMENT_POOL,
                target_worker=view.id,
                concurrency_scope=preset.concurrency_scope,
                sample=False,
                fingerprint_hash=fp,
            )
        except TargetGone:
            return None  # 만드는 사이에 그 기기가 지워졌다
        self._publish_job(job, job.id)  # type: ignore[attr-defined]
        self.wake.set()  # type: ignore[attr-defined]
        return job

    # ── 세기 ────────────────────────────────────────────────────────────────

    def _finished_of(self, job: Job) -> tr.Finished:
        return tr.Finished(
            job_id=job.id,
            state=job.state,
            exit_code=job.exit_code,
            failed_step=job.failed_step,
            summary_code=job.summary_code,
            fingerprint_hash=job.fingerprint_hash,
            sha=job.source.sha,
            host_key=job.host_key,
            worker_name=job.worker_name,
            env_known=not self.store.has_event(job.id, EVENT_ENV_STALE),  # type: ignore[attr-defined]
            definition=self.store.definition_of(job.id),  # type: ignore[attr-defined]
        )

    def settle_trials(self) -> list[int]:
        """끝난 시운전을 센다. `pending` 이 있는 열쇠마다 그 잡이 끝났으면 기준과 견줘 셈을
        고치고 `pending` 을 비운다 — 한 번 쓰는 값이라 두 번 세지 않는다. 서버가 다시 떠도
        `pending` 을 보고 이어서 센다."""
        settled: list[int] = []
        now = self.now_fn()  # type: ignore[attr-defined]
        for key, state in list(self._trial_cache().items()):
            parts = tr.split_key(key)
            if state is None or state.pending is None or parts is None:
                continue
            try:
                done = self._settle_one(parts[0], parts[1], state, now)
            except Exception as e:  # 한 열쇠가 깨져도 다른 열쇠는 센다
                self._trial_failed(f"settle {key}", e)
                continue
            if done is not None:
                settled.append(done)
        return settled

    def _settle_one(
        self, worker: str, preset: str, state: tr.TrialState, now: datetime
    ) -> int | None:
        """열쇠 하나를 센다. 센 시운전의 번호, 아직 끝나지 않았거나 잡이 없으면 None."""
        pending = state.pending or {}
        trial_id, base_id = pending.get("trial"), pending.get("base")
        job = self.store.get_job(trial_id) if isinstance(trial_id, int) else None  # type: ignore[attr-defined]
        if job is None:
            self.write_trial_state(worker, preset, replace(state, pending=None))
            return None
        if not job.is_terminal:
            return None
        base_job = self.store.get_job(base_id) if isinstance(base_id, int) else None  # type: ignore[attr-defined]
        current = self._current_state(worker, preset, state)
        new = tr.settle(
            current,
            trial=self._finished_of(job),
            base=self._finished_of(base_job) if base_job is not None else None,
            now=now,
        )
        new = replace(new, made_at=tr.recent_made(new.made_at, now))
        self.write_trial_state(worker, preset, new)
        return job.id

    def _current_state(self, worker: str, preset: str, state: tr.TrialState) -> tr.TrialState:
        """지금의 컴퓨터 · 분배기 컴퓨터 · 지문으로 맞춘 셈. 하나라도 달라졌으면 0 부터 다시
        센다(결정
        532) — 도는 중이던 시운전(`pending`)과 만든 시각은 남긴다."""
        report = self.report_of(worker)  # type: ignore[attr-defined]
        if report is None or report.fingerprint.hash is None:
            return state
        host = self.host_of(worker, report)  # type: ignore[attr-defined]
        base = self.local_host_key()  # type: ignore[attr-defined]
        fp = report.fingerprint.hash
        known = self.config.preset(preset)  # type: ignore[attr-defined]
        if host is None or known is None:
            return state
        defn = self.trial_definition(known)
        if state.current(host, base, fp, defn):
            return state
        return replace(
            tr.TrialState.fresh(host, base, fp, defn),
            pending=state.pending,
            made_at=state.made_at,
        )

    # ── 비키기 ──────────────────────────────────────────────────────────────

    def yield_trials(self) -> list[int]:
        """기다리거나 도는 시운전이 진짜 일을 늦추면 취소한다(`cancelled_by = "rcm:trial"`). 둘
        가운데 하나다: 그 워커가 집을 수 있는 대기 잡이 있는데 노는 레인이 없다 · 시운전이
        차지한 `concurrency_group` 때문에 대기 잡이 막혔다. 오늘의 취소 길 그대로라서 SIGTERM,
        유예, SIGKILL 순서다."""
        active = [j for j in self.store.active_trial_jobs() if j.state != CANCELLING]  # type: ignore[attr-defined]
        if not active:
            return []
        now = self.now_fn()  # type: ignore[attr-defined]
        views = {v.id: v for v in self.machine_views(now)}  # type: ignore[attr-defined]
        cancelled: list[int] = []
        for job in active:
            try:
                if not self._must_give_way(job, views.get(job.target_worker or ""), now):
                    continue
            except Exception as e:  # 한 시운전을 판단하다 실패해도 다른 시운전은 본다
                self._trial_failed(f"yield #{job.id}", e)
                continue
            state = self.store.request_cancel(  # type: ignore[attr-defined]
                job.id,
                tr.TRIAL_REQUESTER,
                now,
                self.config.server.grace_seconds,  # type: ignore[attr-defined]
            )
            if state is not None:
                cancelled.append(job.id)
                self._publish_job(None, job.id)  # type: ignore[attr-defined]
        if cancelled:
            self.wake.set()  # type: ignore[attr-defined]
            self.log("trials yielded to real jobs: " + ", ".join(f"#{i}" for i in cancelled))  # type: ignore[attr-defined]
        return cancelled

    def _must_give_way(self, job: Job, view: Any, now: datetime) -> bool:
        group = job.concurrency_group
        if group and self.store.group_jobs(group, waiting_only=True, blocked_by=job):  # type: ignore[attr-defined]
            return True
        if view is None or not view.alive:
            # 그 워커가 사라졌다 — 기다리는 시운전은 영영 시작하지 못하고 그 워커를 잊는 것도 막는다
            return job.state == QUEUED
        claimant = self.claimant_for(view.id, view.pool, now, gate=False)  # type: ignore[attr-defined]
        if not self.store.waiting_for_worker(  # type: ignore[attr-defined]
            view.id,
            view.pool,
            claimant.takes_capable,
            choosy=claimant.choosy,
            open_ids=claimant.open_ids,
            unshared=claimant.unshared,
        ):
            return False
        return not self._free_lane_opens(view, now)

    def _free_lane_opens(self, view: Any, now: datetime) -> bool:
        """노는 레인 가운데 지금 잡을 집을 수 있는 것이 있나. 부하 게이트가 열어 주지 않는 레인은
        노는 레인이 아니다 — 시운전 자신의 CPU 가 그 레인을 닫고 있어도 진짜 잡은 기다린다. 부하가
        시운전 때문인지 사람의 일 때문인지 모르므로 닫혀 있으면 비킨다(표본이 없어도 같다).
        쿨다운은 몇 초뿐이라 닫힌 것으로 세지 않는다.

        워커에게는 자기 부하 게이트 설정이 없다. 원격 레인의 게이트는 서버가 `[server]
        admission*` 로 판정하므로(`admit`) 여기서도 같은 설정을 읽는다(검증 2라운드 3)."""
        busy = self.store.busy_lanes(view.id)  # type: ignore[attr-defined]
        sample = self._machine_sample(view.id)  # type: ignore[attr-defined]
        cfg = self.admission_config(remote=True)  # type: ignore[attr-defined]
        for lane in range(1, int(view.lanes or 1) + 1):
            if lane in busy:
                continue
            hold = decide_admission(lane=lane, sample=sample, now=now, last_admit_at=None, cfg=cfg)
            if hold is None:
                return True
        return False
