"""승격된 단계 — 작업 등록 · 방화벽 · 망 범주 · 되돌리기(M17 §4.5, 결정 755 · 756 · 778 · 784).

`rcm setup` 은 관리자 권한이 필요한 일을 **한 번의 승인(UAC)** 으로 모아 한다. 승격 없는
쪽(`launch`)이 요청 하나를 `python -I -S -B -X utf8 -c <부트스트랩> <요청>` 으로 넘기고,
승격된 쪽(`main`)이 `run` 으로 일하고 요약(`last-elevated.json`)을 남긴다. 승격 없는 쪽은
그 요약을 실행 id 로 맞춰 읽는다.

순서(RD11): `revert-wanted` 되돌리기 → 작업 → 방화벽 → 망 범주 → (PR9: sshd · 관리자 키). 처음
실패에서 멈추고, 한 일과 못 한 일을 요약에 적고 종료 1 이다. 다시 실행하면 이미 된 일은
건너뛴다(WM154).

**승격된 쪽이 믿는 것은 `%ProgramData%\\rcm\\installed.json` 뿐이다**(WM138).
`%LOCALAPPDATA%` 아래의
`revert-wanted` 는 「되돌릴 것이 있다」는 힌트이고 내용을 읽지 않는다. 요청은 값이 아니라 데이터다 —
꼴을 검사하고(WM170), 이름은 `installed.rule_problem` 을 통과해야 하며, 망 프로필은 이름이 아니라
GUID 로 다시 찾는다(WM140). 승격된 프로그램이 사용자가 쓸 수 있는 venv 의 코드라는 점은 §9 가
받아들인 범위다(같은 사용자의 악성 프로그램은 그 venv 도 바꾼다).
"""

from __future__ import annotations

import base64
import binascii
import dataclasses
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

from . import installed, winapi, winnet
from .core import setup as core

#: 명령 줄에 실을 수 있는 글자 수(ShellExecute 는 32766 자까지)
REQUEST_LIMIT = 30000
RUN_ID = re.compile(r"[0-9a-f]{32}")
_SID = re.compile(r"S-1-\d+(?:-\d+)+")
_LABEL = re.compile(r"[A-Za-z0-9._-]{1,80}")
_ACCOUNT = re.compile(r"[^\\/\s\x00-\x1f]+\\[^\\/\s\x00-\x1f]+")
_ROLES = ("server", "worker")
_MODES = ("setup", "revert")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
#: 작업이 돌릴 프로그램 — 드라이브 글자가 있는 로컬 경로의 `python.exe` · `pythonw.exe` 뿐이다.
#: UNC(`\\서버\공유`)와 `\\?\` 꼴은 맞지 않는다
_PYTHON = re.compile(r'[A-Za-z]:\\(?:[^\\/:*?"<>|\x00-\x1f]+\\)*pythonw?\.exe', re.IGNORECASE)
_CONFIG = re.compile(r"[A-Za-z]:[\\/]")
_DIGEST = re.compile(r"[0-9a-f]{64}")
#: 승격된 쪽이 사용자에게 보이는 글자 하나의 길이 상한
_TEXT = 256
FIREWALL_MDNS = ("rcm-mdns", "rcm mdns", "UDP", winnet.MDNS_PORT)
WORKER_ACCOUNT_LINE = (
    "run this from the account that runs the rcm worker; the record names another account"
)
NO_RECORD_LINE = (
    "run the Windows installer first: nothing records which account runs the rcm worker"
)


class BadRequest(Exception):
    """요청 글을 읽을 수 없다."""


# ── 요청 ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TaskSpec:
    """등록할 부팅 작업 하나. `user` 는 SID 이거나 `DOMAIN\\이름` 이다."""

    label: str
    role: str
    user: str
    command: str
    arguments: tuple[str, ...]
    replace: bool = False
    """설치기만 켠다: 같은 프로그램의 rcm 작업이 인자만 다르면 바꾼다(RC15)."""


@dataclass(frozen=True)
class NetworkChange:
    """바꿔 달라고 요청받은 망 하나. 질문할 때 본 GUID 와 이름이다 — 바꿀 때 다시 읽어 맞춰 본다."""

    guid: str
    name: str
    before: str = "Public"


@dataclass(frozen=True)
class Request:
    run_id: str
    user_sid: str
    tasks: tuple[TaskSpec, ...] = ()
    port: int | None = None
    network: tuple[NetworkChange, ...] = ()
    revert: bool = False
    mode: str = "setup"
    keep: tuple[str, ...] = ()
    """되돌릴 때 Private 로 남겨 달라고 한 망의 GUID(S5). 되돌리기가 건너뛰고 기록을 둔다."""
    digest: str = ""
    """승인 때 본 이 꾸러미 파일의 SHA-256(`package_digest`). 승격된 쪽이 자기 것과 견준다."""


@dataclass
class Outcome:
    """끝난 결과. `lines` 는 사람에게 보일 줄 전부, `done` · `failed` · `not_done` 은 요약의 한 일 ·
    못 한 일 · 시도하지 못한 일이다."""

    code: int
    lines: list[str] = field(default_factory=list)
    done: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    refused: bool = False
    unknown: bool = False
    """승격된 단계가 돌았는지 몰라 결과를 모른다 — 아무것도 안 바뀌었다고 말할 수 없다(F1)."""
    not_done: list[str] = field(default_factory=list)
    finished: list[str] = field(default_factory=list)
    """끝까지 한 단계의 이름(`the revert` …). 되돌리기가 끝났으면 뒤 단계가 실패해도 그 경고를
    말한다(R2-6)."""
    unknown_steps: list[str] = field(default_factory=list)
    """결과를 모르는 단계의 이름 — 바뀌었을 수도 있다. 하나라도 있으면 `unknown` 이고 기록 · 파일을
    그대로 둔다(R4 세 상태: 바뀌지 않음이 확인됨 · 됨이 확인됨 · 모름)."""
    tasks: dict[str, str] = field(default_factory=dict)
    """작업 이름 → `running`(상태를 읽어 돌고 있음을 봤다) · `start-requested`(시작을 요청했으나
    확인 못 함) · `registered`(등록만 됐다)."""
    unwritten: bool = False
    """요약을 쓰지 못했다 — 기록을 믿을 수 없어 거절했고 아무것도 바꾸지 않았다(M13)."""


