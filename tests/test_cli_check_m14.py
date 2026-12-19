"""`rcm check --preset NAME` 과 `rcm check --json`(M14 PR1).

명세: docs/m14-workplan.md §4.1 ~ §4.4 · §7 의 CJ 행. 서버는 `fake_rcm_http.FakeRcm`(127.0.0.1 의
임시 포트)이 경로마다 손으로 쓴 JSON 을 돌려준다. 운영 서버 · 설정은 건드리지 않는다 — HOME 과
cwd 를 tmp 로 두고 `RCM_*` · `XDG_CONFIG_HOME` 을 지운다.

**구현보다 먼저 썼다(test-first).**
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from fake_rcm_http import FakeRcm, free_port
from remote_ci_monitor import __version__, cli
from remote_ci_monitor.client import ClientError
from test_cli_discover import FakeDiscover, found

ABSENT = "rcm-m14-absent-tool"
SUFFIX = " · not needed by --preset "
DEFAULT_POOL = {"placement": "pool", "pool": "default", "pools": []}


def preset(name: str, **over: Any) -> dict[str, Any]:
    p: dict[str, Any] = {"name": name, "repo": None, "checks": [], **DEFAULT_POOL}
    p.update(over)
    return p


def health(**over: Any) -> dict[str, Any]:
    h: dict[str, Any] = {"ok": True, "version": __version__, "pools_without_workers": []}
    h.update(over)
    return h


def status(presets: list[dict[str, Any]], **server: Any) -> dict[str, Any]:
    return {
        "presets": presets,
        "display_timezone": "UTC",
        "generated_at": "2026-12-15T00:00:00Z",
        "server": {"lanes": 1, "workers": [], **server},
    }


def run(capsys, *argv: str) -> tuple[int, str, str]:
    try:
        code = cli.main(["check", *argv])
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 2
    cap = capsys.readouterr()
    return code, cap.out, cap.err


#: 13칸보다 긴 줄 이름 — 띄어쓰기가 들어 있어 첫 칸으로는 자를 수 없다
LONG_NAMES = (
    "service preset tools",
    "local preset tools",
    "local data dir",
    "irreversible hold",
    "server identity",
)


def rows(out: str) -> list[tuple[str, str, str]]:
    """글 출력 → (라벨, 이름, 설명) 목록. 13칸을 넘는 이름도 읽는다."""
    got: list[tuple[str, str, str]] = []
    for line in out.splitlines():
        label = line[:4].strip()
        rest = line[5:] if label == "ok" else line[6:]  # 라벨 "ok " 는 세 칸이다
        if len(rest) > 13 and rest[13] != " ":
            long = [n for n in LONG_NAMES if rest.startswith(n + " ")]
            name = long[0] if long else rest.partition(" ")[0]
            detail = rest[len(name) + 1 :]
        else:
            name, detail = rest[:13].rstrip(), rest[14:]
        got.append((label, name, detail))
    return got


def row(out: str, name: str) -> tuple[str, str]:
    hits = [(lab, d) for lab, n, d in rows(out) if n == name]
    assert hits, f"no {name!r} row in:\n{out}"
    return hits[0]


def has_row(out: str, name: str) -> bool:
    return any(n == name for _, n, _ in rows(out))


@pytest.fixture
def fake(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    for var in ("XDG_CONFIG_HOME", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG", "RCM_LABEL"):
        monkeypatch.delenv(var, raising=False)
    f = FakeRcm()
    # 주소를 늘 준다 — 비우면 같은 네트워크를 뒤진다
    monkeypatch.setenv("RCM_SERVER", f.url)
    monkeypatch.setenv("RCM_TOKEN", "m14-marker-token")
    f.route("GET", "/api/whoami", {"name": "alice", "admin": False})
    f.route("GET", "/api/health", health())
    f.route("GET", "/api/status", status([preset("app")]))
    yield f
    f.close()


def server_toml(tmp_path: Path, fake: FakeRcm, body: str) -> Path:
    data = tmp_path / "data"
    p = tmp_path / "server.toml"
    p.write_text(
        f'[server]\nbind = "127.0.0.1"\nport = {fake.port}\ndata_dir = "{data}"\n'
        f"advertise = false\n\n{body}",
        encoding="utf-8",
    )
    return p


APP_B_TOML = f"""\
[[presets]]
name = "app"
argv = ["true"]
pool = "default"

[[presets]]
name = "b"
argv = ["true"]
pool = "default"
requires = ["{ABSENT}"]
"""

OTHER_REPO_TOML = """\
[[presets]]
name = "oplan"
argv = ["true"]
pool = "default"

[[repos]]
name = "other"
url = "git@example.com:org/other.git"

