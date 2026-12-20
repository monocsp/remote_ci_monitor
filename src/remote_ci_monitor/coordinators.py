"""같은 망의 다른 메인 — 찾기 · 같은 신원 · 합치기 · 빈 메인의 자동 노크 (M9 PR6, §4.8).

명세는 `docs/m9-workplan.md` §4.8 이다. 세 가지다.

1. 망 찾기. 광고하는 서버는 60초마다 `search_servers` 로 같은 망의 다른 rcm 서버를 찾고,
   후보마다 이 서버의 첫 짝 토큰으로 `POST /pair/hello` 를 보낸다. 자기 키로 맞으면 같은
   신원이다(복사한 `data_dir`). 결과는 `/api/status` 의 `coordinators_seen` 이다. 막히면
   `servers` 가 `null`(모름)이다 — 이전 목록을 남기지 않는다(fail-open 금지).
2. 같은 신원. `serve()` 의 ⑤ 가 시작할 때 거절하고(`check_on_start`), 실행 중에는 스스로
   정지한다(`paused.reason = identity_conflict`). 교체 중인 옛 메인(예외 (가) · (나))은
   충돌이 아니다.
3. 합치기. 다른 신원의 메인에 사람이 누르면(`POST /api/merge`) 남은 잡을 다 돌린 뒤
   노크하고, 승인되면 그 메인의 워커가 되어 은퇴 모드로 간다. 빈 메인은 사람이 누르지
   않아도 한 번 노크한다.

`CoordinatorsMixin` 은 `App` 에 섞인다(`HandoverMixin` 앞에 둔다 — `handover_delete` 가
합치기 행을 먼저 본다). 순수한 판정과 파일 · 서비스 · 망이 닿는 일이 한 파일에 있다.
"""

from __future__ import annotations

import contextlib
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from remote_ci_monitor import fsops
from remote_ci_monitor.config import advertise_enabled
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core import pairing as cpair
from remote_ci_monitor.core.model import DEFAULT_POOL
from remote_ci_monitor.core.pairing import derive_pair_secret
from remote_ci_monitor.core.setup import TASK as TASK_MANAGER
from remote_ci_monitor.core.status import iso
from remote_ci_monitor.handover import (
    BEFORE_SUFFIX,
    _api_error,
    _config_guard,
    _manager,
    _not_prepared,
    activate_worker_task,
    config_folder,
    note_network_unchanged,
    read_marker,
    restore_worker_state,
    snapshot_worker_state,
    worker_config_path,
    worker_prepare_command,
    worker_service_label,
    worker_toml_text,
    write_marker_new,
    write_private,
)
from remote_ci_monitor.mdns import local_ipv4s

if TYPE_CHECKING:
    from remote_ci_monitor.config import ServerConfig
    from remote_ci_monitor.store import Store

#: 광고하는 서버가 다른 메인을 찾는 간격(초, §4.8 1)
OTHER_COORDINATOR_SEARCH_SECONDS = 60
#: 한 번에 hello 를 보내는 후보의 상한
CANDIDATES_MAX = 8
#: 같은 신원 서버가 이만큼 연달아 안 보이면 사라진 것이다
GONE_AFTER_MISSES = 3
#: 막힘 · 옛 메인 알아봄 로그는 1시간에 한 번만 남긴다
LOG_EVERY_SECONDS = 3600.0
#: 후보 하나의 hello · health 시한(초)
PROBE_SECONDS = 3.0
#: 정지의 까닭 · 정지를 건 쪽
REASON_IDENTITY = "identity_conflict"
BY_RCM = "rcm"
#: 합치기를 마치기 전에 막힌 까닭(`GET /api/handover` 의 `last.code`)
CODE_KNOCK_FAILED = "knock_failed"
CODE_JOIN_FAILED = "become_sub_failed"
#: 알림 스레드가 일어나는 간격(초) — 찾기 자체는 `OTHER_COORDINATOR_SEARCH_SECONDS` 마다다
WATCH_SECONDS = 5.0


class MergeCancelled(BaseException):
    """사람이 합치기를 풀었거나 서버가 멈춘다 — 노크 기다림을 끝낸다. 오류가 아니다."""


# ── 순수한 판정 ──────────────────────────────────────────────────────────────


def own_name(config: ServerConfig) -> str:
    """이 서버가 mDNS 에 광고하는 이름 — `App.start` 와 같은 규칙이다."""
    return config.server.advertise_name or socket.gethostname().split(".")[0] or "host"


def own_ips() -> frozenset[str]:
    """이 컴퓨터의 비루프백 IPv4 들 — 못 읽으면 빈 집합."""
    try:
        return frozenset(local_ipv4s())
    except Exception:  # noqa: BLE001 — 자기를 알아보는 보조 수단이다
        return frozenset()


def candidates(found: Any, name: str, port: int, ips: frozenset[str] = frozenset()) -> list[Any]:
    """찾은 서버에서 자기 응답기를 빼고 최대 `CANDIDATES_MAX` 개. 자기는 이름 + 포트가 같거나(F58)
    포트가 같고 주소가 이 컴퓨터의 것인 서버다 — 광고하는 이름이 달라도 알아본다."""
    out = []
    for f in found:
        mine = f.port == port and (f.name == name or any(ip in ips for ip in f.ips))
        if mine:  # mutcheck: m9-seen-includes-self
            continue
        out.append(f)
    return out[:CANDIDATES_MAX]


def old_main_exception(health: Any, done: Any) -> str | None:
    """예외 (나) — 이 서버가 live 가 된 새 메인이고(`handover_done`) 증명하는 서버의
    `/api/health` 가 같은 교체의 `sealed` · `retired` 면 그 서버의 `state` 를, 아니면 None.
    읽지 못한 것은 충돌이다."""
    if not isinstance(done, dict) or not isinstance(done.get("id"), str):
        return None
    h = health.get("handover") if isinstance(health, dict) else None
    if not isinstance(h, dict):
        return None
    state = h.get("state")
    # mutcheck: m9-old-main-exception-sealed-only
    if state in (ch.SEALED, ch.RETIRED) and h.get("id") == done["id"]:
        return str(state)
    return None