def encode(req: Request) -> str:
    """명령 줄에 실을 글. URL 안전 base64(패딩 없음)이라 따옴표 · 공백이 없다."""
    doc = {
        "v": 1,
        "run_id": req.run_id,
        "user_sid": req.user_sid,
        "mode": req.mode,
        "revert": req.revert,
        "keep": list(req.keep),
        "digest": req.digest,
        "port": req.port,
        "tasks": [
            {
                "label": t.label,
                "role": t.role,
                "user": t.user,
                "command": t.command,
                "arguments": list(t.arguments),
                "replace": t.replace,
            }
            for t in req.tasks
        ],
        "network": [{"guid": n.guid, "name": n.name, "before": n.before} for n in req.network],
    }
    raw = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode(text: str) -> Request:
    """`encode` 의 글을 읽는다. 꼴이 맞지 않으면 `BadRequest` — 값의 옳고 그름은 `problem` 이
    본다."""
    try:
        if re.fullmatch(r"[A-Za-z0-9_-]+", text) is None:
            raise ValueError("not base64")
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        doc = json.loads(raw.decode("utf-8"))
        if not isinstance(doc, dict) or doc.get("v") != 1:
            raise ValueError("not a version 1 request")
        tasks = tuple(
            TaskSpec(
                label=t["label"],
                role=t["role"],
                user=t["user"],
                command=t["command"],
                arguments=tuple(t["arguments"]),
                replace=t.get("replace", False),
            )
            for t in doc["tasks"]
        )
        network = tuple(
            NetworkChange(guid=n["guid"], name=n["name"], before=n["before"])
            for n in doc["network"]
        )
        return Request(
            run_id=doc["run_id"],
            user_sid=doc["user_sid"],
            tasks=tasks,
            port=doc["port"],
            network=network,
            revert=doc["revert"],
            mode=doc["mode"],
            keep=tuple(doc.get("keep", ())),
            digest=doc.get("digest", ""),
        )
    except (ValueError, KeyError, TypeError, binascii.Error) as e:
        raise BadRequest(f"the request cannot be read ({type(e).__name__})") from None


def _plain(value: object, what: str, *, limit: int = _TEXT) -> str | None:
    if not isinstance(value, str) or not value or len(value) > limit or _CONTROL.search(value):
        return f"{what} is not plain text"
    return None


def problem(req: object) -> str | None:
    """요청의 꼴이 맞지 않는 까닭 한 줄(WM170). 아무것도 하기 전에 본다."""
    if not isinstance(req, Request):
        return "it is not a request"
    if not isinstance(req.run_id, str) or RUN_ID.fullmatch(req.run_id) is None:
        return "the run id is not 32 hex digits"
    if req.mode not in _MODES:
        return f"the mode {req.mode!r} is not setup or revert"
    if not isinstance(req.revert, bool):
        return "revert is not true or false"
    sid = req.user_sid
    if not isinstance(sid, str) or (
        _SID.fullmatch(sid) is None and not (req.mode == "revert" and sid == "")
    ):
        return "the account SID is not of the form S-1-…"
    if req.port is not None and (
        isinstance(req.port, bool) or not isinstance(req.port, int) or not 1 <= req.port <= 65535
    ):
        return "the port is not a number from 1 to 65535"
    if req.mode == "revert" and (req.tasks or req.port is not None or req.network):
        return "a revert asks for nothing else"
    if not isinstance(req.tasks, tuple) or not isinstance(req.network, tuple):
        return "tasks and networks are not lists"
    if not isinstance(req.keep, tuple) or any(
        not isinstance(g, str) or installed.guid_problem(g) is not None for g in req.keep
    ):
        return "a network to keep is not a GUID"
    if req.keep and not (req.revert or req.mode == "revert"):
        return "networks to keep are given but nothing is reverted"
    if not isinstance(req.digest, str) or (req.digest and _DIGEST.fullmatch(req.digest) is None):
        return "the files digest is not a SHA-256"
    labels = [t.label for t in req.tasks if isinstance(t, TaskSpec)]
    if len(set(labels)) != len(req.tasks):
        return "a task label is given twice"
    for t in req.tasks:
        if why := _task_problem(t):
            return why
    for n in req.network:
        if not isinstance(n, NetworkChange):
            return "a network is not a network"
        if installed.guid_problem(n.guid) is not None:
            return installed.guid_problem(n.guid)
        if why := _plain(n.name, "the network name"):
            return why
        if n.before != "Public":
            return "only a Public network is changed"
    return None


def _absolute_config(path: str) -> bool:
    """드라이브 글자가 있는 경로."""
    return _CONFIG.match(path) is not None


def _is_keeper_line(arguments: tuple[str, ...], role: str) -> bool:
    """인자가 정확히 `keeper_arguments(<절대 경로 설정>, 역할)` 이다 — 작업은 지킴이만 돌린다."""
    config = arguments[-1] if arguments else ""
    wanted = "serve" if role == "server" else "worker"
    return _absolute_config(config) and list(arguments) == core.keeper_arguments(config, wanted)


def _task_problem(t: object) -> str | None:
    if not isinstance(t, TaskSpec):
        return "a task is not a task"
    if not isinstance(t.label, str) or _LABEL.fullmatch(t.label) is None:
        return f"the task label {t.label!r} is not a plain name"
    if t.role not in _ROLES:
        return f"the task role {t.role!r} is not server or worker"
    if not isinstance(t.user, str) or not (_SID.fullmatch(t.user) or _ACCOUNT.fullmatch(t.user)):
        return "the task account is neither a SID nor DOMAIN\\name"
    if not isinstance(t.command, str) or _PYTHON.fullmatch(t.command) is None:
        return "the task program is not python.exe or pythonw.exe on a local drive"
    if not isinstance(t.replace, bool):
        return "the task replace flag is not true or false"
    if not isinstance(t.arguments, tuple) or not all(
        isinstance(a, str) and len(a) <= 2000 for a in t.arguments
    ):
        return "the task arguments are not a list of text"
    if not _is_keeper_line(t.arguments, t.role):
        return "the task arguments are not the rcm keeper's with an absolute config path"
    try:
        core.task_xml(
            command=t.command, arguments=t.arguments, user=t.user, label=t.label, role=t.role
        )
    except ValueError as e:
        return f"the task cannot be written: {e}"
    return None


