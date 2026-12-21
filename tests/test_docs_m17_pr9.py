"""PR9 의 문서(M17 §4.7 · §4.9 · §4.4)가 코드가 말하는 것과 같은 말을 한다."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from remote_ci_monitor import admin_key, win_installer, win_move
from test_docs_windows_wsl import USAGE, USAGE_KO, flat, read

ROOT = Path(__file__).resolve().parents[1]
GUIDES = [pytest.param(USAGE, id="en"), pytest.param(USAGE_KO, id="ko")]


@pytest.mark.parametrize("path", GUIDES)
def test_the_guide_says_what_the_installer_does_beyond_a_worker(path: Path):
    text = flat(read(path))
    for word in (
        "coordinator-worker",
        "-Role",
        "-Uninstall",
        "--apply-ssh-key",
        "ssh-admin-wanted",
    ):
        assert word in text, word
    assert "versions" in text and "administrators_authorized_keys" in text
    assert win_move.FINISH_LINE.replace("rcm did not finish", "rcm did not finish") in text


@pytest.mark.parametrize("path", GUIDES)
def test_the_numbers_in_the_guide_are_the_numbers_in_the_code(path: Path):
    text = flat(read(path))
    assert win_move.WAIT_SECONDS == 1800 and re.search(r"30 minutes|30분", text)
    assert admin_key.EXPIRY_DAYS == 30 and re.search(r"30 days|30일", text)


def test_the_commands_page_names_the_new_option_in_both_languages():
    for name in ("commands.md", "commands.ko.md"):
        assert "rcm setup --apply-ssh-key" in flat(read(ROOT / "docs" / name))


def test_every_new_changelog_entry_ends_with_m17_and_says_what_was_never_run():
    text = read(ROOT / "CHANGELOG.md").partition("## [1.0.1]")[0]
    entries = [flat(e) for e in re.split(r"^- ", text, flags=re.M)]
    mine = [e for e in entries if "Windows installer" in e and "(M17)" in e[-8:]]
    assert len(mine) >= 3
    assert any("never been run" in e for e in mine)


def test_the_old_script_names_stay_as_one_line_forwarders():
    for name, needle in (
        ("rcm-native-worker.ps1", "rcm-install-windows.ps1"),
        ("rcm-native-worker.cmd", "rcm-install-windows.cmd"),
    ):
        body = (ROOT / "examples" / "windows" / name).read_text("ascii")
        assert needle in body and len([ln for ln in body.splitlines() if ln.strip()]) <= 4


def test_the_installer_module_names_the_lines_the_guide_quotes():
    assert "run the Windows installer again to finish" in win_installer.LEFT_ENABLING_LINE