def same_server(a: Any, b: Any) -> bool:
    da, db = cpair.canonical_dialed(a), cpair.canonical_dialed(b)
    return da is not None and da == db


def default_search() -> Any:
    from remote_ci_monitor import mdns

    return mdns.search_servers()


def default_hello(url: str, pair_id: str, k: bytes, **kw: Any) -> Any:
    from remote_ci_monitor import client

    return client.pair_hello(url, pair_id, k, deadline_seconds=PROBE_SECONDS, **kw)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        return None


def http_health(url: str) -> dict[str, Any] | None:
    """토큰 없는 `GET <url>/api/health` — 같은 신원을 hello 로 증명한 서버에만 보낸다(§4.8 4).
    리디렉트를 따르지 않고 64KB 까지만 읽는다. 어떤 실패든 None(모름)이다."""
    try:
        opener = urllib.request.build_opener(_NoRedirect)
        req = urllib.request.Request(url.rstrip("/") + "/api/health", method="GET")
        with opener.open(req, timeout=PROBE_SECONDS) as resp:
            doc = json.loads(resp.read(65536))
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def _error_name(e: BaseException) -> str:
    from remote_ci_monitor.mdns import errno_name

    return errno_name(e) if isinstance(e, OSError) else type(e).__name__


def look(
    search: Callable[[], Any],
    hello: Callable[..., Any],
    *,
    pair_id: str | None,
    k: bytes | None,
    name: str,
    port: int,
    now: datetime,
) -> tuple[dict[str, Any], list[Any]]:
    """망을 한 번 찾는다. `({checked_at, error, servers}, 후보 Found 들)`.

    막혔거나(오류 · 예외) 찾기가 오류를 돌려주면 `servers` 는 `None` 이다(모름). 찾았으면
    `error` 가 `None` 이고 후보마다 `{name, url, version, same_identity}` 다. 같은 신원은
    이 서버의 첫 짝 토큰으로 보낸 hello 를 자기 키로 검증해서 맞은 것이다."""
    checked = iso(now)
    try:
        result = search()
    except Exception as e:  # noqa: BLE001 — 찾기는 부가 기능이다. 막힘으로 읽는다
        return {"checked_at": checked, "error": _error_name(e), "servers": None}, []
    if getattr(result, "error", None):
        return {"checked_at": checked, "error": str(result.error), "servers": None}, []
    servers: list[dict[str, Any]] = []
    cands = candidates(result.found, name, port, own_ips())
    for f in cands:
        same = False
        if pair_id is not None and k is not None:
            try:
                verdict = getattr(hello(f.address, pair_id, k), "verdict", None)
            except Exception:  # noqa: BLE001
                verdict = None
            same = verdict == "ok"
        servers.append(
            {"name": f.name, "url": f.address, "version": f.version, "same_identity": same}
        )
    return {"checked_at": checked, "error": None, "servers": servers}, cands


# ── 시작할 때(`serve()` 의 ⑤) ────────────────────────────────────────────────


@dataclass
class IdentityStart:
    """⑤ 의 결과 — `detail` 은 기동 단계 `identity` 의 값이다. `refuse` 가 있으면 종료 2 의 글이고,
    `retire` 가 있으면 예외 (가) 라 `serve()` 가 「살아난 B 를 봄」으로 은퇴한다."""

    detail: str
    refuse: str | None = None
    retire: dict[str, Any] | None = None


def check_on_start(
    store: Store,
    config: ServerConfig,
    pair_key: bytes,
    *,
    search: Callable[[], Any] | None = None,
    hello: Callable[..., Any] | None = None,
    health: Callable[[str], Any] | None = None,
    log: Callable[[str], None],
) -> IdentityStart:
    """같은 신원 시작 검사(§4.8 4). 광고하는 서버이고 짝 토큰이 있으며 행이 `pending` 이
    아닐 때만 찾는다."""
    if not advertise_enabled(config.server):  # mutcheck: m9-identity-check-ignores-advertise
        return IdentityStart("skipped: advertise off")
    pair_ids = store.paired_token_ids()
    if not pair_ids:
        return IdentityStart("skipped: no paired tokens")
    row = store.handover_row()
    # mutcheck: m9-identity-check-before-pending
    if row is not None and row.get("state") == ch.PENDING:
        return IdentityStart("skipped: pending")
    search = search or default_search
    hello = hello or default_hello
    health = health or http_health
    try:
        result = search()
        blocked = getattr(result, "error", None)
    except Exception as e:  # noqa: BLE001
        result, blocked = None, _error_name(e)
    if blocked:
        log(f"could not check for another copy of this server on the network: {blocked}")
        return IdentityStart(f"blocked: {blocked}")
    k = derive_pair_secret(pair_key, pair_ids[0])
    done = store.handover_done()
    for f in candidates(result.found, own_name(config), config.server.port, own_ips()):
        try:
            verdict = getattr(hello(f.address, pair_ids[0], k), "verdict", None)
        except Exception:  # noqa: BLE001
            verdict = None
        if verdict != "ok":
            continue
        url = f.address
        if (  # 예외 (가) — 봉인 중인 이 서버를 이어받은 새 메인이 `to_url` 에서 증명한다
            row is not None
            and row.get("state") == ch.SEALED
            and row.get("db_served_at")
            and same_server(url, row.get("to_url"))
        ):
            return IdentityStart("checked", retire=row)
        state = old_main_exception(health(url), done) if done else None  # 예외 (나)
        if state is not None:
            log(
                f"the old coordinator {url} is still handing over to this server "
                f"(state {state}) — not treated as a copy"
            )
            continue
        return IdentityStart(
            "checked",
            refuse=(
                f"the server at {url} proves this server's identity — a copied or restored "
                "data_dir is not supported (decision 289); stop one of them"
            ),
        )
    return IdentityStart("checked")


