"""`tests/doc_readers.txt` 와 `tests/conftest.py` 의 가드 — CQ13 ~ CQ15.

문서만 바뀐 PR 에서 `rcm/ci` 는 `tests/test_docs_*.py` 와 목록의 파일만 돌린다. 목록에 없는 시험이
레포의 문서를 읽으면 그 시험을 깨는 문서 변경이 초록으로 지나가므로, 전체 실행이 그런 시험을
실패로 만든다. 아래 시험들은 그 가드를 작은 가짜 레포에서 안쪽 pytest 로 돌려 본다.
"""

from __future__ import annotations

import ast
import functools
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "tests" / "doc_readers.txt"

#: 시험 파일 하나하나가 문서를 다른 길로 읽는다. 모두 목록에 없으므로 모두 빨개야 한다
READS = {
    "test_in_the_test.py": """
        def test_it():
            assert (ROOT / "README.md").read_text()
    """,
    "test_at_import.py": """
        TEXT = (ROOT / "README.md").read_text()

        def test_it():
            assert TEXT
    """,
    "test_in_a_fixture.py": """
        import pytest

        @pytest.fixture
        def text():
            return (ROOT / "docs" / "guide.txt").read_text()

        def test_it(text):
            assert text
    """,
    "test_in_the_teardown.py": """
        import pytest

        @pytest.fixture
        def late():
            yield
            (ROOT / "LICENSE").read_text()

        def test_it(late):
            pass
    """,
    "test_swallows_errors.py": """
        def test_it():
            try:
                (ROOT / "docs" / "gone.md").read_text()
            except Exception:
                pass
    """,
    "test_os_open.py": """
        import os

        def test_it():
            os.close(os.open(str(ROOT / ".claude" / "skills" / "a" / "SKILL.md"), os.O_RDONLY))
    """,
    "test_relative.py": """
        def test_it(monkeypatch):
            monkeypatch.chdir(ROOT / "tests")
            assert open("../README.md").read()
    """,
    "test_lists_the_folder.py": """
        def test_it():
            assert not list((ROOT / "docs").rglob("*-findings.md"))
    """,
    "test_reads_a_docs_test.py": """
        def test_it():
            assert (ROOT / "tests" / "test_docs_guide.py").read_text()
    """,
    "test_skips_after_reading.py": """
        import pytest

        @pytest.fixture
        def text():
            if "never" not in (ROOT / "README.md").read_text():
                pytest.skip("no such line")

        def test_it(text):
            pass
    """,
    "test_command_argument.py": """
        import subprocess

        def test_it():
            subprocess.run(["cat", "README.md"], cwd=ROOT, check=True, capture_output=True)
    """,
    "test_command_shell.py": """
        import subprocess

        def test_it():
            line = f"grep -c . '{ROOT}/docs/guide.txt'"
            subprocess.run(line, shell=True, check=True, capture_output=True)
    """,
    "test_command_os_system.py": """
        import os

        def test_it():
            assert os.system(f"grep -c . '{ROOT}/docs/guide.txt'") == 0
    """,
    "test_command_posix_spawn.py": """
        import os

        def test_it():
            argv = ["cat", str(ROOT / "README.md")]
            _, status = os.waitpid(os.posix_spawn("/bin/cat", argv, dict(os.environ)), 0)
            assert status == 0
    """,
    "test_command_tar.py": """
        import subprocess

        def test_it(tmp_path):
            tar = ["tar", "-cf", str(tmp_path / "o.tar"), "-C", str(ROOT), "."]
            subprocess.run(tar, cwd=tmp_path, check=True)
    """,
    "test_command_whole_tree.py": """
        import subprocess

        def test_it(tmp_path):
            subprocess.run(["cp", "-R", str(ROOT), str(tmp_path / "x")], check=True)
    """,
}

if not hasattr(os, "posix_spawn"):  # Windows
    del READS["test_command_posix_spawn.py"]

