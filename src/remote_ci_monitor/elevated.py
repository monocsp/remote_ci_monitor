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
import ntpath
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, NoReturn

from . import admin_key as akey
from . import installed, paths, win_move, win_sshd, winapi, winnet
from .core import setup as core

#: 명령 줄에 실을 수 있는 글자 수(ShellExecute 는 32766 자까지)
REQUEST_LIMIT = 30000
RUN_ID = re.compile(r"[0-9a-f]{32}")
_SID = re.compile(r"S-1-\d+(?:-\d+)+")
_LABEL = re.compile(r"[A-Za-z0-9._-]{1,80}")
_ACCOUNT = re.compile(r"[^\\/\s\x00-\x1f]+\\[^\\/\s\x00-\x1f]+")
_ROLES = ("server", "worker")
#: `key` 는 `rcm setup --apply-ssh-key` — 관리자 키 줄 하나만 바꾸고 기록한 계정으로만 돈다(WM178)
_MODES = ("setup", "revert", "key")
_ACTIONS = ("set", "remove", "fetch")
_SSHD_USER = re.compile(r"[A-Za-z0-9._-]{1,64}")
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


_KEEPER_EXES = frozenset({"pythonw.exe", "python.exe"})


class _TaskJudgement(NamedTuple):
    """`_Run.judge` 의 답 — 등록할 파일 · 있는 작업 · 다른 점 · 꺼져 있을 뿐인가 · 바꿀 것인가."""

    xml: bytes
    wanted: core.TaskFacts
    found: core.TaskFacts | None
    words: list[str]
    off: bool
    replace: bool


@dataclass(frozen=True)
class NetworkChange:
    """바꿔 달라고 요청받은 망 하나. 질문할 때 본 GUID 와 이름이다 — 바꿀 때 다시 읽어 맞춰 본다."""

    guid: str
    name: str
    before: str = "Public"


@dataclass(frozen=True)
class MoveSpec:
    """옛 배치를 새 배치로 옮긴다(§4.9). 두 경로는 설치기가 승격 전에 푼 절대 경로다 — 다른 관리자
    계정으로 승격해도 설치기를 띄운 사용자의 프로필을 다룬다. 어느 이름을 옮기는지는 요청에 없다:
    닫힌 목록(`paths.MOVE_NAMES`)과 새 뿌리의 표지가 정한다."""

    home: str
    local: str


@dataclass(frozen=True)
class SshdSpec:
    """OpenSSH 서버를 깔고 키 전용으로 설정한다(§4.4). `user` 는 `sshd -T` 가 보는 계정이다.
    `remove` 는 `-Uninstall` 이 「OpenSSH 서버도 지울까요」에 예라고 했을 때다 — rcm 이 깐 것만
    지운다(WM100)."""

    user: str
    action: str = "install"


@dataclass(frozen=True)
class AdminKeySpec:
    """관리자 계정의 키 줄을 넣거나(`set`) 뺀다(`remove`). `set` 의 키는 이미 받은 데이터다.
    `fetch` 는 sshd 를 깐 같은 승격 안에서 메인에게 키를 받아(`fetch_main_key` 는 sshd 가 먼저
    떠야 한다) 넣는다(13.9)."""

    action: str
    #: `fetch` 일 때 — 워커 설정 파일(메인의 키를 받아 올 때 읽는다). 같은 SID 의 관리자 계정만 이
    #: 길을 탄다(`SshOffer.fetch_main_key` 가 관리자인지 다시 본다)
    config: str = ""
    public_key: str = ""
    fingerprint: str = ""
    server: str = ""
    user: str = ""
    pair_id: str = ""

    def key(self) -> akey.Key:
        return akey.Key(self.public_key, self.fingerprint, self.server, self.user, self.pair_id)


@dataclass(frozen=True)
class Request:
    run_id: str
    user_sid: str
    tasks: tuple[TaskSpec, ...] = ()
    port: int | None = None
    network: tuple[NetworkChange, ...] = ()
    revert: bool = False
    mode: str = "setup"
    keep: tuple[NetworkChange, ...] = ()
    """되돌릴 때 Private 로 남겨 달라고 한 망(S5) — GUID **와** 이름으로 가린다(한 어댑터에 망이
    여럿 붙는다, H5). 되돌리기가 건너뛰고 기록을 둔다."""
    keep_all: bool = False
    """기록을 읽을 수 없어 어느 망을 둘지 정하지 못했다 — 이번에는 어느 망의 범주도 되돌리지
    않는다(H8). 방화벽 규칙은 되돌린다."""
    digest: str = ""
    """승인 때 본 이 꾸러미 파일의 SHA-256(`package_digest`). 승격된 쪽이 자기 것과 견준다."""
    restart: bool = False
    """설치 쪽이 옛 설정과 새 설정의 포트나 bind 가 다르다고 봤다 — 돌고 있는 서버를 다시 띄워야
    한다(R5). 방화벽 기록과 따로 정한다."""
    prepare: tuple[TaskSpec, ...] = ()
    """메인 교체가 승인 없이 쓸 대기 작업(`--standby`) — 등록하고 읽어 확인만 한다. 시작하지 않는다.
    교체는 이 작업을 사용자 권한의 `/Run` 으로 띄운다(M17 PR8 D1)."""
    move: MoveSpec | None = None
    """설치기가 파일을 옮긴다(§4.9). rcm 의 두 작업은 이 단계가 이름으로 다시 등록한다 — `replace`
    를 넓히지 않는다(RC15)."""
    sshd: SshdSpec | None = None
    admin_key: AdminKeySpec | None = None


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
    lock_refused: bool = False
    """승격된 단계의 일 전체를 한 번에 하나만 하게 하는 잠금을 쥐지 못했다 — 아무것도 바꾸지
    않았고 요약도 없다(R5)."""
    networks: list[dict[str, str]] | None = None
    """망마다 되돌린 결과(R5) — `guid` · `name` · `result`(`restored` · `kept` · `left` ·
    `not-connected` · `failed`). 설치 쪽의 「다시 Public 이 된다」 경고는 이것을 보고 한다. 모르면
    None 이다."""
    changed: list[str] = field(default_factory=list)
    """바꾼 일의 장부(R5) — 작업을 등록 · 시작 · 멈춤, 규칙을 만듦 · 받아들임 · 지움, 범주를 바꿈,
    기록을 매듭지음. 되돌리기는 이 장부가 비고 모르는 단계도 없을 때만 한다."""

    def seal(self) -> Outcome:
        """모르는 단계가 하나라도 있으면 `unknown` 이다. 승격된 쪽(`run`)과 설치 쪽(`launch`)이 같은
        곳에서 뽑는다."""
        self.unknown = self.unknown or bool(self.unknown_steps)
        return self


def _task_doc(t: TaskSpec) -> dict[str, Any]:
    return {
        "label": t.label,
        "role": t.role,
        "user": t.user,
        "command": t.command,
        "arguments": list(t.arguments),
        "replace": t.replace,
    }


def _task_of(t: Mapping[str, Any]) -> TaskSpec:
    return TaskSpec(
        label=t["label"],
        role=t["role"],
        user=t["user"],
        command=t["command"],
        arguments=tuple(t["arguments"]),
        replace=t.get("replace", False),
    )


def encode(req: Request) -> str:
    """명령 줄에 실을 글. URL 안전 base64(패딩 없음)이라 따옴표 · 공백이 없다."""
    doc = {
        "v": 1,
        "run_id": req.run_id,
        "user_sid": req.user_sid,
        "mode": req.mode,
        "revert": req.revert,
        "keep": [{"guid": k.guid, "name": k.name} for k in req.keep],
        "keep_all": req.keep_all,
        "digest": req.digest,
        "restart": req.restart,
        "port": req.port,
        "tasks": [_task_doc(t) for t in req.tasks],
        "prepare": [_task_doc(t) for t in req.prepare],
        "network": [{"guid": n.guid, "name": n.name, "before": n.before} for n in req.network],
        "move": dataclasses.asdict(req.move) if req.move else None,
        "sshd": dataclasses.asdict(req.sshd) if req.sshd else None,
        "admin_key": dataclasses.asdict(req.admin_key) if req.admin_key else None,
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
        tasks = tuple(_task_of(t) for t in doc["tasks"])
        prepare = tuple(_task_of(t) for t in doc.get("prepare", ()))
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
            keep=tuple(NetworkChange(guid=k["guid"], name=k["name"]) for k in doc.get("keep", ())),
            keep_all=doc.get("keep_all", False),
            digest=doc.get("digest", ""),
            restart=doc.get("restart", False),
            prepare=prepare,
            move=MoveSpec(**doc["move"]) if doc.get("move") else None,
            sshd=SshdSpec(**doc["sshd"]) if doc.get("sshd") else None,
            admin_key=AdminKeySpec(**doc["admin_key"]) if doc.get("admin_key") else None,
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
        _SID.fullmatch(sid) is None and not (req.mode in ("revert", "key") and sid == "")
    ):
        return "the account SID is not of the form S-1-…"
    if req.port is not None and (
        isinstance(req.port, bool) or not isinstance(req.port, int) or not 1 <= req.port <= 65535
    ):
        return "the port is not a number from 1 to 65535"
    if not isinstance(req.restart, bool):
        return "restart is not true or false"
    if req.mode == "revert" and (
        req.tasks
        or req.prepare
        or req.port is not None
        or req.network
        or req.restart
        or req.move
        or (req.sshd and req.sshd.action != "remove")
        or (req.admin_key and req.admin_key.action != "remove")
    ):
        return "a revert asks for nothing else"
    if req.mode == "key" and (
        req.tasks
        or req.prepare
        or req.port is not None
        or req.network
        or req.restart
        or req.move
        or req.sshd
        or req.revert
        or req.admin_key is None
    ):
        return "a key request asks for the administrator key and nothing else"
    if why := _install_problem(req):
        return why
    if (
        not isinstance(req.tasks, tuple)
        or not isinstance(req.prepare, tuple)
        or not isinstance(req.network, tuple)
    ):
        return "tasks and networks are not lists"
    if not isinstance(req.keep, tuple) or any(
        not isinstance(k, NetworkChange)
        or installed.guid_problem(k.guid) is not None
        or _plain(k.name, "the network name") is not None
        for k in req.keep
    ):
        return "a network to keep is not a GUID with a plain name"
    if not isinstance(req.keep_all, bool):
        return "keep_all is not true or false"
    if (req.keep or req.keep_all) and not (req.revert or req.mode == "revert"):
        return "networks to keep are given but nothing is reverted"
    if not isinstance(req.digest, str) or (req.digest and _DIGEST.fullmatch(req.digest) is None):
        return "the files digest is not a SHA-256"
    everything = (*req.tasks, *req.prepare)
    labels = [t.label for t in everything if isinstance(t, TaskSpec)]
    if len(set(labels)) != len(everything):
        return "a task label is given twice"
    for t in req.tasks:
        if why := _task_problem(t):
            return why
    for t in req.prepare:
        if why := _task_problem(t, standby=True):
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


def _install_problem(req: Request) -> str | None:
    """설치기가 더한 칸(옮기기 · sshd · 관리자 키)의 꼴. 승격된 쪽은 값을 믿지 않는다 — 키 줄은
    아무것도 하기 전에 `akey.key_problem` 이 본다(WM160)."""
    move = req.move
    if move is not None:
        if not isinstance(move, MoveSpec):
            return "the move is not a move"
        for what, path in (("home", move.home), ("local", move.local)):
            if _plain(path, f"the move's {what} folder") or not _absolute_config(path):
                return f"the move's {what} folder is not a plain local path"
    if req.sshd is not None:
        if not isinstance(req.sshd, SshdSpec) or _SSHD_USER.fullmatch(req.sshd.user or "") is None:
            return "the sshd account is not a plain name"
        if req.sshd.action not in ("install", "remove"):
            return "the sshd action is not install or remove"
    spec = req.admin_key
    if spec is not None:
        if not isinstance(spec, AdminKeySpec) or spec.action not in _ACTIONS:
            return "the administrator key action is not set or remove"
        if spec.action == "set" and (why := akey.key_problem(spec.key())):
            return f"the administrator key is not accepted: {why}"
        if spec.action == "fetch" and (
            _plain(spec.config, "the worker configuration path")
            or not _absolute_config(spec.config)
        ):
            return "the worker configuration path is not a plain local path"
    return None


