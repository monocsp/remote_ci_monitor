"""M15 PR1 — `docs/configuration.md` 가 `max_length` 와 알림 훅의 `RCM_INPUTS` 를 적는다
(명세 `docs/m15-workplan.md` §4.1 · 행 RQ49). 문서를 읽으므로 이름이 `test_docs_*.py` 다.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIGURATION = ROOT / "docs" / "configuration.md"


def read() -> str:
    return CONFIGURATION.read_text(encoding="utf-8")


def max_length_section(text: str) -> str:
    """`max_length` 가 처음 나오는 줄부터 다음 `## ` 제목 앞까지."""
    start = text.find("max_length")
    assert start != -1, "docs/configuration.md never mentions max_length"
    start = text.rfind("\n", 0, start) + 1
    end = re.search(r"^## ", text[start:], re.M)
    return text[start : start + end.start()] if end else text[start:]


def test_rq49_configuration_documents_max_length_and_rcm_inputs():
    text = read()
    section = max_length_section(text)
    # 선언 · 상한 · 합 규칙의 두 수(선언 없는 string 은 256, listing_json 은 65536)
    for needed in ("max_length", "4096", "256", "65536", "listing_json"):
        assert needed in section, (needed, section[:400])
    # 되돌리기: 1.0.0 은 모르는 키를 거절한다 — 서버를 되돌리기 전에 줄을 지운다
    assert "1.0.0" in section, section[:400]
    assert re.search(r"\b(remove|delete)\b", section), (
        "no word telling the reader to remove the lines"
    )
    # `pattern` 은 서버에서 값 전체에 돈다 — 긴 입력에는 단순한 패턴을
    assert "pattern" in section and "simple" in section, section[:400]
    # 알림: RCM_INPUTS 가 나오는 문단
    blocks = [b for b in re.split(r"\n\s*\n", text) if "`RCM_INPUTS`" in b]
    assert blocks, "docs/configuration.md never names `RCM_INPUTS`"
    para = " ".join(blocks[0].split())
    assert "64 KiB" in para, para[:600]
    # 「비어 있다」는 64 KiB 를 말하는 곳 가까이에 있어야 한다(문단에는 다른 `empty` 도 있다)
    assert re.search(r"64 KiB.{0,200}\bempty\b|\bempty\b.{0,200}64 KiB", para), para[:900]
