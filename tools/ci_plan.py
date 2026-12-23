#!/usr/bin/env python3
"""rcm-ci 가 무엇을 돌릴지 정한다 — 이미 시험한 파일은 다시 시험하지 않는다.

  python tools/ci_plan.py [--repo PATH] [--head SHA] [--slug OWNER/REPO] [--context rcm/ci]
                          [--creator LOGIN] [--max-age-days 7] [--limit 30] [--anonymous]

stdout 에 네 줄을 쓰고 0 으로 끝난다.

  plan=reuse|docs|full
  green=<40자 sha, full 이면 빈 값>
  reason=<한국어 한 줄, 120자까지>
  since=<마지막 전체 실행의 시각, 2026-12-03T01:02:03Z 꼴, full 이면 빈 값>

규칙은 하나다. HEAD 의 조상(HEAD 자신은 아니다) 가운데 그 커밋의 **최신** `rcm/ci` 상태가
`success` 이고 `monocsp` 가 올렸고 마지막 전체 실행이 7일 안인 것을 G 라 하자. G 와 HEAD 사이에

  - 다른 파일이 없으면 `reuse`,
  - 다른 파일이 모두 문서면 `docs`,
  - 그 밖에는 `full` 이다. 여럿이면 `reuse` 가 `docs` 를 이긴다.

7일은 G 의 초록이 아니라 마지막 **전체** 실행부터 잰다. 아니면 건너뛴 초록이 다음 건너뛰기의
근거가 되어 전체 시험 없이 몇 주가 간다. 그 시각은 상태의 설명에서 읽는다(`full_run_at`).
`rcm job N passed` 는 전체 실행이고 시각은 `created_at` 이다(뒤에 ` · reran N flaky: 이름` 이
붙어도 같다). Rust 시험을 건너뛴 전체 실행에는 ` · rust skipped: no rust change · rust last <시각>`
이 붙고 7일은 그 시각부터 센다. 건너뛴 실행이 시계를 새로 세지 못하므로 Rust 시험은 늦어도 7일
안에 한 번 돈다. 건너뛴 실행의 설명에는
`· full <시각> ·` 이 들어 있다. 이 도구가 `since` 로 낸 값을 스크립트가 다음 상태에 옮겨 적은
것이다. 다른 설명(서버가 올리는 `passed · #N`)은 무엇을 돌렸는지 말하지 않으므로 초록으로 치지
않는다.

모르면 언제나 `full` 이다. GitHub 이 답하지 않거나 거절함, 못 읽는 답, 없는 ref, 뜻밖의 git 출력,
이 도구의 예외가 모두 여기다. 조상 하나의 상태를 못 읽어도 다른 조상을 더 묻지 않고 `full` 로
끝낸다. 이 도구가 틀려도 되는 방향은 `full` 뿐이다.

문서(`is_document`): 레포 뿌리의 `*.md` 와 `LICENSE`, `docs/` 아래 전부, `.claude/` 아래의 `*.md`,
`tests/test_docs_*.py`. 이름은 바이트로 비교하고 이름 바꾸기를 찾지 않는다(옮긴 코드 파일은 지운
코드 파일이다). 앞이나 뒤의 모드가 보통 파일(100644)이 아니면 경로와 상관없이 코드다.

문서 시험 가운데 `scripts/mutcheck.py` 가 부르는 것은 코드다. `docs` 는 mutcheck 를 건너뛴다.
문서 시험이 아닌 파일이 들여오는 것도 코드다(`coupled_docs_tests`). mutcheck 가 부르는
`tests/test_onboarding_findings.py` 가 `test_docs_m5t` 를 들여오므로, 그 파일을 고친 것이 변이의
결과를 바꿀 수 있다. 그렇게 걸린 문서 시험이 들여오는 문서 시험까지 따라간다.

두 커밋의 파일은 `git diff-tree` 가 아니라 `git ls-tree` 목록 둘을 여기서 비교한다. diff 는 설정
(`diff.relative`)과 `.gitmodules`(`ignore = all`)로 파일을 숨길 수 있다.

GitHub 은 `gh api` 로 묻고 토큰은 부른 쪽의 환경 그대로다. `--anonymous` 는 같은 주소를 `urllib` 로
묻는다 — `gh` 도 토큰도 쓰지 않고 `Authorization` 도 보내지 않으며 리다이렉트를 따라가지 않는다.
무엇이든 틀리면 `full` 이고, 초록의 판정(올린 사람 · 설명의 꼴 · 7일)은 같은 `verdict` 다.
차이가 `reuse` 나 `docs` 감인 조상만 묻는다. 코드를 고친 커밋은 요청 없이 `full` 이다.
시험은 `main()` 에 가짜 `statuses` 와 `now` 를 넣는다.

이 파일 하나만 임시 폴더에 복사해 `--repo` 로 써도 된다. 스크립트는 origin/dev 의 것을 꺼내 쓴다.
PR 이 고친 도구로 자기를 판정하지 못하게 하려는 것이다.

종료 코드: 0 네 줄을 썼다 · 2 사용법. 0 이 아니거나 네 줄이 아니면 부른 쪽은 `full` 로 본다.
"""