def retire_on_start(
    store: Store,
    config: ServerConfig,
    pair_key: bytes,
    row: dict[str, Any],
    log: Callable[[str], None],
) -> dict[str, Any]:
    """예외 (가) 의 은퇴 — 응답기도 HTTP 서버도 없으므로(⑤ 는 ⑥ App 보다 앞) 은퇴의
    ① · ② 와 ⑥ 만 한다. 표식의 `via` 는 `seen_target` 이다. 돌려주는 표식으로 `serve()` 가
    은퇴 모드(⑧)로 간다."""
    from remote_ci_monitor.handover import become_sub

    hid = str(row["id"])
    marker = {
        "v": 1,
        "kind": ch.KIND_HANDOVER,
        "id": hid,
        "to_url": row.get("to_url"),
        "at": iso(datetime.now().astimezone()),
        "via": "seen_target",
    }
    if not write_marker_new(config.data_dir, marker):
        existing = read_marker(config.data_dir)
        if existing is None or existing.get("id") != hid:
            raise OSError(f"handover {hid}: another handover already retired this coordinator")
    with store.handover_tx() as tx:
        cur = tx.row
        if cur is not None and cur.get("id") == hid and cur.get("state") == ch.SEALED:
            cur["state"] = ch.RETIRED
            tx.put(cur)
    log(f"handover {hid}: retired (seen_target)")
    note_network_unchanged(log, config.data_dir)  # 확정됐다 — 워커를 띄우기 전에(C1 · R14)
    become_sub(config, marker, pair_key, log)
    return read_marker(config.data_dir) or marker


# ── App 에 섞이는 부분 ───────────────────────────────────────────────────────


