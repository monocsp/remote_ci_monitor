"""M17 PR7 라운드 6 — 실기 대본(`scripts/acceptance/m17_pr7_live.sh`)의 소유 증거 · 고르는 길.

`test_m17_pr7_live_script.py` 의 가짜 컴퓨터(`machine`)가 대본을 끝까지 돌린다. 진짜 PowerShell ·
작업 스케줄러 · 방화벽 · 승인 창은 없다. 터미널이 없어 WM44 · WM90 은 UNKNOWN 이다.
"""

from __future__ import annotations

import re
import subprocess
import sys

import pytest

from test_m17_pr7_live_script import (
    BASH,
    CONFIG,  # noqa: F401
    GUID,
    NORM_GUID,
    OURS,
    REGISTERED,
    SCRIPT,
    needs_bash,
    task_definition,
)
from test_m17_pr7_live_script import machine as live_machine

OWNER = f"{NORM_GUID} Cafe"
#: `recorded_entries` 가 적는 줄 — 망 항목은 앞에 `network ` 가 붙는다
LINE = f"network {OWNER}"
OTHER = "00000000-0000-0000-0000-000000000009"
PUBLIC_7 = f'{{"name":"Cafe","index":7,"guid":"{GUID}","category":"Public"}}\n'
PUBLIC_9 = f'{{"name":"Lab","index":9,"guid":"{{{OTHER.upper()}}}","category":"Public"}}\n'


machine = live_machine  # 같은 가짜 컴퓨터 — pytest 가 이 이름의 fixture 로 본다


def _function(name: str) -> str:
    """대본에 적힌 함수 하나의 글 — 없으면 시험이 실패한다(그 규칙이 대본에 없다)."""
    text = SCRIPT.read_text(encoding="utf-8")
    found = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.M | re.S)
    if found is None:
        pytest.fail(f"the script has no function {name}()")
    return found.group(0)