# ── 일 ───────────────────────────────────────────────────────────────────────


class _Stop(Exception):
    """이 단계에서 멈춘다. 첫 글은 못 한 일, 나머지는 덧붙일 줄."""

    def __init__(self, text: str, *lines: str) -> None:
        super().__init__(text)
        self.text, self.lines = text, lines


def _clean(text: object) -> str:
    """사용자에게 보일 글에서 제어 문자를 뺀다. 망 이름은 남이 정한 글자다."""
    return _CONTROL.sub("?", str(text))


def _same_sid(a: object, b: object) -> bool:
    return isinstance(a, str) and isinstance(b, str) and a.casefold() == b.casefold()


def _section(doc: Mapping[str, Any], name: str, key: str) -> list[Any]:
    part = doc.get(name)
    items = part.get(key) if isinstance(part, dict) else None
    return list(items) if isinstance(items, list) else []


def _remove_entry(doc: dict[str, Any], name: str, key: str, entry: Any) -> None:
    part = doc.get(name)
    items = part.get(key) if isinstance(part, dict) else None
    if not isinstance(items, list):
        return
    if entry in items:
        items.remove(entry)
    if not items:
        del part[key]
    if not part:
        del doc[name]


def _upsert(doc: dict[str, Any], name: str, key: str, entry: dict[str, Any], by: str) -> None:
    part = doc.setdefault(name, {})
    if not isinstance(part, dict):
        part = doc[name] = {}
    items = part.setdefault(key, [])
    if not isinstance(items, list):
        items = part[key] = []
    items[:] = [e for e in items if not (isinstance(e, dict) and e.get(by) == entry[by])]
    items.append(entry)


def _rule_wants(name: str) -> dict[str, str]:
    port = installed.tcp_port(name)
    return {
        "direction": "Inbound",
        "action": "Allow",
        "protocol": "TCP" if port else "UDP",
        "local_port": str(port or winnet.MDNS_PORT),
        "display": f"rcm {port}" if port else "rcm mdns",
        "program": "Any",
    }


_PROFILE_BITS = {"domain": 1, "private": 2, "public": 4}
#: rcm 이 만드는 규칙이 걸리는 프로필 — Domain + Private
_PROFILES_MADE = 3


def _profile_bits(text: object) -> int | None:
    """PowerShell 이 쓴 `Profile`(`Domain, Private` · `Any` · 숫자)을 비트로. 모르면 None."""
    words = [w for w in re.split(r"[,\s]+", str(text).strip().casefold()) if w]
    if len(words) == 1 and words[0].isdigit():
        return int(words[0])
    bits = 0
    for word in words:
        if word not in _PROFILE_BITS:
            return None
        bits |= _PROFILE_BITS[word]
    return bits or None


def rule_differences(name: str, rule: Mapping[str, Any]) -> list[str]:
    """읽은 규칙이 rcm 이 만든 모양과 다른 점. 비면 rcm 이 만든 규칙이다(WM139). 프로필은 정확히
    Private 와 Domain 이고(`Any` · Public 이 낀 규칙은 아니다) 켜져 있어야 한다(S8)."""
    found = [
        key
        for key, want in _rule_wants(name).items()
        if str(rule.get(key, "")).casefold() != want.casefold()
    ]
    profile = _profile_bits(rule.get("profile", ""))
    if profile != _PROFILES_MADE:  # mutcheck: win-rule-any-profile-in-place
        found.append("profile")
    if str(rule.get("enabled", "")).strip().casefold() != "true":
        found.append("enabled")
    return found


def task_differences(
    found: core.TaskFacts, wanted: core.TaskFacts, account_sid: Callable[[str], str]
) -> list[str]:
    """등록된 작업과 등록하려는 작업의 다른 점(`account` · `logon` · `rights` · `program`). 비면
    같은 작업이다. 스케줄러는 계정을 이름으로 답할 수 있어 SID 로 풀어 견준다. 못 풀면 다른
    계정이다. `program` 은 프로그램 경로와 인자를 함께 본다."""

    def sid_of(user: str) -> str:
        if _SID.fullmatch(user):
            return user
        try:
            return account_sid(user)
        except OSError:
            return ""

    words = []
    if not found.user or not _same_sid(sid_of(found.user), sid_of(wanted.user)):
        words.append("account")
    if found.logon.casefold() != wanted.logon.casefold():
        words.append("logon")
    if found.run_level.casefold() != wanted.run_level.casefold():
        words.append("rights")
    line = [(f.command.strip(), *(a.strip() for a in f.arguments)) for f in (found, wanted)]
    if [w.casefold() for w in line[0]] != [w.casefold() for w in line[1]]:
        words.append("program")
    return words


