"""연결된 기기의 목록과 삭제 — `GET /api/devices` · `POST /api/devices/remove`
(docs/m5z-workplan.md §4.1~§4.7).

`App` 이 이 믹스인을 상속한다. 줄 하나는 토큰 하나다. 토큰 표와 `workers` 표를 합치고 그 기기에 맡긴
작업과 열린 홀드를 붙인다. 두 라우트 모두 관리자만 쓴다(라우트가 본다).

삭제는 두 걸음이다. 요청이 삭제 표시를 쓰고 작업을 취소하면, 작업이 모두 닫힌 뒤에 마무리가 토큰을
폐기하고 행을 지운다. 마무리는 요청 안에서 한 번 하고 그 뒤로는 janitor 가 5초마다 한다. 표시가 DB
에 있으므로 서버가 다시 떠도 이어진다.

읽다가 난 오류는 삼키지 않는다. 빈 목록은 「연결된 기기가 없다」는 뜻이라 모르는 것을 그렇게 적으면
안 된다(PLAN.md 「fail-open 금지」). 라우트가 5xx 를 낸다.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Callable, Iterable, Mapping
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
from remote_ci_monitor.remote_workers import database_busy
from remote_ci_monitor.store import (
    REMOVAL_CHANGED,
    REMOVAL_DONE,
    REMOVAL_GONE,
    REMOVAL_REVOKED,
    REMOVAL_RUNNING,
    REMOVAL_STALE,
    RemovalStep,
    TokenInfo,
    WorkerRow,
)

if TYPE_CHECKING:
    import threading

    from remote_ci_monitor.config import ServerConfig
    from remote_ci_monitor.store import Store

#: 삭제 본문의 키 — 셋 모두 있어야 하고 다른 키는 받지 않는다
REMOVAL_KEYS = frozenset({"name", "connected_at", "jobs"})
BAD_REQUEST = "bad_device_request"
NO_SUCH_DEVICE = "no_such_device"
DEVICE_CHANGED = "device_changed"
#: 409 의 글 둘. 첫 단계에서 막히면 아무것도 바뀌지 않았다. 첫 단계가 앞 연결의 작업을 취소한 뒤에
#: 같은 이름이 다시 연결됐으면 그렇게 말할 수 없다
UNCHANGED = "the device changed since it was shown, nothing was removed"
OVERTAKEN = (
    "the device was connected again while it was being removed. The new connection was not removed,"
    " but jobs of the earlier one may already be cancelled"
)

#: 응답 `v` — 두 라우트가 함께 쓴다
DEVICES_VERSION = 1
#: 아직 끝나지 않은 작업. 예약(`scheduled`)은 활성 집합 밖이라 따로 더한다
UNFINISHED_STATES = BUSY_STATES | WAITING_STATES | SCHEDULED_STATES


def _api_error(status: int, message: str, **extra: Any) -> Exception:
    from remote_ci_monitor.server import ApiError  # 순환 import 를 피한다

    return ApiError(status, message, **extra)


def _removal_body(body: Any) -> tuple[str, str, list[int]]:
    """삭제 본문 → (이름, connected_at, 작업 번호들). 다른 모양이면 400(§4.3)."""
    bad = _api_error(
        400,
        "the body must be {name, connected_at, jobs} as the device list shows them",
        code=BAD_REQUEST,
    )
    if not isinstance(body, dict) or set(body) != REMOVAL_KEYS:
        raise bad
    name, connected_at, jobs = body["name"], body["connected_at"], body["jobs"]
    if not isinstance(name, str) or not name:
        raise bad
    try:
        name.encode("utf-8")  # 짝 없는 서로게이트는 DB 에 물을 수 없다
    except UnicodeEncodeError:
        raise bad from None
    if not core.is_connected_at(connected_at):  # mutcheck: device-removal-token-optional
        raise bad
    if not isinstance(jobs, list) or any(type(j) is not int for j in jobs):
        raise bad
    return name, connected_at, jobs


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
    #: 부모가 죽어 `verify_token` 이 401 로 답하는 브라우저 토큰(M8). 행의 `revoked_at` 은 그대로다
    dead: frozenset[str] = frozenset()


class DevicesMixin:
    """`App` 에 섞이는 기기 규칙. 아래 속성과 메서드는 `App` 과 다른 믹스인이 준다."""

    if TYPE_CHECKING:
        store: Store
        config: ServerConfig
        wake: threading.Event
        _lock: threading.Lock
        _removal_errors: dict[str, tuple[str, str]]

        def now_fn(self) -> datetime: ...
        def mono_fn(self) -> float: ...
        def heard_at(self, key: str) -> float: ...
        def worker_alive(self, row: WorkerRow, now: datetime) -> bool: ...
        def session_heard(self, row: WorkerRow, session: str | None, now: datetime) -> bool: ...
        def hold_of(self, lane: int, worker: str | None, now: datetime) -> Any: ...
        def _has_local_lanes(self) -> bool: ...
        def forget_report(self, worker: str) -> None: ...
        def log(self, msg: str) -> None: ...
        def record_error(self, msg: str, *, detail: str | None = None) -> None: ...
        def _publish_job(self, job: Job | None, job_id: int) -> None: ...
        def _publish_server(self) -> None: ...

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
                revoked=token.revoked_at is not None or token.name in snap.dead,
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
                dead=store.dead_browser_tokens(),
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

    # ── 삭제 ────────────────────────────────────────────────────────────────

    def remove_device(
        self, read_body: Callable[[], Any], admin: TokenInfo
    ) -> tuple[int, dict[str, Any]]:
        """`POST /api/devices/remove` — (HTTP 상태, 본문). 관리자인지는 라우트가 먼저 봤다(§4.3)."""
        name, connected_at, shown = _removal_body(self._read_removal(read_body))
        now = self.now_fn()
        try:
            begun = self.store.begin_device_removal(
                name,
                connected_at=connected_at,
                shown=shown,
                by=admin.name,
                now=now,
                grace_seconds=self.config.server.grace_seconds,
            )
        except sqlite3.OperationalError as e:
            busy = database_busy(e)  # 바쁨만 일시 오류다. 아무것도 바뀌지 않았다
            if busy is None:
                raise
            raise busy from e
        if begun.outcome == REMOVAL_GONE:
            raise _api_error(404, "no such device", code=NO_SUCH_DEVICE)
        if begun.outcome == REMOVAL_CHANGED:
            raise self._device_changed(name, now)
        if begun.outcome == REMOVAL_RUNNING:
            return 202, self._removing(name, begun.busy, ())
        # 보통의 취소가 하는 발행이다(F42). 마무리를 기다리지 않는다
        self._publish_removal((*begun.cancelled, *begun.stopping))
        if begun.outcome == REMOVAL_REVOKED:
            self.log(f"device {name}: removed by {admin.name} (client token revoked)")
            return 200, self._removed(name, ())
        jobs = ", ".join(f"#{i}" for i in begun.busy) or "none"
        self.log(f"device {name}: removal started by {admin.name}, running jobs: {jobs}")
        done = self._finish_removal(name)
        if done is not None and done.outcome == REMOVAL_DONE:
            return 200, self._removed(name, (*begun.cancelled, *done.cancelled))
        # 요청과 마무리 사이에 janitor 가 먼저 끝냈거나 같은 이름이 다시 연결됐을 수 있다. 지금의
        # 토큰과 표시로 답한다 — 지우고 있지 않은 기기를 202 로 답하지 않는다
        with self.store.read_snapshot():
            token, marks = self.store.token_row(name), self.store.removal_marks()
        replaced = token is not None and core.connected_at_text(token.created_at) != connected_at
        if replaced:  # mutcheck: device-removal-false-202
            # mutcheck: device-removal-overtaken-says-nothing
            raise self._device_changed(name, now, OVERTAKEN)
        if name not in marks:
            return 200, self._removed(name, begun.cancelled)
        # 기다리는 작업이 있거나 마무리가 실패했다(janitor 가 다시 한다)
        return 202, self._removing(name, begun.busy, begun.cancelled)

    @staticmethod
    def _read_removal(read_body: Callable[[], Any]) -> Any:
        """본문을 읽는다. JSON 이 아닌 글, 너무 깊은 글, 파이썬이 읽지 않는 자릿수의 정수도 「본문이
        이 모양이 아니다」다(400)."""
        from remote_ci_monitor.server import ApiError  # 순환 import 를 피한다

        try:
            return read_body()
        except (RecursionError, ValueError):
            raise _api_error(400, "body is not valid JSON", code=BAD_REQUEST) from None
        except ApiError as e:
            if e.status != 400:
                raise
            raise _api_error(400, e.message, code=BAD_REQUEST) from None

    def _device_changed(self, name: str, now: datetime, message: str = UNCHANGED) -> Exception:
        """409 — 화면이 새 줄로 다시 묻게 지금 값을 싣는다. 그사이 줄이 없어졌으면 404 다."""
        row = next((r for r in self._device_rows(now) if r["name"] == name), None)
        if row is None:
            return _api_error(404, "no such device", code=NO_SUCH_DEVICE)
        return _api_error(409, message, code=DEVICE_CHANGED, device=row)

    @staticmethod
    def _removed(name: str, cancelled: Iterable[int]) -> dict[str, Any]:
        return {
            "v": DEVICES_VERSION,
            "name": name,
            "state": "removed",
            "cancelled": sorted(cancelled),
        }

    @staticmethod
    def _removing(name: str, busy: Iterable[int], cancelled: Iterable[int]) -> dict[str, Any]:
        return {
            "v": DEVICES_VERSION,
            "name": name,
            "state": "removing",
            "cancelling": sorted(busy),
            "cancelled": sorted(cancelled),
        }

    def _publish_removal(self, job_ids: Iterable[int]) -> None:
        changed = list(job_ids)
        for job_id in changed:
            self._publish_job(None, job_id)  # mutcheck: device-removal-not-published
        if changed:
            self.wake.set()

    def _finish_removal(self, name: str) -> RemovalStep | None:
        """마무리를 한 번 시도한다. 실패하면 적고 None 이다. 표시가 남아 다음 차례가 다시 한다.

        janitor 가 5초마다 부르므로 같은 까닭은 기기마다 한 번만 적는다. 부를 때마다 적으면 로그가
        차고 `last_error` 의 다른 오류를 덮는다. 성공하면 잊는다(`health()` 와 같은 방식)."""
        from remote_ci_monitor.server import _safe  # 순환 import 를 피한다

        try:
            done = self.store.finish_device_removal(name, self.now_fn)
        except Exception as e:  # noqa: BLE001 — 한 기기의 실패가 다른 기기와 janitor 를 막지 않는다
            err = (f"device removal: {type(e).__name__}", _safe(f"{name}: {e}"))
            with self._lock:
                fresh = self._removal_errors.get(name) != err
                self._removal_errors[name] = err
            if fresh:
                self.record_error(err[0], detail=err[1])
            return None
        with self._lock:
            self._removal_errors.pop(name, None)
        if done.outcome == REMOVAL_STALE:
            self.log(f"device {name}: connected again during its removal, the removal was dropped")
        if done.outcome == REMOVAL_DONE:
            self._forget_device_memory(name)
            self._publish_removal(done.cancelled)
            self._publish_server()
            self.log(f"device {name}: removed")
        return done

    def _forget_device_memory(self, name: str) -> None:
        """지운 기기가 메모리에 남긴 것 — 같은 이름의 다음 기기가 이어받지 않게 치운다(§4.6).

        마무리와 이 줄 사이에 같은 이름이 다시 등록했으면 남은 것은 새 기기의 것이다."""
        if self.store.get_worker(name) is not None:
            return
        self.forget_report(name)
        with self._cap_lock:  # type: ignore[attr-defined]
            self._host_facts.pop(name, None)  # type: ignore[attr-defined]
            self._worker_impls.pop(name, None)  # type: ignore[attr-defined]
        with self._remote_lock:  # type: ignore[attr-defined]
            self._worker_samples.pop(name, None)  # type: ignore[attr-defined]
            self._register_addrs.pop(name, None)  # type: ignore[attr-defined]

    def tick_device_removals(self) -> list[str]:
        """janitor(5초) — 남은 삭제를 하나씩 마무리해 본다. 끝낸 이름을 돌려준다.

        `mark_lost_workers` 다음에 돈다. 그래야 유예가 끝난 작업이 닫힌 그 차례에 삭제도 끝난다."""
        gone = []
        for name in self.store.removal_marks():
            done = self._finish_removal(name)
            if done is not None and done.outcome == REMOVAL_DONE:
                gone.append(name)
        return gone


__all__ = ["DEVICES_VERSION", "DevicesMixin"]
