"""M10 PR2 — 설치가 켜는 sshd 의 순수 계획 `sshd_setup.py`(§4.11 · LV112 · LV113 · LV138).

계획은 사실을 받아 `AdminStep` 을 낸다. 사실은 주입한 실행기 · 파일 대역으로 읽고 시험은 아무것도
실행하지 않는다(가드 `refuse_real_system` 이 진짜 `launchctl` · `systemctl` · `sshd` 를 막는다).
"""

from __future__ import annotations

import re

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import sshd_setup as ss
from remote_ci_monitor.core import install as ci

CONF = "/etc/ssh/sshd_config.d/050-rcm.conf"
PLIST = "/System/Library/LaunchDaemons/ssh.plist"
LIST_UNITS = "systemctl list-unit-files ssh.service ssh.socket sshd.service sshd.socket --no-legend"
MAC_ARGS = {
    "platform": "darwin",
    "user": "builder",
    "main_name": "main.lan",
    "main_addr": "192.0.2.1",
}
LIN_ARGS = {**MAC_ARGS, "platform": "linux"}


class World:
    """파일 · 명령 대역. `cmds` 의 키는 `" ".join(argv)` 이고 값은 (종료 코드, 출력)이다."""

    def __init__(self, files=(), cmds=None, texts=None, tools=(), listing=None):
        self.files = set(files)
        self.cmds = dict(cmds or {})
        self.texts = dict(texts or {})
        self.tools = set(tools)
        self.listing = dict(listing or {})
        self.ran: list[str] = []

    def run(self, argv):
        key = " ".join(argv)
        self.ran.append(key)
        return self.cmds.get(key, (127, ""))

    def exists(self, path):
        return path in self.files

    def read_text(self, path):
        if path not in self.texts:
            raise OSError(path)
        return self.texts[path]

    def listdir(self, path):
        return self.listing.get(path, [])

    def which(self, name):
        return f"/usr/bin/{name}" if name in self.tools else None

    def facts(self, args):
        return ss.read_facts(
            **args,
            run=self.run,
            exists=self.exists,
            read_text=self.read_text,
            listdir=self.listdir,
            which=self.which,
        )


def mac_world(**kw):
    cmds = {
        "launchctl print-disabled system": (0, '\t"com.openssh.sshd" => disabled\n'),
        "launchctl print system/com.openssh.sshd": (113, ""),
        "dscl . -read /Groups/com.apple.access_ssh GroupMembership": (0, "GroupMembership: root\n"),
        "sshd -G": (0, "port 22\n"),
    }
    cmds.update(kw.pop("cmds", {}))
    texts = {"/etc/ssh/sshd_config": "Include /etc/ssh/sshd_config.d/*\n"}
    texts.update(kw.pop("texts", {}))
    files = {"/etc/ssh/ssh_host_ed25519_key", "/etc/ssh/ssh_host_ecdsa_key"}
    files |= kw.pop("files", set())
    return World(files=files, cmds=cmds, texts=texts, **kw)


def names(step):
    return [
        type(a).__name__ + ":" + (" ".join(a.argv) if hasattr(a, "argv") else a.path)
        for a in step.actions
    ]


def actions_of(steps):
    assert [s.name for s in steps][:1] == ["sshd"]
    return steps[0].actions


def undos(step):
    out = []
    for a in step.actions:
        if isinstance(a, ci.AdminWrite):
            out.append(("write", a.undo, a.undo_guard))
        elif isinstance(a, ci.AdminRun):
            out.append(("run", a.undo, a.fallback))
    return out


# ── LV112 macOS ──────────────────────────────────────────────────────────────


