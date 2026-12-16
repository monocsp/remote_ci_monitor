"""`RCM_SKIP_RUST` — rcm-ci 가 Rust 와 상관없는 변경에서 Rust 시험을 건너뛰게 하는 손잡이.

Rust 시험 모듈은 맨 위의 `pytestmark = skipif(not rust_tool.AVAILABLE, reason=...)` 한 줄로
건너뛴다. 이 손잡이가 켜지면 `AVAILABLE` 이 거짓이고, `RCM_REQUIRE_RUST=1` 이 함께 있어도
수집 오류가 아니다(요구는 「cargo 없는 머신이 초록이 되지 않게」이지 「건너뛰라는 말을
무시하라」가 아니다). 손잡이가 없을 때의 동작(cargo 없음 + REQUIRE = 수집 오류)은
`tests/test_rust_build_m5u.py` 가 잠근다.

이 파일의 시험은 cargo 가 없어도 돈다 — 하위 프로세스에 가짜 PATH 를 준다.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import rust_tool

ROOT = Path(__file__).resolve().parent.parent

#: 요약의 줄 — 건너뛴 수와 까닭. 빨갛지 않다(cargo 가 없어 건너뛴 것과 다르다)
KNOB_LINE = re.compile(r"\d+ Rust tests? skipped by RCM_SKIP_RUST=1")
RED_CARGO_SECTION = re.compile(r"\x1b\[31m[^\n]*Rust tests skipped: cargo is not on PATH")


def test_the_knob_is_named_and_read_like_require_rust():
    assert rust_tool.SKIP_ENV == "RCM_SKIP_RUST"
    for value in ("", "0"):
        assert not rust_tool.skipped({rust_tool.SKIP_ENV: value})
    assert not rust_tool.skipped({})
    for value in ("1", "yes", "true"):
        assert rust_tool.skipped({rust_tool.SKIP_ENV: value})


def test_the_knob_beats_require_rust_where_cargo_is_gone(tmp_path):
    empty = str(tmp_path)
    both = {"PATH": empty, rust_tool.REQUIRE_ENV: "1", rust_tool.SKIP_ENV: "1"}
    assert rust_tool.find_cargo(both) is None  # 수집 오류(RustRequired)가 아니다
    # 손잡이가 없으면 그대로 수집 오류다 — fail-open 이 아니다
    with pytest.raises(rust_tool.RustRequired):
        rust_tool.find_cargo({"PATH": empty, rust_tool.REQUIRE_ENV: "1"})
    # `0` 은 켜진 것이 아니다
    with pytest.raises(rust_tool.RustRequired):
        rust_tool.find_cargo({**both, rust_tool.SKIP_ENV: "0"})


def test_the_knob_skips_even_where_cargo_exists(tmp_path):
    cargo = tmp_path / "cargo"
    cargo.write_text("#!/bin/sh\nexit 1\n")
    cargo.chmod(0o755)
    env = {"PATH": str(tmp_path), rust_tool.SKIP_ENV: "1"}
    assert rust_tool.find_cargo(env) is None
    assert rust_tool.find_cargo({"PATH": str(tmp_path)}) == str(cargo)


def _import_rust_tool(tmp_path, **env: str) -> subprocess.CompletedProcess:
    """`rust_tool` 을 들여오는 순간의 동작을 하위 프로세스에서 본다."""
    code = (
        "import sys; sys.path.insert(0, 'tests'); import rust_tool as r; "
        "print(r.AVAILABLE); print(r.SKIP_REASON)"
    )
    clean = {k: v for k, v in os.environ.items() if not k.startswith("RCM_")}
    empty = tmp_path / "no-cargo-bin"
    empty.mkdir(exist_ok=True)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env={**clean, "PATH": str(empty), **env},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_importing_rust_tool_with_both_envs_is_a_skip_with_its_own_reason(tmp_path):
    done = _import_rust_tool(tmp_path, RCM_REQUIRE_RUST="1", RCM_SKIP_RUST="1")
    assert done.returncode == 0, done.stderr
    available, reason = done.stdout.splitlines()
    assert available == "False"
    assert "RCM_SKIP_RUST" in reason and not reason.startswith("cargo is not on PATH")


def test_importing_rust_tool_with_only_require_rust_still_fails(tmp_path):
    done = _import_rust_tool(tmp_path, RCM_REQUIRE_RUST="1")
    assert done.returncode != 0
    assert "RustRequired" in done.stderr


def _pytest_with_the_knob(tmp_path, *, workers: str, require: str | None) -> str:
    """cargo 가 PATH 에 있는데(가짜, 부르면 실패) 손잡이를 켠 채 Rust 시험 모듈 하나를 돌린다."""
    bin_dir = tmp_path / "fake-cargo-bin"
    bin_dir.mkdir(exist_ok=True)
    fake = bin_dir / "cargo"
    fake.write_text("#!/bin/sh\necho fake cargo was called >&2\nexit 1\n")
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("RCM_")}
    env.update(PATH=str(bin_dir), RCM_SKIP_RUST="1")
    if require is not None:
        env["RCM_REQUIRE_RUST"] = require
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
            "--color=yes",
            "-rs",
            "-n",
            workers,
            "tests/test_rust_deps_m5u.py",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-500:]
    return done.stdout


@pytest.mark.parametrize("workers", ["0", "2"])
@pytest.mark.parametrize("require", [None, "1"])
def test_a_run_with_the_knob_skips_the_rust_modules_and_says_so(tmp_path, workers, require):
    out = _pytest_with_the_knob(tmp_path, workers=workers, require=require)
    assert re.search(r"\d+ skipped", out) and "passed" not in out, out[-2000:]
    assert "fake cargo was called" not in out
    assert KNOB_LINE.search(out), out[-2000:]
    # cargo 가 없어 건너뛴 시험의 빨간 구역이 아니다
    assert not RED_CARGO_SECTION.search(out), out[-2000:]