[repos.other.release.presets]
plan = "oplan"
upload = "oplan"
review = "oplan"
"""


def dead_linux(fake: FakeRcm, presets: list[dict[str, Any]] | None = None) -> None:
    fake.route("GET", "/api/health", health(pools_without_workers=["linux"]))
    fake.route(
        "GET",
        "/api/status",
        status(presets or [preset("gate", pool="linux"), preset("app")]),
    )


# ── CJ1 · CJ2 · CJ21 — 다른 풀의 죽은 워커 ───────────────────────────────────


def test_cj1_named_preset_on_the_dead_pool_still_fails(fake, capsys):
    # CJ1
    dead_linux(fake)
    code, out, _ = run(capsys, "--preset", "gate")
    assert code == 1
    label, detail = row(out, "pools")
    assert label == "FAIL" and "linux" in detail and SUFFIX not in detail
    code, out, _ = run(capsys)
    assert code == 1 and row(out, "pools")[0] == "FAIL"


def test_cj2_other_pool_failure_is_a_warning_for_another_preset(fake, capsys):
    # CJ2
    dead_linux(fake)
    _, plain, _ = run(capsys)
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 0, out
    label, detail = row(out, "pools")
    assert label == "warn"
    assert "linux" in detail and detail.endswith(" · not needed by --preset app")
    assert [n for _, n, _ in rows(out)] == [n for _, n, _ in rows(plain)]
    code, out, _ = run(capsys)
    assert code == 1 and row(out, "pools")[0] == "FAIL"


def test_cj21_json_marks_the_downgraded_row(fake, capsys):
    # CJ21
    dead_linux(fake)
    _, plain, _ = run(capsys)
    code, out, _ = run(capsys, "--json", "--preset", "app")
    assert code == 0
    doc = json.loads(out)
    assert doc["presets"] == ["app"] and doc["ok"] is True and doc["exit"] == 0
    pools = [r for r in doc["rows"] if r["name"] == "pools"][0]
    assert pools["state"] == "warn" and pools["downgraded"] is True
    assert pools["detail"] == row(plain, "pools")[1] + " · not needed by --preset app"
    assert all(r["downgraded"] is False for r in doc["rows"] if r["name"] != "pools")


# ── CJ3 · CJ4 · CJ37 — service preset tools ─────────────────────────────────


def tools_fake(fake: FakeRcm, b_entry: dict[str, Any]) -> None:
    fake.route(
        "GET",
        "/api/health",
        health(preset_env={"app": {"missing_tools": [], "missing_passthrough": []}, "b": b_entry}),
    )
    fake.route("GET", "/api/status", status([preset("app"), preset("b")]))


APP_ONLY_TOML = """\
[[presets]]
name = "app"
argv = ["true"]
pool = "default"
"""


def test_cj3_service_tools_of_another_preset_is_a_warning(fake, tmp_path, capsys):
    # CJ3
    tools_fake(fake, {"missing_tools": ["cargo"], "missing_passthrough": []})
    cfg = str(server_toml(tmp_path, fake, APP_ONLY_TOML))
    code, out, _ = run(capsys, "--preset", "app", "--config", cfg)
    assert code == 0, out
    assert not has_row(out, "local preset tools")
    label, detail = row(out, "service preset tools")
    assert label == "warn" and "b (missing cargo)" in detail and detail.endswith(SUFFIX + "app")
    code, out, _ = run(capsys, "--config", cfg)
    assert code == 1 and row(out, "service preset tools")[0] == "FAIL"


def test_cj4_a_healthy_named_preset_does_not_hide_a_broken_one(fake, tmp_path, capsys):
    # CJ4
    tools_fake(fake, {"missing_tools": ["cargo"], "missing_passthrough": []})
    cfg = str(server_toml(tmp_path, fake, APP_ONLY_TOML))
    for argv in (("--preset", "app", "--preset", "b"), ("--preset", "b")):
        code, out, _ = run(capsys, *argv, "--config", cfg)
        label, detail = row(out, "service preset tools")
        assert code == 1 and label == "FAIL" and SUFFIX not in detail


def test_cj37_unset_passthrough_belongs_to_its_preset(fake, tmp_path, capsys):
    # CJ37
    tools_fake(fake, {"missing_tools": [], "missing_passthrough": ["JAVA_HOME"]})
    cfg = str(server_toml(tmp_path, fake, APP_ONLY_TOML))
    code, out, _ = run(capsys, "--preset", "app", "--config", cfg)
    label, detail = row(out, "service preset tools")
    assert code == 0 and label == "warn" and "b (JAVA_HOME unset)" in detail
    assert detail.endswith(SUFFIX + "app")
    code, out, _ = run(capsys, "--preset", "b", "--config", cfg)
    assert code == 1 and row(out, "service preset tools")[0] == "FAIL"


# ── CJ5 · CJ26 — 이름 ─────────────────────────────────────────────────────────


def test_cj5_unknown_name_adds_a_failing_preset_row(fake, tmp_path, capsys):
    # CJ5
    fake.route("GET", "/api/status", status([preset("app"), preset("gate")]))
    code, out, _ = run(capsys, "--preset", "nope")
    label, detail = row(out, "preset")
    assert code == 1 and label == "FAIL"
    assert detail == "'nope' is not on this server — it has: app, gate"
    names = [n for _, n, _ in rows(out)]
    assert names.index("preset") == names.index("presets") + 1
    code, out, _ = run(capsys, "--preset", "app", "--preset", "nope")
    assert code == 1 and "'nope'" in row(out, "preset")[1]
    # (c) 서버 설정에는 있지만 서버가 아직 다시 읽지 않았다
    cfg = server_toml(tmp_path, fake, APP_B_TOML)
    code, out, _ = run(capsys, "--preset", "b", "--config", str(cfg))
    label, detail = row(out, "preset")
    assert code == 1 and label == "FAIL"
    assert detail.endswith(f" · it is in {cfg}: run rcm reload")


def test_cj26_flag_forms(fake, capsys):
    # CJ26
    once = run(capsys, "--preset", "app")
    assert run(capsys, "--preset", "app", "--preset", "app") == once
    assert run(capsys, "--preset=app") == once
    for extra in ((), ("--json",)):
        code, out, err = run(capsys, *extra, "--preset")
        assert code == 2 and out == "" and "usage:" in err
    for bad in ("", "a b"):
        code, out, _ = run(capsys, "--preset", bad)
        assert code == 1 and row(out, "preset")[0] == "FAIL"
    code, out, _ = run(capsys, "--json", "--preset", "app", "--preset", "app")
    assert json.loads(out)["presets"] == ["app"]


# ── CJ6 · CJ7 · CJ12 — 공통 줄 ───────────────────────────────────────────────


def no_downgrade(out: str) -> bool:
    return SUFFIX not in out


def test_cj6_unreachable_server_downgrades_nothing(fake, monkeypatch, capsys):
    # CJ6
    monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{free_port()}")
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "server")[0] == "FAIL" and no_downgrade(out)
    assert not has_row(out, "preset")
    # (b) 설정된 서버도 찾은 서버도 없다
    monkeypatch.delenv("RCM_SERVER")
    monkeypatch.setattr(cli, "discover", FakeDiscover(()))
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "server")[0] == "FAIL" and no_downgrade(out)
    assert not has_row(out, "preset")


def test_cj6c_server_gone_after_health(fake, capsys):
    # CJ6
    fake.route("GET", "/api/whoami", {"error": "gone"}, status=503)
    fake.route("GET", "/api/status", {"error": "gone"}, status=503)
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and no_downgrade(out)
    assert row(out, "token")[0] == "FAIL" and row(out, "presets")[0] == "FAIL"
    assert not has_row(out, "preset")


def test_cj7_bad_token_stays_failed(fake, capsys):
    # CJ7
    fake.route("GET", "/api/whoami", {"error": "unknown token"}, status=401)
    code, out, _ = run(capsys, "--preset", "app")
    label, detail = row(out, "token")
    assert code == 1 and label == "FAIL" and "unknown token" in detail
    assert row(out, "server")[0] == "ok" and no_downgrade(out)


def test_cj12_common_failures_stay_failed(fake, monkeypatch, capsys):
    # CJ12
    fake.route("GET", "/api/health", health(ok=False, error="db locked"), status=503)
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "server")[0] == "FAIL" and no_downgrade(out)
    fake.route("GET", "/api/health", health())
    stuck = {"measured_at": "2026-12-15T00:00:00Z", "volume_bytes": 10, "free_bytes": 1}
    fake.route(
        "GET", "/api/status", status([preset("app")], job_storage={**stuck, "no_progress": True})
    )
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "storage")[0] == "FAIL" and no_downgrade(out)
    fake.route("GET", "/api/status", status([preset("app")]))
    fake.route("GET", "/api/health", health(min_client_version="999.0.0"))
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "client")[0] == "FAIL" and no_downgrade(out)
    fake.route("GET", "/api/health", health())
    monkeypatch.setattr(cli, "MIN_PYTHON", (99, 0, 0))
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "python")[0] == "FAIL" and no_downgrade(out)


# ── CJ8 · CJ9 · CJ40 — 모름과 capacity ────────────────────────────────────────


def test_cj8_unknowns_are_never_downgraded(fake, capsys):
    # CJ8
    fake.route("GET", "/api/health", health(pools_without_workers=None))
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "pools")[0] == "FAIL" and no_downgrade(out)
    fake.route("GET", "/api/health", health(lanes=0, capacity=None))
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "capacity")[0] == "FAIL"
    fake.route("GET", "/api/health", health(lanes=1, capacity=None))
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 0 and row(out, "capacity")[0] == "warn"


def test_cj8d_unanswered_health_keeps_pools_failed(fake, capsys):
    # CJ8
    fake.route("GET", "/api/health", {"error": "boom"}, status=500)
    code, out, _ = run(capsys, "--preset", "app")
    label, detail = row(out, "pools")
    assert code == 1 and label == "FAIL"
    assert detail.endswith(cli.POOLS_UNKNOWN_TEXT) and SUFFIX not in detail


def test_cj9_named_preset_with_nowhere_to_run_fails_capacity(fake, capsys):
    # CJ9
    fake.route(
        "GET", "/api/health", health(capacity={"total": 2, "reachable": 1, "unreachable": ["cap"]})
    )
    fake.route(
        "GET",
        "/api/status",
        status([preset("app"), preset("cap", placement="any-capable", pool=None)]),
    )
    code, out, _ = run(capsys, "--preset", "cap")
    label, detail = row(out, "capacity")
    assert code == 1 and label == "FAIL" and "cap" in detail
    code, out, _ = run(capsys)
    assert code == 0 and row(out, "capacity")[0] == "warn"


def test_cj40_a_pending_check_counts_as_nowhere_to_run(fake, capsys):
    # CJ40
    fake.route(
        "GET", "/api/health", health(capacity={"total": 2, "reachable": 1, "unreachable": ["app"]})
    )
    fake.route("GET", "/api/status", status([preset("app", checks=["chk"]), preset("chk")]))
    pending = {"preset": "chk", "state": "needed", "recheck_needed": False}
    fake.route("GET", "/api/machines", {"machines": [{"id": "m1", "checks": [pending]}]})
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "capacity")[0] == "FAIL" and "app" in row(out, "capacity")[1]
    code, out, _ = run(capsys)
    assert code == 0 and row(out, "capacity")[0] == "warn" and row(out, "machines")[0] == "ok"


# ── CJ10 · CJ11 · CJ38 · CJ39 · CJ46 — pools ─────────────────────────────────


def test_cj10_only_the_presets_own_pool_is_needed(fake, capsys):
    # CJ10
    st = status([preset("m", pool="linux", pools=["mac2"])])
    fake.route("GET", "/api/status", st)
    fake.route("GET", "/api/health", health(pools_without_workers=["linux"]))
    code, out, _ = run(capsys, "--preset", "m")
    assert code == 1 and row(out, "pools")[0] == "FAIL"
    fake.route("GET", "/api/health", health(pools_without_workers=["mac2"]))
    code, out, _ = run(capsys, "--preset", "m")
    assert code == 0 and row(out, "pools")[0] == "warn"
    assert row(out, "pools")[1].endswith(SUFFIX + "m")
    assert run(capsys)[0] == 1


def test_cj11_dispatch_only_server_needs_default_workers(fake, capsys):
    # CJ11
    fake.route("GET", "/api/status", status([preset("app")], lanes=0))
    fake.route("GET", "/api/health", health(lanes=0, pools_without_workers=["linux"]))
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 0 and row(out, "pools")[0] == "warn"
    assert run(capsys)[0] == 1
    fake.route("GET", "/api/health", health(lanes=0, pools_without_workers=["default", "linux"]))
    code, out, _ = run(capsys, "--preset", "app")
    label, detail = row(out, "pools")
    assert code == 1 and label == "FAIL" and "default" in detail
    assert run(capsys)[0] == 1


OLD_HEALTH = {"ok": True, "version": __version__, "pools_without_workers": []}


def test_cj13_healthy_old_server(fake, capsys):
    # CJ13
    fake.route("GET", "/api/health", dict(OLD_HEALTH))
    code, out, err = run(capsys, "--preset", "app")
    assert code == 0, out
    assert "Traceback" not in err
    for gone in ("capacity", "service preset tools", "irreversible hold", "machines", "placement"):
        assert not has_row(out, gone)


def test_cj38_old_server_dead_pool_is_a_warning(fake, capsys):
    # CJ38
    fake.route("GET", "/api/health", {**OLD_HEALTH, "pools_without_workers": ["linux"]})
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 0 and row(out, "pools")[0] == "warn"
    assert run(capsys)[0] == 1


@pytest.mark.parametrize("missing", ["placement", "pool"])
def test_cj39_status_without_pool_keys_is_unknown(fake, capsys, missing):
    # CJ39
    entry = preset("app")
    del entry[missing]
    fake.route("GET", "/api/status", status([entry]))
    fake.route("GET", "/api/health", {**OLD_HEALTH, "pools_without_workers": ["linux"]})
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "pools")[0] == "FAIL" and no_downgrade(out)


def test_cj46_one_named_pool_keeps_the_whole_row(fake, capsys):
    # CJ46
    fake.route(
        "GET", "/api/status", status([preset("gate", pool="linux"), preset("m2", pool="mac2")])
    )
    fake.route("GET", "/api/health", health(pools_without_workers=["linux", "mac2"]))
    code, out, _ = run(capsys, "--preset", "gate")
    label, detail = row(out, "pools")
    assert code == 1 and label == "FAIL" and "linux" in detail and "mac2" in detail
    assert SUFFIX not in detail


# ── CJ34 ~ CJ36 — machines ───────────────────────────────────────────────────


def machines(*checks: dict[str, Any]) -> dict[str, Any]:
    return {"machines": [{"id": "m1", "checks": list(checks)}]}


FAILED_X = {"preset": "chk-x", "state": "failed"}


def test_cj34_another_presets_failed_check_is_a_warning(fake, capsys):
    # CJ34
    fake.route("GET", "/api/status", status([preset("app"), preset("chk-x")]))
    fake.route("GET", "/api/machines", machines(FAILED_X))
    code, out, _ = run(capsys, "--preset", "app")
    label, detail = row(out, "machines")
    assert code == 0 and label == "warn" and "chk-x" in detail
    assert detail.endswith(SUFFIX + "app")
    code, out, _ = run(capsys)
    assert code == 1 and row(out, "machines")[0] == "FAIL"


@pytest.mark.parametrize("case", ["a", "b", "c"])
def test_cj35_the_named_presets_own_check_fails(fake, capsys, case):
    # CJ35
    check = (
        {"preset": "chk-x", "state": "needed", "recheck_needed": True} if case == "c" else FAILED_X
    )
    fake.route("GET", "/api/status", status([preset("app", checks=["chk-x"]), preset("chk-x")]))
    fake.route("GET", "/api/machines", machines(check))
    name = "chk-x" if case == "b" else "app"
    code, out, _ = run(capsys, "--preset", name)
    assert code == 1 and row(out, "machines")[0] == "FAIL" and no_downgrade(out)


def test_cj36a_a_check_without_a_preset_is_unknown(fake, capsys):
    # CJ36
    fake.route("GET", "/api/status", status([preset("app"), preset("chk-y")]))
    fake.route(
        "GET",
        "/api/machines",
        machines({"state": "failed"}, {"preset": "chk-y", "state": "failed"}),
    )
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "machines")[0] == "FAIL" and no_downgrade(out)


def test_cj36b_status_without_checks_is_unknown(fake, capsys):
    # CJ36
    entry = preset("app")
    del entry["checks"]
    fake.route("GET", "/api/status", status([entry, preset("chk-x")]))
    fake.route("GET", "/api/machines", machines(FAILED_X))
    code, out, _ = run(capsys, "--preset", "app")
    assert code == 1 and row(out, "machines")[0] == "FAIL" and no_downgrade(out)


# ── CJ23 · CJ24 · CJ45 — 서버 설정의 줄 ───────────────────────────────────────


def test_cj23_local_tools_and_other_release_are_warnings(fake, tmp_path, capsys):
    # CJ23
    fake.route("GET", "/api/status", status([preset("app"), preset("b"), preset("oplan")]))
    cfg = str(server_toml(tmp_path, fake, APP_B_TOML + "\n" + OTHER_REPO_TOML))
    code, out, _ = run(capsys, "--preset", "app", "--config", cfg)
    for name in ("local preset tools", "release other"):
        label, detail = row(out, name)
        assert label == "warn" and detail.endswith(SUFFIX + "app"), (name, out)
    assert code == 0, out
    assert run(capsys, "--config", cfg)[0] == 1


def cj24_config(case: str) -> str:
    if case == "a":
        return APP_B_TOML + "\n" + OTHER_REPO_TOML.replace('upload = "oplan"', 'upload = "app"')
    if case == "b":
        app_repo = APP_B_TOML.replace(
            'name = "app"\nargv = ["true"]',
            'name = "app"\nargv = ["true"]\nrepo = "other"\nsource_modes = ["git_ref"]',
        )
        return app_repo + "\n" + OTHER_REPO_TOML
    return APP_B_TOML.replace(
        'name = "app"\nargv = ["true"]\npool = "default"',
        f'name = "app"\nargv = ["true"]\npool = "default"\nrequires = ["{ABSENT}"]',
    )


@pytest.mark.parametrize("case", ["a", "b", "c"])
def test_cj24_the_named_presets_own_failure_stays(fake, tmp_path, capsys, case):
    # CJ24
    app = preset("app", repo="other") if case == "b" else preset("app")
    fake.route("GET", "/api/status", status([app, preset("b"), preset("oplan")]))
    cfg = str(server_toml(tmp_path, fake, cj24_config(case)))
    code, out, _ = run(capsys, "--preset", "app", "--config", cfg)
    name = "local preset tools" if case == "c" else "release other"
    label, detail = row(out, name)
    assert code == 1 and label == "FAIL" and SUFFIX not in detail, out


def test_cj45_unreadable_status_keeps_every_scoped_row_failed(fake, tmp_path, capsys):
    # CJ45
    fake.route(
        "GET",
        "/api/health",
        health(preset_env={"b": {"missing_tools": ["cargo"], "missing_passthrough": []}}),
    )
    fake.route("GET", "/api/status", {"error": "boom"}, status=500)
    cfg = str(server_toml(tmp_path, fake, APP_B_TOML + "\n" + OTHER_REPO_TOML))
    code, out, _ = run(capsys, "--preset", "app", "--config", cfg)
    assert code == 1 and not has_row(out, "preset")
    for name in ("local preset tools", "service preset tools", "release other"):
        label, detail = row(out, name)
        assert label == "FAIL" and SUFFIX not in detail, (name, out)
    fake.route("GET", "/api/status", status([preset("app"), preset("b"), preset("oplan")]))
    code, out, _ = run(capsys, "--preset", "app", "--config", cfg)
    for name in ("local preset tools", "service preset tools", "release other"):
        label, detail = row(out, name)
        assert label == "warn" and detail.endswith(SUFFIX + "app"), (name, out)


# ── CJ14 · CJ17 ~ CJ20 · CJ22 — --json ───────────────────────────────────────

TOP_KEYS = ["check_version", "ok", "exit", "presets", "rows"]
ROW_KEYS = ["name", "state", "detail", "downgraded"]


def test_cj14_json_never_prints_the_token(fake, monkeypatch, capsys):
    # CJ14
    for setup in ("healthy", "401", "unreachable"):
        if setup == "401":
            fake.route("GET", "/api/whoami", {"error": "unknown token"}, status=401)
        if setup == "unreachable":
            monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{free_port()}")
        _, out, err = run(capsys, "--json", "--preset", "app")
        for text in (out, err):
            assert "m14-marker-token" not in text and "Authorization" not in text
            assert "Bearer" not in text


def json_states(fake: FakeRcm, monkeypatch, tmp_path) -> dict[str, tuple[str, ...]]:
    """CJ17 의 상태들 — 이름 → 덧붙일 argv. 대역은 부를 때마다 바꾼다."""
    return {
        "healthy": (),
        "one fail": (),
        "warn only": (),
        "unreachable": (),
        "no server": (),
        "401": (),
        "unknown preset": ("--preset", "nope"),
        "old server": (),
        "config": ("--config", str(server_toml(tmp_path, fake, APP_ONLY_TOML))),
    }


def arrange(state: str, fake: FakeRcm, monkeypatch) -> None:
    fake.route("GET", "/api/health", health())
    fake.route("GET", "/api/whoami", {"name": "alice", "admin": False})
    if state == "one fail":
        fake.route("GET", "/api/health", health(pools_without_workers=["linux"]))
    if state == "warn only":
        fake.route("GET", "/api/health", health(lanes=1, capacity=None))
    if state == "unreachable":
        monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{free_port()}")
    if state == "no server":
        monkeypatch.delenv("RCM_SERVER", raising=False)
        monkeypatch.setattr(cli, "discover", FakeDiscover(()))
    if state == "401":
        fake.route("GET", "/api/whoami", {"error": "unknown token"}, status=401)
    if state == "old server":
        fake.route("GET", "/api/health", dict(OLD_HEALTH))


def test_cj17_json_is_one_document_in_every_state(fake, monkeypatch, tmp_path, capsys):
    # CJ17
    for state, extra in json_states(fake, monkeypatch, tmp_path).items():
        with monkeypatch.context() as m:
            arrange(state, fake, m)
            code, out, _ = run(capsys, "--json", *extra)
        doc = json.loads(out)
        assert list(doc) == TOP_KEYS, state
        assert isinstance(doc["rows"], list) and doc["rows"][0]["name"] == "python", state
        assert all(list(r) == ROW_KEYS for r in doc["rows"]), state
        assert doc["exit"] == code and doc["check_version"] == 1, state


def test_cj18_ok_and_exit_follow_the_exit_code(fake, monkeypatch, capsys):
    # CJ18
    expect = {"healthy": 0, "warn only": 0, "one fail": 1}
    for state, want in expect.items():
        with monkeypatch.context() as m:
            arrange(state, fake, m)
            code, out, _ = run(capsys, "--json")
        doc = json.loads(out)
        assert code == want and doc["exit"] == want and doc["ok"] is (want == 0), state
        if state == "warn only":
            cap = [r for r in doc["rows"] if r["name"] == "capacity"][0]
            assert cap["state"] == "warn"


def test_cj19_json_rows_match_the_text_rows(fake, monkeypatch, capsys):
    # CJ19
    dead_linux(fake)
    pairs = [(), ("--preset", "app")]
    for extra in pairs:
        _, text, _ = run(capsys, *extra)
        _, out, _ = run(capsys, "--json", *extra)
        got = [(r["state"], r["name"], r["detail"]) for r in json.loads(out)["rows"]]
        want = [(lab.lower(), n, d) for lab, n, d in rows(text)]
        assert got == want
    # --server auto 로 찾은 서버
    monkeypatch.setenv("RCM_SERVER", "auto")
    monkeypatch.delenv("RCM_TOKEN")  # 찾은 서버에는 토큰을 보내지 않는다(A7)
    monkeypatch.setattr(
        cli, "discover", FakeDiscover((found("m", "127.0.0.1", fake.port, version=__version__),))
    )
    _, text, _ = run(capsys)
    _, out, _ = run(capsys, "--json")
    assert "(found on this network)" in row(text, "server")[1]
    got = [(r["state"], r["name"], r["detail"]) for r in json.loads(out)["rows"]]
    assert got == [(lab.lower(), n, d) for lab, n, d in rows(text)]


def test_cj20_repeated_row_names_are_all_kept(fake, capsys):
    # CJ20
    holds = [
        {"job_id": 1, "group": "store", "preset": "up", "worker": None},
        {"job_id": 2, "group": "play", "preset": "rv", "worker": "w1"},
    ]
    fake.route("GET", "/api/health", health(irreversible_holds=holds))
    _, text, _ = run(capsys)
    _, out, _ = run(capsys, "--json")
    doc = json.loads(out)
    assert len(doc["rows"]) == len(text.splitlines())
    assert [r["name"] for r in doc["rows"]].count("irreversible hold") == 2


def test_cj22_json_with_config_is_read_only(fake, tmp_path, capsys):
    # CJ22
    cfg = server_toml(tmp_path, fake, APP_ONLY_TOML)
    data = tmp_path / "data"
    data.mkdir()
    before = data.stat().st_mtime_ns, sorted(os.listdir(data))
    _, text, _ = run(capsys, "--config", str(cfg))
    code, out, _ = run(capsys, "--json", "--config", str(cfg))
    got = {r["name"]: r["state"] for r in json.loads(out)["rows"]}
    for name in ("local data dir", "local presets"):
        assert got[name] == row(text, name)[0].lower().strip()
    assert (data.stat().st_mtime_ns, sorted(os.listdir(data))) == before
    bad = tmp_path / "bad.toml"
    bad.write_text("[server\n", encoding="utf-8")
    code, out, _ = run(capsys, "--json", "--config", str(bad))
    doc = json.loads(out)
    assert code == 1 and doc["exit"] == 1
    assert [r["state"] for r in doc["rows"] if r["name"] == "server config"] == ["fail"]


# ── CJ15 · CJ43 · CJ27 — 플래그 없는 출력과 요청 ──────────────────────────────


def python_line() -> str:
    _, ok, detail = cli.python_row()
    return f"{'ok ' if ok else 'FAIL'}  {'python':<13} {detail}"


def cj15_expected(state: str, url: str) -> tuple[int, str]:
    """기준 빌드 8d0857d9 가 같은 대역에서 찍은 글(이 PR 의 코드를 바꾸기 전에 잡았다).
    줄마다 머신에 따라 바뀌는 것(python 판, 대역 주소, rcm 판)만 끼워 넣는다."""
    v = __version__
    head = [python_line()]
    server = f"ok   server        {url} · v{v}"
    client = f"ok   client        v{v} · same as server"
    common = [server, client, "ok   token         alice", "ok   presets       app"]
    tail = ["ok   timezone      UTC"]
    if state == "healthy":
        return 0, "\n".join([*head, *common, "ok   pools         default (1 lane)", *tail])
    if state == "one fail":
        pools = "FAIL  pools         default (1 lane) · linux (no workers)"
        return 1, "\n".join([*head, *common, pools, *tail])
    if state == "warn only":
        cap = f"warn  capacity      {cli.CAPACITY_UNKNOWN_TEXT}"
        return 0, "\n".join([*head, *common, "ok   pools         default (1 lane)", cap, *tail])
    raise AssertionError(state)


@pytest.mark.parametrize("state", ["healthy", "one fail", "warn only"])
def test_cj15_plain_output_is_byte_identical(fake, monkeypatch, capsys, state):
    # CJ15
    arrange(state, fake, monkeypatch)
    code, out, err = run(capsys)
    want_code, want = cj15_expected(state, fake.url)
    assert (code, out) == (want_code, want + "\n")
    assert err == ""


def test_cj15_unreachable_and_401_are_unchanged(fake, monkeypatch, capsys):
    # CJ15
    with monkeypatch.context() as m:
        arrange("401", fake, m)
        code, out, err = run(capsys)
    assert code == 1 and err == ""
    assert out.splitlines()[3] == "FAIL  token         unknown token"
    port = free_port()
    monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{port}")
    code, out, err = run(capsys)
    assert code == 1 and err == ""
    lines = out.splitlines()
    assert lines[0] == python_line()
    assert [lab for lab, _, _ in rows(out)][1:] == ["FAIL", "FAIL", "FAIL"]
    assert [n for _, n, _ in rows(out)][1:] == ["server", "token", "presets"]


def request_paths(fake: FakeRcm) -> list[tuple[str, str]]:
    return [(r.method, r.path) for r in fake.requests]


def test_cj43_requests_per_mode(fake, capsys):
    # CJ43
    fake.route("GET", "/api/machines", {"machines": []})
    seen: dict[tuple[str, ...], list[tuple[str, str]]] = {}
    for argv in ((), ("--json",), ("--preset", "app"), ("--preset", "app", "--json")):
        fake.requests.clear()
        run(capsys, *argv)
        seen[argv] = request_paths(fake)
    base = [
        ("GET", "/api/health"),
        ("GET", "/api/whoami"),
        ("GET", "/api/status"),
        ("GET", "/api/health"),
        ("GET", "/api/machines"),
    ]
    assert seen[()] == base and seen[("--json",)] == base
    scoped = [p for p in base if p != ("GET", "/api/health")]
    scoped.insert(0, ("GET", "/api/health"))
    for argv in (("--preset", "app"), ("--preset", "app", "--json")):
        assert seen[argv] == scoped, argv


def test_cj27_scoped_json_only_reads(fake, capsys):
    # CJ27
    fake.route("GET", "/api/machines", {"machines": []})
    run(capsys, "--preset", "app", "--json")
    assert fake.requests and all(r.method == "GET" for r in fake.requests)
    assert not any("recheck" in r.path or "/jobs" in r.path for r in fake.requests)


# ── CJ41 — 새어 나온 오류 ─────────────────────────────────────────────────────


def test_cj41a_leaked_error_becomes_a_check_row_with_json(fake, capsys):
    # CJ41
    fake.route("GET", "/api/health", [])
    code, out, err = run(capsys, "--json")
    doc = json.loads(out)
    assert code == 1 and doc["exit"] == 1 and doc["ok"] is False
    assert doc["rows"][0]["name"] == "python"
    assert doc["rows"][-1] == {
        "name": "check",
        "state": "fail",
        "detail": "stopped early: internal error (AttributeError)",
        "downgraded": False,
    }
    assert "Traceback" in err
    with pytest.raises(AttributeError):
        cli.main(["check"])


def test_cj41a_without_json_the_process_is_unchanged(fake):
    # CJ41
    fake.route("GET", "/api/health", [])
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from remote_ci_monitor.cli import main; sys.exit(main(['check']))",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ},
    )
    assert proc.returncode == 1 and proc.stdout == ""
    assert proc.stderr.rstrip().endswith("AttributeError: 'list' object has no attribute 'get'")


def test_cj41b_leaked_client_error(fake, monkeypatch, capsys):
    # CJ41
    def refuse(_cfg):
        raise ClientError(0, "cannot reach stub: refused")

    monkeypatch.setattr(cli, "_client_for", refuse)
    code, out, _ = run(capsys, "--json")
    doc = json.loads(out)
    assert code == 1 and doc["exit"] == 1
    assert doc["rows"][-1]["detail"] == "stopped early: cannot reach stub: refused"
    code, out, err = run(capsys)
    assert code == 3 and "cannot reach stub: refused" in err


def test_cj41c_ctrl_c_is_not_caught(fake, monkeypatch, capsys):
    # CJ41
    def interrupt(_cfg):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_client_for", interrupt)
    for extra in (("--json",), ()):
        code, out, err = run(capsys, *extra)
        assert code == 130 and out == "" and "interrupted" in err


# ── CJ28 — 도움말 ─────────────────────────────────────────────────────────────


def test_cj28_help_names_both_flags(capsys):
    # CJ28
    code, out, _ = run(capsys, "--help")
    assert code == 0
    assert "--json" in out and "--preset NAME" in out
    assert "repeat" in out


def test_python_line_helper_matches_platform():
    assert platform.python_version() in python_line()


def test_cj16_the_candidate_script_still_reads_the_plain_rows(fake, tmp_path, capsys):
    # CJ16
    import importlib.util

    templates = Path(cli.__file__).parent / "skills" / "rcm-store-connect" / "templates"
    spec = importlib.util.spec_from_file_location(
        "rcm_candidate_m14", templates / "rcm_candidate.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fake.route("GET", "/api/status", status([preset("app"), preset("oplan")]))
    cfg = str(server_toml(tmp_path, fake, OTHER_REPO_TOML))
    code, out, _ = run(capsys, "--config", cfg)
    _shown, bad, release_seen = mod.classify_rows(out, "other")
    assert code == 1 and release_seen and bad == 1


# ── P6 GAP-1 · GAP-2 ─────────────────────────────────────────────────────────

#: 꼴이 깨진 capacity — `unreachable` 이 목록이 아니고 `total` · `reachable` 이 없다
BROKEN_CAPACITY = {"unreachable": 5}


def test_gap1_plain_check_with_broken_capacity_prints_the_baseline_row(fake, capsys):
    # GAP-1 — 플래그 없는 점검은 귀속을 셈하지 않는다(결정 716). 기준 빌드는 이 답에
    # 「could not count」 줄을 찍었다
    fake.route("GET", "/api/health", health(lanes=1, capacity=BROKEN_CAPACITY))
    code, out, err = run(capsys)
    assert (code, err) == (0, ""), out + err
    assert row(out, "capacity") == ("warn", cli.CAPACITY_UNKNOWN_TEXT), out
    code, out, err = run(capsys, "--json")
    doc = json.loads(out)
    cap = [r for r in doc["rows"] if r["name"] == "capacity"]
    want = {"state": "warn", "detail": cli.CAPACITY_UNKNOWN_TEXT, "downgraded": False}
    assert cap == [{"name": "capacity", **want}], out
    assert code == 0 and err == "", out + err


def test_gap1_named_preset_with_broken_capacity_keeps_the_row(fake, capsys):
    # GAP-1 — --preset 에서도 깨진 목록은 모름이다(새어 나온 오류가 아니다)
    fake.route("GET", "/api/health", health(lanes=1, capacity=BROKEN_CAPACITY))
    code, out, err = run(capsys, "--preset", "app")
    assert err == "" and row(out, "capacity") == ("warn", cli.CAPACITY_UNKNOWN_TEXT), out + err
    assert not has_row(out, "check"), out


def test_gap1_plain_mode_computes_no_attribution(fake, tmp_path, monkeypatch, capsys):
    # GAP-1 — 플래그 없으면 귀속 함수는 하나도 불리지 않는다(PATH 를 두 번 찾지 않는다)
    from remote_ci_monitor.core import check_scope

    called: list[str] = []

    def spy(name: str):
        def f(*a: Any, **k: Any) -> Any:
            called.append(name)
            raise AssertionError(name)

        return f

    for name in ("capacity_targets", "pools_targets", "machines_targets", "service_tools_targets"):
        monkeypatch.setattr(check_scope, name, spy(name))
    monkeypatch.setattr(cli, "_local_tools_missing", spy("_local_tools_missing"))
    fake.route("GET", "/api/machines", {"machines": []})
    fake.route(
        "GET",
        "/api/health",
        health(
            capacity={"total": 2, "reachable": 1, "unreachable": ["b"]},
            preset_env={"b": {"missing_tools": [ABSENT]}},
        ),
    )
    cfg = str(server_toml(tmp_path, fake, APP_B_TOML + "\n" + OTHER_REPO_TOML))
    for argv in ((), ("--json",)):
        run(capsys, "--config", cfg, *argv)
    assert called == []


def test_gap1_local_tools_row_and_its_attribution_agree(tmp_path):
    # GAP-1 (P3 LOW 2) — `local preset tools` 줄과 그 귀속은 같은 규칙이다
    from remote_ci_monitor.config import load_server_config

    capable = '\n[[presets]]\nname = "c"\nargv = ["true"]\nplacement = "any-capable"\n'
    capable += f'requires = ["{ABSENT}"]\n'
    p = tmp_path / "s.toml"
    p.write_text(f'[server]\ndata_dir = "{tmp_path / "d"}"\n\n{APP_B_TOML}{capable}')
    cfg = load_server_config(str(p), check_tools=False)
    got = cli._local_preset_tools_row(cfg)
    assert got is not None and got[1] is False, got
    assert cli._local_tools_missing(cfg) == frozenset({"b"})


def test_cj14_a_paired_clients_secret_is_never_printed(fake, monkeypatch, capsys):
    # CJ14 — 짝지은 클라이언트의 pair_secret 도 어느 상태 · 모드에서도 찍히지 않는다
    from test_cli_discover import client_toml
    from test_pairing_client import Coordinator, Recorder, impostor_hello

    coord = Coordinator()
    text = f'token = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
    client_toml(Path(os.environ["HOME"]), text).chmod(0o600)
    monkeypatch.delenv("RCM_TOKEN")
    rec = Recorder()
    try:
        monkeypatch.setenv("RCM_SERVER", rec.url)
        for hello in (coord.hello_route(), impostor_hello):
            rec.routes[("POST", "/pair/hello")] = hello
            for argv in ((), ("--json",), ("--preset", "app"), ("--preset", "app", "--json")):
                _, out, err = run(capsys, *argv)
                assert "server identity" in out, out + err
                for text in (out, err):
                    assert coord.pair_secret not in text and coord.k.hex() not in text, argv
                    assert coord.token not in text and "Bearer" not in text, argv
    finally:
        rec.close()
