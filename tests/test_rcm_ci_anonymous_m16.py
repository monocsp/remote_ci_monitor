"""`scripts/ci/rcm-ci.sh` 의 토큰 없는 계획 (M16 PR2 · 시나리오 LC 행).

명세는 `docs/m16-workplan.md` §4.4 · §7.1. 스크립트를 통째로 `/bin/bash` 로 돌리는 틀은
`tests/test_rcm_ci_script.py` 의 것을, Linux 길을 만드는 틀은 `tests/test_rcm_ci_linux_m16.py`
그대로 가져다 쓴다(두 파일은 한 줄도 안 건드린다).

익명 읽기의 GitHub 은 대역이다. 스크립트는 계획 도구를 `origin/dev` 에서 꺼내 쓰므로, 시험은
소스 끝에 `public_statuses` 대역을 붙인 사본을 `origin/dev` 에 심는다(`plant_tool`). 대역은 부른
(저장소, sha) 를 `calls.public` 에 적고 답은 `calls.publicmode` 에서 읽는다. 진짜 `main` ·
git 읽기는 그대로 돈다 — 가짜인 것은 HTTP 한 번뿐이다.

"빨강"은 구현 전에 그 행의 이유로 실패하는 시험, "잠금"은 이미 초록이어야 하는 보존 시험이다.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from test_rcm_ci_linux_m16 import (
    GH_ARGV_LOG,
    drop,
    linux_path,
    mac_path,
    marker_lines,
)
from test_rcm_ci_script import (
    _REAL_MAIN,
    _REAL_SOURCE,
    CODE_CHANGED,
    DEV_RAN,
    DOCS,
    FULL,
    MUTCHECK,
    PENDING,
    PLAN_CALL,
    PLAN_TOOL,
    PREPARE,
    PYTEST,
    REUSE,
    RUST_SKIPPED,
    SECRETS,
    Checkout,
    dev_status,
    git,
    put,
    rust_auto,
)
from test_rcm_ci_script import ci as ci  # noqa: F401 — 픽스처
from test_rcm_ci_script import template as template  # noqa: F401 — 픽스처

pytestmark = pytest.mark.skipif(
    not Path("/bin/bash").exists() or shutil.which("git") is None, reason="needs /bin/bash and git"
)

SLUG = "monocsp/remote_ci_monitor"
ANON_CALL = PLAN_CALL + " --anonymous"
RELAYED = "passed · #4801 · ALL GREEN abc1234"
RUST_UNREAD = "== rust runs · dev 끝에서 7일 안에 Rust 시험까지 돈 전체 실행을 읽지 못했다"

#: 공개 상태 읽기의 대역 — 진짜 도구 소스 끝에 붙는다. 같은 이름을 나중에 정의해 진짜 것을 덮는다.
#: 이 파이썬 조각은 `origin/dev` 에서 꺼낸 도구가 별도 인터프리터로 돌 때 쓴다
PUBLIC_STUB = """
def public_statuses(slug):
    import json, os
    log = os.environ["STUB_LOG"]
    def read(sha):
        with open(log + ".public", "a", encoding="utf-8") as f:
            f.write(f"{slug} {sha}\\n")
        table = json.load(open(log + ".publicmode", encoding="utf-8"))
        answer = table.get(sha, table.get("*", []))
        if answer == "403":
            raise Unknown("GitHub 이 거절했다(HTTP 403)")
        if answer == "unreachable":
            raise Unknown("GitHub 이 답하지 않았다(URLError)")
        return answer
    return read
