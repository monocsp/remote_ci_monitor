"""M7 — 문서가 코드와 같은 말을 한다(PR1: 돌 수 있나의 판정과 `[presets.needs]`).

`docs/configuration.md` 의 판정표가 새 코드 여덟을 모두 적고, 키 표에 `[presets.needs]` 가 있고,
`examples/server.toml` 과 `templates/server.toml` 이 같은 주석 블록을 갖고 그 블록을 풀면 실제로
읽힌다. 문서를 읽는 시험은 `tests/test_docs_*.py` 에 둔다(`tests/conftest.py`).
"""

from __future__ import annotations

# 릴리스 뒤에는 M7 항목이 `[Unreleased]` 가 아니라 그 판의 절(1.0.0)에 있다 — `[Unreleased]` 부터
# M7 앞의 마지막 판 `[0.16.0]` 절 앞까지를 본다(test_docs_m5u 와 같은 방식)
import re
import tomllib
from pathlib import Path

from remote_ci_monitor.config import parse_preset
from remote_ci_monitor.core import capability as cap
from remote_ci_monitor.core.model import Needs

ROOT = Path(__file__).resolve().parents[1]
CONFIGURATION = ROOT / "docs" / "configuration.md"
EXAMPLE = ROOT / "examples" / "server.toml"
TEMPLATE = ROOT / "src" / "remote_ci_monitor" / "templates" / "server.toml"
CHANGELOG = ROOT / "CHANGELOG.md"


def needs_block(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("# [presets.needs]"))
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if not line.startswith("#"):
            break
        block.append(line)
        if line.startswith("# gpu_max_percent"):
            break
    return block


def test_the_verdict_table_names_all_eight_new_codes():
    text = CONFIGURATION.read_text(encoding="utf-8")
    for code in sorted(cap.PLACEMENT_CODES):
        assert re.search(rf"^\| `{code}` \| (ineligible|unknown) \|", text, re.M), code


def test_the_new_rows_come_after_workspace_tool_and_before_check_failed():
    text = CONFIGURATION.read_text(encoding="utf-8")
    order = [
        text.index("| `workspace_tool` |"),
        text.index("| `os_mismatch` |"),
        text.index("| `facts_missing` |"),
        text.index("| `check_failed` |"),
    ]
    assert order == sorted(order)


def test_the_keys_table_and_the_section_name_every_needs_key():
    text = CONFIGURATION.read_text(encoding="utf-8")
    assert "| `[presets.needs]` |" in text
    for key in ("os", "disk_gb", "memory_gb", "gpu_max_percent"):
        assert f"`{key}`" in text or f"{key} =" in text, key
    assert "### What a machine must have: scripts, repos, disk, memory, GPU" in text


def test_the_example_and_the_template_carry_the_same_needs_block():
    assert needs_block(EXAMPLE) == needs_block(TEMPLATE)
    assert len(needs_block(EXAMPLE)) == 7


def test_uncommenting_the_needs_block_still_loads():
    lines = [re.sub(r"^# ?", "", line) for line in needs_block(EXAMPLE)]
    body = "\n".join(re.sub(r"\s+#.*$", "", line) for line in lines if not line.startswith(" "))
    data = tomllib.loads(body)
    preset = parse_preset({"name": "p", "argv": ["true"], "needs": data["presets"]["needs"]})
    assert preset.needs == Needs(os=("darwin",), disk_gb=20, memory_gb=8, gpu_max_percent=50)


def test_the_changelog_says_what_a_user_sees():
    text = CHANGELOG.read_text(encoding="utf-8")
    unreleased = text[text.index("## [Unreleased]") :].split("\n## [0.16.0]", 1)[0]
    assert "A job is no longer sent to a machine that cannot run it" in unreleased
    assert "`[presets.needs]`" in unreleased


def test_the_section_states_the_bounds_the_pool_rule_and_the_rollback_note():
    """2라운드 — 위 값 · 풀로 낸 잡의 차례 · `held by load` 의 범위 · 되돌리기 전에 지울 것."""
    text = CONFIGURATION.read_text(encoding="utf-8")
    assert "up to 1,000,000" in text and "`inf`" in text
    assert "`rcm run --pool`" in text and "a failed check holds it" in text
    flat = " ".join(text.split())
    assert "A machine with less memory in total than the job needs never frees up" in flat
    assert "remove it before rolling back" in text
    assert "`rcm doctor` shows a preset whose script or repository is missing" in text


