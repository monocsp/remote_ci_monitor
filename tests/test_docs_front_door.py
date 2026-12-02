"""문서 문면 잠금 — README 는 앞문이고, 명령 안내(docs/commands.md · docs/commands.ko.md)는 명령과
종료 코드를 찾아보는 곳이다(docs/documentation.md 「The map」 · 「README」).

README 가 415줄짜리 안내서에서 짧은 앞문으로 바뀌면서 생긴 규칙을 본다: 길이, 마일스톤 코드 없음,
명령 표의 명령이 지금의 rcm 이 정말 받는 것인지, 두 언어가 같은 명령을 보이는지, 링크와 앵커가
있는 곳을 가리키는지, PyPI 에 없는 이름으로 설치하라는 문서가 없는지. 써 보기 절과 팀 설정 절의
순서 · 경고 · 역할 표는 `test_docs_m5t.py` 가 본다.
"""

from __future__ import annotations

import argparse
import re
import shlex
from pathlib import Path

import pytest

from remote_ci_monitor.cli import build_parser
from test_docs_m5 import (
    COMMAND_TABLE,
    COMMANDS,
    COMMANDS_HEADS,
    COMMANDS_KO,
    EXIT_CODES,
    MACHINE_TABLE,
    README,
    README_KO,
    ROOT,
    USAGE,
    USAGE_KO,
    commands_section,
    read,
)
from test_docs_m5t import QUICK_START, TEAM_SETUP, anchors, h2, rcm_commands

READMES = [pytest.param(README, id="en"), pytest.param(README_KO, id="ko")]
COMMAND_GUIDES = [pytest.param(COMMANDS, id="en"), pytest.param(COMMANDS_KO, id="ko")]
EVERYDAY = {README: "Everyday commands", README_KO: "자주 쓰는 명령"}
#: docs/documentation.md 「README」 — 「Keep it under 400 lines」
README_MAX_LINES = 400


# ── README 의 크기와 말 ───────────────────────────────────────────────────────


@pytest.mark.parametrize("path", READMES)
def test_readme_stays_a_front_door(path: Path):
    lines = len(read(path).splitlines())
    assert lines <= README_MAX_LINES, f"{path.name} is {lines} lines — move detail to docs/"


@pytest.mark.parametrize("path", READMES)
def test_readme_has_no_milestone_code(path: Path):
    """`M5x` 같은 마일스톤 이름은 계획서의 말이다. rcm 을 처음 보는 사람에게는 뜻이 없다."""
    found = re.findall(r"\bM\d+[a-z]{0,2}(?:-[a-z\d])?\b", read(path))
    assert found == [], f"{path.name} names milestones: {found}"


# ── README 의 명령은 지금의 rcm 이 받는 명령이다 ──────────────────────────────


def table_rows(sec: str) -> list[list[str]]:
    """절의 첫 표에서 머리 줄과 구분 줄을 뺀 행들 — 칸마다 나눈다(`\\|` 는 칸을 나누지 않는다)."""
    lines = [ln for ln in sec.splitlines() if ln.startswith("|")]
    return [[c.strip() for c in re.split(r"(?<!\\)\|", ln)[1:-1]] for ln in lines[2:]]


def everyday_commands(path: Path) -> list[str]:
    """「Everyday commands」 표가 보이는 명령들. 명령 뒤에 따로 적힌 옵션(`--follow` · `--in 90m`)은
    그 행의 명령에 붙여 한 줄로 만든다."""
    out: list[str] = []
    for _, cell in table_rows(h2(read(path), EVERYDAY[path])):
        spans = re.findall(r"`([^`]+)`", cell)
        assert spans and spans[0].startswith("rcm "), f"{path.name}: no command in {cell!r}"
        out.append(spans[0])
        for span in spans[1:]:
            if span.startswith("rcm "):
                out.append(span)
            elif span.startswith("--"):
                out.append(f"{spans[0].split(' --', 1)[0]} {span}")
    return out


