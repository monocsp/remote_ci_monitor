"""워커 — 레인마다 스레드 하나. claim → 워크스페이스 → Popen(argv) → 로그·마커 → 종료 상태.

- 프리셋의 `argv` 만 실행한다. 셸 없음. 입력은 `RCM_INPUT_<NAME>` env 로만.
- `start_new_session=True` 로 프로세스 그룹을 만들어 취소·타임아웃 때 손자까지 `killpg` 한다.
  SIGTERM → `grace_seconds` → SIGKILL.
- 로그는 `<data_dir>/jobs/<id>/log.txt` 에 줄 단위 flush. 마커는 **수신 시각**과 함께 DB 이벤트로.
- 실행 자체(Popen · 펌프 · 신호)는 `runner.run_job`(M5b-3) — 원격 워커와 같은 코드. 이 모듈은
  claim · 자재화 · DB 기록(관찰자) · 종료 규칙(`outcome_for`)을 맡는다.
- 워커 스레드가 예외로 죽으면 `down` + `error` 로 남기고 재시작하지 않는다(사람이 봐야 한다).
  죽기 전에 잡고 있던 잡은 `failed`(exit_code null) 로 닫는다 — 큐에서 사라지는 잡은 없다.
"""

from __future__ import annotations

import os
import secrets
import shutil
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from remote_ci_monitor.collect import CollectResult, collect
from remote_ci_monitor.config import ServerConfig
from remote_ci_monitor.core import artifacts as art
from remote_ci_monitor.core import outcome
from remote_ci_monitor.core.model import (
    CANCELLED,
    CANCELLING,
    EXHAUSTED,
    FAILED,
    LOST,
    MODE_TREE,
    RETRIED,
    RUNNING,
    SUCCEEDED,
    TIMED_OUT,
    WORKER_BUSY,
    WORKER_DOWN,
    WORKER_HELD,
    WORKER_IDLE,
    Job,
    Preset,
    WorkerInfo,
)
from remote_ci_monitor.core.progress import Marker, parse_marker, progress_from_markers
from remote_ci_monitor.core.reuse import definition_hash, ran_preset
from remote_ci_monitor.core.supersede import successor_of
from remote_ci_monitor.materialize import (
    MaterializeError,
    assemble_from_manifest,
    extract_tree,
    prepare_git_ref,
)
from remote_ci_monitor.release_secrets import job_secrets
from remote_ci_monitor.runner import (
    MAX_LINE_BYTES,
    POLL_SECONDS,
    READ_CHUNK,
    RequiredToolMissing,
    RunnerError,
    RunSpec,
    run_job,
    safe_error,
)
from remote_ci_monitor.store import Store

IDLE_WAIT_SECONDS = 0.5


def _utcnow() -> datetime:
    return datetime.now(UTC)


_safe_error = safe_error  # 옛 이름(테스트·다른 모듈) 호환


def format_limit(seconds: int | None) -> str:
    if seconds is None:
        return "limit"
    if seconds % 3600 == 0:
        return f"limit {seconds // 3600}h"
    if seconds % 60 == 0:
        return f"limit {seconds // 60}m"
    return f"limit {seconds}s"


def tail_lines(
    path: Path, n: int = 5, max_bytes: int = 8192, *, end: int | None = None
) -> list[str] | None:
    """로그 파일의 마지막 n 줄(최대 max_bytes). 파일이 없으면 None. `end` 를 주면 그 길이에서 끝난
    것으로 읽는다 — 원격 잡은 커밋된 길이(`log_file_bytes`)까지만 보인다(M5t-b 결정 339-f)."""
    if n <= 0:
        return []
    try:
        size = path.stat().st_size
        if end is not None:
            size = min(size, max(0, end))
        with path.open("rb") as fh:
            fh.seek(max(0, size - max_bytes))
            data = fh.read(size - max(0, size - max_bytes))
    except OSError:
        return None
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if size > max_bytes and lines:
        lines = lines[1:]  # 잘린 첫 줄은 버린다
    return lines[-n:]


@dataclass(frozen=True)
class Outcome:
    """잡을 끝낼 때 필요한 값.

    `summary` 는 사람이 읽는 문장, `code`/`args` 는 화면이 자기 말로 다시 그릴 재료다(결정 37).
    """

    state: str
    summary: str | None
    failed_step: str | None
    code: str | None = None
    args: dict[str, Any] = field(default_factory=dict)
    #: 「끝났을 때 어디였나」. 실패 이름 셋과 함께 움직인다 — 취소·유실은 넷 다 비어 있다 (M5h)
    last_step: str | None = None
    fail_names: tuple[str, ...] = ()
    fail_truncated: bool = False

    def __iter__(self):
        """옛 3-튜플처럼 풀 수 있게 — `state, summary, failed_step = outcome_for(...)`."""
        return iter((self.state, self.summary, self.failed_step))


def cancel_outcome(job: Job) -> tuple[str | None, str | None, dict[str, Any]]:
    """취소로 끝나는 잡의 요약 세 값. 로컬 레인 · 원격 워커 보고 · 서버가 닫는 미확인 취소가
    같이 쓴다.

    새 잡에 밀려난 잡(M5o)은 `superseded by #N` 을 지킨다 — 취소 요청 때 써 둔 N 이 그 잡을
    기억하는 유일한 자리라, 여기서 `cancelled by superseded` 로 덮으면 `rcm wait` 가 N 을 잃는다.
    """
    successor = successor_of(job)
    if successor is not None:
        return outcome.summary("superseded", by=successor)
    if job.cancel is not None:
        return outcome.summary("cancelled_by", by=job.cancel.by)
    return None, None, {}


