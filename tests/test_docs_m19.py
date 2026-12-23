"""M19 — 문서가 golive 출시 권한(grant)을 말한다(docs/m19-workplan.md §4.11 · §7 GL41 ~ GL43).

이 파일은 세 PR 이 함께 쓴다. 각 PR 은 자기 머리글 아래에 함수만 더한다(§5 의 shared 규칙).
문서를 읽는 시험이라 이름이 `test_docs_` 로 시작한다(`tests/conftest.py`).
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 1.1.0 릴리스 뒤에는 M19 항목이 `[Unreleased]` 가 아니라 `[1.1.0]` 절에 있다. 그 절을 읽는다
RELEASED = "## [1.1.0]"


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
    unreleased = flat(section(log, RELEASED))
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
    log = flat(section(read("CHANGELOG.md"), RELEASED))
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
    log = flat(section(read("CHANGELOG.md"), RELEASED))
    for words in (
        "signing the browser in again, `rcm pair --replace` or granting the right again later "
        "does not bring that next attempt back: book the go-live again.",
        "Revoking a token also cancels every not-started go-live job whose booking token's "
        "sign-in chain cannot be followed",
    ):
        assert words in log, words


# ── PR B — rcm token · rcm release golive · rcm check · doctor · 운영 문서(GL27 · GL28 · GL42) ──

#: F50 — `rcm token` 행 첫 칸의 세 꼴. 두 언어에 글자 그대로 같다
TOKEN_FORMS = (
    r"`rcm token add NAME [--admin\|--worker] [--release REPO]`",
    "`rcm token grant NAME release --repo REPO`",
    "`rcm token revoke-grant NAME release --repo REPO`",
)


def command_row(rel: str, start: str) -> list[str]:
    """명령 표에서 첫 칸이 `start` 로 시작하는 행의 칸들."""
    for line in read(rel).splitlines():
        if line.startswith(f"| {start}"):
            return [c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]]
    raise AssertionError(f"{rel}: no row starting with {start!r}")


def test_gl42_the_token_rows_carry_grant_and_revoke_grant_in_both_languages():
    en = command_row("docs/commands.md", "`rcm token add")
    ko = command_row("docs/commands.ko.md", "`rcm token add")
    assert en[0] == ko[0], (en[0], ko[0])
    for form in TOKEN_FORMS:
        assert form in en[0], form
    text = flat(en[1])
    assert "`grant`" in text and "`revoke-grant`" in text
    # 「그 토큰의 시작 전 출시 잡 모두」는 `revoke` 만, `revoke-grant` 는 그 저장소에서 그 grant 로
    # 건 것만(GL11 · configuration.md 「Who can go live」) — P3 2라운드 -a #2 · -b #1
    # batch-7 — A 가 합쳐진 뒤 `revoke` 는 그 토큰으로 로그인한 브라우저들이 건 예약도 닫는다
    # (configuration.md 「Who can go live」 · CHANGELOG #404)
    assert (
        "`revoke` cancels every go-live job that has not started and that the token, or a "
        "browser signed in with it, booked." in text
    )
    assert "`revoke` cancels every go-live job of that token that has not started." not in text
    assert (
        "`revoke-grant` cancels the go-live jobs booked with that grant in that repository that "
        "have not started." in text
    )
    assert "`revoke` and `revoke-grant` cancel that token's go-live jobs" not in text
    ko_text = flat(ko[1])
    assert (
        "`revoke` 는 그 토큰이나 그 토큰으로 로그인한 브라우저가 건 시작 전 출시 예약을 모두 "
        "취소한다." in ko_text
    )
    assert "`revoke` 는 그 토큰의 시작 전 출시 예약을 모두 취소한다." not in ko_text
    assert (
        "`revoke-grant` 는 그 저장소에서 그 출시 권한으로 건 시작 전 출시 예약만 취소한다."
        in ko_text
    )
    assert "`revoke` 와 `revoke-grant` 는 그 토큰의" not in ko_text


def test_gl42_the_token_rows_say_what_the_grants_marks_mean():
    """P3 2라운드 -b #2 · -a #1 — `grants` 칸의 두 표식과 고치는 법, 설정 없이 돌린 `list` 를
    두 언어가 같은 사실로 적는다."""
    en = flat(command_row("docs/commands.md", "`rcm token add")[1])
    ko = flat(command_row("docs/commands.ko.md", "`rcm token add")[1])
    for words in (
        "In the `grants` column, `(not configured)` means that repository is no longer in the "
        "config.",
        "`(url changed)` means the config's `url` for it is not the one the grant was given for, "
        "so the grant no longer opens a release once the server has re-read the config: have the "
        "server re-read it (`rcm reload`), then `grant` again.",
        "Without a config file `list` shows neither mark.",
    ):
        assert words in en, words
    for words in (
        "`grants` 칸의 `(not configured)` 는 그 저장소가 설정에서 빠졌다는 표시다.",
        "`(url changed)` 는 설정에 적힌 그 저장소의 `url` 이 출시 권한을 줄 때와 다르다는 표시다.",
        "서버가 설정을 다시 읽고 나면 그 권한으로는 출시할 수 없다. 서버가 설정을 다시 읽게 "
        "한 뒤(`rcm reload`) 출시 권한을 다시 준다.",
        "설정 파일 없이 `list` 를 돌리면 두 표시 모두 붙지 않는다.",
    ):
        assert words in ko, words


def test_gl42_the_token_rows_say_what_revoke_prints_and_what_already_granted_adds():
    """P3 3라운드 -b #1 · -b #3, P5 GAP 1, P6 6차 2 — `revoke` · `revoke-grant` 가 stderr 에 찍는
    두 줄과 종료 0, `already granted` · `granted … again` 뒤에 붙는 reload 줄(설정을 바꿨다는
    조건이 문장에 있다), 설정 파일 없이 돈 `grant` · `add --release` 의 거절을 두 언어가 같은
    사실로 적는다. 잡 번호 예는 `#N` 꼴만 쓴다."""
    en = flat(command_row("docs/commands.md", "`rcm token add")[1])
    ko = flat(command_row("docs/commands.ko.md", "`rcm token add")[1])
    for words in (
        "Both print on stderr the jobs they cancelled (`cancelled go-live job(s) #N (not "
        "started)`) and one line for each running job they left (`still running: #N — rcm "
        "cancel N stops it`), and exit **0**.",
        # batch-7 — 남겨 둔 도는 잡은 75 로 끝나도 다음 시도가 없다(CHANGELOG #404)
        "A running job they left gets no next attempt: when it exits 75, it ends `cancelled`.",
        "When the token already had the grant, or had it for an older `url` of the repository "
        "(`granted … again`), `grant` adds a line: if you changed the config and the server "
        "still refuses the release, the server has not re-read it, so run `rcm reload`.",
        "Without one, `grant` and `add --release` cannot check the repository: they exit **2** "
        "and ask for `--config`.",
    ):
        assert words in en, words
    for words in (
        "두 명령 모두 취소한 잡을 stderr 에 `cancelled go-live job(s) #N (not started)` 로 찍고, "
        "남겨 둔 도는 잡마다 `still running: #N — rcm cancel N stops it` 한 줄을 찍은 뒤 **0** "
        "으로 끝난다.",
        "남겨 둔 도는 잡은 75 로 끝나도 다음 시도를 받지 않고 `cancelled` 로 끝난다.",
        "토큰에 출시 권한이 이미 있었거나 그 저장소의 예전 `url` 로 받은 권한이 있었으면"
        "(`granted … again`) `grant` 는 한 줄을 더 찍는다. 설정을 바꿨는데도 서버가 출시를 "
        "거절한다면 서버가 그 설정을 아직 다시 읽지 않은 것이니 `rcm reload` 를 돌리라는 줄이다.",
        "설정 파일 없이 돌린 `grant` 와 `add --release` 는 저장소를 확인할 수 없어서 "
        "`--config` 를 달라고 하고 **2** 로 끝난다.",
    ):
        assert words in ko, words
    for text in (en, ko):
        assert not re.search(r"#\d", text), text  # 잡 번호 예는 `#N` 꼴만


def test_gl42_the_notify_example_sends_and_says_how_to_apply_it():
    """P3 2라운드 -b #3 — 예의 훅이 실제로 보내고, 출력은 서버가 버린다는 것, `[[notify]]` 를
    고친 뒤 반영하는 법(`reload_config` 의 `RELOADABLE_NOT` 에 `notify` 가 있다), CLI 가 거둔
    출시 잡의 알림이 늦게 온다는 것(`JANITOR_SECONDS`)을 적는다."""
    guide = read("docs/configuration.md")
    start = guide.index("- **Notifications** —")
    notes = guide[start : guide.index("- **Job links** —", start)]
    assert 'echo "go-live #$RCM_JOB_ID' not in notes
    assert (
        'curl -fsS --data-urlencode "text=go-live #$RCM_JOB_ID $RCM_STATE ($RCM_REQUESTER)"'
        in notes
    )
    text = flat(notes)
    for words in (
        "The server throws a hook's output away, so the hook sends the message itself",
        "a `url` rule, above, POSTs the job as JSON instead",
        "`rcm reload` refuses a changed `[[notify]]` and keeps the old rules: restart the server "
        "to apply it.",
        "A go-live that `rcm token revoke-grant` or `rcm token revoke` cancelled is announced "
        "when the running server notices it, about 10 seconds later.",
    ):
        assert words in text, words


def test_gl42_golive_and_pair_rows_say_who_can_go_live_and_what_replace_does():
    golive_en = flat(command_row("docs/commands.md", "`rcm release golive")[1])
    golive_ko = flat(command_row("docs/commands.ko.md", "`rcm release golive")[1])
    assert "(admin)" not in golive_en and "(관리자)" not in golive_ko
    assert "a client token granted release for that repository" in golive_en
    assert "그 저장소의 출시 권한을 받은 클라이언트 토큰" in golive_ko
    pair_en = flat(command_row("docs/commands.md", "`rcm pair --worker")[1])
    pair_ko = flat(command_row("docs/commands.ko.md", "`rcm pair --worker")[1])
    assert (
        "`--replace` deletes that name's release grants and cancels its go-live jobs that have "
        "not started" in pair_en
    )
    assert "`--replace` 는 그 이름의 출시 권한을 지우고 시작 전 출시 예약을 취소한다" in pair_ko


def test_gl42_operating_says_what_restore_revoke_and_replace_do_to_releases():
    ops = read("docs/operating.md")
    restore = flat(section(ops, "### Before you restore the database or revoke a token"))
    assert (
        "Restoring an older backup also brings back the release grants and the booked go-live "
        "jobs as they were then" in restore
    )
    for words in (
        "`grants` column of `rcm token list`",
        "`rcm token revoke-grant <name> release --repo <repo>`",
        "`rcm cancel <job>`",
    ):
        assert words in restore, words
    # P3 2라운드 -b #8 — 예약된 출시 잡을 보는 명령(`rcm jobs` 는 대기 · 예약 · 최근 잡을 보인다)
    assert "and the booked go-live jobs (`rcm jobs`)" in restore
    replace = flat(section(ops, "### After `rcm pair --replace`"))
    assert (
        "Replacing also deletes the old token's release grants and cancels its go-live jobs that "
        "have not started" in replace
    )
    start = ops.index("**Removing a device or revoking its token?**")
    revoke = flat(ops[start : ops.index("**After you remove a worker.**", start)])
    # batch-7 — A 가 합쳐진 뒤 폐기는 브라우저 후손의 예약과 읽을 수 없는 권한의 예약도 닫고,
    # 도는 잡은 75 뒤에 다음 시도를 받지 않는다
    # (configuration.md 「Who can go live」 · CHANGELOG #404)
    for words in (
        "`rcm token revoke` ends the token at once. It cancels the go-live jobs that have not "
        "started and that the token, or a browser signed in with it, booked, and any go-live job "
        "that has not started whose recorded right the server cannot read.",
        "A go-live job of theirs that is already running is left to finish, but when it exits 75 "
        "it gets no next attempt and ends `cancelled`.",
        # batch-8 — 사슬을 따라갈 수 없는 시작 전 출시 잡도 닫는다(store.py `_requested_under_tx`
        # 의 닫힌 쪽 · configuration.md A 구역의 같은 문장). 그 밖에는 취소하지 않는다
        "It also cancels every go-live job that has not started whose booking token's sign-in "
        "chain the server cannot follow (a token on it is gone, or the chain loops or runs too "
        "long).",
        "Apart from these, revoking cancels no job.",
    ):
        assert words in revoke, words
    assert "Revoking cancels no other job." not in revoke
    assert "cancels the go-live jobs that token booked and that have not started" not in revoke
    assert "does nothing else" not in revoke


def test_gl42_the_notify_example_is_the_one_gl27_runs():
    # 이 파일의 머리는 A 의 것이라 B 의 import 는 함수 안에 둔다(§5 shared 규칙)
    import json

    from test_token_grant_cli_m19 import NOTIFY_EXAMPLE_PRESETS, RELEASE_MATCH

    guide = read("docs/configuration.md")
    start = guide.index("- **Notifications** —")
    notes = guide[start : guide.index("- **Job links** —", start)]
    assert f"presets = {json.dumps(NOTIFY_EXAMPLE_PRESETS)}" in notes
    assert f"*'{RELEASE_MATCH}'*" in notes  # 훅이 `RCM_INPUTS` 에서 찾는 글자 그대로
    assert "`RCM_REQUESTER` is `store:<token>`" in flat(notes)


def test_gl28_booking_and_start_are_no_notify_events():
    import pytest

    from remote_ci_monitor.config import ConfigError, parse_notify

    for state in ("scheduled", "running"):
        rule = {"name": "go-live", "on": [state], "argv": ["/bin/true"]}
        with pytest.raises(ConfigError, match="on must be terminal states or irreversible_hold"):
            parse_notify(rule)
    guide = read("docs/configuration.md")
    start = guide.index("- **Notifications** —")
    notes = flat(guide[start : guide.index("- **Job links** —", start)])
    assert (
        "There is no notification when a go-live is booked or starts: `on` takes final states and "
        "`irreversible_hold` only" in notes
    )


def test_gl42_the_golive_guide_shows_the_grant_and_what_a_withdrawal_leaves():
    guide = read("docs/configuration.md")
    # `section` 은 `sh` 예의 `#   …` 주석 줄을 머리로 읽어 멈춘다 — 다음 `##` 머리까지 자른다
    start = guide.index("### Going live (`golive`)")
    golive = guide[start : guide.index("## Getting files back out of a job", start)]
    assert "rcm token grant alice release --repo app" in golive
    assert "#   this token cannot go live: alice has no release grant for app" in golive
    text = flat(golive)
    sentence = (
        "When a withdrawn right closes the last attempt, a local lane leaves no artifact bundle "
        "for it, while a remote worker's uploaded bundle stays."
    )
    assert sentence in text
    # 결정 828 문장은 B 의 `sh` 예 뒤에 있다(A 의 새 문단과 줄이 겹치지 않는다)
    assert text.index(sentence) > text.index("rcm token grant alice release --repo app")


def test_gl42_the_store_skill_reads_can_release_first():
    skill = read("src/remote_ci_monitor/skills/rcm-store-connect/SKILL.md")
    part = flat(section(skill, "## Going live from a project skill"))
    assert "--plan --json" in part and "`can_release`" in part
    for value in ("`true`", "`false`", "`null`"):
        assert f"- {value} —" in part, value
    assert "this computer cannot go live" in part


def test_gl42_the_plan_check_and_token_rows_say_what_a_token_can_go_live_for():
    """P3 1라운드 -b #4 · unknown 2 — `--plan` 이 `can_release` 를 알린다는 것, `rcm check` 의
    token 행, 설정의 url 을 바꾼 뒤의 grant 를 두 언어가 같은 사실로 적는다."""
    golive_en = flat(command_row("docs/commands.md", "`rcm release golive")[1])
    golive_ko = flat(command_row("docs/commands.ko.md", "`rcm release golive")[1])
    # P3 2라운드 -b #4 — `--json` 의 두 새 키와 `null`. P6 6차 1 — `null` 은 옛 서버만이 아니라
    # 지금 서버가 권한을 읽지 못했을 때도 온다(A 의 plan 갈래). CLI 는 그때 줄을 더하지 않는다
    assert (
        "`--plan` also says whether this token can go live (`can_release` and `can_release_why` "
        "in `--json`). Both are `null` from an older server, or when the server could not read "
        "the right; the plan then adds no line about it." in golive_en
    )
    assert (
        "`--plan` 은 이 토큰으로 출시할 수 있는지도 알린다(`--json` 의 `can_release` 와 "
        "`can_release_why`). 옛 서버이거나 서버가 권한을 읽지 못했을 때는 둘 다 `null` 이고, "
        "그때 plan 출력에는 이 일에 관한 줄이 붙지 않는다." in golive_ko
    )
    assert "From an older server both are `null`." not in golive_en
    assert "옛 서버에서는 둘 다 `null` 이다." not in golive_ko
    check_en = flat(command_row("docs/commands.md", "`rcm check")[1])
    check_ko = flat(command_row("docs/commands.ko.md", "`rcm check")[1])
    assert "the `token` row also names the repositories this token can go live for" in check_en
    assert "`token` 행은 이 토큰으로 출시할 수 있는 저장소도 보인다" in check_ko
    token_en = flat(command_row("docs/commands.md", "`rcm token add")[1])
    token_ko = flat(command_row("docs/commands.ko.md", "`rcm token add")[1])
    assert (
        "After you change a repository's `url` in the config, have the server re-read it "
        "(`rcm reload`) before you `grant`" in token_en
    )
    # P3 2라운드 -b #6 — 「grant 를 준다」 대신 「출시 권한을 준다」(명령 이름만 코드 표기)
    assert (
        "설정에서 저장소의 `url` 을 바꿨으면 서버가 설정을 다시 읽게 한 뒤(`rcm reload`) "
        "출시 권한을 준다. 서버는 자기가 읽어 둔 url 로 출시 권한을 확인한다." in token_ko
    )
    assert "grant 를 견준다" not in token_ko and "`grant` 를 준다" not in token_ko
    guide = read("docs/configuration.md")
    start = guide.index("# the same plan from a client token that has no grant")
    example = guide[start : guide.index("#   this token cannot go live: alice", start)]
    assert "\nrcm release golive app --build-name 1.2.0 --platform both --plan" in example


def test_gl42_the_changelog_b_lines_say_both_nulls_and_the_renewed_reload_line():
    """P6 6차 1 · 2 — CHANGELOG 의 B 항목(#405)이 `null` 의 두 경우와, `granted … again` 에도 붙는
    reload 줄의 조건을 commands 문서와 같은 사실로 적는다."""
    log = flat(section(read("CHANGELOG.md"), RELEASED))
    assert (
        "`--json` carries `can_release` and `can_release_why` at the top (`null` from an older "
        "server, or when the server could not read the right)." in log
    )
    assert (
        "When the token already has the grant, or had it for an older `url` of the repository, "
        "`grant` adds a line: if you changed the config and the server still refuses the "
        "release, the server has not re-read it, so run `rcm reload`." in log
    )
    # batch-7 — `still running` 줄로 남긴 잡은 75 뒤에 다음 시도가 없다(A 의 #404 항목과 같은 사실)
    assert (
        "Withdrawing or revoking prints the go-live jobs it cancelled and each running one it "
        "left, with `rcm cancel N` to stop it; a running one it left gets no next attempt when it "
        "exits 75." in log
    )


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
