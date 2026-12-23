"""HTTP 서버 — `http.server.ThreadingHTTPServer` · 라우트 · 토큰 인증 · hardening.

라우트(PLAN.md 「서버 API」):
  POST /jobs · PUT /jobs/{id}/tree · GET /jobs/{id}?tail=N · GET /jobs/{id}/log?offset=N ·
  POST /jobs/{id}/cancel · GET /api/status · GET /api/health · GET /api/whoami ·
  POST /pause · POST /resume · POST /reload · `/worker/*`(원격 워커, `remote_workers.py`) ·
  GET /client/remote_ci_monitor-<X>-py3-none-any.whl(자기 클라이언트 wheel, `clientwheel.py`)

hardening: 소켓 타임아웃(일반 10초, 업로드 60초) · `Content-Length` 필수(chunked 는 411) ·
JSON 본문 64KB · 동시 요청 `max_concurrent_requests` 초과 503 · 경로 정규화 ·
405/400/401/403/404/409/411/413 명확히 · 예외는 500 한 줄(스택·토큰·경로 없음) ·
이른 반환도 선언된 본문을 먹고 나간다(못 먹으면 닫는다 — keep-alive 어긋남 방지).
요청 로그는 debug 에만.

M0 에서 `/api/status` 는 요청 때마다 DB 에서 다시 만든다(이벤트 갱신 모델과 SSE 는 M1).
"""

from __future__ import annotations

import base64
import contextlib
import fnmatch
import gzip
import hashlib
import hmac
import importlib.resources
import ipaddress
import json
import mimetypes
import os
import re
import shutil
import signal
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from remote_ci_monitor import __version__, device_ssh
from remote_ci_monitor import leave as leave_proof
from remote_ci_monitor.capabilities import (
    CHECK_LABEL,
    CHECK_REQUESTER,
    NO_LOCAL_LANES_MESSAGE,
    AmbiguousMachine,
    CapabilitiesMixin,
    CapabilityError,
    MachineDown,
    NoLocalLanes,
    NotACandidate,
)
from remote_ci_monitor.clientwheel import (
    CANCEL_MIN_CLIENT_VERSION,
    MIN_CLIENT_VERSION,
    RETRY_MIN_CLIENT_VERSION,
    WheelBuildError,
    build_wheel,
    wheel_filename,
)
from remote_ci_monitor.config import (
    LOOPBACK_BINDS,
    RELEASE_ROLES,
    ConfigError,
    ReleaseListing,
    RepoConfig,
    ServerConfig,
    admission_warnings,
    advertise_enabled,
    advertise_warning,
    load_server_config,
    retention_warning,
    reuse_warnings,
    server_base_url,
    supersede_skipped_presets,
    supersede_warnings,
    tool_warnings,
)
from remote_ci_monitor.coordinators import CoordinatorsMixin, check_on_start, retire_on_start
from remote_ci_monitor.core import admission, jobenv, outcome, routing
from remote_ci_monitor.core import artifacts as art
from remote_ci_monitor.core import devices as device_rules
from remote_ci_monitor.core import pairing as pair_core
from remote_ci_monitor.core.capability import LOCAL_WORKER
from remote_ci_monitor.core.capability import report_staleness as cap_report_staleness
from remote_ci_monitor.core.computer import computer_by_addr, computer_of, same_computer
from remote_ci_monitor.core.failures import failures_json
from remote_ci_monitor.core.gitref import validate_ref
from remote_ci_monitor.core.inputs import InputError, duration_key, validate_inputs
from remote_ci_monitor.core.joblink import LinkError, parse_link
from remote_ci_monitor.core.manifest import (
    ManifestError,
    manifest_tree_hash,
    missing_hashes,
    validate_manifest,
)
from remote_ci_monitor.core.mdns import instance_name
from remote_ci_monitor.core.model import (
    BUSY_STATES,
    CANCELLED,
    CANCELLING,
    DEFAULT_POOL,
    FAILED,
    MODE_GIT_REF,
    MODE_TREE,
    PLACEMENT_CAPABLE,
    PLACEMENT_POOL,
    PRIORITY_HIGH,
    QUEUED,
    REASON_NEEDS_ACTION,
    REASON_NO_CAPABLE_MACHINE,
    REASON_NOT_SCHEDULED,
    REASON_WAITING_FOR_LANE,
    REASON_WAITING_FOR_MACHINE,
    SCHEDULED,
    SUCCEEDED,
    TIMED_OUT,
    TOKEN_ADMIN,
    TOKEN_CLIENT,
    TOKEN_WORKER,
    UPLOADING,
    WORKER_IDLE,
    Action,
    HostSample,
    Job,
    JobLink,
    Median,
    OpenHold,
    Paused,
    Pool,
    Preset,
    QueueRow,
    Requester,
    ServerInfo,
    Source,
    StatusModel,
    Step,
    WorkerInfo,
    lane_computer,
)
from remote_ci_monitor.core.progress import Marker, progress_for_job, progress_from_markers
from remote_ci_monitor.core.queue import (
    QueueConfig,
    StepMedian,
    compute_queue,
    eta_for_new,
    join_key,
    medians_from,
    priority_from_name,
    split_by_pool,
    step_medians_from,
)
from remote_ci_monitor.core.reload import changed_keys, reload_summary
from remote_ci_monitor.core.reuse import (
    definition_hash,
    max_age_hours,
    reuse_exclusion,
    reuse_verdict,
    reused_from,
)
from remote_ci_monitor.core.schedule import (
    ScheduleError,
    effective_deadline_seconds,
    resolve_start,
    server_zone,
)
from remote_ci_monitor.core.startup import Startup, noop_step
from remote_ci_monitor.core.status import (
    action_json,
    artifacts_json,
    hold_doc_json,
    hold_item_json,
    iso,
    queue_row_json,
    ran_on,
    recent_json,
    scheduled_json,
    status_json,
    step_timeline_json,
)
from remote_ci_monitor.core.supersede import SUPERSEDE_OFF, successor_of, superseded_by
from remote_ci_monitor.devices import DevicesMixin, _removal_body
from remote_ci_monitor.events import (
    JOB_KINDS,
    KIND_HOST_SAMPLE,
    KIND_IRREVERSIBLE_HOLD,
    KIND_JOB_CHANGED,
    KIND_JOB_FINISHED,
    KIND_MARKER,
    KIND_SERVER,
    EventBus,
)
from remote_ci_monitor.follow import valid_version
from remote_ci_monitor.gitops import (
    STDERR_TAIL_LINES,
    GitError,
    GitTimeout,
    branch_log,
    checkout,
    ensure_mirror,
    fetch_all,
    is_ancestor,
    ref_sha,
    resolve_ref,
    tags_matching,
)
from remote_ci_monitor.handover import (
    HandoverHandlerMixin,
    HandoverMixin,
    pre_serve,
    startup_check,
)
from remote_ci_monitor.hostsample import HostSampler
from remote_ci_monitor.janitor import Janitor, reconcile_shelf_on_start
from remote_ci_monitor.materialize import blob_path, stale_blob_keys
from remote_ci_monitor.mdns import Responder, local_ipv4s, search_knocks
from remote_ci_monitor.nearby import (
    NEARBY_SEARCH_COLLECT_MAX,
    NEARBY_SEARCH_SECONDS,
    KnockRateLimiter,
    NearbyList,
    SearchRunner,
    ViewerLog,
)
from remote_ci_monitor.notify import Notifier
from remote_ci_monitor.pairing import (
    KNOCK_RATE_MESSAGE,
    KNOCK_RETRY_AFTER_SECONDS,
    NONCE_HEADER,
    PAIR_KEY_FILE,
    REJECT_MAC_KEY,
    ChallengeLedger,
    PairingMixin,
    PairRefusal,
    PairWindows,
    bearer_secret,
    load_or_create_pair_key,
    read_pair_key,
    reject_target,
)
from remote_ci_monitor.release_driver import (
    KIND_CONFIRM,
    KIND_RETRY,
    KIND_START,
    DriverRunner,
    base_env,
    driver_stages,
    knows_version_stage,
    log_tail,
    pid_alive,
    plan_n,
)
from remote_ci_monitor.release_secrets import SecretError, SecretStore, masker, store_for
from remote_ci_monitor.release_state import (
    AUTO_BUILD_NUMBER,
    GOLIVE_LIVE_STATES,
    GOLIVE_RELEASE_MODE,
    PLATFORMS,
    PREFILL_KEYS,
    artifact_member,
    golive_live,
    listing_diff,
    live_versions,
    merged_listing,
    next_version_hint,
    numbers_match,
    parse_doc,
    plan_number,
    read_bundle_member,
    release_view,
    resolve_build_number,
    role_windows,
    version_name_check,
)
from remote_ci_monitor.release_verify import run_verify
from remote_ci_monitor.remote_workers import (
    LOG_OFFSET_HEADER,
    MAX_WORKER_LOG_BODY,
    SESSION_HEADER,
    RemoteWorkersMixin,
    log_offset_arg,
)
from remote_ci_monitor.shelf_copier import ShelfCopier
from remote_ci_monitor.shelf_server import ShelfAppMixin, ShelfHandlerMixin, is_shelf_path
from remote_ci_monitor.store import (
    DB_VERSION,
    EVENT_REUSE_ELIGIBLE,
    LOGIN_TICKET_TTL,
    ROLE_CANCEL_JOB,
    ROLE_LEAVE_SUBMISSION,
    VERSION_CLOSED_STATES,
    VERSION_CREATING,
    VERSION_DISCARDED,
    VERSION_EDITING,
    VERSION_FAILED,
    VERSION_RUNNING,
    VERSION_SUBMITTED,
    ReleaseRight,
    ReleaseRightGone,
    ReuseBlocked,
    ScheduleExists,
    Store,
    StoreError,
    TargetGone,
    TokenInfo,
    release_url_sha256,
)
from remote_ci_monitor.trials import TrialsMixin
from remote_ci_monitor.worker import Worker, start_workers, tail_lines

MAX_JSON_BODY = 64 * 1024
LOGIN_BODY_MAX = 1024  # 로그인 표 라우트 셋의 본문 상한 — `{"ticket": …}` 하나가 든다
MAX_MANIFEST_BODY = 32 * 1024 * 1024  # 팀 트리(수만 파일)의 manifest 는 64 KB 를 훌쩍 넘는다
MAX_DRAIN_BODY = 1024 * 1024  # 답하기 전에 삼켜 줄 요청 본문의 상한 — 넘으면 연결을 닫는다
UPLOAD_CHUNK = 64 * 1024
REQUEST_TIMEOUT = 10
UPLOAD_TIMEOUT = 60
HERE_OWN_IPS_SECONDS = 60  # `/api/here` 가 서버 자신의 주소를 다시 읽는 간격(M12)
DEFAULT_TAIL = 5
MAX_TAIL = 50
JANITOR_SECONDS = 5.0
_HOST_RE = re.compile(r"^[A-Za-z0-9.\-_\[\]:]{1,255}$")  # Host 헤더 — URL 에 넣을 만한 모양만
#: 「아무 주소」 Host — 링크에 넣으면 다른 기기에서 안 열린다(M5o 결정 120)
_ANY_HOST_RE = re.compile(r"(0\.0\.0\.0|\[::\]|::)(:\d+)?")
RESOLVE_CONCURRENCY = 2  # 동시에 원격 ls-remote 를 도는 제출 수. 핸들러 32개가 묶이지 않게
WORKER_BLOB_SLOTS = 8  # 워커의 manifest · blob 동시 전송(요청 자리 32 의 4분의 1 — M11 검토)
MANIFEST_CONCURRENCY = 4  # 동시에 메모리에 올리는 manifest 수(32 MB × 핸들러 32개를 막는다)
_JOB_RE = re.compile(
    r"^/jobs/(\d+)"
    r"(/tree/manifest|/tree|/log|/cancel|/run-again|/priority|/keep|/release-hold"
    r"|/artifacts/archive|/artifacts/ack|/artifacts)?$"
)
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_JOB_EVENTS_RE = re.compile(r"^/jobs/(\d+)/events$")
#: `POST /machines/{id}/recheck` — 머신 id 는 워커 이름 또는 `@local`(M5n §8.1). 웹은
#: `encodeURIComponent` 로 부르므로 `@` 가 `%40` 으로 온다 — 그 하나만 받아 `@local` 로 푼다
_RECHECK_RE = re.compile(r"^/machines/((?:@|%40)local|[A-Za-z0-9][A-Za-z0-9._-]{0,63})/recheck$")
#: `POST /worker/leave` 의 응답 MAC(M10 결정 604)
LEAVE_LABEL = "rcm-leave-v1"
LEAVE_MAC_KEY = "leave_mac"
_WORKER_RE = re.compile(r"^/worker/(register|claim|heartbeat|capabilities)$")
_WORKER_JOB_RE = re.compile(
    r"^/worker/jobs/(\d+)/(tree|manifest|blobs|phase|log|finish|artifacts)$"
)
_ID_IN_PATH = re.compile(r"/(\d+)")
#: 스토어 탭(릴리스 프로파일) — `/api/repos/<repo>[/fetch|/secrets[/<secret>[/<file>]]|/verify]`.
#: 이름 조각은 `/` 없는 아무 글자 — 맞는지는 설정의 이름과 **글자 그대로** 비교해 정한다.
_REPO_RE = re.compile(
    r"^/api/repos/([^/]+)(?:/(fetch|verify|secrets|share)(?:/([^/]+)(?:/([^/]+))?)?)?$"
)
#: `PUT …/secrets/<name>` 본문 상한 — 프로파일의 `max_kb` 는 그 안에서 다시 잰다
MAX_SECRET_BODY = 4 * 1024 * 1024
#: 스토어 탭 API 계약 v2 — `/api/repos/<repo>/release[/<action>[/validate|/file]]`.
_RELEASE_RE = re.compile(
    r"^/api/repos/([^/]+)/release"
    r"(?:/(plan|review|upload|status|golive|listing|github|driver|start|confirm|abort|retry)"
    r"(?:/(validate|file))?)?$"
)
#: 버전 페이지(docs/version-page-workplan.md §2.2) —
#: `/api/repos/<repo>/release/versions[/<id>[/listing|/diff]]`.
_VERSIONS_RE = re.compile(r"^/api/repos/([^/]+)/release/versions(?:/(\d+)(?:/(listing|diff))?)?$")
#: `PUT …/versions/<id>/listing` — 값 하나의 상한(바이트)과 본문 상한. 문안 필드는 여럿이라
#: 기본 JSON 본문 상한(64 KB)으로는 모자란다.
LISTING_VALUE_MAX_BYTES = 16 * 1024
LISTING_BODY_MAX_BYTES = 256 * 1024
VERSION_HISTORY_LIMIT = 20
#: 계약 §2 — 역할별로 rcm 이 보내는 입력. 프리셋이 그 밖에 선언한 입력은 기본값 그대로다.
RELEASE_MODES = {
    "upload": ("rehearsal", "upload"),
    "review": ("plan", "submit"),
    "golive": ("plan", GOLIVE_RELEASE_MODE),
}
RELEASE_PLATFORMS = ("both", "ios", "android")
MANAGED_PUBLISHING_VALUES = ("not-checked", "confirmed-on")
MANAGED_PUBLISHING_CONFIRMED = "confirmed-on"
LISTING_VALUES = ("notes-only", "full")
PHASED_VALUES = ("1", "0")
#: 서버가 **절대** 보내지 않는 입력 이름 — 프리셋이 선언만 해도 거절한다(409 `unsafe_preset`).
UNSAFE_INPUT_NAMES = frozenset({"automatic_release", "rollout", "release_status"})
_BUILD_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_TRACK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
LISTING_TIMEOUT = 20.0
LISTING_MAX_BYTES = 64 * 1024
LISTING_FILE_MAX_BYTES = 5 * 1024 * 1024
LISTING_MAX_SCREENSHOTS = 200
#: `GET …/release/listing` 의 답을 이만큼(초) 기억한다(워크플랜 §14-1). 버전 페이지는 5초마다
#: 물어보는데 그 명령 둘을 진짜 스토어를 읽는 데 쓰는 프로젝트가 있다 — 열어 둔 브라우저 하나가
#: 빌드 머신에서 5초마다 프로세스를 돌리게 두지 않는다. 짧게 잡는 것은 문안 파일을 고치고 새로
#: 고친 사람이 오래 기다리지 않게 하려는 것이다.
LISTING_CACHE_TTL = 30.0
#: 그 기억의 키 — (저장소, 체크아웃 sha, build_name) — 와 값 — (만료 시각, 그때의 listing
#: 설정, 답). sha 가 키에 있으니 다른 sha 의 답은 절대 나가지 않는다.
_ListingKey = tuple[str, str, str]
_ListingEntry = tuple[float, ReleaseListing, dict[str, Any]]
#: `GET …/release/driver` 가 돌리는 대장 `--status` 하나를 이만큼(초) 기억한다(워크플랜 §17-4).
#: 웹의 타이머는 15초이고 그대로 둔다 — 그보다 조금 길게 잡아야 연이은 두 번이 한 번으로 합쳐지고,
#: 탭이 여럿이어도 빌드 머신에서 도는 프로세스는 이 간격에 하나가 상한이다. 답의 나머지(행 · 로그
#: 끝 · plan N)는 캐시하지 않는다 — 그것들은 프로세스를 안 돌린다.
DRIVER_STATUS_CACHE_TTL = 20.0
#: 그 기억의 키 — (저장소, 대장 체크아웃 sha, build_name, 회차 id, 도는 중인가, 종료 코드).
#: 회차가 바뀌거나 끝나면 키가 달라져, **낡은 답이 그것이 말하는 것보다 오래 살아남지 못한다**.
_DriverStatusKey = tuple[str, str, str, int | None, bool, int | None]
_DriverStatusEntry = tuple[float, list[str] | None, str | None]
#: 묶음이 아직 오는 중 — 버전 훅이 기다렸다가 `artifacts_changed` 때 다시 본다
ART_IN_TRANSIT = frozenset({art.PENDING, art.COLLECTING, art.UPLOADING})


#: 서버 로그의 「client <토큰 이름> runs v<X>」 를 기억하는 (토큰 이름, 버전) 쌍의 상한(M5q §14.10).
CLIENT_VERSION_PAIRS_MAX = 256
_CLIENT_AGENT_RE = re.compile(r"rcm/(.+)")


def log_line(msg: str) -> None:
    """서버 로그 한 줄. `App` 이 생기기 전 기동 단계도 같은 모양으로 남긴다."""
    print(f"[rcm] {msg}", file=sys.stderr, flush=True)


#: 기동 단계 수 — port · database · identity(M9 PR6) · presets(`serve`) + `App.start` 가 켜는 아홉
#: (M5n 의 machine 포함)
STARTUP_STEPS = 13
#: 프리셋 이름을 다 싣지 않는다 — 전부는 「listening」 배너에 있다
STARTUP_PRESET_NAMES = 3


def _presets_detail(config: ServerConfig) -> str:
    """`10 · gate, gate-fast, gate-commit …` — 없으면 「none」."""
    names = [p.name for p in config.presets]
    if not names:
        return "none"
    head = ", ".join(names[:STARTUP_PRESET_NAMES])
    more = " …" if len(names) > STARTUP_PRESET_NAMES else ""
    return f"{len(names)} · {head}{more}"


#: 404 가 길을 알려 준다(M5h · 결정 69). 별칭 라우트는 만들지 않는다 — 한 가지에 이름 하나다.
_ROUTES_HINT = (
    "routes: GET /api/status · GET /api/health · GET /jobs/<id> · GET /jobs/<id>/log · POST /jobs"
)


def not_found_hint(path: str) -> str:
    """모르는 경로에 맞는 길 한 줄. 숫자가 있으면 그 잡의 진짜 경로, 없으면 주요 라우트.

    `/api/status` 가 `/api` 아래인데 잡은 `/jobs` 아래라 `/api/jobs/162` 는 자연스러운
    오추측이다. 그 오추측에 아무 말도 안 하면 사람이 로그를 못 찾는다(신고 2).
    """
    found = _ID_IN_PATH.findall(path)
    if not found:
        return _ROUTES_HINT
    n = found[-1]  # `/v1/jobs/162` 의 잡 번호는 앞의 버전이 아니라 **뒤의 숫자**다
    return (
        f"job #{n} is GET /jobs/{n} · its log is GET /jobs/{n}/log "
        f"with that job's token (try: rcm logs {n})"
    )


_STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/static/i18n.js": ("i18n.js", "application/javascript; charset=utf-8"),
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
}
SNAPSHOT_MAX_AGE_SECONDS = 0.2
#: claim 앞의 계획이 잠금을 기다리는 시한(초, M7 검증 2). 못 얻으면 계획 없이 간다 — 계산이 claim 을
#: 붙잡지 않는다
ROUTING_LOCK_SECONDS = 0.05
#: claim 의 문(`routing_gate`)이 계획 잠금을 기다리는 시한(초). 못 얻으면 이번에는 `fastest` 잡을
#: 아무도
#: 안 집는다 — 「이번에 안 집었다」는 낡은 계획의 가장 나쁜 결과이고 1초 안에 다시 묻는다
ROUTING_GATE_LOCK_SECONDS = 1.0
#: 계획은 물음마다 만들지 않고 이 나이(단조 초)까지 나눠 쓴다(M7 §4.4 「비용」, `_snapshot` 과 같다)
ROUTING_PLAN_SECONDS = 0.2
#: 중앙값은 잡이 끝날 때만 다시 재지만, 잡이 하나도 안 끝나는 동안에도 45일 창은 흘러간다 —
#: 그래서 시간으로도 상한을 둔다. 무효화 경로를 하나 놓쳐도 이 안에 스스로 낫는다.
MEDIANS_MAX_AGE_SECONDS = 300.0
#: 단계 중앙값 하나를 만드는 데 읽는 **성공 잡 수**. 설정 키가 아니라 모듈 상수다 — 성능
#: 손잡이일 뿐이고, 남의 `server.toml` 에 들어가면 되돌리기 어려운 이름이 하나 더 는다.
STEP_SAMPLE_JOBS = 10
SSE_TICK_SECONDS = 1.0
SSE_WRITE_TIMEOUT_SECONDS = 30.0
_PATH_RE = re.compile(r"/[^\s'\"]+")
#: 제어문자(개행 포함) — 로그 줄 위조를 막는다. 문면은 남기고 한 줄로 접는다.
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _safe(text: str) -> str:
    """오류 문구를 로그·상태 문서에 실을 수 있게 다듬는다 — 절대 경로를 지우고 한 줄로 접는다.

    **경로 지우개지 비밀 지우개가 아니다.** 경로 밖에 맨몸으로 있는 토큰은 못 지운다. 그래서
    자세한 문구는 로그에만 두고, 인증 없이 읽히는 `last_error` 에는 예외 이름까지만 낸다.

    제어문자를 공백으로 바꾸는 이유: 문구 안의 `\\n` 이 그대로 나가면 진짜 `[rcm] error:` 줄처럼
    생긴 두 번째 줄이 로그에 찍힌다 — 사람도 로그를 긁는 경보도 속는다.
    """
    return _CTRL_RE.sub(" ", _PATH_RE.sub("<path>", text))[:200]


def _finish_outcome(code: str, **args: Any) -> dict[str, Any]:
    """`store.finish` 에 바로 넣을 요약 세 값. 결정 37 — 문장은 outcome 표가 만든다."""
    text, code, clean = outcome.summary(code, **args)
    return {"summary": text, "summary_code": code, "summary_args": clean}


def _upload_conflict(job: Job | None, state: str | None = None) -> dict[str, Any]:
    """업로드 409 본문의 덧붙임 — `state`, 그리고 새 잡에 밀려 취소됐으면 `superseded_by`(M5o A22).

    `rcm run` 이 잡을 다시 조회하지 않고도 「밀려났다」를 말할 수 있게 한다 — 업로드가 실패한
    자리에서는 표시용 조회를 하지 않는다는 약속이 있다(`--no-wait` 회복력 시험).
    """
    out: dict[str, Any] = {"state": state if state is not None else (job.state if job else None)}
    successor = successor_of(job) if job is not None else None
    if successor is not None:
        out["superseded_by"] = successor
    return out


def _redact_url(url: str) -> str:
    """`https://user:token@host/…` 의 userinfo 를 지운다 — 저장소 URL 은 응답에 실리므로."""
    scheme, sep, rest = url.partition("://")
    if not sep or "@" not in rest.split("/", 1)[0]:
        return url
    host_part, slash, path = rest.partition("/")
    return f"{scheme}://***@{host_part.rsplit('@', 1)[1]}{slash}{path}"


def _mb(n: int) -> str:
    return f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB"


def _norm_addr(addr: str) -> str:
    """주소의 하나뿐인 글자 — IPv4 를 IPv6 로 감싼 `::ffff:a.b.c.d` 를 IPv4 로 푼다. 주소가 아니면
    그대로 둔다(견줄 때 맞지 않을 뿐이다)."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return addr
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    return str(ip)


def _is_this_computer(addr: str) -> bool:
    """이 컴퓨터의 주소인가 — 루프백이거나 이 컴퓨터의 인터페이스에 묶인다. 묶어 볼 뿐 연결하지
    않는다(`setup.is_local_address` 와 같은 방법이다)."""
    try:
        ip = ipaddress.ip_address(_norm_addr(addr))
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.bind((str(ip), 0))
    except OSError:
        return False
    return True


def _login_source_matches(entry: str, addr: str) -> bool:
    """로그인 표의 `from` 항목 하나가 이 출발 주소에 맞나. `local` 은 이 컴퓨터(루프백이거나 이
    컴퓨터의 주소)이고, 그 밖의 항목은 적어 둔 주소와 정확히 같아야 한다(M8 §4.16)."""
    if entry == "local":
        return _is_this_computer(addr)
    return _norm_addr(entry) == _norm_addr(addr)


class ApiError(Exception):
    challenge = "bearer"  # 401 의 WWW-Authenticate 종류. 읽기 라우트는 basic 모드에서 "basic"

    def __init__(
        self, status: int, message: str, *, headers: dict[str, str] | None = None, **extra: Any
    ):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra
        self.headers = headers or {}  # Retry-After 같은 응답 헤더


class JsonBodyError(ApiError):
    """본문을 읽었으나 JSON 이 아니거나 너무 깊다 — 400. 익명 `POST /api/login` 만 이것을 같은 403
    으로 바꾼다(길이 오류 411 · 400 과 크기 초과 413 은 그대로다)."""


@dataclass
class _DbSnapshot:
    """DB 에서 읽은 것의 캐시. 잡 이벤트가 오면 dirty, 아니면 짧은 TTL 로 다시 읽는다(명세 0-A)."""

    loaded_at: float
    jobs: list[Job]
    markers: dict[int, list[Marker]]
    queue_error: str | None
    recent: list[Job] | None
    recent_error: str | None
    medians: dict[str, Median] | None
    medians_error: str | None
    paused: Paused | None
    pool_medians: dict[str, dict[str, Median]] = field(default_factory=dict)  # 기본 풀 밖 (M5b)
    #: 섹션 실패의 **종류**(결정 37). 원문은 위의 `*_error` 에 남는다.
    queue_error_code: str | None = None
    recent_error_code: str | None = None
    medians_error_code: str | None = None
    #: 도는 잡의 key → 단계 이름 → 중앙값. 멈춤 판정이 이걸로 돈다 (M5m)
    step_medians: dict[str, dict[str, StepMedian]] = field(default_factory=dict)
    #: 호스트 → key → 중앙값(M5n §7.1). 기대 시간은 그 호스트에서 잰다
    host_medians: dict[str, dict[str, Median]] = field(default_factory=dict)
    #: (호스트, key) → 단계 이름 → 중앙값. 다른 호스트로 물러나지 않는다(결정 102)
    host_step_medians: dict[tuple[str, str], dict[str, StepMedian]] = field(default_factory=dict)
    step_medians_error: str | None = None
    step_medians_error_code: str | None = None
    #: 최근 행의 마지막 「사람이 할 일」 표식(M5s) — 잡 id → Action. 표식 없는 잡은 없다
    recent_actions: dict[int, Action] = field(default_factory=dict)
    #: 반복 사슬에 든 대기 · 실행 · 예약 잡의 사슬 표식(M5s 결정 233) — 잡 id → Action
    chain_actions: dict[int, Action] = field(default_factory=dict)
    #: 예약 잡(M5s) — 승격 시각 순. 큐 계산에는 들어가지 않는다(결정 206)
    scheduled: list[Job] | None = field(default_factory=list)
    scheduled_error: str | None = None
    scheduled_error_code: str | None = None
    #: 열린 그룹 홀드(M5t-b §4.8) — 큐 행의 사유와 `irreversible_holds`. 큐 절의 일부다.
    #: 못 읽었으면 None(모름) — `[]` 은 「열린 홀드 없음」이다
    open_holds: list[OpenHold] | None = field(default_factory=list)


def open_hold_of(row: dict[str, Any]) -> OpenHold:
    """`store.open_holds()` 의 행 → `OpenHold`."""
    return OpenHold(
        job_id=int(row["job_id"]),
        group=row["group"],
        scope=row["scope"],
        pool=row["pool"],
        host_key=row.get("host_key"),
        since=row.get("since"),
        preset=row.get("preset"),
        worker=row.get("worker"),
        cause=row.get("cause") or "",
    )


def with_chain_action(row: QueueRow, action: Action | None) -> QueueRow:
    """큐 행에 사슬 표식을 단다(M5s 결정 233). 그 시도가 스스로 찍은 표식이 있으면 그대로다.

    표식이 있으면 이유는 `needs_action` 이다 — 시도 사이에 그룹이나 레인을 기다리는 행도
    「Needs a look」에 남는다. 취소 중인 행은 이제 할 일이 없으므로 `cancelling` 그대로다."""
    if action is None or row.action is not None or row.job.state == CANCELLING:
        return row
    return replace(row, action=action, reason=REASON_NEEDS_ACTION)


def scheduled_action(doc: dict[str, Any], action: Action | None) -> dict[str, Any]:
    """예약 행 문서에 사슬 표식과 이유를 채운다(M5s 결정 233). 없으면 둘 다 null 이다."""
    doc["action"] = action_json(action)
    doc["reason"] = REASON_NEEDS_ACTION if action is not None else None
    return doc


def shown_pool(job: Job) -> str:
    """잡이 **보이는** 풀 — 대기 · 예약 중인 any-capable 잡은 `display_pool`, 그 밖은 `pool`
    (M5n §5.2)."""
    if (job.is_waiting or job.is_scheduled) and job.display_pool:
        return job.display_pool
    return job.pool


class App(
    RemoteWorkersMixin,
    CapabilitiesMixin,
    TrialsMixin,
    ShelfAppMixin,
    PairingMixin,
    DevicesMixin,
    CoordinatorsMixin,  # `HandoverMixin` 앞 — `handover_delete` 가 합치기 행을 먼저 본다(M9 PR6)
    HandoverMixin,
):
    """서버의 상태와 동작. HTTP 핸들러는 얇고, 규칙은 여기에 있다(테스트하기 쉽게)."""

    def __init__(
        self,
        config: ServerConfig,
        store: Store,
        *,
        now_fn: Callable[[], datetime] = _utcnow,
        version: str = __version__,
        debug: bool = False,
        mono_fn: Callable[[], float] | None = None,
        pair_key: bytes | None = None,
    ):
        self.config = config
        self.store = store
        self.now_fn = now_fn
        # 서버 신원 키(M5t-c §4.2). `serve()` 는 기동 때 읽어 넘긴다. 직접 만든 App(시험)은 처음
        # 쓸 때 `data_dir` 에서 읽거나 만든다(`PairingMixin.pair_key`)
        self._pair_key = pair_key
        # 짝짓기 창은 프로세스 메모리에만 둔다(291) — 재시작하면 사라지고 reload 는 건드리지 않는다
        self._pair_windows = PairWindows()
        self._pair_challenges = ChallengeLedger()
        self.pair_ips_fn: Callable[[], list[str]] = local_ipv4s  # 화면 URL 후보(시험이 바꾼다)
        # M12: `/api/here` 가 읽는 서버 자신의 주소 — 요청마다 이름을 풀지 않고 60초 캐시한다
        # (`ViewerLog._own` 과 같은 규칙). (읽은 단조 시각, 주소 목록)
        self._here_ips: tuple[float, list[str]] | None = None
        self._here_ips_lock = threading.Lock()
        # 근처 기기(M5w §4.4) — 목록 · 조회자 · knock 속도 상한 · 검색은 메모리에만 둔다(결정 410).
        # 검색 함수는 시험이 가짜 소켓으로 바꾼다(진짜 망에 `_rcm-knock._tcp` 를 묻지 않게)
        self.nearby = NearbyList()
        self.knock_rate = KnockRateLimiter()
        self.nearby_search_fn: Callable[[], Any] = lambda: search_knocks(
            NEARBY_SEARCH_SECONDS, NEARBY_SEARCH_COLLECT_MAX
        )
        # 단조 시계(M5t-b 결정 266) — 끊김 유예는 벽시계가 아니라 이것으로 잰다. 바닥은 기동 시각.
        # 주입 시계만 받은 곳(시험)에서는 그 시계를 따른다 — 시간을 미는 시험이 유예도 민다
        if mono_fn is None:
            mono_fn = time.monotonic if now_fn is _utcnow else (lambda: now_fn().timestamp())
        self.mono_fn = mono_fn
        self.started_mono = mono_fn()
        self.version = version
        self.debug = debug
        self.started_at = now_fn()
        self.viewers = ViewerLog(lambda: self.pair_ips_fn(), started_at=self.started_at)
        self.nearby_search = SearchRunner(
            lambda: self.nearby_search_fn(), self._apply_nearby_search, now_fn
        )
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.workers: list[Worker] = []
        self._last_error: str | None = None
        #: `/api/health` 의 capacity 예외 중 마지막으로 남긴 것 — 같은 예외는 다시 안 남긴다
        self._capacity_error: tuple[str, str] | None = None
        #: 마지막으로 남긴 일시정지 여부의 읽기 실패(`_load_snapshot`)
        self._paused_error: tuple[str, str] | None = None
        self._lock = threading.Lock()
        self._janitor: threading.Thread | None = None
        self.retention: Janitor | None = None
        self.notifier: Notifier | None = None
        self._resolve_sem = threading.BoundedSemaphore(RESOLVE_CONCURRENCY)
        #: `"supersede": false` 로 낸 tree 잡 — 업로드가 끝날 때까지 기억한다(M5o 결정 116).
        #: 프로세스 안에만 둔다: 재시작은 업로드 중인 잡을 어차피 `cancelled` 로 닫는다.
        self._no_supersede: set[int] = set()
        self._no_supersede_lock = threading.Lock()
        # 업로드 마감 잠금(M11 결정 632) — manifest · blob · tar 세 길이 「상태 확인 → 반대쪽
        # 내용 확인 → 내용 파일 놓기 → 잡 행 쓰기 → 판정 · 전이」를 이 잠금 하나 안에서 한다.
        # 잠금 안은 짧다(본문 받기 · manifest 검증 · 해시 계산은 밖에서 한다)
        self._upload_finish_lock = threading.Lock()
        self._reload_lock = threading.RLock()  # 설정을 꽂고 세대를 올리는 구간(reload_config)
        # reload 가 설정을 꽂고 세대를 올리기 전의 틈 — 재사용의 「지금 지문」은 모른다고 답한다
        self._config_settling = False
        # golive 출시의 「살아 있는 사슬 확인 → 제출」을 한 줄로 세운다(409 `golive_running`,
        # M5s 결정 232). 둘이 동시에 확인을 지나 같은 build 를 두 번 거는 일을 막는다.
        self._golive_lock = threading.Lock()
        self.manifest_slots = threading.BoundedSemaphore(MANIFEST_CONCURRENCY)
        self.transfer_slots = threading.BoundedSemaphore(
            max(1, config.server.max_concurrent_artifact_transfers)
        )
        #: 워커가 manifest · blob 을 받는 동시 전송의 수(M11 §4.6). 읽지 않는 받는 쪽이 서버의 요청
        #: 자리(`max_concurrent_requests`)를 다 쓰지 못하게 별도로 센다. 자리가 없으면 기다리지 않고
        #: 503 + `Retry-After` 이고 워커는 짧게 다시 물은 뒤 `GET …/tree` 로 간다
        self.blob_slots = threading.BoundedSemaphore(WORKER_BLOB_SLOTS)
        self._worker_manifests: dict[int, Any] = {}
        self._worker_manifests_lock = threading.Lock()
        self.bus = EventBus()
        self.sampler: HostSampler | None = None
        self._snap: _DbSnapshot | None = None
        self._snap_lock = threading.Lock()
        self._dirty = True
        # 중앙값은 **잡이 끝났을 때만** 다시 잰다. 45일치 완료 잡을 매 요청 읽으면
        # `/api/status` 가 보존된 잡 수에 선형으로 끌려간다(1만 행 168 ms) — 그런데 45일치
        # 중앙값은 `::rcm::step::` 한 줄로 바뀌지 않는다(M5f 결정 49).
        self._medians: (
            tuple[dict[str, Median] | None, dict[str, dict[str, Median]], str | None, str | None]
            | None
        ) = None
        self._medians_dirty = True
        self._medians_loaded_at = 0.0
        self._host_medians: dict[str, dict[str, Median]] = {}
        # 단계 중앙값의 캐시는 **key 별 항목**이다(`_load_step_medians` 의 주석이 이유).
        self._step_medians: dict[str, dict[str, StepMedian]] = {}
        self._step_medians_at: dict[str, float] = {}  # key → 잰 시각(monotonic)
        self._step_medians_view: dict[str, dict[str, StepMedian]] = {}
        self._step_medians_view_keys: frozenset[str] = frozenset()
        self._sse_lock = threading.Lock()
        self._sse_connections = 0
        # 부하 게이트(M5f §4.5). 락은 **하나(전역)** 이고 게이트를 지나는 레인(≥ 2)만 잡는다 —
        # 재 보니 머신별로 쪼개면 burst 에서 22배 느리다. 전역 락이 BEGIN IMMEDIATE 를 줄
        # 세우는 유일한 장치라, 없애면 스레드들이 SQLite writer 락의 거친 백오프에 걸린다.
        self._admit_lock = threading.Lock()
        # 「어디로 보냈을지」의 계획(M7 §4.2) — 잠금 순서는 `_admit_lock`, `_plan_lock`,
        # `_snap_lock`.
        # 계획은 `_admit_lock` 밖에서 만든다. 캐시는 (스냅샷, 만든 단조 시각, 계획)이다
        self._plan_lock = threading.Lock()
        self._routing_warned: set[str] = set()
        # 양보 계획(M7 §4.4) — 잡마다 첫 양보 시각은 메모리에만 있고(서버가 다시 뜨면 비다), 계획
        # 캐시는 (스냅샷, 만든 단조 시각, 큐 행들, 계획)이다
        self._yields = routing.YieldClock()
        self._plan_cache: (
            tuple[_DbSnapshot, float, list[QueueRow], dict[int, routing.PlanEntry]] | None
        ) = None
        self._routing_review_at: float | None = None
        # 머신 = 워커 등록 단위. 로컬은 None, 원격은 워커 이름. 한 머신에서 serve 와 worker 를
        # 같이 돌리면 게이트 없는 레인이 둘이 된다 — 자동 병합은 안 한다(결정 46).
        self._last_admit: dict[str | None, datetime] = {}
        # 상태 경로가 **다시 판정하지 않게** claim 경로의 결과를 남긴다. 두 번 부르면 화면과
        # 실제가 어긋나고, Worker._set 이 상태가 바뀔 때마다 _since 를 되감아 not_scheduled
        # 알람이 죽는다(§4.5).
        self._hold: dict[tuple[str | None, int], tuple[admission.Hold | None, datetime]] = {}
        # 클라이언트 wheel(I8-1 · 결정 81) — 기동 때 한 번 조립해 메모리에 든다. (바이트, sha256)
        # 또는 실패 코드. 실패도 한 번만 — 요청마다 다시 시도해서 다른 답을 주지 않는다.
        self._wheel: tuple[bytes, str] | None = None
        self._wheel_error: str | None = None
        self._wheel_done = False
        self._wheel_lock = threading.Lock()
        # 클라이언트 버전 한 줄(M5q 결정 168) — 프로세스가 처음 본 (토큰 이름, 버전) 쌍만 쓴다
        self._client_pairs: set[tuple[str, str]] = set()
        self._client_pairs_full = False
        self._client_pairs_lock = threading.Lock()
        # 릴리스 드라이버(계약 v2) — 실행 대장은 DB, 프로세스는 이 객체가 안다.
        self.driver = DriverRunner(store, now_fn=now_fn, log=self.log)
        self.driver.on_exit = self._driver_exited
        # 회차를 띄우고 버전에 붙이는 일과 회차의 종료 훅은 이 잠금 안에서만 돈다. 띄운 직후에 끝난
        # 회차의 훅이 붙이기보다 먼저 돌면 버전을 못 찾고, 뒤이은 붙이기가 행을 영영 `running` 으로
        # 남긴다. 자동 빌드 번호는 종료 훅 안에서 다음 회차를 띄우므로 재진입 잠금이다.
        self._round_link_lock = threading.RLock()
        self._checkout_locks: dict[str, threading.Lock] = {}
        self._checkout_guard = threading.Lock()
        # 문안 미리보기의 짧은 기억(§14-1) — 미러가 움직이면 그 저장소의 것은 버린다.
        self._listing_cache: dict[_ListingKey, _ListingEntry] = {}
        self._listing_cache_guard = threading.Lock()
        # 대장 `--status` 의 짧은 기억(§17-4) — 키에 회차와 그 상태가 들어 있다.
        self._driver_status_cache: dict[_DriverStatusKey, _DriverStatusEntry] = {}
        self._driver_status_guard = threading.Lock()
        # 잡이 보게 될 환경을 **서버의 `os.environ` 으로** 잰 것(core/jobenv.py). 기동 때 한 번
        # 재고 health 가 그대로 싣는다 — `shutil.which` 를 요청마다 돌리지는 않는다.
        self.preset_env: dict[str, dict[str, Any]] = {}
        self._remote_init()
        self._sync_irreversible()
        self._capabilities_init()
        self._trials_init()
        self._shelf_init()  # 보관함(M5p) — 전용 전송 슬롯 · zip hold · manifest 캐시
        self._handover_init()  # 메인 교체(M9) — 잠금 · 시험 이음매
        self._coordinators_init()  # 같은 망의 다른 메인(M9 PR6) — 찾기 · 합치기

    # ── 수명 ────────────────────────────────────────────────────────────────

    def _seed_repo_share(self) -> None:
        """새로 설치한 서버의 첫 저장소 스위치를 한 번 켠다(M7-11 (나)). 못 해도 서버는 뜬다 —
        스위치는 꺼진 채로 둘 뿐이다."""
        try:
            turned = self.store.seed_repo_share([r.name for r in self.config.repos], self.now_fn())
        except Exception as e:  # noqa: BLE001 — 씨앗이 기동 · 재읽기를 막지 않는다
            self.log(f"repo share seed failed: {e}")
            return
        if turned:
            self.log(f"repo share on for {turned!r} (new install)")

    def start(self, *, progress: Startup | None = None) -> None:
        # 진행 표시는 선택이다 — 테스트와 안에서 서버를 띄우는 곳은 안 넘긴다(그러면 조용하다)
        step = progress.step if progress is not None else noop_step
        self._build_client_wheel()  # 「도는 것을 준다」 — 기동 시점의 파일로 고정한다
        if self._wheel is not None:
            size = _mb(len(self._wheel[0]))
            step("client wheel", f"{wheel_filename(self.version)} · {size}")
        else:
            step("client wheel", "unavailable")
        # 메인 교체(M9 §4.6) — 봉인 ②~④ 사이에 꺼졌으면 취소하고, `live: true` 가 디스크에 있으면
        # live 의 ② 부터 끝낸다(S-3 · S-4). 둘 다 레인 · 응답기가 뜨기 전이다
        self._seed_repo_share()
        self.handover_recover()
        if self.handover_startup.finish_live:
            self.handover_go_live(via="resume")
        lost, cancelled = self.store.recover_on_start(self.now_fn())
        # 원격 잡 로그의 커밋된 길이와 파일을 맞춘다(M5t-b §4.5 · 결정 338) — 레인 · 워커 전
        self.check_logs_on_start()
        expired, promoted = self.store.schedule_recovered
        if lost or cancelled:
            self.log(f"recovered on start: lost={lost} cancelled_uploads={cancelled}")
            for job_id in [*lost, *cancelled]:
                self._publish_job(None, job_id)
            # 로컬 레인 표식 잡의 `server_restarted` 홀드(F76)도 알린다. 알림 스레드는 아직 없지만
            # 사건은 서버 로그 한 줄을 남기고, 기동 스캔이 `hold:` 행이 없는 열린 홀드를 보낸다
            for job_id in lost:
                if self.store.has_open_hold(job_id):
                    self._hold_created(job_id)
        # 예약(M5s) — 꺼진 동안 마감을 넘긴 것은 이미 닫혔고 시각이 된 것은 이미 올랐다. 레인이
        # 뜨기 전이다. 알림 스레드는 아직 없지만 종료 잡은 `Notifier` 가 기동 때 DB 로 다시 줍는다
        self._after_schedule(expired, promoted)
        step(
            "recovery",
            f"lost {len(lost)} · cancelled uploads {len(cancelled)}"
            + (
                f" · expired {len(expired)} · promoted {len(promoted)}"
                if expired or promoted
                else ""
            )
            if (lost or cancelled or expired or promoted)
            else "nothing to recover",
        )
        self.recover_versions_on_start()
        # 보관함(M5p §5.3) — 레인 · 청소기 · copier 보다 **먼저**. 표식이 없는데 보관된 항목이
        # 있으면 다른 디스크가 안 붙은 것이다: 보관함을 `unavailable` 로 두고 아무것도 안 고친다.
        # M5e 의 `reconcile_bundles_on_start` 는 여기서 부르지 않는다(§15.5 — 재시작을 넘긴
        # 원격 잡의 uploading 묶음이 failed 가 된다. 따로 설계한다).
        self.store.shelf_enabled = self.config.shelf_enabled
        self.shelf_startup = reconcile_shelf_on_start(
            self.store, self.config, now=self.now_fn(), log=self.log
        )
        # 레인이 뜨기 **전에** 로컬 머신을 잰다 — 첫 claim 이 「보고 없음」으로 any-capable 잡을
        # 놓치지 않게(M5n §4.2)
        self.measure_capabilities()
        step("machine", self._local_capability_summary())
        self.workers = start_workers(
            self.store,
            self.config,
            wake=self.wake,
            stop=self.stop,
            on_change=self._on_job_change,
            on_marker=self._on_marker,
            now_fn=self.now_fn,
            admit=self._admit_local,
            claimant=self.local_claimant,
            # 로컬 레인이 확인 없이 닫은 표식 잡의 홀드도 알린다(§4.12 확인 표 4행)
            on_hold=self._hold_created,
        )
        step("lanes", f"{self.config.server.lanes}")
        self.start_capabilities()
        self._janitor = threading.Thread(target=self._janitor_loop, name="rcm-janitor", daemon=True)
        self._janitor.start()
        self.retention = Janitor(
            self.store,
            self.config,
            now_fn=self.now_fn,
            on_error=self.record_error,
            log=self.log,
            stop=self.stop,
            versions=self,  # 만료된 버전 드래프트를 라우트와 같은 «버리기» 경로로 (워크플랜 §2.3)
            shelf_hold=self.shelf_hold,  # zip 으로 내려보내는 항목은 그 회차에 안 지운다(M5p)
            on_shelf_change=self._on_shelf_change,
            on_sweep=self.wake_copier,  # 청소 회차마다 놓친 보관 요청을 줍는다(§4.2)
        )
        self.retention.start()
        self.copier = ShelfCopier(
            self.store,
            self.config,
            now_fn=self.now_fn,
            log=self.log,
            on_change=self._on_shelf_change,
            on_purged=self._shelf_purged,
        )
        self.copier.start()
        step("janitor", f"sweep every {self.config.server.retention_sweep_interval_seconds:g}s")
        self.notifier = Notifier(
            self.store,
            self.config,
            self.bus,
            now_fn=self.now_fn,
            log=self.log,
            base_url=self.base_url(),
            stop=self.stop,
            local_machine=self.local_machine,  # M5t-a — 훅의 RCM_MACHINE
        )
        self.notifier.start()
        hooks = [n.name for n in self.config.notify]
        step("notify", f"{len(hooks)} · {', '.join(hooks)}" if hooks else "no hooks")
        host = socket.gethostname().split(".")[0] or "host"
        self.sampler = HostSampler(
            self.config.host,
            name=host,
            publish=self.publish,
            stop=self.stop,
            now_fn=self.now_fn,
            # 푼 경로(프로퍼티)다 — 원시 문자열 "~/…" 는 disk_usage 가 못 읽는다(M5i B5)
            disk_path=str(self.config.data_dir),
        )
        self.sampler.start()
        step("host sampler", f"every {self.config.host.interval_seconds:g}s")
        self.measure_preset_env()
        step("preset env", self.preset_env_summary())
        s = self.config.server
        if s.lanes >= 2 and s.admission == "load":
            # 안 그러면 첫 증상이 「두 번째 레인이 갑자기 멈췄다」다
            self.log(
                f"admission: load (cpu <= {s.cpu_max_percent:g}%, lanes 2+; lane 1 always claims)"
            )
        warning = retention_warning(s)
        if warning:
            self.log(warning)
        for warning in admission_warnings(s, self.config.host):
            self.log(warning)
        for warning in supersede_warnings(self.config):
            self.log(warning)
        for warning in reuse_warnings(self.config):  # `reuse = true` 가 아무 일도 못 하는 프리셋
            self.log(warning)
        for warning in tool_warnings(self.config):  # 아무 데도 안 나올 `[[tools]]` 안내(TD9)
            self.log(warning)
        self.responder = None
        if self.handover_pending():
            # 대기 B 는 광고하지 않는다(M9 §4.6 · F65) — live 가 되면 `handover_go_live` 가 켠다
            step("discovery", "off (pending handover)")
            self.start_handover_watch()
        elif advertise_enabled(self.config.server):
            name = self.config.server.advertise_name or host
            self.responder = self._make_responder(name, host)
            self.responder.start()
            step("discovery", instance_name(name))
            warning = advertise_warning(self.config.server)
            if warning:
                self.log(warning)
        else:
            step("discovery", "off")
        if advertise_enabled(self.config.server):
            # 광고하는 서버는 60초마다 같은 망의 다른 메인을 찾는다(M9 §4.8 1) —
            # 대기 B · 교체 중은 건너뛴다
            self.start_coordinators_watch()

    def _make_responder(self, name: str, host: str) -> Responder:
        """서버 광고 응답기(M5c). 띄우지는 않는다 — 시험이 소켓 없이 `handle` 을 부르려고.
        `on_query` 는 `_rcm._tcp` 를 PTR · ANY 로 물은 주소를 조회자 기록에 넘긴다(M5w 결정 394).
        답 바이트는 훅과 상관없이 그대로다."""
        return Responder(
            instance_name(name),
            f"{host}.local.",
            self.config.server.port,
            txt_fn=lambda: {
                "v": self.version,
                "name": name,
                "lanes": str(self.config.server.lanes),
            },
            log=self.log,
            on_query=self.record_viewer,
        )

    def shutdown(self) -> None:
        self.stop.set()
        if getattr(self, "responder", None) is not None:
            self.responder.stop()
        self.wake.set()
        self.bus.shutdown()
        for w in self.workers:
            w.shutdown()
        for w in self.workers:
            w.join(timeout=self.config.server.grace_seconds + 10)
        if self.retention is not None:
            self.retention.stop()
        if self.copier is not None:
            self.copier.stop()
        if self.notifier is not None:
            self.notifier.stop()

    @property
    def notify_failures(self) -> int:
        return self.notifier.failures if self.notifier is not None else 0

    def _janitor_loop(self) -> None:
        while not self.stop.wait(JANITOR_SECONDS):
            try:
                gone = self.store.abandon_stale_uploads(
                    self.now_fn(), self.config.server.upload_abandon_seconds
                )
                if gone:
                    self.log(f"abandoned uploads: {gone}")
                    for job_id in gone:
                        self._publish_job(None, job_id)
            except Exception as e:  # noqa: BLE001
                self.record_error(f"janitor: {type(e).__name__}: {_safe(str(e))}")
            try:
                self.mark_lost_workers(self.now_fn())
            except Exception as e:  # noqa: BLE001
                self.record_error(f"worker janitor: {type(e).__name__}: {_safe(str(e))}")
            try:
                # 유예 판정 다음이다 — 방금 닫힌 작업의 기기가 같은 차례에 지워진다(M5z §4.6)
                self.tick_device_removals()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"device removals: {type(e).__name__}: {_safe(str(e))}")
            try:
                self.tick_schedule()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"schedule: {type(e).__name__}: {_safe(str(e))}")
            try:
                # 교체의 제안 · 리스 만료 · 드레인 → 봉인 · 살아난 B 를 봄(M9 §4.3 · §4.6)
                self.tick_handover()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"handover: {type(e).__name__}: {_safe(str(e))}")
            try:
                # 합치기 — 남은 잡이 끝났으면 노크하고, 승인된 것을 마친다(M9 PR6 §4.8 3)
                self.tick_merge()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"merge: {type(e).__name__}: {_safe(str(e))}")
            try:
                # 진짜 잡이 오면 시운전이 비킨다(M7 PR3) — 5초마다 본다. 셈은 30초 고리의 일이다
                self.tick_trials()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"trials: {type(e).__name__}: {_safe(str(e))}")
            try:
                # 짝지은 토큰이 사라진 기기의 SSH 키 · 설정을 지운다(M10 §4.10) — M5z 블록 뒤다
                self.tick_device_ssh()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"device ssh: {type(e).__name__}: {_safe(str(e))}")
            try:
                # 서버 밖(`rcm token`)이나 판 올림이 닫은 잡을 알린다(M19 결정 806)
                self._drain_closed_by_cli()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"closed jobs: {type(e).__name__}: {_safe(str(e))}")

    def _drain_closed_by_cli(self) -> list[int]:
        """우편함(`closed_by_cli:<잡>`)을 비운다(M19 결정 806) — 잡마다 `_publish_job` 을 불러
        SSE `job_finished` 와 `[[notify]]` 를 낸 뒤 그 행을 지운다. 알린 번호들을 돌려준다.

        잡마다 알리고 그 잡의 행만 지운다. 한 잡의 알림이 예외를 내면 그 잡의 행은 남겨 다음 바퀴가
        다시 해 보고(한 번 이상, 빠지지는 않는다) 다른 잡은 막히지 않는다. 알린 잡의 행은 바로
        지우므로 다음 바퀴가 다시 알리지 않는다. 지우기 전에 죽으면 그 잡 하나만 다시 알린다.

        잡은 여기서 먼저 읽어 `_publish_job` 에 넘긴다 — `_publish_job` 은 읽기 실패를 스스로
        삼키므로, 못 읽은 잡을 알린 것으로 치고 행을 지우지 않게 한다(P3 2라운드). 잡 행이 없는
        번호는 알릴 것이 없으니 행만 지우고 알린 번호에 넣지 않는다."""
        announced: list[int] = []
        for job_id in self.store.closed_by_cli_pending():
            try:
                job = self.store.get_job(job_id)
                if job is None:
                    self.store.clear_closed_by_cli([job_id])
                    continue
                self._publish_job(job, job_id)
            except Exception as e:  # noqa: BLE001
                self.record_error(
                    f"closed jobs: #{job_id}: {type(e).__name__}", detail=_safe(str(e))
                )
                continue
            self.store.clear_closed_by_cli([job_id])
            announced.append(job_id)
        return announced

    def tick_schedule(self, now: datetime | None = None) -> tuple[list[int], list[int]]:
        """예약의 주기 판정(M5s §4.1 · §4.7) — 5초 루프가 부른다. `(expired, promoted)`.

        먼저 시작 마감이 지난 예약 · 대기 잡을 `expired` 로 닫고, 그다음 시각이 된 예약을 `queued`
        로 올린다. 둘 다 조건부 UPDATE 라 두 번 불러도 한 번만 일어난다. 올린 잡은 큐에 「들어온
        순간」이므로 supersede 를 부르고(결정 111) 레인을 깨운다.
        """
        now = now or self.now_fn()
        expired = self.store.expire_overdue(now)
        promoted = self.store.promote_due(now)
        self._after_schedule(expired, promoted)
        return expired, promoted

    def _after_schedule(self, expired: list[int], promoted: list[int]) -> None:
        if expired:
            self.log("expired (start deadline passed): " + ", ".join(f"#{i}" for i in expired))
        for job_id in expired:
            self._publish_job(None, job_id)
        for job_id in promoted:
            self._supersede_after_queue(job_id)
            self._publish_job(None, job_id)
        if promoted:
            self.wake.set()

    def log(self, msg: str) -> None:
        log_line(msg)

    def record_error(self, msg: str, *, detail: str | None = None) -> None:
        """`msg` 는 공개되는 `server.last_error`(짧게), `detail` 은 서버 로그에만(자세히).

        `/api/status` 는 `read_auth = none` 이 기본이라 `last_error` 를 인증 없이 읽는다. 예외
        문구에는 경로나 남의 입력이 실릴 수 있어 공개면은 안 넓힌다. 로그는 서버를 가진 사람만
        보므로 거기엔 원문을 남긴다 — 2026-09-08 사고 때 로그에 `OperationalError` 만 314줄이
        남아 「database is locked」인지 「unable to open database file」인지 못 갈랐다.
        `detail` 은 부르는 쪽이 `_safe()` 로 씻어서 준다.
        """
        with self._lock:
            self._last_error = msg[:200]
        self.log(f"error: {msg}" + (f": {detail}" if detail else ""))

    @property
    def last_error(self) -> str | None:
        with self._lock:
            err = self._last_error
        for w in self.workers:
            info = w.info()
            if info.state == "down" and info.error:
                return f"lane {info.lane} down: {info.error}"
        return err

    # ── 부하 게이트 (M5f) ───────────────────────────────────────────────────

    def admission_config(self, *, remote: bool) -> admission.AdmissionConfig:
        """서버 설정 → 순수 계층의 설정. `core/queue.QueueConfig` 와 같은 방식이다.

        원격 표본은 서버가 받은 시각으로 다시 찍히므로 나이가 곧 마지막 heartbeat 이후 시간이다.
        그래서 낡음 상한에 heartbeat 주기도 함께 본다.
        """
        s = self.config.server
        stale = admission.STALE_MULTIPLIER * self.config.host.interval_seconds
        if remote:
            stale = max(stale, admission.STALE_MULTIPLIER * s.worker_heartbeat_seconds)
        return admission.AdmissionConfig(
            policy=s.admission,
            cpu_max_percent=s.cpu_max_percent,
            samples=s.admission_samples,
            cooldown_seconds=float(s.admission_cooldown_seconds),
            stale_seconds=float(stale),
        )

    def _machine_sample(self, worker: str | None) -> HostSample | None:
        """그 머신의 마지막 표본. 로컬은 프로세스 안 샘플러, 원격은 heartbeat 로 받은 것."""
        if worker is None:
            hosts, _error = self._hosts()
            return hosts[0] if hosts else None
        with self._remote_lock:
            return self._worker_samples.get(worker)

    def _decide_admission(self, lane: int, worker: str | None, now: datetime):
        hold = admission.decide(
            lane=lane,
            sample=self._machine_sample(worker),
            now=now,
            last_admit_at=self._last_admit.get(worker),
            cfg=self.admission_config(remote=worker is not None),
        )
        previous = self._hold.get((worker, lane))
        # held_since 는 **막히기 시작한 시각**이다 — 같은 이유로 계속 막혀 있으면 유지한다
        if hold is not None and previous and previous[0] is not None:
            self._hold[(worker, lane)] = (hold, previous[1])
        else:
            self._hold[(worker, lane)] = (hold, now)
        return hold

    def hold_of(self, lane: int, worker: str | None, now: datetime):
        """상태 경로용 — **다시 판정하지 않고** claim 경로가 남긴 것을 읽는다.

        기록이 claim 주기보다 오래됐으면 fail-closed 로 본다(그 레인이 안 도는 것이다).
        """
        entry = self._hold.get((worker, lane))
        if entry is None:
            return None, None
        hold, since = entry
        return hold, (since if hold is not None else None)

    def admit(self, lane: int, worker: str | None, now: datetime, claim):
        """게이트를 지나 claim 한다. 레인 1 은 락을 안 기다리고, 판정도 안 지난다.

        claim 이 `any-capable` 잡을 집었으면 그 뒤에 어디로 보냈을지의 판단을 한 줄 적는다(M7 §4.2).
        적기만 한다 — 누가 집는지는 바뀌지 않는다. 계획은 claim **뒤**에, 집은 잡이 있을 때만
        만든다:
        물음마다(로컬 레인은 0.5초마다) 큐를 계산하지 않는다(검증 2).
        """
        job, hold = self._admit_claim(lane, worker, now, claim)
        if job is not None:
            self.record_routing(job, worker, now)
        return job, hold

    def _admit_claim(self, lane: int, worker: str | None, now: datetime, claim):
        """게이트 + claim. 레인 1 은 락을 안 기다리고, 판정도 안 지난다.

        게이트를 지나는 레인은 `판정 → claim → 쿨다운 기록` 을 **락 안에서** 한다. 안 그러면
        레인 넷이 같은 순간에 깨어 전부 통과한다(실측: 락 없이 20회 중 20회).
        """
        if lane <= 1 or self.config.server.admission != "load":
            job = claim()
            if job is not None:
                self._last_admit[worker] = now  # 레인 1 도 **기록은 한다**(결정 41)
            return job, None
        with self._admit_lock:
            hold = self._decide_admission(lane, worker, now)
            if hold is not None:
                return None, hold
            job = claim()
            if job is not None:  # 큐가 비어 헛돈 것은 쿨다운을 쓰지 않는다
                self._last_admit[worker] = now
            return job, None

    def _admit_local(self, lane: int, now: datetime, claim):
        """로컬 레인 스레드가 부르는 게이트. 머신 키는 None(서버 자신)이다."""
        return self.admit(lane, None, now, claim)

    # ── 어디로 보냈을지의 기록(M7 §4.2 · §4.5) ──────────────────────────────

    def _routing_failed(self, what: str, e: BaseException) -> None:
        """계획 · 상태 문서의 판단이 실패했다 — 문서와 claim 은 그대로 나가고 로그에 한 번 남긴다.
        같은 종류의 실패는 반복해서 적지 않는다(상태는 1초마다 읽힌다)."""
        key = f"{what}:{type(e).__name__}"
        if key in self._routing_warned:
            return
        self._routing_warned.add(key)
        self.log(f"routing {what} failed: {type(e).__name__}: {_safe(str(e))}")

    def routing_cpu(self, now: datetime) -> dict[str, admission.CpuState]:
        """컴퓨터마다 CPU 상태(M7 결정 534) — 그 컴퓨터 워커들의 `cpu_state` 가운데 가장 나쁜 것.
        낡은 표본의 기준은 부하 게이트의 것 그대로다(로컬은 `3 × interval`, 원격은 heartbeat 도
        본다)."""
        by_host: dict[str, list[admission.CpuState]] = {}
        seen: set[str | None] = set()
        for w in self.all_worker_infos(now):
            if w.worker in seen:
                continue  # 한 워커의 레인 여럿은 같은 표본이다
            seen.add(w.worker)
            by_host.setdefault(lane_computer(w.host_key, w.worker), []).append(
                admission.cpu_state(
                    sample=self._machine_sample(w.worker),
                    now=now,
                    cfg=self.admission_config(remote=w.worker is not None),
                )
            )
        return {host: routing.computer_cpu(states) for host, states in by_host.items()}

    def routing_lanes(self, now: datetime) -> dict[tuple[str | None, int], routing.LaneFacts]:
        """원격 레인마다 「물은 시각」(PR1)을 지금으로부터 몇 초 전인가로 바꾼다. 로컬 레인은 서버
        안의 스레드라 없다. 한 번도 안 물었으면 None 이다(서버가 다시 뜬 직후도 그렇다)."""
        mono = self.mono_fn()
        # 「방금 비었다」는 마지막 잡이 끝난 시각으로 본다. 노는 원격 레인의 `since` 는 등록
        # 시각이다
        finished = self.store.recent_worker_finishes(
            now - timedelta(seconds=routing.ASK_FRESH_SECONDS)
        )
        removing = self.store.removing_workers()
        out: dict[tuple[str | None, int], routing.LaneFacts] = {}
        for w in self.all_worker_infos(now):
            if w.worker is None:
                continue
            asked = self.lane_asked_at(w.worker, w.lane)
            done = finished.get(w.worker) if w.state == WORKER_IDLE else None
            out[(w.worker, w.lane)] = routing.LaneFacts(
                asked_age=None if asked is None else max(0.0, mono - asked),
                idle_age=None if done is None else max(0.0, (now - done).total_seconds()),
                removing=w.worker in removing,
            )
        return out

    def plan_from_rows(
        self, rows: Sequence[QueueRow], now: datetime
    ) -> dict[int, routing.PlanEntry]:
        """큐 행들의 계획. 기다리는 `any-capable` 잡이 없으면 CPU · 레인을 재지 않는다."""
        if not any(r.job.is_waiting and r.job.placement == PLACEMENT_CAPABLE for r in rows):
            return {}
        return routing.make_plan(
            rows,
            presets={p.name: p for p in self.config.presets},
            now=now,
            cpu=self.routing_cpu(now),
            lanes=self.routing_lanes(now),
            yield_seconds_of=self.yield_seconds_of,
            first_yield=self._yields.first_yield_fn(now, self.mono_fn()),
        )

    def yield_seconds_of(self, preset: str) -> float:
        """그 프리셋의 `yield_seconds`(안 적으면 300). 설정에 없는 프리셋도 300이다."""
        found = next((p for p in self.config.presets if p.name == preset), None)
        if found is None or found.yield_seconds is None:
            return routing.YIELD_SECONDS
        return float(found.yield_seconds)

    # ── 먼저 끝날 곳으로 보내기(M7 §4.4) ─────────────────────────────────────

    def routing_modes(self) -> dict[str, routing.ModeState]:
        """서버가 정한 모드(`server_state` 의 `routing_mode:<프리셋>`). 읽지 못하는 열쇠는 없는 것
        이고 DB 를 못 읽어도 빈 표다 — 모르면 `first-free`, 오늘 방식이다."""
        try:
            texts = self.store.routing_mode_texts()
        except Exception as e:  # noqa: BLE001
            self._routing_failed("mode key", e)
            return {}
        out: dict[str, routing.ModeState] = {}
        for name, text in texts.items():
            state = routing.mode_state_from_text(text)
            if state is not None:
                out[name] = state
        return out

    def mode_of(self, preset: Any, modes: dict[str, routing.ModeState] | None = None) -> str:
        """그 프리셋의 지금 모드 — `fastest` 또는 `first-free`. `any-capable` 이 아니거나
        `local_only`
        이거나 `yield_seconds = 0` 이면 늘 `first-free` 다(사람이 적은 값이 서버가 정한 값을
        이긴다)."""
        if preset is None or preset.placement != PLACEMENT_CAPABLE or preset.local_only:
            return routing.MODE_FIRST_FREE
        if preset.yield_seconds is not None and preset.yield_seconds <= 0:
            return routing.MODE_FIRST_FREE
        choice = preset.machine_choice or routing.MACHINE_AUTO
        if choice == routing.MODE_FASTEST or choice == routing.MODE_FIRST_FREE:
            return choice
        state = (modes if modes is not None else self.routing_modes()).get(preset.name)
        return state.mode if state is not None else routing.MODE_FIRST_FREE

    def choosy_presets(self, now: datetime | None = None) -> tuple[str, ...]:
        """지금 모드가 `fastest` 인 프리셋 이름들 — 사람이 `fastest` 를 적은 것과 `auto` 가운데
        서버가 켠 것. 열쇠는 `auto` 프리셋이 있을 때만 읽는다."""
        presets = [p for p in self.config.presets if p.placement == PLACEMENT_CAPABLE]
        if not presets:
            return ()
        needs_keys = any(p.machine_choice in (None, routing.MACHINE_AUTO) for p in presets)
        modes = self.routing_modes() if needs_keys else {}
        return tuple(p.name for p in presets if self.mode_of(p, modes) == routing.MODE_FASTEST)

    def _yield_plan(
        self, now: datetime
    ) -> tuple[list[QueueRow], dict[int, routing.PlanEntry]] | None:
        """문이 읽는 계획 — 큐 계산 결과(`_queue_rows`)를 `choose` 에 넣은 것을 0.2초 동안 나눠
        쓴다.
        잠금 순서는 `_admit_lock`, `_plan_lock`, `_snap_lock` 이다. 잠금을 못 얻으면 None 이다."""
        if not self._plan_lock.acquire(timeout=ROUTING_GATE_LOCK_SECONDS):
            return None
        try:
            snap = self._snapshot(lock_timeout=ROUTING_GATE_LOCK_SECONDS)
            mono = self.mono_fn()
            cached = self._plan_cache
            if (
                cached is not None
                and cached[0] is snap
                and 0 <= mono - cached[1] < ROUTING_PLAN_SECONDS
            ):
                return cached[2], cached[3]
            rows = self._queue_rows(now, snap)
            plan = self.plan_from_rows(rows, now)
            self._yields.prune(r.job.id for r in rows if r.job.is_waiting)
            self._plan_cache = (snap, mono, rows, plan)
            return rows, plan
        except TimeoutError:
            return None
        finally:
            self._plan_lock.release()

    def routing_gate(
        self, worker: str | None, now: datetime, *, observe: bool = True
    ) -> tuple[tuple[str, ...], tuple[int, ...]]:
        """`Claimant` 에 담을 `(choosy, open_ids)` — 이 레인이 지금 집어도 되는 `fastest` 잡 번호.

        **어떤 예외도 밖으로 내보내지 않는다**(결정 538): 계산이 실패하면 `choosy` 를 비우고 제한
        없이 claim 한다. 예외가 이 함수 밖으로 나가면 로컬 레인이 영영 `down` 이 된다(F4). 계획을 못
        얻으면(잠금) 이번에는 `fastest` 잡을 아무도 안 집는다."""
        try:
            choosy = self.choosy_presets(now)
            if not choosy:
                return (), ()
            who = None if worker in (None, LOCAL_WORKER) else worker
            host = lane_computer(self.host_of(worker or LOCAL_WORKER), who)
            found = self._yield_plan(now)
            if found is None:
                # 계획을 못 얻었다(잠금 시한) — 예외와 같은 길이다: 제한 없이 집는다. 아니면 첫 양보
                # 시각이 적히지 않아 `yield_seconds` 가 상한이 못 된다(검토 2라운드 LOW 4)
                self._routing_error("gate", TimeoutError("plan lock"))
                return (), ()
            rows, plan = found
            gate = routing.claim_gate(
                rows,
                plan,
                choosy=frozenset(choosy),
                host=host,
                clock=self._yields,
                mono=self.mono_fn(),
                observe=observe,
            )
            return choosy, gate.open_ids
        except Exception as e:  # noqa: BLE001 — 위 docstring
            self._routing_error("gate", e)
            return (), ()

    def _routing_error(self, what: str, e: BaseException) -> None:
        """같은 종류의 실패를 한 번만 마지막 오류(`/api/health`)로 알리고 로그에 자세히 남긴다."""
        key = f"error:{what}:{type(e).__name__}"
        if key in self._routing_warned:
            return
        self._routing_warned.add(key)
        self.record_error(f"routing {what}: {type(e).__name__}", detail=_safe(str(e)))

    def review_routing_modes(self, now: datetime) -> None:
        """`auto` 프리셋의 모드를 기록의 숫자로 검토한다(§4.4 「검토」) — 켜거나 끄면 열쇠에 한 번
        적는다. `machine_choice` 를 적은 프리셋은 검토하지 않는다(사람이 고른 것이 이긴다). 예외는
        밖으로
        나가지 않고 모드를 바꾸지 않는다."""
        try:
            modes = self.routing_modes()
            for preset in self.config.presets:
                if preset.placement != PLACEMENT_CAPABLE or preset.local_only:
                    continue
                if preset.machine_choice not in (None, routing.MACHINE_AUTO):
                    continue
                if preset.yield_seconds is not None and preset.yield_seconds <= 0:
                    continue  # 기다리지 않는 프리셋은 늘 `first-free` 다
                state = modes.get(preset.name)
                since = routing.review_since(state, now)
                rows = [x for x in self.store.routing_rows(since) if x.preset == preset.name]
                changed = routing.review_rows(preset.name, state, rows, now=now)
                if changed is None:
                    continue
                self.store.set_routing_mode(preset.name, changed.as_text())
                self._routing_log_change(preset.name, changed)
        except Exception as e:  # noqa: BLE001 — 검토가 서버를 멈추면 안 된다
            self._routing_error("review", e)

    def _routing_log_change(self, preset: str, state: routing.ModeState) -> None:
        nums = state.numbers or {}
        self.log(
            f"routing: preset {preset} -> {state.mode} ({state.reason}) "
            f"decided={nums.get('decided')} moved={nums.get('moved')} net={nums.get('net')}"
        )

    def review_routing_if_due(self) -> None:
        """30초 고리가 부른다 — `ROUTING_REVIEW_SECONDS` 가 지났을 때만 검토한다."""
        mono = self.mono_fn()
        last = self._routing_review_at
        if last is not None and mono - last < routing.ROUTING_REVIEW_SECONDS:
            return
        self._routing_review_at = mono
        self.review_routing_modes(self.now_fn())

    def _with_machine_wait(self, rows: list[QueueRow]) -> list[QueueRow]:
        """양보 중인 잡의 이유를 `waiting_for_machine` 으로 바꾼다 — 안 그러면 노는 레인이 10초 동안
        집지 않은 잡이 `not_scheduled`(경보)로 보인다. 스스로 풀리는 이유라 「확인이 필요한 작업」에
        들지 않는다. 양보한 잡이 하나도 없으면 아무것도 안 한다."""
        if not self._yields.active():
            return rows
        mono = self.mono_fn()
        out = []
        for row in rows:
            if row.reason in (
                REASON_WAITING_FOR_LANE,
                REASON_NOT_SCHEDULED,
            ) and self._yields.yielding(row.job.id, mono, self.yield_seconds_of(row.job.preset)):
                row = replace(row, reason=REASON_WAITING_FOR_MACHINE)
            out.append(row)
        return out

    def routing_plan(self, job: Job, now: datetime) -> dict[int, routing.PlanEntry]:
        """방금 집힌 `any-capable` 잡의 계획 — 집기 **전**의 큐를 다시 세워 규칙에 넣은 것이다.

        지금의 스냅샷에서 그 잡을 대기로 되돌리고(상태 · 레인 · 워커를 지운다) `_queue_rows` 그대로
        계산한다. 다른 잡이 집은 상태는 스냅샷이 이미 담고 있다. **어떤 예외도 밖으로 내보내지
        않는다**:
        계획을 못 만들면 로그에 한 번 남기고 빈 계획이고, 그러면 그 잡은 `not_planned` 로 적히며
        claim 은
        이미 끝났다. 풀 잡 · 지정 잡에는 아무것도 읽지 않는다. 잠금은 `ROUTING_LOCK_SECONDS` 안에
        얻어야 하고 못 얻으면 계획 없이 간다 — 계산이 다음 claim 을 붙잡지 않는다."""
        if job.placement != PLACEMENT_CAPABLE or job.target_worker:
            return {}
        try:
            if not self._plan_lock.acquire(timeout=ROUTING_LOCK_SECONDS):
                return {}  # 다른 claim 이 계산 중이다 — 기다리지 않는다
            try:
                snap = self._snapshot(lock_timeout=ROUTING_LOCK_SECONDS)
                if snap.queue_error is not None:
                    # 큐를 못 읽으면 `snap.jobs` 가 비어 있다 — 소리 없이 비지 않게 한 번 남긴다
                    self._routing_failed("plan", RuntimeError(snap.queue_error))
                    return {}
                before = replace(
                    job, state=QUEUED, lane=None, worker_name=None, started_at=None, phase=None
                )
                jobs = self._jobs_ahead_of(before, [j for j in snap.jobs if j.id != job.id])
                jobs.append(before)
                rows = self._queue_rows(now, replace(snap, jobs=jobs))
                entry = self.plan_from_rows(rows, now).get(job.id)
                return {} if entry is None else {job.id: entry}
            finally:
                self._plan_lock.release()
        except TimeoutError:
            return {}  # 스냅샷을 다른 요청이 읽는 중이다 — 계획 없이 간다
        except Exception as e:  # noqa: BLE001 — 기록 때문에 claim 이 멈추면 안 된다
            self._routing_failed("plan", e)
            return {}

    def _jobs_ahead_of(self, job: Job, others: list[Job]) -> list[Job]:
        """그 잡의 계획에 필요한 잡만 — 도는 잡 전부와 그 잡보다 **앞선** 대기 잡.

        큐 계산은 대기 잡을 차례대로 레인에 놓으므로 뒤의 잡은 앞 잡의 자리에 영향이 없다. 단 같은
        그룹의 뒤 잡은 조건 9(같은 그룹의 다른 대기 잡)가 보므로 남긴다. 대기 잡 수백 개의 큐를 잡
        하나 때문에 다 계산하지 않는다."""
        presets = {p.name: p for p in self.config.presets}

        def group_of(j: Job) -> str | None:
            # 표식을 달기 전에 제출된 잡은 프리셋의 지금 그룹이다(`routing._group_of` 와 같다)
            preset = presets.get(j.preset)
            if j.concurrency_group:
                return j.concurrency_group
            return preset.concurrency_group if preset is not None and preset.irreversible else None

        key = (-job.priority, job.id)
        group = group_of(job)
        return [
            j
            for j in others
            if not j.is_waiting
            or (-j.priority, j.id) < key
            or (group is not None and group_of(j) == group)
        ]

    def record_routing(self, job: Job, worker: str | None, now: datetime) -> None:
        """집힌 `any-capable` 잡의 판단 한 줄(claim 이 커밋된 뒤, 응답 앞, 따로 된 트랜잭션). 풀
        잡 · 지정 잡에는 남기지 않는다. 쓰기가 실패하면 그 잡의 기록만 없고 로그에 한 번 남는다."""
        if job.placement != PLACEMENT_CAPABLE or job.target_worker:
            return
        try:
            host = lane_computer(self.host_of(worker or LOCAL_WORKER), worker)
            entry = self.routing_plan(job, now).get(job.id)
            if entry is not None and job.lane is not None:
                # 집은 레인으로 다시 판정한다(검증 1) — 계획의 그 컴퓨터 후보는 다른 레인일 수 있다
                entry = routing.taken_by(entry, host=host, worker=worker, lane=job.lane, now=now)
            mode = self.mode_of(
                next((p for p in self.config.presets if p.name == job.preset), None)
            )
            record = routing.routing_record(
                entry, now=now, took=routing.machine_name(worker), took_host=host, mode=mode
            )
            if mode == routing.MODE_FASTEST:
                first = self._yields.first_at(job.id)
                record = routing.applied_record(
                    record,
                    waited=None if first is None else self.mono_fn() - first,
                    target_host=self._yields.target_of(job.id),
                    took_host=host,
                    yield_seconds=self.yield_seconds_of(job.preset),
                )
            self.store.record_routing(job.id, record, now)
        except Exception as e:  # noqa: BLE001 — 위 docstring
            self.log(f"job {job.id}: routing not recorded: {type(e).__name__}")
        finally:
            self._yields.forget(job.id)  # 집힌 잡의 첫 양보 시각은 더 쓸 데가 없다

    def routing_doc(self, days: int) -> dict[str, Any]:
        """`GET /api/routing` 의 본문 — 프리셋 · 모드마다 득실 한 줄(M7 §4.2). 이름과 숫자뿐이다.

        PR4 가 줄마다 `since` · `reason`(서버가 지금 모드를 정한 때와 까닭, 열쇠가 없으면 null) ·
        `override`(사람이 `machine_choice` 를 적었으면 그 값) · `current`(이 줄이 지금 모드의
        줄인가)를
        더한다."""
        now = self.now_fn()
        since = now - timedelta(days=days)
        lines = routing.routing_stats(self.store.routing_rows(since), since=since)
        modes = self.routing_modes()
        presets = {p.name: p for p in self.config.presets}
        out = []
        for line in lines:
            preset = presets.get(line.preset)
            state = modes.get(line.preset)
            override = preset.machine_choice if preset is not None else None
            doc = line.as_json()
            doc["since"] = iso(state.since) if state is not None and state.since else None
            doc["reason"] = state.reason if state is not None else None
            doc["override"] = (
                override if override in (routing.MODE_FASTEST, routing.MODE_FIRST_FREE) else None
            )
            doc["current"] = line.mode == self.mode_of(preset, modes)
            out.append(doc)
        # M7 PR7: 저장소마다 스위치 한 줄 — 설정 순서. 누가 켰는지(`by`)는 내지 않는다
        shares = self.store.repo_share_map()
        # `auto` 는 그 저장소의 자동 프리셋 이름들 — 웹의 스위치 줄이 이 이름만 센다(손으로 적은
        # `any-capable` 은 스위치가 막지 않는다). `/api/status` 의 프리셋 키는 늘리지 않는다
        repos = [
            {
                "name": r.name,
                "share": bool(shares.get(r.name, False)),
                "auto": [p.name for p in self.config.presets if p.auto and p.repo == r.name],
            }
            for r in self.config.repos
        ]
        return {"days": days, "since": iso(since), "presets": out, "repos": repos}

    def repo_share_set(self, name: str, body: Any, token: TokenInfo) -> dict[str, Any]:
        """`POST /api/repos/<name>/share`(admin) — 그 저장소의 코드를 다른 컴퓨터에도 보낼지
        (M7 §4.9). 본문은 `{"on": true|false}` 하나다. 끌 때는 그 저장소의 자동 프리셋의 대기
        시운전을 닫는다."""
        if not isinstance(body, dict) or set(body) != {"on"} or not isinstance(body["on"], bool):
            raise ApiError(400, 'body must be {"on": true|false}')
        if not any(r.name == name for r in self.config.repos):
            raise ApiError(404, f"no such repo {name!r}")
        auto = [p.name for p in self.config.presets if p.auto and p.repo == name]
        closed = self.store.set_repo_share(
            name, body["on"], by=token.name, now=self.now_fn(), trial_presets=auto
        )
        for jid in closed:
            self._publish_job(None, jid)
        if closed:
            self.wake.set()
        return {"repo": name, "share": body["on"]}

    def _set_choice(
        self,
        row: dict[str, Any],
        plan: dict[int, routing.PlanEntry],
        recorded: dict[int, tuple[datetime, dict[str, Any]]],
        now: datetime,
        modes: dict[str, routing.ModeState] | None = None,
    ) -> None:
        jid = int(row["id"])
        if jid in plan:
            preset = next((p for p in self.config.presets if p.name == row.get("preset")), None)
            row["routing_choice"] = routing.choice_json(
                plan[jid], now=now, mode=self.mode_of(preset, modes)
            )
        elif jid in recorded:
            row["routing_choice"] = routing.choice_from_record(recorded[jid][1])

    def _inject_routing(
        self, doc: dict[str, Any], queue: list[QueueRow] | None, now: datetime
    ) -> None:
        """상태 문서의 `routing_choice` 를 채운다 — 대기 행은 지금의 계획, 도는 행과 끝난 행은 남긴
        기록이다. 순수 층은 DB 를 모른다. 실패하면 키는 null 로 두고 문서는 그대로 나간다."""
        try:
            rows = queue or []
            plan = self.plan_from_rows(rows, now)
            ids = [r.job.id for r in rows if r.job.state in BUSY_STATES]
            ids += [
                int(row["id"]) for pool in doc.get("pools", []) for row in pool.get("recent") or []
            ]
            recorded = self.store.routing_records(ids) if ids else {}
            modes = self.routing_modes() if plan else {}  # 열쇠는 상태 문서마다 한 번만 읽는다
            for pool in doc.get("pools", []):
                for kind in ("queue", "recent"):
                    for row in pool.get(kind) or []:
                        self._set_choice(row, plan, recorded, now, modes)
        except Exception as e:  # noqa: BLE001
            self._routing_failed("status", e)

    def _inject_job_routing(
        self, doc: dict[str, Any], job: Job, rows: Sequence[QueueRow] | None, now: datetime
    ) -> dict[str, Any]:
        """`GET /jobs/<번호>` 의 `routing_choice` — 대기면 지금의 계획, 아니면 남긴 기록."""
        try:
            plan = self.plan_from_rows(rows, now) if rows is not None and job.is_waiting else {}
            recorded = {} if plan else self.store.routing_records((job.id,))
            self._set_choice(doc, plan, recorded, now)
        except Exception as e:  # noqa: BLE001
            self._routing_failed("job", e)
        return doc

    def worker_infos(self) -> list[WorkerInfo]:
        """로컬 레인(같은 프로세스). 호스트는 이 컴퓨터다(M5n §3)."""
        host = self.local_host_key()
        if self.workers:
            return [replace(w.info(), host_key=host) for w in self.workers]
        # 워커를 띄우지 않은 상태(테스트)에서는 설정된 레인 수만큼 idle 로 본다
        return [
            WorkerInfo(lane=n, state="idle", since=self.started_at, host_key=host)
            for n in range(1, self.config.server.lanes + 1)
        ]

    def pool_workers(self, pool: str, now: datetime) -> list[WorkerInfo]:
        """그 풀의 레인 전부 — 기본 풀은 로컬 + 원격 `default` 워커, 다른 풀은 원격만(M5b-2)."""
        remote = self.remote_worker_infos(pool, now)
        if pool == DEFAULT_POOL:
            return [*self.worker_infos(), *remote]
        return remote

    def all_worker_infos(self, now: datetime) -> list[WorkerInfo]:
        """로컬 레인 먼저, 원격은 워커 이름순(`server.workers[]`)."""
        return [*self.worker_infos(), *self.remote_worker_infos(None, now)]

    def pool_lanes(self, pool: str, now: datetime) -> int:
        local = self.config.server.lanes if pool == DEFAULT_POOL else 0
        return local + self.remote_lanes(pool, now)

    # ── 이벤트 ──────────────────────────────────────────────────────────────

    def publish(self, kind: str, data: dict[str, Any]) -> None:
        self.bus.publish(kind, data, at=self.now_fn())

    def _mark_medians_dirty(self) -> None:
        """새 표본이 생겼다 — 잡이 종료 상태에 이르렀을 때만.

        단계 중앙값도 같은 때 늙는다. 마커 한 줄로는 늙지 않는다 — 단계 중앙값의 원천이
        마커라 「마커가 오면 다시 재자」가 자연스러워 보이지만, 그것이 정확히 M5f 가 고친 버그다.
        """
        with self._snap_lock:
            self._medians_dirty = True
            self._step_medians_at.clear()

    def _mark_dirty(self) -> None:
        with self._snap_lock:
            self._dirty = True

    def _publish_job(self, job: Job | None, job_id: int) -> None:
        """잡 하나의 상태 변화를 이벤트로. 종료 상태면 job_finished, 아니면 job_changed."""
        self._mark_dirty()
        if job is None:
            try:
                job = self.store.get_job(job_id)
            except Exception:  # noqa: BLE001
                job = None
        if job is None:
            # 종료 상태였는지 못 읽었다 — 표본을 놓치느니 한 번 더 재는 쪽을 고른다
            self._mark_medians_dirty()
            return
        if job.is_terminal:
            # 업로드가 끝나지 못하고 닫힌 잡(거절 · 끊김 · 버림 · 취소)의 `"supersede": false`
            # 표시를 지운다 — 모든 종료가 이 길로 알려진다
            self._forget_no_supersede(job.id)
            self._mark_medians_dirty()  # 새 표본이 생겼다 — 여기서만
            self.wake_copier()  # 보관 요청이 섰을 수 있다 — 깨우는 것은 값싸다(M5p §4.2)
            self.publish(
                KIND_JOB_FINISHED,
                {"job_id": job.id, "state": job.state, "exit_code": job.exit_code},
            )
            self._version_job_finished(job)
            if job.retried_as is not None:
                # 반복의 다음 시도(M5s)는 같은 트랜잭션에서 `scheduled` 로 섰다 — 따로 알린다
                self.publish(KIND_JOB_CHANGED, {"job_id": job.retried_as, "state": SCHEDULED})
        else:
            self.publish(KIND_JOB_CHANGED, {"job_id": job.id, "state": job.state})

    def _on_hold_created(self, job_id: int) -> None:
        """홀드를 만든 커밋 뒤 · 잠금 밖(`RemoteWorkersMixin._hold_created` 가 부른다, §4.12).

        대기열 사유가 바뀌었으니 캐시를 더럽히고, 알림 스레드가 opt-in 규칙을 부르게 버스 사건
        `irreversible_hold` 를 낸다."""
        self._mark_dirty()
        # mutcheck: hold-notify-missing
        self.publish(KIND_IRREVERSIBLE_HOLD, {"job_id": int(job_id)})

    def _on_job_change(self, job_id: int) -> None:
        self._publish_job(None, job_id)
        self._publish_server()

    def _on_marker(self, job_id: int, kind: str, value: str) -> None:
        self._mark_dirty()
        self.publish(KIND_MARKER, {"job_id": job_id, "kind": kind, "value": value})

    def _publish_server(self) -> None:
        try:
            paused = self.store.get_paused()
        except Exception:  # noqa: BLE001
            paused = None
        self.publish(
            KIND_SERVER,
            {
                "paused": {"by": paused.by, "at": iso(paused.at)} if paused else None,
                "workers": [
                    {
                        "lane": w.lane,
                        "state": w.state,
                        "job_id": w.job_id,
                        "worker": w.worker,
                        "hold_code": w.hold_code,  # 필이 이유 없는 `held` 로 남지 않게
                    }
                    for w in self.all_worker_infos(self.now_fn())
                ],
            },
        )

    def sse_acquire(self) -> bool:
        with self._sse_lock:
            if self._sse_connections >= self.config.server.sse_max_connections:
                return False
            self._sse_connections += 1
            return True

    def sse_release(self) -> None:
        with self._sse_lock:
            self._sse_connections = max(0, self._sse_connections - 1)

    @property
    def sse_connections(self) -> int:
        with self._sse_lock:
            return self._sse_connections

    # ── 경로 ────────────────────────────────────────────────────────────────

    def job_dir(self, job_id: int) -> Path:
        return self.config.data_dir / "jobs" / str(job_id)

    def log_path(self, job_id: int) -> Path:
        return self.job_dir(job_id) / "log.txt"

    def base_url(self, host: str | None = None) -> str:
        """잡 url 의 앞부분. public_url > 요청의 Host(세션이 실제로 쓴 주소) > `server_base_url`.

        bind 가 0.0.0.0 이면 bind:port 는 다른 컴퓨터에서 열리지 않는다(사용자 검사 U2 발견).
        요청이 없는 자리(알림)와 같은 규칙을 쓰려고 마지막 갈래는 `config.server_base_url` 이다
        (M5o 결정 120). Host 헤더가 `0.0.0.0` · `[::]` 이면 그것도 버린다.
        """
        s = self.config.server
        if s.public_url:
            return s.public_url.rstrip("/")
        if host and _HOST_RE.fullmatch(host) and not _ANY_HOST_RE.fullmatch(host):
            return f"http://{host}"
        return server_base_url(s, hostname=socket.gethostname())

    # ── 인증 ────────────────────────────────────────────────────────────────

    def authenticate(self, header: str | None) -> TokenInfo | None:
        if not header:
            return None
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "bearer" or not value.strip():
            return None
        return self.store.verify_token(value.strip())

    def authenticate_read(self, header: str | None) -> TokenInfo | None:
        """읽기 라우트 인증. Bearer 는 언제나, Basic(`<토큰 이름>:<토큰>`)은 `read_auth = basic`
        일 때만 받는다. 쓰기 라우트는 `authenticate`(Bearer 만) — 브라우저가 Basic 을 자동으로
        붙이므로 쓰기에 허용하면 내부망 CSRF 로 잡 실행·취소가 가능해진다."""
        token = self.authenticate(header)
        if token is not None or not header or self.config.server.read_auth != "basic":
            return token
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "basic" or not value.strip():
            return None
        try:
            raw = base64.b64decode(value.strip(), validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return None
        name, sep, secret = raw.partition(":")
        if not sep or not name or not secret:
            return None
        info = self.store.verify_token(secret)
        if info is None or not hmac.compare_digest(info.name.encode(), name.encode()):
            return None
        return info

    def require_token(self, token: TokenInfo | None) -> TokenInfo:
        if token is None:
            raise ApiError(401, "a valid bearer token is required")
        return token

    def require_client_token(self, token: TokenInfo | None) -> TokenInfo:
        """클라이언트 API(제출 · 취소 · 정지 …). 워커 토큰은 `/worker/*` 만 쓴다(M5b-2)."""
        t = self.require_token(token)
        if t.kind == TOKEN_WORKER:
            raise ApiError(403, "worker tokens cannot use the client API")
        return t

    def require_admin(self, token: TokenInfo | None) -> TokenInfo:
        t = self.require_client_token(token)
        if not t.admin:
            raise ApiError(403, "admin token required")
        return t

    # ── 이 컴퓨터에서 웹 열기: 로그인 표(M8 §4.16) ──────────────────────────────

    def login_ticket_issue(self, asker: TokenInfo, addr: str) -> dict[str, Any]:
        """표 하나를 만든다. 청한 토큰이 admin 이면 admin 표이고 client 나 worker 면 client 표다.
        표는 청한 주소에서만 쓰이고(10 분, 한 번), 토큰은 `<청한 토큰 이름>-web` 이 된다. 부모가
        폐기되면 그 토큰도 죽는다. 표는 토큰이 아니다 — 응답 말고는 어디에도 남지 않는다."""
        kind = TOKEN_ADMIN if asker.kind == TOKEN_ADMIN else TOKEN_CLIENT
        ticket = Store.new_login_ticket()
        try:
            self.store.put_login_ticket(
                ticket,
                kind=kind,
                name=f"{asker.name}-web",
                paired_host=asker.paired_host,
                sources=[_norm_addr(addr)],
                parent=asker.name,
                # 요청이 인증한 그 토큰이다. 이름으로 다시 찾지 않는다(본문을 기다리는 사이 바뀐다)
                parent_sha=asker.sha256,
                now=self.now_fn(),
            )
        except StoreError:  # 묻는 사이에 그 토큰이 폐기됐다
            raise ApiError(401, "a valid bearer token is required") from None
        return {"ticket": ticket, "expires_in": LOGIN_TICKET_TTL}

    def login_exchange(self, body: Any, addr: str) -> dict[str, str] | None:
        """`POST /api/login` — 표를 토큰으로 바꾼다. 안 되면 None 이고 까닭은 하나도 알리지 않는다
        (없는 표 · 쓴 표 · 시한 · 틀린 주소 · 꼴이 틀린 본문이 모두 같은 거절이다)."""
        ticket = body.get("ticket") if isinstance(body, dict) else None
        got = self.store.redeem_login_ticket(ticket, addr, _login_source_matches, self.now_fn())
        if got is None:
            return None
        secret, name = got
        self.log(f"login: browser token {name} issued to {_norm_addr(addr)}")  # 비밀 없이
        return {"token": secret, "name": name}

    def release_hold(self, job_id: int, t: TokenInfo, body: Any) -> dict[str, Any]:
        """admin 이 그룹 홀드를 푼다(M5t-b §4.12 · 결정 330). 행 갱신과 사건은 한 트랜잭션이다.
        풀기 전에 그 머신을 보는 일은 사람의 몫이다 — rcm 은 프로세스가 남았는지 모른다."""
        if self.store.get_job(job_id) is None:
            raise ApiError(404, f"no job #{job_id}")
        reason = (body or {}).get("reason") if isinstance(body, dict) else None
        if reason is not None and not isinstance(reason, str):
            raise ApiError(400, "reason must be a string")
        if reason is not None:
            reason = "".join(c for c in reason if ord(c) >= 32 and ord(c) != 127)[:200]
        out = self.store.release_hold(
            job_id, kind="admin", by=t.name, reason=reason or None, now=self.now_fn()
        )
        if out is None:
            raise ApiError(409, f"job #{job_id} has no open hold", code="no_hold")
        self._mark_dirty()  # 대기 잡의 사유와 `irreversible_holds` 가 바뀌었다
        self.log(f"job #{job_id}: group hold released by {t.name}")
        at = out["released_at"]
        released = at.replace(microsecond=0).isoformat().replace("+00:00", "Z") if at else None
        return {**out, "released_at": released}

    # ── 스토어 탭 — 저장소 · 비밀 · 설정 게이트 (API 계약 v1) ─────────────────

    def _release_repo(self, name: str) -> tuple[RepoConfig, SecretStore]:
        """이름이 **글자 그대로** 맞는 `[[repos]]` 이고 프로파일이 있어야 한다. 아니면 404 —
        프로파일 없는 저장소는 스토어 탭에 없는 저장소다."""
        repo = self.config.repo(name)
        if repo is None or repo.release is None:
            raise ApiError(404, "no such repository with a release profile")
        store = store_for(self.config, repo.name)
        assert store is not None
        store.now_fn = self.now_fn
        return repo, store

    def _mirror(self, repo: RepoConfig) -> Path:
        return self.config.data_dir / "mirrors" / repo.name

    def repos_list(self) -> dict[str, Any]:
        """`GET /api/repos` — 프로파일 유무와 설정 게이트의 셈만. 비밀 이름도 없다."""
        out = []
        for repo in self.config.repos:
            row: dict[str, Any] = {"name": repo.name, "release": repo.release is not None}
            if repo.release is not None:
                store = store_for(self.config, repo.name)
                assert store is not None
                row["setup"] = store.setup(with_missing=False)
            out.append(row)
        return {"repos": out}

    def repo_view(self, name: str) -> dict[str, Any]:
        """`GET /api/repos/<name>` — 프로파일(값 없이) · 게이트 · 미러 · 브랜치. 원격을 부르지
        않는다: 미러가 없으면 `null` 이지 오류가 아니다."""
        repo, store = self._release_repo(name)
        profile = repo.release
        assert profile is not None
        listing = None
        if profile.listing is not None:
            listing = {
                "preview": list(profile.listing.preview),
                "diff": list(profile.listing.diff),
                "validate": list(profile.listing.validate),
                "screenshots": list(profile.listing.screenshots),
                "release_notes": profile.listing.release_notes,
                "ref": profile.listing.ref or profile.default_branch,
            }
        return {
            "name": repo.name,
            "url": _redact_url(repo.url),
            "profile": {
                "default_branch": profile.default_branch,
                "tag": profile.tag,
                "build_number_policy": profile.build_number_policy,
                "plan_max_age_minutes": profile.plan_max_age_minutes,
                "driver": profile.driver,
                "presets": {role: profile.preset_for(role) for role in RELEASE_ROLES},
                "listing": listing,
                "secrets_dir_env": profile.secrets_dir_env,
            },
            "setup": store.setup(),
            **self._mirror_doc(repo),
        }

    def _mirror_doc(self, repo: RepoConfig) -> dict[str, Any]:
        """`mirror` + `branches` — 미러만 읽는다. `fetched_at` 은 마지막 fetch 가 쓴
        `FETCH_HEAD` 의 mtime 이다."""
        profile = repo.release
        assert profile is not None
        mirror = self._mirror(repo)
        fetched_at: str | None = None
        age: int | None = None
        try:
            mtime = (mirror / "FETCH_HEAD").stat().st_mtime
        except OSError:
            mtime = None
        if mtime is not None:
            at = datetime.fromtimestamp(mtime, UTC)
            fetched_at = at.replace(microsecond=0).isoformat().replace("+00:00", "Z")
            age = max(0, int((self.now_fn() - at).total_seconds()))
        main = ref_sha(mirror, profile.default_branch)
        dev = ref_sha(mirror, "dev")
        return {
            "mirror": {"path": str(mirror), "fetched_at": fetched_at, "age_seconds": age},
            "branches": {
                "default_branch": profile.default_branch,
                "main": main,
                "dev": dev,
                "main_in_dev": is_ancestor(mirror, main, dev) if main and dev else None,
            },
        }

    def repo_fetch(self, name: str) -> dict[str, Any]:
        """`POST /api/repos/<name>/fetch` — 미러를 만들고(없으면) 전체 fetch. 잡의 fetch 와 같은
        락. git 의 stderr 는 서버 로그에, 응답에는 마지막 60자만."""
        repo, _store = self._release_repo(name)
        mirror = self._mirror(repo)
        timeout = self.config.server.git_fetch_timeout_seconds
        try:
            ensure_mirror(mirror, repo.url, timeout=timeout)
            fetch_all(mirror, repo.url, timeout=timeout, credential=repo.credential)
        except GitTimeout as e:
            raise ApiError(
                504,
                f"fetch of repo '{repo.name}' timed out after {timeout}s",
                error_code="fetch_timeout",
                code="fetch_timeout",
            ) from e
        except GitError as e:
            tail = _safe((e.stderr or "").strip())[-60:]
            for line in (e.stderr or "").strip().splitlines()[-STDERR_TAIL_LINES:]:
                self.log(f"fetch repo '{repo.name}': [git] {line}")
            raise ApiError(
                502, f"fetch failed: {tail or e}", error_code="fetch_failed", code="fetch_failed"
            ) from e
        return self._mirror_doc(repo)

    def secrets_view(self, name: str) -> dict[str, Any]:
        _repo, store = self._release_repo(name)
        return store.view()

    def secret_put(
        self, name: str, secret: str, file_name: str | None, data: bytes, content_type: str
    ) -> dict[str, Any]:
        _repo, store = self._release_repo(name)
        try:
            return store.put(secret, data, content_type=content_type, file_name=file_name)
        except SecretError as e:
            raise ApiError(e.status, e.message) from None

    def secret_delete(self, name: str, secret: str) -> dict[str, Any]:
        _repo, store = self._release_repo(name)
        try:
            return store.delete(secret)
        except SecretError as e:
            raise ApiError(e.status, e.message) from None

    def secrets_verify(self, name: str, body: Any) -> dict[str, Any]:
        """`POST /api/repos/<name>/verify` — `{"names": [...]}` 또는 빈 본문(verify != none 전부).
        없는 비밀은 건드리지 않고 `verify_error` 로 말한다. 결과는 `.verify.json` 에 남는다."""
        _repo, store = self._release_repo(name)
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        names = body.get("names")
        if names is None:
            wanted = [s for s in store.profile.secrets if s.verify != "none"]
        else:
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise ApiError(400, "names must be a list of strings")
            wanted = []
            for n in names:
                try:
                    wanted.append(store.secret(n))
                except SecretError as e:
                    raise ApiError(e.status, e.message) from None

        def sibling(secret_name: str) -> str | None:
            try:
                sec = store.secret(secret_name)
            except SecretError:
                return None
            if sec.kind != "value":
                return None
            path = store.value_path(sec.name)
            if path is None:
                return None
            try:
                return path.read_text(encoding="utf-8").strip() or None
            except (OSError, UnicodeDecodeError):
                return None

        for sec in wanted:
            if sec.verify == "none":
                continue
            path = store.value_path(sec.name)
            try:
                if path is None:
                    store.record_verify(sec.name, "not present")
                    continue
                result = run_verify(sec, path, sibling_value=sibling)
                store.record_verify(sec.name, result.error, detail=result.detail)
            except SecretError as e:
                raise ApiError(e.status, e.message) from None
        return store.view()

    # ── 스토어 탭 — 릴리스 라우트 (API 계약 v2) ──────────────────────────────

    def _release_gate(self, name: str) -> tuple[RepoConfig, SecretStore]:
        """쓰기 라우트의 설정 게이트 — 필수 비밀이 전부 있고 검증됐을 때만
        (409 `setup_incomplete`)."""
        repo, store = self._release_repo(name)
        setup = store.setup()
        if not setup["complete"]:
            raise ApiError(
                409,
                "setup incomplete — enter and verify the required secrets first",
                code="setup_incomplete",
                error_code="setup_incomplete",
                setup=setup,
            )
        return repo, store

    def _role_preset(self, repo: RepoConfig, role: str) -> Preset:
        """역할의 프리셋. 비어 있거나 설정에 없으면 409 — 페이지는 흐려질 뿐 서버는 산다."""
        profile = repo.release
        assert profile is not None
        name = profile.preset_for(role)
        preset = self.config.preset(name) if name else None
        if preset is None:
            raise ApiError(
                409,
                f"profile.presets.{role} is empty or names a preset that does not exist",
                code="role_not_configured",
                error_code="role_not_configured",
                role=role,
            )
        unsafe = sorted(UNSAFE_INPUT_NAMES & {spec.name for spec in preset.inputs})
        if unsafe:
            raise ApiError(
                409,
                f"preset '{preset.name}' declares input(s) rcm never sends: {', '.join(unsafe)}",
                code="unsafe_preset",
                error_code="unsafe_preset",
                inputs=unsafe,
            )
        return preset

    def _repo_env(self, store: SecretStore) -> dict[str, str]:
        """저장소의 잡이 받는 env — `{<secrets_dir_env>: <폴더>}`(폴더가 있을 때만)."""
        env: dict[str, str] = {}
        if store.profile.secrets_dir_env and store.root is not None and store.root.is_dir():
            env[store.profile.secrets_dir_env] = str(store.root)
        return env

    @staticmethod
    def _body_str(body: dict[str, Any], key: str, *, default: str | None = None) -> str | None:
        value = body.get(key, default)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, str | int):
            raise ApiError(400, f"{key} must be a string")
        return str(value)

    @staticmethod
    def _choice(body: dict[str, Any], key: str, allowed: tuple[str, ...], default: str) -> str:
        value = body.get(key, default)
        if not isinstance(value, str) or value not in allowed:
            raise ApiError(400, f"{key} must be one of: {', '.join(allowed)}")
        return value

    def _build_name(self, body: dict[str, Any]) -> str:
        name = self._body_str(body, "build_name")
        if not name or not _BUILD_NAME_RE.match(name):
            raise ApiError(400, "build_name is required: letters, digits, . _ + - (64 max)")
        return name

    def _release_ref(self, body: dict[str, Any], repo: RepoConfig) -> str:
        profile = repo.release
        assert profile is not None
        ref = self._body_str(body, "ref", default=profile.default_branch)
        return ref or profile.default_branch

    def _read_artifact(self, job_id: int, member: str) -> bytes:
        return read_bundle_member(self.artifacts_dir(job_id) / "bundle.tar", member)

    def _release_view(self, repo: RepoConfig) -> dict[str, Any]:
        profile = repo.release
        assert profile is not None
        presets = {role: profile.preset_for(role) for role in RELEASE_ROLES}
        # 프리셋마다 자기 창 — 자주 도는 status 잡이 plan · review 잡을 창 밖으로 밀어내지 않는다
        # (M5s §3 #11). 합친 목록은 새것부터다(`release_view` 의 전제).
        by_id: dict[int, Job] = {}
        for preset_name, window in role_windows(presets).items():
            for job in self.store.list_jobs_by_preset([preset_name], window):
                by_id[job.id] = job
        jobs = [by_id[i] for i in sorted(by_id, reverse=True)]

        def names_of(job_id: int) -> list[Any]:
            row = self.store.get_bundle(job_id)
            if row is None or row["state"] != art.READY:
                return []
            return list(row.get("files") or [])

        return release_view(
            jobs,
            presets,
            names_of,
            self._read_artifact,
            now=self.now_fn(),
            max_age_minutes=profile.plan_max_age_minutes,
        )

    def release_state(self, name: str) -> dict[str, Any]:
        """`GET …/release` — 게이트와 무관하게 언제나. 저장소에서만 계산한다(네트워크 없음)."""
        repo, store = self._release_repo(name)
        return {"setup": store.setup(), **self._release_view(repo)}

    def _release_submit(
        self,
        repo: RepoConfig,
        preset: Preset,
        inputs: dict[str, Any],
        ref: str,
        token: TokenInfo,
        host: str | None,
        *,
        schedule: dict[str, Any] | None = None,
        release_auth: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """정규 제출 경로(`submit`)로 — 같은 검증 · 합류 · 우선순위 · 풀 · 예약.

        `schedule` 은 본문의 `start_at`·`start_in_seconds` 그대로다(M5s §4.5 「제출 전달」). 지금
        돌리는 제출은 오늘처럼 202, 시각을 정한 제출은 잡을 만들었다는 뜻으로 201 이고 정해진 시각과
        시간대를 싣는다. `submit` 의 409(`schedule_exists` 같은)는 그대로 올라간다. 응답에는
        `submission`(취소 비밀)을 싣는다 — `rcm cancel` 과 같은 권한으로 그 잡을 취소할 수 있다.

        `release_auth` 는 golive 출시의 권한 출처다(M19 §4.3). 잡을 넣는 트랜잭션이 인증한 토큰의
        권한을 다시 보고 같은 트랜잭션에서 잡 행에 적는다."""
        body: dict[str, Any] = {
            "preset": preset.name,
            "inputs": inputs,
            "source": {"mode": MODE_GIT_REF, "ref": ref},
            "requester_label": f"store:{token.name}",
            **(schedule or {}),
        }
        _status, doc = self.submit(
            body, token, host, via_release_route=True, release_auth=release_auth
        )
        out = {
            "job_id": doc["job_id"],
            "joined": doc.get("joined", False),
            "state": doc.get("state"),
            "sha": doc.get("sha"),
            "submission": doc.get("submission"),
        }
        if schedule:
            for key in ("not_before", "start_deadline", "timezone"):
                out[key] = doc.get(key)
            return 201, out
        return 202, out

    def _check_plan(
        self, view: dict[str, Any], build_name: str, typed: Any, *, prefix: str = "plan"
    ) -> int:
        """되돌릴 수 없는 모드의 문 — 같은 build_name 의 성공한 계획이 있고, 오래되지 않았고,
        사람이 친 번호가 그 계획의 `n` 과 같아야 한다. 번호는 절대 대신 채우지 않는다."""
        plan = view.get("plan")
        doc = plan.get("doc") if plan else None
        if plan is None or not isinstance(doc, dict) or plan.get("build_name") != build_name:
            raise ApiError(
                409,
                f"no plan for build {build_name} — run the plan first",
                code=f"{prefix}_required",
                error_code=f"{prefix}_required",
            )
        if plan.get("state") != "succeeded":
            raise ApiError(
                409,
                f"the latest plan (job {plan['job_id']}) is {plan.get('state')}, not succeeded",
                code=f"{prefix}_required",
                error_code=f"{prefix}_required",
            )
        if plan.get("stale"):
            raise ApiError(
                409,
                f"the plan (job {plan['job_id']}) is older than plan_max_age_minutes — plan again",
                code=f"{prefix}_stale",
                error_code=f"{prefix}_stale",
                age_seconds=plan.get("age_seconds"),
            )
        resolved = resolve_build_number(typed, plan_number(plan))
        if resolved is None:
            raise ApiError(
                409,
                "confirm_build_number does not match the plan — type the number the plan shows, "
                'or send "auto" to take the plan\'s number',
                code="build_number_mismatch",
                error_code="build_number_mismatch",
            )
        return resolved

    def release_plan(
        self, name: str, body: Any, token: TokenInfo, host: str | None
    ) -> tuple[int, dict[str, Any]]:
        """`POST …/release/plan` — `presets.plan` 에 `build_name` 만 보낸다."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, _store = self._release_gate(name)
        preset = self._role_preset(repo, "plan")
        row = self._version_for_body(repo, body)
        build_name = self._version_build_name(body, row)
        ref = self._release_ref(body, repo)
        return self._release_submit(repo, preset, {"build_name": build_name}, ref, token, host)

    def release_status(
        self, name: str, body: Any, token: TokenInfo, host: str | None
    ) -> tuple[int, dict[str, Any]]:
        """`POST …/release/status` — `presets.status` 에 `build_name`(선택)만 보낸다. 스토어를
        읽기만 하는 역할이라 아무 클라이언트 토큰이면 된다. 비우면 스크립트가 최근 버전들을
        읽는다(M5s §4.4)."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, _store = self._release_gate(name)
        preset = self._role_preset(repo, "status")
        inputs: dict[str, Any] = {}
        if self._body_str(body, "build_name"):
            inputs["build_name"] = self._build_name(body)
        ref = self._release_ref(body, repo)
        return self._release_submit(repo, preset, inputs, ref, token, host)

    def release_review(
        self, name: str, body: Any, token: TokenInfo, host: str | None
    ) -> tuple[int, dict[str, Any]]:
        """`POST …/release/review` — mode=plan 은 아무 클라이언트 토큰, mode=submit 은 admin 이고
        같은 build 의 성공한 · 안 오래된 · `plan_verdict == ok` 인 심사 계획, 안드로이드면 관리형
        게시 확인, 그리고 계획의 `n` 과 같은 번호가 있어야 한다. UI 는 이 문을 우회할 수 없다."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, _store = self._release_gate(name)
        preset = self._role_preset(repo, "review")
        row = self._version_for_body(repo, body)
        build_name = self._version_build_name(body, row)
        ref = self._release_ref(body, repo)
        mode = self._choice(body, "mode", RELEASE_MODES["review"], "plan")
        inputs: dict[str, Any] = {"build_name": build_name, "mode": mode}
        for key, allowed in (
            ("platform", RELEASE_PLATFORMS),
            ("listing", LISTING_VALUES),
            ("phased", PHASED_VALUES),
        ):
            if key in body:
                inputs[key] = self._choice(body, key, allowed, allowed[0])
        managed = self._choice(
            body, "play_managed_publishing", MANAGED_PUBLISHING_VALUES, "not-checked"
        )
        inputs["play_managed_publishing"] = managed  # 이번 제출에서 친 값만 — 기억하지 않는다
        typed = self._body_str(body, "confirm_build_number", default="") or ""
        if mode == "submit":
            if not token.admin:
                raise ApiError(
                    403, "submitting for review needs an admin token", code="admin_required"
                )
            if not typed.strip():
                raise ApiError(
                    409,
                    "confirm_build_number is required to submit",
                    code="build_number_mismatch",
                    error_code="build_number_mismatch",
                )
            view = self._release_view(repo)
            rplan = view["review"]["plan"]
            doc = rplan.get("doc") if rplan else None
            if rplan is None or not isinstance(doc, dict) or rplan.get("build_name") != build_name:
                raise ApiError(
                    409,
                    f"no review plan for build {build_name} — run review in plan mode first",
                    code="review_plan_required",
                    error_code="review_plan_required",
                )
            if rplan.get("state") != "succeeded":
                raise ApiError(
                    409,
                    f"the review plan (job {rplan['job_id']}) is {rplan.get('state')}",
                    code="review_plan_required",
                    error_code="review_plan_required",
                )
            if rplan.get("stale"):
                raise ApiError(
                    409,
                    "the review plan is older than plan_max_age_minutes — plan again",
                    code="review_plan_stale",
                    error_code="review_plan_stale",
                    age_seconds=rplan.get("age_seconds"),
                )
            if doc.get("plan_verdict") != "ok":
                raise ApiError(
                    409,
                    f"the review plan says {doc.get('plan_verdict')!r}, not ok",
                    code="review_plan_blocked",
                    error_code="review_plan_blocked",
                )
            platform = inputs.get("platform", "both")
            if platform in ("both", "android") and managed != MANAGED_PUBLISHING_CONFIRMED:
                raise ApiError(
                    409,
                    "android review needs play_managed_publishing = confirmed-on, ticked by a "
                    "person for this submission",
                    code="managed_publishing_unconfirmed",
                    error_code="managed_publishing_unconfirmed",
                )
            inputs["confirm_build_number"] = str(self._check_plan(view, build_name, typed))
        else:
            inputs["confirm_build_number"] = ""
        self._version_inputs(preset, row, inputs)
        status, doc = self._release_submit(repo, preset, inputs, ref, token, host)
        if row is not None:
            self._version_link_job(row, doc["job_id"], "review_job_id")
        return status, doc

    def release_upload(
        self, name: str, body: Any, token: TokenInfo, host: str | None
    ) -> tuple[int, dict[str, Any]]:
        """`POST …/release/upload` — mode=rehearsal 은 클라이언트 토큰, mode=upload 는 admin 이고
        계획의 `n` 과 같은 번호(409 `plan_required` · `plan_stale` · `build_number_mismatch`)."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, _store = self._release_gate(name)
        preset = self._role_preset(repo, "upload")
        row = self._version_for_body(repo, body)
        build_name = self._version_build_name(body, row)
        ref = self._release_ref(body, repo)
        mode = self._choice(body, "mode", RELEASE_MODES["upload"], "rehearsal")
        inputs: dict[str, Any] = {"build_name": build_name, "mode": mode}
        if "platform" in body:
            inputs["platform"] = self._choice(body, "platform", RELEASE_PLATFORMS, "both")
        track = self._body_str(body, "android_track")
        if track is not None:
            if not _TRACK_RE.match(track):
                raise ApiError(400, "android_track must be a plain track name")
            inputs["android_track"] = track
        typed = self._body_str(body, "confirm_build_number", default="") or ""
        if mode == "upload":
            if not token.admin:
                raise ApiError(403, "uploading needs an admin token", code="admin_required")
            if not typed.strip():
                raise ApiError(
                    409,
                    "confirm_build_number is required to upload",
                    code="build_number_mismatch",
                    error_code="build_number_mismatch",
                )
            inputs["confirm_build_number"] = str(
                self._check_plan(self._release_view(repo), build_name, typed)
            )
        else:
            inputs["confirm_build_number"] = typed.strip()
        self._version_inputs(preset, row, inputs)
        status, doc = self._release_submit(repo, preset, inputs, ref, token, host)
        # 스토어에 바이너리를 올리는 동안은 행을 붙잡는다(§14-2) — 그 사이 «버리기» 가 통하면
        # App Store 버전을 지우는 잡이 올리는 중인 버전으로 나간다. `rehearsal` 은 스토어에
        # 아무것도 쓰지 않으니 오늘 그대로 둔다.
        if row is not None and mode == "upload":
            self._version_link_job(row, doc["job_id"], "upload_job_id")
        return status, doc

    def release_golive(
        self, name: str, body: Any, token: TokenInfo, host: str | None
    ) -> tuple[int, dict[str, Any]]:
        """`POST …/release/golive`(M5s §4.5) — 승인된 빌드를 사람이 요청한 때에 출시한다.

        `mode = plan`(기본)은 아무 클라이언트 토큰으로 스토어를 읽기만 하는 잡을 낸다. 시각은 받지
        않는다(400). `mode = release` 는 admin 이고, 거는 **이 순간에** 같은 build_name 의 성공한
        golive plan 이 있고 낡지 않았고, 고른 플랫폼이 모두 승인 상태이고, 사람이 친 번호가 그
        플랫폼들의 `approved_build` 와 같아야 한다. `auto` 는 받지 않는다(결정 215). 같은
        build_name 의 출시 사슬이 예약이거나 살아 있으면 409 `golive_running`(결정 232). 예약한
        잡은 실행할 때 plan 의 나이를 다시 보지 않는다 — 스크립트가 그때 스토어를 다시 읽는다."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, _store = self._release_gate(name)
        preset = self._role_preset(repo, "golive")
        row = self._version_for_body(repo, body, allow_submitted=True)
        build_name = self._version_build_name(body, row)
        ref = self._release_ref(body, repo)
        mode = self._choice(body, "mode", RELEASE_MODES["golive"], "plan")
        platform = self._choice(body, "platform", RELEASE_PLATFORMS, "both")
        inputs: dict[str, Any] = {"build_name": build_name, "mode": mode, "platform": platform}
        android = self._build_name_android_input(preset, row)
        if android is not None:
            inputs["build_name_android"] = android
        schedule = {
            key: body[key] for key in ("start_at", "start_in_seconds") if body.get(key) is not None
        }
        if mode != GOLIVE_RELEASE_MODE:
            if schedule:
                raise ApiError(
                    400,
                    "a golive plan runs now — start_at and start_in_seconds are for mode=release",
                    code="golive_plan_now_only",
                    error_code="golive_plan_now_only",
                )
            inputs["confirm_build_number"] = ""
            status, out = self._release_submit(repo, preset, inputs, ref, token, host)
            # 미리 알기(M19 결정 800 · 821 · 829) — 문과 같은 판정이다. 권한 · 역할 말고 plan
            # 상태 · 승인 · 번호는 넣지 않는다. plan 잡은 이미 들어갔으므로 읽기가 실패해도
            # 500 이 아니다: 두 키는 그대로 두고 값을 `null`(모름)로 준다. whoami 처럼 예외
            # 종류만 `last_error` 에 남긴다
            allowed: bool | None
            try:
                allowed, why = self._golive_release_allowed(token, repo)
            except Exception as e:  # noqa: BLE001
                self.record_error(
                    f"release/golive: could not read the release rights ({type(e).__name__})"
                )
                allowed, why = None, None  # mutcheck: m19-plan-unknown-right-raises
            return status, {**out, "can_release": allowed, "can_release_why": why}
        # 출시 문(M19 §4.3) — 역할의 저장소가 어긋나면 409, 권한이 없으면 403. plan · 번호보다 먼저
        # 본다: 권한이 없는 토큰은 plan 이 없어도 403 이다
        # mutcheck: m5s-golive-release-without-admin — 아래 줄이 문의 판정이다
        right, why = self._golive_release_check(token, repo)
        if why is not None:  # mutcheck: m19-golive-release-without-right
            raise self._golive_refusal(token, repo, why)
        release_auth = None
        if right is not None:
            release_auth = {
                "repo": repo.name,
                "url_sha256": release_url_sha256(repo.url),
                "via": right.via,
                "holder": right.holder,
            }
        chosen = PLATFORMS if platform == "both" else (platform,)
        typed = self._body_str(body, "confirm_build_number", default="") or ""
        inputs["confirm_build_number"] = str(
            self._check_golive_plan(self._release_view(repo), build_name, chosen, typed)
        )
        with self._golive_lock:
            live = [
                r
                for r in golive_live(self.store.list_jobs_by_state(GOLIVE_LIVE_STATES), preset.name)
                if r["build_name"] == build_name
            ]
            if live:
                raise ApiError(
                    409,
                    f"build {build_name} already has a go-live job #{live[0]['job_id']} "
                    f"({live[0]['state']}) — cancel it first (rcm cancel {live[0]['job_id']})",
                    code="golive_running",
                    error_code="golive_running",
                    job_id=live[0]["job_id"],
                    state=live[0]["state"],
                )
            return self._release_submit(
                repo,
                preset,
                inputs,
                ref,
                token,
                host,
                schedule=schedule or None,
                release_auth=release_auth,
            )

    def _golive_release_check(
        self, token: TokenInfo, repo: RepoConfig
    ) -> tuple[ReleaseRight | None, str | None]:
        """이 토큰이 `repo` 의 golive 출시를 걸 수 있나(M19 §4.3 · 결정 808 · 821) — 문 · whoami ·
        plan 의 `can_release` 가 같은 판정을 쓴다.

        첫 단계는 역할 프리셋의 저장소다. 역할이 없거나 그 프리셋이 다른 저장소의 것이면 누구든
        `role_not_configured` 다. 둘째는 토큰의 권한이다(`Store.release_right`, 인증한 sha256 과
        설정의 지금 url 해시로). 돌려주는 값은 `(권한, 이유)` 이고 이유는 None ·
        `release_grant_required` · `role_not_configured` 가운데 하나다."""
        profile = repo.release
        name = profile.preset_for("golive") if profile is not None else None
        preset = self.config.preset(name) if name else None
        if preset is None or preset.repo != repo.name:
            return None, "role_not_configured"
        if token.kind == TOKEN_WORKER:
            return None, "release_grant_required"
        right = self.store.release_right(
            token.name,
            repo=repo.name,
            url_sha256=release_url_sha256(repo.url),
            sha256=token.sha256,
        )
        if right is None:
            return None, "release_grant_required"
        return right, None

    def release_repos(self, token: TokenInfo) -> list[str]:
        """whoami 의 `release`(M19 결정 799 · 821) — 이 토큰이 golive 출시를 걸 수 있는 설정의
        저장소 이름들, 정렬. 문과 같은 판정(`_golive_release_allowed`)을 저장소마다 부른다.
        worker 는 `[]` 다. `list_tokens` 는 쓰지 않는다."""
        if token.kind == TOKEN_WORKER:
            return []
        names = [
            repo.name
            for repo in self.config.repos
            if repo.release is not None and self._golive_release_allowed(token, repo)[0]
        ]
        return sorted(names)

    def _golive_release_allowed(
        self, token: TokenInfo, repo: RepoConfig
    ) -> tuple[bool, str | None]:
        """`(allowed, why)` — 미리 알기(whoami `release` · plan `can_release`)가 문과 같은 답을
        내도록 `_golive_release_check` 를 그대로 옮긴다(결정 821)."""
        found, why = self._golive_release_check(token, repo)
        return found is not None, why

    @staticmethod
    def _golive_refusal(token: TokenInfo, repo: RepoConfig, why: str) -> ApiError:
        """문의 거절(§4.3) — 역할이 어긋나면 409, 권한이 없으면 403. 토큰 이름은 비밀이 아니다."""
        if why == "role_not_configured":
            return ApiError(
                409,
                "profile.presets.golive names a preset of another repository",
                code="role_not_configured",
                error_code="role_not_configured",
                role="golive",
            )
        return ApiError(
            403,
            f"this token ({token.name}) cannot go live for {repo.name}",
            code="release_grant_required",
            error_code="release_grant_required",
            repo=repo.name,
            token=token.name,
        )

    @staticmethod
    def _check_golive_plan(
        view: dict[str, Any], build_name: str, chosen: tuple[str, ...], typed: str
    ) -> int:
        """golive release 의 문(409 표). 고른 플랫폼의 `approved` · `approved_build` 만 본다 —
        Android 가 심사 중이어도 iOS 만 고른 출시는 통과한다(결정 224 · S21). 번호는 사람이 친
        숫자만 받고, 고른 플랫폼 모두의 `approved_build` 와 같아야 한다."""
        plan = (view.get("golive") or {}).get("plan")
        doc = plan.get("doc") if plan else None
        if plan is None or not isinstance(doc, dict) or plan.get("build_name") != build_name:
            raise ApiError(
                409,
                f"no golive plan for build {build_name} — run golive in plan mode first",
                code="golive_plan_required",
                error_code="golive_plan_required",
            )
        if plan.get("state") != "succeeded":
            raise ApiError(
                409,
                f"the golive plan (job {plan['job_id']}) is {plan.get('state')}, not succeeded",
                code="golive_plan_required",
                error_code="golive_plan_required",
            )
        if plan.get("stale"):
            raise ApiError(
                409,
                "the golive plan is older than plan_max_age_minutes — plan again",
                code="golive_plan_stale",
                error_code="golive_plan_stale",
                age_seconds=plan.get("age_seconds"),
            )
        platforms = doc.get("platforms") if isinstance(doc.get("platforms"), dict) else {}
        unread = [p for p in chosen if not isinstance(platforms.get(p), dict)]
        if unread:
            raise ApiError(
                409,
                f"the golive plan (job {plan['job_id']}) did not read {', '.join(unread)} — "
                "plan again with that platform",
                code="golive_plan_required",
                error_code="golive_plan_required",
                platforms=unread,
            )
        blocked = [p for p in chosen if platforms[p].get("approved") is not True]
        if blocked:
            raise ApiError(
                409,
                f"not approved: {', '.join(blocked)} — nothing goes live before approval",
                code="golive_plan_blocked",
                error_code="golive_plan_blocked",
                platforms=blocked,
            )
        approved = {p: platforms[p].get("approved_build") for p in chosen}
        numbers = {n for n in approved.values() if isinstance(n, int) and not isinstance(n, bool)}
        if len(chosen) > 1 and len(set(approved.values())) > 1:
            raise ApiError(
                409,
                "the two stores approved different builds ("
                + ", ".join(f"{p} {approved[p]}" for p in chosen)
                + ") — go live with each platform separately",
                code="build_number_mismatch",
                error_code="build_number_mismatch",
                approved_build=approved,
            )
        if len(numbers) != 1 or not numbers_match(typed, next(iter(numbers))):
            raise ApiError(
                409,
                "confirm_build_number must be the approved build number the plan shows, typed "
                "by a person (auto is not accepted here)",
                code="build_number_mismatch",
                error_code="build_number_mismatch",
                approved_build=approved,
            )
        return next(iter(numbers))

    # ── 버전 드래프트 (버전 페이지 · docs/version-page-workplan.md §2.2) ──────

    @staticmethod
    def _need_admin(token: TokenInfo, what: str) -> None:
        if not token.admin:
            raise ApiError(403, f"{what} needs an admin token", code="admin_required")

    def _version_row(self, repo: RepoConfig, version_id: Any) -> dict[str, Any]:
        """이 저장소의 행 하나 — 다른 저장소의 번호도 404 다(존재를 말하지 않는다)."""
        row = None
        if isinstance(version_id, int) and not isinstance(version_id, bool):
            row = self.store.get_version(version_id)
        if row is None or row["repo"] != repo.name:
            raise ApiError(
                404,
                f"no version #{version_id} for repo '{repo.name}'",
                code="version_not_found",
                error_code="version_not_found",
            )
        return row

    @staticmethod
    def _version_doc(row: dict[str, Any], key: str) -> dict[str, Any] | None:
        raw = row.get(key)
        if not raw:
            return None
        try:
            doc = json.loads(raw)
        except ValueError:
            return None
        return doc if isinstance(doc, dict) else None

    @staticmethod
    def version_build_name(row: dict[str, Any]) -> str:
        """이 버전의 build_name — iOS 이름, 없으면 Android 이름."""
        return str(row["ios_version"] or row["android_version"])

    def _version_json(self, row: dict[str, Any], now: datetime) -> dict[str, Any]:
        """목록 행 · 페이지 머리에 쓰는 공개 모양. 문안 본문은 넣지 않는다(`prefill` · `edited` 는
        `GET …/versions/<id>` 가)."""
        prefill = self._version_doc(row, "prefill_json")
        edited = self._version_doc(row, "edited_json")
        expires = row["expires_at"]
        return {
            "id": row["id"],
            "repo": row["repo"],
            "ios_version": row["ios_version"],
            "android_version": row["android_version"],
            "build_name": self.version_build_name(row),
            "state": row["state"],
            "created_by": row["created_by"],
            "created_at": iso(row["created_at"]),
            "last_edit_at": iso(row["last_edit_at"]),
            "expires_at": iso(expires),
            "expired": bool(expires is not None and now >= expires),
            "expiry_warned": row["expiry_warned"],
            "asc_version_id": row["asc_version_id"],
            "error": row["error"],
            "create_job_id": row["create_job_id"],
            "delete_job_id": row["delete_job_id"],
            "release_id": row["release_id"],
            "review_job_id": row["review_job_id"],
            "upload_job_id": row["upload_job_id"],
            "has_prefill": prefill is not None,
            "has_edits": edited is not None,
            "changed": len(listing_diff(prefill, edited)["fields"]),
        }

    def _plan_doc(self, repo: RepoConfig) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """최신 계획 항목과 그 문서(객체일 때만)."""
        plan = self._release_view(repo)["plan"]
        doc = plan.get("doc") if plan else None
        return plan, (doc if isinstance(doc, dict) else None)

    def _version_submitted_at(self, row: dict[str, Any]) -> datetime | None:
        if row["review_job_id"] is not None:
            job = self.store.get_job(row["review_job_id"])
            if job is not None and job.finished_at is not None:
                return job.finished_at
        if row["release_id"] is not None:
            rel = self.store.get_release(row["release_id"])
            if rel is not None and rel["finished_at"] is not None:
                return rel["finished_at"]
        return row["last_edit_at"]

    def release_versions(self, name: str) -> dict[str, Any]:
        """`GET …/release/versions` — 라이브 · 힌트(최신 성공 계획의 문서에서, 웹과 같은 규칙) ·
        열린 드래프트 전부 · 제출된 것 ≤ 20. 게이트와 무관하고 네트워크를 부르지 않는다."""
        repo, _store = self._release_repo(name)
        profile = repo.release
        assert profile is not None
        now = self.now_fn()
        plan, doc = self._plan_doc(repo)
        rows = self.store.list_versions(repo.name)
        drafts = [
            self._version_json(r, now) for r in rows if r["state"] not in VERSION_CLOSED_STATES
        ]
        history: list[dict[str, Any]] = []
        for r in rows:
            if r["state"] != VERSION_SUBMITTED:
                continue
            if len(history) >= VERSION_HISTORY_LIMIT:
                break
            history.append(
                {
                    "id": r["id"],
                    "ios": r["ios_version"],
                    "android": r["android_version"],
                    "submitted_at": iso(self._version_submitted_at(r)),
                    "review_job_id": r["review_job_id"],
                }
            )
        return {
            "live": {
                **live_versions(doc),
                "from_plan_job": plan["job_id"] if plan is not None and doc is not None else None,
            },
            "hints": next_version_hint(doc),
            "ttl_hours": profile.version_ttl_hours,
            "drafts": drafts,
            "history": history,
        }

    def release_version_create(
        self, name: str, body: Any, token: TokenInfo, host: str | None
    ) -> tuple[int, dict[str, Any]]:
        """`POST …/release/versions` — admin · 관문 통과. 이름은 하나 이상 · `major.minor.patch` ·
        라이브보다 큼(라이브를 알 때만) · 같은 이름의 열린 드래프트 없음(409 `version_exists`).
        `presets.version` 이 있으면 `mode=create` 잡을 내고 202, 없으면 바로 `editing` 으로 201."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, _store = self._release_gate(name)
        self._need_admin(token, "creating a version")
        profile = repo.release
        assert profile is not None
        names: dict[str, str | None] = {}
        for platform in PLATFORMS:
            value = self._body_str(body, f"{platform}_version", default="") or ""
            names[platform] = value.strip() or None
        if not any(names.values()):
            raise ApiError(
                400,
                "ios_version or android_version is required",
                code="empty",
                error_code="empty",
            )
        _plan, doc = self._plan_doc(repo)
        live = live_versions(doc)
        for platform in PLATFORMS:
            candidate = names[platform]
            if candidate is None:
                continue
            ok, reason = version_name_check(candidate, live[platform])
            if not ok:
                why = (
                    f"must be greater than the live version {live[platform]}"
                    if reason == "not_greater"
                    else "must look like major.minor.patch"
                )
                raise ApiError(
                    400,
                    f"{platform}_version {candidate!r} {why}",
                    code=reason,
                    error_code=reason,
                    platform=platform,
                    live=live[platform],
                )
        for row in self.store.list_versions(repo.name, include_closed=False):
            # 만들기가 실패한 행은 이름을 붙잡지 않는다(§14-3) — 스토어에는 아무것도 없고
            # (asc id 는 성공했을 때만 적는다) 사람이 고칠 것을 고치고 **같은 이름으로 다시**
            # 누를 수 있어야 한다. 그 행은 목록에 남고 청소기가 만료되면 치운다.
            if row["state"] == VERSION_FAILED:
                continue
            same = [p for p in PLATFORMS if names[p] and names[p] == row[f"{p}_version"]]
            if same:
                raise ApiError(
                    409,
                    f"draft #{row['id']} ({self.version_build_name(row)}) already has that "
                    f"{' and '.join(same)} version and is {row['state']}",
                    code="version_exists",
                    error_code="version_exists",
                    id=row["id"],
                    state=row["state"],
                )
        now = self.now_fn()
        expires = now + timedelta(hours=profile.version_ttl_hours)
        kwargs = {
            "repo": repo.name,
            "ios_version": names["ios"],
            "android_version": names["android"],
            "created_by": token.name,
            "now": now,
            "expires_at": expires,
        }
        build_name = names["ios"] or names["android"]
        if profile.preset_for("version"):
            preset = self._role_preset(repo, "version")
            inputs = {
                "mode": "create",
                "ios_version": names["ios"] or "",
                "android_version": names["android"] or "",
            }
            _status, sub = self._release_submit(
                repo, preset, inputs, self._release_ref(body, repo), token, host
            )
            vid = self.store.create_version(
                state=VERSION_CREATING, create_job_id=sub["job_id"], **kwargs
            )
            self.log(f"version: #{vid} {build_name} creating (job #{sub['job_id']})")
            return 202, {
                "id": vid,
                "job_id": sub["job_id"],
                "state": VERSION_CREATING,
                "build_name": build_name,
            }
        vid = self.store.create_version(state=VERSION_EDITING, **kwargs)
        self.log(f"version: #{vid} {build_name} editing (no version preset)")
        return 201, {"id": vid, "job_id": None, "state": VERSION_EDITING, "build_name": build_name}

    def release_version_view(self, name: str, version_id: int) -> dict[str, Any]:
        """`GET …/release/versions/<id>` — 행 + `prefill` + `edited` + `diff` + `release`(지금의
        `/release` 보기에 이 버전의 build_name).

        **하위 프로세스를 하나도 돌리지 않는다**(워크플랜 §14-1). 버전 페이지는 이 라우트를 5초마다
        부르는데, 예전에는 한 번에 드라이버 `--status` 하나와 문안 명령 둘이 돌았다 — 열어 둔
        브라우저 하나가 빌드 머신에서 5초마다 프로세스 셋을 돌리는 셈이고, 그 명령들은 프로젝트에
        따라 진짜 스토어를 읽는다. 그 둘은 원래 있던 `GET …/release/driver` 와
        `GET …/release/listing` 이 답한다 — 웹이 자기 박자로 부른다.

        `release` 는 남는다: 하위 프로세스도 네트워크도 없고 대장(SQLite)과 묶음 파일 몇 개를 읽을
        뿐이다(역할 잡 61개에 2.0 ms, 상한인 500개를 채운 401개에 10.8 ms — 측정).
        """
        repo, _store = self._release_repo(name)
        row = self._version_row(repo, version_id)
        now = self.now_fn()
        prefill = self._version_doc(row, "prefill_json")
        edited = self._version_doc(row, "edited_json")
        doc = self._version_json(row, now)
        doc["prefill"] = prefill
        doc["edited"] = edited
        doc["diff"] = listing_diff(prefill, edited)
        doc["release"] = {"build_name": self.version_build_name(row), **self._release_view(repo)}
        return doc

    def _version_open(self, row: dict[str, Any]) -> None:
        if row["state"] in VERSION_CLOSED_STATES:
            raise ApiError(
                409,
                f"version #{row['id']} is {row['state']}",
                code="version_closed",
                error_code="version_closed",
                state=row["state"],
            )

    def release_version_put_listing(
        self, name: str, version_id: int, body: Any, token: TokenInfo
    ) -> dict[str, Any]:
        """`PUT …/release/versions/<id>/listing` — `{ios: {...}, android: {...}}`. 보낸 키만
        편집본에 겹친다(칸 하나씩 자동 저장); 값 `null` 은 그 키를 뺀다. 허용 키만, 문자열만, 값
        하나 ≤ 16 KB. 글자 수 상한(4000자 같은)은 저장하고 카운터가 말한다 — 스토어가 최종
        판정이다."""
        repo, _store = self._release_repo(name)
        self._need_admin(token, "editing the listing")
        row = self._version_row(repo, version_id)
        self._version_open(row)
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        unknown = sorted(set(body) - set(PLATFORMS))
        if unknown:
            raise ApiError(
                400,
                f"unknown platform(s): {', '.join(unknown)} (ios, android)",
                code="listing_key",
                error_code="listing_key",
            )
        edited = self._version_doc(row, "edited_json") or {}
        for platform in PLATFORMS:
            if platform not in body:
                continue
            part = body[platform]
            if part is None:
                edited.pop(platform, None)
                continue
            if not isinstance(part, dict):
                raise ApiError(400, f"{platform} must be an object of fields")
            bad = sorted(set(part) - set(PREFILL_KEYS[platform]))
            if bad:
                raise ApiError(
                    400,
                    f"{platform}: unknown field(s): {', '.join(bad)}",
                    code="listing_key",
                    error_code="listing_key",
                    platform=platform,
                    allowed=list(PREFILL_KEYS[platform]),
                )
            current = dict(edited.get(platform) or {})
            for key, value in part.items():
                if value is None:
                    current.pop(key, None)
                    continue
                if not isinstance(value, str):
                    raise ApiError(400, f"{platform}.{key} must be a string")
                if len(value.encode("utf-8")) > LISTING_VALUE_MAX_BYTES:
                    raise ApiError(
                        400,
                        f"{platform}.{key} is larger than {LISTING_VALUE_MAX_BYTES // 1024} KB",
                        code="listing_too_large",
                        error_code="listing_too_large",
                        platform=platform,
                        key=key,
                    )
                current[key] = value
            if current:
                edited[platform] = current
            else:
                edited.pop(platform, None)
        now = self.now_fn()
        self.store.update_version(
            row["id"],
            edited_json=json.dumps(edited, ensure_ascii=False) if edited else None,
            last_edit_at=now,
        )
        prefill = self._version_doc(row, "prefill_json")
        return {
            "id": row["id"],
            "state": row["state"],
            "edited": edited or None,
            "last_edit_at": iso(now),
            "diff": listing_diff(prefill, edited),
        }

    def release_version_diff(self, name: str, version_id: int) -> dict[str, Any]:
        """`GET …/release/versions/<id>/diff` — 편집본과 이전 문안의 차이(바뀐 필드만)."""
        repo, _store = self._release_repo(name)
        row = self._version_row(repo, version_id)
        return listing_diff(
            self._version_doc(row, "prefill_json"), self._version_doc(row, "edited_json")
        )

    def release_version_discard(
        self, name: str, version_id: int, token: TokenInfo, host: str | None
    ) -> tuple[int, dict[str, Any]]:
        """`DELETE …/release/versions/<id>` — «버리기». submitted 는 409 `version_closed`, 회차나
        심사 잡이 도는 중이면 409 `version_running`. ASC 버전이 있고 `presets.version` 이 있으면
        `mode=delete` 잡을 내고 202(잡이 0 으로 끝나면 `discarded`), 아니면 즉시 `discarded` 200.
        이미 버린 행은 200 그대로."""
        repo, _store = self._release_repo(name)
        self._need_admin(token, "discarding a version")
        row = self._version_row(repo, version_id)
        return self.discard_version(repo, row, token, host)

    def discard_version(
        self, repo: RepoConfig, row: dict[str, Any], token: TokenInfo, host: str | None
    ) -> tuple[int, dict[str, Any]]:
        """«버리기» 의 본체 — 라우트와 청소기가 같은 길을 쓴다(권한은 호출자가 봤다)."""
        profile = repo.release
        assert profile is not None
        if row["state"] == VERSION_SUBMITTED:
            raise ApiError(
                409,
                f"version #{row['id']} was submitted for review — it cannot be discarded",
                code="version_closed",
                error_code="version_closed",
                state=row["state"],
            )
        if row["state"] == VERSION_DISCARDED:
            return 200, {"id": row["id"], "job_id": None, "state": VERSION_DISCARDED}
        if row["state"] == VERSION_RUNNING:
            raise ApiError(
                409,
                f"version #{row['id']} has a round, review or upload job running — wait for it",
                code="version_running",
                error_code="version_running",
                release_id=row["release_id"],
                review_job_id=row["review_job_id"],
                upload_job_id=row["upload_job_id"],
            )
        if row["state"] == VERSION_CREATING and row["create_job_id"] is not None:
            job = self.store.get_job(row["create_job_id"])
            if job is not None and not job.is_terminal:
                raise ApiError(
                    409,
                    f"version #{row['id']} is still being created (job #{job.id})",
                    code="version_running",
                    error_code="version_running",
                    job_id=job.id,
                )
        if row["delete_job_id"] is not None:
            job = self.store.get_job(row["delete_job_id"])
            if job is not None and not job.is_terminal:
                return 202, {"id": row["id"], "job_id": job.id, "state": row["state"]}
        if row["asc_version_id"] and profile.preset_for("version"):
            self._release_gate(repo.name)
            preset = self._role_preset(repo, "version")
            inputs = {
                "mode": "delete",
                "asc_version_id": row["asc_version_id"],
                "ios_version": row["ios_version"] or "",
                "android_version": row["android_version"] or "",
            }
            _status, sub = self._release_submit(
                repo, preset, inputs, profile.default_branch, token, host
            )
            self.store.update_version(row["id"], delete_job_id=sub["job_id"], error=None)
            self.log(
                f"version: #{row['id']} {self.version_build_name(row)} deleting in the store "
                f"(job #{sub['job_id']})"
            )
            return 202, {"id": row["id"], "job_id": sub["job_id"], "state": row["state"]}
        self.store.update_version(row["id"], state=VERSION_DISCARDED)
        self.log(f"version: #{row['id']} {self.version_build_name(row)} discarded")
        return 200, {"id": row["id"], "job_id": None, "state": VERSION_DISCARDED}

    # ── 버전 ↔ plan · review · upload · start 의 `version_id` ────────────────

    def _version_for_body(
        self, repo: RepoConfig, body: dict[str, Any], *, allow_submitted: bool = False
    ) -> dict[str, Any] | None:
        """본문의 `version_id`(선택) → 행. 닫힌(submitted · discarded) 버전은 409
        `version_closed`. golive 만 `allow_submitted` 로 심사를 제출한 버전을 받는다 — 출시는
        제출 **뒤의** 일이다(M5s 결정 216). 버린 버전은 그래도 닫혀 있다."""
        vid = body.get("version_id")
        if vid is None:
            return None
        if isinstance(vid, bool) or not isinstance(vid, int) or vid < 1:
            raise ApiError(400, "version_id must be a positive integer")
        row = self._version_row(repo, vid)
        if not (allow_submitted and row["state"] == VERSION_SUBMITTED):
            self._version_open(row)
        return row

    def _version_build_name(self, body: dict[str, Any], row: dict[str, Any] | None) -> str:
        """행이 있으면 build_name 은 행의 것 — 본문이 다른 이름을 말하면 400
        `build_name_mismatch`."""
        if row is None:
            return self._build_name(body)
        name = self.version_build_name(row)
        typed = self._body_str(body, "build_name")
        if typed and typed != name:
            raise ApiError(
                400,
                f"build_name {typed!r} does not match version #{row['id']} ({name})",
                code="build_name_mismatch",
                error_code="build_name_mismatch",
                build_name=name,
            )
        return name

    def _version_inputs(
        self, preset: Preset, row: dict[str, Any] | None, inputs: dict[str, Any]
    ) -> None:
        """버전 드래프트가 붙은 review · upload 잡에 얹는 입력 둘 — 웹에서 고친 문안과 두 번째
        스토어의 버전 이름. 얹을 것이 없으면 오늘과 똑같은 입력이다."""
        listing_json = self._listing_json_input(preset, row)
        if listing_json is not None:
            inputs["listing_json"] = listing_json
        android = self._build_name_android_input(preset, row)
        if android is not None:
            inputs["build_name_android"] = android

    @staticmethod
    def _build_name_android_input(preset: Preset, row: dict[str, Any] | None) -> str | None:
        """review · upload 의 `build_name_android`(워크플랜 §11 · 계약 §2 「Two store version
        names」) — 한 회차가 두 스토어에 **서로 다른** 이름으로 나갈 때만 보낸다. 이름이 같거나
        한 스토어만 만드는 버전이면 오늘과 똑같이 `build_name` 하나다(None). 두 이름이 다른데
        프리셋이 그 입력을 모르면 409 `split_version_unsupported` — 조용히 한쪽 이름으로
        빌드하지 않는다."""
        if row is None:
            return None
        ios, android = row["ios_version"], row["android_version"]
        if not ios or not android or ios == android:
            return None
        if preset.input_spec("build_name_android") is None:
            raise ApiError(
                409,
                f"version #{row['id']} has different store version names (iOS {ios} · "
                f"Android {android}) and preset '{preset.name}' has no build_name_android input; "
                "re-run the store-connect skill to add it, or give both stores one name",
                code="split_version_unsupported",
                error_code="split_version_unsupported",
                preset=preset.name,
                ios_version=ios,
                android_version=android,
            )
        return str(android)

    def _listing_json_input(self, preset: Preset, row: dict[str, Any] | None) -> str | None:
        """review · upload 의 `listing_json` — 편집본이 있고 이전 문안과 다를 때만(edited ⊕
        prefill). 프리셋에 그 입력이 없으면 409 `listing_json_unsupported` — 편집이 조용히
        버려지지 않게."""
        if row is None:
            return None
        prefill = self._version_doc(row, "prefill_json")
        edited = self._version_doc(row, "edited_json")
        if not edited or not listing_diff(prefill, edited)["fields"]:
            return None
        if preset.input_spec("listing_json") is None:
            raise ApiError(
                409,
                f"preset '{preset.name}' has no listing_json input — the edited listing cannot "
                "be passed on; re-run the store-connect skill to add it",
                code="listing_json_unsupported",
                error_code="listing_json_unsupported",
                preset=preset.name,
            )
        return json.dumps(merged_listing(prefill, edited), ensure_ascii=False)

    def _version_link_job(self, row: dict[str, Any], job_id: int, key: str) -> None:
        """심사 · 올리기 잡을 행에 붙인다 — `editing` 이었으면 `running`(잡이 끝나면 훅이
        되돌린다). 도는 동안 «버리기» 는 409 `version_running` 이다."""
        fields: dict[str, Any] = {key: int(job_id)}
        if row["state"] == VERSION_EDITING:
            fields["state"] = VERSION_RUNNING
        self.store.update_version(row["id"], **fields)

    def _version_link_release(self, version_id: int, release_id: int) -> None:
        row = self.store.get_version(version_id)
        if row is None or row["state"] in VERSION_CLOSED_STATES:
            return
        fields: dict[str, Any] = {"release_id": int(release_id)}
        if row["state"] == VERSION_EDITING:
            fields["state"] = VERSION_RUNNING
        self.store.update_version(version_id, **fields)

    def _version_of_release(self, repo: RepoConfig, release_id: int | None) -> int | None:
        """이 회차(대장 행)에 붙은 열린 버전 — confirm · abort · retry 가 같은 버전으로 잇는다."""
        if release_id is None:
            return None
        for row in self.store.list_versions(repo.name, include_closed=False):
            if row["release_id"] == release_id:
                return row["id"]
        return None

    # ── 버전 잡 완료 훅 · 기동 복구 ─────────────────────────────────────────

    def _bundle_doc(
        self, job_id: int, bundle: dict[str, Any] | None, basename: str
    ) -> dict[str, Any] | None:
        """묶음의 `<basename>`(어디에 있든) → JSON 객체. 없거나 못 읽으면 None."""
        if bundle is None or bundle["state"] != art.READY:
            return None
        member = artifact_member(bundle.get("files") or [], basename)
        if member is None:
            return None
        try:
            doc, _error = parse_doc(self._read_artifact(job_id, member))
        except (OSError, KeyError, ValueError, tarfile.TarError):
            return None
        return doc if isinstance(doc, dict) else None

    @staticmethod
    def _version_job_error(job: Job, doc: dict[str, Any] | None) -> str:
        """행의 `error` — 잡 번호 · 상태 · 종료 코드, 계약의 코드 뜻(3 이미 있음 · 4 삭제 불가 · 2
        환경), 산출물의 `error` 문장."""
        code = job.exit_code
        head = f"job #{job.id} {job.state}" + (f" (exit {code})" if code is not None else "")
        meaning = {
            2: "environment problem",
            3: "a version with that name already exists in the store",
            4: "cannot be deleted — the version was submitted in the store",
        }.get(code if isinstance(code, int) else -1)
        text = doc.get("error") if doc else None
        text = text.strip() if isinstance(text, str) and text.strip() else None
        return " — ".join(p for p in (head, meaning, text) if p)

    def _version_job_finished(self, job: Job) -> None:
        """잡 완료 훅 — 이 잡을 만들기 · 지우기 · 심사로 링크한 버전 행을 갱신한다. 묶음이 아직
        오는 중이면(원격 워커) `artifacts_changed` 때 다시 온다. 잡 경로를 절대 깨지 않는다."""
        try:
            row = self.store.version_for_job(job.id)
            if row is None:
                return
            bundle = self.store.get_bundle(job.id)
            if bundle is not None and bundle["state"] in ART_IN_TRANSIT:
                return
            if row["create_job_id"] == job.id and row["state"] == VERSION_CREATING:
                self._version_create_finished(row, job, bundle)
            elif (
                row["delete_job_id"] == job.id
                and row["state"] not in VERSION_CLOSED_STATES
                and row["error"] is None
            ):
                self._version_delete_finished(row, job, bundle)
            elif row["review_job_id"] == job.id and row["state"] == VERSION_RUNNING:
                self._version_review_finished(row, job)
            elif row["upload_job_id"] == job.id and row["state"] == VERSION_RUNNING:
                self._version_upload_finished(row, job)
        except Exception as e:  # noqa: BLE001 — 훅의 사고가 잡 경로를 막으면 안 된다
            self.log(f"version: hook for job #{job.id} failed: {_safe(_error_text(e))}")

    def _version_create_finished(
        self, row: dict[str, Any], job: Job, bundle: dict[str, Any] | None
    ) -> None:
        version = self._bundle_doc(job.id, bundle, "version.json")
        prefill = self._bundle_doc(job.id, bundle, "prefill.json")
        name = self.version_build_name(row)
        if job.state == SUCCEEDED and job.exit_code == 0 and version is not None:
            ios = version.get("ios") if isinstance(version.get("ios"), dict) else {}
            asc = ios.get("asc_version_id")
            asc = asc.strip() if isinstance(asc, str) and asc.strip() else None
            self.store.update_version(
                row["id"],
                state=VERSION_EDITING,
                asc_version_id=asc,
                prefill_json=json.dumps(prefill, ensure_ascii=False) if prefill else None,
                error=None,
            )
            self.log(f"version: #{row['id']} {name} created (job #{job.id}, asc {asc or '—'})")
            return
        error = self._version_job_error(job, version)
        self.store.update_version(row["id"], state=VERSION_FAILED, error=error)
        self.log(f"version: #{row['id']} {name} failed — {error}")

    def _version_delete_finished(
        self, row: dict[str, Any], job: Job, bundle: dict[str, Any] | None
    ) -> None:
        name = self.version_build_name(row)
        if job.state == SUCCEEDED and job.exit_code == 0:
            self.store.update_version(row["id"], state=VERSION_DISCARDED, error=None)
            self.log(f"version: #{row['id']} {name} discarded (job #{job.id})")
            return
        error = self._version_job_error(job, self._bundle_doc(job.id, bundle, "version.json"))
        fields: dict[str, Any] = {"error": error}
        if row["state"] == VERSION_CREATING:
            fields["state"] = VERSION_EDITING
        self.store.update_version(row["id"], **fields)
        self.log(f"version: #{row['id']} {name} not deleted — {error}")

    def _version_review_finished(self, row: dict[str, Any], job: Job) -> None:
        """심사 잡이 끝났다 — submit 이 성공했으면 `submitted`(닫힌 상태라 더 못 버린다), 아니면
        내려놓기 판정(`_version_settle`)에 맡긴다."""
        submitted = (
            job.state == SUCCEEDED and job.exit_code == 0 and job.inputs.get("mode") == "submit"
        )
        if submitted:
            self.store.update_version(row["id"], state=VERSION_SUBMITTED)
            self.log(
                f"version: #{row['id']} review job #{job.id} {job.state} → {VERSION_SUBMITTED}"
            )
            return
        self._version_settle(row, f"review job #{job.id} {job.state}")

    def _version_upload_finished(self, row: dict[str, Any], job: Job) -> None:
        """올리기 잡이 끝났다(§14-2) — 어떻게 끝났든 이 잡은 더 이상 행을 붙잡지 않는다. 스토어에
        무엇이 올라갔는지는 이 잡의 `upload.json` 이 말하고, 행의 상태가 말하는 것은 «지금 이
        드래프트로 되돌릴 수 없는 일이 도는 중인가» 뿐이다."""
        self._version_settle(row, f"upload job #{job.id} {job.state}")

    def _version_busy(self, row: dict[str, Any]) -> str | None:
        """이 버전으로 **지금 도는 것** 하나의 이름 — 심사 잡 · 올리기 잡 · 드라이버 회차. 없으면
        None. 행이 `running` 인 이유이자 «버리기» 가 409 인 이유다.

        붙잡은 것이 사라졌을 때 행이 영영 `running` 으로 남지 않게: 잡 행이 없어졌으면(보존 정리)
        붙잡은 것이 아니고, 프로세스가 죽은 회차는 `reconcile` 이 **먼저 닫는다**. 그래서 판정은
        언제나 «지금 살아 있는 것» 이지 «한때 붙였던 것» 이 아니다."""
        for key in ("review_job_id", "upload_job_id"):
            job = self.store.get_job(row[key]) if row[key] else None
            if job is not None and not job.is_terminal:
                return f"job #{job.id}"
        if row["release_id"] is not None:
            self.driver.reconcile(row["repo"], data_dir=self.config.data_dir)
            live = self.driver.running(row["repo"])
            if live is not None and live["id"] == row["release_id"]:
                return f"round #{row['release_id']}"
        return None

    def _version_settle(self, row: dict[str, Any], what: str) -> None:
        """끝난 것 하나(`what`)를 보고 행을 `editing` 으로 내려놓는다 — 이 버전으로 **다른 것이**
        아직 돌고 있으면 `running` 그대로 둔다. 내려놓는 것은 마지막에 끝나는 쪽이다.

        스토어에 쓰는 일이 하나라도 도는 동안 «버리기» 가 열려서는 안 된다(§14-2). 회차가 도는
        중에 손으로 낸 올리기 · 심사 잡이 **먼저** 끝나면, 예전에는 그 훅이 행을 곧바로 `editing`
        으로 내려 회차가 아직 스토어에 올리는 중인 버전을 버릴 수 있었다. 잡 훅도 회차 훅도 이
        한 자리를 쓴다."""
        busy = self._version_busy(row)
        if busy is not None:
            self.log(f"version: #{row['id']} {what} — {busy} is still running, the row waits")
            return
        self.store.update_version(row["id"], state=VERSION_EDITING)
        self.log(f"version: #{row['id']} {what} → {VERSION_EDITING}")

    def recover_versions_on_start(self) -> None:
        """서버 재시작 복구(워크플랜 §2.3) — `creating` 인데 잡이 이미 끝났으면 완료 훅을 다시
        적용하고, `running` 인데 심사 잡도 회차도 없으면 `editing` 으로."""
        for row in self.store.list_versions():
            try:
                self._recover_version(row)
            except Exception as e:  # noqa: BLE001 — 한 행의 사고가 기동을 막으면 안 된다
                self.log(f"version: recovery of #{row['id']} failed: {_safe(_error_text(e))}")

    def _recover_version(self, row: dict[str, Any]) -> None:
        if row["state"] in VERSION_CLOSED_STATES:
            return
        for key in ("create_job_id", "delete_job_id", "review_job_id", "upload_job_id"):
            job_id = row[key]
            if job_id is None:
                continue
            job = self.store.get_job(job_id)
            if job is None:
                if key == "create_job_id" and row["state"] == VERSION_CREATING:
                    error = f"create job #{job_id} is gone"
                    self.store.update_version(row["id"], state=VERSION_FAILED, error=error)
                    self.log(f"version: #{row['id']} failed on restart — {error}")
                continue
            if job.is_terminal:
                self._version_job_finished(job)
        row = self.store.get_version(row["id"]) or row
        if row["state"] != VERSION_RUNNING:
            return
        if self._version_busy(row) is not None:
            return  # 아직 도는 중이다 — 붙잡은 채로 둔다(§14-2)
        self.store.update_version(row["id"], state=VERSION_EDITING)
        self.log(f"version: #{row['id']} was running with nothing running → editing")

    # ── 문안 미리보기 · GitHub · 드라이버 — default_branch 체크아웃 위에서 ──

    def _checkout_lock(self, key: str) -> threading.Lock:
        with self._checkout_guard:
            return self._checkout_locks.setdefault(key, threading.Lock())

    def _branch_checkout(
        self, repo: RepoConfig, area: str, ref: str | None = None
    ) -> tuple[Path, str]:
        """`<data_dir>/<area>/<repo>/checkout` — 미러의 `ref`(없으면 default_branch)를 detached
        로. 브랜치 sha 가 바뀌었을 때만 다시 만든다. 미러가 없거나 브랜치가 없으면 409
        `mirror_missing`."""
        profile = repo.release
        assert profile is not None
        branch = ref or profile.default_branch
        mirror = self._mirror(repo)
        sha = ref_sha(mirror, branch)
        if sha is None:
            raise ApiError(
                409,
                f"the mirror has no branch '{branch}' — fetch the repository first",
                code="mirror_missing",
                error_code="mirror_missing",
            )
        root = self.config.data_dir / area / repo.name
        workspace = root / "checkout"
        stamp = root / "checkout.sha"
        with self._checkout_lock(f"{area}/{repo.name}"):
            try:
                current = stamp.read_text(encoding="ascii").strip()
            except OSError:
                current = ""
            if current == sha and (workspace / ".git").exists():
                return workspace, sha
            shutil.rmtree(workspace, ignore_errors=True)
            with contextlib.suppress(OSError):
                stamp.unlink()
            try:
                checkout(
                    mirror, workspace, sha, timeout=self.config.server.git_fetch_timeout_seconds
                )
            except GitError as e:
                shutil.rmtree(workspace, ignore_errors=True)
                raise ApiError(
                    502,
                    f"checkout of {branch} failed: {_safe(str(e))[-60:]}",
                    code="checkout_failed",
                    error_code="checkout_failed",
                ) from e
            root.mkdir(parents=True, exist_ok=True)
            stamp.write_text(sha, encoding="ascii")
        return workspace, sha

    def _run_listing(
        self, argv: tuple[str, ...] | list[str], cwd: Path, env: dict[str, str]
    ) -> tuple[list[str], int | None, str | None]:
        """문안 명령 하나 — 20초 · stdout 64 KB. (줄들, 종료 코드, 오류)."""
        if not argv:
            return [], None, None
        try:
            proc = subprocess.run(
                list(argv),
                cwd=str(cwd),
                env={**base_env(), **env},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=LISTING_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return [], None, f"{argv[0]} did not finish within {LISTING_TIMEOUT:g}s"
        except OSError as e:
            return [], None, f"{argv[0]} could not start: {type(e).__name__}"
        out = proc.stdout[:LISTING_MAX_BYTES].decode("utf-8", errors="replace").splitlines()
        error = None
        if proc.returncode != 0:
            tail = proc.stderr[-2048:].decode("utf-8", errors="replace").strip().splitlines()
            error = f"{argv[0]} exited {proc.returncode}" + (f": {tail[-1]}" if tail else "")
        return out, proc.returncode, error

    def _screenshots(self, workspace: Path, globs: tuple[str, ...]) -> list[Path]:
        found: list[Path] = []
        for pattern in globs:
            if pattern.startswith("/") or ".." in Path(pattern).parts:
                continue
            for p in sorted(workspace.glob(pattern)):
                if p.is_file() and p not in found and ".git" not in p.relative_to(workspace).parts:
                    found.append(p)
                if len(found) >= LISTING_MAX_SCREENSHOTS:
                    return found
        return found

    def release_listing(self, name: str, build_name: str | None = None) -> dict[str, Any]:
        """`GET …/release/listing` — 프로파일의 preview · diff 를 체크아웃에서 돌리고 문안 파일과
        스크린샷을 센다. 설정에 listing 이 없으면 `{"configured": false}`.

        같은 답을 `LISTING_CACHE_TTL` 초 동안 기억한다(§14-1): 키는 (저장소, 체크아웃 sha,
        build_name) 이라 **다른 sha 의 답은 절대 나가지 않고**, 미러가 움직이면 그 저장소의 옛
        기억은 버린다. 명령 둘을 그 사이 다시 돌리지 않는 것뿐이고, 미러를 읽어 sha 를 확인하는
        일은 요청마다 그대로 한다.
        """
        repo, store = self._release_repo(name)
        profile = repo.release
        assert profile is not None
        listing = profile.listing
        if listing is None:
            return {"configured": False}
        errors: list[str] = []
        try:
            workspace, sha = self._branch_checkout(repo, "listing", listing.ref)
        except ApiError as e:
            # 미러가 없으면 sha 가 없다 — 기억할 것도 없다(다음 fetch 가 답을 바꾼다)
            return {
                "configured": True,
                "sha": None,
                "preview": [],
                "diff": [],
                "release_notes": None,
                "screenshots": [],
                "errors": [e.message],
            }
        key = (repo.name, sha, build_name or "")
        cached = self._listing_cached(key, listing)
        if cached is not None:
            return cached
        env = self._repo_env(store)
        preview, _rc, err = self._run_listing(listing.preview, workspace, env)
        if err:
            errors.append(err)
        diff, _rc, err = self._run_listing(listing.diff, workspace, env)
        if err:
            errors.append(err)
        notes = None
        if listing.release_notes:
            pattern = listing.release_notes.replace("{version}", build_name or "*")
            candidates = [p for p in sorted(workspace.glob(pattern)) if p.is_file()]
            if candidates:
                rel = candidates[0].relative_to(workspace).as_posix()
                try:
                    text = (
                        candidates[0]
                        .read_bytes()[:LISTING_MAX_BYTES]
                        .decode("utf-8", errors="replace")
                    )
                    notes = {"path": rel, "text": text}
                except OSError as e:
                    errors.append(f"release notes {rel}: {type(e).__name__}")
        shots = [
            {
                "path": p.relative_to(workspace).as_posix(),
                "bytes": p.stat().st_size,
                "width": None,
                "height": None,
            }
            for p in self._screenshots(workspace, listing.screenshots)
        ]
        doc = {
            "configured": True,
            "sha": sha,
            "preview": preview,
            "diff": diff,
            "release_notes": notes,
            "screenshots": shots,
            "errors": errors,
        }
        self._listing_remember(key, listing, doc)
        return doc

    def _listing_cached(self, key: _ListingKey, listing: ReleaseListing) -> dict[str, Any] | None:
        """기억해 둔 답, 없으면 None. 미러가 움직였으면(같은 저장소 · 다른 sha) 그 저장소의 기억을
        통째로 버린다 — 옛 sha 의 답이 남아 있을 자리가 없다. 프로파일의 listing 절이 바뀌었을
        때도 버린다: 그 답은 다른 명령이 낸 것이다."""
        now = time.monotonic()
        with self._listing_cache_guard:
            for stale in [
                k
                for k, (until, _cfg, _doc) in self._listing_cache.items()
                if until <= now or (k[0] == key[0] and k[1] != key[1])
            ]:
                del self._listing_cache[stale]
            found = self._listing_cache.get(key)
            if found is None or found[1] != listing:
                return None
            return dict(found[2])

    def _listing_remember(
        self, key: _ListingKey, listing: ReleaseListing, doc: dict[str, Any]
    ) -> None:
        with self._listing_cache_guard:
            self._listing_cache[key] = (time.monotonic() + LISTING_CACHE_TTL, listing, dict(doc))

    def release_listing_file(self, name: str, rel: str | None) -> tuple[bytes, str]:
        """`GET …/release/listing/file?path=` — 스크린샷 글롭에 맞는 파일만, 이미지 타입만,
        5 MB 까지."""
        repo, _store = self._release_repo(name)
        profile = repo.release
        assert profile is not None
        if profile.listing is None or not profile.listing.screenshots:
            raise ApiError(404, "no screenshots in the listing profile")
        if not rel or rel.startswith("/") or "\\" in rel or ".." in rel.split("/"):
            raise ApiError(400, "path must be a relative path inside the checkout")
        workspace, _sha = self._branch_checkout(repo, "listing", profile.listing.ref)
        if not any(fnmatch.fnmatchcase(rel, g) for g in profile.listing.screenshots):
            raise ApiError(404, "path does not match a screenshots glob")
        path = workspace / rel
        ctype, _enc = mimetypes.guess_type(rel)
        if not ctype or not ctype.startswith("image/"):
            raise ApiError(404, "not an image")
        try:
            size = path.stat().st_size
            if not path.is_file():
                raise ApiError(404, "no such file")
            if size > LISTING_FILE_MAX_BYTES:
                raise ApiError(413, f"file larger than {LISTING_FILE_MAX_BYTES} bytes")
            return path.read_bytes(), ctype
        except OSError:
            raise ApiError(404, "no such file") from None

    def release_listing_validate(self, name: str, body: Any) -> dict[str, Any]:
        """`POST …/release/listing/validate` — `{version}` · `{build}` 를 본문 값으로 바꿔
        돌린다."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, store = self._release_gate(name)
        profile = repo.release
        assert profile is not None
        if profile.listing is None or not profile.listing.validate:
            raise ApiError(409, "no listing.validate command in the profile", code="not_configured")
        build_name = self._build_name(body)
        build = self._body_str(body, "build", default="") or ""
        if build and not build.strip().isdigit():
            raise ApiError(400, "build must be a build number")
        workspace, _sha = self._branch_checkout(repo, "listing", profile.listing.ref)
        argv = [
            a.replace("{version}", build_name).replace("{build}", build.strip())
            for a in profile.listing.validate
        ]
        lines, rc, err = self._run_listing(argv, workspace, self._repo_env(store))
        out: dict[str, Any] = {"ok": rc == 0, "lines": lines, "exit": rc}
        if err:
            out["error"] = err
        return out

    def release_github(self, name: str) -> dict[str, Any]:
        """`GET …/release/github` — 미러에서만: default_branch 의 최근 5 커밋과 태그 접두사의
        최근 5 태그. `prs` 는 이 빌드에서 null(다음: GH_TOKEN 비밀로)."""
        repo, _store = self._release_repo(name)
        profile = repo.release
        assert profile is not None
        mirror = self._mirror(repo)
        prefix = profile.tag.split("{", 1)[0]
        return {
            "log": branch_log(mirror, profile.default_branch, 5),
            "tags": tags_matching(mirror, prefix, 5),
            "prs": None,
        }

    # ── 드라이버 (계약 「Driver」) ────────────────────────────────────────────

    def _driver_repo(self, name: str) -> tuple[RepoConfig, SecretStore, str]:
        repo, store = self._release_gate(name)
        profile = repo.release
        assert profile is not None
        if not profile.driver:
            raise ApiError(
                409, "no driver in the release profile", code="no_driver", error_code="no_driver"
            )
        return repo, store, profile.driver

    def _driver_checkout(self, repo: RepoConfig, driver: str) -> tuple[Path, Path, str]:
        """대장 스크립트가 있는 체크아웃 — (작업 폴더, 스크립트 경로, 체크아웃 sha).
        sha 는 `--status` 의 짧은 기억이 키로 쓴다(§17-4)."""
        workspace, sha = self._branch_checkout(repo, "driver")
        path = workspace / driver
        if not path.is_file() or not path.stat().st_mode & 0o111:
            raise ApiError(
                409,
                f"driver '{driver}' is not an executable file in the checkout",
                code="driver_missing",
                error_code="driver_missing",
            )
        return workspace, path, sha

    def _no_running_release(self, repo: RepoConfig) -> None:
        row = self.driver.running(repo.name)
        if row is not None:
            raise ApiError(
                409,
                f"a release is already running (#{row['id']} {row['build_name']}, "
                f"pid {row['pid']})",
                code="release_running",
                error_code="release_running",
                release_id=row["id"],
            )

    def _driver_knows_version_stage(
        self, repo: RepoConfig, store: SecretStore, path: Path, workspace: Path
    ) -> bool:
        """이 드라이버가 `V` 단계를 아는가 — `--status` 의 `stages:` 줄로만 판단한다(계약 §5).

        모르는 드라이버에 `--version-id` 를 주면 `unknown argument` 와 exit 2 로 죽고, exit 2 는
        이미 «빌드 번호가 필요하다»·«환경 막힘» 을 뜻해 그 회차가 왜 죽었는지 아무도 모른다.
        그래서 읽기 전용인 `--status` 를 먼저 물어보고, 모른다고 하면 옛 방식(`--build-name` 만)
        으로 부른다. 이름은 이미 서버가 버전 행에서 정해 뒀으니 회차는 그대로 돈다.
        """
        lines, err = self.driver.status(path, workspace, self._repo_env(store))
        if knows_version_stage(lines):
            return True
        self.log(
            f"driver: {repo.name} does not advertise the V stage"
            f"{f' ({err})' if err else ''} — running it without --version-id"
        )
        return False

    def _spawn_driver(
        self,
        repo: RepoConfig,
        store: SecretStore,
        driver: str,
        token: TokenInfo,
        host: str | None,
        **kw: Any,
    ) -> dict[str, Any]:
        self._no_running_release(repo)
        workspace, path, _sha = self._driver_checkout(repo, driver)
        # 회차는 버전 드래프트에 그대로 붙는다(`version_id`). 드라이버가 `V` 단계를 모르면
        # **명령줄의 `--version-id` 만** 뺀다 — 이름은 이미 행에서 정해 뒀으니 옛길로 잘 돈다.
        version_id = kw.get("version_id")
        if version_id is not None and not self._driver_knows_version_stage(
            repo, store, path, workspace
        ):
            kw["version_id"] = None
        # 띄우기와 붙이기 사이에 이 회차의 종료 훅이 끼어들지 못하게 잠근다(`_round_link_lock`)
        with self._round_link_lock:
            try:
                row = self.driver.spawn(
                    data_dir=self.config.data_dir,
                    repo=repo.name,
                    driver=path,
                    checkout=workspace,
                    started_by=token.name,
                    env=self._repo_env(store),
                    server_url=self.base_url(host),
                    **kw,
                )
            except OSError as e:
                raise ApiError(
                    502, f"driver could not start: {type(e).__name__}", code="driver_failed"
                ) from e
            if version_id is not None:
                self._version_link_release(int(version_id), row["id"])
        return {"release_id": row["id"], "pid": row["pid"], "build_name": row["build_name"]}

    def release_start(
        self, name: str, body: Any, token: TokenInfo, host: str | None
    ) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, store, driver = self._driver_repo(name)
        row = self._version_for_body(repo, body)
        build_name = self._version_build_name(body, row)
        track = self._body_str(body, "android_track")
        if track is not None and not _TRACK_RE.match(track):
            raise ApiError(400, "android_track must be a plain track name")
        dry_run = body.get("dry_run", False)
        if not isinstance(dry_run, bool):
            raise ApiError(400, "dry_run must be true or false")
        return self._spawn_driver(
            repo,
            store,
            driver,
            token,
            host,
            build_name=build_name,
            kind=KIND_START,
            android_track=track,
            dry_run=dry_run,
            auto_n=self._auto_n(body),
            version_id=row["id"] if row is not None else None,
        )

    @staticmethod
    def _auto_n(body: dict[str, Any]) -> bool:
        """`build_number: "auto"` — «빌드 번호 자동»: 드라이버가 exit 2 로 번호를 물으면 서버가
        로그의 `plan: N` 을 그대로 확인해 이어 달린다. 그 밖의 값은 400 — 시작 때는 번호를 받지
        않는다."""
        mode = body.get("build_number")
        if mode is None:
            return False
        if isinstance(mode, str) and mode.strip().lower() == AUTO_BUILD_NUMBER:
            return True
        raise ApiError(400, 'build_number at start must be "auto" or absent')

    def _driver_exited(self, row: dict[str, Any]) -> None:
        """드라이버 실행이 끝난 뒤(감시 스레드). «자동» 으로 시작한 start · retry 가 exit 2 로
        번호를 물었으면 로그의 마지막 `plan: N` 을 `--confirm-build-number` 로 이어 준다. 번호가
        없으면 사람 차례 그대로 둔다. confirm 이 또 2 로 끝나면 잇지 않는다(무한 되풀이 방지).
        이 회차가 버전 드래프트의 것이면 이어진 회차로 옮기거나, 끝났으니 `editing` 으로
        되돌린다.

        띄운 쪽이 이 회차를 버전에 다 붙인 뒤에 판정한다(`_round_link_lock`). 그 전에 보면 붙은
        버전이 없다고 읽고 지나가 행이 `running` 에 남는다."""
        with self._round_link_lock:
            self._driver_exited_locked(row)

    def _driver_exited_locked(self, row: dict[str, Any]) -> None:
        linked = self.store.version_for_release(row["id"])
        version_id = linked["id"] if linked is not None else None
        continued = self._auto_confirm(row, version_id)
        if linked is None:
            return
        if continued is not None:
            self.store.update_version(linked["id"], release_id=continued)
        else:
            # 회차는 대장에 이미 닫혀 있다(`_finish` → `on_exit`). 그래도 이 버전으로 손으로 낸
            # 올리기 · 심사 잡이 아직 돌 수 있으니 같은 자리에서 판정한다.
            self._version_settle(linked, f"round #{row['id']} ended")

    def _auto_confirm(self, row: dict[str, Any], version_id: int | None) -> int | None:
        """«빌드 번호 자동» 의 이어 달리기 — 새 confirm 회차의 번호, 잇지 않으면 None."""
        if row.get("exit_code") != 2 or not row.get("auto_n"):
            return None
        if row.get("kind") not in (KIND_START, KIND_RETRY):
            return None
        n = plan_n(Path(row["log_path"]))
        if n is None:
            self.log(f"driver: #{row['id']} auto build number — no plan: N line, a person's turn")
            return None
        repo = self.config.repo(row["repo"])
        profile = repo.release if repo is not None else None
        if repo is None or profile is None or not profile.driver:
            return None
        store = store_for(self.config, repo.name)
        if store is None:
            return None
        token = TokenInfo(f"{row['started_by']} (auto)", True, self.now_fn())
        try:
            res = self._spawn_driver(
                repo,
                store,
                profile.driver,
                token,
                None,
                build_name=row["build_name"],
                kind=KIND_CONFIRM,
                android_track=row["android_track"],
                dry_run=bool(row["dry_run"]),
                confirm_n=n,
                auto_n=True,
                version_id=version_id,
            )
        except ApiError as e:
            self.log(f"driver: #{row['id']} auto build number {n} not confirmed: {e.message}")
            return None
        self.log(f"driver: #{row['id']} auto build number {n} → confirm #{res['release_id']}")
        return int(res["release_id"])

    def release_confirm(
        self, name: str, body: Any, token: TokenInfo, host: str | None
    ) -> dict[str, Any]:
        """`POST …/release/confirm` — 로그의 마지막 `plan: N = <n>` 과 사람이 친 번호가 같을 때만
        `--confirm-build-number N` 으로 다시 돌린다. 서버는 번호를 전달만 한다."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, store, driver = self._driver_repo(name)
        build_name = self._build_name(body)
        typed = self._body_str(body, "build_number", default="") or ""
        last = self.store.latest_release(repo.name, build_name)
        if last is None:
            raise ApiError(
                409,
                f"no driver run for build {build_name} — start it first",
                code="release_required",
                error_code="release_required",
            )
        shown = plan_n(Path(last["log_path"]))
        resolved = resolve_build_number(typed, shown)
        if resolved is None:
            raise ApiError(
                409,
                "build_number does not match the driver's plan: N line "
                '(a number the log shows, or "auto")',
                code="build_number_mismatch",
                error_code="build_number_mismatch",
            )
        return self._spawn_driver(
            repo,
            store,
            driver,
            token,
            host,
            build_name=build_name,
            kind=KIND_CONFIRM,
            android_track=last["android_track"],
            dry_run=last["dry_run"],
            confirm_n=resolved,
            auto_n=bool(last.get("auto_n")),
            version_id=self._version_of_release(repo, last["id"]),
        )

    def release_abort_or_retry(
        self, name: str, body: Any, token: TokenInfo, host: str | None, *, kind: str
    ) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        repo, store, driver = self._driver_repo(name)
        if "build_name" in body:
            build_name = self._build_name(body)
        else:
            last = self.store.latest_release(repo.name)
            if last is None:
                raise ApiError(
                    409,
                    "no driver run to act on — start one first",
                    code="release_required",
                    error_code="release_required",
                )
            build_name = last["build_name"]
        prev = self.store.latest_release(repo.name, build_name)
        return self._spawn_driver(
            repo,
            store,
            driver,
            token,
            host,
            build_name=build_name,
            kind=kind,
            android_track=prev["android_track"] if prev else None,
            dry_run=bool(prev["dry_run"]) if prev else False,
            auto_n=bool(prev.get("auto_n")) if prev else False,
            version_id=self._version_of_release(repo, prev["id"]) if prev else None,
        )

    def release_driver_view(self, name: str) -> dict[str, Any]:
        """`GET …/release/driver` — 대장의 최근 실행 · 로그 끝 · `plan: N` · `--status`
        (10초 동기)."""
        repo, store = self._release_repo(name)
        profile = repo.release
        assert profile is not None
        if not profile.driver:
            return {"configured": False}
        self.driver.reconcile(repo.name, data_dir=self.config.data_dir)
        row = self.store.latest_release(repo.name)
        mask = masker(store.mask_values())
        doc: dict[str, Any] = {
            "configured": True,
            "running": False,
            "release_id": None,
            "kind": None,
            "build_name": None,
            "started_at": None,
            "started_by": None,
            "pid": None,
            "exit_code": None,
            "confirmed_n": None,
            "auto_n": False,
            "log_tail": [],
            "plan_n": None,
            "status": None,
            "status_error": None,
            "stages": None,
            "knows_version_stage": False,
        }
        if row is not None:
            log_file = Path(row["log_path"])
            doc.update(
                {
                    "running": row["finished_at"] is None and pid_alive(row["pid"]),
                    "release_id": row["id"],
                    "kind": row["kind"],
                    "build_name": row["build_name"],
                    "started_at": iso(row["started_at"]),
                    "started_by": row["started_by"],
                    "pid": row["pid"],
                    "exit_code": row["exit_code"],
                    "confirmed_n": row["confirmed_n"],
                    "auto_n": bool(row.get("auto_n")),
                    "log_tail": log_tail(log_file, mask),
                    "plan_n": plan_n(log_file),
                }
            )
        try:
            workspace, path, sha = self._driver_checkout(repo, profile.driver)
        except ApiError as e:
            doc["status_error"] = e.message
            return doc
        build_name = row["build_name"] if row is not None else None
        if not build_name:
            plan = self._release_view(repo)["plan"]
            build_name = plan.get("build_name") if plan else None
        # `--status` 하나만 짧게 기억한다(§17-4). 키에 회차 id · 도는 중인가 · 종료 코드가 들어
        # 있어, 회차가 바뀌거나 끝나는 순간 옛 답은 더 이상 꺼내지지 않는다 — 기억이 그것이
        # 말하는 것보다 오래 살아남지 못한다. 나머지(행 · 로그 끝 · plan N)는 매번 새로 읽는다.
        key: _DriverStatusKey = (
            repo.name,
            sha,
            build_name or "",
            doc["release_id"],
            bool(doc["running"]),
            doc["exit_code"],
        )
        found = self._driver_status_cached(key)
        if found is None:
            lines, err = self.driver.status(
                path, workspace, self._repo_env(store), build_name=build_name or None
            )
            self._driver_status_remember(key, lines, err)
        else:
            lines, err = found
        doc["status"] = lines
        doc["status_error"] = err
        # 능력 신호(계약 §5): `--status` 의 `stages:` 줄. `V` 가 없으면 이 드라이버는 버전 단계를
        # 모르고, 서버는 `--version-id` 를 주지 않는다 — 화면은 «스킬을 다시 돌리라» 고 말한다.
        doc["stages"] = driver_stages(lines)
        doc["knows_version_stage"] = knows_version_stage(lines)
        return doc

    def _driver_status_cached(
        self, key: _DriverStatusKey
    ) -> tuple[list[str] | None, str | None] | None:
        """기억해 둔 `--status`, 없으면 None. 만료된 것과 **같은 저장소의 다른 회차** 는 함께
        버린다 — 회차가 넘어가면 그 전 답이 남아 있을 자리가 없다."""
        now = time.monotonic()
        with self._driver_status_guard:
            for stale in [
                k
                for k, (until, _lines, _err) in self._driver_status_cache.items()
                if until <= now or (k[0] == key[0] and k[3] != key[3])
            ]:
                del self._driver_status_cache[stale]
            found = self._driver_status_cache.get(key)
            if found is None:
                return None
            return (list(found[1]) if found[1] is not None else None), found[2]

    def _driver_status_remember(
        self, key: _DriverStatusKey, lines: list[str] | None, err: str | None
    ) -> None:
        with self._driver_status_guard:
            self._driver_status_cache[key] = (
                time.monotonic() + DRIVER_STATUS_CACHE_TTL,
                list(lines) if lines is not None else None,
                err,
            )

    def mask_for_preset(self, preset_name: str) -> tuple[bytes, ...]:
        """원격 워커가 올리는 로그도 같은 규칙으로 지운다 — 값은 서버의 비밀 폴더에 있다."""
        preset = self.config.preset(preset_name)
        if preset is None or not preset.repo:
            return ()
        store = store_for(self.config, preset.repo)
        return store.mask_values() if store is not None else ()

    # ── 잡 산출물 (M5e) ─────────────────────────────────────────────────────

    def artifacts_dir(self, job_id: int) -> Path:
        return self.config.data_dir / "artifacts" / str(int(job_id))

    def artifact_state(self, job: Job, row: dict[str, Any] | None) -> str:
        """행이 없을 때의 상태는 **파생**이다(명세 §9).

        글롭을 선언하지 않은 프리셋은 `disabled` · 아직 안 끝난 잡은 `pending` · 끝났는데 아무
        보고가 없으면 `unknown` 이다. **`empty` 로 소급하지 않는다** — 모르는 것과 없는 것은 다르다.
        """
        if row is not None:
            return str(row["state"])
        preset = self.config.preset(job.preset)
        if preset is not None and not preset.artifacts:
            return art.DISABLED
        if not job.is_terminal:
            return art.PENDING
        return art.UNKNOWN

    def artifacts_public(self, job: Job) -> dict[str, Any]:
        """잡 JSON·상태 문서에 더하는 객체. 경로는 절대 안 싣는다(§10)."""
        try:
            row = self.store.get_bundle(job.id)
        except Exception:  # noqa: BLE001 — 산출물 조회 실패가 상태 전체를 막으면 안 된다
            row = None
        return artifacts_json(row, self.artifact_state(job, row))

    def job_storage(self) -> dict[str, Any]:
        """부피 회계(M5g §5.1). 청소기가 **마지막에 잰 값**을 쓴다 — 상태 요청이 디스크를 훑지
        않는다. 실패해도 상태 문서를 막지 않는다."""
        if self.retention is None:
            return Janitor(self.store, self.config, now_fn=self.now_fn).storage(self.now_fn())
        try:
            return self.retention.storage(self.now_fn())
        except Exception as e:  # noqa: BLE001
            return {"error_code": _error_code(e)}

    def gc(self, body: Any) -> dict[str, Any]:
        """`POST /gc`(admin). 청소기와 **같은 계획 함수**를 돌린다(§5.5).

        보장되는 것은 「같은 입력에 같은 판정」이지 「보여준 것과 실제가 같다」가 아니다 — 두
        요청 사이에 잡이 끝나고 디렉터리가 생긴다.
        """
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        unknown = set(body) - {"dry_run"}
        if unknown:
            raise ApiError(400, f"unknown key '{sorted(unknown)[0]}'")
        dry_run = body.get("dry_run", False)
        if not isinstance(dry_run, bool):  # "false" 는 참이 아니라 오류다
            raise ApiError(400, "dry_run must be true or false")
        if self.retention is None:
            raise ApiError(503, "retention is not running")
        # `storage_before`·`storage_after` 는 청소기가 같은 락 안에서 낸다 — 계획이 잰 스냅샷과
        # 지운 뒤 다시 잰 값이다. 여기서 먼저 읽으면 **직전** 측정값(기동 직후 0 B)이 된다(B3).
        now = self.now_fn()
        report = self.retention.gc_report(now, dry_run=dry_run)
        if dry_run:
            # 보관함 한 줄(M5p §5.4) — 다음 청소 회차가 할 일의 수. `rcm gc` 는 보관함을 안
            # 건드린다. 계획을 못 세우면 키를 빼서 CLI 가 0 으로 그리지 않게 한다(P3 격리 검증 D2)
            try:
                plan = self.retention.plan_shelf(now)
                report["shelf"] = {
                    "to_stale": len(plan.to_stale),
                    "to_delete": len(plan.to_delete),
                }
            except Exception as e:  # noqa: BLE001 — 보관함 계획이 부피 계획을 망치면 안 된다
                self.log(f"gc: shelf plan failed: {type(e).__name__}")
        return report

    def artifact_storage(self) -> dict[str, Any]:
        """서버 전체 회계(§10). 실패해도 상태 문서를 막지 않는다."""
        try:
            stored, reserved = self.store.bundle_storage_totals()
            error_code = None
        except Exception as e:  # noqa: BLE001
            stored = reserved = None
            error_code = _error_code(e)
        # ⚠️ 청소기의 속성 이름은 `retention` 이다. 예전에 여기서 `getattr(self, "janitor")` 로
        # 찾는 바람에 이 값이 **언제나 null** 이었다(M5g §3.1 A).
        last = self.retention.last_sweep_at if self.retention is not None else None
        return {
            "stored_bytes": stored,
            "reserved_bytes": reserved,
            "limit_bytes": self.config.server.artifact_storage_max_bytes,
            "last_sweep_at": iso(last),
            "error_code": error_code,
        }

    def _artifact_job(self, job_id: int, token: TokenInfo | None) -> Job:
        """산출물 라우트의 자격 — 로그와 같되 **워커 토큰은 명시적으로 거부한다**(§6)."""
        if token is not None and token.kind == TOKEN_WORKER:
            raise ApiError(403, "worker tokens cannot read job artifacts")
        job = self.store.get_job(job_id)
        if job is None:
            raise ApiError(404, "no such job")
        if not self.can_read_log(job, token):
            raise ApiError(403, "not your job")
        return job

    def artifacts_view(self, job_id: int, token: TokenInfo | None) -> dict[str, Any]:
        """보호 문서. `ready` 일 때만 매니페스트와 `detail` 을 담는다(§6)."""
        job = self._artifact_job(job_id, token)
        row = self.store.get_bundle(job.id)
        state = self.artifact_state(job, row)
        doc = artifacts_json(row, state)
        doc["bundle_sha256"] = row["bundle_sha256"] if row else None
        ready = state == art.READY
        doc["files"] = (row or {}).get("files", []) if ready else []
        doc["detail"] = (row or {}).get("detail") if ready else None
        return doc

    def artifact_archive(self, job_id: int, token: TokenInfo | None) -> tuple[Path, int, int]:
        """아카이브를 내려보낼 준비. (파일, 바이트, 잡 번호). 상태별 코드는 §6 표다."""
        job = self._artifact_job(job_id, token)
        row = self.store.get_bundle(job.id)
        state = self.artifact_state(job, row)
        if state in art.GONE_STATES:
            raise ApiError(410, "artifacts are gone")
        if state in art.PROGRESS_STATES:
            raise ApiError(409, f"artifacts are {state}")
        if state in art.NOTHING_STATES:
            raise ApiError(404, "no artifacts for this job")
        if state != art.READY or row is None:
            raise ApiError(503, "artifacts are unavailable")
        expires = row["expires_at"]
        if expires is not None and self.now_fn() >= expires:
            # 청소기가 아직 안 왔어도 만료가 지나면 새 다운로드는 안 준다(§6)
            raise ApiError(410, "artifacts expired")
        path = self.artifacts_dir(job.id) / "bundle.tar"
        try:
            size = path.stat().st_size
        except OSError:
            raise ApiError(503, "artifacts are unavailable") from None
        return path, size, job.id

    def purge_bundle(self, job_id: int, state: str, now: datetime) -> bool:
        """묶음 파일을 지우고 표시한다. **물리적으로 지운 뒤에** 지웠다고 말한다(§7)."""
        try:
            shutil.rmtree(self.artifacts_dir(job_id))
        except FileNotFoundError:
            pass
        except OSError as e:
            self.log(f"artifacts: job {job_id}: {type(e).__name__}")
            return False
        self.store.mark_bundles_purged([job_id], state, now)
        return True

    def publish_artifacts(self, job_id: int, state: str) -> None:
        """`artifacts_changed` — `_publish_job` 을 쓰면 끝난 잡에 `job_finished` 가 다시 나간다."""
        self._mark_dirty()
        self.publish("artifacts_changed", {"job_id": int(job_id), "state": state})
        if state not in ART_IN_TRANSIT:
            # 원격 워커의 잡은 끝난 뒤에 묶음이 온다 — 버전 훅은 그때 산출물을 읽는다
            try:
                job = self.store.get_job(int(job_id))
            except Exception:  # noqa: BLE001
                job = None
            if job is not None and job.is_terminal:
                self._version_job_finished(job)

    def ack_artifacts(self, job_id: int, token: TokenInfo, body: Any) -> dict[str, Any]:
        """확인(ack). 자격자가 「다 받아서 트리에 썼다」고 말하는 자리다(§7)."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        sent = body.get("bundle_sha256")
        if not isinstance(sent, str) or not re.fullmatch(r"[0-9a-f]{64}", sent):
            raise ApiError(400, "bundle_sha256 must be a sha256 hex string")
        job = self._artifact_job(job_id, token)
        owner = job.owned_by(token.name)  # admin 이라도 남의 몫을 대신 확인해 주지 않는다
        now = self.now_fn()
        decision = self.store.ack_bundle(job.id, sent, owner=owner, now=now)
        if decision.status == 409:
            raise ApiError(409, "artifacts are not in a state to acknowledge")
        if decision.status == 410:
            raise ApiError(410, "artifacts are gone")
        purged = decision.purge and self.purge_bundle(job.id, art.PURGED, now)
        if purged:
            self.publish_artifacts(job.id, art.PURGED)
        # `deferred` — 원래 지울 ack 인데 보관함이 푸는 중이라 미뤘다(M5p §15.2, 키 추가만)
        return {
            "job_id": job.id,
            "purged": bool(purged),
            "reason_code": decision.reason_code,
            "deferred": bool(getattr(decision, "deferred", False)),
        }

    def finalize_bundle_hold(self, job_id: int) -> None:
        """마지막 독자가 닫았다. 만료로 파일이 이미 간 묶음이면 그때 회계를 돌려준다(§6)."""
        if self.store.bundle_is_held(job_id):
            return
        row = self.store.get_bundle(job_id)
        if row is not None and row["state"] == art.EXPIRED and row["purged_at"] is None:
            self.store.mark_bundles_purged([job_id], art.EXPIRED, self.now_fn())
            self.publish_artifacts(job_id, art.EXPIRED)

    def can_read_log(self, job: Job, token: TokenInfo | None) -> bool:
        return token is not None and (token.admin or job.owned_by(token.name))

    # ── 상태 모델 ───────────────────────────────────────────────────────────

    def queue_config(self) -> QueueConfig:
        e = self.config.estimate
        s = self.config.server
        return QueueConfig(
            default_seconds=e.default_seconds,
            floor_remaining_seconds=e.floor_remaining_seconds,
            stuck_multiplier=e.stuck_multiplier,
            no_output_seconds=e.no_output_seconds,
            step_stuck_multiplier=e.step_stuck_multiplier,
            step_min_samples=e.step_min_samples,
            upload_stall_seconds=s.upload_stall_seconds,
            min_samples=e.min_samples,
            min_job_seconds=e.min_job_seconds,
            sample_days=e.sample_days,
            sample_policy=e.sample_policy,
        )

    def _load_snapshot(self) -> _DbSnapshot:
        """DB 를 한 번 읽는다. 섹션마다 실패는 그 섹션의 `*_error` 로만 남긴다."""
        now = self.now_fn()
        cfg = self.queue_config()
        jobs: list[Job] = []
        markers: dict[int, list[Marker]] = {}
        queue_error = None
        queue_error_code: str | None = None
        chain_actions: dict[int, Action] = {}
        open_holds: list[OpenHold] | None = None
        try:
            jobs = self.store.list_active()
            markers = self.store.markers_for([j.id for j in jobs if j.state in BUSY_STATES])
            # 사슬 표식(M5s 결정 233)은 큐 행의 일부다 — 못 읽으면 큐 절 전체가 실패다
            chain_actions = self.store.chain_actions(jobs)
            # 열린 그룹 홀드(M5t-b §4.8)도 큐 행의 사유다 — 못 읽고 「홀드 없음」으로 그리면
            # 막힌 잡이 그냥 기다리는 것처럼 보인다(fail-open 금지)
            open_holds = [open_hold_of(h) for h in self.store.open_holds()]
        except Exception as e:  # noqa: BLE001
            queue_error, queue_error_code = _error_text(e), _error_code(e)
        medians, pool_medians, medians_error, medians_error_code = self._load_medians(now, cfg)
        # 단계 중앙값은 **도는 잡의 (호스트, key)** 에만 필요하다 — 도는 잡이 없으면 질의 0회다.
        # 캐시 키는 문자열이어야 해서 `호스트\x00key` 로 묶는다(M5n §7.1).
        pairs = {(self.resolve_host(j.host_key, j.worker_name), j.key) for j in jobs if j.is_busy}
        composite, step_error, step_error_code = self._load_step_medians(
            now, cfg, {f"{h}\x00{k}" for h, k in pairs}
        )
        host_step_medians = self._host_step_view(composite)
        # 캐시의 view 객체 그대로 — 마커 한 줄로 스냅샷이 더러워져도 같은 객체다(M5f 결정 49)
        step_medians = composite
        recent: list[Job] | None
        recent_error = None
        recent_error_code: str | None = None
        recent_actions: dict[int, Action] = {}
        try:
            recent = self.store.list_recent(self.config.server.recent_count)
            # 표식은 최근 행의 일부다 — 못 읽으면 최근 절 전체가 실패다(`action: null` 은
            # 「표식이 없다」는 뜻이라 「못 읽었다」를 그렇게 뭉개지 않는다)
            recent_actions = self.store.actions_for(j.id for j in recent)
        except Exception as e:  # noqa: BLE001
            recent, recent_error = None, _error_text(e)
            recent_error_code = _error_code(e)
        try:
            paused = self.store.get_paused()
        except Exception as e:  # noqa: BLE001 — 값은 null 이다(얼린 계약). 까닭을 오류로 남긴다
            # `health()` 와 같다 — 바뀔 때만 적는다
            err = (f"pause state: {type(e).__name__}", _safe(str(e)))
            with self._lock:
                fresh, self._paused_error = err != self._paused_error, err
            if fresh:  # mutcheck: pause-state-error-swallowed
                self.record_error(err[0], detail=err[1])
            paused = None
        else:
            if self._paused_error is not None:
                with self._lock:
                    self._paused_error = None
        scheduled: list[Job] | None
        scheduled_error = scheduled_error_code = None
        try:
            scheduled = self.store.list_scheduled()
            # 시도 사이를 기다리는 예약 행에도 사슬 표식을 단다(결정 233)
            chain_actions.update(self.store.chain_actions(scheduled))
        except Exception as e:  # noqa: BLE001
            scheduled, scheduled_error, scheduled_error_code = None, _error_text(e), _error_code(e)
        return _DbSnapshot(
            scheduled=scheduled,
            scheduled_error=scheduled_error,
            scheduled_error_code=scheduled_error_code,
            pool_medians=pool_medians,
            loaded_at=time.monotonic(),
            jobs=jobs,
            markers=markers,
            queue_error=queue_error,
            queue_error_code=queue_error_code,
            recent=recent,
            recent_error=recent_error,
            recent_error_code=recent_error_code,
            medians=medians,
            medians_error=medians_error,
            medians_error_code=medians_error_code,
            step_medians=step_medians,
            step_medians_error=step_error,
            step_medians_error_code=step_error_code,
            paused=paused,
            host_medians=self._host_medians or {},
            host_step_medians=host_step_medians,
            recent_actions=recent_actions,
            chain_actions=chain_actions,
            open_holds=open_holds,
        )

    def _host_step_view(
        self, composite: dict[str, dict[str, StepMedian]]
    ) -> dict[tuple[str, str], dict[str, StepMedian]]:
        """`호스트\x00key` 캐시 view → (호스트, key) 표. view 가 그대로면 같은 dict 를 돌려준다."""
        if getattr(self, "_host_step_src", None) is composite:
            return self._host_step_out
        out = {tuple(ck.split("\x00", 1)): t for ck, t in composite.items()}  # type: ignore[misc]
        self._host_step_src = composite
        self._host_step_out: dict[tuple[str, str], dict[str, StepMedian]] = out  # type: ignore[assignment]
        return out

    def resolve_host(self, host_key: str | None, worker_name: str | None) -> str:
        """잡이 돈 호스트. 옛 행(NULL)은 로컬 레인이면 지금의 로컬 호스트, 아니면 `worker:<이름>`
        (M5n §7.1 · 엣지 13)."""
        if host_key:
            return host_key
        if worker_name is None:
            return self.local_host_key()
        return f"worker:{worker_name}"

    def _load_medians(
        self, now: datetime, cfg: QueueConfig
    ) -> tuple[dict[str, Median] | None, dict[str, dict[str, Median]], str | None, str | None]:
        """45일치 표본 → 풀별 중앙값. `_medians_dirty` 이거나 TTL 이 지났을 때만 실제로 읽는다.

        **호출자가 `_snap_lock` 을 들고 있어야 한다** — `self._medians*` 를 잠금 없이 만진다.
        지금 호출자는 `_load_snapshot` 하나뿐이고 그건 `_snapshot` 의 잠금 안에서 돈다.

        읽을 때도 무거운 `Job` 이 아니라 `Store.list_sample_rows` 의 가벼운 행을 쓴다 —
        중앙값이 보는 것은 여섯 칸뿐이다.
        """
        fresh = (
            not self._medians_dirty
            and self._medians is not None
            and time.monotonic() - self._medians_loaded_at < MEDIANS_MAX_AGE_SECONDS
        )
        if fresh:
            return self._medians  # type: ignore[return-value]
        medians: dict[str, Median] | None
        medians_error: str | None = None
        medians_error_code: str | None = None
        pool_medians: dict[str, dict[str, Median]] = {}
        try:
            since = now - timedelta(days=cfg.sample_days)
            rows = self.store.list_sample_rows(since)
            samples = split_by_pool(rows)
            medians = medians_from(samples.get(DEFAULT_POOL, []), now, cfg)
            for name, sample_rows in samples.items():
                if name != DEFAULT_POOL:
                    pool_medians[name] = medians_from(sample_rows, now, cfg)
            by_host: dict[str, list[Any]] = {}
            for r in rows:
                by_host.setdefault(self.resolve_host(r.host_key, r.worker_name), []).append(r)
            self._host_medians = {h: medians_from(rs, now, cfg) for h, rs in by_host.items()}
        except Exception as e:  # noqa: BLE001
            # **실패는 캐시하지 않는다.** 캐시하면 SQLite 가 잠깐 잠긴 것만으로 `medians: null`
            # 이 다음 잡이 끝날 때까지 모든 상태 문서에 박힌다 — 한가한 서버면 몇 시간이다.
            # 다음 요청이 다시 시도한다(옛 동작 그대로).
            return (None, {}, _error_text(e), _error_code(e))
        out = (medians, pool_medians, medians_error, medians_error_code)
        self._medians = out
        self._medians_dirty = False
        self._medians_loaded_at = time.monotonic()
        return out

    def _load_step_medians(
        self, now: datetime, cfg: QueueConfig, keys: set[str]
    ) -> tuple[dict[str, dict[str, StepMedian]], str | None, str | None]:
        """도는 잡의 key 들만 단계 중앙값을 읽는다. 없으면 질의 0회.

        **호출자가 `_snap_lock` 을 들고 있어야 한다** — `self._step_medians*` 를 잠금 없이 만진다.

        캐시 정책은 `_load_medians` 와 **같을 수 없다**. 잡 중앙값의 입력은 45일치 전부라 TTL
        하나로 충분하지만, 단계 중앙값의 입력(`keys`)은 **요청마다 바뀐다**. TTL 만 보면
        캐시가 신선한 동안 새로 뜬 key 의 잡은 최대 `MEDIANS_MAX_AGE_SECONDS` 동안 단계
        판정을 못 받는다 — 안전한 쪽으로 틀리지만(§1.4-③ 로 `quiet` 만 난다) 조용히 무력하다.
        그래서 캐시를 **key 별 항목**으로 두고 **캐시에 없거나 늙은 key 만** 읽는다.

        키 집합과 항목이 그대로면 **같은 dict 객체**를 돌려준다 — 마커 한 줄이 스냅샷을
        더럽혀도 단계 중앙값은 다시 재지 않는다(M5f 결정 49 와 같은 함정).
        """
        at = time.monotonic()
        stale = sorted(
            k
            for k in keys
            if k not in self._step_medians_at
            or at - self._step_medians_at[k] >= MEDIANS_MAX_AGE_SECONDS
        )
        if not stale and self._step_medians_view_keys == keys:
            return self._step_medians_view, None, None
        if stale:
            try:
                self._read_step_medians(now, cfg, stale)
            except Exception as e:  # noqa: BLE001
                # **실패는 캐시하지 않는다**(`_load_medians` 와 같은 판단). 판정은 §1.4-③ 으로
                # 폴백해 `quiet` 만 난다 — 침묵 폴백(②)으로 떨어지지 않는다. 「중앙값을 못
                # 읽었다」는 「단계 이야기를 안 한다」와 다른 사실이다.
                return {}, _error_text(e), _error_code(e)
        self._step_medians_view = {
            k: self._step_medians[k] for k in sorted(keys) if k in self._step_medians
        }
        self._step_medians_view_keys = frozenset(keys)
        return self._step_medians_view, None, None

    def _read_step_medians(self, now: datetime, cfg: QueueConfig, keys: list[str]) -> None:
        """`keys` 의 단계 중앙값을 실제로 읽어 캐시 항목을 갈아 끼운다.

        질의는 key 당 표본 id 하나 + 전체를 한 번에 묶은 마커·종료 시각 둘이다. 보존된 잡 수도
        이벤트 수도 여기 안 들어온다 — 읽는 잡은 key 당 `STEP_SAMPLE_JOBS` 개가 상한이다.
        """
        since = now - timedelta(days=cfg.sample_days)
        local = self.local_host_key()
        ids_by_key: dict[str, list[int]] = {}
        for key in keys:
            host, _, real = key.partition("\x00") if "\x00" in key else (None, "", key)
            ids_by_key[key] = self.store.list_step_sample_ids(
                real or key,
                since=since,
                limit=STEP_SAMPLE_JOBS,
                host_key=host,
                local_host_key=local,
            )
        all_ids = [i for ids in ids_by_key.values() for i in ids]
        markers = self.store.markers_for(all_ids)
        ends = self.store.finished_at_for(all_ids)
        runs: dict[str, list[tuple[Step, ...]]] = {}
        for key, ids in ids_by_key.items():
            steps: list[tuple[Step, ...]] = []
            for job_id in ids:
                end = ends.get(job_id)
                if end is None:
                    continue
                # 표본은 끝난 잡이다. `started_at` 은 `job_seconds` 에만 쓰이고 단계 소요에는
                # 안 들어가므로 종료 시각을 그대로 준다 — 잡 행을 다시 읽지 않기 위해서다.
                steps.append(
                    progress_from_markers(
                        markers.get(job_id, []),
                        started_at=end,
                        finished_at=end,
                        now=end,
                        exit_code=0,
                    ).steps
                )
            runs[key] = steps
        table = step_medians_from(runs, cfg)
        for key in keys:
            self._step_medians.pop(key, None)
            if key in table:
                self._step_medians[key] = table[key]
            self._step_medians_at[key] = time.monotonic()
        self._step_medians_view_keys = frozenset()  # 다음 호출이 view 를 새로 만든다

    def _snapshot(self, *, lock_timeout: float | None = None) -> _DbSnapshot:
        """dirty 이거나 TTL 이 지났으면 다시 읽고, 아니면 캐시. status 는 이걸로 순수 계산만.

        `lock_timeout` 을 주면 그 시간 안에 잠금을 못 얻을 때 `TimeoutError` 다(claim 앞의 계획이
        쓴다 — 다른 요청이 스냅샷을 읽는 동안 기다리지 않는다)."""
        if not self._snap_lock.acquire(timeout=-1 if lock_timeout is None else lock_timeout):
            raise TimeoutError("the status snapshot is busy")
        try:
            snap = self._snap
            fresh = (
                snap is not None
                and not self._dirty
                and time.monotonic() - snap.loaded_at < SNAPSHOT_MAX_AGE_SECONDS
            )
            if fresh:
                return snap  # type: ignore[return-value]
            snap = self._load_snapshot()
            self._snap = snap
            self._dirty = False
            return snap
        finally:
            self._snap_lock.release()

    def _queue_rows(
        self, now: datetime, snap: _DbSnapshot, pool: str | None = None
    ) -> list[QueueRow]:
        """큐 행 — 모든 잡 · 모든 레인을 **한 번에** 계산한다(M5n §7.2 · 결정 104).

        잡마다 들어갈 수 있는 워커는 `placement_for` 가 정한다(지정 잡 · 풀 · any-capable).
        `pool` 을 주면 그 풀에 **보이는** 행만 — 도는 잡은 도는 풀, 대기 잡은 `display_pool`.
        """
        if snap.queue_error is not None:
            raise RuntimeError(snap.queue_error)
        progress = {
            j.id: p
            for j in snap.jobs
            if j.id in snap.markers
            and (p := progress_for_job(j, snap.markers[j.id], now)) is not None
        }
        views = self.machine_views(now)
        workers = self.all_worker_infos(now)
        memo: dict[Any, Any] = {}  # 판정은 (프리셋, 머신)마다 한 번 — 대기 잡마다가 아니다
        rows = compute_queue(
            snap.jobs,
            workers=workers,
            paused=snap.paused is not None,
            medians=snap.medians or {},
            presets={p.name: p for p in self.config.presets},
            cfg=self.queue_config(),
            now=now,
            progress=progress,
            placement=lambda job: self.placement_for(job, now, views, memo),
            host_medians=snap.host_medians if snap.medians is not None else {},
            host_step_medians=snap.host_step_medians,
            worker_hosts={
                None: self.local_host_key(),
                **{v.id: h for v in views if v.kind == "remote" and (h := self.host_of(v.id))},
            },
            open_holds=snap.open_holds or [],
        )
        rows = [with_chain_action(r, snap.chain_actions.get(r.job.id)) for r in rows]
        rows = self._with_machine_wait(rows)
        if pool is None:
            return rows
        return [r for r in rows if shown_pool(r.job) == pool]

    def _pool_medians(self, snap: _DbSnapshot, pool: str) -> dict[str, Median] | None:
        """풀별 중앙값(같은 키라도 머신이 다르면 소요가 다르다). 기본 풀은 스냅샷 값 그대로."""
        if snap.medians is None:
            return None
        if pool == DEFAULT_POOL:
            return snap.medians
        return snap.pool_medians.get(pool, {})

    def _pool_presets_count(self, pool: str) -> int | None:
        """그 풀로 갈 수 있는 프리셋 수(M5z 결정 513). 짝짓기 창과 같은 거르기 함수로 센다.

        못 셌으면 None 이다 — 0 을 주면 화면이 「이 풀로 갈 프리셋이 없습니다」라고 말한다."""
        try:
            return self.pair_presets_count(pool)
        except Exception:  # noqa: BLE001 — 수 하나가 상태 전체를 막으면 안 된다
            return None  # mutcheck: pool-presets-unknown-as-zero

    def _hosts(self) -> tuple[tuple[HostSample, ...] | None, str | None]:
        if self.sampler is None:
            return (), None  # 샘플러 없음 = 표본 없음이지 실패가 아니다
        try:
            hosts, error = self.sampler.latest()
        except Exception as e:  # noqa: BLE001
            return None, f"sampler: {type(e).__name__}"
        if error:
            return None, error
        return tuple(hosts), None

    def _own_ips(self) -> list[str]:
        """서버 자신의 비루프백 주소들 — 60초마다 다시 읽는다(요청마다 이름을 풀지 않는다)."""
        mono = self.mono_fn()
        with self._here_ips_lock:
            cached = self._here_ips
        if cached is not None and mono - cached[0] < HERE_OWN_IPS_SECONDS:
            return cached[1]
        try:
            ips = [str(x) for x in self.pair_ips_fn()]
        except Exception:  # noqa: BLE001 — 자기 주소를 못 읽어도 답은 이어 간다(주소 길만 빈다)
            ips = cached[1] if cached is not None else []
        with self._here_ips_lock:
            self._here_ips = (mono, ips)
        return ips

    def here_answer(self, token: TokenInfo | None, addr: str) -> dict[str, Any]:
        """`GET /api/here` 의 본문(M12 §4.1.1) — 이 브라우저는 어느 컴퓨터인가.

        토큰 길이 답하면 `how: "token"` 이다. 이때 요청 주소 길도 같은 컴퓨터를 가리켜야 `guess`
        가 거짓이다(휴대폰에 붙여 넣은 토큰이 「확실」로 보이지 않게). 토큰 길이 답하지 못하면
        주소 길이다 — 늘 추정이다. 둘 다 없으면 null 답. 요청 주소 · 워커 주소 · 다른 토큰의
        정보는 싣지 않는다."""
        now = self.now_fn()
        rows = self._workers()
        worker_hosts = {w.name: self.host_of(w.name) for w in rows}
        alive = {w.name for w in rows if self.worker_alive(w, now)}
        local_key = self.local_host_key()
        local_label = pair_core.clean_pair_label(
            socket.gethostname().split(".", 1)[0][: pair_core.PAIR_HOST_NAME_MAX]
        )
        by_addr = computer_by_addr(
            addr, self.heard_addrs(), self._own_ips(), worker_hosts, local_key, local_label, alive
        )
        by_token = (
            computer_of(token, self.store.list_tokens(), worker_hosts, local_label, local_key)
            if token is not None
            else None
        )
        if by_token is not None:
            # mutcheck: here-token-trusted-without-address
            guess = not same_computer(by_token, by_addr)
            return {"computer": by_token, "how": "token", "guess": guess}
        if by_addr is not None:
            return {"computer": by_addr, "how": "address", "guess": True}
        return {"computer": None, "how": None, "guess": False}

    def status(self, token: TokenInfo | None, host: str | None = None) -> dict[str, Any]:
        now = self.now_fn()
        snap = self._snapshot()
        queue: list[QueueRow] | None
        queue_error = None
        queue_error_code: str | None = None
        try:
            queue = self._queue_rows(now, snap)
        except Exception as e:  # noqa: BLE001
            queue, queue_error = None, _error_text(e)
            queue_error_code = _error_code(e)
        hosts, hosts_error = self._hosts()
        blob_count = blob_bytes = None
        if self.config.server.snapshot_cache:
            try:
                blob_count, blob_bytes = self.store.blob_stats()
            except Exception:  # noqa: BLE001 — 통계 실패가 상태 전체를 막으면 안 된다
                blob_count = blob_bytes = None
        server = ServerInfo(
            version=self.version,
            uptime_seconds=(now - self.started_at).total_seconds(),
            lanes=self.config.server.lanes,
            paused=snap.paused,
            last_error=self.last_error,
            workers=tuple(self.all_worker_infos(now)),
            sse_connections=self.sse_connections,
            snapshot_cache_blobs=blob_count,
            snapshot_cache_bytes=blob_bytes,
            notify_failures=self.notify_failures,
            generation=self.generation,
            machines=tuple(self.machines_summary(now)),
        )
        try:
            pool_names = self.store.list_pools()
        except Exception:  # noqa: BLE001
            pool_names = [DEFAULT_POOL]
        for row in self._workers():  # 잡이 없어도 워커가 등록된 풀은 보인다(M5b-2)
            if row.pool not in pool_names:
                pool_names.append(row.pool)
        # list_pools 가 실패해도 큐·최근에 보이는 풀은 떨어뜨리지 않는다(격리 검증 리뷰 노트)
        for job in [*(r.job for r in queue or []), *(snap.recent or []), *(snap.scheduled or [])]:
            if shown_pool(job) not in pool_names:
                pool_names.append(shown_pool(job))
        pools: list[Pool] = []
        for name in pool_names:
            local = name == DEFAULT_POOL
            pool_queue = (
                [r for r in queue if shown_pool(r.job) == name] if queue is not None else None
            )
            recent = [j for j in snap.recent if j.pool == name] if snap.recent is not None else None
            remote_hosts = self.remote_hosts(name, now)
            pool_hosts: tuple[HostSample, ...] | None
            if local:
                pool_hosts = None if hosts is None else (*hosts, *remote_hosts)
            else:
                pool_hosts = remote_hosts
            pools.append(
                Pool(
                    name=name,
                    lanes=self.pool_lanes(name, now),
                    queue=tuple(pool_queue) if pool_queue is not None else None,
                    queue_error=queue_error,
                    queue_error_code=queue_error_code,
                    recent=tuple(recent) if recent is not None else None,
                    recent_error=snap.recent_error,
                    recent_error_code=snap.recent_error_code,
                    recent_count=self.config.server.recent_count,
                    medians=self._pool_medians(snap, name),
                    medians_error=snap.medians_error,
                    medians_error_code=snap.medians_error_code,
                    hosts=pool_hosts,  # 원격 워커 표본은 heartbeat 에서(M5b-2)
                    hosts_error=hosts_error if local else None,
                    hosts_error_code=("sampler_failed" if hosts_error and local else None),
                    scheduled=(
                        tuple(j for j in snap.scheduled if shown_pool(j) == name)
                        if snap.scheduled is not None
                        else None
                    ),
                    scheduled_error=snap.scheduled_error,
                    scheduled_error_code=snap.scheduled_error_code,
                    presets_count=self._pool_presets_count(name),
                )
            )
        model = StatusModel(
            generated_at=now,
            display_timezone=self.config.display.timezone or None,
            server=server,
            presets=tuple(self.config.presets),
            pools=tuple(pools),
            base_url=self.base_url(host),
            local_machine=self.local_machine(),  # M5t-a — 로컬 레인 잡의 `ran_on`
            # M5t-b §4.8 — 못 읽었으면 None(모름, `/api/health` 와 같다)
            irreversible_holds=None if snap.open_holds is None else tuple(snap.open_holds),
            handover=self._status_handover(),  # M9 §4.3 13 — 없으면 None
            coordinators_seen=self._status_coordinators(),  # M9 §4.8 1 — 안 찾았으면 None
        )
        tails: dict[int, list[str]] = {}
        if queue and token is not None:
            readable = [
                row.job.id
                for row in queue
                if row.job.state in BUSY_STATES and self.can_read_log(row.job, token)
            ]
            # 원격 잡은 커밋된 길이까지만(M5t-b 결정 339-f) — 로컬 · 레거시는 파일 길이까지
            committed = self.store.log_file_bytes_for(readable) if readable else {}
            for job_id in readable:
                t = tail_lines(self.log_path(job_id), DEFAULT_TAIL, end=committed.get(job_id))
                if t is not None:
                    tails[job_id] = t
        doc = status_json(model, log_tails=tails)
        self._inject_artifacts(doc, model)
        self._inject_routing(doc, queue, now)
        recent_ids = [
            int(row["id"]) for pool in doc.get("pools", []) for row in pool.get("recent") or []
        ]
        complete = self.store.log_complete_for(recent_ids) if recent_ids else {}
        for pool in doc.get("pools", []):
            # 최근 행의 표식(M5s) — 순수 층은 마커를 모른다. 큐 행은 진행(마커)에서 이미 왔다
            for row in pool.get("recent") or []:
                row["action"] = action_json(snap.recent_actions.get(row.get("id")))
                row["log_complete"] = complete.get(int(row["id"]))  # M5t-b §4.6
            # 예약 행(M5s 결정 233) — 반복의 다음 시도가 사슬의 표식을 이어받는다
            for row in pool.get("scheduled") or []:
                scheduled_action(row, snap.chain_actions.get(row.get("id")))
        return doc

    def _inject_artifacts(self, doc: dict[str, Any], model: StatusModel) -> None:
        """상태 문서에 산출물 처분과 전체 회계를 **더한다**(§10).

        순수 층(`core/status.py`)은 DB 를 모른다 — 모양은 거기가 정하고 값은 여기서 채운다.
        """
        by_id: dict[int, Job] = {}
        for pool in model.pools:
            for row in pool.queue or ():
                by_id[row.job.id] = row.job
            for job in pool.recent or ():
                by_id[job.id] = job
        base = model.base_url or self.base_url()
        for pool in doc.get("pools", []):
            # 절이 실패하면 그 값은 null 이다 — 그 자리에서 500 이 되면 안 된다
            for row in [*(pool.get("queue") or []), *(pool.get("recent") or [])]:
                job = by_id.get(row.get("id"))
                if job is not None:
                    row["artifacts"] = self.artifacts_public(job)
                    row["shelf"] = self.shelf_public(job, base)  # M5p — keep 잡만 객체
        doc["server"]["artifact_storage"] = self.artifact_storage()
        doc["server"]["shelf_storage"] = self.shelf_storage()  # M5p — 경로 없음(§4.8)
        doc["server"]["job_storage"] = self.job_storage()
        # 웹의 취소 버튼이 읽는다(M5j G5) — 페이지는 capability 를 가질 수 없어 admin 만 취소한다
        doc["server"]["cancel_requires_submission_token"] = bool(
            self.config.server.cancel_requires_submission_token
        )

    def job_view(
        self, job_id: int, token: TokenInfo | None, tail: int, host: str | None = None
    ) -> dict[str, Any]:
        job = self.store.get_job(job_id)
        if job is None:
            raise ApiError(404, "no such job")
        now = self.now_fn()
        if job.is_terminal:
            return self._with_hold(self._terminal_view(job, host), job.id)
        if job.is_scheduled:
            # 예약 잡(M5s)은 큐 행이 아니다 — 「방금 끝났다」로 읽으면 끝난 잡처럼 보인다
            doc = scheduled_json(job, base_url=self.base_url(host))
            return scheduled_action(doc, self.store.chain_actions([job]).get(job.id))
        self._mark_dirty()  # 방금 읽은 잡이 캐시보다 새로울 수 있다
        rows = self._queue_rows(now, self._snapshot())
        row = next((r for r in rows if r.job.id == job_id), None)
        if row is None:  # 방금 끝났다
            job = self.store.get_job(job_id)
            assert job is not None
            return self._with_hold(self._terminal_view(job, host), job.id)
        log_tail = None
        if tail > 0 and row.job.state in BUSY_STATES and self.can_read_log(row.job, token):
            end = self.store.log_file_bytes_for((job_id,)).get(job_id)  # 결정 339-f
            log_tail = tail_lines(self.log_path(job_id), min(tail, MAX_TAIL), end=end)
        doc = queue_row_json(
            row, base_url=self.base_url(host), log_tail=log_tail, local=self.local_machine()
        )
        self._inject_job_routing(doc, row.job, rows, now)
        return self._with_hold(self._with_artifacts(doc, row.job, host), job_id)

    def _with_hold(self, doc: dict[str, Any], job_id: int) -> dict[str, Any]:
        """잡 문서에 그 잡의 그룹 홀드(M5t-b §4.8)를 **더한다** — 열렸든 풀렸든, 없으면 null."""
        doc["hold"] = hold_doc_json(self.store.hold_of(job_id))
        return doc

    def _terminal_view(self, job: Job, host: str | None) -> dict[str, Any]:
        """종료 잡의 문서 — 최근 행 모양 + 산출물 + 스텝 타임라인(M5j) + 이름별 이력(M5h)."""
        doc = recent_json(
            job,
            base_url=self.base_url(host),
            action=self._last_action(job.id),
            local=self.local_machine(),
            log_complete=self.store.log_complete_for((job.id,)).get(job.id),
        )
        # 유예 · 취소로 닫힌 원격 잡에 같은 세션의 결과가 늦게 왔으면 그 내용(M5t-b §4.6). 키 추가만
        doc["late_result"] = self.store.late_result_of(job.id)
        self._inject_job_routing(doc, job, None, self.now_fn())  # M7 — 어디로 보냈을지의 기록
        step_names = self._with_step_timeline(self._with_artifacts(doc, job, host), job)
        return self._with_failures(doc, job, step_names=step_names)

    def _last_action(self, job_id: int) -> Action | None:
        """끝난 잡의 마지막 「사람이 할 일」 표식(M5s). 표식은 마커 이벤트라 잡이 끝나도 남는다."""
        return self.store.actions_for((job_id,)).get(job_id)

    def _with_artifacts(
        self, doc: dict[str, Any], job: Job, host: str | None = None
    ) -> dict[str, Any]:
        """잡 행 JSON 에 산출물 처분과 보관 상태(M5p)를 **더한다**. 기존 키는 손대지 않는다."""
        doc["artifacts"] = self.artifacts_public(job)
        doc["shelf"] = self.shelf_public(job, self.base_url(host))
        return doc

    def _with_step_timeline(self, doc: dict[str, Any], job: Job) -> set[str]:
        """저장된 마커로 스텝별 시간을 다시 내어 `step_timeline` 을 **더한다**(M5j G1 · 결정 84).

        계산은 `progress_for_job(job, markers, now=finished_at)` — 순수 함수에 종료 시각을 시계로
        준다. 마커 조회가 되면 마커가 없어도 빈 타임라인(`steps: []`)이고, **조회가 깨지면**
        `null` + `step_timeline_error_code` 다 — 빈 목록으로 뭉개면 「스텝을 안 찍었다」로
        읽힌다(fail-open 금지). `/api/status` 의 최근 행은 이 길로 안 온다(결정 49).

        돌려주는 것은 타임라인의 스텝 이름 집합 — `failures[].step` 판정이 쓴다.
        """
        try:
            markers = self.store.markers(job.id)
        except Exception as e:  # noqa: BLE001 — 깨진 payload 행도 DB 오류다
            doc["step_timeline"] = None
            doc["step_timeline_error_code"] = _error_code(e)
            return set()
        # 종료 잡은 늘 `finished_at` 이 있다(`store.finish`·recover 가 같은 시각을 쓴다). 없는
        # 행은 옛 DB 의 흔적이다 — 지금 시각으로 물러서면 요청마다 다른 타임라인이 나오므로
        # 「모른다」로 낸다(M5l S11).
        if job.finished_at is None:
            doc["step_timeline"] = None
            doc["step_timeline_error_code"] = "no_finished_at"
            return set()
        progress = progress_for_job(job, markers, now=job.finished_at)
        doc["step_timeline"] = step_timeline_json(progress)
        # 같이 돈 잡 수(v10 열) — 두 레인 실험(G3)의 측정 재료. 모르면 null(0 이 아니다).
        doc["concurrent_at_start"] = self.store.concurrent_at_start(job.id)
        return {s.name for s in progress.steps} if progress is not None else set()

    def _with_failures(
        self, doc: dict[str, Any], job: Job, *, step_names: set[str] = frozenset()
    ) -> dict[str, Any]:
        """이름별 최근 이력을 **종료된 실패 잡에만** 더한다(M5h · 결정 67).

        `/api/status` 는 이 길로 안 온다 — 최근 행마다 창 질의를 붙이면 이미 가장 뜨거운
        요청 위에 짐을 얹는다(결정 49). 질의가 깨지면 **키를 아예 안 싣는다**: 빈 배열은
        「이름을 안 남겼다」는 뜻이라 「못 읽었다」와 다르다.
        """
        if job.state not in (FAILED, TIMED_OUT):
            return doc
        cfg = self.config.server
        try:
            rows, window, unnamed = self.store.failure_stats(
                job.id, job.key, job.finished_at, window=cfg.failure_window_jobs
            )
        except sqlite3.Error:
            return doc
        doc["failures"] = failures_json(
            rows,
            # 타임라인의 **모든** 스텝 이름(M5j G1) + 잡 행의 두 칸. 타임라인을 못 읽었으면
            # 두 칸만 남는다 — 중간 스텝이 「단위」로 읽히지만 없는 이름을 지어내지는 않는다.
            steps={job.failed_step, job.last_step, *step_names},
            window=window,
            window_unnamed=unnamed,
            min_jobs=cfg.failure_min_jobs,
        )
        doc["failures_truncated"] = job.fail_truncated
        return doc

    def eta(self, body: dict[str, Any]) -> dict[str, Any]:
        """`POST /api/eta` — 이 프리셋·입력의 잡을 지금 넣으면 어디에 서나(가상 잡, 명세 0-G)."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        name = body.get("preset")
        preset = self.config.preset(name) if isinstance(name, str) else None
        if preset is None:
            raise ApiError(400, f"unknown preset {name!r}")
        try:
            inputs = validate_inputs(preset, body.get("inputs") or {})
        except InputError as e:
            raise ApiError(400, str(e)) from e
        now = self.now_fn()
        snap = self._snapshot()
        if snap.queue_error is not None:
            raise ApiError(503, f"queue unavailable: {snap.queue_error}")
        priority = self._parse_priority(body.get("priority"), preset.priority)
        pool = self._requested_pool(body, preset)
        if preset.placement == PLACEMENT_CAPABLE and body.get("pool") is None:
            return self._eta_placed(snap, preset, inputs, priority, pool, now, PLACEMENT_CAPABLE)
        if preset.local_only:
            # 풀의 레인 전부로 세면 원격 레인이 끼어든다 — 후보 함수를 거치는 배치로 센다(결정 254)
            return self._eta_placed(snap, preset, inputs, priority, pool, now, PLACEMENT_POOL)
        row, ahead = eta_for_new(
            snap.jobs,
            preset=preset,
            key=duration_key(preset, inputs),
            inputs=inputs,
            workers=self.pool_workers(pool, now),
            paused=snap.paused is not None,
            medians=self._pool_medians(snap, pool) or {},
            presets={p.name: p for p in self.config.presets},
            cfg=self.queue_config(),
            now=now,
            priority=priority,
            pool=pool,
            # 열린 그룹 홀드도 넘긴다 — `_queue_rows` 와 같은 입력(P6-1 G2)
            open_holds=snap.open_holds or [],  # mutcheck: eta-open-holds-dropped
        )
        doc = queue_row_json(row, base_url=None)
        doc["id"] = None
        doc["url"] = None
        return {"job": doc, "ahead": ahead, "generated_at": iso(now)}

    def _eta_placed(
        self,
        snap: _DbSnapshot,
        preset: Preset,
        inputs: dict[str, Any],
        priority: int,
        pool: str,
        now: datetime,
        placement: str,
    ) -> dict[str, Any]:
        """가상 잡을 모든 레인 위에 세우고 `placement_for` 로 들어갈 머신을 고른다. any-capable
        프리셋(M5n §7.2)과 `local_only` 프리셋(M5t-a 결정 254)이 이 길로 온다. 앞선 잡은 그 잡이
        들어갈 수 있는 워커에서 돌거나 먼저 설 잡이다. pool 배치면 같은 풀의 대기 잡만 센다.

        `local_only` 프리셋은 다르게 센다(위임 결정 7). 후보 레인이 없으면 `ahead` 는 null 이다 —
        0 은 「바로 선다」로 읽힌다. 있으면 그 레인을 실제로 다투는 대기 잡, 곧 `placement_for` 의
        워커가 후보와 겹치는 잡만 센다. 원격 지정 잡처럼 그 레인에 오지 않는 잡을 세면 없는 순서를
        지어낸다."""
        capable = placement == PLACEMENT_CAPABLE
        ghost = Job(
            id=max((j.id for j in snap.jobs), default=0) + 1,
            preset=preset.name,
            inputs=dict(inputs),
            key=duration_key(preset, inputs),
            concurrency_group=preset.concurrency_group,
            source=Source(mode=MODE_TREE),
            requester=Requester(name="", label=""),
            state=QUEUED,
            created_at=now,
            queued_at=now,
            priority=priority,
            pool=pool,
            placement=placement,
            display_pool=pool if capable else None,
            concurrency_scope=preset.concurrency_scope,
        )
        rows = self._queue_rows(now, replace(snap, jobs=[*snap.jobs, ghost]))
        row = next(r for r in rows if r.job.id == ghost.id)
        views = self.machine_views(now)
        memo: dict[Any, Any] = {}
        mine = self.placement_for(ghost, now, views, memo).workers

        def contends(job: Job) -> bool:
            if preset.local_only:
                return bool(self.placement_for(job, now, views, memo).workers & mine)
            return capable or job.pool == pool

        ahead: int | None = None
        if mine or not preset.local_only:
            ahead = sum(
                1
                for r in rows
                if r.job.id != ghost.id
                and (
                    (r.job.is_busy and r.job.worker_name in mine)
                    or (r.job.is_waiting and r.job.priority >= priority and contends(r.job))
                )
            )
        doc = queue_row_json(row, base_url=None)
        doc["id"] = None
        doc["url"] = None
        return {"job": doc, "ahead": ahead, "generated_at": iso(now)}

    # ── 제출 ────────────────────────────────────────────────────────────────

    def submit(
        self,
        body: dict[str, Any],
        token: TokenInfo,
        host: str | None = None,
        *,
        via_release_route: bool = False,
        rerun_sha: str | None = None,
        release_auth: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """`POST /jobs`. 스토어 탭 라우트도 이 길로 잡을 낸다(`via_release_route`).

        `rerun_sha` 는 본문 키가 아니라 「다시 돌리기」(`run_again`)가 넘기는 내부 인자다 —
        클라이언트가 커밋을 고르지 못한다. git_ref 제출이 ref 를 다시 풀지 않고 그 커밋을 쓴다."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        name = body.get("preset")
        preset = self.config.preset(name) if isinstance(name, str) else None
        if preset is None:
            raise ApiError(400, f"unknown preset {name!r}")
        try:
            inputs = validate_inputs(preset, body.get("inputs") or {})
        except InputError as e:
            raise ApiError(400, str(e)) from e
        if not via_release_route:
            self._refuse_golive_release(preset, inputs)
        src = body.get("source") or {}
        if not isinstance(src, dict):
            raise ApiError(400, "source must be an object")
        mode = src.get("mode", MODE_TREE)
        if mode not in preset.source_modes:
            allowed = ", ".join(preset.source_modes)
            raise ApiError(400, f"preset '{preset.name}' accepts source modes: {allowed}")
        label = body.get("requester_label") or f"{token.name}"
        if not isinstance(label, str) or len(label) > 120:
            raise ApiError(400, "requester_label must be a string of at most 120 characters")
        # 잡 링크(v22) — 합류할 제출이어도 검사한다(같은 본문이 언제는 되고 언제는 안 되면 안 된다).
        # 합류하면 버린다: 잡의 링크는 처음 세운 제출의 것이다.
        try:
            link = parse_link(body.get("link"))
        except LinkError as e:
            raise ApiError(400, str(e)) from e
        priority = self._requested_priority(body, preset, token)
        pool = self._requested_pool(body, preset)
        placed = self._placement_fields(body, preset, token, pool)
        pool = placed.pop("pool")
        # 원격 금지(M5t-a 결정 254) — 후보가 빈 `local_only` 제출은 잡을 만들기 전에, 합류와
        # supersede 보다 먼저 거절한다(TO13). 합류하면 거절해야 할 제출이 남의 잡에 붙는다
        refused = self.local_only_refusal(
            preset, target=placed["target_worker"], pool=pool, placement=placed["placement"]
        )
        if refused is not None:
            code, why = refused
            raise ApiError(409, why, code=code, error_code=code, preset=preset.name)
        # 이번 제출은 아무것도 치우지 않는다(M5o 결정 116). 켜기는 없다 — 프리셋 주인이 정한다
        supersede = body.get("supersede", True)
        if not isinstance(supersede, bool):
            raise ApiError(400, "supersede must be true or false")
        # 재사용을 끄는 키(M11) — 형이 틀린 값(`0` · `"false"` · null)을 「켬」으로 읽으면 끄려던
        # 클라이언트가 재사용으로 답을 받는다
        if not isinstance(body.get("reuse", True), bool):
            raise ApiError(400, "reuse must be true or false")
        # 보관함(M5p §4.1) — 제출 때 얼린다: 프리셋 keep OR 제출 keep. 묶을 것이 없으면 거절한다
        asked = body.get("keep", False)
        if not isinstance(asked, bool):
            raise ApiError(400, "keep must be true or false")
        if asked and not preset.artifacts:
            raise ApiError(
                400,
                f"preset '{preset.name}' declares no artifacts — nothing to keep "
                "(keep_without_artifacts)",
                reason_code="keep_without_artifacts",
            )
        keep = asked or preset.keep
        # 예약(M5s §4.1) — 시각은 여기서 정한다(잡을 만들기 전, 다른 검사와 같은 줄에서 400)
        schedule = self._schedule_of(body, preset)
        # 반복(M5s 결정 210 · 229) — 켜는 것은 프리셋만이고 제출은 `"retry": false` 로 끄기만 한다.
        # 정책은 잡 열로 얼린다
        retry_asked = body.get("retry", True)
        if not isinstance(retry_asked, bool):
            raise ApiError(400, "retry must be true or false")
        retry = {"retry": preset.retry, "retry_disabled": not retry_asked}
        if mode == MODE_GIT_REF:
            return self._submit_git_ref(
                preset,
                inputs,
                src,
                label,
                token,
                body,
                host,
                priority,
                pool,
                link,
                placed,
                supersede=supersede,
                keep=keep,
                schedule=schedule,
                retry=retry,
                via_release_route=via_release_route,
                rerun_sha=rerun_sha,
                release_auth=release_auth,
            )
        if mode != MODE_TREE:
            raise ApiError(400, f"unknown source mode {mode!r}")
        tree_hash = src.get("tree_hash")
        if not isinstance(tree_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", tree_hash):
            raise ApiError(400, "source.tree_hash must be a sha256 hex string")
        size = src.get("bytes")
        if size is not None and (isinstance(size, bool) or not isinstance(size, int) or size < 0):
            raise ApiError(400, "source.bytes must be a non-negative integer")
        if size is not None and size > self.config.server.max_snapshot_bytes:
            limit = _mb(self.config.server.max_snapshot_bytes)
            raise ApiError(
                413, f"snapshot {_mb(size)} exceeds {limit} — exclude build outputs via .rcmignore"
            )
        source = Source(
            mode=MODE_TREE,
            repo=_opt_str(src.get("repo"), 200),
            branch=_opt_str(src.get("branch"), 200),  # 표시용 — 신원에는 안 들어간다 (M5h)
            base_sha=_opt_str(src.get("base_sha"), 64),
            dirty=bool(src.get("dirty")) if src.get("dirty") is not None else None,
            tree_hash=tree_hash,
            bytes=size,
        )
        now = self.now_fn()
        key = duration_key(preset, inputs)
        jk = join_key(preset.name, inputs, source.identity)
        want_join = self.config.server.join_duplicates and body.get("join", True) is not False
        # 머신을 지정한 잡은 합류하지 않는다 — 같은 트리여도 「그 머신에서」가 요점이다(M5n §4.5)
        want_join = want_join and placed["target_worker"] is None
        # 예약은 합류하지 않는다(M5s 결정 226) — 지금 도는 잡에 붙으면 「그 시각에」가 사라진다
        want_join = want_join and schedule is None
        if want_join:
            # 얼린 반복 정책이 같은 잡에만 붙는다(M5s · #256 검증) — 합류자는 그 잡의 정책을 받는다
            joined = self.store.join_or_bump_with_submission(
                jk, token.name, label, priority, now, keep=keep, **retry
            )
            if joined is not None:
                existing, sid, cancel_token = joined
                self._publish_job(None, existing.id)
                return 200, {
                    "job_id": existing.id,
                    "joined": True,
                    "state": existing.state,
                    "priority": existing.priority,
                    "url": f"{self.base_url(host)}/#/jobs/{existing.id}",
                    "submission": {"id": sid, "cancel_token": cancel_token},
                    "placement": self.submission_placement(preset, existing),
                    **self._keep_fields(existing, host),
                }
        # 재사용 자격(M11 결정 637) — 제출 쪽 사실은 여기서만 안다. 사건으로 잡 행과 같은 트랜잭션에
        # 남겨 manifest 때(재시작 뒤여도) 읽는다. 사건이 없으면 재사용하지 않는다(fail-closed)
        eligible = self._reuse_eligible(
            preset, MODE_TREE, body, placed, schedule, keep, via_release_route
        )
        job, sid, cancel_token = self._create_with_schedule(
            schedule,
            participant=token.name,
            preset=preset.name,
            inputs=inputs,
            key=key,
            concurrency_group=preset.concurrency_group,
            source=source,
            requester=Requester(name=token.name, label=label),
            timeout_seconds=preset.timeout_seconds,
            join_key=jk,
            now=now,
            state=UPLOADING,
            priority=priority,
            pool=pool,
            link=link,
            keep=keep,
            no_supersede=not supersede,
            reuse_eligible=eligible,
            **retry,
            **placed,
        )
        if not supersede:
            with self._no_supersede_lock:
                self._no_supersede.add(job.id)
        self._publish_job(job, job.id)
        return 201, {
            **self._schedule_fields(job, schedule),
            "job_id": job.id,
            "joined": False,
            "state": job.state,
            "priority": job.priority,
            "pool": job.pool,
            "cache": bool(self.config.server.snapshot_cache),
            "upload": f"/jobs/{job.id}/tree",
            "url": f"{self.base_url(host)}/#/jobs/{job.id}",
            # `POST /jobs` 시도마다 capability 하나(M5j G5 · 결정 87) — 잡 행과 같은 트랜잭션
            # 에서 났다(M5l S8). 비밀은 여기서 한 번 나가고 서버에는 해시만 남는다.
            "submission": {"id": sid, "cancel_token": cancel_token},
            "placement": self.submission_placement(preset, job),
            **self._keep_fields(job, host),
        }

    # ── 통과한 일의 재사용(M11 §4.1) ─────────────────────────────────────────

    def _reuse_eligible(
        self,
        preset: Preset,
        mode: str,
        body: dict[str, Any],
        placed: dict[str, Any],
        schedule: tuple[datetime, datetime, str] | None,
        keep: bool,
        via_release_route: bool,
    ) -> bool:
        """재사용 자격 — 제출 쪽 사실 일곱이 모두 참일 때만 참(§4.1). 열린 홀드는 재사용 잡을 쓰는
        트랜잭션이 따로 본다. 하나라도 거짓이면 판정하지 않고 돌린다."""
        return (
            reuse_exclusion(preset, self.config, mode) is None
            and body.get("reuse") is not False
            and body.get("join") is not False
            and placed.get("target_worker") is None
            and schedule is None
            and not keep
            and not via_release_route
        )

    def _fingerprint_of(self, worker: str) -> str | None:
        """그 머신의 **지금** 지문. 낡은 보고(세대가 다르거나 3 × `probe_interval_seconds` 를 넘김 —
        `report_stale` 과 같은 규칙 하나)는 모름이다 — 꺼진 워커의 옛 지문이 지금 환경으로 쳐지면
        도구가 바뀐 머신의 옛 통과로 답한다. 살아 있는 워커는 쉬는 동안에도 주기마다 보고한다."""
        report = self.report_of(worker)
        # reload 가 새 설정을 꽂고 세대를 올리기 전의 틈에는 어느 보고가 지금 설정의 것인지 모른다
        if report is None or self._config_settling:
            return None
        # 프로브가 시간 초과라 앞 값을 이어 쓴 지문(해시는 그대로다)은 지금 환경을 모르는 것이다
        if report.fingerprint.stale:
            return None
        stale = cap_report_staleness(
            report,
            generation=self.generation,
            now=self.now_fn(),
            max_age_seconds=self._max_age(),
        )
        return None if stale is not None else report.fingerprint.hash

    def _reuse_origin(
        self,
        preset: Preset,
        mode: str,
        *,
        join_key: str | None,
        pool: str,
        requester: str,
        now: datetime,
        job_id: int | None,
    ) -> Job | None:
        """같은 키로 판정이 난 가장 새 통과 잡(원본). 판정이 REUSE 가 아니면 None(돌린다).
        판정 코드는 서버 로그에만 남는다 — 사용자에게 보이는 곳에 새 키를 늘리지 않는다."""
        where = f"job {job_id}" if job_id is not None else "submission"
        word = reuse_exclusion(preset, self.config, mode)
        if word is not None:
            self.log(f"reuse: {where} runs ({word})")
            return None
        scope = self.config.server.snapshot_cache_scope
        found = self.store.reuse_candidate(
            join_key, pool, requester=requester if scope == "token" else None
        )
        repo = self.config.repo(preset.repo) if preset.repo else None
        verdict = reuse_verdict(
            found[1] if found is not None else None,
            definition=definition_hash(preset, repo.url if repo else None),
            now=now,
            max_age_hours=max_age_hours(self.config.server.retention_days_success),
            fingerprint_of=self._fingerprint_of,
        )
        if not verdict.reuse:
            if verdict.code != "no_pass":
                self.log(f"reuse: {where} runs ({verdict.code})")
            return None
        return found[0] if found is not None else None

    def _reused_args(self, origin: Job) -> dict[str, Any]:
        """재사용 잡의 요약 인자 — 원본에서 복사한다(원본 행이 지워져도 남는다)."""
        return {
            "job_id": origin.id,
            "requester": origin.requester.label,
            "ran_on": ran_on(origin, self.local_machine()),
            "finished_at": iso(origin.finished_at),
        }

    def _refuse_golive_release(self, preset: Preset, inputs: dict[str, Any]) -> None:
        """일반 경로 막기(M5s 결정 235) — 프로파일이 golive 역할로 부르는 프리셋의 `mode = release`
        는 `POST /jobs` 로 낼 수 없다. 누가 보내든(admin 도) 409 `release_route_required` 다.
        그 길로는 admin · plan · 번호 · `golive_running` 검사를 모두 건너뛰기 때문이다. 기본값으로
        release 가 된 입력도 막는다(검증을 지난 입력을 본다). review · upload 는 막지 않는다 —
        드라이버 템플릿이 upload 를 `rcm run` 으로 낸다(후속으로 남긴 틈)."""
        if str(inputs.get("mode", "")) != GOLIVE_RELEASE_MODE:
            return
        for repo in self.config.repos:
            profile = repo.release
            if profile is not None and profile.preset_for("golive") == preset.name:
                raise ApiError(
                    409,
                    f"preset '{preset.name}' is the golive role of repo '{repo.name}': "
                    f"mode=release goes through POST /api/repos/{repo.name}/release/golive "
                    f"(rcm release golive {repo.name}), which checks the plan and the build number",
                    code="release_route_required",
                    error_code="release_route_required",
                    repo=repo.name,
                )

    def _schedule_of(
        self, body: dict[str, Any], preset: Preset
    ) -> tuple[datetime, datetime, str] | None:
        """제출 본문의 예약(M5s §4.1 · 결정 207 · 208) → `(승격 시각, 시작 마감, 시간대 이름)`.

        `start_at`·`start_in_seconds` 가 없으면 None(즉시 실행). 오프셋 없는 시각은 `[display]
        timezone`, 비면 서버 로컬로 읽는다. 잘못된 시각은 400 이고 본문에 거절 코드를 싣는다.
        """
        start_at = body.get("start_at")
        start_in = body.get("start_in_seconds")
        asked_deadline = body.get("start_deadline_seconds")
        if start_at is None and start_in is None:
            if asked_deadline is not None:
                raise ApiError(400, "start_deadline_seconds needs start_at or start_in_seconds")
            return None
        s = self.config.server
        try:
            tz, tz_name = server_zone(self.config.display.timezone)
            not_before = resolve_start(
                start_at,
                start_in,
                now=self.now_fn(),
                tz=tz,
                max_ahead_days=s.schedule_max_ahead_days,
            )
            seconds = effective_deadline_seconds(
                s.schedule_start_deadline_seconds, preset.start_deadline_seconds, asked_deadline
            )
        except ScheduleError as e:
            raise ApiError(400, str(e), code=e.code, error_code=e.code) from e
        assert not_before is not None
        return not_before, not_before + timedelta(seconds=seconds), tz_name

    def _create_with_schedule(
        self, schedule: tuple[datetime, datetime, str] | None, **kwargs: Any
    ) -> tuple[Job, str, str]:
        """`create_job_with_submission` + 예약 열. 같은 예약이 있으면 409 `schedule_exists`. 지정한
        머신이 그사이 지워졌으면 모르는 머신과 같은 400 이다(M5z)."""
        if schedule is not None:
            kwargs["not_before"], kwargs["start_deadline"] = schedule[0], schedule[1]
        try:
            return self.store.create_job_with_submission(**kwargs)
        except TargetGone as e:
            raise ApiError(400, f"unknown machine {e.worker!r} — see rcm machines") from e
        except ReleaseRightGone as e:
            # 문을 지난 뒤 · 잡을 넣기 전에 끝난 거두기(M19 §4.4) — 문과 같은 403 이다
            raise ApiError(
                403,
                str(e),
                code="release_grant_required",
                error_code="release_grant_required",
                repo=e.repo,
                token=e.token,
            ) from e
        except ScheduleExists as e:
            raise ApiError(
                409,
                f"{e} — cancel it first (rcm cancel {e.job_id}) or pick another time",
                code="schedule_exists",
                error_code="schedule_exists",
                job_id=e.job_id,
            ) from e

    @staticmethod
    def _release_auth_kwargs(
        release_auth: dict[str, Any] | None, token: TokenInfo
    ) -> dict[str, Any]:
        """golive 출시면 `create_job_with_submission` 에 넘길 권한 출처와 인증한 토큰(M19 §4.3).
        출시가 아니면 키가 없다 — 그 생성은 오늘과 같은 문장만 돈다."""
        if release_auth is None:
            return {}
        return {
            "release_auth": release_auth,
            "release_token": (token.name, token.sha256 or ""),
        }

    @staticmethod
    def _schedule_fields(
        job: Job, schedule: tuple[datetime, datetime, str] | None
    ) -> dict[str, Any]:
        """제출 응답의 예약 칸 — 정해진 UTC 시각과 해석에 쓴 시간대. 즉시 실행이면 키가 없다."""
        if schedule is None:
            return {}
        return {
            "not_before": iso(job.not_before),
            "start_deadline": iso(job.start_deadline),
            "timezone": schedule[2],
        }

    def _keep_fields(self, job: Job, host: str | None) -> dict[str, Any]:
        """제출 응답의 `keep` 과 정해진 보관 URL(M5p §4.1). keep 이 아니면 `shelf_url` 키가 없다."""
        out: dict[str, Any] = {"keep": bool(job.keep)}
        if job.keep:
            out["shelf_url"] = self.shelf_url(job.id, self.base_url(host))
        return out

    def _placement_fields(
        self, body: dict[str, Any], preset: Preset, token: TokenInfo, pool: str
    ) -> dict[str, Any]:
        """제출 본문 → 잡에 박을 배치 열(M5n §4.5 · §5.1). `pool` 도 돌려준다(지정 잡은 그 풀).

        - `machine`: 점검 프리셋이면 토큰만, 그 밖은 admin(결정 96). 모르는 이름 400, down 409.
        - `--pool` 을 준 `any-capable` 제출은 그 풀에 고정된다(사람이 고른 것이 이긴다, §5.1).
        """
        machine = body.get("machine")
        target: str | None = None
        fingerprint: str | None = None
        if machine is not None:
            if not isinstance(machine, str) or not machine:
                raise ApiError(400, "machine must be a machine id (see rcm machines)")
            now = self.now_fn()
            try:
                view = self.resolve_machine(machine, self.machine_views(now))
            except KeyError as e:
                raise ApiError(400, f"unknown machine {machine!r} — see rcm machines") from e
            except AmbiguousMachine as e:
                raise ApiError(400, str(e)) from e
            if view.id == LOCAL_WORKER and not self._has_local_lanes():
                # 분배 전용(`lanes = 0`) — 「down」이 아니다. 기다려도 오지 않는다(결정 243)
                raise ApiError(
                    409,
                    f"{NO_LOCAL_LANES_MESSAGE}; send it to a worker or leave --machine out",
                    error_code=REASON_NO_CAPABLE_MACHINE,
                    machine=view.id,
                )
            if not view.alive:
                raise ApiError(
                    409,
                    f"machine {view.id} is down — start rcm worker there first",
                    machine=view.id,
                )
            if preset.name not in self.check_preset_names() and not token.admin:
                raise ApiError(
                    403,
                    f"--machine on preset '{preset.name}' needs an admin token "
                    "(any token may target a check preset)",
                )
            target = view.id
            pool = view.pool
            fingerprint = view.report.fingerprint.hash if view.report else None
        capable = (
            preset.placement == PLACEMENT_CAPABLE and target is None and body.get("pool") is None
        )
        return {
            "pool": pool,
            "placement": PLACEMENT_CAPABLE if capable else PLACEMENT_POOL,
            "display_pool": pool if capable else None,
            "target_worker": target,
            "concurrency_scope": preset.concurrency_scope,
            "sample": preset.sample is not False,
            "fingerprint_hash": fingerprint,
        }

    # ── 기기에 SSH 준비(M10 §4.7 ~ §4.10) ────────────────────────────────────

    @property
    def device_ssh(self) -> device_ssh.DeviceSsh:
        got = self.__dict__.get("_device_ssh")
        if got is None:
            got = self.__dict__.setdefault("_device_ssh", device_ssh.DeviceSsh.for_app(self))
        return got

    def worker_ssh(self, token: TokenInfo, body: Any, addr: str | None) -> dict[str, Any]:
        """`POST /worker/ssh` — 거절은 `ApiError` 로 바꿔 준다."""
        try:
            return self.device_ssh.offer(token, body, addr)
        except device_ssh.SshOfferError as e:
            raise ApiError(e.status, e.message, code=e.code) from None

    def devices_ssh_doc(self) -> dict[str, Any]:
        return self.device_ssh.doc()

    def tick_device_ssh(self) -> None:
        self.device_ssh.reconcile()

    def ssh_addr_changed(self, name: str, addr: str | None) -> None:
        """등록 주소가 바뀌면 managed `HostName` 을 고친다. 실패해도 등록은 그대로다."""
        try:
            self.device_ssh.addr_changed(name, addr)
        except Exception as e:  # noqa: BLE001
            self.record_error(f"device ssh: {type(e).__name__}: {_safe(str(e))}")

    def worker_device_doc(self, token: TokenInfo) -> dict[str, Any]:
        """`GET /worker/device`(M10 §4.1) — 그 토큰 이름의 기기 줄 하나.

        M5z 의 줄 만들기를 그대로 부른다. 못 만들면 예외가 그대로 5xx 다(빈 값으로 답하지 않는다).
        그 워커의 세션을 들은 것으로 세지 않는다(§13 26 행)."""
        now = self.now_fn()
        row = next((r for r in self._device_rows(now) if r["name"] == token.name), None)
        if row is None:
            raise ApiError(404, "no such device", code="no_such_device")
        return {"v": 1, "generated_at": iso(now), "device": row}

    def worker_leave(
        self, token: TokenInfo, read_body: Callable[[], Any]
    ) -> tuple[int, dict[str, Any]]:
        """`POST /worker/leave`(M10 §4.1) — 본문은 정확히 `{v: 1, jobs: [정수…]}`.

        이름과 연결한 때는 본문이 아니라 토큰이 말한다. 그 밖의 일은 `remove_device` 가 한다."""
        body = self._read_removal(read_body)
        bad = ApiError(
            400, "the body must be {v: 1, jobs: [job numbers]}", code="bad_device_request"
        )
        if not isinstance(body, dict) or set(body) != {"v", "jobs"}:
            raise bad
        if type(body["v"]) is not int or body["v"] != 1:
            raise bad
        jobs = body["jobs"]
        if not isinstance(jobs, list) or any(type(j) is not int for j in jobs):
            raise bad
        row = {
            "name": token.name,
            "connected_at": device_rules.connected_at_text(token.created_at),
            "jobs": jobs,
        }
        # 삭제가 받아들여진 뒤에만 교체를 취소한다(M9 약속 H, LV118).
        # 낡은 본문의 409 는 교체를 건드리지 않는다
        result = self.remove_device(lambda: row, token)
        self.handover_cancel_for_leave(token.name)  # mutcheck: m9-leave-route-skips-handover-cancel
        return result

    def _page_computers(
        self, token: TokenInfo, addr: str
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """서브 화면의 증명 두 길(M10 §4.6) — (토큰 길, 주소 길). `here_answer` 와 같은 재료다."""
        rows = self._workers()
        worker_hosts = {w.name: self.host_of(w.name) for w in rows}
        alive = {w.name for w in rows if self.worker_alive(w, self.now_fn())}
        local_key = self.local_host_key()
        local_label = pair_core.clean_pair_label(
            socket.gethostname().split(".", 1)[0][: pair_core.PAIR_HOST_NAME_MAX]
        )
        by_addr = computer_by_addr(
            addr, self.heard_addrs(), self._own_ips(), worker_hosts, local_key, local_label, alive
        )
        by_token = computer_of(
            token, self.store.list_tokens(), worker_hosts, local_label, local_key
        )
        return by_token, by_addr

    def devices_here_doc(self, token: TokenInfo, addr: str) -> dict[str, Any]:
        """`GET /api/devices/here`(M10 §4.6) — 이 브라우저의 컴퓨터가 가진 워커 줄만.

        증명이 맞으면 `why: null` 과 그 컴퓨터의 워커 줄이다. 토큰이 컴퓨터를 말하지 못하면
        `no_computer`, 토큰 길과 주소 길이 어긋나면 `address_mismatch` 이고 줄은 비운다.
        못 만들면 예외가 그대로 5xx 다(빈 줄로 답하지 않는다)."""
        now = self.now_fn()
        by_token, by_addr = self._page_computers(token, addr)
        why = leave_proof.page_proof(by_token, by_addr)
        devices: list[dict[str, Any]] = []
        if why is None and by_token is not None:
            mine = set(by_token["workers"])
            devices = [
                r for r in self._device_rows(now) if r["name"] in mine
            ]  # mutcheck: device-here-other-computers
        return {
            "v": 1,
            "generated_at": iso(now),
            "computer": by_token,
            "why": why,
            "devices": devices,
        }

    def leave_this_computer(
        self, token: TokenInfo, addr: str, read_body: Callable[[], Any]
    ) -> tuple[int, dict[str, Any]]:
        """`POST /api/devices/leave`(M10 §4.6 · 결정 629) — 인증은 부른 쪽이 했다.

        차례: 본문 → 증명(토큰 길 · 주소 길 둘 다) → 짝지은 워커인가 → 교체 취소 → 삭제.
        증명과 짝 검사가 거절하면 아무것도 바뀌지 않는다."""
        name, connected_at, shown = _removal_body(self._read_removal(read_body))
        by_token, by_addr = self._page_computers(token, addr)
        why = leave_proof.page_proof(by_token, by_addr, name)
        if why is not None:
            raise ApiError(403, "this page is not on the computer of that device", code=why)
        row = next((r for r in self._device_rows(self.now_fn()) if r["name"] == name), None)
        if row is not None and row["paired"] is not True:  # mutcheck: device-leave-unpaired-allowed
            raise ApiError(
                409,
                "this worker was not paired, so it cannot clean itself up — run `rcm leave` on it",
                code="device_not_paired",
            )
        body = {"name": name, "connected_at": connected_at, "jobs": shown}
        # 삭제가 받아들여진 뒤에만 교체를 취소한다(M9 약속 H, LV124). 낡은 본문이라 409 로 거절되면
        # `offered` · `copying` 교체는 그대로다 — 예외는 취소 앞에서 빠져나간다
        result = self.remove_device(lambda: body, token)
        self.handover_cancel_for_leave(name)  # mutcheck: m9-devices-leave-skips-handover-cancel
        return result

    def worker_spec_for(self, token: TokenInfo, query_pool: str | None = None) -> dict[str, Any]:
        """`GET /worker/spec` — 워커 토큰이면 누구나(등록 전에도 잴 수 있다). 그 토큰의 풀로
        거른다(M5t-c §4.5 · 결정 294 — 풀은 `spec_pool_for`, 프리셋은 `spec_presets_for_pool`).
        거르지 않은 전체를 주는 길은 없다(N2)."""
        try:
            pool = self.spec_pool_for(token, query_pool)
        except CapabilityError as e:
            raise ApiError(e.status, e.message) from e
        return self.worker_spec(pool)

    def worker_capabilities(self, token: TokenInfo, body: Any) -> dict[str, Any]:
        """`POST /worker/capabilities` — 등록된 워커의 보고(§4.2). 세대가 다르면 409.

        M5t-b: 현재 세션만 보고한다 — 세션이 없으면 409 `protocol_required`, 펜싱된 세션은 409
        `session_fenced` 이고 아무것도 반영하지 않는다(RL11)."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        session = self._session_arg(body.get("worker_session_id"))
        if session is None:
            raise self._protocol_required()
        self._current_session(token, session)
        row = self._registered(token)
        try:
            self.receive_capabilities(token.name, row.host_name, body)
        except CapabilityError as e:
            extra = {"code": e.code} if e.code else {}
            raise ApiError(e.status, e.message, **extra) from e
        self._publish_server()
        return {"ok": True, "generation": self.generation}

    def recheck_route(self, machine: str, body: Any, token: TokenInfo) -> dict[str, Any]:
        """`POST /machines/{id}/recheck`(admin) — 점검을 다시 건다. 한 번 제한과 무관하다."""
        if body is None:
            body = {}
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        names = body.get("checks")
        if names is not None and (
            not isinstance(names, list) or not all(isinstance(n, str) for n in names)
        ):
            raise ApiError(400, "checks must be a list of check preset names")
        try:
            answer = self.recheck(machine, names)
        except KeyError as e:
            raise ApiError(404, f"no such machine {machine!r}") from e
        except NoLocalLanes as e:
            # 분배 전용 서버의 `@local` — 제출(`--machine @local`)과 같은 409 다(결정 243)
            raise ApiError(
                409,
                f"{NO_LOCAL_LANES_MESSAGE}; there is nothing to recheck on it",
                error_code=REASON_NO_CAPABLE_MACHINE,
                machine=str(e),
            ) from e
        except MachineDown as e:
            # `rcm run --machine` 과 같은 규칙(결정 106) — 걸어 봐야 기다리기만 한다
            raise ApiError(
                409,
                f"machine {e} is down — start rcm worker there, then recheck",
                machine=str(e),
            ) from e
        except NotACandidate as e:
            # 그 머신은 이 점검의 후보가 아니다(`local_only`) — 걸어 봐야 아무도 못 집는다
            raise ApiError(409, str(e), code="local_only", error_code="local_only") from e
        except ValueError as e:
            raise ApiError(400, str(e)) from e
        self._publish_server()
        return answer  # {"jobs": [...], "skipped": [...]} — 건너뛴 점검은 실패가 아니다

    def submit_internal_check(self, preset: Preset, view: Any, *, fingerprint_hash: str | None):
        """rcm 이 스스로 거는 점검 잡 — 그 워커를 지정한 git_ref 잡(§4.4). 해석 실패는 예외."""
        repo = self.config.repo(preset.repo)
        if repo is None:
            raise GitError(f"preset '{preset.name}' has no repo")
        ref = validate_ref(preset.check_ref)
        timeout = self.config.server.git_resolve_timeout_seconds
        sha = resolve_ref(repo.url, ref, timeout=timeout, credential=repo.credential)
        inputs = validate_inputs(preset, {})
        source = Source(
            mode=MODE_GIT_REF, repo=repo.name, ref=ref, sha=sha, base_sha=sha, dirty=False
        )
        job = self.store.create_job(
            preset=preset.name,
            inputs=inputs,
            key=duration_key(preset, inputs),
            concurrency_group=preset.concurrency_group,
            source=source,
            requester=Requester(name=CHECK_REQUESTER, label=CHECK_LABEL),
            timeout_seconds=preset.timeout_seconds,
            join_key=None,
            now=self.now_fn(),
            state=QUEUED,
            priority=PRIORITY_HIGH,
            pool=view.pool,
            placement=PLACEMENT_POOL,
            target_worker=view.id,
            concurrency_scope=preset.concurrency_scope,
            sample=preset.sample is not False,
            fingerprint_hash=fingerprint_hash,
        )
        self._publish_job(job, job.id)
        self.wake.set()
        return job

    def _local_capability_summary(self) -> str:
        report = self.report_of(LOCAL_WORKER)
        if report is None:
            return "not measured"
        now = self.now_fn()
        verdicts = self.verdicts_for(LOCAL_WORKER, now)
        ok = sum(1 for v in verdicts.values() if v.state == "eligible")
        fp = report.fingerprint.hash or "unknown"
        return f"fingerprint {fp} · {ok}/{len(verdicts)} presets eligible"

    def _parse_priority(self, raw: Any, default: int) -> int:
        """`priority` 값(이름 또는 -1·0·1). 없으면 default(프리셋 기본)."""
        if raw is None:
            return default
        if isinstance(raw, bool):
            raise ApiError(400, "priority must be low, normal, high or -1/0/1")
        if isinstance(raw, int):
            if raw in (-1, 0, 1):
                return raw
            raise ApiError(400, "priority must be low, normal, high or -1/0/1")
        try:
            return priority_from_name(raw)
        except ValueError as e:
            raise ApiError(400, str(e)) from e

    def _requested_pool(self, body: dict[str, Any], preset: Preset) -> str:
        """`pool` 은 프리셋의 기본 풀 또는 `pools` 에 있는 것만. 없으면 프리셋 기본."""
        raw = body.get("pool")
        if raw is None:
            return preset.pool
        allowed = [preset.pool, *preset.pools]
        if not isinstance(raw, str) or raw not in allowed:
            raise ApiError(
                400, f"preset '{preset.name}' runs in pools: {', '.join(allowed)} — not {raw!r}"
            )
        return raw

    def _requested_priority(self, body: dict[str, Any], preset: Preset, token: TokenInfo) -> int:
        priority = self._parse_priority(body.get("priority"), preset.priority)
        if priority > preset.priority and not token.admin:
            raise ApiError(403, "priority above the preset default needs an admin token")
        return priority

    def set_job_priority(
        self, job_id: int, body: dict[str, Any], token: TokenInfo
    ) -> dict[str, Any]:
        """`POST /jobs/{id}/priority` — admin 이 대기 잡의 우선순위를 바꾼다(`rcm bump`)."""
        if not isinstance(body, dict):
            raise ApiError(400, "body must be a JSON object")
        if body.get("priority") is None:
            raise ApiError(400, "priority is required: low, normal or high")
        priority = self._parse_priority(body.get("priority"), 0)
        job = self.store.get_job(job_id)
        if job is None:
            raise ApiError(404, "no such job")
        if not self.store.set_priority(job_id, priority, self.now_fn()):
            raise ApiError(409, f"job is {job.state}, not waiting", state=job.state)
        self._publish_job(None, job_id)
        self.wake.set()
        return {"job_id": job_id, "priority": priority}

    # ── 내용 주소 스냅샷 캐시 (M5) ──────────────────────────────────────────

    def blobs_dir(self) -> Path:
        return self.config.data_dir / "blobs"

    def _blob_prefix(self, token: TokenInfo) -> str:
        return f"{token.name}/" if self.config.server.snapshot_cache_scope == "token" else ""

    def receive_manifest(self, job_id: int, token: TokenInfo, body: Any) -> dict[str, Any]:
        """manifest 를 받아 저장하고 빠진 blob 해시를 돌려준다. 빠진 게 없으면 바로 queued."""
        if not self.config.server.snapshot_cache:
            raise ApiError(404, "snapshot cache is disabled on this server")
        job = self.store.get_job(job_id)
        if job is None:
            raise ApiError(404, "no such job")
        if job.requester.name != token.name and not token.admin:
            raise ApiError(403, "not your job")
        if job.source.mode == MODE_GIT_REF:
            raise ApiError(409, "job takes no tree upload (git_ref source)", state=job.state)
        if job.state != UPLOADING:
            raise ApiError(409, f"job is {job.state}, not uploading", **_upload_conflict(job))
        limit = self.config.server.max_snapshot_bytes
        try:
            manifest = validate_manifest(body, max_bytes=limit)
        except ManifestError as e:
            if "exceeds" in str(e):
                total = 0
                for f in body.get("files", []) if isinstance(body, dict) else []:
                    size = f.get("size") if isinstance(f, dict) else None
                    if isinstance(size, int) and not isinstance(size, bool) and size > 0:
                        total += size
                summary, code, args = outcome.summary("snapshot_too_big", bytes=total, limit=limit)
                self.store.finish(
                    job_id,
                    CANCELLED,
                    now=self.now_fn(),
                    summary=summary,
                    summary_code=code,
                    summary_args=args,
                    cancelled_by="server",
                    only_from=(UPLOADING,),  # 돈 적 없는 잡만 — 홀드를 판단할 그룹이 없다
                )
                self._publish_job(None, job_id)
                raise ApiError(413, f"{summary} — exclude build outputs via .rcmignore") from e
            raise ApiError(400, f"manifest rejected: {e}") from e
        prefix = self._blob_prefix(token)
        have_keys = self.store.have_blobs(prefix + h for h in manifest.unique_hashes)
        # 표에 있어도 파일이 없으면 «없다» 다 — 그 행은 여기서 지운다(다음 협상부터 세션이 올린다).
        # 표만 믿었을 때
        # 세션은 안 올리고 자재화는 죽는 드리프트가 있었다(2026-09-17 · gate-fast 7회 · blobs 행
        # 6,579개 유령).
        stale = stale_blob_keys(self.config.data_dir / "blobs", sorted(have_keys))
        if stale:
            self.store.delete_blobs(stale)
            have_keys.difference_update(stale)
            self.log(f"snapshot: dropped {len(stale)} blob rows without files (job {job_id})")
        have = {k[len(prefix) :] for k in have_keys}
        missing = missing_hashes(manifest, have)
        now = self.now_fn()
        if have_keys:
            self.store.touch_blobs(have_keys, now)
        sizes: dict[str, int] = {}
        for f in manifest.files:
            sizes.setdefault(f.sha256, f.size)
        missing_set = set(missing)
        cached_bytes = sum(f.size for f in manifest.files if f.sha256 not in missing_set)
        doc = {
            "files": [
                {"path": f.path, "mode": f.mode, "size": f.size, "sha256": f.sha256}
                for f in manifest.files
            ],
            "links": [{"path": link.path, "target": link.target} for link in manifest.links],
            "missing": missing,
            "blob_prefix": prefix,
        }
        job_dir = self.job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        # 잠금 밖: 해시 계산(항목 20만 개까지)과 임시 파일 쓰기. 임시 파일 이름은 쓰는 쪽마다
        # 달라서 같은 잡에 manifest 둘이 겹쳐 와도 서로 덮지 않는다. 놓는 것은 잠금 안의
        # `os.replace` 하나다
        tree = manifest_tree_hash(manifest)
        tmp = job_dir / f".manifest.{threading.get_ident()}.json.tmp"
        reused: dict[str, Any] | None = None
        try:
            tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
            with self._upload_finish_lock:
                # 거절(상태 · 반대쪽 내용)은 잡 행 · 잡 폴더에 쓰는 어떤 일보다 먼저다 —
                # 거절된 요청은 잡을 건드리지 않는다(M11 약속 X④)
                current = self.store.get_job(job_id)
                if current is None or current.state != UPLOADING:
                    st = current.state if current else "unknown"
                    raise ApiError(
                        409, f"job was {st} during upload", **_upload_conflict(current, st)
                    )
                if (job_dir / "tree.tar.gz").exists():
                    raise ApiError(
                        409,
                        "job already holds a tar upload — it takes no manifest",
                        code="tar_sent",
                        **_upload_conflict(current),
                    )
                os.replace(tmp, job_dir / "manifest.json")
                self.store.update_source_fields(job_id, cached_bytes=cached_bytes, uploaded_bytes=0)
                self.store.update_received(job_id, 0, now)  # PUT 이 안 오면 abandon 경로가 덮는다
                state = UPLOADING
                if not missing:
                    # `source.bytes` 는 세션이 선언한 트리 크기 그대로
                    state, reused = self._finish_cached_upload(
                        current, tree, current.source.bytes or 0, now
                    )
        finally:
            tmp.unlink(missing_ok=True)  # 성공이 아닌 모든 끝에서 지운다(409 · 검증 실패 · 예외)
        if state is None:  # queued 가 됐다 — supersede · 깨우기는 잠금 밖에서 한다(잠금 안은 짧게)
            state = self._after_upload(current)
        self._publish_job(None, job_id)
        out: dict[str, Any] = {
            "missing": missing,
            "missing_bytes": sum(sizes.get(h, 0) for h in missing),
            "state": state,
        }
        if reused is not None:
            out["reused_from"] = reused
        return out

    def _finish_cached_upload(
        self, job: Job, tree: str, declared: int, now: datetime, *, reuse: bool = True
    ) -> tuple[str | None, dict[str, Any] | None]:
        """업로드 마감 잠금 **안에서** manifest 길(`missing` 이 빈 갈래)과 blob 길이 같이 부른다 —
        `(상태, 재사용이면 reused_from)`. 상태 None 은 `queued` 가 됐다는 뜻이다. 다시 계산한 해시가
        클라이언트가 주장한 해시와 같을 때만 `source_verified` 를 남기고 재사용을 본다. 다르면
        거절하지 않고 지금처럼 돈다(로그 한 줄).

        blob 길(`reuse=False`)은 재사용하지 않는다 — `missing` 이 비지 않았으니 지금처럼 올린 뒤
        돈다(재사용으로 답한 뒤에 클라이언트가 blob 을 올리면 409 로 종료 3 이 된다, F39)."""
        verified: str | None = tree if tree == job.source.tree_hash else None
        if verified is None:
            self.log(
                f"snapshot: job {job.id} claimed tree {str(job.source.tree_hash)[:12]} but its "
                f"manifest hashes to {tree[:12]} — it runs, and is never a reuse source"
            )
        else:
            origin = self._reuse_for_upload(job, now) if reuse else None
            if origin is not None:
                args = self._reused_args(origin)
                got = self.store.reuse_uploading_job(job.id, now, args, tree)
                if got is True:
                    self.log(f"job {job.id}: reused the result of job {origin.id}")
                    return SUCCEEDED, args
                if got == "hold":
                    self.log(f"reuse: job {job.id} runs (group_on_hold)")
                else:
                    current = self.store.get_job(job.id)
                    st = current.state if current else "unknown"
                    raise ApiError(
                        409, f"job was {st} during upload", **_upload_conflict(current, st)
                    )
        if not self.store.mark_uploaded(job.id, declared, now, verified_tree_hash=verified):
            current = self.store.get_job(job.id)
            st = current.state if current else "unknown"
            raise ApiError(409, f"job was {st} during upload", **_upload_conflict(current, st))
        return None, None  # queued — 부르는 쪽이 잠금을 놓은 뒤 `_after_upload` 를 부른다

    def _reuse_for_upload(self, job: Job, now: datetime) -> Job | None:
        """tree 잡의 재사용 원본 — 자격 사건이 있고 지금 설정이 빼지 않고 판정이 REUSE 일 때만."""
        try:
            if not self.store.has_event(job.id, EVENT_REUSE_ELIGIBLE):
                return None
            preset = self.config.preset(job.preset)
            keys = self.store.reuse_keys(job.id)
            if preset is None or keys is None:
                return None
            return self._reuse_origin(
                preset,
                MODE_TREE,
                join_key=keys[0],
                pool=keys[1],
                requester=job.requester.name,
                now=now,
                job_id=job.id,
            )
        except Exception as e:  # noqa: BLE001 — 판정하다 예외가 나면 돌린다(fail-closed)
            self.log(f"reuse: job {job.id} runs (verdict failed: {type(e).__name__})")
            return None

    def receive_blobs(self, job: Job, reader: Any, length: int) -> dict[str, Any]:
        """`PUT …/tree` + `X-RCM-Tree: blobs`: 멤버 이름이 sha256 인 tar.gz → blob 저장소."""
        job_dir = self.job_dir(job.id)
        manifest_path = job_dir / "manifest.json"
        if not manifest_path.is_file():
            raise ApiError(409, "send the manifest before the blobs", state=job.state)
        # 시작할 때 읽은 바이트를 기억한다 — 마감 잠금 안에서 다시 읽어 같아야 한다(M11 결정 632)
        manifest_bytes = manifest_path.read_bytes()
        doc = json.loads(manifest_bytes.decode("utf-8"))
        expected: dict[str, int] = {}
        for f in doc.get("files", []):
            expected.setdefault(f["sha256"], int(f["size"]))
        missing = set(doc.get("missing") or [])
        prefix = doc.get("blob_prefix") or ""
        part = job_dir / "blobs.tar.gz.part"
        received = 0
        try:
            with part.open("wb") as fh:
                while received < length:
                    chunk = reader.read(min(UPLOAD_CHUNK, length - received))
                    if not chunk:
                        break
                    fh.write(chunk)
                    received += len(chunk)
        except (OSError, TimeoutError) as e:
            self._interrupted(job, received, part)
            raise ApiError(400, f"upload interrupted: {type(e).__name__}") from e
        if received < length:
            self._interrupted(job, received, part)
            raise ApiError(400, f"upload interrupted after {_mb(received)}")
        got: set[str] = set()
        stored: list[tuple[str, int]] = []
        thread_id = threading.get_ident()
        try:
            with tarfile.open(part, "r:gz") as tf:
                for member in tf:
                    name = member.name
                    if not _SHA_RE.fullmatch(name) or not member.isfile():
                        raise ApiError(400, "snapshot rejected: blob member is not a sha256 file")
                    if name not in missing:
                        raise ApiError(400, "snapshot rejected: blob not in the missing list")
                    if member.size != expected.get(name):
                        # tar 헤더의 크기가 manifest 와 다르면 내용도 다르다(해시가 맞을 수 없다) —
                        # 디스크에 쓰기 전에 거른다(gzip 폭탄이 선언 크기 이상을 쓰지 못하게)
                        raise ApiError(400, "snapshot rejected: blob hash mismatch (size differs)")
                    src = tf.extractfile(member)
                    if src is None:
                        raise ApiError(400, "snapshot rejected: unreadable blob")
                    final = blob_path(self.blobs_dir(), prefix + name)
                    final.parent.mkdir(parents=True, exist_ok=True)
                    tmp = final.parent / f".{name}.{job.id}.{thread_id}.part"
                    h = hashlib.sha256()
                    size = 0
                    try:
                        with tmp.open("wb") as out:
                            while True:
                                chunk = src.read(UPLOAD_CHUNK)
                                if not chunk:
                                    break
                                h.update(chunk)
                                size += len(chunk)
                                out.write(chunk)
                        if h.hexdigest() != name:
                            raise ApiError(400, "snapshot rejected: blob hash mismatch")
                        if size != expected.get(name):
                            raise ApiError(400, "snapshot rejected: blob size mismatch")
                        if not final.exists():  # 있으면 다른 잡이 먼저 올렸다 — 내용이 같다
                            tmp.replace(final)
                    finally:
                        tmp.unlink(missing_ok=True)  # 실패 · 중복 · OSError 어느 쪽이든 .part 없음
                    got.add(name)
                    stored.append((prefix + name, size))
        except ApiError as e:
            part.unlink(missing_ok=True)
            self.store.finish(
                job.id,
                CANCELLED,
                now=self.now_fn(),
                summary=e.message[:200],
                cancelled_by="server",
                only_from=(UPLOADING,),
            )
            self._publish_job(None, job.id)
            raise
        except (tarfile.TarError, EOFError, OSError) as e:
            part.unlink(missing_ok=True)
            self.store.finish(
                job.id,
                CANCELLED,
                now=self.now_fn(),
                **_finish_outcome("snapshot_rejected", kind=type(e).__name__),
                cancelled_by="server",
                only_from=(UPLOADING,),
            )
            self._publish_job(None, job.id)
            raise ApiError(400, "snapshot rejected: not a valid tar.gz") from e
        part.unlink(missing_ok=True)
        absent = missing - got
        if absent:
            summary, _code, _args = outcome.summary("snapshot_blobs_missing", count=len(absent))
            self.store.finish(
                job.id,
                CANCELLED,
                now=self.now_fn(),
                summary=summary,
                cancelled_by="server",
                only_from=(UPLOADING,),
            )
            self._publish_job(None, job.id)
            raise ApiError(400, summary)
        now = self.now_fn()
        if stored:
            self.store.record_blobs(stored, now)
        # 잠금 밖: 시작할 때 읽은 바이트로 해시를 계산한다. 잠금 안에서는 그 바이트가 지금의
        # `manifest.json` 과 같은지만 본다 — 같은 바이트이므로 사건의 해시는 놓인 파일의 해시다
        # 한도는 그 manifest 자신의 크기다 — 받을 때 이미 검증했고, 그 사이 reload 가 줄인
        # 한도로 다시 재면 이미 올린 업로드가 500 으로 죽는다
        total = sum(int(f["size"]) for f in doc.get("files", []))
        tree = manifest_tree_hash(validate_manifest(doc, max_bytes=total))
        declared = job.source.bytes if job.source.bytes is not None else received
        with self._upload_finish_lock:
            current = self.store.get_job(job.id)
            if current is None or current.state != UPLOADING:
                st = current.state if current else "unknown"
                raise ApiError(409, f"job was {st} during upload", **_upload_conflict(current, st))
            if manifest_path.read_bytes() != manifest_bytes:
                # 그 사이 두 번째 manifest 가 왔다 — 클라이언트는 새 manifest 의 `missing` 으로 다시
                # 올린다. 잡은 `uploading` 그대로다
                raise ApiError(
                    409, "manifest changed during the blob upload", **_upload_conflict(current)
                )
            self.store.update_source_fields(job.id, uploaded_bytes=received)
            queued, _ = self._finish_cached_upload(current, tree, declared, now, reuse=False)
        state = self._after_upload(job) if queued is None else queued  # 잠금 밖
        self._publish_job(None, job.id)
        return {"job_id": job.id, "state": state, "bytes": received, "blobs": len(stored)}

    def _submit_git_ref(
        self,
        preset: Preset,
        inputs: dict[str, Any],
        src: dict[str, Any],
        label: str,
        token: TokenInfo,
        body: dict[str, Any],
        host: str | None = None,
        priority: int = 0,
        pool: str = DEFAULT_POOL,
        link: JobLink | None = None,
        placed: dict[str, Any] | None = None,
        *,
        supersede: bool = True,
        keep: bool = False,
        schedule: tuple[datetime, datetime, str] | None = None,
        retry: dict[str, Any] | None = None,
        via_release_route: bool = False,
        rerun_sha: str | None = None,
        release_auth: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """git_ref 제출:ref 검증 → 원격에서 sha 확정(DB 락 밖) → 합류 판정 → (재사용) → queued.

        예약이면(M5s) sha 는 지금 정하고(제출 규칙 그대로) 잡은 `scheduled` 로 선다. 합류하지 않고
        supersede 는 승격할 때 부른다."""
        placed = dict(placed or {})
        repo = self.config.repo(preset.repo)
        if repo is None:
            raise ApiError(400, f"preset '{preset.name}' has no repo configured")
        raw_ref = src.get("ref")
        if not isinstance(raw_ref, str):
            raise ApiError(400, "source.ref must be a string")
        try:
            ref = validate_ref(raw_ref)
        except ValueError as e:
            raise ApiError(400, f"source.ref: {e}") from e
        timeout = self.config.server.git_resolve_timeout_seconds
        # 다시 돌리기(`rerun_sha`)는 ref 를 다시 풀지 않는다 — 그 커밋을 다시 돌린다(M11 §4.9)
        if rerun_sha is None and not self._resolve_sem.acquire(timeout=timeout):
            raise ApiError(503, "too many ref resolutions in flight — retry shortly")
        try:
            sha = (
                rerun_sha
                if rerun_sha is not None
                else resolve_ref(repo.url, ref, timeout=timeout, credential=repo.credential)
            )
        except GitTimeout as e:
            raise ApiError(504, f"resolving '{ref}' timed out after {timeout}s") from e
        except GitError as e:
            # 잡이 없으니 잡 로그도 없다 — git 의 stderr(URL 이 섞일 수 있다)는 서버 로그에만 남긴다
            for line in (e.stderr or "").strip().splitlines()[-STDERR_TAIL_LINES:]:
                self.log(f"resolve '{ref}' in repo '{repo.name}': [git] {line}")
            raise ApiError(502, f"cannot resolve '{ref}' in repo '{repo.name}': {e}") from e
        finally:
            if rerun_sha is None:
                self._resolve_sem.release()
        source = Source(
            mode=MODE_GIT_REF, repo=repo.name, ref=ref, sha=sha, base_sha=sha, dirty=False
        )
        now = self.now_fn()
        key = duration_key(preset, inputs)
        jk = join_key(preset.name, inputs, source.identity)
        want_join = self.config.server.join_duplicates and body.get("join", True) is not False
        want_join = want_join and placed.get("target_worker") is None
        want_join = want_join and schedule is None  # 예약은 합류 안 함(결정 226)
        retry = retry or {}
        if want_join:
            # 얼린 반복 정책이 같은 잡에만 붙는다(M5s · #256 검증) — 합류자는 그 잡의 정책을 받는다
            joined = self.store.join_or_bump_with_submission(
                jk, token.name, label, priority, now, keep=keep, **retry
            )
            if joined is not None:
                existing, sid, cancel_token = joined
                self._publish_job(None, existing.id)
                return 200, {
                    "job_id": existing.id,
                    "joined": True,
                    "state": existing.state,
                    "priority": existing.priority,
                    "placement": self.submission_placement(preset, existing),
                    "sha": existing.source.sha,
                    "url": f"{self.base_url(host)}/#/jobs/{existing.id}",
                    "submission": {"id": sid, "cancel_token": cancel_token},
                    **self._keep_fields(existing, host),
                }
        # 재사용(M11 약속 G①) — git_ref 는 프리셋이 `reuse = true` 를 적을 때만 켜진다.
        # 서버가 정한 sha 의 잡만 원본이 될 수 있다(만들 때 `source_verified`). 판정은 트랜잭션
        # 밖이고(DB 읽기 몇 번), 열린 홀드 확인과 잡 쓰기가 한 트랜잭션이다
        origin = None
        if self._reuse_eligible(
            preset, MODE_GIT_REF, body, placed, schedule, keep, via_release_route
        ):
            try:
                origin = self._reuse_origin(
                    preset,
                    MODE_GIT_REF,
                    join_key=jk,
                    pool=pool,
                    requester=token.name,
                    now=now,
                    job_id=None,
                )
            except Exception as e:  # noqa: BLE001 — 판정하다 예외가 나면 돌린다(fail-closed)
                self.log(f"reuse: submission runs (verdict failed: {type(e).__name__})")
        if origin is not None:
            args = self._reused_args(origin)
            try:
                job, sid, cancel_token = self._create_with_schedule(
                    None,
                    participant=token.name,
                    preset=preset.name,
                    inputs=inputs,
                    key=key,
                    concurrency_group=preset.concurrency_group,
                    source=source,
                    requester=Requester(name=token.name, label=label),
                    timeout_seconds=preset.timeout_seconds,
                    join_key=jk,
                    now=now,
                    state=QUEUED,
                    priority=priority,
                    pool=pool,
                    link=link,
                    keep=keep,
                    no_supersede=not supersede,
                    verified={"sha": sha},
                    reused=args,
                    **retry,
                    **{**placed, "sample": False},
                )
            except ReuseBlocked:
                self.log("reuse: submission runs (group_on_hold)")
            else:
                self.log(f"job {job.id}: reused the result of job {origin.id}")
                self._publish_job(job, job.id)
                return 201, {
                    "job_id": job.id,
                    "joined": False,
                    "state": job.state,
                    "priority": job.priority,
                    "pool": job.pool,
                    "placement": self.submission_placement(preset, job),
                    "sha": sha,
                    "url": f"{self.base_url(host)}/#/jobs/{job.id}",
                    "submission": {"id": sid, "cancel_token": cancel_token},
                    "reused_from": args,
                    **self._keep_fields(job, host),
                }
        job, sid, cancel_token = self._create_with_schedule(
            schedule,
            participant=token.name,
            preset=preset.name,
            inputs=inputs,
            key=key,
            concurrency_group=preset.concurrency_group,
            source=source,
            requester=Requester(name=token.name, label=label),
            timeout_seconds=preset.timeout_seconds,
            join_key=jk,
            now=now,
            state=QUEUED if schedule is None else SCHEDULED,
            priority=priority,
            pool=pool,
            link=link,
            keep=keep,
            no_supersede=not supersede,
            verified={"sha": sha},
            **retry,
            **placed,
            **self._release_auth_kwargs(release_auth, token),
        )
        if supersede and schedule is None:
            # 제출이 곧 queued 다 — 이 자리가 git_ref 잡의 「큐에 들어온 순간」이다(M5o 결정 111).
            # 우선순위를 물려받았을 수 있으니 응답은 다시 읽은 잡으로 쓴다.
            self._supersede_after_queue(job.id)
            job = self.store.get_job(job.id) or job
        self._publish_job(job, job.id)
        if schedule is None:
            self.wake.set()
        return 201, {
            **self._schedule_fields(job, schedule),
            "job_id": job.id,
            "joined": False,
            "state": job.state,
            "priority": job.priority,
            "pool": job.pool,
            "placement": self.submission_placement(preset, job),
            "sha": sha,
            "url": f"{self.base_url(host)}/#/jobs/{job.id}",
            "submission": {"id": sid, "cancel_token": cancel_token},  # 잡 행과 같은 트랜잭션
            **self._keep_fields(job, host),
        }

    def _supersede_after_queue(self, job_id: int) -> list[int]:
        """잡이 `queued` 가 된 **바로 뒤**에 같은 브랜치의 옛 잡을 치운다(M5o §2 · 결정 111).

        부르는 자리는 둘이다 — tree 잡은 업로드가 끝나 `mark_uploaded` 가 참일 때(manifest ·
        blob · tar 세 길), git_ref 잡은 제출이 커밋된 뒤. 업로드 중인 새 잡은 아직 아무것도
        치우지 않으므로 업로드가 깨지거나 서버가 다시 떠도 옛 잡만 남는다(A10 · A11).

        모드는 **지금** 설정의 프리셋에서 읽는다 — reload 로 켠 것은 다음에 queued 가 되는 잡부터
        먹고, 이미 큐에 있는 잡을 소급해 치우지는 않는다(A20). 후보는 트랜잭션 밖의 스냅샷이고
        `Store.supersede` 가 안에서 다시 판정한다(A17 · A18).

        실패해도 던지지 않는다: 잡은 이미 큐에 있고, 업로드 응답을 500 으로 만들면 세션은 큐에
        있는 잡을 실패로 읽는다. 치우지 못한 옛 잡은 오늘처럼 남을 뿐이다.
        """
        with self._no_supersede_lock:
            if job_id in self._no_supersede:
                self._no_supersede.discard(job_id)
                return []
        try:
            job = self.store.get_job(job_id)
            if job is not None and job.no_supersede:
                return []  # 제출이 끈 것을 잡 행에 얼렸다(M5s 결정 237) — 재시작해도 잊지 않는다
            if job is not None and job.retry_of is not None:
                # 반복의 다음 시도(M5s)는 새 제출이 아니라 이어서 도는 것이다 — 승격할 때 치울
                # 옛 잡이 없다. 옛 sha 를 물려받았으므로 판정에 넣으면 더 새 커밋을 치운다(#256 P1)
                return []
            preset = self.config.preset(job.preset) if job is not None else None
            mode = preset.supersede if preset is not None else SUPERSEDE_OFF
            if job is None or mode == SUPERSEDE_OFF:
                return []
            if self.config.server.cancel_requires_submission_token:
                # 남의 잡은 그 잡의 취소 비밀이 있어야 취소된다 — supersede 는 토큰 이름만 보므로
                # 그 약속을 우회한다. 건너뛴다(§10 · `rcm check` 가 warn 으로 말한다)
                self.log(f"job {job_id}: supersede skipped: cancel_requires_submission_token")
                return []
            olds = superseded_by(job, self.store.list_active(), mode)
            if not olds:
                return []
            taken = self.store.supersede(
                job_id,
                olds,
                self.now_fn(),
                mode=mode,
                grace_seconds=self.config.server.grace_seconds,
            )
        except Exception as e:  # noqa: BLE001 — 위 docstring: 큐에 든 잡의 응답을 깨지 않는다
            self.log(f"supersede after job {job_id} failed: {type(e).__name__}: {e}")
            return []
        if taken:
            self.log(f"job {job_id} superseded " + ", ".join(f"#{i}" for i in taken))
            for old in taken:
                self._publish_job(None, old)
            self.wake.set()
        return taken

    # ── 업로드 ──────────────────────────────────────────────────────────────

    def begin_upload(
        self, job_id: int, token: TokenInfo, length: int, *, blobs: bool = False
    ) -> Job:
        """`PUT …/tree` 의 첫 검사. `blobs` 는 `X-RCM-Tree: blobs` 헤더다 — 디스패치가 본문을 읽기
        전에 헤더를 먼저 읽어 넘긴다(M11 결정 632). manifest 를 받은 잡에 헤더 없이 온 tar 는 크기
        검사보다 **먼저** 409 `manifest_sent` 다 — 크기 검사의 413 은 잡을 취소하므로 순서가 바뀌면
        큰 tar 한 번이 manifest 를 올려 둔 잡을 죽인다."""
        job = self.store.get_job(job_id)
        if job is None:
            raise ApiError(404, "no such job")
        if job.requester.name != token.name and not token.admin:
            raise ApiError(403, "not your job")
        if job.source.mode == MODE_GIT_REF:
            raise ApiError(409, "job takes no tree upload (git_ref source)", state=job.state)
        if job.state != UPLOADING:
            raise ApiError(409, f"job is {job.state}, not uploading", **_upload_conflict(job))
        if not blobs and (self.job_dir(job_id) / "manifest.json").is_file():
            raise ApiError(
                409,
                "job already holds a manifest — send its blobs with X-RCM-Tree: blobs",
                code="manifest_sent",
                **_upload_conflict(job),
            )
        limit = self.config.server.max_snapshot_bytes
        if length > limit:
            summary, code, args = outcome.summary("snapshot_too_big", bytes=length, limit=limit)
            self.store.finish(
                job_id,
                CANCELLED,
                now=self.now_fn(),
                summary=summary,
                summary_code=code,
                summary_args=args,
                cancelled_by="server",
                only_from=(UPLOADING,),  # 돈 적 없는 잡만 — 홀드를 판단할 그룹이 없다
            )
            self._publish_job(None, job_id)
            raise ApiError(413, f"{summary} — exclude build outputs via .rcmignore")
        return job

    def receive_upload(self, job: Job, reader: Any, length: int) -> dict[str, Any]:
        """본문을 64KB 씩 파일로 흘린다. 끊기면 cancelled 로 남기고 예외."""
        job_dir = self.job_dir(job.id)
        job_dir.mkdir(parents=True, exist_ok=True)
        part = job_dir / "tree.tar.gz.part"
        final = job_dir / "tree.tar.gz"
        received = 0
        last_db = time.monotonic()
        try:
            with part.open("wb") as fh:
                while received < length:
                    chunk = reader.read(min(UPLOAD_CHUNK, length - received))
                    if not chunk:
                        break
                    fh.write(chunk)
                    received += len(chunk)
                    if time.monotonic() - last_db >= 1.0:
                        self.store.update_received(job.id, received, self.now_fn())
                        last_db = time.monotonic()
        except (OSError, TimeoutError) as e:
            self._interrupted(job, received, part)
            raise ApiError(400, f"upload interrupted: {type(e).__name__}") from e
        if received < length:
            self._interrupted(job, received, part)
            raise ApiError(400, f"upload interrupted after {_mb(received)}")
        # 마감은 잠금 하나 안에서 한다(M11 결정 632) — 상태 · 반대쪽 내용을 먼저 보고(거절은
        # 잡 행 · 잡 폴더에 쓰기 전이다), 그 뒤에 내용 파일을 놓고 잡 행을 쓴다. tar 길은 사건을
        # 남기지 않는다(내용을 풀지 않고는 해시를 낼 수 없다) — 원본도 재사용 답도 되지 못한다
        with self._upload_finish_lock:
            current = self.store.get_job(job.id)
            if current is None or current.state != UPLOADING:
                part.unlink(missing_ok=True)
                st = current.state if current else "unknown"
                raise ApiError(409, f"job was {st} during upload", **_upload_conflict(current, st))
            if (job_dir / "manifest.json").exists():
                part.unlink(missing_ok=True)
                raise ApiError(
                    409,
                    "job already holds a manifest — send its blobs with X-RCM-Tree: blobs",
                    code="manifest_sent",
                    **_upload_conflict(current),
                )
            part.replace(final)
            self.store.update_source_fields(job.id, uploaded_bytes=received, cached_bytes=0)
            if not self.store.mark_uploaded(job.id, received, self.now_fn()):
                final.unlink(missing_ok=True)
                current = self.store.get_job(job.id)
                state = current.state if current else "unknown"
                raise ApiError(
                    409, f"job was {state} during upload", **_upload_conflict(current, state)
                )
        state = self._after_upload(job)
        self._publish_job(None, job.id)
        return {"job_id": job.id, "state": state, "bytes": received}

    def _after_upload(self, job: Job) -> str:
        """`mark_uploaded` 가 참인 뒤 — 업로드를 마치는 세 길(manifest · blob · tar)이 같이 부른다.

        즉시 실행한 잡은 지금 `queued` 다 — 큐에 들어온 순간이므로 supersede 를 부르고(결정 111)
        레인을 깨운다. 예약 잡(M5s §4.1)은 `scheduled` 로 갔다: supersede 는 승격할 때 부르고 깨울
        레인도 없다. 응답의 `state` 는 그 실제 상태다.
        """
        if job.not_before is not None:
            return SCHEDULED
        self._supersede_after_queue(job.id)
        self.wake.set()
        return QUEUED

    def _forget_no_supersede(self, job_id: int) -> None:
        """`"supersede": false` 표시를 지운다 — 그 잡의 업로드가 끝나지 못하고 닫혔다."""
        with self._no_supersede_lock:
            self._no_supersede.discard(job_id)

    def _interrupted(self, job: Job, received: int, part: Path) -> None:
        part.unlink(missing_ok=True)
        self.store.finish(
            job.id,
            CANCELLED,
            now=self.now_fn(),
            **_finish_outcome("upload_interrupted", bytes=received),
            cancelled_by="server",
            only_from=(UPLOADING,),
        )
        self._publish_job(None, job.id)

    # ── 다시 돌리기(M11 결정 649) ─────────────────────────────────────────────

    def run_again(
        self, job_id: int, token: TokenInfo, host: str | None = None
    ) -> tuple[int, dict[str, Any]]:
        """`POST /jobs/{id}/run-again` — 재사용 잡 #B 를 **실제로** 다시 돌린다(§4.9).

        그 재사용 잡의 요청자나 admin 만 부른다(`receive_manifest` 의 본 — 서버의 범위와
        상관없이, 남의 커밋하지 않은 트리를 자기 이름으로 돌리고 그 로그를 읽게 되면 안 된다).
        새 제출은 #B 의 프리셋 · 입력 · 우선순위 · 링크 · **풀**(`display_pool` 이 있으면 그것 —
        후보 질의가 쓴 풀)로, `reuse: false` 다. `POST /jobs` 와 같은 `submit` 을 지나므로 같은
        검사 · 같은 답이다(모르는 프리셋 · 허락되지 않은 풀 400, 원격 금지 409 …). 요청자는
        누른 토큰이다.

        - git_ref: 같은 `ref` 와 **같은 sha** — ref 를 다시 풀지 않는다(`rerun_sha`).
        - tree: #B 의 `manifest.json` 의 blob 이 모두 있는지 **잡을 만들기 전에** 본다. 하나라도
          없으면 409 `source_gone`. 다 있으면 새 잡을 만들고 그 manifest 를 복사해 manifest 길의
          마감(`_finish_cached_upload`)으로 넘긴다 — 해시 비교 · `source_verified` · `queued`."""
        job = self.store.get_job(job_id)
        if job is None:
            raise ApiError(404, "no such job")
        if job.requester.name != token.name and not token.admin:
            raise ApiError(403, "not your job")
        if reused_from(job) is None:
            raise ApiError(
                409,
                f"job #{job_id} did not reuse another job's result — nothing to run again",
                code="job_not_reused",
                state=job.state,
            )
        keys = self.store.reuse_keys(job_id)
        preset = self.config.preset(job.preset)
        priority = job.priority
        if preset is not None and not token.admin and priority > preset.priority:
            # 지금 프리셋의 기본값을 넘는 우선순위는 admin 만 건다 — 프리셋이 그 사이 낮아졌으면
            # 이어받은 값 때문에 누를 때마다 403 이 나지 않게 낮춘다
            priority = preset.priority
        body: dict[str, Any] = {
            "preset": job.preset,
            "inputs": dict(job.inputs),
            "priority": priority,
            # 같은 브랜치의 더 새 작업을 치우지 않는다 — 옛 결과를 다시 도는 일이 새 커밋의 대기
            # 잡을 취소하면 안 된다(재시도 길이 옛 sha 로 그 무리를 비우지 않는 것과 같다)
            "supersede": False,
            "reuse": False,  # 같은 제출이 다시 재사용으로 답하면 「다시 돌리기」가 아니다
        }
        if job.placement != PLACEMENT_CAPABLE:
            # any-capable 잡은 풀에 묶지 않는다 — 풀로 묶으면 원본을 통과시킨 머신이 못 집는다
            body["pool"] = keys[1] if keys is not None else job.pool
        if job.retry_disabled:
            body["retry"] = False
        if job.requester.name == token.name:
            body["requester_label"] = job.requester.label  # 이름표를 잇는다(admin 이 누르면 아니다)
        if job.link is not None:
            body["link"] = {"url": job.link.url, "label": job.link.label}
        if keys is not None and keys[0] is not None and preset is not None:
            # 업로드 중이라 곧 재사용으로 끝날 수 있는 같은 키의 잡에는 붙지 않는다 — 붙으면
            # 「다시 돌리는 중」인데 아무것도 돌지 않는다
            joinable = self.store.find_joinable(
                keys[0], retry=preset.retry, retry_disabled=job.retry_disabled
            )
            if (
                joinable is not None
                and joinable.state == UPLOADING
                and self.store.has_event(joinable.id, EVENT_REUSE_ELIGIBLE)
            ):
                body["join"] = False
        src = job.source
        if src.mode == MODE_GIT_REF:
            if not src.ref or not src.sha:
                raise ApiError(409, "the commit is not recorded", code="source_gone")
            body["source"] = {"mode": MODE_GIT_REF, "ref": src.ref}
            _status, resp = self.submit(body, token, host, rerun_sha=src.sha)
            return 200, resp
        # 잡을 만들기 전에 — 없거나 깨졌으면 409 source_gone. 검사한 바이트를 새 잡에 그대로 쓴다
        tree, raw = self._run_again_manifest(job)
        body["source"] = {
            "mode": MODE_TREE,
            "repo": src.repo,
            "branch": src.branch,
            "base_sha": src.base_sha,
            "dirty": src.dirty,
            "tree_hash": src.tree_hash,
            "bytes": src.bytes,
        }
        _status, resp = self.submit(body, token, host)
        if resp.get("joined") or resp.get("state") != UPLOADING:
            return 200, resp  # 같은 키의 활성 실제 실행에 붙었다(지금 규칙) — 올릴 것이 없다
        new_id = int(resp["job_id"])
        try:
            state = self._run_again_finish(new_id, raw, tree)
        except ApiError:
            raise
        except Exception as e:  # noqa: BLE001 — 복사 · 마감 중 어떤 오류든 올리다 만 잡을 남기지 않는다
            self.store.finish(
                new_id,
                CANCELLED,
                now=self.now_fn(),
                **_finish_outcome("snapshot_rejected", kind=type(e).__name__),
                cancelled_by="server",
                only_from=(UPLOADING,),
            )
            self._publish_job(None, new_id)
            raise
        out = {k: v for k, v in resp.items() if k not in ("upload", "cache")}
        out["state"] = state
        return 200, out

    def _run_again_manifest(self, job: Job) -> tuple[Any, bytes]:
        """#B 의 `manifest.json` 을 읽고 그 blob 이 모두 서버에 있는지 본다 — `(검증된 manifest,
        읽은 바이트)` 를 돌려준다. 새 잡은 그 바이트를 쓴다(원본 폴더를 다시 읽지 않는다).
        없거나 읽지 못하거나 객체가 아니거나 blob 이 하나라도 없으면 409 `source_gone`(잡은 만들지
        않는다). blob 키의 접두어는 #B 의 manifest 가 적은 `blob_prefix` 다(#B 를 올린 토큰의
        것이다 — 누른 토큰의 것이 아니다)."""
        gone = ApiError(
            409,
            f"the files of job #{job.id} are no longer on the server — submit again from the "
            "work folder",
            code="source_gone",
        )
        path = self.job_dir(job.id) / "manifest.json"
        try:
            raw = path.read_bytes()
            doc = json.loads(raw.decode("utf-8"))
            # 한도는 그 manifest 자신의 크기다 — 받을 때 이미 검증했고, 그 뒤 줄어든 서버 한도로
            # 다시 재면 멀쩡한 원본이 거절된다
            own_size = sum(int(f["size"]) for f in doc.get("files", []))
            manifest = validate_manifest(doc, max_bytes=own_size)
            prefix = doc.get("blob_prefix") or ""
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ManifestError):
            raise gone from None
        keys = {prefix + h for h in manifest.unique_hashes}
        have = self.store.have_blobs(keys)
        # 표에 있어도 파일이 없으면 «없다» 다 — `receive_manifest` 와 같은 규칙
        stale = stale_blob_keys(self.blobs_dir(), sorted(have))
        if stale:
            self.store.delete_blobs(stale)
            have.difference_update(stale)
        if set(keys) - set(have):
            raise gone
        self.store.touch_blobs(have, self.now_fn())  # 이어지는 마감 전에 정리가 지우지 않게
        return manifest, raw

    def _run_again_finish(self, new_id: int, raw: bytes, manifest: Any) -> str:
        """새 잡의 폴더에 #B 의 manifest(검사한 바이트)를 놓고 업로드를 마감한다 —
        `receive_manifest` 의 마감과 같은 잠금 · 같은 함수다. 반환은 잡의 상태."""
        job_dir = self.job_dir(new_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        tmp = job_dir / f".manifest.{threading.get_ident()}.json.tmp"
        tmp.write_bytes(raw)
        now = self.now_fn()
        tree = manifest_tree_hash(manifest)
        cached = sum(f.size for f in manifest.files)
        try:
            with self._upload_finish_lock:
                current = self.store.get_job(new_id)
                if current is None or current.state != UPLOADING:
                    st = current.state if current else "unknown"
                    raise ApiError(
                        409, f"job was {st} during upload", **_upload_conflict(current, st)
                    )
                os.replace(tmp, job_dir / "manifest.json")
                self.store.update_source_fields(new_id, cached_bytes=cached, uploaded_bytes=0)
                self.store.update_received(new_id, 0, now)
                state, _ = self._finish_cached_upload(
                    current, tree, current.source.bytes or 0, now, reuse=False
                )
        finally:
            tmp.unlink(missing_ok=True)
        if state is None:  # queued — supersede · 깨우기는 잠금 밖에서
            state = self._after_upload(current)
        self._publish_job(None, new_id)
        return state

    # ── 취소 · 정지 ─────────────────────────────────────────────────────────

    def cancel(
        self, job_id: int, token: TokenInfo, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """`POST /jobs/{id}/cancel` — 본문 `{"cancel_token": …}` 은 선택(M5j G5 · 결정 87).

        맞는 capability 가 오면 **그 역할대로**: `cancel_job` 은 잡을 취소하고 `leave_submission`
        은 그 참여자만 나간다(잡은 계속). 비밀이 없거나 안 맞으면 — 키가 꺼져 있으면(기본 ·
        0.2.x 호환) 오늘 규칙(요청자 이름 · 합류자 · admin), 켜져 있으면 admin 만이고 나머지는
        403 이다. 비-admin 의 강제 우회는 없다 — 옛 공유 토큰 권한을 되살리면 이 기능은 없는
        것과 같다(Codex 리뷰 규칙 위반 표). 비밀은 응답·로그 어디에도 다시 쓰지 않는다.
        """
        job = self.store.get_job(job_id)
        if job is None:
            raise ApiError(404, "no such job")
        # 반복 사슬(M5s 결정 228) — 사슬의 어느 id 로 와도 살아 있는 머리 시도로 돌린다. 제출
        # capability 는 뿌리에 있으므로 비밀은 뿌리 id 로 맞춘다. 합류자 행은 머리에 있다
        root = job.chain_root
        job = self.store.chain_head(job)
        job_id = job.id
        cancel_token = (body or {}).get("cancel_token") if isinstance(body, dict) else None
        if cancel_token is not None and (
            not isinstance(cancel_token, str) or len(cancel_token) > 200
        ):
            raise ApiError(400, "cancel_token must be a string")
        capability = self.store.submission_role(root, cancel_token) if cancel_token else None
        if capability is not None:
            submission_id, role, participant = capability
            if role == ROLE_LEAVE_SUBMISSION:
                # 그 참여자만 나간다 — 비밀은 그것을 받은 토큰 이름만 쓸 수 있고(M5l S6) 한 번만
                # 통한다: 행 확인·삭제·joiner 삭제가 `consume_leave` 의 한 트랜잭션이라 같은
                # 비밀의 동시 요청은 하나만 200 이다. 이름 행(joiners)은 요청자가 아닐 때만
                # 같이 뺀다(요청자 본인의 두 번째 세션은 이름 행이 없다).
                if participant != token.name:
                    raise ApiError(
                        403,
                        "not your submission — that cancel token belongs to another participant",
                        error_code="cancel_token_mismatch",
                    )
                consumed = self.store.consume_leave(
                    root,
                    submission_id,
                    participant,
                    drop_joiner=job.requester.name != participant,
                    joiner_job_id=job_id,
                )
                if not consumed:
                    raise ApiError(
                        403,
                        "not your submission — that cancel token was already used",
                        error_code="cancel_token_used",
                    )
                self._publish_job(None, job_id)
                return {"left": True, "job_id": job_id, "job_state": job.state}
            if role == ROLE_CANCEL_JOB:
                return self._cancel_job(job, token)
            # 화이트리스트 밖의 role(M5l S10) — DB 손상·수동 복구·미래 값이 취소 권한이 되면
            # 안 된다. 비밀은 로그에도 안 쓴다; 행 번호와 role 만.
            self.log(
                f"cancel job #{job_id}: submission {submission_id} has unknown role "
                f"{role!r} — refused"
            )
            raise ApiError(403, "not your submission", error_code="cancel_token_role")
        if self.config.server.cancel_requires_submission_token and not token.admin:
            raise ApiError(
                403,
                "not your submission — pass the cancel token from the submission "
                "(rcm cancel --cancel-token …)",
                error_code="cancel_token_required",
            )
        is_requester = job.requester.name == token.name
        is_joiner = any(j.name == token.name for j in job.joiners)
        if not (token.admin or is_requester or is_joiner):
            raise ApiError(403, "not your job")
        if is_joiner and not is_requester and not token.admin:
            # 합류자는 자기 대기만 빠진다(오너 결정 16)
            self.store.remove_joiner(job_id, token.name)
            self._publish_job(None, job_id)
            return {"left": True, "job_id": job_id, "job_state": job.state}
        return self._cancel_job(job, token)

    def _cancel_job(self, job: Job, token: TokenInfo) -> dict[str, Any]:
        """권한 판정이 끝난 뒤의 취소 — 대기 잡은 즉시, 도는 잡은 `cancelling`(SIGTERM → grace).

        반복 사슬(M5s)의 머리가 바로 그 순간 `retried` 로 닫히면 새 머리가 생긴다 — 그 머리를 다시
        읽어 한 번 더 보낸다. 사람의 취소가 반복 사이에 떨어져 409 로 사라지면 안 된다."""
        new_state: str | None = None
        for _ in range(3):
            job_id = job.id
            if job.is_terminal:
                raise ApiError(409, f"job already finished ({job.state})", state=job.state)
            new_state = self.store.request_cancel(
                job_id, token.name, self.now_fn(), self.config.server.grace_seconds
            )
            if new_state is not None or job.chain_id is None:
                break
            job = self.store.chain_head(self.store.get_job(job_id) or job)
        self._publish_job(None, job_id)
        self.wake.set()
        return {"job_id": job_id, "state": new_state or job.state}

    #: 다시 읽어도 **적용되지 않는** 구역. 긴 수명 스레드(워커 · Janitor · Notifier ·
    #: HostSampler)가 기동 때 설정 객체를 붙잡아 가서, `self.config` 만 갈아 끼우면 그쪽은
    #: 옛 값으로 계속 돈다. 조용히 안 먹는 것보다 **거절하고 이름을 대는 것**이 낫다 —
    #: `lanes = 3` 이 아무 일도 안 하는 걸 한참 뒤에 알게 되는 게 제일 비싸다.
    RELOADABLE_NOT: tuple[str, ...] = ("server", "estimate", "host", "display", "notify")

    def reload_config(self, *, dry_run: bool = False) -> dict[str, Any]:
        """설정 파일을 다시 읽어 **프리셋과 저장소만** 갈아 끼운다(M5m). 재시작이 아니다.

        reload 끼리는 겹치지 않는다 — 잠금을 **파일을 읽기 앞에서** 쥔다. 읽은 뒤에 쥐면 먼저 읽은
        reload 가 다른 reload 가 꽂고 간 뒤에 자기 옛 설정을 꽂고, 안쪽이 `_config_settling` 을
        먼저 풀어 바깥쪽이 꽂는 사이의 틈이 열린다. 꽂는 구간은 같은 잠금 안의
        본문이다(`_reload_config`
        가 안쪽에서 잠금을 다시 쥐지 않는다). 그래서 두 reload 가 꽂는 구간에서 겹치지 못한다.
        """
        with self._reload_lock:  # mutcheck: reload-lock-after-the-read
            return self._reload_config(dry_run=dry_run)

    def _reload_config(self, *, dry_run: bool = False) -> dict[str, Any]:
        """`reload_config` 의 본체.

        `dry_run=True`(M5o 결정 124)는 같은 로드 · 같은 거절을 돌리고 **대입만 하지 않는다** —
        무엇이 바뀔지(바뀐 프리셋마다 키 **이름**)를 돌려주고 끝난다. 세대도 안 올리고 다시 재지도
        않는다. `include` 로 들인 파일도 같이 다시 읽는다(결정 121).

        재시작은 로컬 레인에서 도는 잡을 `lost` 로 만든다. 프리셋 하나를 고치자고 그 값을 치를
        이유가 없다 — 프리셋은 claim 마다 `self.config.preset(name)` 로 새로 찾으므로, 설정
        **객체 전체를 한 번에 바꾸면** 그 다음 claim 부터 새 것을 본다.

        갈아 끼우는 방법이 요점이다. **기존 객체를 고치지 않는다** — 파이썬의 속성 대입은
        원자적이라 claim 은 옛 객체 아니면 새 객체를 보지, 반쯤 쓰인 것을 보지 않는다. 자리에서
        고치면 프리셋 목록을 읽는 중에 바뀔 수 있다.

        규칙 셋:
          1. 파일이 깨졌으면 **아무것도 바꾸지 않는다**. 도는 서버가 잘못된 편집 하나로
             망가져서는 안 된다 — 옛 설정 그대로 두고 왜 안 됐는지 돌려준다.
          2. `RELOADABLE_NOT` 의 구역이 달라졌으면 **통째로 거절한다**(위 주석의 이유).
          3. 통과하면 바꾼 것을 **이름으로** 돌려준다. 「다시 읽었습니다」만으로는 뭐가 들어갔는지
             확인하러 또 물어야 한다.
        """
        if self.config.path is None:
            raise ApiError(409, "this server was started without a config file — nothing to reload")
        try:
            fresh = load_server_config(self.config.path)
        except ConfigError as e:
            raise ApiError(400, f"config unchanged — {e}") from e
        except OSError as e:
            raise ApiError(400, f"config unchanged — cannot read {self.config.path}: {e}") from e

        frozen = [
            section
            for section in self.RELOADABLE_NOT
            if getattr(fresh, section) != getattr(self.config, section)
        ]
        if frozen:
            raise ApiError(
                409,
                f"config unchanged — [{'], ['.join(frozen)}] changed and only takes effect on a "
                "restart (presets and repos reload; everything else does not)",
            )

        before_presets = {p.name: p for p in self.config.presets}
        after_presets = {p.name: p for p in fresh.presets}
        before_repos = {r.name: r for r in self.config.repos}
        after_repos = {r.name: r for r in fresh.repos}
        changed = {
            "presets_added": sorted(after_presets.keys() - before_presets.keys()),
            "presets_removed": sorted(before_presets.keys() - after_presets.keys()),
            "presets_changed": sorted(
                name
                for name in before_presets.keys() & after_presets.keys()
                if before_presets[name] != after_presets[name]
            ),
            # 바뀐 프리셋마다 **어느 키가** — 이름만, 값은 절대 안 싣는다(env · argv)
            "presets_changed_keys": {
                name: changed_keys(before_presets[name], after_presets[name])
                for name in sorted(before_presets.keys() & after_presets.keys())
                if before_presets[name] != after_presets[name]
            },
            "repos_added": sorted(after_repos.keys() - before_repos.keys()),
            "repos_removed": sorted(before_repos.keys() - after_repos.keys()),
            "repos_changed": sorted(
                name
                for name in before_repos.keys() & after_repos.keys()
                if before_repos[name] != after_repos[name]
            ),
        }
        files = {"config": str(fresh.path), "includes": [str(p) for p in fresh.includes]}
        if dry_run:
            self.log(f"reload dry-run: {reload_summary(changed)} · from {fresh.path}")
            return {"dry_run": True, **files, **changed}
        # 한 번의 대입 — 그리고 **설정을 제 손에 들고 있는 긴 수명 객체들**에도 같은 대입을
        # 해 줘야 한다. 로컬 워커는 claim 할 때 `self.config.preset(job.preset)` 를 제가 들고
        # 있는 객체에서 찾고(worker.py), Janitor 는 만료된 버전의 저장소를 제 것에서 찾는다.
        # 여기를 빼먹으면 「다시 읽었다」고 말해 놓고 레인은 옛 프리셋으로 도는, 제일 나쁜 종류의
        # 거짓말이 된다. 원격 워커 경로는 App 의 `self.config` 를 보므로 이 대입 하나로 끝난다.
        #
        # 도는 중에 바꿔도 되는 이유는 **거절 규칙 덕분**이다. `[server]` 가 달라지면 아예
        # 거절하므로 `data_dir` 도 바이트 상한도 옛 객체와 새 객체가 같다 — 잡 하나가 두 객체에
        # 걸쳐 읽어도 같은 값을 본다. 다른 구역까지 갈아 끼우려면 이 보장이 먼저 필요하다.
        # 새 설정을 꽂고 세대를 올리기 전의 틈에는 재사용이 어느 보고가 지금 설정의 것인지 모른다
        # (`_fingerprint_of` 가 모름으로 답한다). 중간에 예외가 나도 풀린다
        # 꽂는 구간은 reload 끼리 겹치지 않는다 — 한쪽이 표지를 풀 때 다른 쪽이 꽂는 중이면 틈이
        # 열리는데, 바깥(`reload_config`)이 파일을 읽기 앞에서부터 잠금을 쥐고 있어 여기서 또
        # 잠그지 않는다
        self._config_settling = True
        try:
            self.config = fresh
            # 표식 프리셋 표 — claim 이 다음 잡부터 새 값을 얼린다(M5t-b 결정 257)
            self._sync_irreversible()
            for worker in self.workers:
                worker.config = fresh
            if self.retention is not None:
                self.retention.config = fresh
            # 새 프리셋의 `requires`·`env_passthrough` 를 **다시 잰다**(#186). 기동 때 잰 답을
            # 그대로 두면 `rcm check` 의 `service preset tools` 가 방금 붙인 프리셋에 대해
            # 옛 답을 말한다 — 재시작 없이 바꾸는 기능이 재시작해야만 맞는 검사를 남기는 꼴이다.
            self.measure_preset_env()
        finally:
            # 프리셋 · 프로브가 바뀌었을 수 있다 — 세대를 올려 옛 보고를 `report_stale` 로
            # 만든다. 중간에 예외가 나도 새 설정은 이미 꽂혀 있으므로 정확히 한 번 올린다.
            # 로컬은 바로 다시 잰다 — **뒤에서**(프로브가 이 요청 · SIGHUP 루프를 붙잡지 않게).
            # 원격 워커는 다음 heartbeat 에서 세대를 보고 다시 잰다(M5n §4.2).
            try:
                self.bump_generation()
            finally:
                self._config_settling = False
        self._seed_repo_share()
        self.measure_capabilities_later()
        self._mark_dirty()
        self._publish_server()
        self.log(f"reload: {reload_summary(changed)} · from {fresh.path}")
        for warning in supersede_warnings(fresh):
            self.log(warning)
        for warning in reuse_warnings(fresh):
            self.log(warning)
        for warning in tool_warnings(fresh):
            self.log(warning)
        return {"reloaded": True, **files, **changed}

    def pause(self, token: TokenInfo) -> dict[str, Any]:
        self.store.set_paused(token.name, self.now_fn())
        p = self.store.get_paused()
        self._mark_dirty()
        self._publish_server()
        return {"paused": {"by": p.by, "at": iso(p.at)} if p else None}  # 다른 시각과 같은 Z 표기

    def resume(self) -> dict[str, Any]:
        self.store.clear_paused()
        self._mark_dirty()
        self._publish_server()
        self.wake.set()
        return {"paused": None}

    # ── 로그 · 건강 ─────────────────────────────────────────────────────────

    def log_bytes(self, job_id: int, token: TokenInfo, offset: int) -> tuple[bytes, int, bool]:
        job = self.store.get_job(job_id)
        if job is None:
            raise ApiError(404, "no such job")
        if not self.can_read_log(job, token):
            raise ApiError(403, "not your job")
        path = self.log_path(job_id)
        want = 4 * 1024 * 1024
        # 원격 잡은 커밋된 길이까지만 읽는다(M5t-b 결정 339-f). 쓰고 커밋하기 전의 바이트와 커밋이
        # 실패해 되자를 바이트를 보이지 않는다. 그 길이까지는 바뀌지 않는다(쓰기는 늘 그 뒤)
        committed = self.store.log_file_bytes_for((job_id,)).get(job_id)
        if committed is not None:  # mutcheck: log-read-past-committed
            want = max(0, min(want, committed - max(0, offset)))
        try:
            with path.open("rb") as fh:
                fh.seek(max(0, offset))
                data = fh.read(want)
                next_offset = fh.tell()
        except FileNotFoundError:
            if not job.is_terminal:
                return b"", 0, True  # 아직 시작 전 — 빈 본문, 계속 따라가라
            origin = reused_from(job)
            if origin is not None:
                # 돌지 않은 잡이다 — 그 결과는 원본 잡이 낸 것이다(M11 결정 634). 웹의 로그 서랍과
                # `rcm logs` 가 이 본문으로 「#A 의 로그」를 가리킨다
                raise ApiError(
                    404,
                    f"no log — job #{job.id} reused job #{origin['job_id']}'s result; "
                    f"its log is job #{origin['job_id']}'s",
                    code="log_reused",
                    reused_from=origin,
                ) from None
            if job.artifacts_purged_at is not None:
                raise ApiError(404, "log expired — retention removed it") from None
            # 대기 중 취소 · 프리셋 소멸 · 스냅샷 거부 — 프로세스가 뜨기 전에 끝나 로그가 없던 잡
            raise ApiError(404, "no log — the job ended before its process started") from None
        return data, next_offset, not job.is_terminal

    def _advertise_json(self) -> dict[str, Any]:
        r = getattr(self, "responder", None)
        if r is None:
            return {"on": False, "name": None, "error": None}
        return {"on": r.error is None, "name": r.instance.split("._rcm.")[0], "error": r.error}

    def _health_storage(self) -> dict[str, Any]:
        """health 판 회계 — **경로는 안 싣는다**(토큰 없이 열린다).

        예산 초과·바닥 아래는 **503 조건이 아니다.** 다음 sweep 이 할 일이고, 청소기가 죽는 것은
        이미 503 이다. 사실만 싣고 판단은 `rcm check` 와 사람에게 맡긴다.
        """
        doc = self.job_storage()
        free, floor = doc.get("free_bytes"), doc.get("min_free_bytes")
        return {
            "volume_bytes": doc.get("volume_bytes"),
            "free_bytes": free,
            "limit_bytes": doc.get("limit_bytes"),
            "min_free_bytes": floor,
            "last_sweep_at": doc.get("last_sweep_at"),
            "next_sweep_at": doc.get("next_sweep_at"),
            "budget_unreachable": bool(doc.get("budget_unreachable")),
            "no_progress": bool(doc.get("no_progress")),
            "under_floor": bool(floor and free is not None and free < floor),
        }

    # ── 클라이언트 wheel (I8-1) ─────────────────────────────────────────────

    def _build_client_wheel(self) -> None:
        """한 번만 조립한다. `start()` 가 부르고, 안 불렸으면(테스트) 첫 요청이 부른다."""
        with self._wheel_lock:
            if self._wheel_done:
                return
            self._wheel_done = True
            try:
                data = build_wheel(self.version)
            except WheelBuildError as e:
                self._wheel_error = e.code
                self.log(f"client wheel not available: {e}")
                return
            except Exception as e:  # noqa: BLE001 — 조립은 부가 기능이라 서버를 죽이지 않는다
                self._wheel_error = type(e).__name__
                self.log(f"client wheel not available: {_error_text(e)}")
                return
            self._wheel = (data, hashlib.sha256(data).hexdigest())

    def note_client(self, name: str, agent: str | None) -> None:
        """받아들인 제출의 `User-Agent: rcm/<X>` 를 로그 한 줄로 남긴다 — 쌍마다 한 번(결정 168).

        인증한 제출 경로에서만 부른다. 인증하지 않는 경로의 헤더로 로그를 채울 수 없게 한다.
        헤더 전체가 `rcm/<버전>` 이고 그 버전이 따라가기의 `VERSION_RE` 를 통과할 때만 본다."""
        if not isinstance(agent, str):
            return
        m = _CLIENT_AGENT_RE.fullmatch(agent)
        if m is None or not valid_version(m.group(1)):
            return
        pair = (name, m.group(1))
        with self._client_pairs_lock:
            if pair in self._client_pairs:
                return
            if len(self._client_pairs) >= CLIENT_VERSION_PAIRS_MAX:
                if self._client_pairs_full:
                    return
                self._client_pairs_full = True
                full = True
            else:
                self._client_pairs.add(pair)
                full = False
        if full:
            self.log(
                f"client versions: {CLIENT_VERSION_PAIRS_MAX} token/version pairs seen — "
                "not logging new ones"
            )
            return
        self.log(f"client {pair[0]} runs v{pair[1]}")

    def client_wheel(self) -> dict[str, Any] | None:
        """health 의 `client_wheel` — `{path, sha256, bytes}`, 실패면 None(`client_wheel_error`)."""
        self._build_client_wheel()
        if self._wheel is None:
            return None
        data, sha = self._wheel
        path = "/client/" + wheel_filename(self.version)
        return {"path": path, "sha256": sha, "bytes": len(data)}

    def client_wheel_error(self) -> str | None:
        self._build_client_wheel()
        return self._wheel_error

    def client_wheel_bytes(self) -> tuple[bytes, str]:
        """(바이트, sha256). 조립 실패면 503 — 옛 것·빈 것을 주지 않는다(fail-open 금지)."""
        self._build_client_wheel()
        if self._wheel is None:
            raise ApiError(
                503,
                f"client wheel unavailable: {self._wheel_error}",
                client_wheel_error=self._wheel_error,
            )
        return self._wheel

    def measure_preset_env(self, environ: Mapping[str, str] | None = None) -> None:
        """잡이 보게 될 환경을 **이 프로세스의 환경**으로 잰다 — 기동 때 한 번(M5m).

        `rcm check` 의 `local preset tools` 는 세션의 셸에서 재서, launchd·systemd 서비스의
        환경과 다르면 초록인데 잡이 깨진다. 재는 쪽이 서버여야 답이 맞는다. 두 가지를 본다 —
        서비스 환경에 **없는** `env_passthrough` 이름, 그리고 잡의 PATH 에서 못 찾는 `requires`.

        `environ` 인자는 테스트용이다. 실제로는 서버 프로세스의 것을 쓴다.
        """
        import os

        from remote_ci_monitor.core.doctor import preset_env_digest
        from remote_ci_monitor.runner import missing_tools, public_tool_name

        env_source = os.environ if environ is None else environ
        measured: dict[str, dict[str, Any]] = {}
        for preset in self.config.presets:
            if not preset.requires and not preset.env_passthrough:
                continue
            absent = jobenv.missing_passthrough(
                preset.env_passthrough, env_source, preset_env=preset.env
            )
            env = jobenv.job_env(preset.env_passthrough, preset.env, env_source)
            measured[preset.name] = {
                "missing_passthrough": list(absent),
                # basename 으로 — `/api/health` 는 기본 설정에서 토큰 없이 읽힌다. 선언을 그대로
                # 실으면 `/opt/homebrew/bin/gh` 같은 **경로**가 나간다(M5l S3 와 같은 이유).
                "missing_tools": [
                    public_tool_name(name) for name in missing_tools(tuple(preset.requires), env)
                ],
                # 어느 정의를 쟀는지(M5t-a, P6 GAP E4) — `rcm doctor` 가 디스크의 설정과 견준다.
                # 지문만 싣는다: 선언 경로 · env 값은 나가지 않는다
                "digest": preset_env_digest(preset.requires, preset.env_passthrough, preset.env),
            }
        self.preset_env = measured

    def preset_env_summary(self) -> str:
        """기동 로그 한 줄. 문제가 없으면 센 개수만, 있으면 **그 프리셋 이름**을 댄다.

        이름을 대는 게 요점이다 — 「문제 1건」만 찍으면 어느 프리셋인지 보려고 다시 물어야 한다.
        """
        if not self.preset_env:
            return "no preset declares requires or env_passthrough"
        bad: list[str] = []
        for name, facts in sorted(self.preset_env.items()):
            notes = [f"missing {tool}" for tool in facts["missing_tools"]]
            notes += [f"{var} unset" for var in facts["missing_passthrough"]]
            if notes:
                bad.append(f"{name} ({', '.join(notes)})")
        if not bad:
            return f"{len(self.preset_env)} preset(s) · all tools and passthrough present"
        return f"{len(self.preset_env)} preset(s) · " + " · ".join(bad)

    def _has_retry_preset(self) -> bool:
        """반복(`[presets.retry]`)을 선언한 프리셋이 하나라도 있나 — 지금 설정(reload 포함)."""
        return any(p.retry is not None for p in self.config.presets)

    def _min_client_version(self, strict_cancel: bool) -> str:
        """설정의 **유효** 최소 클라이언트 버전 — 바닥들 가운데 가장 높은 것(결정 83 · 87 · 230)."""
        floors = [MIN_CLIENT_VERSION]
        if strict_cancel:
            floors.append(CANCEL_MIN_CLIENT_VERSION)
        if self._has_retry_preset():
            floors.append(RETRY_MIN_CLIENT_VERSION)
        # 바닥은 모두 `X.Y.Z` 상수다 — 숫자 마디로만 견준다
        return max(floors, key=lambda v: tuple(int(x) for x in v.split(".")))

    def health(self) -> tuple[int, dict[str, Any]]:
        db_ok = self.store.healthy()
        infos = self.worker_infos()
        alive = [w.is_alive() for w in self.workers] if self.workers else []
        down = [i.lane for i in infos if i.state == "down"] + [
            self.workers[i].lane for i, ok in enumerate(alive) if not ok
        ]
        janitor_error: str | None = None
        if self.retention is not None:
            if not self.retention.is_alive():
                janitor_error = self.retention.dead or "janitor thread dead"
            elif self.retention.stale(self.now_fn()):
                janitor_error = "janitor stale"
        ok = db_ok and not down and janitor_error is None
        try:
            idle_pools: list[str] | None = self.pools_without_workers(self.now_fn())
        except Exception as e:  # noqa: BLE001 — 정보 칸이다. 못 읽으면 null(모름)이지 [] 가 아니다
            # 바로 아래의 `capacity` 와 같다 — 바뀔 때만 적는다(M5z 결정 511)
            perr = (f"pools without workers: {type(e).__name__}", _safe(str(e)))
            with self._lock:
                fresh, self._pools_error = perr != self._pools_error, perr
            if fresh:
                self.record_error(perr[0], detail=perr[1])
            idle_pools = None  # mutcheck: pool-alarm-unknown-as-none
        else:
            with self._lock:
                self._pools_error = None
        try:
            capacity: dict[str, Any] | None = self.capacity()
        except Exception as e:  # noqa: BLE001 — 정보 칸이다. 못 세면 null(모름)이지 0 이 아니다
            # 왜 못 셌는지는 서버 로그에 남긴다 — `rcm check` 는 null 을 「못 셌다」로 그린다.
            # health 는 자주 불린다. 같은 예외를 부를 때마다 남기면 `last_error` 의 다른 오류를
            # 덮고 로그가 찬다 — 바뀔 때만(처음 · 다른 예외 · 나았다가 다시) 남긴다
            err = (f"capacity: {type(e).__name__}", _safe(str(e)))
            with self._lock:
                fresh, self._capacity_error = err != self._capacity_error, err
            if fresh:
                self.record_error(err[0], detail=err[1])
            capacity = None
        else:
            with self._lock:
                self._capacity_error = None
        try:
            holds: list[dict[str, Any]] | None = [
                hold_item_json(open_hold_of(h)) for h in self.store.open_holds()
            ]
        except Exception:  # noqa: BLE001 — 정보 칸이다. 못 읽으면 null(모름)이지 [] 가 아니다
            holds = None
        strict_cancel = bool(self.config.server.cancel_requires_submission_token)
        body = {
            "ok": ok,
            "db": db_ok,
            "workers_down": sorted(set(down)),
            "janitor": janitor_error is None,
            "lanes": self.config.server.lanes,
            "version": self.version,
            "storage": self._health_storage(),  # 부피 회계(M5g, 정보 — 503 조건은 아니다)
            # 등록된 원격 워커가 전부 down 이거나, 기다리는 작업이 있는데 등록된 워커가 없는
            # 풀(M5z 결정 511, 정보 — 503 조건은 아니다). 못 읽었으면 null(모름)
            "pools_without_workers": idle_pools,
            # 갈 수 있는 머신이 있는 프리셋 수 / 전체 프리셋 수(M5t-a 결정 243, 정보 — 503 조건은
            # 아니다, ⛔ Q5). `rcm check` 가 0 이면 FAIL, 일부면 warn 으로 그린다
            "capacity": capacity,
            "advertise": self._advertise_json(),  # mDNS 광고 상태(M5c, 정보)
            # 클라이언트가 서버 버전을 따라오는 길(M5i I8 · 결정 81·83, 정보 — 503 조건은 아니다)
            "client_wheel": self.client_wheel(),
            "client_wheel_error": self.client_wheel_error(),
            # 설정의 **유효** 최소 클라이언트 버전(M5j G5 · 결정 87): 취소에 capability 를
            # 요구하면 그 전 클라이언트의 `rcm cancel` 이 403 이라, 상수 바닥(결정 83)이 아니라
            # 그것을 보낼 줄 아는 버전을 알린다 — 옛 클라이언트의 `rcm check` 는 이 키로만 자기
            # FAIL 을 그린다. 제출은 그대로 받는다(서버는 버전으로 막지 않는다).
            "min_client_version": self._min_client_version(strict_cancel),
            # 왜 올랐는지 — 키가 켜져 있을 때만, 꺼져 있으면 null(어느 0.2.x 도 취소할 수 있다)
            "cancel_min_client_version": CANCEL_MIN_CLIENT_VERSION if strict_cancel else None,
            # 반복을 켠 프리셋이 있으면(M5s 결정 230) — 그 전 클라이언트의 `rcm wait` 는
            # `retried` 를 몰라 끝없이 기다린다. 없으면 null
            "retry_min_client_version": (
                RETRY_MIN_CLIENT_VERSION if self._has_retry_preset() else None
            ),
            # 잡이 보게 될 환경을 **서버가 자기 환경으로** 잰 것(M5m, 정보 — 503 조건은 아니다).
            # `rcm check` 의 셸 검사와 달리 launchd·systemd 의 환경을 본다.
            "preset_env": self.preset_env,
            # supersede 를 켰지만 `cancel_requires_submission_token` 때문에 건너뛰는 프리셋(M5o,
            # 정보 — `rcm check` 가 warn 으로 그린다). 없으면 빈 목록
            "supersede_skipped_presets": supersede_skipped_presets(self.config),
            # `POST /reload {"dry_run": true}` 를 안다(M5o 결정 124). 옛 서버는 본문을 무시하고
            # **진짜 reload 를 해 버린다** — `rcm reload --dry-run` 은 이 키가 있을 때만 보낸다
            "reload_dry_run": True,
            # 보관함 요약(M5p §4.8, 정보 — 503 조건은 아니다). **이 키가 있다는 것이 「서버가
            # keep 을 안다」의 신호다** — 옛 서버는 모르는 제출 키를 무시하므로 `rcm run --keep` 이
            # 이 키를 본다
            "shelf": self.shelf_storage(),
            # 예약 실행을 안다(M5s 결정 206). 옛 서버는 모르는 `start_at` 을 **무시하고 바로
            # 돌린다** — `rcm run --at` · `--in` 은 이 키가 있을 때만 보낸다
            "schedule": True,
            # 열린 그룹 홀드(M5t-b §4.8, 정보 — 503 조건은 아니다: 홀드는 서버가 아프다는 뜻이
            # 아니다). 못 읽으면 null
            "irreversible_holds": holds,
            # 교체 상태(M9 §4.3 13, 정보 — 503 조건은 아니다). 같은 신원의 새 메인이 이 키로 아직
            # 내려가지 않았거나 막 내려가는 옛 메인(`sealed` · `retired`)을 알아본다
            "handover": self._health_handover(),
        }
        if not ok:
            if not db_ok:
                body["error"] = "database unavailable"
            elif down:
                body["error"] = f"worker down: lanes {sorted(set(down))}"
            else:
                body["error"] = janitor_error
        return (200 if ok else 503), body


def read_web_asset(name: str) -> bytes | None:
    """패키지 안의 `web/<name>` 을 읽는다(wheel 에 같이 들어간다). 없으면 None."""
    try:
        path = importlib.resources.files("remote_ci_monitor") / "web" / name
        return path.read_bytes()
    except (FileNotFoundError, OSError, TypeError):
        return None


def _error_text(e: BaseException) -> str:
    """섹션 오류 문구. DB 오류는 「database error: …」 로 — 예외 이름 사슬은 사람이 못 읽는다."""
    if isinstance(e, sqlite3.Error):
        return f"database error: {_safe(str(e))}"
    return f"{type(e).__name__}: {_safe(str(e))}"


def _error_code(e: BaseException) -> str:
    """오류의 **종류**(결정 37). 원문은 `_error_text` 가 만든다 — 화면은 종류를 자기 말로 쓴다."""
    return "database_unavailable" if isinstance(e, sqlite3.Error) else "internal_error"


def _opt_str(v: Any, limit: int) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str):
        raise ApiError(400, "source fields must be strings")
    return v[:limit]


# ── HTTP 핸들러 ──────────────────────────────────────────────────────────────


class _BodyReader:
    """요청 본문을 읽는 `rfile` 의 얇은 껍데기 — 얼마나 남았는지·끊겼는지를 핸들러가 안다.

    HTTP/1.1 keep-alive 에서 **안 읽은 본문은 다음 요청의 첫 줄로 파싱된다**. 본문을 읽기
    전에 답하는 길이 하나라도 있으면 그 연결의 다음 요청이 통째로 어긋난다 — C 단계 격리
    검증(계획서 §16-1)이 생 소켓으로 잡았다: 401 뒤의 `GET /api/health` 가
    `501 Unsupported method ('{"ios"…GET')` 로 돌아왔다. 그래서 답을 쓰기 **전에** 남은
    본문을 먹고(`drain`), 먹을 수 없으면 연결을 닫는다.
    """

    def __init__(self, raw: Any, remaining: int | None) -> None:
        self.raw = raw
        self.remaining = remaining  # None = 길이를 모른다(chunked · 깨진 Content-Length)
        self.broken = False  # EOF 나 오류로 끊겼다 — 더 기다려도 안 온다
        # 본문을 읽지 않기로 한 거절(속도 상한의 429, M5w 결정 421) — `drain` 이 읽지 않는다
        self.abandoned = False
        # 거절 MAC 이 묶는 본문의 sha256(M5t-c 342). 라우트가 읽은 바이트와 `drain` 이 흘려보낸
        # 바이트를 모두 넣는다. `MAX_DRAIN_BODY` 안에서 끝을 아는 본문만 센다 — 그 밖은 MAC 이 없다
        self._sha = (
            hashlib.sha256() if remaining is not None and remaining <= MAX_DRAIN_BODY else None
        )

    @property
    def complete(self) -> bool:
        """본문을 `MAX_DRAIN_BODY` 안에서 끝까지 다 읽었나 — 거절 MAC 을 달아도 되나(§4.2)."""
        return self._sha is not None and self.remaining == 0 and not self.broken

    @property
    def sha256(self) -> str:
        return self._sha.hexdigest() if self._sha is not None else ""

    def read(self, n: int = -1) -> bytes:
        try:
            data = self.raw.read(n)
        except (OSError, ValueError):
            self.broken = True
            raise
        if self._sha is not None:
            self._sha.update(data)
        if self.remaining is not None:
            self.remaining = max(0, self.remaining - len(data))
        if n >= 0 and len(data) < n:
            self.broken = True
        return data

    def drain(self, limit: int = MAX_DRAIN_BODY) -> bool:
        """남은 본문을 먹는다. 연결을 다음 요청에 그대로 써도 되면 True.

        읽지 **않는** 경우가 셋이다 — 길이를 모르거나(chunked 는 411 이고 끝을 알 수 없다),
        상한보다 크거나(413 이 끝없는 읽기로 바뀌면 안 된다), 이미 끊겼거나(오지 않을
        바이트를 기다려 소켓 타임아웃만 쓴다). 셋 다 「닫아라」다.
        """
        if self.remaining == 0:
            return True
        if self.remaining is None or self.broken or self.remaining > limit:
            return False
        if self.abandoned:  # mutcheck: knock-429-drains-body
            return False
        while self.remaining:
            try:
                if not self.read(min(UPLOAD_CHUNK, self.remaining)):
                    return False
            except (OSError, ValueError):
                return False
        return True

    def abandon(self) -> None:
        """남은 본문을 읽지 않고 버린다 — 이 뒤의 `drain` 은 읽지 않고 False(「닫아라」)다.

        본문을 읽는 값을 치르지 않아야 하는 거절이 부른다. 속도 상한의 429 는 큰
        `Content-Length` 를 선언하고 본문을 늦게 보내는 요청에도 곧바로 답하고 연결을 닫는다
        (M5w §4.2 ① · 결정 421). 다른 거절은 부르지 않으니 그 연결 재사용은 그대로다."""
        self.abandoned = True

    def __getattr__(self, name: str) -> Any:
        return getattr(self.raw, name)


class Handler(HandoverHandlerMixin, ShelfHandlerMixin, BaseHTTPRequestHandler):
    server_version = f"rcm/{__version__}"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = REQUEST_TIMEOUT
    app: App  # 서버가 채운다
    body: _BodyReader  # `_dispatch` 가 요청마다 채운다 — 안 읽은 본문의 잔량

    def log_message(self, fmt: str, *args: Any) -> None:
        if self.app.debug:
            super().log_message(fmt, *args)

    # ── 응답 ────────────────────────────────────────────────────────────────

    def _send_json(
        self, status: int, obj: Any, *, extra_headers: dict[str, str] | None = None
    ) -> None:
        body = json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_error(self, e: ApiError, *, close: bool = False) -> None:
        obj = {"error": e.message, **e.extra}
        # 답하기 **전에** 안 읽은 요청 본문을 먹는다. 어느 이른 반환이든(401·403·404·405·
        # 409·413·415…) keep-alive 연결을 본문 한가운데 두고 나가면 다음 요청이 남은 바이트
        # 안에서 파싱된다(계획서 §16-1). 못 먹으면 연결을 닫는 것이 유일하게 안전한 답이다 —
        # 상태 코드와 본문은 그대로 두고 `Connection: close` 만 붙는다.
        if not self.body.drain():
            close = True
        mac = self._pair_reject_mac(e)
        if mac is not None:
            obj[REJECT_MAC_KEY] = mac
        if e.status == 401:
            self.send_response(401)
            if e.challenge == "basic":
                self.send_header("WWW-Authenticate", 'Basic realm="rcm", charset="UTF-8"')
            else:
                self.send_header("WWW-Authenticate", 'Bearer realm="rcm"')
            body = json.dumps(obj).encode()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if close:
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            return
        extra_headers = dict(e.headers)
        if close:
            extra_headers["Connection"] = "close"
        self._send_json(e.status, obj, extra_headers=extra_headers or None)
        if close:
            self.close_connection = True

    def _pair_reject_mac(self, e: ApiError) -> str | None:
        """짝지은 토큰에 대한 거절의 `pair_reject_mac`(M5t-c 340 · 342 · 343). 거절 MAC 은 이 한
        곳에서 단다 — 403 · 409 를 내는 라우트(PR2 · M5t-b)는 `ApiError` 를 낼 뿐이다. `drain` 뒤에
        부른다: 본문을 `MAX_DRAIN_BODY` 안에서 끝까지 읽지 못했거나 `Content-Encoding` 이 있으면
        (서버는 압축을 풀지 않는다) 달지 않는다. 계산이 실패해도 응답은 그대로 나간다."""
        target = reject_target(e.status, e.extra)
        if target is None:
            return None
        headers = getattr(self, "headers", None)
        if headers is None:
            return None
        encoded = bool(headers.get("Content-Encoding"))
        undrained = encoded or not self.body.complete  # mutcheck: reject-mac-on-undrained-body
        if undrained:
            return None
        code, reason = target
        try:
            return self.app.pair_reject_mac_for(
                method=self.command,
                raw_path=self.path.split("?", 1)[0],
                status=e.status,
                code=code,
                reason=reason,
                nonce=headers.get(NONCE_HEADER),
                authorization=headers.get("Authorization"),
                body_hash=self.body.sha256,
            )
        except Exception as exc:  # noqa: BLE001 — MAC 을 못 달아도 거절은 거절이다(키 없음 = 종료 아님)
            # 왜 빠졌는지는 남긴다(G4). 예외 이름만 — 문장에는 토큰 · 경로 · DB 값이 섞일 수 있다
            name = type(exc).__name__
            self.app.log(f"pair: no pair_reject_mac on a {e.status} answer ({name})")
            return None

    # ── 요청 처리 ───────────────────────────────────────────────────────────

    def _dispatch(self) -> None:
        # 요청마다 스레드가 생기고 스레드마다 DB 연결이 생긴다 — 끝나면 꼭 닫는다
        # (안 닫으면 핸들이 쌓여 'Too many open files' → 모든 요청이 500)
        raw = self.rfile
        # 본문을 어떤 길로 읽든(`_json_body` · 업로드 스트리밍) 남은 양이 세어지도록 `rfile`
        # 자리에 끼운다. 요청 줄·헤더는 이미 파싱된 뒤라 세지 않는다.
        self.body = _BodyReader(raw, self._declared_length())
        self.rfile = self.body  # type: ignore[assignment]
        try:
            self._dispatch_inner()
        finally:
            self.rfile = raw
            # 200 을 내면서 본문을 안 읽은 라우트도 있다 — 답 뒤에라도 연결은 깨끗이 둔다.
            # 먹을 수 없으면 닫는다: 안 읽은 바이트를 둔 채 닫으면 RST 가 응답까지 지운다.
            if not self.body.drain():
                self.close_connection = True
            try:
                self.app.store.close()
            except Exception:  # noqa: BLE001
                pass

    def _dispatch_inner(self) -> None:
        path = urlsplit(self.path).path.rstrip("/")
        m = _JOB_EVENTS_RE.match(path)
        if path == "/events" or m:
            try:
                self._sse(int(m.group(1)) if m else None)
            except ApiError as e:
                self._send_error(e, close=True)
            except (BrokenPipeError, ConnectionResetError, OSError):
                self.close_connection = True
            return
        sem = self.server.slots  # type: ignore[attr-defined]
        if not sem.acquire(blocking=False):
            self._send_error(ApiError(503, "too many concurrent requests"), close=True)
            return
        try:
            self._route()
        except ApiError as e:
            # 본문을 읽기 전에 거절한 응답도 `_send_error` 가 남은 본문을 먹고 나간다. 못 먹는
            # 것(chunked 411 · 상한을 넘는 413 · 큰 본문의 415)만 거기서 연결을 닫는다 —
            # HTTP/1.1 keep-alive 에서 안 읽은 본문이 다음 요청으로 파싱되지 않게
            self._send_error(e)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:  # noqa: BLE001 — 스택은 로그에만, 응답은 한 줄
            self.app.record_error(
                f"{self.command} {self.path.split('?')[0]}: {type(e).__name__}",
                detail=_safe(str(e)),  # 로그에만 — 공개되는 last_error 는 예외 이름까지다
            )
            if self.app.debug:
                import traceback

                traceback.print_exc()
            try:
                self._send_error(ApiError(500, "internal error"), close=True)
            except Exception:  # noqa: BLE001
                self.close_connection = True
        finally:
            sem.release()

    # 모르는 메서드도 우리 라우터로 — 표준 라이브러리의 HTML 501 대신 JSON 405/404 를 낸다
    do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = do_PATCH = do_OPTIONS = _dispatch

    def _token(self) -> TokenInfo | None:
        return self.app.authenticate(self.headers.get("Authorization"))

    def _declared_length(self) -> int | None:
        """헤더가 말하는 본문 길이. 모르면 None — `_content_length()` 와 달리 거절하지 않는다.

        길이를 모르는 본문(chunked · 깨진 `Content-Length`)은 **먹지 않는다**: 끝을 알 수 없어
        읽기 시작하면 소켓 타임아웃까지 매달린다. 그런 요청은 답하고 연결을 닫는다. 라우트가
        부르는 쪽은 `_content_length()` 이고, 411·400 은 거기서 그대로 난다.
        """
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            return None
        raw = self.headers.get("Content-Length")
        if raw is None:
            return 0
        try:
            n = int(raw)
        except ValueError:
            return None
        return n if n >= 0 else None

    def _content_length(self) -> int:
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            raise ApiError(411, "chunked transfer encoding is not supported; send Content-Length")
        raw = self.headers.get("Content-Length")
        if raw is None:
            raise ApiError(411, "Content-Length is required")
        try:
            n = int(raw)
        except ValueError as e:
            raise ApiError(400, "invalid Content-Length") from e
        if n < 0:
            raise ApiError(400, "invalid Content-Length")
        return n

    def _json_body(self, limit: int = MAX_JSON_BODY) -> Any:
        n = self._content_length()
        if n > limit:
            raise ApiError(413, f"JSON body larger than {limit} bytes")
        data = self.rfile.read(n) if n else b""
        if not data:
            return {}
        try:
            return json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as e:
            # 깊이 중첩한 본문(`RecursionError`)도 500 이 아니라 같은 400 이다
            raise JsonBodyError(400, "body is not valid JSON") from e

    def _pair_body(self, message: str, code: str) -> Any:
        """pair 라우트의 본문 — 1 KiB 상한(넘으면 413), UTF-8 JSON 이 아님 · 깊이 초과는 그 라우트의
        고정 400(F63: `RecursionError` 도 500 이 아니다)."""
        n = self._content_length()
        if n > pair_core.PAIR_BODY_MAX:
            raise ApiError(413, f"pairing body larger than {pair_core.PAIR_BODY_MAX} bytes")
        data = self.rfile.read(n) if n else b""
        try:
            return pair_core.loads_pair_body(data)
        except ValueError:
            raise ApiError(400, message, code=code) from None

    def _pair_route(self, method: str, path: str) -> None:
        """M5t-c 의 `/pair*`(§4.2 · §4.4). hello · exchange 는 익명, 나머지는 admin.

        M5w(docs/m5w-workplan.md §4.7)가 넷을 더한다. `POST /pair/knock` · `POST /pair/knock/claim`
        은 익명이고 속도 상한을 본문을 읽기 **전에** 본다. `GET /pair/nearby` ·
        `POST /pair/nearby/search` 는 admin 이다. 서버는 기기 쪽 주소로 연결하지 않는다."""
        try:
            if path in ("/pair/knock", "/pair/knock/claim"):
                self._only(method, "POST")
                addr = str(self.client_address[0])
                route = "knock" if path == "/pair/knock" else "claim"
                if not self.app.knock_admit(addr, route=route):
                    # 넘친 요청은 본문을 읽지 않고 429 와 함께 연결을 닫는다(결정 421). 거절
                    # 응답도 답 뒤의 정리도 남은 본문을 먹지 않게 먼저 버린다
                    self.body.abandon()
                    err = ApiError(
                        429,
                        KNOCK_RATE_MESSAGE,
                        code="knock_rate_limited",
                        headers={"Retry-After": str(KNOCK_RETRY_AFTER_SECONDS)},
                    )
                    self._send_error(err, close=True)
                    return
                body = self._pair_body("bad knock request", "bad_knock_request")
                if route == "knock":
                    self._send_json(200, self.app.pair_knock(body, addr))
                else:
                    self._send_json(200, self.app.pair_knock_claim(body, addr))
                return
            if path == "/pair/nearby":
                self._only(method, "GET")
                # mutcheck: nearby-route-without-admin
                self.app.require_admin(self._token())
                self._send_json(200, self.app.nearby_doc())
                return
            if path == "/pair/nearby/search":
                self._only(method, "POST")
                self.app.require_admin(self._token())
                # 본문은 비어도 된다(m5w §4.4) — 있으면 1 KiB 이하의 JSON 이어야 한다
                if self._declared_length() != 0:
                    self._pair_body("the search request is not JSON", "bad_pair_admin_request")
                self._send_json(202, self.app.nearby_search_start())
                return
            if path == "/pair/hello":
                self._only(method, "POST")
                body = self._pair_body("bad hello request", "bad_hello")
                sock = self.connection.getsockname()
                self._send_json(200, self.app.pair_hello(body, str(sock[0]), int(sock[1])))
                return
            if path == "/pair/exchange":
                self._only(method, "POST")
                body = self._pair_body("bad pairing request", "bad_pair_request")
                self._send_json(200, self.app.pair_exchange(body, str(self.client_address[0])))
                return
            port = int(self.server.server_address[1])
            if path == "/pair":
                if method not in ("GET", "POST"):
                    raise ApiError(405, "method not allowed; use GET or POST")
                t = self.app.require_admin(self._token())  # mutcheck: pair-open-without-admin
                if method == "GET":
                    self._send_json(200, self.app.pair_list())
                    return
                body = self._pair_body("the pairing request is not JSON", "bad_pair_admin_request")
                self._send_json(201, self.app.pair_open(body, t.name, port, opener_sha=t.sha256))
                return
            if path == "/pair/cancel":
                self._only(method, "POST")
                self.app.require_admin(self._token())
                body = self._pair_body("the cancel request is not JSON", "bad_pair_admin_request")
                self._send_json(200, self.app.pair_cancel(body))
                return
        except PairRefusal as e:
            raise ApiError(e.status, e.message, **e.extra) from None
        raise ApiError(404, "not found", hint=not_found_hint(path))

    def _read_token(self) -> TokenInfo | None:
        """읽기 라우트의 신원. Bearer 또는(basic 모드) Basic."""
        return self.app.authenticate_read(self.headers.get("Authorization"))

    def _read_only_ok(self) -> None:
        """읽기 인증. `none` 이면 누구나, `basic` 이면 Bearer 나 Basic 자격이 있어야 한다."""
        if self.config.server.read_auth != "none" and self._read_token() is None:
            raise self._read_401("read access requires a token on this server")

    def _read_401(self, message: str) -> ApiError:
        """읽기 라우트의 401. basic 모드면 브라우저 프롬프트를 여는 Basic 챌린지를 단다."""
        err = ApiError(401, message)
        if self.config.server.read_auth == "basic":
            err.challenge = "basic"
        return err

    def _require_read_token(self) -> TokenInfo:
        """토큰이 꼭 필요한 읽기 라우트(whoami · 로그). 401 챌린지는 읽기 규칙을 따른다."""
        token = self._read_token()
        if token is None:
            raise self._read_401("a valid token is required")
        return token

    @property
    def config(self) -> ServerConfig:
        return self.app.config

    def _route(self) -> None:  # noqa: C901 — 라우트 표는 한 곳에 있는 게 읽기 쉽다
        parts = urlsplit(self.path)
        path = parts.path
        if "//" in path or ".." in path.split("/") or "\\" in path:
            raise ApiError(400, "bad path")
        raw_path = path  # `/client/<파일명>` 은 끝 `/` 도 이름의 일부로 본다(별칭 없음)
        path = path.rstrip("/") or "/"
        query = parse_qs(parts.query)
        method = self.command
        if method == "HEAD":
            method = "GET"

        # 메인 교체의 관문(M9 §4.3 7) — 표 하나가 모든 상태의 답을 정한다. 교체가 없으면 DB 한 줄만
        # 읽고 지나간다. 인증보다 앞이라 막힌 서버는 라우트 존재 여부를 알리지 않는다
        # mutcheck: m9-handover-gate-skipped
        early = self.app.handover_gate(method, path, self.headers.get("Authorization"))
        if early is not None:
            self._send_json(early[0], early[1])
            return
        if is_shelf_path(path):
            # 보관함(M5p) — Host 허용 목록 · 읽기 규칙 · 경로는 `ShelfHandlerMixin` 이 본다. 파일
            # 경로는 퍼센트 디코딩 **전** 문자열(`parts.path`)을 넘긴다 — 한 번만 푼다
            self._shelf_route(path, query)
            return
        if path == "/api/health":
            self._only(method, "GET")
            status, body = self.app.health()
            self._send_json(status, body)
            return
        if path == "/pair" or path.startswith("/pair/"):
            self._pair_route(method, path)
            return
        if path == "/api/whoami":
            self._only(method, "GET")
            t = self._require_read_token()
            # M19(결정 799 · 821) — `release` 는 이 토큰이 golive 출시를 걸 수 있는 저장소들
            doc = {"name": t.name, "admin": t.admin, "kind": t.kind}
            try:
                release = self.app.release_repos(t)
            except Exception as e:  # noqa: BLE001
                # 미리 알기 칸 하나 때문에 로그인 확인이 500 이 되지 않는다. 배열은 언제나 있고
                # 읽지 못하면 빈 배열이다(닫힌 쪽 — 문은 따로 다시 판정한다). `/api/here` 처럼
                # 예외 종류만 적고, 운영자가 `last_error` 로도 보게 `record_error` 로 남긴다
                self.app.record_error(
                    f"api/whoami: could not read the release rights ({type(e).__name__})"
                )
                release = []
            self._send_json(200, {**doc, "release": release})
            return
        if path == "/api/here":
            # M12 — 이 브라우저는 어느 컴퓨터인가. 읽기 규칙은 `/api/status` 와 같고 워커 토큰도
            # 받는다(whoami 처럼). 실패해도 200 + null 답이다 — 화면만 부르고, 화면은 「모름」으로
            # 그린다. 로그에는 경로 · 토큰 · 주소를 적지 않는다
            self._only(method, "GET")
            self._read_only_ok()
            try:  # mutcheck: here-route-error-propagates
                doc = self.app.here_answer(self._read_token(), str(self.client_address[0]))
            except Exception as e:  # noqa: BLE001
                self.app.log(f"api/here: could not build the answer ({type(e).__name__})")
                doc = {"computer": None, "how": None, "guess": False}
            self._send_json(200, doc)
            return
        if path == "/api/status":
            self._only(method, "GET")
            self._read_only_ok()
            doc = self.app.status(self._read_token(), host=self.headers.get("Host"))
            body = json.dumps(doc, separators=(",", ":")).encode()
            etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("ETag", etag)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return
        if path == "/jobs":
            self._only(method, "POST")
            t = self.app.require_client_token(self._token())
            status, body = self.app.submit(self._json_body(), t, host=self.headers.get("Host"))
            self.app.note_client(t.name, self.headers.get("User-Agent"))
            self._send_json(status, body)
            return
        if path == "/api/eta":
            self._only(method, "POST")
            self._read_only_ok()
            self._no_worker_token()
            self._send_json(200, self.app.eta(self._json_body()))
            return
        if path == "/worker/spec":
            self._only(method, "GET")
            t = self.app.require_worker_token(self._token())
            self._send_json(200, self.app.worker_spec_for(t, (query.get("pool") or [None])[0]))
            return
        if path == "/worker/login-ticket":
            # M8 §4.16 — 서브가 자기 코디네이터의 웹을 이 컴퓨터에서 여는 표. 워커 토큰만 청한다.
            # 본문은 쓰지 않지만 읽어서 연결을 깨끗이 둔다
            self._only(method, "POST")
            t = self.app.require_worker_token(self._token())
            self._json_body(limit=LOGIN_BODY_MAX)
            self._send_json(200, self.app.login_ticket_issue(t, str(self.client_address[0])))
            return
        if path == "/api/login-tickets":
            # 표를 청하는 쪽은 client 나 admin 토큰이다(워커 토큰은 `/worker/login-ticket`).
            # 메서드, 인증, 본문 차례다
            self._only(method, "POST")
            t = self.app.require_client_token(self._token())
            self._json_body(limit=LOGIN_BODY_MAX)
            self._send_json(200, self.app.login_ticket_issue(t, str(self.client_address[0])))
            return
        if path == "/api/login":
            # 익명 쓰기다 — 표가 인증을 대신한다. 거절은 어느 까닭이든 같은 403 하나이고(본문이
            # 없거나 표의 꼴이 틀려도 같다), 표를 알아맞히는 데 쓸 말은 하나도 주지 않는다
            self._only(method, "POST")
            try:
                body = self._json_body(limit=LOGIN_BODY_MAX)
            except JsonBodyError:
                body = None  # 표가 없는 본문과 같다 — 같은 403
            got = self.app.login_exchange(body, str(self.client_address[0]))
            self._send_json(200 if got is not None else 403, got or {"code": "ticket_bad"})
            return
        if path.startswith("/worker/binary/"):
            # M5u 결정 364 · 365 — 이 서버 버전의 Rust 워커 바이너리. 없으면 404 `no_worker_binary`
            # (앞단은 그때만 Python 워커로 돈다, Q4 (a)). 판정은 `rcm check` 의 `local rcmw` 와 같다
            from remote_ci_monitor import worker_binaries as wb

            self._only(method, "GET")
            self.app.require_worker_token(self._token())
            target = path[len(wb.ROUTE) :]
            folder = self.config.server.worker_binaries_dir
            served, why = wb.judge(folder, self.app.version, target, keep_open=True)
            # 있는데 못 여는 파일이면 까닭을 서버 로그에 한 번(triage-1 L1). 404 는 그대로다
            wb.note_refusal(folder, self.app.version, target, why, log_line)
            if served is None:
                raise ApiError(
                    404,
                    f"no rcmw {self.app.version} for {target} on this server",
                    code=wb.NO_BINARY_CODE,
                )
            wb.send_binary(self, served, self.app.version)
            return
        if path.startswith("/worker/handover/"):
            self._handover_worker_route(method, path, query)  # M9 §4.3 — 대상 워커의 아홉 길
            return
        if path.startswith("/worker/"):
            self._worker_route(method, path)
            return
        if path == "/api/handover" or path.startswith("/api/handover/"):
            self._handover_api_route(method, path, query)  # M9 §4.3 — 관리자 길
            return
        if path == "/api/merge":  # M9 PR6 §4.8 3 — 다른 신원의 메인에 합치기(관리자)
            if method not in ("GET", "POST"):
                raise ApiError(405, "method not allowed; use GET or POST")
            admin = self.app.require_admin(self._token())  # mutcheck: m9-merge-admin-check-skipped
            if method == "GET":
                self._send_json(200, self.app.merge_get())
            else:
                self._send_json(200, self.app.merge_start(admin, self._json_body()))
            return
        if path == "/api/machines":
            self._only(method, "GET")
            self._read_only_ok()
            self._no_worker_token()
            # 새 호스트 사실은 토큰이 있는 응답에만(Bearer 나 basic 의 자격, M5t-a TD31 · TD44).
            # 워커 토큰은 `_no_worker_token` 이 Bearer 만 막으므로 Basic 으로 올 수 있다 — 사람의
            # 읽기가 아니므로 싣지 않는다(P3 2라운드 검증자 2 #2)
            reader = self._read_token()
            authenticated = reader is not None and reader.kind != TOKEN_WORKER
            self._send_json(200, self.app.machines_doc(authenticated=authenticated))
            return
        if path == "/api/routing":
            # M7 §4.2 — 프리셋마다 「어디로 보냈을지」의 득실. 읽기 인증은 `/api/machines` 와 같다
            self._only(method, "GET")
            self._read_only_ok()
            self._no_worker_token()
            self._send_json(200, self.app.routing_doc(_int_param(query, "days", 14, 1, 45)))
            return
        if path == "/api/devices/ssh":
            # M10 §4.12 — 관리자 Bearer 만. 열쇠 · 지문은 싣지 않는다. 메서드 → 관리자 순서다
            self._only(method, "GET")
            self.app.require_admin(self._token())
            self._send_json(200, self.app.devices_ssh_doc())
            return
        if path in ("/api/devices", "/api/devices/remove"):
            # 토큰 이름과 연결한 때가 실리므로 `read_auth` 와 상관없이 관리자 Bearer 만 받는다(M5z).
            # 메서드 → 관리자 → 본문 순서다
            self._only(method, "GET" if path == "/api/devices" else "POST")
            t = self.app.require_admin(self._token())  # mutcheck: devices-route-without-admin
            if path == "/api/devices":
                self._send_json(200, self.app.devices_doc())
            else:
                self._send_json(*self.app.remove_device(self._json_body, t))
            return
        if path in ("/api/devices/here", "/api/devices/leave"):
            # M10 §4.6 · 결정 629 — 서브의 브라우저가 자기 컴퓨터를 끊는 두 라우트. client · admin
            # 토큰을 받고(워커 403 · 토큰 없음 401) 어느 쪽이든 같은 증명을 거친다.
            # 메서드 → 인증 → 본문 → 증명 순서다
            self._only(method, "GET" if path == "/api/devices/here" else "POST")
            t = self.app.require_client_token(self._token())
            addr = str(self.client_address[0])
            if path == "/api/devices/here":
                self._send_json(200, self.app.devices_here_doc(t, addr))
            else:
                self._send_json(*self.app.leave_this_computer(t, addr, self._json_body))
            return
        m = _RECHECK_RE.match(path)
        if m:
            self._only(method, "POST")
            t = self.app.require_admin(self._token())
            machine = "@local" if m.group(1) == "%40local" else m.group(1)
            self._send_json(200, self.app.recheck_route(machine, self._json_body(), t))
            return
        if path == "/api/repos":
            self._only(method, "GET")
            self._read_only_ok()
            self._no_worker_token()
            self._send_json(200, self.app.repos_list())
            return
        m = _VERSIONS_RE.match(path)
        if m:
            self._versions_route(method, m.group(1), m.group(2), m.group(3))
            return
        m = _RELEASE_RE.match(path)
        if m:
            self._release_route(method, m.group(1), m.group(2), m.group(3), query)
            return
        m = _REPO_RE.match(path)
        if m:
            self._repo_route(method, m.group(1), m.group(2), m.group(3), m.group(4))
            return
        if path == "/gc":
            self._only(method, "POST")
            self.app.require_admin(self._token())
            self._send_json(200, self.app.gc(self._json_body()))
            return
        if path == "/reload":
            self._only(method, "POST")
            self.app.require_admin(self._token())
            # 본문이 없거나 `{}` 면 진짜 reload(옛 클라이언트는 본문을 안 보낸다). 그 밖에는
            # `{"dry_run": bool}` 만 받는다 — `{"dryrun": true}` 같은 오타를 조용히 진짜 reload
            # 로 읽으면 미리 보자던 사람의 서버가 바뀐다
            body = self._json_body()
            if not isinstance(body, dict):
                raise ApiError(400, 'reload body must be a JSON object: {"dry_run": true|false}')
            unknown = sorted(set(body) - {"dry_run"})
            if unknown:
                raise ApiError(
                    400, f"unknown key(s) in the reload body: {', '.join(unknown)} — only dry_run"
                )
            dry_run = body.get("dry_run", False)
            if not isinstance(dry_run, bool):
                raise ApiError(400, "dry_run must be true or false")
            self._send_json(200, self.app.reload_config(dry_run=dry_run))
            return
        if path == "/pause" or path == "/resume":
            self._only(method, "POST")
            t = self.app.require_admin(self._token())
            self._json_body()  # 본문은 무시하되 읽어서 연결을 깨끗이 둔다
            self._send_json(200, self.app.pause(t) if path == "/pause" else self.app.resume())
            return
        m = _JOB_RE.match(path)
        if m:
            job_id = int(m.group(1))
            sub = m.group(2)
            if sub is None:
                self._only(method, "GET")
                self._read_only_ok()
                tail = _int_param(query, "tail", DEFAULT_TAIL, 0, MAX_TAIL)
                host = self.headers.get("Host")
                self._send_json(200, self.app.job_view(job_id, self._read_token(), tail, host))
                return
            if sub == "/tree/manifest":
                self._only(method, "POST")
                t = self.app.require_client_token(self._token())
                with self.app.manifest_slots:  # 본문 읽기·파싱·검증을 몇 개만 동시에
                    body = self._json_body(limit=MAX_MANIFEST_BODY)
                    self._send_json(200, self.app.receive_manifest(job_id, t, body))
                return
            if sub == "/priority":
                self._only(method, "POST")
                t = self.app.require_admin(self._token())
                self._send_json(200, self.app.set_job_priority(job_id, self._json_body(), t))
                return
            if sub == "/tree":
                self._only(method, "PUT")
                t = self.app.require_client_token(self._token())
                length = self._content_length()
                blobs = self.headers.get("X-RCM-Tree", "").strip().lower() == "blobs"
                job = self.app.begin_upload(job_id, t, length, blobs=blobs)
                self.connection.settimeout(UPLOAD_TIMEOUT)
                try:
                    if blobs:
                        body = self.app.receive_blobs(job, self.rfile, length)
                    else:
                        body = self.app.receive_upload(job, self.rfile, length)
                finally:
                    self.connection.settimeout(REQUEST_TIMEOUT)
                self._send_json(200, body)
                return
            if sub == "/log":
                self._only(method, "GET")
                # 404 가 여기로 보냈다(§3) — 문 앞에서 말이 끊기면 안내가 반쪽이다
                try:
                    t = self._require_read_token()
                except ApiError as e:
                    if e.status in (401, 403):
                        e.extra.setdefault(
                            "hint", f"job logs need that job's token — rcm logs {job_id}"
                        )
                    raise
                offset = _int_param(query, "offset", 0, 0, None)
                data, next_offset, more = self.app.log_bytes(job_id, t, offset)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-RCM-Next-Offset", str(next_offset))
                self.send_header("X-RCM-More", "1" if more else "0")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
                return
            if sub == "/artifacts":
                self._only(method, "GET")
                # 산출물은 공개 읽기가 아니다 — `read_auth = none` 이어도 토큰을 요구한다(§6)
                self._send_json(200, self.app.artifacts_view(job_id, self._require_read_token()))
                return
            if sub == "/artifacts/archive":
                self._only(method, "GET")
                self._artifact_archive(job_id)
                return
            if sub == "/artifacts/ack":
                self._only(method, "POST")
                t = self.app.require_client_token(self._token())  # 쓰기다 — Bearer 만(CSRF)
                self._send_json(200, self.app.ack_artifacts(job_id, t, self._json_body()))
                return
            if sub == "/keep":
                # `rcm keep N`(M5p §4.1) — 그 잡의 로그 자격, Bearer 만(쓰기다)
                self._only(method, "POST")
                t = self.app.require_client_token(self._token())
                self._json_body()  # 본문은 무시하되 읽어서 연결을 깨끗이 둔다
                status, body = self.app.keep_job(job_id, t, self.headers.get("Host"))
                self._send_json(status, body)
                return
            if sub == "/cancel":
                self._only(method, "POST")
                t = self.app.require_client_token(self._token())
                self._send_json(200, self.app.cancel(job_id, t, self._json_body()))
                return
            if sub == "/run-again":
                # 재사용 잡을 실제로 다시 돌린다(M11 결정 649) — 쓰기라 Bearer 만(CSRF)
                self._only(method, "POST")
                t = self.app.require_client_token(self._token())
                self._json_body()  # 본문은 읽고 버린다 — 연결을 깨끗이 둔다
                status, body = self.app.run_again(job_id, t, self.headers.get("Host"))
                self._send_json(status, body)
                return
            if sub == "/release-hold":
                # `rcm release-hold N`(M5t-b §4.12 · 결정 330) — admin, Bearer 만(쓰기다)
                self._only(method, "POST")
                t = self.app.require_admin(self._token())
                self._send_json(200, self.app.release_hold(job_id, t, self._json_body()))
                return
        if path in _STATIC_FILES or path.startswith("/static/"):
            self._only(method, "GET")
            self._read_only_ok()
            self._static(path)
            return
        if path == "/client" or path.startswith("/client/"):
            # 공개 저장소의 코드라 산출물(언제나 토큰)과 달리 `/api/status` 의 읽기 규칙을 따른다
            self._only(method, "GET")
            self._read_only_ok()
            self._client_wheel(raw_path.removeprefix("/client").removeprefix("/"))
            return
        raise ApiError(404, "not found", hint=not_found_hint(path))

    def _repo_route(
        self, method: str, name: str, sub: str | None, secret: str | None, file_name: str | None
    ) -> None:
        """`/api/repos/<name>/…` — 읽기는 읽기 규칙(비밀 목록은 토큰 필수), fetch·verify 는
        클라이언트 토큰, 비밀 쓰기·삭제는 admin(Bearer 만 — CSRF)."""
        if sub is None:
            self._only(method, "GET")
            self._read_only_ok()
            self._no_worker_token()
            self._send_json(200, self.app.repo_view(name))
            return
        if sub == "fetch":
            if secret is not None:
                raise ApiError(404, "not found", hint=not_found_hint(self.path))
            self._only(method, "POST")
            self.app.require_client_token(self._token())
            self._json_body()  # 본문은 없다 — 읽어서 연결을 깨끗이 둔다
            self._send_json(200, self.app.repo_fetch(name))
            return
        if sub == "verify":
            if secret is not None:
                raise ApiError(404, "not found", hint=not_found_hint(self.path))
            self._only(method, "POST")
            self.app.require_client_token(self._token())
            self._send_json(200, self.app.secrets_verify(name, self._json_body()))
            return
        if sub == "share":
            if secret is not None:
                raise ApiError(404, "not found", hint=not_found_hint(self.path))
            self._only(method, "POST")
            token = self.app.require_admin(self._token())
            self._send_json(200, self.app.repo_share_set(name, self._json_body(), token))
            return
        # secrets
        if secret is None:
            self._only(method, "GET")
            # 비밀의 **이름과 지문**도 공개 읽기가 아니다 — 아무 토큰이나, 그러나 토큰은 있어야
            self.app.require_client_token(self._require_read_token())
            self._send_json(200, self.app.secrets_view(name))
            return
        if method == "PUT":
            self.app.require_admin(self._token())
            length = self._content_length()
            if length > MAX_SECRET_BODY:
                raise ApiError(413, f"secret larger than {MAX_SECRET_BODY} bytes")
            data = self.rfile.read(length) if length else b""
            ctype = self.headers.get("Content-Type") or ""
            self._send_json(200, self.app.secret_put(name, secret, file_name, data, ctype))
            return
        if method == "DELETE":
            if file_name is not None:
                raise ApiError(404, "not found", hint=not_found_hint(self.path))
            self.app.require_admin(self._token())
            self._send_json(200, self.app.secret_delete(name, secret))
            return
        raise ApiError(405, "method not allowed", headers={"Allow": "PUT, DELETE"})

    def _release_route(
        self, method: str, name: str, action: str | None, sub: str | None, query: dict[str, Any]
    ) -> None:
        """`/api/repos/<name>/release/…`(계약 v2) — GET 은 읽기 규칙(워커 토큰 거부), plan ·
        review · upload · status · golive · listing/validate 는 클라이언트 토큰(되돌릴 수
        없는 모드는 App 이 admin 을 본다), 드라이버의 start · confirm · abort · retry 는
        admin. 쓰기는 Bearer 만(CSRF)."""
        host = self.headers.get("Host")
        is_get = action is None or action in ("github", "driver")
        if is_get or (action == "listing" and sub != "validate"):
            if sub is not None and not (action == "listing" and sub == "file"):
                raise ApiError(404, "not found", hint=not_found_hint(self.path))
            self._only(method, "GET")
            self._read_only_ok()
            self._no_worker_token()
            if action is None:
                self._send_json(200, self.app.release_state(name))
            elif action == "github":
                self._send_json(200, self.app.release_github(name))
            elif action == "driver":
                self._send_json(200, self.app.release_driver_view(name))
            elif sub == "file":
                data, ctype = self.app.release_listing_file(name, (query.get("path") or [None])[0])
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
            else:
                build = (query.get("build_name") or [None])[0]
                self._send_json(200, self.app.release_listing(name, build))
            return
        if sub is not None and not (action == "listing" and sub == "validate"):
            raise ApiError(404, "not found", hint=not_found_hint(self.path))
        self._only(method, "POST")
        if action == "listing":
            self.app.require_client_token(self._token())
            self._send_json(200, self.app.release_listing_validate(name, self._json_body()))
            return
        if action in ("plan", "review", "upload", "status", "golive"):
            t = self.app.require_client_token(self._token())
            fn = {
                "plan": self.app.release_plan,
                "review": self.app.release_review,
                "upload": self.app.release_upload,
                "status": self.app.release_status,
                "golive": self.app.release_golive,
            }[action]
            status, body = fn(name, self._json_body(), t, host)
            self._send_json(status, body)
            return
        t = self.app.require_admin(self._token())
        body = self._json_body()
        if action == "start":
            self._send_json(202, self.app.release_start(name, body, t, host))
        elif action == "confirm":
            self._send_json(202, self.app.release_confirm(name, body, t, host))
        else:
            self._send_json(202, self.app.release_abort_or_retry(name, body, t, host, kind=action))

    def _versions_route(self, method: str, name: str, vid: str | None, sub: str | None) -> None:
        """`/api/repos/<name>/release/versions[/<id>[/listing|/diff]]`(버전 페이지) — GET 은 읽기
        규칙(워커 토큰 거부), POST · PUT · DELETE 는 admin(Bearer 만). 403 `admin_required`."""
        host = self.headers.get("Host")
        version_id = int(vid) if vid is not None else None

        def read() -> None:
            self._read_only_ok()
            self._no_worker_token()

        def write() -> TokenInfo:
            return self.app.require_client_token(self._token())

        if version_id is None:
            if method == "GET":
                read()
                self._send_json(200, self.app.release_versions(name))
            elif method == "POST":
                t = write()
                status, body = self.app.release_version_create(name, self._json_body(), t, host)
                self._send_json(status, body)
            else:
                raise ApiError(
                    405, "method not allowed; use GET or POST", headers={"Allow": "GET, POST"}
                )
            return
        if sub is None:
            if method == "GET":
                read()
                self._send_json(200, self.app.release_version_view(name, version_id))
            elif method == "DELETE":
                t = write()
                status, body = self.app.release_version_discard(name, version_id, t, host)
                self._send_json(status, body)
            else:
                raise ApiError(
                    405, "method not allowed; use GET or DELETE", headers={"Allow": "GET, DELETE"}
                )
            return
        if sub == "listing":
            self._only(method, "PUT")
            t = write()
            body = self._json_body(limit=LISTING_BODY_MAX_BYTES)
            self._send_json(200, self.app.release_version_put_listing(name, version_id, body, t))
            return
        self._only(method, "GET")
        read()
        self._send_json(200, self.app.release_version_diff(name, version_id))

    def _artifact_archive(self, job_id: int) -> None:
        """묶음을 흘려보낸다. 전송 슬롯은 **기다리지 않는다** — 일반 슬롯을 쥔 채 기다리면
        heartbeat·cancel·status 가 굶는다(§6)."""
        path, size, jid = self.app.artifact_archive(job_id, self._require_read_token())
        if not self.app.transfer_slots.acquire(blocking=False):
            raise ApiError(
                503,
                "too many concurrent artifact transfers",
                headers={"Retry-After": "5"},
            )
        try:
            with self.app.store.hold_bundle(jid):
                try:
                    fh = path.open("rb")
                except OSError:
                    raise ApiError(503, "artifacts are unavailable") from None
                with fh:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-tar")
                    self.send_header("Content-Length", str(size))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header(
                        "Content-Disposition",
                        f'attachment; filename="job-{jid}-artifacts.tar"',
                    )
                    self.end_headers()
                    if self.command == "HEAD":
                        return
                    self.connection.settimeout(self.config.server.artifact_transfer_timeout_seconds)
                    try:
                        while True:
                            chunk = fh.read(UPLOAD_CHUNK)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                    finally:
                        self.connection.settimeout(REQUEST_TIMEOUT)
        finally:
            self.app.transfer_slots.release()
            self.app.finalize_bundle_hold(jid)

    def _blob_slot(self) -> None:
        """manifest · blob 전송 자리 하나를 잡는다. 없으면 기다리지 않고 503 + `Retry-After` — 이 두
        길의 503 은 워커가 짧게 다시 묻고 안 되면 `GET …/tree` 로 가므로 잡이 `lost` 가 되지 않는다.
        `/tree` 는 이 자리를 쓰지 않는다(그 길의 503 은 끊김이다, 결정 259)."""
        if not self.app.blob_slots.acquire(blocking=False):
            raise ApiError(503, "too many concurrent blob transfers", headers={"Retry-After": "1"})

    def _send_worker_manifest(self, token: Any, job_id: int, session: str | None) -> None:
        """`GET /worker/jobs/{id}/manifest` 의 답. 큰 목록은 `/tree` · `/blobs` 처럼 업로드 시한
        (60초)으로 보낸다(요청 시한 10초로는 느린 회선에서 반쯤 보내다 끊긴다). 워커가
        `Accept-Encoding: gzip` 을 보냈으면 압축해서 보낸다 — 작은 파일이 많으면 목록이 tar 보다
        크다."""
        self._blob_slot()
        try:
            body = json.dumps(
                self.app.worker_manifest(token, job_id, session), separators=(",", ":")
            ).encode()
            headers = {"Content-Type": "application/json; charset=utf-8"}
            if "gzip" in (self.headers.get("Accept-Encoding") or "").lower():
                body = gzip.compress(body, compresslevel=6, mtime=0)
                headers["Content-Encoding"] = "gzip"
            self.send_response(200)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.connection.settimeout(UPLOAD_TIMEOUT)
            try:
                self.wfile.write(body)
            finally:
                self.connection.settimeout(REQUEST_TIMEOUT)
        finally:
            self.app.blob_slots.release()

    def _send_worker_blobs(self, token: Any, job_id: int, session: str | None, body: Any) -> None:
        """`POST /worker/jobs/{id}/blobs` 의 답 — 임시 파일에 쓴 tar.gz 를 `Content-Length` 와 함께
        64 KiB 씩 흘리고 끝나면(실패해도) 지운다. `transfer_slots`(산출물 전송)는 쓰지 않고 이 길의
        자리(`blob_slots`)를 쓴다."""
        self._blob_slot()
        try:
            self._send_worker_blobs_held(token, job_id, session, body)
        finally:
            self.app.blob_slots.release()

    def _send_worker_blobs_held(
        self, token: Any, job_id: int, session: str | None, body: Any
    ) -> None:
        part, sent, total = self.app.worker_blobs(token, job_id, session, body)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/gzip")
            self.send_header("Content-Length", str(part.stat().st_size))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.connection.settimeout(UPLOAD_TIMEOUT)
            try:
                with part.open("rb") as fh:
                    while chunk := fh.read(UPLOAD_CHUNK):
                        self.wfile.write(chunk)
            finally:
                self.connection.settimeout(REQUEST_TIMEOUT)
            self.app.log(f"worker tree #{job_id}: {sent} of {total} bytes sent")
        finally:
            part.unlink(missing_ok=True)

    def _no_worker_token(self) -> None:
        """읽기 규칙의 라우트라도 워커 토큰이 제시되면 거절한다(워커 토큰은 `/worker/*` 만)."""
        t = self._token()
        if t is not None and t.kind == TOKEN_WORKER:
            raise ApiError(403, "worker tokens cannot use the client API")

    def _leave_route(self, method: str, token: TokenInfo) -> None:
        """`POST /worker/leave` — 인증 · 메서드 · 본문 · 저장소 순서.

        토큰에 `pair_id` 가 있고 요청에 nonce 가 있으면 200 · 202 · 409 본문에 `leave_mac` 을
        단다(결정 604). 401 은 기존 거절 MAC 이 단다."""
        self._only(method, "POST")
        try:
            status, doc = self.app.worker_leave(token, self._json_body)
        except ApiError as e:
            if e.status == 409 and isinstance(e.extra.get("code"), str):
                mac = self._leave_mac(409, e.extra["code"])
                if mac is not None:
                    e.extra[LEAVE_MAC_KEY] = mac
            raise
        mac = self._leave_mac(status, str(doc.get("state", "")))
        if mac is not None:
            doc = {**doc, LEAVE_MAC_KEY: mac}
        self._send_json(status, doc)

    def _leave_mac(self, status: int, what: str) -> str | None:
        """`pair_mac(K, "rcm-leave-v1", "POST", "/worker/leave", 상태, state|code, nonce, sha256)`.
        달 수 없으면 None — 계산이 실패해도 응답은 그대로 나간다."""
        headers = self.headers
        nonce = headers.get(NONCE_HEADER)
        if not isinstance(nonce, str) or not pair_core.HEX64_RE.fullmatch(nonce):
            return None
        try:
            if headers.get("Content-Encoding") or not self.body.drain() or not self.body.complete:
                return None
            pair_id = self.app.store.token_pair_id(bearer_secret(headers.get("Authorization")))
            if pair_id is None:
                return None
            k = pair_core.derive_pair_secret(self.app.pair_key, pair_id)
            return pair_core.pair_mac(
                k,
                LEAVE_LABEL,
                "POST",
                "/worker/leave",
                str(int(status)),
                what,
                nonce,
                self.body.sha256,
            )
        except Exception as exc:  # noqa: BLE001 — MAC 을 못 달아도 답은 답이다
            self.app.log(f"pair: no leave_mac on a {status} answer ({type(exc).__name__})")
            return None

    def _worker_route(self, method: str, path: str) -> None:
        """`/worker/*` — 워커 토큰만. 인증을 먼저 해 라우트 존재 여부를 익명에게 알리지 않는다."""
        t = self.app.require_worker_token(self._token())
        if path == "/worker/device":
            self._only(method, "GET")
            self._send_json(200, self.app.worker_device_doc(t))
            return
        if path == "/worker/leave":
            self._leave_route(method, t)
            return
        m = _WORKER_RE.match(path)
        if m:
            self._only(method, "POST")
            what = m.group(1)
            body = self._json_body()
            if what == "register":
                answer = self.app.worker_register(t, body)
                # 다른 주소의 재등록을 서버 로그에(M5t-c T6) — 성공한 등록만
                self.app.note_register_addr(t.name, str(self.client_address[0]))
                self.app.note_heard_addr(t.name, str(self.client_address[0]))  # M12
                self._send_json(200, answer)
            elif what == "capabilities":
                self._send_json(200, self.app.worker_capabilities(t, body))
            elif what == "claim":
                self.connection.settimeout(UPLOAD_TIMEOUT)  # long-poll 은 일반 타임아웃보다 길다
                try:
                    out = self.app.worker_claim(t, body)
                finally:
                    self.connection.settimeout(REQUEST_TIMEOUT)
                if out is None:
                    self.send_response(204)
                    self.send_header("Content-Length", "0")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                else:
                    self._send_json(200, out)
            else:
                answer = self.app.worker_heartbeat(t, body)
                self.app.note_heard_addr(t.name, str(self.client_address[0]))  # M12
                # 교체가 있을 때만 키 `handover` 를 더한다(M9 §4.3 3, F82) — 없으면 응답은 그대로다
                self.app.handover_heartbeat(t, body, answer, str(self.client_address[0]))
                self._send_json(200, answer)
            return
        if path == "/worker/ssh":
            # M10 §4.8 — 짝지은 워커의 SSH 제안. 인증은 위에서 했고 본문은 8 KiB 까지다
            self._only(method, "POST")
            self._send_json(
                200,
                self.app.worker_ssh(
                    t, self._json_body(device_ssh.MAX_BODY), str(self.client_address[0])
                ),
            )
            return
        m = _WORKER_JOB_RE.match(path)
        if not m:
            raise ApiError(404, "not found")
        job_id = int(m.group(1))
        what = m.group(2)
        # 본문이 없는 라우트는 세션을 헤더로 싣는다(M5t-b §4.10). 모양이 틀리면 400(`error` 만)
        session = self.app._session_arg(self.headers.get(SESSION_HEADER), where=SESSION_HEADER)
        if what == "tree":
            self._only(method, "GET")
            tar_path = self.app.worker_tree_path(t, job_id, session)
            size = tar_path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/gzip")
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command == "HEAD":
                return
            self.connection.settimeout(UPLOAD_TIMEOUT)
            try:
                with tar_path.open("rb") as fh:
                    while True:
                        chunk = fh.read(UPLOAD_CHUNK)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            finally:
                self.connection.settimeout(REQUEST_TIMEOUT)
            return
        # M11 §4.6 — manifest 와 모자란 blob 만 받는 길. 틀린 메서드는 405 이고 끝의 `finish` 로
        # 흘러가지 않는다(그 분기는 이 둘 뒤에 있다)
        if what == "manifest":
            self._only(method, "GET")
            self._send_worker_manifest(t, job_id, session)
            return
        if what == "blobs":
            self._only(method, "POST")
            self._send_worker_blobs(t, job_id, session, self._json_body())
            return
        if what == "artifacts":
            if method == "GET":
                self._send_json(200, self.app.worker_artifacts_status(t, job_id, session))
                return
            self._only(method, "PUT")
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/x-tar":
                raise ApiError(415, "artifact bundle must be application/x-tar")
            length = self._content_length()
            if not self.app.transfer_slots.acquire(blocking=False):
                raise ApiError(
                    503, "too many concurrent artifact transfers", headers={"Retry-After": "5"}
                )
            self.connection.settimeout(self.config.server.artifact_transfer_timeout_seconds)
            try:
                status, body = self.app.worker_receive_artifacts(
                    t, job_id, self.rfile, length, session
                )
            finally:
                self.connection.settimeout(REQUEST_TIMEOUT)
                self.app.transfer_slots.release()
            self._send_json(status, body)
            return
        self._only(method, "POST")
        if what == "log":
            # 오프셋 헤더(M5t-b §4.5 step 1) — 모양이 틀리면 본문을 읽기 전에 400
            offset = log_offset_arg(self.headers.get(LOG_OFFSET_HEADER))
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/octet-stream":
                raise ApiError(415, "log body must be application/octet-stream")
            n = self._content_length()
            if n > MAX_WORKER_LOG_BODY:
                raise ApiError(413, f"log body larger than {MAX_WORKER_LOG_BODY} bytes")
            self.connection.settimeout(UPLOAD_TIMEOUT)
            try:
                data = self.rfile.read(n) if n else b""
            finally:
                self.connection.settimeout(REQUEST_TIMEOUT)
            if len(data) < n:
                raise ApiError(400, "log body interrupted")
            self._send_json(200, self.app.worker_log(t, job_id, data, session, offset))
            return
        body = self._json_body()
        if what == "phase":
            self._send_json(200, self.app.worker_phase(t, job_id, body))
        else:
            self._send_json(200, self.app.worker_finish(t, job_id, body))

    def _client_wheel(self, name: str) -> None:
        """`/client/<파일명>` — 도는 버전의 **정확한 파일명**만 200. 다른 이름은 404 + 맞는 이름.

        pip 는 URL 의 마지막 마디로 파일 종류를 정하므로 이름 없는 별칭은 만들지 않는다.
        """
        expected = wheel_filename(self.app.version)
        if name != expected:
            raise ApiError(
                404, "not found", hint=f"the client wheel for this server is /client/{expected}"
            )
        data, sha = self.app.client_wheel_bytes()
        etag = f'"{sha}"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", f'attachment; filename="{expected}"')
        self.send_header("Cache-Control", "no-cache")  # ETag 재검증은 살리고 캐시 사용은 막는다
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("ETag", etag)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _static(self, path: str) -> None:
        """정적 UI. 세 파일만 준다. ETag 는 sha256 앞 16자, 나머지 /static/* 는 404."""
        entry = _STATIC_FILES.get(path)
        if entry is None:
            raise ApiError(404, "not found")
        name, ctype = entry
        body = read_web_asset(name)
        if body is None:
            raise ApiError(404, "web assets missing from this installation")
        etag = '"' + hashlib.sha256(body).hexdigest()[:16] + '"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")  # ETag 재검증은 살리고 캐시 사용은 막는다
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("ETag", etag)
        if name == "index.html":
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                "img-src 'self' data:; font-src 'self'; base-uri 'none'; form-action 'none'; "
                "frame-ancestors 'none'",
            )
            self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _only(self, method: str, allowed: str) -> None:
        if method != allowed:
            raise ApiError(405, f"method not allowed; use {allowed}")

    # ── SSE ─────────────────────────────────────────────────────────────────

    def _sse_write(self, kind: str, event_id: int | None, data: dict[str, Any]) -> None:
        frame = f"event: {kind}\n"
        if event_id is not None:
            frame += f"id: {event_id}\n"
        frame += "data: " + json.dumps(data, separators=(",", ":")) + "\n\n"
        self.wfile.write(frame.encode())
        self.wfile.flush()

    def _sse(self, job_id: int | None) -> None:
        """`GET /events` · `GET /jobs/{id}/events`. 세마포어 대신 `sse_max_connections` 로 센다."""
        if self.command != "GET":
            raise ApiError(405, "method not allowed; use GET")
        app = self.app
        job: Job | None = None
        # 잡별 스트림도 읽기 라우트 — 인증 먼저(basic 모드의 익명 스트림 차단), 존재 여부는 그 뒤
        self._read_only_ok()
        if job_id is not None:
            job = app.store.get_job(job_id)
            if job is None:
                raise ApiError(404, "no such job")
        if not app.sse_acquire():
            body = json.dumps(
                {"error": "too many event streams", "fallback": "poll", "poll_seconds": 10}
            ).encode()
            self.send_response(503)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Retry-After", "10")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True
            return
        raw_last = self.headers.get("Last-Event-ID")
        last_id: int | None = None
        if raw_last:
            try:
                last_id = int(raw_last)
            except ValueError:
                last_id = None
        sub = app.bus.subscribe(last_id=last_id)
        keepalive = float(self.config.server.sse_keepalive_seconds)
        try:
            self.connection.settimeout(
                SSE_WRITE_TIMEOUT_SECONDS
            )  # 느린 클라이언트에 shutdown 이 안 걸리게
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            now = app.now_fn()
            self._sse_write(
                "hello",
                app.bus.last_id,
                {
                    "last_id": app.bus.last_id,
                    "generated_at": iso(now),
                    "server": {
                        "version": app.version,
                        "uptime_seconds": round((now - app.started_at).total_seconds()),
                    },
                },
            )
            if job is not None and job.is_terminal:
                self._sse_write(
                    KIND_JOB_FINISHED,
                    app.bus.last_id,
                    {"job_id": job.id, "state": job.state, "exit_code": job.exit_code},
                )
                return
            last_write = time.monotonic()
            while not app.stop.is_set():
                ev = sub.get(timeout=min(keepalive, SSE_TICK_SECONDS))
                if ev is not None and ev.kind == KIND_SERVER and ev.data.get("shutdown"):
                    return
                if ev is None:
                    if time.monotonic() - last_write >= keepalive:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                        last_write = time.monotonic()
                    continue
                if job_id is not None and ev.kind in JOB_KINDS and ev.data.get("job_id") != job_id:
                    continue
                if job_id is not None and ev.kind in (KIND_HOST_SAMPLE, KIND_SERVER):
                    # 잡별 스트림은 그 잡의 job_changed·job_finished·marker 만(PLAN).
                    # `server`(레인 상태)는 마커 한 줄에도 발행되므로 여기서 걸러야 한다
                    continue
                self._sse_write(ev.kind, ev.id, ev.data)
                last_write = time.monotonic()
                if job_id is not None and ev.kind == KIND_JOB_FINISHED:
                    return
        finally:
            app.bus.unsubscribe(sub)
            app.sse_release()
            self.close_connection = True


def _int_param(
    query: dict[str, list[str]], name: str, default: int, lo: int, hi: int | None
) -> int:
    raw = query.get(name)
    if not raw:
        return default
    try:
        v = int(raw[0])
    except ValueError as e:
        raise ApiError(400, f"{name} must be an integer") from e
    if v < lo or (hi is not None and v > hi):
        raise ApiError(400, f"{name} out of range")
    return v


class RcmHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    # listen 백로그. socketserver 기본은 5 라 연결 6 개가 한꺼번에 오면 macOS 가 남는 것을 끊었다
    # (클라이언트에는 BrokenPipe/ConnectionReset — 동시 취소 시험이 10 번에 한 번 빨개졌다).
    # 워커 · 웹 · `rcm wait` 여럿이 겹치는 운영도 같다. 동시 처리 상한은 여전히 `slots` 가 정한다.
    request_queue_size = 128

    def __init__(self, address: tuple[str, int], app: App | None = None):
        # `app` 없이도 만들 수 있다 — `serve()` 는 포트를 **먼저** 잡고 그 다음에 DB 를 연다
        # (M5l L5 · 리뷰 pr-94 B-1). 요청은 `attach()` 뒤 `serve_forever()` 에서야 처리된다.
        self._handler = type("BoundHandler", (Handler,), {"app": None})
        super().__init__(address, self._handler)  # 여기서 bind + listen
        self.app: App | None = None
        self.slots: threading.BoundedSemaphore | None = None
        if app is not None:
            self.attach(app)

    def attach(self, app: App) -> None:
        """바인딩된 소켓에 앱을 붙인다 — 이때부터 핸들러가 `app` 을 본다."""
        self._handler.app = app
        self.app = app
        self.slots = threading.BoundedSemaphore(app.config.server.max_concurrent_requests)

    def server_bind(self) -> None:
        # HTTPServer.server_bind 는 socket.getfqdn() 으로 역방향 DNS 를 조회한다 — macOS 에서
        # 수십 초 멈출 수 있다(CI 에서 실측). 이름은 쓰지 않으므로 조회를 건너뛴다.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)

    def handle_error(self, request: Any, client_address: Any) -> None:
        # 소켓 오류 스택을 stderr 에 쏟지 않는다(debug 에만)
        if self.app is not None and self.app.debug:
            super().handle_error(request, client_address)


def make_server(app: App, *, bind: str | None = None, port: int | None = None) -> RcmHTTPServer:
    address = (bind or app.config.server.bind, app.config.server.port if port is None else port)
    return RcmHTTPServer(address, app)


def _stop_on_signals(stop: threading.Event, log: Callable[[str], None]) -> None:
    """SIGINT · SIGTERM 으로 `stop` 을 세운다 — 주 스레드가 아니면(시험) 건드리지 않는다."""

    def _handler(signum: int, _frame: Any) -> None:
        log(f"signal {signum}: shutting down")
        stop.set()

    try:
        signal.signal(signal.SIGINT, _handler)
        signal.signal(signal.SIGTERM, _handler)
    except ValueError:  # 주 스레드가 아니다
        pass


def serve(
    config: ServerConfig,
    *,
    debug: bool = False,
    ready: Callable[[int], None] | None = None,
    stop: threading.Event | None = None,
    search: Callable[[], Any] | None = None,
) -> int:
    """`rcm serve` 본체. SIGINT/SIGTERM 으로 멈춘다.

    시험 이음매: `ready(port)` 는 포트를 잡고 뜬 뒤에 불리고, `stop` 이 서면 서버가 멈춘다.
    `search` 는 같은 신원 검사(⑤, M9 §4.8 4)가 같은 망을 찾는 함수다 —
    없으면 `mdns.search_servers`."""
    data_dir = config.data_dir
    # ⓪ `handed-over.json`(M9 §4.6) — 포트를 잡기 전에 본다. 은퇴한 옛 메인은 은퇴 모드로 가고,
    # 낡은 표식은 치우고 메인으로 뜬다
    pre = pre_serve(config, lambda: read_pair_key(data_dir / PAIR_KEY_FILE), log_line)
    if pre.exit is not None:
        return pre.exit
    if pre.retired is not None:
        from remote_ci_monitor.retired import serve_retired

        stopper = stop if stop is not None else threading.Event()
        if stop is None:
            _stop_on_signals(stopper, log_line)
        return serve_retired(config, pre.retired, ready=ready, stop=stopper)
    # 순서가 곧 안전장치다: 포트 → DB → 앱. 포트를 못 잡으면(도는 서비스 곁에서 다른 빌드로
    # `rcm serve --config <같은 설정>`) DB 를 열지도 않는다 — 열면 마이그레이션이 먼저 일어나고
    # 옛 서비스는 다음 재시작에서 못 뜬다(2026-09-10 사고 · M5l L5 · 리뷰 pr-94 B-1).
    # 기동 단계를 하나씩 남긴다 — 「listening」 만 있으면 느린 구간(마이그레이션·mDNS)이 안 보인다.
    # 개수는 미리 안다: port · database · presets + App.start 가 켜는 일곱.
    progress = Startup(STARTUP_STEPS, log=log_line, now=time.monotonic)
    began = time.monotonic()
    httpd = RcmHTTPServer((config.server.bind, config.server.port))
    bound_at = time.monotonic()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        store = Store(data_dir / "rcm.sqlite3")
    except BaseException:
        httpd.server_close()
        raise
    try:
        # ③ `handover-in.json` 판정 S-1~S-5(M9 §4.6) — `pair.key` 와 같은 신원 검사보다 앞이다
        # (HO171). S-5 는 `StoreError` 라 `cannot start server: …` 종료 2 가 된다
        handover_startup = startup_check(store, config, log_line)
    except BaseException:
        httpd.server_close()
        store.close()
        raise
    try:
        # 서버 신원 키(M5t-c §4.2) — 없고 살아 있는 짝 토큰이 있으면 여기서 기동을 거절한다
        # (`PairKeyError` 는 `StoreError` 라 `cannot start server: …` 종료 2 가 된다, F23)
        pair_key = load_or_create_pair_key(data_dir, store)
    except BaseException:
        httpd.server_close()
        store.close()
        raise
    # 두 줄은 **DB 가 열린 뒤에** 찍는다 — 못 열면 거절이 `rcm:` 한 줄이어야 하기
    # 때문이다(2026-09-10 사고 · tests/test_cli_serve_refusal.py). 잰 값은 각 구간의
    # 실제 소요라, 어느 쪽이 느렸는지는 그대로 남는다.
    opened_at = time.monotonic()
    bound_host, bound_port = httpd.server_address[0], httpd.server_address[1]
    progress.step("port", f"http://{bound_host}:{bound_port}", seconds=bound_at - began)
    progress.step("database", f"schema v{DB_VERSION}", seconds=opened_at - bound_at)
    # ⑤ 같은 신원 검사(M9 §4.8 4) — `handover-in.json` 판정 ③ 과 `pair.key` ④ 뒤, App ⑥ 앞이다.
    # 광고하는 서버이고 짝 토큰이 있고 행이 `pending` 이 아닐 때만 같은 망을 찾는다
    try:
        # mutcheck: m9-identity-check-skipped
        ident = check_on_start(store, config, pair_key, search=search, log=log_line)
    except BaseException:
        httpd.server_close()
        store.close()
        raise
    if ident.retire is not None:  # 예외 (가) — 봉인 중인 이 서버를 이어받은 새 메인이 보인다
        try:
            marker = retire_on_start(store, config, pair_key, ident.retire, log_line)
        except Exception as e:  # noqa: BLE001 — 1 로 끝나 서비스 관리자가 다시 띄운다(A-5)
            log_line(f"handover: could not retire after seeing the new coordinator — {e}")
            return 1
        finally:
            httpd.server_close()
            store.close()
        from remote_ci_monitor.retired import serve_retired

        stopper = stop if stop is not None else threading.Event()
        if stop is None:
            _stop_on_signals(stopper, log_line)
        return serve_retired(config, marker, ready=ready, stop=stopper)
    if ident.refuse is not None:
        httpd.server_close()
        store.close()
        raise StoreError(ident.refuse)
    progress.step("identity", ident.detail)
    try:
        app = App(config, store, debug=debug, pair_key=pair_key)
        app.handover_startup = handover_startup
        httpd.attach(app)
    except BaseException:
        httpd.server_close()
        store.close()
        raise
    # 은퇴가 끝나면(M9 §4.6 ⑥) 서버 루프를 멈추고 같은 프로세스가 은퇴 모드로 넘어간다
    handed: dict[str, Any] = {}

    def _retired(kind: str, code: int | None) -> None:
        handed["kind"], handed["code"] = kind, code
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    app.handover_on_retired = _retired
    progress.step("presets", _presets_detail(config))
    app.start(progress=progress)
    host, port = httpd.server_address[0], httpd.server_address[1]
    app.log(
        f"rcm {app.version} listening on http://{host}:{port} · lanes {config.server.lanes} · "
        f"presets {', '.join(p.name for p in config.presets) or '(none)'} · data {data_dir}"
    )
    if config.server.bind not in LOOPBACK_BINDS and config.server.read_auth == "none":
        app.log(
            "warning: bound to a non-loopback address with read_auth = none — LAN/Tailscale only"
        )

    def _stop(signum: int, _frame: Any) -> None:
        app.log(f"signal {signum}: shutting down")
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    def _reload_now(signum: int) -> None:
        """거절도 사고도 서버를 멈추지 않는다. 신호로 들어온 길에는 돌려줄 상대가 없으니
        로그가 답이다 — 그래서 거절 사유도 그대로 찍는다."""
        try:
            app.log(f"signal {signum}: reloading the config")
            app.reload_config()
        except ApiError as e:
            app.log(f"reload refused: {e.message}")
        except Exception as e:  # noqa: BLE001 — 다시 읽기 실패가 서버를 내려서는 안 된다
            app.log(f"reload failed: {_safe(_error_text(e))}")
        finally:
            # 이 스레드가 연 DB 연결은 스레드가 죽어도 스스로 닫히지 않는다 — 신호마다 하나씩 쌓인다
            store.close()  # mutcheck: sighup-thread-keeps-connection

    def _reload(signum: int, _frame: Any) -> None:
        """SIGHUP — 같은 머신에서 `kill -HUP` 또는 `launchctl kill -HUP` 으로.

        처리기는 주 스레드에서 도는 중에 또 신호를 받을 수 있다. 거기서 reload 를 바로 돌면 안쪽이
        바깥쪽의 설정 읽기 · 꽂기 사이에 끼므로, 짧은 스레드에 맡기고 곧 돌아온다. 스레드끼리는
        `reload_config` 의 잠금이 차례를 세운다.
        """
        try:
            threading.Thread(
                target=_reload_now, args=(signum,), name="rcm-sighup-reload", daemon=True
            ).start()  # mutcheck: sighup-reload-runs-inline
        except Exception as e:  # noqa: BLE001  # mutcheck: sighup-start-failure-escapes
            # 스레드를 못 만들어도(자원 부족) 처리기는 주 스레드 밖으로 오류를 내보내지 않는다 —
            # 내보내면 `serve_forever` 가 끝난다. 이 신호의 reload 는 하지 못한 채 로그만 남긴다
            app.log(f"reload not started: {_safe(_error_text(e))}")

    try:
        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
        if hasattr(signal, "SIGHUP"):  # 윈도에는 없다
            signal.signal(signal.SIGHUP, _reload)
    except ValueError:  # 주 스레드가 아니다(시험이 스레드에서 `serve` 를 부른다)
        pass
    if stop is not None:
        threading.Thread(
            target=lambda: (stop.wait(), httpd.shutdown()), name="rcm-serve-stop", daemon=True
        ).start()
    if ready is not None:
        ready(int(port))
    try:
        httpd.serve_forever(poll_interval=0.5)
    finally:
        httpd.server_close()
        app.shutdown()
        store.close()
        app.log("stopped")
    kind = handed.get("kind")
    if kind == "exit":  # ⑥ 이 실패했다 — 1 로 끝나 서비스 관리자가 다시 띄운다(HO146)
        return int(handed.get("code") or 1)
    if kind == "retired":  # ⑥ 이 끝났다 — App 을 닫았다. 같은 프로세스가 은퇴 모드로 간다(⑧)
        from remote_ci_monitor.handover import read_marker
        from remote_ci_monitor.retired import serve_retired

        marker = read_marker(data_dir)
        if marker is not None:
            stopper = stop if stop is not None else threading.Event()
            if stop is None:
                _stop_on_signals(stopper, log_line)
            return serve_retired(config, marker, ready=ready, stop=stopper)
    return 0
