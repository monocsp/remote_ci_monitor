"""Windows 의 순수 규칙 (docs/m5y-workplan.md §4.4 ~ §4.6) — 파일도 API 도 시계도 안 본다.

Windows 만 다르게 보는 것들의 답을 한곳에 둔다: 쓸 수 없는 파일 이름, 접었을 때 겹치는 이름, 너무
긴 경로, 잡에 늘 넘기는 환경 이름, 도구를 찾는 순서, 접근 목록(SDDL)이 비공개인가. 경로는 인자로
받은 글자로만 다루고 `ntpath` 로 잇는다. 그래서 macOS 의 시험이 Windows 의 답을 그대로 본다.
"""

from __future__ import annotations

import ntpath
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .artifacts import collision_key


def not_supported(what: str, instead: str = "run it on macOS or Linux, or inside WSL") -> str:
    """Windows 에서 안 하는 일을 거절하는 문장(§4.10). 부르는 쪽이 앞에 `rcm: ` 을 붙인다."""
    return f"'{what}' is not supported on Windows — {instead} (see docs/usage.md «Windows»)"


# ── 이름 ────────────────────────────────────────────────────────────────────

#: Windows 가 파일 이름에 받지 않는 글자. `:` 은 다른 드라이브나 파일 안의 다른 스트림이 된다.
BAD_CHARACTERS = frozenset('<>:"|?*\\/')
#: 위 첨자 ¹ ² ³ 도 장치 번호로 읽힌다(Windows 의 「Naming Files」 문서).
RESERVED_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"]
    + [f"{port}{digit}" for port in ("COM", "LPT") for digit in "123456789\u00b9\u00b2\u00b3"]
)
#: `LongPathsEnabled` 가 꺼진 Windows 에서 파일은 260 자, 폴더는 248 자부터 만들 수 없다(Windows 11
#: 에서 잼, WinError 206).
MAX_FILE_PATH = 260
MAX_FOLDER_PATH = 248


def name_problem(name: str) -> str | None:
    """경로 조각 하나를 Windows 가 그 이름 그대로 만들 수 없으면 까닭(영어), 괜찮으면 None.

    Windows 11 은 `nul.txt` 를 받지만 옛 프로그램이 장치로 읽으므로 거절한다(M5)."""
    if not name:
        return "empty name"
    if any(c in BAD_CHARACTERS or ord(c) < 32 for c in name):
        return "character not allowed on Windows"
    if name[-1] in ". ":
        return "name ends with a dot or a space"
    if name.split(".", 1)[0].rstrip(" ").upper() in RESERVED_NAMES:
        return "name reserved by Windows"
    return None


def path_problem(path: str) -> str | None:
    """`/` 로 이은 상대 경로의 첫 문제. 빈 조각 · `.` · `..` · 절대 경로도 여기서 걸린다."""
    for part in path.split("/"):
        problem = name_problem(part)
        if problem is not None:
            return problem
    return None


def first_collision(paths: Iterable[str]) -> tuple[str, str] | None:
    """접었을 때 한 이름이 되는 짝 하나(정렬한 두 경로), 없으면 None.

    `artifacts.collisions` 와 같은 규칙이다: 같은 이름, 그리고 파일 `A` 와 `a/b`. 그 함수는 모든
    짝을 견주어 파일 수의 제곱만큼 걸리므로 트리 전체에는 이것을 쓴다. 파일과 링크의 경로만 준다 —
    폴더 자신의 항목을 섞으면 그 안의 파일과 겹친다고 나온다."""
    seen: dict[str, str] = {}
    items = list(paths)
    for path in items:
        key = collision_key(path)
        if key in seen:
            return _pair(seen[key], path)
        seen[key] = path
    for path in items:
        key = collision_key(path)
        at = key.find("/")
        while at != -1:
            if key[:at] in seen:
                return _pair(seen[key[:at]], path)
            at = key.find("/", at + 1)
    return None


def _pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def too_long(path: str, *, folder: bool = False) -> bool:
    """긴 경로가 꺼진 Windows 에서 만들 수 없는 길이인가. `path` 는 전체 경로다.

    폴더의 한계가 더 짧으므로 파일을 풀기 전에 그 부모 폴더도 `folder=True` 로 본다. 긴 경로가
    켜졌는지는 `winapi.long_paths_enabled` 가 답한다."""
    units = len(path.encode("utf-16-le", "surrogatepass")) // 2
    return units >= (MAX_FOLDER_PATH if folder else MAX_FILE_PATH)