class _Run:
    def __init__(self, req: Request, world: Any, store: installed.Store, out: Outcome) -> None:
        self.req, self.world, self.store, self.out = req, world, store, out
        #: 아직 시작하지 않은 단계의 이름 — 멈추면 요약의 「하지 못한 일」이 된다(F7)
        self.pending: list[str] = []

    # 말하기

    def say(self, text: str) -> None:
        self.out.lines.append(_clean(text))

    def soft(self, text: str) -> None:
        """실패로 세지만 멈추지 않는다 — 뒤의 단계는 계속한다."""
        self.out.failed.append(_clean(text))
        self.out.lines.append(_clean(text))

    def did(self, text: str) -> None:
        self.out.done.append(_clean(text))
        self.out.lines.append(_clean(text))

    def stop(self, text: str, *lines: str) -> NoReturn:
        raise _Stop(text, *lines)

    def read(self, call: Callable[[], Any], what: str) -> Any:
        try:
            return call()
        except OSError as e:
            self.stop(f"{what} ({e.strerror or e})")

    # 순서

    def steps(self) -> list[tuple[str, Callable[[], None]]]:
        req = self.req
        found: list[tuple[str, Callable[[], None]]] = []
        if req.mode == "revert" or req.revert:
            found.append(("the revert", self.revert))
        if req.mode == "revert":
            return found
        for spec in req.tasks:
            found.append((f"the task {spec.label}", lambda spec=spec: self.task(spec)))
        if req.port is not None:
            port = req.port
            found.append(("the firewall rules", lambda: self.firewall(port)))
        if req.network:
            found.append(("the network category", self.network))
        return found

    def go(self) -> None:
        todo = self.steps()
        self.pending = [name for name, _ in todo]
        self.account()
        for name, call in todo:
            self.pending.pop(0)
            call()
            self.out.finished.append(name)

    # 계정(WM178)

    def account(self) -> None:
        req, token = self.req, self.read(self.world.token_sid, "cannot read this account")
        if req.mode == "revert":
            recorded = self.store.snapshot().get("worker_sid")
            if not isinstance(recorded, str) or not recorded:
                self.stop(NO_RECORD_LINE)
            if not _same_sid(recorded, token):  # mutcheck: win-different-admin-accepted
                self.stop(WORKER_ACCOUNT_LINE)
            return

        def claim(doc: dict[str, Any]) -> None:
            recorded = doc.get("worker_sid")
            if recorded is None:
                doc["worker_sid"] = req.user_sid
            elif not _same_sid(recorded, req.user_sid):
                raise _Stop(WORKER_ACCOUNT_LINE)
            elif req.revert and not _same_sid(recorded, token):
                raise _Stop(WORKER_ACCOUNT_LINE)

        self.store.update(claim)

    # 되돌리기(WM126 · WM128 · WM138 · WM139)

    def revert(self) -> None:
        doc = self.store.snapshot()  # mutcheck: win-elevated-trusts-user-state
        for entry in _section(doc, "firewall", "rules"):
            self.unmake(entry)
        for entry in _section(doc, "network", "profiles"):
            self.unchange(entry)

    def drop(self, name: str, key: str, entry: Any) -> None:
        self.store.update(lambda d: _remove_entry(d, name, key, entry))

    def unmake(self, entry: Any) -> None:
        """기록된 규칙 하나를 지운다 — 기록이 이름을 대고, 이름이 맞고, 그 이름의 규칙이 rcm 이 만든
        모양일 때만."""
        name = entry.get("name") if isinstance(entry, dict) else None
        why = installed.rule_problem(name)  # mutcheck: win-firewall-name-not-validated
        if why is not None:
            self.say(f"{why}; it was left alone and dropped from the record")
            self.drop("firewall", "rules", entry)
            return
        rule = self.read(lambda: self.world.firewall_rule(name), f"cannot read rule {name}")
        if rule is None:
            self.say(f"firewall rule {name} is already gone")
            self.drop("firewall", "rules", entry)
            return
        wrong = rule_differences(name, rule)
        if wrong:
            self.say(
                f"firewall rule {name} is not the one rcm made ({', '.join(wrong)} differ); "
                "it was left alone and dropped from the record"
            )
            self.drop("firewall", "rules", entry)
            return
        self.read(lambda: self.world.firewall_remove(name), f"cannot remove rule {name}")
        if self.read(lambda: self.world.firewall_rule(name), f"cannot read rule {name}"):
            self.stop(f"firewall rule {name} is still there after it was removed")
        self.did(f"removed firewall rule {name}")
        self.drop("firewall", "rules", entry)

    def unchange(self, entry: Any) -> None:
        """기록된 망 하나를 되돌린다 — 같은 GUID · 이름이고 범주가 우리가 바꾼 값 그대로일 때만."""
        item = entry if isinstance(entry, dict) else {}
        guid, name, before, after = (item.get(k) for k in ("guid", "name", "before", "after"))
        if (
            installed.guid_problem(guid) is not None
            or not isinstance(name, str)
            or before not in winnet.CATEGORIES
            or after not in winnet.CATEGORIES
            or item.get("state") not in ("changed", "intent")
        ):
            self.say("a recorded network is not of the known form; it was dropped from the record")
            self.drop("network", "profiles", entry)
            return
        if item["state"] == "intent":  # 바꾸려다 만 기록 — 바뀌었는지 모른다. 되돌리지 않는다(S9)
            self.say(
                f"a network change that never finished ({_clean(name)}) is not reverted; it was "
                "dropped from the record"
            )
            self.drop("network", "profiles", entry)
            return
        if guid.casefold() in {g.casefold() for g in self.req.keep}:  # mutcheck: win-keep-ignored
            self.say(
                f"network {_clean(name)} stays Private (kept); its record was kept"  # mutcheck: win-kept-line-claims-request  # noqa: E501
            )
            return
        found = [p for p in self.profiles() if p["guid"].casefold() == guid.casefold()]
        if len(found) != 1:  # 연결돼 있지 않다 — 기록을 두고 실패로 말한다. 붙은 뒤 다시 한다(F3)
            why = "not connected now" if not found else "listed more than once now"
            self.soft(  # mutcheck: win-not-connected-network-succeeds
                f"network {_clean(name)} {guid} not reverted: {why}; connect to it and run "
                "`rcm setup --revert-network` again"
            )
            return  # mutcheck: win-not-connected-network-forgotten
        if found[0]["category"] != after:  # mutcheck: win-renamed-network-checked-first
            self.say(f"network {_clean(name)} is no longer {after}; it was left as it is")
            self.drop("network", "profiles", entry)
            return
        if found[0]["name"] != name:  # 같은 어댑터에 다른 망 — 연결 안 된 것과 같이 센다(R2-2)
            self.soft(
                f"network {_clean(name)} {guid} not reverted: the adapter is on "
                f"{_clean(found[0]['name'])} now; connect to the recorded network and run "
                "`rcm setup --revert-network` again"
            )
            return  # mutcheck: win-renamed-network-forgotten
        index = found[0]["index"]
        self.read(lambda: self.world.set_category(index, before), "cannot set the category")
        self.did(f"network {_clean(name)} is {before} again")
        self.drop("network", "profiles", entry)

    def profiles(self) -> list[dict]:
        return self.read(self.world.profiles, "cannot read the network profiles")

    # 작업(WM42)

    def task(self, spec: TaskSpec) -> None:
        label, user = spec.label, spec.user
        if not _same_sid(self.sid_of(user), self.req.user_sid):
            self.stop(f"the task {label} is for another account than this setup runs for")
        wanted = core.TaskFacts(
            user=user,
            logon="S4U",
            run_level="LeastPrivilege",
            command=spec.command,
            arguments=spec.arguments,
        )
        raw = self.read(lambda: self.world.task_xml(label), f"cannot read the task {label}")
        found = None
        if raw is not None:
            try:
                found = core.task_facts(raw)
            except ValueError:
                found = core.TaskFacts("", "", "", "", ())
        words = self.differences(found, wanted) if found is not None else []
        if found is not None and not words:
            self.say(f"the task {label} is already registered")
            return
        if found is not None and spec.replace and self.is_our_keeper(found, wanted, words):
            self.say(f"the task {label} is rcm's own and only its arguments differ; replacing it")
        elif found is not None:  # mutcheck: win-task-overwrites-foreign
            by_hand = (
                f"schtasks /End /TN {label}",
                f"schtasks /Delete /TN {label}",
            )
            self.stop(
                f"the task {label} is not the one this setup registers ({', '.join(words)} "
                "differ); it was not changed",
                "If you do not need that task, type these in an administrator's PowerShell, then "
                "run the setup again (the first line ends the program and its jobs):",
                *(f"  {line}" for line in by_hand),
            )
        xml = core.task_xml(
            command=spec.command,
            arguments=spec.arguments,
            user=user,
            label=label,
            role=spec.role,
        )
        replace = found is not None
        self.read(
            lambda: self.world.task_create(label, xml, replace),
            f"cannot register the task {label}",
        )
        back = self.read(lambda: self.world.task_xml(label), f"cannot read the task {label}")
        try:
            facts = core.task_facts(back) if back is not None else None
        except ValueError:
            facts = None
        if facts is None or self.differences(facts, wanted):
            self.stop(f"the task {label} was registered but what was read back is wrong")
        self.did(f"registered the task {label}")
        if self.world.task_run(label):
            self.say(f"the task {label} was started")
        else:
            self.say(f"the task {label} could not be started now; it starts at the next boot")

    @staticmethod
    def is_our_keeper(found: core.TaskFacts, wanted: core.TaskFacts, words: list[str]) -> bool:
        """같은 프로그램 · 같은 계정의 rcm 열쇠지기 작업이고 인자만 다르다."""
        head = ("-m", core.KEEPER_MODULE)
        return (
            words == ["program"]
            and found.command.strip().casefold() == wanted.command.strip().casefold()
            and found.arguments[:2] == head
            and wanted.arguments[:2] == head
        )

    def sid_of(self, user: str) -> str:
        if _SID.fullmatch(user):
            return user
        try:
            return self.world.account_sid(user)
        except OSError:
            return ""

    def differences(self, found: core.TaskFacts, wanted: core.TaskFacts) -> list[str]:
        return task_differences(found, wanted, self.world.account_sid)

    # 방화벽(WM43 · WM108 · WM127 · WM153)

    def firewall(self, port: int) -> None:
        tcp = (f"rcm-tcp-{port}", f"rcm {port}", "TCP", port)
        for entry in _section(self.store.snapshot(), "firewall", "rules"):
            name = entry.get("name") if isinstance(entry, dict) else None
            # 포트가 바뀌면 기록된 옛 규칙 하나만 지운다. 표시 이름이 같은 남의 규칙은 둔다
            if isinstance(name, str) and installed.tcp_port(name) not in (None, port):
                self.unmake(entry)  # mutcheck: win-firewall-removes-unrecorded-rule
        for name, display, protocol, number in (tcp, FIREWALL_MDNS):
            self.make(name, display, protocol, number)

    def make(self, name: str, display: str, protocol: str, port: int) -> None:
        recorded = [e for e in _section(self.store.snapshot(), "firewall", "rules")]
        entry = next((e for e in recorded if isinstance(e, dict) and e.get("name") == name), {})
        if entry.get("state") == "created":
            rule = self.read(lambda: self.world.firewall_rule(name), f"cannot read rule {name}")
            if rule is not None:
                if rule_differences(name, rule):
                    self.stop(
                        f"firewall rule {name} was changed by someone else; it was left alone"
                    )
                self.say(f"firewall rule {name} is in place")
                return
        mark = {"name": name, "state": "intent"}
        self.store.update(lambda d: _upsert(d, "firewall", "rules", dict(mark), "name"))
        try:
            ok, why = self.world.firewall_new(
                name,
                display,
                protocol,
                port,
                "Any",  # mutcheck: win-firewall-rule-bound-to-program
            )
        except OSError as e:
            ok, why = False, str(e.strerror or e)
        if not ok:
            rule = None
            try:
                rule = self.world.firewall_rule(name)
            except OSError:
                pass
            if rule is not None and not rule_differences(name, rule):  # 같은 규칙이 이미 있다
                self.store.update(
                    lambda d: _upsert(
                        d, "firewall", "rules", {"name": name, "state": "created"}, "name"
                    )
                )
                self.say(f"firewall rule {name} is in place")
                return
            self.drop("firewall", "rules", mark)
            if rule is not None:
                self.stop(
                    f"a firewall rule named {name} is already there and is not the one rcm "
                    "makes; it was left alone"
                )
            self.stop(f"cannot make the firewall rule {name} ({_clean(why)})")
        self.store.update(
            lambda d: _upsert(d, "firewall", "rules", {"name": name, "state": "created"}, "name")
        )
        where = "Private and Domain networks"
        self.did(f"made the firewall rule {name} ({protocol} {port}, {where})")

    # 망 범주(WM44 · WM128 · WM140)

    def network(self) -> None:
        for change in self.req.network:
            guid, name = change.guid, change.name
            found = [p for p in self.profiles() if p["guid"].casefold() == guid.casefold()]
            if not found:
                self.say(f"network {guid} was not found now; its category was left as it is")
                continue
            if len(found) != 1:
                self.say(f"network {guid} is not there exactly once; it was left as it is")
                continue
            profile = found[0]
            if profile["name"] != name:
                self.say(
                    f"network {guid} is not the one you were asked about; it was left as it is"
                )
            elif profile["category"] == "Private":
                self.say(f"network {_clean(name)} is already Private")
            elif profile["category"] != "Public":
                self.say(
                    f"network {_clean(name)} is {profile['category']}, not Public; "
                    "it was left as it is"
                )
            else:
                self.set_private(guid, name, profile)

    def set_private(self, guid: str, name: str, profile: dict) -> None:
        entry = {"guid": guid, "name": name, "before": "Public", "after": "Private"}
        self.store.update(
            lambda d: _upsert(d, "network", "profiles", {**entry, "state": "intent"}, "guid")
        )
        index = profile["index"]  # 방금 다시 읽은 정수 색인 — 이름은 명령에 가지 않는다
        try:
            self.world.set_category(index, "Private")  # mutcheck: win-profile-name-in-command
            now = [p for p in self.world.profiles() if p["guid"].casefold() == guid.casefold()]
            if len(now) != 1 or now[0]["category"] != "Private":
                raise OSError("the category did not change")
        except OSError as e:
            self.drop("network", "profiles", {**entry, "state": "intent"})
            self.stop(f"cannot set the network {_clean(name)} to Private ({e.strerror or e})")
        self.store.update(
            lambda d: _upsert(d, "network", "profiles", {**entry, "state": "changed"}, "guid")
        )
        self.did(f"network {_clean(name)} is Private now (it was Public)")


