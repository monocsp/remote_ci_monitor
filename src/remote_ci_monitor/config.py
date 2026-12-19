"""서버·클라이언트 설정 로딩. 우선순위 플래그 > 환경변수(`RCM_<섹션>_<키>`) > 파일 > 기본값.

오류는 시작 시 **섹션·키 이름과 함께** `ConfigError` 로 실패한다. 조용히 기본값으로
떨어지지 않는다(PLAN.md 「설정」). 프리셋 검증도 여기서 한다 — 모르는 키, 빈 argv,
choices 없는 choice 입력은 프리셋 이름과 키 이름을 찍고 실패한다.
"""

from __future__ import annotations

import errno
import os
import re
import stat
import time
import tomllib
import unicodedata
import zoneinfo
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from remote_ci_monitor import paths, winapi, winfiles
from remote_ci_monitor.core.artifacts import (
    COLLECT_ALWAYS,
    COLLECT_ON,
    PolicyError,
    validate_globs,
)
from remote_ci_monitor.core.gitref import validate_repo_url
from remote_ci_monitor.core.model import (
    DEFAULT_POOL,
    INPUT_TYPES,
    LONG_INPUTS,
    MAX_DECLARED_INPUT_LENGTH,
    MAX_INPUT_LENGTH,
    MAX_LONG_INPUT_LENGTH,
    MODE_GIT_REF,
    NOTIFY_DEFAULT_STATES,
    PLACEMENT_CAPABLE,
    PLACEMENT_POOL,
    PRIORITY_NAMES,
    SCOPE_GLOBAL,
    SCOPE_POOL,
    SCOPES,
    SOURCE_MODES,
    TERMINAL_STATES,
    InputSpec,
    Needs,
    Preset,
    RetryPolicy,
)
from remote_ci_monitor.core.notify import NOTIFY_ON_HOLD, NotifyRule
from remote_ci_monitor.core.supersede import SUPERSEDE_MODES, SUPERSEDE_OFF
from remote_ci_monitor.core.trial import MAX_TRIAL_RUNS, UNTRIALABLE_KEYS, untrialable

ENV_PREFIX = "RCM"
#: 사람이 적지 않은 `data_dir` — 글자는 POSIX 의 기본이지만 Windows 에서는 `paths` 가 자리를 고른다
#: (4.9). 사람이 같은 글자를 적으면 그것은 `DefaultPath` 가 아니라 그 글자 그대로의 자리다
DEFAULT_DATA_DIR = paths.DefaultPath("~/.local/share/rcm")
DEFAULT_WORKER_DATA_DIR = paths.DefaultPath("~/.local/share/rcm-worker")
SERVER_CONFIG_CANDIDATES = ("./rcm.toml", "~/.config/rcm/server.toml")
CLIENT_CONFIG_CANDIDATES = ("~/.config/rcm/client.toml",)
LOOPBACK_BINDS = ("127.0.0.1", "localhost", "::1")  # 여기 묶이면 다른 머신은 못 붙는다


def user_config_dir(name: str | None = None) -> Path:
    """`$XDG_CONFIG_HOME/rcm` 또는 `~/.config/rcm` — `rcm init` 이 쓰고 탐색이 먼저 본다. Windows 는
    `paths` 가 `%LOCALAPPDATA%` 아래의 새 배치와 옛 배치 가운데 고른다. `name` 은 그 폴더에서
    찾을 파일 이름이다."""
    return paths.config_dir(name=name)


def _candidates(kind: str, static: tuple[str, ...]) -> list[Path]:
    """고정 후보 순서는 그대로, `~/.config/rcm` 바로 앞에 `$XDG_CONFIG_HOME/rcm` 을 끼운다.

    `./rcm.toml` 이 사용자 설정보다 앞서는 기존 순서(PLAN 「설정」)는 바뀌지 않는다. XDG 가 없거나
    `~/.config` 이면 두 경로가 같아 한 번만 본다. Windows 는 그 자리에 `paths` 가 고른 폴더가 선다.
    """
    legacy = Path("~/.config/rcm").expanduser() / f"{kind}.toml"
    xdg = user_config_dir(f"{kind}.toml") / f"{kind}.toml"
    out: list[Path] = []
    for cand in static:
        p = Path(cand).expanduser()
        if p == legacy and xdg not in out:
            out.append(xdg)
        if p not in out:
            out.append(p)
    return out


_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class ConfigError(ValueError):
    """설정이 잘못됐다. 메시지에 섹션·키 이름이 들어간다."""


# ── 섹션 dataclass. 기본값이 곧 스키마(타입)다 ───────────────────────────────


@dataclass
class ServerSection:
    bind: str = "127.0.0.1"
    port: int = 8787
    data_dir: str = DEFAULT_DATA_DIR
    lanes: int = 1
    # 부하 게이트(M5f) — 레인 2 부터는 호스트가 한가할 때만 잡는다. 레인 1 은 안 지난다.
    admission: str = "load"  # "load" | "always"("always" 는 M5f 이전 동작)
    cpu_max_percent: float = 80.0  # 백분율은 소수가 될 수 있다 — `cpu.busy` 도 float 다
    admission_samples: int = 3  # 연속으로 이만큼의 표본이 전부 기준 아래여야 연다
    admission_cooldown_seconds: int = 30  # 한 머신에서 게이트를 지나 잡으면 이만큼 쉰다
    read_auth: str = "none"
    max_snapshot_bytes: int = 536_870_912
    max_concurrent_requests: int = 32
    join_duplicates: bool = True
    grace_seconds: int = 10
    retention_days_success: int = 14
    retention_days_failure: int = 30
    keep_workspace_on_failure: bool = True
    # 부피(워크스페이스 + 그 잡의 스냅샷 tar)는 증거(로그)와 **다른 시계로 잔다**(M5g).
    # 실패 잡 하나가 로그 50 KB · 워크스페이스 720 MB 를 남긴다 — 같은 기간을 줄 이유가 없다.
    workspace_retention_days: int = 1  # <= min(retention_days_success, retention_days_failure)
    workspace_storage_max_bytes: int = 107_374_182_400  # 100 GiB. 0 = 무제한
    min_free_bytes: int = 10_737_418_240  # 파일 시스템 여유 바닥 10 GiB. 0 = 안 본다
    recent_count: int = 8
    # 실패 이름의 최근 이력(M5h). 창은 같은 key 의 **이 잡까지** 최근 종료 잡 수다.
    failure_window_jobs: int = 20
    failure_min_jobs: int = 3  # 창이 이보다 얕으면 판정하지 않는다(unknown)
    upload_stall_seconds: int = 60
    upload_abandon_seconds: int = 300
    sse_max_connections: int = 16
    sse_keepalive_seconds: int = 15
    public_url: str = ""
    #: 짝지은 워커에 메인 계정이 쓰는 SSH 접속을 묻지 않고 준비한다(M10 결정 619). 끄는 뒷길
    device_ssh: bool = True
    git_resolve_timeout_seconds: int = 20  # 제출 시 ls-remote 상한
    git_fetch_timeout_seconds: int = 600  # 자재화(fetch · clone) 상한
    retention_sweep_interval_seconds: int = 3600  # janitor 주기(하한 60)
    metadata_retention_days: int = (
        180  # 잡 행·이벤트 삭제. sample_days · retention_days_failure 이상
    )
    snapshot_cache: bool = True  # 내용 주소 스냅샷 캐시 (M5)
    snapshot_cache_days: int = 30  # 이만큼 안 쓰인 blob 은 지운다
    snapshot_cache_max_bytes: int = 4 * 1024**3  # 넘으면 오래된 blob 부터
    snapshot_cache_scope: str = "global"  # "global" | "token" — token 이면 토큰별로 blob 을 나눈다
    worker_timeout_seconds: int = 60  # heartbeat 이 이만큼 없으면 워커 down · 잡 lost (M5b-2)
    worker_heartbeat_seconds: int = 5  # 워커에게 알려 주는 heartbeat 주기
    worker_claim_wait_seconds: int = 20  # `/worker/claim` long-poll 상한
    # 원격 잡의 끊김 유예(M5t-b 결정 263 · 335). None = 적지 않음 → `disconnect_grace()` 가
    # `max(600, L + 35)` 를 쓴다. 적으면 `L + 35` 이상 86400 이하. claim 때 잡 행에 얼린다
    disconnect_grace_seconds: int | None = None
    # 잡 산출물(M5e). 전부 설정 키다 — 기본값만 결정 41 이고 운영자가 바꾼다.
    artifact_retention_hours: int = 24  # TTL. `ready` 가 된 시각부터 잰다
    max_artifact_bytes: int = 1_073_741_824  # 잡당 원본 바이트 상한 (1 GiB)
    max_artifact_files: int = 10_000  # 잡당 파일 수(바이트와 따로 건다)
    artifact_storage_max_bytes: int = 10 * 1024**3  # 서버 전체(발행 + 예약 + 스테이징)
    artifact_timeout_seconds: int = 60  # 수집·검증·설치 예산
    artifact_cancel_timeout_seconds: int = 5  # 취소·타임아웃 뒤 예산. 2 × heartbeat 미만
    artifact_transfer_timeout_seconds: int = 300  # 업로드·다운로드 한 건의 시한
    max_concurrent_artifact_transfers: int = 2  # 동시 전송 슬롯. 기다리지 않고 503
    advertise: bool | None = None  # mDNS 광고(M5c). None = bind 가 루프백이 아니면 켠다
    advertise_name: str = ""  # 발견 응답의 이름. 비면 짧은 호스트명
    # 취소에 제출 capability 를 요구한다(M5j G5 · 결정 87). 켜면 `POST /jobs` 가 준 cancel token
    # 또는 admin 토큰만 취소한다 — 0.2.7 전 클라이언트의 `rcm cancel` 은 403 이다. 기본은 off.
    cancel_requires_submission_token: bool = False
    # M5n — 머신의 능력(§4 · §11.2)
    probe_interval_seconds: int = 600  # 지문을 다시 재는 주기(하한 60). 보고 신선도는 이 값의 3배
    auto_checks: bool = True  # 지문이 바뀐 워커에 점검 프리셋을 rcm 이 스스로 한 번 건다
    local_accept_any: bool = True  # 서버의 로컬 레인이 `any-capable` 잡을 집나
    check_sweep_seconds: int = 30  # 자동 점검 스위퍼 주기
    # M5p — 보관함(§3.1). 재시작해야 바뀐다(`[server]` 는 reload 되지 않는다)
    shelf_dir: str = ""  # 비면 `<data_dir>/shelf`. 절대 경로 · `~` 를 받고 data_dir 밖이어도 된다
    shelf_max_bytes: int = 50 * 1024**3  # 보관함 전체 상한(50 GiB). 넘으면 새 보관을 거절. 0 = 꺼짐
    shelf_stale_days: int = 182  # 마지막으로 쓴 지 이만큼이면 「정리 대기」
    shelf_delete_days: int = 365  # 마지막으로 쓴 지 이만큼이면 삭제. stale 보다 커야 한다
    # M5s — 예약 실행(§4.1 · 결정 207 · 208). 재시작해야 바뀐다(`[server]` 는 reload 되지 않는다)
    schedule_start_deadline_seconds: int = 900  # 정한 시각 + 이만큼 안에 못 집히면 expired
    schedule_max_ahead_days: int = 14  # 이보다 먼 시각은 400 — 잊힌 예약이 쌓이지 않게
    # M5u — 서버가 내주는 Rust 워커 바이너리(결정 364 · Q3 (a)). 아래에 `<버전>/<target>/rcmw` 와
    # `<버전>/SHA256SUMS` 를 운영자가 둔다. 비면 라우트가 404 `no_worker_binary` 로 답한다
    worker_binaries_dir: str = ""


@dataclass(frozen=True)
class Probe:
    """`[[probes]]` 하나 — 각 워커가 자기 서비스 환경에서 돌려 지문을 만든다(M5n §4.1)."""

    name: str
    argv: tuple[str, ...]
    timeout_seconds: int = 10


@dataclass(frozen=True)
class ToolHint:
    """`[[tools]]` 하나 — 도구 이름에 묶인 설치 안내(M5t-a 결정 246). `install` 은 표시 전용이라
    rcm 은 이 문자열을 실행하지 않고 sudo 로 설치하지도 않는다. `install` 의 키는 `TOOL_OS_KEYS`
    다.

    M8(결정 563)이 한 명령으로 맞출 수 있는 도구에 한해 **단계의 목록**을 더했다. `install_argv`
    는 셸 없이 argv 로만 돌고(결정 3 · F70), 돌리는 것은 서브의 관리자가 허락한 뒤 서브 자신이다 —
    서버는 싣기만 한다. `install_admin` 에 든 OS 의 단계는 관리자 권한으로 돈다. `version_probe`
    가 없으면 도구 이름이 프로브 이름이다(`probe_name`). `version_capture` 의 그룹 하나가 그
    프로브의 기준값에서 `{version}` 을 뽑는다. `bin_dirs` 는 단계가 끝난 뒤 워커 서비스의 PATH
    앞에 두는 폴더다."""

    name: str
    docs: str = ""
    install: dict[str, str] = field(default_factory=dict)
    install_argv: dict[str, tuple[tuple[str, ...], ...]] = field(default_factory=dict)
    install_admin: tuple[str, ...] = ()
    version_probe: str | None = None
    version_capture: str | None = None
    bin_dirs: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def probe_name(self) -> str:
        """버전을 재는 프로브의 이름 — 정하지 않았으면 도구 이름이다."""
        return self.version_probe or self.name


@dataclass
class EstimateSection:
    sample_days: int = 45
    min_samples: int = 2
    min_job_seconds: int = 30
    sample_policy: str = "success"
    default_seconds: int = 600
    floor_remaining_seconds: int = 30
    stuck_multiplier: float = 3.0
    no_output_seconds: int = 240
    # 현재 단계가 자기 실측 중앙값의 몇 배를 넘으면 「응답 없음」인가. 판정은 단계 실측이
    # 먼저고, 단계 이야기를 안 하는 잡만 `no_output_seconds` 로 떨어진다.
    step_stuck_multiplier: float = 3.0
    # 단계 중앙값을 믿기 시작하는 실행 수. 단계 소요는 잡 소요보다 시끄러워 `min_samples`(2)
    # 보다 높다 — 3 이면 중앙값이 한 번의 이상치에 끌려가지 않는다.
    step_min_samples: int = 3


@dataclass
class HostSection:
    interval_seconds: int = 5
    gpu: str = "auto"
    top_processes: int = 5
    history_samples: int = 60


@dataclass
class DisplaySection:
    timezone: str = ""


# ── 릴리스 프로파일(스토어 탭) — docs/release-contract.md §1 ─────────────────

#: 역할 이름. 앞 셋만 필수이고 나머지는 선택이다. `status`(두 스토어의 심사 상태)와 `golive`
#: (사람이 요청한 출시)는 M5s §4.4 · §4.5 에서 더했다.
RELEASE_ROLES = ("plan", "upload", "review", "gate", "qa", "dev", "version", "status", "golive")
RELEASE_REQUIRED_ROLES = ("plan", "upload", "review")
RELEASE_SECRET_KINDS = ("value", "file", "dir")
RELEASE_VERIFY_KINDS = ("asc", "play", "github", "keystore", "none")
RELEASE_BUILD_NUMBER_POLICIES = ("auto", "manual")
_SECRETS_DIR_ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_RELEASE_KEYS = {
    "default_branch",
    "tag",
    "build_number_policy",
    "plan_max_age_minutes",
    "version_ttl_hours",
    "driver",
    "secrets_dir_env",
    "presets",
    "secrets",
    "listing",
}
_RELEASE_SECRET_KEYS = {"name", "kind", "optional", "verify", "files", "max_kb"}
_RELEASE_LISTING_KEYS = {"preview", "diff", "validate", "screenshots", "release_notes", "ref"}


@dataclass(frozen=True)
class ReleaseSecret:
    """`[[repos.<name>.release.secrets]]` 하나 — 값이 아니라 **이름과 모양**만. 값은 설정에 없다."""

    name: str
    kind: str = "value"  # "value" | "file" | "dir"
    optional: bool = False
    verify: str = "none"  # "asc" | "play" | "github" | "keystore" | "none"
    files: tuple[str, ...] = ()  # kind = "dir" 일 때 안에 있어야 하는 파일 이름
    max_kb: int = 512  # kind = "file" 일 때 상한


@dataclass(frozen=True)
class ReleaseListing:
    """`[repos.<name>.release.listing]` — 스토어 문안을 미리 보는 명령과 글롭. 전부 선택."""

    preview: tuple[str, ...] = ()
    diff: tuple[str, ...] = ()
    validate: tuple[str, ...] = ()
    screenshots: tuple[str, ...] = ()
    release_notes: str = ""
    # 소개 자료를 읽을 브랜치 — 없으면 default_branch. dev → main 으로 머지해 내보내는 프로젝트는
    # 릴리스에 실릴 문안이 dev 에 있으므로 "dev" 로 둔다.
    ref: str | None = None


