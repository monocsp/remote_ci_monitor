"""`scripts/mutcheck.py` 의 변이 목록을 pytest 에서 미리 본다(dev-lite 카드 MZ1 · MZ2).

2026-11-29: M5t-c PR4(#299)가 `follow.py` 의 `NO_FOLLOW_COMMANDS` 와 `setup.py` 의 `return EXIT_OK`
를 바꾸자 옛 변이 셋의 닻(`old`)이 사라졌다. pytest 는 초록이었고 rcm-ci 의 mutcheck 단계(#4441,
잡 시작 뒤 십수 분)에서야 드러났다. 여기서는 변이를 돌리지 않고 mutcheck 가 사본에 변이를 넣기
전에 하는 검사만 그대로 한다: 사본에 복사되는 폴더 안의 대상 파일에서 `old` 가 정확히 한 번
나오는가. Python · node · cargo 변이 모두 같은 규칙이다(`_run_in_copy` 는 러너를 고르기 전에 센다).
"""

from __future__ import annotations

import ast
import collections
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUTCHECK = ROOT / "scripts" / "mutcheck.py"


def _load():
    spec = importlib.util.spec_from_file_location("mutcheck_anchors_under_test", MUTCHECK)
    assert spec is not None and spec.loader is not None, MUTCHECK
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mc = _load()


def copied_names() -> tuple[str, ...]:
    """`_run_in_copy` 가 사본에 넣는 이름들 — 그 함수의 첫 `for name in (...)` 를 읽는다. 목록을
    여기 다시 적으면 mutcheck 가 폴더를 더할 때 이 검사만 옛 규칙으로 남는다."""
    tree = ast.parse(MUTCHECK.read_text(encoding="utf-8"))
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef) and fn.name == "_run_in_copy":
            for node in ast.walk(fn):
                if (
                    isinstance(node, ast.For)
                    and isinstance(node.target, ast.Name)
                    and node.target.id == "name"
                    and isinstance(node.iter, ast.Tuple)
                ):
                    return tuple(ast.literal_eval(node.iter))
    raise AssertionError("scripts/mutcheck.py: _run_in_copy has no `for name in (...)` copy list")


def anchor_problems(mutants, root: Path, copied: tuple[str, ...]) -> list[str]:
    """닻 검사에 걸릴 변이마다 한 줄. 규칙은 `_run_in_copy` 와 같다: 대상은 사본에 들어가는
    파일이고(`__pycache__` · `rust/target` 은 사본에서 빠진다), utf-8 로 읽은 글에서 `old` 가
    정확히 한 번 나온다."""
    problems: list[str] = []
    texts: dict[str, str | None] = {}
    for m in mutants:
        parts = Path(m.path).parts
        if not parts or parts[0] not in copied:
            problems.append(f"{m.name}: {m.path} is outside the copy ({', '.join(copied)})")
            continue
        if "__pycache__" in parts or parts[:2] == ("rust", "target"):
            problems.append(f"{m.name}: {m.path} is left out of the copy")
            continue
        if m.path not in texts:
            target = root / m.path
            texts[m.path] = target.read_text(encoding="utf-8") if target.is_file() else None
        text = texts[m.path]
        if text is None:
            problems.append(f"{m.name}: {m.path} does not exist")
            continue
        found = text.count(m.old)
        if found != 1:  # mutcheck: mz1-anchor-count
            problems.append(f"{m.name}: `old` found {found} times in {m.path}, not once")
    return problems


def test_mz1_the_anchor_rule_is_the_one_mutcheck_applies():
    # MZ1: 이 파일의 규칙이 mutcheck 의 규칙과 갈라지면 거짓 초록 · 거짓 빨강이 된다
    source = MUTCHECK.read_text(encoding="utf-8")
    assert 'text = target.read_text(encoding="utf-8")' in source
    assert "if text.count(m.old) != 1:" in source
    assert "target = tmp / m.path" in source
    names = copied_names()
    assert {"src", "tests", "tools", "scripts", "rust"} <= set(names), names
    assert {m.runner for m in mc.MUTANTS} <= {"pytest", "node", "cargo"}


def test_mz1_every_mutant_finds_its_anchor_exactly_once():
    # MZ1: 모든 변이(pytest · node · cargo)의 `old` 가 대상 파일에 정확히 한 번
    assert anchor_problems(mc.MUTANTS, ROOT, copied_names()) == []


def test_mz1_the_check_names_the_mutant_and_the_count(tmp_path):
    # MZ1: 0 번 · 2 번 · 사본 밖 · 없는 파일을 변이 이름과 함께 말한다(검사의 검사)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\ny = 1\nz = 2\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "d.md").write_text("x = 1\n", encoding="utf-8")
    fake = (
        mc.Mutant(name="once", path="src/a.py", old="z = 2", new="z = 3", tests=()),
        mc.Mutant(name="twice", path="src/a.py", old=" = 1", new=" = 0", tests=()),
        mc.Mutant(name="gone", path="src/a.py", old="w = 9", new="w = 8", tests=()),
        mc.Mutant(name="outside", path="docs/d.md", old="x = 1", new="x = 2", tests=()),
        mc.Mutant(name="missing", path="src/b.py", old="x", new="y", tests=()),
        mc.Mutant(name="cargo", path="rust/target/x.rs", old="x", new="y", tests=()),
    )
    got = anchor_problems(fake, tmp_path, ("src", "rust"))
    assert got == [
        "twice: `old` found 2 times in src/a.py, not once",
        "gone: `old` found 0 times in src/a.py, not once",
        "outside: docs/d.md is outside the copy (src, rust)",
        "missing: src/b.py does not exist",
        "cargo: rust/target/x.rs is left out of the copy",
    ]


def test_mz2_mutant_names_are_unique():
    # MZ2: `--only <name>` 은 이름으로 고른다 — 겹치면 두 변이가 한 이름으로 돈다
    counts = collections.Counter(m.name for m in mc.MUTANTS)
    assert {name: n for name, n in counts.items() if n > 1} == {}
