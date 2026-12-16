"""M15 PR4 — `docs/commands.md` 와 `docs/commands.ko.md` 의 `rcm logs` 줄(행 RQ41).

stdout 은 잡의 로그 바이트 전체뿐이고 서버 찾기 줄(`server: found …`)은 stderr 라고
두 언어 모두 말한다.
기준 커밋에서는 두 줄에 `stdout` 이 없어 빨갛다.
"""

from __future__ import annotations

from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def logs_row(name: str) -> str:
    rows = [
        ln
        for ln in (DOCS / name).read_text(encoding="utf-8").splitlines()
        if ln.startswith("| `rcm logs N")
    ]
    assert len(rows) == 1, (name, rows)
    return rows[0]


def test_rq41_commands_docs_say_logs_stdout_is_the_whole_log_and_found_line_is_stderr():
    en = logs_row("commands.md")
    for word in ("stdout", "whole log", "stderr", "server: found"):
        assert word in en, (word, en)
    ko = logs_row("commands.ko.md")
    for word in ("stdout", "로그 전체", "stderr", "server: found"):
        assert word in ko, (word, ko)