#: 문서를 읽지 않거나 읽어도 되는 시험. 모두 목록에 없거나(앞의 둘 밖) 예외라서 초록이어야 한다
QUIET = {
    "test_docs_guide.py": """
        def test_it():
            assert (ROOT / "README.md").read_text()
    """,
    "test_listed.py": """
        def test_it():
            assert (ROOT / "README.md").read_text()

        def test_it_need_not_read_in_every_test():
            pass
    """,
    "test_copy_in_a_temp_folder.py": """
        import subprocess

        def test_it(tmp_path, monkeypatch):
            (tmp_path / "docs").mkdir()
            for name in ("README.md", "LICENSE", "docs/guide.txt"):
                (tmp_path / name).write_text("copy")
                assert (tmp_path / name).read_text() == "copy"
            assert list((tmp_path / "docs").iterdir())
            subprocess.run(["cat", "README.md"], cwd=tmp_path, check=True, capture_output=True)
            subprocess.run(["cp", "-R", str(tmp_path / "docs"), str(tmp_path / "d2")], check=True)
            # cwd 는 레포지만 묶는 것은 임시 폴더다
            tar = ["tar", "-cf", str(tmp_path.parent / "o.tar"), "-C", str(tmp_path), "."]
            subprocess.run(tar, cwd=ROOT, check=True)
            monkeypatch.chdir(tmp_path)
            assert open("README.md").read() == "copy"
    """,
    "test_code_of_the_repository.py": """
        import subprocess
        import sys

        def test_it():
            assert (ROOT / "src" / "skills" / "SKILL.md").read_text()
            assert (ROOT / "pytest.ini").read_text()
            assert (ROOT / "tests" / "test_listed.py").read_text()
            assert (ROOT / ".claude" / "settings.json").read_text()
            assert (ROOT / "tests" / "notes.md").read_text()
            assert list(ROOT.iterdir())
            subprocess.run([sys.executable, "-c", "pass", "docs"], cwd=ROOT / "src", check=True)
            subprocess.run(["cat", "pytest.ini"], cwd=ROOT, check=True, capture_output=True)
    """,
}


