"""M10 PR2 — 문서와 PLAN 의 잠금: 서브 SSH 준비(명세 §4.8 ~ §4.12 · K5 ~ K7 · K14)."""

from __future__ import annotations

# 1.0.0 릴리스 뒤에는 이 항목이 `[Unreleased]` 가 아니라 `[1.0.0]` 절에 있다 — 그 절을 읽는다
import re
from pathlib import Path

from remote_ci_monitor import worker_launch

ROOT = Path(__file__).resolve().parent.parent


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    start = text.index(heading)
    nxt = re.search(r"^#{2,3} ", text[start + len(heading) :], re.M)
    return text[start : start + len(heading) + (nxt.start() if nxt else len(text))]


def test_the_plan_lists_both_new_routes_one_path_per_row_so_the_anonymous_probe_finds_them():
    plan = read("PLAN.md")
    table = plan[plan.index("## 서버 API") :]
    table = table[: table.index("\n## ", 5)]
    assert re.search(r"^\| `POST /worker/ssh` \| worker", table, re.M)
    assert re.search(r"^\| `GET /api/devices/ssh` \| admin", table, re.M)
    for word in ("device_ssh_off", "pair_required", "bad_ssh_offer", "ssh_offer_bad_mac"):
        assert f"`{word}`" in table or word in table, word
    assert "ssh_unavailable" in table and "rcm-ssh-accept-v1" in table
    assert "device_ssh = true" in plan


def test_operating_has_the_ssh_section_with_what_is_written_and_what_removes_it():
    body = section(read("docs/operating.md"), "## SSH to workers")
    for word in (
        "`authorized_keys`",
        "restrict,pty,expiry-time=",
        "rcm-managed pair:<pair_id>",
        "7 days",
        "`<data_dir>/ssh/`",
        "`device_ssh = false`",
        "`GET /api/devices/ssh`",
        "`ssh_port`",
        "`ssh_authorized_keys`",
        "`rcm leave`",
        "`sshd_off`",
        "`custom_data_dir`",
        "not that the coordinator can reach it",
    ):
        assert word in body, word
    assert "can open a session" not in body


def test_the_rust_refused_section_says_both_ssh_keys_are_no_longer_refused():
    # M13 PR4 (L1) — 두 키는 앞단 몫이 되어 거절 목록에서 빠진다
    body = section(read("docs/operating.md"), "### What the Rust worker refuses")
    for name in ("ssh_port", "ssh_authorized_keys"):
        assert name not in worker_launch.RUST_REFUSED_KEYS
        assert name in worker_launch.FRONT_KEYS
        assert f"`{name}`" in body, name
    assert "not refused" in body


def test_configuration_names_the_switch_and_both_worker_keys():
    text = read("docs/configuration.md")
    assert "`[server] device_ssh`" in text and "`device_ssh = false`" in text
    assert "`ssh_port` and `ssh_authorized_keys`" in text
    assert "operating.md#ssh-to-workers" in text


def test_usage_guides_say_how_to_ssh_in_and_where_it_is_turned_off():
    en = read("docs/usage.md")
    assert "### SSH to a paired worker" in en and "ssh rcm-build-01" in en
    assert "device_ssh = false" in en and "sshd_off" in en
    ko = read("docs/usage.ko.md")
    assert "### 짝지은 워커에 SSH 로 들어가기" in ko and "ssh rcm-build-01" in ko
    assert "device_ssh = false" in ko and "sshd_off" in ko


def test_the_changelog_unreleased_names_the_feature():
    text = read("CHANGELOG.md")
    unreleased = text[text.index("## [1.0.0]") :]
    unreleased = unreleased[: unreleased.index("\n## [", 5)]
    assert "`ssh rcm-build-01`" in unreleased and "`POST /worker/ssh`" in unreleased
    assert "device_ssh = false" in unreleased
