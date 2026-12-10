"""머신의 능력 — 재고, 묶고, 판정한다(M5n · `docs/m5n-workplan.md` §4).

여기는 순수 계층이다. 프로브를 **돌리는** 일(`hostsample.run_probes`)과 도구를 **찾는** 일
(`runner.measure_tools`)은 I/O 쪽에 있고, 이 모듈은 그 결과를 받아

  ① 프로브 출력 → 정규화된 한 줄(`normalize_probe_output`)
  ② 프로브 묶음 → 지문과 그 해시(`settle_fingerprint` · `fingerprint_hash`)
  ③ 점검 잡 기록 → 점검 상태(`check_state`)
  ④ (프리셋, 보고) → 판정(`verdict` — §4.3 의 표를 위에서부터)

만 한다. 시계는 인자다.

증인은 2026-11-06 의 Xcode 사고다(§1.3). 그날 바뀐 것은 머신이었지 코드가 아니었는데, rcm 은
「도구가 있다」만 보고 열흘 동안 깨진 머신으로 iOS QA 를 보냈다. 지문이 바뀌면 그 머신은
점검을 **현재 지문으로** 다시 통과하기 전까지 `checks` 가 붙은 일을 받지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from remote_ci_monitor.core.model import MODE_GIT_REF, PLACEMENT_CAPABLE

if TYPE_CHECKING:
    from remote_ci_monitor.core.model import Preset

LOCAL_WORKER = "@local"

PROBE_OK = "ok"
PROBE_ERROR = "error"
PROBE_MISSING = "missing"
PROBE_TIMEOUT = "timeout"

ELIGIBLE = "eligible"
INELIGIBLE = "ineligible"
UNKNOWN = "unknown"

CHECK_PASSED = "passed"
CHECK_RUNNING = "running"
CHECK_FAILED = "failed"
CHECK_NEEDED = "needed"

CODE_REPORT_MISSING = "report_missing"
CODE_REPORT_STALE = "report_stale"
CODE_TOOL_MISSING = "tool_missing"
CODE_WORKSPACE_TOOL = "workspace_tool"
CODE_CHECK_FAILED = "check_failed"
CODE_CHECK_RUNNING = "check_running"
CODE_CHECK_NEEDED = "check_needed"
CODE_FINGERPRINT_UNKNOWN = "fingerprint_unknown"
CODE_OK = "ok"
# M7 PR1 — 돌 수 있나의 새 줄 여덟(결정 520~523). 판정표에서 `workspace_tool` 다음 · `checks` 앞
CODE_OS_MISMATCH = "os_mismatch"
CODE_SCRIPT_MISSING = "script_missing"
CODE_REPO_NOT_ON_MACHINE = "repo_not_on_machine"
CODE_NEEDS_SECRETS = "needs_secrets"
CODE_DISK_SHORT = "disk_short"
CODE_MEMORY_SHORT = "memory_short"
CODE_GPU_BUSY = "gpu_busy"
CODE_FACTS_MISSING = "facts_missing"
#: 표본이 「GPU 가 없다」고 말하는 `gpu_note_code`. `no_sampler`(nvidia-smi 가 없는 Linux) ·
#: `sampler_failed` · 꺼 둔 표본(`[host] gpu = "off"`, note `disabled`)은 없다가 아니라 모른다
_NO_GPU_NOTES = frozenset({"no_gpu"})
#: 새 줄 여덟 — `_TOOL_CODES` 와 같은 대접을 받아 풀 잡을 막지 않는다(결정 520, F21)
PLACEMENT_CODES = frozenset(
    {
        CODE_OS_MISMATCH,
        CODE_SCRIPT_MISSING,
        CODE_REPO_NOT_ON_MACHINE,
        CODE_NEEDS_SECRETS,
        CODE_DISK_SHORT,
        CODE_MEMORY_SHORT,
        CODE_GPU_BUSY,
        CODE_FACTS_MISSING,
    }
)

#: 정규화한 값의 상한(§4.1). 화면 한 줄에 들어가야 하고, 출력이 길수록 매번 흔들린다.
PROBE_VALUE_MAX = 120
#: 앞에서 몇 줄을 쓰나. `xcodebuild -version` 은 두 줄(버전 · 빌드)이다.
PROBE_LINES = 2

# C0 제어문자(탭·줄바꿈 포함) · DEL · C1. ANSI 색의 ESC 도 여기서 빠진다.
#
# 서식 글자(유니코드 범주 Cf: 폭 없는 글자 · bidi 표시 · BOM · 소프트 하이픈)도 뺀다 — 그것만 찍은
# 프로브가 값이 있는 것으로 읽히지 않게 한다(M8 검토 2라운드 N10)
_CONTROL = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u00ad\u0600-\u0605\u061c\u06dd\u070f\u180e\u200b-\u200f"
    r"\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff\ufff9-\ufffb]"
)

#: 「점검 중」으로 세는 잡 상태. 예약한 점검(M5s `scheduled`)도 센다 — 아니면 그 시각을 기다리는
#: 동안 자동 점검이 하나 더 걸린다
_ACTIVE_JOB_STATES = frozenset({"uploading", "queued", "running", "cancelling", "scheduled"})
_FAILED_JOB_STATES = frozenset({"failed", "timed_out"})


@dataclass(frozen=True)
class ProbeResult:
    state: str  # PROBE_*
    #: ok → 정규화 문자열 · error → "exit N" · missing/timeout → None
    value: str | None
    #: timeout 이라 앞 값을 이어 쓴 것(결정 90)
    stale: bool = False


@dataclass(frozen=True)
class Fingerprint:
    #: timeout 인 프로브는 앞 값(stale=True)으로 채워진다. 앞 값이 없으면 timeout 그대로.
    probes: Mapping[str, ProbeResult]
    #: 앞 값 없는 timeout 이 하나라도 있으면 None(모름)
    hash: str | None
    stale: bool


@dataclass(frozen=True)
class PresetFacts:
    missing_tools: tuple[str, ...] = ()
    #: PATH 의 상대 항목에만 있을 수 있는 도구 — 작업 공간이 와야 안다(결정 93)
    workspace_tools: tuple[str, ...] = ()
    missing_passthrough: tuple[str, ...] = ()
    #: M7 — 워커가 없다고 보고한 절대 경로(명세의 `paths` 가운데). None = 워커가 그 칸을 안 보냈다
    #: (옛 워커) — 「없음」이 아니라 「모름」이다
    missing_paths: tuple[str, ...] | None = None
    #: M7 — 그 보고가 답한 경로 목록(서버가 받을 때 명세의 `paths` 로 적는다). None = 모른다(옛 값).
    #: 지금 명세의 목록과 다르면 늘어난 경로는 「없다고 답하지 않음」이 아니라 모름이다
    asked_paths: tuple[str, ...] | None = None


@dataclass(frozen=True)
class CapabilityReport:
    worker: str
    generation: str
    host_key: str
    accept_any: bool
    fingerprint: Fingerprint
    presets: Mapping[str, PresetFacts]
    measured_at: datetime
    #: M7 — 그 워커의 `[[repos]]` 이름들(URL · 토큰 없음). None = 워커가 그 칸을 안 보냈다(옛 워커)
    repos: tuple[str, ...] | None = None


@dataclass(frozen=True)
class SampleFacts:
    """판정이 호스트 표본에서 읽는 것(M7 결정 522). 표본이 없거나 낡았으면 이 값 자체가 없다
    (`VerdictInputs.sample = None`). 칸 하나를 모르면 그 칸만 None 이다."""

    os: str | None = None
    disk_free_bytes: int | None = None
    memory_total_bytes: int | None = None
    memory_used_bytes: int | None = None
    gpu_util_pct: float | None = None
    #: 표본의 `gpu_note_code`(`no_gpu` · `no_sampler` · `sampler_failed`). GPU 가 있으면 None
    gpu_note_code: str | None = None


@dataclass(frozen=True)
class VerdictInputs:
    """`verdict` 가 새 줄에 쓰는 바깥 사실 넷(M7 §4.1 「자리」). 서버의 `_verdict` 한 곳이 넘긴다.
    이것을 주지 않으면(None) 새 줄은 건너뛴다 — 다른 호출자와 기존 시험의 답은 그대로다."""

    #: 그 워커의 호스트 표본에서 읽은 것. None = 표본이 없거나 낡았다
    sample: SampleFacts | None = None
    #: 원격 머신인가(`@local` 은 거짓)
    remote: bool = False
    #: 그 프리셋이 저장소 릴리스 프로파일의 역할에 적혀 있나(비밀이 필요한 프리셋)
    role_preset: bool = False
    #: 서버가 명세에 실은 절대 경로(`script_paths`) — 이 프리셋이 스크립트를 요구하는지 안다
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class CheckRecord:
    preset: str
    job_id: int
    job_state: str  # 잡 상태 그대로
    fingerprint_hash: str | None


@dataclass(frozen=True)
class Verdict:
    state: str  # ELIGIBLE · INELIGIBLE · UNKNOWN
    code: str
    detail: Mapping[str, Any] = field(default_factory=dict)


# ── ① 프로브 출력 ─────────────────────────────────────────────────────────────


def normalize_probe_output(
    output: bytes | str | None,
    returncode: int | None,
    *,
    missing: bool = False,
    timed_out: bool = False,
) -> ProbeResult:
    """프로브 한 번의 결과를 지문에 넣을 모양으로(§4.1).

    실패(exit ≠ 0)의 출력은 **버린다** — 실패 문구에는 경로가 섞이기 쉽고 값이 매번 흔들려
    지문을 출렁이게 한다. 코드만 남긴다.
    """
    if missing:
        return ProbeResult(PROBE_MISSING, None)
    if timed_out:
        return ProbeResult(PROBE_TIMEOUT, None)
    if returncode is None or returncode != 0:
        return ProbeResult(PROBE_ERROR, f"exit {returncode}")
    if output is None:
        return ProbeResult(PROBE_OK, "")
    text = output.decode("utf-8", errors="replace") if isinstance(output, bytes) else output
    lines: list[str] = []
    for raw in text.splitlines():
        line = _CONTROL.sub("", raw).strip()
        if line:
            lines.append(line)
        if len(lines) >= PROBE_LINES:
            break
    # 자른 뒤에도 다듬는다: 120 번째 글자가 빈칸이면 같은 출력이 코디네이터와 워커에서 끝의 빈칸
    # 하나로 갈려 `differs` 가 된다(서버는 워커의 값을 다시 다듬는다)
    return ProbeResult(PROBE_OK, " · ".join(lines)[:PROBE_VALUE_MAX].strip())


def strip_control(text: str) -> str:
    """제어문자(C0 · DEL · C1)를 지운다 — 원격 워커가 보낸 문자열을 저장 · 표시하기 전에."""
    return _CONTROL.sub("", text)


# ── ② 지문 ───────────────────────────────────────────────────────────────────


def fingerprint_hash(probes: Mapping[str, ProbeResult]) -> str:
    """(이름, 상태, 값) 의 정렬된 JSON 의 sha256 앞 16자. timeout 은 안 들어간다(결정 90).

    `stale` 은 안 들어간다 — 이어 쓴 값은 같은 값이다. 경계가 있는 JSON 으로 묶으므로
    `ab`+`c` 와 `a`+`bc` 가 같아지지 않는다.
    """
    items = sorted(
        [name, p.state, p.value] for name, p in probes.items() if p.state != PROBE_TIMEOUT
    )
    text = json.dumps(items, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def settle_fingerprint(
    current: Mapping[str, ProbeResult], previous: Mapping[str, ProbeResult] | None
) -> Fingerprint:
    """이번 측정을 지문으로 굳힌다. timeout 은 앞 값을 잇고 `stale`, 앞 값이 없으면 모른다.

    앞 보고에만 있고 이번에 안 잰 프로브(설정에서 뺀 것)는 되살리지 않는다.
    """
    settled: dict[str, ProbeResult] = {}
    unknown = False
    stale = False
    for name, result in current.items():
        if result.state != PROBE_TIMEOUT:
            settled[name] = result
            continue
        before = (previous or {}).get(name)
        if before is None or before.state == PROBE_TIMEOUT:
            settled[name] = result
            unknown = True
            continue
        settled[name] = ProbeResult(before.state, before.value, stale=True)
        stale = True
    return Fingerprint(
        probes=settled,
        hash=None if unknown else fingerprint_hash(settled),
        stale=stale or unknown,
    )


def changed_probes(
    old: Mapping[str, ProbeResult] | None, new: Mapping[str, ProbeResult]
) -> dict[str, tuple[str | None, str | None]]:
    """바뀐 프로브 → (앞 값, 새 값). 첫 보고(앞이 없음)는 비교할 것이 없다 — 빈 dict.

    상태가 바뀐 것도(ok → missing) 바뀐 것이다. 이어 쓴(stale) 값은 같은 값이다.
    """
    if old is None:
        return {}
    out: dict[str, tuple[str | None, str | None]] = {}
    for name in [*old, *(n for n in new if n not in old)]:
        a = old.get(name)
        b = new.get(name)
        if a is not None and b is not None and (a.state, a.value) == (b.state, b.value):
            continue
        if a is None and b is None:
            continue
        out[name] = (a.value if a is not None else None, b.value if b is not None else None)
    return out


# ── ③ 점검 상태 ───────────────────────────────────────────────────────────────


def check_state(
    records: Sequence[CheckRecord], fingerprint_hash: str | None
) -> tuple[str, CheckRecord | None]:
    """현재 지문으로 돈 점검 잡들 → CHECK_*.

    다른 지문의 기록은 아무것도 증명하지 않는다(Xcode 26.5 의 통과는 27.2 에서 무효).
    지문을 모르면(None) 무엇과도 맞추지 않는다.

    가장 새 잡이 돌고 있으면 「점검 중」. 아니면 **판정(통과 · 실패)이 난 가장 새 잡**이 답이다 —
    판정 없이 끝난 잡(취소 · 유실)은 아무것도 증명하지 않으므로 앞선 판정을 지우지 않는다(결정
    107, 2026-11-17). 판정 난 잡이 하나도 없으면 「점검 필요」(그 마지막 잡을 근거로 싣는다).
    """
    if fingerprint_hash is None:
        return CHECK_NEEDED, None
    mine = sorted(
        (r for r in records if r.fingerprint_hash == fingerprint_hash), key=lambda r: r.job_id
    )
    if not mine:
        return CHECK_NEEDED, None
    latest = mine[-1]
    if latest.job_state in _ACTIVE_JOB_STATES:
        return CHECK_RUNNING, latest
    for record in reversed(mine):
        if record.job_state == "succeeded":
            return CHECK_PASSED, record
        if record.job_state in _FAILED_JOB_STATES:
            return CHECK_FAILED, record
    # cancelled · lost 뿐 — 아무것도 증명하지 않았다
    return CHECK_NEEDED, latest


# ── ④ 판정 ───────────────────────────────────────────────────────────────────


#: 보고 시각이 지금보다 이만큼(초)까지 앞서도 낡은 것으로 치지 않는다 — 시계의 작은 어긋남
CLOCK_SKEW_SECONDS = 60


def report_staleness(
    report: CapabilityReport,
    *,
    generation: str,
    now: datetime,
    max_age_seconds: float,
) -> dict[str, Any] | None:
    """낡은 보고인가 — 세대가 지금 설정과 다르거나 잰 지 `max_age_seconds` 를 넘었으면 이유를
    돌려주고 아니면 None. `verdict` 의 `report_stale` 과 재사용의 「지금 지문」(M11)이 같은 규칙
    하나를 쓴다."""
    if report.generation != generation:
        return {"reason": "generation"}
    age = (now - report.measured_at).total_seconds()
    if age > max_age_seconds:
        return {"reason": "age", "age_seconds": int(age)}
    if age < -CLOCK_SKEW_SECONDS:
        # 서버 시계가 뒤로 갔다 — 나이가 음수인 보고가 오래도록 신선해 보이지 않게 한다
        return {"reason": "clock", "age_seconds": int(age)}
    return None


#: 명세의 `paths` 에 싣는 절대 경로의 상한 — 프리셋 하나의 명령이 만드는 목록이 선 위로 새지 않게
MAX_SCRIPT_PATHS = 16
_GIB = 1024**3
_MAX_BYTES = 2**63


def script_paths(argv: Sequence[str], exists: Callable[[str], bool]) -> tuple[str, ...]:
    """프리셋 명령에서 워커가 있는지 볼 절대 경로를 고른다(M7 결정 521).

    `argv[0]` 이 절대 경로면 싣는다 — 분배기에 없어도 싣는다(그 컴퓨터에 없으면 `script_missing`).
    뒤 인자 가운데서는 절대 경로이면서 분배기에 **실제로 있는** 것만 싣는다. 결과를 쓸 위치처럼
    분배기에도 없는 경로를 묻지 않는다. 같은 경로는 한 번, 차례는 선언 순서, 상한은
    `MAX_SCRIPT_PATHS` 다. `exists` 는 분배기의 파일 시스템을 보는 함수다(시험이 바꾼다)."""
    out: list[str] = []
    for index, arg in enumerate(argv):
        if not isinstance(arg, str) or not arg.startswith("/") or "\x00" in arg:
            continue
        if index > 0 and not exists(arg):
            continue
        if arg not in out:
            out.append(arg)
        if len(out) >= MAX_SCRIPT_PATHS:
            break
    return tuple(out)


def _whole(value: Any) -> int | None:
    """bool 이 아닌 정수이고 한 컴퓨터의 바이트 수로 말이 되는 것만(0 이상 2**63 미만)."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value < _MAX_BYTES else None