def run(req: Request, world: Any, store: installed.Store) -> Outcome:
    """요청 하나를 한다. 아무것도 하기 전에 꼴을 본다(코드 2). 처음 실패에서 멈추고 요약을
    남긴다."""
    why = problem(req)
    if why is not None:
        text = f"the request is not valid: {why}"
        return Outcome(2, [text], failed=[text])
    out = Outcome(0)
    runner = _Run(req, world, store, out)
    try:
        runner.go()
    except _Stop as e:
        out.failed.append(_clean(e.text))
        out.lines.append(_clean(e.text))
        out.lines.extend(_clean(line) for line in e.lines)
    except installed.Refused as e:
        out.failed.append(_clean(e))
        out.lines.append(_clean(e))
    if runner.pending and out.failed:  # 멈춘 뒤 시도하지 못한 일(WM154 · F7)
        out.not_done = list(runner.pending)
        out.lines.append(f"not done: {', '.join(out.not_done)}")
    out.code = 1 if out.failed else 0
    summary = {
        "run_id": req.run_id,
        "status": "failed" if out.failed else "done",
        "done": out.done,
        "failed": out.failed,
        "not_done": out.not_done,
        "finished": out.finished,
        "lines": out.lines,
    }
    try:
        store.write_result(summary, wait=5.0)
    except (installed.Refused, OSError) as e:
        out.lines.append(_clean(f"the summary could not be written ({e})"))
    return out


