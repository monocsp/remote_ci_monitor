"""`scripts/ci/rcm-ci.sh` 의 Linux 길 (M16 PR1 · 시나리오 LC 행).

명세는 `docs/m16-workplan.md` §4.3 · §7.1. 스크립트를 통째로 `/bin/bash` 로 돌리는 틀은
`tests/test_rcm_ci_script.py` 의 것을 그대로 가져다 쓴다(그 파일은 한 줄도 안 건드린다).

Linux 길은 `uname -s` 가 `Linux` 이고 `RCM_CI_PYTHON` 이 비었을 때다. 시험 호스트가 맥이어도
도는 법:
`uname` 을 대역으로 두고, PATH 를 대역 폴더와 「줄인 시스템 폴더」 둘로만 만든다 — 호스트의
`/usr/bin` 에 있는 `cc` · `git` · `node` 가 보이면 「도구가 없다」를 만들 수 없기 때문이다.
줄인 폴더의 `env` 는 `/usr/bin/env` 로의 심볼릭 링크다(스크립트는 이름이 아니라 같은 파일인지를
견준다 — 결정 A1).

"빨강"은 구현 전에 이 행의 이유로 실패하는 시험, "잠금"은 이미 초록이어야 하는 보존 시험이다.
"""

from __future__ import annotations

import ast
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from test_rcm_ci_script import (
    DOCS,
    FULL,
    MUTCHECK,
    PENDING,
    PREPARE,
    PYTEST,
    PYTEST_STUB,
    PYTHON,
    REUSE,
    RUST_SKIPPED,
    SCRIPT,
    SECRETS,
    SINCE,
    STUB_HEAD,
    VENV_PYTHON,
    Checkout,
    Result,
    put,
    rust_auto,
    template,  # noqa: F401 — 픽스처
)
from test_rcm_ci_script import ci as ci  # noqa: F401 — 픽스처

pytestmark = pytest.mark.skipif(
    not Path("/bin/bash").exists() or shutil.which("git") is None, reason="needs /bin/bash and git"
)

ROOT = Path(__file__).resolve().parent.parent
GIT = shutil.which("git")

#: 줄인 시스템 폴더에 넣는 기본 명령 — 스크립트와 대역이 부르는 것만.
#: `uname` · `node` · `cc` · `gh` 는 없다
BASICS = (
    "cat cp mv rm mkdir mktemp sleep pgrep cmp tr grep sed wc head tail dirname basename "
    "chmod awk sort ls ln touch env"
).split()

PLANS = ("reuse", "docs", "full")
STEPS = {"reuse": REUSE, "docs": DOCS, "full": FULL}

# ── 대역 ──────────────────────────────────────────────────────────────

UMASK_LINE = 'umask >> "$STUB_LOG.umask"\n'
TMPDIR_LINE = 'printf \'%s\\n\' "$TMPDIR" >> "$STUB_LOG.tmpdir"; '
LOOKUP_ONLY = "#!/bin/bash\nexit 0\n"
#: 잡 임시 폴더를 적고 원래 `gh` 대역으로 넘긴다 — 스크립트가 첫 단계에서 멈춰도 `Checkout.run` 이
#: 임시 폴더 하나를 찾을 수 있게 한다(그렇지 않으면 빨간 시험이 어서션이 아니라 틀에서 죽는다)
GH_LOGGING = """#!/bin/bash
printf '%s\\n' "$TMPDIR" >> "$STUB_LOG.tmpdir"
exec "$STUB_REAL_PYTHON" -I -S "$STUB_BIN/gh.py" "$@"
"""


def probe_stub(
    trigger: str, answer: str, rest: str, *, status: int = 0, umask: bool = False
) -> str:
    """판을 묻는 호출에만 답하고(단계로 적지 않는다) 나머지는 `rest` 로 넘기는 대역."""
    if umask:
        rest = rest.replace(STUB_HEAD, STUB_HEAD + UMASK_LINE, 1)
    say = f"printf '%s\\n' {shlex.quote(answer)}"
    return (
        f'#!/bin/bash\ncase "$*" in {trigger}) {TMPDIR_LINE}{say}; exit {status} ;; esac\n' + rest
    )


def write_tools(
    ci: Checkout,
    *,
    py311: str = "3.11.9",
    py314: str = "3.14.0",
    node: str = "v22.11.0",
    gitleaks: str = "8.21.2",
    umask: bool = False,
) -> None:
    """판을 답하는 대역 인터프리터 · node · gitleaks 와, 찾기만 하는 cargo · cc · google-chrome."""
    for name, version in (("python3.11", py311), ("python3.14", py314)):
        put(
            ci.bin / name,
            probe_stub("*sys.version_info*", version, PYTHON, umask=umask),
            executable=True,
        )
    put(ci.bin / "node", probe_stub("--version", node, STUB_HEAD, umask=umask), executable=True)
    put(
        ci.bin / "gitleaks",
        probe_stub("version", gitleaks, STUB_HEAD, umask=umask),
        executable=True,
    )
    for name in ("cargo", "cc", "google-chrome"):
        put(ci.bin / name, LOOKUP_ONLY, executable=True)


def plant_uname(folder: Path, kind: str) -> None:
    """`Linux` · `Darwin` 을 답하는 `uname` 대역. `failing` 은 아무 말 없이 1 로 끝난다."""
    body = {"Linux": "echo Linux", "Darwin": "echo Darwin", "failing": "exit 1"}[kind]
    put(folder / "uname", f"#!/bin/bash\n{body}\n", executable=True)


