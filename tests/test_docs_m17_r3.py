"""M17 R3 문서 잠금 — 릴리스가 싣는 두 개의 `rcmw` 와 설치기 · `rcm check` 의 말
(`docs/m17-workplan.md` §4.10, WM81 · WM84).

문서가 두 바이너리의 자산 이름 · `SHA256SUMS` 줄 · 폴더 모양을 코드와 같게 적고, 릴리스가 두
러너에서 짓고 시험한다고 말하며, 예제 · 템플릿의 `worker_binaries_dir` 주석이 둘을 같게 적는다.
CHANGELOG 의 새 줄은 `(M17)` 로 끝난다.
"""

from __future__ import annotations

import re
from pathlib import Path

from remote_ci_monitor.core import install as ci

ROOT = Path(__file__).resolve().parents[1]
CONFIGURATION = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
OPERATING = (ROOT / "docs" / "operating.md").read_text(encoding="utf-8")
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
EXAMPLE = (ROOT / "examples" / "server.toml").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "src" / "remote_ci_monitor" / "templates" / "server.toml").read_text(
    encoding="utf-8"
)


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_wm81_the_configuration_doc_names_both_assets_and_both_sums_lines():
    text = flat(CONFIGURATION)
    for t in ci.RUST_TARGETS:
        assert t.asset in text, t
        assert f"<sha256> {t.sums_key}" in text, t
        assert f"{t.target}/{t.file}" in CONFIGURATION
    assert "`GET /worker/binary/<target>`" in text
    assert "A coordinator on any operating system serves both" in text


def test_wm84_the_configuration_doc_says_each_release_builds_and_smokes_both_files():
    text = flat(CONFIGURATION)
    assert "builds `rcmw` on a macOS runner and `rcmw.exe` on a Windows x64 runner" in text
    assert "a two-line `SHA256SUMS`" in text
    assert "when either smoke test fails, neither the release nor the wheel is published" in text


def test_wm81_the_operating_doc_says_the_installer_fetches_both_binaries():
    text = flat(OPERATING)
    for t in ci.RUST_TARGETS:
        assert t.asset in text, t
        assert t.sums_key in text, t
    assert "a release from before it existed is installed without a word about it" in text


def test_wm81_the_example_and_the_template_describe_the_folder_the_same_way():
    key = "# worker_binaries_dir ="
    blocks = []
    for text in (EXAMPLE, TEMPLATE):
        start = text.index(key)
        blocks.append(text[start : text.index("\n\n", start)])
    assert blocks[0] == blocks[1]
    for t in ci.RUST_TARGETS:
        assert f"{t.target}/{t.file}" in blocks[0], t


def test_wm84_the_changelog_lines_for_the_windows_binary_end_with_the_milestone():
    unreleased = CHANGELOG.split("\n## [", 2)[1]
    entries = re.split(r"\n(?=- )|\n\n(?=### )", unreleased)
    mine = [e for e in entries if "rcmw-x86_64-pc-windows-msvc.exe" in e]
    assert len(mine) == 2, mine
    assert all(e.rstrip().endswith("(M17)") for e in mine), mine