from __future__ import annotations

import argparse
import ast
import http.client
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, NamedTuple

GIT_TIMEOUT = 60.0
GH_TIMEOUT = 60.0
#: 토큰 없이 공개 상태를 읽는 길(`--anonymous`). 주소는 모듈 상수 하나이고 환경 변수로 바꿀 수 없다
PUBLIC_API = "https://api.github.com"
#: 읽기 하나(연결 · 머리글 · 몸 전부)의 마감. 소켓 한 번의 시간 초과가 아니다
PUBLIC_TIMEOUT = 60.0
#: 한 계획(이 도구 프로세스 하나)의 익명 읽기 전부가 나눠 쓰는 시간 — 첫 읽기를 시작한 때부터 센다
PUBLIC_TOTAL_TIMEOUT = 120.0
#: 마감을 넘겨 버려진 스레드의 소켓은 마감보다 이만큼 더 기다린다 — 마감은 소켓이 아니라 바깥이 건다
PUBLIC_SOCKET_GRACE = 5.0
PUBLIC_CHUNK = 64 * 1024
#: 한 번에 묻는 상태의 수. 이만큼 오면 뒤가 잘렸을 수 있다(쪽을 넘겨 읽지는 않는다)
PUBLIC_PER_PAGE = 100
PUBLIC_MAX_BYTES = 4 * 1024 * 1024
PUBLIC_SHA_RE = re.compile(r"[0-9a-f]{40}")
#: 요청 주소에 들어가는 이름이라 ASCII 만 받고, 점뿐인 저장소 이름(`.` · `..`)은 받지 않는다
PUBLIC_SLUG_RE = re.compile(r"[A-Za-z0-9_-]+/(?!\.+\Z)[A-Za-z0-9._-]+")
REASON_MAX = 120
DEV_REF = "refs/remotes/origin/dev"
MUTCHECK = b"scripts/mutcheck.py"
PLAIN_FILE = "100644"
SUBMODULE = "160000"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

SLUG_RE = re.compile(r"[\w-]+/[\w.-]+")
SHA_RE = re.compile(rb"[0-9a-f]{40}")
BLOB_HEAD_RE = re.compile(rb"([0-9a-f]{40}) blob (\d+)\n")
TREE_ENTRY_RE = re.compile(rb"(\d{6}) (?:blob|commit) ([0-9a-f]{40})\t(.+)", re.S)
DOCS_TEST_RE = re.compile(rb"tests/(test_docs_[^/]*)\.py", re.S)
#: 글로 준 모듈 — `import_module("test_docs_x")` · `"tests/test_docs_x.py::test_a"`
DOCS_TEST_TEXT_RE = re.compile(r"(?:tests[/.])?(test_docs_\w+)(?:\.py)?(?:::.*)?", re.S)
HTTP_RE = re.compile(r"HTTP (\d{3})")
#: 스크립트(`scripts/ci/rcm-ci.sh`)가 올리는 성공의 설명 둘.
#: 뒤에 붙는 꼬리는 다시 돌아 초록이 된 시험의 이름(한 줄)이다. 이름에 ` · ` 가 있으면
#: 다른 꼬리와 섞일 수 있어 알아보지 않는다 — 모르면 초록이 아니다.
#: full 판이 Rust 시험을 건너뛰었으면 ` · rust skipped: no rust change · rust last <시각>` 이
#: 붙는다.
#: 그 시각은 Rust 시험까지 돈 마지막 전체 실행이다(스크립트가 dev 끝의 초록에서 옮겨 적는다).
#: 건너뛴 실행은 자기 `created_at` 으로 7일을 새로 세지 못하고 이 시각을 물려받는다.
#: 그 시각이 없는 「rust skipped」 설명은 초록이 아니다
TIME_RE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"
RERAN_TAIL = r"(?: · reran [0-9]+ flaky: (?:(?! · )[^\n])+)?"
FULL_RUN_RE = re.compile(
    r"rcm job [0-9]+ passed(?: · rust skipped: no rust change · rust last ("
    + TIME_RE
    + r"))?"
    + RERAN_TAIL
)
SKIPPED_RUN_RE = re.compile(
    r"(?:same files as|documents only since) [0-9a-f]{8}"
    r" · full (" + TIME_RE + r") · rcm job [0-9]+" + RERAN_TAIL
)