def make_sysdir(work: Path, *, with_git: bool = True, name: str = "sys") -> Path:
    """줄인 시스템 폴더. 이름들은 호스트의 것으로 가는 링크이고 `git` 만 두 줄 껍데기다."""
    folder = work / name
    folder.mkdir()
    (folder / "bash").symlink_to("/bin/bash")
    for tool in BASICS:
        found = shutil.which(tool)
        if found:
            (folder / tool).symlink_to(found)
    if with_git:
        put(folder / "git", f'#!/bin/bash\nexec {GIT} "$@"\n', executable=True)
    # `date` 는 단계마다 불린다 — 대역이 하나도 안 불린 실행(구현 전의 시운전 판 따위)에서도
    # 잡 임시 폴더가 한 번은 적히게 한다. 임시 폴더가 정해지기 전(`TMPDIR` 가 비었을 때)에는
    # 적지 않는다
    real_date = shutil.which("date")
    put(
        folder / "date",
        '#!/bin/bash\n[ -z "${TMPDIR:-}" ] || printf \'%s\\n\' "$TMPDIR" >> "$STUB_LOG.tmpdir"\n'
        f'exec {real_date} "$@"\n',
        executable=True,
    )
    return folder


def linux_path(ci: Checkout, *, with_git: bool = True, **versions) -> Path:
    """이 실행을 Linux 길로 만든다. 줄인 시스템 폴더를 돌려준다."""
    ci.env["RCM_CI_PYTHON"] = ""
    ci.env["RCM_CI_SMOKE_PYTHON"] = ""
    # 구현 전에는 Linux 길이 없어 호스트의 진짜 파이썬이 venv 를 만든다 — 망으로 나가지 않게
    ci.env["PIP_NO_INDEX"] = "1"
    ci.env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    plant_uname(ci.bin, "Linux")
    put(ci.bin / "gh", GH_LOGGING, executable=True)
    write_tools(ci, **versions)
    sysdir = make_sysdir(ci.repo.parent, with_git=with_git)
    ci.env["PATH"] = f"{ci.bin}:{sysdir}"
    return sysdir


def mac_path(ci: Checkout, uname: str = "Darwin") -> None:
    """대역 `RCM_CI_PYTHON` 을 그대로 둔 Mac 길 — `uname` 만 정한다."""
    plant_uname(ci.bin, uname)
    put(ci.bin / "gh", GH_LOGGING, executable=True)


def drop(ci: Checkout, tool: str) -> None:
    """도구 하나를 이 머신에서 없앤다 — `chrome` 은 네 이름 모두."""
    names = {"chrome": ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]}
    for name in names.get(tool, [tool]):
        (ci.bin / name).unlink(missing_ok=True)


def tool_items(result: Result) -> list[str]:
    """`::rcm::summary::cannot run rcm-ci here: …` 의 항목들. 그 줄이 하나가 아니면 빨갛다."""
    mark = "cannot run rcm-ci here: "
    lines = [s for s in result.summaries if s.startswith(mark)]
    assert len(lines) == 1, result.summaries
    return lines[0].removeprefix(mark).split(", ")


def marker_lines(result: Result) -> list[str]:
    return result.output.split("\n")


def assert_tools_75(result: Result, *items: str) -> None:
    assert result.code == 75, result.output
    assert "::rcm::fail::tools" in marker_lines(result)
    got = tool_items(result)
    for item in items:
        assert item in got, (item, got)
    assert not [s for s in result.statuses if s["state"] == "success"]


def the_normal_end(ci: Checkout, plan: str, result: Result) -> None:
    """도구 하나가 없어도 이 계획이 필요로 하지 않으면 오늘처럼 초록으로 끝난다."""
    assert result.code == 0, result.output
    steps = result.steps_without_the_plan if plan == "full" else result.steps
    assert steps == STEPS[plan]
    assert result.posts[0] == PENDING and result.posts[-1][0] == "success"
    assert "::rcm::fail::tools" not in marker_lines(result)


# ── LC21 · 없는 도구는 75, 계획이 필요로 하는 만큼만 ──────────────────────

#: 도구 → 그 도구 없이는 75 인 계획들(§4.3 의 「무엇을 검사하나」)
NEEDS = {
    "python3.11": {"reuse", "docs", "full"},
    "gitleaks": {"reuse", "docs", "full"},
    "node": {"docs", "full"},
    "python3.14": {"docs", "full"},
    "cargo": {"full"},
    "chrome": {"full"},
}


@pytest.mark.parametrize(
    ("tool", "plan"), [(t, p) for t in NEEDS for p in PLANS], ids=lambda x: str(x)
)
def test_lc21_a_missing_tool_ends_75_and_names_it(ci: Checkout, tool, plan):
    linux_path(ci)
    drop(ci, tool)
    ci.say(plan)
    result = ci.run()
    if plan in NEEDS[tool]:
        assert_tools_75(result, tool)
        assert result.code != 1
    else:
        the_normal_end(ci, plan, result)


def test_lc21_missing_git_ends_75(ci: Checkout):
    linux_path(ci, with_git=False)
    ci.say("reuse")
    result = ci.run()
    assert result.code == 75, result.output
    assert "::rcm::fail::tools" in marker_lines(result)
    assert "git" in tool_items(result)


def test_lc21_every_missing_tool_of_a_stage_is_named(ci: Checkout):
    # 첫 단계: 틀린 판의 python3.11 과 없는 gitleaks 가 한 줄에 — 검사 순서대로
    linux_path(ci, py311="3.12.3")
    drop(ci, "gitleaks")
    ci.say("full")
    first = ci.run()
    assert first.code == 75, first.output
    assert tool_items(first) == ["python3.11 3.12.3 (needs 3.11.x)", "gitleaks"]
    # 셋째 단계: 시험이 돌기 전 cargo · cc · chrome 이 한 줄에
    ci2_bin = ci.bin
    write_tools(ci)
    for name in ("cargo", "cc"):
        (ci2_bin / name).unlink()
    drop(ci, "chrome")
    ci.say("full")
    third = ci.run()
    assert third.code == 75, third.output
    assert tool_items(third) == ["cargo", "cc", "chrome"]


# ── LC22 · 코드의 실패는 두 길 모두 1 ─────────────────────────────────────


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_lc22_a_red_pytest_is_1_on_both_paths(ci: Checkout, path):
    if path == "linux":
        linux_path(ci)
    else:
        mac_path(ci)
    ci.say("full")
    result = ci.run(fail=PYTEST)
    assert result.code == 1, result.output
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]
    assert "::rcm::fail::tools" not in marker_lines(result)