# ── 환경과 도구 ──────────────────────────────────────────────────────────────

#: Windows 의 잡이 늘 받는 환경 이름(결정 457). `SYSTEMROOT` 가 없으면 자식이 소켓을 못 연다(M4).
BASE_ENV_NAMES = (
    "SYSTEMROOT",
    "WINDIR",
    "SYSTEMDRIVE",
    "COMSPEC",
    "PATHEXT",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMW6432",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    "OS",
)
DEFAULT_PATHEXT = (".com", ".exe", ".bat", ".cmd")


def env_get(env: Mapping[str, str], name: str) -> str | None:
    """대소문자를 가리지 않고 찾은 값. Windows 의 환경 이름은 `Path` 와 `PATH` 가 하나다."""
    if name in env:
        return env[name]
    wanted = name.upper()
    return next((value for key, value in env.items() if key.upper() == wanted), None)


def base_env(env: Mapping[str, str]) -> dict[str, str]:
    """`env` 에 있는 `BASE_ENV_NAMES` 의 값. 없는 이름은 넣지 않는다."""
    found = ((name, env_get(env, name)) for name in BASE_ENV_NAMES)
    return {name: value for name, value in found if value is not None}


def pathext_order(pathext: str | None) -> tuple[str, ...]:
    """`PATHEXT` 의 확장자를 적힌 순서대로, 소문자로. 쓸 것이 없으면 Windows 의 기본 넷."""
    parts = (part.strip().lower() for part in (pathext or "").split(";"))
    found = dict.fromkeys(part for part in parts if len(part) > 1 and part.startswith("."))
    return tuple(found) or DEFAULT_PATHEXT


def tool_candidates(name: str, path: str, pathext: str | None) -> tuple[str, ...]:
    """도구 이름 `name` 을 찾아볼 절대 경로들 — PATH 폴더 순서, 그 안에서 PATHEXT 순서.

    부르는 쪽은 처음 있는 파일을 쓰고 그 경로를 그대로 띄운다(결정 458). 현재 폴더에 기대는 PATH
    칸(빈 칸 · `.` · `bin` · `C:rel` · `\\rooted`)은 건너뛴다. 이름에 폴더나 드라이브가 있으면
    도구 이름이 아니므로 빈 튜플이다."""
    if not name or any(c in name for c in "\\/:"):
        return ()
    extensions = pathext_order(pathext)
    names = [name + extension for extension in extensions]
    if name.lower().endswith(extensions):
        names.insert(0, name)
    folders = [entry.strip().strip('"') for entry in path.split(";")]
    return tuple(ntpath.join(f, n) for f in folders if _is_fixed(f) for n in names)


def _is_fixed(folder: str) -> bool:
    """드라이브 문자와 뿌리가 있는 경로이거나 UNC 인가. `ntpath.isabs` 는 파이썬 판마다 `\\x` 에
    다르게 답해서 쓰지 않는다."""
    drive, rest = ntpath.splitdrive(folder.replace("/", "\\"))
    return drive.startswith("\\\\") or (len(drive) == 2 and rest.startswith("\\"))


# ── 접근 목록 (SDDL) ─────────────────────────────────────────────────────────

#: 비공개 파일에 있어도 되는 주체: SYSTEM · Administrators · 소유자 권한(§4.6). 나는 따로 받는다.
TRUSTED = frozenset({"SY", "S-1-5-18", "BA", "S-1-5-32-544", "OW", "S-1-3-4"})
_ALLOW = frozenset({"A", "XA", "OA", "ZA"})
_DENY = frozenset({"D", "XD", "OD", "ZD"})
_SID = r"(?:[A-Z]{2}|S-1(?:-(?:0x[0-9A-Fa-f]+|[0-9]+))+)"
_HEAD = re.compile(rf"O:({_SID})(?:G:{_SID})?D:(NO_ACCESS_CONTROL|(?:P|AR|AI)*)")


@dataclass(frozen=True)
class Acl:
    """파일의 소유자와 DACL. `allowed` 는 허용 항목의 주체를 적힌 순서대로 — 줄임말(`BU`)이나
    SID 글자다. `protected` 는 부모 폴더의 항목을 물려받지 않는다는 뜻이다."""

    owner: str
    protected: bool
    allowed: tuple[str, ...]


def private_sddl(sid: str, *, folder: bool = False) -> str:
    """나 · SYSTEM · Administrators 만 여는 접근 목록. `folder` 면 안에 만드는 것이 물려받는다."""
    flags = "OICI" if folder else ""
    entries = "".join(f"(A;{flags};FA;;;{who})" for who in (sid, "SY", "BA"))
    return f"O:{sid}D:P{entries}"


