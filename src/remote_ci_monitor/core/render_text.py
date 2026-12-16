"""스키마 v1 JSON(dict) → 터미널 문자열(`rcm top`). 웹 UI 와 같은 표기 규칙을 쓴다.

표기(목업 4절): 소요·잔여·대기는 `12s` · `5m 10s` · `1h 02m`, 시각은 `HH:MM`, 모름은 `—`.
빈 큐와 조회 실패는 다른 모양이다. 긍정 문구는 조회 성공 + 값 완전일 때만.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, tzinfo
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from remote_ci_monitor import winapi
from remote_ci_monitor.core import artifacts as _art
from remote_ci_monitor.core.model import (
    ACTION_IRREVERSIBLE_HOLD,
    CANCELLED,
    CANCELLING,
    EXHAUSTED,
    EXPIRED,
    FAILED,
    LOST,
    MODE_GIT_REF,
    QUEUED,
    RETRIED,
    RUNNING,
    SUCCEEDED,
    TERMINAL_STATES,
    TIMED_OUT,
    UPLOADING,
)
from remote_ci_monitor.core.outcome import label_text
from remote_ci_monitor.core.outcome import render as outcome_text
from remote_ci_monitor.core.progress import clean_line
from remote_ci_monitor.core.queue import confidence
from remote_ci_monitor.core.status import parse_iso

MAX_REMOTE_PILLS = 5  # 머리줄의 원격 워커 필 상한(M5b-4). down 은 세지 않는다
DASH = "—"
_GLYPH = {
    RUNNING: "▶",
    CANCELLING: "■",
    QUEUED: "·",
    UPLOADING: "↑",
    SUCCEEDED: "✅",
    FAILED: "❌",
    TIMED_OUT: "⏱",
    CANCELLED: "■",
    LOST: "?",
    # M5s — 만료는 돌지 않았다(모래시계), 시도를 다 씀은 실패와 같은 줄(종료 코드 1)
    EXPIRED: "⌛",
    EXHAUSTED: "❌",
    RETRIED: "↻",
}
_STATE_WORD = {TIMED_OUT: "timed out"}


def _fmt_bytes(n: int) -> str:
    """산출물 크기 — 사람이 읽는 짧은 문면. 0 은 0 으로 찍는다(모르는 것과 다르다)."""
    if n < 1024:
        return f"{n} bytes"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _artifacts_line(art: Mapping[str, Any] | None) -> str:
    """최근 결과 한 줄 아래에 붙는 산출물 줄(명세 §13).

    모르는 수는 `—` 다. **`0` 은 「모았는데 없었다」일 때만** — `unknown` 과 `empty` 는 화면에서도
    구분된다. 파일 이름은 여기 없다(공개 문서에 경로가 없다, §10).
    """
    if not art:
        return ""
    state = art.get("state")
    if state in (None, "disabled", "pending"):
        return ""
    count = art.get("file_count")
    size = art.get("bundle_bytes")
    files = DASH if count is None else f"{count} files"
    bytes_txt = DASH if size is None else _fmt_bytes(size)
    reason = art.get("reason_code")
    tail = f" · {reason}" if reason else ""
    return f"artifacts {state} · {files} · {bytes_txt}{tail}"


def fmt_duration(seconds: float | None) -> str:
    """`12s` · `5m 10s` · `1h 02m`. 모름은 `—`."""
    if seconds is None:
        return DASH
    s = int(round(seconds))
    if s < 0:
        s = 0
    if s < 60:
        return f"{s}s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m}m {s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m"


def fmt_clock(iso_text: str | None, tz: tzinfo | None, *, now: datetime | None = None) -> str:
    """`HH:MM`. 오늘이 아니면 `Sep 3 · 23:40`. 모름은 `—`."""
    dt = parse_iso(iso_text)
    if dt is None:
        return DASH
    local = dt.astimezone(tz) if tz else dt
    if now is not None:
        today = (now.astimezone(tz) if tz else now).date()
        if local.date() != today:
            return f"{local.strftime('%b')} {local.day} · {local.strftime('%H:%M')}"
    return local.strftime("%H:%M")


def _pct(v: float | None) -> str:
    return DASH if v is None else f"{int(round(v))}%"


def _gb(b: int | None) -> str:
    # GiB 로 나눈다 — Activity Monitor·`free -h` 와 같은 눈금이라 24 GB 기계가 24 GB 로 보인다
    return DASH if b is None else f"{b / 2**30:.1f} GB"


def _disk(d: dict[str, Any] | None) -> str:
    """「120 / 460 GB (340 GB free)」.

    디스크는 십진 GB 로 센다 — Finder·`df -H` 와 같은 눈금이다(메모리는 GiB 라 `_gb` 와 다르다).
    """
    if not d:
        return DASH
    used, total, free = d.get("used_bytes"), d.get("total_bytes"), d.get("free_bytes")
    if used is None or total is None:
        return DASH
    tail = f" ({free / 10**9:.0f} GB free)" if free is not None else ""
    return f"{used / 10**9:.0f} / {total / 10**9:.0f} GB{tail}"


def _bytes(b: int | None) -> str:
    """디스크 바이트 — 십진 눈금(Finder·`df -H` 와 같다)이되 **크기에 맞는 단위**로.

    GB 로만 그리면 50 KB 짜리 스냅샷이 `0.0 GB` 가 되어 「없다」로 읽힌다. 회수 목록은 큰 것과
    작은 것이 한 표에 섞이는 자리다. **모르는 값은 대시다** — 0 으로 그리면 「지키고 있다」는
    거짓말이 된다.
    """
    if b is None:
        return DASH
    if b < 10**3:
        return f"{b} B"  # 0 은 「없다」는 사실이다 — `0.0 KB` 는 눈을 미끄러뜨린다
    if b < 10**6:
        return f"{b / 10**3:.1f} KB"
    if b < 10**9:
        return f"{b / 10**6:.1f} MB"
    return f"{b / 10**9:.1f} GB"


def _next_sweep(doc: dict[str, Any], now: str | None) -> str:
    """「next sweep in 42m」. 시각을 모르거나 `now` 가 없으면 빈 문자열."""
    at = doc.get("next_sweep_at")
    if not at or not now:
        return ""
    try:
        left = (parse_iso(at) - parse_iso(now)).total_seconds()
    except (TypeError, ValueError):
        return ""
    return f" · next sweep in {fmt_duration(max(0.0, left))}"


def _coarse(seconds: float) -> str:
    """`12s` · `57m` · `3h` — 웹의 `fmtCoarse` 와 같은 눈금(분·시는 내림). 나이에 초는 소음이다."""
    s = max(0, int(round(seconds)))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    return f"{s // 3600}h"


def _measured_ago(doc: dict[str, Any], now: str | None) -> str:
    """「 · measured 57m ago」 — 회계의 나이(I6). 합계에 기여한 측정 중 가장 오래된 것의 나이라
    캐시가 섞인 값을 「방금 쟀다」처럼 그리지 않는다. 시각을 모르거나 `now` 가 없으면 빈 문자열."""
    at = doc.get("measured_at")
    if not at or not now:
        return ""
    try:
        age = (parse_iso(now) - parse_iso(at)).total_seconds()
    except (TypeError, ValueError):
        return ""
    return f" · measured {_coarse(max(0.0, age))} ago"


def storage_row(doc: dict[str, Any], *, now: str | None) -> tuple[str, bool | None, str] | None:
    """`rcm check` 의 `storage` 행 — (이름, ok, 설명). 영어다(CLI 규칙).

    등급은 **다음 sweep 이 고칠 수 있나**로 가른다. 고칠 수 있으면 warn, 사람이 와야 하면 FAIL.
    삭제가 효과 없었던 상황을 warn 으로 숨기지 않는다.

    **아직 한 번도 안 잰 서버는 행이 없다**(None). 「못 쟀다」와 「아직 안 쟀다」는 다른 사실이고,
    막 뜬 서버를 경고로 그리면 첫 화면이 늘 노랗다. 청소기가 영영 안 도는 것은 `/api/health` 가
    503 으로 잡고 그건 `server` 행에 나온다.
    """
    if doc.get("measured_at") is None and not doc.get("error_code"):
        return None
    volume, free = doc.get("volume_bytes"), doc.get("free_bytes")
    limit, floor = doc.get("limit_bytes"), doc.get("min_free_bytes")
    under_floor = floor is not None and free is not None and free < floor

    # 측정 실패는 숫자로 내리는 판정보다 **먼저** 읽힌다 — 못 잰 것을 바닥 아래의 「지울 것이
    # 없다」(FAIL) 로 말하면 권한 장애와 진짜 빈 상태를 가를 수 없다(리뷰 #88 B3). 무진전 latch
    # (`no_progress`) 도 잰 숫자로 내린 판정이라 그 뒤에 온다 — 못 잰 회차에는 「삭제가 효과
    # 없다」의 근거가 없다(검증 L2.5).
    if doc.get("error_code") or volume is None:
        return (
            "storage",
            None,
            "a size could not be measured — the byte rules are not enforced this sweep "
            f"({doc.get('error_code') or 'unknown'})",
        )
    if doc.get("no_progress"):
        return (
            "storage",
            False,
            f"{_bytes(free)} free: deleting stopped helping — free space did not move, "
            "so the floor rule is paused until `rcm gc`",
        )
    if doc.get("budget_unreachable"):
        held = doc.get("non_evictable_bytes")
        return (
            "storage",
            False,
            f"{_bytes(volume)} over the {_bytes(limit)} budget, and {_bytes(held)} of it is held "
            "by running jobs and orphan directories — nothing the sweep may delete brings it under"
            f"{_measured_ago(doc, now)}",
        )
    if under_floor and not doc.get("evictable_bytes"):
        return (
            "storage",
            False,
            f"{_bytes(free)} free, under the {_bytes(floor)} floor, and nothing left to delete",
        )
    if limit is not None and volume > limit:
        return (
            "storage",
            None,
            f"rcm data {_bytes(volume)} is over the {_bytes(limit)} budget — "
            f"the next sweep will trim it{_measured_ago(doc, now)}",
        )
    if under_floor:
        return (
            "storage",
            None,
            f"{_bytes(free)} free, under the {_bytes(floor)} floor — the next sweep will reclaim",
        )
    of_limit = f" of {_bytes(limit)}" if limit is not None else ""
    tail = _measured_ago(doc, now) + _next_sweep(doc, now)
    return "storage", True, f"rcm data {_bytes(volume)}{of_limit} · {_bytes(free)} free{tail}"


def _planned_totals(items: list[dict[str, Any]]) -> tuple[int, int, int, int]:
    """계획 항목들의 (charged 합, 공유 몫 합, 예상 회수량 합, 크기를 모르는 항목 수).

    아는 것만 더한다 — 모르는 항목은 0 으로 세지 않고 **개수로** 따로 말한다. `shared_bytes` 가 없는
    옛 서버의 항목은 공유 몫을 모르는 것이 아니라 그 서버가 안 갈랐던 것이라 charged 를 회수량으로
    쓴다(그 서버의 dry-run 이 그렇게 말했다).
    """
    charged = shared = reclaim = unknown = 0
    for i in items:
        ws, tar = i.get("workspace_bytes"), i.get("snapshot_bytes")
        known = (ws or 0) + (tar or 0)
        charged += known
        if ws is None or tar is None:
            unknown += 1
        if "shared_bytes" not in i:
            reclaim += known
            continue
        s, r = i.get("shared_bytes"), i.get("estimated_reclaimable_bytes")
        if s is None or r is None:
            if ws is not None and tar is not None:
                unknown += 1
            continue
        shared += s
        reclaim += r
    return charged, shared, reclaim, unknown


def render_gc(body: dict[str, Any]) -> str:
    """`rcm gc` 사람용 표. **계획과 결과를 가른다** — 계획을 회수처럼 쓰면 거짓이다.

    「would free」는 **예상 회수량**(charged − 하드링크 공유 몫)이다(결정 76). 표의 항목 값과
    「would remain」은 charged 다 — 인벤토리가 링크마다 세기 때문이다.
    """
    planned = body.get("planned") or []
    lines = ["job     workspace   snapshot   reason"]
    for item in planned:
        lines.append(
            f"#{item.get('job_id'):<6} {_bytes(item.get('workspace_bytes')):>9}  "
            f"{_bytes(item.get('snapshot_bytes')):>9}   {item.get('reason', DASH)}"
        )
    if not planned:
        lines.append("(nothing to reclaim)")
    before = body.get("storage_before") or {}
    after = body.get("storage_after") or {}
    charged, shared, reclaim, unknown = _planned_totals(planned)
    if body.get("dry_run"):
        # dry-run 의 「남는다」는 **예측**이다. 지금 총량을 「남을 양」이라고 쓰면 거짓이 된다.
        line = f"would free {_bytes(reclaim)} from {len(planned)} jobs"
        if shared:
            line += f" ({_bytes(charged)} charged · {_bytes(shared)} shared by hard links)"
        if unknown:
            line += f" · {unknown} of unknown size"
        held = before.get("volume_bytes")
        rest = DASH if held is None else _bytes(max(0, held - charged))
        lines.append(f"{line} · {rest} would remain")
        lines.extend(_gc_shelf_line(body))
        return "\n".join(lines)
    failed = body.get("failed") or []
    deleted = body.get("deleted") or []
    freed = body.get("freed_bytes")
    # 크기를 모르는 채 지운 항목이 있으면 아는 합은 **하한**이다 — 「freed 0 B」로 확정하면
    # 거짓이다(리뷰 #88 B1). 옛 서버는 `unknown_count` 가 없으니 지운 항목에서 센다.
    unknown_gone = body.get("unknown_count")
    if unknown_gone is None:
        unknown_gone = _planned_totals(deleted)[3]
    bound = "≥ " if unknown_gone else ""
    line = f"freed {bound}{_bytes(freed)} from {len(deleted)} jobs"
    if unknown_gone:
        line += f" ({unknown_gone} of unknown size)"
    est = body.get("estimated_reclaimable_bytes")
    if est is not None and est != freed:
        line += f" · est. {bound}{_bytes(est)} reclaimable"
    fb, fa = body.get("free_bytes_before"), body.get("free_bytes_after")
    if fb is not None and fa is not None:
        line += f" · free {_bytes(fb)} → {_bytes(fa)}"
    line += f" · {_bytes(after.get('volume_bytes'))} left"  # 지운 뒤 다시 잰 값
    if failed:
        codes = ", ".join(sorted({f.get("error_code", "?") for f in failed}))
        partly = sum(1 for f in failed if f.get("removed"))
        if partly:  # 반쯤 지워진 것 — 다음 회차가 나머지를 다시 시도한다
            codes += f" · {partly} partly deleted"
        line += f" · {len(failed)} failed ({codes})"
    lines.append(line)
    lines.extend(_gc_shelf_line(body))
    return "\n".join(lines)


def _gc_shelf_line(body: dict[str, Any]) -> list[str]:
    """`rcm gc` 의 보관함 한 줄(M5p §5.4) — 계획만 말한다. `rcm gc` 는 보관함을 건드리지 않는다.

    키가 없으면(옛 서버 · 계획을 못 세운 경우) 줄도 없다 — 0 으로 그리면 「정리할 것이 없다」는
    거짓말이 된다.
    """
    plan = body.get("shelf")
    if not isinstance(plan, dict):
        return []
    stale, gone = plan.get("to_stale"), plan.get("to_delete")
    if not isinstance(stale, int) or not isinstance(gone, int):
        return []
    return [
        f"shelf: the next sweep would mark {stale} cleanup pending and remove {gone} "
        "(rcm gc itself does not touch the shelf)"
    ]


# ── 보관함 (M5p §4.8 · §15.6) ────────────────────────────────────────────────

#: `rcm check` 의 보관함 FAIL 문구 — `/api/status.server.shelf_storage.error_code` 마다(§15.6).
_SHELF_ERRORS = {
    "shelf_dir_missing": (
        "unavailable (shelf_dir_missing) — the shelf folder has no .rcm-shelf marker; "
        "is its disk mounted?"
    ),
    "shelf_dir_unwritable": (
        "cannot write to the shelf folder (shelf_dir_unwritable) — check its owner and permissions"
    ),
    "copier_dead": "the copy thread stopped (copier_dead) — restart the server",
    "copier_stuck": "the copy thread keeps failing (copier_stuck) — see the server log",
}


def _count(items: Mapping[str, Any], key: str) -> int:
    v = items.get(key)
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def shelf_row(doc: Any, *, url: str) -> tuple[str, bool | None, str] | None:
    """`rcm check` 의 `shelf` 행 — (이름, ok, 설명). 문서가 없으면(옛 서버) 행도 없다.

    FAIL 은 사람이 와야 하는 것(디스크가 안 붙음 · 보관 스레드가 죽음 · 폴더에 못 씀)뿐이다.
    상한의 90% 를 **넘으면** warn — 상한에 닿으면 새 보관이 거절된다(남의 것은 안 쫓아낸다).
    꺼진 보관함은 실패가 아니다(`shelf_max_bytes = 0` 은 고른 설정이다). 크기는 `_bytes` 의 십진
    눈금이라 50 GiB 상한은 `53.7 GB` 로 보인다(§15.6).
    """
    if not isinstance(doc, Mapping):
        return None
    code = doc.get("error_code")
    if code:
        return ("shelf", False, _SHELF_ERRORS.get(str(code), f"the shelf reports {code}"))
    items = doc.get("items") if isinstance(doc.get("items"), Mapping) else {}
    active, stale = _count(items, "active"), _count(items, "stale")
    if doc.get("enabled") is False:
        kept = active + stale
        text = "off (shelf_max_bytes = 0)"
        if kept == 1:
            text += " · 1 kept item stays until its clock runs out"
        elif kept:
            text += f" · {kept} kept items stay until their clock runs out"
        return ("shelf", True, text)
    parts = [f"{active} active", f"{stale} stale"]
    if _count(items, "pending"):
        parts.append(f"{_count(items, 'pending')} copying")
    if _count(items, "failed"):
        parts.append(f"{_count(items, 'failed')} failed")
    stored, limit = doc.get("stored_bytes"), doc.get("limit_bytes")
    usage = f"{_bytes(stored)} / {_bytes(limit)}"
    near = (
        isinstance(stored, int) and isinstance(limit, int) and limit > 0 and stored * 10 > limit * 9
    )
    if near:
        usage += f" ({stored * 100 // limit}%) · new keeps fail at the limit"
    parts.extend([usage, url])
    return ("shelf", None if near else True, " · ".join(parts))


#: 보관할 것이 없던(`none`) 이유의 사람 말. 묶음 상태 이름은 `artifacts <상태>` 로 그대로 둔다.
_SHELF_NONE = {
    "not_collected_on_success": 'not collected for a green job (artifacts_on = "failure")',
    "no_artifacts": "the preset declares no artifacts",
    "empty": "the globs matched no files",
    "forgotten": "its shelf record is gone",
    "interrupted": "the job ended while its artifacts were still uploading",
    "job_lost": "the job was lost before its artifacts were collected",
    "never_ran": "the job never ran",
}


def shelf_none_text(code: Any) -> str:
    """`shelf: nothing to keep — …` 의 꼬리. 이유가 없으면 그렇다고만 한다(지어내지 않는다)."""
    if not code:
        return "no artifacts were kept"
    return _SHELF_NONE.get(str(code), f"artifacts {code}")


def shelf_line(shelf: Any) -> str | None:
    """`rcm run` · `rcm wait` 의 보관 줄(M5p §4.8 · 결정 143). 보관 객체가 없으면 None.

    보관 중 · 정리 대기는 링크만, 아직 안 끝났으면 링크와 꼬리, 실패는 이유 코드, 보관할 것이
    없었으면 그 까닭. 종료 코드는 이 줄과 상관없이 잡의 것이다.
    """
    if not isinstance(shelf, Mapping):
        return None
    state = shelf.get("state")
    url = shelf.get("url") or DASH
    reason = shelf.get("reason_code")
    if state in ("active", "stale"):
        return f"shelf: {url}"
    if state in ("pending", "copying"):
        return f"shelf: {url} (still copying)"
    if state == "waiting":
        return f"shelf: {url} (waiting for the artifacts)"
    if state == "failed":
        return f"shelf: not kept — {reason or 'unknown'}"
    if state == "none":
        return f"shelf: nothing to keep — {shelf_none_text(reason)}"
    if state == "deleted":
        return "shelf: removed from the shelf"
    return None


def _load(v: float | None) -> str:
    # os.getloadavg() 는 이진 소수(6.60693359375)라 두 자리로 자른다
    return DASH if v is None else f"{v:.2f}"


def _state_word(state: str) -> str:
    return _STATE_WORD.get(state, state)


def _tz_from(status: dict[str, Any], tz: tzinfo | None) -> tzinfo | None:
    if tz is not None:
        return tz
    name = status.get("display_timezone")
    if name:
        try:
            return ZoneInfo(name)
        except Exception:  # noqa: BLE001 — 이름이 틀려도 렌더는 멈추지 않는다(UTC 로)
            if winapi.IS_WINDOWS:  # 시간대 목록이 없는 OS 다 — 이 컴퓨터의 시각으로(M5y 결정 466)
                return datetime.now().astimezone().tzinfo
            return None
    return None


#: 보류 사유를 사람 말로. 서버는 코드만 보낸다(결정 37).
_HOLD_WORD = {"cpu_busy": "cpu", "no_sample": "no sample", "cooldown": "cooling down"}


def held_summary(workers: list[dict[str, Any]] | None) -> tuple[int, str | None]:
    """보류 레인 수와 사람이 읽을 이유. 숫자는 `cpu_busy` 로 막힌 레인의 **최댓값**이다.

    `hold_detail` 은 `server.workers[]` 에만 있고 큐 행에는 없다 — 그래서 행 키를 늘리지 않고
    렌더러가 이미 받는 워커 목록에서 읽는다(M5f §5.4).
    """
    held = [w for w in (workers or []) if w.get("state") == "held"]
    if not held:
        return 0, None
    busy = [
        v
        for w in held
        if w.get("hold_code") == "cpu_busy"
        and (v := (w.get("hold_detail") or {}).get("cpu_busy")) is not None
    ]
    if busy:
        return len(held), f"cpu {max(busy):.0f}%"
    codes = [w.get("hold_code") for w in held if w.get("hold_code")]
    return len(held), _HOLD_WORD.get(codes[0], codes[0]) if codes else None


def _stall_text(row: dict[str, Any], est: dict[str, Any]) -> str:
    """`stuck` 한 줄 — 근거(`stuck_code`)마다 다른 문장.

    경고 기호는 안 붙인다. 「몇 배」는 근거가 **경과 초과**(`over_elapsed`)일 때만 말한다 —
    단계 소요로 판정한 잡에 「예상의 1배」가 붙던 것이 2026-09-15 사고의 한 조각이었다.
    옛 문서(`stuck_code` 없음)는 배수가 2 이상일 때만 말한다.
    """
    code = est.get("stuck_code")
    if code == "over_step":
        name = (row.get("progress") or {}).get("current_name") or "current step"
        usual = fmt_duration(est.get("step_expected_seconds"))
        return f"Not responding · step {name} · usually {usual}"
    if code == "no_output":
        return "Not responding · no output"
    expected = est.get("expected_seconds") or 0
    elapsed = est.get("elapsed_seconds") or 0
    times = int(elapsed // expected) if expected > 0 else 0
    if code == "over_elapsed" or times >= 2:
        return f"Not responding · {times}x longer than usual"
    return "Not responding"


def verdict_text(code: Any, detail: Any = None, state: Any = None) -> str:
    """(워커, 프리셋) 판정 하나의 짧은 사유(M5n 가정 C3). 모르는 코드는 코드 그대로 — 빈칸보다 낫다.

    `detail` 의 키는 `tools` · `check` · `job_id` 다. down 은 코드가 무엇이든 `down` 이다.
    """
    d = detail if isinstance(detail, Mapping) else {}
    if state == "down" or code == "worker_down":
        return "down"
    if state == "eligible" or code == "ok":
        # M7 PR3 — 증명할 수 없어 오늘처럼 받는 머신은 그 까닭을 함께 말한다
        if d.get("unproven"):
            return f"eligible, taken without proof ({d['unproven']})"
        return "eligible"
    tools = ", ".join(str(t) for t in (d.get("tools") or []))
    check = str(d.get("check") or "check")
    if code == "tool_missing":
        return f"{tools} missing" if tools else "tool missing"
    if code == "workspace_tool":
        return f"{tools} workspace only" if tools else "workspace only"
    if code == "check_failed":
        job_id = d.get("job_id")
        return f"{check} failed #{job_id}" if job_id is not None else f"{check} failed"
    if code == "check_running":
        return f"{check} running"
    if code == "check_needed":
        if d.get("recheck"):
            # 판정 없이 끝났고(유실 · 취소) 스스로 다시 안 걸린다 — 사람이 다시 건다
            job_id = d.get("job_id")
            ran = f" #{job_id} did not finish" if job_id is not None else ""
            return f"{check}{ran} — recheck"
        return f"need {check}"
    if code == "report_missing":
        return "no report"
    if code == "other_pool":  # 그 머신의 풀이 받지 않는 프리셋 — 보고를 기다리는 것이 아니다
        return "other pool"
    if code == "report_stale":
        return "stale report"
    if code == "fingerprint_unknown":
        return "fingerprint unknown"
    if code == "no_local_lanes":  # 분배 전용 서버의 `@local`(M5t-a 결정 243)
        return "no local lanes (lanes = 0)"
    # M7 — 돌 수 있나의 새 줄 여덟(결정 520~523). 숫자와 이름은 서버가 보낸 그대로, 없으면 `—`
    if code == "os_mismatch":
        need = ", ".join(str(x) for x in (d.get("need") or [])) or DASH
        return f"needs {need}, is {d.get('have') or DASH}"
    if code == "script_missing":
        names = ", ".join(str(x) for x in (d.get("names") or [])) or DASH
        return f"script {names} missing"
    if code == "repo_not_on_machine":
        return f"no {d.get('repo') or DASH} repo"
    if code == "needs_secrets":
        return "needs secrets (runs on the server only)"
    if code == "memory_short" and d.get("exceeds_total"):
        # 기다려도 풀리지 않는다 — 남은 양이 아니라 요구가 이 컴퓨터보다 크다는 것을 말한다
        return f"memory needs {_num_unit(d.get('need_gb'))}, more than this machine has"
    if code in ("disk_short", "memory_short"):
        label = "disk" if code == "disk_short" else "memory"
        return f"{label} {_num_unit(d.get('free_gb'))} free, needs {_num_unit(d.get('need_gb'))}"
    if code == "gpu_busy":
        if d.get("note") == "no_gpu" or d.get("util") is None:
            return "no GPU"
        return f"GPU {_num_unit(d.get('util'), '%')} busy (max {_num_unit(d.get('max'), '%')})"
    if code == "facts_missing":
        facts = ", ".join(str(x) for x in (d.get("facts") or [])) or DASH
        return f"unknown: {facts}"
    # M7 PR3 — 시운전. 횟수는 서버가 보낸 그대로이고 모르면 `—`(0 으로 짓지 않는다)
    if code == "trial_needed":
        done = d.get("equal") if isinstance(d.get("equal"), int) else DASH
        need = d.get("need") if isinstance(d.get("need"), int) else DASH
        return f"trial {done}/{need}{_trial_last_text(d.get('last'))}"
    if code == "trial_unavailable":
        return f"cannot be proven ({d.get('why') or DASH})"
    return str(code) if code else DASH


def _trial_last_text(last: Any) -> str:
    """마지막으로 달랐던 점 — ` · last: #821 succeeded, trial #904 failed at pytest`. 달랐던 적이
    없거나 세지 않은 시운전(`void`)이면 빈 글이다."""
    if not isinstance(last, Mapping) or last.get("result") != "different":
        return ""

    def got(side: Any) -> str:
        side = side if isinstance(side, Mapping) else {}
        text = str(side.get("state") or DASH)
        if side.get("step"):
            text += f" at {side['step']}"
        elif side.get("exit") not in (None, 0):
            text += f" (exit {side['exit']})"
        return text

    def number(key: str) -> str:
        return str(last[key]) if last.get(key) is not None else DASH

    return (
        f" · last: #{number('base')} {got(last.get('base_got'))}, "
        f"trial #{number('trial')} {got(last.get('trial_got'))}"
    )


def _num_unit(value: Any, unit: str = " GB") -> str:
    """`7.5` → `7.5 GB`(`unit` 은 `%` 도 된다). 수가 아니면 `—`: 모르는 값을 0 으로 짓지 않는다.
    이름이 `_gb`(메모리 바이트 → GiB)와 겹치면 안 된다: 겹쳐서 `rcm top` 의 메모리 줄이 깨졌다."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return DASH
    # `+ 0.0` 은 음수 0(`-0`)을 0 으로 만든다. 판정이 쓴 자릿수를 그대로 지킨다 — `.1f` 로 자르면
    # 50.04 % 가 「50% busy (max 50%)」, 0.04 GB 가 「0 GB」가 된다. `Decimal` 은 지수 없이 쓴다
    text = format(Decimal(repr(value + 0.0)), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text + unit


def placement_note_text(note: Mapping[str, Any]) -> str:
    """배치 메모 하나 → `<이름>: <짧은 사유>`. 이름은 이름표, 없으면 워커 id(가정 C5)."""
    name = note.get("display_name") or note.get("worker") or "?"
    return f"{name}: {verdict_text(note.get('code'), note.get('detail'), note.get('state'))}"


def machine_reasons_text(notes: Any) -> str:
    """eligible 이 아닌 메모를 ` · ` 로 이은 글. 없으면 빈 글이다(`unknown` 을 지어내지 않는다)."""
    parts = [
        placement_note_text(n)
        for n in (notes if isinstance(notes, list) else [])
        if isinstance(n, Mapping) and n.get("state") != "eligible"
    ]
    return " · ".join(parts)


def is_load_block(note: Mapping[str, Any]) -> bool:
    """이 배치 메모가 저절로 풀리는 부하 이유인가 — 지금 모자란 메모리 · 바쁜 GPU. GPU 가 없음
    · 그 컴퓨터의 전체보다 큰 메모리 요구는 아니다(서버의 `_frees_itself` 와 같은 규칙)."""
    detail = note.get("detail")
    d = detail if isinstance(detail, Mapping) else {}
    if note.get("code") == "memory_short":
        return not d.get("exceeds_total")
    if note.get("code") == "gpu_busy":
        return d.get("note") != "no_gpu"
    return False


def submission_reason_head(blocked: Any) -> str:
    """제출 직후 한 줄의 머리말 — 큐의 이유(`_why_none`)와 같은 말이다(PK8). 사람이 할 일이 있는
    점검 실패(`check_failed` · 스스로 안 다시 걸리는 `check_needed`)가 있고 그것이 전부이거나 스스로
    풀리는 부하 이유가 함께 있으면 `check failed`, 부하 이유뿐이면 `held by load`, 아니면
    `no capable machine`."""
    notes = [
        b
        for b in (blocked if isinstance(blocked, list) else [])
        if isinstance(b, Mapping) and b.get("code") != "worker_down"
    ]

    def failed(b: Mapping[str, Any]) -> bool:
        d = b.get("detail")
        return b.get("code") == "check_failed" or (
            b.get("code") == "check_needed" and isinstance(d, Mapping) and bool(d.get("recheck"))
        )

    frees = any(is_load_block(b) for b in notes)
    if any(failed(b) for b in notes) and (frees or all(failed(b) for b in notes)):
        return "check failed"
    return "held by load" if frees else "no capable machine"


def blocked_notes_text(notes: Any) -> str:
    """eligible 이 **아닌** 메모만 ` · ` 로 잇는다. 하나도 없으면 `unknown` — 사유를
    지어내지 않는다(§12)."""
    parts = [
        placement_note_text(n)
        for n in (notes if isinstance(notes, list) else [])
        if isinstance(n, Mapping) and n.get("state") != "eligible"
    ]
    return " · ".join(parts) if parts else "unknown"


_VERSION_RE = re.compile(r"\d+(\.\d+)+")


def probe_token(state: Any, value: Any) -> str:
    """프로브 값 하나의 짧은 꼴(가정 C2): ok 면 첫 버전 번호(없으면 첫 낱말) · error 면 값 그대로
    (`exit 72`) · missing 이면 `missing`. 값이 없으면 `—` — 지어내지 않는다."""
    if state == "missing":
        return "missing"
    text = str(value).strip() if value is not None else ""
    if state == "timeout" and not text:
        return "timeout"
    if state == "error":
        return text or "error"
    if not text:
        return DASH
    m = _VERSION_RE.search(text)
    return m.group(0) if m else text.split()[0]


def fingerprint_summary(fingerprint: Any) -> str:
    """지문 요약 칸 — 프로브마다 `<이름> <값>` 을 ` · ` 로. 프로브가 없으면 `—`."""
    probes = (fingerprint or {}).get("probes") if isinstance(fingerprint, Mapping) else None
    if not isinstance(probes, Mapping) or not probes:
        return DASH
    return " · ".join(
        f"{name} {probe_token((p or {}).get('state'), (p or {}).get('value'))}"
        for name, p in probes.items()
    )


def presets_summary(presets: Any) -> str:
    """프리셋 칸(가정 C4) — `<eligible>/<전체> ok` 뒤에 사유를 짧은 글자별로 세어 많은 순 →
    글자 순으로 셋까지."""
    verdicts = presets if isinstance(presets, Mapping) else {}
    ok = 0
    counts: dict[str, int] = {}
    for v in verdicts.values():
        v = v if isinstance(v, Mapping) else {}
        if v.get("state") == "eligible":
            ok += 1
            continue
        text = verdict_text(v.get("code"), v.get("detail"), v.get("state"))
        counts[text] = counts.get(text, 0) + 1
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    return " · ".join([f"{ok}/{len(verdicts)} ok", *(f"{n} {text}" for text, n in top)])


#: 배치가 낸 새 이유(§7.3) → 이유 줄 머리말
_PLACEMENT_REASON_HEAD = {
    "no_capable_machine": "no capable machine",
    "check_failed": "check failed",
    "check_pending": "check pending",
}


def placement_reason_text(row: Mapping[str, Any]) -> str | None:
    """배치 이유 줄(가정 C6). 새 이유면 `<머리말> — <메모들>`, 아니면 None."""
    head = _PLACEMENT_REASON_HEAD.get(str(row.get("reason")))
    if head is None:
        return None
    return f"{head} — {blocked_notes_text(row.get('placement_detail'))}"


def _approx(seconds: Any) -> str:
    """`~45s` · `~8m` · `~1h 05m` — 예상이라 초를 다듬는다. 모름은 `—`."""
    if isinstance(seconds, bool) or not isinstance(seconds, int | float):
        return DASH
    s = max(0, int(round(seconds)))
    if s < 60:
        return f"~{s}s"
    m = int(round(s / 60))
    if m < 60:
        return f"~{m}m"
    return f"~{m // 60}h {m % 60:02d}m"


def routing_choice_text(choice: Any) -> str | None:
    """대기 행의 `routing_choice`(M7 §4.5) → 한 줄. 말할 것이 없으면 None.

    `first-free` 는 적용하지 않은 예상이라 「going to」라고 말하지 않는다(`would go to … (not
    applied)`). 근거가 없으면 먼저 비는 머신이 맡는다고 말한다. 서버는 코드와 숫자만 보내고 글은
    여기서
    짓는다(결정 37)."""
    if not isinstance(choice, Mapping):
        return None
    code, machine = choice.get("code"), choice.get("machine")
    options = [o for o in choice.get("options") or [] if isinstance(o, Mapping)]
    if code in ("would_yield", "yielded") and isinstance(machine, str):
        target = next((o for o in options if o.get("machine") == machine), None)
        rest = [
            f"{o.get('machine')} {_approx(o.get('finish_in_seconds'))}"
            for o in options
            if o is not target and o.get("finish_in_seconds") is not None
        ]
        first = _approx(target.get("finish_in_seconds")) if target is not None else DASH
        if code == "yielded":
            head, lead = f"going to {machine}", f"done in {first}"
        else:
            head, lead = f"would go to {machine} (not applied)", first
        return f"{head} — " + ", ".join([lead, *rest])
    if code == "no_history":
        lacking = [
            str(o.get("machine")) for o in options if o.get("source") not in (None, "measured")
        ]
        names = ", ".join(lacking) if lacking else (machine if isinstance(machine, str) else "?")
        return f"first free machine — no history on {names}"
    return None


def placement_suffix(row: Mapping[str, Any]) -> str:
    """대기 행 이유 뒤에 붙는 꼬리: 지정 잡은 ` · on <워커>`, any-capable 은 ` · any machine`."""
    if row.get("state") not in (QUEUED, UPLOADING) or row.get("reason") in _PLACEMENT_REASON_HEAD:
        return ""
    if row.get("target_worker"):
        return f" · on {row['target_worker']}"
    if row.get("placement") == "capable":
        return " · any machine"
    return ""


def _reason_text(row: dict[str, Any], workers: list[dict[str, Any]] | None = None) -> str:
    placed = placement_reason_text(row)
    if placed is not None:
        return placed
    return _plain_reason_text(row, workers) + placement_suffix(row)


def _plain_reason_text(row: dict[str, Any], workers: list[dict[str, Any]] | None = None) -> str:
    reason = row.get("reason")
    est = row.get("estimate") or {}
    blocked = row.get("blocked_by")
    if reason == "blocked_by_group" and blocked:
        rem = fmt_duration(blocked.get("remaining_seconds"))
        return f"⛓ blocked by #{blocked['job_id']} · {blocked['group']} · frees in {rem}"
    if reason == "waiting_for_lane":
        ahead = row.get("ahead_job_id")
        return f"waiting for lane · behind #{ahead}" if ahead else "waiting for lane"
    if reason == "waiting_for_machine":
        return "waiting for a faster machine"
    if reason == "held_by_load":
        _n, why = held_summary(workers)
        # 레인의 CPU 부하와 그 잡이 기다리는 컴퓨터의 까닭(메모리 · GPU)은 둘 다 보인다 — 하나가
        # 다른 하나를 가리면 다른 컴퓨터의 레인 이야기로 읽힌다
        notes = machine_reasons_text(row.get("placement_detail"))
        return " · ".join(["held by load", *(x for x in (why, notes) if x)])
    if reason == "overdue":
        over = (est.get("elapsed_seconds") or 0) - (est.get("expected_seconds") or 0)
        return (
            f"over by {fmt_duration(over)} · expected {fmt_duration(est.get('expected_seconds'))}"
        )
    if reason == "worker_unreachable_grace":
        # 끊김 유예(M5t-b §4.8) — 원문 코드는 드러내지 않는다. 취소 중이면 「돌아오면 취소된다」
        # (결정 322) — `rcm top` 과 `rcm eta --job` 이 이 문장을 쓴다
        cancelling = row.get("state") == CANCELLING  # mutcheck: row-grace-cancel-ignores-state
        return unreachable_text(row.get("ran_on"), cancelling=cancelling)
    if reason == "needs_action":
        # 잡이 찍은 「사람이 할 일」(M5s). note 는 서버가 제어문자를 지운 한 줄이지만 옛 서버나
        # 가짜 서버의 문서일 수 있어 `rcm wait` 의 `action_line` 처럼 한 번 더 씻는다
        act = row.get("action") if isinstance(row.get("action"), dict) else {}
        held = held_group(act, row.get("blocked_by"))
        if held is not None:
            # 그룹 홀드(M5t-b §4.8) — 서버가 정한 코드라 사람 말로 바꿔 그린다
            group, holder = held
            return (
                f"needs action · group {group} is held by #{holder} — rcm release-hold {holder} "
                "after checking the machine"
            )
        code = act.get("code")
        note = clean_line(act["note"]) if isinstance(act.get("note"), str) else None
        head = f"needs action · {code}" if code else "needs action"
        return f"{head} · {note}" if note else head
    if reason == "stuck":
        return _stall_text(row, est)
    if reason == "quiet":
        return "output has gone quiet"
    if reason == "upload_stalled":
        src = row.get("source") or {}
        return f"upload stalled · {_mb(src.get('received_bytes'))} / {_mb(src.get('bytes'))}"
    if reason == "uploading":
        src = row.get("source") or {}
        return f"uploading · {_mb(src.get('received_bytes'))} / {_mb(src.get('bytes'))}"
    if reason == "materializing":
        return "preparing workspace"
    if reason == "cancelling":
        c = row.get("cancel") or {}
        return f"cancelling · by {c.get('by', '?')}"
    if reason == "paused":
        return "paused"
    if reason == "worker_down":
        return "worker down"
    if reason == "not_scheduled":
        # 코드는 그대로, 글은 새 상태 `scheduled`(M5s)와 헷갈리지 않게(결정 238)
        return "idle lane did not pick it up"
    if reason == "running":
        lane = row.get("lane")
        return f"running · lane {lane}" if lane else "running"
    return reason or "unknown"


def unreachable_text(machine: Any, *, cancelling: bool = False) -> str:
    """끊김 유예 중인 잡의 한 줄(M5t-b §4.8 · 결정 276).

    머신 이름(`ran_on`)을 모르면 「the worker」다. 취소 중인 잡은 이어지지 않는다 — 다시 붙은
    워커는 취소 요청이 있는 잡을 멈춘다(결정 322, P6-1 G5)."""
    name = clean_line(machine) if isinstance(machine, str) else ""
    who = name or "the worker"
    tail = _GRACE_CANCEL_TAIL if cancelling else _GRACE_TAIL  # mutcheck: grace-cancel-says-goes-on
    return f"lost contact with {who} — {tail}"


#: 끊김 유예의 뒤 절 — `rcm top` 의 이유 줄과 `rcm wait` 의 줄이 같은 말을 쓴다
_GRACE_TAIL = "the job goes on if the worker is back within the grace period"
#: 취소 중인 잡의 뒤 절(결정 322) — 웹의 `reason.unreachable_cancelling` 과 같은 뜻
_GRACE_CANCEL_TAIL = (
    "the job is cancelled when the worker is back, or ends as lost after the grace period"
)


def unreachable_cancel_text() -> str:
    """끊긴 동안 취소가 요청됐을 때의 한 줄(P6-2) — 앞서 「이어진다」고 말한 것을 바로잡는다."""
    return f"cancel requested — {_GRACE_CANCEL_TAIL}"


def unknown_eta_reason(row: Mapping[str, Any]) -> str | None:
    """ETA 가 「—」인 까닭 가운데 M5t-b 가 더한 셋의 사람 문장(`rcm eta`, P6-1 G2 · G4).

    끊김 유예 중인 잡, 그 잡 뒤에서 그룹을 기다리는 잡(쥔 잡의 끝을 모른다), 홀드에 막힌 잡이다.
    `rcm top` 의 이유 줄과 같은 말이다. 다른 사유는 None — 부르는 쪽이 오늘의 꼬리를 쓴다."""
    reason = row.get("reason")
    blocked = row.get("blocked_by")
    if reason == "worker_unreachable_grace":
        return _plain_reason_text(dict(row))
    if reason == "needs_action" and held_group(row.get("action"), blocked) is not None:
        return _plain_reason_text(dict(row))
    if (
        reason == "blocked_by_group"
        and isinstance(blocked, dict)
        and blocked.get("remaining_seconds") is None
    ):
        return _plain_reason_text(dict(row))
    return None


def hold_top_lines(holds: Any) -> list[str] | None:
    """`rcm top` 의 열린 홀드 줄(P6-1 G3) — 홀드마다 한 줄. 하나라도 못 읽으면 None(모름)."""
    if not isinstance(holds, list):
        return None
    out = []
    for h in holds:
        f = hold_fields(h)
        if f is None:
            return None
        job_id, group, _preset, _worker = f
        out.append(
            f"  group {group} is held by #{job_id} — rcm release-hold {job_id} after checking "
            "the machine"
        )
    return out


def held_group(action: Any, blocked_by: Any) -> tuple[str, int] | None:
    """홀드에 막힌 대기 잡이면 (그룹, 홀드 잡 번호). 아니면 None(M5t-b §4.8).

    `action.code` 가 `irreversible_hold` 이고 `blocked_by` 에 정수 잡 번호와 그룹이 있을 때만이다.
    옛 서버나 가짜 서버의 문서라 그룹을 모르면 지어내지 않는다 — 부르는 쪽이 오늘의 줄로 물러선다.
    """
    if not isinstance(action, dict) or action.get("code") != ACTION_IRREVERSIBLE_HOLD:
        return None
    if not isinstance(blocked_by, dict):
        return None
    holder = blocked_by.get("job_id")
    group = blocked_by.get("group")
    if not isinstance(holder, int) or isinstance(holder, bool) or not isinstance(group, str):
        return None
    group = clean_line(group)
    return (group, holder) if group else None


def hold_fields(hold: Any) -> tuple[int, str, str, str | None] | None:
    """`irreversible_holds` 항목 하나 → (잡 번호, 그룹, 프리셋, 워커). 읽을 수 없으면 None.

    서버 문서는 우리가 만든 게 아니다 — 터미널로 흐르는 글자는 씻는다. 워커가 null 이면 로컬
    레인 잡이다(M5t-b §4.8)."""
    if not isinstance(hold, dict):
        return None
    job_id = hold.get("job_id")
    if not isinstance(job_id, int) or isinstance(job_id, bool):
        return None
    group = clean_line(hold["group"]) if isinstance(hold.get("group"), str) else ""
    if not group:
        return None
    # `worker: null` 은 로컬 레인이다 — 키가 없거나 다른 꼴이면 로컬과 구별할 수 없어 읽지 못한
    # 항목이다(P6-1 G7, doctor `parse_holds` · 웹 `holdsOf` 와 같은 규칙)
    if "worker" not in hold or not (  # mutcheck: check-hold-missing-worker-read-as-local
        hold["worker"] is None or isinstance(hold["worker"], str)
    ):
        return None
    preset = clean_line(hold["preset"]) if isinstance(hold.get("preset"), str) else ""
    worker = clean_line(hold["worker"]) if isinstance(hold.get("worker"), str) else ""
    return job_id, group, preset or DASH, worker or None


def hold_check_text(hold: Any) -> str | None:
    """`rcm check` 의 홀드 경고 줄 하나(M5t-b §4.8). 원문 코드(원인)는 드러내지 않는다."""
    f = hold_fields(hold)
    if f is None:
        return None
    job_id, group, preset, worker = f
    where = worker or "the server's local lane"
    look = worker or "the server"
    return (
        f"group {group} · job #{job_id} ({preset}) on {where} closed without a stop "
        f"confirmation — check {look}, then rcm release-hold {job_id}"
    )


def hold_owner_line(job: Mapping[str, Any], *, job_id: int) -> str | None:
    """이 잡이 만든 그룹 홀드가 아직 열려 있으면 `rcm wait` 끝의 한 줄(M5t-b §4.8, P6-1 G9).

    잡 문서의 `hold` 는 PR1 의 것이다 — 풀렸거나(`released_at`) 없거나 읽을 수 없으면 말하지
    않는다. 그룹 이름은 잡 문서의 `concurrency_group` 이고, 모르면 지어내지 않는다."""
    hold = job.get("hold")
    if not isinstance(hold, dict) or hold.get("released_at") is not None:
        return None
    group = (
        clean_line(job["concurrency_group"])
        if isinstance(job.get("concurrency_group"), str)
        else ""
    )
    what = f"group {group} is held" if group else "its group is held"
    return (
        f"#{job_id} {what} — check the machine for a leftover process, then ask an admin to run "
        f"rcm release-hold {job_id}"
    )


def log_incomplete_line(job: Mapping[str, Any], *, job_id: int) -> str | None:
    """`log_complete` 가 **거짓**일 때만 한 줄(M5t-b §4.6 · RL20).

    참 · null · 키 없음(옛 서버 · PR2 전)은 말하지 않는다."""
    if job.get("log_complete") is not False:
        return None
    return (
        f"#{job_id} log incomplete — the worker could not keep all of it; rcm logs {job_id} "
        "shows what arrived"
    )


#: 늦은 결과의 `outcome` 으로 받는 값 — 어휘 밖이면 줄을 내지 않는다(터미널에 흐르는 문자열이다)
_LATE_OUTCOMES = frozenset(("succeeded", "failed", "timed_out", "cancelled", "lost"))


def late_result_line(job: Mapping[str, Any], *, job_id: int) -> str | None:
    """`late_result` 한 줄(M5t-b §4.6 · 결정 256 · 274). 잡의 결과로 세지 않는다고 말한다."""
    late = job.get("late_result")
    if not isinstance(late, dict):
        return None
    outcome = late.get("outcome")
    if outcome not in _LATE_OUTCOMES:
        return None
    code = late.get("exit_code")
    tail = f" (exit {code})" if isinstance(code, int) and not isinstance(code, bool) else ""
    return f"#{job_id} late result: {outcome}{tail} — not counted as this job's result"


def lost_line(job: Mapping[str, Any], *, job_id: int) -> str | None:
    """`lost` 로 끝난 잡의 원인 문장 한 줄(M5t-b RL29). 코드를 영어 문장으로 그리고, 모르는 코드면
    서버가 저장한 `summary` 로 물러선다. 둘 다 없으면 말하지 않는다."""
    if job.get("state") != LOST:
        return None
    code = job.get("summary_code")
    args = job.get("summary_args") if isinstance(job.get("summary_args"), dict) else None
    text = outcome_text(code, args) if isinstance(code, str) else None
    if text is None and isinstance(job.get("summary"), str):
        text = job["summary"]
    text = clean_line(text) if text else ""
    return f"#{job_id} lost: {text}" if text else None


def _mb(b: int | None) -> str:
    return DASH if b is None else f"{int(round(b / 1e6))} MB"


#: 목록 한 칸의 폭. 브랜치 이름은 길다 — 자르되 잘렸다고 말한다.
MAX_IDENT = 32

#: 실패 보고의 문구(M5h §2.5). 물음표는 계약이다 — 판정이 아니라 제안이다.
_HISTORY = {
    "persistent": "every one of the last {window} {key}runs",
    "intermittent": "{seen} of the last {window} {key}runs · intermittent?",
    "first_seen": "first time in the last {window} {key}runs",
    "unknown": "{seen} of {window} {key}runs so far — too few to judge",
}


#: 최근 줄의 스텝 라벨 상한. 실제 게이트의 스텝 이름은 60자가 넘는다 — `rcm top` 은 한 화면이다.
MAX_STEP_LABEL = 40


def _short_key(key: Any) -> str:
    text = str(key or "?")
    return text if len(text) <= 16 else text[:15] + "…"


def _short_step(name: Any) -> str:
    text = str(name or "")
    return text if len(text) <= MAX_STEP_LABEL else text[: MAX_STEP_LABEL - 1] + "…"


def _short_sha(sha: Any) -> str:
    return str(sha or "")[:7]


#: 완전한 커밋 sha 의 길이. `--ref <sha>` 로 넣은 잡은 ref 가 곧 sha 다(M5i I2).
FULL_SHA_LEN = 40


def _ref_is_the_sha(ref: Any, sha: Any) -> bool:
    """ref 가 **40자리 hex 이고 정규화(소문자·둘레 공백) 뒤 sha 와 정확히 같을 때만** 참.

    접두 일치(`092dc58`)는 안 친다 — 우연히 sha 접두와 같은 브랜치·태그가 있을 수 있어 넓다.
    """
    r = str(ref or "").strip().lower()
    s = str(sha or "").strip().lower()
    if len(r) != FULL_SHA_LEN or r != s:
        return False
    return all(c in "0123456789abcdef" for c in r)


def _repo_piece(repo: Any) -> str:
    """저장소 주소의 마지막 조각. `git@github.com:org/app.git` → `app`(칸이 좁다)."""
    text = str(repo or "").rstrip("/")
    if not text:
        return ""
    piece = text.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return piece[:-4] if piece.endswith(".git") else piece


def ref_ident(ref: Any, sha: Any) -> str:
    """`rcm run --ref` 의 제출 줄 신원 — `<ref> @<짧은 sha>`. ref 가 곧 sha 면 `@<짧은 sha>`.

    `source_ident()` 과 같은 규칙(M5i I2)이지만 자르지 않는다 — 제출 줄은 칸이 아니라 한 줄이고,
    방금 친 ref 를 그대로 되비쳐 준다. 응답에 sha 가 없으면(옛 서버) `—` 다(수를 지어내지 않는다).
    """
    short = _short_sha(sha) or DASH
    if _ref_is_the_sha(ref, sha):
        return f"@{short}"
    return f"{ref} @{short}"


def source_ident(src: dict[str, Any] | None, limit: int | None = MAX_IDENT) -> str:
    """목록 한 칸용 짧은 코드 신원 — `<ref|branch> @<짧은 sha>`(M5h §4.1).

    `limit` 이 칸 폭이다(기본 `MAX_IDENT`); `None` 이면 자르지 않는다(`rcm jobs` — M15 §4.2).

    큐 행의 `_source_text()` 와 다른 함수다: 저 쪽은 넓고 이 쪽은 좁다. 못 채우면 조각만
    내고, 아무것도 없으면 `—` 다(빈 문자열이면 그 다음 칸이 앞으로 밀린다).
    """
    src = src or {}
    if src.get("mode") == MODE_GIT_REF:
        sha = _short_sha(src.get("sha"))
        # `--ref <sha>` 잡은 ref 가 곧 sha 다 — 두 번 보이면 칸만 먹는다(M5i I2)
        ref = "" if _ref_is_the_sha(src.get("ref"), src.get("sha")) else str(src.get("ref") or "")
        parts = [ref, f"@{sha}" if sha else ""]
    else:
        name = str(src.get("branch") or "") or _repo_piece(src.get("repo"))
        sha = _short_sha(src.get("base_sha"))
        tail = f"@{sha}{'+' if src.get('dirty') else ''}" if sha else ""
        parts = [name, tail]
    text = " ".join(p for p in parts if p)
    if not text:
        return DASH
    if limit is None or len(text) <= limit:
        return text
    # 자를 때 **뒤(sha)를 남긴다** — 신고자가 자기 잡을 찾은 것은 브랜치가 아니라 sha 였다.
    name, sep, tail = text.rpartition(" @")
    if sep and len(tail) + 3 < limit:
        keep = limit - len(tail) - 3  # "…" + " @"
        return f"{name[:keep]}… @{tail}"
    return text[: limit - 1] + "…"


#: 대기가 「모른다」로 끝난 이유 — 대기 루프가 문자열 사유에 얹어 돌려주는 구조화된 원인(M5i I3).
#: 끝줄이 문자열을 뒤지지 않고 「확정 404 였나」를 알게 한다. 잡 문서가 있는 종료(1·2)는 `None`.
CAUSE_NOT_FOUND = "not_found"  # 서버가 404 로 답했다 — 그 번호의 잡은 없다
CAUSE_UNREACHABLE = "unreachable"  # 서버에 닿지 못했다 — 잡은 있을 수 있다
CAUSE_TIMEOUT = "timeout"  # `--timeout` 이 먼저 끝났다
CAUSE_SERVER_ERROR = "server_error"  # 4xx 등 다른 거부


def failure_lines(
    job: dict[str, Any],
    *,
    job_id: int,
    url: str | None,
    limit: int = 3,
    cause: str | None = None,
) -> list[str]:
    """실패한 잡의 끝줄 — 로그로 가는 길과 이름별 최근 이력(M5h §2.5).

    성공한 잡에는 아무것도 안 붙인다. `failures` 키가 없는 것(못 읽었다)과 빈 배열(이름을 안
    남겼다)은 뜻이 다르지만 화면은 같다 — 둘 다 로그 줄만 나온다.

    로그 줄을 빼는 것은 **확정 404**(`cause == CAUSE_NOT_FOUND`)뿐이다 — 없는 잡의 로그 길은
    아무것도 안 가리킨다. 연결 실패·타임아웃은 여전히 「모른다」라 로그 길을 남긴다(결정 70).
    """
    if job.get("state") == SUCCEEDED:
        return []
    log = f"log: rcm logs {job_id}" + (f" · {url}" if url else "")
    out = [] if cause == CAUSE_NOT_FOUND else [log]
    # 서버 문서는 우리가 만든 게 아니다 — 이름이 없거나 모양이 이상한 항목 하나 때문에
    # **이미 끝난 잡의 종료 코드와 JSON 을 잃으면** 안 된다(`_wait` 은 이 뒤에 JSON 을 찍는다).
    items = [i for i in (job.get("failures") or []) if isinstance(i, dict) and i.get("name")]
    key = str(job.get("key") or "")
    shown = items[: max(0, limit)]
    for item in shown:
        out.append(f"failed: {item['name']}" + _history_tail(item, key))
    if len(items) > len(shown):
        # 이름이 상한에서 잘렸으면 「N개 더」는 **최소값**이다 — 아는 척하지 않는다
        at_least = "at least " if job.get("failures_truncated") else ""
        out.append(f"… and {at_least}{len(items) - len(shown)} more (rcm logs {job_id})")
    # 분모의 품질은 어느 줄에 실려 와도 읽는다 — 서버는 줄마다 같은 값을 싣는다(결정 68)
    unnamed = max((_int(i.get("window_unnamed")) for i in items), default=0)
    if unnamed:
        window = max((_int(i.get("window")) for i in items), default=0)
        out.append(f"note: {unnamed} of those {window} runs failed without naming anything")
    return out


#: 기다림이 끝날 때 경고 줄로 말하는 산출물 상태(M5t-a 결정 248 e). 종료 코드는 그대로다 —
#: 「테스트가 깨졌다」와 「산출물을 못 받았다」는 다른 사실이다(M5e §3)
ARTIFACT_WARN_STATES = (_art.FAILED, _art.DROPPED, _art.UNAVAILABLE, _art.UNKNOWN)
#: 잡은 끝났는데 산출물은 아직 모으거나 올리는 중 — 「나중에 보라」고 안내한다(경고가 아니다)
ARTIFACT_STILL_COLLECTING = (_art.COLLECTING, _art.UPLOADING)


def _artifact_state(job: Mapping[str, Any]) -> str | None:
    """잡 문서의 `artifacts.state`. 키가 없거나(옛 서버) 어휘 밖이면 None — 말하지 않는다."""
    doc = job.get("artifacts")
    state = doc.get("state") if isinstance(doc, dict) else None
    return state if isinstance(state, str) and state in _art.ARTIFACT_STATES else None


def _never_started(job: Mapping[str, Any]) -> bool:
    """`started_at` 이 null 로 온 잡 — 돌지 않았으니 올릴 산출물도 없다.

    키가 아예 없는 문서(가짜 서버 · 다른 모양)는 시작했는지 모른다고 보고 False 다 — 돈 잡의
    산출물 경고를 지우지 않는다."""
    return "started_at" in job and job.get("started_at") is None


def wait_end_line(job: Mapping[str, Any], *, job_id: int) -> str | None:
    """`#381 succeeded on build-02 · 6m 31s · artifacts ready` — 기다림 끝의 한 줄(M5t-a 248 e · f).

    끝난 잡에만 낸다. 머신은 서버가 계산한 `ran_on` 이다 — 모르면(시작하지 못한 잡 · 옛 서버)
    `on …` 을 빼고, `worker` 나 `host_key` 로 이름을 짓지 않는다. 실패면 선언된 실패 스텝을
    붙인다(추측한 스텝은 없다, M5h). 산출물은 `disabled`(프리셋이 산출물을 선언하지 않았다)일 때
    말하지 않는다 — 산출물이 없는 잡마다 같은 꼬리를 붙이지 않는다.
    """
    state = job.get("state")
    if state not in TERMINAL_STATES:
        return None
    head = f"#{job_id} {state}"
    machine = job.get("ran_on")
    name = clean_line(machine) if isinstance(machine, str) else ""
    if name:
        head += f" on {name}"
    parts = [head]
    seconds = job.get("job_seconds")
    if isinstance(seconds, (int, float)) and not isinstance(seconds, bool):
        parts.append(fmt_duration(seconds))
    step = job.get("failed_step")
    step_name = clean_line(step) if isinstance(step, str) else ""
    # 취소된 옛 행에는 `failed_step` 이 남아 있을 수 있다(M5h 이전, 운영 잡 #176)
    if step_name and state not in (SUCCEEDED, CANCELLED):
        parts.append(f"step {step_name}")
    # 시작하지 못한 잡은 산출물을 말하지 않는다(M5t-a 결정 248 e — 돌지 않았다)
    artifacts = None if _never_started(job) else _artifact_state(job)
    if artifacts is not None and artifacts != _art.DISABLED:
        parts.append(f"artifacts {artifacts}")
    return " · ".join(parts)


def artifact_notice(job: Mapping[str, Any], *, job_id: int) -> tuple[str, str] | None:
    """기다림 끝의 산출물 안내(M5t-a 결정 248 e) — `("warning", 줄)` · `("info", 줄)` · None.

    `failed` · `dropped` · `unavailable` · `unknown` 은 경고이고 `collecting` · `uploading` 은
    「아직 수집 중」 안내다. 끝나지 않은 잡(`--timeout`)은 말하지 않는다 — 산출물은 잡이 끝난 뒤의
    일이다. 시작하지 못한 잡(`started_at` null)도 말하지 않는다 — 올릴 것이 없었다.
    """
    if job.get("state") not in TERMINAL_STATES:
        return None
    if _never_started(job):
        return None
    state = _artifact_state(job)
    if state in ARTIFACT_WARN_STATES:
        doc = job.get("artifacts")
        raw = doc.get("reason_code") if isinstance(doc, dict) else None
        reason = clean_line(raw) if isinstance(raw, str) else ""
        tail = f" ({reason})" if reason else ""
        return "warning", f"warning: #{job_id} artifacts {state}{tail}"
    if state in ARTIFACT_STILL_COLLECTING:
        return "info", (
            f"#{job_id} artifacts still collecting ({state}) — "
            f"see them later with rcm artifacts {job_id}"
        )
    return None


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _history_tail(item: dict[str, Any], key: str) -> str:
    """` — 최근 이력` 조각. 셀 수 없는 항목에는 **아무 말도 안 붙인다**(`None` 을 문장에 넣느니)."""
    template = _HISTORY.get(str(item.get("verdict")))
    window, seen = item.get("window"), item.get("seen")
    if template is None or not isinstance(window, int) or isinstance(window, bool):
        return ""
    if "{seen}" in template and (not isinstance(seen, int) or isinstance(seen, bool)):
        return ""
    # key 에 공백이나 가운뎃점이 있으면 문장이 어디서 끊기는지 알 수 없다 — 그 자리를 뺀다
    # (key 는 바로 위 줄의 잡 행이 이미 말한다).
    safe = key if key and not any(c in key for c in " ·\t") else ""
    return " — " + template.format(seen=seen, window=window, key=f"{safe} " if safe else "")


def _source_text(src: dict[str, Any]) -> str:
    if not src:
        return DASH
    if src.get("mode") == "git_ref":
        sha = (src.get("sha") or "")[:7] or DASH
        # `--ref <sha>` 잡은 ref 가 곧 sha 다 — 한 번만(M5i I2)
        ref = "" if _ref_is_the_sha(src.get("ref"), src.get("sha")) else f" ref {src.get('ref')}"
        return f"{src.get('repo') or ''} @{sha}{ref}".strip()
    sha = (src.get("base_sha") or "")[:7]
    if not sha and src.get("received_bytes") is None:
        return "not received yet"
    dirty = "+uncommitted" if src.get("dirty") else ""
    repo = src.get("repo") or ""
    # 도는 tree 잡도 브랜치를 말한다 — 큐 행에만 sha 가 있고 브랜치가 없으면 「내 잡」을
    # 알아보는 화면이 하나도 없다(M5h 검증 3)
    branch = src.get("branch") or ""
    ref = f" branch {branch}" if branch else ""
    return f"{repo} @{sha or DASH}{dirty}{ref}".strip()


def render_queue_row(
    row: dict[str, Any],
    tz: tzinfo | None,
    now: datetime | None,
    workers: list[dict[str, Any]] | None = None,
) -> list[str]:
    est = row.get("estimate") or {}
    state = row["state"]
    glyph = _GLYPH.get(state, "·")
    pos = f"{row['position']}." if row.get("position") else "  "
    req = (row.get("requester") or {}).get("label") or "?"
    joiners = row.get("joiners") or []
    if joiners:
        req += f" +{len(joiners)}"
    src = _source_text(row.get("source") or {})
    if state in (RUNNING, CANCELLING):
        timing = f"elapsed {fmt_duration(est.get('elapsed_seconds'))}"
        if est.get("waited_seconds"):
            timing += f" · waited {fmt_duration(est.get('waited_seconds'))}"
    elif state == UPLOADING:
        timing = "elapsed —"
    else:
        timing = f"waiting {fmt_duration(est.get('waited_seconds'))}"
    finish = est.get("finish_at")
    conf = confidence(
        est.get("source") or "default",
        est.get("sample_count") or 0,
        group_wait=row.get("reason") == "blocked_by_group",
        overdue=bool(est.get("overdue")) or bool(est.get("stuck")),
        shared=bool(est.get("shared")),
    )
    if finish:
        eta = f"eta {fmt_clock(finish, tz, now=now)}"
        if est.get("wait_seconds") is not None and state not in (RUNNING, CANCELLING):
            total = (est.get("wait_seconds") or 0) + (est.get("remaining_seconds") or 0)
            eta += f" · in {fmt_duration(total)}"
        elif est.get("remaining_seconds") is not None:
            eta += f" · in {fmt_duration(est.get('remaining_seconds'))}"
    else:
        eta = f"eta {DASH}"
    n = est.get("sample_count") or 0
    conf_text = f"{conf} · {est.get('source')}" + (
        f" n={n}" if est.get("source") == "measured" else ""
    )
    prio = row.get("priority") or 0
    arrow = "↑" if prio > 0 else ("↓" if prio < 0 else "")  # 우선순위는 이유가 아니다 — 표시만
    lines = [
        f"  {pos:>3} {glyph} {_state_word(state):<10} {arrow}#{row['id']} "
        f"{row.get('key', '?'):<16} {src:<28} ← {req:<18} {timing:<24} {eta}  ({conf_text})",
        f"        {_reason_text(row, workers)}",
    ]
    if state in (QUEUED, UPLOADING):
        said = routing_choice_text(row.get("routing_choice"))
        if said:  # M7 — 어디로 갈 것으로 보이나(적용하지 않은 예상이면 그렇게 말한다)
            lines.append(f"        {said}")
    prog = row.get("progress")
    if prog and prog.get("phase") == "executing":
        total = prog.get("steps_total")
        cur = prog.get("current_index")
        if prog.get("steps"):
            head = f"step {cur or prog.get('steps_done')}/{total if total is not None else '?'}"
            if prog.get("steps_total_partial"):
                head += " (so far)"
            if prog.get("current_name"):
                head += f" · {prog['current_name']} · {fmt_duration(prog.get('current_seconds'))}"
            head += f" · job {fmt_duration(prog.get('job_seconds'))}"
            if prog.get("failed_step"):
                head += f" · ✘ {prog['failed_step']}"  # 도는 잡의 라벨은 선언된 것뿐이다
            lines.append("        " + head)
            parts = []
            for s in prog["steps"]:
                mark = "▶" if s["state"] == "running" else ("✘" if s.get("ok") is False else "✔")
                parts.append(f"{mark} {s['name']} {fmt_duration(s.get('seconds'))}")
            lines.append("        " + "  ".join(parts))
        else:
            lines.append(f"        no step markers · job {fmt_duration(prog.get('job_seconds'))}")
    for line in row.get("log_tail") or []:
        lines.append("        " + line)
    return lines


#: `lanes = 0` 인 서버의 표기(M5t-a §3 C10 · C11) — 머리줄과 호스트 줄, `rcm machines`
NO_LOCAL_LANES = "no local lanes"
RUNS_NO_JOBS = "runs no jobs"


def render(
    status: dict[str, Any], *, tz: tzinfo | None = None, host_name: str | None = None
) -> str:
    """StatusModel JSON → 사람용 텍스트. 섹션마다 실패는 실패로, 빈 값은 빈 값으로 그린다."""
    tz = _tz_from(status, tz)
    now = parse_iso(status.get("generated_at"))
    server = status.get("server") or {}
    pools = status.get("pools") or []
    pool = pools[0] if pools else {}
    hosts = pool.get("hosts")
    name = host_name or ((hosts or [{}])[0].get("name") if hosts else None) or "server"
    all_workers = server.get("workers") or []
    # 로컬 레인은 오늘 그대로, 원격 워커(M5b-2)는 `<name>/<lane> <state>[ #job]` 로 뒤에 붙인다
    workers = [w for w in all_workers if not w.get("worker")]
    remote = [w for w in all_workers if w.get("worker")]
    busy = sum(1 for w in workers if w.get("state") == "busy")
    down = [w for w in workers if w.get("state") == "down"]
    lanes = server.get("lanes") or len(workers) or 0
    if server.get("lanes") == 0 and not workers:
        # 분배 전용(M5t-a 결정 243) — `lanes 0/0 busy` 는 「다 놀고 있다」로 읽힌다
        wtxt = NO_LOCAL_LANES
    elif lanes == 1 and workers:
        w = workers[0]
        wtxt = f"worker {w.get('state')}" + (f" #{w['job_id']}" if w.get("job_id") else "")
    else:
        wtxt = f"lanes {busy}/{lanes} busy"
        # 보류 레인은 busy 도 down 도 아니라 오늘은 **아예 안 보인다** — idle 과 글자 하나까지
        # 같아서 레인이 왜 노는지 알 수 없다(M5f §5.4).
        n_held, why = held_summary(workers)
        if n_held:
            wtxt += f" · {n_held} held" + (f" ({why})" if why else "")
    if down:
        wtxt += f" · DOWN: lane {', '.join(str(w['lane']) for w in down)}"
    # 원격 필은 5개까지, 넘치면 `+N workers` 로 접는다. down 은 접지 않는다(항상 보여야 한다)
    shown_live = 0
    folded = 0
    for w in remote:
        is_down = w.get("state") == "down"
        if not is_down:
            if shown_live >= MAX_REMOTE_PILLS:
                folded += 1
                continue
            shown_live += 1
        label = w.get("display_name") or f"{w.get('worker')}/{w.get('lane')}"
        wtxt += f" · {label} {w.get('state') or DASH}"
        if w.get("job_id"):
            wtxt += f" #{w['job_id']}"
    if folded:
        wtxt += f" · +{folded} workers"
    if server.get("paused"):
        wtxt += f" · PAUSED by {server['paused'].get('by')}"
    cache = server.get("snapshot_cache")
    if isinstance(cache, dict):  # 캐시가 켜져 있으면 모르는 숫자는 — 로(0 이 아니다)
        blobs = cache.get("blobs")
        wtxt += f" · cache {DASH if blobs is None else blobs} blobs · {_mb(cache.get('bytes'))}"
    if len(pools) > 1:  # 풀이 둘 이상이면 머리줄에 전체 집계(풀 하나면 오늘 그대로)
        running = waiting = 0
        for pl in pools:
            for r in pl.get("queue") or []:
                if r.get("state") in (RUNNING, CANCELLING):
                    running += 1
                else:
                    waiting += 1
        wtxt += f" · pools {len(pools)} · {running} running · {waiting} waiting"
    clock = fmt_clock(status.get("generated_at"), tz)
    tzname = status.get("display_timezone") or "local"
    # mutcheck: win-zone-label-of-server
    if winapi.IS_WINDOWS and getattr(tz, "key", None) != tzname:
        tzname = "local"
    out = [f"━━━ rcm · {name} · {clock} {tzname} · {wtxt}"]
    if server.get("notify_failures"):
        out.append(f"  notify failures {server['notify_failures']} · see the server log")
    if server.get("last_error"):
        out.append(f"  error · {str(server['last_error'])[:60]}")
    holds = status["irreversible_holds"] if "irreversible_holds" in status else ...
    for pl in pools or [{}]:  # pools 가 비면 조회 실패 모양(오늘과 같다)
        out.extend(render_pool(pl, tz=tz, now=now, server=server, workers=workers, holds=holds))
    return "\n".join(out) + "\n"


def summary_names_step(r: dict[str, Any]) -> bool:
    """서버가 코드로 그린 요약이 꼬리 라벨과 **같은 스텝**을 이미 말하는가(M5o §3.1).

    그러면 `(step test)` 를 다시 붙이지 않는다 — `test: x_test.dart +1 more (exit 1) (step test)`
    는 같은 말을 두 번 한다. 선언된 스텝이 있으면 그것이 꼬리이므로 인자 `step` 과, 없으면
    「마지막 스텝」이 꼬리이므로 `last_step` 과 견준다. 옛 행(인자에 스텝 없음)은 오늘 그대로다.
    웹의 `summaryNamesStep`(app.js)과 같은 규칙이다.
    """
    args = r.get("summary_args")
    if not isinstance(args, dict) or r.get("summary_code") not in ("exit_code", "timed_out"):
        return False
    # 인자는 씻어서 80자로 자른 값이다 — 행의 원문도 같은 모양으로 만든 뒤 견준다
    if r.get("failed_step"):
        step = label_text(r["failed_step"])
        return step is not None and args.get("step") == step
    last = label_text(r.get("last_step"))
    return last is not None and args.get("last_step") == last


def scheduled_line(
    pool: Mapping[str, Any], *, tz: tzinfo | None, now: datetime | None, label: str = ""
) -> list[str]:
    """`scheduled — 2 · next 15:00 golive` — 그 풀의 예약 한 줄(M5s §4.1 「표시」).

    예약이 없거나 키가 없는 옛 서버면 줄을 늘리지 않는다. 읽지 못했으면(`scheduled` 가 null 이거나
    `scheduled_error` 가 왔으면) `unavailable` 이다 — 빈 목록과 같은 모양으로 그리지 않는다.
    ETA 는 없다. 승격되기 전의 잡이 언제 끝날지는 지어내지 않는다.
    """
    if "scheduled" not in pool:
        return []
    rows = pool.get("scheduled")
    if not isinstance(rows, list) or pool.get("scheduled_error"):
        return [f"scheduled — unavailable: {pool.get('scheduled_error') or 'unknown error'}{label}"]
    if not rows:
        return []

    def when(r: Mapping[str, Any]) -> tuple[float, int]:
        at = parse_iso(r.get("not_before"))
        return (at.timestamp() if at else float("inf"), r.get("id") or 0)

    first = min(rows, key=when)
    clock = fmt_clock(first.get("not_before"), tz, now=now)
    name = first.get("preset") or first.get("key") or DASH
    return [f"scheduled — {len(rows)} · next {clock} {name}{label}"]


def render_pool(
    pool: dict[str, Any],
    *,
    tz: tzinfo | None = None,
    now: datetime | None = None,
    server: dict[str, Any] | None = None,
    workers: list[dict[str, Any]] | None = None,
    holds: Any = ...,
) -> list[str]:
    """풀 하나(큐 · recent · medians · host)를 줄 목록으로. 기본 풀은 M1 모양 그대로.

    `holds` 는 상태 문서의 `irreversible_holds` 다(`...` 이면 키가 없는 옛 서버). 빈 기본 풀이
    「바로 시작한다」고 말할지 정한다(P6-1 G3)."""
    server = server or {}
    workers = workers if workers is not None else (server.get("workers") or [])
    out: list[str] = []
    held = [] if holds is ... else hold_top_lines(holds)
    hosts = pool.get("hosts")
    remote = pool.get("name") not in (None, "default")
    lanes = pool.get("lanes")
    no_workers = remote and (lanes == 0 or (not lanes and not hosts))
    label = ""
    if remote:
        label = f" (pool {pool.get('name')}{' · no workers' if no_workers else ''})"
    queue = pool.get("queue")
    if queue is None:
        out.append(f"queue — unavailable: {pool.get('queue_error') or 'unknown error'}{label}")
    elif not queue:
        if remote:  # 원격 풀 헤더는 언제나 풀 이름을 단다(M5b-4). 정지는 뒤에 붙인다
            out.append(f"queue — empty{label}{' · paused' if server.get('paused') else ''}")
        elif server.get("paused") or (workers and all(w.get("state") == "down" for w in workers)):
            out.append("queue — empty but paused/no worker — nothing will start")
        elif held != []:  # mutcheck: top-held-empty-promises-start
            # 열린 그룹 홀드가 있으면(P6-1 G3) 그 그룹의 프리셋은 바로 시작하지 않는다 — 그 약속을
            # 하지 않고 홀드마다 한 줄. 못 읽었으면 모른다고 말한다
            if held is None:
                out.append("queue — empty · group holds unknown")
            else:
                out.append("queue — empty · a held group does not start until it is released")
                out.extend(held)
        else:
            out.append("queue — empty (rcm run <preset> starts immediately)")
    else:
        running = sum(1 for r in queue if r["state"] in (RUNNING, CANCELLING))
        waiting = len(queue) - running
        if remote:  # 다른 풀은 짧게 — 「queue — N (pool linux · no workers)」
            out.append(f"queue — {len(queue)}{label}")
        else:
            out.append(f"queue — {len(queue)} jobs · {running} running · {waiting} waiting")
        for row in queue:
            out.extend(render_queue_row(row, tz, now, workers))
    out.extend(scheduled_line(pool, tz=tz, now=now, label=label))

    recent = pool.get("recent")
    if recent is None:
        out.append(f"recent — unavailable: {pool.get('recent_error') or 'unknown error'}")
    elif not recent:
        out.append("recent — no completed jobs yet")
    else:
        out.append("recent")
        for r in recent:
            glyph = _GLYPH.get(r["state"], "?")
            # 웹과 같은 규칙: 프로세스 종료 코드는 failed 에만(취소·타임아웃의 -15/-9 는 신호일 뿐)
            show_exit = r.get("state") == "failed" and r.get("exit_code") is not None
            exit_txt = f" · exit {r['exit_code']}" if show_exit else ""
            req = (r.get("requester") or {}).get("label") or "?"
            tail = r.get("summary") or ""
            reused = r.get("reused_from")
            if isinstance(reused, dict) and isinstance(reused.get("job_id"), int):
                tail = f"reused #{reused['job_id']}"  # 돌지 않았다(M11) — 결과는 원본 잡의 것
            # 선언된 스텝만 「step」이다. 아니면 「어디였나」만 말한다 — 인과는 주장하지 않는다
            # (M5h · 결정 63). 취소·유실 잡에는 라벨이 없다(결정 64) — **읽는 쪽에서도** 막는다:
            # M5h 이전에 쓰인 행에는 취소된 잡에도 `failed_step` 이 남아 있다(운영 잡 #176).
            if r.get("state") not in (CANCELLED, LOST) and not summary_names_step(r):
                if r.get("failed_step"):
                    tail += f" (step {_short_step(r['failed_step'])})"
                elif r.get("last_step"):
                    tail += f" (last step {_short_step(r['last_step'])})"
            when = fmt_clock(r.get("finished_at"), tz, now=now)
            dur = fmt_duration(r.get("job_seconds"))
            out.append(
                f"  {glyph} {_state_word(r['state'])}{exit_txt} {_short_key(r.get('key')):<16} "
                f"← {req:<18} {source_ident(r.get('source')):<{MAX_IDENT}} "
                f"{dur:>8}  {when}  {tail}".rstrip()
            )
            art = _artifacts_line(r.get("artifacts"))
            if art:
                out.append(f"      {art}")

    medians = pool.get("medians")
    if medians is None:
        out.append(f"medians — unavailable: {pool.get('medians_error') or 'unknown error'}")
    elif medians:
        parts = [
            f"{k} {fmt_duration(m.get('seconds'))} (n={m.get('sample_count')})"
            for k, m in medians.items()
        ]
        out.append("medians: " + " · ".join(parts))
    else:
        out.append("medians: no samples yet — using preset/default")

    if hosts is None:
        out.append(f"host — unavailable: {pool.get('hosts_error') or 'unknown error'}")
    elif not hosts:
        out.append("host — no sample yet")
    else:
        for h in hosts:
            age = fmt_duration(h.get("age_seconds"))
            stale = " · STALE" if h.get("stale") else ""
            cpu = (h.get("cpu") or {}).get("busy")
            mem = h.get("memory") or {}
            gpu = h.get("gpu") or {}
            load = h.get("load") or [None]
            cores = h.get("cores") if h.get("cores") is not None else DASH
            # 서버 자신의 표본인데 로컬 레인이 없다 — 샘플러는 돌지만 이 머신은 잡을 돌리지 않는다
            idle_role = (
                f" · {RUNS_NO_JOBS}"
                if h.get("source") == "local" and server.get("lanes") == 0
                else ""
            )
            out.append(
                f"host  {h.get('name')} ({age} ago{stale})  load {_load(load[0])}"
                f" / {cores} cores · CPU {_pct(cpu)}"
                f" · mem {_gb(mem.get('used_bytes'))} / {_gb(mem.get('total_bytes'))}"
                f" · GPU {_pct(gpu.get('util_pct')) if gpu else DASH}{idle_role}"
            )
            if h.get("disk"):
                out.append(f"      disk: {_disk(h.get('disk'))}")
            top = h.get("top") or []
            if top:
                out.append(
                    "      top: "
                    + " · ".join(
                        f"{t.get('comm')} {_pct(t.get('cpu'))} {t.get('rss_mb')}MB" for t in top
                    )
                )
    return out


def _signed_duration(seconds: Any) -> str:
    """`5m 10s` · `-5m 00s`. 모름은 `—`(0 이 아니다)."""
    if isinstance(seconds, bool) or not isinstance(seconds, int | float):
        return DASH
    return ("-" if seconds < 0 else "") + fmt_duration(abs(seconds))


def decisions_lines(doc: Any, *, days: int) -> list[str]:
    """`GET /api/routing` → `rcm machines --decisions` 의 표(M7 §4.2). 프리셋 · 모드마다 한 줄.

    `net` 은 예상으로 한 셈이다 — 옮긴 잡이 그 컴퓨터에서 정말 얼마나 걸렸을지는 돌려 보기 전에는
    모른다. 그 말을 표 아래에 한 줄로 적는다."""
    items = doc.get("presets") if isinstance(doc, Mapping) else None
    rows = [x for x in items or [] if isinstance(x, Mapping)]
    if not rows:
        return [f"no routing records in the last {days} days"]
    head = ["preset", "mode", "decided", "moved", "other", "error", "saved", "net", "ready"]
    table = [head]
    for x in rows:
        table.append(
            [
                str(x.get("preset") or "?"),
                str(x.get("mode") or "?"),
                str(x.get("decided", DASH)),
                str(x.get("moved", DASH)),
                str(x.get("other", DASH)),
                _signed_duration(x.get("error")),
                _signed_duration(x.get("saved")),
                _signed_duration(x.get("net")),
                str(x.get("ready") or DASH),
            ]
        )
    widths = [max(len(r[i]) for r in table) for i in range(len(head))]
    out = ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip() for r in table]
    out.append(
        "net is an estimate: how long a moved job would really take on the other machine "
        "is unknown until it runs there"
    )
    return out