@dataclass(frozen=True)
class ReleaseProfile:
    """`[repos.<name>.release]` — 어느 프리셋이 어느 역할인지, 어떤 비밀이 있는지.

    여기서는 **모양**(타입 · 허용값 · 모르는 키)만 본다. 프리셋이 실제로 있는지, 되돌릴 수 없는
    모드가 기본값은 아닌지 같은 교차 검사는 `rcm check` 의 `release <repo>` 행이 한다 — 빠진
    역할은 페이지를 흐리게 할 뿐 서버를 못 뜨게 하지 않는다(계약 「Anything missing degrades
    the page, never the server」).
    """

    presets: dict[str, str] = field(default_factory=dict)  # 역할 → 프리셋 이름
    default_branch: str = "main"
    tag: str = "prod/{version}-{build}"
    build_number_policy: str = "auto"  # "auto" | "manual"
    plan_max_age_minutes: int = 30
    # 새 버전 드래프트가 편집 없이 살아 있는 시간 — 지나면 청소기가 버린다(버전 페이지 계획 Q1).
    version_ttl_hours: int = 24
    driver: str | None = None  # 저장소 안 상대경로
    secrets_dir_env: str | None = None
    secrets: tuple[ReleaseSecret, ...] = ()
    listing: ReleaseListing | None = None

    def preset_for(self, role: str) -> str | None:
        return self.presets.get(role) or None


@dataclass
class RepoConfig:
    name: str
    url: str
    release: ReleaseProfile | None = None  # 스토어 탭 프로파일. None = 이 저장소엔 탭이 없다
    # 이 저장소만의 https 자격(토큰 한 줄이 든 파일). 없으면 머신의 git 자격(전역 헬퍼)을 쓴다.
    # 쓴 대로(`~` 포함) 둔다 — 이 설정을 읽는 머신의 HOME 으로 푼다(원격 워커는 자기 머신 것).
    token_file: str | None = None

    @property
    def credential(self) -> Path | None:
        """git 에 넘길 토큰 파일 경로(`~` 를 푼). `token_file` 이 없으면 None."""
        return Path(self.token_file).expanduser() if self.token_file else None


@dataclass
class ServerConfig:
    server: ServerSection = field(default_factory=ServerSection)
    estimate: EstimateSection = field(default_factory=EstimateSection)
    host: HostSection = field(default_factory=HostSection)
    display: DisplaySection = field(default_factory=DisplaySection)
    repos: tuple[RepoConfig, ...] = ()
    presets: tuple[Preset, ...] = ()
    notify: tuple[NotifyRule, ...] = ()
    probes: tuple[Probe, ...] = ()
    #: `[[tools]]` — doctor 가 빠진 도구 옆에 찍는 설치 안내. `/worker/spec` 으로만 나간다
    tools: tuple[ToolHint, ...] = ()
    path: Path | None = None
    #: `include = [...]` 로 들인 파일들, 적힌 순서대로(M5o 결정 121). 경로는 펼친 절대 경로
    includes: tuple[Path, ...] = ()
    #: 프리셋 이름 → 그것을 정의한 파일. `Preset` 에 넣지 않는 이유: reload 는 프리셋을 `!=` 로
    #: 비교한다 — 같은 정의를 다른 파일로 옮긴 것이 「바뀜」으로 보이면 안 된다
    preset_sources: dict[str, Path] = field(default_factory=dict, compare=False)

    @property
    def data_dir(self) -> Path:
        raw = self.server.data_dir
        if isinstance(raw, paths.DefaultPath):
            # 기본 `data_dir` 은 처음 쓸 때 한 번 고른다 — 도는 동안 표지가 생기거나 옛 자리에
            # 파일이 생겨도 이 설정의 자리는 바뀌지 않고 레인 스레드가 `Moving` 으로 안 끝난다.
            # 필드가 아니라 그냥 속성이다(필드 목록을 읽는 쪽 · 비교 · 복사에 끼지 않는다)
            chosen = self.__dict__.get("_chosen_data_dir")
            if chosen is None:
                chosen = self.__dict__["_chosen_data_dir"] = paths.server_data_dir()
            return chosen
        return Path(raw).expanduser()

    @property
    def shelf_dir(self) -> Path:
        """보관함 폴더(M5p §3.1). 비워 두면 `data_dir` 을 따라간다(환경 변수로 바꾼 것까지)."""
        if self.server.shelf_dir:
            return Path(self.server.shelf_dir).expanduser()
        return self.data_dir / "shelf"

    @property
    def shelf_max_bytes(self) -> int:
        return self.server.shelf_max_bytes

    @property
    def shelf_stale_days(self) -> int:
        return self.server.shelf_stale_days

    @property
    def shelf_delete_days(self) -> int:
        return self.server.shelf_delete_days

    @property
    def shelf_enabled(self) -> bool:
        """새 보관을 받나. `shelf_max_bytes = 0` 이면 꺼진다.

        꺼져도 기존 항목은 그대로 보이고 받을 수 있으며 시계대로 정리된다(§3.1)."""
        return self.server.shelf_max_bytes > 0

    def preset(self, name: str) -> Preset | None:
        for p in self.presets:
            if p.name == name:
                return p
        return None

    def repo(self, name: str | None) -> RepoConfig | None:
        for r in self.repos:
            if r.name == name:
                return r
        return None


@dataclass
class ClientConfig:
    server: str = ""
    token: str = ""
    label: str = ""
    token_env: str = "RCM_TOKEN"  # 토큰을 찾은/찾을 환경변수 이름 — 안내 문구에 쓴다
    path: Path | None = None
    #: 짝짓기로 받은 서버 신원 비밀(M5t-c §4.2) — 있으면 토큰을 보내기 전에 hello 로 서버를 본다
    pair_secret: str = ""

    @property
    def wants_discovery(self) -> bool:
        """서버 주소가 없거나 `"auto"` 면 같은 네트워크에서 찾는다(M5c)."""
        return self.server.strip().lower() in ("", "auto")

    @property
    def paired(self) -> bool:
        return bool(self.pair_secret)


def advertise_enabled(section: ServerSection) -> bool:
    """mDNS 광고를 켤까 — 명시값이 있으면 그것, 없으면 bind 가 루프백이 아닐 때만."""
    if section.advertise is not None:
        return bool(section.advertise)
    return section.bind not in LOOPBACK_BINDS


def advertise_warning(section: ServerSection) -> str | None:
    """`advertise = true` 인데 bind 가 루프백이면 서버 로그 한 줄 — 명시값은 존중해 광고하지만
    다른 머신은 발견만 되고 못 붙는다(실기: `rcm discover` 에 뜨고 connection refused).
    아니면 None."""
    if advertise_enabled(section) and section.bind in LOOPBACK_BINDS:
        return (
            f'warning: advertise is on but bind = "{section.bind}" — other machines will find '
            'this server but cannot connect (set bind = "0.0.0.0" or a LAN/Tailscale IP)'
        )
    return None


#: 「아무 주소에나 묶어라」는 bind 값. 듣기에는 맞지만 링크에 넣으면 다른 기기에서 안 열린다.
ANY_BINDS = ("0.0.0.0", "::", "")


def server_base_url(section: ServerSection, *, hostname: str) -> str:
    """잡 링크의 앞부분 — 알림(`notify.py`)과 서버(`server.py`)가 같이 쓴다(M5o 결정 120).

    1. `public_url` 이 있으면 그것.
    2. `bind` 가 특정 주소면 `http://<bind>:<port>`(IPv6 는 대괄호).
    3. `bind` 가 `0.0.0.0` · `::` · 빈 값이고 mDNS 광고가 켜져 있으면
       `http://<짧은 호스트>.local:<port>` — 서버의 Responder 가 그 이름의 A 레코드에 답한다
       (`server.py` 의 `f"{host}.local."`).
    4. 그 밖이면 `http://<hostname>:<port>`.

    `0.0.0.0` · `::` 은 **어느 갈래에서도** 나오지 않는다 — 운영 알림 3,721건이 그 주소를
    실어 보냈다.
    호스트 이름을 모르면 `localhost` 다(틀릴 수는 있어도 「아무 주소」보다는 열린다).
    """
    if section.public_url:
        return section.public_url.rstrip("/")
    bind = (section.bind or "").strip()
    port = section.port
    if bind not in ANY_BINDS:
        host = f"[{bind}]" if ":" in bind and not bind.startswith("[") else bind
        return f"http://{host}:{port}"
    name = (hostname or "").strip().rstrip(".")
    if advertise_enabled(section):
        short = name.split(".")[0]
        return f"http://{short}.local:{port}" if short else f"http://localhost:{port}"
    return f"http://{name or 'localhost'}:{port}"


def shorter_log_retention(section: ServerSection) -> tuple[str, int]:
    """부피가 넘을 수 없는 천장 — 두 로그 보존 기간 중 **짧은 쪽**(키 이름과 값)."""
    keys = ("retention_days_success", "retention_days_failure")
    key = min(keys, key=lambda k: getattr(section, k))
    return key, getattr(section, key)


def effective_workspace_retention_days(section: ServerSection) -> int:
    """실제로 지켜지는 부피 보존 일수. 로그보다 길게 줘도 잡 디렉터리 청소가 함께 가져간다."""
    return min(section.workspace_retention_days, shorter_log_retention(section)[1])


def retention_warning(section: ServerSection) -> str | None:
    """부피 보존이 로그 보존보다 길면 서버 로그 한 줄. **오류가 아니다.**

    오류로 만들면 `retention_days_success = 0` 을 쓰던 설치가 **업그레이드만으로 안 뜬다** —
    그 사람은 새 키를 만진 적이 없는데 기본값(1) 때문에 걸린다(M5f 가 같은 함정을 이미 겪었다).
    대신 실제 동작을 `effective_workspace_retention_days` 로 낮추고 그 사실을 말한다.
    """
    key, ceiling = shorter_log_retention(section)
    if section.workspace_retention_days <= ceiling:
        return None
    return (
        f"warning: [server] workspace_retention_days ({section.workspace_retention_days}) is more "
        f"than {key} ({ceiling}) — a job's whole directory goes at {ceiling}d, so the workspace "
        f"cannot outlive it; using {ceiling}d"
    )


def supersede_skipped_presets(cfg: ServerConfig) -> list[str]:
    """`supersede` 를 켰지만 서버가 건너뛸 프리셋 이름(M5o §10).

    `cancel_requires_submission_token = true` 인 서버에서는 세션이 남의 잡을 그 잡의 취소
    비밀 없이 못 취소한다. supersede 는 토큰 **이름**만 보고 취소하므로 그 약속을 우회한다 —
    그래서 그 설정이 켜져 있으면 supersede 는 아무것도 취소하지 않는다. 설정 오류는 아니다
    (경고): 업그레이드만으로 서버가 안 뜨면 안 된다.
    """
    if not cfg.server.cancel_requires_submission_token:
        return []
    return [p.name for p in cfg.presets if p.supersede != SUPERSEDE_OFF]


def supersede_warnings(cfg: ServerConfig) -> list[str]:
    names = supersede_skipped_presets(cfg)
    if not names:
        return []
    return [
        f"warning: preset(s) {', '.join(names)} set supersede but [server] "
        "cancel_requires_submission_token = true — supersede is skipped (it would cancel "
        "another session's job without its cancel token)"
    ]


def admission_warnings(server: ServerSection, host: HostSection) -> list[str]:
    """게이트 상수가 서로 안 맞을 때의 **경고**(M5f §4.1). 오류가 아니다.

    오류로 만들면 **업그레이드만으로 돌던 서버가 안 뜬다** — `[host] history_samples = 2` 나
    `interval_seconds = 60` 을 쓰던 사람은 admission 키를 만진 적이 없는데 기본값 때문에 걸린다.
    게이트는 런타임에 이미 옳게 닫히므로(`no_sample`) 경고로 충분하다.
    """
    if server.admission != "load" or server.lanes < 2:
        return []
    out: list[str] = []
    if server.admission_samples > host.history_samples:
        out.append(
            f"warning: [server] admission_samples ({server.admission_samples}) is more than "
            f"[host] history_samples ({host.history_samples}) — lanes 2+ will never open"
        )
    window = server.admission_samples * host.interval_seconds
    if window > server.admission_cooldown_seconds:
        out.append(
            f"warning: [server] admission_samples * [host] interval_seconds ({window}s) exceeds "
            f"admission_cooldown_seconds ({server.admission_cooldown_seconds}s) — the two "
            "constants no longer relate"
        )
    return out


@dataclass
class WorkerConfig:
    """`rcm worker` 설정(M5b-3). 토큰은 env `RCM_WORKER_TOKEN` 또는 파일 `token` 으로만."""

    server: str = ""
    token: str = ""
    pool: str = DEFAULT_POOL
    lanes: int = 1
    name: str = ""  # 표시용. 서버가 아는 이름은 토큰 이름이다
    data_dir: str = DEFAULT_WORKER_DATA_DIR
    grace_seconds: int = 10
    keep_workspace_on_failure: bool = True
    git_fetch_timeout_seconds: int = 600
    #: 같은 망에서 여러 서버가 보일 때 고를 광고 이름(M5n §9). 비면 하나뿐일 때만 자동으로 고른다
    server_name: str = ""
    #: `any-capable` 잡을 받나(M5n §5.1). 장치 실험실처럼 전용으로 둘 머신은 false
    accept_any: bool = True
    host: HostSection = field(default_factory=HostSection)
    repos: tuple[RepoConfig, ...] = ()
    path: Path | None = None
    #: 짝짓기로 받은 서버 신원 비밀(M5t-c §4.2). 파일로만 받는다(플래그 · 환경 변수 없음)
    pair_secret: str = ""
    #: 워커 구현(M5u 결정 362, 실험). `"python"`(기본) 이나 `"rust"` — env
    #: `RCM_WORKER_IMPLEMENTATION` 이 파일보다 먼저다(토큰과 같은 우선순위)
    implementation: str = "python"
    #: `implementation = "rust"` 일 때 띄울 `rcmw` 경로(env `RCM_WORKER_RUST_BINARY` 가 먼저).
    #: PATH 는 보지 않는다 — 서비스 PATH 에 따라 다른 파일이 뜨는 길을 막는다(§4.3)
    rust_binary: str = ""
    #: 서버에서 받은 파일을 다시 받지 않으려고 두는 캐시의 한도(M11 §4.7). 기본은 4 GiB, 0 은 끔
    #: (env 키는 없다). 0 이 아니면 `TREE_CACHE_MIN_BYTES`(64 MiB) 이상이어야 한다
    tree_cache_max_bytes: int = 4 * 1024**3
    #: SSH 준비의 뒷길(M10 §4.7). 시험 · 하네스가 대역 sshd 를 가리킬 때 쓴다. 설치도 워커도
    #: `worker.toml` 에 적지 않는다 — 사람이 켠 sshd 의 값은 워커가 `sshd -G` 로 읽는다
    ssh_port: int = 22
    ssh_authorized_keys: str = ""

    @property
    def wants_discovery(self) -> bool:
        """서버 주소가 없거나 `"auto"` 면 같은 망에서 찾는다(M5n §9 — 클라이언트의 M5c 와 같다)."""
        return self.server.strip().lower() in ("", "auto")

    @property
    def paired(self) -> bool:
        return bool(self.pair_secret)

    @property
    def pair_id(self) -> str | None:
        """`pair_secret` 의 앞 32자 — 상태 파일 이름(§4.3). 짝짓지 않았으면 None."""
        return self.pair_secret.split(":", 1)[0] if self.pair_secret else None

    @property
    def data_path(self) -> Path:
        if isinstance(self.data_dir, paths.DefaultPath):
            # 처음 쓸 때 한 번 고른다(ServerConfig.data_dir 과 같다). 필드가 아니라 속성이다
            chosen = self.__dict__.get("_chosen_data_path")
            if chosen is None:
                chosen = self.__dict__["_chosen_data_path"] = paths.worker_data_dir()
            return chosen
        return Path(self.data_dir).expanduser()

    def repo(self, name: str | None) -> RepoConfig | None:
        for r in self.repos:
            if r.name == name:
                return r
        return None


# ── 도우미 ───────────────────────────────────────────────────────────────────


def _coerce_scalar(where: str, value: Any, kind: type) -> Any:
    """섹션 dataclass 의 기본값 타입으로 값을 맞춘다. 환경변수는 문자열이라 파싱이 필요하다."""
    if kind is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in {"1", "true", "yes", "on"}:
            return True
        if isinstance(value, str) and value.strip().lower() in {"0", "false", "no", "off"}:
            return False
        raise ConfigError(f"{where}: expected true/false, got {value!r}")
    if kind is int:
        if isinstance(value, bool):
            raise ConfigError(f"{where}: expected an integer, got {value!r}")
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError as e:
                raise ConfigError(f"{where}: expected an integer, got {value!r}") from e
        raise ConfigError(f"{where}: expected an integer, got {value!r}")
    if kind is float:
        if isinstance(value, bool):
            raise ConfigError(f"{where}: expected a number, got {value!r}")
        if isinstance(value, int | float):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value.strip())
            except ValueError as e:
                raise ConfigError(f"{where}: expected a number, got {value!r}") from e
        raise ConfigError(f"{where}: expected a number, got {value!r}")
    if kind is str:
        if isinstance(value, str):
            return value
        raise ConfigError(f"{where}: expected a string, got {type(value).__name__}")
    raise ConfigError(f"{where}: unsupported type {kind.__name__}")


#: 기본이 None 인 정수 키(「적지 않음」과 값을 가른다). 나머지 None 기본 키는 bool 로 읽는다
_OPTIONAL_INT_KEYS = frozenset({"disconnect_grace_seconds"})


def _kind_of(default: Any) -> type:
    """기본값의 타입. 기본 `data_dir` 의 `DefaultPath` 는 `str` 로 읽는다 — 사람이 적은 값은 기본이
    아니다."""
    return str if isinstance(default, str) else type(default)