def test_lv112_a_the_macos_step_is_one_step_in_the_specified_order():
    world = mac_world()
    facts = world.facts(MAC_ARGS)
    steps = ss.plan(facts)
    assert [s.name for s in steps] == ["sshd"]
    acts = steps[0].actions
    kinds = [type(a).__name__ for a in acts]
    assert kinds == [
        "AdminWrite",  # a1
        "AdminRun",  # a2 ssh-keygen -A (호스트 키 하나가 없다)
        "AdminCheck",  # a3
        "AdminCheck",  # a4
        "AdminRun",  # a5
        "AdminRun",  # a6
        "AdminRun",  # a7 되돌림 자리
        "AdminRun",  # a8
        "AdminCheck",  # a9
    ]
    a1, a2, a3, a4, a5, a6, a7, a8, a9 = acts
    assert a1.path == CONF and a1.mode == 0o644 and a1.undo == "remove"
    assert a1.content == (
        b"# rcm: written because rcm turned sshd on\n"
        b"PasswordAuthentication no\nKbdInteractiveAuthentication no\n"
    )
    assert a2.argv == ("ssh-keygen", "-A") and a2.undo is None
    assert (
        a3.argv[:3] == ("sshd", "-T", "-C")
        and "user=builder,host=main.lan,addr=192.0.2.1" in a3.argv
    )
    assert a4.argv[:4] == ("grep", "-R", "-H", "-c") and "/etc/ssh/sshd_config.d" in a4.argv
    assert a4.ok_codes == (0, 1)
    assert a5.argv[:4] == ("dseditgroup", "-o", "edit", "-a")
    assert a5.undo == (
        "dseditgroup",
        "-o",
        "edit",
        "-d",
        "builder",
        "-t",
        "user",
        "com.apple.access_ssh",
    )
    assert a6.argv == ("launchctl", "enable", "system/com.openssh.sshd")
    assert a6.undo == ("launchctl", "disable", "system/com.openssh.sshd")
    assert a7.argv == ("true",) and a7.undo == ("launchctl", "bootout", "system/com.openssh.sshd")
    assert a8.argv == ("systemsetup", "-f", "-setremotelogin", "on") and a8.undo is None
    assert a8.fallback == ("launchctl", "bootstrap", "system", PLIST)
    assert a9.ok_codes == (0, 1) and a9.argv[:3] == ("ssh-keyscan", "-T", "5")


def test_lv112_a_the_conf_comes_before_every_turn_on_argv_and_only_it_has_a_guard():
    steps = ss.plan(mac_world().facts(MAC_ARGS))
    acts = actions_of(steps)
    turn_on = [
        i
        for i, a in enumerate(acts)
        if isinstance(a, ci.AdminRun)
        and a.argv[1:2] in (("enable",),)
        or (isinstance(a, ci.AdminRun) and a.argv[0] == "systemsetup")
    ]
    assert acts[0].path == CONF and turn_on and min(turn_on) > 0
    guards = [a for a in acts if getattr(a, "undo_guard", None) is not None]
    assert guards == [acts[0]]
    g = acts[0].undo_guard
    assert g.argv == ("launchctl", "print-disabled", "system")
    assert re.search(g.expect, '"com.apple.foo" => enabled\n')
    assert not re.search(g.expect, '\t"com.openssh.sshd" => enabled\n')
    assert not re.search(g.expect, '\t"com.openssh.sshd" => false\n')
    assert re.search(g.expect, '\t"com.openssh.sshd" => disabled\n')


def test_lv112_a_the_checks_demand_key_only_and_no_match():
    acts = actions_of(ss.plan(mac_world().facts(MAC_ARGS)))
    a3, a4 = acts[2], acts[3]
    assert re.search(a3.expect, "passwordauthentication no\nkbdinteractiveauthentication no\n")
    assert not re.search(a3.expect, "passwordauthentication yes\nkbdinteractiveauthentication no\n")
    assert re.fullmatch(a4.expect, "/etc/ssh/sshd_config:0\n/etc/ssh/sshd_config.d/a.conf:0\n")
    assert not re.fullmatch(a4.expect, "/etc/ssh/sshd_config:0\n/etc/ssh/sshd_config.d/a.conf:1\n")
    assert not re.fullmatch(a4.expect, ""), "an empty output is not a pass"
    # 무엇을 grep 하는지 — 패턴이 빠지면 `Match` 가 있는 설정도 지난다(LV113)
    assert a4.argv[0] == "grep" and "^[[:space:]]*match[[:space:]]" in a4.argv
    assert a4.argv[-2:] == ("/etc/ssh/sshd_config", "/etc/ssh/sshd_config.d")
    assert a3.argv[:3] == ("sshd", "-T", "-C") and a3.argv[3].startswith("user=")


