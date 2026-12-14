"""M10 PR1 — 문서와 PLAN 의 잠금(docs/m10-workplan.md §4.1 · §13)."""

from __future__ import annotations

# 1.0.0 릴리스 뒤에는 이 항목이 `[Unreleased]` 가 아니라 `[1.0.0]` 절에 있다 — 그 절을 읽는다
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = (ROOT / "PLAN.md").read_text(encoding="utf-8")


def api_table() -> str:
    start = PLAN.index("## 서버 API")
    return PLAN[start : PLAN.index("\n## ", start + 5)]


def test_lv8_the_plan_lists_both_worker_routes_so_the_anonymous_probe_reaches_them():
    table = api_table()
    assert re.search(r"^\| `GET /worker/device` \| worker", table, re.M)
    assert re.search(r"^\| `POST /worker/leave` \| worker", table, re.M)
    # 두 줄은 세션을 들은 것으로 세지 않는다는 말과 leave_mac 을 적는다
    assert "`leave_mac`" in table and "들은 것으로 세지 않는다" in table


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_lv84_the_command_reference_has_a_leave_row_in_both_languages():
    for name in ("docs/commands.md", "docs/commands.ko.md"):
        text = read(name)
        row = next(line for line in text.splitlines() if line.startswith("| `rcm leave "))
        for word in ("--config PATH", "--yes", "--json", "operating.md#a-worker-leaves-rcm-leave"):
            assert word in row, (name, word)
        assert "**0**" in row and "**3**" in row


def test_lv97_operating_describes_what_leave_removes_and_what_stays():
    text = read("docs/operating.md")
    assert "### A worker leaves: `rcm leave`" in text
    body = text[text.index("### A worker leaves: `rcm leave`") :]
    body = body[: body.index("\n### ", 10)]
    for word in (
        "`left.json`",
        "`left.lock`",
        "`.rcm-left-",
        "`<worker.toml>.lock`",
        "`keeps`",
        "`client.toml`",
        "`GET /worker/device`",
        "`POST /worker/leave`",
        "`notifier`",
        "`tree-cache`",
        "`leave-notifier.log`",
    ):
        assert word in body, word
    # 지우는 이름 열둘 가운데 문서가 이름으로 대는 것은 사람이 알아야 하는 것들이다
    assert "Your own files in the data folder stay" in " ".join(body.split())


def test_lv84_the_changelog_names_the_command_under_unreleased():
    text = read("CHANGELOG.md")
    unreleased = text[text.index("## [1.0.0]") :]
    unreleased = unreleased[: unreleased.index("\n## [", 10)]
    assert "`rcm leave`" in unreleased
