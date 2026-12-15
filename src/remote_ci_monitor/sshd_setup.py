"""설치가 켜는 sshd 의 순수 계획(M10 §4.11, 결정 620).

이 모듈은 아무것도 실행하지 않는다. `read_facts` 가 권한을 올리기 **전에** 사실(S1~S12)을 주입한
실행기와 파일 대역으로 읽고, `plan` 이 그 사실에서 M8 의 관리자 단계(`AdminStep`)를 낸다. 규칙은
약속 N · V 의 것이다.

- 단계는 하나(`sshd`)다. 방화벽만 둘째 단계(`sshd-firewall`, Linux)다.
- 이미 그랬던 것(켜진 sshd · 접근 그룹의 구성원 · 있는 호스트 키 · `policy-rc.d` · 설정 폴더)은
  계획에 넣지 않는다. 그래서 되돌림이 원래 있던 것을 지우지 못한다.
- `050-rcm.conf` 쓰기가 켜기 argv 보다 앞이고, 꺼진 것을 본 뒤에만 지운다(`undo_guard`, 가드 G).
- 켜기 동작 바로 앞의 아무 일도 하지 않는 동작(`true`)이 되돌림 자리다. 켜기가 반쯤 하고 실패해도
  그 앞 동작은 성공했으므로 끄는 argv 가 돈다.
- sshd 가 켜졌는지는 서비스 상태로 판다. 포트 22 의 배너로 보지 않는다.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from remote_ci_monitor import hostsample
from remote_ci_monitor.core import install as ci

CONF_DIR = "/etc/ssh/sshd_config.d"
CONF = f"{CONF_DIR}/050-rcm.conf"
CONF_BYTES = (
    b"# rcm: written because rcm turned sshd on\n"
    b"PasswordAuthentication no\nKbdInteractiveAuthentication no\n"
)
POLICY_RC = "/usr/sbin/policy-rc.d"
POLICY_RC_BYTES = b"#!/bin/sh\nexit 101\n"
SSHD_BIN = "/usr/sbin/sshd"
MAC_LABEL = "system/com.openssh.sshd"
MAC_PLIST = "/System/Library/LaunchDaemons/ssh.plist"
ACCESS_GROUP = "com.apple.access_ssh"
HOST_KEYS = tuple(f"/etc/ssh/ssh_host_{k}_key" for k in ("ed25519", "ecdsa", "rsa"))
UNIT_NAMES = ("ssh.service", "ssh.socket", "sshd.service", "sshd.socket")
# 패키지 관리자 이름은 `hostsample.PACKAGE_MANAGERS` 한 곳에서만 상수로 나온다(TD23).
# 목록이 바뀌어 풀리지 않으면 여기서 바로 터진다. `zypper` 는 그 목록에 없어 이 모듈의 이름이다.
_NAMES = hostsample.package_manager_names()
_BREW, _APT, _DNF, _PACMAN = _NAMES.brew, _NAMES.apt, _NAMES.dnf, _NAMES.pacman
_ZYPPER = "zypper"
PACKAGERS = (_APT, _DNF, _ZYPPER, _PACMAN)
INSTALL_ARGV = {
    _APT: (_APT, "install", "-y", "openssh-server"),
    _DNF: (_DNF, "install", "-y", "openssh-server"),
    _ZYPPER: (_ZYPPER, "--non-interactive", "install", "openssh-server"),
    _PACMAN: (_PACMAN, "-S", "--needed", "--noconfirm", "openssh"),
}

#: a3 · d8 — `Match` 까지 적용한 값이 키로만 받는 것을 보인다(F65)
KEY_ONLY_EXPECT = r"(?ms)(?=.*^passwordauthentication no$)(?=.*^kbdinteractiveauthentication no$)"
#: a4 · d9 — 파일마다 「경로:0」 한 줄, `sshd_config` 의 줄이 있어야 한다. 빈 출력은 통과하지 않는다
NO_MATCH_EXPECT = r"(?ms)\A(?=.*^/etc/ssh/sshd_config:0$)(?:[^\n]*:0\n)+\Z"
#: a9 · d11 — 그 컴퓨터 안에서 sshd 가 답한다
KEYSCAN_EXPECT = (
    r"(?m)^(127\.0\.0\.1|\[127\.0\.0\.1\]:\d+) (ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa) "
)
#: macOS 가드 G — launchd 의 override 표가 켜짐을 말하지 않는다
MAC_GUARD_EXPECT = r'\A(?![\s\S]*"com\.openssh\.sshd" => (?:enabled|false))'
_MATCH_LINE = re.compile(r"(?i)^\s*match\s")
_PORT_LINE = re.compile(r"(?m)^port (\d+)$")

Runner = Callable[[list[str]], tuple[int, str]]


@dataclass(frozen=True)
class SshdFacts:
    """계획이 받는 사실. `sshd_state` 는 `off` · `on` · `masked` · `unknown` 이다."""

    platform: str
    user: str
    main_name: str
    main_addr: str
    sshd_state: str = "off"  # S1
    conf_exists: bool = False  # S2
    conf_dir_exists: bool = True  # S3
    host_keys_missing: bool = False  # S4
    access_group: bool = False  # S5
    group_member: bool = False
    sshd_installed: bool = False  # S6
    packager: str | None = None
    systemd: bool = False
    policy_rc_exists: bool = False  # S7
    match_found: bool = False  # S8
    units: tuple[str, ...] = ()  # S9
    port: int = 22  # S11
    firewall: str | None = None  # S12 — `ufw` · `firewalld` · None


def _default_units(packager: str | None) -> tuple[str, ...]:
    return ("ssh.service", "ssh.socket") if packager == _APT else ("sshd.service", "sshd.socket")


def _no_run(argv: list[str]) -> tuple[int, str]:
    return 127, ""


def _match_in(text: str) -> bool:
    return any(_MATCH_LINE.match(line.split("#", 1)[0]) for line in text.splitlines())


def _read_match(read_text: Callable[[str], str], listdir: Callable[[str], list[str]]) -> bool:
    paths = ["/etc/ssh/sshd_config"] + [f"{CONF_DIR}/{n}" for n in sorted(listdir(CONF_DIR))]
    for path in paths:
        try:
            if _match_in(read_text(path)):
                return True
        except OSError:
            continue  # 읽히지 않는 파일은 단계 안의 검사(a4 · d9)가 본다
    return False


def _mac_state(run: Runner) -> str:
    code, out = run(["launchctl", "print-disabled", "system"])
    if code != 0:
        return "unknown"
    if re.search(r'"com\.openssh\.sshd" => (?:enabled|false)', out):
        return "on"
    code, _ = run(["launchctl", "print", MAC_LABEL])
    return "on" if code == 0 else "off"


def _linux_state(units: tuple[str, ...], run: Runner) -> str:
    seen_masked = False
    for unit in units:
        code, enabled = run(["systemctl", "is-enabled", unit])
        enabled = enabled.strip()
        code2, active = run(["systemctl", "is-active", unit])
        active = active.strip()
        if enabled.startswith("masked"):
            seen_masked = True
            continue
        if enabled in ("enabled", "enabled-runtime") or active in (
            "active",
            "activating",
            "reloading",
        ):
            return "on"
        known = {"disabled", "static", "indirect", "generated", "alias", "linked", "linked-runtime"}
        if enabled not in known:  # 읽지 못한 것(빈 출력 포함)은 켜진 것으로 본다
            return "unknown"
    return "masked" if seen_masked else "off"


def read_facts(
    *,
    platform: str,
    user: str,
    main_name: str,
    main_addr: str,
    run: Runner = _no_run,
    exists: Callable[[str], bool] = os.path.exists,
    read_text: Callable[[str], str] | None = None,
    listdir: Callable[[str], list[str]] | None = None,
    which: Callable[[str], str | None] | None = None,
) -> SshdFacts:
    """권한을 올리기 전에 사실을 읽는다. 읽지 못한 것은 닫힌 쪽(켜진 것으로 · `Match` 가 있는 것으로
    보는 쪽이 아니라 단계를 내지 않는 쪽)으로 둔다. 모두 주입한 실행기와 파일 대역으로 읽는다."""
    import shutil
    from pathlib import Path

    read_text = read_text or (lambda p: Path(p).read_text(encoding="utf-8", errors="replace"))
    listdir = listdir or (lambda p: os.listdir(p) if os.path.isdir(p) else [])
    which = which or shutil.which
    base: dict[str, Any] = {
        "platform": platform,
        "user": user,
        "main_name": main_name,
        "main_addr": main_addr,
        "conf_exists": exists(CONF),
        "conf_dir_exists": exists(CONF_DIR),
        "host_keys_missing": not all(exists(k) for k in HOST_KEYS),
        "policy_rc_exists": exists(POLICY_RC),
        "match_found": _read_match(read_text, listdir),
    }
    code, out = run(["sshd", "-G"])
    m = _PORT_LINE.search(out) if code == 0 else None
    base["port"] = int(m.group(1)) if m else 22
    if platform == "darwin":
        base["sshd_state"] = _mac_state(run)
        code, out = run(["dscl", ".", "-read", f"/Groups/{ACCESS_GROUP}", "GroupMembership"])
        if code == 0:
            base["access_group"] = True
            members = out.split(":", 1)[-1].split()
            base["group_member"] = user in members
        return SshdFacts(**base)
    if platform != "linux":
        return SshdFacts(**base)
    packager = next((p for p in PACKAGERS if which(p)), None)
    installed = exists(SSHD_BIN)
    base.update(systemd=exists("/run/systemd/system"), packager=packager, sshd_installed=installed)
    units: tuple[str, ...] = ()
    if installed:
        code, out = run(["systemctl", "list-unit-files", *UNIT_NAMES, "--no-legend"])
        listed = [ln.split()[0] for ln in out.splitlines() if ln.split()]
        units = tuple(u for u in UNIT_NAMES if u in listed) if code == 0 else ()
        base["sshd_state"] = _linux_state(units, run) if units else "unknown"
    else:
        units = _default_units(packager)
        base["sshd_state"] = "off"
    base["units"] = units
    if which("ufw"):
        base["firewall"] = "ufw"
    else:
        code, out = run(["firewall-cmd", "--state"])
        if code == 0 and out.strip() == "running":
            base["firewall"] = "firewalld"
    return SshdFacts(**base)


# ── 계획 ─────────────────────────────────────────────────────────────────────


def reason(facts: SshdFacts) -> str | None:
    """계획이 비었을 때 설치 출력에 쓸 `why` 낱말 — 꺼져 있고 켜지 못한 경우만 `sshd_off`, 이미
    켜졌거나(SSH 가 준비된다) 모르는 플랫폼이면 None."""
    if plan(facts):
        return None
    if facts.sshd_state != "off":
        return None
    # Windows: sshd 를 설치하는 것은 설치기의 승격 단계(PR9)다. 이 계획은 비어도 낱말은 같다(WM35)
    return "sshd_off" if facts.platform in ("darwin", "linux", "win32") else None


def _conf_write(facts: SshdFacts, guard: ci.AdminCheck) -> ci.AdminWrite:
    return ci.AdminWrite(
        CONF,
        CONF_BYTES,
        0o644,
        undo="restore" if facts.conf_exists else "remove",
        undo_guard=guard,
    )


def _key_checks(facts: SshdFacts) -> list[ci.AdminCheck]:
    target = f"user={facts.user},host={facts.main_name},addr={facts.main_addr}"
    return [
        ci.AdminCheck(("sshd", "-T", "-C", target), KEY_ONLY_EXPECT),
        ci.AdminCheck(
            (
                "grep",
                "-R",
                "-H",
                "-c",
                "-i",
                "-E",
                "^[[:space:]]*match[[:space:]]",
                "/etc/ssh/sshd_config",
                CONF_DIR,
            ),
            NO_MATCH_EXPECT,
            ok_codes=(0, 1),
        ),
    ]


def _keyscan(facts: SshdFacts) -> ci.AdminCheck:
    return ci.AdminCheck(
        ("ssh-keyscan", "-T", "5", "-p", str(facts.port), "127.0.0.1"),
        KEYSCAN_EXPECT,
        ok_codes=(0, 1),
    )


def _plan_macos(facts: SshdFacts) -> list[ci.AdminStep]:
    guard = ci.AdminCheck(("launchctl", "print-disabled", "system"), MAC_GUARD_EXPECT)
    acts: list[Any] = [_conf_write(facts, guard)]
    if facts.host_keys_missing:
        acts.append(ci.AdminRun(("ssh-keygen", "-A")))
    acts += _key_checks(facts)
    if facts.access_group and not facts.group_member:
        acts.append(
            ci.AdminRun(
                ("dseditgroup", "-o", "edit", "-a", facts.user, "-t", "user", ACCESS_GROUP),
                undo=("dseditgroup", "-o", "edit", "-d", facts.user, "-t", "user", ACCESS_GROUP),
            )
        )
    acts += [
        ci.AdminRun(("launchctl", "enable", MAC_LABEL), undo=("launchctl", "disable", MAC_LABEL)),
        ci.AdminRun(("true",), undo=("launchctl", "bootout", MAC_LABEL)),
        ci.AdminRun(
            ("systemsetup", "-f", "-setremotelogin", "on"),
            fallback=("launchctl", "bootstrap", "system", MAC_PLIST),
        ),
        _keyscan(facts),
    ]
    why = "turn on Remote Login (sshd), accepting keys only"
    return [ci.AdminStep("sshd", why, tuple(acts))]


def _linux_guard(units: tuple[str, ...]) -> ci.AdminCheck:
    expect = (
        r"(?ms)\A(?!.*^ActiveState=(?!(?:inactive|failed)$))"
        r"(?!.*^UnitFileState=(?!(?:disabled|masked|masked-runtime|)$))"
        rf"(?:.*?^ActiveState=){{{len(units)}}}"
    )
    return ci.AdminCheck(
        ("systemctl", "show", "-p", "ActiveState", "-p", "UnitFileState", *units), expect
    )


def _plan_linux(facts: SshdFacts) -> list[ci.AdminStep]:
    if not facts.systemd:
        return []
    if not facts.sshd_installed and facts.packager is None:
        return []
    units = facts.units or _default_units(facts.packager)
    service = next((u for u in units if u.endswith(".service")), units[0])
    guard = _linux_guard(units)
    policy = facts.packager == _APT and not facts.sshd_installed and not facts.policy_rc_exists
    acts: list[Any] = []
    if not facts.conf_dir_exists:
        acts.append(ci.AdminRun(("mkdir", "-p", "-m", "0755", CONF_DIR)))
    acts.append(_conf_write(facts, guard))
    if policy:
        acts.append(ci.AdminWrite(POLICY_RC, POLICY_RC_BYTES, 0o755, undo="remove"))
    acts.append(ci.AdminRun(("true",), undo=("systemctl", "disable", "--now", *units)))
    if not facts.sshd_installed and facts.packager is not None:
        acts.append(ci.AdminRun(INSTALL_ARGV[facts.packager]))
    if policy:
        acts.append(ci.AdminRun(("rm", "-f", POLICY_RC)))
    if facts.host_keys_missing:
        acts.append(ci.AdminRun(("ssh-keygen", "-A")))
    acts += _key_checks(facts)
    acts += [ci.AdminRun(("systemctl", "enable", "--now", service)), _keyscan(facts)]
    steps = [ci.AdminStep("sshd", "install and turn on sshd, accepting keys only", tuple(acts))]
    fw = _plan_firewall(facts, units)
    return steps + ([fw] if fw is not None else [])


def _plan_firewall(facts: SshdFacts, units: tuple[str, ...]) -> ci.AdminStep | None:
    if facts.firewall is None:
        return None
    acts: list[Any] = [ci.AdminCheck(("systemctl", "is-active", *units), r"(?m)^active$")]
    port = f"{facts.port}/tcp"
    if facts.firewall == "ufw":
        acts += [
            ci.AdminCheck(("ufw", "status"), "Status: active"),
            ci.AdminRun(("ufw", "allow", port)),
        ]
    else:
        acts += [
            ci.AdminRun(("firewall-cmd", "--permanent", f"--add-port={port}")),
            ci.AdminRun(("firewall-cmd", "--reload")),
        ]
    return ci.AdminStep("sshd-firewall", f"open {port} for sshd in the firewall", tuple(acts))


def plan(facts: SshdFacts) -> list[ci.AdminStep]:
    """사실에서 관리자 단계를 낸다. 이미 켜졌거나(`on` · `masked` · `unknown`) 키로만 묶을 수 없으면
    (`Match` 가 있다) 단계가 없다 — 관리자 동작을 하나도 하지 않고 끝낸다(H10)."""
    if facts.sshd_state != "off" or facts.match_found:
        return []
    if facts.platform == "darwin":
        return _plan_macos(facts)
    if facts.platform == "linux":
        return _plan_linux(facts)
    return []


# ── 실패한 뒤의 줄(§4.11.1 「남긴 파일 옆의 말」 · §4.11.3 의 실패 갈래 표) ─────────────────

FAILED_PREFIX = "not done (failed): sshd — "
_KEYS_CHECK = re.compile(r"check: (?:\S*/)?(?:sshd -T|grep -R)")
KEYS_ONLY_SENTENCE = "this system's sshd cannot be limited to keys, so rcm did not turn it on"
MAY_STILL_RUN = (
    "sshd may still be running or start at boot here — rcm could not confirm that it stopped it, "
    f"so it left {CONF} in place; check sshd before you remove that file"
)


def failure_lines(lines: list[str], conf_now: bytes | None) -> list[str]:
    """`sshd` 단계가 실패로 적힌 요약 줄에 붙일 까닭 한 줄. 설치 프로그램은 그 단계가 끝난 뒤
    `050-rcm.conf` 를 **사용자 권한으로** 읽어 그 바이트를 `conf_now`(없으면 None)로 준다.
    rcm 이 쓴 세 줄 그대로 남았으면 되돌림이 그 파일을 못 지운 것이다. 그때는 sshd 가 꺼졌다고
    말하지 않고 「may still be running」 줄을 낸다. 그 밖에는 `sshd_off` 와 까닭이다."""
    failed = next((ln for ln in lines if ln.startswith(FAILED_PREFIX)), None)
    if failed is None:
        return []
    if conf_now == CONF_BYTES:
        return [MAY_STILL_RUN]
    what = failed[len(FAILED_PREFIX) :]
    first = what.split(" ", 1)[0].rsplit("/", 1)[-1]
    if what.startswith(f"write {CONF}"):
        sentence = f"could not write {CONF}, so rcm did not turn sshd on"
    elif _KEYS_CHECK.match(what):
        sentence = KEYS_ONLY_SENTENCE
    elif POLICY_RC in what and first == "rm":
        sentence = (
            f"could not remove {POLICY_RC} — no package can start a service until it is removed"
        )
    elif what.startswith("check:"):
        sentence = "the check after turning it on failed, so rcm did not turn sshd on"
    else:
        sentence = f"{first} failed, so rcm did not turn sshd on"
        # 패키지가 반쯤 깔렸을 수 있다 — 끄는 되돌림은 패키지를 지우지 않는다
        if first in PACKAGERS:
            sentence += " (the openssh-server package may still be installed)"
    return [f"sshd_off — {sentence}"]
