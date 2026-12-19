"""M17 PR9a — 문서가 Windows 의 도구 설치 규칙을 허용 표 그대로 말한다(§4.11).

표의 한 줄이라도 코드와 문서가 다르면 사용자는 존재하지 않는 명령을 믿는다. 그래서 문서의 표는
코드의 `wintools.ALLOWED` 에서 줄을 만들어 맞대 본다.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from remote_ci_monitor.core import wintools

ROOT = Path(__file__).resolve().parents[1]
CONFIGURATION = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
OPERATING = (ROOT / "docs" / "operating.md").read_text(encoding="utf-8")
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def windows_section() -> str:
    start = CONFIGURATION.index("#### Windows workers")
    end = CONFIGURATION.index("**What is compared.**", start)
    return CONFIGURATION[start:end]


def test_the_docs_table_is_the_workers_table_row_for_row():
    section = windows_section()
    rows = re.findall(r"^\| `([^`]+)` \| `([^`]+)` \|$", section, re.M)
    assert dict(rows) == {
        winget_id: subprocess.list2cmdline(tail) for winget_id, tail in wintools.ALLOWED.items()
    }


def test_the_docs_say_what_the_worker_reads_and_what_it_ignores():
    section = windows_section()
    for needle in (
        "never runs the steps you wrote",
        "`--id <id>`",
        "`--version <v>`",
        "[0-9][0-9A-Za-z.+-]{0,31}",
        "`install_admin` is ignored for `windows`",
        "%LOCALAPPDATA%\\Microsoft\\WindowsApps\\winget.exe",
        "never through\n  `PATH` or the current folder",
        "the ones above without `--scope user` (Rustup, the Visual Studio Build Tools and Node.js)",
        "the explanation is cut (ending in `…`) and the command stays whole",
        "is itself too long ends in `…` and the line says it was cut",
        "already there, not changed",
        "it installs nothing and lists the commands to type",
        "version differs",
        "the default answer is no",
        "does not stop the install",
    ):
        assert needle in section, needle


def test_the_docs_name_the_five_variables_a_windows_bin_dir_may_start_with():
    flat = " ".join(CONFIGURATION.split())
    assert (
        "each starts with one of `%LOCALAPPDATA%` `%USERPROFILE%` `%APPDATA%` `%ProgramFiles%` "
        "`%ProgramData%` and goes into a folder below it"
    ) in flat
    assert "a drive path such as `C:\\tools` is not taken" in flat


def test_the_docs_list_the_windows_key_wherever_the_os_keys_are_listed():
    assert "the install keys are `darwin`, `linux`, `windows` and\n`any`" in CONFIGURATION
    assert "`install_argv` keys are `darwin`, `linux`, `windows` and `any`" in CONFIGURATION
    assert "darwin · linux · windows · any" in CONFIGURATION
    assert "Windows workers" in OPERATING


def test_the_changelog_names_the_feature_and_ends_with_the_milestone():
    entry = next(
        block
        for block in CHANGELOG.split("\n- ")
        if block.startswith("**A Windows computer installs the build tools it lacks")
    )
    assert entry.rstrip().endswith("(M17)")
    assert "never" in entry and "install_admin" in entry and "UAC" in entry