def outcome_for(
    job: Job,
    markers: Sequence[Marker],
    *,
    started: datetime,
    finished: datetime,
    rc: int | None,
    cancelled: bool = False,
    timed_out: bool = False,
    lost: bool = False,
    lost_summary: str = "server stopped while running",
    lost_code: str | None = "server_stopped_while_running",
    lost_args: dict[str, Any] | None = None,
) -> Outcome:
    """종료 규칙 — 상태 · 요약 · failed_step, 그리고 서버가 만든 요약이면 코드와 인자(결정 37).

    로컬 워커와 원격 워커 보고(`/worker/.../finish`)가 같은 함수를 쓴다(M5b-2). 요약은 마커의
    `summary`, 없으면 `outcome.exit_summary`(실패 이름 · 스텝을 알면 `test: x_test.dart +1
    more (exit 1)`, 모르면 `exit N` — M5o); 취소는 요청자 이름. **잡이 찍은 요약에는 코드가
    없다** — 팀이 쓴 문장이라 번역 대상이 아니다.
    """
    forced = cancelled or timed_out or lost
    progress = progress_from_markers(
        markers,
        started_at=started,
        finished_at=finished,
        now=finished,
        # 강제 종료에 1 을 넣으면 마지막 열린 스텝이 실패로 물든다 — 그게 #176 이었다(M5h).
        exit_code=None if forced else rc,
    )
    code: str | None = None
    args: dict[str, Any] = {}
    if lost:
        state, summary, code, args = LOST, lost_summary, lost_code, dict(lost_args or {})
    elif cancelled:
        state = CANCELLED
        summary, code, args = cancel_outcome(job)
    elif timed_out:
        state = TIMED_OUT
        # 「어디였나」만 붙인다 — 인과를 주장하지 않는 `in`(M5o §3.1)
        summary, code, args = outcome.summary(
            "timed_out", seconds=job.timeout_seconds, last_step=progress.last_step
        )
    elif rc == 0:
        state, summary = SUCCEEDED, progress.summary  # 잡이 찍은 문장 — 코드 없음
    elif job.retries_on(rc):
        # 반복(M5s 결정 210 · 211) — 제출 때 얼린 정책만 본다. 선언이 없으면 이 갈래에 오지 않고
        # 75 도 아래의 여느 `failed` 다(rcm-ci 의 75 = 인프라 실패). 취소가 이미 들어온 잡은
        # 반복하지 않는다(결정 225) — 사람이 멈춘 것을 다음 시도가 덮으면 안 된다
        if job.state == CANCELLING:
            state = CANCELLED
            summary, code, args = cancel_outcome(job)
        elif job.attempt < (job.retry_max_attempts or 0):
            # 요약은 잡이 찍은 문장이 있으면 그것, 없으면 저장소가 다음 시도를 만들며 단다
            state, summary = RETRIED, progress.summary
        else:
            state = EXHAUSTED
            summary = progress.summary
            if not summary:
                summary, code, args = outcome.summary(
                    "retries_exhausted", code=rc, attempts=job.attempt
                )
    else:
        state = FAILED
        if progress.summary:
            summary = progress.summary  # 잡이 찍은 문장 — 코드 없음
        elif rc is not None:
            # 이름과 스텝을 알면 먼저 말한다(M5o 결정 117·118). 원격 finish 도 이 함수를 지난다
            summary, code, args = outcome.exit_summary(
                rc,
                progress.failed_step,
                progress.fail_names,
                [s.name for s in progress.steps],
                truncated=progress.fail_truncated,
            )
        else:
            summary = None
    # 스텝 라벨과 실패 이름은 `failed`·`timed_out` 만 갖는다(결정 64). 취소·유실 잡에 스텝
    # 이름을 붙이면 사람이 「그게 깨져서 멈췄나」로 읽는다. 성공 잡은 자신의 판정이 이긴다.
    #
    # dev 의 PR #71 이 이 자리에서 옳은 관찰을 했다 — 「게이트가 `test` 실패를 찍고도 계속
    # 돌다가 `build web` 에서 타임아웃으로 죽는 모양이 실제로 나온다」. M5h 에서는 그 잡이
    # `failed_step: test`(스크립트가 선언했다 — 참)와 `last_step: build web`(끝났을 때 거기
    # 있었다 — 참)을 **둘 다** 낸다. 두 사실이 서로 다른 칸에 있어서 추측 표시가 필요 없다.
    labelled = state in (FAILED, TIMED_OUT)
    return Outcome(
        state=state,
        summary=summary,
        failed_step=progress.failed_step if labelled else None,
        code=code,
        args=args,
        last_step=progress.last_step if labelled else None,
        fail_names=progress.fail_names if labelled else (),
        fail_truncated=progress.fail_truncated if labelled else False,
    )


