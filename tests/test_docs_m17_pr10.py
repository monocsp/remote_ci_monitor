"""M17 PR10 문서 잠금: Windows 가 메인이 될 수 있다는 것이 문서에 있고 옛 문장은 없다.

WM64 는 README · usage · commands · operating · PLAN 에 「Windows 는 메인이 될 수 없다」류 문장이 없고
usage 에 Windows 메인의 설치 · 업그레이드 · 방화벽 절이 있는지 본다. WM65 는 CHANGELOG 의
`[Unreleased]` 가 Windows 메인 · 떠나기 · SSH · 설치 · 업그레이드 항목과 결정 448 · 585 를 뒤집었다는 줄을
갖는지 본다.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DOCS = [
    "README.md",
    "README.ko.md",
    "docs/usage.md",
    "docs/usage.ko.md",
    "docs/commands.md",
    "docs/commands.ko.md",
    "docs/operating.md",
    "PLAN.md",
]

# 한 줄 안에서 「코디네이터/빌드 머신은 macOS · Linux 만」이라고 말하는 문장들.
STALE = [
    r"build machine runs macOS or Linux",
    r"coordinator stays on macOS or Linux",
    r"stop on Windows with one line and exit\s+2",
    r"A worker with `implementation = \"rust\"` stops",
    r"빌드 머신은 macOS 나 Linux 에서 돕니다",
    r"`implementation = \"rust\"` 인 워커는 뜨지 않는다",
    r"코디네이터는 두 OS 에서만 돌고",
    r"코디네이터와 Rust 워커는 계속 macOS 와 Linux 전용",
    r"코디네이터와 Rust 워커는 들지 않는다",
]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    m = re.search(rf"^(#+) {re.escape(heading)}\s*$", text, re.M)
    assert m, f"no heading {heading!r}"
    rest = text[m.end() :]
    nxt = re.search(rf"^#{{1,{len(m.group(1))}}} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def test_wm64_no_doc_says_windows_cannot_be_main():  # WM64
    for rel in DOCS:
        text = read(rel)
        for pat in STALE:
            assert not re.search(pat, text), f"{rel}: stale sentence {pat!r}"


def test_wm64_usage_has_a_windows_main_section_en():  # WM64
    sec = section(read("docs/usage.md"), "Windows main: install, upgrade and firewall")
    for word in ("upgrade", "firewall", "Private", "Domain", "standby", "UAC", "network credentials"):
        assert word in sec, f"usage.md Windows main section lacks {word!r}"
    assert "remote address" in sec  # 방화벽 규칙에 원격 주소 범위가 없다


def test_wm64_usage_has_a_windows_main_section_ko():  # WM64
    sec = section(read("docs/usage.ko.md"), "Windows 메인: 설치, 업그레이드, 방화벽")
    for word in ("업그레이드", "방화벽", "개인", "도메인", "대기", "UAC", "네트워크 자격 증명", "원격 주소"):
        assert word in sec, f"usage.ko.md Windows main section lacks {word!r}"


def test_wm64_paths_paths_py_in_plan_structure_and_localappdata_in_usage():  # WM64
    assert re.search(r"^\s*paths\.py\s+#", read("PLAN.md"), re.M)
    for rel in ("docs/usage.md", "docs/usage.ko.md"):
        assert "%LOCALAPPDATA%\rcm" in read(rel), rel


def unreleased() -> str:
    text = read("CHANGELOG.md")
    m = re.search(r"^## \[Unreleased\]\s*$", text, re.M)
    assert m
    rest = text[m.end() :]
    nxt = re.search(r"^## \[", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def test_wm65_changelog_unreleased_has_the_windows_main_entries():  # WM65
    u = unreleased()
    flat = re.sub(r"\s+", " ", u)
    assert re.search(r"Windows (computer|11 computer)[^.]*\bmain\b|coordinator runs on Windows", flat)
    for pat in (
        r"\*\*[^*]*\bretire[^*]*\*\*|retires? as the main",  # 떠나기(은퇴)
        r"\*\*[^*]*\bSSH\b[^*]*\*\*",
        r"\*\*[^*]*\binstall[^*]*\*\*",
        r"\*\*[^*]*\bupgrade[^*]*\*\*",
    ):
        assert re.search(pat, flat), pat
    assert re.search(r"decisions? 448 and 585", flat), "no line that says 448 and 585 were reversed"
    assert re.search(r"revers", flat)