def _run_function(name: str, *args: str, env: dict[str, str] | None = None):
    assert BASH is not None
    done = subprocess.run(
        [BASH, "-c", f'{_function(name)}\n{name} "$@"', "bash", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        stdin=subprocess.DEVNULL,
        env=env,
        check=False,
    )
    return done.returncode, done.stdout.replace("\r", "").strip()


# ── 망 소유(N7): 읽은 두 기록 · setup 종료 0 · 새 항목 하나 · 물은 망과 정확히 같음 ────────────


@needs_bash
@pytest.mark.parametrize(
    ("before", "after", "code", "owner"),
    [
        ([], [LINE], "0", OWNER),
        ([], [], "0", ""),
        ([], [], "1", ""),
        ([LINE], [LINE], "0", ""),
        (["?"], [LINE], "0", "?"),
        ([], ["?"], "0", "?"),
        ([], [LINE], "1", "?"),
        ([], [LINE, f"network {OTHER} Lab"], "0", "?"),
        ([], [f"network {OTHER} Cafe"], "0", "?"),
        ([], [f"network {NORM_GUID} Other"], "0", "?"),
    ],
    ids=[
        "one new entry that is the asked network",
        "nothing new",
        "nothing new and setup failed",
        "already recorded before",
        "the record before could not be read",
        "the record after could not be read",
        "setup failed and an entry appeared",
        "two new entries",
        "another adapter with the same name",
        "the same adapter with another name",
    ],
)
def test_r6e_n7_the_network_is_this_runs_only_on_complete_evidence(
    tmp_path, before, after, code, owner
):
    one, two = tmp_path / "before.txt", tmp_path / "after.txt"
    one.write_text("".join(f"{x}" + chr(10) for x in before), encoding="utf-8")
    two.write_text("".join(f"{x}" + chr(10) for x in after), encoding="utf-8")
    status, said = _run_function("network_owner", str(one), str(two), code, GUID, "Cafe")
    assert (status, said) == (0, owner), (status, said)


@needs_bash
def test_r6e_n7_only_networks_that_were_changed_count_and_they_carry_the_guid(machine):
    machine.record(
        {
            "v": 1,
            "firewall": {"rules": [{"name": "rcm-mdns", "state": "created"}]},
            "network": {
                "profiles": [
                    {"name": "Cafe", "guid": GUID, "state": "changed"},
                    {"name": "Lab", "guid": f"{{{OTHER}}}", "state": "intent"},
                ]
            },
        }
    )
    env = {**machine.env(), "PY": sys.executable, "PD": str(machine.programdata)}
    status, said = _run_function("recorded_entries", "changed", env=env)
    assert (status, said) == (0, LINE), said


# ── 작업 증거(N8): 등록 때 · 지우기 바로 앞에서 ───────────────────────────────────────────────


def _task(machine, **env):
    return machine.full_run(FAKE_TASK_XML=task_definition(machine.config_path()), **env)


@needs_bash
def test_r6e_n8_a_task_with_evidence_that_still_holds_is_removed(machine):
    code, text = _task(machine)
    assert "remove_service" in machine.calls(), text


@needs_bash
def test_r6e_n8_a_setup_that_failed_is_no_evidence_even_if_the_task_looks_ours(machine):
    code, text = _task(machine, FAKE_SETUP_EXIT="1")
    assert "remove_service" not in machine.calls(), text
    assert "registration-evidence" in text, text


@needs_bash
def test_r6e_n8_a_task_definition_that_could_not_be_read_is_no_evidence(machine):
    code, text = _task(machine, FAKE_TASK_QUERY_EXIT="1")
    assert "remove_service" not in machine.calls(), text
    assert "registration-evidence" in text, text


@needs_bash
def test_r6e_n8_a_definition_of_another_config_is_no_evidence(machine):
    other = task_definition("C:\\other\\place\\server.toml")
    code, text = machine.full_run(FAKE_TASK_XML=other)
    assert "remove_service" not in machine.calls(), text
    assert "registration-evidence" in text, text


@needs_bash
def test_r6e_n8_a_task_replaced_by_another_run_before_the_removal_is_left_alone(machine):
    mine = task_definition(machine.config_path())
    theirs = task_definition("C:\\another\\run\\server.toml")
    code, text = machine.full_run(FAKE_TASK_XML=mine, FAKE_TASK_XML_2=theirs)
    assert "remove_service" not in machine.calls(), text
    assert "FAIL CLEANUP" in text and "registration-evidence(changed)" in text, text


@needs_bash
def test_r6e_n8_a_task_with_another_definition_of_the_same_config_is_left_alone(machine):
    mine = task_definition(machine.config_path())
    other_user = task_definition(machine.config_path(), user="S-1-5-21-9-9-9-2002")
    code, text = machine.full_run(FAKE_TASK_XML=mine, FAKE_TASK_XML_2=other_user)
    assert "remove_service" not in machine.calls(), text
    assert "registration-evidence(changed)" in text, text


@needs_bash
def test_r6e_n8_a_definition_that_cannot_be_read_again_is_left_alone(machine):
    mine = task_definition(machine.config_path())
    code, text = machine.full_run(FAKE_TASK_XML=mine, FAKE_TASK_QUERY_EXIT_2="1")
    assert "remove_service" not in machine.calls(), text
    assert "registration-evidence(unreadable)" in text, text


@needs_bash
def test_r6e_n8_after_a_reboot_the_same_evidence_is_asked_for(machine):
    code, text = machine.after_reboot(
        state_extra=REGISTERED,
        baseline="",
        task_xml=OURS,
        FAKE_TASK_XML=task_definition("C:\\x\\after\\other.toml"),
    )
    assert "remove_service" not in machine.calls(), text
    assert "registration-evidence(changed)" in text, text


# ── 정상 길을 끝까지 돌린다(A1 · A5 · N13) ────────────────────────────────────────────────


def _setup_calls(machine) -> list[str]:
    return [line for line in machine.calls().splitlines() if "cli setup --role" in line]


@needs_bash
def test_r6e_a1_both_runs_reuse_the_data_dir_and_the_rerun_exit_is_checked(machine):
    code, text = machine.full_run(FAKE_RERUN_EXIT="1")
    first, second = _setup_calls(machine)
    assert "--force all --reuse-data-dir --yes" in second, second
    assert "--reuse-data-dir" not in first and "--yes" in first
    assert "FAIL WM43" in text and "rerun-exit(1)" in text, text


@needs_bash
def test_r6e_a1_a_rerun_that_changes_the_rules_is_a_failure(machine):
    code, text = machine.full_run(
        FAKE_RULES_JSON='{"name":"rcm-mdns"}', FAKE_RULES_JSON_2='{"name":"rcm-mdns-x"}'
    )
    assert "FAIL WM43" in text and "rerun-rules-differ" in text, text


@needs_bash
def test_r6e_n13_the_interface_is_picked_by_the_production_selection_including_its_fallback(
    machine,
):
    """기본 경로가 가상 · 터널이라 bind 로 못 찾으면 세는 어댑터 가운데 Public 하나로 간다."""
    code, text = machine.full_run(FAKE_PROFILES=PUBLIC_7 + PUBLIC_9, FAKE_COUNTED="7")
    line = next(line for line in text.splitlines() if line.startswith("UNKNOWN WM44"))
    assert "인터페이스 7" in line, line


@needs_bash
def test_r6e_n13_the_bind_address_interface_wins_over_the_fallback(machine):
    code, text = machine.full_run(
        FAKE_PROFILES=PUBLIC_7 + PUBLIC_9, FAKE_COUNTED="7", FAKE_BIND_INDEX="9"
    )
    line = next(line for line in text.splitlines() if line.startswith("UNKNOWN WM44"))
    assert "인터페이스 9" in line, line


@needs_bash
def test_r6e_n13_two_counted_public_networks_are_not_guessed(machine):
    code, text = machine.full_run(FAKE_PROFILES=PUBLIC_7 + PUBLIC_9, FAKE_COUNTED="7 9")
    line = next(line for line in text.splitlines() if line.startswith("UNKNOWN WM44"))
    assert "알 수 없다" in line and "인터페이스 7" not in line, line


def test_r6e_n7_the_interactive_part_asks_the_owner_with_the_exit_of_setup():
    """답할 터미널이 있어야 도는 줄이라 이 시험은 대본의 글을 본다 — 도는 것은 실기 몫이다."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'recorded_entries changed | sort >"$OUT/record-before.txt"' in text
    assert 'recorded_entries changed | sort >"$OUT/record-after.txt"' in text
    assert '"$OUT/record-after.txt" "$scode" "$netguid" "$netname")' in text