def test_lv112_b_an_enabled_service_is_left_alone_even_with_nothing_on_port_22():
    world = mac_world(
        cmds={"launchctl print-disabled system": (0, '\t"com.openssh.sshd" => enabled\n')}
    )
    assert ss.plan(world.facts(MAC_ARGS)) == []


def test_lv112_b_a_service_that_is_loaded_but_not_listed_is_on():
    world = mac_world(
        cmds={"launchctl print system/com.openssh.sshd": (0, "state = not running\n")}
    )
    assert ss.plan(world.facts(MAC_ARGS)) == []


def test_lv112_c_an_unreadable_state_counts_as_on():
    world = mac_world(cmds={"launchctl print-disabled system": (1, "")})
    assert ss.plan(world.facts(MAC_ARGS)) == []


def test_lv112_d_a_match_line_in_a_readable_config_means_no_admin_step():
    world = mac_world(
        texts={"/etc/ssh/sshd_config": "Include x\nMatch User bob\n  X11Forwarding no\n"}
    )
    facts = world.facts(MAC_ARGS)
    assert facts.match_found
    assert ss.plan(facts) == []
    assert ss.reason(facts) == "sshd_off"
    quiet = mac_world(texts={"/etc/ssh/sshd_config": "# Match nothing\n  # match here\nPort 22\n"})
    assert not quiet.facts(MAC_ARGS).match_found
    in_dir = mac_world(
        texts={"/etc/ssh/sshd_config.d/x.conf": "match all\n"},
        listing={"/etc/ssh/sshd_config.d": ["x.conf"]},
    )
    assert in_dir.facts(MAC_ARGS).match_found


def test_lv112_the_sshd_state_is_read_from_the_service_never_from_a_banner(monkeypatch):
    import socket

    def banner(*a, **k):
        raise AssertionError("the plan looked at a port instead of the service")

    monkeypatch.setattr(socket, "create_connection", banner)
    monkeypatch.setattr(socket.socket, "connect", banner)
    assert ss.plan(mac_world().facts(MAC_ARGS))


# ── LV138 원래 있던 것 ───────────────────────────────────────────────────────


def test_lv138_a_a_member_of_the_access_group_is_not_added_and_not_removed():
    world = mac_world(
        cmds={
            "dscl . -read /Groups/com.apple.access_ssh GroupMembership": (
                0,
                "GroupMembership: root builder\n",
            )
        }
    )
    acts = actions_of(ss.plan(world.facts(MAC_ARGS)))
    assert not any(isinstance(a, ci.AdminRun) and a.argv[0] == "dseditgroup" for a in acts)
    assert not any(
        isinstance(a, ci.AdminRun) and a.undo and a.undo[0] == "dseditgroup" for a in acts
    )


def test_lv112_a_no_access_group_means_no_dseditgroup_either():
    world = mac_world(cmds={"dscl . -read /Groups/com.apple.access_ssh GroupMembership": (56, "")})
    acts = actions_of(ss.plan(world.facts(MAC_ARGS)))
    assert not any(isinstance(a, ci.AdminRun) and a.argv[0] == "dseditgroup" for a in acts)


def test_lv138_b_an_existing_conf_is_restored_not_removed_and_the_guard_stays():
    world = mac_world(files={CONF})
    a1 = actions_of(ss.plan(world.facts(MAC_ARGS)))[0]
    assert a1.undo == "restore" and a1.undo_guard is not None


def test_lv138_c_all_host_keys_present_means_no_ssh_keygen():
    world = mac_world(files={"/etc/ssh/ssh_host_rsa_key"})
    acts = actions_of(ss.plan(world.facts(MAC_ARGS)))
    assert not any(isinstance(a, ci.AdminRun) and a.argv[:1] == ("ssh-keygen",) for a in acts)