# ── 진짜 세계 ────────────────────────────────────────────────────────────────


class RealWorld(winnet.Real):
    """작업 스케줄러 · 계정은 이 클래스가, 방화벽 · 망은 `winnet.Real` 이 한다."""

    def __init__(self, store: installed.Store) -> None:
        self.store = store

    def token_sid(self) -> str:
        return winapi.user_sid()  # 승격된 토큰의 SID

    def account_sid(self, name: str) -> str:
        return winapi.account_sid(name)

    def _schtasks(self, *arguments: str) -> subprocess.CompletedProcess[bytes]:
        program = Path(winapi.system_folder()) / "schtasks.exe"
        try:
            return subprocess.run(
                [str(program), *arguments],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                creationflags=winapi.CREATE_NO_WINDOW,
                timeout=60,
                check=False,
            )
        except subprocess.SubprocessError as e:
            raise OSError(f"schtasks could not be run ({e})") from None

    def task_create(self, label: str, xml: bytes, replace: bool = False) -> None:
        staged = self.store.stage(xml, ".xml")
        try:
            flags = ("/F",) if replace else ()
            done = self._schtasks("/Create", "/TN", label, "/XML", str(staged), *flags)
        finally:
            self.store.unstage(staged)
        if done.returncode != 0:
            raise OSError(winnet.error_text(done.stderr + done.stdout) or "schtasks failed")

    def task_run(self, label: str) -> bool:
        try:
            return self._schtasks("/Run", "/TN", label).returncode == 0
        except OSError:
            return False


# ── 승인과 실행 사이의 쪽지(F2 · R2-1 · R3) ──────────────────────────────────────
#
# 승격된 프로그램은 사용자가 쓸 수 있는 venv 의 코드다(§9 가 받아들인 범위). 승인을 받은 뒤 그
# 파일이 바뀌면 승인한 일과 다른 일을 할 수 있다. 그 틈을 막으려고 승인 창이 보여 주는 **명령
# 줄 자체**가 검사를 한다: `python -I -S -B -X utf8 -c "<부트스트랩>" <요청>`. 부트스트랩은 표준
# 라이브러리만 쓰고, 꾸러미 폴더를 **한 번** 걷으며 가져올 수 있는 파일의 바이트를 사전
# `{상대 경로: 바이트}` 로 읽는다. 쪽지(SHA-256)는 바로 그 바이트로 만들어 요청이 싣고 온 것과
# 견준다. 맞지 않으면 아무것도 가져오지 않고 종료 2 다.
#
# 견준 뒤에도 디스크에서 다시 읽지 않는다. 꾸러미의 부모 폴더는 `sys.path` 에 넣지 않고(곁 파일이
# 표준 라이브러리를 가릴 수 없다), `sys.meta_path` 맨 앞의 찾기가 `remote_ci_monitor` 와
# `remote_ci_monitor.*` 를 그 사전의 바이트에서 컴파일해 준다(`.py` 만 — 컴파일된 파일이 꾸러미
# 안에 있으면 종료 2). 바이트코드는 읽지도 쓰지도 않는다. 그 밖의 이름은 `-I -S` 의 기본
# 가져오기 길 — 파이썬 설치의 표준 라이브러리 — 로 간다. 덮지 못하는 것: 파이썬 설치 자체.
#
# 승격 없는 쪽(`package_digest`)과 부트스트랩이 **같은 코드**(`TREE_READ` · `TREE_HASH`)로 쪽지를
# 만든다. 다른 승격된 진입점(PR9)은 `bootstrap_arguments` 로 같은 길을 쓴다.