#: 다른 레포나 다른 객체를 보게 하는 환경 변수(`git rev-parse --local-env-vars` 의 목록과 이름공간).
REPO_ENV = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_CONFIG",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_PARAMETERS",
    "GIT_DIR",
    "GIT_GRAFT_FILE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_NAMESPACE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
)


class Unknown(Exception):
    """읽지 못했다. 메시지는 사람이 읽을 이유이고 계획은 `full` 이다."""


#: 파일 하나의 (모드, blob sha).
Entry = tuple[str, str]
Tree = dict[bytes, Entry]


class Change(NamedTuple):
    """두 커밋 사이에서 다른 경로 하나. 없는 쪽은 None."""

    path: bytes
    old: Entry | None
    new: Entry | None


class Candidate(NamedTuple):
    """조상 하나와 그 조상에서 HEAD 까지의 차이."""

    sha: str
    kind: str  # "same" | "docs" | "code"
    changed: int
    code: tuple[bytes, ...]


class Plan(NamedTuple):
    plan: str
    green: str
    reason: str
    since: str = ""


class Verdict(NamedTuple):
    """커밋 하나의 상태. 초록이면 `since` 가 마지막 전체 실행의 시각이고, 아니면 None 과 이유다."""

    since: datetime | None
    why: str = ""


# ── 판정(순수 함수) ───────────────────────────────────────────────────────────


def is_document(path: bytes) -> bool:
    """경로만 본 판정. 모드와 코드에 걸린 문서 시험은 `classify` 가 본다."""
    if b"/" not in path:
        return path == b"LICENSE" or path.endswith(b".md")
    if path.startswith(b"docs/"):
        return True
    if path.startswith(b".claude/"):
        return path.endswith(b".md")
    return DOCS_TEST_RE.fullmatch(path) is not None


def coupled_docs_tests(
    sources: Mapping[bytes, bytes], mutcheck: bytes, changed: Iterable[bytes] = ()
) -> frozenset[str]:
    """문서 시험 가운데 코드로 볼 모듈 이름 — mutcheck 가 부르는 것, 문서 시험이 아닌 파일이
    들여오는 것, 그리고 그것들이 들여오는 것까지.

    `sources` 는 HEAD 의 `tests/` 에 있는 모든 `.py` 와 그 내용이다. `changed` 는 바뀐 경로로,
    지워져서 `sources` 에 없는 문서 시험을 mutcheck 가 부르는지도 본다."""
    #: 문서 시험 → 그것이 들여오는 문서 시험. None 은 코드다.
    imports: dict[str | None, set[str]] = {None: set()}
    for path, source in sources.items():
        m = DOCS_TEST_RE.fullmatch(path)
        stem = m.group(1).decode("utf-8", "replace") if m else None
        imports.setdefault(stem, set()).update(_docs_tests_used(path, source))
    for m in map(DOCS_TEST_RE.fullmatch, [*sources, *changed]):
        if m and m.group(1) in mutcheck:
            imports[None].add(m.group(1).decode("utf-8", "replace"))
    coupled: set[str] = set()
    todo = list(imports[None])
    while todo:
        stem = todo.pop()
        if stem not in coupled:
            coupled.add(stem)
            todo += imports.get(stem, ())
    return frozenset(coupled)


def _docs_tests_used(path: bytes, source: bytes) -> set[str]:
    """이 파일이 들여오는 `test_docs_*` 모듈 — 함수 안의 import 와 이름을 글로 준 것까지."""
    if b"test_docs_" not in source:
        return set()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        raise Unknown(f"파이썬으로 읽을 수 없다: {path.decode('utf-8', 'replace')}") from None
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = [alias.name for alias in node.names]
            names.append(getattr(node, "module", None) or "")
            used.update(part for name in names for part in name.split("."))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            m = DOCS_TEST_TEXT_RE.fullmatch(node.value)
            if m:
                used.add(m.group(1))
    return {name for name in used if name.startswith("test_docs_")}


def classify(
    changes: Iterable[Change], coupled: Collection[str] = ()
) -> tuple[str, tuple[bytes, ...]]:
    """("same" | "docs" | "code", 코드로 본 경로). `coupled` 는 `coupled_docs_tests` 의 답이다."""
    changes = list(changes)
    if not changes:
        return "same", ()
    code = tuple(change.path for change in changes if not _harmless(change, coupled))
    return ("code", code) if code else ("docs", ())


