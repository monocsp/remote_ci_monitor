"""RQ20 — 병렬 잡의 고정 포트와 `rcm check` 의 클라이언트 하한을 문서가 말한다(M15 PR6).

명세: docs/m15-workplan.md §4.6 · §7 의 RQ20. 영어 원문과 한국어 거울을 같이 본다.
**구현보다 먼저 썼다(test-first).**
"""

from __future__ import annotations

import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"


def section(name: str, heading: str) -> str:
    """`heading` 줄부터 같은 깊이 이하의 다음 제목 앞까지."""
    lines = (DOCS / name).read_text(encoding="utf-8").splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.strip() == heading]
    assert starts, f"{name} has no {heading!r} section"
    depth = len(heading) - len(heading.lstrip("#"))
    body: list[str] = []
    in_fence = False
    for ln in lines[starts[0] + 1 :]:
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
        m = re.match(r"(#+) ", ln)
        if not in_fence and m and len(m.group(1)) <= depth:
            break
        body.append(ln)
    return "\n".join(body)


def need(name: str, heading: str, *phrases: str) -> None:
    text = section(name, heading)
    missing = [p for p in phrases if p not in text]
    assert not missing, f"{name} {heading!r} does not say {missing}"


def test_rq20_usage_explains_parallel_jobs_and_fixed_ports():
    need(
        "usage.md",
        "### Jobs that run at the same time",
        "port 0",
        "concurrency_group",
        'concurrency_scope = "host"',
        "Address already in use",
        "lanes",
    )


def test_rq20_usage_ko_mirrors_parallel_jobs_and_fixed_ports():
    need(
        "usage.ko.md",
        "### 동시에 도는 잡",
        "포트 0",
        "concurrency_group",
        'concurrency_scope = "host"',
        "Address already in use",
        "lanes",
    )


def test_rq20_commands_rcm_check_explains_the_client_floor():
    need(
        "commands.md",
        "## Keeping the client current",
        "rcm check",
        "min_client_version",
        "only when the wire contract breaks",
        "below min client v",
        "older",
    )


def test_rq20_commands_ko_rcm_check_explains_the_client_floor():
    need(
        "commands.ko.md",
        "## 클라이언트를 최신으로",
        "rcm check",
        "min_client_version",
        "와이어 계약이 깨질 때만",
        "below min client v",
        "older",
    )


# RQ20 검토 1 — 바닥 문장은 서버가 실제로 보내는 값(바닥들의 최댓값)과 맞아야 한다
def test_rq20_commands_floor_sentence_names_the_feature_floors():
    need(
        "commands.md",
        "## Keeping the client current",
        "highest",
        "submission token",
        "`[presets.retry]`",
    )
    need(
        "commands.ko.md",
        "## 클라이언트를 최신으로",
        "가장 높은",
        "제출 토큰",
        "`[presets.retry]`",
    )


# RQ20 검토 2 — 세 방식(follow · installed · pin)과 꼬리 셋을 바르게 부른다
def test_rq20_commands_names_the_follow_modes_and_tails():
    need(
        "commands.md",
        "## Keeping the client current",
        "`RCM_CLIENT_VERSION` unset",
        "`following`",
        "`not following",
        "`pinned by",
    )
    need(
        "commands.ko.md",
        "## 클라이언트를 최신으로",
        "`RCM_CLIENT_VERSION` 을 두지 않은",
        "`following`",
        "`not following",
        "`pinned by",
    )


# RQ20 검토 5 — 한 프리셋의 두 잡도 자리가 되면 같이 돈다
def test_rq20_usage_says_two_jobs_of_one_preset_also_overlap():
    need("usage.md", "### Jobs that run at the same time", "including two of one preset")
    need("usage.ko.md", "### 동시에 도는 잡", "한 프리셋의 두 잡도")