# ── LV113 Linux ──────────────────────────────────────────────────────────────


def apt_world(**kw):
    files = {"/run/systemd/system", "/etc/ssh/sshd_config.d"}
    files |= kw.pop("files", set())
    cmds = kw.pop("cmds", {})
    cmds.setdefault("sshd -G", (127, ""))
    texts = kw.pop("texts", {})
    tools = {"apt-get", "ufw"} | kw.pop("tools", set())
    return World(files=files, cmds=cmds, texts=texts, tools=tools, **kw)


def test_lv113_a_debian_without_sshd_installs_with_policy_rc_and_opens_ufw():
    steps = ss.plan(apt_world().facts(LIN_ARGS))
    assert [s.name for s in steps] == ["sshd", "sshd-firewall"]
    sshd, fw = steps
    acts = sshd.actions
    argvs = [tuple(a.argv) if hasattr(a, "argv") else ("write", a.path) for a in acts]
    # d1 이 없다: sshd_config.d 가 이미 있다
    assert argvs[0] == ("write", CONF)
    order = [
        ("write", CONF),
        ("write", "/usr/sbin/policy-rc.d"),
        ("true",),
        ("apt-get", "install", "-y", "openssh-server"),
        ("rm", "-f", "/usr/sbin/policy-rc.d"),
        ("ssh-keygen", "-A"),
    ]
    got = [x for x in argvs if x in order]
    assert got == order
    idx = {x: argvs.index(x) for x in order}
    assert (
        idx[("write", CONF)]
        < idx[("write", "/usr/sbin/policy-rc.d")]
        < idx[("apt-get", "install", "-y", "openssh-server")]
    )
    tail = argvs[idx[("ssh-keygen", "-A")] + 1 :]
    assert tail[0][:3] == ("sshd", "-T", "-C") and tail[1][:4] == ("grep", "-R", "-H", "-c")
    assert tail[2] == ("systemctl", "enable", "--now", "ssh.service")
    assert tail[3][0] == "ssh-keyscan"
    d2, d3 = acts[0], acts[1]
    assert d3.undo == "remove" and d3.content == b"#!/bin/sh\nexit 101\n" and d3.mode == 0o755
    anchor = acts[argvs.index(("true",))]
    assert anchor.undo == ("systemctl", "disable", "--now", "ssh.service", "ssh.socket")
    g = d2.undo_guard
    assert g.argv == (
        "systemctl",
        "show",
        "-p",
        "ActiveState",
        "-p",
        "UnitFileState",
        "ssh.service",
        "ssh.socket",
    )
    assert [a for a in acts if getattr(a, "undo_guard", None) is not None] == [d2]
    install = acts[argvs.index(("apt-get", "install", "-y", "openssh-server"))]
    assert install.undo is None
    for a in acts:
        if hasattr(a, "argv"):
            assert a.argv[0] != "env" and "=" not in a.argv[0]
    f = fw.actions
    assert f[0].argv == ("systemctl", "is-active", "ssh.service", "ssh.socket")
    assert f[1].argv == ("ufw", "status")
    assert f[2].argv == ("ufw", "allow", "22/tcp") and f[2].undo is None
    assert not [a for a in f if isinstance(a, ci.AdminRun) and a.undo], "the firewall is not undone"


def test_lv113_the_linux_guard_wants_every_unit_off_and_counts_the_units():
    steps = ss.plan(apt_world().facts(LIN_ARGS))
    g = steps[0].actions[0].undo_guard
    off = "ActiveState=inactive\nUnitFileState=disabled\nActiveState=failed\nUnitFileState=\n"
    assert re.search(g.expect, off)
    assert not re.search(
        g.expect,
        "ActiveState=active\nUnitFileState=disabled\nActiveState=inactive\nUnitFileState=\n",
    )
    assert not re.search(
        g.expect,
        "ActiveState=inactive\nUnitFileState=enabled\nActiveState=inactive\nUnitFileState=\n",
    )
    assert not re.search(g.expect, ""), "an empty output is not a pass"
    assert not re.search(g.expect, "ActiveState=inactive\nUnitFileState=disabled\n"), (
        "one unit of two"
    )