"""
#: 진짜 `main`(`--anonymous` 를 읽는다)에 대역만 붙인 것 — 토큰 없는 Linux 길에서 쓴다
ANON_TOOL = _REAL_SOURCE.removesuffix(_REAL_MAIN) + PUBLIC_STUB + "\n" + _REAL_MAIN
#: 토큰이 있는 길에서 쓴다 — 계획을 STUB_PLAN 으로 말하는 `main`. 공개 읽기는 `rust_clock` 만 부른다
TOKEN_TOOL = PLAN_TOOL.replace(
    '\nif __name__ == "__main__":', PUBLIC_STUB + '\nif __name__ == "__main__":', 1
)
assert PUBLIC_STUB in TOKEN_TOOL

#: `gh` 를 부른 인자를 적고 원래 대역에 넘긴다
GH_RECORDING = """#!/bin/bash
printf '%s\\n' "$TMPDIR" >> "$STUB_LOG.tmpdir"
printf '%s\\n' "$*" >> "$STUB_LOG.gh"
exec "$STUB_REAL_PYTHON" -I -S "$STUB_BIN/gh.py" "$@"
"""
#: 토큰을 `STUB_TOKEN_CALLS` 번째까지만 주는 `gh` (계획은 읽고 `rust_clock` 은 못 읽는 길)
GH_TOKEN_FADES = """#!/bin/bash
printf '%s\\n' "$TMPDIR" >> "$STUB_LOG.tmpdir"
if [ "$*" = "auth token --user monocsp" ]; then
  n=$(($(cat "$STUB_LOG.tokencalls" 2>/dev/null || echo 0) + 1)); echo "$n" > "$STUB_LOG.tokencalls"
  [ "$n" -le "$STUB_TOKEN_CALLS" ] || exit 1
