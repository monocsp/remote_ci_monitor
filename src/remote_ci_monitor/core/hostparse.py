"""호스트 자원 파서 — macOS(vm_stat · top · ps · ioreg · sysctl) · Linux(/proc/* · ps · nvidia-smi)
· Windows(`GetSystemTimes` · `GlobalMemoryStatusEx` 의 숫자).

순수 함수만 있다. 명령을 부르지도, 파일을 읽지도 않는다(그건 `hostsample.py`). 값이 없으면 `None`
(0 이 아니다). 입력이 이상해도 예외 대신 `None` 을 돌려준다 — 화면은 「모름」을 「0」과 다르게
그린다.
규칙은 `docs/m1-workplan.md` 1절.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from remote_ci_monitor.core.model import HostSample

PAGE_SIZE_DEFAULT = 4096
STALE_MULTIPLIER = 3.0

_VM_PAGE_SIZE_RE = re.compile(r"page size of (\d+) bytes")
_VM_LINE_RE = re.compile(r"^\s*Pages ([A-Za-z ]+?):\s+(\d+)\.?\s*$")
_VM_KEY_MAP = {
    "free": "free",
    "active": "active",
    "inactive": "inactive",
    "speculative": "speculative",
    "wired down": "wired",
    "occupied by compressor": "compressor",
    "throttled": "throttled",
    "purgeable": "purgeable",
    "stored in compressor": "stored_in_compressor",
}
_TOP_CPU_RE = re.compile(
    r"CPU usage:\s*([\d.]+)%\s*user,\s*([\d.]+)%\s*sys,\s*([\d.]+)%\s*idle", re.IGNORECASE
)
_TOP_LOAD_RE = re.compile(r"Load Avg:\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)")
_PS_LINE_RE = re.compile(r"^\s*([\d.]+)\s+(\d+)\s+(.+?)\s*$")
_IOREG_PERF_RE = re.compile(r'"PerformanceStatistics"\s*=\s*\{([^}]*)\}')
_IOREG_KV_RE = re.compile(r'"([^"]+)"\s*=\s*(-?\d+)')
_LOADAVG_RE = re.compile(r"^\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)")
_MEMINFO_RE = re.compile(r"^(\w+):\s+(\d+)\s*kB", re.MULTILINE)
_NVIDIA_ERROR_HINTS = ("failed", "error", "not found", "couldn't", "unable")


def _float(text: str) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _round(v: float | None, digits: int = 2) -> float | None:
    return None if v is None else round(v, digits)


# ── macOS ────────────────────────────────────────────────────────────────────


def parse_vm_stat(text: str) -> dict[str, int] | None:
    """`vm_stat` → 페이지 수 dict(+ `page_size`). 「Pages …:」 줄이 하나도 없으면 None."""
    if not text:
        return None
    out: dict[str, int] = {}
    m = _VM_PAGE_SIZE_RE.search(text)
    out["page_size"] = int(m.group(1)) if m else PAGE_SIZE_DEFAULT
    for line in text.splitlines():
        lm = _VM_LINE_RE.match(line)
        if not lm:
            continue
        raw_key = lm.group(1).strip().lower()
        key = _VM_KEY_MAP.get(raw_key, raw_key.replace(" ", "_"))
        out[key] = int(lm.group(2))
    if len(out) == 1:  # page_size 뿐
        return None
    return out


def mac_memory(vm: dict[str, int] | None, total_bytes: int | None) -> dict[str, int | None]:
    """used = (active + wired + compressor) × page_size. compressed = compressor × page_size."""
    used: int | None = None
    compressed: int | None = None
    if vm:
        page = vm.get("page_size") or PAGE_SIZE_DEFAULT
        parts = [vm.get("active"), vm.get("wired"), vm.get("compressor")]
        if all(p is not None for p in parts):
            used = sum(parts) * page  # type: ignore[arg-type]
        if vm.get("compressor") is not None:
            compressed = vm["compressor"] * page
    return {"total_bytes": total_bytes, "used_bytes": used, "compressed_bytes": compressed}


def parse_top_cpu(text: str) -> dict[str, float | None] | None:
    """`top -l 2 -n 0 -s 1` 의 **마지막** CPU usage 줄. 첫 표본은 부팅 이후 누적이라 버린다."""
    if not text:
        return None
    matches = _TOP_CPU_RE.findall(text)
    if not matches:
        return None
    user_s, sys_s, idle_s = matches[-1]  # mutcheck ⑤ 표적: 마지막 표본
    user, sys_, idle = _float(user_s), _float(sys_s), _float(idle_s)
    busy = None if idle is None else round(100.0 - idle, 2)
    return {"user": _round(user), "sys": _round(sys_), "idle": _round(idle), "busy": busy}


def parse_top_load(text: str) -> tuple[float, float, float] | None:
    if not text:
        return None
    matches = _TOP_LOAD_RE.findall(text)
    if not matches:
        return None
    a, b, c = (_float(x) for x in matches[-1])
    if a is None or b is None or c is None:
        return None
    return (a, b, c)


def parse_ps(text: str, limit: int = 5) -> list[dict[str, Any]]:
    """`%cpu rss comm` 줄 → cpu 내림차순 limit 개. comm 은 basename, rss 는 KiB → MB 정수."""
    if not text or limit <= 0:
        return []
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        m = _PS_LINE_RE.match(line)
        if not m:
            continue
        cpu = _float(m.group(1))
        if cpu is None:
            continue
        rss_kib = int(m.group(2))
        comm = m.group(3).strip()
        if not comm:
            continue
        rows.append(
            {
                "comm": comm.rstrip("/").rsplit("/", 1)[-1] or comm,
                "cpu": round(cpu, 1),
                "rss_mb": int(round(rss_kib / 1024)),
            }
        )
    rows.sort(key=lambda r: r["cpu"], reverse=True)
    return rows[:limit]


def parse_ioreg_gpu(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """`ioreg -r -d 1 -w 0 -c IOAccelerator` 의 PerformanceStatistics → (gpu dict, note).

    Apple Silicon 은 통합 메모리라 `mem_total_bytes` 는 None. 가속기가 여럿이면
    PerformanceStatistics 가 있는 것만 모아 util 은 max, 메모리는 합(Codex M1 리뷰 8).
    """
    if not text:
        return None, "no IOAccelerator PerformanceStatistics"
    blocks = _IOREG_PERF_RE.findall(text)
    if not blocks:
        return None, "no IOAccelerator PerformanceStatistics"
    utils: list[int] = []
    mems: list[int] = []
    for block in blocks:  # 가속기가 여럿이면 util 은 max, 메모리는 합
        stats = {key: int(value) for key, value in _IOREG_KV_RE.findall(block)}
        if "Device Utilization %" in stats:
            utils.append(stats["Device Utilization %"])
        if "In use system memory" in stats:
            mems.append(stats["In use system memory"])
    if not utils and not mems:
        return None, "PerformanceStatistics without utilization or memory keys"
    util = max(utils) if utils else None
    mem = sum(mems) if mems else None
    return (
        {
            "util_pct": util,
            "mem_used_bytes": mem,
            "mem_total_bytes": None,
            "source": "ioreg",
        },
        None,
    )


def parse_sysctl_int(text: str) -> int | None:
    if not text:
        return None
    try:
        return int(text.strip().split()[0])
    except (ValueError, IndexError):
        return None


# ── Linux ────────────────────────────────────────────────────────────────────


def parse_proc_loadavg(text: str) -> tuple[float, float, float] | None:
    if not text:
        return None
    m = _LOADAVG_RE.match(text)
    if not m:
        return None
    a, b, c = (_float(x) for x in m.groups())
    if a is None or b is None or c is None:
        return None
    return (a, b, c)


def parse_proc_meminfo(text: str) -> dict[str, int | None]:
    """MemTotal · MemAvailable(kB) → bytes. MemAvailable 이 없으면(옛 커널) used 는 None."""
    values = {k: int(v) for k, v in _MEMINFO_RE.findall(text or "")}
    total = values.get("MemTotal")
    available = values.get("MemAvailable")
    return {
        "total_bytes": total * 1024 if total is not None else None,
        "used_bytes": (total - available) * 1024
        if total is not None and available is not None
        else None,
        "compressed_bytes": None,
    }


def _cpu_fields(text: str) -> list[int] | None:
    for line in (text or "").splitlines():
        if line.startswith("cpu "):
            try:
                return [int(x) for x in line.split()[1:]]
            except ValueError:
                return None
    return None


def parse_proc_stat_cpu(first: str, second: str) -> dict[str, float | None] | None:
    """두 /proc/stat 표본의 `cpu` 줄 차분. total 이 0 이면 None."""
    a = _cpu_fields(first)
    b = _cpu_fields(second)
    if a is None or b is None or len(a) < 4 or len(b) < 4:
        return None
    n = min(len(a), len(b))
    delta = [b[i] - a[i] for i in range(n)]
    if any(d < 0 for d in delta):  # 카운터가 줄었다(재부팅·오버플로) — 모른다
        return None
    total = sum(delta[:8])  # guest/guest_nice 는 user/nice 에 이미 포함돼 있어 뺀다
    if total <= 0:
        return None

    def at(i: int) -> int:
        return delta[i] if i < n else 0

    def pct(v: float) -> float:
        return round(min(100.0, max(0.0, v / total * 100)), 2)

    user = pct(at(0) + at(1))
    sys_ = pct(at(2) + at(5) + at(6))
    idle = pct(at(3) + at(4))
    return {"user": user, "sys": sys_, "idle": idle, "busy": round(100.0 - idle, 2)}


def parse_nvidia_smi(text: str) -> dict[str, Any] | None:
    """`--query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits`."""
    if not text:
        return None
    first = text.strip().splitlines()[0] if text.strip() else ""
    if not first:
        return None
    lowered = first.lower()
    if any(hint in lowered for hint in _NVIDIA_ERROR_HINTS):
        return None
    parts = [p.strip() for p in first.split(",")]
    if len(parts) < 3:
        return None
    try:
        util = int(float(parts[0]))
        used = int(float(parts[1]))
        total = int(float(parts[2]))
    except ValueError:
        return None
    return {
        "util_pct": util,
        "mem_used_bytes": used * 2**20,
        "mem_total_bytes": total * 2**20,
        "source": "nvidia-smi",
    }


# ── Windows ──────────────────────────────────────────────────────────────────


def windows_cpu(
    first: tuple[int, int, int] | None, second: tuple[int, int, int] | None
) -> dict[str, float | None] | None:
    """`GetSystemTimes` 를 두 번 읽은 (유휴, 커널, 사용자)의 차분. 커널 시간에는 유휴가 들어 있다
    (M5y M8). 하나라도 없거나 줄었거나 전체가 안 움직였으면 None."""
    if first is None or second is None:
        return None
    idle, kernel, user = (b - a for a, b in zip(first, second, strict=True))
    total = kernel + user
    if min(idle, kernel, user) < 0 or total <= 0:
        return None

    def pct(v: float) -> float:
        return round(min(100.0, max(0.0, v / total * 100)), 2)

    return {
        "user": pct(user),
        "sys": pct(kernel - idle),
        "idle": pct(idle),
        "busy": round(100.0 - pct(idle), 2),
    }


def windows_memory(status: tuple[int, int] | None) -> dict[str, int | None]:
    """`GlobalMemoryStatusEx` 의 (총량, 쓸 수 있는 양) 바이트. used 는 둘의 차다."""
    total, available = status or (None, None)
    return {
        "total_bytes": total,
        "used_bytes": None if total is None or available is None else total - available,
        "compressed_bytes": None,
    }


def windows_arch(machine: str | None) -> str | None:
    """`AMD64` · `ARM64` 를 macOS · Linux 가 쓰는 이름으로. 모르는 이름은 그대로 둔다."""
    return {"AMD64": "x86_64", "ARM64": "arm64"}.get((machine or "").upper(), machine or None)


# ── 공통 ─────────────────────────────────────────────────────────────────────


def stale(sampled_at: datetime, now: datetime, interval_seconds: float) -> bool:
    """표본 나이가 3×주기를 넘으면 낡았다. 정확히 3×주기는 아직 아니다."""
    age = (now - sampled_at).total_seconds()
    return age > STALE_MULTIPLIER * interval_seconds  # mutcheck ④ 표적


# ── 원격 워커가 보낸 표본 (M5b-2) ─────────────────────────────────────────────

_SAMPLE_STR_LIMIT = 200
_SAMPLE_TOP_LIMIT = 10
_SAMPLE_HISTORY_LIMIT = 60
#: 서버 샘플러(`hostsample.py`)가 내는 모양. 여기 없는 최상위 키는 **읽지 않고 버린다** — 워커가
#: 서버보다 새 버전이면 새 키를 보내는데(예: M5d-0 의 `gpu_note_code`), 그때 표본 전체를 버리면
#: 호스트 칸이 통째로 빈다. 값 검사는 아래 `_NESTED_KEYS` 가 키마다 그대로 한다.
_SAMPLE_KEYS = frozenset(
    {
        "interval_seconds",
        "os",
        "cores",
        "load",
        "cpu",
        "memory",
        "gpu",
        "disk",
        "gpu_note",
        "gpu_note_code",
        "top",
        "history",
    }
)
_SAMPLE_IGNORED = frozenset(
    {"name", "source", "sampled_at", "age_seconds", "stale"}
)  # 서버가 정한다
_NESTED_KEYS: dict[str, frozenset[str]] = {
    "cpu": frozenset({"user", "sys", "idle", "busy"}),
    "memory": frozenset({"total_bytes", "used_bytes", "compressed_bytes", "free_bytes"}),
    "gpu": frozenset({"source", "name", "model", "util_pct", "mem_used_bytes", "mem_total_bytes"}),
    "disk": frozenset({"used_bytes", "free_bytes", "total_bytes", "path"}),
    "top": frozenset({"pid", "comm", "cpu", "rss_mb"}),
    "history": frozenset({"at", "cpu_busy", "mem_used_bytes", "gpu_util_pct"}),
}
_NESTED_STR_KEYS = frozenset({"source", "name", "model", "comm", "at", "path"})
#: 말이 되는 범위(M7 2라운드: 아주 큰 수 · 음수가 판정의 계산을 터뜨리지 않게). 바이트 수는
#: 한 컴퓨터의 것이라 2**63 미만이고 사용률은 0~100 이다. 벗어난 칸만 모름(None)이고 표본
#: 전체를 버리지 않는다
_BYTE_KEYS = frozenset(
    {
        "total_bytes",
        "used_bytes",
        "compressed_bytes",
        "free_bytes",
        "mem_used_bytes",
        "mem_total_bytes",
    }
)
_PERCENT_KEYS = frozenset({"util_pct", "gpu_util_pct", "user", "sys", "idle", "busy", "cpu_busy"})
#: 부하 평균 · 표본 주기 · 코어 수의 말이 되는 위 값. 벗어나면 모름(주기는 기본 5초)이다
_MAX_LOAD = 1e6
_MAX_INTERVAL_SECONDS = 86400.0
_MAX_CORES = 100_000
_MAX_BYTES = 2**63


def _sensible(key: str, value: float | None) -> float | None:
    """`value` 가 그 칸에서 말이 되면 그대로, 아니면 None(모름)."""
    if value is None:
        return None
    if key in _BYTE_KEYS and not 0 <= value < _MAX_BYTES:
        return None
    if key in _PERCENT_KEYS and not 0 <= value <= 100:
        return None
    return value


def _finite_number(v: Any) -> float | None:
    """JSON 숫자만. bool 은 숫자가 아니고 NaN·Infinity 도 받지 않는다. None 은 그대로."""
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("number expected")
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError("number must be finite")
    return v


def _opt_text(v: Any) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("string expected")
    return v[:_SAMPLE_STR_LIMIT]


def _known_dict(v: Any, what: str) -> dict[str, Any] | None:
    """`cpu`·`memory`·`gpu`·`top[]`·`history[]` 항목: 알려진 키 → 스칼라. 모르는 키면 거부."""
    if v is None:
        return None
    if not isinstance(v, dict):
        raise ValueError(f"{what} must be an object")
    allowed = _NESTED_KEYS[what]
    out: dict[str, Any] = {}
    for key, val in v.items():
        if not isinstance(key, str) or key not in allowed:
            raise ValueError(f"unknown {what} key")
        out[key] = (
            _opt_text(val) if key in _NESTED_STR_KEYS else _sensible(key, _finite_number(val))
        )
    return out


def sample_from_json(doc: Any, *, name: str, source: str, sampled_at: datetime) -> HostSample:
    """워커의 heartbeat `host_sample` → `HostSample`. 모양이 어긋나면 `ValueError`.

    `name`·`source`·`sampled_at` 은 **서버가 정한 값**으로만 채운다(워커 payload 의 이름·시각은
    쓰지 않는다). 아는 키가 하나도 없으면 거부하고, 모르는 최상위 키는 조용히 버린다(버전 차이).
    """
    if not isinstance(doc, dict):
        raise ValueError("host_sample must be an object")
    if not {k for k in doc if k in _SAMPLE_KEYS}:
        raise ValueError("host_sample has no known keys")
    interval = _finite_number(doc.get("interval_seconds"))
    if interval is None or not 0 < interval <= _MAX_INTERVAL_SECONDS:
        interval = 5.0
    cores = doc.get("cores")
    if cores is not None:
        count = _finite_number(cores) or 0
        cores = int(count) if 0 <= count <= _MAX_CORES else None
    load_raw = doc.get("load")
    load: tuple[float, float, float] | None = None
    if load_raw is not None:
        if not isinstance(load_raw, list) or len(load_raw) != 3:
            raise ValueError("load must be three numbers")
        nums = [_finite_number(x) for x in load_raw]
        if any(x is None for x in nums):
            raise ValueError("load must be three numbers")
        if all(0 <= x < _MAX_LOAD for x in nums):  # type: ignore[operator]
            load = (float(nums[0]), float(nums[1]), float(nums[2]))  # type: ignore[arg-type]
    top_raw = doc.get("top") or []
    hist_raw = doc.get("history") or []
    if not isinstance(top_raw, list) or not isinstance(hist_raw, list):
        raise ValueError("top and history must be lists")
    top = tuple(_known_dict(t, "top") or {} for t in top_raw[:_SAMPLE_TOP_LIMIT])
    history = tuple(_known_dict(h, "history") or {} for h in hist_raw[-_SAMPLE_HISTORY_LIMIT:])
    return HostSample(
        name=name,
        source=source,
        sampled_at=sampled_at,
        interval_seconds=float(interval),
        os=_opt_text(doc.get("os")),
        cores=cores,
        load=load,
        cpu=_known_dict(doc.get("cpu"), "cpu"),
        memory=_known_dict(doc.get("memory"), "memory"),
        gpu=_known_dict(doc.get("gpu"), "gpu"),
        disk=_known_dict(doc.get("disk"), "disk"),
        gpu_note=_opt_text(doc.get("gpu_note")),
        gpu_note_code=_opt_text(doc.get("gpu_note_code")),
        top=top,
        history=history,
    )


# ── 호스트 사실 (M5t-a 결정 246 · rcm doctor) ─────────────────────────────────


def parse_os_release(text: str) -> dict[str, str]:
    """`/etc/os-release` — `KEY=value` 줄(값의 따옴표는 벗긴다). 모르는 줄은 건너뛴다."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip()] = value
    return out


def real_arch(
    machine: str | None, arm64: str | None, translated: str | None
) -> tuple[str | None, bool | None]:
    """(실제 arch, Rosetta 아래인가). Rosetta 아래서는 `uname -m` 이 x86_64 라서
    `sysctl.proc_translated` 를 본다 — 1 이면 이 프로세스는 번역 중이고 기계는 arm64 다.

    Rosetta 를 모르면 None 이다 — `sysctl` 두 질문이 모두 답하지 않았고(서비스 PATH 에
    `/usr/sbin` 이 없다) `uname -m` 도 arm64 가 아닐 때. 거짓으로 적으면 번역 중인 프로세스를
    x86_64 기계로 보인다."""
    t = (translated or "").strip()
    a = (arm64 or "").strip()
    if t == "1":
        return "arm64", True
    m = (machine or "").strip() or None
    if m == "x86_64" and a == "1":
        # 번역 중이 아닌데 arm64 기계라고 답했다 — 실제 arch 는 arm64 다
        return "arm64", False
    if t == "0" or a == "0" or m == "arm64":
        return m, False
    return m, None
