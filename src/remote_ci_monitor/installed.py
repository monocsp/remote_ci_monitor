"""`%ProgramData%\\rcm\\installed.json` — 승격된 단계가 믿는 기록(M17 §4.5, 결정 784).

이 파일이 승격된 쪽이 따르는 유일한 기록이다. rcm 이 만든 방화벽 규칙의 `-Name`, rcm 이 바꾼
망 범주(인터페이스 GUID · 프로필 이름 · 전후 범주), 워커 계정의 SID, rcm 이 sshd 를 설치했는지,
관리자 키 파일에 넣은 rcm 줄의 지문을 적는다. 사용자 자리(`%LOCALAPPDATA%\\rcm\\state\\`)의
내용은 믿지 않는다.

```
{"v": 1,
 "worker_sid": "S-1-5-21-…",
 "firewall": {"rules": [{"name": "rcm-tcp-8787", "state": "created"}, …]},
 "network": {"profiles": [{"guid": "{…}", "name": "…", "before": "Public", "after": "Private",
                           "state": "changed"}]},
 "ssh": {"admin_key": {"fingerprint": "SHA256:…", "pair_id": "…", "inserted_at": "…Z",
                       "expires_at": "…Z"}},                            # PR6 이 읽는 꼴(§13.9)
 "sshd": {…}}                                                           # PR9 가 쓴다
```

- **누가 쓰나.** 승격된 단계(SYSTEM 과 Administrators)만 쓴다. 폴더와 파일의 접근 목록은 둘에게 모든
  권한을, Users 에게 읽기만 주고 상속을 끊는다. 그래서 승격 없는 설치기 · `rcm doctor` · `ssh_offer`
  가 읽을 수 있다(WM185). 읽는 쪽은 `read` 와 `trust_problem` 만 쓴다 — 파일을 직접 읽지 않는다.
- **믿는 조건.** 폴더와 파일이 링크가 아니고 `winfiles.replace_problem` 을 통과해야 읽는다.
  승격된 쪽은 더 엄격하다: 소유자도 쓸 수 있는 주체도 SYSTEM 과 Administrators 뿐이어야 한다.
  아니면 폴더를 `rcm.untrusted-<시각>` 으로 옆에 옮기고 새로 만든다(WM161). 옮기지 못하면
  아무것도 쓰지 않는다(WM186).
- **뮤텍스.** 읽고 고치고 바꾸는 동안 기계 전체 뮤텍스 `Global\\rcm-programdata` 를 쥔다.
  30초 안에 못 쥐면 그 이름을 말한다. 버려진 뮤텍스(쥔 프로세스가 죽음)는 쥔 것으로 보고 파일을
  다시 읽는다
  (WM183). 읽기만 하는 쪽은 쥐지 않고 한 번 다시 읽는다.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

from . import winapi, winfiles
from .core import winrules

VERSION = 1
FOLDER_NAME = "rcm"
FILE_NAME = "installed.json"
RESULT_NAME = "last-elevated.json"
MUTEX_NAME = "Global\\rcm-programdata"
MUTEX_SECONDS = 30.0
#: 기계 전체 「작업」 잠금 — 승격된 단계가 하는 일 전체를 한 번에 하나만 하게 한다(H14). 기록을
#: 한 번 읽고 쓰는 짧은 잠금(`MUTEX_NAME`)과 다르다
OPERATION_MUTEX_NAME = "Global\\rcm-elevated-operation"
OPERATION_SECONDS = 20.0
#: 폴더와 파일의 읽기 권한(읽기 · 실행 · 속성 · 접근 목록 읽기 · 동기화)
READ_RIGHTS = "0x1200a9"
#: 기계 전체 뮤텍스는 SYSTEM 과 Administrators 만 쥔다
MUTEX_SDDL = "D:P(A;;GA;;;SY)(A;;GA;;;BA)"
#: 모든 권한을 가져도 되는 주체. 이 둘 밖에서 쓸 수 있는 주체가 있으면 믿지 않는다
_TRUSTED = frozenset({"SY", "S-1-5-18", "BA", "S-1-5-32-544"})
#: 읽기뿐인 권한의 두 글자 이름(SDDL)
_READ_ONLY = frozenset({"FR", "FX", "GR", "GX", "RC", "LC", "LO", "CR", "RP"})
_RULE_NAME = re.compile(r"rcm-tcp-([1-9][0-9]{0,4})|rcm-mdns")
_GUID = re.compile(r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}")


class Refused(Exception):
    """승격된 쪽이 아무것도 쓰지 않고 종료 1 로 끝낼 까닭 한 줄."""


# ── 이름과 GUID 의 꼴 ────────────────────────────────────────────────────────


def rule_problem(name: object) -> str | None:
    """방화벽 규칙 이름이 rcm 이 만드는 꼴(`rcm-tcp-<1~65535>` · `rcm-mdns`)이 아니면 까닭 한 줄.
    와일드카드 · 공백 · 줄바꿈 · 다른 접두어는 모두 아니다(WM139 · WM170)."""
    if not isinstance(name, str):
        return "the rule name is not text"
    found = _RULE_NAME.fullmatch(name)
    if found is None:
        return f"{name!r} is not a rule name rcm makes (rcm-tcp-<port> or rcm-mdns)"
    if found.group(1) and int(found.group(1)) > 65535:
        return f"{name!r} is not a rule name rcm makes: its port is above 65535"
    return None


def tcp_port(name: str) -> int | None:
    """`rcm-tcp-<port>` 의 포트. 그 꼴이 아니면 None."""
    found = _RULE_NAME.fullmatch(name)
    return int(found.group(1)) if found and found.group(1) else None


def guid_problem(text: object) -> str | None:
    """인터페이스 GUID 가 `{xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx}` 꼴이 아니면 까닭 한 줄."""
    if not isinstance(text, str) or _GUID.fullmatch(text) is None:
        return "the interface GUID is not of the form {xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx}"
    return None


#: 기록에 적히는 규칙 · 망 항목의 상태 — `intent` 는 바꾸려다 만 것이다
_RULE_STATES = ("created", "adopted", "intent")
_NETWORK_STATES = ("changed", "intent")
_SID_FORM = re.compile(r"S-1-\d+(?:-\d+)+")
_TASK_LABEL = re.compile(r"[A-Za-z0-9._-]{1,80}")
_ADMIN_KEY_FIELDS = ("fingerprint", "pair_id", "inserted_at", "expires_at")
_FINGERPRINT = re.compile(r"SHA256:[A-Za-z0-9+/]{43}")
_PAIR_ID = re.compile(r"[0-9a-f]{32}")
_UTC_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def shape_problem(doc: Mapping[str, Any]) -> str | None:
    """알려진 구역의 꼴이 맞지 않는 까닭 한 줄 — 맞으면 None(H12 · HIGH-8). 구역의 종류뿐
    아니라 항목 하나하나를 본다: 망의 바뀜은 Public 에서 Private 으로만, GUID · 이름 · 상태,
    규칙의 이름과 상태, 관리자 열쇠의 네 칸. 모르는 구역(`sshd` …)은 보지 않는다 — 그 구역은
    PR9 의 것이다. 하나라도 틀리면 아무것도 고치지 않고 멈춘다 — 틀린 항목을 읽어 되돌리거나
    지우는 일은 하지 않는다."""
    sid = doc.get("worker_sid")
    if sid is not None and (not isinstance(sid, str) or _SID_FORM.fullmatch(sid) is None):
        return "worker_sid is not an account SID"
    for name, key, check in (
        ("firewall", "rules", _rule_entry_problem),
        ("network", "profiles", _network_entry_problem),
    ):
        part = doc.get(name)
        if part is None:
            if name in doc:
                return f"{name} is null"
            continue
        if not isinstance(part, dict):
            return f"{name} is not an object"
        if key in part and part[key] is None:
            return f"{name}.{key} is null"
        items = part.get(key)
        if items is None:
            continue
        if not isinstance(items, list):
            return f"{name}.{key} is not a list"
        for i, item in enumerate(items):
            why = check(item)
            if why is not None:
                return f"{name}.{key}[{i}]: {why}"
    if "restart_pending" in doc:
        pending = doc["restart_pending"]
        if not isinstance(pending, list) or not all(
            isinstance(n, str) and _TASK_LABEL.fullmatch(n) for n in pending
        ):
            return "restart_pending is not a list of task names"
    if "ssh" not in doc:
        return None
    ssh = doc["ssh"]
    if not isinstance(ssh, dict):
        return "ssh is not an object"
    if "sshd" in ssh:  # M17 PR9: rcm 이 sshd 를 설치하는 중인가 · 끝냈나
        from remote_ci_monitor import win_sshd

        why = win_sshd.record_problem(ssh["sshd"])
        if why is not None:
            return f"ssh.{why}"
    if "admin_key" not in ssh:
        return None
    key = ssh["admin_key"]
    if not isinstance(key, dict):
        return "ssh.admin_key is not an object"
    for field in _ADMIN_KEY_FIELDS:
        if not isinstance(key.get(field), str) or not key[field]:
            return f"ssh.admin_key.{field} is missing or not text"
    if _FINGERPRINT.fullmatch(key["fingerprint"]) is None:
        return "ssh.admin_key.fingerprint is not SHA256:<43 base64 characters>"
    if _PAIR_ID.fullmatch(key["pair_id"]) is None:
        return "ssh.admin_key.pair_id is not 32 lowercase hex digits"
    stamps = {}
    for field in ("inserted_at", "expires_at"):
        if _UTC_STAMP.fullmatch(key[field]) is None:
            return f"ssh.admin_key.{field} is not a UTC time like 2026-12-21T03:00:00Z"
        try:
            stamps[field] = datetime.strptime(key[field], "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            return f"ssh.admin_key.{field} is not a real time"
    if stamps["expires_at"] <= stamps["inserted_at"]:  # 만료가 지난 기록은 읽힌다 — 순서만 본다
        return "ssh.admin_key.expires_at is not after inserted_at"
    return None


def _rule_entry_problem(item: object) -> str | None:
    if not isinstance(item, dict):
        return "the entry is not an object"
    why = rule_problem(item.get("name"))
    if why is not None:
        return why
    if item.get("state") not in _RULE_STATES:
        return f"the state {item.get('state')!r} is not one of {', '.join(_RULE_STATES)}"
    return None


def _network_entry_problem(item: object) -> str | None:
    if not isinstance(item, dict):
        return "the entry is not an object"
    why = guid_problem(item.get("guid"))
    if why is not None:
        return why
    name = item.get("name")
    if not isinstance(name, str) or not name:
        return "the network name is missing or not text"
    if (item.get("before"), item.get("after")) != ("Public", "Private"):
        return "a network change is only from Public to Private"
    if item.get("state") not in _NETWORK_STATES:
        return f"the state {item.get('state')!r} is not one of {', '.join(_NETWORK_STATES)}"
    return None


# ── 접근 목록 ────────────────────────────────────────────────────────────────


def folder_sddl(owner: str, extra: str = "") -> str:
    """`%ProgramData%\\rcm` 의 접근 목록: SYSTEM · Administrators 모든 권한, Users 읽기, 상속 끊음.
    `extra` 는 시험이 받는 항목 하나다. 실제 실행은 쓰지 않는다."""
    return f"O:{owner}D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;{READ_RIGHTS};;;BU){extra}"


def file_sddl(owner: str) -> str:
    """`installed.json` · `last-elevated.json` 의 접근 목록 — 폴더와 같은 사람에게 같은 권한."""
    return f"O:{owner}D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;{READ_RIGHTS};;;BU)"


def writers(sddl: str, *, allow: Sequence[str] = ()) -> tuple[str, ...]:
    """그 접근 목록의 소유자나 쓸 수 있는 주체 가운데 SYSTEM · Administrators 와 `allow` 밖의
    것(소유자 먼저). 읽기뿐인 항목은 세지 않는다. 모르는 꼴이면 `ValueError` 다 — 해석하지 못한
    목록을 믿지 않으려는 것이다."""
    acl = winrules.parse_sddl(sddl)
    ok = _TRUSTED | set(allow)
    found: dict[str, None] = {}
    if acl.owner not in ok:
        found[acl.owner] = None
    head = winrules._HEAD.match(sddl)
    assert head is not None
    if head.group(2) == "NO_ACCESS_CONTROL":
        found["WD"] = None  # DACL 이 없으면 모두에게 열려 있다
        return tuple(found)
    for entry in winrules._entries(sddl[head.end() :]):
        kind, flags, rights, _, _, who = entry.split(";", 6)[:6]
        if kind not in winrules._ALLOW or "IO" in winrules._pairs(flags) or who in ok:
            continue  # IO: 안에 만드는 것에만 걸린다
        if not _read_only(rights):
            found[who] = None
    return tuple(found)


def _read_only(rights: str) -> bool:
    if rights.startswith("0x"):
        return not int(rights, 16) & ~int(READ_RIGHTS, 16)
    return _READ_ONLY.issuperset(winrules._pairs(rights))


# ── 읽기: 승격 없는 쪽 ────────────────────────────────────────────────────────


def program_data(environ: Mapping[str, str] | None = None) -> Path:
    """`%ProgramData%`. 절대 경로가 아니거나 없으면 `OSError`."""
    env = os.environ if environ is None else environ
    raw = env.get("ProgramData")
    if not raw or not (PureWindowsPath(raw).is_absolute() or os.path.isabs(raw)):
        raise OSError("%ProgramData% is not set to an absolute folder")
    return Path(raw)


def folder(environ: Mapping[str, str] | None = None) -> Path:
    """`%ProgramData%\\rcm`."""
    return program_data(environ) / FOLDER_NAME


def _reader_folder(environ: Mapping[str, str] | None) -> Path:
    """읽는 쪽의 폴더. 환경 변수가 없으면 보통의 자리다 — 읽기만 하므로 속지 않는다."""
    try:
        return folder(environ)
    except OSError:
        return Path("C:/ProgramData") / FOLDER_NAME


def trust_problem(environ: Mapping[str, str] | None = None, name: str = FILE_NAME) -> str | None:
    """승격 없는 쪽이 `installed.json`(또는 `name` 의 파일)을 믿어도 되는가 — 그 파일과 폴더가
    링크가 아니고 남이 바꿔치울 수 없으면 None, 아니면 까닭 한 줄. 없는 것은 읽을 것도 없으니
    문제가 아니다."""
    base = _reader_folder(environ)
    for path in (base, base / name):
        if not os.path.lexists(path):
            continue
        if winfiles.is_reparse(path):
            return f"{path.name} is a link"
        problem = winfiles.replace_problem(path)
        if problem is not None:
            return f"{path.name}: {problem}"
    return None


def _read_text(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def read(
    environ: Mapping[str, str] | None = None, name: str = FILE_NAME, *, check: bool = True
) -> dict[str, Any]:
    """`installed.json`(또는 `name` 의 파일)의 내용. 없거나 믿을 수 없거나 읽을 수 없으면 `{}` 다.
    뮤텍스는 쥐지 않는다 — 바꾸는 중에 읽혀 실패하면 한 번 다시 읽는다. `check=False` 는 믿을 수
    있는지 보지 않고 읽는다. 그 판정을 따로 하는 쪽(`ssh_offer`)이 쓴다."""
    if check and trust_problem(environ, name) is not None:
        return {}
    path = _reader_folder(environ) / name
    for attempt in (0, 1):
        try:
            doc = json.loads(_read_text(path))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            if attempt:
                return {}
            continue
        return doc if isinstance(doc, dict) else {}
    return {}


def read_checked(environ: Mapping[str, str] | None = None, name: str = FILE_NAME) -> dict[str, Any]:
    """`read` 와 같되 「없다」와 「읽을 수 없다」를 가른다(H8): 파일이 없으면 `{}`, 믿을 수 없거나
    읽을 수 없거나 꼴이 틀리면 `OSError`. 읽을 수 없는 기록을 빈 기록으로 보고 결정하면 안 되는
    쪽이 쓴다."""
    problem = trust_problem(environ, name)
    if problem is not None:
        raise OSError(f"{name} cannot be trusted ({problem})")
    path = _reader_folder(environ) / name
    last: BaseException | None = None
    for _ in (0, 1):
        try:
            doc = json.loads(_read_text(path))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            last = e
            continue
        if not isinstance(doc, dict):
            raise OSError(f"{name} is not a JSON object")
        why = shape_problem(doc)
        if why is not None:
            raise OSError(f"{name} is not usable: {why}")
        return doc
    raise OSError(f"{name} cannot be read ({last})")


def prepared_ports(environ: Mapping[str, str] | None = None) -> list[int]:
    """메인 교체가 승인 없이 쓸 수 있는 서버 포트 — 기록에 그 포트의 TCP 규칙과 mDNS 규칙이 둘 다
    만들어졌거나 받아들여진 것으로 적힌 포트(오름차순). 기록이 없으면 비었고, 믿을 수 없거나 읽을
    수 없거나 꼴이 틀리면 `OSError` 다(`read_checked`) — 읽지 못한 것을 「준비 안 됨」으로 읽지
    않는다."""
    doc = read_checked(environ)
    part = doc.get("firewall")
    items = part.get("rules") if isinstance(part, dict) else None
    ready: set[str] = set()
    if isinstance(items, list):
        for entry in items:
            if isinstance(entry, dict) and entry.get("state") in ("created", "adopted"):
                ready.add(str(entry.get("name")))
    if "rcm-mdns" not in ready:
        return []
    ports = (tcp_port(name) for name in ready)
    return sorted(port for port in ports if port is not None)


# ── 쓰기: 승격된 쪽 ──────────────────────────────────────────────────────────


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S")


class Store:
    """승격된 쪽의 `installed.json` 과 `last-elevated.json`. 폴더를 직접 만들고 고친다.

    `owner` 는 새 폴더와 파일의 소유자다(실제로는 `BA`). `folder_extra` · `mutex_name` ·
    `mutex_seconds` · `clock` · `sleep` · `stamp` 는 시험이 바꾼다."""

    def __init__(
        self,
        environ: Mapping[str, str] | None = None,
        *,
        owner: str = "BA",
        folder_extra: str = "",
        mutex_name: str = MUTEX_NAME,
        mutex_seconds: float = MUTEX_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        stamp: Callable[[], str] = _stamp,
    ) -> None:
        self.environ = environ
        self.owner, self.folder_extra = owner, folder_extra
        self.mutex_name, self.mutex_seconds = mutex_name, mutex_seconds
        self.operation_name, self.operation_seconds = OPERATION_MUTEX_NAME, OPERATION_SECONDS
        self._clock, self._sleep, self._stamp = clock, sleep, stamp
        self.notes: list[str] = []
        self._prepared = False
        #: 읽다가 믿지 못해 거절했다 — 그 뒤 요약을 쓰려고 폴더를 옮기지 않는다(M13)
        self.refused = False

    # 자리

    @property
    def folder(self) -> Path:
        try:
            if self.environ is None:
                # 승격된 쪽은 환경 변수를 믿지 않는다 — 이 프로세스가 다른 `%ProgramData%` 를
                # 물려받았을 수 있다. Windows 에 묻는다(SHGetKnownFolderPath).
                # 환경은 시험이 직접 줄 때만 쓴다
                raw = winapi.program_data_folder()  # mutcheck: win-programdata-from-environment
                if not (PureWindowsPath(raw).is_absolute() or os.path.isabs(raw)):
                    raise OSError("Windows did not name an absolute ProgramData folder")
                return Path(raw) / FOLDER_NAME
            return folder(self.environ)
        except OSError as e:
            raise Refused(f"{e}; nothing was written") from None

    @property
    def file(self) -> Path:
        return self.folder / FILE_NAME

    @property
    def result(self) -> Path:
        return self.folder / RESULT_NAME

    # 폴더

    def _allow(self) -> tuple[str, ...]:
        return (self.owner,)

    def _problem(self, path: Path) -> str | None:
        """승격된 쪽이 이 폴더나 파일을 믿지 않을 까닭. 믿으면 None."""
        if winfiles.is_reparse(path):
            return "it is a link"
        try:
            who = writers(winapi.read_sddl(path), allow=self._allow())
        except (OSError, ValueError):
            return "its access list cannot be read"
        return f"{', '.join(who)} can change it" if who else None

    def prepare(self) -> list[str]:
        """폴더를 믿을 수 있게 둔다. 없으면 만들고, 믿지 못하면 옆으로 옮긴 뒤 새로 만든다(WM161).
        옮기지 못하면 아무것도 쓰지 않고 `Refused` 다(WM186). 말할 것을 돌려준다."""
        base = self.folder
        notes: list[str] = []
        if os.path.lexists(base):
            problem = self._problem(base)  # mutcheck: win-programdata-folder-trusted-as-is
            if problem is None and not base.is_dir():
                problem = "it is not a folder"
            if problem is None:
                self._prepared = True
                return notes
            aside = base.with_name(f"{FOLDER_NAME}.untrusted-{self._stamp()}")
            try:
                winfiles.rename(base, aside, clock=self._clock, sleep=self._sleep)
            except OSError as e:
                raise Refused(
                    f"{base} cannot be trusted ({problem}) and cannot be moved aside "
                    f"({e.strerror or e}); nothing was written"
                ) from e
            note = f"{base} cannot be trusted ({problem}); it was moved to {aside}"
            notes.append(note)
            self.notes.append(note)  # 옮긴 바로 뒤에 — 폴더를 다시 못 만들어도 알림은 남는다(R5)
        try:
            winapi.make_folder(base, folder_sddl(self.owner, self.folder_extra))
        except OSError as e:
            raise Refused(f"cannot make {base} ({e.strerror or e}); nothing was written") from e
        self._prepared = True
        return notes

    # 뮤텍스

    @contextlib.contextmanager
    def mutex(self, seconds: float | None = None) -> Iterator[str]:
        """기계 전체 뮤텍스를 쥔다. `abandoned` 면 쥐던 프로세스가 놓지 않고 죽은 것이다 — 쥔
        것이니 부른 쪽은 파일을 다시 읽는다. `seconds` 는 기다릴 시간(기본은 `mutex_seconds`)."""
        seconds = self.mutex_seconds if seconds is None else seconds
        with self._hold(self.mutex_name, seconds, "the machine-wide lock") as state:
            yield state

    @contextlib.contextmanager
    def operation(self, seconds: float | None = None) -> Iterator[str]:
        """승격된 단계가 하는 일 전체를 한 번에 하나만 하게 하는 기계 전체 잠금(H14). 기록을 한
        번 읽고 쓰는 짧은 뮤텍스와 이름이 다르다 — 그 안에서 기록 뮤텍스를 쥐고 놓는다. 시한 안에
        쥐지 못하면 `Refused` 다(아무것도 바꾸지 않았다)."""
        seconds = self.operation_seconds if seconds is None else seconds
        with self._hold(self.operation_name, seconds, "the administrator-step lock") as state:
            yield state

    @contextlib.contextmanager
    def _hold(self, name: str, seconds: float, what: str) -> Iterator[str]:
        try:
            handle = winapi.open_mutex(name, MUTEX_SDDL)
        except OSError as e:
            raise Refused(
                f"cannot open {what} {name} ({e.strerror or e}); "
                "the administrator step changed nothing"
            ) from e
        try:
            try:
                state = winapi.wait_mutex(handle, seconds)
            except OSError as e:
                raise Refused(f"cannot wait for {name} ({e.strerror or e})") from e
            if state == "timeout":
                raise Refused(
                    f"another program holds {what} {name}; it was not free within "
                    f"{seconds:g} seconds, so the administrator step changed nothing"
                )
            try:
                yield state
            finally:
                winapi.release_mutex(handle)
        finally:
            winapi.close_handle(handle)

    # 읽고 쓰기

    def _load(self) -> dict[str, Any]:
        path = self.file
        if not os.path.lexists(path):
            return {"v": VERSION}
        problem = self._problem(path)
        if problem is not None:
            self.refused = True
            raise Refused(
                f"{path} cannot be trusted ({problem}); the administrator step changed nothing"
            )
        try:
            doc = json.loads(_read_text(path))
        except (OSError, ValueError) as e:
            self.refused = True
            raise Refused(
                f"installed.json cannot be read ({e}); the administrator step changed nothing"
            ) from None
        if not isinstance(doc, dict):
            self.refused = True
            raise Refused(
                "installed.json is not a JSON object; the administrator step changed nothing"
            )
        if doc.get("v") != VERSION:
            self.refused = True
            raise Refused(
                f"installed.json is version {doc.get('v')!r} and this rcm writes version "
                f"{VERSION}; the administrator step changed nothing"
            )
        why = shape_problem(doc)  # 알려진 구역이 틀렸으면 아무것도 고치지 않는다(H12)
        if why is not None:
            self.refused = True
            raise Refused(
                f"installed.json is not usable ({why}); the administrator step changed nothing"
            )
        return doc

    def _write(self, path: Path, doc: Mapping[str, Any]) -> None:
        """임시 파일에 쓰고 바꾼다. 읽는 쪽은 옛 내용이나 새 내용만 본다."""
        data = (json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
        fd = winapi.create_file(tmp, file_sddl(self.owner))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            winfiles.replace(tmp, path, clock=self._clock, sleep=self._sleep)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    def update(self, change: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
        """뮤텍스를 쥔 채 읽고 `change` 로 고치고 쓴다. 고친 내용을 돌려준다. `change` 가 예외를
        내면 아무것도 쓰지 않는다."""
        with self.mutex():
            if not self._prepared:
                self.prepare()
            doc = self._load()
            change(doc)
            self._write(self.file, doc)
            return doc

    def snapshot(self) -> dict[str, Any]:
        """`installed.json` 을 읽기만 한다(뮤텍스를 쥔 채). 폴더도 파일도 없으면 `{}` 이고 아무것도
        만들지 않는다 — 되돌릴 것을 찾으려고 폴더를 짓지 않는다."""
        base = self.folder
        if not os.path.lexists(base):
            return {}
        with self.mutex():
            problem = self._problem(base)
            if problem is None and not base.is_dir():
                problem = "it is not a folder"
            if problem is not None:
                self.refused = True
                raise Refused(
                    f"{base} cannot be trusted ({problem}); the administrator step changed nothing"
                )
            self._prepared = True
            if not os.path.lexists(self.file):
                return {}
            return self._load()

    def stage(self, data: bytes, suffix: str) -> Path:
        """`data` 를 이 폴더 안의 새 파일에 쓴다 — 관리자만 바꿀 수 있는 자리다. 승격된 프로그램이
        읽는 파일(작업 XML)이 쓴 뒤에 바뀔 수 없다. 쓴 파일은 `unstage` 로 치운다."""
        with self.mutex():
            if not self._prepared:
                self.prepare()
            path = self.folder / f"stage-{secrets.token_hex(6)}{suffix}"
            fd = winapi.create_file(path, file_sddl(self.owner))
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            return path

    def unstage(self, path: Path) -> None:
        with contextlib.suppress(OSError):
            os.unlink(path)

    def write_result(self, doc: Mapping[str, Any], *, wait: float | None = None) -> None:
        """`last-elevated.json` 을 쓴다(설치기가 실행 id 로 맞춰 본다). `wait` 는 뮤텍스를 기다릴
        시간. 폴더를 믿지 못해 읽기를 거절한 뒤에는 쓰지 않는다 — 폴더를 옮겨 새로 만들면 거절한
        것을 말없이 덮는다(M13)."""
        if self.refused and not self._prepared:
            raise Refused("the record was refused above, so no summary was written there")
        with self.mutex(wait):
            if not self._prepared:
                self.prepare()
            self._write(self.result, doc)


def read_result(environ: Mapping[str, str] | None, run_id: str) -> dict[str, Any] | None:
    """`last-elevated.json` — **이 실행 id 의** 요약만. 다른 실행이 남긴 것이거나 믿을 수 없으면
    None 이다(옛 결과를 이번 것으로 싣지 않는다)."""
    doc = read(environ, RESULT_NAME)
    return doc if doc and doc.get("run_id") == run_id else None
