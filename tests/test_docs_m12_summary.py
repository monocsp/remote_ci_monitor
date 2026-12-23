"""M12 PR2 — 문서가 요약의 새 동작을 말한다(docs/m12-workplan.md §5.1 · §5.2 · 약속 L15).

잠그는 것: 사용 문서의 새 소절(영어 · 한국어)과 「내 작업」의 한 문장, `PLAN.md` 의 서버 API 표
두 줄(whoami 는 코드대로 `{name, admin, kind, release}` — M19 가 `release` 를 더했다, 새
`GET /api/here`), `CHANGELOG.md` 의
`[Unreleased]` 항목. 문서를 읽는 시험이라 이름이 `test_docs_` 로 시작한다(`tests/conftest.py`).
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


def test_the_usage_guide_explains_which_computer_the_summary_follows():
    en = section(read("docs/usage.md"), "### Which computer is this?")
    for word in ("Change", "(guess)", "no token", "login link", "Whole server", "Automatic"):
        assert word in en, word
    assert "does not confirm" in en  # 접속한 주소가 받치지 않는 토큰 답도 (guess) 다
    assert "never in the address" not in en or "login link" in en
    ko = section(read("docs/usage.ko.md"), "### 어느 컴퓨터인가")
    for word in (
        "바꾸기",
        "(추정)",
        "토큰 없이",
        "로그인 링크",
        "전체 보기",
        "자동",
        "받치지 않는",
    ):
        assert word in ko, word


def test_the_usage_guide_says_your_jobs_include_this_computers_jobs():
    en = section(read("docs/usage.md"), "### Your jobs")
    assert "running on or assigned to this computer" in en
    ko = section(read("docs/usage.ko.md"), "### 내 작업")
    assert "이 컴퓨터에서 도는" in ko and "지정" in ko


def test_the_plan_api_table_has_the_here_route_and_the_real_whoami_shape():
    plan = read("PLAN.md")
    row = next(line for line in plan.splitlines() if line.startswith("| `GET /api/here`"))
    assert "`read_auth`" in row and "{computer, how, guess}" in row
    assert "주소는 싣지 않는다" in row
    whoami = next(line for line in plan.splitlines() if line.startswith("| `GET /api/whoami`"))
    assert "{name, admin, kind, release}" in whoami  # M19 가 `release` 를 더했다


def test_the_changelog_lists_the_computer_following_summary_under_unreleased():
    log = read("CHANGELOG.md")
    unreleased = section(log, "## [1.0.0]")
    assert "/api/here" in unreleased
    assert "summary" in unreleased.lower()