def test_the_docs_do_not_promise_a_no_gpu_verdict_the_samplers_cannot_give():
    """3라운드 낮은 지적 5 — 지금 표본은 GPU 가 없다고 말하지 못한다. 설명서가 약속하지 않는다."""
    text = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    assert "A machine without a GPU, or one with less memory in total" not in text
    assert "cannot say there is no GPU" in text


def test_the_changelog_and_docs_name_the_changed_placement_mode_and_the_lookup_rule():
    """3라운드 낮은 지적 8 — `placement.mode` 가 바뀐 것과 「요청 중 디스크를 안 본다」의 예외."""
    docs = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    log = CHANGELOG.read_text(encoding="utf-8")
    assert "`placement.mode`" in docs and "`placement.mode`" in log
    assert "first request that needs it" in docs


def test_the_docs_say_when_a_new_path_makes_every_machine_measure_again():
    """4라운드 — 명령에 나타난 경로 하나가 모든 컴퓨터를 다시 재게 한다: 늘 때만, 판정이 경로를 쓰는
    any-capable 프리셋에서만, `probe_interval_seconds` 에 한 번까지."""
    flat = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    assert (
        "A path that newly appears in the command of an `any-capable` preset makes every machine "
        "measure again at its next heartbeat, at most once per `probe_interval_seconds`; a path "
        "that disappears changes nothing."
    ) in flat


def test_the_docs_say_which_checks_need_no_line_and_which_need_one():
    """4라운드 추가 (a) — 스크립트 · 저장소 · 비밀은 아무것도 안 써도 보고, 운영체제 · 디스크 ·
    메모리 · GPU 는 `[presets.needs]` 에 쓴 프리셋만 본다(결정 522). 예시 · 설명서 · CHANGELOG 가
    같은 말이다."""
    flat = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    assert "Scripts, repositories and secrets need no setting" in flat
    assert "only for a preset that writes them in `[presets.needs]`" in flat
    assert "Nothing here needs a key" not in flat
    block = " ".join(" ".join(needs_block(EXAMPLE)).replace("#", " ").split())
    assert "no line needed" in block and "checked only when you write them here" in block
    assert needs_block(EXAMPLE) == needs_block(TEMPLATE)
    log = " ".join(CHANGELOG.read_text(encoding="utf-8").split())
    assert "Nothing has to be written for it" not in log
    assert "Scripts, repositories and secrets need no setting" in log


def test_the_docs_and_the_changelog_name_the_spec_keys_the_worker_reads():
    """4라운드 추가 (b) — `GET /worker/spec` 의 프리셋 항목: `paths` · `needs_os` · `role`."""
    flat = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    log = " ".join(CHANGELOG.read_text(encoding="utf-8").split())
    for text in (flat, log):
        assert "`GET /worker/spec`" in text
        assert "`paths`, `needs_os` and `role`" in text


# ── PR2: 어디로 보냈을지를 적는다(명세 §4.2 · §4.4 · §4.5) ─────────────────────────


def routing_section() -> str:
    text = CONFIGURATION.read_text(encoding="utf-8")
    start = text.index("### Where a job would go: recorded, not applied")
    return text[start : text.index("\n### ", start + 5)]


def test_the_routing_section_names_every_code_the_rule_can_write():
    """기록의 코드는 코드의 상수와 같은 낱말이다 — 설명서 표가 하나도 빠지지 않는다."""
    from remote_ci_monitor.core import routing

    section = routing_section()
    codes = [
        routing.CODE_WOULD_YIELD,
        routing.CODE_ONE_MACHINE,
        routing.CODE_NO_HISTORY,
        routing.CODE_CPU_UNKNOWN,
        routing.CODE_TARGET_BUSY,
        routing.CODE_TARGET_UNSURE,
        routing.CODE_TARGET_LATE,
        routing.CODE_BEST_HERE,
        routing.CODE_SMALL_GAIN,
        routing.CODE_GROUP_QUEUED,
        routing.CODE_NOT_PLANNED,
    ]
    for code in codes:
        assert re.search(rf"^\| `{code}` \|", section, re.M), code


