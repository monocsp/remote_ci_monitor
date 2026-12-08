"""M10 PR2 — SSH 파일을 다루는 순수 계층 `core/sshfiles.py`(§4.8 · §4.9 · §4.10).

시험은 모두 tmp 자리의 파일과 `ssh -G` · `ssh-keygen`(아무 데도 닿지 않는 것)만 쓴다. 진짜 `~/.ssh`
는 가드 `refuse_real_system` 이 지킨다.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor.core import sshfiles as sf

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "A" * 48
HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "B" * 48
PAIR = "0123456789abcdef0123456789abcdef"
NOW = datetime(2026, 12, 8, 3, 0, 0, tzinfo=UTC)
needs_ssh = pytest.mark.skipif(shutil.which("ssh") is None, reason="no ssh")


def good_offer(**kw):
    body = {
        "v": 1,
        "state": "prepared",
        "user": "builder",
        "port": 22,
        "host_keys": [HOST_KEY],
        "nonce": "a" * 64,
        "mac": "b" * 64,
    }
    body.update(kw)
    return body


# ── LV42 제안의 꼴 ────────────────────────────────────────────────────────────


def test_lv42_a_well_formed_offer_has_no_problem():
    assert sf.check_offer(good_offer()) is None
    not_prepared = {
        "v": 1,
        "state": "not_prepared",
        "why": "sshd_off",
        "nonce": "a" * 64,
        "mac": "b" * 64,
    }
    assert sf.check_offer(not_prepared) is None


@pytest.mark.parametrize(
    "bad",
    [
        {"host_keys": [HOST_KEY + "\nssh-ed25519 AAAA"]},
        {"host_keys": ['command="x" ' + HOST_KEY]},
        {"host_keys": [HOST_KEY, HOST_KEY, HOST_KEY, HOST_KEY]},
        {"host_keys": []},
        {"host_keys": ["ssh-dss AAAAB3Nza"]},
        {"user": "build er"},
        {"user": "Builder"},
        {"port": 0},
        {"port": 65536},
        {"port": True},
        {"state": "ready"},
        {"v": 2},
        {"extra": 1},
        {"nonce": "short"},
    ],
)
def test_lv42_every_malformed_offer_is_a_problem(bad):
    assert sf.check_offer(good_offer(**bad)) is not None


def test_lv42_a_why_that_is_not_a_word_and_a_big_body_are_problems():
    base = {"v": 1, "state": "not_prepared", "nonce": "a" * 64, "mac": "b" * 64}
    assert sf.check_offer({**base, "why": "because"}) is not None
    assert (
        sf.check_offer({**base, "why": "alias_taken"}) is not None
    )  # 메인이 더하는 낱말은 서브가 못 보낸다
    assert sf.check_offer({**base, "why": "self_test_failed"}) is None
    assert sf.check_offer(["not", "a", "dict"]) is not None


def test_lv42_the_offer_mac_fields_are_the_same_on_both_sides():
    fields = sf.offer_mac_fields("build-01", good_offer())
    assert fields == ("build-01", "prepared", "builder", "22", HOST_KEY, "", "a" * 64)
    other = {"v": 1, "state": "not_prepared", "why": "sshd_off", "nonce": "c" * 64, "mac": "d" * 64}
    assert sf.offer_mac_fields("build-01", other) == (
        "build-01",
        "not_prepared",
        "",
        "",
        "",
        "sshd_off",
        "c" * 64,
    )


# ── LV46 · LV47 · LV49 ~/.ssh/config 의 묶음 ───────────────────────────────────


def test_lv46_the_bundle_goes_on_top_and_the_rest_is_untouched_and_a_second_add_is_a_no_op(
    tmp_path,
):
    data = tmp_path / "data"
    user = "Host old\n  HostName example.org\n"
    added = sf.bundle_add(user, data)
    assert added.endswith(user)
    head = added[: -len(user)]
    assert head.splitlines() == [
        f"# >>> rcm {data} >>>",
        f'Include "{data}/ssh/config"',
        f"# <<< rcm {data} <<<",
    ]
    assert sf.bundle_add(added, data) == added
    assert sf.bundle_remove(added, data) == user
    assert sf.bundle_remove(user, data) == user


def test_lv46_a_file_without_a_final_newline_stays_byte_for_byte(tmp_path):
    data = tmp_path / "data"
    user = "Host old\n  HostName example.org"
    assert sf.bundle_remove(sf.bundle_add(user, data), data) == user


def test_lv46_bundles_of_two_data_dirs_do_not_touch_each_other(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    both = sf.bundle_add(sf.bundle_add("", a), b)
    assert sf.bundle_remove(both, a) == sf.bundle_add("", b)


# ── LV49 · LV50 원자적 쓰기 ───────────────────────────────────────────────────


def test_lv49_a_symlinked_file_stays_a_link_and_the_target_changes(tmp_path):
    dotfiles = tmp_path / "dotfiles"
    dotfiles.mkdir()
    target = dotfiles / "ssh_config"
    target.write_text("Host x\n")
    ssh = tmp_path / ".ssh"
    ssh.mkdir()
    link = ssh / "config"
    link.symlink_to(target)
    sf.atomic_write(link, b"new\n")
    assert link.is_symlink() and os.readlink(link) == str(target)
    assert target.read_bytes() == b"new\n"
    assert sorted(p.name for p in dotfiles.iterdir()) == ["ssh_config"]


def test_lv50_the_new_bytes_are_whole_in_a_temp_file_before_the_rename(tmp_path, monkeypatch):
    path = tmp_path / "config"
    path.write_bytes(b"old\n")
    seen: dict = {}

    def before(tmp):
        seen["target"] = path.read_bytes()
        seen["temp"] = Path(tmp).read_bytes()

    monkeypatch.setattr(sf, "BEFORE_RENAME", before)
    sf.atomic_write(path, b"new\n")
    assert seen == {"target": b"old\n", "temp": b"new\n"}, (
        "the target is replaced only by the rename"
    )
    assert path.read_bytes() == b"new\n"


def test_lv50_a_kill_between_the_temp_file_and_the_rename_leaves_the_old_bytes_whole(
    tmp_path, monkeypatch
):
    tmp_path = tmp_path / "ssh"
    tmp_path.mkdir()
    path = tmp_path / "config"
    path.write_bytes(b"old\n")

    class Killed(BaseException):
        pass

    def die(tmp):
        raise Killed

    monkeypatch.setattr(sf, "BEFORE_RENAME", die)
    with pytest.raises(Killed):
        sf.atomic_write(path, b"new\n")
    assert path.read_bytes() == b"old\n"
    assert [p.name for p in tmp_path.iterdir()] == ["config"], "the temp file does not stay"


def test_lv61_a_new_file_is_0600_and_its_folder_0700_and_an_old_mode_is_kept(tmp_path):
    fresh = tmp_path / "home" / ".ssh" / "authorized_keys"
    sf.atomic_write(fresh, b"x\n")
    assert stat.S_IMODE(fresh.stat().st_mode) == 0o600
    assert stat.S_IMODE(fresh.parent.stat().st_mode) == 0o700
    old = tmp_path / "old"
    old.write_bytes(b"x")
    old.chmod(0o640)
    sf.atomic_write(old, b"y")
    assert stat.S_IMODE(old.stat().st_mode) == 0o640


# ── LV56 · LV61 · LV62 서브의 줄 ──────────────────────────────────────────────


def test_lv56_the_line_has_the_options_an_expiry_the_key_and_the_marks():
    line = sf.authorized_line(KEY, PAIR, NOW + timedelta(days=7))
    assert line == f'restrict,pty,expiry-time="20261215030000Z" {KEY} rcm-managed pair:{PAIR}'
    parsed = sf.parse_line(line)
    assert (
        parsed is not None and parsed.pair_id == PAIR and parsed.expires == NOW + timedelta(days=7)
    )
    assert sf.parse_line(line.replace("restrict,pty", 'restrict,pty,command="x"')) is None
    assert sf.parse_line("ssh-ed25519 AAAA other") is None


@pytest.mark.parametrize(
    "key",
    [
        KEY + "\nssh-ed25519 AAAA",
        KEY + " comment",
        "ssh-rsa AAAAB3NzaC1yc2E" + "A" * 40,
        KEY[:-1],
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "A" * 49,
    ],
)
def test_lv89_only_an_unadorned_ed25519_key_of_the_right_length_passes(key):
    assert not sf.public_key_ok(key)
    assert sf.public_key_ok(KEY)


@pytest.mark.parametrize("before", ["", "a\n", "a", "a\nb", "a\n\n"])
def test_lv61_adding_and_removing_a_line_brings_the_bytes_back(before):
    line = sf.authorized_line(KEY, PAIR, NOW)
    added = sf.add_line(before, line)
    lines = added.split("\n")
    assert line in lines, "the line stands on its own line"
    assert added.startswith(before)
    assert sf.remove_line(added, line) == before


def test_lv61_removing_leaves_a_users_line_added_after_ours_alone():
    line = sf.authorized_line(KEY, PAIR, NOW)
    text = sf.add_line("a", line) + "\nlater\n"
    assert sf.remove_line(text, line) == "a\nlater\n"


def test_lv108_a_line_is_due_for_renewal_below_six_days_left_only():
    line = sf.authorized_line(KEY, PAIR, NOW + timedelta(days=7))
    assert not sf.renew_due(line, NOW)
    assert not sf.renew_due(line, NOW + timedelta(hours=23))
    assert sf.renew_due(line, NOW + timedelta(days=1, seconds=1))
    assert sf.renew_due(line, NOW + timedelta(days=9)), "an expired line is due too"
    assert not sf.renew_due("garbage", NOW)


def test_lv56_the_expiry_text_is_utc_even_for_another_zone():
    zone = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC).astimezone(timezone_plus9())
    assert sf.expiry_text(zone) == "20261208120000Z"


def timezone_plus9():
    from datetime import timezone

    return timezone(timedelta(hours=9))


# ── LV44 · LV45 메인의 managed 파일 ───────────────────────────────────────────


def entry(**kw):
    base = {
        "name": "build-01",
        "connected_at": "2026-12-08T03:00:00Z",
        "addr": "192.0.2.7",
        "user": "builder",
        "port": 2222,
        "aliases": ["rcm-build-01"],
        "host_keys": [HOST_KEY],
        "key_path": "/data/ssh/keys/build-01",
    }
    base.update(kw)
    return sf.Entry(**base)


@needs_ssh
def test_lv44_ssh_reads_the_managed_config_as_the_spec_says(tmp_path):
    data = tmp_path / "data"
    (data / "ssh").mkdir(parents=True)
    text = sf.managed_config([entry(key_path=str(data / "ssh/keys/build-01"))], data)
    cfg = data / "ssh" / "config"
    cfg.write_text(text)
    cfg.chmod(0o600)
    out = subprocess.run(
        ["ssh", "-F", str(cfg), "-G", "rcm-build-01"], capture_output=True, text=True, check=True
    ).stdout
    got = dict(line.split(" ", 1) for line in out.splitlines() if " " in line)
    assert got["hostname"] == "192.0.2.7"
    assert got["user"] == "builder" and got["port"] == "2222"
    assert got["identityfile"] == str(data / "ssh/keys/build-01")
    assert got["hostkeyalias"] == "rcm-build-01"
    assert got["stricthostkeychecking"] == "true"
    assert got["identitiesonly"] == "yes"
    assert got["userknownhostsfile"] == str(data / "ssh/known_hosts")


def test_lv44_two_devices_have_their_own_marked_blocks_and_can_be_cut_out_separately(tmp_path):
    data = tmp_path / "data"
    a, b = entry(), entry(name="build-02", aliases=["rcm-build-02"], key_path="/k2")
    text = sf.managed_config([a, b], data)
    assert "# rcm device build-01 2026-12-08T03:00:00Z" in text
    assert "# end rcm device build-02" in text
    assert sf.managed_config([b], data) == sf.cut_device(text, "build-01")


def test_lv45_known_hosts_has_one_line_per_key_under_the_alias_and_nothing_else():
    two = entry(host_keys=[HOST_KEY, "ecdsa-sha2-nistp256 AAAAE2VjZHNh"])
    text = sf.known_hosts_text([two, entry(name="build-02")])
    lines = text.splitlines()
    assert lines[:2] == [
        f"rcm-build-01 {HOST_KEY}",
        "rcm-build-01 ecdsa-sha2-nistp256 AAAAE2VjZHNh",
    ]
    assert lines[2] == f"rcm-build-02 {HOST_KEY}" and len(lines) == 3


def test_lv45_an_unaliased_device_has_no_block_and_no_known_hosts_lines(tmp_path):
    none = entry(aliases=[])
    assert sf.managed_config([none], tmp_path) == ""
    assert sf.known_hosts_text([none]) == ""


# ── LV48 · LV85 · LV86 · LV87 별칭 규칙 ───────────────────────────────────────


def absent(_name):
    return False


def test_lv85_a_dotted_name_gets_only_the_prefixed_alias():
    assert sf.choose_aliases("build.lan", user_tokens=set(), known=absent) == ["rcm-build.lan"]
    assert sf.choose_aliases("build-01", user_tokens=set(), known=absent) == [
        "rcm-build-01",
        "build-01",
    ]


def test_lv48_a_name_the_user_already_uses_as_a_host_is_not_taken_case_insensitively():
    got = sf.choose_aliases("build-01", user_tokens={"build-01"}, known=absent)
    assert got == ["rcm-build-01"]
    assert sf.choose_aliases("Build-01", user_tokens={"build-01"}, known=absent) == ["rcm-Build-01"]


def test_lv86_a_name_in_known_hosts_is_not_taken_and_an_unreadable_world_is_closed():
    assert sf.choose_aliases("build-01", user_tokens=set(), known=lambda n: n == "build-01") == [
        "rcm-build-01"
    ]
    assert sf.choose_aliases("build-01", user_tokens=None, known=absent) == []
    closed = sf.choose_aliases("build-01", user_tokens=set(), known=lambda n: True)
    assert closed == ["rcm-build-01"], "an unreadable known_hosts only closes the plain name"
    both = sf.choose_aliases("build-01", user_tokens={"rcm-build-01", "build-01"}, known=absent)
    assert both == [], "both blocked is alias_taken"


def test_lv48_user_hosts_follow_includes_with_globs_and_a_relative_base(tmp_path):
    ssh = tmp_path / ".ssh"
    (ssh / "conf.d").mkdir(parents=True)
    (ssh / "config").write_text("Include conf.d/*.conf\nHost Alpha beta *.wild !neg\n  User x\n")
    (ssh / "conf.d" / "one.conf").write_text("Host gamma\n")
    (ssh / "conf.d" / "two.conf").write_text("host=delta\n")
    tokens, inputs = sf.user_host_tokens(ssh / "config", ssh)
    assert tokens == {"alpha", "beta", "gamma", "delta"}
    assert set(inputs) == {
        str(ssh / "config"),
        str(ssh / "conf.d/one.conf"),
        str(ssh / "conf.d/two.conf"),
    }
    assert all(isinstance(v, list) and len(v) == 2 for v in inputs.values())


def test_lv48_an_unreadable_include_or_a_loop_closes_the_world(tmp_path):
    ssh = tmp_path / ".ssh"
    ssh.mkdir()
    (ssh / "config").write_text("Include loop\n")
    (ssh / "loop").write_text("Include loop\n")
    tokens, _ = sf.user_host_tokens(ssh / "config", ssh)
    assert tokens is None
    (ssh / "config").write_text("Include missing-dir/*\nHost a\n")
    tokens, _ = sf.user_host_tokens(ssh / "config", ssh)
    assert tokens == {"a"}, "an include that matches nothing is no problem"
    (ssh / "config").write_text("Include secret\n")
    (ssh / "secret").write_text("Host z\n")
    (ssh / "secret").chmod(0)
    tokens, _ = sf.user_host_tokens(ssh / "config", ssh)
    (ssh / "secret").chmod(0o600)
    assert tokens is None or os.geteuid() == 0


def test_lv48_a_missing_user_config_is_an_empty_world_and_our_own_include_is_skipped(tmp_path):
    ssh = tmp_path / ".ssh"
    ssh.mkdir()
    assert sf.user_host_tokens(ssh / "config", ssh) == (set(), {})
    data = tmp_path / "data"
    managed = data / "ssh" / "config"
    managed.parent.mkdir(parents=True)
    managed.write_text("Host rcm-build-01\n")
    (ssh / "config").write_text(sf.bundle_add("Host mine\n", data))
    tokens, inputs = sf.user_host_tokens(ssh / "config", ssh, skip=managed)
    assert tokens == {"mine"} and str(managed) not in inputs


def test_lv87_the_inputs_changed_tells_a_new_host_in_an_included_file(tmp_path):
    ssh = tmp_path / ".ssh"
    ssh.mkdir()
    (ssh / "config").write_text("Include more\n")
    (ssh / "more").write_text("Host a\n")
    _, before = sf.user_host_tokens(ssh / "config", ssh)
    assert not sf.inputs_changed(before)
    (ssh / "more").write_text("Host a\nHost build-01\n")
    assert sf.inputs_changed(before)
    (ssh / "more").unlink()
    assert sf.inputs_changed(before)


# ── 라운드 2 (review-1) ───────────────────────────────────────────────────────


def test_r2_low8_a_quoted_include_path_with_a_space_is_followed(tmp_path):
    ssh = tmp_path / ".ssh"
    (ssh / "my dir").mkdir(parents=True)
    (ssh / "config").write_text('Include "my dir/extra"\n')
    (ssh / "my dir" / "extra").write_text("Host spaced\n")
    tokens, inputs = sf.user_host_tokens(ssh / "config", ssh)
    assert tokens == {"spaced"} and str(ssh / "my dir" / "extra") in inputs


def test_r2_low8_an_unparseable_include_or_host_line_counts_as_a_collision(tmp_path):
    ssh = tmp_path / ".ssh"
    ssh.mkdir()
    (ssh / "config").write_text('Include "unterminated\n')
    assert sf.user_host_tokens(ssh / "config", ssh)[0] is None
    (ssh / "config").write_text('Host "unterminated\n')
    assert sf.user_host_tokens(ssh / "config", ssh)[0] is None


def test_r2_sug_a_wildcard_host_that_matches_the_bare_name_blocks_only_that_alias(tmp_path):
    ssh = tmp_path / ".ssh"
    ssh.mkdir()
    (ssh / "config").write_text("Host build* *.lan !skip\nHost *\n")
    tokens, _ = sf.user_host_tokens(ssh / "config", ssh)
    assert tokens == set(), "wildcards are not plain tokens"
    absent = lambda n: False  # noqa: E731
    assert sf.choose_aliases("build1", user_tokens=tokens, known=absent) == ["rcm-build1"]
    assert sf.choose_aliases("other", user_tokens=tokens, known=absent) == ["rcm-other", "other"]
    assert sf.choose_aliases("a", user_tokens=tokens, known=absent) == ["rcm-a", "a"]
    (ssh / "config").write_text("Host rcm-b*\n")
    tokens, _ = sf.user_host_tokens(ssh / "config", ssh)
    assert sf.choose_aliases("bx", user_tokens=tokens, known=absent) == ["rcm-bx", "bx"]


def test_r2_sug_a_symlink_whose_target_is_missing_is_refused_and_makes_no_folders(tmp_path):
    link = tmp_path / "ssh" / "authorized_keys"
    link.parent.mkdir()
    link.symlink_to(tmp_path / "gone" / "deep" / "ak")
    with pytest.raises(OSError):
        sf.atomic_write(link, b"x\n")
    assert not (tmp_path / "gone").exists() and link.is_symlink()


# ── 경로 규칙 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("bad", ['/a/"b', "/a/b\nc", "/a/b\x07", "/a/b\x00"])
def test_lv47_a_path_with_a_quote_a_newline_or_a_control_char_is_unsafe(bad):
    assert not sf.path_safe(bad)
    assert sf.path_safe("/home/me/.ssh/authorized_keys")