# ── LC23 · umask ───────────────────────────────────────────────────────


def record_umask_in_the_venv(ci: Checkout) -> None:
    """venv 안의 pytest · python 도 umask 를 적는다(`.venv/bin` 으로 복사되는 것은 `bin/venv/`)."""
    put(
        ci.bin / "venv" / "pytest",
        PYTEST_STUB.replace(STUB_HEAD, STUB_HEAD + UMASK_LINE, 1),
        executable=True,
    )
    put(
        ci.bin / "venv" / "python",
        VENV_PYTHON.replace(STUB_HEAD, STUB_HEAD + UMASK_LINE, 1),
        executable=True,
    )


@pytest.mark.parametrize(("path", "expected"), [("linux", "0022"), ("mac", "0002")])
def test_lc23_umask_is_022_only_on_the_linux_path(ci: Checkout, path, expected):
    if path == "linux":
        linux_path(ci, umask=True)
    else:
        mac_path(ci)
        for name in ("node", "gitleaks"):
            put(ci.bin / name, STUB_HEAD + UMASK_LINE, executable=True)
    record_umask_in_the_venv(ci)
    ci.say("full")
    wrapper = ci.repo.parent / "umask-0002.sh"
    put(wrapper, f"umask 0002\nexec /bin/bash {shlex.quote(str(SCRIPT))}\n")
    result = ci.run(script=wrapper)
    assert result.code == 0, result.output
    file = ci.repo.parent / "calls.umask"
    seen = file.read_text().split() if file.exists() else []
    # 시험이 띄우는 자식 넷(pytest · python · node · gitleaks)이 모두 적었다
    assert len(seen) >= 4, seen
    assert set(seen) == {expected}, seen


# ── LC24 · LC25 · LC26 · 인터프리터 ───────────────────────────────────────


def test_lc24_interpreters_come_from_path_by_name(ci: Checkout):
    linux_path(ci)
    ci.say("full")
    result = ci.run()
    assert result.code == 0, result.output
    assert result.steps_without_the_plan == FULL
    lines = marker_lines(result)
    assert lines.count(f"rcm-ci: python3.11 from PATH: {ci.bin}/python3.11 (3.11.9)") == 1
    assert lines.count(f"rcm-ci: python3.14 from PATH: {ci.bin}/python3.14 (3.14.0)") == 1
    assert "/opt/homebrew" not in "\n".join(result.log) + result.output


def test_lc25_a_given_interpreter_is_never_replaced(ci: Checkout):
    linux_path(ci)
    ci.env["RCM_CI_PYTHON"] = str(ci.bin / "no-such-python")
    put(
        ci.bin / "python3.11",
        '#!/bin/bash\nprintf x >> "$STUB_LOG.py311"\nexit 0\n',
        executable=True,
    )
    ci.say("full")
    result = ci.run()
    assert result.code == 1, result.output
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at venv")]
    assert " from PATH: " not in result.output
    assert "::rcm::fail::tools" not in marker_lines(result)
    assert not (ci.repo.parent / "calls.py311").exists()


@pytest.mark.parametrize(
    ("case", "plan", "kwargs", "item"),
    [
        ("python3.11", "reuse", {"py311": "3.12.3"}, "python3.11 3.12.3 (needs 3.11.x)"),
        ("python3.14", "docs", {"py314": "3.13.1"}, "python3.14 3.13.1 (needs 3.14.x)"),
    ],
)
def test_lc26_the_wrong_python_minor_is_75(ci: Checkout, case, plan, kwargs, item):
    linux_path(ci, **kwargs)
    ci.say(plan)
    result = ci.run()
    assert_tools_75(result, item)
    if case == "python3.11":
        assert not [s for s in result.steps if "-m venv" in s]  # 3.12 로 대신 돌지 않는다


# ── LC33 · LC39 · Mac 길은 오늘 그대로 ───────────────────────────────────

UNAMES = ["Darwin", "Linux", "failing"]


def mac_expectation(ci: Checkout, case: str) -> tuple[list[str], list[tuple[str, str]], int]:
    """오늘의 스크립트가 내는 단계 · 상태 · 종료 코드."""
    green = ci.green
    if case == "reuse":
        text = f"same files as {green['reuse'][:8]} · full {SINCE} · rcm job 77"
        return REUSE, [PENDING, ("success", text)], 0
    if case == "docs":
        text = f"documents only since {green['docs'][:8]} · full {SINCE} · rcm job 77"
        return DOCS, [PENDING, ("success", text)], 0
    if case == "full-red":
        return FULL, [PENDING, ("failure", "rcm job 77 failed at secrets")], 1
    if case == "full-trial":
        return FULL, [], 0
    if case == "full-rust-skipped":
        return FULL, [PENDING, RUST_SKIPPED], 0
    return FULL, [PENDING, ("success", "rcm job 77 passed")], 0


@pytest.mark.parametrize("uname", UNAMES)
@pytest.mark.parametrize(
    "case", ["reuse", "docs", "full", "full-red", "full-trial", "full-rust-skipped"]
)
def test_lc33_the_mac_path_posts_todays_bytes(ci: Checkout, uname, case):
    mac_path(ci, uname)
    steps, posts, code = mac_expectation(ci, case)
    fail = ""
    if case == "reuse" or case == "docs":
        ci.say(case)
    elif case == "full-rust-skipped":
        rust_auto(ci)
    else:
        ci.say("full")
    if case == "full-red":
        fail = SECRETS
    if case == "full-trial":
        ci.env["RCM_TRIAL"] = "1"
    result = ci.run(fail=fail)
    assert result.code == code, result.output
    got = result.steps if case in ("reuse", "docs") else result.steps_without_the_plan
    assert got == steps
    assert result.posts == posts
    for new in ("::rcm::fail::tools", " from PATH: ", "rcm-ci preflight"):
        assert new not in result.output


