"""서버 쪽 능력 — 보고를 받고, 판정하고, 배치하고, 점검을 건다(M5n · `docs/m5n-workplan.md`).

`App` 에 섞는 믹스인이다(`RemoteWorkersMixin` 과 같은 모양). 규칙은 순수 계층
(`core/capability.py` · `core/queue.py`)에 있고, 여기는 그 규칙에 무엇을 넣을지만 정한다:

- 보고: 로컬은 서버 프로세스가 스스로 재고(`measure_capabilities`), 원격은
  `POST /worker/capabilities` 로 받는다. 세대(`generation`)가 다르면 거절한다(§4.2).
- 판정: (워커, 프리셋)마다 `capability.verdict` — 보고가 없거나 낡으면 unknown(fail-closed).
- claim: `Claimant`(eligible 인 any-capable 프리셋 · checks 로 막힌 pool 프리셋)를 만든다.
- 상태: 대기 잡마다 `Placement`(들어갈 수 있는 워커와 못 들어가는 이유).
- 점검: 지문이 바뀐 워커에 점검 프리셋을 (워커, 점검, 지문)마다 **한 번만** 스스로 건다.
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from remote_ci_monitor.config import _NAME_RE
from remote_ci_monitor.core import capability as cap
from remote_ci_monitor.core.capability import (
    CapabilityReport,
    Fingerprint,
    PresetFacts,
    ProbeResult,
    Verdict,
)
from remote_ci_monitor.core.model import (
    CANCELLING,
    DEFAULT_POOL,
    MODE_GIT_REF,
    PLACEMENT_CAPABLE,
    PLACEMENT_POOL,
    REASON_CHECK_FAILED,
    REASON_CHECK_PENDING,
    REASON_HELD_BY_LOAD,
    REASON_NO_CAPABLE_MACHINE,
    RUNNING,
    Job,
    LocalMachine,
    Placement,
    PlacementNote,
    Preset,
)
from remote_ci_monitor.core.progress import clean_line
from remote_ci_monitor.store import Claimant, MachineRow, TargetGone

LOCAL = cap.LOCAL_WORKER
#: 자동 점검의 요청자(토큰이 아니다 — 이 이름의 토큰은 없다)
CHECK_REQUESTER = "rcm:check"
CHECK_LABEL = "rcm (machine check)"
#: 한 워커가 보고하는 저장소 이름의 상한 — 이 위는 보고를 거절하지 않고 넘치는 이름을 버릴 뿐이다
MAX_REPOS = 1024
#: 보고 값 상한(§4.1) — 워커가 정규화했어도 서버가 다시 잰다
PROBE_VALUE_MAX = cap.PROBE_VALUE_MAX
#: 판정에서 「도구 문제」— pool 잡은 이것으로 막지 않는다(결정 98: 집어서 즉시 tool_missing).
#: M7 의 새 코드 여덟도 같은 대접이다(결정 520) — 새 이유는 any-capable 잡만 막고 pool 잡은 오늘처럼
#: 집어서 돈다. 이 묶음에서 빠지면 pool 프리셋이 새 이유로 조용히 막힌다
_TOOL_CODES = frozenset({cap.CODE_TOOL_MISSING, cap.CODE_WORKSPACE_TOOL, *cap.PLACEMENT_CODES})
#: 증명이 모자라 아직 못 보내는 판정 — 저장소 스위치가 꺼졌으면 「기다리면 된다」가 아니라
#: 「이 저장소는 안 보낸다」가 더 정직한 이유다(M7 PR7)
_TRIAL_CODES = frozenset({"trial_needed", "trial_unavailable"})
_CHECK_CODES_PENDING = frozenset({cap.CODE_CHECK_RUNNING, cap.CODE_CHECK_NEEDED})
#: 점검 때문에 막힌 판정 — 그 점검이 그 머신에서 돌 수 없으면 `check_local_only` 로 바뀐다(P6 X1)
_CHECK_CODES_GATED = frozenset({*_CHECK_CODES_PENDING, cap.CODE_CHECK_FAILED})
#: 워커가 집은 잡의 상태 — 대기(`queued` · `scheduled` · `uploading`)와 달리 끝까지 돈다
_CLAIMED_JOB_STATES = frozenset({RUNNING, CANCELLING})
#: 자동 점검의 하루 상한 — (워커, 점검)마다(결정 105). 워커는 자기 지문을 스스로 말하므로, 지문을
#: 매번 바꿔 보내는 워커가 점검을 끝없이 돌리게 할 수 없다. 사람의 다시 점검은 세지 않는다
AUTO_CHECKS_PER_DAY = 3
AUTO_CHECK_WINDOW = timedelta(days=1)
#: 원격이 보낸 host_key 가 가질 수 있는 꼴 — 해시(16 hex) 또는 `worker:<이름>`. 그 밖은 버리고
#: `worker:<이름>` 으로(화면 · 로그 · 잡 행에 실리는 값이다)
_HOST_KEY_RE = re.compile(r"[A-Za-z0-9:._-]{1,80}")
#: 원격 머신에서 본 `local_only` 프리셋의 판정 코드(M5t-a 결정 254) — 그 머신은 후보가 아니다
CODE_LOCAL_ONLY = "local_only"
#: `checks` 의 점검이 그 머신에서는 돌 수 없다(점검 프리셋이 `local_only`) — 점검 대기가 아니다
CODE_CHECK_LOCAL_ONLY = "check_local_only"
#: 분배 전용 서버(`lanes = 0`)의 `@local` — 갈 곳 잃은 잡의 이유 메모(M5t-a 결정 243)
CODE_NO_LOCAL_LANES = "no_local_lanes"
#: 원격 머신의 풀이 받지 않는 프리셋 — 머신 목록(`/api/machines`)에만 쓴다. 0.13 워커는 제 풀의
#: spec 만 받아 그 프리셋을 보고하지 않는다. 「보고 없음」은 기다리면 올 것처럼 읽힌다(2026-11-29)
CODE_OTHER_POOL = "other_pool"
#: 저장소 스위치가 꺼져 그 워커로 자동 프리셋의 `git_ref` 잡을 보내지 않는다(M7 PR7). 판정이 아니라
#: 잡마다의 메모(`placement_detail`)에만 쓴다 — 판정은 잡의 소스 모드를 모른다(F87)
CODE_REPO_NOT_SHARED = "repo_not_shared"


class MachineDown(Exception):
    """그 머신이 down 이다 — 거기에 점검을 걸어도 기다리기만 한다(결정 106)."""


class NoLocalLanes(MachineDown):
    """분배 전용 서버(`lanes = 0`)의 `@local` — 꺼진 것이 아니라 잡을 돌리지 않는 머신이다(결정
    243). 워커를 띄워도 살아나지 않으므로 「start rcm worker」 조언과 갈라 409 로 거절한다."""


#: 분배 전용 서버에서 `@local` 을 고른 요청의 409 문장 머리 — 제출 · 다시 점검이 같이 쓴다
NO_LOCAL_LANES_MESSAGE = "this server has no local lanes (lanes = 0) — @local runs no jobs"


class AmbiguousMachine(ValueError):
    """표시 이름이 여러 머신에 맞는다 — 워커 id 로 골라야 한다(결정 108)."""


class NotACandidate(Exception):
    """그 머신은 이 프리셋의 후보가 아니다(`local_only`, M5t-a 결정 254) — 409 로 거절한다."""


class CapabilityError(Exception):
    """보고 거절 — 상태 코드와 문장(경로·토큰 없이)."""

    def __init__(self, status: int, message: str, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


@dataclass(frozen=True)
class _MachineView:
    """화면 · 판정이 보는 워커 하나."""

    id: str
    display_name: str
    kind: str  # "local" | "remote"
    pool: str
    alive: bool
    report: CapabilityReport | None
    row: MachineRow | None
    lanes: int | None = None  # 로컬은 `[server] lanes`, 원격은 등록한 레인 수(`rcm machines` 의 칸)


#: 워커가 등록 · 능력 보고 본문의 `host` 로 보내는 호스트 사실 — 이 키만 받는다(M5t-a §4.5). 서버는
#: 메모리에만 두고 DB 에 넣지 않는다. 토큰 있는 `/api/machines` 응답에만 싣는다(TD31 · TD44)
HOST_FACT_KEYS = (
    "os",
    "os_release",
    "os_like",
    "arch",
    "rosetta",
    "container",
    "root",
    "package_manager",
    "python",
)
HOST_FACT_MAX = 64
#: 참 · 거짓 · null 만 받는 칸 — 나머지는 문자열 · null 이다. 문자열 "false" 를 참으로 읽지 않게
HOST_FACT_BOOLS = frozenset({"rosetta", "container", "root"})
#: 등록 본문 최상위의 구현 표식 `worker_impl` 이 가질 수 있는 값(M5u 결정 374 · Q9 (a)). Rust
#: 워커만 `"rust"` 를 보낸다. 이 둘 밖의 값(다른 문자열 · 숫자 · 긴 글)은 없음이다. 호스트 사실의
#: 아홉 키와 따로 둔다 — `HOST_KEYS == HOST_FACT_KEYS` 잠금과 토큰 없는 머신 문서는 그대로다
WORKER_IMPLS = ("rust", "python")


def clean_host_facts(raw: Any) -> dict[str, Any] | None:
    """워커가 보낸 `host` → 허용 키만. `rosetta` · `container` · `root` 는 참 · 거짓만, 나머지는
    문자열만 받고 `core/progress.clean_line` 의 규칙으로 제어문자 · bidi 제어를 지워 64자로
    자른다. 모양이 틀린 값은 None(모름)이다. 객체가 아니면 None. 값은 `rcm machines` 의 터미널과
    웹에 그대로 나간다."""
    if not isinstance(raw, dict):
        return None
    out: dict[str, Any] = {}
    for key in HOST_FACT_KEYS:
        value = raw.get(key)
        if key in HOST_FACT_BOOLS:
            out[key] = value if isinstance(value, bool) else None
        elif isinstance(value, str):
            # 제어문자에 더해 줄 · 문단 구분자와 bidi 제어도 지운다 — `rcm machines` 의 터미널과
            # 웹에서 줄을 나누거나 글자 순서를 뒤집는다(검증 사이클 2 의 1라운드 LOW)
            out[key] = clean_line(value)[:HOST_FACT_MAX] or None
        else:
            out[key] = None
    return out


def pool_takes(preset: Preset, pool: str) -> bool:
    """그 풀의 원격 머신이 그 프리셋의 잡을 받을 수 있나 — any-capable 이거나 그 풀이 프리셋의
    `pool` · `pools` 에 있다. 제출이 고를 수 있는 풀도 이 둘뿐이다(`_requested_pool`).
    `/worker/spec` 의 거르기(`spec_presets_for_pool`)와 머신 목록의 `other_pool` 이 같이 쓴다."""
    return preset.placement == PLACEMENT_CAPABLE or preset.pool == pool or pool in preset.pools


def _bare_view(worker: str, pool: str = DEFAULT_POOL) -> _MachineView:
    """이름만 아는 머신 — 후보 함수에 넘길 자리. 후보 함수는 종류(로컬 · 원격)와 id 만 본다."""
    kind = "local" if worker == LOCAL else "remote"
    return _MachineView(worker, worker, kind, pool, True, None, None)


def _probe_from_json(name: str, raw: Any) -> ProbeResult:
    if not isinstance(raw, dict):
        raise CapabilityError(400, f"fingerprint '{name}' must be an object")
    state = raw.get("state")
    if state not in (cap.PROBE_OK, cap.PROBE_ERROR, cap.PROBE_MISSING, cap.PROBE_TIMEOUT):
        raise CapabilityError(
            400, f"fingerprint '{name}': state must be ok, error, missing or timeout"
        )
    value = raw.get("value")
    if value is not None and not isinstance(value, str):
        raise CapabilityError(400, f"fingerprint '{name}': value must be a string or null")
    if value is not None and len(value) > PROBE_VALUE_MAX:
        raise CapabilityError(
            400, f"fingerprint '{name}': value longer than {PROBE_VALUE_MAX} characters"
        )
    # 워커가 정규화했어도 서버가 다시 씻는다 — 값은 서버 로그 줄(「environment changed」),
    # `rcm machines` 의 터미널, 웹에 그대로 나간다. 줄바꿈이면 로그 줄 위조, ESC 면 터미널 조작이다.
    # 앞뒤 빈칸도 뺀다. 글자를 빼기 전에 다듬어 보낸 워커의 값과 서버의 값이 같아진다
    return ProbeResult(state, cap.strip_control(value).strip() if value is not None else None)


def probes_json(probes: Mapping[str, ProbeResult]) -> str:
    return json.dumps(
        {n: {"state": p.state, "value": p.value, "stale": p.stale} for n, p in probes.items()},
        sort_keys=True,
        ensure_ascii=False,
    )


def probes_from_json(text: str | None) -> dict[str, ProbeResult] | None:
    if not text:
        return None
    try:
        raw = json.loads(text)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    out: dict[str, ProbeResult] = {}
    for name, item in raw.items():
        if isinstance(item, dict):
            out[name] = ProbeResult(
                str(item.get("state")), item.get("value"), bool(item.get("stale", False))
            )
    return out


def _str_tuple(where: str, raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise CapabilityError(400, f"{where} must be a list of strings")
    return tuple(cap.strip_control(x)[:200] for x in raw[:64])


def _missing_paths(where: str, raw: Any, asked: frozenset[str] | None) -> tuple[str, ...] | None:
    """프리셋 항목의 `missing_paths`(M7 결정 521). 키가 없으면 None(옛 워커 — 모름). 있으면 문자열
    목록이어야 하고, 명세가 물은 경로(`asked`)가 아닌 이름은 버린다. 이름을 자르지 않고 글자 그대로
    견준다 — 길다고 잘려 「없는데 안 없다」가 되지 않게."""
    if raw is None:
        return None
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise CapabilityError(400, f"{where} must be a list of strings")
    kept = [x for x in raw if asked is None or x in asked]
    return tuple(dict.fromkeys(kept))


def report_from_json(
    worker: str,
    body: Any,
    *,
    generation: str,
    preset_names: set[str],
    probe_names: set[str],
    previous: Mapping[str, ProbeResult] | None,
    now: datetime,
    script_paths: Mapping[str, frozenset[str]] | None = None,
) -> CapabilityReport:
    """`POST /worker/capabilities` 본문 → 보고. 지문은 서버가 앞 값으로 굳힌다(timeout 은 잇는다)

    `script_paths` 는 프리셋마다 명세가 실은 절대 경로(M7)다. 주면 워커가 `missing_paths` 에
    보낸 이름 중 그 밖의 것을 버린다. 안 주면(시험) 거르지 않는다."""
    if not isinstance(body, dict):
        raise CapabilityError(400, "body must be a JSON object")
    gen = body.get("generation")
    if gen != generation:
        raise CapabilityError(
            409,
            f"report generation {gen!r} is not the current {generation!r} — fetch /worker/spec",
            code="generation_mismatch",
        )
    host_key = body.get("host_key")
    if not isinstance(host_key, str) or not _HOST_KEY_RE.fullmatch(host_key):
        host_key = cap.host_key_from(None, worker)
    accept_any = body.get("accept_any", True)
    if not isinstance(accept_any, bool):
        raise CapabilityError(400, "accept_any must be true or false")
    raw_fp = body.get("fingerprint", {})
    if not isinstance(raw_fp, dict):
        raise CapabilityError(400, "fingerprint must be an object")
    unknown_probes = sorted(set(raw_fp) - probe_names)
    if unknown_probes:
        raise CapabilityError(400, f"unknown probe(s): {', '.join(unknown_probes)}")
    current = {name: _probe_from_json(name, raw_fp[name]) for name in sorted(raw_fp)}
    raw_presets = body.get("presets", {})
    if not isinstance(raw_presets, dict):
        raise CapabilityError(400, "presets must be an object")
    unknown_presets = sorted(set(raw_presets) - preset_names)
    if unknown_presets:
        raise CapabilityError(400, f"unknown preset(s): {', '.join(unknown_presets)}")
    facts: dict[str, PresetFacts] = {}
    for name, item in raw_presets.items():
        if not isinstance(item, dict):
            raise CapabilityError(400, f"presets '{name}' must be an object")
        facts[name] = PresetFacts(
            missing_tools=_str_tuple(f"presets '{name}' missing_tools", item.get("missing_tools")),
            workspace_tools=_str_tuple(
                f"presets '{name}' workspace_tools", item.get("workspace_tools")
            ),
            missing_passthrough=_str_tuple(
                f"presets '{name}' missing_passthrough", item.get("missing_passthrough")
            ),
            missing_paths=_missing_paths(
                f"presets '{name}' missing_paths",
                item.get("missing_paths"),
                None if script_paths is None else script_paths.get(name, frozenset()),
            ),
            asked_paths=(
                None if script_paths is None else tuple(sorted(script_paths.get(name, frozenset())))
            ),
        )
    # M7: 워커의 `[[repos]]` 이름들. 키가 없으면 옛 워커라 None(모름)이다 — 빈 목록(저장소
    # 없음)과 다르다
    raw_repos = body.get("repos")
    repos: tuple[str, ...] | None = None
    if raw_repos is not None:
        # 자르지 않는다 — 65번째 저장소가 거짓 `repo_not_on_machine` 이 되지 않게(이름은 짧다)
        if not isinstance(raw_repos, list) or not all(isinstance(x, str) for x in raw_repos):
            raise CapabilityError(400, "repos must be a list of strings")
        repos = tuple(cap.strip_control(x)[:200] for x in raw_repos[:MAX_REPOS])
    return CapabilityReport(
        worker=worker,
        generation=generation,
        host_key=host_key,
        accept_any=accept_any,
        fingerprint=cap.settle_fingerprint(current, previous),
        presets=facts,
        measured_at=now,
        repos=repos,
    )


def verdict_json(v: Verdict) -> dict[str, Any]:
    return {"state": v.state, "code": v.code, "detail": dict(v.detail)}


class CapabilitiesMixin:
    """`App` 에 섞는다. `config` · `store` · `now_fn` · `log` · `stop` · 원격 워커 메서드를 쓴다."""

    # App 이 가진 것(타입 검사용 선언)
    config: Any
    store: Any
    now_fn: Any
    stop: threading.Event
    wake: threading.Event

    def _capabilities_init(self) -> None:
        self._cap_lock = threading.Lock()
        self._epoch = int(self.now_fn().timestamp())
        self._reloads = 0
        self._reports: dict[str, CapabilityReport] = {}
        self._local_host_key: str | None = None
        # 워커 → 마지막으로 보고한 호스트. `machines` 표의 사본이라 재시작 뒤에도 안다(처음 한 번
        # 읽는다 — 상태 요청마다 워커 수만큼 질의하지 않게)
        self._known_hosts: dict[str, str] | None = None
        self._check_errors: dict[tuple[str, str], str] = {}
        # 프리셋마다 명세에 싣는 절대 경로(M7). 있음은 재는 루프(`measure_capabilities`)에서만 보고
        # 값을 둔다 — 상태 · claim · 명세가 파일 시스템을 만지면 멈춘 네트워크 폴더가 그 요청들을
        # 막는다. 열쇠는 (이름, argv)라 설정을 다시 읽어 명령이 바뀌면 저절로 다시 잰다
        self._path_cache: dict[tuple[str, tuple[str, ...]], tuple[str, ...]] = {}
        # 코디네이터와 맞는지 가르는 두 입력(기준값 · 적용되는 프로브)을 못 구한 마지막 까닭 — 같은
        # 까닭을 요청마다 적지 않는다. 입력 이름 → (짧은 까닭, 자세한 까닭)
        self._match_errors: dict[str, tuple[str, str]] = {}
        # 워커 → 등록 · 능력 보고가 보낸 호스트 사실(M5t-a §4.5). 메모리에만 — 재시작하면 다음
        # 보고가 다시 채운다(TD42)
        self._host_facts: dict[str, dict[str, Any]] = {}
        # 워커 → 마지막 등록이 보낸 구현 표식(M5u 결정 374). 메모리에만 — 등록마다 바꾼다
        self._worker_impls: dict[str, str] = {}
        self._cap_thread: threading.Thread | None = None
        # 로컬 측정은 한 번에 하나 — 기동 · reload(뒤에서) · 주기가 겹쳐도 앞 지문을 같이 읽지 않게
        self._measure_lock = threading.Lock()

    # ── 세대 ────────────────────────────────────────────────────────────────

    @property
    def generation(self) -> str:
        return f"{self._epoch}:{self._reloads}"

    def bump_generation(self) -> None:
        """reload 가 프리셋 · 프로브를 바꿨다 — 옛 보고는 이제 `report_stale` 이다."""
        with self._cap_lock:
            self._reloads += 1

    def spec_presets_for_pool(self, pool: str) -> list[Preset]:
        """그 풀의 워커가 `/worker/spec` 에서 받는 프리셋(M5t-c §4.5 · 결정 294). 거르기 규칙은 이
        함수 하나다 — `/worker/spec`, 짝짓기 창을 열 때와 교환 응답의 `presets_count` 가 같이 쓴다.

        `placement = "any-capable"` 이거나 그 풀이 프리셋의 `pool` · `pools` 에 있을 때, 그리고 후보
        함수가 원격 머신을 빼지 않을 때(`local_only`, 결정 254)만 싣는다. 풀 없이 전체를 주는 길은
        없다(N2)."""
        remote = _bare_view("")
        return [
            p for p in self.config.presets if pool_takes(p, pool) and self.machines_for(p, [remote])
        ]

    def spec_pool_for(self, token: Any, query_pool: str | None) -> str:
        """그 worker 토큰이 읽는 `/worker/spec` 의 풀(M5t-c §4.5 · 결정 284 · 294).

        `tokens.pool`(짝짓기로 묶인 풀) → (NULL 이면) 그 이름의 `workers` 행 풀 → (등록 전이면) 질의
        `?pool=`(없으면 `default`). 묶인 토큰은 질의를 보지 않는다. 묶이지 않은 토큰이 질의로 다른
        풀을 읽는 것은 그 풀로 등록하는 것과 같은 권한이다(N2)."""
        if token.pool is not None:
            return str(token.pool)
        row = self.store.get_worker(token.name)  # type: ignore[attr-defined]
        if row is not None:
            return str(row.pool)
        if query_pool is None:
            return DEFAULT_POOL
        if not _NAME_RE.match(query_pool):
            raise CapabilityError(400, "pool must be a name (letters, digits, . _ -)")
        return query_pool

    def worker_spec(self, pool: str) -> dict[str, Any]:
        """`GET /worker/spec` — 프로브와 그 풀의 프리셋 요구 사항. claim payload 와 같은 범위만
        싣는다.

        M5t-a(§4.5 「대상 프리셋」 · TD15 · TD51)가 프리셋마다 `pool` · `pools` · `placement` ·
        `checks` 와 `source_modes` · `repo`(git_ref 프리셋의 git 요구와 `repo_missing`, 위임 결정
        6)를, 최상위에 `tools`(`[[tools]]`)를 더했다. 더하기만 하므로 옛 워커는 무시한다. doctor 는
        `placement` 가 없는 명세를 옛 서버로 본다(TD5) — 키는 모든 항목에 싣는다.

        `unreachable_checks` 는 그 프리셋의 `checks` 가운데 원격 워커에서 돌 수 없는 점검과 이유
        코드다(TO18, 위임 결정 2). 서버의 후보 함수(`check_reachable`)가 채운다. 목록에 무엇이
        빠졌는지로 짐작하게 두지 않는다.

        M5t-c(§4.5 · 결정 294): 프리셋은 `spec_presets_for_pool(pool)` 로 거른다. 어느 풀인지는
        부르는 쪽(`worker_spec_for`)이 토큰에서 정한다. 원격 후보에서 빠지는 프리셋(`local_only`)은
        env 와 함께 싣지 않는다(결정 254)."""
        remote = _bare_view("")
        # 기준값을 못 읽으면 그 칸만 null(모름)이다 — 서브는 null 을 「견주지 못함」으로 읽는다
        references = self._guarded("references", self.local_references) or {}
        return {
            # 워커 프로토콜 판(M5t-b 결정 270) — 새 워커가 등록 **전에** 본다. 없으면 옛 서버다
            "worker_protocol": 2,
            "generation": self.generation,
            "probe_interval_seconds": self.config.server.probe_interval_seconds,
            "probes": [
                {
                    "name": p.name,
                    "argv": list(p.argv),
                    "timeout_seconds": p.timeout_seconds,
                    # M8(결정 564): 코디네이터 자신(`@local`)이 잰 값. 레인 0 이거나 아직 못 잰
                    # 프로브는 null 이다. 원격 워커의 값은 기준이 아니다(IN16)
                    "reference": references.get(p.name),
                }
                for p in self.config.probes
            ],
            "presets": [
                {
                    "name": p.name,
                    "requires": list(p.requires),
                    "env_passthrough": list(p.env_passthrough),
                    "env": dict(p.env),
                    "pool": p.pool,
                    "pools": list(p.pools),
                    "placement": "any-capable" if p.placement == PLACEMENT_CAPABLE else "pool",
                    "checks": list(p.checks),
                    "source_modes": list(p.source_modes),
                    "repo": p.repo or None,
                    # M7(결정 521): 워커가 있는지 볼 절대 경로 — 명령의 `argv[0]` 과 분배기에 실제로
                    # 있는 절대 경로 인자. 워커의 답은 없는 것의 목록 `missing_paths` 다
                    "paths": list(self.preset_paths(p)),
                    # M7 3라운드: 워커의 `rcm doctor` 가 스스로 아는 것으로 「오지 않음」을 가리게 —
                    # 요구하는 운영체제와, 비밀이 필요한 역할 프리셋인지(원격에는 비밀이 안 간다)
                    "needs_os": list(p.needs.os),
                    "role": self._is_role_preset(p),
                    "unreachable_checks": [
                        {"name": c, "code": CODE_CHECK_LOCAL_ONLY}
                        for c in p.checks
                        if not self.check_reachable(remote, c)
                    ],
                }
                for p in self.spec_presets_for_pool(pool)
            ],
            "tools": [
                {
                    "name": t.name,
                    "docs": t.docs,
                    "install": dict(t.install),
                    # M8(결정 563): 한 명령으로 버전을 맞추는 단계 — 서버는 싣기만 하고 돌리는 것은
                    # 서브의 관리자가 허락한 서브 자신이다. 더하기만 한 키라 옛 워커는 무시한다
                    "install_argv": {
                        k: [list(s) for s in steps] for k, steps in t.install_argv.items()
                    },
                    "install_admin": list(t.install_admin),
                    "version_probe": t.probe_name,
                    "version_capture": t.version_capture,
                    "bin_dirs": {k: list(v) for k, v in t.bin_dirs.items()},
                }
                for t in self.config.tools
            ],
        }

    def preset_paths(self, preset: Preset) -> tuple[str, ...]:
        """그 프리셋의 명령에서 워커가 있는지 볼 절대 경로(`core.capability.script_paths`).
        값은 `refresh_preset_paths` 가 둔 것이고, 아직 없는 프리셋만 지금 한 번 잰다."""
        key = (preset.name, tuple(preset.argv))
        got = self._path_cache.get(key)
        if got is None:
            got = cap.script_paths(preset.argv, os.path.exists)
            self._path_cache[key] = got
        return got

    def refresh_preset_paths(self) -> None:
        """모든 프리셋의 경로 목록을 분배기의 파일 시스템으로 다시 잰다(재는 루프가 부른다).

        프리셋 목록은 **한 번만** 읽는다. 두 번 읽으면 그 사이에 reload 가 설정을 갈아 끼워 두
        읽기가
        다른 목록이 되고, 아래의 `fresh[key]` 가 KeyError 로 선다."""
        presets = self.config.presets
        fresh = {(p.name, tuple(p.argv)): cap.script_paths(p.argv, os.path.exists) for p in presets}
        old = self._path_cache
        self._path_cache = fresh
        # 경로가 **늘었으면**(분배기에 스크립트가 생겼다) 세대를 올린다. 워커가 다음 heartbeat 에
        # 다시 재고, 옛 목록의 답은 낡은 것이 된다. 줄기만 한 목록, 그대로인 목록, 처음 보는
        # 프리셋(설정 다시 읽기가 세대를 이미 올린다)은 올리지 않는다 — 올리면 모든 워커의 보고가
        # 낡아 재사용과 기준값이 잠깐 모름이 된다. 판정이 경로를 쓰는 것은 any-capable 프리셋뿐이다
        # (풀 프리셋은 경로 줄을 점검 뒤 정보로만 본다)
        for p in presets:
            key = (p.name, tuple(p.argv))
            if (
                p.placement == PLACEMENT_CAPABLE
                and key in old
                and not set(fresh[key]) <= set(old[key])
            ):
                self.bump_generation()
                break

    def local_references(self) -> dict[str, str]:
        """코디네이터가 `@local` 로 잰 프로브 값(상태 ok 만) — 서브가 견주는 기준이다. 로컬 레인이
        없으면(분배 전용 서버) 서버가 재지 않으므로 비어 있다. 옛 보고가 남아 있어도 같다. 세대가
        지난 보고도 비운다 — 설정을 바꾼 직후 옛 프로브로 잰 값은 새 설정의 기준이 아니다(화면은
        다시 잴 때까지 잠깐 「비교하지 못함」이다)."""
        if not self._has_local_lanes():
            return {}
        report = self.report_of(LOCAL)
        if report is None:
            return {}
        # 새 설정을 꽂고 세대를 올리기 전의 틈에는 보고의 세대가 아직 같다 — 프로브는 이미 새 설정의
        # 것이라 옛 값을 기준으로 내줄 수 없다(`_fingerprint_of` 와 같은 규칙)
        if self._config_settling:  # mutcheck: local-ref-ignores-settling
            return {}
        if report.generation != self.generation:  # mutcheck: local-ref-ignores-generation
            return {}
        return {
            name: p.value
            for name, p in report.fingerprint.probes.items()
            # 이어 쓴 값(`stale`: 이번 측정이 시한을 넘겨 앞 값을 잇는 것)과 빈 글은 잰 값이 아니다
            if p.state == cap.PROBE_OK and p.value and not p.stale
        }

    def _guarded(self, what: str, compute: Any, label: str = "coordinator match") -> Any:
        """`compute()` 의 값. 실패하면 None 이고 까닭을 한 번 남긴다 — 정보 칸 하나가
        상태 · 머신 목록 · 워커 명세 문서 전체를 막으면 안 된다. 같은 까닭은 다시 적지 않고,
        나았다가 다시 깨지면 적는다(`health()` 의 `capacity` 와 같은 방식)."""
        try:
            value = compute()
        except Exception as e:  # noqa: BLE001 — 값은 모름이다
            from remote_ci_monitor.server import _safe  # 순환 import 를 피한다

            err = (f"{label} {what}: {type(e).__name__}", _safe(str(e)))
            with self._cap_lock:
                fresh = self._match_errors.get(what) != err
                self._match_errors[what] = err
            if fresh:  # mutcheck: match-input-error-swallowed
                self.record_error(err[0], detail=err[1])  # type: ignore[attr-defined]
            return None
        if what in self._match_errors:  # 성공하는 읽기는 잠그지 않는다
            with self._cap_lock:
                self._match_errors.pop(what, None)
        return value

    def _applying_probes(
        self, pool: str, view: _MachineView | None = None, now: datetime | None = None
    ) -> frozenset[str]:
        """그 풀의 컴퓨터에 **적용되는** 프로브(`core.capability.applying_probes`).

        이 컴퓨터에 올 수 없는 프리셋의 도구는 세지 않는다. 그 도구를 설치해도 그 프리셋은 오지
        않기 때문이다: 비밀이 필요한 역할 프리셋(`any-capable` 이고 원격에는 비밀 폴더가 안 간다)과
        `needs.os` 가 이 컴퓨터의 운영체제와 다른 프리셋. 컴퓨터를 주지 않았거나 운영체제를 모르면
        오늘처럼 센다(모르는 것은 막지 않는다)."""
        os_name: str | None = None
        if view is not None and now is not None:
            facts = self._sample_facts(view, now)
            os_name = facts.os if facts is not None else None
        presets = [
            p
            for p in self.spec_presets_for_pool(pool)
            if not (view is not None and self._never_comes(p, os_name))
        ]
        return cap.applying_probes(
            [p.requires for p in presets], {t.name: t.probe_name for t in self.config.tools}
        )

    def _never_comes(self, preset: Preset, os_name: str | None) -> bool:
        """원격 컴퓨터에 영영 오지 않는 프리셋인가 — 비밀이 필요한 역할 프리셋 · `needs.os` 가
        다르다."""
        if preset.placement == PLACEMENT_CAPABLE and self._is_role_preset(preset):
            return True
        needs = preset.needs.os
        return bool(needs) and os_name is not None and os_name not in needs

    # ── 보고 ────────────────────────────────────────────────────────────────

    def local_host_key(self) -> str:
        if self._local_host_key is None:
            from remote_ci_monitor.hostsample import hardware_id

            self._local_host_key = cap.host_key_from(hardware_id(), LOCAL)
        return self._local_host_key

    def measure_capabilities_later(self) -> None:
        """reload 뒤의 다시 재기 — **뒤에서** 한다. reload 는 요청 스레드(SIGHUP 이면 짧은
        스레드)에서 돌고, 프로브는 60초까지 걸린다. 그동안 로컬의 보고는 옛 세대라 `report_stale`
        이다 — any-capable 을 안 받을 뿐이다(fail-closed, 결정 91). 이 스레드가 연 DB 연결은
        끝나면 닫는다 — 스레드가 죽어도 연결은 스스로 닫히지 않는다(`Store.close`)."""

        def run() -> None:
            try:
                self.measure_capabilities()
            except Exception as e:  # noqa: BLE001 — 스레드가 조용히 죽으면 로컬이 낡은 채로 남는다
                from remote_ci_monitor.server import _safe

                self.record_error(f"capabilities: {type(e).__name__}: {_safe(str(e))}")
            finally:
                self.store.close()  # mutcheck: measure-thread-keeps-connection

        threading.Thread(target=run, name="rcm-measure", daemon=True).start()

    def measure_capabilities(self, environ: Mapping[str, str] | None = None) -> None:
        """로컬 워커(`@local`)를 **이 프로세스의 환경**으로 잰다 — 기동 · reload · 주기(§4.2).

        로컬 레인이 없으면(`lanes = 0`) 재지 않는다 — 아무 잡도 돌리지 않는 머신의 도구를 잴
        까닭이 없고, 잰 보고가 있으면 `@local` 이 「받을 수 있다」로 보인다(M5t-a §3 C6)."""
        self.refresh_preset_paths()
        if not self._has_local_lanes():
            return
        with self._measure_lock:
            self._measure_capabilities(environ)

    def _measure_capabilities(self, environ: Mapping[str, str] | None) -> None:
        from remote_ci_monitor.hostsample import run_probes
        from remote_ci_monitor.runner import measure_tools

        env = dict(os.environ if environ is None else environ)
        # 설정과 세대는 재기 시작할 때 한 쌍으로 잡는다 — 도는 사이 reload 가 지나가면 이 보고는 옛
        # 세대로 남아 낡은 것이 된다. 끝에서 세대를 읽으면 옛 프로브의 값이 새 세대로 둔갑한다(M11)
        # 세대를 먼저 읽는다 — 두 읽기 사이에 reload 가 통째로 지나가도 (옛 세대, 새 설정)이지
        # (옛 설정, 새 세대)가 아니다. 앞의 것은 낡은 것이 될 뿐이다
        generation = self.generation
        config = self.config
        current = run_probes(config.probes, env)
        facts: dict[str, PresetFacts] = {}
        from remote_ci_monitor.core import jobenv

        for p in config.presets:
            job_env = jobenv.job_env(p.env_passthrough, p.env, env)
            missing, workspace = measure_tools(tuple(p.requires), job_env)
            facts[p.name] = PresetFacts(
                missing_tools=tuple(missing),
                workspace_tools=tuple(workspace),
                missing_passthrough=jobenv.missing_passthrough(
                    p.env_passthrough, env, preset_env=p.env
                ),
                # M7: 이 컴퓨터(분배기)에서도 같은 질문을 한다. 명령의 스크립트가 여기 없으면
                # 로컬 레인도 `script_missing` 이다
                missing_paths=tuple(
                    path for path in self.preset_paths(p) if not os.path.exists(path)
                ),
                asked_paths=self.preset_paths(p),
            )
        repos = tuple(r.name for r in config.repos)
        self._accept_report(
            LOCAL,
            lambda previous: CapabilityReport(
                worker=LOCAL,
                generation=generation,
                host_key=self.local_host_key(),
                accept_any=bool(config.server.local_accept_any),
                fingerprint=cap.settle_fingerprint(current, previous),
                presets=facts,
                measured_at=self.now_fn(),
                repos=repos,
            ),
            display_name=self.local_display_name(),
        )

    def remember_host(self, worker: str, raw: Any, *, replace: bool = False) -> None:
        """워커가 보낸 호스트 사실을 메모리에 둔다. `replace` 면(등록 = 새 프로세스) 안 보낸 것도
        「모름」으로 바꾼다 — 옛 워커의 등록이 앞 프로세스의 사실을 물려받지 않게."""
        facts = clean_host_facts(raw)
        with self._cap_lock:
            if facts is not None:
                self._host_facts[worker] = facts
            elif replace:
                self._host_facts.pop(worker, None)

    def remember_worker_impl(self, worker: str, raw: Any) -> None:
        """등록이 보낸 구현 표식을 둔다(M5u 결정 374). 등록 = 새 값이다 — 안 보냈거나 틀린 값이면
        지운다. 앞 프로세스의 값을 물려받지 않고, 키를 안 보내는 Python 워커를 python 으로
        지어내지 않는다. `_register_session` 만 부른다 — `_check_pairing` 이 거절한 등록은 여기
        오지 않는다."""
        with self._cap_lock:
            if isinstance(raw, str) and raw in WORKER_IMPLS:
                self._worker_impls[worker] = raw
            else:
                self._worker_impls.pop(worker, None)

    def worker_impl_of(self, worker: str) -> str | None:
        with self._cap_lock:
            return self._worker_impls.get(worker)

    def host_facts_of(self, worker: str) -> dict[str, Any] | None:
        with self._cap_lock:
            facts = self._host_facts.get(worker)
        return dict(facts) if facts is not None else None

    def receive_capabilities(self, worker: str, host_name: str | None, body: Any) -> None:
        """`POST /worker/capabilities` — 거절은 `CapabilityError`."""
        preset_names = {p.name for p in self.config.presets}
        probe_names = {p.name for p in self.config.probes}
        asked = {p.name: frozenset(self.preset_paths(p)) for p in self.config.presets}
        self._accept_report(
            worker,
            lambda previous: report_from_json(
                worker,
                body,
                generation=self.generation,
                preset_names=preset_names,
                probe_names=probe_names,
                previous=previous,
                now=self.now_fn(),
                script_paths=asked,
            ),
            display_name=host_name or worker,
        )
        if isinstance(body, dict) and "host" in body:
            self.remember_host(worker, body["host"])

    def _accept_report(self, worker: str, build: Any, *, display_name: str) -> None:
        row = self.store.get_machine(worker)
        previous = probes_from_json(row.fingerprint_json) if row else None
        report: CapabilityReport = build(previous)
        fp = report.fingerprint
        fp_json = probes_json(fp.probes)
        saved = self.store.upsert_machine(
            worker,
            host_key=report.host_key,
            display_name=display_name,
            accept_any=report.accept_any,
            fingerprint_hash=fp.hash,
            fingerprint_json=fp_json,
            measured_at=report.measured_at,
            generation=report.generation,
            report_json=None,
        )
        if fp.hash is not None:
            self.store.record_fingerprint(fp.hash, fp_json, report.measured_at)
        with self._cap_lock:
            self._reports[worker] = report
            if self._known_hosts is not None:
                self._known_hosts[worker] = report.host_key
        if saved.changed:
            diff = cap.changed_probes(probes_from_json(saved.previous_json), fp.probes)
            what = " · ".join(f"{n} {old or '—'} → {new or '—'}" for n, (old, new) in diff.items())
            self.log(f"machine {worker}: environment changed — {what or 'fingerprint'}")
        self._mark_dirty()  # type: ignore[attr-defined]
        self.wake.set()

    def report_of(self, worker: str) -> CapabilityReport | None:
        with self._cap_lock:
            return self._reports.get(worker)

    def forget_report(self, worker: str) -> None:
        with self._cap_lock:
            self._reports.pop(worker, None)

    # ── 판정 ────────────────────────────────────────────────────────────────

    def check_preset_names(self) -> list[str]:
        seen: list[str] = []
        for p in self.config.presets:
            for c in p.checks:
                if c not in seen:
                    seen.append(c)
        return seen

    def _max_age(self) -> float:
        return 3.0 * float(self.config.server.probe_interval_seconds)

    def _records(self, worker: str, report: CapabilityReport | None) -> list[Any]:
        """판정에 드는 점검 기록 — **현재 지문의 것만**(`check_state` 가 보는 것이 그것뿐이다).
        지문을 모르면 읽을 것이 없다(판정은 `fingerprint_unknown` · 점검 칸은 `needed`)."""
        checks = self.check_preset_names()
        fp = report.fingerprint.hash if report is not None else None
        if not checks or fp is None:
            return []
        return self.store.check_records(worker, checks, fingerprint_hash=fp)

    def verdicts_for(
        self,
        worker: str,
        now: datetime,
        placement: str | None = None,
        only: frozenset[str] | None = None,
        pool: str = DEFAULT_POOL,
    ) -> dict[str, Verdict]:
        """프리셋마다의 판정. `placement` 를 주면 프리셋의 배치가 아니라 그 배치의 차례로 본다.
        `only` 를 주면 그 이름의 프리셋만 판정한다. `pool` 은 그 워커의 풀이다 — 시운전의 줄이
        제 풀의 워커를 가린다(M7 PR3 · 결정 527)."""
        report = self.report_of(worker)
        records = self._records(worker, report)
        view = _bare_view(worker, pool)
        return {
            p.name: self._verdict(p, view, report, records, now, placement)
            for p in self.config.presets
            if only is None or p.name in only
        }

    def _verdict(
        self,
        preset: Preset,
        view: _MachineView,
        report: CapabilityReport | None,
        records: list[Any],
        now: datetime,
        placement: str | None = None,
    ) -> Verdict:
        """(프리셋, 머신) 판정 — 앞의 모든 줄(`_judged`) 뒤에 마지막 줄 하나를 얹는다. 시운전이다(M7
        PR3 · `trials.py`): 제 풀 밖의 다른 컴퓨터가 `any-capable` 프리셋을 받으려면 같은 결과가
        증명돼 있어야 한다. 새 줄이 실패해도 문서 전체를 막지 않는다 — 그 프리셋만 모름이다."""
        v = self._judged(preset, view, report, records, now, placement)
        out = self._guarded(
            f"{view.id}/{preset.name}",
            label="trial verdict",
            compute=lambda: self._trial_line(  # type: ignore[attr-defined]
                preset, view, report, now, v, placement
            ),
        )
        if out is None:  # 새 줄이 실패했다 — 그 프리셋만 모름이고 문서는 나간다
            return Verdict(cap.UNKNOWN, cap.CODE_REPORT_MISSING, {})
        return out

    def _judged(
        self,
        preset: Preset,
        view: _MachineView,
        report: CapabilityReport | None,
        records: list[Any],
        now: datetime,
        placement: str | None = None,
    ) -> Verdict:
        """(프리셋, 머신) 판정 — `cap.verdict` 에 후보 함수의 답을 얹는다(결정 254).

        `placement` 는 그 잡이 놓인 배치다. 풀로 놓인 잡(`rcm run --pool`)은 프리셋이 any-capable
        이어도 풀의 차례로 판정한다: `checks` 가 새 코드보다 먼저다(결정 520). 안 주면 프리셋의 것.

        원격 머신이 그 프리셋의 후보가 아니면 `local_only` 다. 보고가 「다 있다」고 해도 그 머신은
        받지 않는다. 판정이 점검 때문에 막혔는데(`check_needed` · `check_running` ·
        `check_failed`) 그 점검이 그 머신에서는 다시 돌 수 없으면(점검 프리셋이 `local_only`)
        `check_local_only` 다. 그 점검의 기록을 따르는 것은 둘뿐이다: 통과(지문이 같은 동안
        유효)와 그 머신이 이미 집어 돌리는 잡(끝까지 돌고 결과를 센다). 대기 중인 점검 잡은
        아무도 못 집어 「점검 중」이 영영 안 끝나고, 실패는 다시 점검하라는 말이 409 로 끝난다(P6
        X1). 영영 안 오는 점검을 「점검 중」으로 부르면 잡이 조용히 기다린다."""
        if view.kind != "local" and not self.machines_for(preset, [view]):
            return Verdict(cap.INELIGIBLE, CODE_LOCAL_ONLY)
        judged = preset
        if placement is not None and placement != preset.placement:
            judged = replace(preset, placement=placement)
        v = self._guarded(
            f"{view.id}/{preset.name}",
            label="verdict",
            compute=lambda: cap.verdict(
                judged,
                report,
                generation=self.generation,
                now=now,
                max_age_seconds=self._max_age(),
                check_records=records,
                inputs=self._verdict_inputs(judged, view, now),
            ),
        )
        if v is None:
            # 한 워커의 한 프리셋 판정이 실패했다 — 그 프리셋만 모름이고 문서는 나간다. 코드는
            # `_TOOL_CODES` 밖이어야 한다: 점검이 실패한 머신이 판정 실패로 풀 잡을 집으면 안 된다
            return Verdict(cap.UNKNOWN, cap.CODE_REPORT_MISSING)
        if v.code not in _CHECK_CODES_GATED or report is None:
            return v
        fp = report.fingerprint.hash
        for name in preset.checks:
            if self.check_reachable(view, name):
                continue
            state, record = cap.check_state([r for r in records if r.preset == name], fp)
            if _record_holds(state, record):
                continue
            return Verdict(cap.INELIGIBLE, CODE_CHECK_LOCAL_ONLY, {"check": name})
        return v

    def _verdict_inputs(
        self, preset: Preset, view: _MachineView, now: datetime
    ) -> cap.VerdictInputs:
        """판정의 새 줄(M7 §4.1)이 쓰는 바깥 사실을 한 곳에서 모은다 — 배치 · ETA · 제출 · 점검 ·
        claim · 머신 목록이 모두 `_verdict` 를 거치므로 같은 답을 쓴다(F20)."""
        sample = None
        if preset.needs.needs_sample:
            sample = self._sample_facts(view, now)
        return cap.VerdictInputs(
            sample=sample,
            remote=view.kind != "local",
            role_preset=self._is_role_preset(preset),
            paths=self.preset_paths(preset),
        )

    def _sample_facts(self, view: _MachineView, now: datetime) -> cap.SampleFacts | None:
        """그 머신의 마지막 호스트 표본에서 읽은 것. 없거나 낡았으면 None(「모른다」)이다. 낡음의
        기준은 부하 게이트의 것 그대로다(F28, 새 문턱을 짓지 않는다): 로컬은 `3 × [host] interval`,
        원격은 거기에 heartbeat 주기도 함께 본다."""
        remote = view.kind != "local"
        sample = self._machine_sample(view.id if remote else None)  # type: ignore[attr-defined]
        if sample is None:
            return None
        stale = self.admission_config(remote=remote).stale_seconds  # type: ignore[attr-defined]
        if (now - sample.sampled_at).total_seconds() > stale:
            return None
        return cap.sample_facts(sample)

    def _is_role_preset(self, preset: Preset) -> bool:
        """저장소 릴리스 프로파일의 역할에 적힌 프리셋인가(결정 524). 비밀이 필요한 프리셋이고
        원격에는 비밀 폴더가 가지 않는다(F30)."""
        return any(
            repo.release is not None and preset.name in repo.release.presets.values()
            for repo in self.config.repos
        )

    # ── 후보 머신 (M5t-a 결정 254) ─────────────────────────────────────────

    def machines_for(
        self,
        preset: Preset | None,
        views: list[_MachineView],
        *,
        target: str | None = None,
        pool: str | None = None,
        placement: str | None = None,
    ) -> list[_MachineView]:
        """그 프리셋(그 잡)의 후보 머신. 배치 · ETA · 제출 · 점검 · `/worker/spec` · claim ·
        `/api/machines` 가 모두 이 결과를 쓰고 따로 거르지 않는다(docs/m5t-workplan.md §4.3).

        정적인 조건만 본다 — `local_only`, 대상 머신, 풀, `[server] lanes`, `local_accept_any`.
        살아 있음과 도구 판정은 보지 않는다(그것은 지금처럼 갈래 안에서 본다). 로컬 레인이 없으면
        (`lanes = 0`) `@local` 은 어느 프리셋의 후보도 아니다(결정 243). 그 밖에 `local_only` 가
        아닌 프리셋은 받은 머신을 그대로 돌려준다. `target` · `pool` · `placement` 를 안 주면
        프리셋의 기본값이다(잡이 있으면 그 잡의 값을 준다)."""
        if not self._has_local_lanes():
            views = [v for v in views if v.kind != "local"]  # 분배 전용 — 로컬 레인이 없다
        if preset is None or not preset.local_only:
            return list(views)
        if target is not None:
            views = [v for v in views if v.id == target]
        views = [v for v in views if v.kind == "local"]  # 원격 제외 — local_only 의 정의
        if self._local_gap(preset, target=target, pool=pool, placement=placement) is not None:
            return []
        return views

    def _has_local_lanes(self) -> bool:
        """이 서버에 로컬 레인이 있나 — `lanes = 0` 은 분배 전용 코디네이터다(결정 243)."""
        return int(self.config.server.lanes) > 0

    def _local_gap(
        self,
        preset: Preset,
        *,
        target: str | None = None,
        pool: str | None = None,
        placement: str | None = None,
    ) -> str | None:
        """`local_only` 프리셋의 잡을 로컬 레인이 **설정 때문에** 못 받는 이유(사람용 문장).
        받을 수 있으면 None. 판정(도구 · 점검)과 살아 있음은 보지 않는다. 원격 워커를 지정한
        잡은 여기서 보지 않는다 — 원격 제외 한 줄(`machines_for`)이 그 후보를 비운다."""
        head = _local_only_head(preset)
        if not self._has_local_lanes():
            return f"{head} — this server has no local lanes (lanes = 0)"
        if target is not None:
            return None
        placement = preset.placement if placement is None else placement
        if placement == PLACEMENT_CAPABLE:
            if not self.config.server.local_accept_any:
                return f"{head} — they take no any-capable job (local_accept_any = false)"
            return None
        pool = preset.pool if pool is None else pool
        if pool != DEFAULT_POOL:
            return f"{head} — they take only the {DEFAULT_POOL} pool, not pool {pool!r}"
        return None

    def check_reachable(self, view: _MachineView, check: str) -> bool:
        """그 머신에서 점검 프리셋을 돌릴 수 있나 — 점검은 그 머신을 지정한 잡이다. 설정에 없는
        이름은 막지 않는다(지금처럼 걸려다 `preset` 없음으로 끝난다)."""
        preset = self.config.preset(check)
        if preset is None:
            return True
        return bool(self.machines_for(preset, [view], target=view.id))

    def local_only_refusal(
        self, preset: Preset, *, target: str | None, pool: str, placement: str
    ) -> tuple[str, str] | None:
        """`local_only` 제출을 거절할 이유 `(코드, 문장)` — 없으면 None(§4.3, TO16).

        정적인 넷(원격 지정 · `local_accept_any = false` 인데 any-capable · 기본 풀이 아닌 풀 ·
        `lanes = 0`)과 capable 갈래에서 `@local` 의 `tool_missing` 에만 409 다. 점검
        판정 때문에 비거나 `@local` 의 보고가 없거나 낡은 경우는 큐에 든다(`_why_none` 이 이유를
        보인다). `local_only` 가 아니면 언제나 None."""
        if not preset.local_only:
            return None
        now = self.now_fn()
        views = self.machine_views(now)
        found = self.machines_for(preset, views, target=target, pool=pool, placement=placement)
        if not found:
            if target is not None and target != LOCAL:
                why = f"{_local_only_head(preset)} — machine {target} cannot take it"
            else:
                gap = self._local_gap(preset, target=target, pool=pool, placement=placement)
                why = gap or f"{_local_only_head(preset)} — no local lane can take it"
            return REASON_NO_CAPABLE_MACHINE, why
        if placement != PLACEMENT_CAPABLE or target is not None:
            return None
        local = found[0]
        records = self._records(local.id, local.report) if preset.checks else []
        v = self._verdict(preset, local, local.report, records, now)
        if v.code == cap.CODE_TOOL_MISSING:
            tools = ", ".join(str(t) for t in v.detail.get("tools") or [])
            return (
                cap.CODE_TOOL_MISSING,
                f"{_local_only_head(preset)} — they miss the required tool(s): {tools}",
            )
        return None

    def claimant_for(self, worker: str, pool: str, now: datetime, *, gate: bool = True) -> Claimant:
        """claim 직전의 신원과 받을 수 있는 것(§5.2). 보고가 없으면 capable 은 비어 있다."""
        report = self.report_of(worker)
        verdicts = self.verdicts_for(worker, now, pool=pool)
        presets = {p.name: p for p in self.config.presets}
        # 풀로 놓인 잡의 점검 게이트는 풀의 차례로 본다. any-capable 프리셋도 `rcm run --pool` 로 낸
        # 잡은 풀의 잡이고(결정 520), 새 코드가 `checks` 앞에 걸려 게이트를 비켜 가면 안 된다
        capable_gates = frozenset(
            n for n, p in presets.items() if p.checks and p.placement == PLACEMENT_CAPABLE
        )
        pool_verdicts = (
            self.verdicts_for(worker, now, PLACEMENT_POOL, capable_gates, pool)
            if capable_gates
            else {}
        )
        # 지금 설정의 placement 로 거르지 않는다 — 잡은 제출 때의 placement 를 지니고(SQL 이
        # `placement = 'capable'` 로 고른다), reload 로 any-capable 을 뗀 프리셋의 대기 잡도 어딘가
        # 에서는 집혀야 한다. 거르면 그 잡은 어느 갈래에도 안 걸려 영원히 선다(검증 2026-11-16)
        capable = tuple(name for name, v in verdicts.items() if v.state == cap.ELIGIBLE)
        gated = tuple(
            name
            for name, v in ((n, pool_verdicts.get(n, v0)) for n, v0 in verdicts.items())
            if presets[name].checks and v.state != cap.ELIGIBLE and v.code not in _TOOL_CODES
        )
        # 후보 함수가 이 워커를 뺀 프리셋 — 지정 · pool · capable · known 어느 갈래로도 안 집는다.
        # 로컬 레인은 빼지 않는다(로컬 레인의 규칙은 지금 그대로다, TO3)
        view = _bare_view(worker, pool)
        excluded = (
            ()
            if worker == LOCAL
            else tuple(name for name, p in presets.items() if not self.machines_for(p, [view]))
        )
        # M7 PR4: 이 레인이 지금 집어도 되는 `fastest` 잡(양보 계획). 계산이 실패하면 빈 값이고 제한
        # 없이 집는다 — 예외는 `routing_gate` 안에서 잡힌다(결정 538)
        # `gate=False` 는 레인이 묻는 길이 아니다(시운전 점검): 같은 문을 읽기만 하고 양보 시계는
        # 건드리지 않는다
        door = getattr(self, "routing_gate", None)
        choosy, open_ids = door(worker, now, observe=gate) if door is not None else ((), ())
        # M7 PR7 — 제 풀의 전용 워커(`accept_any = false`)가 오늘 받던 자동 프리셋의 잡을 잃지 않게
        # 하는 목록. 풀 잡의 점검 문(`gated`)은 오늘과 같이 지킨다
        home_capable = tuple(
            name
            for name, p in presets.items()
            if p.auto and p.pool == pool and name not in gated and name not in excluded
        )
        return Claimant(
            worker=worker,
            pool=pool,
            choosy=choosy,
            open_ids=open_ids,
            host_key=self.host_of(worker, report),
            fingerprint_hash=report.fingerprint.hash if report else None,
            fingerprint_stale=bool(report and report.fingerprint.stale),
            capable=capable,
            gated=gated,
            accept_any=report.accept_any if report else False,
            known=tuple(presets),
            excluded=excluded,
            home_capable=home_capable,
            unshared=self.unshared_names(worker, pool),
        )

    def unshared_names(
        self, worker: str, pool: str, memo: dict[Any, Any] | None = None
    ) -> tuple[str, ...]:
        """저장소 스위치가 막는 자동 프리셋의 이름들(M7 §4.9) — 그 워커로는 `git_ref` 잡을 보내지
        않는다. 제 풀의 워커와 분배기 컴퓨터의 워커는 빈 목록이다(증명 없이 오늘처럼 받는다). 열쇠가
        없는 저장소는 꺼짐이다. `tree` 잡은 이 목록으로 막지 않는다 — 요청한 사람이 자기 작업 트리를
        보낸 것이다(약속 I). 저장소가 없는 프리셋(`tree` 만 받는다)은 막을 것이 없다.

        호스트를 모르는 워커는 분배기 컴퓨터가 아니라고 본다(막는 쪽)."""
        presets = [p for p in self.config.presets if p.auto and p.repo]
        if not presets:
            return ()
        host = self.host_of(worker)
        if host is not None and host == self.local_host_key():
            return ()
        if memo is not None and ("repo_share",) in memo:
            shares = memo[("repo_share",)]
        else:
            shares = self.store.repo_share_map()
            if memo is not None:
                memo[("repo_share",)] = shares
        return tuple(
            p.name
            for p in presets
            if p.pool != pool and MODE_GIT_REF in p.source_modes and not shares.get(p.repo, False)
        )

    def unshared_for(
        self, view: _MachineView, memo: dict[Any, Any] | None = None
    ) -> tuple[str, ...]:
        """`unshared_names` 의 머신 판 — 큐 계산 · 양보 계획이 같이 쓴다."""
        return self.unshared_names(view.id, view.pool, memo)

    def host_of(self, worker: str, report: CapabilityReport | None = None) -> str | None:
        """그 워커가 사는 호스트 — 보고 → `machines` 표가 기억하는 것 → (로컬이면) 이 컴퓨터.

        재등록 · 서버 재시작 뒤 첫 보고 전에도 어느 컴퓨터인지는 안다. 보고가 지워졌다고 호스트를
        모른다고 하면 `host` 범위 그룹이 그 틈에 막는 쪽으로만 돈다(claim 의 fail-closed). 기억도
        없으면 None — 지어내지 않는다."""
        report = report if report is not None else self.report_of(worker)
        if report is not None:
            return report.host_key
        if worker == LOCAL:
            return self.local_host_key()
        with self._cap_lock:
            known = self._known_hosts
        if known is None:
            known = {r.worker: r.host_key for r in self.store.list_machines() if r.host_key}
            with self._cap_lock:
                if self._known_hosts is None:
                    self._known_hosts = known
                known = self._known_hosts
        return known.get(worker)

    def local_claimant(self, now: datetime) -> Claimant:
        return self.claimant_for(LOCAL, DEFAULT_POOL, now)

    # ── 머신 목록 ───────────────────────────────────────────────────────────

    def local_display_name(self) -> str:
        return socket.gethostname().split(".")[0] or "host"

    def local_machine(self) -> LocalMachine:
        """이 서버 머신 — 로컬 레인 잡의 `ran_on` · `RCM_MACHINE`(M5t-a 결정 248 f).

        이름은 머신 목록과 같은 자리(`gethostname` 의 첫 조각)에서 온다. 비었으면 None 이다 —
        머신 목록의 `"host"` 처럼 지어낸 이름을 잡이 돈 곳으로 적지 않는다."""
        return LocalMachine(
            name=socket.gethostname().split(".")[0] or None, host_key=self.local_host_key()
        )

    def machine_views(self, now: datetime) -> list[_MachineView]:
        rows = {r.worker: r for r in self.store.list_machines()}
        views = [
            _MachineView(
                id=LOCAL,
                display_name=self.local_display_name(),
                kind="local",
                pool=DEFAULT_POOL,
                # 로컬 레인이 없으면 잡을 받을 자리가 없다 — 살아 있지 않다(M5t-a §3 C5)
                alive=self._has_local_lanes(),
                report=self.report_of(LOCAL),
                row=rows.get(LOCAL),
                lanes=self.config.server.lanes,
            )
        ]
        for w in self._workers():
            views.append(
                _MachineView(
                    id=w.name,
                    display_name=w.host_name or w.name,
                    kind="remote",
                    pool=w.pool,
                    alive=self.worker_alive(w, now),
                    report=self.report_of(w.name),
                    row=rows.get(w.name),
                    lanes=w.lanes,
                )
            )
        return views

    @staticmethod
    def host_label(display_name: str, host_key: str | None) -> str:
        if not host_key or host_key.startswith("worker:"):
            return display_name
        return f"{display_name} ({host_key[:4]})"

    def _check_rows(self, view: _MachineView, records: list[Any]) -> list[dict[str, Any]]:
        fp = view.report.fingerprint.hash if view.report else None
        out = []
        for name in self.check_preset_names():
            state, record = cap.check_state([r for r in records if r.preset == name], fp)
            # 그 머신에서는 돌 수 없는 점검(`local_only`) — 스스로도, 다시 걸어도 안 온다(6-A-L5)
            reachable = self.check_reachable(view, name)
            if not reachable and not _record_holds(state, record):
                # 판정과 같은 규칙이다(batch 7 T1). 아무도 못 집는 대기 잡을 「점검 중」으로,
                # 그 머신에서 고칠 수 없는 실패를 「실패」로 보이지 않는다. job_id 는 이력이다
                state = cap.CHECK_NEEDED
            out.append(
                {
                    "preset": name,
                    "state": state,
                    "job_id": record.job_id if record is not None else None,
                    # 지금 보이는 그 점검 잡을 rcm 이 스스로 걸었나(사람이 다시 걸었으면 False)
                    "auto_submitted": bool(
                        record is not None and self.store.check_was_automatic(record.job_id)
                    ),
                    "error_code": self._check_errors.get((view.id, name))
                    if reachable
                    # 로컬 머신이 못 돌리는 것은 `local_only` 때문이 아니라 레인이 없어서다
                    else (None if view.kind == "local" else CODE_LOCAL_ONLY),
                    # 「점검 필요」인데 스스로 안 걸린다 — 사람이 `rcm recheck` 해야 풀린다.
                    # 돌 수 없는 점검은 다시 걸어도 409 라 사람에게 시키지 않는다
                    "recheck_needed": reachable
                    and state == cap.CHECK_NEEDED
                    and not self.check_comes_by_itself(view, name),
                }
            )
        return out

    def machine_json(
        self, view: _MachineView, now: datetime, *, authenticated: bool = False
    ) -> dict[str, Any]:
        """머신 하나. `authenticated`(토큰이 있는 요청)일 때만, 그리고 그 워커가 보낸 적이 있을
        때만 `host` 를 싣는다 — 익명 읽기의 범위를 넓히지 않는다(TD31 · TD44)."""
        report = view.report
        row = view.row
        previous = probes_from_json(row.previous_json) if row else None
        # M8(결정 564): 원격 컴퓨터의 프로브마다 코디네이터와 맞는지 한 낱말. `@local` 자신에게는
        # 키가 없다. 키가 없는 컴퓨터는 더 옛 서버가 준 문서이고 웹은 태그를 그리지 않는다(IN97)
        remote = view.kind != "local"
        # 두 입력 가운데 하나라도 못 구하면 이 문서의 모든 판정이 모름이다 — 문서는 나간다
        inputs: tuple[dict[str, str], frozenset[str]] | None = None
        if remote:
            refs = self._guarded("references", self.local_references)
            applying = self._guarded(
                "applicability", lambda: self._applying_probes(view.pool, view, now)
            )
            if refs is not None and applying is not None:
                inputs = (refs, applying)
        references, applies = inputs if inputs is not None else ({}, frozenset())
        fp: dict[str, Any]
        if report is None:
            fp = {
                "hash": None,
                "measured_at": None,
                "stale": False,
                "changed_at": None,
                "probes": {},
            }
        else:
            f = report.fingerprint
            fp = {
                "hash": f.hash,
                "measured_at": _iso(report.measured_at),
                "stale": f.stale,
                "changed_at": _iso(row.changed_at) if row else None,
                "probes": {
                    name: {
                        "state": p.state,
                        "value": p.value,
                        # 마지막으로 **바뀐** 프로브만 앞 값을 싣는다(§8.1). 안 바뀐 것까지 실으면
                        # 화면이 「바뀜」을 지어낸다
                        "previous": _previous_value(previous, name, p),
                        # 이번 측정이 시한을 넘겨 앞 값을 이어 쓴 것만 표시한다(더하기만 한 키) —
                        # 화면이 「이 컴퓨터가 못 쟀다」와 「메인에 값이 없다」를 가른다
                        **({"stale": True} if p.stale else {}),
                        **(
                            {
                                "coordinator_match": cap.probe_match(
                                    name in applies,
                                    references.get(name),
                                    # 이어 쓴 값은 이번에 못 잰 것이다 — 시한 초과로 센다
                                    cap.PROBE_TIMEOUT if p.stale else p.state,
                                    p.value,
                                )
                                if inputs is not None
                                else cap.MATCH_UNCOMPARED
                            }
                            if remote
                            else {}
                        ),
                    }
                    for name, p in f.probes.items()
                },
            }
        records = self._records(view.id, report)
        verdicts = {
            p.name: self._shown_verdict(p, view, report, records, now) for p in self.config.presets
        }
        host_key = report.host_key if report else (row.host_key if row else None)
        if view.kind == "local":
            accept_any = bool(self.config.server.local_accept_any)
        else:
            accept_any = report.accept_any if report else (row.accept_any if row else True)
        doc: dict[str, Any] = {
            "id": view.id,
            "display_name": view.display_name,
            "kind": view.kind,
            "pool": view.pool,
            "lanes": view.lanes,
            "alive": view.alive,
            "host_label": self.host_label(view.display_name, host_key),
            "host_key": host_key,
            "accept_any": accept_any,
            "fingerprint": fp,
            "presets": {
                name: verdict_json(self._flag_recheck(view, v)) for name, v in verdicts.items()
            },
            "checks": self._check_rows(view, records),
        }
        host = self.host_facts_of(view.id) if authenticated else None
        if host is not None:
            doc["host"] = host
        # 구현 표식도 호스트 사실처럼 토큰 있는 요청에만, 받은 적이 있을 때만 싣는다(결정 374)
        impl = None
        if authenticated and view.kind == "remote":
            impl = self.worker_impl_of(view.id)  # mutcheck: m5u-impl-marker-defaults-python
        if impl is not None:
            doc["worker_impl"] = impl
        return doc

    def _shown_verdict(
        self,
        preset: Preset,
        view: _MachineView,
        report: CapabilityReport | None,
        records: list[Any],
        now: datetime,
    ) -> Verdict:
        """머신 목록에 보이는 판정 — `_verdict` 에 풀 하나를 얹는다. 원격 머신의 풀이 받지 않는
        프리셋의 `report_missing` 은 `other_pool` 이다. 그 머신은 그 프리셋을 spec 에서 받지
        않으므로 보고가 영영 안 온다. 보고가 그 프리셋을 판정했으면(spec 을 거르기 전의 워커)
        판정을 그대로 둔다 — `eligible_count` 와 doctor 의 any-capable 힌트가 그 값을 읽는다.
        배치 · claim 은 이 함수를 안 쓴다(잡의 풀로 이미 거른다). `local_only` 는 `_verdict` 가
        먼저 낸다. 로컬 레인은 모든 프리셋을 재므로 얹지 않는다."""
        v = self._verdict(preset, view, report, records, now)
        if (
            v.code == cap.CODE_REPORT_MISSING
            and view.kind != "local"
            and not pool_takes(preset, view.pool)
        ):
            return Verdict(cap.INELIGIBLE, CODE_OTHER_POOL)
        return v

    def machines_doc(self, *, authenticated: bool = False) -> dict[str, Any]:
        now = self.now_fn()
        return {
            "generation": self.generation,
            "machines": [
                self.machine_json(v, now, authenticated=authenticated)
                for v in self.machine_views(now)
            ],
        }

    def machines_summary(self, now: datetime) -> list[dict[str, Any]]:
        out = []
        for view in self.machine_views(now):
            doc = self.machine_json(view, now)
            problems: list[dict[str, Any]] = []
            for c in doc["checks"]:
                if c["state"] == cap.CHECK_FAILED:
                    problems.append(
                        {"code": "check_failed", "check": c["preset"], "job_id": c["job_id"]}
                    )
            if doc["fingerprint"]["changed_at"] is not None:
                changed = {
                    n: [p["previous"], p["value"]]
                    for n, p in doc["fingerprint"]["probes"].items()
                    if p["previous"] is not None and p["previous"] != p["value"]
                }
                problems.append(
                    {
                        "code": "environment_changed",
                        "at": doc["fingerprint"]["changed_at"],
                        "probes": changed,
                    }
                )
            out.append(
                {
                    "id": doc["id"],
                    "display_name": doc["display_name"],
                    "kind": doc["kind"],
                    "pool": doc["pool"],
                    "host_label": doc["host_label"],
                    "alive": doc["alive"],
                    "accept_any": doc["accept_any"],
                    "fingerprint_hash": doc["fingerprint"]["hash"],
                    "fingerprint_changed_at": doc["fingerprint"]["changed_at"],
                    "eligible_count": sum(
                        1 for v in doc["presets"].values() if v["state"] == cap.ELIGIBLE
                    ),
                    "preset_count": len(doc["presets"]),
                    "problems": problems,
                }
            )
        return out

    # ── 배치 (상태 화면 · 제출 응답) ────────────────────────────────────────

    def check_comes_by_itself(self, view: _MachineView, check: str) -> bool:
        """`check_needed` 인 점검을 스위퍼가 스스로 거나 — 자동 점검이 켜져 있고 이 지문에 아직
        한 번도 스스로 건 적이 없을 때만. down 인 워커도 돌아오면 걸리므로 「스스로」다. 보고가
        없으면 지문을 모른다 — 보고가 오면 정해지므로 역시 「스스로」다.

        아니면(자동 점검이 꺼졌거나, 스스로 건 점검이 유실 · 취소로 판정 없이 끝났다 — 결정 95 로
        다시 안 건다) 사람이 다시 걸기 전까지 영영 안 풀린다. 그것을 「점검 중」(스스로 풀림)으로
        부르면 잡이 조용히 영원히 기다린다(실측 2026-11-16: 점검 도중 워커를 재시작했다).
        """
        if not self.config.server.auto_checks or not self.check_reachable(view, check):
            return False
        fp = view.report.fingerprint.hash if view.report is not None else None
        if fp is None:
            return True
        if self.store.auto_check_done(view.id, check, fp):
            return False
        # 하루 상한에 걸렸으면 스위퍼가 안 건다 — 사람이 다시 걸어야 풀린다(결정 105)
        return not self._auto_check_limited(view.id, check, self.now_fn())

    def _flag_recheck(self, view: _MachineView, v: Verdict) -> Verdict:
        """스스로 안 풀리는 `check_needed` 판정에 `detail.recheck = True` 를 단다(코드는 그대로)."""
        if v.code != cap.CODE_CHECK_NEEDED:
            return v
        check = v.detail.get("check")
        if not isinstance(check, str) or self.check_comes_by_itself(view, check):
            return v
        return Verdict(v.state, v.code, {**dict(v.detail), "recheck": True})

    def _placement_notes(
        self,
        preset: Preset,
        views: list[_MachineView],
        now: datetime,
        memo: dict[Any, Any] | None = None,
        placement: str | None = None,
    ) -> list[tuple[_MachineView, Verdict]]:
        """(머신, 판정) 들. `placement` 는 그 잡이 놓인 배치다(`_verdict`). `memo` 를 주면 한 번의
        계산 안에서 머신마다 점검 기록을 **한 번만**
        읽고 (프리셋, 머신) 판정을 다시 쓴다 — 큐 계산은 대기 잡마다 이걸 부른다(대기 잡 × 머신만큼
        질의하던 것, 엣지 검증)."""
        memo = {} if memo is None else memo
        out = []
        for view in views:
            vkey = ("verdict", preset.name, view.id, placement)
            v = memo.get(vkey)
            if v is None:
                records: list[Any] = []
                if preset.checks:
                    rkey = ("records", view.id)
                    if rkey not in memo:
                        memo[rkey] = self._records(view.id, view.report)
                    records = memo[rkey]
                v = self._verdict(preset, view, view.report, records, now, placement)
                # 스스로 안 풀리는 점검이면 표시를 단다 — (프리셋, 머신)마다 한 번(캐시 안에서)
                v = self._flag_recheck(view, v)
                memo[vkey] = v
            out.append((view, v))
        return out

    @staticmethod
    def _note(view: _MachineView, v: Verdict, *, accepts: bool = True) -> PlacementNote:
        if not view.alive:
            return PlacementNote(view.id, view.display_name, "down", "worker_down")
        if not accepts:
            return PlacementNote(view.id, view.display_name, cap.INELIGIBLE, "not_accepting_any")
        return PlacementNote(view.id, view.display_name, v.state, v.code, dict(v.detail))

    def placement_for(
        self,
        job: Job,
        now: datetime,
        views: list[_MachineView],
        memo: dict[Any, Any] | None = None,
    ) -> Placement:
        """대기 잡 하나가 들어갈 수 있는 워커(§7.2). 로컬은 `None` 이다(WorkerInfo 와 같은 키).

        `memo` 는 한 번의 큐 계산이 공유하는 판정 캐시다(`_placement_notes`)."""

        def key(view: _MachineView) -> str | None:
            return None if view.id == LOCAL else view.id

        preset = self.config.preset(job.preset)
        local = next((v for v in views if v.id == LOCAL), None)
        views = self.machines_for(
            preset, views, target=job.target_worker, pool=job.pool, placement=job.placement
        )
        if (preset is not None and preset.local_only) or job.target_worker == LOCAL:
            # 후보 함수가 머신을 뺐다 — 세 갈래 모두 「갈 곳 없음」이고 ETA 는 없다(§4.3 의 새
            # 분기). 이 분기는 `local_only` 프리셋과 `@local` 을 지정한 잡(`lanes = 0` 이면
            # 후보가 빈다, §4.2 기동 · reload)에만 있다. 다른 프리셋의 빈 풀은 지금처럼
            # `worker_down` 이다(C3)
            if job.target_worker == LOCAL:
                views = [v for v in views if v.id == LOCAL]
            if not views:
                # 분배 전용 서버면 왜 없는지를 `@local` 메모로 싣는다 — 메모가 없으면 화면은
                # 「unknown」이다(P5 G5)
                notes: tuple[PlacementNote, ...] = ()
                if local is not None and not self._has_local_lanes():
                    notes = (
                        PlacementNote(
                            local.id, local.display_name, cap.INELIGIBLE, CODE_NO_LOCAL_LANES
                        ),
                    )
                return Placement(workers=frozenset(), reason=REASON_NO_CAPABLE_MACHINE, notes=notes)
        if job.target_worker is not None:
            target = None if job.target_worker == LOCAL else job.target_worker
            return Placement(workers=frozenset({target}))
        if job.placement == PLACEMENT_CAPABLE and preset is None:
            # reload 로 프리셋이 사라졌다 — claim 의 capable 목록에 그 이름이 없으니 아무도
            # 안 집는다. pool 갈래로 떨어뜨리면 표시 풀의 레인에 시각을 지어낸다(fail-open)
            return Placement(workers=frozenset(), reason=REASON_NO_CAPABLE_MACHINE)
        if job.placement == PLACEMENT_CAPABLE and preset is not None:
            judged = self._placement_notes(preset, views, now, memo, job.placement)
            stalled = self._stalled_checks(judged, memo)
            workers: set[str | None] = set()
            judged_notes: list[PlacementNote] = []
            # 저장소 스위치가 꺼진 자동 프리셋의 `git_ref` 잡은 제 풀 밖의 컴퓨터로 가지 않는다 —
            # 판정은 잡의 소스 모드를 모르므로 여기서 잡마다 건다(F87). 메모는 그 까닭을 말한다
            gated_by_switch = job.source.mode == MODE_GIT_REF
            for view, v in judged:
                accepts = self._accepts_any(view, preset)
                if (
                    (v.state == cap.ELIGIBLE or v.code in _TRIAL_CODES)
                    and accepts
                    and gated_by_switch
                    and preset.name in self.unshared_for(view, memo)
                ):
                    judged_notes.append(
                        PlacementNote(
                            view.id,
                            view.display_name,
                            cap.INELIGIBLE,
                            CODE_REPO_NOT_SHARED,
                            {"repo": preset.repo},
                        )
                    )
                    continue
                if (v.state == cap.ELIGIBLE and accepts) or self._home_open(preset, view, v):
                    workers.add(key(view))
                judged_notes.append(self._note(view, v, accepts=accepts))
            return Placement(
                workers=frozenset(workers),
                reason=None if workers else self._why_none(judged_notes, stalled),
                notes=tuple(judged_notes),
            )
        # pool 배치 — 그 풀의 워커. checks 로 막힌 워커는 빠진다(도구 문제는 막지 않는다)
        in_pool = [v for v in views if v.pool == job.pool]
        if preset is None or not preset.checks:
            return Placement(workers=frozenset(key(v) for v in in_pool))
        judged = self._placement_notes(preset, in_pool, now, memo, job.placement)
        stalled = self._stalled_checks(judged, memo)
        open_: set[str | None] = set()
        gated_notes: list[PlacementNote] = []
        for view, v in judged:
            if v.state == cap.ELIGIBLE or v.code in _TOOL_CODES:
                open_.add(key(view))
            else:
                gated_notes.append(self._note(view, v))
        if open_ or not in_pool:
            return Placement(workers=frozenset(open_), notes=tuple(gated_notes))
        return Placement(
            workers=frozenset(),
            reason=self._why_none(gated_notes, stalled),
            notes=tuple(gated_notes),
        )

    def _stalled_checks(
        self, judged: list[tuple[_MachineView, Verdict]], memo: dict[Any, Any] | None = None
    ) -> frozenset[str]:
        """`check_needed` 인데 **아무도 걸지 않을** 워커들 — 자동 점검이 꺼졌거나, 그 지문에 이미
        한 번 걸었다(실패가 아니라 취소 · 유실로 끝났다, 결정 95). 이것은 「스스로 풀린다」
        (check_pending)가 아니다 — 사람이 다시 점검해야 풀린다(검증 2026-11-16)."""
        out: set[str] = set()
        for view, v in judged:
            if v.code != cap.CODE_CHECK_NEEDED or not view.alive or view.report is None:
                continue
            fp = view.report.fingerprint.hash
            name = str(v.detail.get("check"))
            if not self.config.server.auto_checks or fp is None:
                out.add(view.id)
                continue
            # 대기 잡마다 부른다 — 한 번의 계산 안에서는 (머신, 점검, 지문)마다 한 번만 읽는다
            akey = ("auto_done", view.id, name, fp)
            if memo is None or akey not in memo:
                done = self.store.auto_check_done(view.id, name, fp)
                if memo is None:
                    if done:
                        out.add(view.id)
                    continue
                memo[akey] = done
            if memo[akey]:
                out.add(view.id)
        return frozenset(out)

    @staticmethod
    def _why_none(notes: list[PlacementNote], stalled: frozenset[str] = frozenset()) -> str:
        live = [n for n in notes if n.state != "down"]

        # 사람이 손대야 풀리는 점검 — 실패했거나, 판정 없이 끝나 다시 안 걸리는 것(`recheck`)
        def blocked(n: PlacementNote) -> bool:
            return n.code == cap.CODE_CHECK_FAILED or (
                n.code == cap.CODE_CHECK_NEEDED
                and (bool(n.detail.get("recheck")) or n.worker in stalled)
            )

        def pending(n: PlacementNote) -> bool:
            return n.code in _CHECK_CODES_PENDING and not blocked(n)

        # 메모리나 GPU 가 지금 모자라 선 머신이 있으면 그것은 저절로 풀린다(결정 522 · 523). 그러나
        # GPU 가 없음 · 필요한 메모리가 그 컴퓨터의 전체보다 큼은 풀리지 않는다. 사람이 할 일이 있는
        # 다른 머신의 `check_failed` 가 있으면 그것이 앞선다
        frees = any(_frees_itself(n) for n in live)
        if frees and any(blocked(n) for n in live):
            return REASON_CHECK_FAILED
        if frees:
            return REASON_HELD_BY_LOAD
        if live and all(blocked(n) for n in live):
            return REASON_CHECK_FAILED
        if any(pending(n) for n in live) and not any(blocked(n) for n in live):
            return REASON_CHECK_PENDING
        if live and all(pending(n) or blocked(n) for n in live):
            return REASON_CHECK_PENDING
        return REASON_NO_CAPABLE_MACHINE

    def submission_placement(self, preset: Preset, job: Job | None) -> dict[str, Any]:
        """`POST /jobs` 응답의 `placement` — 지금 받을 수 있는 워커와 못 받는 워커의 이유."""
        now = self.now_fn()
        # 잡이 실제로 놓인 배치다. `--pool` · `--machine` 으로 낸 any-capable 잡은 풀의 잡이다
        placed = job.placement if job is not None else preset.placement
        mode = "any-capable" if placed == PLACEMENT_CAPABLE else "pool"
        views = self.machine_views(now)
        if job is not None and job.target_worker is not None:
            views = [v for v in views if v.id == job.target_worker]
        elif placed != PLACEMENT_CAPABLE:
            pool = job.pool if job is not None else preset.pool
            views = [v for v in views if v.pool == pool]
        if job is not None:
            views = self.machines_for(
                preset, views, target=job.target_worker, pool=job.pool, placement=job.placement
            )
        else:
            views = self.machines_for(preset, views)
        eligible: list[str] = []
        blocked: list[dict[str, Any]] = []
        for view, v in self._placement_notes(preset, views, now, None, placed):
            accepts = self._accepts_any(view, preset)
            ok_now = view.alive and (
                (v.state == cap.ELIGIBLE and (accepts or placed != PLACEMENT_CAPABLE))
                or (placed != PLACEMENT_CAPABLE and v.code in _TOOL_CODES)
            )
            if ok_now:
                eligible.append(view.id)
                continue
            note = self._note(view, v, accepts=accepts)
            blocked.append({"worker": view.id, "code": note.code, "detail": dict(note.detail)})
        return {"mode": mode, "eligible_now": eligible, "blocked": blocked}

    # ── 갈 수 있는 머신 (M5t-a 결정 243) ────────────────────────────────────

    def reachable_machines(
        self,
        preset: Preset,
        views: list[_MachineView],
        now: datetime,
        memo: dict[Any, Any] | None = None,
    ) -> list[str]:
        """그 프리셋의 잡이 **지금** 갈 수 있는 머신 — 후보 함수(`machines_for`) 결과 가운데 살아
        있는 머신이다. any-capable 이면 eligible 이고 any-capable 을 받는 머신, pool 이면 그
        풀의 머신이다. `checks` 가 없는 pool 프리셋은 판정을 보지 않고 그 풀의 살아 있는 레인을
        센다 — `placement_for` 의 pool 갈래가 그렇게 고른다. 판정을 보지 않는 것은 후보 함수
        결과 안에서만이다(6-A-L2 · 6-B-V14): `local_only` 프리셋에 원격 머신은 세지 않는다."""
        live = [v for v in self.machines_for(preset, views) if v.alive]
        if preset.placement == PLACEMENT_CAPABLE:
            return [
                view.id
                for view, v in self._placement_notes(preset, live, now, memo)
                if (v.state == cap.ELIGIBLE and self._accepts_any(view, preset))
                or self._home_open(preset, view, v)
            ]
        in_pool = [v for v in live if v.pool == preset.pool]
        if not preset.checks:
            return [v.id for v in in_pool]
        return [
            view.id
            for view, v in self._placement_notes(preset, in_pool, now, memo)
            if v.state == cap.ELIGIBLE or v.code in _TOOL_CODES
        ]

    def _home_open(self, preset: Preset, view: _MachineView, v: Verdict) -> bool:
        """자동 프리셋(M7 §4.9)의 제 풀에 든 머신이 오늘 풀 잡처럼 그 잡을 받을 수 있나.
        점검(`checks`)이 없으면 판정과 무관하게 받고(집어서 바로 결과를 낸다), 있으면 오늘 풀
        잡의 규칙(eligible 이거나 도구 문제)을 따른다. 사람이 배치를 적은 프리셋과 제 풀 밖의
        머신은 해당 없다."""
        if not (preset.auto and view.pool == preset.pool):
            return False
        return not preset.checks or v.state == cap.ELIGIBLE or v.code in _TOOL_CODES

    def _accepts_any(self, view: _MachineView, preset: Preset | None = None) -> bool:
        """그 머신이 이 프리셋의 `any-capable` 잡을 받나. 자동 프리셋(M7 §4.9)은 예외 하나가 있다:
        그 머신의 풀이 프리셋의 제 풀이면 `accept_any = false` 인 전용 워커도 받는다 — 오늘 그
        프리셋은 풀 `default` 의 잡이었고 올린다고 받던 잡을 잃으면 안 된다(원칙 1). 사람이
        `any-capable` 을 적은 프리셋과 제 풀 밖의 머신은 오늘과 같다."""
        if preset is not None and preset.auto and view.pool == preset.pool:
            return True
        if view.kind == "local":
            return bool(self.config.server.local_accept_any)
        return view.report.accept_any if view.report is not None else True

    def capacity(self) -> dict[str, Any]:
        """`/api/health` 의 `capacity` — 「지금 갈 수 있는 머신이 하나라도 있는 프리셋 수 / 전체
        프리셋 수」와 갈 곳이 없는 프리셋 이름(설정 순서). 정보일 뿐 HTTP 상태를 바꾸지 않는다
        (결정 243, ⛔ Q5). 프리셋이 0개면 0/0 이고 `rcm check` 는 행을 그리지 않는다."""
        now = self.now_fn()
        views = self.machine_views(now)
        memo: dict[Any, Any] = {}
        none = [
            p.name for p in self.config.presets if not self.reachable_machines(p, views, now, memo)
        ]
        total = len(self.config.presets)
        return {"total": total, "reachable": total - len(none), "unreachable": none}

    # ── 자동 점검 (§4.4) ────────────────────────────────────────────────────

    def sweep_checks(self) -> list[int]:
        """한 회차 — `check_needed` 인 (워커, 점검)마다 그 워커를 지정한 점검 잡을 **한 번** 건다.

        살아 있는 워커만. 도구 판정을 지난(검사 단계까지 온) 프리셋이 있는 점검만. 같은 지문에
        이미 스스로 건 적이 있으면 다시 걸지 않는다(실패 · 취소 · 유실이어도 — 결정 95).
        """
        if not self.config.server.auto_checks:
            return []
        if (
            self.store.handover_row() is not None
        ):  # 교체 중에는 건너뛴다(M9 §4.3 7) — 잡을 새로 걸지 않는다
            return []
        now = self.now_fn()
        submitted: list[int] = []
        for view in self.machine_views(now):
            if not view.alive or view.report is None:
                continue
            fp = view.report.fingerprint.hash
            if fp is None:
                continue
            wanted: list[str] = []
            presets = {p.name: p for p in self.config.presets}
            for preset_name, v in self.verdicts_for(view.id, now, pool=view.pool).items():
                preset = presets.get(preset_name)
                # 그 프리셋의 잡을 **받을 수 있는** 워커에만 건다 — 못 받는 워커에서 점검을 돌리면
                # 같은 컴퓨터의 둘째 워커가 시뮬레이터를 한 번 더 잡는다(계약 검증 N1)
                if preset is None or not self._could_receive(view, preset):
                    continue
                if v.code == cap.CODE_CHECK_NEEDED:
                    name = str(v.detail.get("check"))
                    if name not in wanted:
                        wanted.append(name)
            for name in wanted:
                if self.store.auto_check_done(view.id, name, fp):
                    continue
                if self._auto_check_limited(view.id, name, now):
                    if self._check_errors.get((view.id, name)) != "auto_check_limit":
                        self.log(
                            f"machine check {name} on {view.id}: not submitted — "
                            f"{AUTO_CHECKS_PER_DAY} automatic checks in 24h (fingerprint keeps "
                            "changing?) — rcm recheck runs it by hand"
                        )
                    self._check_errors[(view.id, name)] = "auto_check_limit"
                    continue
                job_id = self._submit_check(view, name, fp, auto=True)
                if job_id is not None:
                    submitted.append(job_id)
        if submitted:
            self.log(f"machine checks submitted: {submitted}")
        return submitted

    def resolve_machine(self, name: str, views: list[_MachineView]) -> _MachineView:
        """`--machine` · `recheck` 의 이름 → 머신(결정 108). 워커 id(`@local` 포함)가 먼저고,
        아니면 `rcm machines` 에 보이는 표시 이름. 없으면 `KeyError`, 여럿이면
        `AmbiguousMachine`(맞는 id 들을 댄다)."""
        for v in views:
            if v.id == name:
                return v
        hits = [v for v in views if v.display_name == name]
        if len(hits) == 1:
            return hits[0]
        if hits:
            ids = ", ".join(v.id for v in hits)
            raise AmbiguousMachine(
                f"machine name {name!r} matches several machines: {ids} — use the id"
            )
        raise KeyError(name)

    def _auto_check_limited(self, worker: str, check: str, now: datetime) -> bool:
        since = now - AUTO_CHECK_WINDOW
        return self.store.auto_checks_since(worker, check, since) >= AUTO_CHECKS_PER_DAY

    def _could_receive(self, view: _MachineView, preset: Preset) -> bool:
        """이 워커가 이 프리셋의 잡을 받을 수 있는 자리인가 — any-capable 이면 any-capable 을 받는
        워커, pool 이면 그 풀(또는 `--pool` 로 고를 수 있는 풀)의 워커. 판정은 따로다. 후보
        함수가 뺀 머신(`local_only`)은 받을 자리가 아니다."""
        if not self.machines_for(preset, [view]):
            return False
        if preset.placement == PLACEMENT_CAPABLE:
            if preset.auto and view.pool == preset.pool:
                return True  # 제 풀의 워커는 오늘도 이 프리셋의 잡을 받는다(PR7 앞에는 풀 배치였다)
            if view.kind == "local":
                return bool(self.config.server.local_accept_any)
            return view.report.accept_any if view.report is not None else False
        return view.pool in (preset.pool, *preset.pools)

    def recheck(self, worker: str, names: list[str] | None) -> dict[str, list[dict[str, Any]]]:
        """`POST /machines/{id}/recheck` — 사람이 다시 건다(한 번 제한과 무관). 없는 머신은
        `KeyError`, 점검 프리셋이 아닌 이름은 `ValueError`.

        답은 `{"jobs": [...], "skipped": [...]}` 다. 이름 없이 걸 때 그 머신에서는 돌 수 없는
        점검(`local_only`)은 `jobs` 의 번호 없는 항목이 아니라 `skipped` 에 정책 코드로 싣는다.
        CLI 와 웹은 번호 없는 `jobs` 항목을 실패로 부르는데, 건너뛴 것은 실패가 아니다(위임 결정
        4). 걸 것이 없고 건너뛴 것만 있어도 200 이고 `jobs` 는 빈 목록이다."""
        now = self.now_fn()
        view = self.resolve_machine(worker, self.machine_views(now))  # KeyError · Ambiguous
        if view.id == LOCAL and not self._has_local_lanes():
            raise NoLocalLanes(view.id)
        if not view.alive:
            raise MachineDown(view.id)
        checks = self.check_preset_names()
        targets = list(checks) if names is None else list(names)
        bad = [n for n in targets if n not in checks]
        if bad:
            raise ValueError(f"not a check preset: {', '.join(bad)}")
        if names is not None:
            # 이름을 댄 점검이 그 머신에서는 돌 수 없다(`local_only`) — 하나도 걸지 않고 409
            far = [n for n in targets if not self.check_reachable(view, n)]
            if far:
                raise NotACandidate(
                    f"check preset(s) {', '.join(far)} run only on this server's local lanes "
                    f"(local_only) — machine {view.id} cannot take them"
                )
        fp = view.report.fingerprint.hash if view.report else None
        out: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for name in targets:
            if not self.check_reachable(view, name):
                # 돌 수 없는 점검(`local_only`) — 지금 설정으로 셈한다(`_check_rows` 와 같다).
                # 이름을 댄 경우는 위에서 409 로 끝났으니 여기는 이름 없는 일괄 요청뿐이다
                skipped.append({"preset": name, "code": CODE_LOCAL_ONLY})
                continue
            job_id = self._submit_check(view, name, fp, auto=False)
            item: dict[str, Any] = {"preset": name, "job_id": job_id}
            if job_id is None:
                # 못 걸었다 — 번호 없는 성공처럼 보이지 않게 이유를 싣는다(점검 칸과 같은 코드)
                item["error_code"] = self._check_errors.get((view.id, name), "not_submitted")
            out.append(item)
        return {"jobs": out, "skipped": skipped}

    def _submit_check(
        self, view: _MachineView, name: str, fp: str | None, *, auto: bool
    ) -> int | None:
        preset = self.config.preset(name)
        if preset is None:
            return None
        if not self.check_reachable(view, name):
            # 점검 잡을 만들기 전에 후보를 본다(6-A-L3) — 아무도 못 집는 지정 잡을 남기지 않는다.
            # `_check_errors` 에 적지 않는다: 설정에서 나온 사실이라 reload 로 표식을 떼면 바로
            # 사라져야 한다. 적어 두면 다음 성공까지 거짓 `local_only` 가 남고, 그 성공은
            # 「after ref_unresolved」로 틀린 원인을 로그에 남긴다(P3 1라운드)
            return None
        try:
            job = self.submit_internal_check(preset, view, fingerprint_hash=fp)
        except TargetGone:
            # ref 를 푸는 사이에 그 기기가 지워졌다(M5z). ref 는 풀렸으므로 앞 회차가 남긴
            # `ref_unresolved` 도 이제 틀린 원인이다
            self._check_errors.pop((view.id, name), None)  # mutcheck: gone-worker-blames-ref
            self.log(f"machine check {name} on {view.id}: not submitted (the machine is gone)")
            return None
        except Exception as e:  # noqa: BLE001 — 해석 실패 등은 그 회차만 건너뛴다
            # 원인이 무엇이든 화면이 그릴 코드는 하나다 — git 의 종료 코드(128)를 싣지 않는다.
            # 로그는 처음 한 번만 — 회차(check_sweep_seconds)마다 워커마다 같은 줄이 쌓였다
            # (실측 2026-11-16: 15초에 20줄). 지금 상태는 `rcm machines` 의 `ref_unresolved`.
            first = (view.id, name) not in self._check_errors
            self._check_errors[(view.id, name)] = "ref_unresolved"
            if first:
                why = (str(e).strip().splitlines() or [""])[0][:160]
                self.log(
                    f"machine check {name} on {view.id}: not submitted "
                    f"({type(e).__name__}{': ' + why if why else ''}) — retried every sweep, "
                    "logged once"
                )
            return None
        if self._check_errors.pop((view.id, name), None) is not None:
            self.log(f"machine check {name} on {view.id}: submitted again after ref_unresolved")
        if fp is not None:
            self.store.record_machine_check(view.id, name, fp, job.id, self.now_fn(), auto=auto)
        return job.id

    def submit_internal_check(
        self, preset: Preset, view: _MachineView, *, fingerprint_hash: str | None
    ) -> Job:
        raise NotImplementedError  # App 이 구현한다(제출 경로를 공유한다)

    # ── 주기 스레드 ─────────────────────────────────────────────────────────

    def start_capabilities(self) -> None:
        self._cap_thread = threading.Thread(
            target=self._capabilities_loop, name="rcm-capabilities", daemon=True
        )
        self._cap_thread.start()

    def _capabilities_loop(self) -> None:
        last_probe = time.monotonic()
        while not self.stop.wait(max(1, int(self.config.server.check_sweep_seconds))):
            try:
                if time.monotonic() - last_probe >= self.config.server.probe_interval_seconds:
                    self.measure_capabilities()
                    last_probe = time.monotonic()
                self.sweep_checks()
            except Exception as e:  # noqa: BLE001 — 스레드가 죽으면 점검이 조용히 멈춘다
                # 공개면(`server.last_error`)이다 — 형제 루프처럼 경로를 지우고 한 줄로 접는다
                from remote_ci_monitor.server import _safe

                self.record_error(f"capabilities: {type(e).__name__}: {_safe(str(e))}")
            try:
                self.sweep_trials()  # type: ignore[attr-defined]
            except Exception as e:  # noqa: BLE001 — 시운전이 멈춰도 점검은 계속 돈다
                from remote_ci_monitor.server import _safe

                self.record_error(f"trials: {type(e).__name__}: {_safe(str(e))}")
            review = getattr(self, "review_routing_if_due", None)
            if review is not None:
                # 600초에 한 번 `auto` 프리셋의 모드를 검토한다(M7 §4.4). 예외는 안에서 잡힌다
                review()


def _frees_itself(note: PlacementNote) -> bool:
    """이 판정이 기다리면 저절로 풀리나 — 지금 모자란 메모리 · 바쁜 GPU 뿐이다. GPU 가 없음
    (`note = no_gpu`)과 그 컴퓨터의 전체보다 큰 메모리 요구(`exceeds_total`)는 아니다."""
    if note.code == cap.CODE_MEMORY_SHORT:
        return not note.detail.get("exceeds_total")
    if note.code == cap.CODE_GPU_BUSY:
        return note.detail.get("note") != "no_gpu"
    return False


def _record_holds(state: str, record: cap.CheckRecord | None) -> bool:
    """그 머신에서 다시 돌 수 없는 점검(`local_only`)의 기록을 그대로 셀까 — 판정(`_verdict`)과
    점검 칸(`_check_rows`)이 같이 쓴다(batch 7 T1, 둘이 다시 갈라지지 않게).

    둘뿐이다: 통과(지문이 같은 동안 유효)와 그 머신이 이미 집어 돌리는 잡(끝까지 돌고 결과를
    센다). 대기 중인 점검 잡은 아무도 못 집고, 실패는 그 머신에서 다시 점검해 고칠 수 없다."""
    if state == cap.CHECK_PASSED:
        return True
    claimed = record is not None and record.job_state in _CLAIMED_JOB_STATES
    return state == cap.CHECK_RUNNING and claimed


class _ConfigOnly:
    """후보 함수의 정적인 절반을 설정만 가지고 부르는 자리 — App 없이 판정하는 `rcm doctor` 가
    쓴다(docs/m5t-workplan.md §13 6-A-U1). `machines_for` · `_local_gap` · `check_reachable` 은
    `self.config` 만 본다. 메서드를 그대로 불러 같은 규칙을 다시 쓰지 않는다."""

    def __init__(self, config: Any):
        self.config = config

    def machines_for(self, *args: Any, **kwargs: Any) -> list[_MachineView]:
        return CapabilitiesMixin.machines_for(self, *args, **kwargs)  # type: ignore[arg-type]

    def _local_gap(self, *args: Any, **kwargs: Any) -> str | None:
        return CapabilitiesMixin._local_gap(self, *args, **kwargs)  # type: ignore[arg-type]

    def check_reachable(self, *args: Any, **kwargs: Any) -> bool:
        return CapabilitiesMixin.check_reachable(self, *args, **kwargs)  # type: ignore[arg-type]

    def _has_local_lanes(self) -> bool:
        return CapabilitiesMixin._has_local_lanes(self)  # type: ignore[arg-type]


def remote_can_take(config: Any, preset: Preset) -> bool:
    """원격 머신이 그 프리셋의 후보가 될 수 있나 — 서버의 후보 함수 그대로(결정 254). 거짓이면
    그 프리셋은 로컬 레인에서만 돈다(coordinator 진단의 「로컬 레인 필요」, TO6)."""
    return bool(_ConfigOnly(config).machines_for(preset, [_bare_view("")]))


def _local_only_head(preset: Preset) -> str:
    """`local_only` 거절 문장의 앞머리 — 409 의 사람용 문장이 모두 이것으로 시작한다."""
    return f"preset '{preset.name}' runs only on this server's local lanes (local_only)"


def _previous_value(
    previous: Mapping[str, ProbeResult] | None, name: str, now: ProbeResult
) -> str | None:
    """그 프로브가 앞 지문과 달랐으면 앞 값, 같거나 앞이 없으면 None."""
    before = (previous or {}).get(name)
    if before is None or (before.state, before.value) == (now.state, now.value):
        return None
    return before.value


def _iso(dt: datetime | None) -> str | None:
    from remote_ci_monitor.core.status import iso

    return iso(dt)


__all__ = [
    "CODE_CHECK_LOCAL_ONLY",
    "CODE_LOCAL_ONLY",
    "NotACandidate",
    "CHECK_LABEL",
    "CHECK_REQUESTER",
    "CapabilitiesMixin",
    "CapabilityError",
    "Fingerprint",
    "probes_from_json",
    "probes_json",
    "report_from_json",
]
