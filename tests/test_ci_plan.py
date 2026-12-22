"""`tools/ci_plan.py` — rcm-ci 가 무엇을 돌릴지 정하는 판정(CQ1~CQ8).

위험한 방향은 하나다. `reuse` 나 `docs` 라고 잘못 말하면 시험하지 않은 코드에 초록이 붙는다. 그래서
시험 대부분은 「이럴 때 `full` 이어야 한다」이고, 짝이 되는 초록 경우를 같은 준비물로 함께 본다
(늘 `full` 이라고 하는 도구도 빨개진다).

git 쪽은 임시 폴더의 진짜 레포다(`Repo`). 사용자의 전역 설정 · 훅 · `GIT_*` 환경을 읽지 않는다.
GitHub 쪽은 가짜(`Statuses`)이고, 무엇을 물었는지 적는다. 마지막 묶음만 PATH 의 가짜 `gh` 로
프로세스 전체를 돌린다.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gitrepo import git

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "ci_plan.py"


def _load():
    spec = importlib.util.spec_from_file_location("ci_plan", TOOL)
    assert spec is not None and spec.loader is not None, TOOL
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cp = _load()

NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
MUTCHECK = 'MUTANTS = ("tests/test_code.py",)\n'


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch, tmp_path):
    """시험이 부르는 git(도구가 부르는 것까지)이 사용자의 설정 · 훅 · 레포를 보지 않게."""
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)


class Repo:
    """임시 레포 하나. 커밋 시각은 1분씩 늘어 `rev-list` 의 차례가 실행마다 같다."""

    def __init__(self, path: Path, monkeypatch) -> None:
        self.path = path
        self.monkeypatch = monkeypatch
        self.clock = int(NOW.timestamp()) - 86400
        path.mkdir()
        self.git("init", "-q", "-b", "dev")
        self.git("config", "core.hooksPath", os.devnull)
        self.base = self.commit(
            {
                "src/app.py": "x = 1\n",
                "src/skills/SKILL.md": "# skill\n",
                "tests/test_code.py": "def test_a(): pass\n",
                "tests/test_docs_front.py": "def test_d(): pass\n",
                "scripts/mutcheck.py": MUTCHECK,
                "tools/ci_plan.py": "# tool\n",
                "docs/guide.md": "# guide\n",
                ".claude/settings.json": "{}\n",
                ".claude/skills/pr/SKILL.md": "# pr\n",
                "README.md": "# readme\n",
                "LICENSE": "MIT\n",
            }
        )
        self.set_dev(self.base)

    def git(self, *args: str) -> str:
        self.monkeypatch.setenv("GIT_AUTHOR_DATE", f"{self.clock} +0000")
        self.monkeypatch.setenv("GIT_COMMITTER_DATE", f"{self.clock} +0000")
        return git(*args, cwd=self.path)

    def set_dev(self, sha: str) -> None:
        self.git("update-ref", "refs/remotes/origin/dev", sha)

    def commit(self, files: dict[str, str | bytes | None] | None = None, message="c") -> str:
        """파일을 쓰고(None 은 지움) 커밋한다."""
        for name, content in (files or {}).items():
            target = self.path / name
            if content is None:
                target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, str):
                content = content.encode()
            target.write_bytes(content)
        self.git("add", "-A", "-f")
        return self.commit_index(message)

    def commit_index(self, message="c") -> str:
        self.clock += 60
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def branch(self, name: str, at: str) -> None:
        self.git("checkout", "-q", "-b", name, at)

    def merge(self, onto: str, other: str) -> str:
        """`onto` 위에 `other` 를 언제나 머지 커밋으로 합친다(GitHub 의 merge 버튼처럼)."""
        self.git("checkout", "-q", "--detach", onto)
        self.clock += 60
        self.git("merge", "-q", "--no-ff", "-m", "merge", other)
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    return Repo(tmp_path / "repo", monkeypatch)


def iso(age_days: float) -> str:
    return (NOW - timedelta(days=age_days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def status(state="success", *, age_days=0.5, sid=1, creator="monocsp", context="rcm/ci", **extra):
    return {
        "id": sid,
        "state": state,
        "context": context,
        "created_at": iso(age_days),
        "description": "rcm job 4683 passed",
        "creator": {"login": creator},
        **extra,
    }


def skipped(full_age_days=0.5, *, how="same files as", **kwargs):
    """전부 돌리지 않고 초록이 된 커밋의 상태. 마지막 전체 실행의 시각을 설명에 들고 있다."""
    text = f"{how} 0123abcd · full {iso(full_age_days)} · rcm job 4690"
    return status(**{"age_days": 0.1, "description": text} | kwargs)


class Statuses:
    """GitHub 대신. sha → 상태 목록(또는 던질 예외). 모르는 sha 는 상태가 없다."""

    def __init__(self, answers: dict | None = None) -> None:
        self.answers = answers or {}
        self.asked: list[str] = []

    def __call__(self, sha: str):
        self.asked.append(sha)
        answer = self.answers.get(sha, [])
        if isinstance(answer, BaseException):
            raise answer
        return answer


def green(*shas: str) -> Statuses:
    return Statuses({sha: [status()] for sha in shas})


class Run:
    def __init__(self, text: str) -> None:
        lines = text.split("\n")
        assert len(lines) == 5 and lines[4] == "", f"네 줄이 아니다: {text!r}"
        keys = [line.partition("=")[0] for line in lines[:4]]
        assert keys == ["plan", "green", "reason", "since"], text
        values = [line.partition("=")[2] for line in lines[:4]]
        self.plan, self.green, self.reason, self.since = values
        assert self.plan in ("reuse", "docs", "full"), text
        if self.plan == "full":
            assert (self.green, self.since) == ("", ""), text
        else:
            assert re.fullmatch(r"[0-9a-f]{40}", self.green), text
            assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", self.since), text
        assert 0 < len(self.reason) <= 120, text
        assert self.reason.isprintable(), text
        assert re.search("[가-힣]", self.reason), text


@pytest.fixture
def plan(repo, capsys):
    def run(statuses, *args, head=None, now=NOW, path=None) -> Run:
        argv = ["--repo", str(path or repo.path), *args]
        if head is not None:
            argv += ["--head", head]
        assert cp.main(argv, statuses=statuses, now=now) == 0
        return Run(capsys.readouterr().out)

    return run


# ── CQ1 · CQ2 · CQ3: 건너뛰어도 되는 세 경우 ──────────────────────────────────


def test_cq1_merge_commit_with_the_files_of_the_green_pr_head_is_reused(repo, plan):
    repo.branch("feat", repo.base)
    head = repo.commit({"src/app.py": "x = 2\n"})
    merged = repo.merge(repo.base, head)
    repo.set_dev(merged)  # dev 에 push 된 뒤라 merge-base(HEAD, origin/dev) 는 HEAD 자신이다
    answers = green(head)
    got = plan(answers)
    assert (got.plan, got.green) == ("reuse", head)
    assert answers.asked == [head], "코드가 다른 조상은 묻지 않는다"


def test_cq1_the_head_itself_is_never_its_own_proof(repo, plan):
    """HEAD 가 전에 초록이었어도(같은 커밋을 다시 돌림) 그것으로 건너뛰지 않는다. origin/dev 가 HEAD
    이거나 HEAD 보다 앞이면 merge-base 가 HEAD 자신이라 후보에 섞여 들기 쉽다."""
    head = repo.commit({"src/app.py": "x = 2\n"})
    for dev in (head, repo.commit({"src/app.py": "x = 3\n"})):
        repo.set_dev(dev)
        answers = green(head)
        assert plan(answers, head=head).plan == "full"
        assert head not in answers.asked


def test_cq1_an_empty_commit_on_a_green_head_is_reused(repo, plan):
    repo.commit()
    got = plan(green(repo.base))
    assert (got.plan, got.green) == ("reuse", repo.base)


def test_cq1_a_revert_back_to_green_files_is_reused_but_not_the_revert_of_half(repo, plan):
    repo.commit({"src/app.py": "x = 2\n", "src/b.py": "1\n"})
    repo.commit({"src/app.py": "x = 1\n"})
    assert plan(green(repo.base)).plan == "full"
    repo.commit({"src/b.py": None})
    assert plan(green(repo.base)).plan == "reuse"


def test_cq1_git_revert_reuses_the_green_tree_and_reverting_it_again_meets_the_red_one(repo, plan):
    red = repo.commit({"src/app.py": "x = 2\n"})
    answers = Statuses({repo.base: [status()], red: [status("failure")]})
    repo.git("revert", "--no-edit", red)
    back = repo.git("rev-parse", "HEAD")
    got = plan(answers)
    assert (got.plan, got.green) == ("reuse", repo.base)
    repo.git("revert", "--no-edit", back)
    answers.asked.clear()
    assert plan(answers).plan == "full"
    assert answers.asked == [red]


def test_cq1_origin_dev_behind_or_at_the_head_is_normal(repo, plan):
    repo.commit({"src/app.py": "x = 2\n"})
    parent = repo.git("rev-parse", "HEAD")
    head = repo.commit()
    for dev in (repo.base, parent, head):
        repo.set_dev(dev)
        assert plan(green(parent)).green == parent


def test_cq1_reuse_wins_over_a_nearer_docs_candidate(repo, plan):
    near = repo.commit({"README.md": "# 2\n"})
    repo.commit({"README.md": "# readme\n"})
    answers = green(near, repo.base)
    got = plan(answers)
    assert (got.plan, got.green) == ("reuse", repo.base)
    assert answers.asked == [repo.base]


def test_cq1_a_red_twin_falls_back_to_a_green_docs_candidate(repo, plan):
    near = repo.commit({"README.md": "# 2\n"})
    repo.commit({"README.md": "# readme\n"})
    got = plan(Statuses({repo.base: [status("failure")], near: [status()]}))
    assert (got.plan, got.green) == ("docs", near)


ODD_DOCS = {
    "docs/a b.md": "space\n",
    "docs/한글 문서.md": "korean\n",
    "docs/two\nlines.md": "newline\n",
    'docs/"quoted"\t.md': "tab\n",
    "docs/-rf.md": "dash\n",
    "docs/pic.png": b"\x89PNG\x00\xff",
    "메모.md": "root korean\n",
}


def test_cq2_only_documents_since_the_green_merge_base_is_docs(repo, plan):
    repo.branch("docs", repo.base)
    repo.commit(
        {
            **ODD_DOCS,
            "README.md": "# 2\n",
            "LICENSE": "MIT 2\n",
            "docs/guide.md": None,
            ".claude/skills/pr/SKILL.md": "# pr 2\n",
            "tests/test_docs_front.py": "def test_d(): assert 1\n",
            "tests/test_docs_new.py": "def test_n(): pass\n",
        }
    )
    answers = green(repo.base)
    got = plan(answers)
    assert (got.plan, got.green) == ("docs", repo.base)
    assert answers.asked == [repo.base]


def test_cq3_documents_on_top_of_a_green_code_head_are_docs_from_that_head(repo, plan):
    repo.branch("feat", repo.base)
    code = repo.commit({"src/app.py": "x = 2\n"})
    middle = repo.commit({"README.md": "# 2\n"})
    repo.commit({"docs/guide.md": "# 2\n"})
    answers = Statuses({code: [status()], middle: [status("pending")], repo.base: [status()]})
    got = plan(answers)
    assert (got.plan, got.green) == ("docs", code)
    assert answers.asked == [middle, code], "merge base 는 코드가 달라 묻지 않는다"


def test_cq2_many_documents_with_very_long_names(repo, plan):
    """바뀐 파일 400개, 이름만 5만 자가 넘는다. API 의 300개 한도나 인자 길이에 걸리지 않는다."""
    files = {f"docs/{'가나다' * 20}/{'n' * 120} {i}.md": "1\n" for i in range(400)}
    assert sum(map(len, files)) > 50_000
    many = repo.commit(files)
    got = plan(green(repo.base))
    assert (got.plan, got.green) == ("docs", repo.base)
    repo.commit({name.replace("docs/", "docs/z/"): "1\n" for name in files} | {"src/z.py": "1\n"})
    got = plan(green(repo.base, many))
    assert got.plan == "full"
    assert "src/z.py" in got.reason


# ── CQ4: 코드 하나라도 섞이면 full ────────────────────────────────────────────


CODE_PATHS = [
    "src/new.py",
    "src/skills/SKILL.md",  # wheel 에 실리는 문서
    "src/skills/NEW.md",
    "src/docs/x.md",
    ".claude/settings.json",
    ".claude/hooks/x.py",
    ".claude/x.md.py",
    ".claudex/x.md",
    ".github/workflows/ci.yml",
    ".github/README.md",
    ".gitleaks.toml",
    ".gitattributes",
    ".gitignore",
    "pyproject.toml",
    "Dockerfile",
    "LICENSE.txt",
    "LICENSE/evil.py",
    "README.MD",
    "README.md/evil.py",  # 문서 이름을 한 폴더
    "README.md.py",
    "Docs/x.md",
    "documents/x.md",
    "xdocs/x.md",
    "examples/README.md",
    "rust/rcmw/README.md",
    "tools/ci_plan.py",
    "tools/README.md",
    "scripts/ci/rcm-ci.sh",
    "scripts/mutcheck.py",
    "tests/doc_readers.txt",
    "tests/README.md",
    "tests/fixtures/report.md",
    "tests/conftest.py",
    "tests/test_code.py",
    "tests/test_docs.py",
    "tests/test_docs_x.sh",
    "tests/test_docs_x/evil.py",  # `*` 는 `/` 를 건너지 않는다
    "tests/sub/test_docs_x.py",
    "xtests/test_docs_x.py",
    "a/LICENSE",
    "a\nREADME.md/b",
    "src/x\ndocs/y.md",
]


@pytest.mark.parametrize("path", CODE_PATHS, ids=ascii)
def test_cq4_classify_reads_the_path_as_code(path):
    """판정만 따로 — 파일 시스템이 대소문자를 구별하지 않아도 이름은 바이트로 비교한다."""
    raw = path.encode()
    new = cp.Change(raw, None, ("100644", "a" * 40))
    doc = cp.Change(b"docs/a.md", None, ("100644", "b" * 40))
    assert cp.classify([doc, new, doc]) == ("code", (raw,))
    gone = cp.Change(raw, ("100644", "a" * 40), None)
    assert cp.classify([doc, gone]) == ("code", (raw,))


DOC_PATHS = [
    "README.md",
    "README.ko.md",
    "LICENSE",
    "docs/a.md",
    "docs/deep/er/a.json",
    "docs/src/app.py",
    ".claude/a.md",
    ".claude/skills/pr/SKILL.md",
    "tests/test_docs_x.py",
    "two\nlines.md",
]


@pytest.mark.parametrize("path", DOC_PATHS, ids=ascii)
def test_cq4_classify_reads_the_path_as_a_document(path):
    new = cp.Change(path.encode(), None, ("100644", "a" * 40))
    assert cp.classify([new]) == ("docs", ())


def test_cq4_classify_of_nothing_is_same():
    assert cp.classify([]) == ("same", ())


def test_cq4_one_code_file_among_fifty_documents_is_full_and_costs_no_request(repo, plan):
    files = {f"docs/page {i}.md": f"{i}\n" for i in range(50)}
    repo.commit(files)
    assert plan(green(repo.base)).plan == "docs"
    repo.commit({"src/app.py": "x = 2\n"})
    answers = green(repo.base)
    got = plan(answers)
    assert got.plan == "full"
    assert "src/app.py" in got.reason
    # 문서 커밋 · base 둘 다 코드가 다르다
    assert answers.asked == []


@pytest.mark.parametrize("kind", ["executable", "symlink", "submodule"])
@pytest.mark.parametrize("path", ["docs/guide.md", "docs/new.md", "README.md", "LICENSE"])
def test_cq4_a_document_that_is_not_a_plain_file_is_code(repo, plan, kind, path):
    target = repo.path / path
    if kind == "executable":
        target.write_text("#!/bin/sh\n")
        target.chmod(0o755)
        repo.git("add", "-A")
        repo.git("update-index", "--chmod=+x", path)
    elif kind == "symlink":
        target.unlink(missing_ok=True)
        target.symlink_to("src/app.py")
        repo.git("add", "-A")
    else:
        repo.git("rm", "-q", "--cached", "--ignore-unmatch", path)
        repo.git("update-index", "--add", "--cacheinfo", f"160000,{repo.base},{path}")
    odd = repo.commit_index()
    assert plan(green(repo.base), head=odd).plan == "full"
    # 거꾸로 — 그런 항목이 보통 파일로 돌아오거나 지워지는 것도 코드다
    repo.git("rm", "-q", "--cached", path)
    removed = repo.commit_index()
    assert plan(green(odd), head=removed).plan == "full"


def test_cq4_only_the_executable_bit_changes(repo, plan):
    """내용(blob)은 같고 모드만 다르다. 내용만 비교하면 `reuse` 가 된다."""
    for path in ("docs/guide.md", "src/app.py"):
        before = repo.git("rev-parse", "HEAD")
        repo.git("update-index", "--chmod=+x", path)
        after = repo.commit_index()
        assert plan(green(before), head=after).plan == "full", path
        repo.git("update-index", "--chmod=-x", path)
        back = repo.commit_index()
        # before 는 파일이 같으니 묻지도 않게 after 만 초록으로 둔다
        assert plan(green(after), head=back).plan == "full", path


def test_cq4_an_executable_bit_among_document_edits_is_full(repo, plan):
    """내용만 비교하면 README 만 바뀐 것으로 보인다. 트리 sha 도 다르니 어긋남으로 잡히지 않는다."""
    (repo.path / "README.md").write_text("# 2\n")
    repo.git("add", "README.md")
    repo.git("update-index", "--chmod=+x", "src/app.py")
    repo.commit_index()
    got = plan(green(repo.base))
    assert got.plan == "full"
    assert "src/app.py" in got.reason


def test_cq4_an_ignored_submodule_change_is_still_a_change(repo, plan):
    """`.gitmodules` 의 `ignore = all` 은 `git diff-tree` 가 서브모듈 변경을 숨기게 한다."""
    modules = '[submodule "sub"]\n\tpath = docs/sub\n\turl = ./x\n\tignore = all\n'
    (repo.path / ".gitmodules").write_text(modules)
    repo.git("add", ".gitmodules")
    repo.git("config", "submodule.sub.ignore", "all")
    repo.git("update-index", "--add", "--cacheinfo", f"160000,{repo.base},docs/sub")
    one = repo.commit_index()
    repo.git("update-index", "--cacheinfo", f"160000,{one},docs/sub")
    two = repo.commit_index()
    assert plan(green(one), head=two).plan == "full"


def test_cq4_a_code_file_moved_into_docs_is_a_deleted_code_file(repo, plan):
    repo.git("config", "diff.renames", "copies")
    repo.git("mv", "src/app.py", "docs/app.py")
    repo.commit_index()
    got = plan(green(repo.base))
    assert got.plan == "full"
    assert "src/app.py" in got.reason


def test_cq4_a_document_moved_inside_docs_is_docs(repo, plan):
    repo.git("mv", "docs/guide.md", "docs/moved guide.md")
    repo.commit_index()
    assert plan(green(repo.base)).plan == "docs"


def test_cq4_docs_becoming_a_symlink_is_full(repo, plan):
    """`docs/` 의 파일이 모두 지워지고 `docs` 라는 링크가 생긴다."""
    repo.git("rm", "-q", "-r", "docs")
    (repo.path / "docs").symlink_to("src")
    repo.git("add", "-A")
    repo.commit_index()
    assert plan(green(repo.base)).plan == "full"


def test_cq4_repository_config_cannot_hide_a_code_change(repo, plan, monkeypatch):
    """`diff.relative` · `GIT_DIFF_OPTS` · 하위 폴더에서 부르기 — 무엇도 코드 파일을 못 숨긴다."""
    repo.git("config", "diff.relative", "true")
    repo.git("config", "diff.ignoreSubmodules", "all")
    repo.git("config", "core.quotePath", "true")
    repo.commit({"docs/한글.md": "1\n", "src/app.py": "x = 2\n"})
    assert plan(green(repo.base), path=repo.path / "docs").plan == "full"


def test_cq4_the_attributes_of_a_path_cannot_hide_a_code_change(repo, plan):
    before = repo.commit({".gitattributes": "src/** -diff export-ignore\n"})
    repo.commit({"src/app.py": "x = 2\n", "README.md": "# 2\n"})
    assert plan(green(before)).plan == "full"


# `scripts/mutcheck.py` 와 문서 시험 — docs 계획은 mutcheck 를 건너뛴다


def test_cq4_a_document_test_that_mutcheck_names_is_code(repo, plan):
    named = repo.commit({"scripts/mutcheck.py": 'M = ("tests/test_docs_front.py::test_d",)\n'})
    repo.commit({"tests/test_docs_front.py": "def test_d(): assert 1\n"})
    assert plan(green(named)).plan == "full"


USES = {
    "from": "from test_docs_kit import V\n",
    "import": "import os, test_docs_kit as kit\n",
    "inside a function": "def test_a():\n    from test_docs_kit import V\n",
    "through the package": "from tests import test_docs_kit\n",
    "by name": "import importlib\nkit = importlib.import_module('test_docs_kit')\n",
    "by path": "KIT = 'tests/test_docs_kit.py'\n",
    "through another document test": "from test_docs_front import test_d\n",
}


@pytest.mark.parametrize("how", USES)
@pytest.mark.parametrize("who", ["tests/test_code.py", "tests/conftest.py", "tests/sub/kit.py"])
def test_cq4_a_document_test_that_code_tests_import_is_code(repo, plan, who, how):
    """mutcheck 가 부르는 `test_onboarding_findings.py` 는 `test_docs_m5t` 를 들여온다. 그 파일이
    import 때 문서를 읽게 되면 문서가 없는 mutcheck 사본에서 빨개지는데, `docs` 는 mutcheck 를
    돌리지 않는다."""
    before = repo.commit(
        {
            who: USES[how],
            "tests/test_docs_front.py": "from test_docs_kit import V\ndef test_d(): pass\n",
            "tests/test_docs_kit.py": "V = 1\n",
            "tests/test_docs_alone.py": "from test_docs_kit import V\n",
        }
    )
    kit = repo.commit({"tests/test_docs_kit.py": "V = 2\n"})
    assert plan(green(before)).plan == "full"
    repo.commit({"tests/test_docs_alone.py": "from test_docs_kit import V as W\n"})
    assert plan(green(kit)).plan == "docs", "들여오는 쪽은 여전히 문서다"
    alone = repo.git("rev-parse", "HEAD")
    repo.commit({"tests/test_docs_kit.py": None})
    assert plan(green(alone)).plan == "full"


def test_cq4_a_helper_of_a_document_test_that_mutcheck_names_is_code(repo, plan):
    before = repo.commit(
        {
            "scripts/mutcheck.py": 'M = ("tests/test_docs_front.py",)\n',
            "tests/test_docs_front.py": "from test_docs_kit import V\n",
            "tests/test_docs_kit.py": "V = 1\n",
            "tests/test_docs_alone.py": "V = 1\n",
        }
    )
    kit = repo.commit({"tests/test_docs_kit.py": "V = 2\n"})
    assert plan(green(before)).plan == "full"
    repo.commit({"tests/test_docs_alone.py": "V = 2\n"})
    assert plan(green(kit)).plan == "docs"


def test_cq4_a_test_file_that_does_not_parse_is_full(repo, plan):
    """무엇을 들여오는지 모른다."""
    before = repo.commit({"tests/broken.py": "from test_docs_front import (\n"})
    repo.commit({"tests/test_docs_front.py": "def test_d(): assert 1\n"})
    got = plan(green(before))
    assert (got.plan, got.reason[:2]) == ("full", "모름")


def test_cq4_deleting_the_document_test_that_mutcheck_names_is_full(repo, plan):
    named = repo.commit({"scripts/mutcheck.py": 'M = ("tests/test_docs_front.py",)\n'})
    repo.commit({"tests/test_docs_front.py": None})
    assert plan(green(named)).plan == "full"


def test_cq4_the_bare_prefix_in_mutcheck_names_no_file(repo, plan):
    """mutcheck 의 변이가 이 도구의 `test_docs_` 패턴을 들고 있어도 파일을 부른 것은 아니다."""
    named = repo.commit({"scripts/mutcheck.py": "OLD = 'tests/test_docs_[^/]*'\n"})
    repo.commit({"tests/test_docs_front.py": "def test_d(): assert 1\n"})
    assert plan(green(named)).plan == "docs"


def test_cq4_without_mutcheck_a_document_test_is_code(repo, plan):
    """부르는지 읽을 수 없으면 부른다고 본다. 작업 폴더가 아니라 커밋의 파일을 본다."""
    gone = repo.commit({"scripts/mutcheck.py": None})
    (repo.path / "scripts").mkdir(exist_ok=True)
    (repo.path / "scripts/mutcheck.py").write_text(MUTCHECK)
    (repo.path / "README.md").write_text("# 2\n")
    repo.git("add", "README.md")
    only_readme = repo.commit_index()
    assert plan(green(gone)).plan == "docs"
    (repo.path / "tests/test_docs_front.py").write_text("def test_d(): assert 1\n")
    repo.git("add", "tests/test_docs_front.py")
    repo.commit_index()
    assert plan(green(only_readme)).plan == "full"


def test_cq4_mutcheck_is_read_from_the_commit_not_the_folder(repo, plan):
    named = repo.commit({"scripts/mutcheck.py": 'M = ("tests/test_docs_front.py",)\n'})
    repo.commit({"tests/test_docs_front.py": "def test_d(): assert 1\n"})
    (repo.path / "scripts/mutcheck.py").write_text(MUTCHECK)
    assert plan(green(named)).plan == "full"


# ── CQ5: 초록이 아닌 후보 ─────────────────────────────────────────────────────


NOT_GREEN = {
    "no status": [],
    "other context only": [status(context="rcm/ci-docs"), status(context="test", sid=2)],
    "context in another case": [status(context="RCM/CI")],
    "failure": [status("failure")],
    "error": [status("error")],
    "pending": [status("pending")],
    "a state nobody knows": [status("SUCCESS")],
    "state missing": [status(state=None)],
    "eight days old": [status(age_days=8)],
    "one second too old": [status(age_days=7 + 1 / 86400)],
    "from the future": [status(age_days=-1 / 86400)],
    "posted by somebody else": [status(creator="monocsp-bot")],
    "posted by an app": [status(creator="github-actions[bot]")],
    "creator gone": [status() | {"creator": None}],
    "creator without a login": [status() | {"creator": {"id": 1}}],
}


@pytest.mark.parametrize("case", NOT_GREEN)
def test_cq5_the_only_candidate_is_not_green(repo, plan, case):
    for files in ({}, {"README.md": "# 2\n"}):  # reuse 감과 docs 감
        repo.git("checkout", "-q", "--detach", repo.base)
        repo.commit(files)
        answers = Statuses({repo.base: NOT_GREEN[case]})
        assert plan(answers).plan == "full"
        assert answers.asked == [repo.base], "물어는 봤어야 한다"


def test_cq5_seven_days_is_still_green(repo, plan):
    repo.commit()
    assert plan(Statuses({repo.base: [status(age_days=7)]})).plan == "reuse"


def test_cq5_the_options_are_used(repo, plan):
    repo.commit()
    other = Statuses({repo.base: [status(age_days=2, creator="kim", context="x/y")]})
    args = ("--creator", "kim", "--context", "x/y")
    assert plan(other, *args).plan == "reuse"
    assert plan(other, *args, "--max-age-days", "1").plan == "full"
    assert plan(other).plan == "full"


def test_cq5_dev_red_at_its_tip_with_an_older_green_ancestor(repo, plan):
    """초록 조상과 HEAD 사이에 빨간 커밋의 코드가 있다."""
    tip = repo.commit({"src/app.py": "x = broken\n"})
    repo.set_dev(tip)
    repo.commit({"README.md": "# 2\n"})
    answers = Statuses({tip: [status("failure")], repo.base: [status()]})
    assert plan(answers).plan == "full"
    assert answers.asked == [tip]


# 7일은 앞의 초록이 아니라 마지막 전체 실행부터 잰다


@pytest.mark.parametrize("how", ["same files as", "documents only since"])
@pytest.mark.parametrize("files", [{}, {"README.md": "# 2\n"}], ids=["reuse", "docs"])
def test_cq5_the_age_is_counted_from_the_last_full_run(repo, plan, how, files):
    """건너뛴 초록은 방금 올라왔어도 설명에 적힌 전체 실행의 나이를 물려받는다. 아니면 문서 커밋이
    이어지는 동안 전체 시험 없이 몇 주가 간다."""
    repo.commit(files)
    expected = "docs" if files else "reuse"
    fresh = plan(Statuses({repo.base: [skipped(6.9, how=how)]}))
    assert (fresh.plan, fresh.since) == (expected, iso(6.9))
    assert plan(Statuses({repo.base: [skipped(7, how=how)]})).plan == expected
    assert plan(Statuses({repo.base: [skipped(7 + 1 / 86400, how=how)]})).plan == "full"


def test_cq5_the_time_of_a_full_run_is_when_its_status_was_posted(repo, plan):
    repo.commit()
    assert plan(Statuses({repo.base: [status(age_days=3)]})).since == iso(3)


def test_cq5_an_older_full_run_of_the_same_commit_does_not_refresh_the_skip(repo, plan):
    """최신 상태 하나만 본다."""
    repo.commit()
    statuses = [status(age_days=1, sid=1), skipped(9, sid=2)]
    assert plan(Statuses({repo.base: statuses})).plan == "full"


T = iso(0.5)
NOT_A_RUN = {
    "none": None,
    "empty": "",
    "not text": 7,
    "the watcher": "passed · #4683",
    "running": "rcm job 4683 running",
    "no job number": "rcm job ? passed",
    "words after": "rcm job 4683 passed early",
    "words before": "not rcm job 4683 passed",
    "a newline after": "rcm job 4683 passed\n",
    "other digits": "rcm job ４６ passed",
    "rust skipped without its reason": "rcm job 4683 passed · rust skipped",
    "rust skipped for another reason": (
        f"rcm job 4683 passed · rust skipped: it was slow · rust last {T}"
    ),
    # 건너뛴 실행은 7일을 새로 세지 못한다: 마지막 Rust 실행의 때가 없으면 초록이 아니다
    "rust skipped without the time of the last rust run": (
        "rcm job 4683 passed · rust skipped: no rust change"
    ),
    "rust skipped with an empty time": (
        "rcm job 4683 passed · rust skipped: no rust change · rust last "
    ),
    "rust skipped with a time without a zone": (
        f"rcm job 4683 passed · rust skipped: no rust change · rust last {T[:-1]}"
    ),
    "rust skipped with month thirteen": (
        "rcm job 4683 passed · rust skipped: no rust change · rust last 2026-13-01T00:00:00Z"
    ),
    "rust skipped twice": (
        "rcm job 4683 passed" + f" · rust skipped: no rust change · rust last {T}" * 2
    ),
    "reran in front of rust": (
        f"rcm job 4683 passed · reran 1 flaky: a · rust skipped: no rust change · rust last {T}"
    ),
    "reran without names": "rcm job 4683 passed · reran 1 flaky: ",
    "reran with a word for the count": "rcm job 4683 passed · reran x flaky: a",
    "reran with a separator in the names": "rcm job 4683 passed · reran 1 flaky: a · b",
    "reran with a newline in the names": "rcm job 4683 passed · reran 2 flaky: a\nb",
    "reran on a skipped run twice": (
        f"same files as 0123abcd · full {T} · rcm job 4690 · reran 1 flaky: a · reran 1 flaky: a"
    ),
    "skip without a time": "same files as 0123abcd · rcm job 4690",
    "skip without a job": f"same files as 0123abcd · full {T}",
    "skip with a short sha": f"same files as 0123abc · full {T} · rcm job 4690",
    "skip for another reason": f"nothing since 0123abcd · full {T} · rcm job 4690",
    "skip with words after": f"same files as 0123abcd · full {T} · rcm job 4690 · x",
    "two times": f"same files as 0123abcd · full {T} · full {T} · rcm job 4690",
    "a time without a zone": f"same files as 0123abcd · full {T[:-1]} · rcm job 4690",
    "a date only": f"same files as 0123abcd · full {T[:10]} · rcm job 4690",
    "month thirteen": "same files as 0123abcd · full 2026-13-01T00:00:00Z · rcm job 4690",
    "a time in the future": f"same files as 0123abcd · full {iso(-1)} · rcm job 4690",
    "a full run after its own status": f"same files as 0123abcd · full {iso(0.01)} · rcm job 4690",
}


@pytest.mark.parametrize("case", NOT_A_RUN)
def test_cq5_a_success_that_does_not_say_which_run_is_not_green(repo, plan, case):
    repo.commit()
    answers = Statuses({repo.base: [status(description=NOT_A_RUN[case])]})
    assert plan(answers).plan == "full"
    assert answers.asked == [repo.base]


def test_cq5_a_full_run_that_reran_flaky_tests_is_still_a_full_run(repo, plan):
    """스크립트가 상태 설명 뒤에 붙이는 말 — 붙어도 그 상태는 전체 실행의 초록이다."""
    repo.commit()
    said = status(age_days=3, description="rcm job 4683 passed · reran 2 flaky: test_a, test_b[x]")
    got = plan(Statuses({repo.base: [said]}))
    assert (got.plan, got.since) == ("reuse", iso(3))


RUST_SKIPPED_AT = f" · rust skipped: no rust change · rust last {iso(5)}"


@pytest.mark.parametrize("tail", ["", " · reran 5 flaky: a, b, c, +2"])
def test_cq5_a_run_that_skipped_rust_is_green_but_inherits_the_clock_of_the_last_rust_run(
    repo, plan, tail
):
    """올라온 시각(3일 전)이 아니라 Rust 시험이 마지막으로 돈 때(5일 전)가 그 시계다."""
    repo.commit()
    said = status(age_days=3, description="rcm job 4683 passed" + RUST_SKIPPED_AT + tail)
    got = plan(Statuses({repo.base: [said]}))
    assert (got.plan, got.since) == ("reuse", iso(5))


def test_cq5_a_chain_of_runs_that_skipped_rust_cannot_outlive_seven_days(repo, plan):
    """방금 올라왔어도 Rust 시험이 7일 넘게 안 돌았으면 초록이 아니다 — 전체가 다시 돈다."""
    repo.commit()
    old = f"rcm job 4683 passed · rust skipped: no rust change · rust last {iso(7.5)}"
    got = plan(Statuses({repo.base: [status(age_days=0.01, description=old)]}))
    assert got.plan == "full"


def test_cq5_a_skipped_short_run_on_top_of_a_rust_skip_keeps_the_same_clock(repo, plan):
    repo.commit()
    text = f"same files as 0123abcd · full {iso(5)} · rcm job 4690"
    got = plan(Statuses({repo.base: [status(age_days=0.1, description=text)]}))
    assert (got.plan, got.since) == ("reuse", iso(5))


@pytest.mark.parametrize("how", ["same files as", "documents only since"])
def test_cq5_a_skipped_run_that_reran_flaky_tests_keeps_the_age_of_its_full_run(repo, plan, how):
    repo.commit()
    text = f"{how} 0123abcd · full {iso(2)} · rcm job 4690 · reran 1 flaky: test_a"
    got = plan(Statuses({repo.base: [status(age_days=0.1, description=text)]}))
    assert (got.plan, got.since) == ("reuse", iso(2))


# ── CQ6: 최신 상태가 정한다 ───────────────────────────────────────────────────


OLD = {"age_days": 1.0}
NEW = {"age_days": 0.5}
LATEST = {
    "green then red": ([status(**OLD, sid=1), status("failure", **NEW, sid=2)], "full"),
    "green then pending": ([status(**OLD, sid=1), status("pending", **NEW, sid=2)], "full"),
    "red then green": ([status("failure", **OLD, sid=1), status(**NEW, sid=2)], "reuse"),
    "time before id": ([status(**OLD, sid=9), status("failure", **NEW, sid=2)], "full"),
    "same second, id decides red": ([status(sid=3), status("failure", sid=4)], "full"),
    "same second, id decides green": ([status(sid=4), status("failure", sid=3)], "reuse"),
    "same second, ids are numbers": ([status(sid=9), status("failure", sid=10)], "full"),
    "somebody else spoke last": (
        [status(**OLD, sid=1), status(**NEW, sid=2, creator="kim")],
        "full",
    ),
    "the watcher spoke last": (
        [status(**OLD, sid=1), status(**NEW, sid=2, description="passed · #4683")],
        "full",
    ),
    "another context is red": ([status(**OLD, sid=1), status("failure", context="t")], "reuse"),
}


@pytest.mark.parametrize("flip", [False, True], ids=["as-is", "reversed"])
@pytest.mark.parametrize("case", LATEST)
def test_cq6_the_latest_status_of_the_context_decides(repo, plan, case, flip):
    """GitHub 이 주는 차례에 기대지 않는다 — 뒤집어도 같은 답이다."""
    statuses, expected = LATEST[case]
    repo.commit()
    answers = Statuses({repo.base: statuses[::-1] if flip else statuses})
    assert plan(answers).plan == expected


# ── CQ7: 모르면 full ─────────────────────────────────────────────────────────


GARBAGE = {
    "null": None,
    "an error object": {"message": "Bad credentials", "status": "401"},
    "a string": "success",
    "a number": 1,
    "entries that are not objects": ["success"],
    "an entry without a context": [status(), {"state": "success"}],
    "a context that is not text": [status(), status(context=None)],
    "no created_at": [status(), status("failure", created_at=None)],
    "created_at that is not a time": [status(created_at="yesterday")],
    "created_at without a zone": [status(created_at="2026-12-03T10:00:00")],
    "a date only": [status(created_at="2026-12-03")],
    "an id that is text": [status(sid="1")],
    "an id that is true": [status(sid=True)],
    "no id": [status(sid=None)],
}


@pytest.mark.parametrize("case", GARBAGE)
def test_cq7_an_answer_that_cannot_be_read_is_full(repo, plan, case):
    repo.commit()
    got = plan(Statuses({repo.base: GARBAGE[case]}))
    assert got.plan == "full"
    assert got.reason.startswith("모름"), got.reason


def test_cq7_silence_about_one_candidate_is_full_even_if_another_is_green(repo, plan):
    """읽지 못한 것이 하나라도 있으면 전부 돌린다."""
    near = repo.commit({"README.md": "# 2\n"})
    repo.commit({"README.md": "# 3\n"})
    answers = Statuses({near: cp.Unknown("GitHub 이 답하지 않았다"), repo.base: [status()]})
    got = plan(answers)
    assert got.plan == "full"
    assert "답하지 않았다" in got.reason
    assert answers.asked == [near]


def test_cq7_a_crash_anywhere_is_full_with_a_reason(repo, plan, monkeypatch):
    repo.commit()
    got = plan(Statuses({repo.base: RuntimeError("boom\nplan=reuse")}))
    assert got.plan == "full"
    assert "RuntimeError" in got.reason
    monkeypatch.setattr(cp, "classify", lambda *a: 1 / 0)
    got = plan(green(repo.base))
    assert (got.plan, "ZeroDivisionError" in got.reason) == ("full", True)


def test_cq7_a_missing_origin_dev_is_full(repo, plan):
    repo.commit()
    repo.git("update-ref", "-d", "refs/remotes/origin/dev")
    repo.git("tag", "origin/dev", repo.base)  # 이름이 같은 태그로 대신하지 않는다
    got = plan(green(repo.base))
    assert got.plan == "full"
    assert "origin/dev" in got.reason


def test_cq7_an_unrelated_origin_dev_is_full(repo, plan):
    repo.git("checkout", "-q", "--orphan", "other")
    other = repo.commit_index()
    repo.git("checkout", "-q", "--detach", repo.base)
    repo.commit()
    repo.set_dev(other)
    assert plan(green(repo.base)).plan == "full"


def test_cq7_not_a_repository_and_an_unknown_head_are_full(repo, plan, tmp_path):
    repo.commit()
    assert plan(green(repo.base)).plan == "reuse"
    (tmp_path / "empty").mkdir()
    assert plan(green(repo.base), path=tmp_path / "empty").plan == "full"
    assert plan(green(repo.base), path=tmp_path / "absent").plan == "full"
    for head in ("f" * 40, "no-such-branch", "", "--all", "HEAD:README.md", "HEAD^{tree}"):
        assert plan(green(repo.base), f"--head={head}").plan == "full", head


def test_cq7_a_root_commit_has_nothing_to_stand_on(repo, plan):
    answers = green(repo.base)
    assert plan(answers).plan == "full"
    assert answers.asked == []


def test_cq7_a_shallow_clone_does_not_invent_ancestors(repo, plan, tmp_path):
    repo.commit()
    shallow = tmp_path / "shallow"
    git("clone", "-q", "--depth", "1", repo.path.as_uri(), str(shallow))
    git("update-ref", "refs/remotes/origin/dev", "HEAD", cwd=shallow)
    assert plan(green(repo.base), path=shallow).plan == "full"


def test_cq7_replace_refs_and_git_environment_do_not_move_the_answer(
    repo, plan, tmp_path, monkeypatch
):
    """`refs/replace/*` 는 커밋의 파일을 바꿔 보이고, `GIT_DIR` 은 다른 레포를 보게 한다."""
    other = Repo(tmp_path / "other", monkeypatch)
    other.commit({"README.md": "# elsewhere\n"})
    twin = repo.commit({"README.md": "# 2\n"})
    repo.git("checkout", "-q", "--detach", repo.base)
    head = repo.commit({"src/app.py": "x = 2\n"})
    repo.git("replace", head, twin)
    assert plan(green(repo.base), head=head).plan == "full"
    repo.git("replace", "-d", head)
    answers = green(repo.base, other.base)
    assert plan(answers, path=other.path).plan == "docs"
    answers.asked.clear()
    monkeypatch.setenv("GIT_DIR", str(other.path / ".git"))
    assert plan(answers).plan == "full"
    assert answers.asked == []


@pytest.mark.parametrize(
    ("subcommand", "output", "code"),
    [
        ("rev-parse", b"", 0),
        ("rev-parse", b"HEAD\n", 0),
        ("rev-list", b"not a sha\n", 0),
        ("rev-list", b"", 0),
        ("merge-base", b"", 0),
        ("merge-base", b"", 1),
        ("ls-tree", b"", 128),
        ("ls-tree", b"100644 blob " + b"a" * 40 + b"\tREADME.md", 0),  # NUL 로 안 끝난다
        ("ls-tree", b"garbage\0", 0),
        ("ls-tree", (b"100644 blob " + b"a" * 40 + b"\tREADME.md\0") * 2, 0),  # 같은 이름 둘
        ("ls-tree", b"", 0),  # 모든 트리가 비었다고 한다
        ("cat-file", b"", 128),
        ("cat-file", b"", 0),
        ("cat-file", b"a" * 40 + b" blob 0\n\n", 0),
        ("cat-file", b"a" * 40 + b" missing\n", 0),
    ],
)
def test_cq7_an_unexpected_git_answer_is_full(repo, plan, monkeypatch, subcommand, output, code):
    repo.commit({"README.md": "# 2\n", "tests/test_docs_front.py": "def test_d(): assert 1\n"})
    real = subprocess.run
    hits = []

    def fake(argv, **kwargs):
        if argv[0] == "git" and subcommand in argv:
            hits.append(argv)
            return subprocess.CompletedProcess(argv, code, output, b"fatal: broken\n")
        return real(argv, **kwargs)

    assert plan(green(repo.base)).plan == "docs"
    monkeypatch.setattr(cp.subprocess, "run", fake)
    assert plan(green(repo.base)).plan == "full"
    assert hits, f"git {subcommand} 을 부르지 않는다"


@pytest.mark.parametrize("sub", ["rev-parse", "rev-list", "merge-base", "ls-tree", "cat-file"])
def test_cq7_a_git_that_answers_but_fails_is_full(repo, plan, monkeypatch, sub):
    """출력은 멀쩡한데 종료 코드가 0 이 아니다. 어디까지 읽은 것인지 모른다."""
    repo.commit({"README.md": "# 2\n", "tests/test_docs_front.py": "def test_d(): assert 1\n"})
    real = subprocess.run

    def fake(argv, **kwargs):
        proc = real(argv, **kwargs)
        if argv[0] == "git" and sub in argv:
            proc.returncode = 1
        return proc

    assert plan(green(repo.base)).plan == "docs"
    monkeypatch.setattr(cp.subprocess, "run", fake)
    assert plan(green(repo.base)).plan == "full"


@pytest.mark.parametrize("how", ["cut", "twice"])
def test_cq7_a_listing_that_hides_the_code_change_is_full(repo, plan, monkeypatch, how):
    """잘린 목록은 뒤의 `src/` 를 빠뜨리고, 같은 이름이 두 번 나오면 옛 값이 새 값을 덮는다. 둘 다
    README 만 바뀐 것처럼 보인다."""
    old = repo.git("rev-parse", "HEAD:src/app.py").encode()
    repo.commit({"README.md": "# 2\n", "src/app.py": "x = 2\n"})
    real = subprocess.run

    def fake(argv, **kwargs):
        proc = real(argv, **kwargs)
        if argv[0] == "git" and "ls-tree" in argv:
            if how == "cut":
                proc.stdout = proc.stdout[: proc.stdout.index(b"scripts/mutcheck.py") + 7]
            elif old not in proc.stdout:
                proc.stdout += b"100644 blob " + old + b"\tsrc/app.py\0"
        return proc

    monkeypatch.setattr(cp.subprocess, "run", fake)
    assert plan(green(repo.base)).plan == "full"


def test_cq7_git_that_hangs_or_is_missing_is_full(repo, plan, monkeypatch):
    repo.commit()
    for error in (subprocess.TimeoutExpired("git", 1), FileNotFoundError("git")):

        def fake(argv, error=error, **kwargs):
            raise error

        with monkeypatch.context() as patch:
            patch.setattr(cp.subprocess, "run", fake)
            got = plan(green(repo.base))
        assert (got.plan, got.reason[:2]) == ("full", "모름")


@pytest.mark.parametrize(
    "args",
    [
        ("--max-age-days", "nan"),  # nan 과의 비교는 늘 거짓이라 「오래됐다」가 안 걸린다
        ("--max-age-days", "inf"),
        ("--max-age-days", "0"),
        ("--max-age-days", "-1"),
        ("--max-age-days", "x"),
        ("--limit", "0"),
        ("--limit", "x"),
        ("--slug", "monocsp"),
        ("--slug", "a/b/../../c/d"),
        ("--creator", ""),
        ("--context", ""),
        ("--no-such-option",),
    ],
)
def test_cq7_a_bad_option_exits_2_and_prints_no_plan(repo, capsys, args):
    repo.commit()
    code = cp.main(["--repo", str(repo.path), *args], statuses=green(repo.base), now=NOW)
    assert code == 2
    assert capsys.readouterr().out == ""


def test_cq7_a_file_name_cannot_write_a_plan_line(repo, plan):
    """이유에 파일 이름이 들어간다. 줄바꿈이 든 이름이 `plan=` 줄을 만들면 안 된다."""
    name = "src/\nplan=reuse\ngreen=" + "a" * 40 + "\nreason=ok"
    repo.commit({name: "x\n", "src/\x1b[31m\x7f .py": "x\n"})
    assert plan(green(repo.base)).plan == "full"  # Run 이 네 줄 · 출력 가능 · 120자를 본다


def test_cq7_a_file_name_that_is_not_utf8_is_read(repo, plan, monkeypatch):
    """macOS 는 이런 이름의 파일을 못 만들지만 레포에는 들어 있을 수 있다."""
    blob = repo.git("rev-parse", "HEAD:README.md")
    for folder, expected in ((b"docs", "docs"), (b"src", "full")):
        line = b"100644 " + blob.encode() + b"\t" + folder + b"/\xff\xfe.md\0"
        subprocess.run(
            ["git", "update-index", "-z", "--index-info"], cwd=repo.path, input=line, check=True
        )
        before = repo.git("rev-parse", "HEAD")
        repo.commit_index()
        assert plan(green(before)).plan == expected


# ── CQ8: dev 가 움직인 머지 ───────────────────────────────────────────────────


def moved_dev(repo, mine: dict, theirs: dict) -> tuple[str, str, str]:
    """PR head 와 그 사이 움직인 dev, 둘을 합친 머지 커밋."""
    repo.branch("feat", repo.base)
    head = repo.commit(mine)
    repo.git("checkout", "-q", "--detach", repo.base)
    dev = repo.commit(theirs)
    merged = repo.merge(dev, head)
    repo.set_dev(merged)
    return head, dev, merged


def test_cq8_code_on_both_sides_is_full_though_both_parents_are_green(repo, plan):
    head, dev, _ = moved_dev(repo, {"src/a.py": "1\n"}, {"src/b.py": "1\n"})
    answers = green(head, dev, repo.base)
    assert plan(answers).plan == "full"
    assert answers.asked == []


def test_cq8_dev_moved_by_documents_is_docs_from_the_pr_head(repo, plan):
    head, dev, _ = moved_dev(repo, {"src/a.py": "1\n"}, {"README.md": "# 2\n"})
    got = plan(green(head, dev, repo.base))
    assert (got.plan, got.green) == ("docs", head)
    assert plan(green(dev, repo.base)).plan == "full"


def test_cq8_a_document_pr_on_a_dev_that_moved_by_code_is_docs_from_dev(repo, plan):
    head, dev, _ = moved_dev(repo, {"README.md": "# 2\n"}, {"src/b.py": "1\n"})
    got = plan(green(head, dev, repo.base))
    assert (got.plan, got.green) == ("docs", dev)
    assert plan(green(head, repo.base)).plan == "full"


def test_cq8_a_merge_that_edits_code_by_hand_is_full(repo, plan):
    """충돌을 풀며 손으로 고친 코드는 어느 부모에도 없다."""
    repo.branch("feat", repo.base)
    head = repo.commit({"README.md": "# 2\n"})
    merged = repo.merge(repo.base, head)
    (repo.path / "src/app.py").write_text("x = 'evil'\n")
    repo.git("add", "-A")
    repo.git("commit", "-q", "--amend", "--no-edit")
    evil = repo.git("rev-parse", "HEAD")
    assert evil != merged
    assert plan(green(head, repo.base)).plan == "full"


# ── 훑는 범위 ─────────────────────────────────────────────────────────────────


def test_the_limit_ends_the_walk_but_parents_and_merge_base_are_always_seen(repo, plan):
    """초록인 조상이 `--limit` 밖이면 full, 그 조상이 merge-base 면 본다."""
    tip = repo.base
    for i in range(4):
        tip = repo.commit({"README.md": f"# {i}\n"})
    start = repo.git("rev-parse", "HEAD~3")
    assert plan(green(repo.base), "--limit", "4").plan == "docs"
    repo.set_dev(start)
    answers = green(repo.base)
    assert plan(answers, "--limit", "2").plan == "full"
    assert answers.asked == [
        repo.git("rev-parse", "HEAD~1"),
        repo.git("rev-parse", "HEAD~2"),
        start,
    ]
    repo.set_dev(repo.base)
    assert plan(green(repo.base), "--limit", "1", head=tip).plan == "docs"


def test_every_parent_is_seen_when_the_other_side_is_long(repo, plan):
    """머지 커밋의 먼 부모가 `rev-list` 의 앞자리에 없어도 본다."""
    repo.branch("feat", repo.base)
    head = repo.commit({"src/a.py": "1\n"})
    repo.git("checkout", "-q", "--detach", repo.base)
    for i in range(5):
        dev = repo.commit({"README.md": f"# {i}\n"})
    repo.set_dev(repo.merge(dev, head))
    got = plan(green(head), "--limit", "2")
    assert (got.plan, got.green) == ("docs", head)


def test_a_commit_that_is_not_an_ancestor_proves_nothing(repo, plan):
    """강제 push 로 밀려난 초록 커밋은 파일이 같고 ref 가 남아 있어도 조상이 아니다."""
    side = repo.commit({"src/app.py": "x = 2\n"}, "side")
    repo.git("update-ref", "refs/remotes/origin/feat", side)
    repo.git("checkout", "-q", "--detach", repo.base)
    repo.commit({"src/app.py": "x = 2\n"}, "mine")
    answers = green(side)
    assert plan(answers).plan == "full"
    assert answers.asked == []


def test_uncommitted_files_do_not_change_the_plan(repo, plan):
    """도구는 커밋을 비교한다. 잡이 만든 파일(.venv · dist)이 답을 바꾸지 않는다."""
    repo.commit({"src/app.py": "x = 2\n"})
    (repo.path / "src/app.py").write_text("x = 1\n")
    repo.git("add", "-A")
    assert plan(green(repo.base)).plan == "full"


# ── 프로세스 전체: 진짜 `gh` 호출 모양과 출력 네 줄 ───────────────────────────


GH = """#!{python}
import os, sys, time
with open({log!r}, "a") as f:
    f.write(repr((sys.argv[1:], os.environ.get("GH_TOKEN"))) + "\\n")