class CoordinatorsMixin:
    """`App` 의 망 찾기 · 같은 신원 정지 · 합치기. `App.__init__` 이 `_coordinators_init()` 를
    부른다."""

    config: ServerConfig
    store: Store
    pair_key: bytes
    now_fn: Callable[[], datetime]
    mono_fn: Callable[[], float]
    stop: threading.Event
    wake: threading.Event
    _handover_lock: threading.Lock

    def log(self, msg: str) -> None:  # pragma: no cover — App 이 덮는다
        raise NotImplementedError

    def _coordinators_init(self) -> None:
        #: 시험 이음매 — 찾기 · hello · health · 노크. 비어 있으면 진짜를 쓴다
        self.coord_search_fn: Callable[[], Any] | None = None
        self.coord_hello_fn: Callable[..., Any] | None = None
        self.coord_health_fn: Callable[[str], Any] | None = None
        self.coord_knock_fn: Callable[[str, Callable[[str], None], threading.Event], Any] | None = (
            None
        )
        #: 노크를 스레드로 돌리는가(시험은 끄고 `tick_merge` 가 직접 부른다)
        self.merge_autorun = True
        self._coord_run_lock = threading.Lock()
        self._coord_seen: dict[str, Any] | None = None
        self._coord_due: float | None = None
        self._coord_misses = 0
        self._coord_logged: dict[str, float] = {}
        self._coord_thread: threading.Thread | None = None
        #: 자동 노크를 보낸 주소의 메모리 사본 — 진짜 기록은 DB(`merge_knocked:<url>`)다
        self._merge_knocked: set[str] = set()
        self._merge_lock = threading.Lock()
        self._merge_busy = False
        self._merge_cancel = threading.Event()
        #: 지금 노크 중인 합치기 — 코드는 관리자만 읽는다(`GET /api/merge`)
        self._merge_info: dict[str, Any] | None = None
        #: 승인을 받았고 남은 잡을 다 돌리면 서브가 될 합치기
        self._merge_doc: dict[str, Any] | None = None

    # ── 읽기 ─────────────────────────────────────────────────────────────────

    def _status_coordinators(self) -> dict[str, Any] | None:
        """상태 문서의 `coordinators_seen` — 한 번도 안 찾았으면 None."""
        seen = self._coord_seen
        if seen is None:
            return None
        return {**seen, "servers": None if seen["servers"] is None else list(seen["servers"])}

    def merge_get(self) -> dict[str, Any]:
        """`GET /api/merge`(관리자) — 노크 중인 합치기와 이 메인의 일(대화상자가 시작 전에
        보인다)."""
        counts = self.store.merge_counts()
        latest = counts.pop("latest_not_before")
        counts["latest_not_before"] = (
            iso(datetime.fromtimestamp(latest).astimezone()) if latest is not None else None
        )
        counts["paired"] = len(self.store.paired_token_ids())
        info = self._merge_info
        return {"merge": dict(info) if info is not None else None, "counts": counts}

    # ── 망 찾기 ──────────────────────────────────────────────────────────────

    def _once_an_hour(self, key: str, mono: float) -> bool:
        last = self._coord_logged.get(key)
        if last is not None and mono - last < LOG_EVERY_SECONDS:
            return False
        self._coord_logged[key] = mono
        return True

    def tick_coordinators(self) -> bool:
        """60초마다 망을 찾는다(광고하는 서버만). 교체 · 합치기 중이거나 대기 B 면 건너뛴다. 이번에
        찾았으면 참."""
        if not advertise_enabled(self.config.server):
            return False
        if not self._coord_run_lock.acquire(blocking=False):
            return False
        try:
            if self.store.handover_row() is not None:
                return False
            mono = self.mono_fn()
            if self._coord_due is not None and mono < self._coord_due:
                return False
            self._coord_due = mono + OTHER_COORDINATOR_SEARCH_SECONDS
            self._search_round(mono)
            return True
        finally:
            self._coord_run_lock.release()

    def _search_round(self, mono: float) -> None:
        now = self.now_fn()
        pair_ids = self.store.paired_token_ids()
        pair_id = pair_ids[0] if pair_ids else None
        k = derive_pair_secret(self.pair_key, pair_id) if pair_id else None
        seen, cands = look(
            self.coord_search_fn or default_search,
            self.coord_hello_fn or default_hello,
            pair_id=pair_id,
            k=k,
            name=own_name(self.config),
            port=self.config.server.port,
            now=now,
        )
        if seen["servers"] is None:  # 막힘 — 모름이다. 이전 목록을 남기지 않는다
            if self._once_an_hour("blocked", mono):
                self.log(f"could not search for other coordinators on the network: {seen['error']}")
            # mutcheck: m9-seen-blocked-keeps-old
            self._coord_seen = seen
            self._seen_changed()
            return
        self._coord_logged.pop("blocked", None)
        servers = self._settle_identity(seen["servers"], mono)
        seen["servers"] = servers
        self._coord_seen = seen
        self._seen_changed()
        self._auto_knock(servers)

    def _settle_identity(self, servers: list[dict[str, Any]], mono: float) -> list[dict[str, Any]]:
        """같은 신원 서버가 보이면 스스로 정지한다(예외 (나) 는 뺀다). 사라져도 풀지 않는다 —
        3회 연속 안 보일 때까지 목록에 남겨 띠가 「사라졌다」를 늦게 말하게 한다."""
        done = self.store.handover_done()
        kept: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []
        for s in servers:
            if not s["same_identity"]:
                kept.append(s)
                continue
            health = (self.coord_health_fn or http_health)(s["url"]) if done else None
            # mutcheck: m9-old-main-counts-as-conflict
            state = old_main_exception(health, done) if done else None
            if (
                state is not None
            ):  # 예외 (나) — 교체하며 내려가는 옛 메인이다. 충돌도 합칠 대상도 아니다
                if self._once_an_hour(f"old:{s['url']}", mono):
                    self.log(
                        f"the old coordinator {s['url']} is still handing over to this server "
                        f"(state {state}) — not treated as a copy"
                    )
                continue
            conflicts.append(s)
        if conflicts:
            self._coord_misses = 0
            self._pause_for_identity(conflicts[0]["url"])
            return [*kept, *conflicts]
        paused = self.store.get_paused()
        if paused is not None and paused.reason == REASON_IDENTITY:
            self._coord_misses += 1
            prev = self._coord_seen["servers"] if self._coord_seen is not None else None
            carried = [s for s in prev or [] if s["same_identity"]]
            if self._coord_misses < GONE_AFTER_MISSES:
                return [*kept, *carried]
            if self._coord_misses == GONE_AFTER_MISSES:
                # mutcheck: m9-conflict-auto-resumes
                self.log(
                    "the server with this server's identity is gone — it stays paused; "
                    "resume it when you are sure which copy is the right one"
                )
        else:
            self._coord_misses = 0
        return kept

    def _pause_for_identity(self, url: str) -> None:
        # 사람이 건 정지가 이미 있으면 덮지 않는다
        if self.store.set_paused_unless_paused(BY_RCM, self.now_fn(), reason=REASON_IDENTITY):
            self.log(
                f"the server at {url} proves this server's identity — paused. "
                "Both copies may run the same jobs; stop one of them"
            )
            self._changed()  # type: ignore[attr-defined]

    def _seen_changed(self) -> None:
        self._mark_dirty()  # type: ignore[attr-defined]
        with contextlib.suppress(Exception):
            self._publish_server()  # type: ignore[attr-defined]

    def start_coordinators_watch(self) -> None:
        """찾기 고리 — 광고하는 서버가 뜨면 켠다. 한 번 더 부르면 아무것도 하지 않는다."""
        if self._coord_thread is not None:
            return
        self._coord_thread = threading.Thread(
            target=self._coordinators_loop, name="rcm-coordinators", daemon=True
        )
        self._coord_thread.start()

    def _coordinators_loop(self) -> None:
        while not self.stop.wait(WATCH_SECONDS):
            try:
                self.tick_coordinators()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"coordinators: {type(e).__name__}")  # type: ignore[attr-defined]

    # ── 합치기 ───────────────────────────────────────────────────────────────

    def merge_start(self, admin: Any, body: Any) -> dict[str, Any]:
        """`POST /api/merge {url}`(관리자) — 합치기 행을 둔다(§4.8 3). 예약 잡이 있으면 거절한다."""
        url = body.get("url") if isinstance(body, dict) else None
        to_url = cpair.canonical_dialed(url)
        if to_url is None:
            raise _api_error(400, 'body must be {"url": "http://<host>:<port>"}')
        now = self.now_fn()
        hid = _new_id()
        why = self.handover_windows_problem()  # type: ignore[attr-defined]  # mutcheck: win-merge-skips-the-preparation-check
        if why is not None:  # Windows 메인은 승인 없이 서브가 될 준비가 돼 있어야 한다(D1 · R2)
            raise _not_prepared(why, self.config)
        with self.store.handover_tx() as tx:
            if tx.row is not None:
                raise _api_error(409, "a handover is already in progress", code="handover_active")
            counts = self.store.merge_counts()
            # mutcheck: m9-merge-ignores-scheduled
            if counts["scheduled"] > 0:
                latest = counts["latest_not_before"]
                raise _api_error(
                    409,
                    "scheduled jobs are waiting on this coordinator — merge after they ran or "
                    "were cancelled",
                    code="merge_has_scheduled",
                    scheduled=counts["scheduled"],
                    latest_not_before=(
                        iso(datetime.fromtimestamp(latest).astimezone())
                        if latest is not None
                        else None
                    ),
                )
            row = {
                "v": 2,
                "kind": ch.KIND_MERGE,
                "id": hid,  # mutcheck: m9-merge-row-without-id
                "state": ch.MERGING,
                "to_url": to_url,
                "started_at": iso(now),
                "by": admin.name,
                "prior_paused": tx.paused_raw(),
            }
            tx.put(row)
        self._merge_cancel.clear()
        self._changed()  # type: ignore[attr-defined]
        self.log(f"merge {hid}: waiting for the jobs here to finish, then knocking on {to_url}")
        return {"handover": self._view(row, now), "last": self.store.handover_last()}

    def handover_delete(self, hid: str | None) -> dict[str, Any]:
        """`DELETE /api/handover` — 합치기 행이면 여기서 푼다(HO164). 교체 행은
        `HandoverMixin` 이다."""
        row = self.store.handover_row()
        if row is None or row.get("kind") != ch.KIND_MERGE:
            return super().handover_delete(hid)  # type: ignore[misc, no-any-return]
        with self._handover_lock:
            row = self.store.handover_row()
            if row is None or row.get("kind") != ch.KIND_MERGE:
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            if row.get("state") == ch.RETIRED:
                raise _api_error(
                    409, "the merge already retired this coordinator", code="handover_retired"
                )
            if hid is not None and row.get("id") != hid:
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            self._merge_cancel.set()
            self._cancel(str(row["id"]), code=ch.CODE_ADMIN_CANCELLED)  # type: ignore[attr-defined]
        return {"handover": None, "last": self.store.handover_last()}

    def _merge_idle(self) -> bool:
        """도는 잡 · 대기 잡 · 예약 잡 · 업로드 · 묶음이 모두 0 인가."""
        busy = self.store.handover_busy()
        counts = self.store.merge_counts()
        return (
            busy["running"] == 0
            and busy["uploading"] == 0
            and busy["bundles"] == 0
            and counts["waiting"] == 0
            and counts["scheduled"] == 0  # mutcheck: m9-merge-idle-ignores-scheduled
        )

    def tick_merge(self) -> None:
        """5초 고리가 부른다 — 남은 잡이 다 끝났으면 노크하고, 승인된 합치기를 마친다."""
        if self._merge_doc is not None:
            self._merge_finish()
            return
        if self._merge_busy:
            return
        self._reopen_stale_closing()
        row = self.store.handover_row()
        if row is None or row.get("kind") != ch.KIND_MERGE or row.get("state") != ch.MERGING:
            return
        if row.get("closing"):  # mutcheck: win-merge-tick-knocks-on-a-closing-row
            return  # 서브가 되는 중인 스레드가 이 행의 주인이다 — 두 번째 노크를 보내지 않는다(H1)
        if read_marker(self.config.data_dir) is not None:
            return  # 이미 서브가 됐다 — 은퇴 쪽이 마친다(S7)
        # mutcheck: m9-merge-before-queue-empty
        if not self._merge_idle():
            return
        self._merge_begin(str(row["id"]), str(row["to_url"]), auto=False)

    def _auto_knock(self, servers: list[dict[str, Any]]) -> None:
        """빈 메인(잡 행 0 · 짝 토큰 0 · 표식 없음)은 다른 신원의 메인마다 노크를 한 번
        보낸다(H15)."""
        others = [s for s in servers if not s["same_identity"]]
        if not others or self._merge_busy or self._merge_doc is not None:
            return
        if self.handover_windows_problem() is not None:  # type: ignore[attr-defined]
            return  # 승인 없이 서브가 될 수 없는 Windows 메인은 스스로 합치지 않는다(R2)
        counts = self.store.merge_counts()
        empty = (  # mutcheck: m9-auto-merge-nonempty
            counts["jobs"] == 0
            and not self.store.paired_token_ids()
            and read_marker(self.config.data_dir) is None
        )
        if not empty:
            return
        for s in others:
            url = s["url"]
            if url in self._merge_knocked or self.store.merge_knocked(url):
                self._merge_knocked.add(url)
                continue
            self._merge_knocked.add(url)
            self.store.mark_merge_knocked(url, self.now_fn())
            self._merge_begin(_new_id(), url, auto=True)
            return

    def _merge_begin(self, hid: str, to_url: str, *, auto: bool) -> None:
        with self._merge_lock:
            if self._merge_busy:
                return
            self._merge_busy = True
        self._merge_cancel.clear()
        self._merge_info = {
            "id": hid,
            "to_url": to_url,
            "auto": auto,
            "code": None,
            "started_at": iso(self.now_fn()),
        }
        if self.merge_autorun:
            threading.Thread(
                target=self._merge_run, args=(hid, to_url, auto), name="rcm-merge", daemon=True
            ).start()
        else:
            self._merge_run(hid, to_url, auto)

    def _show_code(self, to_url: str, code: str, auto: bool) -> None:
        if self._merge_info is not None:
            self._merge_info["code"] = code
        who = "this coordinator found" if auto else "this coordinator will join"
        self.log(
            f"merge: type this code in the Nearby tab of the web page of {to_url}: {code} "
            f"({who} that coordinator)"
        )

    def _merge_run(self, hid: str, to_url: str, auto: bool) -> None:
        """노크 하나 — 승인되면 받은 설정을 쥐고 남은 잡이 없을 때 서브가 된다."""
        knock = self.coord_knock_fn or self._real_knock
        try:
            doc = knock(
                to_url, lambda code: self._show_code(to_url, code, auto), self._merge_cancel
            )
        except MergeCancelled:
            self._merge_end()
            return
        except Exception as e:  # noqa: BLE001 — 만료 · 거절 · 망. 이 메인은 하던 일을 한다
            self.log(f"merge {hid}: the knock on {to_url} ended without approval — {_say(e)}")
            self._merge_end()
            if not auto:
                self._cancel(  # type: ignore[attr-defined]
                    hid, code=CODE_KNOCK_FAILED, outcome="failed", skip_closing=True
                )
            return
        if not auto and (self.store.handover_row() or {}).get("id") != hid:
            self._merge_end()  # 승인이 오기 전에 풀었다(DELETE 가 이겼다)
            return
        self._merge_doc = {"id": hid, "to_url": to_url, "auto": auto, "doc": doc}
        self._merge_end(keep_info=True)
        if self._merge_idle():
            self._merge_finish()

    def _merge_end(self, keep_info: bool = False) -> None:
        with self._merge_lock:
            self._merge_busy = False
        if not keep_info:
            self._merge_info = None

    def _real_knock(
        self, to_url: str, show: Callable[[str], None], cancelled: threading.Event
    ) -> dict[str, Any]:
        """M5w 의 노크 클라이언트로 `to_url` 에 노크하고 코드를 `show` 로 알린다 — 승인된
        claim 문서를 돌려준다. 기다림은 `cancelled` 나 서버가 멈추면 끝난다."""
        from remote_ci_monitor import __version__
        from remote_ci_monitor import knock_client as kc
        from remote_ci_monitor.core import setup as core

        device = kc.new_device(
            host_name=socket.gethostname().split(".")[0] or "main",
            os_name=core.knock_os(sys.platform, False),
            version=core.knock_version(__version__),
            role="worker",
        )
        show(device.code)

        def sleep(seconds: float) -> None:
            end = time.monotonic() + seconds
            while True:
                if cancelled.is_set() or self.stop.is_set():
                    raise MergeCancelled
                left = end - time.monotonic()
                if left <= 0:
                    return
                cancelled.wait(min(1.0, left))

        waiter = kc.Waiter(
            device,
            server=to_url,
            say=self.log,
            clock=time.monotonic,
            sleep=sleep,
            discover=lambda: [],
        )
        while True:
            ready = waiter.wait_ready()
            doc = waiter.claim(ready)
            if doc is not None:
                return dict(doc)

    def _merge_finish(self) -> None:
        """승인된 합치기를 마친다 — 남은 잡이 없을 때만. `worker.toml` → 워커 서비스 → 표식 →
        은퇴 모드."""
        with self._merge_lock:  # 두 스레드(고리 · 노크)가 같은 합치기를 두 번 마치지 않는다
            pending = self._merge_doc
            if pending is None:
                return
            if pending["auto"] and self.store.merge_counts()["scheduled"] > 0:
                # 스스로 노크한 합치기 — 노크하는 사이 예약 잡이 생겼다. 서브가 되면 그 잡이 이
                # 메인에 남아 돌지 못하니 합치기를 접고 이 메인으로 계속 일한다
                self._merge_doc = None
                self._merge_info = None
                self.log(
                    f"merge {pending['id']}: a scheduled job appeared while the knock waited — "
                    f"staying a coordinator; the token '{pending['doc'].get('name')}' on "
                    f"{pending['to_url']} is not used, revoke it there"
                )
                return
            if not self._merge_idle():
                return
            self._merge_doc = None
        hid, to_url, auto, doc = pending["id"], pending["to_url"], pending["auto"], pending["doc"]
        with self._handover_lock:
            row = self.store.handover_row()
            if auto:
                gone = row is not None  # 그사이에 교체가 시작됐다
            else:
                gone = row is None or row.get("id") != hid or row.get("state") != ch.MERGING
            if gone:
                self._merge_info = None
                self.log(
                    f"merge {hid}: stopped before this computer joined — the token "
                    f"'{doc.get('name')}' on {to_url} is not used; revoke it there"
                )
                return
            if not self._close_admission(hid, to_url, auto):
                # 마지막 점검에서 잡이 보였다 — 서브가 되지 않고 다음 고리에서 다시 본다(M1)
                with self._merge_lock:
                    self._merge_doc = pending
                return
            try:
                self._join(hid, to_url, doc)
            except Exception as e:  # noqa: BLE001 — 이 메인은 하던 일을 한다
                self.log(
                    f"merge {hid}: could not become a worker of {to_url} — {_say(e)}; the token "
                    f"'{doc.get('name')}' was issued there: revoke it"
                )
                self._merge_info = None
                if auto:
                    self._open_admission(hid)  # 닫았던 문을 도로 연다
                else:
                    self._cancel(  # type: ignore[attr-defined]
                        hid, code=CODE_JOIN_FAILED, outcome="failed"
                    )
                return
            with self.store.handover_tx() as tx:
                cur = tx.row
                if cur is not None and cur.get("id") == hid:
                    cur["state"] = ch.RETIRED
                    tx.put(cur)
        self._merge_info = None
        self._handover_retired_here = True  # type: ignore[attr-defined]
        self.log(f"merge {hid}: this computer is now a worker of {to_url}")
        # Windows: 규칙과 망 범주는 그대로다 — 표시와 되돌리는 명령을 은퇴와 똑같이 남긴다(R2)
        note_network_unchanged(  # mutcheck: win-merge-says-nothing-about-the-network
            self.log, self.config.data_dir
        )
        self._changed()  # type: ignore[attr-defined]
        self._finished("retired", None)  # type: ignore[attr-defined]

    def _close_admission(self, hid: str, to_url: str, auto: bool) -> bool:
        """마지막 빈 점검과 서브가 되는 일 사이에 잡을 받지 않게 닫는다(M1). 점검과 닫기가 한
        트랜잭션(`BEGIN IMMEDIATE`)이라 그 사이에 들어올 잡이 없다. 닫힌 동안 HTTP 관문(합치는
        중)과 저장소(`closing`)가 모두 잡을 막는다. 잡이 보이면 닫지 않고 거짓이다."""
        with self.store.handover_tx() as tx:
            cur = tx.row
            if auto:
                if cur is not None:
                    return False
                row: dict[str, Any] = {
                    "v": 2,
                    "kind": ch.KIND_MERGE,
                    "id": hid,
                    "state": ch.MERGING,
                    "to_url": to_url,
                    "started_at": iso(self.now_fn()),
                    "by": "auto",
                    "auto": True,
                    "prior_paused": tx.paused_raw(),
                }
            else:
                if cur is None or cur.get("id") != hid or cur.get("state") != ch.MERGING:
                    return False
                row = dict(cur)
            # mutcheck: m1-close-without-recheck
            if not self._merge_idle():
                return False
            row["closing"] = True
            tx.put(row)
        self._changed()  # type: ignore[attr-defined]
        return True

    def _open_admission(self, hid: str) -> None:
        """자동 합치기가 접었다 — 닫았던 행을 지워 잡을 다시 받는다. 다른 행이면 건드리지 않는다."""
        with self.store.handover_tx() as tx:
            if tx.row is not None and tx.row.get("id") == hid and tx.row.get("auto"):
                tx.clear()
        self._changed()  # type: ignore[attr-defined]

    def _reopen_stale_closing(self) -> None:
        """서버가 서브가 되는 도중 죽었다면 닫힌 행이 남는다 — 다시 켜졌을 때 열어 준다(M1). 서브가
        되는 중인 스레드가 `_handover_lock` 을 쥐고 있으면 건드리지 않는다."""
        if self._merge_doc is not None or self._merge_busy:
            return
        row = self.store.handover_row()
        if row is None or row.get("kind") != ch.KIND_MERGE or not row.get("closing"):
            return
        if not self._handover_lock.acquire(blocking=False):
            return
        try:
            if read_marker(self.config.data_dir) is not None:
                return  # 이미 서브가 됐다 — 은퇴 쪽이 마친다
            with self.store.handover_tx() as tx:
                cur = tx.row
                if cur is None or cur.get("id") != row.get("id") or not cur.get("closing"):
                    return
                if cur.get("state") != ch.MERGING:
                    return
                if cur.get("auto"):
                    tx.clear()
                else:
                    cur.pop("closing", None)
                    tx.put(cur)
            self.log(f"merge {row.get('id')}: reopened after an interrupted join")
        finally:
            self._handover_lock.release()
        self._changed()  # type: ignore[attr-defined]

    def _join(self, hid: str, to_url: str, doc: dict[str, Any]) -> None:
        """받은 토큰으로 `worker.toml` 을 쓰고 워커 서비스를 올린 뒤 표식을 쓴다(표식이 맨
        끝이다)."""
        from remote_ci_monitor import install

        config = self.config
        data_dir = config.data_dir
        for key in ("name", "token", "pair_secret"):
            if not isinstance(doc.get(key), str) or not doc[key]:
                raise OSError(f"the knock answer has no {key}")
        pool = doc.get("pool") if isinstance(doc.get("pool"), str) else DEFAULT_POOL
        worker_data = data_dir.with_name(data_dir.name + "-worker")
        lanes = max(1, int(config.server.lanes))  # mutcheck: win-merge-worker-gets-zero-lanes
        text = worker_toml_text(
            to_url=to_url,
            token=doc["token"],
            pair_secret=doc["pair_secret"],
            lanes=lanes,
            name=doc["name"],
            data_dir=str(worker_data),
        )
        if pool != DEFAULT_POOL:
            text = text.replace(f"pool = {json.dumps(DEFAULT_POOL)}", f"pool = {json.dumps(pool)}")
        target = worker_config_path(config)
        target.parent.mkdir(parents=True, exist_ok=True)
        # mutcheck: m9-join-marker-checked-late
        if read_marker(data_dir) is not None:  # 서비스를 건드리기 전에 본다(표식이 맨 끝이다)
            raise OSError("handed-over.json already exists")
        # 고칠 명령은 임시 설정을 쓰기 **전에** 정한다 — 쓰고 나면 이름 조회가 그 자리를 기본으로
        # 읽어 `--config` 가 빠진다(G6)
        prepare = worker_prepare_command(target)
        why = self.handover_windows_problem()  # type: ignore[attr-defined]
        if why is not None:  # 승낙을 기다리는 사이 준비가 사라졌다 — 설정을 쓰기 전에 멈춘다(R2)
            # 처음 거절과 같은 고칠 명령을 남긴다(M2) — 준비만 하면 다시 합칠 수 있다
            raise OSError(
                f"this computer cannot become a worker without administrator rights: {why}; "
                f"run `{prepare}` once (it asks for administrator "
                "permission), then merge again"
            )
        # 합치기가 틀어지면 있던 워커의 켜짐 · 떠남 · 돎을 그대로 돌려놓는다(M3)
        task_world = _manager() == TASK_MANAGER  # Windows 작업 스케줄러가 서비스 관리자다
        before = snapshot_worker_state(worker_service_label(), target) if task_world else {}
        unknown = [name for name, value in before.items() if value is None]
        if unknown:  # mutcheck: win-merge-proceeds-on-unknown-worker-state
            # 있던 워커가 켜져 있었는지 · 돌고 있었는지 모르면 실패했을 때 돌려놓을 수 없다 —
            # 아무것도 바꾸지 않는다(M-g)
            raise OSError(
                f"cannot tell the state of the worker on this computer ({', '.join(unknown)} "
                "could not be read), so it was not changed; try again in a moment"
            )
        with _config_guard(target, self.log):
            aside = None
            if target.exists():
                aside = Path(f"{target}{BEFORE_SUFFIX}{hid}")
                n = 2
                while aside.exists():
                    aside = Path(f"{target}{BEFORE_SUFFIX}{hid}-{n}")
                    n += 1
                fsops.replace(target, aside)
            registering = False
            try:
                write_private(target, text.encode("utf-8"))
                registering = True  # 서비스가 반쯤 올라가다 말아도 내린다
                try:
                    _register_worker_service(config, target)
                except (install.ServiceError, OSError) as e:
                    if not task_world:
                        raise
                    # 점검 뒤에 작업이 사라지거나 스케줄러가 권한 오류 같은 `OSError` 로 답해도
                    # 처음 거절과 같은 고칠 명령을 남긴다(M-f · G6)
                    # mutcheck: win-merge-activation-failure-lacks-the-command
                    raise OSError(
                        f"{e}; run `{prepare}` once (it asks for administrator "
                        "permission), then merge again"
                    ) from None
                at = iso(datetime.now().astimezone())
                marker = {  # mutcheck: m9-merge-marker-without-sub-mark
                    "v": 1,
                    "kind": ch.KIND_MERGE,
                    "id": hid,
                    "to_url": to_url,
                    "at": at,
                    "became_sub_at": at,
                }
                if not write_marker_new(data_dir, marker):
                    raise OSError("handed-over.json already exists")
            except BaseException:
                # 새 설정이 자리에 있는 채 옛 설정을 못 되돌릴 수도 있다 — 그러면 일반 지킴이가
                # 부팅 때 새 설정을 띄운다. 되돌리기 **전에** 이 설정을 떠난 것으로 적어 둔다(G2)
                prior_mark, marked = _mark_left_before_restoring(task_world, target, self.log)
                # 표시를 못 썼으면 새 설정을 옆으로 치운다 — 못 되돌려도 부팅 때 뜨지 않게(K2)
                # mutcheck: win-unmarked-incoming-config-stays-bootable
                sidelined = (
                    _sideline_incoming(target, hid, self.log) if task_world and not marked else None
                )
                if registering:
                    with contextlib.suppress(Exception):
                        _unregister_worker_service(target)  # mutcheck: m9-join-service-left-up
                put_back = True
                try:
                    if aside is not None:
                        fsops.replace(aside, target)  # 새 설정 위에 옛 설정을 도로 놓는다
                    else:
                        fsops.unlink(target, missing_ok=True)
                except OSError as e:
                    put_back = False
                    if marked:
                        after = " and this computer is marked as having left the worker role"
                    elif sidelined is not None:
                        after = f" (the new config was moved aside to {sidelined})"
                    elif task_world:
                        after = (
                            "; the new config is still in place and may start "
                            "at the next boot unless it is moved away"
                        )
                    else:
                        after = ""
                    self.log(
                        f"merge {hid}: could not put the old worker config back ({e}) — the old "
                        "worker is not turned on again"
                        + after
                        + f"; move {aside if aside is not None else 'the old config'} back to "
                        f"{target} by hand, then run rcm setup --role worker"
                    )
                else:
                    if marked:  # 되돌렸다고 읽었다 — 쓴 표시를 있던 것으로 돌린다
                        _restore_left_mark(prior_mark, self.log)
                    if sidelined is not None:  # 치워 둔 새 설정은 토큰이 든 쓸모없는 파일이다
                        with contextlib.suppress(OSError):
                            fsops.unlink(sidelined, missing_ok=True)
                # 설정을 되돌렸다고 **읽은 뒤에** 이전 상태를 돌려놓는다 — 되돌린 설정의 표시여야
                # 한다. 못 되돌렸으면 켜지 않는다(M-g)
                # mutcheck: win-merge-reactivates-without-the-old-config
                if registering and put_back and _manager() == TASK_MANAGER:
                    restore_worker_state(worker_service_label(), target, before, self.log)
                raise