def _apply_section(section: Any, name: str, values: dict[str, Any], origin: str) -> None:
    kinds = {f.name: _kind_of(getattr(section, f.name)) for f in fields(section)}
    for key, kind in list(kinds.items()):
        if kind is type(None):  # `bool | None`(advertise) — 값이 오면 bool 로 읽는다
            kinds[key] = int if key in _OPTIONAL_INT_KEYS else bool
    for key, value in values.items():
        if key not in kinds:
            raise ConfigError(f"[{name}] unknown key '{key}' ({origin})")
        setattr(section, key, _coerce_scalar(f"[{name}] {key} ({origin})", value, kinds[key]))


def _env_overrides(name: str, section: Any) -> dict[str, str]:
    prefix = f"{ENV_PREFIX}_{name.upper()}_"
    out: dict[str, str] = {}
    for f in fields(section):
        env_key = prefix + f.name.upper()
        if env_key in os.environ:
            out[f.name] = os.environ[env_key]
    return out


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except UnicodeDecodeError as e:
        # `tomllib.load` 은 먼저 UTF-8 로 푼다 — 그 오류는 TOMLDecodeError 가 아니다
        raise ConfigError(f"{path}: not UTF-8 (byte {e.start})") from e
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: invalid TOML: {e}") from e
    except OSError as e:
        raise ConfigError(f"{path}: cannot read: {e.strerror}") from e


def find_server_config(explicit: str | os.PathLike[str] | None) -> Path | None:
    """탐색 순서: `--config` → `$RCM_CONFIG` → `./rcm.toml` → `$XDG_CONFIG_HOME/rcm/server.toml`
    → `~/.config/rcm/server.toml`."""
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise ConfigError(f"config file not found: {p}")
        return p
    env = os.environ.get("RCM_CONFIG")
    if env:
        p = Path(env).expanduser()
        if not p.is_file():
            raise ConfigError(f"$RCM_CONFIG points to a missing file: {p}")
        return p
    for p in _candidates("server", SERVER_CONFIG_CANDIDATES):
        if p.is_file():
            return p
    return None


# ── 프리셋 ───────────────────────────────────────────────────────────────────

_PRESET_KEYS = {
    "name",
    "description",
    "argv",
    "timeout_seconds",
    "source_modes",
    "repo",
    "priority",
    "pool",
    "pools",
    "concurrency_group",
    "expected_seconds",
    "duration_key_inputs",
    "env_passthrough",
    "env",
    "requires",
    "inputs",
    "artifacts",
    "artifacts_on",
    "placement",
    "concurrency_scope",
    "checks",
    "check_ref",
    "sample",
    "supersede",
    "keep",
    "start_deadline_seconds",
    "retry",
    "local_only",
    "irreversible",
    "reuse",
    "needs",
    "trial_runs",
    "machine_choice",
    "yield_seconds",
}
#: `machine_choice` 가 받는 세 낱말(M7 결정 526 · 533). 적지 않으면 `auto` 와 같다
MACHINE_CHOICES = ("auto", "fastest", "first-free")
#: `yield_seconds` 의 위 값(초) — 한 시간을 넘게 다른 컴퓨터를 기다리는 설정은 오타다
MAX_YIELD_SECONDS = 3600
#: `[presets.needs]` 의 키(M7 결정 520~523) — 프리셋이 머신에 요구하는 것. 모두 선택이다
_NEEDS_KEYS = {"os", "disk_gb", "memory_gb", "gpu_max_percent"}
#: `needs.disk_gb` · `needs.memory_gb` 의 위 값(GiB), 약 1 PiB. 한 컴퓨터가 가질 수 없는 크기라
#: 오타이고, 판정의 `need_gb` 와 화면 글이 터무니없이 길어지지 않는다. TOML 의 `inf` · `1e400` 도
#: 이 위 값에 걸린다(`Infinity` 는 JSON 이 아니다)
NEEDS_MAX_GIB = 1_000_000
#: `needs.os` 가 가질 수 있는 값 — 호스트 표본의 `os`(`darwin` · `linux`, M5y 가 들어오면 `windows`)
_NEEDS_OS_VALUES = ("darwin", "linux", "windows")
#: `[presets.retry]` 의 키(M5s 결정 210). 값을 안 적으면 요청서의 기본값이다(75 · 600 · 12)
_RETRY_KEYS = {"on_exit", "interval_seconds", "max_attempts"}
#: 시도 수 상한 — 실수로 큰 수를 적으면 사슬이 며칠을 돈다
MAX_RETRY_ATTEMPTS = 100
#: 설정 문자열 → DB 값(M5n 결정 97). DB 값 `"capable"` 을 설정에 쓰면 오타로 본다.
_PLACEMENT_VALUES = {"pool": PLACEMENT_POOL, "any-capable": PLACEMENT_CAPABLE}
_INPUT_KEYS = {"name", "type", "choices", "default", "pattern", "description", "max_length"}


def _parse_requires(where: str, value: Any) -> tuple[str, ...]:
    """`requires` — 도구 이름 또는 절대경로만(M5j G4). 상대경로는 어느 cwd 에서 찾을지 정해져
    있지 않고, 빈 값·중복은 오타다. 절대경로는 도구 이름으로 끝나야 한다(`/opt/bin/`·`/` 처럼
    basename 이 비면 공개 이름이 경로로 물러난다 — M5l S2). 오류에 프리셋과 키 이름을 넣는다."""
    names = _str_list(where, value, allow_empty=True)
    seen: set[str] = set()
    for name in names:
        if not name.strip():
            raise ConfigError(f"{where}: entries must not be empty")
        if "/" in name and not name.startswith("/"):
            raise ConfigError(
                f"{where}: entries must be a tool name or an absolute path, got {name!r}"
            )
        if "/" in name and os.path.basename(name) in ("", ".", ".."):
            raise ConfigError(f"{where}: an absolute path must end in a tool name, got {name!r}")
        if name in seen:
            raise ConfigError(f"{where}: duplicate entry {name!r}")
        seen.add(name)
    return names


def _str_list(where: str, value: Any, *, allow_empty: bool) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where}: expected a list of strings")
    if not allow_empty and not value:
        raise ConfigError(f"{where}: must not be empty")
    return tuple(value)


def _parse_input(preset_name: str, raw: Any) -> InputSpec:
    where = f"preset '{preset_name}' inputs"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: each input must be a table")
    name = raw.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(f"{where}: input 'name' must be a short identifier, got {name!r}")
    where = f"preset '{preset_name}' input '{name}'"
    unknown = sorted(set(raw) - _INPUT_KEYS)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
    kind = raw.get("type", "string")
    if kind not in INPUT_TYPES:
        raise ConfigError(f"{where}: type must be one of {', '.join(INPUT_TYPES)}, got {kind!r}")
    choices: tuple[str, ...] = ()
    if kind == "choice":
        if "choices" not in raw:
            raise ConfigError(f"{where}: type 'choice' requires 'choices'")
        choices = _str_list(f"{where} choices", raw["choices"], allow_empty=False)
    elif "choices" in raw:
        raise ConfigError(f"{where}: 'choices' is only valid for type 'choice'")
    pattern = raw.get("pattern")
    if pattern is not None:
        if kind != "string":
            raise ConfigError(f"{where}: 'pattern' is only valid for type 'string'")
        if not isinstance(pattern, str):
            raise ConfigError(f"{where}: 'pattern' must be a string")
        try:
            re.compile(pattern)
        except re.error as e:
            raise ConfigError(f"{where}: invalid pattern: {e}") from e
    max_length = raw.get("max_length")
    if max_length is not None:
        # M15 결정 727 — string 입력의 길이 상한 선언. bool 은 int 의 하위 형이라 따로 거른다
        if isinstance(max_length, bool) or not isinstance(max_length, int):
            raise ConfigError(f"{where}: max_length must be an integer")
        if not 1 <= max_length <= MAX_DECLARED_INPUT_LENGTH:
            raise ConfigError(
                f"{where}: max_length must be between 1 and {MAX_DECLARED_INPUT_LENGTH}"
            )
        if kind != "string":
            raise ConfigError(f"{where}: 'max_length' is only valid for type 'string'")
    default = raw.get("default")
    if default is not None:
        expected = {"string": str, "choice": str, "bool": bool, "int": int}[kind]
        if isinstance(default, bool) and expected is not bool:
            raise ConfigError(f"{where}: default must be a {expected.__name__}")
        if not isinstance(default, expected):
            raise ConfigError(f"{where}: default must be a {expected.__name__}")
        if kind == "choice" and default not in choices:
            raise ConfigError(f"{where}: default {default!r} is not in choices")
        if max_length is not None and isinstance(default, str) and len(default) > max_length:
            raise ConfigError(f"{where}: default is longer than max_length {max_length}")
    description = raw.get("description", "")
    if not isinstance(description, str):
        raise ConfigError(f"{where}: description must be a string")
    return InputSpec(
        name=name,
        type=kind,
        choices=choices,
        default=default,
        pattern=pattern,
        description=description,
        max_length=max_length,
    )


def _check_input_lengths(where: str, inputs: tuple[InputSpec, ...], dki: Sequence[str]) -> None:
    """`max_length` 를 선언한 프리셋의 입력 길이 검사(M15 결정 728 · 730).

    ① `duration_key_inputs` 는 256 을 넘는 입력을 가리킬 수 없다(키가 길이 제한 없는 값이 된다).
    ② 하나라도 선언했으면 입력 길이의 합이 4096 이하여야 한다 — 요청 본문 한도(64 KiB)에서
    최악의 본문이 넘치지 않게. 선언 없는 입력은 오늘의 상한으로 센다(`LONG_INPUTS` 는 65536).
    """
    by_name = {i.name: i for i in inputs}
    for k in dki:
        declared_length = by_name[k].max_length or 0
        if declared_length > MAX_INPUT_LENGTH:  # mutcheck: m15-duration-key-long-input-allowed
            raise ConfigError(
                f"{where}: duration_key_inputs refers to input '{k}' with max_length "
                f"{declared_length}, more than {MAX_INPUT_LENGTH}"
            )
    if not any(i.max_length is not None for i in inputs):
        return
    total = 0
    for spec in inputs:
        if spec.type in ("bool", "int"):
            continue
        if spec.type == "choice":
            total += max(len(c) for c in spec.choices)
        elif spec.max_length is not None:
            total += spec.max_length
        elif spec.name not in LONG_INPUTS:
            total += MAX_INPUT_LENGTH  # mutcheck: m15-input-total-undeclared-uncounted
        else:
            total += MAX_LONG_INPUT_LENGTH  # mutcheck: m15-input-total-long-input-as-256
    if total > MAX_DECLARED_INPUT_LENGTH:  # mutcheck: m15-input-total-unchecked
        raise ConfigError(
            f"{where}: its inputs may add up to {total} characters, more than "
            f"{MAX_DECLARED_INPUT_LENGTH} (an input without max_length counts {MAX_INPUT_LENGTH}, "
            f"listing_json {MAX_LONG_INPUT_LENGTH})"
        )


def parse_priority(value: Any, where: str) -> int:
    """`"high"|"normal"|"low"` → 1·0·-1. 숫자·대문자·다른 말은 키 이름을 찍고 실패."""
    if isinstance(value, str) and value in PRIORITY_NAMES:
        return PRIORITY_NAMES[value]
    raise ConfigError(f'{where}: priority must be "low", "normal" or "high", got {value!r}')


_NOTIFY_KEYS = {"name", "on", "presets", "argv", "url", "timeout_seconds"}


def parse_notify(raw: Any) -> NotifyRule:
    """`[[notify]]` 하나. argv 와 url 중 정확히 하나. 오류에 규칙 이름을 넣는다."""
    if not isinstance(raw, dict):
        raise ConfigError("[[notify]]: each rule must be a table")
    name = raw.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(f"[[notify]]: 'name' must be a short identifier, got {name!r}")
    where = f"notify '{name}'"
    unknown = sorted(set(raw) - _NOTIFY_KEYS)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
    on_raw = raw.get("on")
    if on_raw is None:
        # 기본은 잡 끝 알림뿐이다 — `irreversible_hold` 는 적은 규칙만 받는다(M5t-b 결정 339-e 6차)
        on = frozenset(NOTIFY_DEFAULT_STATES)  # mutcheck: hold-notify-default-on
    else:
        on_list = _str_list(f"{where} on", on_raw, allow_empty=False)
        bad = [st for st in on_list if st not in TERMINAL_STATES and st != NOTIFY_ON_HOLD]
        if bad:
            raise ConfigError(f"{where}: on must be terminal states or {NOTIFY_ON_HOLD}, got {bad}")
        on = frozenset(on_list)
    presets_raw = raw.get("presets")
    presets = (
        None
        if presets_raw is None
        else frozenset(_str_list(f"{where} presets", presets_raw, allow_empty=False))
    )
    argv_raw = raw.get("argv")
    url = raw.get("url")
    if (argv_raw is None) == (url is None):
        raise ConfigError(f"{where}: exactly one of argv or url is required")
    argv = None if argv_raw is None else _str_list(f"{where} argv", argv_raw, allow_empty=False)
    if url is not None and (
        not isinstance(url, str) or not url.startswith(("http://", "https://"))
    ):
        raise ConfigError(f"{where}: url must start with http:// or https://")
    timeout = raw.get("timeout_seconds", 30)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout < 1:
        raise ConfigError(f"{where}: timeout_seconds must be an integer >= 1")
    return NotifyRule(
        name=name,
        on=on,
        presets=presets,
        argv=None if argv is None else tuple(argv),
        url=url,
        timeout_seconds=timeout,
    )