class Worker(threading.Thread):
    """레인 하나. `wake` 이벤트로 깨우고, `stop` 이벤트로 멈춘다(도는 잡은 끝까지 기다린다)."""

    def __init__(
        self,
        lane: int,
        store: Store,
        config: ServerConfig,
        *,
        wake: threading.Event | None = None,
        stop: threading.Event | None = None,
        on_change: Callable[[int], None] | None = None,
        on_marker: Callable[[int, str, str], None] | None = None,
        now_fn: Callable[[], datetime] = _utcnow,
        environ: dict[str, str] | None = None,
        admit: Callable[[int, datetime, Callable[[], Job | None]], Any] | None = None,
        claimant: Callable[[datetime], Any] | None = None,
        on_hold: Callable[[int], None] | None = None,
    ):
        super().__init__(name=f"rcm-worker-{lane}", daemon=True)
        self.lane = lane
        self.store = store
        self.config = config
        self.wake = wake or threading.Event()
        self.stop_event = stop or threading.Event()
        self.on_change = on_change
        self.on_marker = on_marker
        # 홀드를 만든 닫힘 뒤 · 커밋 밖에서 부른다 — 서버의 `_hold_created`(로그 · 버스 사건, §4.12)
        self.on_hold = on_hold
        self.now_fn = now_fn
        # 부하 게이트(M5f). None 이면 게이트 없이 오늘처럼 집는다(테스트·단독 사용).
        self.admit = admit
        # 이 레인이 claim 할 때 넘길 신원(M5n §5.2). None 이면 옛 규칙(기본 풀의 잡만).
        self.claimant = claimant
        self.environ = environ if environ is not None else dict(os.environ)
        self._lock = threading.Lock()
        self._state = WORKER_IDLE
        self._job_id: int | None = None
        self._error: str | None = None
        self._since: datetime = now_fn()
        self._hold: Any = None
        self._shutting_down = False
        # 지금 잡의 러너가 Popen 직전(`spawning`)까지 갔다. 그 전에 끝난 잡은 띄운 적이 없으니
        # 그룹이 없다는 것이 확인된 것이다(§4.12 확인 표 1행의 「띄우지 않음」)
        self._launched = False
        # 지금 잡의 러너가 낸 결과. 그 뒤에 레인이 터지면 바깥 처리기가 이것으로 닫는다
        self._result: Any = None

    def shutdown(self) -> None:
        """서버 종료. 도는 잡은 실행기가 `should_stop` 을 보고 프로세스 그룹에 SIGTERM 을 보내
        `lost` 로 남긴다(1초 폴링 안에)."""
        self._shutting_down = True
        self.stop_event.set()
        self.wake.set()

    # ── 상태 ────────────────────────────────────────────────────────────────

    def info(self) -> WorkerInfo:
        with self._lock:
            hold = self._hold if self._state == WORKER_HELD else None
            return WorkerInfo(
                lane=self.lane,
                state=self._state,
                job_id=self._job_id,
                error=self._error,
                since=self._since,
                hold_code=hold.code if hold else None,
                hold_detail=dict(hold.detail) if hold and hold.detail else None,
                held_since=self._since if hold else None,
            )

    def _set(self, state: str, job_id: int | None = None, error: str | None = None) -> None:
        with self._lock:
            if state != self._state or job_id != self._job_id:
                self._since = self.now_fn()
            self._state = state
            self._job_id = job_id
            self._error = error

    def _claim(self, now: datetime, claimant: Any = None) -> Job | None:
        # 시작 마감(M5s)은 claim 트랜잭션 안에서 다시 읽은 시각으로 본다 — admit 이 걸린 동안
        # 마감이 지났을 수 있다. 신원은 `admit`(= `_admit_lock`) 앞에서 만들어 넘긴다: 양보 계획이
        # 그 락 안에서 만들어지면 다른 레인이 그만큼 기다린다(M7 검토 2라운드 MED 1)
        if self.claimant is None:
            return self.store.claim(self.lane, now, now_fn=self.now_fn)
        return self.store.claim(self.lane, now, claimant=claimant, now_fn=self.now_fn)

    def _set_hold(self, hold: Any) -> None:
        """부하로 막혔으면 `held`, 아니면 `idle`. `_set` 이 상태가 바뀔 때만 `_since` 를 되감으므로
        같은 이유로 계속 막혀 있는 동안 `held_since` 는 유지된다."""
        if hold is None:
            self._set(WORKER_IDLE)
            return
        with self._lock:
            if self._state != WORKER_HELD:
                self._since = self.now_fn()
            self._state = WORKER_HELD
            self._job_id = None
            self._error = None
            self._hold = hold

    def _changed(self, job_id: int) -> None:
        if self.on_change is not None:
            try:
                self.on_change(job_id)
            except Exception:  # noqa: BLE001 — 콜백 오류가 워커를 죽이면 안 된다
                pass

    @staticmethod
    def _hold_cause(job: Job | None, gone: bool | None) -> str | None:
        """로컬 레인의 확인(§4.12 확인 표 4행): 러너가 돌아온 뒤 그룹이 사라졌음을 서버가 직접 본다.
        표식 잡인데 `group_gone` 이 참이 아니면 확인 없는 닫힘이다 — 같은 트랜잭션에서 홀드한다.
        `_reap_group` 이 SIGKILL 2초 뒤에도 그룹을 봤거나(거짓) `_abandon` 이 못 끝냈거나
        모를 때다. 잡을 읽지 못했으면(None) 표식 잡으로 본다 — 닫힌 쪽이다."""
        irreversible = job is None or job.irreversible is True
        if irreversible and gone is not True:  # mutcheck: local-lane-group-unchecked
            return "group_not_gone"
        return None

    def _hold_created(self, job_id: int) -> None:
        """홀드를 만든 닫힘의 커밋 뒤 — 서버에 알린다(로그 한 줄 · `irreversible_hold` 사건)."""
        if self.on_hold is None or not self.store.has_open_hold(job_id):
            return
        try:
            self.on_hold(job_id)
        except Exception:  # noqa: BLE001 — 알림 오류가 레인을 죽이면 안 된다
            pass

    # ── 루프 ────────────────────────────────────────────────────────────────

    def run(self) -> None:
        current: Job | None = None
        try:
            while not self.stop_event.is_set():
                if self.store.get_paused() is not None:
                    self.wake.wait(IDLE_WAIT_SECONDS)
                    self.wake.clear()
                    continue
                now = self.now_fn()
                if self.admit is None:
                    current, hold = self.store.claim(self.lane, now, now_fn=self.now_fn), None
                else:
                    who = self.claimant(now) if self.claimant is not None else None
                    current, hold = self.admit(self.lane, now, partial(self._claim, now, who))
                if current is None:
                    self._set_hold(hold)
                    self.wake.wait(IDLE_WAIT_SECONDS)
                    self.wake.clear()
                    continue
                self._set(WORKER_BUSY, current.id)
                self._launched = False
                self._result = None
                self._changed(current.id)
                self.execute(current)  # 예외는 바깥 except 가 잡고 current 를 닫는다
                self._changed(current.id)
                self._set(WORKER_IDLE)
                current = None
        except Exception as e:  # noqa: BLE001 — 어떤 예외든 down 으로 남긴다
            err = _safe_error(e)
            if current is not None:
                try:
                    result = self._result
                    exit_code: int | None = None
                    if result is not None:  # mutcheck: local-safety-net-drops-the-result
                        # 러너는 이미 결과를 냈다 — 그 결과와 그 `group_gone` 으로 닫는다(P3
                        # 3라운드 LOW). 버리면 끝난 잡이 실패로 남고 확인된 그룹도 홀드된다.
                        # 원격 워커의 바깥 안전망과 같다
                        state, text, code, args = self._result_close(current, result)
                        exit_code, gone = result.rc, result.group_gone
                    else:
                        state = FAILED
                        text, code, args = outcome.summary("worker_error", detail=str(err))
                        # 러너가 띄운 뒤의 예외면 러너가 그룹을 끝내고 확인한 값(`_abandon`)이
                        # 실린다. 띄우기 전이면 그룹은 없다
                        gone = getattr(e, "group_gone", None) if self._launched else True
                    cause = self._hold_cause(current, gone)
                    if self.store.finish(
                        current.id,
                        state,
                        now=self.now_fn(),
                        exit_code=exit_code,
                        summary=text,
                        summary_code=code,
                        summary_args=args,
                        hold_cause=cause,  # mutcheck: local-safety-net-hold-dropped
                    ):
                        if cause is not None:
                            self._hold_created(current.id)
                    self._changed(current.id)
                except Exception:  # noqa: BLE001
                    pass
            else:
                claimed = getattr(e, "claimed_job_id", None)
                if claimed is not None:  # mutcheck: unread-claim-left-running
                    self._close_unread_claim(int(claimed), str(err))
            self._set(WORKER_DOWN, None, err)

    def _close_unread_claim(self, job_id: int, err: str) -> None:
        """claim 은 커밋됐는데 잡을 읽지 못했다(`Store.claim` 이 예외에 id 를 싣는다, P3 3라운드
        LOW). 그대로 두면 잡이 `running` 으로 남고 재시작이 표식 잡의 그룹을 거짓으로 홀드한다.
        명령은 돈 적이 없으니 그룹이 없다는 것이 확인된 닫힘이다. 그사이 들어온 취소는 이긴다
        (`_fail_before_start`). 다시 읽어도 못 읽으면 `running` · `cancelling` 에서 실패로
        닫는다."""
        gone = True  # 띄운 적 없다
        try:
            try:
                job = self.store.get_job(job_id)
            except Exception:  # noqa: BLE001 — 다시 못 읽으면 id 로만 닫는다
                job = None
            if job is not None:
                self._fail_before_start(
                    job, "worker_error", hold_cause=self._hold_cause(job, gone), detail=err
                )
            else:
                text, code, args = outcome.summary("worker_error", detail=err)
                self.store.finish(
                    job_id,
                    FAILED,
                    now=self.now_fn(),
                    exit_code=None,
                    summary=text,
                    summary_code=code,
                    summary_args=args,
                    only_from=(RUNNING, CANCELLING),
                    hold_cause=self._hold_cause(None, gone),
                )
            self._changed(job_id)
        except Exception:  # noqa: BLE001 — 닫지 못하면 재시작의 `recover_on_start` 가 맡는다
            pass

    def _result_close(
        self, job: Job, result: Any
    ) -> tuple[str, str | None, str | None, dict[str, Any]]:
        """바깥 처리기가 러너의 결과로 닫을 때의 (상태, 요약, 코드, 인자). 원격 워커의
        `_result_outcome` 과 같은 규칙이다 — 마커를 읽지 않고(그 읽기가 터졌을 수 있다) 반복도
        만들지 않는다. 그사이 수용된 취소는 이긴다(본 경로의 `outcome_for` 와 같다)."""
        try:
            job = self.store.get_job(job.id) or job
        except Exception:  # noqa: BLE001 — 저장소가 터졌으면 claim 때 본 잡으로 닫는다
            pass
        if result.lost:
            return LOST, *outcome.summary("server_stopped_while_running")
        if result.cancelled or job.state == CANCELLING:
            return CANCELLED, *cancel_outcome(job)
        if result.timed_out:
            return TIMED_OUT, *outcome.summary("timed_out", seconds=job.timeout_seconds)
        if result.rc == 0:
            return SUCCEEDED, None, None, {}
        if result.rc is None:
            return FAILED, *outcome.summary("worker_error", detail="no exit code")
        return FAILED, *outcome.exit_summary(result.rc, None, (), ())

    # ── 실행 ────────────────────────────────────────────────────────────────

    def _paths(self, job: Job) -> tuple[Path, Path, Path]:
        data = self.config.data_dir
        job_dir = data / "jobs" / str(job.id)
        workspace = data / "workspaces" / str(job.id)
        return job_dir, workspace, job_dir / "log.txt"

    def _collect_artifacts(
        self, job: Job, preset: Preset, workspace: Path, result: Any
    ) -> CollectResult | None:
        """산출물을 모아 `artifacts/<id>/bundle.tar` 에 설치한다. 없으면 None(행을 안 만든다).

        **오류는 여기서 잡는다.** 바깥 워커 예외 경로로 새면 잡이 실패하고 레인이 `down` 이 된다 —
        산출물 때문에 그러면 안 된다(명세 §5).
        """
        policy = artifact_policy(self.config, preset)
        # 예정 종료 상태로 판정한다 — 수집은 종료를 커밋하기 **전에** 일어난다(M5e §5).
        state = art.prospective_state(
            result.rc, cancelled=result.cancelled, timed_out=result.timed_out
        )
        if not policy.collects_for(state):
            return None
        data = self.config.data_dir
        staging = data / "artifacts" / ".staging" / f"{job.id}.{secrets.token_hex(8)}"
        try:
            staging.mkdir(parents=True, exist_ok=True)
            self.store.start_collect(job.id, policy, self.now_fn())
            # 취소·타임아웃 뒤에는 짧은 예산만 쓴다 — 서버가 미확인 취소를 곧 닫는다(§5)
            forced = result.cancelled or result.timed_out
            out = collect(
                workspace,
                policy,
                staging,
                now_fn=self.now_fn,
                budget_seconds=policy.cancel_timeout_seconds if forced else None,
            )
            return self._install_bundle(job, out)
        except Exception as e:  # noqa: BLE001 — 수집 실패가 잡을 죽이지 않는다
            self._note(f"artifacts: job {job.id}: {type(e).__name__}")
            return CollectResult(
                state=art.FAILED,
                reason_code="collect_failed",
                detail={"error": type(e).__name__},
            )
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _note(self, msg: str) -> None:
        """워커에는 로그 통로가 없다 — 산출물 사정은 잡의 묶음 행에 남는다(§3). 여기선 흘린다."""

    def _install_bundle(self, job: Job, out: CollectResult) -> CollectResult:
        """스테이징의 tar 를 `artifacts/<id>/` 로 옮긴다. 전체 상한을 넘으면 버린다(§8)."""
        if out.state != art.READY or out.bundle_path is None:
            return out
        limit = self.config.server.artifact_storage_max_bytes
        if not self.store.reserve_bundle_bytes(job.id, out.bundle_bytes, limit, self.now_fn()):
            return CollectResult(
                state=art.DROPPED,
                skipped_count=out.skipped_count,
                reason_code="storage_full",
                reason_args={"limit": limit},
            )
        dest = self.config.data_dir / "artifacts" / str(job.id)
        dest.mkdir(parents=True, exist_ok=True)
        out.bundle_path.replace(dest / "bundle.tar")
        return replace(out, bundle_path=dest / "bundle.tar")

    def _close_cancelled_before_start(self, job: Job, *, hold_cause: str | None) -> None:
        """`cancelling` 인 잡을 프로세스 없이 `cancelled` 로 — preflight 가 취소를 덮지 않게
        (M5l S4). 그새 다른 종료 상태가 됐다면 아무것도 하지 않는다(`finish` 가 거절한다).
        `hold_cause` 는 부르는 쪽이 러너의 `group_gone` 으로 정했다(`_hold_cause`). 기본값이 없다 —
        판단을 건너뛴 호출이 보이도록(P3 3라운드 LOW)."""
        current = self.store.get_job(job.id) or job
        if current.state != CANCELLING:
            return
        text, code, args = cancel_outcome(current)
        if (
            self.store.finish(
                job.id,
                CANCELLED,
                now=self.now_fn(),
                exit_code=None,
                summary=text,
                summary_code=code,
                summary_args=args,
                only_from=(CANCELLING,),
                hold_cause=hold_cause,
            )
            and hold_cause is not None
        ):
            self._hold_created(job.id)

    def _fail_before_start(
        self, job: Job, code: str, /, *, hold_cause: str | None, **args: Any
    ) -> None:
        """프로세스가 뜨기 전에 끝난 잡을 닫는다 — **코드와 함께**, 그리고 취소에 진다.

        코드 없이 닫으면 「테스트가 깨졌다」와 「스냅샷을 못 펼쳤다」가 화면에서 같은 모양이 되어
        사람이 엉뚱한 것을 고치러 간다 — 그게 이 함수가 생긴 이유다(F2b). 시작 전 실패는
        `outcome.PREFLIGHT_CODES` 전부인데, 한 자리로 모으지 않으면 그중 하나만 코드를 다는
        오늘 같은 상태로 다시 갈라진다.

        `only_from` 이 없으면 자재화 중에 **수용된 취소를 이 실패가 덮는다**: 취소는 `git fetch` 를
        끊지 못하므로 「5분째라 취소했는데 fetch 가 시간 초과로 끝난」 잡이 사람이 멈춘 잡이 아니라
        실패로 남는다. 프로세스는 뜨지 않았으니 사용자의 취소가 이겨야 한다(M5l S4 와 같은 경주).

        서버가 만든 코드이므로 라벨(`failed_step`·`last_step`)도 대장 행도 남기지 않는다
        (M5h 불변식) — 스크립트가 선언한 실패가 아니다.

        `hold_cause` 는 러너가 띄운 뒤 시작하지 못한 표식 잡(감독자 실패 · 관찰자 실패)의 홀드다
        (`_hold_cause`). 띄우기 전의 실패는 `_hold_cause(job, True)`(None)다. 기본값이 없다 —
        판단을 건너뛴 호출이 보이도록(P3 3라운드 LOW).
        """
        text, summary_code, clean = outcome.summary(code, **args)
        closed = self.store.finish(
            job.id,
            FAILED,
            now=self.now_fn(),
            exit_code=None,
            summary=text,
            summary_code=summary_code,
            summary_args=clean,
            only_from=(RUNNING,),
            hold_cause=hold_cause,
        )
        if closed and hold_cause is not None:
            self._hold_created(job.id)
        if not closed:
            # 검사와 finish 사이에 `cancelling` 이 됐다 — 취소가 이긴다. 프로세스는 없었으니
            # 여느 취소처럼 요청자 이름으로 닫는다. 이 대체 경로가 없으면 잡은 종료 상태에 못 가고
            # `running` 으로 영영 남는다.
            # mutcheck: local-fail-race-hold-dropped
            self._close_cancelled_before_start(job, hold_cause=hold_cause)

    @staticmethod
    def _append_log(log_path: Path, line: str) -> None:
        """자재화 단계(프로세스가 뜨기 전)의 줄을 잡 로그에 남긴다. 실패해도 잡을 막지 않는다."""
        try:
            with log_path.open("ab") as fh:
                fh.write(line.encode("utf-8", errors="replace") + b"\n")
        except OSError:
            pass

    def _materialize(self, job: Job, preset: Preset, workspace: Path, log_path: Path) -> None:
        job_dir = self.config.data_dir / "jobs" / str(job.id)
        if job.source.mode == MODE_TREE:
            manifest_path = job_dir / "manifest.json"
            tar_path = job_dir / "tree.tar.gz"
            if manifest_path.is_file():  # M5 캐시 업로드
                assemble_from_manifest(manifest_path, self.config.data_dir / "blobs", workspace)
            elif tar_path.is_file():
                extract_tree(tar_path, workspace)
            else:
                raise MaterializeError("snapshot_missing")
            return
        repo = self.config.repo(job.source.repo)
        if repo is None:
            raise MaterializeError("repo_missing", repo=job.source.repo or preset.repo)
        prepare_git_ref(
            job,
            workspace,
            repo_name=repo.name,
            repo_url=repo.url,
            credential=repo.credential,
            mirror=self.config.data_dir / "mirrors" / repo.name,
            timeout=self.config.server.git_fetch_timeout_seconds,
            log=lambda line: self._append_log(log_path, line),
        )

    def _record_definition(self, job: Job, preset: Any) -> None:
        """그 잡이 실제로 띄우는 프리셋의 정의 해시를 사건으로 남긴다(M11 결정 635). claim 때가
        아니라 여기서 — claim 과 이 줄 사이의 reload 가 바꾼 argv 를 그대로 본다. 못 남겨도 잡은
        돈다(정의가 없으니 그 잡은 재사용되지 않는다)."""
        try:
            ran = ran_preset(preset, job)  # 제출 때 얼린 시간 제한 · 저장소로 돈다
            repo = self.config.repo(ran.repo) if ran.repo else None
            self.store.record_definition(
                job.id, definition_hash(ran, repo.url if repo else None), self.now_fn()
            )
        except Exception:  # noqa: BLE001, S110 — 위 docstring
            pass

    def execute(self, job: Job) -> None:
        self._launched = False
        self._result = None
        job_dir, workspace, log_path = self._paths(job)
        job_dir.mkdir(parents=True, exist_ok=True)
        preset = self.config.preset(job.preset)
        if preset is None:
            # 잡이 큐에 있는 사이 설정에서 프리셋이 사라졌다 — 프리셋 하나를 지우고 재기동하면 그
            # 프리셋의 대기 잡이 한꺼번에 이렇게 죽는다. 코드가 있어야 「게이트가 깨진 게 아니라
            # 방금 한 편집 때문」임을 세어서 말할 수 있다. 문장은 예전과 글자까지 같다.
            # 띄운 적 없다 — 그룹이 없다는 것이 확인됐다(§4.12 확인 표 1행)
            gone = True
            self._fail_before_start(
                job, "preset_missing", hold_cause=self._hold_cause(job, gone), preset=job.preset
            )
            return
        self._record_definition(job, preset)
        # 릴리스 프로파일이 있는 저장소의 프리셋: 비밀 폴더를 `<secrets_dir_env>` 로 넘기고(폴더가
        # 있을 때만) value 비밀은 stdout 에서 지운다(계약 §4 「Job stdout is masked」).
        extra_env, mask = job_secrets(self.config, preset)
        spec = RunSpec(
            job_id=job.id,
            preset_name=preset.name,
            argv=tuple(preset.argv),
            env={**preset.env, **extra_env},
            mask=mask,
            env_passthrough=tuple(preset.env_passthrough),
            requires=tuple(preset.requires),
            timeout_seconds=job.timeout_seconds,
            inputs=job.inputs,
            requester_label=job.requester.label,
            source=job.source,
            workspace=workspace,
            log_path=log_path,
            grace_seconds=self.config.server.grace_seconds,
            # claim 이 얼린 표식(M5t-b 결정 257 · F76). 감독자 아래에서 돌고 서버가 죽으면
            # 감독자가 그룹을 끊는다(결정 331). 재기동 홀드는 `recover_on_start` 가 건다
            irreversible=job.irreversible is True,
        )
        observer = _LocalObserver(self, job)
        try:
            result = run_job(
                spec,
                observer,
                now_fn=self.now_fn,
                environ=self.environ,
                materialize=lambda _spec: self._materialize(job, preset, workspace, log_path),
            )
        except RequiredToolMissing as e:
            # 최종 환경에 도구가 없다 — 프로세스는 뜨지 않았다(M5j G4 · 결정 85). 서버가 만든
            # 코드라 라벨(`failed_step`·`last_step`)도 대장 행도 없다(M5h 불변식). 인자는 이름
            # 하나뿐이다 — PATH 와 경로는 상태에 싣지 않는다(PLAN 「보안」).
            # 띄운 적 없다 — 그룹이 없다는 것이 확인됐다
            gone = True
            self._fail_before_start(
                job, "tool_missing", hold_cause=self._hold_cause(job, gone), tool=e.public_name
            )
            if not self.config.server.keep_workspace_on_failure:
                shutil.rmtree(workspace, ignore_errors=True)
            return
        except (MaterializeError, RunnerError) as e:
            if isinstance(e, MaterializeError) and e.code == "blob_missing" and e.key:
                # 표엔 있는데 파일이 없다 — 행을 지워야 다음 제출에서 세션이 그 파일을 올린다(자가
                # 치유).
                self.store.delete_blobs([e.key])
                self._append_log(
                    log_path,
                    f"[rcm] blob row dropped (no file) — resubmit uploads it: {e.key[-7:]}",
                )
            # 워크스페이스를 못 만들었거나 프로세스를 못 띄웠다 — 잡의 테스트가 깨진 것이 아니고,
            # 둘은 고칠 곳이 다르다(스냅샷·레포 vs 프리셋의 `argv`). 예외가 **코드**를 들고 오므로
            # 여기서 문구를 만들지 않는다: 문구를 만들던 시절 `argv[0]` 의 절대 경로와 git stderr
            # 가 토큰 없이 읽히는 `/api/status` 로 나갔다(PLAN 「보안」). 원문은 잡 로그에만 —
            # 로그를 못 연 경우(`log_unavailable`)는 여기서도 못 쓴다(같은 파일이다).
            if e.log:
                self._append_log(log_path, f"[rcm] {e.log}")
            # 띄운 뒤의 `RunnerError`(감독자가 시작하지 못함)는 러너가 정한 `group_gone` 을 싣는다.
            # 띄우기 전이면(자재화 · 로그 · `spawning` 전) 그룹은 없다
            gone = getattr(e, "group_gone", None) if self._launched else True
            self._fail_before_start(
                job, e.code, hold_cause=self._hold_cause(job, gone), **e.args_public
            )
            return
        self._result = result
        # 워크스페이스를 지우기 **전에**, 그리고 종료를 커밋하기 **전에** 모은다(명세 §5).
        # 다음 시도가 있을 시도(M5s)는 모으지 않는다 — 보관과 묶음은 사슬의 마지막 시도에서만
        # 만든다(결정 228). 12번 반복이 묶음 12개가 되지 않게
        forced = result.cancelled or result.timed_out or result.lost
        retrying = (
            not forced and job.retries_on(result.rc) and job.attempt < (job.retry_max_attempts or 0)
        )
        bundle = None if retrying else self._collect_artifacts(job, preset, workspace, result)
        markers = self.store.markers(job.id)
        job_now = self.store.get_job(job.id) or job
        # 수집하는 동안 수용된 취소가 이긴다 — `outcome_for` 도 `finish` 도 자동으로 안 해 준다.
        cancelled = result.cancelled or job_now.state == CANCELLING
        oc = outcome_for(
            job_now,
            markers,
            started=result.started,
            finished=result.finished,
            rc=result.rc,
            cancelled=cancelled,
            timed_out=result.timed_out,
            lost=result.lost,
        )
        hold_cause = self._hold_cause(job, result.group_gone)
        closed = self.store.finish(
            job.id,
            oc.state,
            now=result.finished,
            exit_code=result.rc,
            summary=oc.summary,
            summary_code=oc.code,
            summary_args=oc.args,
            failed_step=oc.failed_step,
            last_step=oc.last_step,
            fail_names=oc.fail_names,
            fail_truncated=oc.fail_truncated,
            bundle=bundle,
            ttl_hours=self.config.server.artifact_retention_hours,
            hold_cause=hold_cause,
        )
        if closed and hold_cause is not None:
            self._hold_created(job.id)
        if not closed and oc.state == RETRIED:
            # `retried` 는 `running` 에서만 간다(M5s 결정 225) — 그 사이 취소가 들어왔다. 취소가
            # 이기고 다음 시도는 없다. 프로세스는 이미 끝났으니 여느 취소처럼 요청자 이름으로 닫는다
            # 표식 잡은 반복하지 않으므로(`Job.retries_on`, P6-2 #1) 여기의 hold_cause 는 늘
            # None 이다 — 그래도 러너가 정한 값을 그대로 넘긴다
            self._close_cancelled_before_start(job, hold_cause=hold_cause)
        final_state = oc.state
        if closed and oc.state == RETRIED:
            # 출시 권한이 거둬졌으면 `finish` 가 다음 시도 대신 `cancelled` 로 닫았다(M19 결정
            # 816). 보존은 실제 끝 상태로 정한다 — 끝난 잡의 상태는 다시 바뀌지 않는다
            final = self.store.get_job(job.id)
            final_state = final.state if final is not None else oc.state
        # ── 정리 ──
        # 반복할 시도의 워크스페이스는 남기지 않는다(M5s §4.2) — 실패가 아니고, 12번이면 12개다
        keep = (
            final_state not in (SUCCEEDED, RETRIED) and self.config.server.keep_workspace_on_failure
        )
        if not keep:
            shutil.rmtree(workspace, ignore_errors=True)