def test_lv113_b_an_existing_policy_rc_is_left_and_has_no_write_or_remove():
    world = apt_world(files={"/usr/sbin/policy-rc.d"})
    acts = actions_of(ss.plan(world.facts(LIN_ARGS)))
    assert not any(isinstance(a, ci.AdminWrite) and a.path == "/usr/sbin/policy-rc.d" for a in acts)
    assert not any(isinstance(a, ci.AdminRun) and a.argv[:2] == ("rm", "-f") for a in acts)


def fedora_world(**kw):
    files = {"/run/systemd/system", "/etc/ssh/sshd_config.d"}
    cmds = {"firewall-cmd --state": (0, "running\n"), "sshd -G": (127, "")}
    cmds.update(kw.pop("cmds", {}))
    return World(
        files=files | kw.pop("files", set()), cmds=cmds, tools={"dnf", "firewall-cmd"}, **kw
    )


def test_lv113_c_fedora_installs_with_dnf_and_opens_firewalld_without_policy_rc():
    steps = ss.plan(fedora_world().facts(LIN_ARGS))
    assert [s.name for s in steps] == ["sshd", "sshd-firewall"]
    acts = steps[0].actions
    argvs = [tuple(a.argv) for a in acts if hasattr(a, "argv")]
    assert ("dnf", "install", "-y", "openssh-server") in argvs
    assert ("systemctl", "enable", "--now", "sshd.service") in argvs
    assert not any(isinstance(a, ci.AdminWrite) and a.path.endswith("policy-rc.d") for a in acts)
    anchor = next(a for a in acts if isinstance(a, ci.AdminRun) and a.argv == ("true",))
    assert anchor.undo == ("systemctl", "disable", "--now", "sshd.service", "sshd.socket")
    f = steps[1].actions
    assert f[0].argv == ("systemctl", "is-active", "sshd.service", "sshd.socket")
    assert f[1].argv == ("firewall-cmd", "--permanent", "--add-port=22/tcp")
    assert f[2].argv == ("firewall-cmd", "--reload")


def test_lv113_the_other_package_managers_have_their_own_install_argv():
    for tool, want in (
        ("zypper", ("zypper", "--non-interactive", "install", "openssh-server")),
        ("pacman", ("pacman", "-S", "--needed", "--noconfirm", "openssh")),
    ):
        world = World(files={"/run/systemd/system"}, cmds={"sshd -G": (127, "")}, tools={tool})
        acts = actions_of(ss.plan(world.facts(LIN_ARGS)))
        assert want in [tuple(a.argv) for a in acts if hasattr(a, "argv")]


def test_lv113_d_e_no_systemd_or_no_known_package_manager_means_no_steps():
    no_systemd = apt_world()
    no_systemd.files.discard("/run/systemd/system")
    assert ss.plan(no_systemd.facts(LIN_ARGS)) == []
    assert ss.reason(no_systemd.facts(LIN_ARGS)) == "sshd_off"
    none = World(files={"/run/systemd/system"}, cmds={"sshd -G": (127, "")}, tools=set())
    assert ss.plan(none.facts(LIN_ARGS)) == []


def test_lv113_f_a_socket_only_enabled_ubuntu_sshd_is_on_and_no_firewall_step_either():
    world = apt_world(
        files={"/usr/sbin/sshd"},
        cmds={
            LIST_UNITS: (
                0,
                "ssh.service enabled enabled\nssh.socket disabled enabled\n",
            ),
            "systemctl is-enabled ssh.service": (1, "disabled\n"),
            "systemctl is-active ssh.service": (3, "inactive\n"),
            "systemctl is-enabled ssh.socket": (0, "enabled\n"),
            "systemctl is-active ssh.socket": (0, "active\n"),
        },
    )
    assert ss.plan(world.facts(LIN_ARGS)) == []