def _harmless(change: Change, coupled: Collection[str]) -> bool:
    if any(entry is not None and entry[0] != PLAIN_FILE for entry in (change.old, change.new)):
        return False
    m = DOCS_TEST_RE.fullmatch(change.path)
    if m and m.group(1).decode("utf-8", "replace") in coupled:
        return False
    return is_document(change.path)


def differences(old: Tree, new: Tree) -> list[Change]:
    """모드나 내용이 다른 경로 전부. 한쪽에만 있는 것도 든다."""
    return [
        Change(path, old.get(path), new.get(path))
        for path in sorted(old.keys() | new.keys())
        if old.get(path) != new.get(path)
    ]


def verdict(
    body: Any, *, context: str, creator: str, now: datetime, max_age_days: float
) -> Verdict:
    """GitHub 의 상태 목록에서 그 커밋이 초록인지.

    그 context 의 최신 하나가 정한다(`created_at`, 같은 초면 `id`). 목록의 차례는 믿지 않는다. 한
    쪽(100개)만 읽는 것은 GitHub 이 새것부터 주기 때문이다."""
    if not isinstance(body, list):
        raise Unknown("GitHub 의 상태 목록을 읽을 수 없다")
    mine: list[tuple[datetime, int, dict[str, Any]]] = []
    for item in body:
        if not isinstance(item, dict) or not isinstance(item.get("context"), str):
            raise Unknown("GitHub 의 상태 목록을 읽을 수 없다")
        if item["context"] != context:
            continue
        sid = item.get("id")
        if type(sid) is not int:
            raise Unknown("GitHub 상태의 id 를 읽을 수 없다")
        mine.append((_time(item.get("created_at")), sid, item))
    if not mine:
        return Verdict(None, "상태 없음")
    at, _, latest = max(mine, key=lambda entry: entry[:2])
    if latest.get("state") != "success":
        return Verdict(None, _state_word(latest.get("state")))
    who = latest.get("creator")
    if not isinstance(who, dict) or who.get("login") != creator:
        return Verdict(None, "다른 사람이 올림")
    since = full_run_at(latest.get("description"), at)
    if since is None:
        return Verdict(None, "전체 실행의 시각을 말하지 않음")
    if not since <= at <= now:
        return Verdict(None, "시각이 앞날임")
    age = (now - since).total_seconds()
    # 「넘으면 거부」가 아니라 「안이면 통과」다 — 비교할 수 없는 값은 통과하지 못한다
    if age <= max_age_days * 86400:
        return Verdict(since)
    return Verdict(None, f"전체 실행이 {age / 86400:.1f}일 전")


def full_run_at(description: Any, posted: datetime) -> datetime | None:
    """성공 상태가 기대는 전체 실행의 시각. 설명이 정해진 두 모양이 아니면 None."""
    if not isinstance(description, str):
        return None
    full = FULL_RUN_RE.fullmatch(description)
    if full:
        # Rust 를 건너뛴 실행은 자기 시각이 아니라 Rust 까지 돈 마지막 전체 실행의 시각을 물려받는다
        return _iso(full.group(1)) if full.group(1) else posted
    m = SKIPPED_RUN_RE.fullmatch(description)
    return None if m is None else _iso(m.group(1))