def _mark_left_before_restoring(
    task_world: bool, target: Path, log: Callable[[str], None]
) -> tuple[bytes | None, bool]:
    """실패한 합치기의 되돌리기 앞에서 이 설정(`target`)을 위한 「떠남」 표시를 쓴다 — 못 되돌려도
    지킴이가 새 설정을 띄우지 못한다(G2). (원래 있던 표시의 내용, 표시를 썼나)."""
    if not task_world:
        return None, False
    from remote_ci_monitor import paths, worker_keeper

    try:
        prior = worker_keeper.left_snapshot("worker")
        # mutcheck: win-failed-merge-leaves-the-incoming-config-bootable
        worker_keeper.mark_left("worker", target)
    except (OSError, paths.Moving) as e:
        log(f"merge: could not mark the worker role as left before the restore ({e})")
        return None, False
    return prior, True


def _sideline_incoming(target: Path, hid: str, log: Callable[[str], None]) -> Path | None:
    """떠남 표시를 못 썼을 때 — 새 설정(`target`)을 같은 폴더의 다른 이름으로 옮겨 둔다(K2).
    옛 설정을 못 되돌려도 그 자리가 비어 지킴이가 새 설정을 띄우지 못한다. 못 옮기면 None."""
    aside = Path(f"{target}.merge-failed-{hid}")
    try:
        # 있는지 보는 일도 실패할 수 있다 — 그래도 등록 해제 · 복원 · 경고는 이어져야 한다(P1)
        # mutcheck: win-sideline-exists-outside-the-try
        if not target.exists():
            return None
        n = 2
        while aside.exists():
            aside = Path(f"{target}.merge-failed-{hid}-{n}")
            n += 1
        fsops.replace(target, aside)
    except OSError as e:
        log(f"merge {hid}: could not move the new worker config aside ({e})")
        return None
    return aside