def test_lv113_g_a_fedora_socket_only_enabled_sshd_is_on_and_opens_nothing():
    world = fedora_world(
        files={"/usr/sbin/sshd"},
        cmds={
            LIST_UNITS: (
                0,
                "sshd.service disabled enabled\nsshd.socket enabled enabled\n",
            ),
            "systemctl is-enabled sshd.service": (1, "disabled\n"),
            "systemctl is-active sshd.service": (3, "inactive\n"),
            "systemctl is-enabled sshd.socket": (0, "enabled\n"),
            "systemctl is-active sshd.socket": (3, "inactive\n"),
        },
    )
    assert ss.plan(world.facts(LIN_ARGS)) == []


def test_lv113_a_masked_or_unreadable_unit_is_left_alone():
    base = {
        LIST_UNITS: (
            0,
            "ssh.service masked enabled\n",
        ),
        "systemctl is-active ssh.service": (3, "inactive\n"),
    }
    masked = apt_world(
        files={"/usr/sbin/sshd"}, cmds={**base, "systemctl is-enabled ssh.service": (1, "masked\n")}
    )
    assert ss.plan(masked.facts(LIN_ARGS)) == []
    unknown = apt_world(
        files={"/usr/sbin/sshd"}, cmds={**base, "systemctl is-enabled ssh.service": (127, "")}
    )
    assert ss.plan(unknown.facts(LIN_ARGS)) == []


def test_lv138_d_e_an_installed_but_off_sshd_keeps_its_package_and_uses_the_listed_units():
    world = apt_world(
        files={"/usr/sbin/sshd"},
        cmds={
            LIST_UNITS: (
                0,
                "ssh.service disabled enabled\n",
            ),
            "systemctl is-enabled ssh.service": (1, "disabled\n"),
            "systemctl is-active ssh.service": (3, "inactive\n"),
            "sshd -G": (0, "port 2222\nauthorizedkeysfile .ssh/authorized_keys\n"),
        },
    )
    steps = ss.plan(world.facts(LIN_ARGS))
    acts = steps[0].actions
    argvs = [tuple(a.argv) for a in acts if hasattr(a, "argv")]
    assert ("apt-get", "install", "-y", "openssh-server") not in argvs
    assert not any(isinstance(a, ci.AdminWrite) and a.path.endswith("policy-rc.d") for a in acts)
    assert not any(a[:2] == ("rm", "-f") for a in argvs)
    anchor = next(a for a in acts if isinstance(a, ci.AdminRun) and a.argv == ("true",))
    assert anchor.undo == ("systemctl", "disable", "--now", "ssh.service")
    assert steps[1].actions[2].argv == ("ufw", "allow", "2222/tcp")
    assert any(a[0] == "ssh-keyscan" and "2222" in a for a in argvs)


def test_lv138_d_an_existing_conf_dir_has_no_mkdir_and_a_missing_one_has():
    world = apt_world()
    world.files.discard("/etc/ssh/sshd_config.d")
    acts = actions_of(ss.plan(world.facts(LIN_ARGS)))
    assert acts[0].argv == ("mkdir", "-p", "-m", "0755", "/etc/ssh/sshd_config.d")
    assert acts[1].path == CONF


def test_lv113_a_firewall_step_never_exists_without_the_sshd_step():
    world = apt_world(
        files={"/usr/sbin/sshd"},
        cmds={
            LIST_UNITS: (
                0,
                "ssh.service enabled enabled\n",
            ),
            "systemctl is-enabled ssh.service": (0, "enabled\n"),
            "systemctl is-active ssh.service": (0, "active\n"),
        },
    )
    assert ss.plan(world.facts(LIN_ARGS)) == []
    matched = apt_world(texts={"/etc/ssh/sshd_config": "Match all\n"})
    assert ss.plan(matched.facts(LIN_ARGS)) == []


def test_lv113_an_unknown_platform_has_no_steps():
    assert ss.plan(World().facts({**MAC_ARGS, "platform": "win32"})) == []
    assert ss.plan(World().facts({**MAC_ARGS, "platform": "freebsd"})) == []