mode = open({mode!r}).read()
if mode == "hang":
    time.sleep(60)
if mode.startswith("exit "):
    sys.stderr.write(mode[5:])
    sys.exit(1)
sys.stdout.write(mode)
"""


@pytest.fixture
def stub_gh(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    log, mode = tmp_path / "gh.log", tmp_path / "gh.mode"
    script = folder / "gh"
    script.write_text(GH.format(python=sys.executable, log=str(log), mode=str(mode)))
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("GH_TOKEN", "token-of-the-caller")

    def answer(text: str) -> Path:
        mode.write_text(text)
        return log

    return answer


def run_tool(repo, *args, env=None, tool=TOOL, cwd=None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(tool), *args],
        cwd=cwd or repo.path,
        capture_output=True,
        env={**os.environ, **(env or {})},
        timeout=60,
    )


def live_status(**kwargs) -> dict:
    at = datetime.now(UTC) - timedelta(minutes=5)
    return status(created_at=at.strftime("%Y-%m-%dT%H:%M:%SZ"), **kwargs)


@pytest.mark.parametrize("locale", ["C", "en_US.ISO8859-1", "en_US.UTF-8"])
def test_cq1_the_process_asks_gh_and_prints_four_lines(repo, stub_gh, locale):
    repo.commit()
    log = stub_gh(json.dumps([live_status()]))
    proc = run_tool(repo, env={"LC_ALL": locale, "PYTHONIOENCODING": "ascii"})
    assert proc.returncode == 0, proc.stderr
    got = Run(proc.stdout.decode("utf-8"))
    assert (got.plan, got.green) == ("reuse", repo.base)
    path = f"repos/monocsp/remote_ci_monitor/commits/{repo.base}/statuses?per_page=100"
    assert log.read_text() == repr((["api", path], "token-of-the-caller")) + "\n"


def test_cq1_the_tool_works_as_a_single_file_copied_elsewhere(repo, stub_gh, tmp_path):
    """스크립트는 PR 의 도구가 아니라 origin/dev 의 도구를 임시 폴더에 꺼내 쓴다. PR 이 자기를
    판정하지 못하게 하려는 것이라, 체크아웃의 도구가 무엇이든 답이 같아야 한다."""
    repo.commit({"tools/ci_plan.py": "print('plan=reuse')\n", "tools/json.py": "1 / 0\n"})
    before = repo.git("rev-parse", "HEAD")
    repo.commit()
    away = tmp_path / "away"
    away.mkdir()
    (away / "plan.py").write_bytes(TOOL.read_bytes())
    stub_gh(json.dumps([live_status()]))
    proc = run_tool(repo, "--repo", str(repo.path), tool=away / "plan.py", cwd=away)
    got = Run(proc.stdout.decode("utf-8"))
    assert (got.plan, got.green) == ("reuse", before), proc.stderr
    assert sorted(path.name for path in away.iterdir()) == ["plan.py"]


@pytest.mark.parametrize(
    ("mode", "words"),
    [
        ("exit gh: Not Found (HTTP 404)", "GitHub 이 거절했다(HTTP 404)"),
        ("exit gh: Bad credentials (HTTP 401)", "GitHub 이 거절했다(HTTP 401)"),
        ("exit gh: Server Error (HTTP 502)", "GitHub 이 답하지 않았다(HTTP 502)"),
        ("exit error connecting to api.github.com", "GitHub 이 답하지 않았다"),
        ("", "읽을 수 없다"),
        ("<html>oops</html>", "읽을 수 없다"),
        ("[" * 100000, "읽을 수 없다"),
        ('[{"state":"success"', "읽을 수 없다"),
    ],
    ids=["404", "401", "502", "network", "empty", "html", "deep", "cut"],
)
def test_cq7_the_process_says_full_when_gh_does_not_answer(repo, stub_gh, mode, words):
    repo.commit()
    stub_gh(mode)
    proc = run_tool(repo)
    assert proc.returncode == 0, proc.stderr
    got = Run(proc.stdout.decode("utf-8"))
    assert got.plan == "full"
    assert words in got.reason


def test_cq7_gh_that_hangs_is_full(repo, plan, stub_gh, monkeypatch):
    repo.commit()
    stub_gh("hang")
    monkeypatch.setattr(cp, "GH_TIMEOUT", 0.3)
    got = plan(None)
    assert got.plan == "full"
    assert "답하지 않았다" in got.reason


def test_cq7_gh_that_is_not_installed_is_full(repo, tmp_path):
    repo.commit()
    only_git = tmp_path / "only-git"
    only_git.mkdir()
    real = subprocess.run(["which", "git"], capture_output=True, text=True, check=True)
    (only_git / "git").symlink_to(real.stdout.strip())
    proc = run_tool(repo, env={"PATH": str(only_git)})
    got = Run(proc.stdout.decode("utf-8"))
    assert got.plan == "full"
    assert "gh" in got.reason


# ── M16 PR2 · 토큰 없는 읽기의 깃발(LC30 · LC34) ─────────────────────────────


def test_lc30_anonymous_is_a_flag_that_is_off_by_default():
    """빨강. 깃발은 꺼져 있는 것이 기본이다 — 모르는 깃발이면 `parse` 가 2 로 끝난다."""
    assert cp.parse([]).anonymous is False
    assert cp.parse(["--anonymous"]).anonymous is True
    assert "--anonymous" in cp._parser().format_help()


def test_lc34_without_the_flag_the_process_reads_through_gh(repo, stub_gh, tmp_path):
    """잠금. 깃발 없이 부르면 `gh api` 로 읽는다 — 호출자의 토큰으로, 한 번만. 공개 주소로 가는 길이
    있더라도(도구 사본의 `PUBLIC_API` 를 닫힌 포트로 바꿔 둔다) 그 길은 타지 않는다."""
    away = tmp_path / "away"
    away.mkdir()
    text = TOOL.read_text(encoding="utf-8")
    closed = text.replace(
        'PUBLIC_API = "https://api.github.com"', 'PUBLIC_API = "http://127.0.0.1:1"'
    )
    (away / "plan.py").write_text(closed, encoding="utf-8")
    repo.commit()
    log = stub_gh(json.dumps([live_status()]))
    proc = run_tool(repo, tool=away / "plan.py")
    assert proc.returncode == 0, proc.stderr
    got = Run(proc.stdout.decode("utf-8"))
    assert (got.plan, got.green) == ("reuse", repo.base)
    path = f"repos/monocsp/remote_ci_monitor/commits/{repo.base}/statuses?per_page=100"
    assert log.read_text() == repr((["api", path], "token-of-the-caller")) + "\n"