@pytest.mark.parametrize("uname", ["Darwin", "failing"])
def test_lc33_lc39_no_python_given_is_still_the_mac_path_unless_uname_says_linux(
    ci: Checkout, uname
):
    mac_path(ci, uname)
    ci.env["RCM_CI_PYTHON"] = ""
    ci.env["RCM_CI_SMOKE_PYTHON"] = ""
    ci.env["PIP_NO_INDEX"] = "1"
    sysdir = make_sysdir(ci.repo.parent)
    ci.env["PATH"] = f"{ci.bin}:{sysdir}"
    (ci.bin / "gitleaks").unlink()  # 잘못 Linux 길로 들어가면 75 가 된다
    put(ci.repo / ".venv", "")  # `venv` 단계를 어느 호스트에서나 확실히 1 로 만든다
    ci.say("full")
    result = ci.run()
    assert result.code == 1, result.output
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at venv")]
    assert "::rcm::fail::tools" not in marker_lines(result)
    assert " from PATH: " not in result.output


@pytest.mark.parametrize("python", ["given", "empty"])
@pytest.mark.parametrize("uname", ["Darwin", "failing"])
def test_lc39_a_missing_tool_on_the_mac_path_is_1(ci: Checkout, uname, python):
    """`node` 가 없는 맥 길은 도구 검사 없이 그 단계가 1 로 빨개진다.

    `python=given`: `RCM_CI_PYTHON` 을 받았으니 `uname` 이 무엇이든 맥 길이다. 이 칸이 보이는 것은
    「준 값이 있으면 도구 검사를 하지 않는다」까지이고, `uname` 이 실패한 기기라는 점은
    가리지 못한다.
    `python=empty`: 값이 없어 `uname` 만이 길을 가른다. `uname` 이 Darwin 이거나 실패하면
    맥 길이어야 하므로 75 가 아니라 기본 인터프리터가 없는 `venv` 에서 1 이다.
    그 인터프리터는 대역으로 바꿀 수 없어(계획서 A8) `node` 까지는 못 가고 `venv` 까지만 본다.
    잘못 Linux 길을 타면 `node` 가 없어 75 가 된다."""
    mac_path(ci, uname)
    ci.env["PATH"] = f"{ci.bin}:{make_sysdir(ci.repo.parent)}"
    (ci.bin / "node").unlink()
    failed_at = "node"
    if python == "empty":
        ci.env["RCM_CI_PYTHON"] = ""
        ci.env["RCM_CI_SMOKE_PYTHON"] = ""
        ci.env["PIP_NO_INDEX"] = "1"
        put(ci.repo / ".venv", "")  # `venv` 단계를 어느 호스트에서나 확실히 1 로 만든다
        failed_at = "venv"
    ci.say("docs")
    result = ci.run()
    assert result.code == 1, result.output
    assert result.code != 75
    assert result.posts[-1] == ("failure", f"rcm job 77 failed at {failed_at}")
    assert "::rcm::fail::tools" not in marker_lines(result)
    assert " from PATH: " not in result.output


# ── LC44 · LC45 · --preflight ─────────────────────────────────────────

#: 이 순서가 스크립트의 검사 순서다
PREFLIGHT_ORDER = [
    "python3.11",
    "git",
    "gitleaks",
    "env",
    "node",
    "python3.14",
    "cargo",
    "cc",
    "chrome",
]
VERSIONED = {
    "python3.11": "3.11.9",
    "python3.14": "3.14.0",
    "node": "22.11.0",
    "gitleaks": "8.21.2",
}
ANSWERS = {"python3.11": "3.11.9", "python3.14": "3.14.0", "node": "v22.11.0", "gitleaks": "8.21.2"}


