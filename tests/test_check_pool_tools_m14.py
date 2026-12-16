"""다른 풀 프리셋은 도구 줄 둘을 실패시키지 않는다(M14 PR2, 결정 718).

명세: docs/m14-workplan.md §4.5 · §7 의 CJ31 · CJ32 · CJ33 · CJ44. 서버 대역과 출력 읽기는
`test_cli_check_m14` 의 것을 쓴다. 운영 서버 · 설정은 건드리지 않는다.

**구현보다 먼저 썼다(test-first).**
"""

from __future__ import annotations

from typing import Any

import pytest

import test_cli_check_m14
from test_cli_check_m14 import (
    ABSENT,
    APP_ONLY_TOML,
    health,
    preset,
    row,
    run,
    server_toml,
    status,
)

#: 같은 서버 대역 픽스처를 쓴다 — 이름 `fake` 로 이 모듈에 건다
globals()["fake"] = test_cli_check_m14.fake

LINUX = {"placement": "pool", "pool": "linux", "pools": []}
CARGO_MISSING = {"missing_tools": ["cargo"], "missing_passthrough": []}


def service_fake(fake, env: dict[str, Any], presets: list[dict[str, Any]]) -> None:
    fake.route("GET", "/api/health", health(lanes=1, preset_env=env))
    fake.route("GET", "/api/status", status(presets))


def test_cj31_other_pool_service_tools_do_not_fail(fake, tmp_path, capsys):
    # CJ31
    service_fake(fake, {"lx": CARGO_MISSING}, [preset("app"), preset("lx", **LINUX)])
    cfg = str(server_toml(tmp_path, fake, APP_ONLY_TOML))
    code, out, _ = run(capsys, "--config", cfg)
    label, detail = row(out, "service preset tools")
    assert label == "ok" and "lx (missing cargo · pool linux)" in detail, out
    assert code == 0, out


def test_cj32_default_pool_service_tools_still_fail(fake, tmp_path, capsys):
    # CJ32
    service_fake(
        fake,
        {"lx": CARGO_MISSING, "b": CARGO_MISSING},
        [preset("app"), preset("b"), preset("lx", **LINUX)],
    )
    cfg = str(server_toml(tmp_path, fake, APP_ONLY_TOML))
    code, out, _ = run(capsys, "--config", cfg)
    label, detail = row(out, "service preset tools")
    assert label == "FAIL" and "b (missing cargo)" in detail, out
    assert "lx (missing cargo · pool linux)" in detail
    assert code == 1


LX_TOML = f"""\
[[presets]]
name = "app"
argv = ["true"]
pool = "default"

[[presets]]
name = "lx"
argv = ["true"]
pool = "linux"
requires = ["{ABSENT}"]
"""


def test_cj33_other_pool_local_tools_do_not_fail(fake, tmp_path, capsys):
    # CJ33
    fake.route("GET", "/api/status", status([preset("app"), preset("lx", **LINUX)]))
    cfg = str(server_toml(tmp_path, fake, LX_TOML))
    code, out, _ = run(capsys, "--config", cfg)
    label, detail = row(out, "local preset tools")
    assert label == "ok" and f"lx ({ABSENT} missing · pool linux)" in detail, out
    assert code == 0, out


@pytest.mark.parametrize("case", ["a", "b", "c", "e", "f"])
def test_cj44_service_tools_graded_as_before(fake, tmp_path, capsys, case):
    # CJ44
    if case == "a":
        name, entry = "lx2", preset("lx2", placement="pool", pool="linux", pools=["default"])
    elif case == "b":
        name, entry = "lx", preset("lx", **LINUX)
    elif case == "c":
        name, entry = "lx", {k: v for k, v in preset("lx", **LINUX).items() if k != "pools"}
    else:
        # (e) `placement` 없음 · (f) `pool` 없음 — 모르면 면제하지 않는다(P3 LOW 2)
        gone = "placement" if case == "e" else "pool"
        name, entry = "lx", {k: v for k, v in preset("lx", **LINUX).items() if k != gone}
    service_fake(fake, {name: CARGO_MISSING}, [preset("app"), entry])
    if case == "b":
        fake.route("GET", "/api/status", {"error": "boom"}, status=500)
    cfg = str(server_toml(tmp_path, fake, APP_ONLY_TOML))
    code, out, _ = run(capsys, "--config", cfg)
    label, detail = row(out, "service preset tools")
    assert label == "FAIL" and "· pool" not in detail, out
    assert code == 1


def test_cj44d_local_tools_with_default_in_pools_still_fail(fake, tmp_path, capsys):
    # CJ44
    toml = LX_TOML.replace('name = "lx"', 'name = "lx2"').replace(
        'pool = "linux"', 'pool = "linux"\npools = ["default"]'
    )
    fake.route("GET", "/api/status", status([preset("app")]))
    cfg = str(server_toml(tmp_path, fake, toml))
    code, out, _ = run(capsys, "--config", cfg)
    label, detail = row(out, "local preset tools")
    assert label == "FAIL" and "· pool" not in detail, out
    assert code == 1
