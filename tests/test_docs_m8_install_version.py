"""M8 PR3 — 한 줄 설치 스크립트의 판과 설명서가 맞는다(docs/m8-workplan.md §5 의 「판 맞춤 시험」).

릴리스 커밋이 `rcm-install.sh` 의 `@RCM_VERSION@` 를 그 판의 `x.y.z` 로 바꾼다(결정 575). 찍지
않은 판은 `dev` 의 자리 표시이고, 찍은 판은 `__version__` 과 같아야 한다 — 어긋나면 README 의 줄이
다른 판의 wheel 을 받는다. 설명서는 설치 프로그램의 플래그를 모두 적고 영어 · 한국어가 같은 것을
말한다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from remote_ci_monitor import __version__, install

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "examples" / "install" / "rcm-install.sh"
PLACEHOLDER = "@RCM_VERSION@"
FLAGS = ("--role", "--server", "--pair", "--pool", "--lanes", "--bind", "--remove", "--wheel")


def stamp() -> str:
    found = re.findall(r'^RCM_VERSION="([^"]*)"$', SCRIPT.read_text(encoding="utf-8"), re.M)
    assert len(found) == 1, found
    return found[0]


def test_the_script_carries_exactly_one_stamp_line():
    assert stamp()


def test_the_stamp_is_the_placeholder_or_this_release():
    # 릴리스 커밋이 찍은 뒤에는 `__version__` 과 같아야 한다
    assert stamp() in (PLACEHOLDER, __version__), (stamp(), __version__)


def test_the_placeholder_appears_only_where_the_release_commit_replaces_it():
    text = SCRIPT.read_text(encoding="utf-8")
    lines = [
        ln for ln in text.splitlines() if PLACEHOLDER in ln and not ln.lstrip().startswith("#")
    ]
    assert lines == [f'RCM_VERSION="{PLACEHOLDER}"'] or stamp() != PLACEHOLDER


def test_the_installer_parses_exactly_the_documented_python_flags():
    parser_flags = set(
        re.findall(r'add_argument\("(--[a-z-]+)"', Path(install.__file__).read_text())
    )
    assert parser_flags == {f for f in FLAGS if f != "--wheel"}


@pytest.mark.parametrize("name", ["usage.md", "usage.ko.md"])
def test_the_usage_guide_names_every_installer_flag(name):
    text = (ROOT / "docs" / name).read_text(encoding="utf-8")
    section = text.split("rcm-install.sh", 1)[1]
    for flag in FLAGS:
        assert f"`{flag}" in section, (name, flag)
    assert "rcm web" in section and "# added by rcm-install" in section


def test_contributing_tells_the_release_to_stamp_the_script():
    text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert PLACEHOLDER in text and "test_docs_m8_install_version" in text


def test_the_operating_guide_describes_rcm_web():
    text = (ROOT / "docs" / "operating.md").read_text(encoding="utf-8")
    assert "`rcm web [--config PATH]`" in text