class Preflight:
    """체크아웃 밖(빈 폴더)에서 `rcm-ci.sh --preflight` 를 돌리는 작은 방."""

    def __init__(self, root: Path):
        self.root = root
        self.bin = root / "bin"
        self.cwd = root / "empty"
        self.home = root / "home"
        for folder in (self.bin, self.cwd, self.home):
            folder.mkdir()
        self.calls = root / "calls"  # git · gh · mktemp 가 불리면 여기에 적힌다
        self.probes = root / "probes"
        self.sysdir = root / "sys"
        self.sysdir.mkdir()
        (self.sysdir / "bash").symlink_to("/bin/bash")
        found = shutil.which("env")
        assert found
        (self.sysdir / "env").symlink_to(found)
        for name in ("git", "gh", "mktemp"):
            put(
                self.bin / name,
                f'#!/bin/bash\necho {name} >> "{self.calls}"\nexit 1\n',
                executable=True,
            )
        self.install(uname="Linux")

    def install(self, *, uname: str, answers: dict[str, str] | None = None) -> None:
        plant_uname(self.bin, uname)
        said = {**ANSWERS, **(answers or {})}
        probe = {
            "python3.11": "*sys.version_info*",
            "python3.14": "*sys.version_info*",
            "node": "--version",
            "gitleaks": "version",
        }
        for name, trigger in probe.items():
            body = (
                "#!/bin/bash\n"
                f'echo "$*" >> "{self.probes}.{name}"\n'
                f'case "$*" in {trigger}) '
                f"printf '%s\\n' {shlex.quote(said[name])}; exit 0 ;; esac\n"
                "exit 0\n"
            )
            put(self.bin / name, body, executable=True)
        for name in ("cargo", "cc", "google-chrome"):
            put(self.bin / name, LOOKUP_ONLY, executable=True)

    def run(
        self,
        *,
        extra_env: dict[str, str] | None = None,
        args: tuple[str, ...] = ("--preflight",),
        unset: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess:
        """`args` 가 비면 잡처럼 인자 없이 돈다. `unset` 의 이름은 환경에서 뺀다."""
        env = {
            "PATH": f"{self.bin}:{self.sysdir}",
            "HOME": str(self.home),
            "LANG": "en_US.UTF-8",
            "PIP_NO_INDEX": "1",
            **(extra_env or {}),
        }
        for name in unset:
            env.pop(name, None)
        return subprocess.run(
            ["/bin/bash", str(SCRIPT), *args],
            cwd=self.cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def called(self) -> list[str]:
        return self.calls.read_text().split() if self.calls.exists() else []


@pytest.fixture
def pf(tmp_path: Path) -> Preflight:
    return Preflight(tmp_path)


def preflight_lines(pf: Preflight, proc) -> list[str]:
    return [x for x in proc.stdout.split("\n") if x]


def where(pf: Preflight, name: str) -> str:
    """도구가 PATH 에서 찾아지는 경로 — `env` 만 줄인 시스템 폴더에 있다."""
    if name == "env":
        return str(pf.sysdir / "env")
    return str(pf.bin / ("google-chrome" if name == "chrome" else name))


def ok_line(pf: Preflight, name: str) -> str:
    version = f" {VERSIONED[name]}" if name in VERSIONED else ""
    return f"rcm-ci preflight: {name} ok {where(pf, name)}{version}"


def test_lc44_preflight_with_everything_present_is_nine_ok_lines(pf: Preflight):
    proc = pf.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert preflight_lines(pf, proc) == [ok_line(pf, n) for n in PREFLIGHT_ORDER]
    assert not any("::rcm::" in x for x in proc.stdout.split("\n"))
    assert pf.called() == []  # git · gh · mktemp 어느 것도 부르지 않았다
    # 판은 이 세 꼴로만 묻는다: python `-I -c <코드>`, node `--version`, gitleaks `version`
    asked = lambda n: Path(f"{pf.probes}.{n}").read_text().splitlines()  # noqa: E731
    assert [x.startswith("-I -c ") for x in asked("python3.11")] == [True]
    assert asked("node") == ["--version"] and asked("gitleaks") == ["version"]


@pytest.mark.parametrize("tool", PREFLIGHT_ORDER)
def test_lc44_preflight_names_the_one_missing_tool(pf: Preflight, tool):
    if tool == "git":
        # 줄인 폴더에는 git 이 없다 — 대역 폴더의 로그용 git 이 이 시험의 「있는 git」이다
        (pf.bin / "git").unlink()
    elif tool == "env":
        (pf.sysdir / "env").unlink()
    elif tool == "chrome":
        (pf.bin / "google-chrome").unlink()
    else:
        (pf.bin / tool).unlink()
    proc = pf.run()
    assert proc.returncode == 75, proc.stdout + proc.stderr
    assert pf.called() == []  # 도구가 빠져도 git · gh · mktemp 는 부르지 않는다
    lines = preflight_lines(pf, proc)
    assert len(lines) == 9
    for name, line in zip(PREFLIGHT_ORDER, lines, strict=True):
        if name == tool:
            assert line == f"rcm-ci preflight: {name} missing"
        elif name == "git":
            assert line.startswith("rcm-ci preflight: git ok ")
        else:
            assert line == ok_line(pf, name)


@pytest.mark.parametrize(
    ("name", "answers", "tail"),
    [
        ("python3.11", {"python3.11": "3.12.3"}, "3.12.3 (needs 3.11.x)"),
        ("node", {"node": "v20.11.1"}, "20.11.1 (needs 22.x)"),
        ("gitleaks", {"gitleaks": "8.18.4"}, "8.18.4 (needs 8.19+)"),
    ],
)
def test_lc44_preflight_says_the_found_and_the_needed_version(pf: Preflight, name, answers, tail):
    pf.install(uname="Linux", answers=answers)
    proc = pf.run()
    assert proc.returncode == 75, proc.stdout + proc.stderr
    lines = preflight_lines(pf, proc)
    assert f"rcm-ci preflight: {name} missing {where(pf, name)} {tail}" in lines
    assert sum(" ok " in x for x in lines) == 8 and len(lines) == 9
    assert pf.called() == []


def test_lc44_preflight_still_checks_when_an_interpreter_is_given(pf: Preflight):
    proc = pf.run(extra_env={"RCM_CI_PYTHON": str(pf.bin / "python3.11")})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert preflight_lines(pf, proc) == [ok_line(pf, n) for n in PREFLIGHT_ORDER]
    pf.install(uname="Linux", answers={"python3.11": "3.12.3"})
    proc = pf.run(extra_env={"RCM_CI_PYTHON": "/no/such/python"})
    assert proc.returncode == 75, proc.stdout + proc.stderr  # 그 값이 아니라 PATH 의 것을 본다


def smoke_stub(pf: Preflight, answer: str) -> Path:
    """`RCM_CI_SMOKE_PYTHON` 으로 줄 절대 경로의 대역 — PATH 의 python3.14 와 다른 파일이다."""
    folder = pf.root / "given"
    folder.mkdir(exist_ok=True)
    path = folder / "python-given"
    put(
        path,
        "#!/bin/bash\n"
        f"case \"$*\" in *sys.version_info*) printf '%s\\n' {shlex.quote(answer)}; exit 0 ;; esac\n"
        "exit 0\n",
        executable=True,
    )
    return path


def test_lc44_preflight_asks_the_given_smoke_interpreter_like_the_job(pf: Preflight):
    # E34 — 잡은 RCM_CI_SMOKE_PYTHON 이 있으면 그 값을 python3.14 로 검사한다.
    # 점검도 같은 명령을 묻는다
    given = smoke_stub(pf, "3.13.1")
    proc = pf.run(extra_env={"RCM_CI_SMOKE_PYTHON": str(given)})
    assert proc.returncode == 75, proc.stdout + proc.stderr
    lines = preflight_lines(pf, proc)
    assert f"rcm-ci preflight: python3.14 missing {given} 3.13.1 (needs 3.14.x)" in lines
    assert len(lines) == 9 and sum(" ok " in x for x in lines) == 8
    assert pf.called() == []


def test_lc44_preflight_accepts_a_given_smoke_interpreter_that_path_lacks(pf: Preflight):
    (pf.bin / "python3.14").unlink()  # PATH 에는 python3.14 가 없다
    given = smoke_stub(pf, "3.14.2")
    proc = pf.run(extra_env={"RCM_CI_SMOKE_PYTHON": str(given)})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = preflight_lines(pf, proc)
    assert f"rcm-ci preflight: python3.14 ok {given} 3.14.2" in lines
    assert len(lines) == 9 and sum(" ok " in x for x in lines) == 9
    # 비었으면 PATH 의 python3.14 를 묻는다 — 거기엔 없다
    proc = pf.run(extra_env={"RCM_CI_SMOKE_PYTHON": ""})
    assert proc.returncode == 75, proc.stdout + proc.stderr
    assert "rcm-ci preflight: python3.14 missing" in preflight_lines(pf, proc)


#: HOME 이 없는 환경 — 안 놓였거나(None) 비었다("")
HOMES = [None, ""]


def without_home(pf: Preflight, home, **kwargs) -> subprocess.CompletedProcess:
    if home is None:
        return pf.run(unset=("HOME",), **kwargs)
    return pf.run(extra_env={"HOME": home}, **kwargs)


@pytest.mark.parametrize("home", HOMES, ids=["unset", "empty"])
def test_lc44_preflight_without_home_is_75(pf: Preflight, home):
    # C3 — 기기의 문제는 1 이 아니라 75 다. HOME 이 없으면 ~/.local/bin 을 못 두므로
    # 다른 도구를 보기 전에 멈춘다
    proc = without_home(pf, home)
    assert proc.returncode == 75, proc.stdout + proc.stderr
    assert proc.stdout == "rcm-ci preflight: HOME missing\n"
    assert "unbound variable" not in proc.stderr
    assert pf.called() == []


@pytest.mark.parametrize("home", HOMES, ids=["unset", "empty"])
def test_lc21_a_job_without_home_is_75(pf: Preflight, home):
    # C3 — 잡도 같다: 인자 없이 도는 Linux 길은 HOME 이 없으면 75, 요약은 HOME 을 말한다
    proc = without_home(pf, home, args=())
    assert proc.returncode == 75, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [
        "::rcm::fail::tools",
        "::rcm::summary::cannot run rcm-ci here: HOME",
    ]
    assert "unbound variable" not in proc.stderr
    assert pf.called() == []  # git · gh · mktemp 어느 것도 부르기 전이다


@pytest.mark.parametrize("uname", ["Darwin", "failing"])
def test_lc45_preflight_on_the_build_machine_path(pf: Preflight, uname):
    for entry in pf.bin.iterdir():
        if entry.name != "uname":
            entry.unlink()
    plant_uname(pf.bin, uname)
    proc = pf.run()
    assert proc.stdout == "rcm-ci preflight: build machine path: nothing to check here\n"
    assert proc.returncode == 0, proc.stderr


# ── LC46 · LC47 · Chrome ───────────────────────────────────────────────


def record_chrome(ci: Checkout) -> None:
    put(
        ci.bin / "venv" / "pytest",
        PYTEST_STUB.replace(
            STUB_HEAD,
            STUB_HEAD + 'printf \'%s\\n\' "${RCM_CHROME-unset}" >> "$STUB_LOG.chrome"\n',
            1,
        ),
        executable=True,
    )


def recorded_chrome(ci: Checkout) -> list[str]:
    file = ci.repo.parent / "calls.chrome"
    return file.read_text().split() if file.exists() else []


def test_lc46_chrome_is_found_by_name_and_exported(ci: Checkout):
    linux_path(ci)
    record_chrome(ci)
    ci.say("full")
    result = ci.run()
    assert result.code == 0, result.output
    assert set(recorded_chrome(ci)) == {str(ci.bin / "google-chrome")}
    assert f"rcm-ci: chrome from PATH: {ci.bin}/google-chrome" in marker_lines(result)


def test_lc46_the_later_names_are_found_too(ci: Checkout):
    linux_path(ci)
    record_chrome(ci)
    drop(ci, "chrome")
    put(ci.bin / "chromium", LOOKUP_ONLY, executable=True)
    ci.say("full")
    result = ci.run()
    assert result.code == 0, result.output
    assert set(recorded_chrome(ci)) == {str(ci.bin / "chromium")}


def test_lc46_none_of_the_four_names_is_75_on_a_full_run(ci: Checkout):
    linux_path(ci)
    record_chrome(ci)
    drop(ci, "chrome")
    ci.say("full")
    result = ci.run()
    assert_tools_75(result, "chrome")
    assert recorded_chrome(ci) == []


def test_lc46_a_docs_run_does_not_need_chrome(ci: Checkout):
    linux_path(ci)
    drop(ci, "chrome")
    ci.say("docs")
    result = ci.run()
    assert result.code == 0, result.output
    assert result.steps == DOCS


def test_lc47_the_chrome_names_are_the_browser_tests_names():
    lines = [
        x
        for x in SCRIPT.read_text(encoding="utf-8").splitlines()
        if re.match(r"^CHROME_NAMES=\(", x)
    ]
    assert len(lines) == 1, lines
    match = re.fullmatch(r"CHROME_NAMES=\((.*)\)", lines[0])
    assert match, lines[0]
    script_names = match.group(1).split()
    tree = ast.parse((ROOT / "tests" / "test_web_browser.py").read_text(encoding="utf-8"))
    (value,) = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "CHROME_NAMES" for t in node.targets)
    ]
    assert script_names == list(ast.literal_eval(value))