#: 꾸러미 폴더를 걸어 `{상대 경로: 바이트}` 를 만드는 식. 부트스트랩에 글자 그대로 들어가고
#: `package_files` 가 같은 글을 계산한다. 가져올 수 있는 파일만 센다(탐색기가 만드는
#: `desktop.ini` 같은 것에 걸려 헛되이 거절하지 않는다). `__pycache__` 는 읽지 않는다.
TREE_READ = (
    "lambda r:{q:open(os.path.join(r,q),'rb').read() "
    "for q in sorted(os.path.relpath(os.path.join(a,f),r).replace(os.sep,'/') "
    "for a,_,fs in os.walk(r) "  # mutcheck: win-digest-not-recursive
    "for f in fs if f.lower().endswith(('.py','.pyw','.pyc','.pyd','.so'))) "
    "if '__pycache__' not in q.split('/')}"
)
#: 그 사전의 쪽지 — 이름과 길이와 내용을 차례로 먹인다. 파일 경계를 속일 수 없다.
TREE_HASH = (
    "lambda S:hashlib.sha256(b''.join(q.encode()+b'\\0'+str(len(b)).encode()+b'\\0'+b "
    "for q,b in sorted(S.items()))).hexdigest()"
)
_tree_read = eval(TREE_READ, {"os": os})  # noqa: S307  (우리 글)
_tree_hash = eval(TREE_HASH, {"hashlib": hashlib})  # noqa: S307  (우리 글)
LINE_CHANGED = "the rcm files changed between the prompt and the run; nothing was done"
COMPILED_LINE = "rcm cannot run its administrator step with compiled files inside the package"
#: 부트스트랩 — 한 줄, 큰따옴표 없음(명령 줄 해석이 모호하지 않게). 줄마다 한 가지 일을 한다.
_BOOTSTRAP = (
    "import sys,os,re,json,base64,hashlib,hmac,importlib.abc as A,importlib.machinery as M;"
    "die=lambda m:(print(m,file=sys.stderr,flush=True),"
    "sys.stdin is not None and sys.stdin.isatty() and (print('Press Enter to close this window.',"
    "file=sys.stderr,flush=True),sys.stdin.readline()),"
    "os._exit(2));"
    "sys.excepthook=lambda *a:die('the rcm files could not be checked ('+a[0].__name__+"
    "'); nothing was done');"
    "RD=" + TREE_READ + ";"
    "HS=" + TREE_HASH + ";"
    "P=os.path.join(R,'remote_ci_monitor');"
    "S=RD(P);"
    "q=sys.argv[1];"  # mutcheck: win-bootstrap-imports-before-check
    "d=json.loads(base64.urlsafe_b64decode(q+'='*(-len(q)%4)))['digest'];"
    "re.fullmatch('[0-9a-f]{64}',d if type(d) is str else '') "
    "and hmac.compare_digest(d,HS(S)) "  # mutcheck: win-bootstrap-digest-not-compared
    "or die('" + LINE_CHANGED + "');"
    "[k for k in S if not k.endswith('.py')] and die('"  # mutcheck: win-compiled-file-allowed
     + COMPILED_LINE + "');"
    "sys.excepthook=sys.__excepthook__;"
    "sys.dont_write_bytecode=True;"  # mutcheck: win-parent-folder-on-sys-path
    "K=lambda n:[x for x in ('/'.join(n.split('.')[1:]+['__init__.py']),"
    "'/'.join(n.split('.')[1:])+'.py') if x in S and (x!='.py')];"
    "F=type('F',(A.MetaPathFinder,A.Loader),{"
    "'find_spec':lambda s,n,p=None,t=None:"
    "None if not (n=='remote_ci_monitor' or n.startswith('remote_ci_monitor.')) "  # mutcheck: win-finder-serves-other-names  # noqa: E501
    "else (M.ModuleSpec(n,s,origin=os.path.join(P,*K(n)[0].split('/')),"
    "is_package=K(n)[0].endswith('__init__.py')) if K(n) else "
    "(_ for _ in ()).throw(ModuleNotFoundError('No module named '+repr(n),name=n))),"
    "'create_module':lambda s,sp:None,"
    "'exec_module':lambda s,m:(setattr(m,'__file__',m.__spec__.origin),"
    "exec(compile(S[K(m.__spec__.name)[0]],m.__spec__.origin,'exec'),m.__dict__))"  # mutcheck: win-finder-reads-from-disk  # noqa: E501
    "});"
    "sys.meta_path.insert(0,F());"  # mutcheck: win-finder-not-first
    "import remote_ci_monitor.elevated as e;"
    "sys.exit(e.main(sys.argv[1:]))"
)


def bootstrap_source(root: Path) -> str:
    """`-c` 에 줄 부트스트랩 글. `root` 는 `remote_ci_monitor` 폴더가 들어 있는 폴더(절대 경로)다.
    작은따옴표는 막아서 글자로 넣고, 큰따옴표와 제어 문자가 든 경로는 명령 줄에 안전하게 실을
    수 없어 `ValueError`."""
    text = str(root)
    if '"' in text or _CONTROL.search(text):
        raise ValueError("the folder of the rcm package has a double quote or a control character")
    literal = "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"
    return f"R={literal};" + _BOOTSTRAP