def parse_preset(raw: Any) -> Preset:
    """`[[presets]]` 테이블 하나를 검증해 Preset 으로. 오류에 프리셋·키 이름을 넣는다."""
    if not isinstance(raw, dict):
        raise ConfigError("[[presets]]: each preset must be a table")
    name = raw.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(f"[[presets]]: 'name' must be a short identifier, got {name!r}")
    where = f"preset '{name}'"
    unknown = sorted(set(raw) - _PRESET_KEYS)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
    if "argv" not in raw:
        raise ConfigError(f"{where}: 'argv' is required")
    argv = _str_list(f"{where} argv", raw["argv"], allow_empty=False)
    defaults = Preset(name=name, argv=argv)
    timeout = raw.get("timeout_seconds", defaults.timeout_seconds)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
        raise ConfigError(f"{where}: timeout_seconds must be a positive integer")
    modes = tuple(raw.get("source_modes", list(defaults.source_modes)))
    modes = _str_list(f"{where} source_modes", list(modes), allow_empty=False)
    bad = [m for m in modes if m not in SOURCE_MODES]
    if bad:
        raise ConfigError(f"{where}: source_modes must be from {SOURCE_MODES}, got {bad}")
    repo = raw.get("repo", "")
    if not isinstance(repo, str):
        raise ConfigError(f"{where}: repo must be a string")
    if repo and "git_ref" not in modes:
        raise ConfigError(f"{where}: repo is only valid with source_modes git_ref")
    group = raw.get("concurrency_group", "")
    if not isinstance(group, str):
        raise ConfigError(f"{where}: concurrency_group must be a string")
    priority = parse_priority(raw.get("priority", "normal"), where)
    pool = raw.get("pool", "default")
    if not isinstance(pool, str) or not _NAME_RE.match(pool):
        raise ConfigError(f"{where}: pool must be a short identifier, got {pool!r}")
    pools = _str_list(f"{where} pools", raw.get("pools", []), allow_empty=True)
    for extra in pools:
        if not _NAME_RE.match(extra):
            raise ConfigError(f"{where}: pools entries must be short identifiers, got {extra!r}")
    expected = raw.get("expected_seconds")
    if expected is not None and (
        isinstance(expected, bool) or not isinstance(expected, int) or expected <= 0
    ):
        raise ConfigError(f"{where}: expected_seconds must be a positive integer")
    inputs = tuple(_parse_input(name, i) for i in raw.get("inputs", []))
    names = [i.name for i in inputs]
    if len(names) != len(set(names)):
        raise ConfigError(f"{where}: duplicate input names")
    dki = _str_list(
        f"{where} duration_key_inputs", raw.get("duration_key_inputs", []), allow_empty=True
    )
    for k in dki:
        if k not in names:
            raise ConfigError(f"{where}: duration_key_inputs refers to unknown input '{k}'")
    _check_input_lengths(where, inputs, dki)
    passthrough = _str_list(
        f"{where} env_passthrough",
        raw.get("env_passthrough", list(defaults.env_passthrough)),
        allow_empty=True,
    )
    env = raw.get("env", {})
    if not isinstance(env, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in env.items()
    ):
        raise ConfigError(f"{where}: env must be a table of string values")
    requires = _parse_requires(f"{where} requires", raw.get("requires", []))
    description = raw.get("description", "")
    if not isinstance(description, str):
        raise ConfigError(f"{where}: description must be a string")
    try:
        globs = validate_globs(raw.get("artifacts", []))
    except PolicyError as e:
        raise ConfigError(f"{where}: artifacts: {e}") from e
    except TypeError as e:
        raise ConfigError(f"{where}: artifacts must be a list of glob strings") from e
    collect_on = raw.get("artifacts_on", COLLECT_ALWAYS)
    if collect_on not in COLLECT_ON:
        raise ConfigError(f"{where}: artifacts_on must be 'always' or 'failure'")
    if collect_on != COLLECT_ALWAYS and not globs:
        # 글롭이 없으면 아무것도 안 모은다 — 조건만 적어 둔 설정은 「모으고 있다」는 오해다
        raise ConfigError(f"{where}: artifacts_on needs artifacts globs to collect")
    # M7 PR7(결정 548): 배치를 하나도 적지 않았으면 rcm 이 고른다. 사람이 한 줄이라도 적었으면 그
    # 선택이다(`pool = "default"` 도 선택이다). 판정은 아래 `local_only` · `irreversible` · 그룹까지
    # 본 뒤에 한다
    placement_written = any(k in raw for k in ("placement", "pool", "pools"))
    placement_raw = raw.get("placement", "pool")
    if not isinstance(placement_raw, str) or placement_raw not in _PLACEMENT_VALUES:
        raise ConfigError(
            f'{where}: placement must be "pool" or "any-capable", got {placement_raw!r}'
        )
    scope = raw.get("concurrency_scope", SCOPE_POOL)
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ConfigError(
            f"{where}: concurrency_scope must be one of {', '.join(SCOPES)}, got {scope!r}"
        )
    checks = _str_list(f"{where} checks", raw.get("checks", []), allow_empty=True)
    if len(checks) != len(set(checks)):
        dupes = sorted({c for c in checks if checks.count(c) > 1})
        raise ConfigError(f"{where}: checks has a duplicate entry: {', '.join(dupes)}")
    check_ref = raw.get("check_ref", "HEAD")
    if not isinstance(check_ref, str) or not check_ref.strip():
        raise ConfigError(f"{where}: check_ref must be a non-empty string (a ref or HEAD)")
    sample = raw.get("sample")
    if sample is not None and not isinstance(sample, bool):
        raise ConfigError(f"{where}: sample must be true or false")
    keep = raw.get("keep", False)
    if not isinstance(keep, bool):
        raise ConfigError(f"{where}: keep must be true or false")
    if keep and not globs:
        # 보관할 묶음이 없다 — 「보관하고 있다」는 오해만 남는다(M5p §3.2)
        raise ConfigError(f"{where}: keep needs artifacts (declare the artifacts globs to keep)")
    supersede = raw.get("supersede", SUPERSEDE_OFF)
    if not isinstance(supersede, str) or supersede not in SUPERSEDE_MODES:
        raise ConfigError(
            f'{where}: supersede must be "off", "waiting" or "all", got {supersede!r}'
        )
    start_deadline = raw.get("start_deadline_seconds")
    if start_deadline is not None and (
        isinstance(start_deadline, bool)
        or not isinstance(start_deadline, int)
        or start_deadline < 1
    ):
        raise ConfigError(f"{where}: start_deadline_seconds must be a positive integer")
    retry = _parse_retry(where, raw.get("retry"), modes)
    needs = _parse_needs(where, raw.get("needs"))
    trial_runs = raw.get("trial_runs")
    if trial_runs is not None and (
        isinstance(trial_runs, bool)
        or not isinstance(trial_runs, int)
        or not 0 <= trial_runs <= MAX_TRIAL_RUNS
    ):
        raise ConfigError(
            f"{where}: trial_runs must be a whole number from 0 to {MAX_TRIAL_RUNS} "
            "(how many equal trial runs a computer needs; 0 = trust it without proof)"
        )
    local_only = raw.get("local_only", False)
    if not isinstance(local_only, bool):
        raise ConfigError(f"{where}: local_only must be true or false")
    machine_choice = raw.get("machine_choice")
    if machine_choice is not None and machine_choice not in MACHINE_CHOICES:
        raise ConfigError(
            f'{where}: machine_choice must be "auto", "fastest" or "first-free", '
            f"got {machine_choice!r}"
        )
    if machine_choice == "fastest" and _PLACEMENT_VALUES[placement_raw] != PLACEMENT_CAPABLE:
        raise ConfigError(
            f'{where}: machine_choice = "fastest" needs placement = "any-capable" — a pool '
            "preset runs where it was sent"
        )
    if machine_choice == "fastest" and local_only:
        raise ConfigError(
            f'{where}: machine_choice = "fastest" conflicts with local_only — a local_only '
            "preset has only the server's own computer to choose from"
        )
    yield_seconds = raw.get("yield_seconds")
    if yield_seconds is not None and (
        isinstance(yield_seconds, bool)
        or not isinstance(yield_seconds, int)
        or not 0 <= yield_seconds <= MAX_YIELD_SECONDS
    ):
        raise ConfigError(
            f"{where}: yield_seconds must be a whole number from 0 to {MAX_YIELD_SECONDS} "
            "(how long to wait for a faster computer; 0 = do not wait)"
        )
    if local_only and _PLACEMENT_VALUES[placement_raw] == PLACEMENT_POOL and pool != DEFAULT_POOL:
        # 로컬 레인은 기본 풀만 집는다 — 다른 풀에 묶인 로컬 전용 프리셋은 아무도 못 돌린다
        # (M5t-a 결정 254). `pools` 의 다른 풀은 막지 않는다 — 그 풀로 낸 제출이 409 다
        raise ConfigError(
            f'{where}: local_only needs pool = "{DEFAULT_POOL}" — the server\'s local lanes take '
            f"only the {DEFAULT_POOL} pool, not {pool!r}"
        )
    reuse = raw.get("reuse")
    if reuse is not None and not isinstance(reuse, bool):
        raise ConfigError(f"{where}: reuse must be true or false")
    irreversible = raw.get("irreversible", False)
    if not isinstance(irreversible, bool):
        raise ConfigError(f"{where}: irreversible must be true or false")
    if irreversible and retry is not None:  # mutcheck: irreversible-retry-accepted
        # 재시도는 명령을 다시 돌린다 — 재시도 종료 코드면 그룹이 사라진 채 retried 로 닫히고 또
        # 돈다(P6 GAP4, 메인 세션 결정). 새 키라 기존 설정에는 이 조합이 없다
        raise ConfigError(
            f"{where}: irreversible presets cannot have [retry] — a retry runs the command again"
        )
    synthetic = False
    if irreversible and not group:  # mutcheck: synthetic-group-missing
        # 홀드할 그룹이 없으면 안전이 설정의 빈칸에 기댄다 — rcm 이 고정 그룹을 채운다(결정 330 ·
        # 5차 (a)). 범위는 가장 넓은 global 이다. 다른 범위를 원하면 사람이 그룹을 적는다
        group, scope, synthetic = f"irreversible:{name}", SCOPE_GLOBAL, True
    # 자동 프리셋(§4.9): 아무 배치도 적지 않았고, 로컬 전용도 되돌릴 수 없는 일도 아니고,
    # 그룹이 없거나 그 범위가 `pool` 이 아니다. 범위 `pool` 그룹은 `any-capable` 이 되면
    # 집은 쪽의 풀마다 따로 세어 하나씩 돌던 묶음이 겹친다(F80)
    auto = (
        not placement_written
        and not local_only
        and not irreversible
        and (not group or scope != SCOPE_POOL)
    )
    placement = PLACEMENT_CAPABLE if auto else _PLACEMENT_VALUES[placement_raw]
    return Preset(
        name=name,
        argv=argv,
        description=description,
        timeout_seconds=timeout,
        source_modes=modes,
        repo=repo,
        priority=priority,
        pool=pool,
        pools=tuple(pools),
        concurrency_group=group or None,
        expected_seconds=expected,
        duration_key_inputs=dki,
        env_passthrough=passthrough,
        artifacts=globs,
        artifacts_on=collect_on,
        env=dict(env),
        requires=requires,
        inputs=inputs,
        placement=placement,
        auto=auto,
        concurrency_scope=scope,
        checks=checks,
        check_ref=check_ref,
        sample=sample,
        supersede=supersede,
        keep=keep,
        start_deadline_seconds=start_deadline,
        retry=retry,
        local_only=local_only,
        irreversible=irreversible,
        group_synthetic=synthetic,
        reuse=reuse,
        needs=needs,
        trial_runs=trial_runs,
        machine_choice=machine_choice,
        yield_seconds=yield_seconds,
    )


def _parse_needs(where: str, raw: Any) -> Needs:
    """`[presets.needs]` → `Needs`(M7 결정 520~523). 표가 없으면 빈 `Needs`(요구 없음). 적은 키는
    모양을 엄격히 본다 — 문자열 `"50"` · 불리언 · 0 이하는 오타이고 조용히 「요구 없음」이 되면 거짓
    통과다."""
    if raw is None:
        return Needs()
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: needs must be a table ([presets.needs])")
    unknown = sorted(set(raw) - _NEEDS_KEYS)
    if unknown:
        raise ConfigError(f"{where}: needs: unknown key(s): {', '.join(unknown)}")
    os_names: tuple[str, ...] = ()
    if "os" in raw:
        listed = raw["os"]
        if (
            not isinstance(listed, list)
            or not listed
            or not all(isinstance(v, str) and v in _NEEDS_OS_VALUES for v in listed)
        ):
            raise ConfigError(
                f"{where}: needs.os must be a non-empty list from {', '.join(_NEEDS_OS_VALUES)}"
            )
        os_names = tuple(dict.fromkeys(listed))

    def number(key: str, low: float, high: float | None, *, open_low: bool) -> float | None:
        if key not in raw:
            return None
        value = raw[key]
        ok = isinstance(value, int | float) and not isinstance(value, bool) and value == value
        ok = ok and (value > low if open_low else value >= low)
        ok = ok and (high is None or value <= high)
        if not ok:
            span = (
                f"a number above {low:g}"
                if open_low and high is None
                else f"a number from {low:g} to {high:g}"
            )
            raise ConfigError(f"{where}: needs.{key} must be {span}")
        return value  # type: ignore[no-any-return]

    return Needs(
        os=os_names,
        disk_gb=number("disk_gb", 0, NEEDS_MAX_GIB, open_low=True),
        memory_gb=number("memory_gb", 0, NEEDS_MAX_GIB, open_low=True),
        gpu_max_percent=number("gpu_max_percent", 0, 100, open_low=False),
    )


