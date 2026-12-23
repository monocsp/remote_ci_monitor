"""M19 — 문서가 golive 출시 권한(grant)을 말한다(docs/m19-workplan.md §4.11 · §7 GL41 ~ GL43).

이 파일은 세 PR 이 함께 쓴다. 각 PR 은 자기 머리글 아래에 함수만 더한다(§5 의 shared 규칙).
문서를 읽는 시험이라 이름이 `test_docs_` 로 시작한다(`tests/conftest.py`).
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    """`heading` 줄부터 같은 단계나 더 높은 머리까지."""
    level = len(heading) - len(heading.lstrip("#"))
    start = text.find(heading)
    assert start >= 0, f"no heading {heading!r}"
    nxt = re.compile(rf"^#{{1,{level}}} ", re.M).search(text, start + len(heading))
    return text[start : nxt.start() if nxt else len(text)]


def flat(text: str) -> str:
    """줄바꿈을 지운 글 — 문장이 줄을 넘어가도 찾는다."""
    return re.sub(r"\s+", " ", text)


# ── PR A — 계약 6절 · configuration.md 의 A 구역 · PLAN.md · CHANGELOG(GL41) ──────────────


def test_gl41_the_contract_says_a_granted_client_token_can_go_live():
    rules = flat(section(read("docs/release-contract.md"), "## 6. Rules the page enforces"))
    first = rules.split("- **Submitting for review")[0]
    assert "an admin token, or a client token granted release for that repository" in first
    # 잠긴 두 문장(tests/test_docs_m5s.py)은 그대로다
    assert "**Nothing goes live on approval by itself." in first
    assert "A release runs only when a person asks for it with the version, the build number" in (
        first
    )
    assert "`mode = release`, admin token)" not in first


def test_gl41_the_configuration_guide_says_who_can_go_live():
    guide = read("docs/configuration.md")
    routes = section(guide, "### Release routes and the driver")
    row = next(line for line in routes.splitlines() if line.startswith("| `POST …/release/golive`"))
    assert "**admin or a release grant for `mode = release`**" in row
    assert "admin for `mode = release`**" not in row.replace("admin or a release grant for", "")
    text = flat(routes)
    assert "the `golive` `mode = release` also need an admin token" not in text
    assert "403 `release_grant_required`" in text
    golive = flat(section(guide, "### Going live (`golive`)"))
    assert "- `release` (admin or a release grant) asks the stores to go live." in golive
    assert "- `release` (admin) asks" not in golive
    for words in (
        "403 `release_grant_required`",
        "`rcm token grant <name> release --repo <repo>`",
        "`rcm token revoke-grant <name> release --repo <repo>`",
        "`rcm token revoke`",
        "`rcm pair --replace` (which also deletes the token's grants)",
        "`cancelled_by` `release-right-withdrawn`",
        "`release_right_withdrawn`",
        "409 `role_not_configured` for every token, admin included",
        "`can_release` and `can_release_why`",
    ):
        assert words in golive, words
    # 거두기는 그 저장소의 그 grant 로 건 잡만, 폐기와 `--replace` 는 그 토큰이 건 것 전부(§4.5 ·
    # `_withdraw_release_rights_tx` 의 `repo=` · `via=`) — P3 1라운드
    assert (
        "Withdrawing a grant cancels the go-live jobs booked with that grant, for that repository "
        "only, that have not started"
    ) in golive
    assert (
        "cancel every go-live job booked with that token's right that has not started, "
        "whatever the repository"
    ) in golive
    assert "cancel that token's go-live jobs that have not started:" not in golive


def test_gl41_the_plan_lists_the_release_key_and_the_grant_command():
    plan = read("PLAN.md")
    whoami = next(line for line in plan.splitlines() if line.startswith("| `GET /api/whoami`"))
    assert "`{name, admin, kind, release}`" in whoami
    security = flat(section(plan, "## 보안"))
    assert "`rcm token grant <name> release --repo <저장소>`" in security


def test_gl41_the_changelog_names_the_new_database_and_the_changed_answers():
    log = read("CHANGELOG.md")
    unreleased = flat(section(log, "## [Unreleased]"))
    for words in (
        "**Database v28.**",
        "403 `release_grant_required` instead of `admin_required`",
        "409 `role_not_configured` for every token, admin included",
        "`rcm token grant <name> release --repo <repo>`",
    ):
        assert words in unreleased, words
    # 거두기의 범위(P3 1라운드)와 PR A(#404)의 링크 — A 가 더한 항목 셋마다 하나
    assert "Withdrawing a grant cancels that token's go-live jobs for that repository" in unreleased
    assert "cancels that token's go-live jobs that have not started" not in unreleased
    link = "([#404](https://github.com/monocsp/remote_ci_monitor/pull/404))"
    for head in (
        "- **A client token can go live for one repository.**",
        "- **Database v28.**",
        "- **A token without the right to go live gets 403 `release_grant_required`",
    ):
        line = next(ln for ln in log.splitlines() if ln.startswith(head))
        assert line.endswith(link), head


def test_gl41_the_docs_say_what_a_browser_revoke_the_upgrade_and_an_unread_right_cancel():
    """batch-4 §4 — 브라우저 토큰 하나의 폐기가 닫는 범위(결정 794, §3.1 고침), 읽을 수 없는 출처를
    닫는 규칙(P3 2라운드에 더한, 명세에 없는 닫힌 쪽 규칙), 판 28 채우기가 닫는 경우 전부
    (`_backfill_release_auth_tx`), plan 답의 `null` 을 설정 문서와 CHANGELOG 가 말한다."""
    golive = flat(section(read("docs/configuration.md"), "### Going live (`golive`)"))
    for words in (
        "Revoking only a browser token cancels the not-started go-live jobs that browser token, "
        "and the browsers signed in with it, booked",
        "Any withdrawal or revocation also cancels every not-started go-live job whose recorded "
        "right the server cannot read.",
        "both are `null`: unknown, neither yes nor no",
        # batch-5 §4.2 — 75 뒤 판정이 요청 토큰과 그 로그인 사슬도 본다
        "a running job of a revoked browser token gets no next attempt either, even though its "
        "client keeps the right",
        # batch-5 §4.3 낮음 — plan 잡은 이미 제출됐고 응답 코드는 그대로다
        "The plan job was already submitted",
        "the status code stays the same",
    ):
        assert words in golive, words
    assert "still gets its next attempt" not in golive
    assert "plan job is still queued" not in golive
    log = flat(section(read("CHANGELOG.md"), "## [Unreleased]"))
    for words in (
        "Revoking only a browser token cancels the not-started go-live jobs that browser token "
        "and the browsers signed in with it booked",
        "Any withdrawal or revocation also cancels every not-started go-live job whose recorded "
        "right cannot be read.",
        "the requesting token's row is gone, the admin token is revoked, or the chain from a "
        "browser token to its admin is dead",
        "a running one is left to finish but gets no next attempt when it exits 75",
        "(both `null` when the server could not read the right",
        "or after the token that booked it is revoked",
        "the plan job was submitted all the same and the status code does not change",
    ):
        assert words in log, words
    assert "a booked one whose admin token is already revoked is cancelled" not in log
    assert "go-live jobs it booked itself" not in log
    assert "the plan job is still queued" not in log


def test_gl41_the_docs_say_a_withdrawn_job_stays_withdrawn_and_a_lost_chain_cancels():
    """batch-6 §4.2 — 거둔 순간 걸린 도는 잡은 뒤에 다시 로그인하거나 권한을 다시 줘도 다음
    시도가 없다(§4.1, 2026-12-23 오너 답 「폐기 순간에 막는다」). 그리고 5차가 넓힌 범위: 토큰을
    폐기하면 요청 토큰의 로그인 사슬을 따라갈 수 없는 시작 전 출시 잡도 닫는다. 설정 문서의
    A 구역과 CHANGELOG 의 A 항목이 한 문장씩 말한다."""
    golive = flat(section(read("docs/configuration.md"), "### Going live (`golive`)"))
    for words in (
        "signing the same browser in again, pairing that name with `rcm pair --replace`, or "
        "granting the right again later does not give that job its next attempt back: book the "
        "go-live again.",
        "Revoking a token also cancels every not-started go-live job whose booking token's "
        "sign-in chain the server cannot follow",
    ):
        assert words in golive, words
    log = flat(section(read("CHANGELOG.md"), "## [Unreleased]"))
    for words in (
        "signing the browser in again, `rcm pair --replace` or granting the right again later "
        "does not bring that next attempt back: book the go-live again.",
        "Revoking a token also cancels every not-started go-live job whose booking token's "
        "sign-in chain cannot be followed",
    ):
        assert words in log, words


# ── PR B — rcm token · rcm release golive · rcm check · doctor · 운영 문서(GL27 · GL28 · GL42) ──


# ── PR C — 웹의 출시 예약 영역(GL43) ────────────────────────────────────────────────────


def _golive_item(path: str, start: str) -> str:
    """usage 문서의 출시 예약 그림 아래 첫 번호 항목 — `start` 로 시작해 다음 번호 항목 앞까지."""
    text = read(path)
    at = text.find(start)
    assert at >= 0, (path, start)
    end = text.find("\n2. ", at)
    return flat(text[at : end if end >= 0 else len(text)])


def test_gl43_the_usage_guides_say_a_release_grant_can_send_a_go_live():
    """GL43 — 두 언어의 usage 문서가 「admin 토큰이 있을 때만」 이라고 하지 않고 그 저장소의 출시
    권한이 있는 토큰도 보낼 수 있다고 말한다. 403 에 로그인을 두고 권한을 다시 읽는 것도 말한다."""
    en = _golive_item("docs/usage.md", "1. **Schedule go-live**, on the version page")
    assert "only with an admin token" not in en
    assert "an admin token or a token granted release for this repository" in en
    assert "`rcm token grant <name> release --repo <repo>`" in en
    assert "keeps you signed in" in en
    ko = _golive_item("docs/usage.ko.md", "1. 버전 페이지의 **출시 예약**(Schedule go-live)")
    assert "admin 토큰이 있을 때만" not in ko
    assert "admin 토큰이거나 이 저장소의 출시 권한이 있는 토큰" in ko
    assert "`rcm token grant <이름> release --repo <저장소>`" in ko
    assert "로그인은 그대로 두고" in ko
    for whole in (read("docs/usage.md"), read("docs/usage.ko.md")):
        assert "only with an admin token" not in flat(whole)
        assert "admin 토큰이 있을 때만 열린다" not in flat(whole)


#: 「admin 만 보낼 수 있다」는 뜻의 여러 꼴 — 옛 문장 하나만이 아니라 같은 뜻의 다른 표현도 잡는다
_ADMIN_ONLY_EN = (
    re.compile(r"\bonly\b[^.]{0,40}\badmins?\b", re.I),  # only with an admin · Only an admin
    re.compile(r"\badmins?\b[^.]{0,20}\bonly\b", re.I),  # admin-only · admin tokens only
    re.compile(r"\b(?:needs?|requires?|must (?:have|use)|with) an admin token\b(?! or)", re.I),
    re.compile(r"\breserved (?:for|to) (?:an )?admins?\b", re.I),
)
_ADMIN_ONLY_KO = (
    re.compile(r"admin\s*(?:토큰)?\s*(?:만|전용)"),  # admin 만 · admin 토큰만 · admin 전용
    re.compile(r"admin 토큰이 있(?:을 때만|어야)"),
    re.compile(r"admin 토큰이어야"),
    re.compile(r"관리자\s*(?:만|전용)"),
)


def test_gl43_the_go_live_section_has_no_other_admin_only_wording():
    """GL43 — 출시 예약 영역이 든 절 전체(영어 「The Store tab: review state and going live」,
    한국어 「스토어 탭: 심사 상태와 출시」)에 「admin 만」이라는 뜻의 다른 표현이 남지 않았다.
    옛 문장 하나만 빼고 다른 꼴로 같은 말을 남긴 문서도 여기서 빨갛다."""
    en = flat(section(read("docs/usage.md"), "### The Store tab: review state and going live"))
    ko = flat(section(read("docs/usage.ko.md"), "### 스토어 탭: 심사 상태와 출시"))
    assert "Schedule go-live" in en and "출시 예약" in ko  # 절을 제대로 잘랐다
    for lang, text, patterns in (("en", en, _ADMIN_ONLY_EN), ("ko", ko, _ADMIN_ONLY_KO)):
        found = [m.group(0) for p in patterns for m in p.finditer(text)]
        assert found == [], (lang, found)


def test_gl43_plan_says_a_golive_403_does_not_erase_the_saved_token():
    """GL43 — PLAN.md 웹 UI 절의 「401/403 만 저장값 삭제」 바로 뒤에 golive 출시의 403 예외가
    붙어 있다(결정 809, F46)."""
    plan = flat(read("PLAN.md"))
    assert (
        "401/403 만 저장값 삭제(golive 출시의 403 `release_grant_required` 는 권한이 없다는 답이라 "
        "저장값을 지우지 않고 권한을 다시 읽는다 — M19 결정 809)"
    ) in plan