def _percent(value: Any) -> float | None:
    """bool 이 아닌 유한한 수이고 사용률로 말이 되는 것만(0~100). 아주 큰 수도 예외 없이 거른다."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        f = float(value)
    except OverflowError:
        return None
    return f if f == f and 0.0 <= f <= 100.0 else None


def sample_facts(sample: Any) -> SampleFacts:
    """호스트 표본(`HostSample`) → 판정이 읽는 것. 못 읽었거나 말이 안 되는 칸은 None(그 칸만
    모른다). 워커가 보낸 값이라 아주 큰 수 · 음수 · 글자를 믿지 않고, `os` 의 제어 글자는 뺀다 —
    이 글은 `detail.have` 로 화면과 터미널에 나간다."""
    memory = sample.memory if isinstance(sample.memory, Mapping) else {}
    disk = sample.disk if isinstance(sample.disk, Mapping) else {}
    gpu = sample.gpu if isinstance(sample.gpu, Mapping) else {}
    os_name = strip_control(sample.os).strip() if isinstance(sample.os, str) else ""
    note = sample.gpu_note_code if isinstance(sample.gpu_note_code, str) else None
    if sample.gpu_note == "disabled":
        note = "sampler_off"  # 꺼 둔 것이지 GPU 가 없는 것이 아니다
    return SampleFacts(
        os=os_name or None,
        disk_free_bytes=_whole(disk.get("free_bytes")),
        memory_total_bytes=_whole(memory.get("total_bytes")),
        memory_used_bytes=_whole(memory.get("used_bytes")),
        gpu_util_pct=_percent(gpu.get("util_pct")),
        gpu_note_code=note,
    )


def _file_name(path: str) -> str:
    """경로의 파일 이름(끝의 `/` 는 뗀다 — `/opt/data/` 는 `data`). 이름이 없으면 `/`."""
    return path.rstrip("/").rsplit("/", 1)[-1] or "/"


def _gib_down(size: int) -> float:
    """바이트 → GiB, 소수 첫째 자리에서 **내린다** — 1바이트 모자란 20 GiB 가 「20.0 GB 남음, 20 GB
    필요」로 읽히지 않게."""
    return math.floor(size / _GIB * 10) / 10


def _placement_row(
    preset: Preset, facts: PresetFacts, report: CapabilityReport, inputs: VerdictInputs
) -> Verdict | None:
    """새 줄 여덟(M7 §4.1) — 표의 차례대로 먼저 걸리는 것. 아무것도 안 걸리면 None.

    요구가 있는 줄만 그 사실을 본다. 사실을 모르는 줄은 `missing` 에 모아 두고, 어느 줄도
    「안 된다」로 걸리지 않았을 때만 `facts_missing`(모름) 이다 — 확실히 안 되는 것이 모르는 것보다
    앞이다."""
    needs = preset.needs
    sample = inputs.sample
    missing: list[str] = []
    if needs.os:
        if sample is None or sample.os is None:
            missing.append("os")
        elif sample.os not in needs.os:
            return Verdict(
                INELIGIBLE, CODE_OS_MISMATCH, {"need": list(needs.os), "have": sample.os}
            )
    if inputs.paths:
        wanted = set(inputs.paths)
        if facts.missing_paths is None or (
            facts.asked_paths is not None and not wanted <= set(facts.asked_paths)
        ):
            # 옛 워커이거나 지금 목록에 보고가 묻지 않은 경로가 있다(목록이 늘었다).
            # 묻지 않은 경로는
            # 「있다」가 아니라 모른다. 목록에서 빠지기만 했으면 막지 않는다
            missing.append("paths")
        elif any(m in wanted for m in facts.missing_paths):
            # 파일 이름만 — 경로는 홈 폴더 이름을 담고 이 판정은 토큰 없는 읽기에도 나간다(PK2).
            # 지금 목록에서 빠진 경로의 「없음」은 쓰지 않는다
            names = list(dict.fromkeys(_file_name(m) for m in facts.missing_paths if m in wanted))
            return Verdict(INELIGIBLE, CODE_SCRIPT_MISSING, {"names": names})
    if list(preset.source_modes) == [MODE_GIT_REF] and preset.repo:
        if report.repos is None:
            missing.append("repos")
        elif preset.repo not in report.repos:
            return Verdict(INELIGIBLE, CODE_REPO_NOT_ON_MACHINE, {"repo": preset.repo})
    if inputs.remote and inputs.role_preset and preset.placement == PLACEMENT_CAPABLE:
        return Verdict(INELIGIBLE, CODE_NEEDS_SECRETS)
    if needs.disk_gb is not None:
        if sample is None or sample.disk_free_bytes is None:
            missing.append("disk")
        elif sample.disk_free_bytes < needs.disk_gb * _GIB:
            free = _gib_down(sample.disk_free_bytes)
            return Verdict(INELIGIBLE, CODE_DISK_SHORT, {"need_gb": needs.disk_gb, "free_gb": free})
    if needs.memory_gb is not None:
        if sample is None or sample.memory_total_bytes is None or sample.memory_used_bytes is None:
            missing.append("memory")
        else:
            left = max(0, sample.memory_total_bytes - sample.memory_used_bytes)
            if left < needs.memory_gb * _GIB:
                detail: dict[str, Any] = {"need_gb": needs.memory_gb, "free_gb": _gib_down(left)}
                if needs.memory_gb * _GIB > sample.memory_total_bytes:
                    # 그 컴퓨터의 전체보다 많이 필요하다: 기다려도 안 풀린다(`held_by_load` 아님)
                    detail["exceeds_total"] = True
                return Verdict(INELIGIBLE, CODE_MEMORY_SHORT, detail)
    if needs.gpu_max_percent is not None:
        if sample is None:
            missing.append("gpu")
        elif sample.gpu_util_pct is not None:
            if sample.gpu_util_pct > needs.gpu_max_percent:
                detail = {"max": needs.gpu_max_percent, "util": sample.gpu_util_pct}
                return Verdict(INELIGIBLE, CODE_GPU_BUSY, detail)
        elif sample.gpu_note_code in _NO_GPU_NOTES:
            detail = {"max": needs.gpu_max_percent, "util": None, "note": "no_gpu"}
            return Verdict(INELIGIBLE, CODE_GPU_BUSY, detail)
        else:
            missing.append("gpu")  # 샘플러가 실패했거나 표본에 GPU 칸이 없다 — 모른다
    if missing:
        return Verdict(UNKNOWN, CODE_FACTS_MISSING, {"facts": missing})
    return None


def verdict(
    preset: Preset,
    report: CapabilityReport | None,
    *,
    generation: str,
    now: datetime,
    max_age_seconds: float,
    check_records: Sequence[CheckRecord] = (),
    inputs: VerdictInputs | None = None,
) -> Verdict:
    """(프리셋, 그 워커의 최신 보고) → 판정. §4.3 의 표를 위에서부터, 첫 번째로 걸리는 것.

    `max_age_seconds` 는 호출자가 이미 `3 × probe_interval_seconds` 로 곱해서 넘긴다.
    `missing_passthrough` 는 판정에 안 들어간다(결정 92 — 빈 값이 의도일 수 있다).
    """
    if report is None:
        return Verdict(UNKNOWN, CODE_REPORT_MISSING)
    stale = report_staleness(
        report, generation=generation, now=now, max_age_seconds=max_age_seconds
    )
    if stale is not None:
        return Verdict(UNKNOWN, CODE_REPORT_STALE, stale)
    facts = report.presets.get(preset.name)
    if facts is None:
        return Verdict(UNKNOWN, CODE_REPORT_MISSING)
    if facts.missing_tools:
        return Verdict(INELIGIBLE, CODE_TOOL_MISSING, {"tools": list(facts.missing_tools)})
    if facts.workspace_tools:
        return Verdict(UNKNOWN, CODE_WORKSPACE_TOOL, {"tools": list(facts.workspace_tools)})
    # any-capable 은 새 줄을 `checks` 앞에서, pool 은 뒤에서 본다(결정 520). pool 잡은 새 이유로
    # 막히지 않는다. 오늘 `check_needed` 로 걸리던 프리셋은 그대로 걸리고, 새 이유는 「할 수
    # 있다」던 곳에만 정보로 나온다
    capable = preset.placement == PLACEMENT_CAPABLE
    if inputs is not None and capable:
        row = _placement_row(preset, facts, report, inputs)
        if row is not None:
            return row
    gated = _checks_verdict(preset, report, check_records)
    if inputs is not None and not capable and gated.code == CODE_OK:
        row = _placement_row(preset, facts, report, inputs)
        if row is not None:
            return row
    return gated


def _checks_verdict(
    preset: Preset, report: CapabilityReport, check_records: Sequence[CheckRecord]
) -> Verdict:
    """`checks` 줄 — 현재 지문으로 통과해야 하는 점검들(M5n §4.3)."""
    checks = tuple(preset.checks)
    if not checks:
        return Verdict(ELIGIBLE, CODE_OK)
    fp = report.fingerprint.hash
    if fp is None:
        return Verdict(UNKNOWN, CODE_FINGERPRINT_UNKNOWN)
    states: list[tuple[str, str, CheckRecord | None]] = []
    for name in checks:
        state, record = check_state([r for r in check_records if r.preset == name], fp)
        states.append((name, state, record))
    for wanted, verdict_state, code in (
        (CHECK_FAILED, INELIGIBLE, CODE_CHECK_FAILED),
        (CHECK_RUNNING, UNKNOWN, CODE_CHECK_RUNNING),
        (CHECK_NEEDED, UNKNOWN, CODE_CHECK_NEEDED),
    ):
        for name, state, record in states:
            if state == wanted:
                detail: dict[str, Any] = {"check": name}
                if record is not None:
                    detail["job_id"] = record.job_id
                return Verdict(verdict_state, code, detail)
    return Verdict(ELIGIBLE, CODE_OK)


# ── ⑤ 코디네이터와 견주기(M8 §4.4) ────────────────────────────────────────────

MATCH_SAME = "same"
MATCH_DIFFERS = "differs"
MATCH_MISSING = "missing"
MATCH_UNCOMPARED = "uncompared"
MATCH_NOT_NEEDED = "not_needed"


def probe_match(applies: bool, reference: str | None, state: str | None, value: str | None) -> str:
    """이 컴퓨터의 프로브 하나가 코디네이터의 기준값과 맞는가 — 낱말 하나(MATCH_*).

    서버의 `/api/machines` 와 서브의 doctor 가 이 함수 하나를 쓴다. 비교는 정규화한 값이 글자
    그대로 같은지다(오너의 답 M8-3 (a)). 순서가 규칙이다: 적용되지 않으면 「해당 없음」, 기준값을
    모르면(레인 0 · 아직 안 잼 · 옛 서버) 무엇이든 「견주지 못함」, 이 컴퓨터에 없으면 「없음」, 이
    컴퓨터의 프로브가 값을 못 냈으면(오류 · 시한 초과) 「견주지 못함」이다. 모르는 것을 「같다」로
    세지 않는다."""
    if not applies:
        return MATCH_NOT_NEEDED
    # 아무것도 안 찍은 프로브(빈 글)는 값이 없는 것이다 — 둘 다 비었다고 「같다」 가 되지 않는다
    if not reference:
        return MATCH_UNCOMPARED
    if state == PROBE_MISSING:
        return MATCH_MISSING
    if state != PROBE_OK or not value:
        return MATCH_UNCOMPARED
    return MATCH_SAME if value == reference else MATCH_DIFFERS


def applying_probes(
    requires: Iterable[Iterable[str]], version_probes: Mapping[str, str]
) -> frozenset[str]:
    """어느 컴퓨터에 **적용되는** 프로브의 이름들 — 그 컴퓨터가 받을 수 있는 프리셋 가운데 하나가
    `requires` 로 도구를 요구하고, 그 도구의 `version_probe`(없으면 도구 이름)가 그 프로브다.
    `requires` 는 프리셋마다의 `requires` 목록이고(경로면 끝 이름만 본다), `version_probes` 는 도구
    이름 → 프로브 이름이다. 적용되지 않는 프로브는 설치 목록에도 「견주지 못함」에도 들지 않는다."""
    out: set[str] = set()
    for one in requires:
        for item in one:
            tool = item.rsplit("/", 1)[-1]
            out.add(version_probes.get(tool, tool))
    return frozenset(out)


# ── 호스트 ───────────────────────────────────────────────────────────────────


def host_key_from(raw_hardware_id: str | None, worker: str) -> str:
    """하드웨어 UUID 의 sha256 앞 16자. 못 읽었으면 `worker:<w>`(그 워커 혼자 한 호스트).

    원문은 어디에도 남기지 않는다 — 해시만 나간다.
    """
    raw = (raw_hardware_id or "").strip()
    if not raw:
        return f"worker:{worker}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


__all__ = [
    "CHECK_FAILED",
    "CHECK_NEEDED",
    "CHECK_PASSED",
    "CHECK_RUNNING",
    "ELIGIBLE",
    "INELIGIBLE",
    "LOCAL_WORKER",
    "MATCH_DIFFERS",
    "MATCH_MISSING",
    "MATCH_NOT_NEEDED",
    "MATCH_SAME",
    "MATCH_UNCOMPARED",
    "PROBE_ERROR",
    "PROBE_MISSING",
    "PROBE_OK",
    "PROBE_TIMEOUT",
    "UNKNOWN",
    "PLACEMENT_CODES",
    "SampleFacts",
    "VerdictInputs",
    "CapabilityReport",
    "CheckRecord",
    "Fingerprint",
    "PresetFacts",
    "ProbeResult",
    "Verdict",
    "applying_probes",
    "changed_probes",
    "check_state",
    "fingerprint_hash",
    "host_key_from",
    "normalize_probe_output",
    "probe_match",
    "sample_facts",
    "script_paths",
    "settle_fingerprint",
    "strip_control",
    "verdict",
]