def _absolute_config(path: str) -> bool:
    """드라이브 글자가 있는 경로."""
    return _CONFIG.match(path) is not None


def _is_keeper_line(arguments: tuple[str, ...], role: str, *, standby: bool = False) -> bool:
    """인자가 정확히 `keeper_arguments(<절대 경로 설정>, 역할)` 이다 — 작업은 지킴이만 돌린다.
    `standby` 는 대기 작업의 줄(`--standby`)이어야 하고, 아니면 대기 표시가 없어야 한다."""
    config = arguments[-1] if arguments else ""
    wanted = "serve" if role == "server" else "worker"
    return _absolute_config(config) and list(arguments) == core.keeper_arguments(
        config, wanted, standby=standby
    )


def _task_problem(t: object, *, standby: bool = False) -> str | None:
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
    if not _is_keeper_line(t.arguments, t.role, standby=standby):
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
    """이 단계에서 멈춘다 — 바뀌지 않았다고 읽어서 알았다. 첫 글은 못 한 일, 나머지는 덧붙일 줄."""

    def __init__(self, text: str, *lines: str) -> None:
        super().__init__(text)
        self.text, self.lines = text, lines


class _Unknown(_Stop):
    """이 단계에서 멈춘다 — 바뀌었을 수도 있다. 첫 글은 까닭이고 단계 이름은 `run` 이 붙인다."""


def _unknown_text(step: str | None, why: str) -> str:
    """`result unknown` 한 줄 — 단계의 이름과 까닭, 기록과 바뀌었을 수 있는 것을 둔다는 말."""
    where = step or "the administrator step"
    return (
        f"result unknown: {where} — {why}; what it may have changed and its record were kept "
        "(run `rcm doctor`, or run `rcm setup` again to see where it stands)"
    )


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


def _identity(entry: Any, by: tuple[str, ...]) -> tuple[Any, ...] | None:
    """기록 항목이 누구인지 — `by` 의 열쇠들의 값. GUID 는 대소문자를 접는다(H5)."""
    if not isinstance(entry, dict):
        return None
    return tuple(str(entry.get(k)).casefold() if k == "guid" else entry.get(k) for k in by)


def _upsert(
    doc: dict[str, Any], name: str, key: str, entry: dict[str, Any], by: tuple[str, ...]
) -> None:
    part = doc.setdefault(name, {})
    if not isinstance(part, dict):
        part = doc[name] = {}
    items = part.setdefault(key, [])
    if not isinstance(items, list):
        items = part[key] = []
    who = _identity(entry, by)
    items[:] = [e for e in items if _identity(e, by) != who]
    items.append(entry)


#: 망 기록의 정체 — 어댑터의 GUID 와 프로필 이름. 한 어댑터에 망이 여럿 붙는다(H5)
_NETWORK_BY = ("guid", "name")


def _known_network(item: Mapping[str, Any]) -> bool:
    """기록된 망 항목이 알려진 꼴인가 — GUID · 이름 · 범주 · 상태."""
    return (
        installed.guid_problem(item.get("guid")) is None
        and isinstance(item.get("name"), str)
        and item.get("before") in winnet.CATEGORIES
        and item.get("after") in winnet.CATEGORIES
        and item.get("state") in ("changed", "intent")
    )