def _restore_left_mark(prior: bytes | None, log: Callable[[str], None]) -> None:
    from remote_ci_monitor import paths, worker_keeper

    try:
        worker_keeper.restore_left("worker", prior)
    except (OSError, paths.Moving) as e:
        log(f"merge: could not put the worker's left mark back as it was ({e})")


def _register_worker_service(config: ServerConfig, target: Path) -> None:
    """워커 서비스를 올리고 시작한다(§4.8 3 — 서비스 파일은 §4.5 6 과 같은 함수로 만든다).
    서버 서비스는 건드리지 않는다."""
    from remote_ci_monitor import install
    from remote_ci_monitor import setup as rcm_setup
    from remote_ci_monitor.core import setup as core_setup

    manager = _manager()
    if manager is None:
        raise OSError("no service manager on this computer — cannot start the worker service")
    label = worker_service_label()
    if manager == core_setup.TASK:  # Windows: 미리 등록된 작업을 켜고 띄운다 — 등록 · 승인 없이(R2)
        activate_worker_task(label, target)  # 실패하면 `_join` 이 고칠 명령을 붙인다(G6)
        return
    rcm, _ = rcm_setup.find_rcm()
    home = install.SYSTEM.home()
    log_file = rcm_setup.service_log_dir(manager, home) / core_setup.log_file_name(label)
    plan = SimpleNamespace(role="worker", config=target)
    data = rcm_setup._render_service(
        plan,
        manager,
        rcm=rcm or Path(sys.executable).with_name("rcm"),
        home=home,
        label=label,
        log=log_file,
    )
    staged = config_folder(config) / "service" / core_setup.service_file_name(label, manager)
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(data)
    install.register_service(staged, label=label, manager=manager)


def _unregister_worker_service(target: Path) -> None:
    """`_register_worker_service` 가 올린 워커 서비스를 같은 관리자 · 같은 라벨로 내린다."""
    from remote_ci_monitor import install

    manager = _manager()
    if manager is None:
        return
    if manager == TASK_MANAGER:  # Windows: 작업은 지우지 않는다 — 꺼 두고 멈추기만 한다(R2)
        from remote_ci_monitor import worker_keeper

        worker_keeper.deactivate("worker")
        install.end_owned_task(worker_service_label(), role="worker", config=target)
        return
    install.remove_service(worker_service_label(), manager=manager)


def _new_id() -> str:
    import secrets

    return secrets.token_hex(8)


def _say(e: BaseException) -> str:
    text = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
    return text.replace("\n", " ")[:600]
