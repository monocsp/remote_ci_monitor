"""M17 PR6 — 문서와 어휘의 잠금: Windows 에서 SSH 양쪽(docs/m17-workplan.md §4.4 · F62)."""

from __future__ import annotations

import re
from pathlib import Path

from remote_ci_monitor.core import sshfiles as sf

ROOT = Path(__file__).resolve().parent.parent


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    start = text.index(heading)
    nxt = re.search(r"^#{2,3} ", text[start + len(heading) :], re.M)
    return text[start : start + len(heading) + (nxt.start() if nxt else len(text))]


def test_wm114_operating_names_both_new_words_and_no_longer_lists_windows_as_a_reason():
    body = section(read("docs/operating.md"), "## SSH to workers")
    # 닫힌 어휘: 문서의 이유 낱말은 서브가 보낼 수 있는 낱말이다. 옛 `windows` 는 받기만 한다
    for word in ("admin_keys_need_elevation", "keys_file_shared", "sshd_off", "wsl"):
        assert f"`{word}`" in body, word
        assert word in sf.WHY_FROM_SUB
    assert "`wsl`, `windows`" not in body and "old word `windows`" in body
    assert "administrators_authorized_keys" in body and "rcm setup --apply-ssh-key" in body


def test_wm91_operating_says_where_the_windows_key_goes_and_how_the_include_is_written():
    body = " ".join(section(read("docs/operating.md"), "## SSH to workers").split())
    for word in (
        ".ssh\\authorized_keys",
        "SYSTEM and Administrators",
        "forward slashes",
        "never writes to `administrators_authorized_keys`",
        "30 days",
        "sends no offer",
        "key it last received",
        "names this pairing",
        "31 days",
        "cannot replace it or its folder",
        "For one day after the worker received the key",
        "cannot tell whether the coordinator dropped its key",
        "run the installer again or wait for the expiry",
    ):
        assert word in body, word


def test_wm168_the_usage_guides_name_the_windows_reasons_and_not_wsl_or_windows():
    assert "WSL or Windows" not in read("docs/usage.md")
    assert "WSL · Windows" not in read("docs/usage.ko.md")
    assert "an administrator account on Windows" in read("docs/usage.md")
    assert "Windows 의 관리자 계정" in read("docs/usage.ko.md")


def test_wm114_the_changelog_names_the_windows_ssh_line():
    text = read("CHANGELOG.md")
    unreleased = text[text.index("## [Unreleased]") :]
    unreleased = unreleased[: unreleased.index("\n## [", 5)]
    assert "(M17)" in unreleased and "administrators_authorized_keys" in unreleased
