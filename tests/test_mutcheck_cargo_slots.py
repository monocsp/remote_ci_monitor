"""`scripts/mutcheck.py` 의 cargo 대상 폴더 — 사본마다가 아니라 동시에 도는 자리마다 하나(CS).

변이마다 빈 대상 폴더를 주면 Rust 변이마다 의존 크레이트를 처음부터 컴파일했다(rcm-ci #4507 의
mutcheck 36분). 이제 `-j N` 의 자리 N 개가 폴더를 하나씩 갖고, 그 자리의 다음 변이가 그 폴더를
다시 쓴다. 지키는 것:

- CS1: 두 변이가 한 폴더를 동시에 쓰지 않고, 자리 수보다 많은 폴더를 만들지 않는다. 폴더는 사본
  밖이다.
- CS2: 실행이 끝나면(실패 · 예외 · Ctrl-C 포함) 자리 폴더가 남지 않는다. Ctrl-C 뒤에는 줄 선
  변이를 더 돌리지 않는다.
- CS3: 터진 변이의 자리는 다시 쓰지 않는다. 시한을 넘긴 cargo 의 rustc 가 아직 그 폴더에 쓰고
  있을 수 있다.
- CS4: 앞 변이가 남긴 빌드를 다음 사본이 시험하지 않는다. cargo 는 mtime 으로 낡음을 본다.
  사본은 원본의 mtime 을 가져오므로 그대로 두면 앞 변이가 바꾼 소스로 지은 바이너리를 「새것」으로
  읽는다(진짜 cargo 로 본다).
- CS5: `runner="cargo"` 인 `.rs` 변이의 컴파일 확인은 시험 빌드(`cargo test --no-run`)뿐이다.
  그 `cargo test` 는 릴리스 바이너리를 쓰지 않는데, 릴리스 빌드(LTO)가 변이 하나 20초 가운데
  12초쯤이었다. pytest 러너의 `.rs` 변이는 그 시험이 릴리스 바이너리를 쓰므로 지금처럼 릴리스
  빌드도 본다.
- CS6: 컴파일되지 않는 변이는 어느 러너에서도 「잡힘」 이 아니라 문제(실패)다.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import threading
from pathlib import Path

import pytest

import rust_tool

ROOT = Path(__file__).resolve().parents[1]


def _load():
    path = ROOT / "scripts" / "mutcheck.py"
    spec = importlib.util.spec_from_file_location("mutcheck_cargo_slots", path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mc = _load()


def _project(base: Path) -> Path:
    root = base / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "mod.py").write_text("VALUE = 1\n")
    return root


def _mutant(name: str) -> object:
    return mc.Mutant(name=name, path="src/mod.py", old="VALUE = 1", new="VALUE = 2", tests=("t",))


class _Seen:
    """가짜 `_pytest` 가 본 것 — (변이 이름, 대상 폴더, 사본) 과 동시에 쓴 폴더."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.calls: list[tuple[str, Path, Path]] = []
        self.in_use: dict[Path, int] = {}
        self.overlaps: list[Path] = []


def _fake_pytest(seen: _Seen, barrier: threading.Barrier | None = None, boom: str = ""):
    """사본의 `src/mod.py` 가 원본이면 0(대조군 초록), 변이면 1. 대조군에서 `barrier` 를 기다려
    자리가 모두 동시에 돌게 한다. 이름이 `boom` 인 변이는 cargo 가 시한을 넘긴 것처럼 터진다."""

    def fake(cmd, cwd, env=None):
        assert env is not None
        copy = Path(cwd)
        name = copy.name.removeprefix("mutcheck-").rsplit("-", 1)[0]
        target = Path(env["CARGO_TARGET_DIR"])
        original = (copy / "src" / "mod.py").read_text() == "VALUE = 1\n"
        with seen.lock:
            seen.calls.append((name, target, copy))
            if seen.in_use.get(target):
                seen.overlaps.append(target)
            seen.in_use[target] = seen.in_use.get(target, 0) + 1
        try:
            if name == boom:
                raise RuntimeError("cargo timed out")
            if original and barrier is not None:
                barrier.wait(timeout=60)
        finally:
            with seen.lock:
                seen.in_use[target] -= 1
        return (0 if original else 1), 0.1, ""

    return fake


@pytest.fixture
def tmp_root(tmp_path, monkeypatch):
    """mutcheck 가 만드는 임시 폴더가 모두 이 아래에 생긴다 — 끝난 뒤 비었는지 본다."""
    monkeypatch.setattr(mc, "ROOT", _project(tmp_path))
    folder = tmp_path / "tmp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


