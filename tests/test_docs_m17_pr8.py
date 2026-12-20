"""M17 PR8 — the docs say what the code does about a Windows first main and a handover."""

from __future__ import annotations

from pathlib import Path

from remote_ci_monitor.core import setup as core

ROOT = Path(__file__).resolve().parents[1]


def read(name: str) -> str:
    return " ".join((ROOT / name).read_text(encoding="utf-8").split())


def test_wm99_operating_names_the_revert_command_and_never_claims_a_revert():
    text = read("docs/operating.md")
    assert core.REVERT_NETWORK_COMMAND in text and "revert-wanted" in text
    assert "It never says they were reverted" in text


def test_wm46_operating_describes_the_windows_first_main_and_its_unsure_answer():
    text = read("docs/operating.md")
    assert "A Windows computer as the first main" in text
    assert "exit 2" in text and "coordinator-worker" in text
    assert "which cannot be the main" not in text


def test_wm53_operating_no_longer_lists_windows_among_the_refusals_of_the_check():
    text = read("docs/operating.md")
    assert "when it is Windows (`target_windows`)" not in text
    assert "no longer refuses Windows" in text


def test_wm46_the_changelog_entry_for_the_windows_main_is_tagged_m17():
    text = read("CHANGELOG.md")
    start = text.index("A Windows computer can be the first main")
    assert "(M17)" in text[start : start + 2500]