# ── LC48 · LC49 · 75 가 올리는 것 ──────────────────────────────────────


@pytest.mark.parametrize("where_", ["before", "after"])
def test_lc48_a_tools_75_with_a_token_ends_on_error(ci: Checkout, where_):
    linux_path(ci)
    if where_ == "before":
        ci.say("reuse")
        drop(ci, "gitleaks")
        expected = [("error", "rcm job 77 unavailable at tools")]
    else:
        ci.say("docs")
        drop(ci, "node")
        expected = [PENDING, ("error", "rcm job 77 unavailable at tools")]
    result = ci.run()
    assert result.code == 75, result.output
    assert result.posts == expected
    assert result.statuses[-1]["state"] == "error"
    assert result.statuses[-1]["context"] == "rcm/ci"


def test_lc49_a_tools_75_without_a_token_posts_nothing(ci: Checkout):
    linux_path(ci)
    drop(ci, "gitleaks")
    ci.say("reuse")
    result = ci.run(gh="no-token")
    assert result.code == 75, result.output
    assert result.posts == [] and result.statuses == []
    assert "rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다" in marker_lines(result)


# ── LC6 · LC7 · LC52 · 상태만 올리는 실행 ─────────────────────────────


def status_only(ci: Checkout, path: str) -> None:
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_INPUT_MUTCHECK"] = "only"
    if path == "linux":
        linux_path(ci)
    else:
        mac_path(ci)


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_lc6_a_status_only_run_that_cannot_post_is_75(ci: Checkout, path):
    status_only(ci, path)
    result = ci.run(gh="no-token")
    assert result.code == 75, result.output
    assert result.statuses == []
    assert len([x for x in marker_lines(result) if "cannot post rcm/mutcheck" in x]) == 1
    assert MUTCHECK not in result.steps
    assert not [s for s in result.steps if "-m venv" in s]


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_lc7_a_status_only_run_with_a_token_is_todays(ci: Checkout, path):
    status_only(ci, path)
    result = ci.run()
    assert result.code == 0, result.output
    assert result.steps == [*PREPARE, MUTCHECK]
    assert {s["context"] for s in result.statuses} == {"rcm/mutcheck"}
    assert (result.statuses[-1]["state"], result.statuses[-1]["description"]) == (
        "success",
        "rcm job 77 mutcheck passed",
    )


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_lc52_a_trial_status_only_run_without_a_token_is_still_0(ci: Checkout, path):
    status_only(ci, path)
    ci.env["RCM_TRIAL"] = "1"
    result = ci.run(gh="no-token")
    assert result.code == 0, result.output
    assert result.statuses == []
    assert MUTCHECK in result.steps
    assert "cannot post" not in result.output


