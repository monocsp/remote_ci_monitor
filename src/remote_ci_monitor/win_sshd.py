"""Windows 의 OpenSSH 서버 설치와 키 전용 설정(M17 §4.4, 결정 760 · 777, RD10).

승격된 단계가 부른다. 바깥 세계(기능 설치 · 서비스 · 파일 · `sshd -T`)는 `world` 로 받아 어느 OS
에서나
시험한다. 순서는 이렇다: 기능 설치 → `sshd` 를 한 번 시작했다 멈춤(없으면 기본 파일 복사) →
`rcm.conf`
쓰기와 `Include` 한 줄 → 다시 띄우고 자동 시작 → `sshd -T` 확인. 확인이 틀리면 두 파일을 바이트
그대로 되돌린다. **rcm 이 설치한 sshd 에만** 설정을 쓴다 — 사람이 켜 둔 것은 건드리지 않는다
(WM156 · WM179). 설치 기록은 기능 설치 **앞에** 적는다(WM166).

`Include rcm.conf` 는 상대 경로다 — `%ProgramData%\\ssh` 가 기준이고 이 PC 에서 잰 것(§13.1)은 이
꼴만 읽힌다. 드라이브 글자를 붙이거나 `__PROGRAMDATA__` 를 쓰면 줄이 무시된다.

세계가 해야 하는 것: `feature()`(`present` · `absent` · None=읽지 못함), `install_feature()`,
`service_start()` · `service_stop()` · `service_restart()` · `service_auto()`, `read(name)` ·
`write(name, bytes)` · `delete(name)`(`name` 은 `sshd_config` · `sshd_config_default` · `rcm.conf`),
`effective(user)`(`sshd -T` 의 소문자 낱말 → 값), `narrow_firewall()`(`OpenSSH-Server-In-TCP` 의
프로필을 Private · Domain 으로, 규칙이 없으면 False).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

CONF = "rcm.conf"
CONF_TEXT = "PasswordAuthentication no\nKbdInteractiveAuthentication no\n"
INCLUDE_LINE = "Include rcm.conf"
WANTED = (
    ("passwordauthentication", "no"),
    ("kbdinteractiveauthentication", "no"),
    ("pubkeyauthentication", "yes"),
)
_INCLUDE = re.compile(r"(?mi)^[ \t]*Include[ \t]+rcm\.conf[ \t]*\r?$")
_STATES = ("installing", "installed")
_BEFORE = ("absent", "present")


def record_problem(item: Any) -> str | None:
    """`installed.json` 의 `ssh.sshd` 한 줄 — 꼴이 틀리면 까닭."""
    if not isinstance(item, dict):
        return "sshd is not an object"
    if item.get("state") not in _STATES:
        return f"sshd.state is not one of {', '.join(_STATES)}"
    if item.get("before") not in _BEFORE:
        return f"sshd.before is not one of {', '.join(_BEFORE)}"
    return None


def rcm_installed(record: dict[str, Any] | None) -> bool:
    """rcm 이 sshd 를 깔고 끝냈다 — `-Uninstall` 이 「OpenSSH 서버도 지울까요」를 묻는
    조건(WM100)."""
    return (
        record is not None
        and record.get("state") == "installed"
        and record.get("before") == "absent"
    )


@dataclass
class Record:
    """`installed.json` 의 `sshd` 구역을 읽고 쓰는 손잡이."""

    get: Callable[[], dict[str, Any] | None]
    put: Callable[[dict[str, Any]], None]


@dataclass
class Result:
    ok: bool = True
    lines: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    wrote: bool = False
    """이번 실행이 `rcm.conf` · `Include` 를 썼다"""
    foreign: bool = False
    """사람의 sshd 다 — 설정을 쓰지 않았다"""
    removed: bool = False
    """`remove` 가 기능까지 지웠다 — 기록을 지울 때다"""


_MATCH = re.compile(r"(?mi)^[ \t]*Match[ \t]")


def _global_part(text: str) -> int:
    """첫 `Match` 줄이 시작하는 자리 — 그 앞이 전역 구역이다. `Match` 블록 안의 `Include` 는
    블록의 조건이 붙어 전역 설정이 아니다."""
    found = _MATCH.search(text)
    return found.start() if found else len(text)


def with_include(text: str) -> str:
    """`Include rcm.conf` 한 줄을 맨 위에 둔다. **전역 구역에** 이미 있으면 그대로다(`Match` 블록
    안의 것은 세지 않는다). 줄바꿈은 파일의 것을 따른다."""
    if _INCLUDE.search(text[: _global_part(text)]):
        return text
    eol = "\r\n" if "\r\n" in text else "\n"
    return INCLUDE_LINE + eol + text


def _decode(raw: bytes | None) -> str:
    return "" if raw is None else raw.decode("utf-8-sig")


def run(world: Any, record: Record, user: str) -> Result:
    """sshd 를 설치하고 키 전용으로 설정한다. `user` 는 `sshd -T` 가 보는 계정이다."""
    res = Result()
    rec = record.get()
    state = world.feature()
    if state is None:
        res.ok = False
        res.lines.append("cannot tell whether the OpenSSH server is installed")
        return res
    mine = rec is not None and rec.get("before") == "absent"
    if rec is None and state == "present":  # mutcheck: win-sshd-no-record-present-taken
        res.foreign = True  # 사람의 sshd — 설정은 건드리지 않는다
        res.lines.append(
            "the OpenSSH server was not installed by rcm (nothing in the record says so); "
            "its settings were left as they are"
        )
        return res
    if rec is not None and rec.get("before") == "present":  # mutcheck: win-sshd-prior-state-ignored
        res.foreign = True
        res.lines.append(
            "the OpenSSH server was there before rcm; its settings were left as they are"
        )
        return res
    if rec is None:
        record.put({"state": "installing", "before": "absent"})  # 기능 설치 앞에 적는다
        res.changed.append("recorded that rcm is installing the OpenSSH server")
        rec = {"state": "installing", "before": "absent"}
    assert mine or rec.get("before") == "absent"
    saved: tuple[bytes | None, bytes | None] | None = None
    try:
        if state == "absent":
            world.install_feature()
            res.changed.append("installed the OpenSSH server feature")
            res.lines.append("installed the OpenSSH server feature")
        # 규칙을 좁히는 것이 어떤 시작보다 먼저다 — 처음 한 번 띄울 때도 개인 · 도메인 망뿐이다(D1)
        if not _narrow(world, res):
            return _fail_safe(world, saved, res)
        # 처음 띄우기 전에 설정과 키 전용 정책을 놓는다 — 서비스를 한 번 띄워 설정이 생기게 하지
        # 않는다(그 사이 비밀번호를 받는 수신기가 열린다, R6)
        if world.read("sshd_config") is None:
            default = world.read("sshd_config_default")
            if default is None:
                raise OSError("sshd has no settings file and no default to copy")
            world.write("sshd_config", default)
            res.changed.append("copied the default sshd_config")
        saved = (world.read("sshd_config"), world.read(CONF))
        _write_conf(world, saved[0], res)
        res.wrote = True
        world.generate_host_keys()  # `sshd -T` 는 호스트 키가 있어야 돈다 — 서비스를 띄우지 않고 만든다
        res.changed.append("made sure sshd has its host keys")
        if not _verify(world, user, res):  # 키 전용이라고 확인되기 전에는 띄우지 않는다
            return _fail_safe(world, saved, res)
        world.service_restart()
        world.service_auto()
        res.changed.append("restarted sshd and set it to start automatically")
    except OSError as e:
        res.lines.append(f"cannot set up the OpenSSH server ({e.strerror or e})")
        return _fail_safe(world, saved, res)
    record.put({"state": "installed", "before": "absent"})
    res.changed.append("recorded the OpenSSH server as installed by rcm")
    return res


def _narrow(world: Any, res: Result) -> bool:
    """규칙을 개인 · 도메인으로 좁히고 **바꾼 뒤의 범주를 읽어** 확인한다. 규칙이 없거나 확인할 수
    없으면 실패다 — 노출이 어디까지인지 보장할 수 없는 채로 띄우지 않는다(R6)."""
    if not world.narrow_firewall():
        res.lines.append(
            "the firewall rule OpenSSH-Server-In-TCP was not found, so rcm cannot limit who can "
            "reach sshd; sshd was not started"
        )
        return False
    seen = world.firewall_profile()
    if _profiles(seen) != {"private", "domain"}:
        res.lines.append(
            "the firewall rule OpenSSH-Server-In-TCP is not limited to Private and Domain "
            f"networks after narrowing it (it reads {seen or 'unreadable'}); sshd was not started"
        )
        return False
    res.changed.append("narrowed the rule OpenSSH-Server-In-TCP to Private and Domain")
    return True


def _profiles(text: str | None) -> set[str]:
    return {p.strip().lower() for p in (text or "").split(",") if p.strip()}


def _fail_safe(world: Any, saved: tuple[bytes | None, bytes | None] | None, res: Result) -> Result:
    """어느 확인이 실패했거나 오류가 났다 — 설정 파일을 되돌리고 서비스를 멈춘다. 자동 시작으로
    바꾸지 않았으므로 처음 상태(수동)로 남는다(D1 · P-b)."""
    res.ok = False
    res.wrote = False
    if saved is not None:
        config, conf = saved
        try:
            if config is not None:
                world.write("sshd_config", config)
            if conf is None:
                world.delete(CONF)
            else:
                world.write(CONF, conf)
            res.changed.append("put sshd_config and rcm.conf back as they were")
        except OSError:
            res.lines.append("sshd_config and rcm.conf could not be put back; check them by hand")
    try:
        world.service_stop()
        res.changed.append("stopped sshd")
    except OSError:
        res.lines.append("sshd could not be stopped; stop it by hand (Stop-Service sshd)")
    return res


def _write_conf(world: Any, config: bytes | None, res: Result) -> None:
    text = _decode(config)
    world.write(CONF, CONF_TEXT.encode("utf-8"))
    res.changed.append(f"wrote {CONF}")
    updated = with_include(text)
    if updated != text:
        world.write("sshd_config", updated.encode("utf-8"))
        res.changed.append("put the Include line into sshd_config")


def _verify(world: Any, user: str, res: Result) -> bool:
    got = world.effective(user)
    wrong = [f"{k} {got.get(k, '?')}" for k, v in WANTED if got.get(k) != v]
    if wrong:
        res.lines.append(
            "sshd does not take the key-only settings (" + ", ".join(wrong) + "); "
            "the settings files were put back as they were"
        )
        return False
    res.lines.append("sshd takes keys only: passwords and keyboard-interactive are off")
    return True


def without_include(text: str) -> str:
    """`Include rcm.conf` 줄을 뺀다. 다른 줄은 바이트 그대로다."""
    return _drop(text)


def _drop(text: str) -> str:
    """전역 구역의 `Include rcm.conf` 만 뺀다 — `Match` 블록 안의 것은 사람의 줄이다."""
    cut = _global_part(text)
    lines = text[:cut].splitlines(keepends=True)
    kept = "".join(ln for ln in lines if not _INCLUDE.match(ln.rstrip("\r\n")))
    return kept + text[cut:]


def remove(world: Any, record: Record) -> Result:
    """`-Uninstall` 이 「OpenSSH 서버도 지울까요」에 예라고 했을 때(WM100). rcm 이 깐 sshd 만
    지운다 — 사람의 것은 건드리지 않는다. `rcm.conf` 와 `Include` 줄을 먼저 치우고 서비스를
    멈춘 뒤 기능을 지운다. 기록은 부르는 쪽이 `res.removed` 를 보고 지운다."""
    res = Result()
    if not rcm_installed(record.get()):
        res.lines.append("the OpenSSH server was not installed by rcm; it was left as it is")
        return res
    try:
        world.service_stop()  # 정책을 치우기 전에 멈춘다 — 풀린 설정으로 도는 때가 없다
        res.changed.append("stopped sshd")
        config = world.read("sshd_config")
        if config is not None:
            text = _decode(config)
            if without_include(text) != text:
                world.write("sshd_config", without_include(text).encode("utf-8"))
                res.changed.append("took the Include line out of sshd_config")
        conf = world.read(CONF)
        if conf == CONF_TEXT.encode("utf-8"):  # rcm 이 만든 그대로일 때만 지운다
            world.delete(CONF)
            res.changed.append(f"deleted {CONF}")
        elif conf is not None:
            res.lines.append(f"{CONF} was changed since rcm wrote it; it was left in place")
        world.remove_feature()
        res.changed.append("removed the OpenSSH server feature")
    except OSError as e:
        res.ok = False
        res.lines.append(f"cannot remove the OpenSSH server ({e.strerror or e})")
        return res
    res.removed = True
    res.lines.append("removed the OpenSSH server that rcm had installed")
    return res
