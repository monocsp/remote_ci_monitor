"""`rcm check --preset` · `--json` 의 문서(M14 PR1, 결정 719).

키 표는 두 사용 안내서의 게이트 절 아래 `####` 소절 하나에 있다. 이 시험은 대역에 진짜
`rcm check --json --preset app` 을 돌려 나온 키와 표의 첫 칸을 차례까지 견준다(CJ42). 명령
안내서 둘의 `rcm check` 행이 두 플래그를 적고 그 소절로 링크하는지도 본다(CJ28).
"""

from __future__ import annotations

import json
import re

import pytest

from fake_rcm_http import FakeRcm
from remote_ci_monitor import __version__, cli
from test_docs_m5 import COMMANDS, COMMANDS_KO, USAGE, USAGE_KO, read

HEADS = {USAGE: "#### Checking for one preset, as JSON", USAGE_KO: "#### 프리셋 하나만, JSON 으로"}
ANCHORS = {
    COMMANDS: "usage.md#checking-for-one-preset-as-json",
    COMMANDS_KO: "usage.ko.md#프리셋-하나만-json-으로",
}
GATE = {USAGE: "### A gate from start to finish", USAGE_KO: "### 게이트 한 바퀴"}


def key_table(path) -> list[tuple[str, str]]:
    """그 소절의 첫 표 → (첫 칸, 둘째 칸) 목록. 첫 칸의 백틱은 벗긴다."""
    text = read(path)
    head = HEADS[path]
    assert head in text, f"{path.name} has no {head!r}"
    assert text.index(GATE[path]) < text.index(head), "the key table sits under the gate section"
    body = text.split(head, 1)[1]
    got: list[tuple[str, str]] = []
    started = False
    for line in body.splitlines():
        if line.startswith("|"):
            started = True
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if set(cells[0]) <= {"-", ":"} or cells[0] in ("key", "키"):
                continue
            got.append((cells[0].strip("`"), cells[1]))
        elif started:
            break
    return got


@pytest.fixture
def produced_keys(monkeypatch, tmp_path) -> list[str]:
    """진짜 `rcm check --json --preset app` 이 내는 키 — 맨 위, 그다음 `rows[].`."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    for var in ("XDG_CONFIG_HOME", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    fake = FakeRcm()
    try:
        monkeypatch.setenv("RCM_SERVER", fake.url)
        monkeypatch.setenv("RCM_TOKEN", "t")
        fake.route("GET", "/api/whoami", {"name": "alice", "admin": False})
        fake.route("GET", "/api/health", {"ok": True, "version": __version__})
        fake.route(
            "GET",
            "/api/status",
            {
                "presets": [{"name": "app", "placement": "pool", "pool": "default", "pools": []}],
                "server": {"lanes": 1, "workers": []},
            },
        )
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.main(["check", "--json", "--preset", "app"])
        doc = json.loads(buf.getvalue())
    finally:
        fake.close()
    assert doc["check_version"] == 1
    return [*doc, *(f"rows[].{k}" for k in doc["rows"][0])]


@pytest.mark.parametrize("path", [USAGE, USAGE_KO], ids=["en", "ko"])
def test_cj42_key_table_matches_what_rcm_check_prints(path, produced_keys):
    # CJ42
    table = key_table(path)
    keys = [k for k, _ in table]
    # 표는 맨 위 키 다섯, `rows` 의 항목 키 넷을 차례대로 적는다
    assert produced_keys[:5] == ["check_version", "ok", "exit", "presets", "rows"]
    assert keys == produced_keys
    assert dict(table)["check_version"].startswith("`1`")


def test_cj42_both_tables_have_the_same_first_column():
    # CJ42
    assert [k for k, _ in key_table(USAGE)] == [k for k, _ in key_table(USAGE_KO)]


@pytest.mark.parametrize("path", [COMMANDS, COMMANDS_KO], ids=["en", "ko"])
def test_cj28_command_guides_name_both_flags_and_link_the_table(path):
    # CJ28
    text = read(path)
    rows = [line for line in text.splitlines() if line.startswith("| `rcm check ")]
    assert len(rows) == 1, rows
    line = rows[0]
    assert "[--preset NAME]…" in line and "[--json]" in line
    assert "`warn`" in line and ANCHORS[path] in line
    assert re.search(r"exit|종료", line)
