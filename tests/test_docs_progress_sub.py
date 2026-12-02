"""문서 문면 잠금 — `::rcm::progress::`(스텝 안의 세부 진행)가 설정 문서 · 한국어 문서 ·
CHANGELOG 에 있다. README 는 마커를 다 늘어놓지 않고 설정 문서로 보낸다."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_docs_show_the_progress_marker():
    conf = (ROOT / "docs/configuration.md").read_text(encoding="utf-8")
    assert "::rcm::progress::41/68::" in conf, "configuration.md does not show the progress marker"
    for word in (
        "sub",
        "units_truncated",
        "run · ok · fail · skip · env · review · blocked · wait",
    ):
        assert word in conf, f"docs/configuration.md is missing {word!r}"
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    # 릴리스 뒤에는 항목이 그 버전의 절(0.3.0)에 있다 — 「0.1.0 이후 전부」를 본다(test_docs_m5)
    from test_docs_m5 import unreleased as since_first_release

    assert "::rcm::progress::" in since_first_release(changelog)


def test_a_korean_document_shows_the_progress_marker():
    from test_docs_m5 import korean_docs

    assert "::rcm::progress::" in korean_docs(), "no Korean document shows the progress marker"
