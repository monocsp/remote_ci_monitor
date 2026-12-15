"""`rcm check --preset NAME` 의 귀속과 다시 매기기(M14 결정 708 ~ 712 · 717 · 724).

입출력도 시계도 없는 순수 모듈이다. `cmd_check` 가 다 만든 줄과, 줄마다 그 줄이 등급을 매긴
바로 그 답에서 셈한 귀속(대상의 집합이나 모름)을 넘긴다. 이 모듈은 지목한 프리셋의 필요 대상을
셈하고 FAIL 줄을 낮출지 정하며 모르는 이름에 `preset` 줄을 더한다.

규칙은 하나다. FAIL 줄은 귀속을 알고 지목한 프리셋의 필요 대상을 하나도 담지 않을 때만
`warn` 이 된다. 모름 · 공통 줄 · 필요 대상을 모를 때는 FAIL 로 남는다(PLAN.md 「fail-open 금지」).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

#: 귀속의 종류 — 줄마다 하나(명세 §4.1 의 표)
KIND_POOLS = "pools"
KIND_CAPACITY = "capacity"
KIND_MACHINES = "machines"
KIND_TOOLS = "tools"
KIND_RELEASE = "release"

STATE_OK = "ok"
STATE_WARN = "warn"
STATE_FAIL = "fail"


@dataclass(frozen=True)
class Target:
    """FAIL 줄 하나의 귀속. `names` 가 None 이면 rcm 이 대상을 가리지 못했다(모름)."""

    kind: str
    names: frozenset[str] | None


@dataclass(frozen=True)
class ScopedRow:
    name: str
    state: str
    detail: str
    downgraded: bool


def fold_names(raw: Iterable[str] | None) -> list[str]:
    """`--preset` 값을 준 차례대로 두고 겹친 이름을 하나로 접는다."""
    out: list[str] = []
    for n in raw or ():
        if n not in out:
            out.append(n)
    return out


def state_of(ok: bool | None) -> str:
    return STATE_OK if ok else (STATE_WARN if ok is None else STATE_FAIL)


def _known(names: Iterable[Any]) -> frozenset[str] | None:
    """FAIL 을 만든 이름의 집합. 비었으면 FAIL 의 까닭을 가리지 못한 것이라 모름이다."""
    got = frozenset(str(n) for n in names)
    return got or None


# ── 줄마다의 귀속(그 줄이 읽은 답에서) ─────────────────────────────────────────


def pools_targets(health: Any) -> frozenset[str] | None:
    """`pools` 줄 — 받아 둔 첫 `/api/health` 의 `pools_without_workers`. 답이 없거나 목록이
    아니면 모름이다."""
    if not isinstance(health, dict):
        return None
    dead = health.get("pools_without_workers", [])
    if not isinstance(dead, list):
        return None
    return _known(dead)


def capacity_targets(health: Any) -> frozenset[str] | None:
    """`capacity` 줄 — 돌 곳이 없는 프리셋. 이 줄은 낮추지 않고 Q3 a 로 올리기만 한다."""
    cap = health.get("capacity") if isinstance(health, dict) else None
    if not isinstance(cap, dict):
        return frozenset()
    gone = cap.get("unreachable") or []
    if not isinstance(gone, list):
        return None  # 꼴이 깨진 목록 — 줄은 「못 셌다」로 그려지고 귀속은 모름이다
    return frozenset(str(n) for n in gone)


def machines_targets(machines: Sequence[Any] | None) -> frozenset[str] | None:
    """`machines` 줄 — `failed` 검사와 `recheck_needed` 가 있는 `needed` 검사의 `preset`.
    `lanes = 0` 인 `@local` 은 줄과 똑같이 뺀다. `preset` 이 없는 항목이 하나라도 있으면 모름."""
    if machines is None:
        return None
    names: set[str] = set()
    for m in machines:
        if not isinstance(m, dict) or (m.get("kind") == "local" and m.get("lanes") == 0):
            continue
        for c in m.get("checks") or []:
            if not isinstance(c, dict):
                continue
            failed = c.get("state") == "failed"
            stalled = c.get("state") == "needed" and bool(c.get("recheck_needed"))
            if not (failed or stalled):
                continue
            preset = c.get("preset")
            if not preset:
                return None  # mutcheck: m14-scope-machines-no-preset-downgraded
            names.add(str(preset))
    return _known(names)


def service_tools_targets(health: Any, capable: Iterable[str]) -> frozenset[str] | None:
    """`service preset tools` 줄 — `preset_env` 에서 도구나 passthrough 가 빠진 이름. 줄이
    건너뛰는 any-capable 이름은 뺀다."""
    facts = health.get("preset_env") if isinstance(health, dict) else None
    if not isinstance(facts, dict):
        return None
    skip = set(capable)
    names: set[str] = set()
    for name, entry in facts.items():
        if not isinstance(entry, dict) or name in skip:
            continue
        if entry.get("missing_tools"):
            names.add(str(name))
        if entry.get("missing_passthrough"):
            names.add(str(name))  # mutcheck: m14-scope-service-unset-ignored
    return _known(names)


# ── 지목한 프리셋의 필요 대상 ──────────────────────────────────────────────────


def _required_from_status(
    kind: str, named: Sequence[str], by_name: Mapping[str, Mapping[str, Any]]
) -> frozenset[str] | None:
    """`pools` · `machines` 줄의 필요 대상. 지목한 프리셋의 status 항목에 그 줄이 읽는 키가
    없으면 모름(None)이다 — 빠진 키를 빈 값으로 읽으면 필요 대상이 알려진 것처럼 된다."""
    keys = ("placement", "pool") if kind == KIND_POOLS else ("checks",)
    out: set[str] = set()
    for n in named:
        entry = by_name.get(n)
        if entry is None:
            continue  # 서버에 없는 이름 — `preset` 줄이 FAIL 을 낸다
        if any(k not in entry for k in keys):
            return None  # mutcheck: m14-scope-required-unknown-downgraded
        if kind == KIND_POOLS:
            if entry.get("placement") != "pool":
                continue  # any-capable 은 `capacity` 로 판정한다(Q3 a)
            needed = [entry.get("pool")]  # mutcheck: m14-scope-pool-extras-required
            out.update(str(p) for p in needed if p)  # mutcheck: m14-scope-named-pool-ignored
        else:
            out.add(n)
            checks = [str(c) for c in entry.get("checks") or []]
            out.update(checks)  # mutcheck: m14-scope-machines-checks-ignored
    return frozenset(out)


def _required_repos(
    named: Sequence[str],
    by_name: Mapping[str, Mapping[str, Any]],
    config_repo_of: Mapping[str, str],
    release_presets: Mapping[str, Iterable[str]],
) -> frozenset[str]:
    """`release <repo>` 줄의 필요 대상 — 지목한 프리셋을 어느 역할에 적은 레포와, 지목한
    프리셋의 `repo`(서버 설정이나 `/api/status`)."""
    repos: set[str] = set()
    for n in named:
        for repo, roles in release_presets.items():
            if n in set(roles):
                repos.add(repo)  # mutcheck: m14-scope-release-own-repo-downgraded
        for repo in (config_repo_of.get(n), (by_name.get(n) or {}).get("repo")):
            if repo:
                repos.add(str(repo))  # mutcheck: m14-scope-release-repo-key-ignored
    return frozenset(repos)


def _tools_row_needed(targets: frozenset[str], named: Sequence[str]) -> bool:
    """도구 줄 둘 — 그 줄의 대상에 지목한 프리셋이 들었나."""
    return bool(targets & set(named))  # mutcheck: m14-scope-named-tools-ignored


# ── 모르는 이름 ───────────────────────────────────────────────────────────────


def unknown_preset_rows(
    named: Sequence[str],
    server_names: Sequence[str],
    *,
    config_names: Iterable[str] = (),
    config_path: str | None = None,
) -> list[tuple[str, bool, str]]:
    """서버에 없는 지목 이름마다 `preset` FAIL 줄 하나(결정 712). 빈 이름이나 띄어쓰기가 든
    이름도 모르는 이름이다."""
    have = ", ".join(server_names) or "(none)"
    local = set(config_names)
    rows: list[tuple[str, bool, str]] = []
    for n in named:
        if n and not any(ch.isspace() for ch in n) and n in server_names:
            continue
        detail = f"{n!r} is not on this server — it has: {have}"
        if config_path and n in local:
            detail += f" · it is in {config_path}: run rcm reload"
        rows.append(("preset", False, detail))  # mutcheck: m14-unknown-preset-no-row
    return rows


# ── 다시 매기기 ───────────────────────────────────────────────────────────────


def rescope(
    rows: Sequence[tuple[str, bool | None, str]],
    targets: Mapping[int, Target],
    named: Sequence[str],
    status_presets: Sequence[Any] | None,
    *,
    config_repo_of: Mapping[str, str] | None = None,
    release_presets: Mapping[str, Iterable[str]] | None = None,
) -> list[ScopedRow]:
    """줄마다 `state` 와 `downgraded` 를 정한다. `targets` 는 줄 번호 → 귀속이고 없는 번호는
    공통 줄이다(이름은 겹칠 수 있어 번호로 짝짓는다)."""
    plain = [ScopedRow(n, state_of(ok), d, False) for n, ok, d in rows]
    if status_presets is None:  # mutcheck: m14-scope-status-none-downgraded
        return plain  # /api/status 를 못 읽었다 — 필요 대상을 하나도 모른다
    by_name = {str(p.get("name")): p for p in status_presets or [] if isinstance(p, dict)}
    required = {
        KIND_POOLS: _required_from_status(KIND_POOLS, named, by_name),
        KIND_MACHINES: _required_from_status(KIND_MACHINES, named, by_name),
        KIND_RELEASE: _required_repos(named, by_name, config_repo_of or {}, release_presets or {}),
    }
    suffix = f" · not needed by --preset {', '.join(named)}"
    out: list[ScopedRow] = []
    for i, row in enumerate(plain):
        target = targets.get(i)
        if target is None:  # mutcheck: m14-scope-global-row-downgraded
            out.append(row)  # 공통 줄 — 모든 프리셋이 필요로 한다
            continue
        if target.kind == KIND_CAPACITY:
            hit = row.state == STATE_WARN and bool(target.names and target.names & set(named))
            if hit:  # mutcheck: m14-capacity-named-unreachable-warn
                row = ScopedRow(row.name, STATE_FAIL, row.detail, False)
            out.append(row)  # capacity 는 낮추지 않는다
            continue
        if row.state != STATE_FAIL:
            out.append(row)
            continue
        if target.names is None:  # mutcheck: m14-scope-unknown-downgraded
            out.append(row)
            continue
        names = target.names or frozenset()
        if target.kind == KIND_TOOLS:
            keep = _tools_row_needed(names, named)
        else:
            need = required.get(target.kind)
            keep = need is None or bool(names & need)
        if keep:
            out.append(row)
            continue
        out.append(ScopedRow(row.name, STATE_WARN, row.detail + suffix, True))
    return out
