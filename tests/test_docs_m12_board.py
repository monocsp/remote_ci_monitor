# ruff: noqa: E501 — 머리말의 한국어 줄이 길다
"""M12 PR3 — 문서가 워커 절을 말한다(docs/m12-workplan.md §5.2 · 약속 L15 · L20).

잠그는 것: 사용 문서의 새 소절 「Workers」(영어 · 한국어), 「On a phone」의 접힘 한 문장, `CHANGELOG.md` 의
`[Unreleased]` 항목, 스크린샷 장면(`tools/screenshots`)과 그림 파일. 문서를 읽는 시험이라 이름이
`test_docs_` 로 시작한다(`tests/conftest.py`).
"""

from __future__ import annotations

# 1.0.0 릴리스 뒤에는 이 항목이 `[Unreleased]` 가 아니라 `[1.0.0]` 절에 있다 — 그 절을 읽는다
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    """`heading` 줄부터 같은 단계나 더 높은 머리까지."""
    level = len(heading) - len(heading.lstrip("#"))
    start = text.find(heading)
    assert start >= 0, f"no heading {heading!r}"
    nxt = re.compile(rf"^#{{1,{level}}} ", re.M).search(text, start + len(heading))
    return text[start : nxt.start() if nxt else len(text)]


def test_the_usage_guide_explains_the_worker_cards_in_plain_words():
    en = section(read("docs/usage.md"), "### Workers")
    for word in (
        "one card per worker",
        "working",
        "idle",
        "waiting (busy)",
        "disconnected",
        "queued here",
        "shared",
        "for any worker",
        "running on an unknown worker",
        "Manage in connected devices",
        "this computer",
        "images/ui/web-board.png",
    ):
        assert word in en, word
    ko = section(read("docs/usage.ko.md"), "### 워커\n")
    for word in (
        "워커마다 카드",
        "작업 중",
        "쉬는 중",
        "바빠서 기다림",
        "연결 끊김",
        "이 워커 대기",
        "함께 기다리는 작업",
        "아무 워커나 맡을 작업",
        "어느 워커에서 도는지 모르는 작업",
        "연결된 기기에서 관리",
        "이 컴퓨터",
        "images/ui/web-board.png",
    ):
        assert word in ko, word


def test_the_worker_picture_exists_and_the_screenshot_scene_makes_it():
    assert (ROOT / "docs" / "images" / "ui" / "web-board.png").stat().st_size > 5_000
    cap = read("tools/screenshots/capture.py")
    assert 'sh.shot("board")' in cap and '"#board"' in cap
    build = read("tools/screenshots/build.py")
    assert '"web-board.png"' in build


def test_the_phone_section_says_the_cards_fold_into_two_lines():
    en = section(read("docs/usage.md"), "### On a phone")
    assert "two lines" in en and "unfold" in en
    ko = section(read("docs/usage.ko.md"), "### 폰에서")
    assert "두 줄" in ko and "펼" in ko


def test_the_changelog_lists_the_worker_board_and_the_late_401_fix_under_unreleased():
    unreleased = section(read("CHANGELOG.md"), "## [1.0.0]")
    assert "Workers" in unreleased and "worker card" in unreleased.lower()
    assert "another tab" in unreleased and "401" in unreleased