def subparser(argv: list[str]) -> argparse.ArgumentParser:
    """`argv` 의 하위 명령을 맡은 파서 — `rcm token add …` 처럼 한 겹 더 있으면 그 안까지."""
    parser = build_parser()
    for word in argv:
        subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
        if not subs:
            break
        assert word in subs[0].choices, f"rcm has no command {word!r}"
        parser = subs[0].choices[word]
    return parser


def check_command(line: str) -> None:
    """명령이 있고, 옵션이 이름 그대로 있고(argparse 는 줄인 이름도 받는다), 값까지 읽힌다."""
    argv = shlex.split(line)
    assert argv[0] == "rcm", line
    parser = subparser(argv[1:])
    for word in argv[1:]:
        if word.startswith("-"):
            name = word.split("=", 1)[0]
            assert name in parser._option_string_actions, f"{line!r}: no option {name}"
    try:
        build_parser().parse_args(argv[1:])
    except SystemExit as e:
        raise AssertionError(f"rcm does not accept {line!r} (exit {e.code})") from None


@pytest.mark.parametrize("path", READMES)
def test_every_everyday_command_is_one_rcm_accepts(path: Path):
    commands = everyday_commands(path)
    assert len(commands) >= 12, commands
    for line in commands:
        check_command(line)


@pytest.mark.parametrize("path", READMES)
def test_every_command_in_a_readme_code_block_is_one_rcm_accepts(path: Path):
    commands = rcm_commands(read(path))
    assert len(commands) >= 12, commands
    for line in commands:
        check_command(line.replace("<>", "name"))


def test_the_command_check_is_not_fail_open():
    """위 두 시험의 검사기가 없는 명령 · 없는 옵션 · 줄인 옵션 · 값이 빠진 옵션을 잡는다."""
    check_command("rcm wait --job 12")
    for bad in ("rcm watch 12", "rcm run test --later", "rcm logs 12 --foll", "rcm wait --job"):
        with pytest.raises(AssertionError):
            check_command(bad)


def test_readme_mirrors_show_the_same_everyday_commands():
    assert everyday_commands(README) == everyday_commands(README_KO)


def test_readme_mirrors_list_the_same_exit_codes():
    """README 의 짧은 표는 0~3 이고, 달라고 할 때만 나오는 4 · 5 는 그 아래 문장에 있다."""
    for path, title in ((README, "Exit codes"), (README_KO, "종료 코드")):
        sec = h2(read(path), title)
        assert [row[0] for row in table_rows(sec)] == ["0", "1", "2", "3"], path.name
        assert "`rcm run --fetch-artifacts`" in sec and "`rcm wait --return-on-action`" in sec
        link = {README: "docs/commands.md#exit-codes", README_KO: "docs/commands.ko.md#종료-코드"}
        assert f"]({link[path]})" in sec, f"{path.name} does not link the exact rules"


# ── 명령 안내 두 판 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", COMMAND_GUIDES)
def test_the_command_reference_has_its_four_sections(path: Path):
    heads = re.findall(r"^## ([^\n]+)$", read(path), re.M)
    assert tuple(heads) == COMMANDS_HEADS[path], heads


def test_the_command_reference_mirrors_list_the_same_commands_and_codes():
    """명령 표 둘의 첫 칸(명령과 옵션)과 종료 코드 표의 첫 칸이 두 언어에서 같은 차례로 같다."""

    def first_cells(index: int) -> list[list[str]]:
        guides = (COMMANDS, COMMANDS_KO)
        return [[r[0] for r in table_rows(commands_section(p, index))] for p in guides]

    for index, at_least in ((COMMAND_TABLE, 20), (MACHINE_TABLE, 8)):
        en, ko = first_cells(index)
        assert en == ko, [pair for pair in zip(en, ko, strict=False) if pair[0] != pair[1]]
        assert len(en) >= at_least, en
    codes = first_cells(EXIT_CODES)
    assert codes[0] == codes[1] == ["0", "1", "2", "3", "4", "5"], codes


#: 서버에 말하는 명령이 다 받는 옵션 넷 — 표의 행마다 되풀이하지 않고 첫 표 아래 문단이 한 번 말한다
SHARED = {"--server", "--token", "--client-config", "--no-follow"}