def _rule_wants(name: str) -> dict[str, str]:
    port = installed.tcp_port(name)
    return {
        "direction": "Inbound",
        "action": "Allow",
        "protocol": "TCP" if port else "UDP",
        "local_port": str(port or winnet.MDNS_PORT),
        "display": f"rcm {port}" if port else "rcm mdns",
        "program": "Any",
        "remote_address": "Any",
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


def rule_differences(
    name: str, rule: Mapping[str, Any], *, local_address: bool = False
) -> list[str]:
    """읽은 규칙이 rcm 이 만든 모양과 다른 점. 비면 rcm 이 만든 규칙이다(WM139). 프로필은 정확히
    Private 와 Domain 이고(`Any` · Public 이 낀 규칙은 아니다) 켜져 있어야 하며, 원격 주소는 제한이
    없어야 한다(`Any`, M11). `local_address` 면 로컬 주소도 제한이 없어야 한다 — 실제 적용되는
    정책을 읽는 준비 확인이 켠다(읽지 못했거나 좁혀졌으면 다르다, M-d)."""
    wants = _rule_wants(name)
    if local_address:  # mutcheck: win-active-rule-local-address-ignored
        wants["local_address"] = "Any"
    found = [
        key for key, want in wants.items() if str(rule.get(key, "")).casefold() != want.casefold()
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
    계정이다. `program` 은 프로그램 경로와 인자를 함께 본다. `actions` · `triggers` · `settings`
    는 동작의 수 · 켜진 방아쇠 · 작업의 설정이다(M2)."""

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
    # 프로그램 경로는 윈도가 대소문자를 가리지 않는다. 파이썬에 주는 인자는 가린다 — `--role SERVE`
    # 는 `--role serve` 가 아니다(HIGH-12)
    # 인자는 읽은 그대로 — 앞뒤 공백도 다른 인자다. 경로만 윈도의 규칙으로 정규화한다(N9)
    if found.command.strip().casefold() != wanted.command.strip().casefold() or tuple(
        found.arguments
    ) != tuple(wanted.arguments):
        words.append("program")
    if found.working_directory.strip().casefold() != wanted.working_directory.strip().casefold():
        words.append("directory")
    if found.actions != wanted.actions:
        words.append("actions")
    if found.triggers != wanted.triggers or found.trigger_props != wanted.trigger_props:
        words.append("triggers")
    if tuple((k, v.casefold()) for k, v in found.settings) != tuple(
        (k, v.casefold()) for k, v in wanted.settings
    ):
        words.append("settings")
    return words


def keeper_twins(
    found: core.TaskFacts, wanted: core.TaskFacts, account_sid: Callable[[str], str]
) -> bool:
    """`found` 가 `wanted` 와 **대기 꼴만 다른** 같은 설정의 지킴이 작업인가 — 한쪽은
    `--standby` 이고 다른 쪽은 보통이다. 인자와 방아쇠(`RegistrationTrigger` 가 대기에는 없다)만
    다르고 계정 · 프로그램 · 설정 · 동작이 모두 같아야 한다. 방아쇠는 `found` 자기 꼴이 쓰는
    그대로여야 한다 — 남이 덧붙인 방아쇠가 낀 작업은 쌍둥이가 아니다(R7)."""
    a, b = core.keeper_line(found.arguments), core.keeper_line(wanted.arguments)
    if a is None or b is None or a.standby == b.standby or a.role != b.role:
        return False
    if a.config.casefold() != b.config.casefold():
        return False
    own = core.task_facts(
        core.task_xml(
            command=found.command,
            arguments=found.arguments,
            user=found.user,
            label="x",
            role="worker",
        )
    )
    if (found.triggers, found.trigger_props) != (own.triggers, own.trigger_props):
        return False
    moved = dataclasses.replace(
        found,
        arguments=wanted.arguments,
        triggers=wanted.triggers,
        trigger_props=wanted.trigger_props,
    )
    return not task_differences(moved, wanted, account_sid)


#: 작업 상태를 읽어 돌고 있다고 보기까지 읽는 횟수와 사이(초) — 쉬는 것은 세계가 한다
_RUNNING_LOOKS = 6
_RUNNING_PAUSE = 1.0
#: 멈췄다고 읽는 작업 상태. 읽지 못한 것(None) · `Queued` · `Unknown` 은 멈춘 것이 아니다(HIGH-5)
_STOPPED = ("Ready", "Disabled")


class _Run:
    def __init__(self, req: Request, world: Any, store: installed.Store, out: Outcome) -> None:
        self.req, self.world, self.store, self.out = req, world, store, out
        #: 아직 시작하지 않은 단계의 이름 — 멈추면 요약의 「하지 못한 일」이 된다(F7)
        self.pending: list[str] = []
        #: 지금 하는 단계의 이름. 모름이 되면 요약이 이 이름을 댄다
        self.current: str | None = None
        #: 이 단계가 바깥 세계를 바꾸는 호출을 했고 아직 바뀌지 않았다고 읽어 확인하지 못했다
        self.risky = False
        #: 이번 실행이 `worker_sid` 를 처음 적었다 — 아무것도 못 바꾸고 끝나면 되돌린다(M5)
        self.claimed = False
        #: 서버를 새 설정으로 다시 띄워야 했는데 확인하지 못했다 — 옛 방화벽 규칙을 둔다(H11)
        self.restart_unconfirmed = False
        #: 이전 기록의 TCP 규칙 포트가 이번 포트와 다르다(H11)
        self.port_changed = False
        #: 이번 실행이 첫 변경 앞에 적은 다시 띄움 쪽지 — 아무것도 바꾸지 못하고 끝나면 거둔다(N4)
        self.noted: list[str] = []
        #: 옮기기가 꺼 둔 채 둔 작업 — 작업 단계가 최종 등록으로 켠다. 꺼져 있다는 것만 다른 같은
        #: 작업으로 본다(C1)
        self.deferred_off: set[str] = set()
        self.quiesced: set[str] = set()  # 옛 워커를 멈춘 것을 본 작업 — 뒤에 도는 것은 새 워커다

    # 말하기

    def say(self, text: str) -> None:
        self.out.lines.append(_clean(text))

    def soft(self, text: str) -> None:
        """실패로 세지만 멈추지 않는다 — 뒤의 단계는 계속한다."""
        self.out.failed.append(_clean(text))
        self.out.lines.append(_clean(text))

    def soft_unknown(self, why: str) -> None:
        """결과를 모르지만 멈추지 않는다 — 다른 항목은 계속한다."""
        name = self.current
        if name and name not in self.out.unknown_steps:
            self.out.unknown_steps.append(name)
        self.soft(_unknown_text(name, why))

    def did(self, text: str) -> None:
        self.out.done.append(_clean(text))
        self.out.lines.append(_clean(text))

    def stop(self, text: str, *lines: str) -> NoReturn:
        raise _Stop(text, *lines)

    def unsure(self, why: str) -> NoReturn:
        raise _Unknown(why)

    def mark(self, what: str) -> None:
        """바꾼 일의 장부에 한 줄을 남긴다. 되돌릴지는 이 장부로 정한다(R5)."""
        text = _clean(what)
        if text not in self.out.changed:
            self.out.changed.append(text)

    def read(self, call: Callable[[], Any], what: str) -> Any:
        """읽는다. 바꾸는 호출 뒤의 읽기가 틀어지면 바뀌었는지 모른다 — 모름이다(HIGH-3)."""
        try:
            return call()
        except OSError as e:
            if self.risky:
                self.unsure(f"{what} ({e.strerror or e})")
            self.stop(f"{what} ({e.strerror or e})")

    # 순서

    def steps(self) -> list[tuple[str, Callable[[], None]]]:
        req = self.req
        found: list[tuple[str, Callable[[], None]]] = []
        if req.mode == "key":
            return [("the administrator key", self.admin_key)]
        if req.move is not None:  # 4.7 의 4: 옮기기가 되돌리기 · 작업 등록보다 앞이다
            found.append(("the move", self.move))
        if req.mode == "revert" or req.revert:
            found.append(("the revert", self.revert))
        if req.mode == "revert":
            return found + self.tail()
        if len(req.tasks) + len(req.prepare) > 1:  # 둘째가 거부될 때 첫째가 바뀐 채 멈추지 않게
            found.append(("the task check", self.preflight_tasks))
        for spec in req.tasks:
            found.append((f"the task {spec.label}", lambda spec=spec: self.task(spec)))
        for spec in req.prepare:
            found.append(
                (f"the prepared task {spec.label}", lambda spec=spec: self.task(spec, prepare=True))
            )
        if req.port is not None:
            port = req.port
            found.append(("the firewall rules", lambda: self.firewall(port)))
        if req.network:
            found.append(("the network category", self.network))
        return found + self.tail()

    def tail(self) -> list[tuple[str, Callable[[], None]]]:
        """sshd 와 관리자 키 — 키는 sshd 가 뜬 뒤에 받는다(`fetch_main_key` 는 sshd 가 먼저다)."""
        found: list[tuple[str, Callable[[], None]]] = []
        if (
            self.req.move is not None
        ):  # 켜는 일은 작업이 최종 등록된 뒤에 확인하고 표지를 지운다(C1)
            found.append(("the move's end", self.finish_move))
        if self.req.sshd is not None:
            found.append(("the OpenSSH server", self.sshd))
        if self.req.admin_key is not None:
            found.append(("the administrator key", self.admin_key))
        return found

    def go(self) -> None:
        todo = self.steps()
        self.pending = [name for name, _ in todo]
        self.account()
        self.note_restart()
        self.port_changed = self.old_port_recorded()
        if (
            self.req.mode == "setup" and not self.req.revert
        ):  # 앞선 setup 이 매듭짓지 못한 망 의도(HIGH-2)
            self.current, self.risky = "the unfinished network records", False
            self.settle_networks()
            self.current = None
        for name, call in todo:
            self.pending.pop(0)
            self.current, self.risky = name, False
            failures = len(self.out.failed)
            call()
            if len(self.out.failed) == failures:  # 실패를 더한 단계는 끝까지 한 것이 아니다(H9)
                self.out.finished.append(name)
            self.current = None

    def note_restart(self) -> None:
        """설치 쪽이 서버를 다시 띄워야 한다고 했으면 쪽지를 **첫 변경 앞에** 적는다 — 그 앞 단계
        (되돌리기)가 기계를 바꾸고 실패해도 다음 실행이 이유를 잃지 않는다(N4). 장부에는 올리지
        않는다: 아무것도 바꾸지 못하고 끝나면 설치 쪽이 설정을 되돌리므로 쪽지도 같이 거둔다
        (`take_back_notes`)."""
        if self.req.mode != "setup" or not self.req.restart:
            return
        for spec in self.req.tasks:
            if spec.role == "server" and not self.restart_pending(spec.label):
                self.set_pending(spec.label, True)
                self.noted.append(spec.label)

    def take_back_notes(self) -> None:
        for label in list(self.noted):
            self.set_pending(label, False)
            self.noted.remove(label)

    def old_port_recorded(self) -> bool:
        """기록한 TCP 규칙 가운데 이번 포트가 아닌 것이 있나(H11)."""
        if self.req.port is None:
            return False
        for entry in _section(self.store.snapshot(), "firewall", "rules"):
            name = entry.get("name") if isinstance(entry, dict) else None
            if isinstance(name, str) and installed.tcp_port(name) not in (None, self.req.port):
                return True
        return False

    # 계정(WM178)

    def account(self) -> None:
        req, token = self.req, self.read(self.world.token_sid, "cannot read this account")
        if req.mode in ("revert", "key"):
            recorded = self.store.snapshot().get("worker_sid")
            if not isinstance(recorded, str) or not recorded:
                self.stop(NO_RECORD_LINE)
            if not _same_sid(recorded, token):  # mutcheck: win-different-admin-accepted
                self.stop(WORKER_ACCOUNT_LINE)
            return
        # 관리자 키는 컴퓨터 전체의 권한이다 — 승격한 토큰의 계정이 시작한 계정과 같을 때만 건드린다
        # (아무것도 적기 전에, A7). 기록된 계정과의 견줌은 아래 claim 이 한다
        if req.admin_key is not None and not _same_sid(token, req.user_sid):
            self.stop(WORKER_ACCOUNT_LINE)

        def claim(doc: dict[str, Any]) -> None:
            recorded = doc.get("worker_sid")
            if recorded is None:
                doc["worker_sid"] = req.user_sid
                self.claimed = True
            elif not _same_sid(recorded, req.user_sid):
                raise _Stop(WORKER_ACCOUNT_LINE)
            elif req.revert and not _same_sid(recorded, token):
                raise _Stop(WORKER_ACCOUNT_LINE)

        self.store.update(claim)

    def unclaim(self) -> None:
        """이번 실행이 적은 `worker_sid` 를 지운다 — 바뀐 것이 없다고 확인된 실행이다(M5)."""

        def drop(doc: dict[str, Any]) -> None:
            if _same_sid(doc.get("worker_sid"), self.req.user_sid):
                del doc["worker_sid"]

        self.store.update(drop)

    # 설치기의 단계(M17 PR9): 옮기기 · sshd · 관리자 키

    def move_roots(self, spec: MoveSpec) -> None:
        """두 뿌리는 요청한 계정의 프로필(`ProfileList` 에서 읽는다)과 그 아래 `AppData` 의 `Local`
        이어야 한다 — 사용자의 환경이 가리킨 다른 곳에서 승격된 쓰기를 하지 않는다(A3)."""
        profile = self.read(
            lambda: self.world.profile_dir(self.req.user_sid), "cannot find this account's profile"
        )

        def same(a: str, b: str) -> bool:
            return ntpath.normcase(ntpath.normpath(a)) == ntpath.normcase(ntpath.normpath(b))

        if not same(spec.home, profile):
            self.stop("the move's home folder is not this account's profile; nothing was moved")
        if not same(spec.local, ntpath.join(profile, "AppData", "Local")):
            self.stop("the move's local folder is not this account's AppData; nothing was moved")

    def worker_roots(self) -> tuple[Path, Path]:
        """옮기기 없이 도는 작업을 멈출 때 쉬는지 보고 잠그는 두 뿌리 — 요청한 계정의 프로필과 그
        아래 `AppData` 의 `Local`(프로필은 `ProfileList` 에서 읽는다)."""
        profile = self.read(
            lambda: self.world.profile_dir(self.req.user_sid), "cannot find this account's profile"
        )
        base = Path(profile)
        return base, base / "AppData" / "Local"

    def quiesce_worker(self, label: str) -> None:
        """도는 워커 작업을 **바꾸기 전에** 옮기기와 같은 규칙으로 멈춘다(R1) — 등록이 곧 실행을
        일으킬 수 있고 지킴이를 끝내면 그 아래의 일도 끝나기 때문이다. 이미 꺼졌거나 서 있으면
        아무것도 하지 않는다. 상태를 읽지 못하면 멈춘다."""
        state = self.state_of(label)
        if state == "Disabled" and win_move.alive(_MoveWorld(self, self.world), label) is not False:
            # 꺼진 작업에도 도는 인스턴스가 남을 수 있다 — 모르면 도는 것으로 본다
            state = "Running"
        if state in ("Ready", "Disabled"):
            return
        if state != "Running":
            self.stop(
                f"the task {label} is {state or 'unreadable'}, so rcm cannot tell whether a job "
                "runs; it was not changed"
            )
        res = win_move.quiesce(_MoveWorld(self, self.world), label, state)
        for text in res.changed:
            self.mark(text)
        for text in res.lines:
            self.say(text)
        if res.code:
            self.stop(f"the task {label} was not replaced: its worker may be running a job")

    def move(self) -> None:
        """4.9 의 0~8. 작업 이름은 닫힌 목록에서만 받고, 다시 등록하는 것은 설정 경로뿐이다. 작업
        단계가 등록해 시작할 작업은 꺼 둔 채 두고(C1) `finish_move` 가 켜진 것을 확인한 뒤 표지를
        지운다."""
        spec = self.req.move
        assert spec is not None
        self.move_roots(spec)
        res = win_move.run(
            win_move.Spec(Path(spec.home), Path(spec.local)),
            _MoveWorld(self, self.world),
            defer=tuple(task.label for task in self.req.tasks),
        )
        self.deferred_off.update(res.deferred)
        for text in res.changed:
            self.mark(text)
        for text in res.lines:
            self.say(text)
        if res.moved:
            self.did(f"moved {', '.join(res.moved)} to the new place")
        if res.code:
            self.stop("rcm did not finish moving its files")

    def finish_move(self) -> None:
        """작업이 모두 최종 등록된 뒤 — 켜 있던 작업이 켜져 돌고 있는지 읽어 보고 표지를 지운다."""
        spec = self.req.move
        assert spec is not None
        if self.out.failed:
            self.stop(
                "the files were moved but a task step did not finish, so the move stays open; "
                "run the Windows installer again"
            )
        res = win_move.finish(
            win_move.Spec(Path(spec.home), Path(spec.local)), _MoveWorld(self, self.world)
        )
        for text in res.changed:
            self.mark(text)
        for text in res.lines:
            self.say(text)
        if res.code:
            self.stop("rcm did not finish turning its tasks on after the move")

    def move_task_check(self, label: str, configs: tuple[Path, ...]) -> tuple[str, str]:
        """옮기기가 만지려는 작업이 rcm 이 등록한 그 작업인가 — `ok` · `standby` · `problem`(까닭).
        같은 계정 · rcm 자신의 `Programs` 아래 프로그램 · 허락한 설정 경로를 가진 지킴이 줄이고,
        켜짐 여부만 빼고 PR7 의 `task_differences` 가 같다고 해야 한다(A4)."""
        try:
            raw = self.world.task_xml(label)
        except OSError as e:
            return "problem", f"it cannot be read ({e.strerror or e})"
        if raw is None:
            return "problem", "it is not there any more"
        try:
            found = core.task_facts(raw)
        except ValueError:
            return "problem", "it cannot be read as a task"
        role = "serve" if label.endswith(".server") else "worker"
        line = core.keeper_line(found.arguments)
        if line is None or line.role != role:
            return "problem", "it does not run rcm's keeper for this role"
        if line.standby:
            return "standby", ""
        if not _same_sid(self.sid_of(found.user), self.req.user_sid):
            return "problem", "it is for another account"
        if not self.under_programs(found.command):
            return "problem", "its program is not under rcm's own folder"
        norm = lambda text: ntpath.normcase(ntpath.normpath(text))  # noqa: E731
        if not any(norm(line.config) == norm(str(config)) for config in configs):
            return "problem", f"it reads {line.config}, which is not one of rcm's places"
        enabled = dict(found.settings).get("Enabled", "true").casefold() != "false"
        wanted = core.task_facts(
            core.task_xml(
                command=found.command,
                arguments=core.keeper_arguments(line.config, role),
                user=found.user,
                label=label,
                role="server" if role == "serve" else "worker",
                enabled=enabled,
            )
        )
        if words := self.differences(found, wanted):
            return "problem", f"{', '.join(words)} differ from what rcm registers"
        return "ok", ""

    def retarget_config(self, label: str, config: Path) -> None:
        """rcm 의 지킴이 작업 하나의 `--config` 만 새 경로로 바꿔 **꺼진 채** 등록한다(WM118). 같은
        계정 · 같은 프로그램 · 같은 역할이어야 하고, 설정 경로가 rcm 의 옛 기본 자리일 때만 한다 —
        `TaskSpec.replace` 를 넓히지 않고 옮기기가 이름으로 따로 한다(RC15)."""
        raw = self.read(lambda: self.world.task_xml(label), f"cannot read the task {label}")
        if raw is None:
            return
        try:
            found = core.task_facts(raw)
        except ValueError:
            raise _Stop(f"the task {label} cannot be read; it was not changed") from None
        line = core.keeper_line(found.arguments)
        role = "serve" if label.endswith(".server") else "worker"
        if (
            line is None
            or line.standby
            or line.role != role
            or not _same_sid(self.sid_of(found.user), self.req.user_sid)
        ):
            self.say(
                f"the task {label} is not rcm's own keeper for this account; it was not changed"
            )
            return
        assert self.req.move is not None
        old = Path(self.req.move.home) / ".config" / "rcm" / win_move.TASK_CONFIG[label]
        if os.path.normcase(os.path.normpath(line.config)) != os.path.normcase(
            os.path.normpath(old)
        ):
            self.say(
                f"the task {label} reads {line.config}, not rcm's old place; it was not changed"
            )
            return
        xml = core.task_xml(
            command=found.command,
            arguments=core.keeper_arguments(str(config), role),
            user=found.user,
            label=label,
            role="server" if role == "serve" else "worker",
            enabled=False,  # mutcheck: win-retarget-registers-enabled
        )
        wanted = core.task_facts(xml)
        self.register(label, xml, wanted, True)

    def sshd(self) -> None:
        spec = self.req.sshd
        assert spec is not None

        def get() -> dict[str, Any] | None:
            ssh = self.store.snapshot().get("ssh")
            item = ssh.get("sshd") if isinstance(ssh, dict) else None
            return dict(item) if isinstance(item, dict) else None

        def put(doc: dict[str, Any]) -> None:
            self.store.update(lambda d: d.setdefault("ssh", {}).__setitem__("sshd", dict(doc)))

        self.risky = True
        if spec.action == "remove":
            res = win_sshd.remove(self.world.sshd_world(), win_sshd.Record(get, put))
            if res.removed:
                self.store.update(lambda d: d.get("ssh", {}).pop("sshd", None))
                res.changed.append("dropped the OpenSSH server from the record")
        else:
            res = win_sshd.run(self.world.sshd_world(), win_sshd.Record(get, put), spec.user)
        self.risky = False
        for text in res.changed:
            self.mark(text)
        for text in res.lines:
            self.say(text)
        if not res.ok:
            self.stop(res.lines[-1] if res.lines else "the OpenSSH server could not be set up")
        if res.changed:
            self.did(
                "removed the OpenSSH server"
                if spec.action == "remove"
                else "set up the OpenSSH server for keys only"
            )

    def recorded_pair(self) -> str | None:
        """`installed.json` 에 적힌 관리자 키의 짝 — 빼는 줄은 rcm 처럼 보이는 첫 줄이 아니라 이
        짝의 줄이다(MED-14). 기록이 없으면 None."""
        ssh = self.store.snapshot().get("ssh")
        item = ssh.get("admin_key") if isinstance(ssh, dict) else None
        pair = item.get("pair_id") if isinstance(item, dict) else None
        return pair if isinstance(pair, str) else None

    def recorded_fingerprint(self) -> str | None:
        """`installed.json` 에 적힌 관리자 키의 지문(R4) — 빼는 줄은 이 키의 줄이다."""
        ssh = self.store.snapshot().get("ssh")
        item = ssh.get("admin_key") if isinstance(ssh, dict) else None
        fingerprint = item.get("fingerprint") if isinstance(item, dict) else None
        return fingerprint if isinstance(fingerprint, str) else None

    @staticmethod
    def config_is_the_requesters(config: str, profile: str) -> bool:
        """키를 받아 올 설정은 요청한 계정의 프로필 안의 `worker.toml` 이다(A13) — 승격된 쪽은
        사용자가 쓸 수 있는 파일을 그 밖에서 열지 않는다."""
        if not profile or ntpath.basename(config).casefold() != "worker.toml":
            return False
        fold = lambda text: ntpath.normcase(ntpath.normpath(text))  # noqa: E731
        base = fold(profile).rstrip("\\") + "\\"
        return fold(config).startswith(base)

    def admin_key(self) -> None:
        spec = self.req.admin_key
        assert spec is not None
        world = self.world.key_world()
        key = None
        if spec.action == "fetch":
            # `--apply-ssh-key`(mode key)의 요청은 계정이 비어 있다 — account() 가 승격한 토큰의
            # SID 와 기록한 SID 가 같다고 확인했으므로 그 SID 로 프로필을 푼다(MED-R2-1)
            sid = self.world.token_sid() if self.req.mode == "key" else self.req.user_sid
            profile = self.read(
                lambda: self.world.profile_dir(sid), "cannot find this account's profile"
            )
            if not self.config_is_the_requesters(spec.config, profile):
                self.say(
                    "the worker configuration is not in the requesting account's profile, so no "
                    "key was asked for; run rcm setup --apply-ssh-key from an administrator "
                    "window later"
                )
                if self.req.mode == "key":
                    self.stop("the main computer's key was not requested; nothing was changed")
                return
            key = self.world.fetch_main_key(spec, profile)
            if key is None and self.req.mode == "key":  # mutcheck: win-key-mode-fetch-failure-ok
                self.stop("the main computer's key was not received; nothing was changed")
            if key is None:  # 받지 못했다 — 설치는 이어 간다. `--apply-ssh-key` 가 뒤에 넣는다
                self.say(
                    "the main computer's key was not received; run rcm setup --apply-ssh-key "
                    "from an administrator window later"
                )
                return
        elif spec.action == "set":
            key = spec.key()
        res = (
            akey.remove(world, self.recorded_pair(), self.recorded_fingerprint())
            if spec.action == "remove"
            else akey.apply(world, key, self.recorded_pair(), self.recorded_fingerprint())
        )
        for text in res.changed:
            self.mark(text)
        for text in res.lines:
            self.say(text)
        if not res.ok:
            self.stop(res.lines[-1] if res.lines else "the administrator key was not written")

        def record(doc: dict[str, Any]) -> None:
            ssh = doc.setdefault("ssh", {})
            if spec.action == "remove":
                ssh.pop("admin_key", None)
            else:
                ssh["admin_key"] = res.record

        if spec.action == "remove" or res.record is not None:
            self.store.update(record)
            self.mark("wrote the administrator key into the record")
        if res.changed:
            self.did(
                "took the rcm key out of the administrators' key file"
                if spec.action == "remove"
                else "put the key into the administrators' key file"
            )

    # 되돌리기(WM126 · WM128 · WM138 · WM139)

    def revert(self) -> None:
        doc = self.store.snapshot()  # mutcheck: win-elevated-trusts-user-state
        for entry in _section(doc, "firewall", "rules"):
            if self.deferred(entry):
                continue
            self.unmake(entry)
        for entry in _section(doc, "network", "profiles"):
            self.unchange(entry)

    def deferred(self, entry: Any) -> bool:
        """서버를 새 포트로 다시 설정하는 길이면 옛 TCP 규칙은 첫 되돌리기가 지우지 않는다 — 돌고
        있는 옛 서버가 아직 그 포트로 듣는다. 방화벽 단계가 새 서버를 확인한 뒤에 지운다(HIGH-4)."""
        name = entry.get("name") if isinstance(entry, dict) else None
        if self.req.mode != "setup" or self.req.port is None or not isinstance(name, str):
            return False
        if installed.tcp_port(name) in (None, self.req.port):
            return False
        self.say(f"firewall rule {name} (the old port) stays until the server runs on the new port")
        return True

    def drop(self, name: str, key: str, entry: Any, *, ledger: bool = True) -> None:
        """기록에서 항목을 지운다. 이번 실행이 방금 적은 의도를 거두는 것만 `ledger=False` 다 —
        그 밖의 기록 고침은 바꾼 일이다."""
        self.store.update(lambda d: _remove_entry(d, name, key, entry))
        if ledger:
            self.mark(f"dropped a record of the {name} section")

    def record_rule(self, name: str, state: str) -> None:
        self.store.update(
            lambda d: _upsert(d, "firewall", "rules", {"name": name, "state": state}, ("name",))
        )
        if state != "intent":  # 의도는 아직 바뀐 것이 아니다
            self.mark(f"recorded the firewall rule {name} as {state}")

    def unmake(self, entry: Any) -> None:
        """기록된 규칙 하나를 지운다 — 기록이 이름을 대고, 이름이 맞고, 만들었거나 받아들였다고
        끝까지 적혀 있고(`created` · `adopted`), 그 이름의 규칙이 rcm 이 만든 모양일 때만. 의도만
        남은 항목은 지우지 않고 읽어서 매듭짓는다(H6)."""
        name = entry.get("name") if isinstance(entry, dict) else None
        why = installed.rule_problem(name)  # mutcheck: win-firewall-name-not-validated
        if why is not None:
            self.say(f"{why}; it was left alone and dropped from the record")
            self.drop("firewall", "rules", entry)
            return
        if entry.get("state") not in ("created", "adopted"):
            self.settle(entry, name)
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
        self.risky = True
        try:
            self.world.firewall_remove(name)
        except winapi.MayHaveHappened as e:
            self.unsure(f"removing the firewall rule {name} did not finish ({e.strerror or e})")
        except OSError as e:
            left = self.read(lambda: self.world.firewall_rule(name), f"cannot read rule {name}")
            if left:
                self.risky = False
                self.stop(f"cannot remove rule {name} ({e.strerror or e})")
        if self.read(lambda: self.world.firewall_rule(name), f"cannot read rule {name}"):
            self.risky = False
            self.stop(f"firewall rule {name} is still there after it was removed")
        self.risky = False  # 지워졌음을 읽었다
        self.mark(f"removed the firewall rule {name}")
        self.did(f"removed firewall rule {name}")
        self.drop("firewall", "rules", entry)

    def settle(self, entry: dict[str, Any], name: str) -> None:
        """만들다 만 기록(의도)을 읽어서 매듭짓는다 — 규칙이 없으면 의도를 버리고, 다른 규칙이면
        건드리지 않고 버리고, rcm 이 만든 모양이면 「만들었다」로 적되 지우지는 않는다(H6). 이
        규칙을 rcm 이 만들었는지 남의 것을 받아들였는지 그때는 적히지 않았다."""
        rule = self.read(lambda: self.world.firewall_rule(name), f"cannot read rule {name}")
        if rule is None:
            self.say(
                f"firewall rule {name}: an earlier setup stopped before it was made; the "
                "unfinished record was dropped"
            )
            self.drop("firewall", "rules", entry)
            return
        wrong = rule_differences(name, rule)
        if wrong:
            self.say(
                f"firewall rule {name} is not the one rcm makes ({', '.join(wrong)} differ); it "
                "was left alone and the unfinished record was dropped"
            )
            self.drop("firewall", "rules", entry)
            return
        self.record_rule(name, "created")
        self.soft(
            f"firewall rule {name} is there, and an earlier setup stopped before it knew whether "
            "rcm made it; it matches the rule rcm makes, so it is now recorded as made — run "
            "`rcm setup --revert-network` again to remove it"
        )

    def unchange(self, entry: Any) -> None:
        """기록된 망 하나를 되돌린다 — 같은 GUID · 같은 이름이고 범주가 우리가 바꾼 값 그대로일
        때만. 그 망이 지금 그 어댑터에 없으면 그 망의 상태는 모른다 — 기록을 둔다(M1)."""
        item = entry if isinstance(entry, dict) else {}
        guid, name, before, after = (item.get(k) for k in ("guid", "name", "before", "after"))
        if not _known_network(item):
            self.say("a recorded network is not of the known form; it was dropped from the record")
            self.drop("network", "profiles", entry)
            return
        if item["state"] == "intent":  # 바꾸려다 만 기록 — 프로필을 읽어 매듭짓는다(HIGH-2)
            self.settle_intent(item, entry, reverting=True)
            return
        kept = {_identity({"guid": k.guid, "name": k.name}, _NETWORK_BY) for k in self.req.keep}
        if self.req.keep_all or _identity(item, _NETWORK_BY) in kept:  # mutcheck: win-keep-ignored
            self.net(guid, name, "kept")
            self.say(
                f"network {_clean(name)} stays Private (kept); its record was kept"  # mutcheck: win-kept-line-claims-request  # noqa: E501
            )
            return
        here = [p for p in self.profiles() if p["guid"].casefold() == guid.casefold()]
        same = [p for p in here if p["name"] == name]  # mutcheck: win-network-matched-by-guid-alone
        if len(same) != 1:  # 연결돼 있지 않다 — 기록을 두고 실패로 말한다. 붙은 뒤 다시 한다(F3)
            if same:
                detail = "listed more than once now"
            elif here:  # mutcheck: win-renamed-network-forgotten
                detail = f"the adapter is on {_clean(here[0]['name'])} now"
            else:
                detail = "no network is on that adapter now"
            self.net(guid, name, "not-connected")
            self.soft(  # mutcheck: win-not-connected-network-succeeds
                f"network {_clean(name)} {guid} not reverted: not connected now ({detail}); its "
                "record was kept — connect to it and run `rcm setup --revert-network` again"
            )
            return  # mutcheck: win-not-connected-network-forgotten
        found = same[0]
        if found["category"] != after:  # 같은 망의 범주가 이미 달라졌다 — 되돌릴 것이 없다
            self.net(guid, name, "left")
            self.say(f"network {_clean(name)} is no longer {after}; it was left as it is")
            self.drop("network", "profiles", entry)
            return
        self.risky = True
        state, why = self.apply_category(found["index"], guid, name, before, after)
        if state == "done":
            self.risky = False
            self.net(guid, name, "restored")
            self.mark(f"set the network {_clean(name)} back to {before}")
            self.did(f"network {_clean(name)} is {before} again")
            self.drop("network", "profiles", entry)
        elif state == "same":
            self.risky = False
            self.net(guid, name, "failed")
            self.soft(
                f"network {_clean(name)} not reverted ({_clean(why)}); it is still {after}, and "
                "its record was kept"
            )
        else:
            self.net(guid, name, "failed")
            self.soft_unknown(
                f"the network {_clean(name)} may have been set to {before} ({_clean(why)})"
            )

    def net(self, guid: str, name: str, result: str) -> None:
        """망 하나의 되돌린 결과를 요약에 싣는다 — 설치 쪽이 읽은 대로 말한다."""
        if self.out.networks is not None:
            self.out.networks.append({"guid": guid, "name": name, "result": result})

    def intents(self) -> list[dict[str, Any]]:
        asked = {_identity({"guid": c.guid, "name": c.name}, _NETWORK_BY) for c in self.req.network}
        return [
            e
            for e in _section(self.store.snapshot(), "network", "profiles")
            if isinstance(e, dict)
            and e.get("state") == "intent"
            and _known_network(e)
            and _identity(e, _NETWORK_BY) not in asked
        ]

    def settle_networks(self) -> None:
        """보통의 setup 이 요청과 상관없이 매듭짓지 못한 망 의도를 읽어서 매듭짓는다(HIGH-2). 읽지
        못하면 기록을 두고 말만 한다 — 이 setup 이 하려던 일은 계속한다."""
        for entry in self.intents():
            try:
                self.settle_intent(entry, entry, reverting=False)
            except _Unknown:
                raise
            except _Stop as e:
                self.say(f"{e.text}; the unfinished network record was kept")

    def settle_intent(self, item: dict[str, Any], entry: Any, *, reverting: bool) -> None:
        """바꾸려다 만 기록(의도)을 그 망의 프로필을 읽어 매듭짓는다 — 읽지 않고 지우면 망이
        Private 인 채로 복구 기록만 사라진다(HIGH-2). 지금 Private 이면 바꾼 것으로 올려
        두지 않고 의도로 둔 채 말한다(되돌리기는 실패로 말한다), Public 이면 효과가 없었으니 지우고,
        연결돼 있지 않거나 읽지 못하면 기록을 둔다."""
        guid, name, before, after = (item[k] for k in ("guid", "name", "before", "after"))
        here = [p for p in self.profiles() if p["guid"].casefold() == guid.casefold()]
        same = [p for p in here if p["name"] == name]
        if len(same) != 1:
            if same:
                detail = "listed more than once now"
            elif here:
                detail = f"the adapter is on {_clean(here[0]['name'])} now"
            else:
                detail = "no network is on that adapter now"
            self.net(guid, name, "not-connected")
            text = (
                f"network {_clean(name)} {guid}: an earlier setup stopped before it knew whether "
                f"it set it to {after}, and it is not connected now ({detail}); its record was kept"
            )
            if reverting:
                self.soft(text + " — connect to it and run `rcm setup --revert-network` again")
            else:
                self.say(text)
            return
        category = same[0]["category"]
        if category == after:
            # 풀지 못한 의도는 「지금 Private 이다」만으로 rcm 이 바꿨다는 증거가 아니다 — 사용자가
            # 바꿨을 수도 있다. 어느 길로도 바꾼 것으로 올리지 않는다. 바꿈은 이번 실행이 직접
            # 확인한 `set_private` 만 적는다(N6 · R8-1)
            self.net(guid, name, "unresolved")
            text = (
                f"network {_clean(name)} is {after}, and an earlier setup stopped before it knew "
                "whether it set it; it was left as it is and its record was kept — if rcm set "
                f"it, set it back to {before} in the Windows network settings, then run "
                "`rcm setup --revert-network` again to drop the record"
            )
            if reverting:
                self.soft(text)
            else:
                self.say(text)
            return
        self.net(guid, name, "left")
        if category == before:
            self.say(
                f"a network change that never finished ({_clean(name)}) did not take effect; the "
                "unfinished record was dropped"
            )
        else:
            self.say(
                f"a network change that never finished ({_clean(name)}): the network is "
                f"{category} now and was left as it is; the unfinished record was dropped"
            )
        self.drop("network", "profiles", entry)

    def apply_category(
        self, index: int, guid: str, name: str, want: str, was: str
    ) -> tuple[str, str]:
        """범주를 바꾸고 **다시 읽어** 결과를 가른다: `done`(그 망이 `want` 가 됐다) · `same`(그
        망이 여전히 `was` 다) · `unknown`(읽지 못했거나 어느 쪽도 아니다). 바꾸는 호출이 오류를
        냈어도 읽은 결과가 앞선다(H3 · H4)."""
        failure: OSError | None = None
        try:
            self.world.set_category(index, want)  # mutcheck: win-profile-name-in-command
        except OSError as e:
            failure = e
        reason = str(failure.strerror or failure) if failure else ""
        try:
            now = [
                p
                for p in self.world.profiles()
                if p["guid"].casefold() == guid.casefold() and p["name"] == name
            ]
        except OSError as e:
            return "unknown", f"it cannot be read back: {e.strerror or e}"
        if len(now) == 1 and now[0]["category"] == want:
            return "done", reason
        if len(now) == 1 and now[0]["category"] == was:
            return "same", reason or "the category did not change"
        return "unknown", reason or "the network cannot be told apart after the change"

    def profiles(self) -> list[dict]:
        return self.read(self.world.profiles, "cannot read the network profiles")

    # 작업(WM42)

    def judge(self, spec: TaskSpec, *, prepare: bool = False) -> _TaskJudgement:
        """등록할 작업과 있는 작업을 견주어 어떻게 할지 정한다 — 읽기뿐이고 아무것도 바꾸지 않는다.
        바꿀 수 없으면 여기서 멈춘다. 작업 단계가 바꾸기 전에 모든 작업에 이것을 먼저 부른다(R3)."""
        label, user = spec.label, spec.user
        if not _same_sid(self.sid_of(user), self.req.user_sid):
            self.stop(f"the task {label} is for another account than this setup runs for")
        xml = core.task_xml(
            command=spec.command,
            arguments=spec.arguments,
            user=user,
            label=label,
            role=spec.role,
        )
        wanted = core.task_facts(xml)  # 등록할 파일이 말하는 것 — 견주는 쪽이 같은 읽기를 쓴다(M2)
        raw = self.read(lambda: self.world.task_xml(label), f"cannot read the task {label}")
        found = None
        if raw is not None:
            try:
                found = core.task_facts(raw)
            except ValueError:
                found = core.TaskFacts("", "", "", "", ())
        words = self.differences(found, wanted) if found is not None else []
        if words and prepare and found is not None and self.plain_form(spec, found):
            words = []  # 대기 줄이 아닌 같은 설정의 보통 지킴이 — 설정이 놓이면 같은 일을 한다
        # 옮기기가 이번 실행에서 꺼 둔 작업은 꺼져 있다는 것만 다르다 — 최종 등록이 켠다(C1)
        # 되돌리기가 꺼 둔 서버 작업을 교체하는 요청(`replace`)도 꺼짐만 다른 것은 같게 본다
        off = (
            found is not None
            and (label in self.deferred_off or spec.replace)
            and "settings" in words
            and self.only_off(found, wanted)
        )
        if off:
            words = [w for w in words if w != "settings"]
        replace = False
        if found is not None and (words or off):
            twin = keeper_twins(  # mutcheck: win-elevated-twin-not-replaced
                found, wanted, self.world.account_sid
            )
            if (
                twin
                or (off and not words)
                or (spec.replace and self.is_our_keeper(found, wanted, words))
            ):
                replace = True
            else:  # mutcheck: win-task-overwrites-foreign
                by_hand = (
                    f"schtasks /End /TN {label}",
                    f"schtasks /Delete /TN {label}",
                )
                self.stop(
                    f"the task {label} is not the one this setup registers ({', '.join(words)} "
                    "differ); it was not changed",
                    "If you do not need that task, type these in an administrator's PowerShell, "
                    "then run the setup again (the first line ends the program and its jobs):",
                    *(f"  {line}" for line in by_hand),
                )
        return _TaskJudgement(xml, wanted, found, words, off, replace)

    def preflight_tasks(self) -> None:
        """작업을 하나라도 바꾸기 전에 모두 살핀다 — 둘째가 거부되는데 첫째가 이미 바뀐 채로 멈추지
        않는다(MED-R2-2)."""
        for spec in self.req.tasks:
            self.judge(spec)
        for spec in self.req.prepare:
            self.judge(spec, prepare=True)

    def task(self, spec: TaskSpec, *, prepare: bool = False) -> None:
        label = spec.label
        j = self.judge(spec, prepare=prepare)
        xml, wanted, found, words, off, replace = j
        existed, replaced = found is not None, replace
        if found is not None and not words and not off:
            self.say(f"the task {label} is already registered")
        else:
            if replaced:
                self.say(
                    f"the task {label} is rcm's own and only its arguments differ; replacing it"
                )
            if replaced and spec.role == "worker":  # mutcheck: win-worker-replaced-without-idle
                self.quiesce_worker(label)
                self.quiesced.add(label)
            self.register(label, xml, wanted, existed)
        if prepare:  # mutcheck: win-prepared-task-is-started
            # 등록해 두기만 한다 — 시작은 메인 교체가 사용자 권한으로 한다(D1)
            self.out.tasks[label] = "registered"
            self.say(f"the task {label} is prepared; it was not started")
            return
        self.start(label, existed=existed, replaced=replaced)

    def only_off(self, found: core.TaskFacts, wanted: core.TaskFacts) -> bool:
        """설정이 **켜짐 여부만** 다르다(옮기기가 꺼 둔 작업)."""
        mine = {k: v.casefold() for k, v in found.settings if k != "Enabled"}
        theirs = {k: v.casefold() for k, v in wanted.settings if k != "Enabled"}
        return mine == theirs and dict(found.settings).get("Enabled") == "false"

    def plain_form(self, spec: TaskSpec, found: core.TaskFacts) -> bool:
        """같은 설정을 지키는 **보통** 지킴이 작업(대기 표시만 없다)이 이미 있다."""
        line = core.keeper_line(spec.arguments)
        if line is None:
            return False
        plain = core.task_facts(
            core.task_xml(
                command=spec.command,
                arguments=core.keeper_arguments(line.config, line.role, standby=False),
                user=spec.user,
                label=spec.label,
                role=spec.role,
            )
        )
        return not self.differences(found, plain)

    def register(self, label: str, xml: bytes, wanted: core.TaskFacts, replace: bool) -> None:
        """작업을 등록하고 **다시 읽어** 확인한다. 만들기가 끝난 바로 뒤에 적는다 — 읽기가 틀어져도
        등록은 일어났다(H1)."""
        self.risky = True
        try:
            self.world.task_create(label, xml, replace)
        except winapi.MayHaveHappened as e:
            self.unsure(f"registering the task {label} did not finish ({e.strerror or e})")
        except OSError as e:
            self.risky = False
            self.stop(f"cannot register the task {label} ({e.strerror or e})")
        self.mark(f"registered the task {label}")
        self.did(f"registered the task {label}")
        try:
            back = self.world.task_xml(label)
        except OSError as e:
            self.unsure(
                f"the task {label} was registered but cannot be read back ({e.strerror or e})"
            )
        try:
            facts = core.task_facts(back) if back is not None else None
        except ValueError:
            facts = None
        if facts is None or self.differences(facts, wanted):
            self.unsure(f"the task {label} was registered but what was read back is wrong")
        self.risky = False  # 등록을 읽어 확인했다

    def state_of(self, label: str) -> str | None:
        try:
            return self.world.task_state(label)
        except OSError:
            return None

    def confirm_running(self, label: str) -> str | None:
        """상태를 읽어 `Running` 인지 본다 — 시작한 직후엔 아직 `Ready` 일 수 있어 몇 번 읽는다."""
        state = None
        for look in range(_RUNNING_LOOKS):
            state = self.state_of(label)
            if state == "Running":
                break
            if look + 1 < _RUNNING_LOOKS:
                self.world.sleep(_RUNNING_PAUSE)
        return state

    def stopped_state(self, label: str) -> str | None:
        """돌고 있는 동안은 몇 번 기다려 읽는다. 읽지 못하면 거기서 멈춘다 — 멈춘 것을 본 것이
        아니다(HIGH-5)."""
        state = None
        for look in range(_RUNNING_LOOKS):
            state = self.state_of(label)
            if state != "Running":
                break
            if look + 1 < _RUNNING_LOOKS:
                self.world.sleep(_RUNNING_PAUSE)
        return state

    def start(self, label: str, *, existed: bool, replaced: bool) -> None:
        """작업이 새 설정으로 돌게 한다. 이미 돌고 있고 바꿀 것이 없으면 그대로 둔다. 서버가 다른
        포트로 바뀌었거나 작업을 바꿨거나 설치 쪽이 옛 설정과 다르다고 했으면 멈췄다 다시 띄운다
        (H11). 다시 띄웠다는 것은 **멈춘 상태를 읽고** 나서 **돈다는 상태를 읽은** 것이다(HIGH-5).
        「돈다」는 상태를 읽은 뒤에만 말한다(H10)."""
        pending = self.restart_pending(label)  # 앞선 실행이 다시 띄우다 만 것(N4)
        restart = existed and (replaced or self.port_changed or self.req.restart or pending)
        state = self.state_of(label)
        if restart and label in self.quiesced and state == "Running":
            # 옛 워커는 멈춘 것을 읽었다 — 지금 도는 것은 등록이 띄운 새 워커이니 다시 끝내지 않는다
            self.out.tasks[label] = "running"
            self.set_pending(label, False)
            return
        if restart and state == "Running" and not label.endswith(".server"):
            # 바꾸지 않고 다시 띄우는 워커도 쉬는 것을 보고 멈춘다
            self.quiesce_worker(label)
            self.quiesced.add(label)
            if self.state_of(label) == "Disabled":
                self.world.task_set_enabled(label, True)
            state = self.state_of(label)
        if state == "Running" and not restart:
            self.out.tasks[label] = "running"
            self.set_pending(label, False)
            return
        if restart:
            self.set_pending(label, True)  # 멈춘 뒤 도는 것을 읽을 때까지 지우지 않는다(N4)
            self.mark(f"recorded that the task {label} still has to be restarted")
            if state == "Running":
                self.risky = True
                try:
                    ended = self.world.task_end(label)
                except winapi.MayHaveHappened as e:
                    self.unsure(f"stopping the task {label} did not finish ({e.strerror or e})")
                if ended:  # 받아들인 것은 시도다 — 멈춘 것을 읽어야 「멈췄다」다
                    self.mark(f"asked the task {label} to stop")
                state = self.stopped_state(label)
                if ended and state in _STOPPED:
                    self.mark(f"stopped the task {label}")
                self.risky = False
            if state not in _STOPPED:
                self.restart_unconfirmed = True
                self.out.tasks[label] = "registered"
                self.soft(
                    f"restart required: the task {label} was not seen stopped, so it may still "
                    "run with its old settings — stop it (schtasks /End), check that it stopped, "
                    "and start it again"
                )
                return
        self.risky = True
        try:
            started = self.world.task_run(label)
        except winapi.MayHaveHappened as e:  # 시간 안에 답하지 않았다 — 시작됐는지 모른다(HIGH-6)
            self.unsure(f"starting the task {label} did not finish ({e.strerror or e})")
        state = self.confirm_running(label)
        if started or state == "Running":
            self.mark(f"started the task {label}")
        self.risky = False
        if state == "Running":
            self.out.tasks[label] = "running"
            # 새로 띄운 작업은 새 설정으로 돈다 — 쪽지가 있었으면 거둔다
            self.set_pending(label, False)
            self.say(f"the task {label} was started and is running")
        elif started:
            self.out.tasks[label] = "start-requested"
            self.say(f"the task {label} was asked to start, but it was not seen running yet")
        else:  # 시작하지 못했다고 확인했다 — 등록은 남고, 실패로 센다(HIGH-6)
            self.out.tasks[label] = "registered"
            self.soft(f"the task {label} could not be started now; it starts at the next boot")
        if restart and state != "Running":
            self.restart_unconfirmed = True
            self.soft(
                f"restart required: the task {label} was not seen running again with its new "
                "settings; start it (schtasks /Run) and check it runs"
            )

    def restart_pending(self, label: str) -> bool:
        items = self.store.snapshot().get("restart_pending")
        return isinstance(items, list) and label in items

    def set_pending(self, label: str, on: bool) -> None:
        """다시 띄워야 한다는 쪽지를 기록에 적거나 지운다 — 멈췄다 도는 것을 읽어야 지운다(N4)."""
        if self.restart_pending(label) is on:
            return

        def edit(doc: dict[str, Any]) -> None:
            items = [name for name in doc.get("restart_pending", ()) if name != label]
            if on:
                items.append(label)
            if items:
                doc["restart_pending"] = items
            else:
                doc.pop("restart_pending", None)

        self.store.update(edit)

    def is_our_keeper(
        self, found: core.TaskFacts, wanted: core.TaskFacts, words: list[str]
    ) -> bool:
        """rcm 의 열쇠지기 작업이고 **프로그램 경로만** 다르다(§13.15 RC15): 인자 목록은 그대로이고
        (인자가 다르면 다른 설정을 쓰는 서버일 수 있다) 옛 프로그램은 rcm 자신의 `Programs\\rcm`
        아래 파이썬이다. 새 프로그램으로 바꾸는 업그레이드만 이 길을 탄다."""
        head = ("-m", core.KEEPER_MODULE)
        if not (
            words == ["program"]
            and tuple(found.arguments) == tuple(wanted.arguments)
            and found.command.strip().casefold() != wanted.command.strip().casefold()
            and tuple(found.arguments[:2]) == head
            and tuple(wanted.arguments[:2]) == head
        ):
            return False
        return self.under_programs(found.command)

    def under_programs(self, command: str) -> bool:
        """`command` 가 이 사용자의 rcm 파이썬 폴더(`Programs\\rcm\\venv` 나
        `Programs\\rcm\\versions\\<판>\\venv`) 아래인가. 뿌리는 요청한 SID 의 프로필에서 읽는다 —
        사용자가 쓸 수 있는 환경을 믿지 않는다."""
        sid = self.req.user_sid
        roots = self.read(lambda: self.world.program_roots(sid), "cannot find rcm's folder")
        have = ntpath.normcase(ntpath.normpath(command.strip()))
        for root in roots:
            base = ntpath.normcase(ntpath.normpath(root))
            if not ntpath.isabs(base):
                continue
            rest = have[len(base) + 1 :] if have.startswith(base + "\\") else None
            if rest is None:
                continue
            parts = rest.split("\\")
            # rcm 이 두는 프로그램은 `venv\Scripts\python(w).exe` 뿐이다 — 찾은 작업이 가리킨 다른
            # 이름을 받아들이지 않는다(HIGH-15)
            if parts[0] == "venv" and len(parts) == 3 and parts[1] == "scripts":
                return parts[2] in _KEEPER_EXES
            if (
                parts[0] == "versions"
                and len(parts) == 5
                and parts[1]
                and parts[2:4] == ["venv", "scripts"]
            ):
                return parts[4] in _KEEPER_EXES
        return False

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
        for name, display, protocol, number in (tcp, FIREWALL_MDNS):
            self.make(name, display, protocol, number)  # 새 규칙을 먼저 만들어 확인한다
        for entry in _section(self.store.snapshot(), "firewall", "rules"):
            name = entry.get("name") if isinstance(entry, dict) else None
            # 포트가 바뀌면 기록된 옛 규칙 하나만 지운다. 표시 이름이 같은 남의 규칙은 둔다
            if isinstance(name, str) and installed.tcp_port(name) not in (None, port):
                # 옛 포트로 도는 서버가 아직 있을 수 있다 — 새 서버가 돈다고 읽어야 거둔다(H11 · N3)
                if self.restart_unconfirmed or not self.servers_run():
                    self.say(
                        f"firewall rule {name} (the old port) was kept: the server was not seen "
                        "running on the new port yet"
                    )
                    continue
                self.unmake(entry)  # mutcheck: win-firewall-removes-unrecorded-rule

    def servers_run(self) -> bool:
        """요청한 서버 작업이 모두 돈다고 읽었다 — 옛 TCP 규칙을 거둘 수 있는 증거다. 작업이 전에
        있었든 없었든 같다(N3). 서버 작업이 요청에 없으면 증거를 따질 대상이 없다."""
        labels = [t.label for t in (*self.req.tasks, *self.req.prepare) if t.role == "server"]
        return all(self.out.tasks.get(label) == "running" for label in labels)

    def make(self, name: str, display: str, protocol: str, port: int) -> None:
        recorded = [e for e in _section(self.store.snapshot(), "firewall", "rules")]
        entry = next((e for e in recorded if isinstance(e, dict) and e.get("name") == name), {})
        had = bool(entry)  # 이 실행이 처음 적는 의도인가(N6)
        if entry.get("state") in ("created", "adopted"):
            rule = self.read(lambda: self.world.firewall_rule(name), f"cannot read rule {name}")
            if rule is not None:
                # 있는 규칙은 로컬 주소도 제한이 없어야 준비된 것이다 — 준비 확인과 같다(G8)
                # mutcheck: win-prepare-accepts-a-restricted-recorded-rule
                if rule_differences(name, rule, local_address=True):
                    self.stop(
                        f"firewall rule {name} was changed by someone else; it was left alone"
                    )
                self.say(f"firewall rule {name} is in place")
                return
        self.record_rule(name, "intent")
        self.risky = True
        try:
            ok, why = self.world.firewall_new(
                name,
                display,
                protocol,
                port,
                "Any",  # mutcheck: win-firewall-rule-bound-to-program
            )
        except winapi.MayHaveHappened as e:
            self.unsure(f"making the firewall rule {name} did not finish ({e.strerror or e})")
        except OSError as e:
            ok, why = False, str(e.strerror or e)
        if not ok:
            if self.refused(name, why, had=had):
                return
        try:
            rule = self.world.firewall_rule(name)
        except OSError as e:
            self.unsure(
                f"the firewall rule {name} was made but cannot be read back ({e.strerror or e})"
            )
        if rule is None or rule_differences(name, rule):  # 읽어 보고서야 「만들었다」다(M10)
            self.unsure(f"the firewall rule {name} was made but what was read back is wrong")
        self.record_rule(name, "created")
        where = "Private and Domain networks"
        self.did(f"made the firewall rule {name} ({protocol} {port}, {where})")

    def refused(self, name: str, why: str, *, had: bool = True) -> bool:
        """만들기가 실패했다고 답했다. 같은 이름의 같은 규칙이 이미 있다는 오류만 받아들인다(WM153,
        True). 다른 오류는 규칙을 읽어 없을 때만 「바뀌지 않았다」고 하고, 있으면 모른다(H7)."""
        mark = {"name": name, "state": "intent"}
        try:
            rule = self.world.firewall_rule(name)
        except OSError as e:
            self.unsure(
                f"making the firewall rule {name} failed ({_clean(why)}) and it cannot be read "
                f"({e.strerror or e})"
            )
        duplicate = isinstance(why, winnet.Duplicate)  # 글이 아니라 구조로 안다(N10)
        # mutcheck: win-prepare-adopts-a-restricted-rule
        if duplicate and rule is not None and not rule_differences(name, rule, local_address=True):
            self.record_rule(name, "adopted")
            self.risky = False
            self.say(f"firewall rule {name} was already there and is the same; it was adopted")
            return True
        if rule is None:
            self.drop("firewall", "rules", mark, ledger=had)
            # 의도를 거두지 못하면 기록이 남는다 — 바뀌지 않았다고 말하지 않는다(N6)
            self.risky = False
            self.stop(f"cannot make the firewall rule {name} ({_clean(why)})")
        if duplicate:  # 같은 이름의 다른 규칙 — 건드리지 않는다
            self.drop("firewall", "rules", mark, ledger=had)
            self.risky = False
            self.stop(
                f"a firewall rule named {name} is already there and is not the one rcm "
                "makes; it was left alone"
            )
        self.unsure(
            f"making the firewall rule {name} failed ({_clean(why)}), but a rule of that name "
            "is there"
        )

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
                if self.intent_of(guid, name):  # 앞선 실행이 못 매듭진 기록(H3)
                    self.say(
                        f"network {_clean(name)} is already Private; an earlier unresolved record "
                        "of it was kept as it was"
                    )
                else:
                    self.say(f"network {_clean(name)} is already Private")
            elif profile["category"] != "Public":
                self.say(
                    f"network {_clean(name)} is {profile['category']}, not Public; "
                    "it was left as it is"
                )
            else:
                self.set_private(guid, name, profile)

    def intent_of(self, guid: str, name: str) -> bool:
        who = _identity({"guid": guid, "name": name}, _NETWORK_BY)
        return any(
            _identity(e, _NETWORK_BY) == who and e.get("state") == "intent"
            for e in _section(self.store.snapshot(), "network", "profiles")
            if isinstance(e, dict)
        )

    def record_network(self, guid: str, name: str, state: str) -> None:
        entry = {"guid": guid, "name": name, "before": "Public", "after": "Private", "state": state}
        self.store.update(lambda d: _upsert(d, "network", "profiles", entry, _NETWORK_BY))
        if state == "changed":  # 의도는 아직 바뀐 것이 아니다. 매듭지은 기록은 바꾼 일이다(N1)
            self.mark(f"recorded the network {_clean(name)} as changed")

    def has_network_record(self, guid: str, name: str) -> bool:
        who = _identity({"guid": guid, "name": name}, _NETWORK_BY)
        return any(
            _identity(e, _NETWORK_BY) == who
            for e in _section(self.store.snapshot(), "network", "profiles")
            if isinstance(e, dict)
        )

    def set_private(self, guid: str, name: str, profile: dict) -> None:
        had = self.has_network_record(guid, name)  # 이 실행이 처음 적는 의도인가(N6)
        self.record_network(guid, name, "intent")
        index = profile["index"]  # 방금 다시 읽은 정수 색인 — 이름은 명령에 가지 않는다
        self.risky = True
        state, why = self.apply_category(index, guid, name, "Private", "Public")
        if state == "done":
            self.record_network(guid, name, "changed")
            self.did(f"network {_clean(name)} is Private now (it was Public)")
            return
        if state == "same":  # 다시 읽으니 아직 Public 이다 — 바뀌지 않았다. 의도를 버린다
            intent = {
                "guid": guid,
                "name": name,
                "before": "Public",
                "after": "Private",
                "state": "intent",
            }
            self.drop("network", "profiles", intent, ledger=had)
            # 의도를 거두지 못하면 기록이 남는다 — 바뀌지 않았다고 말하지 않는다(N6)
            self.risky = False
            self.stop(f"cannot set the network {_clean(name)} to Private ({_clean(why)})")
        self.unsure(
            f"the network {_clean(name)} may have been set to Private ({_clean(why)}); "
            "its intent record was kept"
        )


def run(req: Request, world: Any, store: installed.Store) -> Outcome:
    """요청 하나를 한다. 아무것도 하기 전에 꼴을 본다(코드 2). 처음 실패에서 멈추고 요약을
    남긴다."""
    why = problem(req)
    if why is not None:
        text = f"the request is not valid: {why}"
        return Outcome(2, [text], failed=[text])
    out: Outcome | None = None
    try:
        with store.operation():  # 한 번에 하나의 승격된 일만(H14)
            out = _run_locked(req, world, store)
    except (installed.Refused, OSError) as e:
        if out is None:  # 잠금을 쥐지 못했다 — 아무것도 바꾸지 않았고 요약도 쓰지 않는다
            text = _clean(str(e))
            return Outcome(
                1, [text], failed=[text], refused=True, unwritten=True, lock_refused=True
            )
        # 일은 끝났고 잠금을 놓다가 실패했다 — 결과를 잃지 않고 정리 실패로 더한다(R5)
        text = _clean(f"the administrator-step lock could not be released ({e.strerror or e})")
        out.failed.append(text)
        out.lines.append(text)
        out.code = 1
        _write_summary(req, store, out)  # 설치 쪽이 읽는 요약에도 정리 실패를 싣는다(N12)
    assert out is not None
    return out


def _run_locked(req: Request, world: Any, store: installed.Store) -> Outcome:
    out = Outcome(0, networks=[])
    runner = _Run(req, world, store, out)

    def unknown(reason: str, *lines: str) -> None:
        name = runner.current
        if name and name not in out.unknown_steps:
            out.unknown_steps.append(name)
        text = _unknown_text(name, reason)
        out.failed.append(_clean(text))
        out.lines.append(_clean(text))
        out.lines.extend(_clean(line) for line in lines)

    try:
        runner.go()
    except _Unknown as e:
        unknown(e.text, *e.lines)
    except _Stop as e:
        out.failed.append(_clean(e.text))
        out.lines.append(_clean(e.text))
        out.lines.extend(_clean(line) for line in e.lines)
    except (installed.Refused, OSError) as e:
        if isinstance(e, installed.Refused):
            reason = str(e)
        else:
            reason = f"the record could not be updated ({e.strerror or e})"
        if runner.current and runner.risky:  # 바꾸는 호출 뒤에 기록이 틀어졌다 — 바뀌었을 수 있다
            unknown(reason)
        else:
            out.failed.append(_clean(reason))
            out.lines.append(_clean(reason))
    if runner.pending and out.failed:  # 멈춘 뒤 시도하지 못한 일(WM154 · F7)
        out.not_done = list(runner.pending)
        out.lines.append(f"not done: {', '.join(out.not_done)}")
    if runner.noted and out.failed and not out.changed and not out.unknown_steps:
        try:  # 장부가 비었다 — 설치 쪽이 설정을 되돌리니 다시 띄우라는 쪽지도 거둔다(N4)
            runner.take_back_notes()
        except (installed.Refused, OSError) as e:  # 쪽지가 기록에 남았다 — 바뀐 채다
            runner.mark("the restart note stays in the record")
            out.lines.append(_clean(f"the restart note could not be taken back ({e})"))
    if runner.claimed and out.failed and not out.changed and not out.unknown_steps:
        try:  # 장부가 비었다 — 아무것도 바꾸지 못했다. 처음 적은 워커 계정을 풀어 준다(M5)
            runner.unclaim()
        except (installed.Refused, OSError) as e:  # 계정 표시가 기록에 남았다 — 바뀐 채다(N6)
            runner.mark("the worker account claim stays in the record")
            out.lines.append(_clean(f"the worker account claim could not be undone ({e})"))
    out.code = 1 if out.failed else 0
    out.seal()
    _write_summary(req, store, out)
    return out


def _write_summary(req: Request, store: installed.Store, out: Outcome) -> None:
    """요약(`last-elevated.json`)을 쓴다. 잠금을 놓다 실패해 `out` 이 바뀌면 같은 곳이 다시
    쓴다."""
    for note in store.notes:  # 믿지 못한 폴더를 옮겼다는 알림도 요약에 싣는다(M13)
        if _clean(note) not in out.lines:
            out.lines.append(_clean(note))
    summary = {
        "run_id": req.run_id,
        "status": "failed" if out.failed else "done",
        "done": out.done,
        "failed": out.failed,
        "not_done": out.not_done,
        "finished": out.finished,
        "unknown": out.unknown_steps,
        "changed": out.changed,
        "networks": out.networks,
        "tasks": out.tasks,
        "lines": out.lines,
    }
    try:
        store.write_result(summary, wait=5.0)
    except (installed.Refused, OSError) as e:
        text = _clean(f"the summary could not be written ({e})")
        out.lines.append(text)
        out.unwritten = True
        out.refused = store.refused  # 기록을 믿지 못해서 거절했다면 아무것도 바꾸지 않았다(M13)
        if not out.code:  # 요약이 없으면 설치 쪽이 결과를 읽지 못한다 — 성공이 아니다(R5)
            out.failed.append(text)
            out.code = 1
    else:
        out.unwritten = False


# ── 진짜 세계 ────────────────────────────────────────────────────────────────


class RealWorld(winnet.Real):
    """작업 스케줄러 · 계정은 이 클래스가, 방화벽 · 망은 `winnet.Real` 이 한다."""

    def __init__(self, store: installed.Store) -> None:
        self.store = store

    def token_sid(self) -> str:
        return winapi.user_sid()  # 승격된 토큰의 SID

    def account_sid(self, name: str) -> str:
        return winapi.account_sid(name)

    def profile_dir(self, sid: str) -> str:
        """이 SID 계정의 프로필 폴더 — `ProfileList` 에서 읽는다(환경 변수 아님)."""
        return winapi.profile_path(sid)

    def program_roots(self, sid: str) -> tuple[str, ...]:
        """이 SID 계정의 `Programs\rcm` — 프로필은 `ProfileList` 에서 읽는다(환경 변수 아님)."""
        return (ntpath.join(winapi.profile_path(sid), "AppData", "Local", "Programs", "rcm"),)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def _schtasks(self, *arguments: str) -> subprocess.CompletedProcess[bytes]:
        program = Path(winapi.system_folder()) / "schtasks.exe"
        environment = winapi.clean_environment()  # 사용자가 바꿀 수 있는 환경을 물려주지 않는다(N2)
        try:
            return subprocess.run(
                [str(program), *arguments],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                creationflags=winapi.CREATE_NO_WINDOW,
                timeout=60,
                check=False,
                env=environment,
            )
        except subprocess.TimeoutExpired:  # 일이 시작됐다 — 끝났는지는 모른다
            raise winapi.MayHaveHappened("schtasks did not answer within 60 seconds") from None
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

    def task_set_enabled(self, label: str, enabled: bool) -> None:
        """작업을 켜거나 끈다(옮기기의 1 · 7). 못 하면 `OSError`."""
        done = self._schtasks("/Change", "/TN", label, "/ENABLE" if enabled else "/DISABLE")
        if done.returncode != 0:
            raise OSError(winnet.error_text(done.stderr + done.stdout) or "schtasks failed")

    def sshd_world(self) -> Any:
        from . import win_real

        return win_real.Sshd(self)

    def fetch_main_key(self, spec: AdminKeySpec, profile: str | None = None) -> akey.Key | None:
        from . import win_real

        return win_real.fetch_main_key(spec.config, profile=profile)

    def key_world(self) -> Any:
        from . import win_real

        return win_real.Keys(self)

    def task_run(self, label: str) -> bool:
        """`/Run` 이 받아들여졌나. 시간 안에 답하지 않은 것은 거짓이 아니라 모름이다(HIGH-6)."""
        try:
            return self._schtasks("/Run", "/TN", label).returncode == 0
        except winapi.MayHaveHappened:
            raise
        except OSError:
            return False

    def task_instances(self, label: str) -> int:
        """작업 스케줄러가 말하는 이 작업의 돌고 있는 인스턴스 수(꺼진 작업도 센다). 못 읽으면
        `OSError`."""
        if not label.replace(".", "").replace("-", "").isalnum():
            raise ValueError("not a plain task name")
        text = self._ps(
            winnet.PREAMBLE + "$s = New-Object -ComObject Schedule.Service\n$s.Connect()\n"
            f"$s.GetRunningTasks(1) | Where-Object {{ $_.Name -eq '{label}' }} | "
            "ForEach-Object { [string]$_.EnginePID }\n"
        )
        return len(text.split())

    def task_end(self, label: str) -> bool:
        """`/End` 가 받아들여졌나. 돌지 않는 작업은 실패로 답한다 — 부른 쪽이 상태를 읽어 가른다."""
        try:
            return self._schtasks("/End", "/TN", label).returncode == 0
        except winapi.MayHaveHappened:
            raise
        except OSError:
            return False


class _MoveWorld:
    """`win_move.run` 이 보는 세계 — 작업은 승격된 세계(`world`)가, 파일 · 잠금 · 쉬는지는
    `win_real` 이 한다. 작업을 새 설정으로 다시 등록하는 일만 `_Run` 이 한다(`retarget_config`)."""

    def __init__(self, run: _Run, world: Any) -> None:
        self.run, self.world = run, world

    def _roots(self) -> tuple[Path, Path]:
        spec = self.run.req.move
        if spec is not None:
            return Path(spec.home), Path(spec.local)
        return self.run.worker_roots()

    def same_volume(self, a: Path, b: Path) -> bool:
        return (
            os.path.splitdrive(os.path.abspath(a))[0].casefold()
            == os.path.splitdrive(os.path.abspath(b))[0].casefold()
            and os.stat(a).st_dev == os.stat(b).st_dev
        )

    def task_state(self, label: str) -> str | None:
        return self.world.task_state(label)

    def task_set_enabled(self, label: str, enabled: bool) -> None:
        self.world.task_set_enabled(label, enabled)

    def task_end(self, label: str) -> bool:
        return self.world.task_end(label)

    def task_alive(self, label: str) -> bool | None:
        """돌고 있는 인스턴스가 있나 — 끈 작업의 상태는 `Disabled` 로만 읽힐 수 있어서 세계가
        인스턴스를 직접 보면 그것을 쓴다. 모르면 None."""
        look = getattr(self.world, "task_instances", None)
        if look is not None:
            try:
                return look(label) > 0
            except (OSError, ValueError):
                return None
        state = self.world.task_state(label)
        return None if state not in ("Running", "Ready", "Disabled") else state == "Running"

    def task_run(self, label: str) -> bool:
        return self.world.task_run(label)

    def task_retarget(self, label: str, config: Path) -> None:
        self.run.retarget_config(label, config)

    def task_check(self, label: str, configs: Any) -> tuple[str, str]:
        return self.run.move_task_check(label, tuple(configs))

    def idle(self) -> tuple[str, str]:
        from . import win_real

        home_dir, local_dir = self._roots()
        home, root = home_dir, local_dir / paths.ROOT_NAME
        config = next(
            (
                c
                for c in (home / ".config" / "rcm" / "worker.toml", root / "config" / "worker.toml")
                if c.is_file()
            ),
            None,
        )
        # 워커 설정이 없는 PC(코디네이터만)는 워커 레인이 없다 — 쉼은 프로세스 트리가 말한다(C3)
        main = "idle" if config is None else win_real.main_idle(home, config=config)
        labels = [
            label for label in win_move.TASK_CONFIG if self.world.task_state(label) == "Running"
        ]
        tree = "idle"
        for label in labels:
            if win_real.tree_idle(self.world, label) != "idle":
                tree = "busy"
        return main, tree

    def take_locks(self) -> Callable[[], None] | None:
        from . import win_real

        home, local = self._roots()
        if (why := win_real.data_dir_problem(home, local / paths.ROOT_NAME)) is not None:
            self.run.say(why)  # 줄 하나를 말하고 옮기지 않는다 — 승격된 잠금을 거기에 만들지 않는다
            return None
        return win_real.take_locks(home, local / paths.ROOT_NAME)

    def take_handover_lock(self) -> Callable[[], None] | None:
        """작업을 끝내기 전에 넘김 잠금만 쥔다(HIGH-14) — 폴더 검사는 `take_locks` 와 같다."""
        from . import win_real

        home, local = self._roots()
        if (why := win_real.data_dir_problem(home, local / paths.ROOT_NAME)) is not None:
            self.run.say(why)
            return None
        return win_real.take_locks(home, local / paths.ROOT_NAME, handover_only=True)

    def rename(self, src: Path, dst: Path) -> None:
        from . import winfiles

        winfiles.rename(src, dst)

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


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
#: 승격된 단계가 돌지 않았다는 말 — 「아무것도 바뀌지 않았다」는 파일을 되돌린 뒤에 설치 쪽이 한다
NOT_RUN = "the administrator step did not run"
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
            return Outcome(1, [f"{COMPILED_LINE}; {NOT_RUN}"])
        req = dataclasses.replace(req, digest=files_digest(files))
    except Exception as e:  # noqa: BLE001 — 무엇이 틀어져도 승인 창 앞에서 깨끗이 멈춘다
        why = getattr(e, "strerror", None) or e
        return Outcome(1, [f"the rcm files cannot be read ({why}); {NOT_RUN}"])
    try:
        arguments = bootstrap_arguments(encode(req))
    except ValueError as e:
        return Outcome(1, [f"{e}; {NOT_RUN}"])
    if len(arguments) > REQUEST_LIMIT:
        return Outcome(1, [f"the request is too long to pass on a command line; {NOT_RUN}"])
    try:
        code = run_elevated(python, arguments)
    except winapi.MayHaveHappened as e:  # H2: 프로세스는 떴다 — 시작 실패가 아니다
        return Outcome(
            1,
            [
                _unknown_text(
                    None, f"it was started but its end could not be observed ({e.strerror or e})"
                )
            ],
            unknown=True,
            unknown_steps=["the administrator step"],
        )
    except OSError as e:
        if winapi.error_code(e) == winapi.ERROR_CANCELLED:
            return Outcome(
                1,
                [f"the administrator rights were refused; {NOT_RUN}"],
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
    if result is None and code == 4:  # 일 전체의 잠금을 쥐지 못했다 — 바꾼 것이 없다(R5)
        return Outcome(
            1,
            [
                "the administrator step did not start: it could not take its lock — another "
                "administrator step of rcm holds it, or the lock could not be opened (exit code 4; "
                "the administrator window says which), so the administrator step changed nothing "
                "— wait for it to finish or fix what it says, then run the command again"
            ],
            refused=True,
        )
    if result is None and code == 3:  # 기록을 믿지 못해 거절했다 — 바꾼 것이 없다(M13)
        return Outcome(
            1,
            [
                "the administrator step refused to run (exit code 3: it cannot trust the record "
                "in ProgramData, so it changed nothing and wrote no summary there)"
            ],
            refused=True,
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
            unknown_steps=["the administrator step"],
        )
    why = _summary_problem(result, req)
    if why is not None:  # 꼴이 틀린 요약은 읽은 것으로 치지 않는다 — 모른다(M7)
        return Outcome(
            1,
            [_unknown_text(None, f"its summary for this run is not valid ({why})")],
            unknown=True,
            unknown_steps=["the administrator step"],
        )

    def texts(key: str) -> list[str]:
        return [_clean(i) for i in result[key]]

    out = Outcome(
        0,
        texts("lines"),
        texts("done"),
        texts("failed"),
        not_done=texts("not_done"),
        finished=texts("finished"),
        unknown_steps=texts("unknown"),
        tasks=dict(result["tasks"]),
        changed=texts("changed"),
        networks=[dict(n) for n in result["networks"]],
    )
    out.seal()
    if code != 0 or result.get("status") != "done" or out.failed:
        out.code = 1
        if code != 0:
            out.lines.append(f"the administrator step ended with code {code}")
    return out


_SUMMARY_LISTS = ("lines", "done", "failed", "not_done", "finished", "unknown", "changed")
_TASK_STATES = ("running", "start-requested", "registered")
_NETWORK_RESULTS = ("restored", "kept", "left", "not-connected", "unresolved", "failed")


def step_names(req: Request) -> list[str]:
    """요청이 시키는 단계의 이름을 순서대로 — 승격된 쪽의 `finished` 에 오르는 이름이다."""
    if req.mode == "key":
        return ["the administrator key"]
    names = ["the move"] if req.move is not None else []
    names += ["the revert"] if req.mode == "revert" or req.revert else []
    if req.mode == "revert":
        return names + _tail_names(req)
    names += [f"the task {spec.label}" for spec in req.tasks]
    names += [f"the prepared task {spec.label}" for spec in req.prepare]
    if req.port is not None:
        names.append("the firewall rules")
    if req.network:
        names.append("the network category")
    return names + _tail_names(req)


def _tail_names(req: Request) -> list[str]:
    names = ["the move's end"] if req.move is not None else []
    if req.sshd is not None:
        names.append("the OpenSSH server")
    if req.admin_key is not None:
        names.append("the administrator key")
    return names


def _summary_problem(result: Mapping[str, Any], req: Request | None = None) -> str | None:
    """요약의 꼴과 앞뒤가 맞는지 — 맞으면 None(M7). 승격된 쪽이 쓰는 것과 같은 열쇠 · 꼴이다.
    요청이 있으면 `done` 요약은 요청이 시킨 단계를 모두 끝냈다고 적고 요청한 작업마다 상태를 말해야
    한다 — 증거가 모자라면 모름이다(HIGH-11)."""
    for key in _SUMMARY_LISTS:
        items = result.get(key)
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            return f"{key} is not a list of text"
    status = result.get("status")
    if status not in ("done", "failed"):
        return f"status {status!r} is neither done nor failed"
    tasks = result.get("tasks")
    if not isinstance(tasks, dict) or not all(
        isinstance(k, str) and v in _TASK_STATES for k, v in tasks.items()
    ):
        return "tasks is not a map of task names to task states"
    if status == "done" and (result["failed"] or result["not_done"] or result["unknown"]):
        return "it says done but lists a failed, unfinished or unknown step"
    if status == "failed" and not result["failed"]:
        return "it says failed but lists no failure"
    if result["done"] and not result["changed"]:
        return "it lists work done but no change in its ledger"
    if req is not None and status == "done":
        missing = [n for n in step_names(req) if n not in result["finished"]]
        if missing:
            return f"it says done but does not list {', '.join(missing)} as finished"
        silent = [s.label for s in (*req.tasks, *req.prepare) if s.label not in tasks]
        if silent:
            return f"it says done but gives no state for the task {', '.join(silent)}"
    networks = result.get("networks")
    if not isinstance(networks, list) or not all(
        isinstance(n, dict)
        and all(isinstance(n.get(k), str) for k in ("guid", "name", "result"))
        and n["result"] in _NETWORK_RESULTS
        for n in networks
    ):
        return "networks is not a list of network results"
    return None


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
    if out.lock_refused:
        return (
            4  # 다른 승격된 일이 잠금을 쥐고 있다 — 아무것도 바꾸지 않았다. 설치기에 그렇게 말한다
        )
    quiet = not (out.done or out.changed or out.unknown_steps)  # 아무것도 바꾸지 않았다
    if out.code and out.unwritten and out.refused and quiet:
        return 3  # 기록을 믿지 못해 아무것도 바꾸지 않았고 요약도 못 썼다 — 설치기에 그렇게 말한다
    return out.code


def _pause() -> None:
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input("Press Enter to close this window. ")  # 창이 닫히면 읽을 사이도 없다
        except (EOFError, OSError):  # Windows 는 NUL 도 터미널이라 답한다
            pass


if __name__ == "__main__":
    raise SystemExit(main())
