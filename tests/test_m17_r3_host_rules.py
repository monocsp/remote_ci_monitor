"""rcmw 가 Windows 에서 내는 `os_release` 의 표(`rust/rcmw/src/host.rs` 의 `windows_release`)가
Python 의 `platform.release()` 표와 같은가 — B-F8.

Python 3.12 부터 `platform` 은 `_WIN32_CLIENT_RELEASES` · `_WIN32_SERVER_RELEASES` 를
`(주, 부, 빌드)` 표로 둔다(Windows 11 은 22000, Server 2025 는 26100 …). rcmw 는 그 표를 그대로
옮겼다. 3.11 은 다른 표(`(주, 부)` 만 보고 Windows 11 도 `10`)를 써서 같은 PC 의 3.11 워커와는
값이 다를 수 있다 — 그 일은 이 시험이 이름을 적어 둔다(`test_b_f8_python_311_names_windows_11_ten`).
"""

from __future__ import annotations

import platform
import re
from pathlib import Path

import pytest

HOST_RS = Path(__file__).resolve().parent.parent / "rust" / "rcmw" / "src" / "host.rs"


def rust_table(name: str) -> list[tuple[tuple[int, int, int], str]]:
    text = HOST_RS.read_text(encoding="utf-8")
    m = re.search(rf"const {name}: \[\(\(u32, u32, u32\), &str\); \d+\] = \[(.*?)\];", text, re.S)
    assert m, f"no `const {name}` table in host.rs"
    rows = re.findall(r'\(\((\d+), (\d+), (\d+)\), "([^"]+)"\)', m.group(1))
    assert rows, name
    return [((int(a), int(b), int(c)), label) for a, b, c, label in rows]


@pytest.mark.skipif(
    not hasattr(platform, "_WIN32_CLIENT_RELEASES")
    or not isinstance(platform._WIN32_CLIENT_RELEASES, list),
    reason="this Python's platform.release() uses the older (major, minor) tables",
)
def test_b_f8_the_rust_release_tables_are_the_pythons_platform_tables():
    assert rust_table("CLIENT") == platform._WIN32_CLIENT_RELEASES
    rust, python = rust_table("SERVER"), platform._WIN32_SERVER_RELEASES
    # Server 2025(빌드 26100)의 줄은 3.12 의 뒤 패치에서야 들어왔다(3.12.10 에 있고 3.12.3 에는
    # 없다). 없는 판의 Python 은 2025 를 2022 로 말한다 — 그 아래 줄은 모든 3.12 가 같다
    below_2025 = (10, 0, 20348)
    assert [r for r in rust if r[0] <= below_2025] == [r for r in python if r[0] <= below_2025]
    if any(label == "2025Server" for _, label in python):
        assert rust == python


@pytest.mark.skipif(
    not hasattr(platform, "_WIN32_CLIENT_RELEASES")
    or isinstance(platform._WIN32_CLIENT_RELEASES, list),
    reason="this Python uses the 3.12 build-number tables",
)
def test_b_f8_python_311_names_windows_11_ten():
    # 3.11 의 표는 `(10, 0)` → `10` 하나다. rcmw 는 3.12 의 표를 따라 22000 부터 `11` 이라 하고,
    # 같은 PC 의 3.11 Python 워커와는 달라진다 — 3.12 이상을 쓰는 것이 같은 값을 얻는 길이다
    assert platform._WIN32_CLIENT_RELEASES[(10, 0)] == "10"
    assert ((10, 0, 22000), "11") in rust_table("CLIENT")
