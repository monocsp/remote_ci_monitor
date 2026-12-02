"""문서 문면 잠금(M5c) — 명령 안내(docs/commands*.md)의 `rcm discover` 행, 사용 안내
(docs/usage*.md) 2절 「Opening it to other computers」 의 `advertise`, 3절의 「같은 네트워크면
`server` 를 비워도 된다」, 보안 문서의 「발견 응답에 비밀 없음」, `examples/server.toml` 의
`advertise` 줄(주석 허용), CHANGELOG `[Unreleased]` 의 discovery. 명세는 docs/m5c-workplan.md §4.

test_docs_m5 처럼 정규식과 절 스캔만 한다. 구현보다 먼저 썼다(test-first) — 문서가 없으면 빨갛다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from remote_ci_monitor.config import load_server_config
from test_docs_m5 import (
    CHANGELOG,
    COMMAND_TABLE,
    COMMANDS,
    COMMANDS_KO,
    OPERATING,
    SERVER_TOML,
    USAGE,
    USAGE_KO,
    commands_section,
    has,
    korean_docs,
    paragraphs,
    read,
    unreleased,
)
from test_docs_m5b import section, table_row
from test_docs_m5t import flat, h3, numbered

COMMAND_GUIDES = [pytest.param(COMMANDS, id="en"), pytest.param(COMMANDS_KO, id="ko")]
USAGE_GUIDES = [pytest.param(USAGE, id="en"), pytest.param(USAGE_KO, id="ko")]
#: 사용 안내 2절의 하위 절 — 빌드 머신을 다른 컴퓨터에 여는 법
OPENING = {USAGE: "Opening it to other computers", USAGE_KO: "다른 컴퓨터에 열기"}

SAME_NETWORK = r"same (network|Wi-?Fi|LAN)|같은 (네트워크|Wi-?Fi|LAN|와이파이|내부망)"
#: 서버가 하나뿐이면 `server` 를 비워도 된다는 문장(두 언어)
MAY_BE_EMPTY = (
    r"can leave `server` out of its config and rcm will use it"
    r"|설정에서 `server` 를 아예 빼도 된다\. rcm 이 그걸 쓴다"
)
#: 다른 네트워크면 주소를 직접 적는다
BY_HAND = (
    r"on another network, or its `advertise` is off — put its address in the file by hand"
    r"|다른 네트워크에 있거나 `advertise` 가 꺼진 것이다\. 그럴 땐 주소를 직접 적는다"
)


# ── 명령 안내 · 사용 안내 · 보안 문서(en · ko) ────────────────────────────────


@pytest.mark.parametrize("path", USAGE_GUIDES)
def test_usage_section_3_says_server_may_be_left_empty_on_the_same_network(path: Path):
    sec = flat(numbered(read(path), 3))
    assert "rcm discover" in sec, path.name
    assert has(sec, SAME_NETWORK, re.I), f"{path.name} §3 never mentions the same network"
    assert has(sec, MAY_BE_EMPTY), f"{path.name} §3 does not say `server` may be left out"
    assert has(sec, BY_HAND), f"{path.name} §3 does not say what to do on another network"


@pytest.mark.parametrize("path", USAGE_GUIDES)
def test_usage_opening_the_build_machine_mentions_advertise_and_tailscale(path: Path):
    """빌드 머신을 여는 절이 광고를 끄는 키와 이름을 바꾸는 키를 말하고, 다른 네트워크에서 닿는
    Tailscale 주소를 `bind` 의 첫 예로 든다."""
    sec = flat(h3(numbered(read(path), 2), OPENING[path]))
    for word in ("`advertise = false`", "`advertise_name`", "`_rcm._tcp`", "`bind`", "Tailscale"):
        assert word in sec, f"{path.name} '### {OPENING[path]}' lacks {word}"


def test_security_notes_say_the_discovery_response_carries_no_secret():
    hits = [p for p in paragraphs(section(read(OPERATING), "Security notes")) if "Discovery" in p]
    assert hits, "operating.md Security notes never mention discovery"
    assert "never tokens, presets or paths" in flat(hits[0]), hits


def test_korean_docs_say_the_discovery_response_carries_no_secret():
    """발견 응답에는 서버 이름 · 포트 · 버전 · 레인 수 · LAN 주소만 있고 토큰 · 프리셋 · 경로는
    없다 — 한국어 문서 어딘가가 말한다."""
    assert has(korean_docs(), r"토큰[ ,·]+프리셋[ ,·]+경로"), (
        "no Korean document says discovery answers carry no tokens, presets or paths"
    )


@pytest.mark.parametrize("path", COMMAND_GUIDES)
def test_commands_table_has_a_discover_row(path: Path):
    row = table_row(commands_section(path, COMMAND_TABLE), "discover")
    assert "--json" in row and "--timeout" in row, row


# ── examples/server.toml ─────────────────────────────────────────────────────


def test_example_server_toml_shows_advertise():
    # 주석이어도 되고 살아 있어도 된다 — 키 이름과 `=` 가 줄 머리에 있어야 한다
    text = read(SERVER_TOML)
    assert has(text, r"^\s*#?\s*advertise\s*=\s*(true|false)"), "no `advertise =` in server.toml"


def test_example_server_toml_still_loads():
    """예시는 실제로 읽힌다 — `advertise` 줄을 살려 두었다면 검증도 통과해야 한다."""
    cfg = load_server_config(SERVER_TOML, environ={}, check_tools=False)
    assert cfg.preset("ok") is not None


# ── CHANGELOG ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("pattern", [r"rcm discover", r"\badvertise\b", r"discover"])
def test_changelog_unreleased_mentions_discovery(pattern: str):
    sec = unreleased(read(CHANGELOG))
    assert has(sec, pattern, re.M | re.I), f"[Unreleased] lacks /{pattern}/"


def test_docs_paths_exist():
    for p in (COMMANDS, COMMANDS_KO, USAGE, USAGE_KO, OPERATING, CHANGELOG, SERVER_TOML):
        assert Path(p).is_file(), p