def test_the_routing_section_says_it_only_records_and_names_the_route_and_the_keys():
    flat = " ".join(routing_section().split())
    assert "This version only writes the record" in flat
    assert "Nothing is moved" in flat
    for name in (
        "`GET /api/routing?days=N`",
        "`rcm machines --decisions [--days N] [--json]`",
        "`expected_lane`",
        "`routing_choice`",
        "`schema_version` stays 1",
        "never `0`",
    ):
        assert name in flat, name
    assert "50" in flat and "20" in flat and "`not enough runs`" in flat


def test_the_changelog_and_the_plan_name_the_routing_route_and_the_new_keys():
    log = " ".join(CHANGELOG.read_text(encoding="utf-8").split())
    unreleased = log[log.index("## [Unreleased]") :].split(" ## [0.16.0]", 1)[0]
    for name in ("`GET /api/routing?days=N`", "`rcm machines --decisions", "`expected_lane`"):
        assert name in unreleased, name
    plan = (ROOT / "PLAN.md").read_text(encoding="utf-8")
    assert "| `GET /api/routing[?days=N]` | `read_auth` |" in plan


def test_the_workers_send_the_reports_columns_and_the_server_sends_the_specs():
    """앞 검토 — 「Both workers … send them」는 스펙의 열까지 워커가 보낸다는 말로 읽혔다."""
    flat = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    assert "Both workers (Python and Rust) send them." not in flat
    assert "The server sends the spec's columns" in flat


# ── PR3: 시운전(다른 컴퓨터가 같은 결과를 내는지 증명한다) ──────────────────────────────

OPERATING = ROOT / "docs" / "operating.md"


def trial_block(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("# trial_runs ="))
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if not line.startswith("#   "):
            break
        block.append(line)
    return block


def test_the_verdict_table_names_trial_needed_and_the_unproven_detail():
    text = CONFIGURATION.read_text(encoding="utf-8")
    assert re.search(r"^\| `trial_needed` \| unknown \|", text, re.M)
    ok_row = next(line for line in text.splitlines() if line.startswith("| `ok` | eligible |"))
    assert "unproven" in ok_row
    order = [text.index("| `fingerprint_unknown` |"), text.index("| `trial_needed` |")]
    assert order == sorted(order) and text.index("| `trial_needed` |") < text.index(
        "| `ok` | eligible |"
    )
    assert "| `[[presets]]` | `trial_runs` |" in text


def test_the_configuration_doc_has_the_trial_section_with_its_rules():
    flat = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    assert "### Proving another computer: trial runs" in flat
    for phrase in (
        "# trial_runs = 10",
        "The end state and the exit code, and for a failed run the step where it stopped",
        "`RCM_TRIAL=1`",
        "`rcm:trial`",
        "`tree_only`",
        "`no_base`",
        "`rcm machines --machine NAME`",
        "`scripts/ci/rcm-ci.sh` posts no commit status when `RCM_TRIAL=1`",
        "tried once more every day",
    ):
        assert phrase in flat, phrase


def test_the_operating_doc_tells_what_to_expect_and_how_to_stop_trials():
    flat = " ".join(OPERATING.read_text(encoding="utf-8").split())
    assert "## Trial runs on other computers" in flat
    assert "`rcm pause`" in flat and "`RCM_TRIAL=1`" in flat and "`trial_runs = 0`" in flat
    assert "#proving-another-computer-trial-runs" in flat


def test_the_example_and_the_template_carry_the_same_trial_runs_lines():
    assert trial_block(EXAMPLE) == trial_block(TEMPLATE)
    assert len(trial_block(EXAMPLE)) == 3


def test_uncommenting_the_trial_runs_line_still_loads():
    line = trial_block(EXAMPLE)[0]
    value = re.sub(r"^# ", "", re.sub(r"\s+#.*$", "", line))
    data = tomllib.loads(value)
    preset = parse_preset({"name": "p", "argv": ["true"], **data})
    assert preset.trial_runs == 10


