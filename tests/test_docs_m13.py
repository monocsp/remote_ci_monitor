# ruff: noqa: E501 — 독스트링의 한국어 줄이 두 칸 폭이라 길다
"""M13 PR8 — 문서에서 Rust 워커의 옛 제약을 걷어낸다(RP162, docs/M13-workplan.md §4.10 · §4.11 · L13).

M13 이 들어와 짝지은 Rust 서브는 짝지은 Python 워커가 하는 일을 모두 한다: 화면에서 끊기, 자동 치우기,
SSH, 메인 되기. 문서가 아직 「Rust 워커라서 못 한다」고 하면 읽는 사람이 쓸 수 있는 길을 놓친다. 이 시험은
옛 문장이 돌아오지 않게 잠근다. 문서를 읽으므로 이름이 `test_docs_*.py` 다(`tests/doc_readers.txt` 에 적지
않는다).
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"


def _read(*parts: str) -> str:
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """`### heading` 줄부터 다음 같은 급 이상의 제목 앞까지."""
    start = text.index(heading)
    level = len(heading) - len(heading.lstrip("#"))
    rest = text[start + len(heading) :]
    end = re.search(rf"^#{{1,{level}}} ", rest, re.M)
    return heading + (rest[: end.start()] if end else rest)


def _flat(text: str) -> str:
    """줄바꿈과 들여쓰기를 한 칸으로 — 문장이 줄 사이에 걸려도 찾는다."""
    return re.sub(r"\s+", " ", text)


def test_rp162_the_device_removal_text_does_not_say_every_rust_worker_keeps_asking():
    """# RP162 · L13: 「every Rust worker」 가 없다. 손으로 만든 토큰의 워커만 멈추지 않는다."""
    ops = _flat(_read("docs", "operating.md"))
    assert "every Rust worker" not in ops
    after = ops[ops.index("**After you remove a worker.**") :][:700]
    assert "A worker with a hand-made token" in after, after
    assert "Rust" not in after, after


def test_rp162_no_doc_says_a_rust_worker_refuses_the_pair_secret():
    """# RP162: 「pair_secret」 을 거절한다는 문장이 없다. 관문이 거절하는 것은 이제 짝짓지 않은 `auto`
    · 빈 `server` 와 `https://` 다."""
    for rel in ("operating.md", "configuration.md", "usage.md", "usage.ko.md"):
        prose = "\n".join(
            ln for ln in _read("docs", rel).splitlines() if not ln.lstrip().startswith("|")
        )
        for sentence in re.split(r"(?<=[.!?])\s+", _flat(prose)):
            if "pair_secret" in sentence and re.search(r"Rust|rcm[w]", sentence):
                assert not re.search(r"refus|거절", sentence), (rel, sentence)
    ops = _flat(_section(_read("docs", "operating.md"), "### What the Rust worker refuses"))
    assert "pair_secret" not in ops, ops
    assert "https://" in ops and "not paired" in ops


def test_rp162_the_not_in_this_release_line_no_longer_lists_server_auto():
    """# RP162: 짝지은 Rust 워커는 `server = "auto"` 로 메인을 찾는다(M13 PR3) — 「이번 판에 없다」 가
    아니다."""
    ops = _flat(_read("docs", "operating.md"))
    assert "Not in this release for a paired Rust worker: finding the server" not in ops
    assert 'With `server = "auto"` the front end looks for the coordinator' in ops


def test_rp162_the_leave_and_main_texts_name_only_the_hand_made_token():
    """# RP162: 화면 끊기 · 메인 바꾸기 설명이 「Rust 워커는 못 한다」고 하지 않는다(두 언어)."""
    usage = _flat(_read("docs", "usage.md"))
    assert "or a Rust worker cannot clean up after itself" not in usage
    assert "or it is a Rust worker" not in usage
    assert "A worker made by hand (`rcm token add`) cannot clean up after itself" in usage
    ko = _flat(_read("docs", "usage.ko.md"))
    assert "와 Rust 워커는 스스로 정리할 수 없으므로" not in ko
    assert "이거나 Rust 워커라서" not in ko
    assert "손으로 만든 워커(`rcm token add`)는 스스로 정리할 수 없으므로" in ko


def test_rp162_a_paired_rust_worker_section_links_resolve():
    """# RP162: 설정 문서가 걸어 둔 운영 문서의 Rust 절 앵커가 실제 제목이다."""
    ops = _read("docs", "operating.md")
    titles = {
        re.sub(r"[^a-z0-9 -]", "", t.lower()).strip().replace(" ", "-")
        for t in re.findall(r"^#{1,6} (.+)$", ops, re.M)
    }
    cfg = _read("docs", "configuration.md")
    for anchor in re.findall(r"operating\.md#([a-z0-9-]+)", cfg):
        if "rust" in anchor:
            assert anchor in titles, anchor


def test_rp163_the_docs_say_re_pairing_keeps_the_worker_implementation():
    """# RP163: 다시 짝지을 때 `implementation` · `rust_binary` 를 옮기고, 읽지 못하면 템플릿 값이다."""
    section = _flat(_section(_read("docs", "operating.md"), "### A paired Rust worker"))
    assert "keeps `implementation` and `rust_binary`" in section, section
    assert "does not parse" in section or "cannot be read" in section, section


def test_rp162_the_changelog_names_the_lifted_limits():
    # 1.0.0 릴리스 뒤에는 이 항목이 `[1.0.0]` 절에 있다
    unreleased = _read("CHANGELOG.md").split("\n## [1.0.0]", 1)[1].split("\n## [", 1)[0]
    assert "Re-pairing keeps" in unreleased and "implementation" in unreleased


def test_rp159_the_screen_catalogue_has_no_rust_in_either_language():
    """# RP159: 화면 문구 카탈로그(두 언어)에 「Rust」 가 없다. 글의 값은 node 시험
    (`tests/web/limits_lifted_m13.test.js`)이 렌더링해서 보고, 여기서는 소스 글에서 한 번 더 본다."""
    source = (ROOT / "src" / "remote_ci_monitor" / "web" / "i18n.js").read_text(encoding="utf-8")
    assert "Rust" not in source and "rust" not in source.lower().replace("trust", "")
    for key in (
        "devices.leave.status.unpaired",
        "devices.ssh.unpaired",
        "handover.reason.unpaired",
    ):
        assert source.count(f'"{key}"') == 2, key  # 영어와 한국어에 하나씩
