"""M10 PR3 — 서브 화면의 끊기와 SSH 칸 문서 잠금(docs/m10-workplan.md §4.6 · §4.12 · §13).

문장 전체가 아니라 사람이 읽고 따라 하는 낱말을 잠근다. 두 언어가 같은 사실을 말하는지 본다.
"""

from __future__ import annotations

# 1.0.0 릴리스 뒤에는 이 항목이 `[Unreleased]` 가 아니라 `[1.0.0]` 절에 있다 — 그 절을 읽는다
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    start = text.index(heading)
    end = text.find("\n### ", start + len(heading))
    return text[start : end if end > 0 else len(text)]


def test_lv103_the_plan_lists_both_page_routes_with_their_error_codes():
    plan = read("PLAN.md")
    start = plan.index("## 서버 API")
    table = plan[start : plan.index("\n## ", start + 5)]
    here = next(r for r in table.splitlines() if r.startswith("| `GET /api/devices/here`"))
    leave = next(r for r in table.splitlines() if r.startswith("| `POST /api/devices/leave`"))
    for word in ("address_mismatch", "no_computer", "computer_of", "computer_by_addr"):
        assert word in here, word
    for word in ("not_this_computer", "no_computer", "device_not_paired"):
        assert word in leave, word
    # 한 줄에 라우트 하나 — 두 경로를 한 칸에 묶지 않는다(PLAN 표의 규칙)
    assert not re.search(r"`(GET|POST) /api/devices/(here|leave)`.*`(GET|POST) /api/devices/", here)


def test_lv103_the_english_guide_describes_the_button_and_the_dialog():
    body = section(read("docs/usage.md"), "### Disconnecting this computer")
    flat = " ".join(body.split())
    for word in (
        "**Disconnect this computer",
        "**Disconnect build-01**",
        "**Cancel them all and disconnect**",
        "`rcm leave`",
        "`rcm token add`",
        "A worker made by hand (`rcm token add`) cannot clean up after itself",
        "**Connected machines**",
        "This browser's login ended too",
        "the server decides",
        "the token and the connection address must name the same worker",
    ):
        assert word in flat or word.lower() in flat.lower(), word


def test_lv103_the_korean_guide_says_the_same_things():
    body = section(read("docs/usage.ko.md"), "### 이 컴퓨터 끊기")
    flat = " ".join(body.split())
    for word in (
        "**이 컴퓨터(build-01) 끊기**",
        "**build-01 끊기**",
        "**모두 취소하고 끊기**",
        "`rcm leave`",
        "`rcm token add`",
        "손으로 만든 워커(`rcm token add`)는 스스로 정리할 수 없으므로",
        "**연결된 기기**",
        "이 브라우저의 로그인도 함께 끝났습니다",
        "서버가 정한다",
        "같은 워커를",
    ):
        assert word in flat, word


def test_lv110_both_guides_describe_the_ssh_line_and_never_say_not_prepared_for_unknown():
    en = " ".join(read("docs/usage.md").split())
    ko = " ".join(read("docs/usage.ko.md").split())
    for word in (
        "`ssh rcm-build-01`",
        "**Could not read the SSH state**",
        'never "not prepared"',
        "`ssh -F <data_dir>/ssh/config rcm-build-01`",
    ):
        assert word in en, word
    for word in (
        "`ssh rcm-build-01`",
        "**SSH 상태를 읽지 못했습니다**",
        "「준비 안 됨」이라고 말하지 않는다",
        "`ssh -F <data_dir>/ssh/config rcm-build-01`",
    ):
        assert word in ko, word


def test_the_changelog_names_the_button_and_the_ssh_line_under_unreleased():
    text = read("CHANGELOG.md")
    start = text.index("## [1.0.0]")
    unreleased = text[start : text.index("\n## [", start + 10)]
    line = next(
        entry
        for entry in (" ".join(e.split()) for e in unreleased.split("\n- "))
        if "Disconnect this computer" in entry and "SSH" in entry
    )
    for word in ("`GET /api/devices/here`", "`POST /api/devices/leave`", "`rcm leave`"):
        assert word in line, word
