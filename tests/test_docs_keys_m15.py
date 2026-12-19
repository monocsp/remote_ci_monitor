"""M15 PR3 — 명령 문서가 `rcm presets --keys` 와 `rcm skills install` 의 사본 갱신을 적는다.

대상은 `docs/commands.md` · `docs/commands.ko.md`(명세 `docs/m15-workplan.md`
§4.3 · §4.4 · 행 RQ40). 문서를 읽으므로 이름이 `test_docs_*.py` 다.

낱말이 문서 아무 데나 있어서는 안 된다(`--no-follow` · `updated` · `--force` 는 이미
다른 절에 있다). 그래서 이 PR 이 더하는 절 안에서 찾는다 — 제목에 `presets --keys`
가 든 절과 제목에 `skills install` 이 든 절.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = [
    ("docs/commands.md", "follows the server"),
    ("docs/commands.ko.md", "서버를 따라가는"),
]


def section(text: str, needle: str) -> str:
    """제목 줄에 `needle` 이 든 절 — 그 제목 줄부터 같은 단계 이하의 다음 제목 앞까지."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(#{2,6})\s", line)
        if m and needle in line:
            level = len(m.group(1))
            body = [line]
            for nxt in lines[i + 1 :]:
                n = re.match(r"^(#{1,6})\s", nxt)
                if n and len(n.group(1)) <= level:
                    break
                body.append(nxt)
            return "\n".join(body)
    return ""


@pytest.mark.parametrize("path,follows", DOCS)
def test_rq40_commands_docs_describe_keys_and_the_copy_refresh(path, follows):
    text = (ROOT / path).read_text(encoding="utf-8")

    keys = section(text, "presets --keys")
    assert keys, f"{path} has no section whose heading names `presets --keys`"
    assert "rcm presets --keys" in keys
    assert "--no-follow" in keys, "the refusal for a different server version"
    assert "editable" in keys, "the refusal for a development install"

    refresh = section(text, "skills install")
    assert refresh, f"{path} has no section whose heading names `skills install`"
    for needed in (
        "updated",
        "scripts/rcm/rcm_candidate.py",
        ".bak",
        "symlink",
        "--force",
        follows,
    ):
        assert needed in refresh, (path, needed)