def test_cs1_slots_are_reused_never_shared_at_once_and_live_outside_the_copy(tmp_root, monkeypatch):
    seen = _Seen()
    monkeypatch.setattr(mc, "_pytest", _fake_pytest(seen, threading.Barrier(2)))
    mutants = [_mutant(f"m{i}") for i in range(6)]
    outcomes = mc.run_all(mutants, 2, False, lambda m, ok, info: None)
    assert outcomes == [True] * 6
    assert seen.overlaps == []
    targets = {target for _, target, _ in seen.calls}
    # 자리 둘이 폴더 둘 — 변이마다 새 폴더면 여섯이다
    assert len(targets) == 2, sorted(map(str, targets))
    # 한 변이는 대조군과 변이에서 같은 폴더를 쓴다
    for name in {n for n, _, _ in seen.calls}:
        assert len({t for n, t, _ in seen.calls if n == name}) == 1, name
    for _, target, copy in seen.calls:
        assert not target.is_relative_to(copy), (target, copy)


def test_cs2_no_slot_folder_is_left_after_a_run_a_failure_or_a_crash(tmp_root, monkeypatch, capsys):
    seen = _Seen()
    monkeypatch.setattr(mc, "_pytest", _fake_pytest(seen, boom="m1"))
    mutants = (_mutant("m0"), _mutant("m1"), _mutant("m2"))
    monkeypatch.setattr(mc, "MUTANTS", mutants)
    assert mc.main(["-j", "2"]) == 1  # m1 이 터졌다 — 실패로 센다
    assert "[FAIL] m1: mutcheck crashed" in capsys.readouterr().out
    assert seen.calls
    assert not any(target.exists() for _, target, _ in seen.calls)
    assert list(tmp_root.iterdir()) == []


def test_cs2_ctrl_c_removes_the_slots_and_runs_no_queued_mutant(tmp_root, monkeypatch):
    seen = _Seen()
    monkeypatch.setattr(mc, "_pytest", _fake_pytest(seen))
    mutants = [_mutant(f"m{i}") for i in range(40)]

    def report(m, ok, info):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        mc.run_all(mutants, 1, False, report)
    started = {name for name, _, _ in seen.calls}
    # 첫 보고에서 멈췄다 — 그때 돌던 것 하나쯤만 끝나고 줄 선 서른몇은 돌지 않는다
    assert len(started) < len(mutants) // 2, sorted(started)
    assert not any(target.exists() for _, target, _ in seen.calls)
    assert list(tmp_root.iterdir()) == []


def test_cs3_a_slot_whose_mutant_crashed_is_not_reused(tmp_root, monkeypatch):
    seen = _Seen()
    monkeypatch.setattr(mc, "_pytest", _fake_pytest(seen, boom="m1"))
    mutants = [_mutant("m0"), _mutant("m1"), _mutant("m2")]
    outcomes = mc.run_all(mutants, 1, False, lambda m, ok, info: None)
    assert outcomes == [True, False, True]
    target = {name: t for name, t, _ in seen.calls}
    assert target["m0"] == target["m1"]  # 자리 하나 — 터지기 전에는 다시 썼다
    assert target["m2"] != target["m1"]
    assert list(tmp_root.iterdir()) == []


#: CS4 의 작은 작업 공간 — 의존 없는 lib 하나와 그 값을 보는 시험
_CRATE = {
    "rust/Cargo.toml": '[workspace]\nmembers = ["k"]\nresolver = "3"\n',
    "rust/Cargo.lock": (
        "# This file is automatically @generated by Cargo.\n"
        "# It is not intended for manual editing.\n"
        'version = 4\n\n[[package]]\nname = "k"\nversion = "0.1.0"\n'
    ),
    "rust/k/Cargo.toml": (
        '[package]\nname = "k"\nversion = "0.1.0"\nedition = "2024"\npublish = false\n\n'
        '[lib]\npath = "src/lib.rs"\ndoctest = false\n'
    ),
    "rust/k/src/lib.rs": (
        "pub const VALUE: u32 = 1;\n\n#[cfg(test)]\nmod tests {\n    #[test]\n"
        "    fn cs4_value_is_one() {\n        assert_eq!(super::VALUE, 1);\n    }\n}\n"
    ),
}


@pytest.mark.slow
@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
def test_cs4_the_next_copy_in_a_slot_is_rebuilt_from_its_own_source(tmp_path, monkeypatch):
    """같은 변이를 한 자리에서 두 번 돌린다. 첫 판은 변이(`VALUE = 2`)로 지은 시험 바이너리를 그
    자리에 남긴다. 둘째 판의 사본은 원본 mtime 을 가져오므로 그 빌드보다 오래돼 보인다. cargo 가
    그것을 「새것」으로 읽으면 둘째 판의 대조군이 앞 변이의 바이너리를 돌려 빨갛다."""
    project = tmp_path / "proj"
    for name, text in _CRATE.items():
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(text)
    # 레포와 같은 툴체인 핀 — 없는 툴체인을 rustup 이 내려받지 않게
    pin = (rust_tool.RUST_DIR / "rust-toolchain.toml").read_text()
    (project / "rust" / "rust-toolchain.toml").write_text(pin)
    monkeypatch.setattr(mc, "ROOT", project)
    m = mc.Mutant(
        name="cs4",
        path="rust/k/src/lib.rs",
        old="pub const VALUE: u32 = 1;",
        new="pub const VALUE: u32 = 2;",
        tests=("tests::cs4_",),
        runner="cargo",
    )
    seen: list[str] = []
    outcomes = mc.run_all([m, m], 1, False, lambda m, ok, info: seen.append(info))
    assert outcomes == [True, True], seen