def _iso(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _state_word(state: Any) -> str:
    return state if state in ("pending", "failure", "error") else "모르는 상태"


def _time(value: Any) -> datetime:
    try:
        at = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise Unknown("GitHub 상태의 시각을 읽을 수 없다") from None
    if at.tzinfo is None:
        raise Unknown("GitHub 상태의 시각에 시간대가 없다")
    return at


def decide(candidates: Sequence[Candidate], look: Callable[[str], Verdict]) -> Plan:
    """`candidates` 는 가까운 조상부터다. `look` 은 상태를 묻는다 — 코드가 다른 조상에는 부르지
    않는다."""
    asked: list[str] = []
    for kind, plan in (("same", "reuse"), ("docs", "docs")):
        for candidate in candidates:
            if candidate.kind != kind:
                continue
            since, why = look(candidate.sha)
            short = candidate.sha[:8]
            if since is not None:
                reason = f"{short} 과 파일이 모두 같다"
                if kind == "docs":
                    reason = f"{short} 뒤로 바뀐 파일 {candidate.changed}개가 모두 문서다"
                iso = since.astimezone(UTC).strftime(TIME_FORMAT)
                return Plan(plan, candidate.sha, reason, iso)
            asked.append(f"{short} {why}")
    if asked:
        more = f" 외 {len(asked) - 1}개" if len(asked) > 1 else ""
        return Plan(
            "full", "", f"파일이 같거나 문서만 다른 조상 가운데 초록이 없다: {asked[0]}{more}"
        )
    if not candidates:
        return Plan("full", "", "비교할 조상이 없다")
    nearest = min(candidates, key=lambda candidate: len(candidate.code))
    count = len(nearest.code)
    more = f" 외 {count - 1}개" if count > 1 else ""
    path = _clip(nearest.code[0].decode("utf-8", "replace"), 60)
    return Plan("full", "", f"{nearest.sha[:8]} 뒤로 코드가 바뀌었다: {path}{more}")


# ── git 읽기 ─────────────────────────────────────────────────────────────────


class Git:
    """레포 하나를 읽기만 한다. 사용자 설정 · `refs/replace/*` · `GIT_DIR` 들은 보지 않는다."""

    def __init__(self, repo: str) -> None:
        self.repo = repo
        self.env = {k: v for k, v in os.environ.items() if k not in REPO_ENV}
        self.env |= {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
        }
        self._trees: dict[str, Tree] = {}

    def _out(self, what: str, *args: str, stdin: bytes = b"") -> bytes:
        try:
            proc = subprocess.run(
                ["git", "-C", self.repo, *args],
                env=self.env,
                input=stdin,
                capture_output=True,
                timeout=GIT_TIMEOUT,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Unknown(f"git 이 답하지 않았다: {what} ({type(error).__name__})") from None
        if proc.returncode != 0:
            raise Unknown(f"git 이 읽지 못했다: {what} (종료 {proc.returncode})")
        return proc.stdout

    def _shas(self, what: str, *args: str) -> list[str]:
        """한 줄에 40자 sha 하나씩, 적어도 하나. 다른 모양은 모름이다."""
        out = self._out(what, *args)
        lines = out.split(b"\n")
        if lines.pop() != b"" or not lines or not all(map(SHA_RE.fullmatch, lines)):
            raise Unknown(f"git 의 답이 뜻밖이다({what})")
        return [line.decode("ascii") for line in lines]

    def _sha(self, what: str, *args: str) -> str:
        shas = self._shas(what, *args)
        if len(shas) != 1:
            raise Unknown(f"git 의 답이 뜻밖이다({what})")
        return shas[0]

    def commit(self, name: str) -> str:
        return self._sha("HEAD", "rev-parse", "--verify", f"{name}^{{commit}}")

    def ancestors(self, head: str, limit: int) -> list[str]:
        """`rev-list` 차례의 조상 `limit` 개. 그 안에 없는 HEAD 의 부모와 origin/dev 와의
        merge-base 를 뒤에 붙인다. HEAD 자신은 뺀다. dev 에 push 된 뒤에는 merge-base 가
        HEAD 다."""
        walk = self._shas("조상", "rev-list", f"--max-count={limit + 1}", head, "--")
        if walk[0] != head:
            raise Unknown("git 의 답이 뜻밖이다(조상)")
        parents = self._parents(head)
        dev = self._sha("origin/dev", "rev-parse", "--verify", f"{DEV_REF}^{{commit}}")
        base = self._sha("origin/dev 와의 merge-base", "merge-base", head, dev)
        ordered = dict.fromkeys([*walk[: limit + 1], *parents, base])
        ordered.pop(head, None)
        return list(ordered)

    def _parents(self, head: str) -> list[str]:
        out = self._out("부모", "rev-list", "--parents", "--max-count=1", head, "--")
        words = out.split()
        if not words or words[0] != head.encode() or not all(map(SHA_RE.fullmatch, words)):
            raise Unknown("git 의 답이 뜻밖이다(부모)")
        return [word.decode("ascii") for word in words[1:]]

    def trees(self, commits: Sequence[str]) -> list[str]:
        """커밋마다 트리 sha."""
        shas = self._shas("트리", "rev-parse", *(f"{sha}^{{tree}}" for sha in commits))
        if len(shas) != len(commits):
            raise Unknown("git 의 답이 뜻밖이다(트리)")
        return shas

    def files(self, tree: str) -> Tree:
        """트리의 모든 파일. `-z` 라 이름을 그대로 받는다."""
        if tree not in self._trees:
            out = self._out("파일 목록", "ls-tree", "-r", "-z", "--full-tree", tree)
            self._trees[tree] = dict(_entries(out))
            if len(self._trees[tree]) != out.count(b"\0"):
                raise Unknown("git 의 파일 목록에 같은 이름이 둘이다")
        return self._trees[tree]

    def blobs(self, shas: Sequence[str]) -> list[bytes]:
        """파일 내용을 한 번에 — 머리 줄(`<sha> blob <크기>`)이 물은 차례와 맞아야 한다."""
        request = "".join(f"{sha}\n" for sha in shas).encode("ascii")
        out = self._out("파일 내용", "cat-file", "--batch", stdin=request)
        contents, at = [], 0
        for sha in shas:
            m = BLOB_HEAD_RE.match(out, at)
            if m is None or m.group(1) != sha.encode("ascii"):
                raise Unknown("git 의 답이 뜻밖이다(파일 내용)")
            at = m.end() + int(m.group(2)) + 1
            if out[at - 1 : at] != b"\n":
                raise Unknown("git 의 답이 뜻밖이다(파일 내용)")
            contents.append(out[m.end() : at - 1])
        if at != len(out):
            raise Unknown("git 의 답이 뜻밖이다(파일 내용)")
        return contents


def _entries(out: bytes) -> Iterator[tuple[bytes, Entry]]:
    records = out.split(b"\0")
    if records.pop() != b"":
        raise Unknown("git 의 파일 목록이 잘렸다")
    for record in records:
        m = TREE_ENTRY_RE.fullmatch(record)
        if m is None:
            raise Unknown("git 의 파일 목록을 읽을 수 없다")
        yield m.group(3), (m.group(1).decode("ascii"), m.group(2).decode("ascii"))


def _read_coupled(git: Git, files: Tree, changed: Iterable[bytes]) -> frozenset[str]:
    entry = files.get(MUTCHECK)
    if entry is None or not entry[0].startswith("100"):
        raise Unknown("scripts/mutcheck.py 가 없어 문서 시험을 부르는지 알 수 없다")
    paths = [path for path in files if path.startswith(b"tests/") and path.endswith(b".py")]
    paths = [path for path in paths if files[path][0] != SUBMODULE]
    mutcheck, *sources = git.blobs([entry[1], *(files[path][1] for path in paths)])
    return coupled_docs_tests(dict(zip(paths, sources, strict=True)), mutcheck, changed)


def read_candidates(git: Git, head: str, limit: int) -> list[Candidate]:
    commits = git.ancestors(head, limit)
    head_tree, *trees = git.trees([head, *commits])
    files = git.files(head_tree)
    diffs = [differences(git.files(tree), files) for tree in trees]
    coupled: frozenset[str] = frozenset()
    changed = {change.path for changes in diffs for change in changes}
    if any(map(DOCS_TEST_RE.fullmatch, changed)):
        coupled = _read_coupled(git, files, changed)
    out = []
    for sha, tree, changes in zip(commits, trees, diffs, strict=True):
        # 트리 sha 와 파일 비교는 같은 말을 해야 한다. 어긋나면 둘 중 하나를 잘못 읽은 것이다
        if (tree == head_tree) != (not changes):
            raise Unknown("트리와 파일 목록이 서로 다른 말을 한다")
        kind, code = classify(changes, coupled)
        out.append(Candidate(sha, kind, len(changes), code))
    return out


# ── GitHub 읽기 ──────────────────────────────────────────────────────────────


def gh_statuses(slug: str) -> Callable[[str], Any]:
    def read(sha: str) -> Any:
        path = f"repos/{slug}/commits/{sha}/statuses?per_page=100"
        try:
            proc = subprocess.run(
                ["gh", "api", path],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=GH_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            raise Unknown("GitHub 이 답하지 않았다(시간 초과)") from None
        except OSError as error:
            raise Unknown(f"gh 를 돌리지 못했다: {type(error).__name__}") from None
        if proc.returncode != 0:
            m = HTTP_RE.search((proc.stderr or proc.stdout).decode("utf-8", "replace"))
            if m is None:
                raise Unknown(f"GitHub 이 답하지 않았다(gh 종료 {proc.returncode})")
            said = "답하지 않았다" if m.group(1) >= "500" else "거절했다"
            raise Unknown(f"GitHub 이 {said}(HTTP {m.group(1)})")
        try:
            return json.loads(proc.stdout)
        except (ValueError, RecursionError):
            raise Unknown("GitHub 의 답을 읽을 수 없다") from None

    return read


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """리다이렉트를 따라가지 않는다 — 3xx 는 HTTPError 로 올라와 「거절」이 된다."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _anonymous_get(request: urllib.request.Request, timeout: float) -> Any:
    """요청 하나를 보내 몸을 읽고 JSON 으로 푼다. 틀리면 Unknown. 마감은 부르는 쪽이 바깥에서 건다.

    `timeout` 은 소켓 한 번의 시간 초과일 뿐이다(마감이 아니다). 몸은 조각으로 읽어 크기를 센다 —
    `read(n)` 은 n 바이트가 찰 때까지 돈다."""
    parts: list[bytes] = []
    size = 0
    try:
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(request, timeout=timeout) as response:
            if response.status != 200:
                raise Unknown(f"GitHub 이 거절했다(HTTP {response.status})")
            while True:
                chunk = response.read1(PUBLIC_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > PUBLIC_MAX_BYTES:
                    raise Unknown("GitHub 의 답이 너무 크다")
                parts.append(chunk)
    except urllib.error.HTTPError as error:
        said = "답하지 않았다" if error.code >= 500 else "거절했다"
        raise Unknown(f"GitHub 이 {said}(HTTP {error.code})") from None
    except TimeoutError:
        raise Unknown("GitHub 이 답하지 않았다(시간 초과)") from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise Unknown("GitHub 이 답하지 않았다(시간 초과)") from None
        raise Unknown(f"GitHub 이 답하지 않았다({type(error).__name__})") from None
    except (OSError, http.client.HTTPException) as error:
        raise Unknown(f"GitHub 이 답하지 않았다({type(error).__name__})") from None
    try:
        listed = json.loads(b"".join(parts))
    except (ValueError, RecursionError):
        raise Unknown("GitHub 의 답을 읽을 수 없다") from None
    # 최신순으로 오는 한 쪽이 가득 차면 더 있을 수 있다 — 초록이 뒤에 묻혔는지 모르니 모름이다
    if isinstance(listed, list) and len(listed) >= PUBLIC_PER_PAGE:
        raise Unknown("상태가 너무 많아 한 쪽에 다 읽을 수 없다")
    return listed


def public_statuses(slug: str, clock: Callable[[], float] = time.monotonic) -> Callable[[str], Any]:
    """gh 도 토큰도 없이 공개 저장소의 상태를 읽는다. 무엇이 틀려도 Unknown 이다.

    목록을 거르지 않고 그대로 돌려준다 — 누가 올렸는지 · 어떤 설명인지는 `verdict` 가 본다.

    인증 없는 답은 GitHub 이 `max-age=60` 으로 캐시해서 주므로 최대 1분 묵은 것일 수 있다
    (`Cache-Control: no-cache` 를 보내지만 중간 캐시가 무시해도 그대로다). 방금 올라온 초록을 못
    보면 `full` 이 되지만, 1분 안에 올라온 실패는 못 보고 그 전의 초록을 읽을 수 있다.

    시간에는 두 겹의 마감이 있다. 읽기 하나는 연결 · 머리글 · 몸을 합쳐 `PUBLIC_TIMEOUT` 초 안에
    끝나야 하고, 한 계획(이 도구 프로세스 하나)의 읽기 전부는 첫 읽기를 시작한 때부터
    `PUBLIC_TOTAL_TIMEOUT` 초를 나눠 쓴다. 다 쓰면 다음 읽기는 요청 없이 Unknown 이다.
    마감은 읽는 쪽 바깥에서 건다 — 요청과 읽기는 읽기마다 새 데몬 스레드에서 돌고 부른 쪽은
    그 스레드를 마감까지만 기다린다. 소켓의 시간 초과나 우리가 읽는 사이의 시계 확인은
    `http.client` 안에서 한 바이트씩 흘리는 상태 줄 · 머리글을 끊지 못하기 때문이다. 마감을 넘기면
    그 스레드의 결과는 버린다: 결과는 읽기마다 따로 둔 곳에 담기므로 늦게 온 답이 다음 읽기에
    섞이지 않는다. 버려진 스레드는 소켓 시간 초과(마감 + `PUBLIC_SOCKET_GRACE`)에 스스로 끝난다.
    `clock` 은 단조 시계다.
    """
    first_read: list[float] = []

    def read(sha: str) -> Any:
        if not PUBLIC_SLUG_RE.fullmatch(slug) or not PUBLIC_SHA_RE.fullmatch(sha):
            raise Unknown("GitHub 에 물을 주소를 만들 수 없다")
        started = clock()
        if not first_read:
            first_read.append(started)
        budget_end = first_read[0] + PUBLIC_TOTAL_TIMEOUT
        if started >= budget_end:
            raise Unknown("GitHub 이 답하지 않았다(시간 초과: 이번 실행의 읽기 시간을 다 썼다)")
        deadline = min(started + PUBLIC_TIMEOUT, budget_end)
        # 토큰은 어떤 환경 변수에 있어도 보내지 않는다 — 익명으로 묻는 것이 이 길의 뜻이다
        request = urllib.request.Request(
            f"{PUBLIC_API}/repos/{slug}/commits/{sha}/statuses?per_page={PUBLIC_PER_PAGE}",
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "rcm-ci-plan",
                # 인증 없는 답은 `max-age=60` 으로 캐시되어 온다 — 캐시를 건너뛰게 묻는다
                "Cache-Control": "no-cache",
            },
        )
        box: dict[str, Any] = {}  # 이 읽기의 결과만 담는다 — 스레드와 나누는 유일한 곳

        def work() -> None:
            try:
                box["listed"] = _anonymous_get(request, deadline - started + PUBLIC_SOCKET_GRACE)
            except Unknown as error:
                box["error"] = error
            except Exception as error:  # 무엇이 틀려도 Unknown 이다
                box["error"] = Unknown(f"GitHub 이 답하지 않았다({type(error).__name__})")

        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        worker.join(timeout=max(0.0, deadline - clock()))
        if "error" in box:
            raise box["error"]
        if "listed" in box:
            return box["listed"]
        raise Unknown("GitHub 이 답하지 않았다(시간 초과)")

    return read


# ── 진입점 ────────────────────────────────────────────────────────────────────


def _clip(text: str, limit: int) -> str:
    """출력할 수 없는 글자(줄바꿈 · 제어문자)를 물음표로 바꾸고 길이를 자른다."""
    text = "".join(c if c.isprintable() else "?" for c in text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="ci_plan.py",
        description="Decide what rcm-ci has to run for a commit: `reuse` (the same files already "
        "passed), `docs` (only documents changed since a green ancestor) or `full`. Anything "
        "unknown is `full`.",
        epilog="prints plan=, green=, reason= and since= and exits 0; exit 2 is a usage error. "
        "Token: whatever gh uses in the caller's environment (GH_TOKEN). "
        "With --anonymous no token is used.",
    )
    ap.add_argument("--repo", default=".", help="path of the git checkout (default: .)")
    ap.add_argument("--head", default="HEAD", help="the commit to plan for (default: HEAD)")
    ap.add_argument("--slug", default="monocsp/remote_ci_monitor", help="OWNER/REPO on GitHub")
    ap.add_argument("--context", default="rcm/ci", help="the commit status that means green")
    ap.add_argument("--creator", default="monocsp", help="the only login whose status counts")
    ap.add_argument(
        "--max-age-days", type=float, default=7.0, help="how old the last full run may be"
    )
    ap.add_argument("--limit", type=int, default=30, help="how many ancestors to look at")
    ap.add_argument(
        "--anonymous",
        action="store_true",
        help="read the public statuses without gh or a token (GitHub allows 60 such requests "
        "an hour per address); any failure is `full`",
    )
    return ap


def parse(argv: list[str]) -> argparse.Namespace:
    """사용법이 틀리면 SystemExit(2)."""
    ap = _parser()
    args = ap.parse_args(argv)
    if not SLUG_RE.fullmatch(args.slug):
        ap.error(f"--slug must be OWNER/REPO (got {args.slug!r})")
    if not args.context or not args.creator:
        ap.error("--context and --creator must not be empty")
    if not math.isfinite(args.max_age_days) or args.max_age_days <= 0:
        ap.error("--max-age-days must be a positive number")
    if args.limit < 1:
        ap.error("--limit must be at least 1")
    return args


def make_plan(args: argparse.Namespace, statuses: Callable[[str], Any], now: datetime) -> Plan:
    git = Git(args.repo)
    head = git.commit(args.head)

    def look(sha: str) -> Verdict:
        return verdict(
            statuses(sha),
            context=args.context,
            creator=args.creator,
            now=now,
            max_age_days=args.max_age_days,
        )

    return decide(read_candidates(git, head, args.limit), look)


def main(
    argv: list[str] | None = None,
    *,
    statuses: Callable[[str], Any] | None = None,
    now: datetime | None = None,
) -> int:
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
    except SystemExit as stop:
        return 2 if stop.code else 0  # --help 는 0 이지만 네 줄이 없으니 부른 쪽은 full 로 본다
    try:
        read = statuses or (public_statuses if args.anonymous else gh_statuses)(args.slug)
        plan = make_plan(args, read, now or datetime.now(UTC))
    except Unknown as why:
        plan = Plan("full", "", f"모름: {why}")
    except Exception as error:  # 도구의 결함도 「모름」이다
        traceback.print_exc()
        plan = Plan("full", "", f"모름: 도구가 멈췄다({type(error).__name__}: {error})")
    # 다 정한 뒤 한 번에 쓴다. 로캘이 무엇이든 UTF-8 이다
    reason = _clip(plan.reason, REASON_MAX)
    text = f"plan={plan.plan}\ngreen={plan.green}\nreason={reason}\nsince={plan.since}\n"
    sys.stdout.buffer.write(text.encode("utf-8", "replace"))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