def bootstrap_arguments(request_text: str) -> str:
    """승격된 파이썬에 줄 명령 줄 — 부트스트랩이 검사하고 나서 `elevated.main` 이 요청을 한다."""
    root = Path(__file__).resolve().parent.parent
    return f'-I -S -B -X utf8 -c "{bootstrap_source(root)}" {request_text}'


def package_files(root: Path | None = None) -> dict[str, bytes]:
    """이 꾸러미(`root`, 기본은 이 파일이 든 폴더)의 가져올 수 있는 파일 — `{상대 경로: 바이트}`.
    부트스트랩이 읽는 것과 같은 식이다. 못 읽으면 `OSError`."""
    base = Path(__file__).resolve().parent if root is None else Path(root)
    return dict(_tree_read(str(base)))


def files_digest(files: Mapping[str, bytes]) -> str:
    """`package_files` 의 쪽지(SHA-256, 16진) — 부트스트랩이 계산하는 것과 같다."""
    return str(_tree_hash(files))


def package_digest(root: Path | None = None) -> str:
    """이 꾸러미의 쪽지. 못 읽으면 `OSError`."""
    return files_digest(package_files(root))


def files_problem(digest: str, root: Path | None = None) -> str | None:
    """요청이 싣고 온 쪽지(`digest`)가 지금 이 꾸러미의 파일과 맞는가. 맞으면 None, 아니면 까닭 한
    줄. 부트스트랩이 이미 같은 일을 했지만 `-m` 으로 곧바로 뜬 경우를 위해 `main` 이 한 번 더
    부른다."""
    try:
        same = bool(digest) and hmac.compare_digest(  # mutcheck: win-digest-not-checked
            digest, package_digest(root)
        )
    except (OSError, TypeError) as e:
        why = getattr(e, "strerror", None) or e
        return f"the rcm files cannot be read ({why}); nothing was done"
    return None if same else LINE_CHANGED


# ── 승격 없는 쪽 ─────────────────────────────────────────────────────────────


def launch(
    req: Request,
    *,
    run_elevated: Callable[[str, str], int],
    python: str,
    environ: Mapping[str, str] | None = None,
) -> Outcome:
    """승인(UAC)을 받아 요청을 승격된 프로세스에 맡기고, 그 프로세스가 남긴 요약을 싣는다.

    「아니요」면 아무것도 바뀌지 않았고 종료 1 이다(WM45). 요약이 이 실행 것이 아니면 결과를
    모른다고 말하고 성공으로 치지 않는다."""
    why = problem(req)
    if why is not None:
        return Outcome(2, [f"the request is not valid: {why}"])
    try:  # 승인을 받기 전에 본 파일의 쪽지 — 승격된 쪽이 같은 바이트를 가져온다(F2)
        files = package_files()
        if any(not name.endswith(".py") for name in files):
            return Outcome(1, [f"{COMPILED_LINE}; nothing was changed"])
        req = dataclasses.replace(req, digest=files_digest(files))
    except Exception as e:  # noqa: BLE001 — 무엇이 틀어져도 승인 창 앞에서 깨끗이 멈춘다
        why = getattr(e, "strerror", None) or e
        return Outcome(1, [f"the rcm files cannot be read ({why}); nothing was changed"])
    try:
        arguments = bootstrap_arguments(encode(req))
    except ValueError as e:
        return Outcome(1, [f"{e}; nothing was changed"])
    if len(arguments) > REQUEST_LIMIT:
        return Outcome(
            1, ["the request is too long to pass on a command line; nothing was changed"]
        )
    try:
        code = run_elevated(python, arguments)
    except OSError as e:
        if winapi.error_code(e) == winapi.ERROR_CANCELLED:
            return Outcome(
                1,
                ["the administrator rights were refused, so nothing was changed"],
                refused=True,
            )
        return Outcome(1, [f"the administrator step could not be started ({e.strerror or e})"])
    result = installed.read_result(environ, req.run_id)
    if result is None and code == 2:  # 요청이나 파일 검사에서 거절됐다 — 아무 일도 하기 전이다
        return Outcome(
            1,
            [
                "the administrator step refused to run (exit code 2: its check of the request "
                "or of the rcm files failed); nothing was done"
            ],
        )
    if result is None:
        return Outcome(
            1,
            [
                f"result unknown: the administrator step ended with code {code} and left no "
                "summary for this run; it may have changed things — run `rcm doctor`, or run "
                "`rcm setup` again to see where it stands"
            ],
            unknown=True,  # mutcheck: win-missing-summary-is-nothing-changed
        )

    def texts(key: str) -> list[str]:
        items = result.get(key)
        return [_clean(i) for i in items if isinstance(i, str)] if isinstance(items, list) else []

    out = Outcome(
        0,
        texts("lines"),
        texts("done"),
        texts("failed"),
        not_done=texts("not_done"),
        finished=texts("finished"),
    )
    if code != 0 or result.get("status") != "done" or out.failed:
        out.code = 1
        if code != 0:
            out.lines.append(f"the administrator step ended with code {code}")
    return out


def main(argv: list[str] | None = None) -> int:
    """승격된 쪽의 진입점 — 부트스트랩이 쪽지를 본 뒤에 부른다(`python -m` 으로도 뜬다)."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m remote_ci_monitor.elevated <request>", file=sys.stderr)
        return 2
    try:
        req = decode(args[0])
    except BadRequest as e:
        print(e, file=sys.stderr)
        return 2
    if (why := files_problem(req.digest)) is not None:
        print(f"{why}. Run the command again.", file=sys.stderr)
        _pause()
        return 2
    store = installed.Store()
    out = run(req, RealWorld(store), store)
    for line in out.lines:
        print(line)
    if out.code:
        _pause()
    return out.code


def _pause() -> None:
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input("Press Enter to close this window. ")  # 창이 닫히면 읽을 사이도 없다
        except (EOFError, OSError):  # Windows 는 NUL 도 터미널이라 답한다
            pass


if __name__ == "__main__":
    raise SystemExit(main())