# ── LC54 · cargo 는 변이 시험이 돌 때도 ────────────────────────────────


@pytest.mark.parametrize("mode", ["changed", "off", "only"])
def test_lc54_cargo_is_needed_whenever_mutcheck_runs(ci: Checkout, mode):
    linux_path(ci)
    rust_auto(ci)  # Rust 시험은 건너뛴다(dev 끝에 하루 전의 초록이 있다)
    drop(ci, "cargo")
    if mode == "only":
        del ci.env["RCM_CI_MUTCHECK"]
        ci.env["RCM_INPUT_MUTCHECK"] = "only"
        drop(ci, "chrome")
    else:
        ci.env["RCM_CI_MUTCHECK"] = mode
    result = ci.run()
    if mode == "off":
        assert result.code == 0, result.output
        assert "rust skipped" in result.output
    elif mode == "changed":
        assert_tools_75(result, "cargo")
        assert not [s for s in result.steps if "scripts/mutcheck.py" in s]
    else:
        assert_tools_75(result, "cargo", "chrome")
        assert not [s for s in result.steps if "-m venv" in s]
        assert (result.statuses[-1]["context"], result.statuses[-1]["state"]) == (
            "rcm/mutcheck",
            "error",
        )


@pytest.mark.parametrize("missing", ["cargo", "cc"])
def test_lc54_a_mutcheck_only_run_needs_cargo_and_cc(ci: Checkout, missing):
    # 변이 시험만 도는 판은 첫 줄에서 cargo 와 cc 를 본다 — 하나만 없어도 75, 요약은 그것만 말한다
    linux_path(ci)
    drop(ci, missing)
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_INPUT_MUTCHECK"] = "only"
    result = ci.run()
    assert_tools_75(result, missing)
    assert tool_items(result) == [missing]
    assert not [s for s in result.steps if "-m venv" in s]
    assert result.statuses[-1]["context"] == "rcm/mutcheck"


def test_lc54_a_mutcheck_only_run_without_chrome_is_75(ci: Checkout):
    linux_path(ci)
    drop(ci, "chrome")
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_INPUT_MUTCHECK"] = "only"
    result = ci.run()
    assert_tools_75(result, "chrome")
    assert tool_items(result) == ["chrome"]
    assert not [s for s in result.steps if "-m venv" in s]


@pytest.mark.parametrize(
    ("answer", "item"),
    [(None, "node"), ("v20.11.1", "node 20.11.1 (needs 22.x)")],
    ids=["missing", "node20"],
)
def test_lc54_a_mutcheck_only_run_needs_node_22(ci: Checkout, answer, item):
    # E15 — mutcheck.py 에는 node 로 도는 변이가 있다. 기기에 node 22 가 없으면 변이 시험 안에서
    # 1 과 failure 로 죽지 말고 첫 줄에서 75 로 끝나야 한다
    # (기기의 문제를 코드의 문제로 올리지 않는다)
    linux_path(ci, **({"node": answer} if answer else {}))
    if answer is None:
        drop(ci, "node")
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_INPUT_MUTCHECK"] = "only"
    result = ci.run()
    assert_tools_75(result, "node")
    assert tool_items(result) == [item]
    assert not [s for s in result.steps if "-m venv" in s]
    assert MUTCHECK not in result.steps
    assert (result.statuses[-1]["context"], result.statuses[-1]["state"]) == (
        "rcm/mutcheck",
        "error",
    )


# ── LC60 · LC61 · LC62 · LC64 · 판과 순서 ──────────────────────────────


def test_lc60_the_users_bin_comes_before_the_system_path(ci: Checkout):
    linux_path(ci, node="v18.19.1")  # 시스템 쪽 node 는 옛 판
    home = ci.repo.parent / "home"
    mine = home / ".local" / "bin" / "node"
    put(
        mine,
        '#!/bin/bash\ncase "$*" in --version) '
        + TMPDIR_LINE
        + "echo v22.11.0; exit 0 ;; esac\n"
        + STUB_HEAD,
        executable=True,
    )
    ci.say("docs")
    first = ci.run()
    assert first.code == 0, first.output
    assert f"{home}/.local/bin/node --test tests/web/a.test.js tests/web/b.test.js" in first.steps
    assert f"rcm-ci: node from PATH: {home}/.local/bin/node (22.11.0)" in marker_lines(first)
    mine.unlink()
    second = ci.run()
    assert_tools_75(second, "node 18.19.1 (needs 22.x)")


