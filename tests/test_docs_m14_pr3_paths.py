"""문서 잠금 — Windows 에서 rcm 의 파일이 있는 곳 (docs/m14-workplan.md §4.9, WM66 · WM107 · WM119).

사용 안내의 Windows 절이 새 배치와 옛 배치를 모두 말하고, 코드가 찍는 「옮기는 중」 줄을 그대로
인용하는지 본다. 코드의 문장이 바뀌면 이 시험이 빨개진다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from remote_ci_monitor import paths
from test_docs_m5t import flat
from test_docs_windows_install import GUIDES, part
from test_docs_windows_wsl import CONFIGURATION, USAGE, USAGE_KO, read

NEW = "%LOCALAPPDATA%\\rcm"
OLD = ("%USERPROFILE%\\.config\\rcm", "%USERPROFILE%\\.local\\share\\rcm-worker")


@pytest.mark.parametrize("path", GUIDES)
def test_the_windows_guide_says_where_the_files_are_and_what_wins(path: Path):
    said = flat(part(path, 0))
    for place in (NEW, *OLD, "%USERPROFILE%\\.local\\state\\rcm", "%USERPROFILE%\\.cache\\rcm"):
        assert place in said, place
    for subfolder in ("config", "data", "worker", "state", "cache", "logs"):
        assert f"`{subfolder}`" in said, subfolder
    for given in ("--config", "data_dir", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        assert given in said, given


@pytest.mark.parametrize("path", GUIDES)
def test_the_guide_quotes_the_moving_line_the_code_prints(path: Path):
    assert paths.MOVING_LINE in flat(part(path, 0))


@pytest.mark.parametrize("path", GUIDES)
def test_the_log_is_named_in_both_places(path: Path):
    said = flat(read(path))
    assert "%LOCALAPPDATA%\\rcm\\logs\\worker.log" in said
    assert "%USERPROFILE%\\.local\\share\\rcm-worker\\worker.log" in said


def test_the_configuration_guide_names_the_new_cache_place():
    said = flat(read(CONFIGURATION))
    assert "%LOCALAPPDATA%\\rcm\\cache" in said
    assert re.search(r"on Windows `%LOCALAPPDATA%\\rcm\\cache`", said)


def test_the_two_guides_agree_on_the_places():
    for place in (NEW, *OLD):
        assert place in read(USAGE) and place in read(USAGE_KO), place
