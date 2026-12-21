"""문서 잠금 — 네이티브 Windows 의 한 번 설치와 버전 따라가기 (docs/m5y-workplan.md §4.11 · §4.12).

안내가 인용하는 문장은 설치 스크립트와 `worker_install` · `winhop` · `follow` · `winfiles` 에서 읽어
견준다. 코드의 문장이 바뀌면 이 시험이 빨개진다.

- 사용 안내 3절의 「Windows」: 한 번 설치가 손으로 하는 순서보다 먼저 나온다. 해 보지 않은 일은 그
  일을 하는 단계에서 말한다.
- 운영 안내: 앞단과 지킴이, 300초, 쓰지 않는 캐시, 새 오류 문장.
- 릴리스 절 · CHANGELOG · PLAN 의 모듈 목록.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from remote_ci_monitor import follow, winfiles, winhop, worker_install, worker_keeper
from remote_ci_monitor.core import setup as core
from test_docs_m5t import anchors, flat, h2, h3, steps
from test_docs_windows_wsl import (
    COMMANDS,
    COMMANDS_KO,
    CONFIGURATION,
    OPERATING,
    README,
    README_KO,
    USAGE,
    USAGE_KO,
    native_section,
    read,
)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "examples" / "windows" / "rcm-install-windows.ps1"
LAUNCH = ROOT / "examples" / "windows" / "rcm-install-windows.cmd"
GUIDES = [pytest.param(USAGE, id="en"), pytest.param(USAGE_KO, id="ko")]
#: 절의 네 부분 — 한 번 설치, 손으로, 따라가기, 작업이 도는 방식
PARTS = {
    USAGE: ("Make it a worker in one run", "By hand", "Following the server's version"),
    USAGE_KO: ("한 번 실행해서 워커로 만들기", "손으로 깔기", "서버 버전 따라가기"),
}
#: 「해 보지 않았다」
NOT_RUN = re.compile(r"not been run|never been run|돌려 보지 않았다|해 보지 않았다")


def part(path: Path, index: int) -> str:
    """절 안의 `#### <제목>` 부터 다음 제목 직전까지."""
    sec = native_section(path)
    m = re.search(rf"^#### {re.escape(PARTS[path][index])}[ \t]*$", sec, re.M)
    assert m, f"{path.name}: no '#### {PARTS[path][index]}'"
    return re.split(r"^#### ", sec[m.end() :], maxsplit=1, flags=re.M)[0]


def numbered_steps(text: str) -> dict[str, str]:
    """`N. ` 단계의 글. 단계 뒤의 문단은 마지막 단계에 들지 않는다."""
    found = re.findall(r"^(\d+)\. (.*?)(?=^\d+\. |^\S|\Z)", text, re.M | re.S)
    return {number: flat(body) for number, body in found}


def strings(module) -> list[str]:
    """모듈의 문자열 상수. 이어 쓴 글자는 한 줄이 되고 f-string 은 고정된 조각이 된다."""
    tree = ast.parse(Path(module.__file__).read_text("utf-8"))
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and type(n.value) is str]


# ── 한 번 설치 ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", GUIDES)
def test_one_run_comes_before_the_steps_by_hand(path: Path):
    sec = native_section(path)
    places = [sec.index(f"#### {title}\n") for title in PARTS[path]]
    assert places == sorted(places)
    assert sec.index("rcm-install-windows.cmd") < sec.index("winget install")


@pytest.mark.parametrize("path", GUIDES)
def test_one_run_names_the_files_the_release_and_what_the_code_says(path: Path):
    text = flat(part(path, 0))
    for file in (LAUNCH, SCRIPT):
        assert file.is_file() and f"](../examples/windows/{file.name})" in text, file.name
    # 두 길에 다 필요한 판이라 첫 제목보다 먼저 나온다
    before = flat(native_section(path).partition("\n#### ")[0])
    assert re.search(r"after v0\.15\.1|v0\.15\.1 다음 판", before)
    (question,) = [s for s in strings(worker_install) if s.startswith("Is this your coordinator?")]
    assert f"`{question.strip()}`" in text
    refusal = "run this in an ordinary window, not as administrator"
    assert refusal in read(SCRIPT) and any(refusal in s for s in strings(worker_install))
    assert refusal in text
    assert f"`{worker_install.DEFAULT_POOL}`" in text and "`default`" in text
    assert "#/nearby" in text and any("/#/nearby" in s for s in strings(worker_install))
    assert any("at most 60 minutes" in s for s in strings(worker_install))
    assert re.search(r"60 minutes|60분", text)


@pytest.mark.parametrize("path", GUIDES)
def test_accounts_that_are_always_elevated_get_exit_2(path: Path):
    """늘 승격된 계정은 설치할 수 없다 — 실행하는 단계에서 말한다."""
    first = numbered_steps(part(path, 0))["1"]
    assert re.search(r"always.{0,60}administrator rights|늘 관리자 권한", first), first
    assert re.search(r"exit 2|종료 코드 2", first), first
    assert re.search(r"built-in Administrator|기본 Administrator", first), first


@pytest.mark.parametrize("path", GUIDES)
def test_one_run_says_at_each_step_what_was_never_run(path: Path):
    """winget, 관리자 승인, 예약 작업, 부팅. 끝에만 적으면 그 단계를 하는 사람이 못 읽는다."""
    found = numbered_steps(part(path, 0))
    for word in (r"winget", r"administrator prompt|관리자 승인 창", r"five minutes|5분"):
        having = [body for body in found.values() if re.search(word, body)]
        assert having, word
        assert all(NOT_RUN.search(body) for body in having), (word, having)
    prompt = next(b for b in found.values() if re.search(r"administrator prompt|관리자 승인 창", b))
    assert re.search(r"task|예약 작업", prompt)


@pytest.mark.parametrize("path", GUIDES)
def test_the_option_table_lists_the_parameters_of_the_script(path: Path):
    block = re.search(r"^param\((.*?)^\)", read(SCRIPT), re.M | re.S)
    assert block
    wanted = set(re.findall(r"\$(\w+)", block[1])) - {"false"}
    rows = set(re.findall(r"^\| `-(\w+)[^|]*\|", part(path, 0), re.M))
    assert rows == wanted


@pytest.mark.parametrize("path", GUIDES)
def test_running_it_again_and_taking_it_out(path: Path):
    text = part(path, 0)
    task = core.task_lines(worker_install.LABEL, Path("x"))
    assert f"{task['end']}\n" in text and f"{task['delete']}\n" in text
    assert text.index(task["end"]) < text.index(task["delete"])
    said = flat(text)
    for place in (
        r"%LOCALAPPDATA%\Programs\rcm",
        r"%LOCALAPPDATA%\rcm",  # 1.1.0 부터의 새 배치(M17 4.9) — 옛 배치는 아래 둘이 그대로 말한다
        r"%USERPROFILE%\.config\rcm",
        r"%USERPROFILE%\.local\share\rcm-worker",
        "rcm token revoke",
    ):
        assert place in said, place
    assert re.search(r"never ends a running worker|도는 워커를 끝내지 않", said)


def test_both_guides_number_the_steps_of_each_part_alike():
    for index in range(2):
        en, ko = (steps(part(p, index)) for p in (USAGE, USAGE_KO))
        assert en == ko and len(en) >= 5, (index, en, ko)


# ── 따라가기 ─────────────────────────────────────────────────────────────────

DOES_NOT_FOLLOW = re.compile(
    r"does not (yet )?(work|follow)[^.]{0,40}Windows|on Windows itself does not follow"
    r"|따라가기가? ?아직 되지 않|no one-line installer|설치하는 스크립트는 아직 없",
    re.I,
)


@pytest.mark.parametrize(
    "path", [README, README_KO, USAGE, USAGE_KO, COMMANDS, COMMANDS_KO, CONFIGURATION, OPERATING]
)
def test_no_document_says_that_windows_does_not_follow(path: Path):
    found = DOES_NOT_FOLLOW.search(flat(read(path)))
    assert found is None, f"{path.name}: {found and found.group()!r}"


@pytest.mark.parametrize("path", GUIDES)
def test_the_windows_section_says_how_it_follows(path: Path):
    text = flat(part(path, 2))
    assert re.search(rf"\b{follow.RESTART_WINDOW_SECONDS} ?(seconds|초)", text)
    assert re.search(r"stays? on the installed version|설치한 버전 그대로", text)
    assert f"`{follow.reason_text('platform', '')}`" in text
    assert "v0.15.1" in text
    assert "](operating.md#following-on-windows)" in text
    assert "following-on-windows" in anchors(OPERATING)


def test_the_operating_guide_quotes_the_new_lines_from_the_code():
    sec = flat(h3(read(OPERATING), "Following on Windows"))
    restarts = {s for s in strings(winhop) if s.startswith("cannot restart: ")}
    assert len(restarts) == 4  # 이유를 이어 붙이는 f-string 하나가 든다
    for text in restarts:
        assert f"rcm: {text}" in sec, text
    cli_text = read(ROOT / "src" / "remote_ci_monitor" / "cli.py")
    assert 'f"cannot start the worker: {' in cli_text and "rcm: cannot start the worker: " in sec
    for text in ("other accounts can open it or own it: ", "other accounts can replace it: "):
        assert text in strings(winfiles) and text in sec, text
    (again,) = [s for s in strings(follow) if "rcm makes it again for this account only" in s]
    assert again.strip() in sec
    assert " is a link" in strings(follow) and "is a link" in sec
    assert "XDG_CACHE_HOME" in sec
    assert f"{follow.RESTART_WINDOW_SECONDS} seconds" in sec
    waits = int(worker_keeper.FIRST_WAIT), int(worker_keeper.LONGEST_WAIT)
    assert f"after {waits[0]} seconds" in sec and f"{waits[1]} seconds" in sec


def test_the_operating_guide_says_when_a_platform_is_not_supported():
    reason = follow.reason_text("platform", "")
    row = next(ln for ln in read(OPERATING).splitlines() if ln.startswith(f"| `{reason}` |"))
    assert "Windows" in row and "v0.15.1" in row, row


# ── 릴리스 · CHANGELOG · PLAN ────────────────────────────────────────────────


def test_the_release_steps_name_the_version_in_both_installer_files():
    """두 파일에 같은 판이 글자로 들어 있다(NW134). 릴리스 커밋이 함께 올린다."""
    first = flat(h2(read(ROOT / "CONTRIBUTING.md"), "Releasing")).partition(" 2. ")[0]
    assert "`$Version`" in first and f"examples/windows/{SCRIPT.name}" in first
    assert "`url`" in first and f"examples/windows/{LAUNCH.name}" in first
    assert "tests/test_win_install.py" in first


def test_the_changelog_says_that_windows_follows_and_installs_in_one_run():
    text = read(ROOT / "CHANGELOG.md")
    assert "does not follow the server's version yet" not in text
    entries = [flat(e) for e in re.split(r"^- ", text, flags=re.M)]
    (install,) = [e for e in entries if f"examples/windows/{LAUNCH.name}" in e]
    assert "never been run" in install
    assert any("Windows" in e and "follows the server's version" in e for e in entries)


def test_the_plan_lists_the_modules_of_following_and_installing():
    """PLAN E7 · E8(§5)."""
    tree = read(ROOT / "PLAN.md").partition("## 패키지·모듈 구조")[2].partition("## 테스트·품질")[0]
    for name, word in (("winhop", "477"), ("worker_install", "한 번")):
        line = re.search(rf"^ +{name}\.py +#.*$", tree, re.M)
        assert line and word in line[0], name
        assert (ROOT / "src" / "remote_ci_monitor" / f"{name}.py").is_file()
