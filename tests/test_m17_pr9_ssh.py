"""M17 PR9 — Windows 워커의 sshd 설치와 관리자 키 파일(`docs/m17-workplan.md` §4.4, RD10 · RH6 ·
RF1).

가짜 세계 위에서 어느 OS 에서나 돈다. 진짜 sshd · 서비스 · `%ProgramData%` 는 건드리지 않는다.
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from m17_pr9_support import KEY, PAIR, KeyWorld, SshdWorld
from remote_ci_monitor import admin_key, doctor, win_sshd
from remote_ci_monitor.core import sshfiles as sf

USER = "fm_"


class Rec:
    def __init__(self, doc=None):
        self.doc = doc
        self.puts = []

    def handle(self) -> win_sshd.Record:
        return win_sshd.Record(get=lambda: self.doc, put=self._put)

    def _put(self, doc):
        self.puts.append(dict(doc))
        self.doc = dict(doc)


# ── sshd(WM115 · WM155 · WM156 · WM164 · WM166 · WM179 · WM104) ──────────────


def test_wm115_a_fresh_install_writes_a_key_only_conf_and_an_include_before_the_first_match():
    world, rec = SshdWorld(), Rec()
    out = win_sshd.run(world, rec.handle(), USER)
    assert out.ok, out.lines
    conf = world.files["rcm.conf"].decode()
    assert "PasswordAuthentication no" in conf and "KbdInteractiveAuthentication no" in conf
    assert "Match" not in conf  # 블록이 포함 파일 밖으로 이어지는지 모른다
    config = world.files["sshd_config"].decode().splitlines()
    assert config.count("Include rcm.conf") == 1
    assert config.index("Include rcm.conf") < config.index("Match Group x")
    assert "Include C:/" not in "\n".join(config) and "__PROGRAMDATA__" not in "\n".join(config)
    calls = world.calls
    assert calls.index("install_feature") < calls.index("write:rcm.conf")
    # 키 전용이라고 확인한 **뒤에** 다시 띄우고 자동 시작으로 한다(P2-2 D1: 확인 전에는 안 뜬다)
    assert calls.index("write:rcm.conf") < calls.index("effective") < calls.index("service_restart")
    assert "service_auto" in calls
    assert rec.puts == [
        {"state": "installing", "before": "absent"},
        {"state": "installed", "before": "absent"},
    ]
    assert calls.index("install_feature") > 0 and rec.puts[0]["state"] == "installing"


def test_wm115_the_installing_record_is_written_before_the_feature_is_installed():
    seen = []
    world, rec = SshdWorld(), Rec()
    original = world.install_feature
    world.install_feature = lambda: (seen.append(list(rec.puts)), original())[1]
    win_sshd.run(world, rec.handle(), USER)
    assert seen == [[{"state": "installing", "before": "absent"}]]


@pytest.mark.parametrize("have", [None, b"Port 22\r\nMatch User x\r\n  X11Forwarding no\r\n"])
def test_wm155_a_missing_sshd_config_is_made_and_a_second_run_keeps_one_include(have):
    world = SshdWorld(config=have)
    world.start_makes_config = False
    rec = Rec()
    assert win_sshd.run(world, rec.handle(), USER).ok
    again = SshdWorld(feature="present", config=world.files["sshd_config"])
    again.files["rcm.conf"] = world.files["rcm.conf"]
    assert win_sshd.run(again, Rec({"state": "installed", "before": "absent"}).handle(), USER).ok
    text = again.files["sshd_config"].decode()
    assert text.count("Include rcm.conf") == 1
    if have:
        assert text.startswith("Include rcm.conf\r\n")  # 파일의 줄바꿈을 따른다
    else:
        assert "service_start" not in world.calls and "write:sshd_config" in world.calls


def test_wm155_an_include_that_is_already_there_is_not_added_again():
    world = SshdWorld(feature="absent", config=b"Include rcm.conf\nPort 22\n")
    rec = Rec()
    assert win_sshd.run(world, rec.handle(), USER).ok
    assert world.files["sshd_config"] == b"Include rcm.conf\nPort 22\n"


def test_wm156_an_sshd_that_rcm_did_not_install_gets_no_conf_and_no_include():
    config = b"Port 2222\nPasswordAuthentication yes\n"
    world, rec = SshdWorld(feature="present", config=config), Rec()
    out = win_sshd.run(world, rec.handle(), USER)
    assert out.ok and out.foreign and not out.wrote
    assert world.files == {"sshd_config": config}
    assert not any(c.startswith(("write:", "delete:", "service_")) for c in world.calls)
    assert rec.puts == []


def test_wm164_a_wrong_effective_setting_puts_both_files_back_byte_for_byte():
    config = b"Port 22\nMatch User x\n  X11Forwarding no\n"
    world = SshdWorld(feature="present", config=config)
    world.effective_map["passwordauthentication"] = "yes"
    rec = Rec({"state": "installing", "before": "absent"})
    out = win_sshd.run(world, rec.handle(), USER)
    assert not out.ok and any("passwordauthentication yes" in line for line in out.lines)
    assert world.files["sshd_config"] == config and "rcm.conf" not in world.files
    assert world.calls.count("service_restart") == 0 and world.calls[-1] == "service_stop"
    assert rec.doc == {"state": "installing", "before": "absent"}


def test_wm164_an_earlier_rcm_conf_comes_back_too():
    world = SshdWorld(feature="present", config=b"Port 22\n")
    world.files["rcm.conf"] = b"# old\n"
    world.effective_map["kbdinteractiveauthentication"] = "yes"
    out = win_sshd.run(world, Rec({"state": "installing", "before": "absent"}).handle(), USER)
    assert not out.ok and world.files["rcm.conf"] == b"# old\n"


def test_wm166_a_run_that_died_after_the_feature_install_goes_on_with_the_conf():
    world = SshdWorld(feature="present", config=b"Port 22\n")  # 기능은 깔렸고 conf 는 없다
    rec = Rec({"state": "installing", "before": "absent"})
    out = win_sshd.run(world, rec.handle(), USER)
    assert out.ok and "write:rcm.conf" in world.calls and "install_feature" not in world.calls
    assert rec.doc == {"state": "installed", "before": "absent"}


def test_wm179_a_hand_installed_sshd_after_a_dead_run_is_taken_when_the_record_says_absent():
    world = SshdWorld(feature="present", config=b"Port 22\n")
    out = win_sshd.run(world, Rec({"state": "installing", "before": "absent"}).handle(), USER)
    assert out.ok and out.wrote and b"Include rcm.conf" in world.files["sshd_config"]


def test_wm179_a_record_that_says_present_means_the_humans_sshd():
    config = b"Port 22\n"
    world = SshdWorld(feature="present", config=config)
    out = win_sshd.run(world, Rec({"state": "installing", "before": "present"}).handle(), USER)
    assert out.ok and out.foreign and world.files == {"sshd_config": config}


def test_wm104_the_rule_the_feature_makes_is_narrowed_to_private_and_domain():
    world = SshdWorld()
    assert win_sshd.run(world, Rec().handle(), USER).ok and "narrow_firewall" in world.calls
    missing = SshdWorld()
    missing.rule = False
    out = win_sshd.run(missing, Rec().handle(), USER)
    assert not out.ok and any("OpenSSH-Server-In-TCP" in line for line in out.lines)  # R6


def test_an_sshd_that_cannot_be_read_stops_before_anything_is_written():
    world = SshdWorld(feature=None)
    rec = Rec()
    out = win_sshd.run(world, rec.handle(), USER)
    assert not out.ok and rec.puts == [] and not any(c.startswith("write") for c in world.calls)


def test_wm100_only_a_finished_install_by_rcm_asks_about_removing_the_server():
    assert win_sshd.rcm_installed({"state": "installed", "before": "absent"})
    assert not win_sshd.rcm_installed({"state": "installing", "before": "absent"})
    assert not win_sshd.rcm_installed({"state": "installed", "before": "present"})
    assert not win_sshd.rcm_installed(None)


# ── 관리자 키 줄(WM160 · WM167 · WM176 · WM157) ─────────────────────────────


def key(**kw) -> admin_key.Key:
    args = {
        "public_key": KEY,
        "fingerprint": sf.key_fingerprint(KEY),
        "server": "http://main:8787",
        "user": USER,
        "pair_id": PAIR,
    }
    args.update(kw)
    return admin_key.Key(**args)


@pytest.mark.parametrize(
    "bad",
    [
        KEY + "\n" + KEY.replace("AAAAIO", "AAAAIP"),
        'command="id" ' + KEY,
        "restrict " + KEY,
        KEY + " extra",
        KEY[:-3],
        KEY.replace("ssh-ed25519", "ssh-rsa"),
        "",
    ],
)
def test_wm160_a_key_that_is_not_one_plain_ed25519_line_is_never_written(bad):
    world = KeyWorld("other\n")
    out = admin_key.apply(world, key(public_key=bad, fingerprint="SHA256:x"))
    assert not out.ok and "write" not in world.calls and world.text == "other\n"
    assert any("not written" in line for line in out.lines)


def test_wm160_a_fingerprint_that_is_not_the_keys_is_refused():
    world = KeyWorld()
    out = admin_key.apply(world, key(fingerprint="SHA256:AAAA"))
    assert not out.ok and "write" not in world.calls


def test_wm167_only_the_rcm_line_changes_the_other_lines_stay_byte_for_byte():
    other = "ssh-rsa AAAAB3Nza admin@box\r\n# a comment\n"
    first = KeyWorld(other)
    assert admin_key.apply(first, key()).ok
    new_key = KEY.replace("AAAAIO", "AAAAIP")
    second = KeyWorld(first.text)
    out = admin_key.apply(second, key(public_key=new_key, fingerprint=sf.key_fingerprint(new_key)))
    assert out.ok
    assert second.text.startswith(other)
    assert (
        second.text.count("rcm-managed") == 1 and new_key in second.text and KEY not in second.text
    )
    assert out.record["fingerprint"] == sf.key_fingerprint(new_key)


def test_wm167_the_confirm_screen_shows_the_fingerprint_the_main_computer_and_the_account():
    world = KeyWorld()
    assert admin_key.apply(world, key()).ok
    shown = world.shown[0]
    assert sf.key_fingerprint(KEY) in shown and "http://main:8787" in shown and USER in shown


def test_wm167_a_no_at_the_confirm_screen_writes_nothing():
    world = KeyWorld("x\n")
    world.answer = False
    out = admin_key.apply(world, key())
    assert not out.ok and out.declined and "write" not in world.calls


def test_the_line_is_restricted_and_expires_in_thirty_days_and_the_record_matches_13_9():
    world = KeyWorld()
    out = admin_key.apply(world, key())
    line = world.text.strip()
    parsed = sf.parse_line(line)
    assert parsed and parsed.expires == world.when + timedelta(days=30)
    assert line.startswith('restrict,pty,expiry-time="')
    rec = out.record
    assert set(rec) == {"fingerprint", "pair_id", "inserted_at", "expires_at"}
    assert rec["expires_at"].endswith("Z") and rec["inserted_at"].endswith("Z")
    doc = {"v": 1, "ssh": {"admin_key": rec}}
    until = doctor._admin_key_expiry(doc)
    assert until == world.when + timedelta(days=30)
    assert doctor._admin_key_fingerprint(doc) == sf.key_fingerprint(KEY)
    json.dumps(doc)


def test_wm176_the_acl_is_given_again_after_the_write_and_read_back():
    world = KeyWorld()
    assert admin_key.apply(world, key()).ok
    assert world.calls == ["write", "protect"]


@pytest.mark.parametrize("guarded", [False, None])
def test_wm176_an_acl_that_reads_back_wrong_or_not_at_all_is_a_failure(guarded):
    world = KeyWorld()
    world.guarded = guarded
    out = admin_key.apply(world, key())
    assert not out.ok and out.record is None


def test_wm176_a_line_that_is_not_there_when_read_back_is_a_failure():
    world = KeyWorld()
    original = world.write
    world.write = lambda text: (original(text), setattr(world, "text", "gone\n"))[0]
    out = admin_key.apply(world, key())
    assert not out.ok and any("not in the administrators" in line for line in out.lines)


def test_wm157_removing_takes_only_the_rcm_line():
    other = "ssh-rsa AAAAB3Nza admin@box\n"
    world = KeyWorld(other)
    admin_key.apply(world, key())
    out = admin_key.remove(world)
    assert out.ok and world.text == other


def test_wm157_removing_without_an_rcm_line_changes_nothing():
    world = KeyWorld("a\n")
    out = admin_key.remove(world)
    assert out.ok and "write" not in world.calls


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "yes",
        {"state": "done", "before": "absent"},
        {"state": "installed"},
        {"before": "absent"},
    ],
)
def test_wm166_the_sshd_section_of_the_record_is_checked_like_the_others(bad):
    from remote_ci_monitor import installed

    assert installed.shape_problem({"ssh": {"sshd": bad}}) is not None
    assert (
        installed.shape_problem({"ssh": {"sshd": {"state": "installing", "before": "absent"}}})
        is None
    )


# ── ssh/state.json 의 잠금(13.9) ─────────────────────────────────────────────


def test_wm34_the_state_file_is_read_and_written_while_the_state_lock_is_held(
    tmp_path, monkeypatch
):
    import contextlib

    from remote_ci_monitor import ssh_offer

    seen = []

    @contextlib.contextmanager
    def lock(data_path):
        seen.append("take")
        yield
        seen.append("release")

    real_write = ssh_offer.write_state
    monkeypatch.setattr(ssh_offer, "state_lock", lock)
    monkeypatch.setattr(
        ssh_offer, "write_state", lambda d, doc: (seen.append("write"), real_write(d, doc))
    )
    offer = ssh_offer.SshOffer(
        data_path=tmp_path, name="w", pair_secret="", ssh_port=22, ssh_authorized_keys="",
        post=lambda body: None, contact=lambda: None, heartbeat_seconds=30.0,
        log=lambda line: None,
    )  # fmt: skip
    offer._record("not_prepared", "why")
    assert seen == ["take", "write", "release"]


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="real file lock")
def test_wm34_a_second_holder_of_the_state_lock_waits_and_then_gives_up(tmp_path):
    from remote_ci_monitor import ssh_offer

    now = [0.0]
    with ssh_offer.state_lock(tmp_path):
        with pytest.raises(TimeoutError):
            with ssh_offer.state_lock(
                tmp_path,
                clock=lambda: now[0],
                sleep=lambda s: now.__setitem__(0, now[0] + s + 5),
            ):
                raise AssertionError("the lock was taken twice")
    with ssh_offer.state_lock(tmp_path):  # 놓은 뒤에는 쥘 수 있다
        pass


# ── 지우기(WM100) ────────────────────────────────────────────────────────────


def test_wm100_the_uninstall_takes_the_include_and_the_conf_out_and_removes_the_feature():
    world, rec = SshdWorld(), Rec()
    win_sshd.run(world, rec.handle(), USER)
    world.files["sshd_config"] += b"Match User x\n  X11Forwarding no\n"
    out = win_sshd.remove(world, rec.handle())
    assert out.ok and out.removed, out.lines
    assert b"Include rcm.conf" not in world.files["sshd_config"]
    assert b"Match User x\n  X11Forwarding no\n" in world.files["sshd_config"]
    assert "rcm.conf" not in world.files and world.state == "absent"
    calls = world.calls
    # 정책을 치우기 **전에** 서비스를 멈춘다(P2-2 D2 — 풀린 설정으로 도는 때가 없다)
    assert calls.index("service_stop") < calls.index("delete:rcm.conf")


def test_wm100_an_sshd_that_rcm_did_not_install_is_not_removed():
    world = SshdWorld(feature="present", config=b"Port 22\n")
    out = win_sshd.remove(world, Rec().handle())
    assert out.ok and not out.removed
    assert world.state == "present" and "remove_feature" not in world.calls
    assert world.files["sshd_config"] == b"Port 22\n"
    before = Rec({"state": "installed", "before": "present"})
    assert not win_sshd.remove(world, before.handle()).removed


def test_wm100_an_installing_record_is_not_taken_for_an_installed_one():
    world = SshdWorld(feature="present", config=b"Port 22\n")
    rec = Rec({"state": "installing", "before": "absent"})
    assert not win_sshd.remove(world, rec.handle()).removed