def _parse_retry(where: str, raw: Any, modes: Sequence[str]) -> RetryPolicy | None:
    """`[presets.retry]` → 얼릴 반복 정책(M5s 결정 210 · 211). 표가 없으면 None — 반복하지 않는다.

    git_ref 만 받는 프리셋에만 허용한다. tree 스냅샷을 시도마다 복사하지 않으려는 것이다(결정
    211) — 다음 시도는 같은 sha 를 다시 받는다."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: retry must be a table ([presets.retry])")
    unknown = sorted(set(raw) - _RETRY_KEYS)
    if unknown:
        raise ConfigError(f"{where}: retry: unknown key(s): {', '.join(unknown)}")
    if list(modes) != [MODE_GIT_REF]:
        raise ConfigError(
            f'{where}: retry needs source_modes = ["git_ref"] — a retried attempt fetches the '
            "same commit again; a tree snapshot is not kept for it"
        )
    defaults = RetryPolicy()

    def whole(key: str, low: int, high: int) -> int:
        value = raw.get(key, getattr(defaults, key))
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ConfigError(f"{where}: retry.{key} must be an integer from {low} to {high}")
        return value

    return RetryPolicy(
        on_exit=whole("on_exit", 1, 255),
        interval_seconds=whole("interval_seconds", 1, 7 * 24 * 3600),
        max_attempts=whole("max_attempts", 2, MAX_RETRY_ATTEMPTS),
    )


# ── 프로브 (M5n §4.1) ────────────────────────────────────────────────────────

_PROBE_KEYS = {"name", "argv", "timeout_seconds"}
_PROBE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MAX_PROBES = 64
PROBE_TIMEOUT_MAX = 60


def parse_probes(raw: Any, origin: str = "config") -> tuple[Probe, ...]:
    """`[[probes]]` 배열 → Probe 들. 오류에 프로브 이름과 키 이름을 넣는다."""
    if not isinstance(raw, list):
        raise ConfigError(f"{origin}: [[probes]] must be an array of tables")
    if len(raw) > MAX_PROBES:
        raise ConfigError(f"[[probes]]: at most {MAX_PROBES} probes, got {len(raw)}")
    out: list[Probe] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ConfigError("[[probes]]: each probe must be a table")
        name = item.get("name")
        if not isinstance(name, str) or not _PROBE_NAME_RE.match(name):
            raise ConfigError(
                "[[probes]]: 'name' must be lowercase letters, digits, - or _ "
                f"(32 characters at most), got {name!r}"
            )
        where = f"probe '{name}'"
        unknown = sorted(set(item) - _PROBE_KEYS)
        if unknown:
            raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
        if "argv" not in item:
            raise ConfigError(f"{where}: 'argv' is required")
        argv = _str_list(f"{where} argv", item["argv"], allow_empty=False)
        timeout = item.get("timeout_seconds", 10)
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, int)
            or not 1 <= timeout <= PROBE_TIMEOUT_MAX
        ):
            raise ConfigError(
                f"{where}: timeout_seconds must be an integer from 1 to {PROBE_TIMEOUT_MAX}"
            )
        out.append(Probe(name=name, argv=argv, timeout_seconds=timeout))
    names = [p.name for p in out]
    if len(names) != len(set(names)):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise ConfigError(f"[[probes]]: duplicate probe name(s): {', '.join(dupes)}")
    return tuple(out)


#: `[tools.install]` 의 키 — OS 계열 셋과 대체값. 패키지 관리자별 키는 아직 두지 않는다(§4.5).
#: `windows` 는 M17 이 더했다(결정 775, 결정 470 을 넓힌다) — 값의 모양은 `darwin` · `linux` 와 같다
TOOL_OS_KEYS = ("darwin", "linux", "windows", "any")
_TOOL_KEYS = frozenset(
    {
        "name",
        "docs",
        "install",
        "install_argv",
        "install_admin",
        "version_probe",
        "version_capture",
        "bin_dirs",
    }
)
TOOL_TEXT_MAX = 300
#: 한 도구의 한 OS 에 둘 수 있는 단계 수와 한 단계의 낱말 수(M8 §4.4)
TOOL_STEPS_MAX = 8
TOOL_STEP_WORDS_MAX = 32
VERSION_CAPTURE_MAX = 120
#: 한 패턴이 가질 수 있는, 많이 도는 바뀌는 반복(`+` `*` `{m,n}`; `?` 는 아래에서 따로 센다)과
#: 갈래의 수. 늘어서도 차수만큼 느려진다
VERSION_CAPTURE_CHANGING_MAX = 3
#: `?`(많아야 한 번)는 값싸서 따로 센다
VERSION_CAPTURE_OPTIONAL_MAX = 3
#: 끝이 있는 반복의 위 값. 겹친 고정 횟수는 곱이 이 값을 넘지 못한다
VERSION_CAPTURE_REPEAT_MAX = 300
#: `{version}` 자리에 들어갈 값의 꼴 — 맨 앞의 `-` 와 공백을 막는다(M8 §4.4, IN91)
TOOL_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,31}$")
VERSION_PLACEHOLDER = "{version}"
#: 한 단계의 맨 앞에 둘 수 없는 프로그램 — 권한 올리기 · 셸 · 환경을 바꿔 돌리기 · 스크립트 해석기.
#: `python*` 도 같다. 설정이 기술하는 프로그램은 `described` 로 따로 막는다(F114)
STEP_REFUSED_PROGRAMS = frozenset(
    {
        "sudo",
        "su",
        "doas",
        "pkexec",
        "sh",
        "bash",
        "zsh",
        "dash",
        "ksh",
        "fish",
        "csh",
        "tcsh",
        "env",
        "osascript",
        "perl",
        "ruby",
        # 다른 프로그램을 대신 띄우는 것 — 앞의 목록을 우회하는 길이다(검토 1라운드, 명세보다 넓다)
        "busybox",
        "nohup",
        "nice",
        "xargs",
        "time",
        "timeout",
        "stdbuf",
        "setsid",
    }
) | frozenset(
    # 검토 2라운드(N12): 다른 프로그램을 띄우는 것 · 셸 · 해석기가 더 있다. 이름 목록으로 다 막지는
    # 못한다 — 이 설정은 서버 주인이 쓰는 것이고 그 신뢰가 바탕이다(docs/configuration.md)
    "arch xcrun caffeinate script ssh ash mksh pwsh php nodejs gtimeout gnice chroot ionice".split()
)
#: 판 번호가 붙은 `python*` · `pypy*` 는 앞부분만 보고 막는다
STEP_REFUSED_PREFIXES = ("python", "pypy")
#: `perl5.34` · `ruby3.2` · `php8.2` 는 이름과 숫자 판만 막는다(`ruby-build` · `perlbrew` 는 통과)
STEP_VERSIONED_INTERPRETERS = re.compile(r"^(perl|ruby|php)[0-9.]*$")
#: `tar` 가 다른 프로그램을 돌리게 하는 옵션
STEP_TAR_PROGRAM_FLAGS = (
    "--to-command",
    "--use-compress-program",
    "--checkpoint-action",
    "--rsh-command",
    "--info-script",
    "--new-volume-script",
)
#: 명령줄에 준 코드를 바로 돌리는 플래그 — 설정이 기술하지 않는 해석기까지 막는다.
#: `--eval=…` · `--command=…` 꼴도 같다
STEP_CODE_FLAGS = frozenset({"-c", "-e", "-E", "--eval", "--command"})
STEP_CODE_FLAG_PREFIXES = ("--eval=", "--command=")
#: 도구 이름의 길이 상한 — doctor 가 서버가 준 이름을 자르는 길이와 같다
TOOL_NAME_MAX = 64


def _tool_text(where: str, value: Any) -> str:
    """한 줄 문자열, 300자 이하, 제어문자 없음 — 워커가 그대로 터미널에 찍는 글이다. 거절하는
    글자는 doctor 가 찍기 전에 지우는 글자와 같다(`core/progress.clean_line`: C0 · C1 제어문자, 줄 ·
    문단 구분자, bidi 제어, 폭 없는 글자 — P6 GAP X-bidi). 위치는 가리지 않는다. `clean_line` 은
    끝에서 `str.strip()` 을 하는데 그것은 `\r` · `\n` · `\t` · U+2028 같은 제어 글자도 지운다 —
    그래서 값의 앞뒤에 보통 글자를 하나씩 붙여 견준다. 그러면 앞뒤의 제어 글자도 가운데처럼
    걸리고, 앞뒤의 공백은 전처럼 받아들인다(batch 10 재확인 X-bidi)."""
    from remote_ci_monitor.core.progress import clean_line

    if not isinstance(value, str):
        raise ConfigError(f"{where} must be a string")
    fenced = f"|{value}|"
    if clean_line(fenced) != fenced:
        raise ConfigError(
            f"{where} has a control character (one line of text, no escapes or bidi controls)"
        )
    if len(value) > TOOL_TEXT_MAX:
        raise ConfigError(f"{where} is longer than {TOOL_TEXT_MAX} characters")
    return value


def parse_tools(raw: Any, origin: str = "config") -> tuple[ToolHint, ...]:
    """`[[tools]]` 배열 → ToolHint 들. 같은 이름 두 번 · 모르는 OS 키 · 제어문자 · 300자 초과는
    기동 실패다(M5t-a §4.5 「설치 안내」 · TD9)."""
    if not isinstance(raw, list):
        raise ConfigError(f"{origin}: [[tools]] must be an array of tables")
    out: list[ToolHint] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ConfigError("[[tools]]: each entry must be a table")
        name = item.get("name")
        # 앞뒤 공백 · 64자 초과는 거절한다 — doctor 는 서버가 준 이름을 strip 하고 64자로 잘라
        # `requires` 의 이름과 맞추므로, 그런 이름의 안내는 어디에도 나오지 않는다
        if (
            not isinstance(name, str)
            or not name.strip()
            or name != name.strip()
            or len(name) > TOOL_NAME_MAX
            or "/" in name
        ):
            raise ConfigError(
                f"[[tools]]: 'name' must be a tool name (the basename in requires or a probe's "
                f"argv[0], no surrounding spaces, at most {TOOL_NAME_MAX} characters), "
                f"got {name!r}"
            )
        where = f"[[tools]] '{name}'"
        _tool_text(f"{where} name", name)
        unknown = sorted(set(item) - _TOOL_KEYS)
        if unknown:
            raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
        docs = _tool_text(f"{where} docs", item.get("docs", ""))
        install = item.get("install", {})
        if not isinstance(install, dict):
            raise ConfigError(f"{where}: install must be a table of {', '.join(TOOL_OS_KEYS)}")
        bad = sorted(set(install) - set(TOOL_OS_KEYS))
        if bad:
            raise ConfigError(
                f"{where}: unknown install key(s): {', '.join(bad)} (use {', '.join(TOOL_OS_KEYS)})"
            )
        texts = {k: _tool_text(f"{where} install.{k}", v) for k, v in install.items()}
        out.append(
            ToolHint(
                name=name,
                docs=docs,
                install=texts,
                install_argv=_parse_install_argv(where, item.get("install_argv", {})),
                install_admin=_parse_install_admin(where, item.get("install_admin", [])),
                version_probe=_parse_version_probe(where, item.get("version_probe")),
                version_capture=_parse_version_capture(where, item.get("version_capture")),
                bin_dirs=_parse_bin_dirs(where, item.get("bin_dirs", {})),
            )
        )
    names = [t.name for t in out]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ConfigError(f"[[tools]]: {', '.join(dupes)} named twice")
    return tuple(out)


def reuse_warnings(cfg: ServerConfig) -> list[str]:
    """`reuse = true` 를 적었는데 재사용에서 늘 빠지는 프리셋(M11 결정 631) — 기동 · reload 경고 줄.

    적지 않은 프리셋에는 경고가 없다(빼기는 규칙이지 오타를 덮는 기본값이 아니다). `reuse = true`
    가 「기본으로 빠짐」(git_ref · 공유 자원 그룹)을 켠 경우도 경고가 아니다 — 뜻대로 먹은 것이다.
    """
    from remote_ci_monitor.core.reuse import reuse_exclusion

    out: list[str] = []
    for p in cfg.presets:
        if p.reuse is not True:
            continue
        word = reuse_exclusion(p, cfg, p.source_modes[0])
        if word is not None:
            out.append(f"preset '{p.name}': reuse = true has no effect ({word})")
    return out


def _step_text_problem(value: str) -> str | None:
    """한 낱말의 글 규칙 — `_tool_text` 와 같고, 서식 글자(범주 Cf: bidi 표시 · 폭 없는 표시)도
    막는다. 거절하는 이유 하나를 돌려준다."""
    from remote_ci_monitor.core.progress import clean_line

    edged = f"|{value}|"
    if clean_line(edged) != edged or any(unicodedata.category(c) in ("Cc", "Cf") for c in value):
        return "has a control character (one line of text, no escapes or bidi controls)"
    if len(value) > TOOL_TEXT_MAX:
        return f"is longer than {TOOL_TEXT_MAX} characters"
    return None


def described_programs(tool_names: Sequence[str], probe_programs: Sequence[str]) -> frozenset[str]:
    """설정이 이미 기술하는 프로그램의 이름 — `[[tools]]` 의 이름들과 모든 `[[probes]]` 의
    `argv[0]` 의 basename. 한 단계는 이 프로그램을 맨 앞에 둘 수 없다(F114). 서버는 자기 설정에서,
    서브는 받은 `/worker/spec` 에서 같은 함수로 모은다."""
    return frozenset(tool_names) | {os.path.basename(p) for p in probe_programs if p}


def tool_argv_problem(argv: Any, described: frozenset[str]) -> str | None:
    """한 단계(argv 하나)가 규칙을 어기면 그 이유 한 줄, 아니면 None(M8 §4.4 · IN94).

    서버가 기동할 때, 서브가 받은 명세를 다시 볼 때, 그리고 `{version}` 을 채운 뒤에 같은 함수를
    부른다. 규칙: 낱말 1~32 개 · 모두 한 줄 글(제어 · 서식 글자 없음) · 자리표는 `{version}` 뿐 ·
    `argv[0]` 은 맨 이름이거나 절대 경로이고 그 basename 이 권한 올리기 · 셸 · `env` · 해석기가
    아니며 `described` 에 없다 · `argv[1]` 이 명령줄 코드 플래그가 아니다."""
    if not isinstance(argv, (list, tuple)) or not argv:
        return "a step is a list of 1 to 32 strings"
    if len(argv) > TOOL_STEP_WORDS_MAX:
        return f"a step has at most {TOOL_STEP_WORDS_MAX} strings, got {len(argv)}"
    for i, word in enumerate(argv):
        if not isinstance(word, str):
            return f"argv[{i}] is not a string"
        problem = _step_text_problem(word)
        if problem:
            return f"argv[{i}] {problem}"
        rest = word.replace(VERSION_PLACEHOLDER, "")
        if "{" in rest or "}" in rest:
            return f"argv[{i}] {word!r} holds a placeholder other than {VERSION_PLACEHOLDER}"
    program = argv[0]
    if not program.strip():
        return "argv[0] is empty"
    if "{" in program:
        return f"argv[0] must not hold a placeholder, got {program!r}"
    if "/" in program and not program.startswith("/"):
        return f"argv[0] must be a bare name or an absolute path, got {program!r}"
    name = os.path.basename(program)
    if not name:
        return f"argv[0] must name a program, got {program!r}"
    # 대소문자를 가리지 않는다: macOS 의 볼륨은 보통 가리지 않아 `/bin/BASH` 도 진짜 bash 를 연다.
    # `casefold` 라서 `ſudo`(U+017F)도 `sudo` 로 접힌다
    folded = name.casefold()
    if (
        folded in STEP_REFUSED_PROGRAMS
        or folded.startswith(STEP_REFUSED_PREFIXES)
        or STEP_VERSIONED_INTERPRETERS.match(folded)
    ):
        return (
            f"argv[0] {name!r} is a program a step may not run (privilege, shell, env, "
            "wrapper or interpreter)"
        )
    if folded in {d.casefold() for d in described}:
        return (
            f"argv[0] {name!r} is a tool or probe program this config describes — a step may "
            "not run it"
        )
    if folded == "tar" and any(w.casefold().startswith(STEP_TAR_PROGRAM_FLAGS) for w in argv[1:]):
        return "a tar step may not run a program (--to-command and the like)"
    if len(argv) > 1:
        flag = argv[1].casefold()
        if argv[1] in STEP_CODE_FLAGS or flag.startswith(STEP_CODE_FLAG_PREFIXES):
            return f"argv[1] {argv[1]!r} runs code given on the command line"
    return None


def version_capture_problem(pattern: Any) -> str | None:
    """`version_capture` 가 규칙을 어기면 그 이유 한 줄, 아니면 None. 서버가 기동할 때와 서브가 받은
    값을 쓰기 전에 같은 함수를 부른다. 코디네이터가 보낸 글이 서브의 doctor 를 멈추게 하지 못하게
    구조로 본다(시계로 재지 않는다). 규칙:

    - 정규식 하나: 120 자 이하, 컴파일되고, 그룹이 정확히 하나.
    - 아는 구문만: 글자 · 집합 · 묶음 · 갈래 · 반복 · 앵커 · 앞뒤 보기 · 원자 묶음. 조건 묶음과
      되돌아보기를 비롯한 나머지는 거절한다.
    - 어떤 반복 안에 바뀌는 반복(`?` 포함)이나 갈래가 있으면 거절한다(`(a+)+b` · `(aa?)+b`).
    - 많이 도는 반복(`+` `*` `{m,n}`)과 갈래는 3 개까지, `?` 는 따로 3 개까지.
    - 끝이 있는 반복의 위 값은 300 까지이고, 겹친 고정 횟수는 곱이 300 까지다.
    - 이 파이썬이 파서 상수를 못 주면(이름이 바뀜) 이 키를 거절한다."""
    if not isinstance(pattern, str) or not pattern or len(pattern) > VERSION_CAPTURE_MAX:
        return (
            f"version_capture must be a regular expression of 1 to {VERSION_CAPTURE_MAX} characters"
        )
    try:
        from re import _constants as c
        from re import _parser as p

        # 아는 구문만 통과한다. 조건 묶음(`(?(1)…)`) · 되돌아보기를 비롯한 나머지는 거절하므로
        # 파이썬에 새 구문이 생겨도 막힌 채다. 상수는 여기서 한꺼번에 읽어, 이름이 바뀐 파이썬에서는
        # 이 키를 거절한다(설정 읽기가 터지지 않는다)
        MAX_REPEAT, MIN_REPEAT, POSSESSIVE = c.MAX_REPEAT, c.MIN_REPEAT, c.POSSESSIVE_REPEAT
        MAXREPEAT, BRANCH, SUBPATTERN = c.MAXREPEAT, c.BRANCH, c.SUBPATTERN
        ASSERT, ASSERT_NOT, ATOMIC = c.ASSERT, c.ASSERT_NOT, c.ATOMIC_GROUP
        repeats = (MAX_REPEAT, MIN_REPEAT, POSSESSIVE)
        known = (
            c.LITERAL, c.NOT_LITERAL, c.IN, c.ANY, c.CATEGORY, c.AT, SUBPATTERN, BRANCH,
            ASSERT, ASSERT_NOT, ATOMIC, *repeats,
        )  # fmt: skip
        parse = p.parse
    except (ImportError, AttributeError) as e:
        return f"this Python cannot check version_capture ({e}); drop the key"

    try:
        compiled = re.compile(pattern)
        tree = parse(pattern)
    except (re.error, OverflowError, RecursionError) as e:
        # 너무 큰 반복 횟수는 `re.error` 가 아니라 `OverflowError` 로 온다
        return f"version_capture does not compile: {e}"
    if compiled.groups != 1:
        return f"version_capture must hold exactly one group, got {compiled.groups}"

    heavy = 0  # 바뀌는 반복(`+` `*` `{m,n}`)과 갈래 — 많이 돈다
    optional = 0  # `?`(많아야 한 번) — 값싸다
    problems: list[str] = []

    def walk(sub: Any, inside: bool, scale: int = 1) -> None:
        """`inside`: 어떤 반복(`{40}` 도) 안이다. 그 안의 바뀌는 반복이나 갈래는 지수다. `scale`:
        바깥의 끝이 있는 반복 횟수들의 곱 — 폭 없는 몸통은 글자를 쓰지 않아 곱만큼 돈다."""
        nonlocal heavy, optional
        for op, av in sub:
            if op not in known:
                problems.append(f"it uses syntax that is not allowed ({op})")
                return
            if op in repeats:
                lo, hi, body = av
                finite = hi != MAXREPEAT
                inner = scale * hi if finite else scale
                if finite and (
                    hi > VERSION_CAPTURE_REPEAT_MAX or inner > VERSION_CAPTURE_REPEAT_MAX
                ):
                    problems.append(
                        f"a repeat count above {VERSION_CAPTURE_REPEAT_MAX} "
                        "(nested counts multiply)"
                    )
                varying = lo != hi
                if lo == 0 and hi == 1:
                    optional += 1
                elif varying:
                    heavy += 1
                if inside and varying:
                    problems.append("a changing repeat inside a repeat")
                walk(body, inside or hi > 1, inner)
            elif op is BRANCH:
                heavy += 1
                if inside:
                    problems.append("a branch inside a repeat")
                for branch in av[1]:
                    walk(branch, inside, scale)
            elif op is SUBPATTERN:
                walk(av[3], inside, scale)
            elif op in (ASSERT, ASSERT_NOT):
                walk(av[1], inside, scale)
            elif op is ATOMIC:
                walk(av, inside, scale)

    walk(tree, False)
    # 어림: 프로브 값은 120 자이고 서브는 앞 120 자만 훑는다(`plan_method`). `re.search` 는 모든
    # 시작 위치에서 다시 시도하므로 많이 도는 반복 3 개의 합은 C(124, 4), 약 940 만 걸음이다.
    # `?` 3 개는 경로를 많아야 2^3 = 8 배로 늘려 약 7500 만 걸음 안쪽이다(몇 초). 반복 안의 `?`
    # 는 지수라 따로 거절한다. 시계로 재지 않고 구조로 본다
    if heavy > VERSION_CAPTURE_CHANGING_MAX:
        problems.append(f"more than {VERSION_CAPTURE_CHANGING_MAX} changing repeats and branches")
    if optional > VERSION_CAPTURE_OPTIONAL_MAX:
        problems.append(f"more than {VERSION_CAPTURE_OPTIONAL_MAX} optional parts (?)")
    if problems:
        if any("not allowed" in x for x in problems):
            return (
                f"version_capture is refused: {problems[0]}; "
                "use a flat pattern such as ([0-9][0-9.]*)"
            )
        return (
            f"version_capture can backtrack without end ({'; '.join(dict.fromkeys(problems))}); "
            "use a flat pattern such as ([0-9][0-9.]*)"
        )
    return None


def bin_dir_problem(path: Any, os_key: str | None = None) -> str | None:
    """`bin_dirs` 의 한 항목이 규칙을 어기면 그 이유(절대 경로 또는 `~/` 로 시작, `..` · 경로 구분자
    `:` · `{version}` 밖의 자리표 없음). 서버와 서브가 같은 함수를 쓴다. `windows` 키의 항목은
    Windows 의 절대 경로 규칙을 따른다(`core/wintools`)."""
    if os_key == "windows":
        from remote_ci_monitor.core import wintools

        return wintools.bin_dir_problem(path)
    if not isinstance(path, str):
        return "is not a folder"
    problem = _step_text_problem(path)
    if problem:
        return problem
    if not (path.startswith("/") or path.startswith("~/")):
        return "must be absolute or start with ~/"
    if ".." in path.split("/"):
        return "must not hold .."
    if ":" in path:
        return "must not hold ':' (it would add a second folder to PATH)"
    rest = path.replace(VERSION_PLACEHOLDER, "")
    if "{" in rest or "}" in rest:
        return f"holds a placeholder other than {VERSION_PLACEHOLDER}"
    return None


def _os_key_table(where: str, key: str, raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: {key} must be a table of {', '.join(TOOL_OS_KEYS)}")
    bad = sorted(set(raw) - set(TOOL_OS_KEYS))
    if bad:
        raise ConfigError(
            f"{where}: unknown {key} key(s): {', '.join(bad)} (use {', '.join(TOOL_OS_KEYS)})"
        )
    return raw


def _parse_install_argv(where: str, raw: Any) -> dict[str, tuple[tuple[str, ...], ...]]:
    out: dict[str, tuple[tuple[str, ...], ...]] = {}
    for os_key, steps in _os_key_table(where, "install_argv", raw).items():
        if not isinstance(steps, list) or not 1 <= len(steps) <= TOOL_STEPS_MAX:
            raise ConfigError(
                f"{where}: install_argv.{os_key} must be a list of 1 to {TOOL_STEPS_MAX} steps"
            )
        built = []
        for n, step in enumerate(steps, 1):
            if not isinstance(step, list):
                raise ConfigError(
                    f"{where}: install_argv.{os_key} step {n} must be a list of strings"
                )
            problem = tool_argv_problem(step, frozenset())
            if problem:
                raise ConfigError(f"{where}: install_argv.{os_key} step {n}: {problem}")
            built.append(tuple(step))
        out[os_key] = tuple(built)
    return out


def _parse_install_admin(where: str, raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list) or any(not isinstance(k, str) for k in raw):
        raise ConfigError(f"{where}: install_admin must be a list of {', '.join(TOOL_OS_KEYS)}")
    bad = sorted(set(raw) - set(TOOL_OS_KEYS))
    if bad:
        raise ConfigError(
            f"{where}: unknown install_admin os key(s): {', '.join(bad)} "
            f"(use {', '.join(TOOL_OS_KEYS)})"
        )
    return tuple(dict.fromkeys(raw))


def _parse_version_probe(where: str, raw: Any) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip() or len(raw) > TOOL_NAME_MAX:
        raise ConfigError(f"{where}: version_probe must be the name of a [[probes]] entry")
    return raw


def _parse_version_capture(where: str, raw: Any) -> str | None:
    if raw is None:
        return None
    problem = version_capture_problem(raw)
    if problem:
        raise ConfigError(f"{where}: {problem}")
    return str(raw)


def _parse_bin_dirs(where: str, raw: Any) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for os_key, dirs in _os_key_table(where, "bin_dirs", raw).items():
        if not isinstance(dirs, list) or any(not isinstance(d, str) for d in dirs):
            raise ConfigError(f"{where}: bin_dirs.{os_key} must be a list of folders")
        for d in dirs:
            problem = bin_dir_problem(d, os_key)
            if problem:
                raise ConfigError(f"{where}: bin_dirs.{os_key} {d!r} {problem}")
        out[os_key] = tuple(dirs)
    return out


def check_tool_methods(tools: Sequence[ToolHint], probes: Sequence[Probe]) -> None:
    """설정 한 벌을 다 읽은 뒤의 교차 검사 — `version_probe` 가 `[[probes]]` 의 이름이고, 단계의
    프로그램이 이 설정이 기술하는 것(`described_programs`)이 아니다. 어긋나면 그 도구의 이름을
    댄 `ConfigError` 다(IN94)."""
    described = described_programs([t.name for t in tools], [p.argv[0] for p in probes if p.argv])
    probe_names = {p.name for p in probes}
    for tool in tools:
        where = f"[[tools]] '{tool.name}'"
        if tool.version_probe is not None and tool.version_probe not in probe_names:
            raise ConfigError(
                f"{where}: version_probe '{tool.version_probe}' is not a [[probes]] name"
            )
        for os_key, steps in tool.install_argv.items():
            for n, step in enumerate(steps, 1):
                problem = tool_argv_problem(step, described)
                if problem:
                    raise ConfigError(f"{where}: install_argv.{os_key} step {n}: {problem}")


def tool_warnings(cfg: ServerConfig) -> list[str]:
    """`requires` 항목의 basename 에도 프로브 argv[0] 의 basename 에도 없는 `[[tools]]` 이름 —
    그 안내는 아무 데도 안 나온다. 기동 · reload 의 warning 줄이다(TD9)."""
    used = {os.path.basename(r) for p in cfg.presets for r in p.requires}
    used |= {os.path.basename(p.argv[0]) for p in cfg.probes if p.argv}
    return [
        f"[[tools]] '{t.name}': no preset requires it and no probe runs it — its hint is never "
        "shown"
        for t in cfg.tools
        if t.name not in used
    ]


def _validate_trial_runs(presets: tuple[Preset, ...], repos: tuple[RepoConfig, ...]) -> None:
    """`trial_runs` 를 1 이상으로 적은 프리셋이 시운전을 하지 않는 프리셋이면 거절하고 부딪친
    키를 댄다(M7 결정 528). 사람이 원한 것을 할 수 없다는 뜻이다 — `trial_runs = 0`(증명 없이
    믿는다)과 적지 않은 것은 오류가 아니다. `[[probes]]` 가 없는 설정도 오류가 아니다(유지
    시운전이 맡는다)."""
    targets = frozenset(c for p in presets for c in p.checks)
    roles = frozenset(
        name for repo in repos if repo.release is not None for name in repo.release.presets.values()
    )
    for p in presets:
        if not p.trial_runs:
            continue
        why = untrialable(p, check_targets=targets, role_names=roles)
        if why is not None:
            raise ConfigError(
                f"preset '{p.name}': trial_runs = {p.trial_runs} conflicts with "
                f"{UNTRIALABLE_KEYS[why]} ({why}) — a preset like that is never run as a trial. "
                "Remove trial_runs, or set trial_runs = 0 to trust other computers without proof"
            )


def _validate_checks(presets: tuple[Preset, ...]) -> tuple[Preset, ...]:
    """`checks` 의 이름이 있고 git_ref 를 받고 순환이 없는지(결정 94). `sample` 기본값을 정한다.

    점검 프리셋 = 다른 프리셋의 `checks` 에 이름이 오른 것(§3). 점검 프리셋은 자기 `checks` 를
    가질 수 없다 — 점검의 점검은 없다(A→B→A 도 A→B→C 도 막는다).
    """
    by_name = {p.name: p for p in presets}
    check_names: set[str] = set()
    for p in presets:
        for c in p.checks:
            target = by_name.get(c)
            if target is None:
                raise ConfigError(f"preset '{p.name}': checks refers to unknown preset '{c}'")
            if "git_ref" not in target.source_modes:
                raise ConfigError(
                    f"preset '{p.name}': checks names '{c}', which must accept git_ref "
                    "(rcm runs a check by itself from the repository)"
                )
            check_names.add(c)
    for name in sorted(check_names):
        if by_name[name].checks:
            raise ConfigError(
                f"preset '{name}': a check preset cannot have checks of its own "
                f"(it is named in another preset's checks)"
            )
    return tuple(
        p if p.sample is not None else replace(p, sample=p.name not in check_names) for p in presets
    )


# ── 서버 설정 ────────────────────────────────────────────────────────────────

_SECTIONS = ("server", "estimate", "host", "display")
_TOP_KEYS = set(_SECTIONS) | {"repos", "presets", "notify", "probes", "include", "tools"}
#: 들인 파일이 가질 수 있는 최상위 키(M5o 결정 121). 저장소 토큰 · 비밀 · 바인드 주소는
#: server.toml 에만 있다 — 들인 파일을 쓸 수 있는 사람이 그것까지 정하면 안 된다
_INCLUDE_KEYS = frozenset({"presets"})


def _include_paths(found: Path, raw: dict[str, Any]) -> tuple[Path, ...]:
    """server.toml 의 `include = [...]` → 펼친 절대 경로들. 상대 경로는 **server.toml 의 폴더**
    기준이다(서비스의 cwd 는 아무도 모른다). 자기 자신 · 같은 파일 두 번은 거절한다."""
    for name, value in raw.items():
        # TOML 에서 `[server]` 아래에 쓴 `include` 는 `[server] include` 가 된다. 「모르는 키」
        # 보다 자리를 알려 주는 쪽이 고치는 사람에게 맞는 답이다
        tables = value if isinstance(value, list) else [value]
        if name != "include" and any(isinstance(t, dict) and "include" in t for t in tables):
            raise ConfigError(
                f"{found}: include must be at the top of the file, before the first [section] "
                f"(it was read as part of [{name}])"
            )
    value = raw.get("include", [])
    if not isinstance(value, list):
        raise ConfigError(
            f"{found}: include must be a list of file paths — include = [{value!r}]"
            if isinstance(value, str)
            else f"{found}: include must be a list of file paths"
        )
    own = os.path.realpath(found)
    seen: dict[str, str] = {}
    out: list[Path] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(f"{found}: include entries must be file paths, got {item!r}")
        p = Path(item).expanduser()
        if not p.is_absolute():
            p = found.parent / p
        p = Path(os.path.normpath(p))
        real = os.path.realpath(p)
        if real == own:
            raise ConfigError(f"{found}: include lists the config file itself ({item})")
        if real in seen:
            raise ConfigError(f"{found}: include lists the same file twice ({seen[real]}, {item})")
        seen[real] = item
        out.append(p)
    return tuple(out)


def _check_include_stat(path: Path, st: os.stat_result) -> None:
    """들인 파일은 서버를 돌리는 사용자 소유이고 그룹 · 남이 쓸 수 없어야 한다(결정 122).
    프리셋은 서버가 실행할 argv 다 — 아무나 쓸 수 있는 파일이 그것을 정하면 「프리셋만 실행」이라는
    약속이 무너진다. server.toml 자신에게는 이 규칙을 붙이지 않는다(기존 설치를 깨지 않는다)."""
    if not stat.S_ISREG(st.st_mode):
        raise ConfigError(f"{path}: an included file must be a regular file")
    if winapi.IS_WINDOWS:
        # Windows 의 모드 비트와 `st_uid` 는 가짜다(F21) — 소유자와 쓰기 접근 목록으로 본다
        if not winfiles.owned_by_me(path):
            raise ConfigError(f"{path}: an included file must be owned by the user running rcm")
        problem = winfiles.replace_problem(path)
        if problem is not None:
            raise ConfigError(
                f"{path}: an included file must not be writable by other accounts ({problem}) — "
                f"fix it with: {winfiles.private_fix(path)}"
            )
        return
    geteuid = getattr(os, "geteuid", None)
    if geteuid is not None and st.st_uid != geteuid():
        raise ConfigError(
            f"{path}: an included file must be owned by the user running rcm "
            f"(uid {geteuid()}), it is owned by uid {st.st_uid}"
        )
    if stat.S_IMODE(st.st_mode) & 0o022:
        raise ConfigError(
            f"{path}: an included file must not be writable by group or others — chmod go-w {path}"
        )


def _load_include_toml(path: Path) -> dict[str, Any]:
    """들인 파일을 **한 번** 열고, 그 fd 의 `fstat` 로 권한을 본 뒤 **같은 핸들에서** 읽는다.
    이름으로 `stat` 하고 다시 이름으로 열면 그 사이에 파일이 바뀔 수 있다(TOCTOU) — 검사를 지난
    파일과 읽은 파일이 같아야 검사가 뜻이 있다. `O_NONBLOCK` 은 FIFO 에서 열기가 멈추지 않게 한다
    (일반 파일에는 아무 효과가 없고, FIFO 는 아래 regular file 검사가 거절한다)."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        raise ConfigError(f"included file not found: {path}") from None
    except OSError as e:
        raise ConfigError(f"{path}: cannot read: {e.strerror}") from e
    with os.fdopen(fd, "rb") as fh:
        _check_include_stat(path, os.fstat(fh.fileno()))
        try:
            return tomllib.load(fh)
        except UnicodeDecodeError as e:
            raise ConfigError(f"{path}: not UTF-8 (byte {e.start})") from e
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: invalid TOML: {e}") from e
        except OSError as e:
            raise ConfigError(f"{path}: cannot read: {e.strerror}") from e


