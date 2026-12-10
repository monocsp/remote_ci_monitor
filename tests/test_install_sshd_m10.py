"""M10 PR4 — 설치의 관리자 단계가 sshd 를 켠다(§4.11 · LV114 · LV133 · LV147).

M8 의 `AdminSession` 실행기(`install.run_admin`)에 PR2 의 계획(`sshd_setup.plan`)을 그대로 넣고
동작 n 마다 실패를 넣어 되돌림을 본다. 바깥 세계는 모두 `RootedHost` 하나다: 가짜 sudo 가 `/etc/…`
 · `/usr/sbin/policy-rc.d` 를 임시 폴더 아래로 옮겨 쓰고, 부른 argv 는 원래 경로로 기록한다.
진짜 sudo · sshd · `/etc/ssh` · 서비스 관리자에 닿지 않는다(가드 `refuse_real_system`).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import sshd_setup as ss
from remote_ci_monitor.core import install as ci
from test_install_admin_m8 import (  # noqa: F401
    FW,
    Host,
    _safe_signals,
    bare_env,
    plan_of,
    said,
)
from test_install_admin_m8 import run_steps as _run_steps  # noqa: F401

CONF = ss.CONF
POLICY = ss.POLICY_RC
PLIST = ss.MAC_PLIST
MAC = {"platform": "darwin", "user": "builder", "main_name": "main.lan", "main_addr": "192.0.2.1"}
LIN = {**MAC, "platform": "linux"}
FILE_PROGS = (
    ci.INSTALL_BIN,
    ci.CP_BIN,
    ci.MV_BIN,
    ci.RM_BIN,
    ci.LN_BIN,
    ci.TEE_BIN,
    ci.CMP_BIN,
    ci.MKTEMP_BIN,
)
UNITS = ("ssh.service", "ssh.socket")
BINS = (
    "/bin/launchctl /usr/sbin/systemsetup /usr/sbin/dseditgroup /usr/bin/ssh-keygen /usr/sbin/sshd "
    "/usr/bin/grep /usr/bin/ssh-keyscan /usr/bin/true /usr/bin/systemctl /usr/bin/ufw "
    "/bin/mkdir /usr/bin/apt-get"
).split()


class RootedHost(Host):
    """`/etc/…` 와 `policy-rc.d` 를 임시 폴더 아래로 옮겨 쓰는 가짜 sudo. 기록은 원래 경로다."""

    def __init__(self, tmp: Path) -> None:
        super().__init__(tmp)
        self.root = tmp / "root"
        self.bins.update(BINS)
        #: 규칙(실패 넣기)에 걸리지 않은 호출의 답 — (argv 앞부분, 종료 코드, 출력)
        self.answers: list[tuple[tuple[str, ...], int, str]] = []
        #: 한 번만 틀어지는 호출 — 같은 argv 의 되돌림은 돌아야 한다
        self.once: list[tuple[str, ...]] = []
        self.inputs: dict[tuple[str, ...], bytes] = {}

    def real(self, path: str) -> str:
        if path.startswith("/etc/") or path == POLICY:
            return str(self.root / path.lstrip("/"))
        return path

    def lexists(self, path: str) -> bool:
        if path in self.bins:
            return True
        return os.path.lexists(self.real(path))

    def put(self, path: str, data: bytes = b"original\n") -> None:
        target = Path(self.real(path))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read(self, path: str) -> bytes | None:
        target = Path(self.real(path))
        return target.read_bytes() if target.exists() else None

    def _perform(self, cmd: tuple[str, ...]) -> tuple[int, str]:
        self.cmds.append(cmd)
        self.events.append("cmd: " + " ".join(cmd))
        if self.on_cmd is not None:
            self.on_cmd(cmd)
        for prefix in self.once:
            if cmd[: len(prefix)] == prefix:
                self.once.remove(prefix)
                return 1, "failed"
        for prefix, code, out in self.rules:
            if cmd[: len(prefix)] == prefix:
                return code, out
        if cmd[0] == ci.TEE_BIN:
            self.inputs[cmd] = self._input
        if cmd[0] in FILE_PROGS:
            mapped = tuple(self.real(w) for w in cmd)
            n, e = len(self.cmds), len(self.events)
            result = super()._perform(mapped)
            del self.cmds[n:], self.events[e:]
            return result
        for prefix, code, out in self.answers:
            if cmd[: len(prefix)] == prefix:
                return code, out
        return 0, ""


def run_steps(host, steps, marker=None, **over):
    """M8 의 `run_steps` 와 같다. 다만 되읽는 수단(`read_bytes`)이 가짜 `/etc` 를 본다."""
    env = bare_env(host.tmp, host, **over)
    env.read_bytes = host.read  # type: ignore[attr-defined]
    marker = marker or ci.Marker(root=str(env.root))
    outcome = install.run_admin(env, plan_of(host, steps).steps, marker)
    return outcome, env, marker


@pytest.fixture
def host(tmp_path) -> RootedHost:
    return RootedHost(tmp_path)


def conf_calls(host: Host) -> list[tuple[str, ...]]:
    return [c for c in host.cmds if c[0] == ci.RM_BIN and CONF in c]


# ── 계획 만들기 ──────────────────────────────────────────────────────────────


def mac_facts(**kw: Any) -> ss.SshdFacts:
    base: dict[str, Any] = {
        **MAC,
        "access_group": True,
        "host_keys_missing": True,
    }
    return ss.SshdFacts(**{**base, **kw})


def lin_facts(**kw: Any) -> ss.SshdFacts:
    base: dict[str, Any] = {
        **LIN,
        "sshd_installed": False,
        "packager": "apt-get",
        "systemd": True,
        "units": UNITS,
        "host_keys_missing": True,
        "firewall": "ufw",
    }
    return ss.SshdFacts(**{**base, **kw})


def answer_checks(host: RootedHost, *, linux: bool, up: bool = True) -> None:
    """성공하는 길의 검사 답. 실패를 넣는 규칙은 `host.rules` 가 먼저 가져간다."""
    key_only = "passwordauthentication no\nkbdinteractiveauthentication no\n"
    grep_out = "/etc/ssh/sshd_config:0\n/etc/ssh/sshd_config.d/050-rcm.conf:0\n"
    scan = "127.0.0.1 ssh-ed25519 AAAA\n"
    host.answers += [
        (("/usr/sbin/sshd", "-T"), 0, key_only),
        (("/usr/bin/grep",), 0, grep_out),
        (("/usr/bin/ssh-keyscan",), 0, scan),
    ]
    if linux:
        off = "ActiveState=inactive\nUnitFileState=disabled\n" * len(UNITS)
        host.answers += [
            (("/usr/bin/systemctl", "show"), 0, off),
            (
                ("/usr/bin/systemctl", "is-active"),
                0 if up else 3,
                "active\nactive\n" if up else "inactive\ninactive\n",
            ),
            (("/usr/bin/ufw", "status"), 0, "Status: active\n"),
        ]


# 명세 §4.11.3 의 표를 손으로 옮긴 것 — (이름, 부르는 argv, 되돌림 argv 또는 None, 종류)
SCAN = ("/usr/bin/ssh-keyscan", "-T", "5", "-p", "22", "127.0.0.1")
MAC_TABLE: list[tuple[str, tuple[str, ...], tuple[str, ...] | None, str]] = [
    ("a1", (ci.INSTALL_BIN, "-m", "0644"), (ci.RM_BIN, "-f", CONF), "write"),
    ("a2", ("/usr/bin/ssh-keygen", "-A"), None, "run"),
    (
        "a3",
        ("/usr/sbin/sshd", "-T", "-C", "user=builder,host=main.lan,addr=192.0.2.1"),
        None,
        "check",
    ),
    ("a4", ("/usr/bin/grep", "-R", "-H", "-c", "-i", "-E"), None, "check"),
    (
        "a5",
        ("/usr/sbin/dseditgroup", "-o", "edit", "-a", "builder", "-t", "user", ss.ACCESS_GROUP),
        ("/usr/sbin/dseditgroup", "-o", "edit", "-d", "builder", "-t", "user", ss.ACCESS_GROUP),
        "run",
    ),
    (
        "a6",
        ("/bin/launchctl", "enable", ss.MAC_LABEL),
        ("/bin/launchctl", "disable", ss.MAC_LABEL),
        "run",
    ),
    ("a7", ("/usr/bin/true",), ("/bin/launchctl", "bootout", ss.MAC_LABEL), "run"),
    ("a8", ("/usr/sbin/systemsetup", "-f", "-setremotelogin", "on"), None, "run"),
    ("a9", SCAN, None, "check"),
]
MAC_GUARD = ("/bin/launchctl", "print-disabled", "system")
MAC_BOOTSTRAP = ("/bin/launchctl", "bootstrap", "system", PLIST)

LIN_TABLE: list[tuple[str, tuple[str, ...], tuple[str, ...] | None, str]] = [
    ("d2", (ci.INSTALL_BIN, "-m", "0644"), (ci.RM_BIN, "-f", CONF), "write"),
    ("d3", (ci.INSTALL_BIN, "-m", "0755"), (ci.RM_BIN, "-f", POLICY), "write"),
    (
        "d4",
        ("/usr/bin/true",),
        ("/usr/bin/systemctl", "disable", "--now", *UNITS),
        "run",
    ),
    ("d5", ("/usr/bin/apt-get", "install", "-y", "openssh-server"), None, "run"),
    ("d6", (ci.RM_BIN, "-f", POLICY), None, "run"),
    ("d7", ("/usr/bin/ssh-keygen", "-A"), None, "run"),
    ("d8", MAC_TABLE[2][1], None, "check"),
    ("d9", MAC_TABLE[3][1], None, "check"),
    ("d10", ("/usr/bin/systemctl", "enable", "--now", "ssh.service"), None, "run"),
    ("d11", SCAN, None, "check"),
]
LIN_GUARD = ("/usr/bin/systemctl", "show", "-p", "ActiveState", "-p", "UnitFileState", *UNITS)


def starts(cmd: tuple[str, ...], want: tuple[str, ...]) -> bool:
    return cmd[: len(want)] == want


def failing_prefix(
    row: tuple[str, tuple[str, ...], tuple[str, ...] | None, str],
) -> tuple[str, ...]:
    return row[1] if row[3] != "write" else row[1][:1]


def inject(host: RootedHost, row, *, linux: bool) -> None:
    """동작 하나를 틀어지게 한다 — 실행은 종료 1, 검사는 맞지 않는 stdout."""
    if row[3] == "check":
        host.rules.append((row[1][:2], 0, "does not match"))
    elif row[3] == "write":
        # install 호출을 쓴 파일로 가린다: 모드와 경로로 정한다
        want = CONF if row[0] in ("a1", "d2") else POLICY
        host.on_cmd = _fail_write_to(host, want)
    else:
        host.once.append(failing_prefix(row))


def _fail_write_to(host: RootedHost, want: str):
    def hook(cmd: tuple[str, ...]) -> None:
        if cmd[0] == ci.INSTALL_BIN and cmd[-1] == want:
            host.rules.append((cmd, 1, "failed"))

    return hook


def expand(row, *, failed: bool) -> list[tuple[str, ...]]:
    """한 동작이 부르는 sudo 아래의 명령들. 쓰기는 root 의 임시 폴더를 거친다: 폴더 만들기 ·
    표준 입력으로 쓰기 · `install -o root` · 견주기 · 폴더 지우기. `install` 이 틀어지면
    견주지 않는다."""
    if row[3] != "write":
        return [row[1]]
    install = (ci.INSTALL_BIN, "-m", row[1][2], "-o", "root")
    head = [(ci.MKTEMP_BIN, "-d", ci.ROOT_TMP_TEMPLATE), (ci.TEE_BIN,), install]
    if failed:
        return [*head, (ci.RM_BIN, "-rf")]
    return [*head, (ci.CMP_BIN,), (ci.RM_BIN, "-rf")]


def expected_after(table, guard, n: int, *, extra_run: tuple[str, ...] | None = None):
    """동작 n(0부터)이 틀어졌을 때 부를 argv 의 앞부분과 되돌림 — 표에서 낸다."""
    called: list[tuple[str, ...]] = []
    for i, row in enumerate(table[: n + 1]):
        called += expand(row, failed=i == n)
    if extra_run is not None:
        called.append(extra_run)
    undone: list[tuple[str, ...]] = []
    for row in reversed(table[:n]):
        if row[2] is None:
            continue
        if row[3] == "write" and row[0] in ("a1", "d2"):
            undone.append(guard)
        undone.append(row[2])
    return called, undone


def steps_for(host: RootedHost, facts: ss.SshdFacts):
    return ss.plan(facts)


def logical_calls(host: RootedHost) -> list[tuple[str, ...]]:
    return list(host.cmds)


def match_calls(calls, want_list) -> bool:
    """부른 목록이 기대 목록과 앞부분이 맞는 차례대로 같은가."""
    return len(calls) == len(want_list) and all(
        starts(c, w) for c, w in zip(calls, want_list, strict=True)
    )


# ── LV133 macOS ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("n", range(len(MAC_TABLE)))
def test_lv133_a_macos_a_failure_at_action_n_undoes_what_came_before_it_in_reverse(host, n):
    row = MAC_TABLE[n]
    host.rules.clear()
    inject(host, row, linux=False)
    answer_checks(host, linux=False)
    host.answers.append((MAC_GUARD, 0, ""))
    # a8 은 fallback 도 틀어지게 한다(둘 다 실패해야 동작이 실패다)
    if row[0] == "a8":
        host.rules.append((MAC_BOOTSTRAP, 1, "failed"))
    outcome, env, _ = run_steps(host, ss.plan(mac_facts()))
    extra = MAC_BOOTSTRAP if row[0] == "a8" else None
    called, undone = expected_after(MAC_TABLE, MAC_GUARD, n, extra_run=extra)
    assert match_calls(host.cmds, called + undone), (row[0], host.cmds)
    assert outcome.failed == ["sshd"] and outcome.done == []
    assert any(ln.startswith("not done (failed): sshd — ") for ln in outcome.lines), outcome.lines
    # 실패한 동작 자신의 undo 는 돌지 않고, n 뒤의 동작은 한 번도 불리지 않는다
    for later in MAC_TABLE[n + 1 :]:
        assert not any(starts(c, later[1]) for c in host.cmds), (row[0], later[0])
    if row[2] is not None:
        assert row[2] not in host.cmds


def test_lv133_a_macos_systemsetup_alone_failing_runs_bootstrap_once_and_the_step_succeeds(host):
    host.rules.append((("/usr/sbin/systemsetup",), 1, "needs full disk access"))
    answer_checks(host, linux=False)
    outcome, _, _ = run_steps(host, ss.plan(mac_facts()))
    boots = [c for c in host.cmds if c == MAC_BOOTSTRAP]
    assert len(boots) == 1
    assert outcome.done == ["sshd"] and outcome.failed == []
    assert host.read(CONF) == ss.CONF_BYTES


def test_lv133_a_macos_both_systemsetup_and_bootstrap_failing_is_the_a8_row(host):
    host.rules += [(("/usr/sbin/systemsetup",), 1, "x"), (MAC_BOOTSTRAP, 1, "y")]
    answer_checks(host, linux=False)
    host.answers.append((MAC_GUARD, 0, ""))
    outcome, _, _ = run_steps(host, ss.plan(mac_facts()))
    assert outcome.failed == ["sshd"]
    assert ("/bin/launchctl", "bootout", ss.MAC_LABEL) in host.cmds
    assert host.read(CONF) is None  # 켜짐 표시가 없고 끄기가 성공했으니 파일은 지워졌다


def test_lv133_a_macos_a_member_of_the_access_group_never_sees_dseditgroup_at_any_n(host):
    table = [r for r in MAC_TABLE if r[0] != "a5"]
    for n, row in enumerate(table):
        h = RootedHost(host.tmp / f"h{n}")
        h.tmp.mkdir()
        inject(h, row, linux=False)
        answer_checks(h, linux=False)
        h.answers.append((MAC_GUARD, 0, ""))
        if row[0] == "a8":
            h.rules.append((MAC_BOOTSTRAP, 1, "failed"))
        run_steps(h, ss.plan(mac_facts(group_member=True)))
        assert not any(c[0].endswith("dseditgroup") for c in h.cmds), (row[0], h.cmds)


def test_lv133_a_macos_the_exit_code_and_the_summary_match_an_install_without_the_step(host):
    host.rules.append((("/usr/bin/ssh-keygen",), 1, "failed"))
    answer_checks(host, linux=False)
    host.answers.append((MAC_GUARD, 0, ""))
    outcome, env, _ = run_steps(host, ss.plan(mac_facts()))
    # M8 6판 — 승인된 관리자 단계가 실패해도 종료 코드는 그대로다: 실행기는 코드를 정하지 않는다
    assert outcome.code is None and outcome.status == "ran"
    text = "\n".join(outcome.lines)
    lines = ss.failure_lines(outcome.lines, host.read(CONF))
    assert "not done (failed): sshd" in text
    assert any(ln.startswith("sshd_off") for ln in lines), lines
    assert ss.CONF not in "\n".join(lines) or "may still" in "\n".join(lines)


# ── LV133 Debian ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("n", range(len(LIN_TABLE)))
def test_lv133_b_debian_a_failure_at_action_n_undoes_what_came_before_it_in_reverse(host, n):
    row = LIN_TABLE[n]
    inject(host, row, linux=True)
    answer_checks(host, linux=True, up=False)
    host.answers.append((LIN_GUARD, 0, "ActiveState=inactive\nUnitFileState=disabled\n" * 2))
    outcome, _, _ = run_steps(host, ss.plan(lin_facts()))
    called, undone = expected_after(LIN_TABLE, LIN_GUARD, n)
    assert match_calls(host.cmds[: len(called) + len(undone)], called + undone), (row[0], host.cmds)
    assert outcome.failed[0] == "sshd"
    for later in LIN_TABLE[n + 1 :]:
        assert not any(starts(c, later[1]) for c in host.cmds[: len(called)]), (row[0], later[0])
    # 이 단계가 틀어지면 방화벽 단계는 아무것도 열지 않는다
    assert not any(c[0].endswith("ufw") and c[1] == "allow" for c in host.cmds), host.cmds


def test_lv133_b_debian_a_failed_package_install_removes_policy_rc_and_the_conf(host):
    host.rules.append((("/usr/bin/apt-get",), 100, "E: could not get lock"))
    answer_checks(host, linux=True, up=False)
    outcome, _, _ = run_steps(host, ss.plan(lin_facts()))
    assert (ci.RM_BIN, "-f", POLICY) in host.cmds
    assert host.read(POLICY) is None and host.read(CONF) is None
    assert outcome.failed[0] == "sshd"


def test_lv133_b_debian_the_whole_install_succeeds_and_opens_the_firewall(host):
    answer_checks(host, linux=True)
    outcome, _, _ = run_steps(host, ss.plan(lin_facts()))
    assert outcome.done == ["sshd", "sshd-firewall"], (outcome.done, outcome.lines)
    assert host.read(CONF) == ss.CONF_BYTES
    assert host.read(POLICY) is None
    assert ("/usr/bin/ufw", "allow", "22/tcp") in host.cmds


# ── LV147 되돌림이 틀어질 때 ─────────────────────────────────────────────────

MAY_STILL = "sshd may still be running or start at boot here"
LEFT = "left in place: " + CONF


def run_fail_tail(
    host: RootedHost,
    *,
    linux: bool,
    undo_fails: bool,
    guard: tuple[int, str],
    conf_exists: bool = False,
):
    """마지막 검사(a9 · d11)를 틀리게 하고 끄는 되돌림 · 가드에 실패를 넣는다."""
    answer_checks(host, linux=linux, up=False)
    host.rules.append((("/usr/bin/ssh-keyscan",), 0, "nothing"))
    if undo_fails:
        off = ("/usr/bin/systemctl", "disable", "--now") if linux else ("/bin/launchctl", "bootout")
        host.rules.insert(0, (off, 1, "unit not found"))
    guard_argv = LIN_GUARD if linux else MAC_GUARD
    host.rules.append((guard_argv, guard[0], guard[1]))
    plan = ss.plan(
        lin_facts(host_keys_missing=False, conf_exists=conf_exists)
        if linux
        else mac_facts(conf_exists=conf_exists)
    )
    outcome, env, _ = run_steps(host, plan)
    text = said(env) + "\n" + "\n".join(outcome.lines)
    lines = ss.failure_lines(outcome.lines, host.read(CONF))
    return outcome, text, "\n".join(lines)


G_ON_MAC = (0, '\t"com.openssh.sshd" => enabled\n')
G_ON_LIN = (
    0,
    "ActiveState=inactive\nUnitFileState=enabled\nActiveState=inactive\nUnitFileState=enabled\n",
)
G_EMPTY = (0, "")
G_ERR = (1, "")
G_OFF_MAC = (0, '\t"com.openssh.sshd" => disabled\n')
G_OFF_LIN = (0, "ActiveState=inactive\nUnitFileState=disabled\n" * 2)


@pytest.mark.parametrize("linux", [False, True], ids=["macos", "debian"])
@pytest.mark.parametrize(
    "case",
    [
        ("i", True, None),  # 끄는 되돌림이 틀어진다
        ("ii", False, "on"),  # 끄기는 되고 가드가 켜짐을 말한다
        ("iv", False, "empty"),  # (Debian) 가드의 stdout 이 비었다
        ("v", False, "error"),  # 가드가 종료 1
    ],
    ids=lambda c: c[0],
)
def test_lv147_a_a_failed_undo_or_guard_keeps_the_conf_and_says_sshd_may_still_run(
    host, linux, case
):
    name, undo_fails, guard_kind = case
    if name == "iv" and not linux:
        pytest.skip("macOS 의 빈 답은 켜짐 표시가 없다는 뜻이라 가드가 통과하는 것이 맞다(F49)")
    guard = {
        None: G_OFF_LIN if linux else G_OFF_MAC,
        "on": G_ON_LIN if linux else G_ON_MAC,
        "empty": G_EMPTY,
        "error": G_ERR,
    }[guard_kind]
    outcome, text, glue = run_fail_tail(host, linux=linux, undo_fails=undo_fails, guard=guard)
    assert outcome.failed[0] == "sshd"
    assert not any(c[0] == ci.RM_BIN and CONF in c for c in host.cmds), host.cmds
    assert not any(c[0] == ci.MV_BIN and CONF in c for c in host.cmds)
    assert LEFT in text, text
    assert MAY_STILL in glue and "did not turn sshd on" not in glue + text
    assert host.read(CONF) == ss.CONF_BYTES
    # 끄기 뒤의 가드 없는 되돌림은 그래도 돈다
    after = ("/usr/bin/systemctl", "disable", "--now", *UNITS) if linux else ()
    if linux:
        assert (ci.RM_BIN, "-f", POLICY) in host.cmds or host.read(POLICY) is None
        assert after in host.cmds
    else:
        assert (
            "/usr/sbin/dseditgroup",
            "-o",
            "edit",
            "-d",
            "builder",
            "-t",
            "user",
            ss.ACCESS_GROUP,
        ) in host.cmds


@pytest.mark.parametrize("linux", [False, True], ids=["macos", "debian"])
def test_lv147_a_iii_when_the_undo_and_the_guard_both_pass_the_conf_goes_and_nothing_is_left(
    host, linux
):
    guard = G_OFF_LIN if linux else G_OFF_MAC
    outcome, text, glue = run_fail_tail(host, linux=linux, undo_fails=False, guard=guard)
    guard_argv = LIN_GUARD if linux else MAC_GUARD
    rm = (ci.RM_BIN, "-f", CONF)
    assert host.cmds.count(rm) == 1
    assert host.cmds.index(rm) - 1 == max(i for i, c in enumerate(host.cmds) if c == guard_argv)
    assert "may still be running" not in glue + text
    assert host.read(CONF) is None


def test_lv147_b_a_conf_that_was_there_before_is_not_removed_by_a_failed_undo(host):
    host.put(CONF, b"# written by a person\nUsePAM yes\n")
    outcome, text, glue = run_fail_tail(
        host, linux=False, undo_fails=True, guard=G_OFF_MAC, conf_exists=True
    )
    assert not any(c[0] in (ci.RM_BIN, ci.MV_BIN) and CONF in c for c in host.cmds)
    assert LEFT in text
    assert host.read(CONF) == ss.CONF_BYTES


# ── 끝의 줄(§4.11.1 「남긴 파일 옆의 말」) ───────────────────────────────────


FAIL_A1 = "not done (failed): sshd — write /etc/ssh/sshd_config.d/050-rcm.conf: install: denied"
FAIL_A3 = (
    "not done (failed): sshd — check: sshd -T -C user=u,host=h,addr=a expects /x/: "
    "the output did not match"
)
FAIL_A4 = (
    "not done (failed): sshd — check: grep -R -H -c -i -E x expects /y/: the output did not match"
)
FAIL_D6 = "not done (failed): sshd — /bin/rm -f /usr/sbin/policy-rc.d: busy"


def test_failure_lines_name_the_reason_in_the_spec_sentences():
    one = ss.failure_lines([FAIL_A1], None)
    assert one == [
        "sshd_off — could not write /etc/ssh/sshd_config.d/050-rcm.conf, "
        "so rcm did not turn sshd on"
    ]
    for line in (FAIL_A3, FAIL_A4):
        assert ss.failure_lines([line], None) == [
            "sshd_off — this system's sshd cannot be limited to keys, so rcm did not turn it on"
        ]
    d6 = ss.failure_lines([FAIL_D6], None)
    assert d6 == [
        "sshd_off — could not remove /usr/sbin/policy-rc.d — "
        "no package can start a service until it is removed"
    ]
    generic = ss.failure_lines(["not done (failed): sshd — /usr/bin/ssh-keygen -A: failed"], None)
    assert generic and generic[0].startswith("sshd_off — ")
    assert generic[0].endswith("so rcm did not turn sshd on")


def test_failure_lines_say_the_left_file_may_mean_sshd_runs_instead_of_claiming_it_is_off():
    lines = ss.failure_lines([FAIL_A3], ss.CONF_BYTES)
    assert len(lines) == 1 and lines[0].startswith(MAY_STILL)
    assert "check sshd before you remove that file" in lines[0] and CONF in lines[0]
    assert "did not turn" not in lines[0]


def test_failure_lines_are_empty_when_the_step_did_not_fail():
    assert ss.failure_lines(["undone: remove x"], None) == []
    assert ss.failure_lines([], ss.CONF_BYTES) == []


# ── LV114 설치의 한 묶음 ─────────────────────────────────────────────────────


def admin_facts(**kw: Any) -> ci.AdminFacts:
    base: dict[str, Any] = {
        "platform": "darwin",
        "user": "builder",
        "uid": 501,
        "home": "/Users/builder",
        "role": "worker",
        "port": 8787,
        "service_python": "/x/python",
        "main_name": "main.lan",
        "main_addr": "192.0.2.1",
    }
    return ci.AdminFacts(**{**base, **kw})


def mac_reader(*, on: bool):
    def run(argv):
        key = " ".join(argv)
        table = {
            "launchctl print-disabled system": (
                0,
                '\t"com.openssh.sshd" => enabled\n' if on else '\t"com.openssh.sshd" => disabled\n',
            ),
            "launchctl print system/com.openssh.sshd": (0 if on else 113, ""),
            "dscl . -read /Groups/com.apple.access_ssh GroupMembership": (
                0,
                "GroupMembership: r\n",
            ),
            "sshd -G": (0, "port 22\n"),
        }
        return table.get(key, (127, ""))

    return run


def reading(host: RootedHost, *, on: bool, **kw: Any) -> ci.AdminFacts:
    return admin_facts(
        read=mac_reader(on=on),
        exists=lambda p: p in {"/etc/ssh/ssh_host_ed25519_key"},
        read_text=lambda p: "Include /etc/ssh/sshd_config.d/*\n",
        listdir=lambda p: [],
        which=lambda n: None,
        **kw,
    )


def test_lv114_the_provider_is_registered_and_gives_one_sshd_step_for_an_off_sshd(host):
    assert any(p is ci.sshd_provider for p in ci.EXTRA_ADMIN_STEPS)
    steps = ci.sshd_provider(reading(host, on=False))
    assert [s.name for s in steps] == ["sshd"]


def test_lv114_a_machine_with_sshd_on_gets_no_admin_step(host):
    assert ci.sshd_provider(reading(host, on=True)) == []


def test_lv114_without_a_reader_or_a_paired_main_the_provider_gives_nothing(host):
    assert ci.sshd_provider(admin_facts()) == []  # 읽는 수단이 없다 — 닫힌 쪽
    assert ci.sshd_provider(reading(host, on=False, role="coordinator")) == []
    # 라운드 4: 주소를 못 구해도 이름(엄격한 글자)으로 단계를 낸다 — 조용히 건너뛰지 않는다
    assert [x.name for x in ci.sshd_provider(reading(host, on=False, main_addr=""))] == ["sshd"]
    assert ci.sshd_provider(reading(host, on=False, platform="win32")) == []


def test_lv114_the_sshd_step_runs_in_the_same_administrator_bundle_with_one_password_question(
    host,
):
    answer_checks(host, linux=False)
    other = ci.AdminStep("other", "another step", (ci.AdminRun(("/usr/bin/true",)),))
    steps = [other, *ci.sshd_provider(reading(host, on=False))]
    outcome, _, _ = run_steps(host, steps)
    assert outcome.done == ["other", "sshd"], (outcome.done, outcome.failed, outcome.lines)
    assert host.sudo_without_n() == [("-v",)]
    assert host.events[-1] == "sudo -k"


def test_lv114_the_provider_reads_with_the_injected_reader_never_the_real_system(host):
    seen: list[str] = []

    def run(argv):
        seen.append(" ".join(argv))
        return mac_reader(on=False)(argv)

    ci.sshd_provider(
        admin_facts(
            read=run,
            exists=lambda p: False,
            read_text=lambda p: "",
            listdir=lambda p: [],
            which=lambda n: None,
        )
    )
    assert "launchctl print-disabled system" in seen
    assert not any(re.match(r"(sudo|systemsetup|dseditgroup)\b", s) for s in seen)


# ═════════════════════════════════════════════════════════════════════════════
# 2라운드 — 진짜 설치 흐름(`Rig`) 위의 LV114 · LV134 · 요약 줄, AdminWrite 의 임시 파일(TOCTOU)
# ═════════════════════════════════════════════════════════════════════════════

import hashlib  # noqa: E402

from remote_ci_monitor import install  # noqa: E402
from test_install_admin_m8 import wire  # noqa: E402
from test_install_m8 import Rig  # noqa: E402
from test_ssh_offer_m10 import Sub  # noqa: E402

MAC_PROBES = {
    ("launchctl", "print-disabled", "system"): (0, '\t"com.openssh.sshd" => disabled\n'),
    ("launchctl", "print", "system/com.openssh.sshd"): (113, ""),
    ("dscl", ".", "-read", "/Groups/com.apple.access_ssh", "GroupMembership"): (
        0,
        "GroupMembership: root\n",
    ),
    ("sshd", "-G"): (0, "port 22\n"),
}


def rig_with_sshd(tmp_path, monkeypatch, *, on: bool = False):
    """짝지은 워커(macOS) 설치 한 번의 대역 — sudo · 서비스 관리자 · /etc 는 모두 가짜다."""
    rig = Rig(tmp_path, monkeypatch)
    host = RootedHost(tmp_path)
    wire(rig, host)
    rig.env.lexists = host.lexists
    rig.env.read_bytes = host.read
    rig.env.listdir = lambda path: []
    rig.env.resolve = lambda name: "192.0.2.1"
    host.files["/etc/ssh/sshd_config"] = "Include /etc/ssh/sshd_config.d/*\n"
    host.put("/etc/ssh/ssh_host_ed25519_key")
    host.put("/etc/ssh/ssh_host_ecdsa_key")
    host.put("/etc/ssh/ssh_host_rsa_key")
    host.probes.update(MAC_PROBES)
    if on:
        host.probes[("launchctl", "print-disabled", "system")] = (
            0,
            '\t"com.openssh.sshd" => enabled\n',
        )
    answer_checks(host, linux=False)
    host.answers.append((MAC_GUARD, 0, ""))
    return rig, host


def test_lv114_through_the_install_an_off_sshd_adds_one_step_under_one_password(
    tmp_path, monkeypatch
):
    rig, host = rig_with_sshd(tmp_path, monkeypatch)
    assert rig.run() == 0, rig.text()
    assert host.sudo_without_n() == [("-v",)], host.sudo
    assert host.events.index("sudo -v") > host.events.index("setup done")
    assert ("/usr/sbin/systemsetup", "-f", "-setremotelogin", "on") in host.cmds
    assert host.read(CONF) == ss.CONF_BYTES
    assert "rcm will do as administrator:" in rig.text() and "  sshd  (" in rig.text()
    assert host.events[-1] == "sudo -k"


def test_lv114_through_the_install_an_sshd_that_is_on_means_no_admin_step_and_the_same_worker_toml(
    tmp_path, monkeypatch
):
    rig, host = rig_with_sshd(tmp_path, monkeypatch, on=True)
    assert rig.run() == 0, rig.text()
    assert host.sudo == [] and host.cmds == []
    toml = (rig.cfg / "worker.toml").read_text()
    assert "ssh_port" not in toml and "ssh_authorized_keys" not in toml
    assert toml.startswith('server = "http://c:1"\n')


def test_lv114_through_the_install_without_a_paired_main_the_provider_does_nothing(
    tmp_path, monkeypatch
):
    rig, host = rig_with_sshd(tmp_path, monkeypatch)
    rig.role = "client"
    rig.run()
    assert host.cmds == []


def test_lv133_through_the_install_a_failed_step_prints_the_reason_line_and_keeps_exit_zero(
    tmp_path, monkeypatch
):
    rig, host = rig_with_sshd(tmp_path, monkeypatch)
    host.once.append(("/usr/sbin/systemsetup",))
    host.rules.append((MAC_BOOTSTRAP, 1, "no"))
    assert rig.run() == 0, rig.text()
    text = rig.text()
    assert "not done (failed): sshd — " in text
    assert "sshd_off — " in text
    assert host.read(CONF) is None


def test_lv147_through_the_install_a_failed_undo_leaves_the_file_and_says_sshd_may_still_run(
    tmp_path, monkeypatch
):
    rig, host = rig_with_sshd(tmp_path, monkeypatch)
    host.rules.append((("/bin/launchctl", "bootout"), 1, "no such job"))
    host.rules.append((("/usr/bin/ssh-keyscan",), 0, "nothing"))
    assert rig.run() == 0, rig.text()
    text = rig.text()
    assert "left in place: " + CONF in text
    assert MAY_STILL in text and "did not turn sshd on" not in text
    assert host.read(CONF) == ss.CONF_BYTES


def snapshot(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}


def test_lv134_install_with_the_step_on_touches_nothing_in_ssh_and_the_first_start_adds_one_line(
    tmp_path,
    monkeypatch,
    refuse_real_system,  # noqa: F811
):
    rig, host = rig_with_sshd(tmp_path, monkeypatch)
    account = (
        refuse_real_system  # 가드가 계정의 홈으로 돌려 놓은 tmp 홈 — 워커가 `~/.ssh` 로 보는 곳
    )
    ssh = account / ".ssh"
    ssh.mkdir(mode=0o700)
    (ssh / "config").write_text("Host x\n  HostName y\n")
    (ssh / "id_ed25519").write_text("not a real key\n")
    (ssh / "known_hosts").write_text("example ssh-ed25519 AAAA\n")
    (ssh / "authorized_keys").write_text("ssh-ed25519 AAAAC3 person@laptop\n")
    before = snapshot(ssh)
    assert rig.run() == 0, rig.text()
    assert ("/usr/sbin/systemsetup", "-f", "-setremotelogin", "on") in host.cmds
    assert snapshot(ssh) == before, "the install itself never touches ~/.ssh"
    assert not (rig.home / ".ssh").exists()
    monkeypatch.setattr(
        install.rcm_setup, "account_home", lambda: account
    )  # Rig 가 None 으로 돌려 놓았다
    sub = Sub(account)
    sub.offer.prepare()
    after = snapshot(ssh)
    changed = {n for n in after if before.get(n) != after[n]}
    assert changed == {"authorized_keys"}, changed
    text = (ssh / "authorized_keys").read_text()
    kept = "ssh-ed25519 AAAAC3 person@laptop\n"
    assert text.startswith(kept)
    extra = text[len(kept) :].splitlines()
    assert len(extra) == 1 and f"pair:{sub.pair_id}" in extra[0] and "rcm-managed" in extra[0]


# ── AdminWrite 의 임시 파일 — root 는 사용자가 바꿔칠 수 있는 파일을 믿지 않는다 ──────────


# ── 3라운드: root 는 사용자 소유 경로를 열지 않는다 ───────────────────────────────

ROOT_TMP = "/var/tmp/rcm-admin."


def write_cmds(host: RootedHost) -> list[tuple[str, ...]]:
    """첫 쓰기(`050-rcm.conf`)를 이루는 sudo 아래의 명령 다섯."""
    return host.cmds[:5]


def mac_run(host: RootedHost, **facts: Any):
    answer_checks(host, linux=False)
    host.answers.append((MAC_GUARD, 0, ""))
    return run_steps(host, ss.plan(mac_facts(**facts)))


def test_r3_a_write_is_root_temp_folder_then_stdin_then_install_then_cmp_then_remove(host):
    outcome, _, _ = mac_run(host)
    assert outcome.done == ["sshd"]
    mk, tee, inst, cmp_, rm = write_cmds(host)
    assert mk[0] == ci.MKTEMP_BIN and mk[1] == "-d" and mk[2].startswith(ROOT_TMP)
    assert tee[0] == ci.TEE_BIN and tee[1].endswith("/content")
    assert inst[:5] == (ci.INSTALL_BIN, "-m", "0644", "-o", "root")
    assert inst[5] == tee[1] and inst[6] == CONF
    assert cmp_ == (ci.CMP_BIN, tee[1], CONF)
    assert rm[:2] == (ci.RM_BIN, "-rf") and rm[2] == tee[1].rsplit("/", 1)[0]
    assert host.inputs[tee] == ss.CONF_BYTES
    assert host.sudo_without_n() == [("-v",)]


def test_r3_b_the_user_temp_folder_is_never_made_and_no_argv_names_it(host, tmp_path, monkeypatch):
    import tempfile

    user_tmp = tmp_path / "user-tmp"
    user_tmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(user_tmp))
    mac_run(host)
    assert list(user_tmp.iterdir()) == [], "no rcm-admin-* folder for a same-user process to swap"
    for cmd in host.cmds:
        assert not any(str(user_tmp) in word for word in cmd), cmd


def test_r3_c_root_opens_only_its_own_folder_the_target_and_the_copies(host, tmp_path):
    """root 가 여는 경로는 root 의 임시 폴더 · 목적지 · 사본뿐이다 — 사용자 쪽 임시 자리를 거치는
    구현(바이트를 사용자 파일에 써 두고 root 가 읽는 것)은 여기서 빨개진다. 바이트는 표준 입력으로만
    간다."""
    import tempfile

    outcome, _, _ = mac_run(host)
    assert outcome.done == ["sshd"]
    folder = write_cmds(host)[1][1].rsplit("/", 1)[0]
    allowed_prefixes = (folder, CONF, ci.undo_copy(CONF), ci.before_copy(CONF))
    user_tmp = tempfile.gettempdir()
    for cmd in host.cmds[1:5]:  # 0 은 mktemp 의 본보기 이름
        for word in cmd[1:]:
            if word.startswith("/"):
                assert word.startswith(allowed_prefixes), (cmd, word)
                assert not word.startswith(user_tmp) or word.startswith(folder), (cmd, word)
    tee = next(c for c in host.cmds if c[0] == ci.TEE_BIN)
    assert host.inputs[tee] == ss.CONF_BYTES, "the bytes go in on standard input"


def test_r3_d_a_cmp_mismatch_removes_a_new_file_and_says_it_differs(host):
    host.rules.append(((ci.CMP_BIN,), 1, "differ"))
    outcome, _, _ = mac_run(host)
    assert outcome.failed == ["sshd"]
    assert (ci.RM_BIN, "-f", CONF) in host.cmds and host.read(CONF) is None
    assert any("differs from what rcm meant to write" in ln for ln in outcome.lines)
    assert not any("replaced" in ln for ln in outcome.lines)


@pytest.mark.parametrize("copy_there", [False, True], ids=["copy", "reuse"])
def test_r3_e_a_cmp_mismatch_on_a_restore_write_puts_the_earlier_file_back(host, copy_there):
    host.put(CONF, b"# earlier file\nUsePAM yes\n")
    if copy_there:
        host.put(ci.before_copy(CONF), b"# earlier file\nUsePAM yes\n")
    host.once.append((ci.CMP_BIN,))
    answer_checks(host, linux=False)
    host.answers.append((MAC_GUARD, 0, ""))
    outcome, _, _ = run_steps(host, ss.plan(mac_facts(conf_exists=True)))
    assert outcome.failed == ["sshd"]
    assert host.read(CONF) == b"# earlier file\nUsePAM yes\n"


def test_r3_f_cmp_that_cannot_run_says_it_could_not_be_checked_not_a_swap(host):
    host.rules.append(((ci.CMP_BIN,), 2, "cmp: cannot read"))
    outcome, _, _ = mac_run(host)
    assert outcome.failed == ["sshd"]
    assert any("could not be read back" in ln for ln in outcome.lines), outcome.lines
    assert not any("replaced" in ln or "differs" in ln for ln in outcome.lines)
    assert (ci.RM_BIN, "-f", CONF) in host.cmds


def test_r3_g_a_rm_that_fails_after_a_mismatch_keeps_the_path_and_says_so(host):
    host.rules.append(((ci.CMP_BIN,), 1, "differ"))
    host.rules.append(((ci.RM_BIN, "-f", CONF), 1, "busy"))
    outcome, env, marker = mac_run(host)
    assert outcome.failed == ["sshd"]
    assert any("could not remove it" in ln for ln in outcome.lines), outcome.lines
    assert not any("so rcm removed it" in ln for ln in outcome.lines)
    assert CONF in marker.kept


def test_r3_h_the_root_temp_folder_is_removed_when_the_install_fails_too(host):
    host.rules.append(((ci.INSTALL_BIN,), 1, "no space"))
    outcome, _, _ = mac_run(host)
    assert outcome.failed == ["sshd"]
    assert any(c[:2] == (ci.RM_BIN, "-rf") for c in host.cmds)


def test_r3_i_a_failed_mktemp_or_tee_fails_the_write_and_leaves_no_conf(host):
    host.rules.append(((ci.TEE_BIN,), 1, "no space"))
    outcome, _, _ = mac_run(host)
    assert outcome.failed == ["sshd"] and host.read(CONF) is None
    assert not any(c[0] == ci.INSTALL_BIN for c in host.cmds)


# ── 주소 · 이름 확인(LOW 6) ─────────────────────────────────────────────────


def provider_with(host_name: str, resolve):
    facts = reading(None, on=False, main_name=host_name, main_addr="")  # type: ignore[arg-type]
    return ci.sshd_provider(
        ci.AdminFacts(**{**facts.__dict__, "resolve": resolve}),
    )


@pytest.mark.parametrize(
    "name",
    ["a,user=root", "a b", "x\ny", "a=b", "-x", "", "a" * 300, "[::1", "a%eth0"],
)
def test_r3_j_a_main_name_outside_the_strict_set_gives_no_step(name):
    assert provider_with(name, lambda h: "192.0.2.1") == []


def test_r3_k_the_address_is_the_resolved_ip_not_the_name():
    seen: list[str] = []

    def resolve(name):
        seen.append(name)
        return "192.0.2.7"

    steps = provider_with("main.lan", resolve)
    assert [s.name for s in steps] == ["sshd"]
    check = next(
        a for a in steps[0].actions if isinstance(a, ci.AdminCheck) and a.argv[1:2] == ("-T",)
    )
    assert check.argv[-1] == "user=builder,host=main.lan,addr=192.0.2.7"
    assert seen == ["main.lan"]


@pytest.mark.parametrize("bad", [None, "", "not an ip", "192.0.2.1,user=x", "fe80::1%en0"])
def test_r3_l_a_name_that_does_not_resolve_still_gives_the_step_with_the_literal_name(bad):
    steps = provider_with("main.lan", lambda h: bad)
    assert [s.name for s in steps] == ["sshd"], "no silent skip: the person is not left looping"
    check = next(
        a for a in steps[0].actions if isinstance(a, ci.AdminCheck) and a.argv[1:2] == ("-T",)
    )
    assert check.argv[-1] == "user=builder,host=main.lan,addr=main.lan"


def test_r3_l2_a_resolver_that_raises_still_gives_the_step():
    def boom(name):
        raise OSError("no mdns")

    assert [s.name for s in provider_with("main.lan", boom)] == ["sshd"]


def test_r3_l3_a_host_without_a_resolver_gives_the_step_with_the_literal_name():
    assert [s.name for s in provider_with("main.lan", None)] == ["sshd"]


def test_r3_m_an_ip_literal_host_is_not_resolved():
    def never(name):
        raise AssertionError("resolved " + name)

    steps = provider_with("192.0.2.9", never)
    assert [s.name for s in steps] == ["sshd"]


def test_r3_n_nothing_is_resolved_when_no_step_would_be_planned():
    def never(name):
        raise AssertionError("resolved " + name)

    facts = reading(None, on=True, main_name="main.lan", main_addr="")  # type: ignore[arg-type]
    assert ci.sshd_provider(ci.AdminFacts(**{**facts.__dict__, "resolve": never})) == []


# ── 패키지 설치가 실패한 뒤의 줄(제안) ───────────────────────────────────────


def test_r3_o_a_failed_package_install_says_the_package_may_remain():
    line = "not done (failed): sshd — /usr/bin/apt-get install -y openssh-server: E: lock"
    out = ss.failure_lines([line], None)
    assert out and "openssh-server" in out[0] and "may still be installed" in out[0]
    other = ss.failure_lines(["not done (failed): sshd — /usr/bin/ssh-keygen -A: x"], None)
    assert "openssh-server" not in other[0]


# ── 라운드 4: 되돌림 결과 · mktemp 실패 · 임시 폴더 모양 ─────────────────────────


def restore_write(host, *, with_before: bool):
    host.put(CONF, b"# earlier file\nUsePAM yes\n")
    if with_before:
        host.put(ci.before_copy(CONF), b"# earlier file\nUsePAM yes\n")
    answer_checks(host, linux=False)
    host.answers.append((MAC_GUARD, 0, ""))
    return run_steps(host, ss.plan(mac_facts(conf_exists=True)))


def test_r4_a_a_restore_that_worked_says_the_earlier_file_was_put_back(host):
    host.rules.append(((ci.CMP_BIN,), 1, "differ"))
    outcome, _, _ = restore_write(host, with_before=True)
    assert outcome.failed == ["sshd"]
    assert any("so rcm put the earlier file back" in ln for ln in outcome.lines), outcome.lines
    assert not any("could not" in ln for ln in outcome.lines)
    assert not any("so rcm removed it" in ln for ln in outcome.lines)
    assert host.read(CONF) == b"# earlier file\nUsePAM yes\n", "the earlier bytes are back"


def test_r4_b_a_failing_cp_in_reuse_says_could_not_and_keeps_the_path(host):
    host.rules.append(((ci.CMP_BIN,), 1, "differ"))
    host.rules.append(((ci.CP_BIN, "-p", ci.before_copy(CONF), CONF), 1, "busy"))
    outcome, _, marker = restore_write(host, with_before=True)
    assert outcome.failed == ["sshd"]
    assert any("could not put the earlier file back" in ln for ln in outcome.lines), outcome.lines
    assert not any("so rcm removed it" in ln for ln in outcome.lines)
    assert CONF in marker.kept


def test_r4_c_a_failing_mv_in_copy_says_could_not_and_keeps_the_path(host):
    host.rules.append(((ci.CMP_BIN,), 1, "differ"))
    host.rules.append(((ci.MV_BIN, ci.undo_copy(CONF), CONF), 1, "busy"))
    outcome, _, marker = restore_write(host, with_before=False)
    assert outcome.failed == ["sshd"]
    assert any("could not put the earlier file back" in ln for ln in outcome.lines), outcome.lines
    assert CONF in marker.kept


def test_r4_d_an_unreadable_restore_that_could_not_be_put_back_says_so(host):
    host.rules.append(((ci.CMP_BIN,), 2, "cmp: cannot read"))
    host.rules.append(((ci.CP_BIN, "-p", ci.before_copy(CONF), CONF), 1, "busy"))
    outcome, _, marker = restore_write(host, with_before=True)
    assert any("could not be read back" in ln for ln in outcome.lines), outcome.lines
    assert any("could not put the earlier file back" in ln for ln in outcome.lines)
    assert CONF in marker.kept


def test_r4_e_a_failing_mktemp_fails_the_write_before_anything_is_written(host):
    host.rules.append(((ci.MKTEMP_BIN,), 1, "mktemp: no space"))
    outcome, _, _ = mac_run(host)
    assert outcome.failed == ["sshd"] and host.read(CONF) is None
    assert not any(c[0] in (ci.TEE_BIN, ci.INSTALL_BIN, ci.CMP_BIN) for c in host.cmds)
    assert not any(c[:2] == (ci.RM_BIN, "-rf") for c in host.cmds), "nothing was made"


def test_r4_f_a_mktemp_name_that_fails_the_check_is_removed_and_nothing_is_written(host):
    odd = ROOT_TMP + "ab cd"
    host.rules.append(((ci.MKTEMP_BIN,), 0, odd))
    outcome, _, _ = mac_run(host)
    assert outcome.failed == ["sshd"] and host.read(CONF) is None
    assert (ci.RM_BIN, "-rf", odd) in host.cmds
    assert not any(c[0] in (ci.TEE_BIN, ci.INSTALL_BIN) for c in host.cmds)


@pytest.mark.parametrize("odd", ["/etc", "/var/tmp/rcm-admin.x/../../etc", "relative", "/"])
def test_r4_g_a_mktemp_name_outside_the_template_is_never_removed(host, odd):
    host.rules.append(((ci.MKTEMP_BIN,), 0, odd))
    outcome, _, _ = mac_run(host)
    assert outcome.failed == ["sshd"]
    assert not any(c[:2] == (ci.RM_BIN, "-rf") for c in host.cmds), host.cmds


def test_r4_h_the_root_temp_folder_is_a_directory_made_from_the_exact_template(host):
    outcome, _, _ = mac_run(host)
    assert outcome.done == ["sshd"]
    assert write_cmds(host)[0] == (ci.MKTEMP_BIN, "-d", "/var/tmp/rcm-admin.XXXXXXXX")


# ── 라운드 5: 쓰기 전에 실패해도 되돌림 결과를 말한다 ───────────────────────────


def test_r5_a_a_failed_mktemp_with_a_failed_undo_says_so_and_keeps_the_path(host):
    host.rules.append(((ci.MKTEMP_BIN,), 1, "mktemp: no space"))
    host.rules.append(((ci.MV_BIN, ci.undo_copy(CONF), CONF), 1, "busy"))
    outcome, _, marker = restore_write(host, with_before=False)
    assert outcome.failed == ["sshd"]
    assert any("could not put the earlier file back" in ln for ln in outcome.lines), outcome.lines
    assert CONF in marker.kept


def test_r5_b_a_bad_mktemp_name_with_a_failed_undo_says_so(host):
    host.rules.append(((ci.MKTEMP_BIN,), 0, "/etc"))
    host.rules.append(((ci.CP_BIN, "-p", ci.before_copy(CONF), CONF), 1, "busy"))
    outcome, _, marker = restore_write(host, with_before=True)
    assert any("could not put the earlier file back" in ln for ln in outcome.lines), outcome.lines
    assert CONF in marker.kept


def test_r5_c_a_failed_mktemp_whose_undo_worked_says_nothing_extra(host):
    host.rules.append(((ci.MKTEMP_BIN,), 1, "mktemp: no space"))
    outcome, _, marker = restore_write(host, with_before=False)
    assert outcome.failed == ["sshd"]
    assert not any("could not put" in ln for ln in outcome.lines)
    assert CONF not in marker.kept


def test_r5_d_a_failed_install_with_a_failed_undo_says_so(host):
    host.rules.append(((ci.INSTALL_BIN,), 1, "no space"))
    host.rules.append(((ci.MV_BIN, ci.undo_copy(CONF), CONF), 1, "busy"))
    outcome, _, marker = restore_write(host, with_before=False)
    assert any("could not put the earlier file back" in ln for ln in outcome.lines), outcome.lines
    assert CONF in marker.kept