def _rust_project(base: Path) -> Path:
    """`.rs` 변이 하나를 넣을 만큼의 가짜 작업 공간 — cargo 는 아래 가짜가 대신 답한다."""
    root = base / "proj"
    (root / "rust" / "k" / "src").mkdir(parents=True)
    (root / "rust" / "k" / "src" / "lib.rs").write_text("pub const VALUE: u32 = 1;\n")
    return root


def _fake_cargo(monkeypatch, *, fail: tuple[str, ...] = ()) -> tuple[list[tuple[str, ...]], list]:
    """cargo 를 가짜로 바꾼다. 돌려주는 것은 (컴파일 확인 · `--list` 가 부른 cargo 인자들,
    `_pytest` 가 돈 명령들). `fail` 의 첫 인자(`test` · `build`)로 시작하는 컴파일 확인은 컴파일
    오류로 끝난다. `_pytest` 는 대조군이 초록, 변이가 빨강이다 — 컴파일 확인을 지나치면 변이가
    「잡혔다」로 보인다."""
    calls: list[tuple[str, ...]] = []
    runs: list = []

    def fake_run(cmd, **kwargs):
        assert cmd[0] == "/fake/bin/cargo", cmd
        args = tuple(cmd[1:])
        calls.append(args)
        if "--list" in args:
            return mc.subprocess.CompletedProcess(cmd, 0, "tests::cs_value: test\n", "")
        if args[0] in fail:
            return mc.subprocess.CompletedProcess(cmd, 101, "", "error[E0308]: mismatched types\n")
        return mc.subprocess.CompletedProcess(cmd, 0, "", "")

    def fake_pytest(cmd, cwd, env=None):
        runs.append(cmd)
        return (0 if len(runs) == 1 else 101), 0.1, ""

    monkeypatch.setattr(mc.shutil, "which", lambda name, path=None: f"/fake/bin/{name}")
    monkeypatch.setattr(mc.subprocess, "run", fake_run)
    monkeypatch.setattr(mc, "_pytest", fake_pytest)
    return calls, runs


def _rs_mutant(runner: str) -> object:
    return mc.Mutant(
        name="cs-rs",
        path="rust/k/src/lib.rs",
        old="pub const VALUE: u32 = 1;",
        new="pub const VALUE: u32 = 2;",
        tests=("tests::cs_",),
        runner=runner,
    )


@pytest.mark.parametrize(
    ("runner", "builds"),
    [
        # cargo 러너의 `cargo test` 는 시험 빌드만 쓴다 — 릴리스 빌드(LTO)는 변이마다 12초쯤 버린다
        ("cargo", [("test", "--locked", "--no-run")]),
        # pytest 러너의 시험은 릴리스 바이너리를 쓴다 — 그것이 컴파일되는지 본다
        ("pytest", [("test", "--locked", "--no-run"), ("build", "--release", "--locked")]),
    ],
)
def test_cs5_a_cargo_mutant_checks_its_compile_with_the_test_build_only(
    tmp_path, monkeypatch, runner, builds
):
    monkeypatch.setattr(mc, "ROOT", _rust_project(tmp_path))
    calls, runs = _fake_cargo(monkeypatch)
    copy = tmp_path / "copy"
    copy.mkdir()
    ok, info = mc._run_in_copy(_rs_mutant(runner), copy, {"PATH": "/fake/bin"})
    assert ok is True, info
    # 낱말 차례는 cargo 에 상관없다 — 무엇을 짓는지만 본다
    assert [set(args) for args in calls if "--list" not in args] == [set(b) for b in builds]
    assert len(runs) == 2  # 대조군과 변이


@pytest.mark.parametrize(
    ("runner", "fail"),
    [("cargo", "test"), ("pytest", "test"), ("pytest", "build")],
)
def test_cs6_a_mutant_that_does_not_compile_is_a_problem_not_a_catch(
    tmp_path, monkeypatch, runner, fail
):
    monkeypatch.setattr(mc, "ROOT", _rust_project(tmp_path))
    _, runs = _fake_cargo(monkeypatch, fail=(fail,))
    copy = tmp_path / "copy"
    copy.mkdir()
    ok, info = mc._run_in_copy(_rs_mutant(runner), copy, {"PATH": "/fake/bin"})
    assert ok is False, info
    assert info.startswith(f"the mutant does not compile (cargo {fail})"), info
    assert "error[E0308]" in info
    assert len(runs) == 1  # 대조군만 — 컴파일되지 않는 변이로는 시험을 돌리지 않는다