def _read_include(path: Path, owner: Path) -> tuple[Preset, ...]:
    """들인 파일 하나 → 그 안의 프리셋. 오류마다 그 파일의 경로를 붙인다."""
    raw = _load_include_toml(path)
    other = sorted(set(raw) - _INCLUDE_KEYS)
    if other:
        raise ConfigError(
            f"{path}: an included file may only hold [[presets]], found "
            f"{', '.join(other)} — [server], [[repos]], [[notify]], [[probes]] and include "
            f"belong in {owner.name}"
        )
    presets = raw.get("presets", [])
    if not isinstance(presets, list):
        raise ConfigError(f"{path}: [[presets]] must be an array of tables")
    try:
        return tuple(parse_preset(p) for p in presets)
    except ConfigError as e:
        raise ConfigError(f"{path}: {e}") from e


def _merge_presets(groups: list[tuple[Path, tuple[Preset, ...]]]) -> dict[str, Path]:
    """파일별 프리셋을 합치며 이름이 **파일 사이에서** 겹치면 두 파일을 댄다. **들인 파일 하나
    안의** 겹침은 그 파일 이름으로 말한다. server.toml 안의 겹침은 오늘처럼 `_validate_server`
    의 「duplicate preset name(s)」이 말한다(첫 묶음이 server.toml 이다). 이름이 같은 두 파일은
    경로로 가른다."""
    basenames = [path.name for path, _ in groups]
    label = {
        path: path.name if basenames.count(path.name) == 1 else str(path) for path, _ in groups
    }
    sources: dict[str, Path] = {}
    for path, presets in groups:
        for p in presets:
            first = sources.get(p.name)
            if first is not None and first != path:
                raise ConfigError(
                    f"preset '{p.name}' is defined in both {label[first]} and {label[path]}"
                )
            if first is not None and path != groups[0][0]:
                raise ConfigError(
                    f"{label[path]}: [[presets]] duplicate preset name '{p.name}' "
                    "(defined twice in this file)"
                )
            sources.setdefault(p.name, path)
    return sources


def _validate_repos(repos: tuple[RepoConfig, ...]) -> None:
    """`[[repos]]` 규칙 — 서버와 워커(M5b-3)가 같이 쓴다: 이름 중복 없음 · 짧은 식별자 · 안전한 URL
    (`-` 로 시작하는 URL 은 git 옵션이 된다)."""
    repo_names = [r.name for r in repos]
    if len(repo_names) != len(set(repo_names)):
        dupes = sorted({n for n in repo_names if repo_names.count(n) > 1})
        raise ConfigError(f"[[repos]] duplicate repo name(s): {', '.join(dupes)}")
    for r in repos:
        if not _NAME_RE.match(r.name):
            raise ConfigError(f"[[repos]] name must be a short identifier, got {r.name!r}")
        problem = validate_repo_url(r.url)
        if problem is not None:
            raise ConfigError(f"[[repos]] '{r.name}': {problem}")


#: 이 폴더들의 청소기는 숫자 이름 폴더를 지운다 — 보관함이 그 안에 있으면 남의 것을 지운다(§3.1).
SHELF_FORBIDDEN_PARENTS = ("artifacts", "jobs", "workspaces", "blobs", "mirrors")


def _validate_shelf(cfg: ServerConfig) -> None:
    """보관함 키 넷(M5p §3.1 · §15.3). 경로는 `resolve()` 뒤에 비교한다 — `..` 와 이미 있는
    심볼릭 링크로 금지 폴더에 들어가는 길을 막는다(경로가 아직 없어도 된다)."""
    s = cfg.server
    if s.shelf_max_bytes < 0:
        raise ConfigError("[server] shelf_max_bytes must be >= 0 (0 turns the shelf off)")
    if s.shelf_stale_days < 1:
        raise ConfigError("[server] shelf_stale_days must be >= 1")
    if s.shelf_delete_days <= s.shelf_stale_days:
        raise ConfigError("[server] shelf_delete_days must be greater than shelf_stale_days")
    shelf = cfg.shelf_dir.resolve()
    data = cfg.data_dir.resolve()
    if shelf == data or shelf in data.parents:
        raise ConfigError("[server] shelf_dir must not be data_dir or a folder that holds it")
    for name in SHELF_FORBIDDEN_PARENTS:
        sweeper = (data / name).resolve()
        if shelf == sweeper or sweeper in shelf.parents:
            raise ConfigError(
                f"[server] shelf_dir must not be inside data_dir/{name} "
                "(that sweeper deletes numbered folders)"
            )


#: 워커 heartbeat 요청의 전체 기한 T_req(M5t-b 결정 335). 워커의 `HEARTBEAT_DEADLINE_SECONDS` 와
#: 같아야 한다 — 시험이 잠근다
HEARTBEAT_DEADLINE_SECONDS = 15
#: 기본 워커 grace 10 일 때의 m = T_req + grace + 여유 10(결정 320). 워커의
#: `HEARTBEAT_DEADLINE_SECONDS + 10 + SELF_STOP_SLACK_SECONDS` 와 같다 — 시험이 잠근다
DISCONNECT_GRACE_MARGIN_SECONDS = 35
DISCONNECT_GRACE_DEFAULT_SECONDS = 600
DISCONNECT_GRACE_MAX_SECONDS = 86400


def connected_age_floor(timeout_seconds: int, heartbeat_seconds: int) -> int:
    """하한 L = max(T, 2H + 3·T_req + 5)(결정 335) — 연결된 워커의 `ok_at` 나이 상한(§4.1.5)."""
    return max(timeout_seconds, 2 * heartbeat_seconds + 3 * HEARTBEAT_DEADLINE_SECONDS + 5)


def disconnect_grace_floor(s: ServerSection) -> int:
    """`disconnect_grace_seconds` 의 하한 L + 35. 기본 설정(T 60 · H 5)이면 95 다."""
    floor = connected_age_floor(s.worker_timeout_seconds, s.worker_heartbeat_seconds)
    return floor + DISCONNECT_GRACE_MARGIN_SECONDS  # mutcheck: grace-lower-bound-dropped


def disconnect_grace(s: ServerSection) -> int:
    """쓰는 유예. 적지 않았으면 `max(600, L + 35)` — 큰 `worker_timeout_seconds` 를 쓰던 설정이
    업그레이드 뒤 기동에 실패하지 않게 한다(V1-9)."""
    if s.disconnect_grace_seconds is None:
        return max(DISCONNECT_GRACE_DEFAULT_SECONDS, disconnect_grace_floor(s))
    return s.disconnect_grace_seconds