def rcm_tree() -> dict[tuple[str, ...], set[str]]:
    """파서에 있는 하위 명령 전부(겹친 것까지)와 그 옵션. 숨긴 명령과 숨긴 옵션, `-h` 는 뺀다."""
    out: dict[tuple[str, ...], set[str]] = {}

    def walk(parser: argparse.ArgumentParser, path: tuple[str, ...]) -> None:
        if path:
            out[path] = {
                s
                for a in parser._actions
                if a.help != argparse.SUPPRESS and not isinstance(a, argparse._HelpAction)
                for s in a.option_strings
            }
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                shown = {c.dest: c.help for c in action._choices_actions}
                for name, child in action.choices.items():
                    if shown.get(name) != argparse.SUPPRESS:
                        walk(child, (*path, name))

    walk(build_parser(), ())
    return out


def named_options(cell: str) -> set[str]:
    """칸의 코드 조각에 적힌 옵션 이름 — `--data` 는 `--data-dir` 안에서 찾지 않는다."""
    code = " ".join(re.findall(r"`([^`]+)`", cell))
    return set(re.findall(r"(?<![\w-])-{1,2}[a-z][a-z-]*", code))


def named_commands(cell: str, tree: dict[tuple[str, ...], set[str]]) -> set[tuple[str, ...]]:
    """첫 칸이 이름을 대는 명령. `rcm release new …` · `list` 처럼 앞을 줄인 조각은 바로 앞 명령의
    형제이고, `rcm init server\\|client` 는 둘 다다."""
    out: set[tuple[str, ...]] = set()
    parent: tuple[str, ...] = ()
    for span in re.findall(r"`([^`]+)`", cell):
        words = span.replace("\\|", "|").split()
        if words[0] == "rcm":
            words, parent = words[1:], ()
        paths, found = {parent}, False
        for word in words:
            longer = {(*p, w) for p in paths for w in word.split("|") if (*p, w) in tree}
            if not longer:
                break
            parent = next(iter(paths))
            paths, found = longer, True
        if found:  # `… --confirm-build-number N` 처럼 옵션만 이어 적은 조각은 새 명령이 아니다
            out |= paths
    return out


def reference_rows(path: Path, *tables: int) -> list[tuple[set[tuple[str, ...]], list[str]]]:
    tree = rcm_tree()
    rows = [r for t in tables for r in table_rows(commands_section(path, t))]
    return [(named_commands(r[0], tree), r) for r in rows]


@pytest.mark.parametrize("path", COMMAND_GUIDES)
def test_the_command_reference_lists_every_command_with_every_option(path: Path):
    """두 판은 「명령 전부와 옵션」 이라고 말한다. 파서를 걸어 하위 명령마다 표의 행이 있고 그 행이
    옵션 이름을 다 대는지 본다 — 명령이나 옵션을 더하고 문서를 안 고치면 여기서 빨개진다. 공통 옵션
    넷은 넷을 다 받는 명령에서만 뺀다(`rcm worker` 의 `--server` 는 행에 있어야 한다)."""
    rows = reference_rows(path, COMMAND_TABLE, MACHINE_TABLE)
    missing: dict[str, object] = {}
    for command, options in rcm_tree().items():
        own = [r for names, r in rows if any(n[: len(command)] == command for n in names)]
        if not own:
            missing["rcm " + " ".join(command)] = "no table row"
            continue
        wanted = options - SHARED if options >= SHARED else options
        lacks = wanted - set().union(*(named_options(f"{r[0]} {r[1]}") for r in own))
        if lacks:
            missing["rcm " + " ".join(command)] = sorted(lacks)
    assert missing == {}, f"{path.name}: {missing}"


