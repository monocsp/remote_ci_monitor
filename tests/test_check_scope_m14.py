"""`core/check_scope.py` 를 고정 데이터로 돌린다(M14 §4.2, PLAN.md 「fail-open 금지」).

입출력이 없는 모듈이라 대역 서버 없이 줄 · 귀속 · status 항목만 넘긴다. 행마다의 동작은
`tests/test_cli_check_m14.py` 가 `rcm check` 를 거쳐 잠근다. 여기서는 규칙의 모서리를 본다.
"""

from __future__ import annotations

from remote_ci_monitor.core import check_scope as cs

POOL_DEFAULT = {"placement": "pool", "pool": "default", "pools": [], "checks": []}


def entry(name: str, **over):
    return {"name": name, **POOL_DEFAULT, **over}


def states(scoped):
    return [(r.name, r.state, r.downgraded) for r in scoped]


def test_fold_names_keeps_order_and_drops_repeats():
    assert cs.fold_names(["b", "a", "b", "a"]) == ["b", "a"]
    assert cs.fold_names(None) == []


def test_common_rows_and_ok_rows_are_untouched():
    rows = [("python", True, "x"), ("server", False, "down"), ("pools", None, "held")]
    targets = {2: cs.Target(cs.KIND_POOLS, frozenset({"linux"}))}
    got = cs.rescope(rows, targets, ["app"], [entry("app")])
    assert states(got) == [
        ("python", "ok", False),
        ("server", "fail", False),
        ("pools", "warn", False),
    ]


def test_known_other_target_is_downgraded_with_the_suffix():
    rows = [("pools", False, "linux (no workers)")]
    targets = {0: cs.Target(cs.KIND_POOLS, frozenset({"linux"}))}
    (got,) = cs.rescope(rows, targets, ["app", "b"], [entry("app"), entry("b")])
    assert (got.state, got.downgraded) == ("warn", True)
    assert got.detail == "linux (no workers) · not needed by --preset app, b"


def test_unknown_target_and_unknown_requirement_stay_failed():
    rows = [("pools", False, "x")]
    unknown = {0: cs.Target(cs.KIND_POOLS, None)}
    assert cs.rescope(rows, unknown, ["app"], [entry("app")])[0].state == "fail"
    known = {0: cs.Target(cs.KIND_POOLS, frozenset({"linux"}))}
    no_pool = {"name": "app", "placement": "pool"}
    assert cs.rescope(rows, known, ["app"], [no_pool])[0].state == "fail"
    assert cs.rescope(rows, known, ["app"], None)[0].state == "fail"


def test_any_capable_named_preset_needs_no_pool():
    rows = [("pools", False, "x")]
    targets = {0: cs.Target(cs.KIND_POOLS, frozenset({"default"}))}
    cap = entry("cap", placement="any-capable", pool=None)
    assert cs.rescope(rows, targets, ["cap"], [cap])[0].state == "warn"


def test_capacity_is_raised_for_a_named_unreachable_preset_and_never_lowered():
    warn = [("capacity", None, "1/2")]
    fail = [("capacity", False, "0/2")]
    t = {0: cs.Target(cs.KIND_CAPACITY, frozenset({"cap"}))}
    assert cs.rescope(warn, t, ["cap"], [entry("cap")])[0].state == "fail"
    assert cs.rescope(warn, t, ["app"], [entry("app")])[0].state == "warn"
    assert cs.rescope(fail, t, ["app"], [entry("app")])[0].state == "fail"


def test_release_belongs_to_a_role_or_the_repo_key():
    rows = [("release other", False, "lacks inputs")]
    t = {0: cs.Target(cs.KIND_RELEASE, frozenset({"other"}))}
    st = [entry("app")]
    assert cs.rescope(rows, t, ["app"], st)[0].state == "warn"
    roles = {"other": {"app"}}
    assert cs.rescope(rows, t, ["app"], st, release_presets=roles)[0].state == "fail"
    assert cs.rescope(rows, t, ["app"], st, config_repo_of={"app": "other"})[0].state == "fail"
    assert cs.rescope(rows, t, ["app"], [entry("app", repo="other")])[0].state == "fail"


def test_machines_targets():
    m = [{"id": "m1", "checks": [{"preset": "x", "state": "failed"}]}]
    assert cs.machines_targets(m) == frozenset({"x"})
    m[0]["checks"].append({"state": "failed"})
    assert cs.machines_targets(m) is None
    local = [{"kind": "local", "lanes": 0, "checks": [{"state": "failed"}]}]
    assert cs.machines_targets(local) is None  # 셀 항목이 없다 — 비었으니 모름
    assert cs.machines_targets(None) is None


def test_pools_and_service_targets():
    assert cs.pools_targets(None) is None
    assert cs.pools_targets({"pools_without_workers": None}) is None
    assert cs.pools_targets({}) is None
    assert cs.pools_targets({"pools_without_workers": ["linux"]}) == frozenset({"linux"})
    h = {
        "preset_env": {
            "a": {"missing_tools": ["cargo"], "missing_passthrough": []},
            "b": {"missing_tools": [], "missing_passthrough": ["JAVA_HOME"]},
            "c": {"missing_tools": ["x"], "missing_passthrough": []},
        }
    }
    assert cs.service_tools_targets(h, {"c"}) == frozenset({"a", "b"})


def test_unknown_preset_rows():
    got = cs.unknown_preset_rows(["app", "nope", "", "a b"], ["app", "gate"])
    assert [d for _, _, d in got] == [
        "'nope' is not on this server — it has: app, gate",
        "'' is not on this server — it has: app, gate",
        "'a b' is not on this server — it has: app, gate",
    ]
    (row,) = cs.unknown_preset_rows(["b"], [], config_names=["b"], config_path="/x/server.toml")
    assert row == (
        "preset",
        False,
        "'b' is not on this server — it has: (none) · it is in /x/server.toml: run rcm reload",
    )