def _validate_server(cfg: ServerConfig, *, check_tools: bool = True) -> None:
    s = cfg.server
    # 0 은 분배 전용 코디네이터다 — 로컬 레인 없이 잡을 받아 원격 워커에 나눠 준다(M5t-a 결정 243)
    if s.lanes < 0:
        raise ConfigError("[server] lanes must be >= 0 (0 = dispatch only, no local lanes)")
    if s.admission not in ("load", "always"):
        raise ConfigError("[server] admission must be 'load' or 'always'")
    if not 0 < s.cpu_max_percent <= 100:
        raise ConfigError("[server] cpu_max_percent must be between 1 and 100")
    if s.admission_samples < 1:
        raise ConfigError("[server] admission_samples must be >= 1")
    if s.admission_cooldown_seconds < 0:
        raise ConfigError("[server] admission_cooldown_seconds must be >= 0")
    if not (1 <= s.port <= 65535):
        raise ConfigError("[server] port must be between 1 and 65535")
    if s.read_auth not in ("none", "basic"):
        raise ConfigError("[server] read_auth must be 'none' or 'basic'")
    for key in (
        "max_snapshot_bytes",
        "max_concurrent_requests",
        "grace_seconds",
        "recent_count",
        "upload_stall_seconds",
        "upload_abandon_seconds",
    ):
        if getattr(s, key) < 1:
            raise ConfigError(f"[server] {key} must be >= 1")
    if not 1 <= s.failure_window_jobs <= 500:
        raise ConfigError("[server] failure_window_jobs must be between 1 and 500")
    if s.failure_min_jobs < 1:
        raise ConfigError("[server] failure_min_jobs must be >= 1")
    if s.failure_min_jobs > s.failure_window_jobs:
        raise ConfigError("[server] failure_min_jobs must be <= failure_window_jobs")
    if s.sse_max_connections < 0:
        raise ConfigError("[server] sse_max_connections must be >= 0")
    if s.sse_keepalive_seconds < 1:
        raise ConfigError("[server] sse_keepalive_seconds must be >= 1")
    for key in ("retention_days_success", "retention_days_failure", "workspace_retention_days"):
        if getattr(s, key) < 0:
            raise ConfigError(f"[server] {key} must be >= 0")
    if s.min_free_bytes < 0:
        raise ConfigError("[server] min_free_bytes must be >= 0")
    if s.workspace_storage_max_bytes != 0 and s.workspace_storage_max_bytes < 1024**3:
        # 게이트 잡 하나가 720 MB 다. 그보다 작은 예산은 「끝나는 족족 지운다」와 같고,
        # 그건 workspace_retention_days = 0 이 이미 표현한다.
        raise ConfigError(
            "[server] workspace_storage_max_bytes must be 0 (no limit) or at least 1 GiB"
        )

    for key in ("git_resolve_timeout_seconds", "git_fetch_timeout_seconds"):
        if getattr(s, key) < 1:
            raise ConfigError(f"[server] {key} must be >= 1")
    if s.retention_sweep_interval_seconds < 60:
        raise ConfigError("[server] retention_sweep_interval_seconds must be at least 60")
    if s.snapshot_cache_days < 1:
        raise ConfigError("[server] snapshot_cache_days must be >= 1")
    if s.snapshot_cache_max_bytes < 1024 * 1024:
        raise ConfigError("[server] snapshot_cache_max_bytes must be at least 1 MiB")
    if s.snapshot_cache_scope not in ("global", "token"):
        raise ConfigError("[server] snapshot_cache_scope must be 'global' or 'token'")
    floor = max(cfg.estimate.sample_days, s.retention_days_failure, s.retention_days_success)
    if s.metadata_retention_days < floor:
        raise ConfigError(
            f"[server] metadata_retention_days must be >= {floor} "
            "(max of estimate.sample_days and retention_days_*)"
        )
    if s.upload_abandon_seconds < s.upload_stall_seconds:
        raise ConfigError("[server] upload_abandon_seconds must be >= upload_stall_seconds")
    if s.worker_timeout_seconds < 10:
        raise ConfigError("[server] worker_timeout_seconds must be >= 10")
    if s.worker_heartbeat_seconds < 1:
        raise ConfigError("[server] worker_heartbeat_seconds must be >= 1")
    if s.worker_heartbeat_seconds >= s.worker_timeout_seconds:
        raise ConfigError("[server] worker_heartbeat_seconds must be < worker_timeout_seconds")
    if s.disconnect_grace_seconds is not None:
        floor = disconnect_grace_floor(s)
        g = s.disconnect_grace_seconds
        if (
            isinstance(g, bool)
            or not isinstance(g, int)
            or not (floor <= g <= DISCONNECT_GRACE_MAX_SECONDS)
        ):
            raise ConfigError(
                f"[server] disconnect_grace_seconds must be an integer between {floor} and "
                f"{DISCONNECT_GRACE_MAX_SECONDS} (floor = max(worker_timeout_seconds, "
                f"2 x worker_heartbeat_seconds + 50) + 35); remove the key to use "
                f"{max(DISCONNECT_GRACE_DEFAULT_SECONDS, floor)}"
            )
    for key in (
        "artifact_retention_hours",
        "max_artifact_bytes",
        "max_artifact_files",
        "artifact_storage_max_bytes",
        "artifact_timeout_seconds",
        "artifact_cancel_timeout_seconds",
        "artifact_transfer_timeout_seconds",
        "max_concurrent_artifact_transfers",
    ):
        if getattr(s, key) < 1:
            raise ConfigError(f"[server] {key} must be >= 1")
    if any(p.artifacts for p in cfg.presets) and (
        s.artifact_cancel_timeout_seconds >= 2 * s.worker_heartbeat_seconds
    ):
        # 서버는 미확인 취소를 `kill_at + 2 × heartbeat` 에 닫는다(`remote_workers.py`). 수집이
        # 그보다 길면 워커의 finish 가 409 를 받고 모은 것이 버려진다(명세 §5). 산출물을 쓰는
        # 프리셋이 하나도 없으면 이 짝은 의미가 없으므로 보지 않는다.
        raise ConfigError(
            "[server] artifact_cancel_timeout_seconds must be < 2 × worker_heartbeat_seconds"
        )
    _validate_shelf(cfg)
    if not (0 <= s.worker_claim_wait_seconds <= 60):
        raise ConfigError("[server] worker_claim_wait_seconds must be between 0 and 60")
    if s.probe_interval_seconds < 60:
        raise ConfigError("[server] probe_interval_seconds must be at least 60")
    if s.check_sweep_seconds < 1:
        raise ConfigError("[server] check_sweep_seconds must be >= 1")
    if s.schedule_start_deadline_seconds < 1:
        raise ConfigError("[server] schedule_start_deadline_seconds must be >= 1")
    if not 1 <= s.schedule_max_ahead_days <= 366:
        raise ConfigError("[server] schedule_max_ahead_days must be between 1 and 366")
    if s.advertise_name and not _NAME_RE.match(s.advertise_name):
        raise ConfigError(
            "[server] advertise_name must be a short identifier (letters, digits, . _ -)"
        )
    e = cfg.estimate
    if e.sample_policy not in ("success", "completed"):
        raise ConfigError("[estimate] sample_policy must be 'success' or 'completed'")
    if e.min_samples < 1:
        raise ConfigError("[estimate] min_samples must be >= 1")
    if e.default_seconds < 1 or e.floor_remaining_seconds < 0:
        raise ConfigError("[estimate] default_seconds must be >= 1 and floor >= 0")
    if e.stuck_multiplier <= 1:
        raise ConfigError("[estimate] stuck_multiplier must be > 1")
    if e.no_output_seconds < 1:
        raise ConfigError("[estimate] no_output_seconds must be >= 1")
    if e.step_stuck_multiplier <= 1:
        raise ConfigError("[estimate] step_stuck_multiplier must be > 1")
    if e.step_min_samples < 2:
        raise ConfigError("[estimate] step_min_samples must be >= 2")
    h = cfg.host
    if h.interval_seconds < 2:
        raise ConfigError("[host] interval_seconds must be >= 2")
    if h.gpu not in ("auto", "off"):
        raise ConfigError("[host] gpu must be 'auto' or 'off'")
    if h.history_samples < 1:
        raise ConfigError("[host] history_samples must be >= 1")
    tz = cfg.display.timezone
    if tz:
        try:
            zoneinfo.ZoneInfo(tz)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError) as ex:
            raise ConfigError(f"[display] timezone {tz!r} is not a known IANA zone") from ex
    names = [p.name for p in cfg.presets]
    if len(names) != len(set(names)):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise ConfigError(f"[[presets]] duplicate preset name(s): {', '.join(dupes)}")
    _validate_repos(cfg.repos)
    if check_tools and cfg.repos:
        # CLT 없는 Mac 의 `/usr/bin/git` shim 은 있음이 아니다 — 실행하면 설치 창이 뜬다. 판별은
        # `runner.find_tool` 하나다(M5t-a 결정 246, P6 GAP R2). 늦게 들여 순환을 피한다
        from remote_ci_monitor import runner

        path = os.environ.get("PATH", "")
        if runner.find_tool("git", path) is None:
            note = runner.missing_note("git", {"PATH": path})
            where = f"git is {note}" if note else "git is not on PATH"
            raise ConfigError(f"[[repos]] configured but {where}")
    resolved: list[Preset] = []
    for p in cfg.presets:
        if "git_ref" in p.source_modes:
            if not cfg.repos:
                raise ConfigError(
                    f"preset '{p.name}': source_modes includes git_ref but no [[repos]]"
                )
            if not p.repo:
                if len(cfg.repos) != 1:
                    raise ConfigError(
                        f"preset '{p.name}': repo is required when more than one [[repos]] "
                        "is configured"
                    )
                p = replace(p, repo=cfg.repos[0].name)
            elif cfg.repo(p.repo) is None:
                raise ConfigError(f"preset '{p.name}': repo '{p.repo}' is not in [[repos]]")
        resolved.append(p)
    _validate_trial_runs(tuple(resolved), cfg.repos)
    cfg.presets = _validate_checks(tuple(resolved))
    rule_names = [r.name for r in cfg.notify]
    if len(rule_names) != len(set(rule_names)):
        dupes = sorted({n for n in rule_names if rule_names.count(n) > 1})
        raise ConfigError(f"[[notify]] duplicate rule name(s): {', '.join(dupes)}")
    preset_names = {p.name for p in cfg.presets}
    for r in cfg.notify:
        for name in sorted(r.presets or ()):
            if name not in preset_names:
                raise ConfigError(f"notify '{r.name}': presets refers to unknown preset '{name}'")


def load_server_config(
    path: str | os.PathLike[str] | None = None,
    *,
    overrides: dict[str, dict[str, Any]] | None = None,
    environ: dict[str, str] | None = None,
    check_tools: bool = True,
) -> ServerConfig:
    """서버 설정을 만든다. `overrides` 는 플래그({"server": {"port": 1}}), 최우선.

    `check_tools=False` 면 외부 도구(git) 유무는 검사하지 않는다 — `rcm check` 가 행으로 보여준다.
    """
    cfg = ServerConfig()
    found = find_server_config(path)
    if found is not None:
        raw = _read_toml(found)
        unknown = sorted(set(raw) - _TOP_KEYS)
        if unknown:
            raise ConfigError(f"{found}: unknown section(s): {', '.join(unknown)}")
        cfg.includes = _include_paths(found, raw)
        for name in _SECTIONS:
            values = raw.get(name, {})
            if not isinstance(values, dict):
                raise ConfigError(f"{found}: [{name}] must be a table")
            _apply_section(getattr(cfg, name), name, values, str(found))
        cfg.repos = _parse_repos(raw.get("repos", []), str(found))
        presets = raw.get("presets", [])
        if not isinstance(presets, list):
            raise ConfigError(f"{found}: [[presets]] must be an array of tables")
        # server.toml 의 것 먼저, 그다음 include 에 적힌 순서(M5o 결정 121). 검증(`checks` ·
        # notify 의 presets · 이름 겹침)은 아래 `_validate_server` 가 **합친 목록** 위에서 한다
        groups = [(found, tuple(parse_preset(p) for p in presets))]
        groups += [(path, _read_include(path, found)) for path in cfg.includes]
        cfg.preset_sources = _merge_presets(groups)
        cfg.presets = tuple(p for _, group in groups for p in group)
        notify = raw.get("notify", [])
        if not isinstance(notify, list):
            raise ConfigError(f"{found}: [[notify]] must be an array of tables")
        cfg.notify = tuple(parse_notify(n) for n in notify)
        cfg.probes = parse_probes(raw.get("probes", []), str(found))
        cfg.tools = parse_tools(raw.get("tools", []), str(found))
        check_tool_methods(cfg.tools, cfg.probes)
        cfg.path = found
    saved = None
    if environ is not None:
        saved = dict(os.environ)
        os.environ.clear()
        os.environ.update(environ)
    try:
        for name in _SECTIONS:
            _apply_section(
                getattr(cfg, name), name, _env_overrides(name, getattr(cfg, name)), "env"
            )
    finally:
        if saved is not None:
            os.environ.clear()
            os.environ.update(saved)
    for name, values in (overrides or {}).items():
        if name not in _SECTIONS:
            raise ConfigError(f"unknown section '{name}' in overrides")
        clean = {k: v for k, v in values.items() if v is not None}
        _apply_section(getattr(cfg, name), name, clean, "flag")
    _validate_server(cfg, check_tools=check_tools)
    return cfg


# ── 클라이언트 설정 ──────────────────────────────────────────────────────────

_CLIENT_KEYS = {"server", "token_env", "token", "label", "pair_secret"}

#: `pair_secret` 의 꼴(M5t-c §4.2 「형식 검사」 · §4.7 「설정 키」). 대문자 hex 는 틀린 값이다
_PAIR_SECRET_RE = re.compile(r"^[0-9a-f]{32}:[0-9a-f]{64}$")


def _check_pair_secret(path: Path, value: Any, role: str) -> str:
    """`pair_secret` 을 읽는다 — 꼴이 틀리면 `ConfigError`(값은 문장에 싣지 않는다). 상태 파일
    이름이 이 값의 앞 32자이므로 경로 문자가 올 수 없다(§4.3 「자리」). 담은 파일은 0600 이어야
    한다(PI17)."""
    if not isinstance(value, str) or _PAIR_SECRET_RE.fullmatch(value) is None:
        raise ConfigError(
            f"{path}: pair_secret is malformed — pair this machine again "
            f"(rcm setup --role {role} --pair --force)"
        )
    _check_private(path)
    return value


def find_client_config(explicit: str | os.PathLike[str] | None) -> Path | None:
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise ConfigError(f"client config not found: {p}")
        return p
    for p in _candidates("client", CLIENT_CONFIG_CANDIDATES):
        if p.is_file():
            return p
    return None


class NotPrivateError(PermissionError):
    """Windows: 비밀 파일을 남도 열 수 있거나 그런지 알 수 없다. `strerror` 가 까닭과 고치는 줄이다.

    그 줄에는 내 계정의 SID 와 경로가 있다. 로컬 stderr 에만 쓰고 서버로 보내지 않는다."""