fi
exec "$STUB_REAL_PYTHON" -I -S "$STUB_BIN/gh.py" "$@"
"""

#: M16 앞의 도구를 흉내 낸다 — `--anonymous` 를 모르고(argparse 가 종료 코드 2 로 끝난다)
#: `public_statuses` 도 없다. 진짜 소스에서 그 둘만 도려낸다
_ANON_ARG = re.compile(r'    ap\.add_argument\(\n        "--anonymous",.*?\n    \)\n', re.S)
_ANON_USE = "(public_statuses if args.anonymous else gh_statuses)(args.slug)"
assert len(_ANON_ARG.findall(_REAL_SOURCE)) == 1 and _REAL_SOURCE.count(_ANON_USE) == 1
OLD_TOOL = _ANON_ARG.sub("", _REAL_SOURCE).replace(_ANON_USE, "gh_statuses(args.slug)")
assert '"--anonymous",' not in OLD_TOOL and "args.anonymous" not in OLD_TOOL
assert OLD_TOOL.count("def public_statuses(") == 1
OLD_TOOL = OLD_TOOL.replace("def public_statuses(", "def _gone_public_statuses(")
#: `--anonymous` 는 알지만 모듈에 `public_statuses` 라는 이름이 없는 도구 — 계획은 읽고
#: `rust_clock` 의 조각(`ci_plan.public_statuses`)에서만 죽는다. 옛 도구는 둘 다 없어 이 길에
#: 닿지 못하므로, 이 도구로 조각만 따로 본다
NO_PUBLIC_TOOL = _REAL_SOURCE.replace(
    _ANON_USE, "(_pub if args.anonymous else gh_statuses)(args.slug)"
)
NO_PUBLIC_TOOL = NO_PUBLIC_TOOL.replace("def public_statuses(", "def _pub(")
assert "def public_statuses(" not in NO_PUBLIC_TOOL and NO_PUBLIC_TOOL.count("_pub") == 2


def plant_tool(ci: Checkout, source: str) -> tuple[str, str]:
    """`origin/dev` 의 도구를 `source` 로 바꾼다. HEAD 의 조상은 그대로다(dev 끝은 HEAD 의 조상이
    아니고 merge-base 는 그대로 `base`).
    `(base, side)` 를 돌려준다. `side` 는 `rust_clock` 이 묻는다."""
    head = ci.sha
    base = git(ci.repo, "rev-parse", "refs/remotes/origin/dev")
    git(ci.repo, "checkout", "-q", "--detach", base)
    put(ci.repo / "tools/ci_plan.py", source)
    git(ci.repo, "commit", "-q", "-am", "tool")
    side = git(ci.repo, "rev-parse", "HEAD")
    git(ci.repo, "update-ref", "refs/remotes/origin/dev", side)
    git(ci.repo, "checkout", "-q", "--detach", head)
    return base, side


def public(ci: Checkout, table: dict) -> None:
    """공개 읽기 대역의 답을 정한다(sha → 목록 · `"403"` · `"unreachable"`, `"*"` 는 나머지)."""
    work = ci.repo.parent
    (work / "calls.publicmode").write_text(json.dumps(table), encoding="utf-8")
    (work / "calls.public").write_text("")


def public_calls(ci: Checkout) -> list[str]:
    return (ci.repo.parent / "calls.public").read_text(encoding="utf-8").splitlines()


def code_changed(ci: Checkout) -> None:
    """모든 조상이 코드가 다른 HEAD — 진짜 도구는 묻지 않고 「코드가 바뀌었다」인 full 을 낸다."""
    put(ci.repo / "tools/other.py", "two\n")
    ci.commit()


def tokenless(ci: Checkout, kind: str) -> str:
    """Linux 길이고 토큰이 없는 머신 넷. `ci.run(gh=…)` 에 줄 방식을 돌려준다."""
    linux_path(ci)
    if kind == "absent":
        drop(ci, "gh")
    elif kind == "argv":
        put(ci.bin / "gh", GH_ARGV_LOG, executable=True)
    return kind if kind in ("no-token", "empty-token") else ""


TOKENLESS = ["absent", "no-token", "empty-token", "argv"]


def gh_lines(ci: Checkout) -> list[str]:
    path = ci.repo.parent / "calls.gh"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


# ── LC30 · 토큰 없는 Linux 길의 익명 계획 ─────────────────────────────────


@pytest.mark.parametrize("kind", TOKENLESS)
def test_lc30_a_tokenless_linux_run_plans_docs_from_public_statuses(ci: Checkout, kind):
    """빨강. 문서만 바뀐 PR 의 계획이 `docs` 다 — 도구는 `--anonymous` 로, `GH_TOKEN` 없이 불렸고
    `gh` 는 `api` 로 한 번도 불리지 않았다(`gh` 가 아예 없는 머신도 같다)."""
    gh = tokenless(ci, kind)
    base, _ = plant_tool(ci, ANON_TOOL)
    public(ci, {base: [dev_status()]})
    ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh=gh)
    assert result.code == 0, result.output
    assert result.plan_lines[0].startswith("== plan docs · "), result.plan_lines
    assert result.steps == [*PREPARE, ANON_CALL, *DOCS[len(PREPARE) + 1 :]]
    assert public_calls(ci) == [f"{SLUG} {ci.green['reuse']}", f"{SLUG} {base}"]
    assert result.posts == [] and result.reads == 0
    assert (ci.repo.parent / "calls.token").read_text() == ""
    if kind == "absent":
        assert gh_lines(ci) == []
    if kind == "argv":
        assert set(gh_lines(ci)) == {"auth token --user monocsp"}


@pytest.mark.parametrize("kind", ["absent", "no-token"])
def test_lc30_a_tokenless_linux_run_reuses_a_build_machine_green(ci: Checkout, kind):
    """빨강. 파일이 같은 조상의 초록이면 `reuse` — 보안 검사(gitleaks)만 돈다."""
    gh = tokenless(ci, kind)
    plant_tool(ci, ANON_TOOL)
    public(ci, {ci.green["reuse"]: [dev_status()]})
    ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh=gh)
    assert result.code == 0, result.output
    assert result.plan_lines[0].startswith("== plan reuse · "), result.plan_lines
    assert result.steps == [*PREPARE, ANON_CALL, SECRETS]
    assert public_calls(ci) == [f"{SLUG} {ci.green['reuse']}"]


# ── LC31 · 읽기 실패는 full 이고 Rust 시험이 돈다 ─────────────────────────


@pytest.mark.parametrize("mode", ["403", "unreachable"])
def test_lc31_a_refused_public_read_runs_everything(ci: Checkout, mode):
    """빨강(계획 줄과 `--anonymous` 단계). Rust 시험이 도는 것은 오늘도 참이다(잠금). 읽기가
    실패하면 더 묻지 않는다 — 첫 후보 한 번뿐이다."""
    linux_path(ci)
    plant_tool(ci, ANON_TOOL)
    public(ci, {"*": mode})
    ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh="no-token")
    assert result.code == 0, result.output
    line = result.plan_lines[0]
    assert line.startswith("== plan full · 모름: "), line
    assert ("HTTP 403" in line) or ("답하지 않았다" in line), line
    assert result.steps == [*PREPARE, ANON_CALL, *FULL[len(PREPARE) :]]
    assert [x for x in marker_lines(result) if x.startswith("== rust runs · ")]
    assert not [x for x in marker_lines(result) if x.startswith("== rust skipped")]
    assert result.skip[PYTEST] == ""
    assert public_calls(ci) == [f"{SLUG} {ci.green['reuse']}"]


@pytest.mark.parametrize("mode", ["403", "unreachable"])
def test_lc31_an_unreadable_dev_tip_runs_the_rust_tests(ci: Checkout, mode):
    """빨강. 코드가 바뀐 PR 이고 dev 끝의 공개 읽기가 실패하면 Rust 시험이 돈다. 읽으려고는 했다."""
    linux_path(ci)
    _, side = plant_tool(ci, ANON_TOOL)
    code_changed(ci)
    public(ci, {side: mode})
    ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh="no-token")
    assert result.code == 0, result.output
    assert "뒤로 코드가 바뀌었다: tools/other.py" in result.plan_lines[0]
    assert RUST_UNREAD in marker_lines(result)
    assert not [x for x in marker_lines(result) if x.startswith("== rust skipped")]
    assert result.skip[PYTEST] == ""
    assert public_calls(ci) == [f"{SLUG} {side}"]


# ── LC32 · 중계된 dev 끝은 Rust 시계가 아니다 ─────────────────────────────


@pytest.mark.parametrize("path", ["mac-token", "linux-anonymous"])
def test_lc32_a_relayed_dev_tip_is_no_rust_clock(ci: Checkout, path):
    """`mac-token` 은 잠금, `linux-anonymous` 는 읽으려 했는지(`public_calls`)에서 빨강이다.
    dev 끝의 `rcm/ci` 가 중계 글이면 건너뛰지 않고 Rust 시험이 돈다."""
    relayed = dev_status(RELAYED)
    if path == "mac-token":
        mac_path(ci)
        plant_tool(ci, TOKEN_TOOL)
        rust_auto(ci, dev=[relayed])
    else:
        linux_path(ci)
        _, side = plant_tool(ci, ANON_TOOL)
        code_changed(ci)
        public(ci, {side: [relayed]})
        ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh="no-token" if path == "linux-anonymous" else "")
    assert result.code == 0, result.output
    assert RUST_UNREAD in marker_lines(result)
    assert not [x for x in marker_lines(result) if x.startswith("== rust skipped")]
    assert result.skip[PYTEST] == ""
    assert not [s for _, s in result.posts if "rust skipped" in s]
    if path == "linux-anonymous":
        assert public_calls(ci) == [f"{SLUG} {side}"]


# ── LC34 · 토큰이 있으면 gh 로 읽는다 ────────────────────────────────────


def with_path(ci: Checkout, path: str) -> None:
    if path == "linux":
        linux_path(ci)
    else:
        mac_path(ci)


@pytest.mark.parametrize("path", ["linux", "mac"])
@pytest.mark.parametrize("plan", ["reuse", "docs"])
def test_lc34_a_run_with_a_token_reads_through_gh(ci: Checkout, path, plan):
    """잠금. 토큰을 읽을 수 있으면 두 길 모두 `--anonymous` 없이 불리고, 계획 도구는 `GH_TOKEN` 을
    받는다. 공개 읽기는 한 번도 안 불린다."""
    with_path(ci, path)
    plant_tool(ci, TOKEN_TOOL)
    public(ci, {"*": [dev_status()]})
    ci.say(plan)
    result = ci.run()
    assert result.code == 0, result.output
    assert result.steps == (REUSE if plan == "reuse" else DOCS)
    assert not [step for step in result.steps if "--anonymous" in step]
    assert (ci.repo.parent / "calls.token").read_text().splitlines() == [PLAN_CALL]
    assert public_calls(ci) == []


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_lc34_the_rust_clock_with_a_token_reads_through_gh(ci: Checkout, path):
    """잠금. 토큰이 있으면 dev 끝의 상태도 `gh api` 로 읽고 공개 읽기는 안 부른다."""
    with_path(ci, path)
    put(ci.bin / "gh", GH_RECORDING, executable=True)
    _, side = plant_tool(ci, TOKEN_TOOL)
    public(ci, {"*": [dev_status()]})
    rust_auto(ci)
    result = ci.run()
    assert result.code == 0, result.output
    assert result.posts == [PENDING, RUST_SKIPPED]
    want = f"api repos/{SLUG}/commits/{side}/statuses?per_page=100"
    assert want in gh_lines(ci)
    assert public_calls(ci) == []


# ── LC51 · 익명 rust_clock 이 성공하면 건너뛴다 ───────────────────────────


@pytest.mark.parametrize("kind", ["absent", "no-token"])
def test_lc51_a_tokenless_linux_run_skips_rust_on_the_public_dev_clock(ci: Checkout, kind):
    """빨강. 코드가 바뀌었지만 Rust 가 기대는 파일은 아니고, dev 끝의 공개 상태에 7일 안 전체 실행이
    있으면 Rust 시험을 건너뛴다. 그 시각은 로그의 `Rust 시험의 마지막 전체 실행 …` 에 있다
    (토큰이 없어 상태를 올리지 않으므로 `rust last` 글은 밖으로 나가지 않는다)."""
    gh = tokenless(ci, kind)
    _, side = plant_tool(ci, ANON_TOOL)
    code_changed(ci)
    public(ci, {side: [dev_status()]})
    ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh=gh)
    assert result.code == 0, result.output
    skipped = [x for x in marker_lines(result) if x.startswith("== rust skipped · ")]
    assert len(skipped) == 1 and f"Rust 시험의 마지막 전체 실행 {DEV_RAN}" in skipped[0], skipped
    assert result.skip[PYTEST] == "1" and result.rust[PYTEST] == "1"
    assert result.skip[MUTCHECK] == ""
    short = git(ci.repo, "rev-parse", "--short", "HEAD")
    assert result.summaries == [f"ALL GREEN {short} · rust skipped"]
    assert public_calls(ci) == [f"{SLUG} {side}"]
    assert result.posts == []


def test_lc51_an_old_dev_clock_does_not_skip(ci: Checkout):
    """빨강(읽으려 했는지와 이유 줄). 8일 전의 전체 실행은 시계로 치지 않는다 — Rust 시험이 돈다.
    읽지도 않고 도는 것과 구별하려고 「읽지 못했다」 줄과 공개 읽기 한 번을 함께 본다."""
    linux_path(ci)
    _, side = plant_tool(ci, ANON_TOOL)
    code_changed(ci)
    old = (datetime.now(UTC) - timedelta(days=8)).strftime("%Y-%m-%dT%H:%M:%SZ")
    public(ci, {side: [dev_status(created_at=old)]})
    ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh="no-token")
    assert result.code == 0, result.output
    assert RUST_UNREAD in marker_lines(result)
    assert result.skip[PYTEST] == ""
    assert public_calls(ci) == [f"{SLUG} {side}"]


# ── LC53 · Mac 길은 토큰이 없으면 오늘 그대로 ─────────────────────────────


@pytest.mark.parametrize("uname", ["Darwin", "failing"])
@pytest.mark.parametrize("gh", ["no-token", "empty-token"])
@pytest.mark.parametrize("plan", ["reuse", "docs", "full"])
def test_lc53_the_mac_path_without_a_token_asks_nobody(ci: Checkout, plan, gh, uname):
    """잠금. Mac 길(`RCM_CI_PYTHON` 을 줌)은 토큰이 없어도 계획 도구를 부르지 않는다 — `--anonymous`
    도 없다. 모든 단계가 돌고(Rust 시험까지), 계획 줄은 `monocsp` 를 말하고, GitHub 은 안 읽었다."""
    mac_path(ci, uname)
    plant_tool(ci, TOKEN_TOOL)
    public(ci, {"*": [dev_status()]})
    ci.say(plan)
    result = ci.run(gh=gh)
    assert result.code == 0, result.output
    assert result.steps == FULL
    assert PLAN_CALL not in result.steps
    assert not [step for step in result.steps if "--anonymous" in step]
    assert "monocsp" in result.plan_lines[0]
    assert result.reads == 0 and result.posts == []
    assert public_calls(ci) == []
    assert result.skip[PYTEST] == ""


def test_lc53_the_mac_rust_clock_without_a_token_reads_nothing(ci: Checkout):
    """잠금. 계획까지는 토큰을 읽을 수 있었고 `rust_clock` 에서는 못 읽는 Mac 길 — 공개 상태를 읽지
    않고 Rust 시험이 돈다. 토큰 없이 `rust_clock` 까지 닿는 유일한 길이다(토큰이 아예 없으면
    계획에서 돌아 나가 닿지 않는다)."""
    mac_path(ci)
    put(ci.bin / "gh", GH_TOKEN_FADES, executable=True)
    plant_tool(ci, TOKEN_TOOL)
    public(ci, {"*": [dev_status()]})
    rust_auto(ci)
    ci.env["STUB_TOKEN_CALLS"] = "2"  # 처음 pending 을 올릴 때, 계획을 물을 때
    (ci.repo.parent / "calls.tokencalls").write_text("")
    result = ci.run()
    assert result.code == 0, result.output
    assert PLAN_CALL in result.steps
    assert CODE_CHANGED.split(" ", 1)[1] in result.plan_lines[0]
    assert RUST_UNREAD in marker_lines(result)
    assert result.skip[PYTEST] == ""
    assert public_calls(ci) == []


def test_lc53_the_old_test_still_covers_the_mac_path_without_a_token():
    """고치지 않은 기존 시험이 이 행의 나머지 절반이다: `no-token` · `empty-token` 매개변수가
    그 파일에 그대로 있다(이 시험은 그 이름이 사라지면 빨개진다)."""
    source = Path(__file__).with_name("test_rcm_ci_script.py").read_text(encoding="utf-8")
    assert "def test_a_gh_that_cannot_post_does_not_change_the_exit_code" in source
    assert '["post-fails", "no-token", "empty-token"]' in source
    assert "assert PLAN_CALL not in result.steps" in source


# ── E20 · 옛 도구가 origin/dev 에 있을 때 ────────────────────────────────


def test_e20_an_old_plan_tool_without_the_flag_plans_full_and_runs_everything(ci: Checkout):
    """잠금. `origin/dev` 의 도구가 M16 앞의 것이면 `--anonymous` 에서 종료 코드 2 로 끝난다 —
    스크립트는 「계획 도구가 실패했다」인 `full` 로 읽고 Rust 시험까지 모두 돈다."""
    linux_path(ci)
    plant_tool(ci, OLD_TOOL)
    public(ci, {"*": [dev_status()]})
    ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh="no-token")
    assert result.code == 0, result.output
    assert result.plan_lines[0].startswith("== plan full · "), result.plan_lines
    assert "계획 도구가 실패했다" in result.plan_lines[0]
    assert result.steps == [*PREPARE, ANON_CALL, *FULL[len(PREPARE) :]]
    assert result.skip[PYTEST] == ""
    assert public_calls(ci) == []
    assert result.posts == []


def test_e20_an_old_dev_tool_without_public_statuses_does_not_skip_rust(ci: Checkout):
    """잠금. 계획은 읽었는데 `origin/dev` 의 도구에 `public_statuses` 가 없으면 `rust_clock` 의
    조각이 죽는다 — 시계를 못 읽은 것이라 Rust 시험이 돈다(건너뛰지 않는다)."""
    linux_path(ci)
    plant_tool(ci, NO_PUBLIC_TOOL)
    code_changed(ci)
    ci.env.pop("RCM_CI_RUST")
    result = ci.run(gh="no-token")
    assert result.code == 0, result.output
    assert "뒤로 코드가 바뀌었다: tools/other.py" in result.plan_lines[0]
    assert RUST_UNREAD in marker_lines(result)
    assert not [x for x in marker_lines(result) if x.startswith("== rust skipped")]
    assert result.skip[PYTEST] == ""
    assert result.posts == []
