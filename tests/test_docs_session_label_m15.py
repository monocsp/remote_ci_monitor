"""M15 PR2 RQ39: 명령 문서가 `rcm cancel --any-requester` · `RCM_LABEL` 의 세션 뜻 · 120자 상한 ·
종료 코드 · 세션 기록을 말한다(영어 · 한국어 거울 · configuration). 문서를 읽는 시험이라 이름이
`test_docs_*` 다. 정규식 스캔만 한다 — 문서가 없으면 빨갛다(test-first).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
WINDOW = 2500


def read(path: Path) -> str:
    assert path.is_file(), f"missing: {path.relative_to(ROOT)}"
    return path.read_text()


def has(text: str, pattern: str) -> bool:
    return re.search(pattern, text, re.M) is not None


def around(text: str, needle: str, before: int = 1500, after: int = WINDOW) -> str:
    at = text.find(needle)
    assert at >= 0, f"missing: {needle}"
    return text[max(0, at - before) : at + after]


@pytest.mark.parametrize(
    ("name", "record", "exit_word", "again"),
    [
        (
            "commands.md",
            r"(?i)this machine|state file",
            r"(?i)\bexit(s|ing)?\b",
            r"(?i)again|resend|re-send",
        ),
        ("commands.ko.md", r"상태 파일|이 머신", r"종료", r"다시"),
    ],
)
def test_rq39_commands_docs_say_any_requester_session_label_and_exit_codes(
    name: str, record: str, exit_word: str, again: str
):
    text = read(DOCS / name)
    assert has(text, r"--any-requester"), f"docs/{name} lacks --any-requester"
    assert has(text, r"RCM_LABEL"), f"docs/{name} lacks RCM_LABEL"
    assert has(text, r"\b120\b"), f"docs/{name} lacks the 120-character limit of the label"
    section = around(text, "--any-requester")
    assert has(section, record), f"docs/{name}: no word for the session record near --any-requester"
    for code in ("2", "3"):
        assert has(section, rf"{exit_word}[^\n]{{0,80}}\b{code}\b"), (
            f"docs/{name}: rcm cancel exit {code} is not documented near --any-requester"
        )
    assert has(section, again), f"docs/{name}: no word on sending a cancelled job again"


def test_rq39_configuration_says_the_session_meaning_of_rcm_label_and_120():
    text = read(DOCS / "configuration.md")
    section = around(text, "override the file", before=600, after=1200)
    assert has(section, r"RCM_LABEL"), "docs/configuration.md: RCM_LABEL paragraph moved"
    assert has(section, r"(?i)\bsession\b"), (
        "docs/configuration.md: RCM_LABEL has no session meaning"
    )
    assert has(section, r"\b120\b"), (
        "docs/configuration.md: RCM_LABEL lacks the 120-character limit"
    )