def parse_sddl(text: str) -> Acl:
    """소유자와 DACL 이 든 SDDL 을 읽는다. 조금이라도 모르는 꼴이면 `ValueError` 다 — 해석하지
    못한 목록을 비공개로 세지 않으려는 것이다. DACL 이 아예 없는 파일(NULL DACL)은 모두에게 열려
    있으므로 `WD`(Everyone)를 허용한 것으로 읽는다."""
    head = _HEAD.match(text)
    if head is None:
        raise ValueError("no owner or no access list")
    owner, flags = head.groups()
    if flags == "NO_ACCESS_CONTROL":
        if head.end() != len(text):
            raise ValueError("text after the access list")
        return Acl(owner, False, ("WD",))
    allowed = []
    for entry in _entries(text[head.end() :]):
        fields = entry.split(";", 6)
        if len(fields) < 6 or not re.fullmatch(_SID, fields[5]):
            raise ValueError("an entry without a principal")
        if fields[0] in _ALLOW:
            allowed.append(fields[5])
        elif fields[0] not in _DENY:
            raise ValueError("an entry of an unknown kind")
    return Acl(owner, "P" in flags, tuple(allowed))


#: 폴더나 그 안의 이름을 바꿔치울 수 있는 권한: DELETE · WRITE_DAC · WRITE_OWNER ·
#: 안의 것을 지우기 · 모두(GENERIC_ALL). SDDL 은 같은 권한을 두 글자로도 16진수로도 적는다.
_REPLACE_MASK = 0x10000 | 0x40000 | 0x80000 | 0x40 | 0x10000000
_HARMLESS_RIGHTS = frozenset(
    {"FR", "FW", "FX", "GR", "GW", "GX", "RC", "CC", "DC", "LC", "SW", "RP", "WP", "LO", "CR"}
)


def replacers(text: str, me: str) -> tuple[str, ...]:
    """그 접근 목록의 폴더를 다른 것으로 바꿔치울 수 있는 남들. 읽기나 지나가기만 되는 주체는 세지
    않는다 — 보통의 프로필 폴더에도 그런 항목이 있다. 모르는 권한은 바꿀 수 있는 것으로 센다. 모르는
    꼴이면 `parse_sddl` 처럼 `ValueError` 다."""
    acl = parse_sddl(text)
    head = _HEAD.match(text)
    assert head is not None
    if head.group(2) == "NO_ACCESS_CONTROL":
        return strangers(acl, me)
    allowed = []
    for entry in _entries(text[head.end() :]):
        kind, flags, rights, _, _, who = entry.split(";", 6)[:6]
        if kind not in _ALLOW or "IO" in _pairs(flags):  # IO: 안에 만드는 것에만 걸린다
            continue
        if rights.startswith("0x"):
            harmless = not int(rights, 16) & _REPLACE_MASK
        else:
            harmless = _HARMLESS_RIGHTS.issuperset(_pairs(rights))
        if not harmless:
            allowed.append(who)
    return strangers(Acl(acl.owner, acl.protected, tuple(allowed)), me)


def _pairs(text: str) -> list[str]:
    return [text[at : at + 2] for at in range(0, len(text), 2)]


def _entries(text: str) -> list[str]:
    """`(…)(…)` 를 나눈다. 조건부 항목은 괄호와 따옴표를 품으므로 깊이를 센다."""
    out, depth, start, quoted = [], 0, 0, False
    for at, c in enumerate(text):
        if c == '"' and depth:
            quoted = not quoted
        elif quoted:
            continue
        elif c == "(":
            depth += 1
            if depth == 1:
                start = at + 1
        elif c == ")" and depth:
            depth -= 1
            if depth == 0:
                out.append(text[start:at])
        elif depth == 0:
            raise ValueError("text outside the entries")
    if depth:
        raise ValueError("an entry that does not end")
    return out


def strangers(acl: Acl, me: str) -> tuple[str, ...]:
    """비공개 파일에 있으면 안 되는 주체들(소유자 먼저, 겹침 없이). 비어 있으면 비공개다.

    소유자도 본다: 허용 항목이 없어도 DACL 을 고칠 수 있다(POSIX 의 uid 검사에 해당한다)."""
    people = dict.fromkeys((acl.owner, *acl.allowed))
    return tuple(who for who in people if who != me and who not in TRUSTED)
