"""M17 PR8 — the docs say what the code does about a Windows first main and a handover."""

from __future__ import annotations

from pathlib import Path

from remote_ci_monitor.core import setup as core

ROOT = Path(__file__).resolve().parents[1]


def read(name: str) -> str:
    return " ".join((ROOT / name).read_text(encoding="utf-8").split())


def test_wm99_operating_names_the_revert_command_and_never_claims_a_revert():
    text = read("docs/operating.md")
    assert core.REVERT_NETWORK_COMMAND in text and "revert-wanted" in text
    assert "It never says they were reverted" in text


def test_wm46_operating_describes_the_windows_first_main_and_its_unsure_answer():
    text = read("docs/operating.md")
    assert "A Windows computer as the first main" in text
    assert "exit 2" in text and "coordinator-worker" in text
    assert "which cannot be the main" not in text


def test_wm53_operating_no_longer_lists_windows_among_the_refusals_of_the_check():
    text = read("docs/operating.md")
    assert "when it is Windows (`target_windows`)" not in text
    assert "no longer refuses Windows" in text


def test_wm46_the_changelog_entry_for_the_windows_main_is_tagged_m17():
    text = read("CHANGELOG.md")
    start = text.index("A Windows computer can be the first main")
    assert "(M17)" in text[start : start + 2500]


# ── 1라운드(D1 · D2 · E4 · E5) ────────────────────────────────────────────────


def test_d1_operating_says_a_windows_handover_asks_for_no_administrator_and_how_to_prepare():
    text = read("docs/operating.md")
    assert core.PREPARE_MAIN_COMMAND in text and core.PREPARE_WORKER_COMMAND in text
    assert "asks for no administrator permission" in text
    for code in ("target_windows_not_prepared", "handover_not_prepared"):
        assert code in text and code in read("CHANGELOG.md")


def test_d2_operating_says_the_retired_windows_main_keeps_its_server_task():
    text = read("docs/operating.md")
    assert (
        "Its server task stays registered and keeps starting the server in the retired mode" in text
    )
    assert "never deleted by a handover" in text


def test_e4_operating_names_exactly_which_adapters_the_first_main_check_leaves_out():
    text = read("docs/operating.md")
    for word in (
        "interface type 53",
        "131",
        "loopback",
        "neither a connection profile nor a default gateway",
    ):
        assert word in text
    assert "(Tailscale, VPN, Hyper-V, WSL)" not in text  # 이름으로 빼는 것처럼 읽히던 문장


def test_c3_operating_says_the_retirement_always_prints_the_revert_command_and_the_empty_mark():
    text = read("docs/operating.md")
    assert "always prints" in text and "an empty file" in text


def test_commands_name_the_prepare_option_in_both_languages():
    for name in ("docs/commands.md", "docs/commands.ko.md"):
        assert "--prepare main" in read(name) and "--prepare worker" in read(name)


# ── 4라운드(H4 · M-c · M-e) ───────────────────────────────────────────────────


def test_h4_operating_says_a_windows_new_machine_refuses_clashing_file_names_before_it_downloads():
    text = read("docs/operating.md")
    assert "target_file_names" in text and "target_file_names" in read("CHANGELOG.md")
    assert "before it downloads anything" in text
    assert "a trailing dot or space" in text


def test_me_operating_says_the_temporary_downloads_live_outside_the_copied_tree():
    text = read("docs/operating.md")
    assert "outside the tree it is copying" in text
    assert "next to the destination" not in text  # 3라운드의 자리는 이제 틀리다


def test_mc_operating_says_every_worker_setup_path_clears_the_left_mark_and_the_keeper_says_so():
    text = read("docs/operating.md")
    assert "with or without the administrator step" in text
    assert "says so in its log" in text


# ── 6라운드(G1 · G2 · G3 · G4 · G8) ───────────────────────────────────────────


def test_g1_operating_says_every_name_that_lands_on_the_new_machine_is_checked():
    text = read("docs/operating.md")
    assert "the names under `ssh/`" in text and "right before" in text
    assert "only renamed in case" in text
    assert "every name that lands on the new Windows machine" in read("CHANGELOG.md")


def test_g2_g3_operating_says_the_left_mark_is_kept_for_another_config_and_set_on_a_failed_merge():
    text = read("docs/operating.md")
    assert "only when the mark names the config being set up" in text
    assert "marked as having left the worker role before the restore" in text
    assert "cannot restore the old worker config" in read("CHANGELOG.md")


def test_g4_g8_operating_says_a_narrowed_rule_is_a_conflict_and_a_done_record_ends_a_resume():
    text = read("docs/operating.md")
    assert "narrowed to one address or a subnet" in text and "as a conflict" in text
    assert "recorded this handover as done" in text
    assert "restricted to a local address" in read("CHANGELOG.md")


# ── 7라운드(K1 · K2 · K3 · K5) ─────────────────────────────────────────────────


def test_k_operating_says_control_names_are_reserved_and_an_unmarked_config_is_moved():
    text = read("docs/operating.md")
    assert "cannot take the name of a file the handover itself writes" in text
    assert "moved aside" in text and "may start at the next boot" in text
    assert "are one file on the disk" in text
    assert "when that database cannot be read" in text
    assert "marked as having left the marked as having left" not in text
    assert "copied file cannot take the name of a handover control file" in read("CHANGELOG.md")


# ── 8라운드(P1 · P2 · P3) ──────────────────────────────────────────────────────


def test_p_operating_says_either_key_makes_names_alike_and_an_unverifiable_identity_stops():
    text = read("docs/operating.md")
    assert "either their case-folded form or their" in text
    assert "`ß` and `ss`" in text
    assert (
        "keeps the old entry" in text
        and "rolls the handover back after the seal, before the database is fetched" in text
    )
    assert "or cannot even be" in text
    assert "Names that Windows may see as one file are refused up front" in read("CHANGELOG.md")