@pytest.mark.parametrize("path", COMMAND_GUIDES)
def test_the_command_reference_names_no_option_that_is_gone(path: Path):
    """거꾸로, 첫 칸에 적힌 옵션은 그 행의 명령 가운데 하나가 정말 받는다."""
    tree = rcm_tree()
    for names, row in reference_rows(path, COMMAND_TABLE, MACHINE_TABLE):
        assert names, f"{path.name}: no rcm command in {row[0]!r}"
        real = set().union(*(tree[n] for n in names))
        assert named_options(row[0]) <= real, (row[0], sorted(named_options(row[0]) - real))


@pytest.mark.parametrize("path", COMMAND_GUIDES)
def test_the_shared_options_paragraph_is_true(path: Path):
    """첫 표 아래 문단이 공통 옵션 넷의 이름을 댄다. 거기서 빼는 명령은 첫 표에서 그 옵션이 정말
    없는 명령 전부이고, 「아래의 `rcm pair` 도」 는 둘째 표에서 넷을 다 받는 명령 전부다."""
    tree = rcm_tree()
    paras = re.split(r"\n\s*\n", commands_section(path, COMMAND_TABLE))
    hits = [p for p in paras if not p.startswith("|") and SHARED <= named_options(p)]
    assert len(hits) == 1, f"{path.name}: {len(hits)} paragraphs name {sorted(SHARED)}"
    before, after = hits[0].split("`--server", 1)

    def said(text: str) -> set[tuple[str, ...]]:
        return {tuple(m.split()) for m in re.findall(r"`rcm ([a-z -]+)`", text)}

    def in_table(table: int) -> set[tuple[str, ...]]:
        return set().union(*(names for names, _ in reference_rows(path, table)))

    assert said(before) == {c for c in in_table(COMMAND_TABLE) if not tree[c] >= SHARED}, before
    assert said("`--server" + after) == {c for c in in_table(MACHINE_TABLE) if tree[c] >= SHARED}


@pytest.mark.parametrize("path", READMES)
def test_readme_sends_the_reader_to_the_command_reference(path: Path):
    target = {README: "docs/commands.md", README_KO: "docs/commands.ko.md"}[path]
    assert f"]({target})" in h2(read(path), EVERYDAY[path]), f"{path.name} does not link {target}"


# ── 링크와 앵커 ───────────────────────────────────────────────────────────────


def broken_links(path: Path) -> list[str]:
    """`path` 가 거는 상대 링크 가운데 파일이나 앵커가 없는 것 — 코드 블록 밖의 마크다운 링크와
    HTML `href` · 링크는 그 문서가 있는 폴더에서 본다."""
    text = re.sub(r"^```.*?^```", "", read(path), flags=re.S | re.M)
    links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'href="([^"]+)"', text)
    bad: list[str] = []
    for link in links:
        if re.match(r"[a-z]+:", link):
            continue
        target, _, frag = link.partition("#")
        doc = (path.parent / target).resolve() if target else path
        if not doc.exists() or (frag and frag not in anchors(doc)):
            bad.append(link)
    return bad


LINKED = [README, README_KO, COMMANDS, COMMANDS_KO, USAGE, USAGE_KO]


@pytest.mark.parametrize("path", LINKED, ids=[p.name for p in LINKED])
def test_every_link_of_the_user_documents_resolves(path: Path):
    """README · 명령 안내 · 사용 안내의 링크는 모두 있는 파일과 있는 제목을 가리킨다. README 의
    제목을 바꾸면 사용 안내에서 거는 앵커도 여기서 빨개진다."""
    assert broken_links(path) == []


def test_the_link_check_is_not_fail_open(tmp_path: Path):
    """위 검사가 없는 파일 · 없는 앵커 · 쪽 안의 없는 앵커를 잡고 바깥 주소는 지나간다."""
    (tmp_path / "other.md").write_text("## Here\n", encoding="utf-8")
    page = tmp_path / "page.md"
    page.write_text(
        "## 종료 코드\n[a](other.md#here) [b](#종료-코드) [c](https://example.com/x#y)\n"
        '[d](gone.md) [e](other.md#gone) [f](#gone) <a href="#nav">x</a>\n',
        encoding="utf-8",
    )
    # read() 는 저장소 밖의 파일도 읽는다 — 있는 파일이면 경로를 묻지 않는다
    assert broken_links(page) == ["gone.md", "other.md#gone", "#gone", "#nav"]