@pytest.mark.parametrize("plan", ["docs", "full"])
@pytest.mark.parametrize(
    ("case", "kwargs", "item"),
    [
        ("node-20", {"node": "v20.11.1"}, "node 20.11.1 (needs 22.x)"),
        ("gitleaks-8.18", {"gitleaks": "8.18.4"}, "gitleaks 8.18.4 (needs 8.19+)"),
        (
            "gitleaks-unreadable",
            {"gitleaks": "gitleaks: unknown build"},
            "gitleaks version unreadable (needs 8.19+)",
        ),
    ],
)
def test_lc61_node_and_gitleaks_versions_are_checked(ci: Checkout, plan, case, kwargs, item):
    linux_path(ci, **kwargs)
    ci.say(plan)
    assert_tools_75(ci.run(), item)


@pytest.mark.parametrize("plan", ["docs", "full"])
@pytest.mark.parametrize(
    "kwargs",
    [
        {"node": "v22.11.0", "gitleaks": "8.21.2"},
        {"node": "v22.0.0", "gitleaks": "8.19.0"},
        {"node": "v22.11.0", "gitleaks": "9.0.0"},
        # 숫자로 견준다 — 글자로 견주면 「8.100」이 「8.19」보다 작다
        {"node": "v22.11.0", "gitleaks": "8.100.0"},
    ],
)
def test_lc61_the_right_versions_pass(ci: Checkout, plan, kwargs):
    linux_path(ci, **kwargs)
    ci.say(plan)
    the_normal_end(ci, plan, ci.run())


def test_lc61_node_23_is_too_new(ci: Checkout):
    linux_path(ci, node="v23.0.0")
    ci.say("docs")
    assert_tools_75(ci.run(), "node 23.0.0 (needs 22.x)")


def test_lc61_on_reuse_node_is_not_looked_at_but_gitleaks_is(ci: Checkout):
    linux_path(ci, node="v20.11.1")
    ci.say("reuse")
    the_normal_end(ci, "reuse", ci.run())
    write_tools(ci, node="v20.11.1", gitleaks="8.18.4")
    ci.say("reuse")
    assert_tools_75(ci.run(), "gitleaks 8.18.4 (needs 8.19+)")


@pytest.mark.parametrize("missing", ["cargo", "cc"])
def test_lc62_cargo_and_cc_are_needed_because_the_rust_tests_run(ci: Checkout, missing):
    # 변이 시험을 끈 판(`off`)에서 Rust 시험이 돌면 cargo 와 cc 는 그 시험 때문에 필요하다 —
    # 변이 시험이 도는 판의 까닭과 따로 본다
    linux_path(ci)
    drop(ci, missing)
    ci.env["RCM_CI_MUTCHECK"] = "off"
    ci.say("full")
    result = ci.run()
    assert "== rust runs" in result.output and "== rust skipped" not in result.output
    assert_tools_75(result, missing)
    assert tool_items(result) == [missing]
    assert PYTEST not in result.steps  # 시험은 돌기 전에 멈췄다


@pytest.mark.parametrize("plan", ["full-rust", "full-mutcheck", "docs", "reuse"])
def test_lc62_cc_is_needed_where_cargo_is(ci: Checkout, plan):
    linux_path(ci)
    drop(ci, "cc")
    if plan == "full-rust":
        ci.say("full")
    elif plan == "full-mutcheck":
        rust_auto(ci)
        ci.env["RCM_CI_MUTCHECK"] = "changed"
    else:
        ci.say(plan)
    result = ci.run()
    if plan.startswith("full"):
        assert_tools_75(result, "cc")
        assert "cargo" not in tool_items(result)
    else:
        the_normal_end(ci, plan, result)


@pytest.mark.parametrize("plan", PLANS)
def test_lc64_a_shadowing_env_is_75_in_every_plan(ci: Checkout, plan):
    linux_path(ci)
    fake = ci.repo.parent / "home" / ".local" / "bin" / "env"
    put(fake, "#!/bin/bash\nexit 0\n", executable=True)
    ci.say(plan)
    assert_tools_75(ci.run(), "env")


# ── LC11 · 토큰이 없는 Linux 기기 ────────────────────────────────────


#: 부른 인자를 그대로 적고 1 로 끝나는 `gh` — 토큰을 못 읽는 기기의 `gh`
GH_ARGV_LOG = (
    "#!/bin/bash\n" + TMPDIR_LINE + "\n" + 'printf \'%s\\n\' "$*" >> "$STUB_LOG.gh"\nexit 1\n'
)


def test_lc11_a_job_on_the_linux_worker_has_no_github_token(ci: Checkout):
    linux_path(ci)
    # 이 시험의 `ci.bin` 사본에서만 `gh` 를 바꾼다 — 부른 인자를 모두 적는다
    put(ci.bin / "gh", GH_ARGV_LOG, executable=True)
    put(
        ci.bin / "venv" / "pytest",
        PYTEST_STUB.replace(STUB_HEAD, STUB_HEAD + 'env > "$STUB_LOG.env"\n', 1),
        executable=True,
    )
    ci.env["RCM_CI_PLAN"] = "full"
    result = ci.run(gh="no-token")
    assert result.code == 0, result.output
    env_file = ci.repo.parent / "calls.env"
    assert env_file.exists()
    names = {line.split("=", 1)[0] for line in env_file.read_text().splitlines() if "=" in line}
    assert "GH_TOKEN" not in names and "GITHUB_TOKEN" not in names
    assert marker_lines(result).count("rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다") == 2
    assert result.posts == [] and result.reads == 0 and result.statuses == []
    assert (ci.repo.parent / "calls.token").read_text() == ""
    # 위의 「올린 것이 없다」는 가짜 gh 가 기록 전에 끝나서 늘 참이다.
    # 진짜 증거는 `gh` 를 부른 인자다
    called = (ci.repo.parent / "calls.gh").read_text(encoding="utf-8").splitlines()
    assert "auth token --user monocsp" in called  # 토큰을 읽으려 했다(이 시험이 비어 있지 않다)
    assert not [line for line in called if not line.startswith("auth token")], called
