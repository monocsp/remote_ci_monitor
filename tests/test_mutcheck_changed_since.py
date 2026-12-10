"""`scripts/mutcheck.py --changed-since` — rcm/ci 는 PR 이 바꾼 파일에 걸린 변이만 고른다."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load():
    path = ROOT / "scripts" / "mutcheck.py"
    spec = importlib.util.spec_from_file_location("mutcheck_changed_under_test", path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mc = _load()
M = mc.Mutant

PY = M("py", "src/pkg/a.py", "x", "y", ("tests/test_a.py::test_one", "tests/test_b.py"))
NODE = M("js", "src/pkg/web/app.js", "x", "y", ("tests/web/app.test.js",), runner="node")
RS = M("rs", "rust/rcmw/src/supervise.rs", "x", "y", ("worker::tests::xr_",), runner="cargo")
ALL = (PY, NODE, RS)


def names(picked) -> list[str]:
    return [m.name for m in picked]


@pytest.mark.parametrize(
    ("changed", "want"),
    [
        ({"src/pkg/a.py"}, ["py"]),  # 변이가 고치는 파일
        ({"tests/test_a.py"}, ["py"]),  # `::` 앞의 시험 파일
        ({"tests/test_b.py"}, ["py"]),  # `::` 없는 시험 파일
        ({"tests/web/app.test.js"}, ["js"]),  # node 시험 경로
        ({"src/pkg/web/app.js"}, ["js"]),
        ({"rust/rcmw/src/supervise.rs"}, ["rs"]),  # cargo 변이의 path
        ({"rust/rcmw/src/worker.rs"}, ["rs"]),  # cargo 필터의 첫 모듈
        ({"rust/rcmw/src/worker/mod.rs"}, ["rs"]),
        ({"README.md", "src/pkg/other.py", "tests/test_c.py"}, []),
        (set(), []),
        ({"src/pkg/a.py", "rust/rcmw/src/worker.rs"}, ["py", "rs"]),
    ],
)
def test_a_mutant_is_picked_when_its_file_or_its_tests_changed(changed, want):
    picked, reason = mc.select_changed(ALL, changed, None)
    assert names(picked) == want
    assert f"{len(changed)} changed files" in reason


def test_a_changed_mutcheck_adds_only_its_new_and_changed_entries():
    base = (ROOT / "scripts" / "mutcheck.py").read_text("utf-8")
    first = mc.MUTANTS[0]
    edited = M(first.name, first.path, first.old, first.new + "#", first.tests, first.runner)
    mutants = (edited, *mc.MUTANTS[1:5], M("brand-new", "nowhere.py", "a", "b", ("t.py",)))
    picked, reason = mc.select_changed(mutants, {mc.SELF}, base)
    assert names(picked) == [first.name, "brand-new"]
    assert "2 entries new or changed" in reason


def test_an_unreadable_base_copy_runs_everything():
    picked, reason = mc.select_changed(ALL, {mc.SELF}, "this is not python (")
    assert names(picked) == ["py", "js", "rs"]
    assert "all" in reason
    picked, _ = mc.select_changed(ALL, {mc.SELF}, None)
    assert names(picked) == ["py", "js", "rs"]


def _repo(tmp_path: Path) -> Path:
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    (tmp_path / "a.txt").write_text("1")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("branch", "base")
    (tmp_path / "b.txt").write_text("2")
    git("add", "-A")
    git("commit", "-q", "-m", "change")
    return tmp_path


def test_git_changed_since_reads_the_three_dot_diff(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "ROOT", _repo(tmp_path))
    assert mc.git_changed_since("base") == ({"b.txt"}, None)


def test_a_diff_that_cannot_be_computed_is_none(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "ROOT", _repo(tmp_path))
    assert mc.git_changed_since("no-such-ref") is None


def test_main_runs_everything_when_the_diff_fails(monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(mc, "git_changed_since", lambda ref: None)
    monkeypatch.setattr(mc, "run_all", lambda ms, *a: ran.extend(ms) or [True] * len(ms))
    assert mc.main(["--changed-since", "x"]) == 0
    assert len(ran) == len(mc.MUTANTS)
    assert "running all mutants" in capsys.readouterr().out


def test_main_with_nothing_selected_exits_zero_and_says_so(monkeypatch, capsys):
    monkeypatch.setattr(mc, "git_changed_since", lambda ref: ({"README.md"}, None))
    monkeypatch.setattr(mc, "run_all", lambda *a: pytest.fail("ran mutants"))
    assert mc.main(["--changed-since", "x"]) == 0
    out = capsys.readouterr().out
    assert f"0 of {len(mc.MUTANTS)} mutants selected" in out
    assert "nothing to run" in out


def test_main_runs_only_the_selected(monkeypatch, capsys):
    target = mc.MUTANTS[0]
    ran = []
    monkeypatch.setattr(mc, "git_changed_since", lambda ref: ({target.path}, None))
    monkeypatch.setattr(mc, "run_all", lambda ms, *a: ran.extend(ms) or [True] * len(ms))
    assert mc.main(["--changed-since", "x"]) == 0
    assert target in ran
    assert all(target.path in mc.mutant_files(m) for m in ran)
    assert "mutants selected since x" in capsys.readouterr().out