# ── PyPI 에는 없다 ────────────────────────────────────────────────────────────

#: PyPI 에서 이 패키지를 설치하거나 돌리라는 줄. `git+https://…/remote_ci_monitor` 와 wheel 주소,
#: 이미 깐 것을 다루는 `pipx upgrade` · `pipx uninstall` 은 걸리지 않는다
FROM_PYPI = re.compile(
    r"\b(?:pipx\s+(?:install|run)|pip3?\s+install|uv\s+(?:tool\s+(?:install|run)|pip\s+install|add)"
    r"|uvx)(?:\s+(?!git\+|https?:)[^\s`]+){0,4}?\s+[\"']?remote[-_.]ci[-_.]monitor\b(?!/)"
)


def user_documents() -> list[Path]:
    """사람이 따라 하는 문서 — 루트와 docs/ 의 마크다운, 예시, 패키지에 실리는 스킬과 템플릿. 지난
    일을 적은 CHANGELOG · PLAN · 작업 명세 · 마일스톤 시험 시나리오(`docs/m4-…`)는 뺀다."""
    docs = [ROOT / n for n in ("README.md", "README.ko.md", "CONTRIBUTING.md", "AGENTS.md")]
    history = re.compile(r"m\d.*|.*-workplan\.md")
    docs += [p for p in (ROOT / "docs").glob("*.md") if not history.fullmatch(p.name)]
    for folder in ("examples", "src/remote_ci_monitor/skills", "src/remote_ci_monitor/templates"):
        docs += [p for p in (ROOT / folder).rglob("*") if p.suffix in (".md", ".sh", ".toml")]
    return docs


def test_no_document_installs_rcm_from_pypi():
    """이 패키지는 PyPI 에 없고 올릴 계획도 없다. 그 이름을 적으면 아무나 등록할 수 있는 패키지로
    사람을 보낸다."""
    docs = user_documents()
    assert {README, README_KO, COMMANDS, COMMANDS_KO, USAGE, USAGE_KO} <= set(docs)
    hits = {p.name: m.group(0) for p in docs if (m := FROM_PYPI.search(read(p)))}
    assert hits == {}, hits


@pytest.mark.parametrize(
    ("line", "caught"),
    [
        ("pipx install remote-ci-monitor", True),
        ("pipx install --python 3.12 remote-ci-monitor==0.15.1", True),
        ("uvx --from remote-ci-monitor rcm version", True),
        ("python3 -m pip install --user remote_ci_monitor", True),
        ("uv tool install remote-ci-monitor", True),
        ("pipx install git+https://github.com/monocsp/remote_ci_monitor", False),
        ("uv tool install --python 3.12 git+https://github.com/monocsp/remote_ci_monitor", False),
        ("pip install http://h:8787/client/remote_ci_monitor-0.8.1-py3-none-any.whl", False),
        ("pip install -e /path/to/remote_ci_monitor", False),
        ("pipx upgrade remote-ci-monitor", False),
        ("pipx uninstall remote-ci-monitor", False),
    ],
)
def test_the_pypi_check_knows_an_install_from_pypi(line: str, caught: bool):
    assert bool(FROM_PYPI.search(line)) is caught, line


# ── 써 본 컴퓨터에서 팀 설정으로 ──────────────────────────────────────────────


@pytest.mark.parametrize("path", READMES)
def test_readme_quick_start_leads_on_to_a_preset_and_the_team_setup(path: Path):
    """써 보기가 끝나면 다음에 갈 곳 둘 — 내 프리셋, 팀 설정 — 을 건다."""
    sec = h2(read(path), QUICK_START[path])
    preset = {README: "write-your-own-preset", README_KO: "내-프리셋-만들기"}[path]
    team = TEAM_SETUP[path].lower().replace(" ", "-")
    tail = sec[sec.rindex("```") :]
    for anchor in (preset, team):
        assert f"](#{anchor})" in tail, f"{path.name}: the quick start does not lead to #{anchor}"
