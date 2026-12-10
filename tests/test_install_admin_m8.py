"""M8 PR4 — 한 번의 승격과 표 버리기(docs/m8-workplan.md §4.5 · 약속 E · N · U · V).

바깥 세계는 모두 `Host` 하나다 — 가짜 `sudo` 는 임시 폴더 위에서 `install` · `cp` · `mv` · `rm` ·
`ln` 을 흉내 내고 부른 줄을 순서대로 기록한다. 진짜 `sudo` · `launchctl` · `systemctl` · 방화벽
도구에 닿지 않는다. 시간은 주입한 시계다(진짜 기다림 없음).
"""

from __future__ import annotations

import hashlib
import io
import os
import shlex
import shutil
import signal
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import install
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import setup as core
from test_install_m8 import Rig
from test_install_service_m8 import LABEL, _no_real_manager, worker_service_bytes  # noqa: F401

FW = ci.FIREWALL_TOOL
SUDO = "/usr/bin/sudo"
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Host:
    """`Env.spawn` 의 대역 — 가짜 sudo · 읽기 전용 확인 · 사용자 도구 단계."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.spawns: list[Any] = []
        self.sudo: list[tuple[str, ...]] = []  # `sudo` 뒤의 낱말들
        self.cmds: list[tuple[str, ...]] = []  # sudo 아래에서 돈 명령(argv)
        self.users: list[tuple[str, ...]] = []  # 사용자 권한의 도구 단계
        self.events: list[str] = []  # 부른 차례
        self.ticket = False
        self.password_ok = True
        self.every_step = False
        self.rules: list[tuple[tuple[str, ...], int, str]] = []
        self.results: dict[str, tuple[int, str]] = {}
        self.probes: dict[tuple[str, ...], tuple[int, str]] = {}
        self.user_results: dict[tuple[str, ...], tuple[int, str]] = {}
        self.on_cmd: Callable[[tuple[str, ...]], None] | None = None
        self.on_user: Callable[[tuple[str, ...]], None] | None = None
        self.bins: set[str] = {SUDO}
        self.files: dict[str, str] = {}
        #: 진짜 터미널의 대역 — 암호는 여기에만 있고 `sudo -v` 만 읽는다(IN83)
        self.terminal: io.StringIO | None = None
        self.password = "typed-password"
        self.bare_sudo: list[tuple[str, ...]] = []  # 설치 프로그램이 PATH 로 찾게 맡긴 `sudo`
        self.on_sudo: Callable[[tuple[str, ...]], None] | None = None

    # ── 환경에 끼우는 함수 ──
    def lexists(self, path: str) -> bool:
        return path in self.bins or os.path.lexists(path)

    def trusted(self, path: str) -> bool:
        return path in self.bins

    def read_file(self, path: str) -> str | None:
        return self.files.get(path)

    def fail(self, prefix: tuple[str, ...], code: int = 1, out: str = "failed") -> None:
        self.rules.append((prefix, code, out))

    # ── 호출 ──
    def spawn(self, sp: Any, on_line: Any = None) -> tuple[int, str]:
        argv = tuple(sp.argv)
        self.spawns.append(sp)
        self._input = getattr(sp, "input", None)
        if argv[0] in ("sudo", SUDO):
            if argv[0] == "sudo" and not sp.new_session:
                self.bare_sudo.append(argv)
            return self._sudo(sp, argv[1:])
        if sp.new_session:
            return self._user(sp, argv, on_line)
        self.events.append("probe: " + " ".join(argv))
        for prefix, answer in self.probes.items():
            if argv[: len(prefix)] == prefix:
                return answer
        return 127, f"{argv[0]}: not found"

    def _sudo(self, sp: Any, args: tuple[str, ...]) -> tuple[int, str]:
        self.sudo.append(args)
        self.events.append("sudo " + " ".join(args))
        if self.on_sudo is not None:
            self.on_sudo(args)
        if args == ("-v",):
            typed = (
                self.terminal.readline().strip() if self.terminal and sp.stdin == "tty" else None
            )
            right = self.password_ok if typed is None else typed == self.password
            self.ticket = right and sp.stdin == "tty"
            return (0, "") if self.ticket else (1, "sudo: 3 incorrect password attempts")
        if args == ("-n", "-v"):
            ok = self.ticket and not self.every_step
            return (0, "") if ok else (1, "sudo: a password is required")
        if args == ("-k",):
            self.ticket = False
            return 0, ""
        if args[:2] == ("-n", "--"):
            if not self.ticket:
                return 1, "sudo: a password is required"
            return self._perform(args[2:])
        if args[:1] == ("--",):
            return self._perform(args[1:])
        if args[:1] == ("-n",):  # 사용자 도구 단계가 부르는 `sudo -n true`
            return (0, "") if self.ticket and not sp.new_session else (1, "sudo: a password...")
        return 1, "usage"

    def _perform(self, cmd: tuple[str, ...]) -> tuple[int, str]:
        self.cmds.append(cmd)
        self.events.append("cmd: " + " ".join(cmd))
        if self.on_cmd is not None:
            self.on_cmd(cmd)
        for prefix, code, out in self.rules:
            if cmd[: len(prefix)] == prefix:
                return code, out
        prog = cmd[0]
        try:
            if prog == ci.MKTEMP_BIN:  # root 만의 임시 폴더 — 실제 자리는 tmp 아래
                name = f"{ci.ROOT_TMP_PREFIX}d{len(self.cmds)}"
                self._root(name).mkdir(parents=True)
                return 0, name
            cmd = tuple(str(self._root(w)) if w.startswith(ci.ROOT_TMP_PREFIX) else w for w in cmd)
            if prog == ci.TEE_BIN:  # 표준 입력의 바이트를 쓴다
                Path(cmd[1]).write_bytes(self._input or b"")
            elif prog == ci.CMP_BIN:
                same = Path(cmd[1]).read_bytes() == Path(cmd[2]).read_bytes()
                return (0, "") if same else (1, f"{cmd[1]} {cmd[2]} differ")
            elif prog == ci.INSTALL_BIN:
                mode, src, dest = int(cmd[2], 8), cmd[5], cmd[6]
                Path(dest).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
                os.chmod(dest, mode)
            elif prog == ci.CP_BIN:
                shutil.copy2(cmd[-2], cmd[-1])
            elif prog == ci.MV_BIN:
                os.replace(cmd[-2], cmd[-1])
            elif prog == ci.RM_BIN:
                if cmd[1] == "-rf":
                    shutil.rmtree(cmd[2], ignore_errors=True)
                else:
                    for p in cmd[2:]:
                        Path(p).unlink(missing_ok=True)
            elif prog == ci.LN_BIN:
                os.link(cmd[-2], cmd[-1])
            else:
                return self.results.get(prog, (0, ""))
        except OSError as e:
            return 1, str(e)
        return 0, ""

    def _root(self, word: str) -> Path:
        """`/var/tmp/rcm-admin.…` 는 진짜 /var/tmp 에 닿지 않게 tmp 아래로 옮긴다."""
        return self.tmp / "roottmp" / word[len(ci.ROOT_TMP_PREFIX) :]

    def _user(self, sp: Any, argv: tuple[str, ...], on_line: Any) -> tuple[int, str]:
        self.users.append(argv)
        self.events.append("user: " + " ".join(argv))
        if self.on_user is not None:
            self.on_user(argv)
        code, out = self.user_results.get(argv, (0, ""))
        if on_line is not None:
            for line in out.splitlines():
                on_line(line)
        return code, out

    # ── 읽기 ──
    def sudo_without_n(self) -> list[tuple[str, ...]]:
        return [a for a in self.sudo if a[:1] != ("-n",) and a != ("-k",)]


def find_for(host: Host) -> Callable[[str], str | None]:
    return lambda name: ci.find_admin_program(name, exists=host.lexists, trusted=host.trusted)


def plan_of(host: Host, steps: list[ci.AdminStep]) -> ci.AdminPlan:
    return ci.plan_admin(steps, find=find_for(host), lexists=host.lexists)


def bare_env(tmp: Path, host: Host, **over: Any) -> install.Env:
    home = tmp / "home"
    home.mkdir(exist_ok=True)
    (home / ".local" / "share" / "rcm-install").mkdir(parents=True, exist_ok=True)
    values: dict[str, Any] = {
        "home": home,
        "platform": "linux",
        "environ": {"HOME": str(home), "PATH": "/usr/bin:/bin", "SUDO_ASKPASS": "/tmp/askpass"},
        "out": io.StringIO(),
        "err": io.StringIO(),
        "spawn": host.spawn,
        "lexists": host.lexists,
        "trusted": host.trusted,
        "read_file": host.read_file,
        "interactive": lambda: True,
        "ask": lambda prompt: "y",
        "user": lambda: "tester",
        "uid": lambda: 1000,
        "clock": lambda: 0.0,
        "sleep": lambda seconds: None,
    }
    values.update(over)
    return install.Env(**values)


def said(env: install.Env) -> str:
    return env.out.getvalue() + env.err.getvalue()  # type: ignore[attr-defined]


@pytest.fixture
def host(tmp_path) -> Host:
    h = Host(tmp_path)
    h.bins.update({f"/usr/bin/{n}" for n in ("tool-r", "tool-r4", "tool-c", "tool-u", "tool-s2")})
    h.bins.update(
        {f"/usr/bin/{n}" for n in ("a", "b", "c", "f", "k", "ua", "ub", "uc", "r2", "u", "z")}
    )
    h.bins.update({"/usr/bin/apt-get", FW})
    return h


@pytest.fixture(autouse=True)
def _safe_signals():
    """시험이 신호를 일부러 보낸다 — 처리기를 안 건 쪽이 시험 프로세스를 죽이지 않게 미리 건다."""
    old = {s: signal.getsignal(s) for s in SIGNALS}
    for s in SIGNALS:
        signal.signal(s, lambda *_: None)
    yield
    for s, handler in old.items():
        signal.signal(s, handler)


def run_steps(
    host: Host, steps: list[ci.AdminStep], marker: ci.Marker | None = None, **over: Any
) -> tuple[install.AdminOutcome, install.Env, ci.Marker]:
    env = bare_env(host.tmp, host, **over)
    marker = marker or ci.Marker(root=str(env.root))
    plan = plan_of(host, steps)
    outcome = install.run_admin(env, plan.steps, marker)
    return outcome, env, marker


def firsts(host: Host) -> list[str]:
    return [c[0] for c in host.cmds]


def step_of(name: str, *actions: Any) -> ci.AdminStep:
    return ci.AdminStep(name, f"why {name}", tuple(actions))


# ═════════════════════════════════════════════════════════════════════════════
# IN134 · 관리자 단계의 꼴(약속 N)
# ═════════════════════════════════════════════════════════════════════════════


def s1_actions(tmp: Path, **kw: Any) -> tuple[Any, ...]:
    write = ci.AdminWrite(str(tmp / "etc" / "w.conf"), b"x=1\n", 0o644, "remove")
    run = ci.AdminRun(
        ("/usr/bin/tool-r", "a"), undo=("/usr/bin/tool-u", "a"), fallback=kw.get("fallback")
    )
    check = kw.get("check") or ci.AdminCheck(("/usr/bin/tool-c",), "good")
    return write, run, check, ci.AdminRun(("/usr/bin/tool-r4",))


S2 = step_of("s2", ci.AdminRun(("/usr/bin/tool-s2",)))

#: 쓰기 하나가 sudo 아래에서 부르는 명령(M10 PR4 3라운드): root 의 임시 폴더 · 표준 입력으로 쓰기 ·
#: `install -o root` · 견주기 · 폴더 지우기. root 가 사용자 소유 임시 파일을 여는 일은 없다
WRITE_CMDS = [ci.MKTEMP_BIN, ci.TEE_BIN, ci.INSTALL_BIN, ci.CMP_BIN, ci.RM_BIN]
WRITE_NAMES = [ci.MKTEMP_BIN, ci.TEE_BIN, ci.INSTALL_BIN, ci.CMP_BIN, "rm"]


def test_in134_a_a_failed_check_undoes_what_succeeded_and_skips_the_rest(host):
    # IN134 (a)
    host.results["/usr/bin/tool-c"] = (0, "bad")
    outcome, env, _ = run_steps(host, [step_of("s1", *s1_actions(host.tmp)), S2])
    assert firsts(host) == [
        *WRITE_CMDS,
        "/usr/bin/tool-r",
        "/usr/bin/tool-c",
        "/usr/bin/tool-u",
        ci.RM_BIN,
        "/usr/bin/tool-s2",
    ]
    assert host.cmds[2][1:5] == ("-m", "0644", "-o", "root")
    assert host.cmds[3][0] == ci.CMP_BIN and host.cmds[4][:2] == (ci.RM_BIN, "-rf")
    assert host.cmds[8] == (ci.RM_BIN, "-f", str(host.tmp / "etc" / "w.conf"))
    assert outcome.failed == ["s1"] and outcome.done == ["s2"]
    assert any("not done (failed): s1 — check" in ln for ln in outcome.lines), outcome.lines
    assert not (host.tmp / "etc" / "w.conf").exists()


def test_in134_b_a_fallback_that_works_keeps_the_action_and_a_later_failure_undoes_it(host):
    # IN134 (b)
    host.fail(("/usr/bin/tool-r",))
    fallback = ("/usr/bin/tool-r4", "fb")
    host.results["/usr/bin/tool-c"] = (0, "bad")
    run_steps(host, [step_of("s1", *s1_actions(host.tmp, fallback=fallback))])
    assert firsts(host) == [
        *WRITE_CMDS,
        "/usr/bin/tool-r",
        "/usr/bin/tool-r4",
        "/usr/bin/tool-c",
        "/usr/bin/tool-u",
        ci.RM_BIN,
    ]
    assert host.cmds[6] == fallback


def test_in134_c_when_the_action_and_its_fallback_both_fail_only_the_write_is_undone(host):
    # IN134 (c)
    host.fail(("/usr/bin/tool-r",))
    host.fail(("/usr/bin/tool-r4",))
    outcome, _, _ = run_steps(
        host, [step_of("s1", *s1_actions(host.tmp, fallback=("/usr/bin/tool-r4", "fb")))]
    )
    assert firsts(host) == [
        *WRITE_CMDS,
        "/usr/bin/tool-r",
        "/usr/bin/tool-r4",
        ci.RM_BIN,
    ]
    assert "/usr/bin/tool-u" not in firsts(host)
    assert outcome.failed == ["s1"]


@pytest.mark.parametrize(
    ("code", "out", "passes"), [(1, "", True), (2, "", False), (0, "found.txt\n", False)]
)
def test_in134_d_an_empty_expectation_with_ok_codes_zero_and_one(host, code, out, passes):
    # IN134 (d) — `grep -l` 처럼 아무것도 못 찾으면 종료 1 과 빈 출력이다
    host.results["/usr/bin/tool-c"] = (code, out)
    check = ci.AdminCheck(("/usr/bin/tool-c",), ci.EXPECT_EMPTY, ok_codes=(0, 1))
    outcome, _, _ = run_steps(host, [step_of("s1", check)])
    assert (outcome.failed == []) is passes, (code, out, outcome.lines)


# ═════════════════════════════════════════════════════════════════════════════
# IN153 · 이미 그 상태면 동작이 없다(약속 N (다))
# ═════════════════════════════════════════════════════════════════════════════


def test_in153_a_write_to_an_existing_path_or_a_restore_of_a_missing_one_is_not_planned(host):
    # IN153
    there = host.tmp / "etc" / "there.conf"
    there.parent.mkdir(parents=True)
    there.write_bytes(b"mine\n")
    gone = host.tmp / "etc" / "gone.conf"
    steps = [
        step_of("makes", ci.AdminWrite(str(there), b"rcm\n", 0o644, "remove")),
        step_of("restores", ci.AdminWrite(str(gone), b"rcm\n", 0o644, "restore")),
    ]
    plan = plan_of(host, steps)
    assert plan.steps == []
    assert plan.notes == [
        f"not done: makes — {there} already exists",
        f"not done: restores — nothing to restore at {gone}",
    ]
    outcome, env, _ = run_steps(host, steps)
    assert host.sudo == [] and host.cmds == []
    assert there.read_bytes() == b"mine\n" and not gone.exists()
    assert outcome.status == "none"


# ═════════════════════════════════════════════════════════════════════════════
# IN165 · 되돌림의 결과(약속 N 의 뜻 · 약속 V)
# ═════════════════════════════════════════════════════════════════════════════


def undo_step(tmp: Path) -> tuple[ci.AdminStep, str, str]:
    w, g = str(tmp / "etc" / "w.conf"), str(tmp / "etc" / "g.conf")
    guard = ci.AdminCheck(("/usr/bin/k",), "fine")
    actions = (
        ci.AdminWrite(w, b"w\n", 0o644, "remove"),
        ci.AdminRun(("/usr/bin/a",), undo=("/usr/bin/ua",)),
        ci.AdminRun(("/usr/bin/b",), undo=("/usr/bin/ub",)),
        ci.AdminWrite(g, b"g\n", 0o644, "remove", undo_guard=guard),
        ci.AdminRun(("/usr/bin/c",), undo=("/usr/bin/uc",)),
        ci.AdminCheck(("/usr/bin/f",), "ok"),
    )
    return step_of("undo-me", *actions), w, g


@pytest.mark.parametrize("variant", ["a", "b", "c"])
def test_in165_the_order_and_the_results_of_the_undos(host, variant):
    # IN165 (a) UC 성공 · K 맞음 (b) UC 성공 · K 맞지 않음 (c) UC 실패
    step, w, g = undo_step(host.tmp)
    host.results["/usr/bin/f"] = (0, "nope")
    host.results["/usr/bin/k"] = (0, "fine" if variant == "a" else "other")
    host.fail(("/usr/bin/ub",))
    if variant == "c":
        host.fail(("/usr/bin/uc",))
    host.on_cmd = lambda cmd: Path(w).unlink(missing_ok=True) if cmd[0] == "/usr/bin/a" else None
    outcome, env, _ = run_steps(host, [step])
    rollback = host.cmds[host.cmds.index(("/usr/bin/f",)) + 1 :]
    names = [c[0] if c[0] != ci.RM_BIN else f"rm {c[2]}" for c in rollback]
    expected = {
        "a": ["/usr/bin/uc", "/usr/bin/k", f"rm {g}", "/usr/bin/ub", "/usr/bin/ua", f"rm {w}"],
        "b": ["/usr/bin/uc", "/usr/bin/k", "/usr/bin/ub", "/usr/bin/ua", f"rm {w}"],
        "c": ["/usr/bin/uc", "/usr/bin/ub", "/usr/bin/ua", f"rm {w}"],
    }[variant]
    assert names == expected
    text = said(env)
    assert f"undone: remove {w}" in text
    assert "undo failed:" in text and "left for you to remove:" in text
    if variant == "b":
        assert "undo skipped:" in text and "did not pass" in text
        assert f"left in place: {g}" in text
    if variant == "c":
        assert "undo skipped:" in text and "an undo before it failed" in text
    assert outcome.failed == ["undo-me"]


# ═════════════════════════════════════════════════════════════════════════════
# IN166 · IN168 · `restore` 의 원래 파일을 잃지 않는다(약속 U ③)
# ═════════════════════════════════════════════════════════════════════════════


def restore_case(tmp: Path, *, guard: ci.AdminCheck | None = None, tail: bool = True):
    p = tmp / "etc" / "p.conf"
    p.parent.mkdir(parents=True, exist_ok=True)
    write = ci.AdminWrite(str(p), b"RCM-NEW\n", 0o644, "restore", undo_guard=guard)
    actions: list[Any] = [write]
    if tail:
        actions.append(ci.AdminRun(("/usr/bin/z",)))
    return p, step_of("tune", *actions)


def before_of(p: Path) -> Path:
    return Path(ci.before_copy(str(p)))


def undo_of(p: Path) -> Path:
    return Path(ci.undo_copy(str(p)))


def test_in166_a_the_earlier_file_is_kept_once_when_the_step_succeeds(host):
    # IN166 (a)
    p, step = restore_case(host.tmp, tail=False)
    p.write_bytes(b"MINE\n")
    outcome, env, marker = run_steps(host, [step])
    assert p.read_bytes() == b"RCM-NEW\n"
    assert before_of(p).read_bytes() == b"MINE\n" and not undo_of(p).exists()
    assert marker.kept == [str(before_of(p))]
    assert f"the earlier file {p} is kept at {before_of(p)}" in said(env)


def test_in166_b_a_second_install_does_not_replace_the_kept_original(host):
    # IN166 (b)
    p, step = restore_case(host.tmp, tail=False)
    p.write_bytes(b"MINE\n")
    run_steps(host, [step])
    assert p.read_bytes() == b"RCM-NEW\n"
    host.cmds.clear()
    run_steps(host, [step])
    assert before_of(p).read_bytes() == b"MINE\n"
    assert not any(c[0] == ci.CP_BIN and c[-2] == str(p) for c in host.cmds), host.cmds


def test_in166_c_a_later_failure_puts_the_original_back_and_leaves_no_copy(host):
    # IN166 (c)
    p, step = restore_case(host.tmp)
    p.write_bytes(b"MINE\n")
    host.fail(("/usr/bin/z",))
    run_steps(host, [step])
    assert p.read_bytes() == b"MINE\n"
    assert not before_of(p).exists() and not undo_of(p).exists()


def test_in166_d_a_failed_install_puts_the_original_back_and_leaves_no_copy(host):
    # IN166 (d)
    p, step = restore_case(host.tmp)
    p.write_bytes(b"MINE\n")
    host.fail((ci.INSTALL_BIN,))
    run_steps(host, [step])
    assert p.read_bytes() == b"MINE\n"
    assert not before_of(p).exists() and not undo_of(p).exists()


def test_in166_e_remove_never_calls_sudo_and_names_the_kept_copy(tmp_path, monkeypatch):
    # IN166 (e) — `--remove` 는 관리자 권한을 쓰지 않는다
    rig = Rig(tmp_path, monkeypatch)
    host = Host(tmp_path)
    rig.env.spawn = host.spawn
    assert rig.run() == 0, rig.text()
    p = rig.home / "etc" / "p.conf"
    p.parent.mkdir(parents=True)
    kept = before_of(p)
    kept.write_bytes(b"MINE\n")
    marker = install.read_marker(rig.root)
    assert marker is not None
    marker.kept.append(str(kept))
    install.write_marker(rig.root, marker)
    host.sudo.clear()
    assert rig.run("--remove") == 0, rig.text()
    assert host.sudo == []
    assert kept.read_bytes() == b"MINE\n"
    assert f"the earlier file {p} is kept at {kept} — rcm did not put it back" in rig.text()
    assert not rig.root.exists()


def test_in168_a_a_skipped_undo_keeps_the_original_as_the_before_copy(host):
    # IN168 (a) — 되돌림 지킴이 맞지 않아 건너뛴다
    guard = ci.AdminCheck(("/usr/bin/k",), "fine")
    host.results["/usr/bin/k"] = (0, "other")
    p, step = restore_case(host.tmp, guard=guard)
    p.write_bytes(b"B0\n")
    host.fail(("/usr/bin/z",))
    outcome, env, marker = run_steps(host, [step])
    assert before_of(p).read_bytes() == b"B0\n" and not undo_of(p).exists()
    assert marker.kept == [str(before_of(p))]
    assert f"left in place: {p} — the earlier file is kept at {before_of(p)}" in said(env)


def test_in168_b_a_failed_undo_keeps_the_original_as_the_before_copy(host):
    # IN168 (b) — 지킴이는 맞는데 되돌림의 `mv` 가 실패한다
    guard = ci.AdminCheck(("/usr/bin/k",), "fine")
    host.results["/usr/bin/k"] = (0, "fine")
    p, step = restore_case(host.tmp, guard=guard)
    p.write_bytes(b"B0\n")
    host.fail(("/usr/bin/z",))
    host.fail((ci.MV_BIN,))
    outcome, env, marker = run_steps(host, [step])
    assert before_of(p).read_bytes() == b"B0\n" and not undo_of(p).exists()
    assert marker.kept == [str(before_of(p))]
    assert f"left for you to remove: {p} — the earlier file is kept at {before_of(p)}" in said(env)


def first_run_that_skipped(host: Host, guard: ci.AdminCheck) -> Path:
    host.results["/usr/bin/k"] = (0, "other")
    p, step = restore_case(host.tmp, guard=guard)
    p.write_bytes(b"B0\n")
    host.fail(("/usr/bin/z",))
    run_steps(host, [step])
    host.rules.clear()
    host.cmds.clear()
    return p


def test_in168_c_the_second_install_does_not_copy_the_file_again(host):
    # IN168 (c)
    guard = ci.AdminCheck(("/usr/bin/k",), "fine")
    p = first_run_that_skipped(host, guard)
    _, step = restore_case(host.tmp, guard=guard)
    outcome, _, _ = run_steps(host, [step])
    assert outcome.failed == []
    assert not any(c[0] == ci.CP_BIN and c[-2] == str(p) for c in host.cmds), host.cmds
    assert before_of(p).read_bytes() == b"B0\n"
    assert p.read_bytes() == b"RCM-NEW\n"


def test_in168_d_a_failing_second_install_restores_from_the_before_copy(host):
    # IN168 (d)
    guard = ci.AdminCheck(("/usr/bin/k",), "fine")
    p = first_run_that_skipped(host, guard)
    host.results["/usr/bin/k"] = (0, "fine")
    host.fail(("/usr/bin/z",))
    _, step = restore_case(host.tmp, guard=guard)
    run_steps(host, [step])
    assert (ci.CP_BIN, "-p", str(before_of(p)), str(p)) in host.cmds
    assert p.read_bytes() == b"B0\n" and before_of(p).read_bytes() == b"B0\n"


def test_in168_e_a_copy_left_by_a_dead_run_stops_the_write(host):
    # IN168 (e)
    p, step = restore_case(host.tmp)
    p.write_bytes(b"R1\n")
    undo_of(p).write_bytes(b"B0\n")
    outcome, env, _ = run_steps(host, [step])
    assert not any(c[0] in (ci.INSTALL_BIN, ci.CP_BIN) for c in host.cmds), host.cmds
    assert undo_of(p).read_bytes() == b"B0\n" and p.read_bytes() == b"R1\n"
    assert "already exists and may hold the earlier file" in " ".join(outcome.lines)
    assert outcome.failed == ["tune"]


# ═════════════════════════════════════════════════════════════════════════════
# 흐름 안에서 — 한 번의 승격(IN82 ~ IN85 · IN104 · IN107 · IN115 · IN144 · IN145 · IN162 · IN164)
# ═════════════════════════════════════════════════════════════════════════════


def wire(rig: Rig, host: Host, *, answer: str | None = "y", tty: bool = True) -> None:
    rig.env.spawn = host.spawn
    rig.env.lexists = host.lexists
    rig.env.trusted = host.trusted
    rig.env.read_file = host.read_file
    rig.env.interactive = lambda: tty
    asked: list[str] = []
    rig.asked = asked  # type: ignore[attr-defined]

    def ask(prompt: str) -> str | None:
        asked.append(prompt)
        rig.screen_at_ask = rig.text()  # type: ignore[attr-defined]
        return answer

    rig.env.ask = ask
    setup_run = rig.env.setup_run

    def tracked_setup(args: Any, world: Any) -> int:
        code = setup_run(args, world)
        host.events.append("setup done")
        return code

    rig.env.setup_run = tracked_setup


def tool(name: str, steps: list[list[str]], *, admin: bool = False, **more: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "tool": name,
        "reason": "missing",
        "presets": ["p"],
        "install": "",
        "docs": "",
        "here": None,
        "coordinator": None,
        "method": {"steps": steps, "admin": admin, "bin_dirs": more.pop("bin_dirs", [])},
    }
    item.update(more)
    return item


def doc_with(*items: dict[str, Any], unknown: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "exit": 0,
        "probes": {},
        "to_install": list(items),
        "versions_unknown": unknown or [],
    }


@pytest.fixture
def linux(tmp_path, monkeypatch) -> tuple[Rig, Host]:
    rig = Rig(tmp_path, monkeypatch)
    rig.env.platform = "linux"
    host = Host(tmp_path)
    host.bins.update({"/usr/bin/apt-get", "/usr/bin/loginctl", FW})
    host.probes[("loginctl", "show-user")] = (0, "Linger=no\n")
    wire(rig, host)
    return rig, host


def test_in82_one_password_then_only_non_interactive_calls_and_a_last_sudo_k(linux):
    # IN82 · IN83 · IN85
    rig, host = linux
    rig.doctor_doc = doc_with(
        tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True),
        tool("pkg-user", [["brew", "install", "y"]]),
    )
    assert rig.run() == 0, rig.text()
    # 암호를 물을 수 있는 호출은 `sudo -v` 하나뿐이고 짝짓기가 끝난 뒤다
    assert host.sudo_without_n() == [("-v",)]
    assert host.events.index("sudo -v") > host.events.index("setup done")
    # 나머지 관리자 호출은 `sudo -n --`, 첫 `sudo -k` 뒤에는 `sudo -n --` 가 없다
    for args in host.sudo:
        assert args in (("-v",), ("-k",), ("-n", "-v")) or args[:2] == ("-n", "--"), args
    first_k = host.events.index("sudo -k")
    assert not [e for e in host.events[first_k:] if e.startswith("sudo -n --")]
    assert host.events[-1] == "sudo -k"
    # 사용자 도구는 `sudo -k` 뒤에 돈다
    assert host.events.index("user: brew install y") > first_k
    # 관리자 도구는 `sudo -k` 앞이다
    assert host.events.index("cmd: /usr/bin/apt-get install -y x") < first_k


def test_in83_the_password_is_never_read_or_passed(linux, monkeypatch):
    # IN83 — 암호는 가짜 터미널에만 있다. 설치 프로그램이 읽으면 `sudo -v` 가 읽을 것이 없어
    # 틀어지고, 어디에든 흘리면 아래 모음에 나온다.
    rig, host = linux
    host.terminal = io.StringIO(host.password + "\n")
    monkeypatch.setattr(
        sys, "stdin", host.terminal
    )  # 설치 프로그램이 표준 입력을 읽어도 같은 터미널이다
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))
    assert rig.run() == 0, rig.text()
    assert host.terminal.read() == "", "sudo -v alone reads the terminal"
    assert ("-n", "--", "/usr/bin/apt-get", "install", "-y", "x") in host.sudo
    prompting = [sp for sp in host.spawns if sp.argv[0] == SUDO and sp.stdin == "tty"]
    assert [tuple(sp.argv[1:]) for sp in prompting] == [("-v",)]
    for sp in host.spawns:
        if sp.argv[0] != SUDO:
            continue
        assert "-S" not in sp.argv and "-A" not in sp.argv, sp.argv
        assert "SUDO_ASKPASS" not in sp.env
        assert sp.stdin in ("tty", "devnull")
    spawned = " ".join(" ".join(s.argv) + " ".join(s.env.values()) for s in host.spawns)
    assert host.password not in rig.text() + rig.log_file() + spawned


def test_in83_a_wrong_password_is_a_refusal_and_nothing_runs(linux, monkeypatch):
    # IN83 — 틀린 암호도 설치 프로그램이 다시 묻지 않는다: sudo 가 묻고 sudo 가 거절한다
    rig, host = linux
    host.terminal = io.StringIO("not-the-password\n")
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))
    assert rig.run() == 0, rig.text()
    assert host.cmds == []
    assert "not done (administrator rights declined)" in rig.text()


def test_in144_sudo_itself_is_found_in_the_safe_path_not_the_users(linux):
    # IN144 (검증 2라운드 LOW) — 암호를 받는 프로그램이므로 `sudo` 도 `PATH` 에서 찾지 않는다
    rig, host = linux
    rig.env.environ["PATH"] = "/home/evil/bin:/usr/bin"
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))
    assert rig.run() == 0, rig.text()
    assert host.bare_sudo == []
    calls = [sp.argv[0] for sp in host.spawns if sp.argv[0].endswith("sudo")]
    assert calls and set(calls) == {SUDO}, calls
    assert host.events[-1] == "sudo -k"


def test_in144_without_a_sudo_in_the_safe_path_nothing_is_asked_or_run(linux):
    # IN144 — 안전한 자리에 sudo 가 없으면 PATH 의 것을 대신 쓰지 않고 거절로 센다
    rig, host = linux
    rig.env.lexists = lambda path: path != SUDO and host.lexists(path)  # 이 컴퓨터에 없다
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))
    assert rig.run() == 0, rig.text()
    assert host.sudo == [] and host.bare_sudo == [] and host.cmds == []
    # 거절이 아니라 sudo 가 없다고 말한다(검증 3라운드 LOW) — 그래도 아무것도 돌지 않는다
    assert "sudo not found" in rig.text()
    assert "administrator rights declined" not in rig.text()
    assert "not done (sudo not found): enable-linger, pkg-admin" in rig.text()


def test_in85_every_admin_argv_is_one_of_the_allowed_programs(linux):
    # IN85
    rig, host = linux
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))
    assert rig.run() == 0, rig.text()
    allowed = {ci.INSTALL_BIN, ci.CP_BIN, ci.MV_BIN, ci.RM_BIN, ci.LN_BIN}
    for cmd in host.cmds:
        folder = os.path.dirname(cmd[0])
        assert cmd[0] in allowed or folder in ci.SAFE_ADMIN_PATH.split(":"), cmd
        assert os.path.basename(cmd[0]) not in ("sh", "bash", "env", "rcm", "python", "python3")


def test_in84_declined_rights_still_register_the_worker_and_run_user_tools(linux):
    # IN84
    rig, host = linux
    host.password_ok = False
    rig.doctor_doc = doc_with(
        tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True),
        tool("pkg-user", [["brew", "install", "y"]]),
    )
    assert rig.run() == 0, rig.text()
    text = rig.text()
    line = next(ln for ln in text.splitlines() if "administrator rights declined" in ln)
    assert "enable-linger" in line and "pkg-admin" in line and "pkg-user" not in line
    assert host.cmds == [] and host.users == [("brew", "install", "y")]
    assert core.install_path(LABEL, core.SYSTEMD, rig.home).exists()
    assert host.events[-1] == "sudo -k"


def test_in145_a_sudo_that_asks_every_time_runs_each_step_with_its_own_password(linux):
    # IN145
    rig, host = linux
    host.every_step = True
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))
    assert rig.run() == 0, rig.text()
    assert "this computer's sudo asks for the password for every step" in rig.text()
    assert ("--", "/usr/bin/loginctl", "enable-linger", "tester") in host.sudo
    assert ("--", "/usr/bin/apt-get", "install", "-y", "x") in host.sudo
    assert not [a for a in host.sudo if a[:2] == ("-n", "--")]


def test_in115_an_admin_tool_is_not_run_unless_the_answer_is_yes(linux):
    # IN115
    rig, host = linux
    wire(rig, host, answer="")
    rig.doctor_doc = doc_with(
        tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True),
        tool("pkg-user", [["brew", "install", "y"]]),
    )
    assert rig.run() == 0, rig.text()
    assert rig.asked and rig.asked[0].rstrip().endswith("[y/N]"), rig.asked
    assert host.users == []
    assert ("/usr/bin/apt-get", "install", "-y", "x") not in host.cmds
    assert "sudo -v" in host.events  # rcm 자신의 관리자 단계(linger)가 있다
    assert "not installed (not approved): pkg-admin, pkg-user" in rig.text()


def test_in115_without_an_own_admin_step_an_unapproved_admin_tool_never_asks_for_sudo(
    tmp_path, monkeypatch
):
    # IN115 — 암호는 허락한 일에만 묻는다
    rig = Rig(tmp_path, monkeypatch)
    host = Host(tmp_path)
    wire(rig, host, answer="n")
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))
    assert rig.run() == 0, rig.text()
    assert host.sudo == []


def test_in104_a_missing_user_bus_is_retried_once_after_linger_is_enabled(linux, monkeypatch):
    # IN104
    rig, host = linux
    key = "systemctl --user daemon-reload"
    rig.manager.fail[key] = (1, "Failed to connect to bus")
    original = rig.manager.run

    def run(argv):
        out = original(argv)
        if out[0] != 0:
            rig.manager.fail.pop(key, None)  # 사용자 관리자가 뜬 뒤라 두 번째는 된다
        return out

    monkeypatch.setattr(install.SYSTEM, "run", run)
    assert rig.run() == 0, rig.text()
    assert ("-n", "--", "/usr/bin/loginctl", "enable-linger", "tester") in host.sudo
    reloads = [c for c in rig.manager.calls if c[:3] == ["systemctl", "--user", "daemon-reload"]]
    assert len(reloads) == 2, rig.manager.calls


def test_in107_one_screen_shows_everything_before_the_only_question(linux, monkeypatch):
    # IN107
    rig, host = linux
    host.bins.add("/usr/bin/tool-r")
    path = rig.home / "etc" / "extra.conf"

    def provider(facts: ci.AdminFacts) -> list[ci.AdminStep]:
        return [
            step_of(
                "extra",
                ci.AdminWrite(str(path), b"key=1\nother=2\n", 0o640, "remove"),
                ci.AdminCheck(("/usr/bin/tool-c",), ci.EXPECT_EMPTY, ok_codes=(0, 1)),
                ci.AdminRun(("/usr/bin/tool-r", "a b"), undo=("/usr/bin/tool-u", "a b")),
            )
        ]

    host.bins.update({"/usr/bin/tool-c", "/usr/bin/tool-u"})
    rig.doctor_doc = doc_with(
        tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True),
        tool("pkg-user", [["brew", "install", "a b"]]),
        {"tool": "no-method", "reason": "missing", "method": None, "install": "see the docs"},
    )
    monkeypatch.setattr(ci, "EXTRA_ADMIN_STEPS", (provider,))
    assert rig.run() == 0, rig.text()
    screen = rig.screen_at_ask
    for needle in (
        "enable-linger",
        f"write {path} (mode 0640, undo: remove)",
        "| key=1",
        "| other=2",
        "expects no output",
        "pkg-admin",
        "pkg-user",
        "no-method",
    ):
        assert needle in screen, (needle, screen)
    shown = [
        ln.strip().split("run: ", 1)[1]
        for ln in screen.splitlines()
        if ln.strip().startswith("run: ")
    ]
    ran = [shlex.join(c) for c in host.cmds if c[0] in ("/usr/bin/tool-r", "/usr/bin/loginctl")]
    assert shown == ran, (shown, ran)
    assert len(rig.asked) == 1


def test_in144_the_admin_program_comes_from_the_safe_path_not_the_users(linux):
    # IN144
    rig, host = linux
    rig.env.environ["PATH"] = "/home/evil/bin:/usr/bin:/bin"
    host.bins.add("/home/evil/bin/apt-get")
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))
    assert rig.run() == 0, rig.text()
    assert ("/usr/bin/apt-get", "install", "-y", "x") in host.cmds
    assert all(c[0] != "/home/evil/bin/apt-get" for c in host.cmds)
    assert all(u[0] != "apt-get" for u in host.users)


# ── IN162 · 서브의 방화벽 미리 허용 ──────────────────────────────────────────


def darwin_worker(tmp_path, monkeypatch, state: str, *, own_python: bool) -> tuple[Rig, Host, Path]:
    rig = Rig(tmp_path, monkeypatch)
    host = Host(tmp_path)
    host.bins.update({FW})
    host.probes[(FW, "--getglobalstate")] = (0, f"Firewall is enabled. (State = {state})\n")
    wire(rig, host)
    build = rig.env.build_venv
    python = rig.root / "python" / "3.12.8-test" / "bin" / "python3"

    def build_with_link(root: Path, version: str, wheel: Path | None, py: str) -> None:
        build(root, version, wheel, py)
        if own_python:
            python.parent.mkdir(parents=True, exist_ok=True)
            python.write_text("#!/bin/sh\n")
            link = root / "versions" / version / "venv" / "bin" / "python"
            link.unlink()
            link.symlink_to(python)

    rig.env.build_venv = build_with_link
    return rig, host, python


def test_in162_a_a_firewall_that_is_on_gets_the_services_own_python_pre_allowed(
    tmp_path, monkeypatch
):
    # IN162 (a)
    rig, host, python = darwin_worker(tmp_path, monkeypatch, "1", own_python=True)
    assert rig.run() == 0, rig.text()
    real = str(python.resolve())
    assert (FW, "--add", real) in host.cmds and (FW, "--unblockapp", real) in host.cmds
    assert "allow incoming connections for rcm's own python" in rig.text()
    assert f"{FW} --add {real}" in rig.text()
    assert not [c for c in host.cmds if c[0] == ci.RM_BIN]  # 방화벽 동작에는 되돌림이 없다


def test_in162_b_a_firewall_that_is_off_gets_no_step(tmp_path, monkeypatch):
    # IN162 (b)
    rig, host, _ = darwin_worker(tmp_path, monkeypatch, "0", own_python=True)
    assert rig.run() == 0, rig.text()
    assert host.cmds == [] and "sudo -v" not in host.events


def test_in162_c_a_shared_python_is_never_pre_allowed_and_the_summary_says_so(
    tmp_path, monkeypatch
):
    # IN162 (c)
    rig, host, _ = darwin_worker(tmp_path, monkeypatch, "1", own_python=False)
    assert rig.run() == 0, rig.text()
    assert host.cmds == []
    assert "firewall not pre-allowed: the service python is shared (" in rig.text()


def test_in162_d_a_linux_sub_never_touches_a_firewall(linux):
    # IN162 (d)
    rig, host = linux
    host.bins.add("/usr/sbin/ufw")  # 코디네이터라면 이 단계를 계획할 수 있었다
    host.files["/etc/ufw/ufw.conf"] = "ENABLED=yes\n"
    host.probes[("loginctl", "show-user")] = (0, "Linger=yes\n")
    assert rig.run() == 0, rig.text()
    assert not [e for e in host.events if "ufw" in e or "firewall-cmd" in e]
    assert host.sudo == []


def test_in42_without_a_provider_nothing_touches_ssh(linux, monkeypatch):
    # IN42 — M10 의 자리가 비어 있고 SSH 준비는 꺼져 있다. M10 PR4 가 제공자를 등록한 뒤에도 이 행은
    # 「비었고 SSH 준비가 꺼졌을 때」의 행으로 남는다(약속 D④). 켜진 쪽의 행은 M10 의 LV134 다
    rig, host = linux
    monkeypatch.setattr(ci, "EXTRA_ADMIN_STEPS", ())
    ssh = rig.home / ".ssh"
    ssh.mkdir()
    (ssh / "authorized_keys").write_text("ssh-ed25519 AAAA test\n")
    before = hashlib.sha256((ssh / "authorized_keys").read_bytes()).hexdigest()
    assert ci.EXTRA_ADMIN_STEPS == ()
    assert rig.run() == 0, rig.text()
    after = hashlib.sha256((ssh / "authorized_keys").read_bytes()).hexdigest()
    assert before == after
    assert not [e for e in host.events if "ssh" in e.lower()]


# ── IN163 · IN164 ────────────────────────────────────────────────────────────


def provider_for(rig: Rig, host: Host) -> Callable[[ci.AdminFacts], list[ci.AdminStep]]:
    host.bins.update({"/usr/bin/tool-r", "/usr/bin/tool-u", "/usr/bin/r2", "/usr/bin/tool-s2"})
    w = str(rig.home / "etc" / "w.conf")

    def provider(facts: ci.AdminFacts) -> list[ci.AdminStep]:
        s1 = step_of(
            "S1",
            ci.AdminWrite(w, b"w\n", 0o644, "remove"),
            ci.AdminRun(("/usr/bin/tool-r",), undo=("/usr/bin/tool-u",)),
            ci.AdminRun(("/usr/bin/r2",)),
        )
        return [s1, step_of("S2", ci.AdminRun(("/usr/bin/tool-s2",)))]

    return provider


@pytest.mark.parametrize(
    ("variant", "signum", "after_first"),
    [
        ("a", signal.SIGINT, False),
        ("b", signal.SIGTERM, False),
        ("c", signal.SIGHUP, False),
        ("d", signal.SIGINT, True),
    ],
)
def test_in163_a_signal_during_an_admin_step_undoes_it_and_stops(
    tmp_path, monkeypatch, variant, signum, after_first
):
    # IN163 (a)~(d)
    rig = Rig(tmp_path, monkeypatch)
    host = Host(tmp_path)
    wire(rig, host)
    rig.doctor_doc = doc_with(tool("pkg-user", [["brew", "install", "y"]]))
    seen: dict[str, Any] = {}
    mine = {s: signal.getsignal(s) for s in SIGNALS}
    monkeypatch.setattr(ci, "EXTRA_ADMIN_STEPS", (provider_for(rig, host),))

    def on_cmd(cmd: tuple[str, ...]) -> None:
        trigger = "/usr/bin/tool-r" if after_first else "/usr/bin/r2"
        if cmd[0] == trigger:
            seen["during"] = {s: signal.getsignal(s) for s in SIGNALS}
            signal.raise_signal(signum)

    host.on_cmd = on_cmd
    host.fail(("/usr/bin/r2",), 130, "interrupted")
    code = rig.run()
    assert code == 128 + int(signum), rig.text()
    names = [c[0] if c[0] != ci.RM_BIN else "rm" for c in host.cmds]
    if after_first:
        assert names == [*WRITE_NAMES, "/usr/bin/tool-r", "/usr/bin/tool-u", "rm"]
    else:
        assert names == [*WRITE_NAMES, "/usr/bin/tool-r", "/usr/bin/r2", "/usr/bin/tool-u", "rm"]
    assert host.events[-1] == "sudo -k"
    assert host.users == [] and "/usr/bin/tool-s2" not in names
    assert not core.install_path(LABEL, core.LAUNCHD, rig.home).exists()
    assert not rig.manager.words("launchctl", "bootstrap")
    assert "interrupted during S1" in rig.text()
    for s in SIGNALS:
        assert seen["during"][s] not in (mine[s], signal.SIG_DFL, signal.SIG_IGN), s
        assert signal.getsignal(s) is mine[s]


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGHUP])
def test_in163_e_sigterm_or_sighup_at_the_password_prompt_stops_the_install(
    linux, monkeypatch, signum
):
    # IN163 (e) — 암호를 묻는 중의 SIGTERM · SIGHUP 은 거절이 아니라 중단이다(검증 2라운드 LOW)
    rig, host = linux
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))

    def at_prompt(args: tuple[str, ...]) -> None:
        if args == ("-v",):
            signal.raise_signal(signum)
            host.password_ok = False  # sudo 가 죽어 표를 못 냈다

    host.on_sudo = at_prompt
    assert rig.run() == 128 + int(signum), rig.text()
    assert host.cmds == [] and host.users == []
    assert not core.install_path(LABEL, core.LAUNCHD, rig.home).exists()
    assert not rig.manager.words("launchctl", "bootstrap")
    assert host.events[-1] == "sudo -k"


def test_in163_f_ctrl_c_at_the_password_prompt_is_a_refusal(linux):
    # IN163 (f) — 명세가 거절로 정한 것은 Ctrl-C 뿐이다: 설치는 이어지고 요약이 말한다
    rig, host = linux
    rig.doctor_doc = doc_with(tool("pkg-admin", [["apt-get", "install", "-y", "x"]], admin=True))

    def at_prompt(args: tuple[str, ...]) -> None:
        if args == ("-v",):
            signal.raise_signal(signal.SIGINT)
            host.password_ok = False

    host.on_sudo = at_prompt
    assert rig.run() == 0, rig.text()
    assert "not done (administrator rights declined)" in rig.text()
    assert host.cmds == []


def test_in164_a_failed_admin_step_does_not_change_the_exit_code(linux, monkeypatch):
    # IN164
    rig, host = linux
    host.probes[("loginctl", "show-user")] = (0, "Linger=yes\n")
    host.bins.update({"/usr/bin/x1", "/usr/bin/x2", "/usr/bin/ux1"})
    step = step_of(
        "X",
        ci.AdminRun(("/usr/bin/x1",), undo=("/usr/bin/ux1",)),
        ci.AdminRun(("/usr/bin/x2",)),
    )
    monkeypatch.setattr(ci, "EXTRA_ADMIN_STEPS", (lambda facts: [step],))
    host.fail(("/usr/bin/x2",))
    host.fail(("/usr/bin/ux1",))
    assert rig.run() == 0, rig.text()
    assert "not done (failed): X — /usr/bin/x2" in rig.text()
    assert "undo failed:" in rig.text() and "left for you to remove:" in rig.text()


def test_in164_the_contrast_a_worker_that_never_registers_is_exit_one(linux, monkeypatch):
    # IN164 대조
    rig, host = linux
    host.probes[("loginctl", "show-user")] = (0, "Linger=yes\n")
    rig.registered_at = None
    assert rig.run() == 1