def read_private(
    path: Path,
    limit: int = -1,
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bytes:
    """Windows 의 비밀 파일을 읽는다(`limit` 바이트까지). 비공개가 아니면 `NotPrivateError`.

    연 파일의 접근 목록을 본다. 경로로 물으면 심링크는 가리키는 파일이 아니라 링크의 목록을 답한다.
    다른 프로세스가 파일을 바꾸는 순간에는 열기가 막히므로 `winfiles.replace` 처럼 2 초까지 다시
    한다. 파이썬의 `open` 은 WinError 를 남기지 않아 막힌 까닭은 가릴 수 없다."""
    deadline = clock() + winfiles.RETRY_SECONDS
    while True:
        try:
            with open(path, "rb") as fh:
                problem = winfiles.private_problem(fh.fileno())
                if problem is None:
                    return fh.read(limit)
            fix = winfiles.private_fix(os.path.realpath(path))
            raise NotPrivateError(errno.EACCES, f"{problem} — run {fix}")
        except NotPrivateError:
            raise
        except PermissionError:
            if os.path.isdir(path) or clock() >= deadline:
                raise
        sleep(winfiles.RETRY_STEP_SECONDS)


def _check_private(path: Path) -> None:
    """토큰을 직접 담은 파일은 소유자만 읽을 수 있어야 한다(600). Windows 는 접근 목록을 본다."""
    if winapi.IS_WINDOWS:
        try:
            read_private(path, 0)
        except NotPrivateError as e:
            raise ConfigError(f"{path}: contains a token but {e.strerror}") from e
        except OSError as e:
            raise ConfigError(f"{path}: cannot read: {e.strerror}") from e
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise ConfigError(f"{path}: contains a token but is readable by others — chmod 600 {path}")


def load_client_config(
    path: str | os.PathLike[str] | None = None,
    *,
    server: str | None = None,
    token: str | None = None,
    label: str | None = None,
    environ: dict[str, str] | None = None,
) -> ClientConfig:
    """클라이언트 설정. 우선순위 플래그 > `RCM_SERVER`/`RCM_TOKEN` > 파일 > 없음."""
    env = os.environ if environ is None else environ
    cfg = ClientConfig()
    found = find_client_config(path)
    if found is not None:
        raw = _read_toml(found)
        unknown = sorted(set(raw) - _CLIENT_KEYS)
        if unknown:
            raise ConfigError(f"{found}: unknown key(s): {', '.join(unknown)}")
        for key in _CLIENT_KEYS:
            if key in raw and not isinstance(raw[key], str):
                raise ConfigError(f"{found}: '{key}' must be a string")
        cfg.server = raw.get("server", "")
        cfg.label = raw.get("label", "")
        if raw.get("token"):
            _check_private(found)
            cfg.token = raw["token"]
        if "pair_secret" in raw:
            cfg.pair_secret = _check_pair_secret(found, raw["pair_secret"], "client")
        token_env = raw.get("token_env", "RCM_TOKEN")
        cfg.token_env = token_env or "RCM_TOKEN"
        if not cfg.token and token_env and env.get(token_env):
            cfg.token = env[token_env]
        cfg.path = found
    if env.get("RCM_SERVER"):
        cfg.server = env["RCM_SERVER"]
    if env.get("RCM_TOKEN"):
        cfg.token = env["RCM_TOKEN"]
    if env.get("RCM_LABEL"):
        cfg.label = env["RCM_LABEL"]
    if server:
        cfg.server = server
    if token:
        cfg.token = token
    if label:
        cfg.label = label
    cfg.server = cfg.server.rstrip("/")
    return cfg


# ── 워커 설정 (M5b-3) ────────────────────────────────────────────────────────

_WORKER_KEYS = {
    "server",
    "token",
    "pool",
    "lanes",
    "name",
    "data_dir",
    "grace_seconds",
    "keep_workspace_on_failure",
    "git_fetch_timeout_seconds",
    "server_name",
    "accept_any",
    "pair_secret",
    "implementation",
    "rust_binary",
    "tree_cache_max_bytes",
    "ssh_port",
    "ssh_authorized_keys",
}
#: 워커 구현의 값(M5u 결정 362)
WORKER_IMPLEMENTATIONS = ("python", "rust")
#: 워커 캐시 한도의 하한(M11 §4.7, `tree_cache.TREE_CACHE_MIN_BYTES` 가 같은 값을 다시 내놓는다)
TREE_CACHE_MIN_BYTES = 64 * 1024**2
_WORKER_OVERRIDE_KEYS = {"server", "pool", "lanes", "name", "data_dir"}


def check_rust_binary(value: str) -> None:
    """`rust_binary`(파일이나 env)는 비었거나 절대 경로다(`~` 는 홈을 푼 뒤). 상대 경로는 부른
    폴더마다 다른 파일이라 `--check` 와 서비스가 다른 바이너리를 볼 수 있다 — `ConfigError`
    (M5u P6 G4). doctor 도 서비스 env 의 값에 같은 판정을 쓴다.

    집 폴더를 정할 수 없는 `~`(없는 사용자의 `~이름`, HOME 이 없고 pwd 도 모름)는
    `Path.expanduser()` 가 `RuntimeError` 를 올린다 — 트레이스백이 아니라 같은 설정 오류의
    한 줄이다(triage-1 3)."""
    try:
        Path(value).expanduser()
    except RuntimeError:  # mutcheck: m5u-rust-binary-home-unknown
        raise ConfigError(
            f'worker rust_binary "{value}" starts with ~ but that home directory cannot be found'
            " — write the absolute path"
        ) from None
    # mutcheck: m5u-relative-rust-binary
    if value and not Path(value).expanduser().is_absolute():
        raise ConfigError(f'worker rust_binary must be an absolute path, not "{value}"')


def _parse_release_secret(where: str, raw: Any) -> ReleaseSecret:
    """`[[repos.<name>.release.secrets]]` 하나. 이름은 파일 이름이 되므로 경로 조각은 거부한다."""
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: each secret must be a table")
    name = raw.get("name")
    if (
        not isinstance(name, str)
        or not name.strip()
        or "/" in name
        or "\\" in name
        or name in (".", "..")
    ):
        raise ConfigError(f"{where}: secret 'name' must be a file or env name, got {name!r}")
    where = f"{where} '{name}'"
    unknown = sorted(set(raw) - _RELEASE_SECRET_KEYS)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
    kind = raw.get("kind", "value")
    if kind not in RELEASE_SECRET_KINDS:
        raise ConfigError(
            f"{where}: kind must be one of {', '.join(RELEASE_SECRET_KINDS)}, got {kind!r}"
        )
    optional = raw.get("optional", False)
    if not isinstance(optional, bool):
        raise ConfigError(f"{where}: optional must be true or false")
    verify = raw.get("verify", "none")
    if verify not in RELEASE_VERIFY_KINDS:
        raise ConfigError(
            f"{where}: verify must be one of {', '.join(RELEASE_VERIFY_KINDS)}, got {verify!r}"
        )
    files: tuple[str, ...] = ()
    if "files" in raw:
        if kind != "dir":
            raise ConfigError(f"{where}: 'files' is only valid for kind = \"dir\"")
        files = _str_list(f"{where} files", raw["files"], allow_empty=False)
        if any(not f.strip() or "/" in f for f in files):
            raise ConfigError(f"{where}: files entries must be plain file names")
    max_kb = raw.get("max_kb", 512)
    if "max_kb" in raw and kind != "file":
        raise ConfigError(f"{where}: 'max_kb' is only valid for kind = \"file\"")
    if isinstance(max_kb, bool) or not isinstance(max_kb, int) or max_kb < 1:
        raise ConfigError(f"{where}: max_kb must be a positive integer")
    return ReleaseSecret(
        name=name, kind=kind, optional=optional, verify=verify, files=files, max_kb=max_kb
    )


def _parse_release_listing(where: str, raw: Any) -> ReleaseListing:
    """`[repos.<name>.release.listing]` — 명령은 빈 argv 를 받지 않는다."""
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be a table")
    unknown = sorted(set(raw) - _RELEASE_LISTING_KEYS)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
    argvs: dict[str, tuple[str, ...]] = {}
    for key in ("preview", "diff", "validate"):
        argvs[key] = _str_list(f"{where} {key}", raw[key], allow_empty=False) if key in raw else ()
    screenshots = (
        _str_list(f"{where} screenshots", raw["screenshots"], allow_empty=False)
        if "screenshots" in raw
        else ()
    )
    notes = raw.get("release_notes", "")
    if not isinstance(notes, str):
        raise ConfigError(f"{where}: release_notes must be a string")
    ref = raw.get("ref")
    if ref is not None and (not isinstance(ref, str) or not ref.strip() or " " in ref):
        raise ConfigError(f"{where}: ref must be a branch name")
    return ReleaseListing(
        ref=ref,
        preview=argvs["preview"],
        diff=argvs["diff"],
        validate=argvs["validate"],
        screenshots=screenshots,
        release_notes=notes,
    )


def parse_release_profile(repo_name: str, raw: Any) -> ReleaseProfile:
    """`[repos.<name>.release]` 를 검증해 ReleaseProfile 로. 오류에 섹션과 키 이름을 넣는다."""
    where = f"[repos.{repo_name}.release]"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: must be a table")
    unknown = sorted(set(raw) - _RELEASE_KEYS)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s): {', '.join(unknown)}")
    defaults = ReleaseProfile()
    branch = raw.get("default_branch", defaults.default_branch)
    if not isinstance(branch, str) or not branch.strip():
        raise ConfigError(f"{where}: default_branch must be a non-empty string")
    tag = raw.get("tag", defaults.tag)
    if not isinstance(tag, str) or "{version}" not in tag or "{build}" not in tag:
        raise ConfigError(f"{where}: tag must be a string containing {{version}} and {{build}}")
    policy = raw.get("build_number_policy", defaults.build_number_policy)
    if policy not in RELEASE_BUILD_NUMBER_POLICIES:
        raise ConfigError(
            f'{where}: build_number_policy must be "auto" or "manual", got {policy!r}'
        )
    max_age = raw.get("plan_max_age_minutes", defaults.plan_max_age_minutes)
    if isinstance(max_age, bool) or not isinstance(max_age, int) or max_age < 1:
        raise ConfigError(f"{where}: plan_max_age_minutes must be a positive integer")
    ttl = raw.get("version_ttl_hours", defaults.version_ttl_hours)
    if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl < 1:
        raise ConfigError(f"{where}: version_ttl_hours must be a positive integer")
    driver = raw.get("driver")
    if driver is not None:
        if (
            not isinstance(driver, str)
            or not driver.strip()
            or driver.startswith("/")
            or ".." in Path(driver).parts
        ):
            raise ConfigError(
                f"{where}: driver must be a relative path inside the repository, got {driver!r}"
            )
    env_name = raw.get("secrets_dir_env")
    if env_name is not None and (
        not isinstance(env_name, str) or not _SECRETS_DIR_ENV_RE.match(env_name)
    ):
        raise ConfigError(
            f"{where}: secrets_dir_env must match ^[A-Z][A-Z0-9_]*$, got {env_name!r}"
        )
    presets_raw = raw.get("presets", {})
    presets_where = f"[repos.{repo_name}.release.presets]"
    if not isinstance(presets_raw, dict):
        raise ConfigError(f"{presets_where}: must be a table")
    unknown = sorted(set(presets_raw) - set(RELEASE_ROLES))
    if unknown:
        raise ConfigError(
            f"{presets_where}: unknown key(s): {', '.join(unknown)} "
            f"(roles are {', '.join(RELEASE_ROLES)})"
        )
    presets: dict[str, str] = {}
    for role in RELEASE_ROLES:
        if role not in presets_raw:
            continue
        value = presets_raw[role]
        if not isinstance(value, str) or not _NAME_RE.match(value):
            raise ConfigError(f"{presets_where}: {role} must be a preset name, got {value!r}")
        presets[role] = value
    secrets_raw = raw.get("secrets", [])
    secrets_where = f"[[repos.{repo_name}.release.secrets]]"
    if not isinstance(secrets_raw, list):
        raise ConfigError(f"{secrets_where}: must be an array of tables")
    secrets = tuple(_parse_release_secret(secrets_where, s) for s in secrets_raw)
    listing = None
    if "listing" in raw:
        listing = _parse_release_listing(f"[repos.{repo_name}.release.listing]", raw["listing"])
    return ReleaseProfile(
        presets=presets,
        default_branch=branch,
        tag=tag,
        build_number_policy=policy,
        plan_max_age_minutes=max_age,
        version_ttl_hours=ttl,
        driver=driver,
        secrets_dir_env=env_name,
        secrets=secrets,
        listing=listing,
    )


def _parse_repos(raw: Any, where: str) -> tuple[RepoConfig, ...]:
    """`[[repos]]` — `name`·`url` 만, 거기에 선택으로 릴리스 프로파일 하나.

    TOML 에서 `[repos.app.release]` 는 **마지막** `[[repos]]` 원소 안의 `app.release` 다 — 그래서
    원소에 자기 이름과 같은 키가 하나 더 생기고 그 안에 `release` 만 있어야 한다. `[repos.release]`
    라고 써서 `release` 키가 바로 오는 꼴도 같은 뜻으로 받는다.
    """
    if not isinstance(raw, list):
        raise ConfigError(f"{where}: [[repos]] must be an array of tables")
    out: list[RepoConfig] = []
    for r in raw:
        if not isinstance(r, dict) or not {"name", "url"} <= set(r):
            raise ConfigError(f"{where}: each [[repos]] needs exactly 'name' and 'url'")
        if not isinstance(r["name"], str) or not isinstance(r["url"], str):
            raise ConfigError(f"{where}: [[repos]] name and url must be strings")
        name = r["name"]
        token_file = _repo_token_file(r, name, where)
        extra = set(r) - {"name", "url", "token_file"}
        release_raw: Any = None
        if extra == {"release"}:
            release_raw = r["release"]
        elif extra == {name} and isinstance(r[name], dict) and set(r[name]) == {"release"}:
            release_raw = r[name]["release"]
        elif extra:
            raise ConfigError(
                f"{where}: each [[repos]] needs exactly 'name' and 'url' (plus an optional "
                f"'token_file' and [repos.{name}.release] table), got extra key(s): "
                f"{', '.join(sorted(extra))}"
            )
        release = None if release_raw is None else parse_release_profile(name, release_raw)
        out.append(RepoConfig(name=name, url=r["url"], release=release, token_file=token_file))
    return tuple(out)


def _repo_token_file(r: dict[str, Any], name: str, where: str) -> str | None:
    """`[[repos]] token_file` — 비지 않은 문자열이고, 저장소 url 이 https 여야 한다.

    토큰은 https 자격이다. ssh 나 scp 형 url 에 붙이면 git 이 쓰지 않아 「설정했는데 안 먹는」
    꼴이 되므로 읽을 때 거절한다. 파일이 있는지는 여기서 보지 않는다 — 토큰을 바꿔 끼우는 동안
    서버가 못 뜨면 안 된다. 못 읽으면 그 저장소의 git 호출이 `no_credential` 로 실패한다.
    """
    if "token_file" not in r:
        return None
    value = r["token_file"]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(
            f"{where}: [[repos]] {name!r}: token_file must be a path to a file holding a token"
        )
    if not r["url"].startswith("https://"):
        raise ConfigError(
            f"{where}: [[repos]] {name!r}: token_file needs an https:// url — a token is an "
            "https credential and git ignores it for ssh"
        )
    return value


def load_worker_config(
    path: str | os.PathLike[str] | None = None,
    *,
    overrides: dict[str, Any] | None = None,
    environ: dict[str, str] | None = None,
) -> WorkerConfig:
    """`worker.toml`(선택) + env `RCM_WORKER_TOKEN` + 플래그(`overrides`, 파일보다 우선).

    토큰은 플래그로 줄 수 없다(`overrides` 에 `token` 이 있으면 `ConfigError` — 프로세스 목록에
    노출된다). `server` 는 꼭 있어야 한다.
    """
    env = os.environ if environ is None else environ
    cfg = WorkerConfig()
    if path is not None:
        found = Path(path).expanduser()
        raw = _read_toml(found)
        unknown = sorted(set(raw) - _WORKER_KEYS - {"host", "repos"})
        if unknown:
            raise ConfigError(f"{found}: unknown key(s): {', '.join(unknown)}")
        if "pair_secret" in raw:
            cfg.pair_secret = _check_pair_secret(found, raw["pair_secret"], "worker")
        scalars = {k: v for k, v in raw.items() if k in _WORKER_KEYS and k != "pair_secret"}
        _apply_section(cfg, "worker", scalars, str(found))
        if cfg.token:
            _check_private(found)
        host = raw.get("host", {})
        if not isinstance(host, dict):
            raise ConfigError(f"{found}: [host] must be a table")
        _apply_section(cfg.host, "host", host, str(found))
        cfg.repos = _parse_repos(raw.get("repos", []), str(found))
        cfg.path = found
    if env.get("RCM_WORKER_TOKEN"):
        cfg.token = env["RCM_WORKER_TOKEN"]
    # 구현과 바이너리도 토큰 곁에서 env 가 파일을 이긴다(M5u §4.3) — 관문(`cli._worker_config`)이
    # 보는 자리에서는 구현이 이미 정해져 있다(F64)
    if env.get("RCM_WORKER_IMPLEMENTATION"):
        cfg.implementation = env["RCM_WORKER_IMPLEMENTATION"]
    if env.get("RCM_WORKER_RUST_BINARY"):
        cfg.rust_binary = env["RCM_WORKER_RUST_BINARY"]
    if cfg.implementation not in WORKER_IMPLEMENTATIONS:
        raise ConfigError('worker implementation must be "python" or "rust"')
    check_rust_binary(cfg.rust_binary)
    for key, value in (overrides or {}).items():
        if value is None:
            continue
        if key == "token":
            raise ConfigError("the worker token cannot be passed as a flag — use RCM_WORKER_TOKEN")
        if key not in _WORKER_OVERRIDE_KEYS:
            raise ConfigError(f"unknown worker override '{key}'")
        setattr(
            cfg,
            key,
            _coerce_scalar(f"--{key.replace('_', '-')}", value, _kind_of(getattr(cfg, key))),
        )
    cfg.server = cfg.server.rstrip("/")
    # 비었거나 "auto" 면 호출자(`rcm worker`)가 같은 망에서 찾는다 — 여기서는 막지 않는다(M5n §9)
    if not _NAME_RE.match(cfg.pool):
        raise ConfigError("worker pool must be a name (letters, digits, . _ -)")
    if not (1 <= cfg.lanes <= 64):
        raise ConfigError("worker lanes must be between 1 and 64")
    if cfg.grace_seconds < 1:
        raise ConfigError("worker grace_seconds must be >= 1")
    _validate_repos(cfg.repos)
    if cfg.git_fetch_timeout_seconds < 1:
        raise ConfigError("worker git_fetch_timeout_seconds must be >= 1")
    if not 1 <= cfg.ssh_port <= 65535:
        raise ConfigError("worker ssh_port must be between 1 and 65535")
    if cfg.tree_cache_max_bytes != 0 and cfg.tree_cache_max_bytes < TREE_CACHE_MIN_BYTES:
        raise ConfigError(
            "worker tree_cache_max_bytes must be 0 (off) or at least "
            f"{TREE_CACHE_MIN_BYTES} (64 MiB)"
        )
    h = cfg.host
    if h.interval_seconds < 2:
        raise ConfigError("[host] interval_seconds must be >= 2")
    if h.gpu not in ("auto", "off"):
        raise ConfigError("[host] gpu must be 'auto' or 'off'")
    if h.history_samples < 1:
        raise ConfigError("[host] history_samples must be >= 1")
    return cfg