@functools.cache
def _conftest():
    """`tests/conftest.py` 를 다른 이름으로 한 번 들여온다 — 순수 함수만 부른다. 들여올 때마다 감사
    훅이 프로세스에 남으므로 나눠 쓴다."""
    spec = importlib.util.spec_from_file_location(
        "rcm_conftest_doc_readers", ROOT / "tests" / "conftest.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@functools.cache
def _ci_plan():
    spec = importlib.util.spec_from_file_location("rcm_ci_plan", ROOT / "tools" / "ci_plan.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _project(tmp_path: Path, files: dict[str, str], listed: str | None) -> Path:
    """레포를 닮은 폴더 — 진짜 `conftest.py`, 문서 몇 개, 시험 파일들. `listed` 가 None 이면 목록
    파일을 두지 않는다."""
    repo = tmp_path / "repo"
    for name in ("tests", "docs", "src/skills", ".claude/skills/a"):
        (repo / name).mkdir(parents=True)
    for name in (
        "README.md",
        "LICENSE",
        "docs/guide.txt",
        "src/skills/SKILL.md",
        ".claude/skills/a/SKILL.md",
        ".claude/settings.json",
        "tests/notes.md",
    ):
        (repo / name).write_text("text\n")
    (repo / "pytest.ini").write_text("[pytest]\naddopts = -p no:cacheprovider\n")
    shutil.copy(ROOT / "tests" / "conftest.py", repo / "tests" / "conftest.py")
    if listed is not None:
        (repo / "tests" / "doc_readers.txt").write_text(listed, encoding="utf-8")
    head = "from pathlib import Path\n\nROOT = Path(__file__).resolve().parents[1]\n"
    for name, body in files.items():
        (repo / "tests" / name).write_text(head + textwrap.dedent(body), encoding="utf-8")
    return repo


def _pytest(repo: Path, *args: str) -> tuple[int, str]:
    env = dict(os.environ, RCM_TEST_SLOW_SECONDS="60", PYTHONIOENCODING="utf-8")
    for name in ("PYTEST_ADDOPTS", "PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT"):
        env.pop(name, None)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rfEs", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    return proc.returncode, proc.stdout + proc.stderr


def _red(out: str) -> set[str]:
    """요약에 FAILED · ERROR 로 적힌 시험 파일들."""
    return set(re.findall(r"^(?:FAILED|ERROR) tests/(\w+\.py)", out, re.M))


def _red_nodes(out: str) -> set[str]:
    return set(re.findall(r"^(?:FAILED|ERROR) (\S+)", out, re.M))


# ── CQ13 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("args", [(), ("-n", "2")], ids=["serial", "xdist"])
def test_cq13_an_unlisted_test_that_reads_a_document_fails_and_names_the_list(tmp_path, args):
    if args:
        pytest.importorskip("xdist")
    code, out = _pytest(_project(tmp_path, READS, "# 비어 있다\n"), *args)
    assert code == 1, out
    assert _red(out) == set(READS), out
    for name in READS:
        assert f"add the line `tests/{name}` to tests/doc_readers.txt" in out, (name, out)
    # 무엇을 어디서 읽었는지도 말한다 — 고치는 사람이 그 줄부터 본다
    assert re.search(r"read README\.md at tests/test_in_the_test\.py:\d+", out), out


def test_cq13_a_missing_list_is_an_empty_list_not_a_free_pass(tmp_path):
    files = {k: READS[k] for k in ("test_in_the_test.py", "test_at_import.py")}
    code, out = _pytest(_project(tmp_path, files, None))
    assert code == 1 and _red(out) == set(files), out


def test_cq13_a_test_that_fails_on_its_own_still_names_the_list(tmp_path):
    """시험이 스스로 실패해도 목록 이야기가 사라지지 않는다 — 그 실패만 고치고 지나가지 않게."""
    body = """
        def test_it():
            assert (ROOT / "README.md").read_text() == "something else"
    """
    code, out = _pytest(_project(tmp_path, {"test_red.py": body}, ""))
    assert code == 1 and "something else" in out, out
    assert "add the line `tests/test_red.py` to tests/doc_readers.txt" in out, out


#: 느린 파일에서 문서를 읽는 시험만 노드로 적은 꼴. 모듈 픽스처가 읽은 것은 그 픽스처를 쓰는 시험
#: 모두가 읽은 것이다 — 값은 첫 시험에서 한 번만 만들어지므로 열기만 보면 둘째 시험을 놓친다
BY_NODE = {
    "test_slow_file.py": """
        import pytest

        @pytest.fixture(scope="module")
        def text():
            return (ROOT / "README.md").read_text()

        @pytest.mark.parametrize("n", [1, 2])
        def test_reads(n):
            assert (ROOT / "README.md").read_text()

        def test_first_user(text):
            assert text

        def test_second_user(text):
            assert text

        def test_asks_late(request):
            assert request.getfixturevalue("text")

        def test_quiet():
            pass
    """
}
NODES = ["tests/test_slow_file.py::" + n for n in ("test_reads", "test_first_user")]
SECOND = "tests/test_slow_file.py::test_second_user"
LATE = "tests/test_slow_file.py::test_asks_late"


@pytest.mark.parametrize("args", [(), ("-n", "2")], ids=["serial", "xdist"])
def test_cq13_a_node_line_covers_that_test_only(tmp_path, args):
    if args:
        pytest.importorskip("xdist")
    repo = _project(tmp_path, BY_NODE, "".join(f"{n}  # README\n" for n in NODES))
    code, out = _pytest(repo, *args)
    assert code == 1, out
    assert _red_nodes(out) == {SECOND, LATE}, out
    assert f"or `{SECOND}`" in out and f"or `{LATE}`" in out, out
    (repo / "tests" / "doc_readers.txt").write_text("\n".join([*NODES, SECOND, LATE]))
    code, out = _pytest(repo, *args)
    assert code == 0, out


#: 시험 클래스 — `scripts/ci/rcm-ci.sh` 는 `파일::클래스::시험` 과 `파일::클래스` 줄도 받는다
BY_CLASS = {
    "test_classes.py": """
        import pytest

        class TestDocs:
            @pytest.mark.parametrize("n", ["a::b", "c"])
            def test_reads(self, n):
                assert (ROOT / "README.md").read_text()

            def test_reads_too(self):
                assert (ROOT / "README.md").read_text()

        def test_reads():
            assert (ROOT / "README.md").read_text()
    """
}


def test_cq13_a_node_line_may_name_a_class(tmp_path):
    f = "tests/test_classes.py"
    repo = _project(tmp_path, BY_CLASS, f"{f}::TestDocs::test_reads\n")
    code, out = _pytest(repo)
    # 이름이 같은 맨 위의 시험은 다른 시험이다
    assert code == 1 and _red_nodes(out) == {f"{f}::TestDocs::test_reads_too", f"{f}::test_reads"}
    assert f"or `{f}::TestDocs::test_reads_too`" in out, out
    for lines in (
        [f"{f}::TestDocs", f"{f}::test_reads"],
        [f"{f}::TestDocs::test_reads", f"{f}::TestDocs::test_reads_too", f"{f}::test_reads"],
    ):
        (repo / "tests" / "doc_readers.txt").write_text("\n".join(lines))
        for args in ((), lines):  # 전체 실행과, 줄을 그대로 넘기는 짧은 검사
            code, out = _pytest(repo, *args)
            assert code == 0, (lines, args, out)


# ── CQ14 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("args", [(), ("-n", "2")], ids=["serial", "xdist"])
def test_cq14_copies_code_and_listed_files_are_left_alone(tmp_path, args):
    if args:
        pytest.importorskip("xdist")
    code, out = _pytest(
        _project(tmp_path, QUIET, "# 까닭\n\ntests/test_listed.py  # README.md\n"), *args
    )
    assert code == 0 and _red(out) == set(), out


@pytest.mark.parametrize(
    ("path", "document"),
    [
        ("README.md", True),
        ("PLAN.md", True),
        ("LICENSE", True),
        ("docs/images/ui/home.png", True),
        ("docs/a/b.md", True),
        (".claude/skills/pr/SKILL.md", True),
        ("tests/test_docs_m5.py", True),
        (".claude/settings.json", False),
        ("src/remote_ci_monitor/skills/a/SKILL.md", False),
        ("tests/test_server.py", False),
        ("tests/fixtures/test_docs_x.py", False),
        ("tests/fixtures/a.md", False),
        ("tools/screenshots/README.md", False),
        ("pyproject.toml", False),
        ("LICENSE.py", False),
        ("docs", False),
    ],
)
def test_cq14_what_counts_as_a_document(path, document):
    """가드와 계획 도구가 같은 것을 문서로 본다 — 도구만 문서로 치는 파일이 생기면 그것을 읽는
    시험을 가드가 놓친다."""
    assert _conftest().is_document(path) is document
    assert _ci_plan().is_document(path.encode()) is document


@pytest.mark.parametrize(
    ("argv", "cwd", "found"),
    [
        (["python", "-m", "pip", "wheel", ".", "-w", "/x"], ROOT, "."),
        (["python", "-m", "build", "--wheel", "--outdir", "/x", str(ROOT)], "/", "."),
        (["python", "-m", "build", "--wheel"], ROOT, "."),
        (["pip", "install", "-e", ".[dev]"], ROOT, "."),
        (["git", "clone", "-q", str(ROOT), "/x"], "/", "."),
        (["git", "-C", str(ROOT), "grep", "word"], "/", "."),
        (["git", "ls-files"], ROOT, "."),
        (["bash", "scripts/smoke_install.sh"], ROOT, "scripts/smoke_install.sh"),
        (["python", "tools/x.py", "--plan=README.md"], ROOT, "README.md"),
        (["python", "-c", "open('README.md')"], ROOT, "README.md"),
        ("cat README.md | wc -l", ROOT, "README.md"),
        (["pytest", "tests/test_docs_m5.py::test_x"], ROOT, "tests/test_docs_m5.py"),
        (["ls", "docs"], ROOT, "docs"),
        # 문서가 아닌 것
        (["python", "-m", "pip", "install", "/x/a.whl"], ROOT, None),
        (["python", "-m", "build", "--wheel", str(ROOT / "src")], "/", None),
        (["git", "-C", "/x", "add", "README.md"], ROOT, None),
        (["git", "-C", "/x", "commit", "-m", "docs: README 를 고친다"], ROOT, None),
        (["git", "rev-parse", "HEAD"], ROOT, None),
        # 이 시험 묶음과 제품이 부르는 꼴 — 낱말이 레포 안의 이름과 같아도 다른 폴더의 것이다
        (["git", "add", "-A", "README.md"], "/x", None),
        (["git", "init", "-q", "/x/repo"], ROOT, None),
        (["git", "--git-dir", "/x/m", "cat-file", "-e", "0a1b"], ROOT, None),
        (["git", "--git-dir", "/x/m", "fetch", "-q", "origin"], ROOT, None),
        (["bash", "-c", 'source "$1" && shift && "$@"', "bash", str(ROOT / "a.sh")], ROOT, None),
        (["cp", "-R", "/x/docs", "/x/d2"], ROOT, None),
        (["cp", "-R", "docs", "/x/d2"], "/x", None),
        (["cp", "-R", ".", "/x/d2"], ROOT, "."),
        (["rsync", "-a", "./", "/x/d2"], ROOT, "."),
        (["find", "docs", "-name", "*.md"], ROOT, "docs"),
        (["python", "tools/x.py", "--root", str(ROOT)], "/", None),
        (["cat", "README.md"], "/", None),
        (["cat", "docs/there-is-no-such-file.md"], ROOT, None),
    ],
)
def test_cq13_cq14_the_static_rule_for_commands(argv, cwd, found):
    """자식 프로세스의 읽기는 이 프로세스의 훅에 안 보인다 — 명령의 말만 보고 정한다."""
    assert _conftest().document_in_command(argv, str(cwd)) == found


R = str(ROOT)
#: 폴더를 스스로 바꾸는 명령 — 상대 경로는 그 명령의 `-C` 에서 본다(2026-12-03 첫 전체 실행에서
#: `tar -C <임시 폴더> .` 가 레포를 통째로 읽은 것으로 걸렸다). 모두 cwd 는 레포 뿌리다
OWN_FOLDER_ELSEWHERE = [
    "tar -czf /x/o.tgz -C /x/src .",
    "/usr/bin/tar -czf /x/o.tgz -C/x/src .",
    "tar -czf /x/o.tgz --directory /x/src .",
    "tar -czf /x/o.tgz --directory=/x/src .",
    "tar --cd /x/src -cf /x/o.tar .",
    "tar -cC /x/src -f /x/o.tar .",
    "tar -cC/x/src -f/x/o.tar .",
    "tar cCf /x/src /x/o.tar .",
    "tar czf /x/o.tgz -C /x/src README.md docs",
    "tar -cf /x/o.tar -C /x/a . -C /x/b .",
    "tar -cf /x/o.tar -C /x/a . -C ../b docs",
    "tar -cf /x/o.tar -C src .",
    "tar -cf /x/o.tar -C src . -C /x/a ../README.md",
    "bsdtar -cf /x/o.tar -C /x/src .",
    "git -C /x add .",
    "git -C /x grep -C 3 word",
    "git -c a.b=c -C /x add README.md docs",
    "git -C /x -C y ls-files",
    "make -C /x README.md",
    "make README.md -C/x",
    "make --directory=/x README.md",
    "ninja -C /x README.md",
]
OWN_FOLDER_CHECKOUT = {
    "tar -czf /x/o.tgz .": ".",
    "tar czf /x/o.tgz .": ".",
    f"tar -czf /x/o.tgz -C {R} .": ".",
    f"tar -czf /x/o.tgz -C{R} .": ".",
    f"tar -czf /x/o.tgz --directory {R} .": ".",
    f"tar -czf /x/o.tgz --directory={R} .": ".",
    f"bsdtar -cf /x/o.tar -C {R} .": ".",
    f"tar cCf {R} /x/o.tar .": ".",
    f"tar -cf /x/o.tar -C {R}/docs .": "docs",
    f"tar -cf /x/o.tar -C{R}/docs .": "docs",
    f"tar -cf /x/o.tar --directory={R}/docs .": "docs",
    "tar -cf /x/o.tar -C docs .": "docs",
    f"tar -cf /x/o.tar -C {R}/src -C .. .": ".",
    "tar -cf /x/o.tar -C tests .": ".",
    "tar -cf /x/o.tar -C src ../README.md": "README.md",
    "tar -cf /x/o.tar -C src . -C remote_ci_monitor ../../README.md": "README.md",
    "tar -xf /x/o.tar -C docs": "docs",
    # 앞의 폴더에서 본 것 · 바꾸기 전에 적은 것 · 절대 경로
    f"tar -cf /x/o.tar -C /x/a . -C {R} .": ".",
    "tar -cf /x/o.tar README.md -C /x/a .": "README.md",
    f"tar -cf /x/o.tar -C /x/a {R}/README.md": "README.md",
    # `-C` 로 보이지만 아닌 것: `-f` 의 값 · `--` 뒤 · git 하위 명령의 문맥 줄 수
    "tar -cf -C /x .": ".",
    "tar -cf /x/o.tar -- -C /x .": ".",
    "git grep -C 3 word": ".",
    "git -C docs grep word": "docs",
    f"git -C {R} grep word": ".",
    f"git -c a.b=c -C {R} grep -C 3 word": ".",
    f"git -C /x -C {R} ls-files": ".",
    f"git -C {R}/docs grep word": "docs",
    f"make -C {R} README.md": "README.md",
}


def _line_id(line: str) -> str:
    return line.replace(R, "<checkout>")


@pytest.mark.parametrize("line", OWN_FOLDER_ELSEWHERE, ids=_line_id)
def test_cq14_a_relative_path_belongs_to_the_folder_the_command_changes_to(line):
    assert _conftest().document_in_command(line.split(), R) is None


@pytest.mark.parametrize("line", OWN_FOLDER_CHECKOUT, ids=_line_id)
def test_cq13_a_command_that_changes_to_the_checkout_is_still_caught(line):
    for cwd in (R, "/") if R in line else (R,):
        assert _conftest().document_in_command(line.split(), cwd) == OWN_FOLDER_CHECKOUT[line], cwd


# ── CQ15 ─────────────────────────────────────────────────────────────────────

STALE = {
    "test_listed.py": QUIET["test_listed.py"],
    "test_no_longer_reads.py": """
        def test_it():
            pass

        def test_other():
            pass
    """,
}
STALE_LIST = "tests/test_listed.py\ntests/test_no_longer_reads.py\n"


@pytest.mark.parametrize("args", [(), ("-n", "2")], ids=["serial", "xdist"])
def test_cq15_a_listed_file_that_reads_no_document_is_red(tmp_path, args):
    if args:
        pytest.importorskip("xdist")
    code, out = _pytest(_project(tmp_path, STALE, STALE_LIST), *args)
    assert code == 1, out
    tail = out.split("stale lines in tests/doc_readers.txt")[-1]
    assert tail != out and "tests/test_no_longer_reads.py" in tail, out
    assert "tests/test_listed.py" not in tail, out


@pytest.mark.parametrize(
    "args",
    [
        ("tests/test_no_longer_reads.py::test_it",),
        ("-k", "other"),
        ("-m", "not slow"),
        ("--deselect", "tests/test_no_longer_reads.py::test_it"),
        # 앞 실행의 기억으로 고르는 둘은 pytest.ini 가 끈 cacheprovider 가 있어야 한다
        ("-o", "addopts=", "--lf"),
        ("-o", "addopts=", "--stepwise"),
        ("-o", "addopts=", "--sw"),
        ("tests/test_listed.py",),
    ],
    ids=["one-node", "keyword", "marker", "deselect", "lf", "stepwise", "sw", "another-file"],
)
def test_cq15_a_partial_run_does_not_judge_the_list(tmp_path, args):
    """시험 몇 개만 고른 실행은 그 파일이 문서를 읽는지 모른다 — 판정하지 않는다."""
    code, out = _pytest(_project(tmp_path, STALE, STALE_LIST), *args)
    assert code == 0 and "stale lines" not in out, out


def test_cq15_a_copy_without_the_documents_does_not_judge_the_list(tmp_path):
    """`scripts/mutcheck.py` 의 사본에는 문서가 없다. 거기서 세션이 실패하면 변이를 잡은 것으로
    잘못 읽힌다. 같은 폴더에 README.md 가 있으면 빨갛다."""
    name = "test_no_longer_reads.py"
    repo = _project(tmp_path, {name: STALE[name]}, f"tests/{name}\n")
    assert _pytest(repo)[0] == 1
    (repo / "README.md").unlink()
    code, out = _pytest(repo)
    assert code == 0 and "stale lines" not in out, out


def test_cq15_a_node_line_that_reads_no_document_is_red_in_the_short_run_too(tmp_path):
    """`rcm/ci` 의 짧은 검사는 목록의 줄을 그대로 pytest 에 넘긴다 — 그 실행도 목록을 판정한다."""
    quiet = "tests/test_slow_file.py::test_quiet"
    lines = [*NODES, SECOND, LATE, quiet]
    repo = _project(tmp_path, BY_NODE, "\n".join(lines))
    for args in ((), lines):
        code, out = _pytest(repo, *args)
        assert code == 1, (args, out)
        tail = out.split("stale lines in tests/doc_readers.txt")[-1]
        assert tail != out and quiet in tail and SECOND not in tail, (args, out)


def test_cq15_a_skipped_reader_is_not_called_stale(tmp_path):
    """오프라인이라 wheel 을 못 짓는 머신처럼 건너뛴 시험이 있으면 안 읽은 까닭이 그것일 수 있다."""
    body = """
        import pytest

        def test_it():
            pytest.skip("offline")
    """
    code, out = _pytest(_project(tmp_path, {"test_wheel.py": body}, "tests/test_wheel.py\n"))
    assert code == 0 and "stale lines" not in out, out


def listed() -> list[str]:
    """목록의 줄들 — `#` 뒤와 빈 줄을 뺀다."""
    text = LIST.read_text(encoding="utf-8")
    return [line for raw in text.splitlines() if (line := raw.partition("#")[0].strip())]


def _parts(tree: ast.Module) -> Iterator[tuple[str, ast.stmt]]:
    """모듈의 조각과 이름 — 맨 위 함수 `f`, 클래스의 함수 `C::f`, 클래스의 나머지 `C`, 그 밖은 빈
    문자열."""
    for top in tree.body:
        if isinstance(top, ast.ClassDef):
            for inner in top.body:
                named = isinstance(inner, ast.FunctionDef)
                yield (f"{top.name}::{inner.name}" if named else top.name), inner
        else:
            yield (top.name if isinstance(top, ast.FunctionDef) else ""), top


def _test_names(rel: str) -> set[str]:
    names = {name for name, _ in _parts(ast.parse((ROOT / rel).read_text(encoding="utf-8")))}
    return names | {name.split("::", 1)[0] for name in names}


def test_cq15_every_line_names_a_test_that_exists():
    entries = listed()
    assert entries, "an empty list makes rcm-ci run everything (CQ12)"
    assert len(entries) == len(set(entries)), "a line is there twice"
    for entry in entries:
        assert re.fullmatch(r"tests/test_\w+\.py(::\w+){0,2}", entry), f"not a test: {entry!r}"
        rel, _, name = entry.partition("::")
        assert not rel.startswith("tests/test_docs_"), f"{entry} always runs, it needs no line"
        assert (ROOT / rel).is_file(), f"{rel} is gone"
        assert not name or rel not in entries, f"{rel} is listed whole, {entry} adds nothing"
        assert not name or name in _test_names(rel), f"{entry} is gone"
    assert set(entries) == _conftest().DOC_READERS, "the guard and this test read different lists"


def _docs_test_imports(source: str) -> set[str]:
    """`test_docs_*` 모듈을 들여오는 자리 — `_parts` 의 이름, 함수와 클래스 밖이면 빈 문자열."""
    found: set[str] = set()
    for where, part in _parts(ast.parse(source)):
        for node in ast.walk(part):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            if any(name.startswith("test_docs_") for name in names):
                found.add(where)
    return found


def test_cq13_a_test_that_imports_a_docs_test_is_listed():
    """`tests/test_docs_*.py` 도 문서로 친다(문서와 함께 바뀐다). 그 모듈을 들여오는 시험은 파일을
    열지 않고도 거기에 기댄다 — 이미 들여온 모듈은 다시 열리지 않으므로 소스에서 본다."""
    assert _docs_test_imports("def f():\n    from test_docs_m5 import read\n") == {"f"}
    assert _docs_test_imports("import os\nimport test_docs_m5\n") == {""}
    in_class = "class C:\n    def f(self):\n        import test_docs_m5\n"
    assert _docs_test_imports(in_class) == {"C::f"}
    entries = set(listed())
    missing = []
    for path in sorted((ROOT / "tests").glob("*.py")):
        rel = f"tests/{path.name}"
        if path.name.startswith("test_docs_") or rel in entries:
            continue
        for name in _docs_test_imports(path.read_text(encoding="utf-8")):
            node = f"{rel}::{name}" if name else rel
            if node not in entries and node.rpartition("::")[0] not in entries:
                missing.append(node)
    assert missing == [], "add these lines to tests/doc_readers.txt"