def test_the_changelog_says_what_a_user_sees_of_trial_runs():
    text = CHANGELOG.read_text(encoding="utf-8")
    unreleased = text[text.index("## [Unreleased]") :].split("\n## [0.16.0]", 1)[0]
    flat = " ".join(unreleased.split())
    assert "Another computer proves itself before it takes the real jobs" in flat
    for phrase in ("`trial_needed`", "`trial_runs`", "`RCM_TRIAL=1`", "`trial_of`", "`rcm pause`"):
        assert phrase in flat, phrase


# ── PR4: 먼저 끝날 곳으로 보내기(양보 · 스스로 켜고 끄기) ───────────────────────────────

PLAN = ROOT / "PLAN.md"


def choice_block(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("# machine_choice ="))
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if not line.startswith("#"):
            break
        block.append(line)
        if line.startswith("# yield_seconds ="):
            break
    return block


def test_the_configuration_doc_has_the_send_to_the_fastest_section_with_its_rules():
    flat = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    assert "### Sending a job where it finishes first" in flat
    for phrase in (
        "# machine_choice =",
        "# yield_seconds =",
        "`waiting_for_machine`",
        "`routing_mode:<preset>`",
        "`auto_on`",
        "`auto_off`",
        "`yield_expired`",
        "`yielded`",
        "`rcm reload`",
        "never waits more than `yield_seconds` in all",
        '`machine_choice = "fastest"` on a preset that is not `any-capable`',
    ):
        assert phrase in flat, phrase
    assert "| `[[presets]]` | `machine_choice` · `yield_seconds` |" in flat


def test_the_example_and_the_template_carry_the_same_machine_choice_lines():
    assert choice_block(EXAMPLE) == choice_block(TEMPLATE)
    assert len(choice_block(EXAMPLE)) >= 2


def test_uncommenting_the_machine_choice_lines_still_loads():
    first = choice_block(EXAMPLE)[0]
    last = choice_block(EXAMPLE)[-1]
    values = [re.sub(r"^# ", "", re.sub(r"\s+#.*$", "", x)) for x in (first, last)]
    data = tomllib.loads("\n".join(values))
    preset = parse_preset({"name": "p", "argv": ["true"], "placement": "any-capable", **data})
    assert (preset.machine_choice, preset.yield_seconds) == ("auto", 300)


def test_plan_lists_the_new_routing_line_keys():
    lines = PLAN.read_text(encoding="utf-8").splitlines()
    row = next(x for x in lines if "GET /api/routing" in x)
    for key in ("since", "reason", "override", "current"):
        assert key in row, key


def test_the_changelog_says_what_a_user_sees_of_the_fastest_machine_rule():
    text = CHANGELOG.read_text(encoding="utf-8")
    unreleased = text[text.index("## [Unreleased]") :].split("\n## [0.16.0]", 1)[0]
    flat = " ".join(unreleased.split())
    assert "The server turns on sending jobs where they finish first by itself" in flat
    for phrase in ("`machine_choice`", "`yield_seconds`", "`waiting_for_machine`", "`rcm reload`"):
        assert phrase in flat, phrase


def test_the_docs_and_plan_say_what_an_unplaced_preset_and_the_repo_switch_do():
    """M7 PR7 — 설정 문서 · 명령 문서 · PLAN 의 API 표 · CHANGELOG 가 새 동작을 한 말로 한다."""
    conf = " ".join(CONFIGURATION.read_text(encoding="utf-8").split())
    assert "#### Presets with no placement written" in CONFIGURATION.read_text(encoding="utf-8")
    for phrase in (
        "*auto preset*",
        "**off by default**",
        "`trial_unavailable`",
        '`pool = "default"`',
    ):
        assert phrase in conf, phrase
    for name in ("commands.md", "commands.ko.md"):
        assert "--repo-share" in (ROOT / "docs" / name).read_text(encoding="utf-8"), name
    plan = (ROOT / "PLAN.md").read_text(encoding="utf-8")
    row = next(x for x in plan.splitlines() if "POST /api/repos/{repo}/share" in x)
    assert "admin" in row and "repos[]" in row
    flat = " ".join(
        CHANGELOG.read_text(encoding="utf-8")
        .split("## [Unreleased]", 1)[1]
        .split("\n## [0.16.0]", 1)[0]
        .split()
    )
    assert "--repo-share" in flat and "off by default" in flat
