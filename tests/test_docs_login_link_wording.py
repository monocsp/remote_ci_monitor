"""로그인 링크 문서가 아직 없는 것을 있다고 말하지 않는다(batch-1 항목 6).

`#/token/…` 링크를 찍어 주는 곳은 아직 없다(설치기도 `rcm web` 도). 사용 안내가 「설치기가 찍는
것」이라고 쓰면 읽는 사람이 없는 링크를 기다린다. 운영 문서의 익명 쓰기 수도 로그인 표 교환이 늘어
둘이 아니다.
"""

from __future__ import annotations

from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def test_login_link_wording_usage_does_not_say_the_installer_prints_the_link():
    en = (DOCS / "usage.md").read_text(encoding="utf-8")
    ko = (DOCS / "usage.ko.md").read_text(encoding="utf-8")
    assert "the one the installer prints" not in en
    assert "the installer's link" not in en
    assert "nothing prints one yet" in en
    assert "설치의 링크" not in ko
    assert "아직 이것을 찍어 주는 곳은 없다" in ko


def test_login_link_wording_usage_does_not_count_the_writes_without_a_token():
    # 운영 문서가 수를 지웠으니 사용 안내 둘도 같은 말을 한다
    en = " ".join((DOCS / "usage.md").read_text(encoding="utf-8").split())
    ko = " ".join((DOCS / "usage.ko.md").read_text(encoding="utf-8").split())
    assert "Two writes take no token" not in en
    assert "A few writes take no token" in en
    assert "토큰 없이 받는 쓰기도 둘 있다" not in ko
    assert "토큰 없이 받는 쓰기도 몇 가지 있다" in ko


def test_login_link_wording_security_notes_name_every_write_without_a_token():
    # 사용 안내 둘이 「전체 목록은 보안 문서에 있다」고 말한다 — 익명 쓰기 다섯이 다 있어야 참이다
    text = (DOCS / "operating.md").read_text(encoding="utf-8")
    start = text.index("\n## Security notes")
    notes = " ".join(text[start : text.index("\n## ", start + 1)].split())
    for route in (
        "`POST /pair/hello`",
        "`POST /pair/exchange`",
        "`POST /pair/knock`",
        "`POST /pair/knock/claim`",
        "`POST /api/login`",
    ):
        assert route in notes, route


def test_login_link_wording_operating_does_not_count_the_writes_without_a_token():
    text = " ".join((DOCS / "operating.md").read_text(encoding="utf-8").split())
    assert "Two writes take no token" not in text
