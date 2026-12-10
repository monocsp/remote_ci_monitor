"""M11 PR1 — 문서가 재사용을 말한다(영 · 한 · 서버 예시 · 변경 기록).

`docs/m11-workplan.md` §4.4 · §4.5 · §5 의 PR1 문서 목록. 명령 표의 옵션 잠금은
`tests/test_docs_front_door.py` 가 맡는다(`--no-reuse` 는 거기서 빨개지고 여기서도 본다).
"""

from __future__ import annotations

from pathlib import Path

# 1.0.0 릴리스 뒤에는 이 항목이 `[Unreleased]` 가 아니라 `[1.0.0]` 절에 있다 — 그 절을 읽는다
import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "server.toml"
TEMPLATE = ROOT / "src" / "remote_ci_monitor" / "templates" / "server.toml"
CONFIGURATION = ROOT / "docs" / "configuration.md"
COMMANDS = (ROOT / "docs" / "commands.md", ROOT / "docs" / "commands.ko.md")
CHANGELOG = ROOT / "CHANGELOG.md"


def test_the_server_example_and_its_template_are_the_same_bytes_and_show_the_new_names():
    assert EXAMPLE.read_bytes() == TEMPLATE.read_bytes()
    text = EXAMPLE.read_text(encoding="utf-8")
    assert "# reuse = false" in text  # `gate` 의 한 줄 — tree 제출은 적지 않아도 재사용한다
    assert "RCM_REUSED_FROM" in text  # 알림 env 주석


def test_the_configuration_guide_explains_the_reuse_key_and_the_notify_env():
    text = CONFIGURATION.read_text(encoding="utf-8")
    assert "RCM_REUSED_FROM" in text
    assert "reuse = true" in text and "reuse = false" in text
    for word in ("git_ref_unmarked", "shared_group", "join_duplicates_off", "probes_empty"):
        assert word in text, word
    assert "7 days" in text  # 유효 기간(상한 168시간)


def test_the_configuration_guide_states_what_a_carried_value_blocks_and_what_report_stale_covers():
    text = CONFIGURATION.read_text(encoding="utf-8")
    # R1 — 이어 쓴 값으로 집은 잡은 영영 원본이 못 된다. 풀리는 것은 새 제출의 재사용뿐이다
    assert "lifts both" not in text
    assert "that job itself stays excluded" in " ".join(text.split())  # 줄바꿈을 접는다
    # R3 — `report_stale` 의 세 번째 까닭
    row = next(ln for ln in text.splitlines() if ln.startswith("| `report_stale`"))
    assert "in the future" in row


@pytest.mark.parametrize("path", COMMANDS, ids=lambda p: p.name)
def test_both_command_guides_name_the_no_reuse_option(path: Path):
    assert "--no-reuse" in path.read_text(encoding="utf-8")


def test_the_changelog_unreleased_section_carries_the_reuse_entry():
    text = CHANGELOG.read_text(encoding="utf-8")
    unreleased = text.split("## [1.0.0]", 1)[1].split("\n## [", 1)[0]
    assert "reuse" in unreleased.lower()
    assert "--no-reuse" in unreleased and "reused_from" in unreleased
