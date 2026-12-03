"""코디네이터 고르기의 순수한 규칙(M8 §4.3 · 결정 556 · 557) — 찾은 서버를 줄로 만들고, 한 대면 쓰고
여러 대면 묻는다. 입출력은 없다(화면 · 질문은 `setup.py`).

- 줄: `(이름, 포트)` 마다 하나이고 그 이름 · 포트로 온 답의 주소를 그 줄에 합친다. 이름 · 주소 ·
  판은 서버가 보낸 글이라 찍기 전에 `clean_text` 로 정리한다(제어 · bidi · 보이지 않는 글자).
- 판정: 막힘(`ServerSearch.error`)이 있으면 찾은 것이 있어도 막힘이다. 없음과 막힘을 한 가지로
  보지 않는다(fail-open 금지). 막힘 · 없음 뒤의 일은 이 모듈이 아니라 M9 의 몫이다.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from remote_ci_monitor.core.doctor import clean_text

#: 여러 대일 때 묻는 말
PROMPT = "number, r to search again, or an address"

#: 줄의 이름 · 판에 남기는 글자 수(서버가 긴 글을 보내 줄이 넘치지 않게)
NAME_MAX = 64
VERSION_MAX = 32
ADDRESS_MAX = 200

BLOCKED, NONE, ONE, SEVERAL = "blocked", "none", "one", "several"


@dataclass(frozen=True)
class Row:
    """목록의 한 줄 — 정리가 끝난 글이다. `addresses` 는 `http://<주소>:<포트>` 이고 첫 번째가
    신청할 곳(`url`)이다."""

    name: str
    addresses: tuple[str, ...]
    version: str

    @property
    def url(self) -> str:
        return self.addresses[0]


@dataclass(frozen=True)
class Answer:
    """고르기 질문의 답 하나. `kind` 는 `number`(`number` 가 목록 안의 번호) · `range`(숫자인데
    목록 밖) · `again`(다시 찾기) · `address`(`text` 가 친 주소 그대로) · `bad`(그 밖)."""

    kind: str
    number: int | None = None
    text: str = ""


def rows(found: Iterable[Any]) -> tuple[Row, ...]:
    """`Found` 들 → 줄들. 같은 `(이름, 포트)` 는 한 줄이고 주소는 처음 본 순서로 합친다."""
    grouped: dict[tuple[str, int], dict[str, Any]] = {}
    for f in found:
        entry = grouped.setdefault((f.name, f.port), {"addresses": [], "version": f.version})
        targets = [str(ip) for ip in f.ips] or [str(f.host).rstrip(".")]
        for target in targets:
            url = clean_text(f"http://{target}:{f.port}", ADDRESS_MAX)
            if url not in entry["addresses"]:
                entry["addresses"].append(url)
        if not entry["version"]:
            entry["version"] = f.version
    out = []
    for (name, _port), entry in grouped.items():
        out.append(
            Row(
                name=clean_text(name, NAME_MAX) or "(unnamed)",  # mutcheck: m8-pick-row-not-cleaned
                addresses=tuple(entry["addresses"]),
                version=clean_text(entry["version"], VERSION_MAX) or "?",
            )
        )
    return tuple(out)


def row_line(number: int, row: Row) -> str:
    """`<n>) <name>  <addresses>  rcm <version>`."""
    return f"{number}) {row.name}  {', '.join(row.addresses)}  rcm {row.version}"


def coordinator_line(row: Row, *, only: bool) -> str:
    """기기 화면에 코드 앞에 더하는 줄 — 어느 코디네이터에 신청하는지."""
    tail = " (the only one that answered)" if only else ""
    return f"coordinator: {row.name} {row.url}{tail}"


def classify(search: Any) -> str:
    """찾기 결과 → `blocked` · `none` · `one` · `several`. 오류가 있으면 찾은 것이 있어도
    막힘이다."""
    if search.error is not None:  # mutcheck: m8-search-blocked-drawn-as-none
        return BLOCKED
    count = len(rows(search.found))
    if count == 0:
        return NONE
    return ONE if count == 1 else SEVERAL


def read_answer(text: str, count: int) -> Answer:
    """사람이 친 답을 읽는다. 숫자는 ASCII 0-9 만 받는다(`"²".isdigit()` 은 참이다)."""
    answer = text.strip()
    if answer.isascii() and answer.isdecimal():
        number = int(answer)
        if 1 <= number <= count:
            return Answer("number", number=number)
        return Answer("range")
    if answer.lower() == "r":
        return Answer("again")
    if answer.lower().startswith(("http://", "https://")):
        return Answer("address", text=answer)
    return Answer("bad")
