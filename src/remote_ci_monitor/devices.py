"""연결된 기기의 목록(`GET /api/devices`) — docs/m5z-workplan.md §4.1 · §4.2.

`App` 이 이 믹스인을 상속한다. 줄 하나는 토큰 하나다. 토큰 표와 `workers` 표를 합치고 그 기기에 맡긴
작업과 열린 홀드를 붙인다. 관리자만 읽는다(라우트가 본다).

읽다가 난 오류는 삼키지 않는다. 빈 목록은 「연결된 기기가 없다」는 뜻이라 모르는 것을 그렇게 적으면
안 된다(PLAN.md 「fail-open 금지」). 라우트가 5xx 를 낸다.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from remote_ci_monitor.config import disconnect_grace
from remote_ci_monitor.core import devices as core
from remote_ci_monitor.core.model import (
    BUSY_STATES,
    DEFAULT_POOL,
    SCHEDULED_STATES,
    TOKEN_CLIENT,
    TOKEN_WORKER,
    WAITING_STATES,
    Job,
)
from remote_ci_monitor.core.status import iso
from remote_ci_monitor.store import TokenInfo, WorkerRow

if TYPE_CHECKING:
    from remote_ci_monitor.config import ServerConfig
    from remote_ci_monitor.store import Store

#: 응답 `v` — 두 라우트가 함께 쓴다
DEVICES_VERSION = 1
#: 아직 끝나지 않은 작업. 예약(`scheduled`)은 활성 집합 밖이라 따로 더한다
UNFINISHED_STATES = BUSY_STATES | WAITING_STATES | SCHEDULED_STATES


@dataclass(frozen=True)
class _Snapshot:
    """한 순간의 DB — 목록의 줄이 서로 다른 순간을 섞어 말하지 않게 한 트랜잭션에서 읽는다."""

    tokens: list[TokenInfo]
    workers: dict[str, WorkerRow]
    sessions: dict[str, str | None]
    jobs: list[Job]
    holds: list[dict[str, Any]]
    waiting: dict[str, int]
    marks: dict[str, str]


class DevicesMixin:
    """`App` 에 섞이는 기기 규칙. 아래 속성과 메서드는 `App` 과 다른 믹스인이 준다."""

    if TYPE_CHECKING:
        store: Store
        config: ServerConfig

        def now_fn(self) -> datetime: ...
        def mono_fn(self) -> float: ...
        def heard_at(self, key: str) -> float: ...
        def worker_alive(self, row: WorkerRow, now: datetime) -> bool: ...
        def session_heard(self, row: WorkerRow, session: str | None, now: datetime) -> bool: ...
        def hold_of(self, lane: int, worker: str | None, now: datetime) -> Any: ...
        def _has_local_lanes(self) -> bool: ...

    # ── 목록 ────────────────────────────────────────────────────────────────

    def devices_doc(self) -> dict[str, Any]:
        """`GET /api/devices` 의 본문. 이름 순이다."""
        now = self.now_fn()
        return {
            "v": DEVICES_VERSION,
            "generated_at": iso(now),
            "devices": self._device_rows(now),
        }

    def _device_rows(self, now: datetime) -> list[dict[str, Any]]:
        snap = self._device_snapshot()
        rows = []
        for token in sorted(snap.tokens, key=lambda t: t.name):
            if core.is_listed(
                token.name,
                token.kind,
                revoked=token.revoked_at is not None,
                registered=token.name in snap.workers,
            ):
                rows.append(self._device_row(token, snap, now))
        return rows

    def _device_snapshot(self) -> _Snapshot:
        store = self.store
        with store.read_snapshot():
            # `_workers()` 는 예외를 삼켜 「등록된 워커 없음」으로 만든다(F38) — 쓰지 않는다
            rows = store.list_workers()  # mutcheck: devices-read-failure-empty
            return _Snapshot(
                tokens=store.list_tokens(),
                workers={w.name: w for w in rows},
                sessions={w.name: store.current_session(w.name) for w in rows},
                jobs=store.list_jobs_by_state(sorted(UNFINISHED_STATES)),
                holds=store.open_holds(),
                waiting=store.waiting_by_pool(),
                marks=store.removal_marks(),
            )

    def _device_row(self, token: TokenInfo, snap: _Snapshot, now: datetime) -> dict[str, Any]:
        name = token.name
        is_worker = token.kind == TOKEN_WORKER
        worker = snap.workers.get(name) if is_worker else None
        busy = [j for j in snap.jobs if j.state in BUSY_STATES and j.worker_name == name]
        targeted = [
            j
            for j in snap.jobs
            if j.state not in BUSY_STATES
            and j.target_worker == name  # mutcheck: device-targeted-any-worker
        ]
        requested = (
            [j for j in snap.jobs if j.requester.name == name] if token.kind == TOKEN_CLIENT else []
        )
        mark = core.live_mark(snap.marks.get(name), token.created_at) if is_worker else None
        state = None
        if is_worker:
            state = core.worker_state(
                removing=mark is not None,
                revoked=token.revoked_at is not None,
                registered=worker is not None,
                alive=worker is not None and self.worker_alive(worker, now),
                busy=bool(busy),
                held=worker is not None and self._all_lanes_held(worker, now),
            )
        return {
            "name": name,
            "kind": token.kind,
            "state": state,
            "pool": worker.pool if worker is not None else token.pool,
            "bound_pool": token.pool,
            "paired": token.pair_id is not None,
            "paired_host": token.paired_host,
            "connected_at": core.connected_at_text(token.created_at),
            "last_seen_at": iso(worker.last_seen_at) if worker is not None else None,
            # 모르는 레인 수는 null 이다. 0 은 「레인이 없다」는 뜻이다
            "lanes": worker.lanes if worker is not None else None,
            "jobs": [self._device_job(j) for j in busy],
            "targeted": [self._device_job(j) for j in targeted],
            "requested": [self._device_job(j) for j in requested],
            "holds": [
                {"job_id": h["job_id"], "group": h["group"]}
                for h in snap.holds
                if h["worker"] == name
            ],
            "pool_waiting": self._pool_waiting(worker, snap.workers.values(), snap.waiting),
            "closes_in_seconds": self._closes_in(token, worker, snap.sessions.get(name), busy, now),
            "removing": {"by": mark.get("by"), "at": mark.get("at")} if mark is not None else None,
        }

    def _device_job(self, job: Job) -> dict[str, Any]:
        return {
            "id": job.id,
            "preset": job.preset,
            "state": job.state,
            "requester": job.requester.label,  # 큐와 잡 화면이 보이는 그 글
            "joiners": len(job.joiners),
            "irreversible": self._device_job_irreversible(job),
        }

    def _device_job_irreversible(self, job: Job) -> bool:
        """시작할 때 얼린 값이 정본이고 기다리는 작업은 지금 설정의 표식을 본다.

        얼린 값 없이 도는 작업(옛 판에서 시작함)은 프리셋이 설정에 없으면 참이다. 홀드를 거는 판정
        (`store._is_irreversible_row`)과 같은 닫힌 쪽이다."""
        if job.irreversible is not None:
            return job.irreversible
        if job.preset in self.store.irreversible:
            return True
        known = self.store.known_presets
        return job.state in BUSY_STATES and known is not None and job.preset not in known

    def _all_lanes_held(self, worker: WorkerRow, now: datetime) -> bool:
        lanes = range(1, worker.lanes + 1)
        return all(self.hold_of(lane, worker.name, now)[0] is not None for lane in lanes)

    def _pool_waiting(
        self, worker: WorkerRow | None, workers: Iterable[WorkerRow], waiting: Mapping[str, int]
    ) -> int | None:
        """이 기기를 지우면 받을 워커가 없어지는 작업 수. 풀의 마지막 워커가 아니면 None."""
        if worker is None:
            return None
        if sum(1 for w in workers if w.pool == worker.pool) != 1:
            return None
        if worker.pool == DEFAULT_POOL and self._has_local_lanes():
            return None
        return waiting.get(worker.pool, 0)

    def _closes_in(
        self,
        token: TokenInfo,
        worker: WorkerRow | None,
        session: str | None,
        busy: list[Job],
        now: datetime,
    ) -> int | None:
        """취소가 닿지 않는 작업이 끊김 유예로 닫힐 때까지 남은 초 가운데 가장 긴 것(§4.2).

        취소는 heartbeat 의 답으로 간다. 그래서 토큰이 살아 있고 현재 세션이 들리면 그 세션이 맡은
        작업에만 닿는다. 앞 세션의 작업은 기기가 들려도 자기 유예를 기다린다(F36)."""
        reached = None
        if token.revoked_at is None and worker is not None:
            reached = session if self.session_heard(worker, session, now) else None
        mono = self.mono_fn()
        default = disconnect_grace(self.config.server)
        left: list[float] = []
        for job in busy:
            # mutcheck: device-old-session-grace-hidden
            if reached is not None and job.worker_session_id == reached:
                continue
            key = job.worker_session_id or f"legacy:{job.worker_name}"
            grace = job.disconnect_grace_seconds or default
            left.append(grace - (mono - self.heard_at(key)))
        if not left:
            return None
        # 올림 — 화면이 말한 초보다 늦게 닫히지 않는다. 부동소수 찌꺼기는 먼저 깎는다
        return max(0, math.ceil(round(max(left), 3)))


__all__ = ["DEVICES_VERSION", "DevicesMixin"]