def artifact_policy(config: ServerConfig, preset: Preset) -> art.ArtifactPolicy:
    """그 잡에 얼리는 정책 — 프리셋의 글롭 + 서버의 잡당 상한(명세 §9)."""
    s = config.server
    return art.ArtifactPolicy(
        globs=tuple(preset.artifacts),
        max_bytes=s.max_artifact_bytes,
        max_files=s.max_artifact_files,
        timeout_seconds=s.artifact_timeout_seconds,
        cancel_timeout_seconds=s.artifact_cancel_timeout_seconds,
        collect_on=preset.artifacts_on,
    )


class _LocalObserver:
    """로컬 워커의 관찰자 — phase·마커·last_output 을 DB 에 직접 쓴다(오늘의 `_pump` 규칙)."""

    def __init__(self, worker: Worker, job: Job):
        self.worker = worker
        self.job = job
        self._last_output_write: datetime | None = None

    def phase(self, phase: str) -> None:
        now = self.worker.now_fn()
        self.worker.store.set_phase(self.job.id, phase)
        self.worker.store.set_last_output(self.job.id, now)
        self._last_output_write = now
        self.worker._changed(self.job.id)  # materializing → executing

    def output(self, data: bytes) -> None:
        now = self.worker.now_fn()
        for raw in data.split(b"\n"):
            if not raw:
                continue
            parsed = parse_marker(raw.decode("utf-8", errors="replace"))
            if parsed is None:
                continue
            self.worker.store.add_marker(self.job.id, parsed[0], parsed[1], now)
            if self.worker.on_marker is not None:
                try:
                    self.worker.on_marker(self.job.id, parsed[0], parsed[1])
                except Exception:  # noqa: BLE001
                    pass
            self.worker._changed(self.job.id)
        last = self._last_output_write
        if last is None or (now - last).total_seconds() >= 1.0:
            self.worker.store.set_last_output(self.job.id, now)
            self._last_output_write = now

    def should_cancel(self) -> bool:
        current = self.worker.store.get_job(self.job.id)
        return current is not None and current.state == CANCELLING

    def should_stop(self) -> bool:
        return self.worker._shutting_down

    def spawning(self) -> None:
        """러너가 Popen 직전 확인을 지났다 — 여기부터는 그룹이 있을 수 있다(§4.12)."""
        self.worker._launched = True  # mutcheck: local-launch-not-marked


def start_workers(
    store: Store,
    config: ServerConfig,
    *,
    wake: threading.Event,
    stop: threading.Event,
    on_change: Callable[[int], None] | None = None,
    on_marker: Callable[[int, str, str], None] | None = None,
    now_fn: Callable[[], datetime] = _utcnow,
    admit: Callable[[int, datetime, Callable[[], Job | None]], Any] | None = None,
    claimant: Callable[[datetime], Any] | None = None,
    on_hold: Callable[[int], None] | None = None,
) -> list[Worker]:
    workers = [
        Worker(
            lane,
            store,
            config,
            wake=wake,
            stop=stop,
            on_change=on_change,
            on_marker=on_marker,
            now_fn=now_fn,
            admit=admit,
            claimant=claimant,
            on_hold=on_hold,
        )
        for lane in range(1, config.server.lanes + 1)
    ]
    for w in workers:
        w.start()
    return workers


__all__ = [
    "Worker",
    "start_workers",
    "tail_lines",
    "format_limit",
    "outcome_for",
    "Outcome",
    "MAX_LINE_BYTES",
    "POLL_SECONDS",
    "READ_CHUNK",
]
