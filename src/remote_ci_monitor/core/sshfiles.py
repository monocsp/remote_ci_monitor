"""SSH 파일을 다루는 순수 계층(M10 §4.8 · §4.9 · §4.10).

사용자의 `~/.ssh/config` 에는 rcm 표식이 붙은 `Include` 묶음 하나만, 서브의 `authorized_keys` 에는
rcm 표식이 붙은 줄 하나만 더하고 뺀다. 그 밖의 바이트는 그대로 둔다. 쓰기는 원자적이다(같은 폴더의
임시 파일 → fsync → 이름 바꾸기). 이 모듈은 `ssh -G` 도 sshd 도 부르지 않는다. 글자와 파일만 다룬다.
"""

from __future__ import annotations

import base64
import contextlib
import fnmatch
import glob
import hashlib
import os
import re
import secrets
import shlex
import stat
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from remote_ci_monitor import winapi

#: 서브 줄의 옵션 — 셸과 명령은 되고 포워딩 · 에이전트 · X11 · `~/.ssh/rc` 는 막힌다(결정 616)
OPTIONS = "restrict,pty"
#: 서브 줄의 기한(일). 남은 기한이 `RENEW_BELOW_DAYS` 보다 짧으면 늘린다(결정 621)
EXPIRY_DAYS = 7
RENEW_BELOW_DAYS = 6
#: 줄 끝의 rcm 표식
MARK = "rcm-managed"
SELFTEST_MARK = "rcm-selftest"
INCLUDE_DEPTH = 16

PUBKEY_RE = re.compile(r"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5[A-Za-z0-9+/]{48}")
HOSTKEY_RE = re.compile(
    r"(?:ssh-ed25519|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|ssh-rsa)"
    r" [A-Za-z0-9+/=]{1,1024}"
)
USER_RE = re.compile(r"[a-z_][a-z0-9._-]{0,31}")
HEX64_RE = re.compile(r"[0-9a-f]{64}")
PAIR_ID_RE = re.compile(r"[0-9a-f]{32}")
LINE_RE = re.compile(
    r'restrict,pty,expiry-time="(\d{14})Z" (ssh-ed25519 AAAAC3NzaC1lZDI1NTE5[A-Za-z0-9+/]{48})'
    r" rcm-managed pair:([0-9a-f]{32})"
)
#: 서브가 보내는 `why` 낱말(§4.12). 메인이 더하는 `alias_taken` · `device_ssh_off` 는 없다.
#: `windows` 는 1.0.x 서브가 보내는 옛 낱말이라 받기만 한다(M14 §4.4 — 새 서브는 `sshd_off`)
WHY_FROM_SUB = frozenset(
    {
        "sshd_off",
        "wsl",
        "windows",
        "admin_keys_need_elevation",
        "keys_file_shared",
        "home_mismatch",
        "custom_data_dir",
        "unsafe_ssh_path",
        "no_ssh_keygen",
        "self_test_failed",
    }
)
PREPARED_KEYS = frozenset({"v", "state", "user", "port", "host_keys", "nonce", "mac"})
NOT_PREPARED_KEYS = frozenset({"v", "state", "why", "nonce", "mac"})

#: 시험이 끼우는 자리 — 임시 파일을 다 쓴 뒤 이름을 바꾸기 전(LV50)
BEFORE_RENAME: Callable[[Path], None] | None = None


# ── 꼴 검사 ──────────────────────────────────────────────────────────────────


def path_safe(path: str) -> bool:
    """`"` · 줄바꿈 · 제어문자가 없는 경로만 설정 파일 줄에 쓴다(§4.9)."""
    return not any(ch == '"' or ord(ch) < 32 or ord(ch) == 127 for ch in str(path))


def fwd(path: Path | str) -> str:
    """Windows 에서는 역슬래시를 `/` 로 바꾼 경로 글자. ssh 설정은 이 꼴을 읽는다(M14 §4.4). 그 밖의
    OS 에서는 역슬래시도 파일 이름의 글자라 그대로 둔다."""
    text = str(path)
    return text.replace("\\", "/") if winapi.IS_WINDOWS else text


def make_folder(path: Path | str) -> None:
    """폴더를 (없으면 부모까지) 만든다. POSIX 는 모드 0700, Windows 는 나 · SYSTEM ·
    Administrators 만 여는 폴더다. 이미 있으면 그대로 둔다."""
    folder = Path(path)
    if not winapi.IS_WINDOWS:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        return
    if folder.exists():
        return
    if folder.parent == folder:
        raise FileNotFoundError(
            f"{folder} does not exist"
        )  # 없는 드라이브 · 루트 — 거슬러 오를 곳이 없다
    # 없는 부모도 같은 식으로 만든다 — 승격된 프로세스가 `mkdir` 로 만들면 소유자가
    # Administrators 가 될 수 있어 승격 없는 워커가 나중에 못 쓴다(M14 PR9 의 한 번 승격)
    make_folder(folder.parent)
    from remote_ci_monitor import winfiles

    try:
        winfiles.make_private_folder(folder)
    except FileExistsError:
        pass


def key_fingerprint(public_key: str) -> str:
    """`SHA256:<base64>` — `ssh-keygen -l` 이 보이는 꼴. `public_key_ok` 를 지난 키여야 한다."""
    blob = base64.b64decode(public_key.split()[1])
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def public_key_ok(key: Any) -> bool:
    """주석 없는 ed25519 공개키 두 칸(F12)."""
    return isinstance(key, str) and PUBKEY_RE.fullmatch(key) is not None


def check_offer(body: Any) -> str | None:
    """`POST /worker/ssh` 의 본문 꼴 — 문제가 있으면 그 말, 없으면 None(§4.8 3 번)."""
    if not isinstance(body, dict):
        return "the body must be an object"
    state = body.get("state")
    if state == "prepared":
        want = PREPARED_KEYS
    elif state == "not_prepared":
        want = NOT_PREPARED_KEYS
    else:
        return "state must be prepared or not_prepared"
    if set(body) != want:
        return "the body has the wrong keys"
    if body.get("v") != 1 or isinstance(body.get("v"), bool):
        return "v must be 1"
    if not isinstance(body["nonce"], str) or HEX64_RE.fullmatch(body["nonce"]) is None:
        return "nonce must be 64 hex characters"
    if not isinstance(body["mac"], str) or HEX64_RE.fullmatch(body["mac"]) is None:
        return "mac must be 64 hex characters"
    if state == "not_prepared":
        if body["why"] not in WHY_FROM_SUB:
            return "why is not a known word"
        return None
    user, port, keys = body["user"], body["port"], body["host_keys"]
    if not isinstance(user, str) or USER_RE.fullmatch(user) is None:
        return "user is not a login name"
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        return "port must be 1..65535"
    if not isinstance(keys, list) or not 1 <= len(keys) <= 3:
        return "host_keys must hold one to three keys"
    if not all(isinstance(k, str) and HOSTKEY_RE.fullmatch(k) for k in keys):
        return "a host key has the wrong shape"
    return None


def offer_mac_fields(name: str, body: dict[str, Any]) -> tuple[str, ...]:
    """제안의 MAC 이 덮는 칸들(`rcm-ssh-offer-v1` 뒤). 서브와 메인이 같은 함수를 쓴다."""
    prepared = body.get("state") == "prepared"
    return (
        name,
        str(body.get("state", "")),
        str(body.get("user", "")) if prepared else "",
        str(body.get("port", "")) if prepared else "",
        "\n".join(body.get("host_keys", [])) if prepared else "",
        str(body.get("why", "")) if not prepared else "",
        str(body.get("nonce", "")),
    )


# ── 시각 · 서브의 줄 ──────────────────────────────────────────────────────────


def expiry_text(when: datetime) -> str:
    """`expiry-time` 의 UTC `YYYYMMDDHHMMSSZ`(F52)."""
    return when.astimezone(UTC).strftime("%Y%m%d%H%M%SZ")


def parse_expiry(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def authorized_line(public_key: str, pair_id: str, expires: datetime) -> str:
    """서브가 직접 만드는 줄. 옵션은 서버가 준 것이 아니라 이 상수다(§4.8)."""
    return f'{OPTIONS},expiry-time="{expiry_text(expires)}" {public_key} {MARK} pair:{pair_id}'


def selftest_line(public_key: str, expires: datetime) -> str:
    return f'restrict,expiry-time="{expiry_text(expires)}" {public_key} {SELFTEST_MARK}'


@dataclass(frozen=True)
class ParsedLine:
    expires: datetime
    public_key: str
    pair_id: str


def parse_line(line: str) -> ParsedLine | None:
    m = LINE_RE.fullmatch(line)
    if m is None:
        return None
    expires = parse_expiry(m.group(1))
    if expires is None:
        return None
    return ParsedLine(expires, m.group(2), m.group(3))


def find_line(text: str, pair_id: str | None = None) -> str | None:
    """rcm 표식이 붙은 줄 하나(`pair_id` 가 있으면 그 메인의 것)."""
    for line in text.split("\n"):
        got = parse_line(line)
        if got is not None and (pair_id is None or got.pair_id == pair_id):
            return line
    return None


def renew_due(line: str, now: datetime) -> bool:
    """남은 기한이 6일보다 짧으면 참(§4.10). 읽을 수 없는 줄은 거짓 — 늘릴 것이 없다."""
    got = parse_line(line)
    return got is not None and got.expires - now < timedelta(days=RENEW_BELOW_DAYS)


def add_line(text: str, line: str) -> str:
    """줄을 더한다. 마지막 줄에 줄바꿈이 없으면 앞에 줄바꿈 하나를 더하고, 그때는 이 줄도 줄바꿈
    없이 끝낸다 — 그래야 뺄 때 원래 바이트로 돌아간다."""
    if text == "" or text.endswith("\n"):
        return f"{text}{line}\n"
    return f"{text}\n{line}"


def remove_line(text: str, line: str) -> str:
    """`add_line` 이 더한 줄을 뺀다. 같은 바이트의 줄만 빼고 그 밖은 그대로 둔다."""
    if text.endswith("\n" + line):
        return text[: -len(line) - 1]
    if text.startswith(line + "\n"):
        return text[len(line) + 1 :]
    return text.replace("\n" + line + "\n", "\n", 1) if ("\n" + line + "\n") in text else text


def replace_line(text: str, old: str, new: str) -> str:
    """같은 바이트의 `old` 줄 하나를 `new` 로 바꾼다. 없으면 그대로."""
    if text.startswith(old + "\n") or text == old:
        return new + text[len(old) :]
    return text.replace("\n" + old, "\n" + new, 1) if ("\n" + old) in text else text


# ── 원자적 쓰기 ──────────────────────────────────────────────────────────────


def atomic_write(path: Path | str, data: bytes, *, mode: int | None = None) -> None:
    """같은 폴더의 임시 파일에 쓰고 fsync 한 뒤 이름을 바꾼다. 심볼릭 링크면 대상이 있는 자리에서
    그렇게 하고 링크는 링크로 남긴다. 있던 파일의 모드는 그대로, 새 파일은 0600(폴더는 0700)."""
    target = Path(os.path.realpath(path)) if os.path.islink(path) else Path(path)
    if os.path.islink(path) and not os.path.lexists(target):
        # 끊어진 링크는 쓰지 않는다 — 대상의 폴더를 만들면 `~/.ssh` 밖에 폴더가 생긴다
        raise FileNotFoundError(f"{path} is a link to a missing target")
    folder = target.parent
    if winapi.IS_WINDOWS:
        # 모드 비트도 `fchmod` 도 없다 — 나 · SYSTEM · Administrators 만 적힌 접근 목록으로 쓴다.
        # sshd 가 키 파일에 요구하는 소유자 · 접근 목록과 같다(M14 §4.4)
        from remote_ci_monitor import winfiles

        make_folder(folder)
        winfiles.write_private(target, data)
        return
    if not folder.exists():
        folder.mkdir(parents=True, mode=0o700)
    if mode is None:
        try:
            mode = stat.S_IMODE(target.stat().st_mode)
        except OSError:
            mode = 0o600
    tmp = folder / f".{target.name}.rcm-tmp-{secrets.token_hex(8)}"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, data)
            os.fchmod(fd, mode)
            os.fsync(fd)
        finally:
            os.close(fd)
        if BEFORE_RENAME is not None:
            BEFORE_RENAME(tmp)
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    with contextlib.suppress(OSError):
        dfd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)


# ── `~/.ssh/config` 의 Include 묶음 ───────────────────────────────────────────


def _bundle_lines(data_dir: Path | str) -> list[str]:
    where = fwd(data_dir)  # Windows 는 `/` 로 바꾸고 따옴표로 감싸야 빈칸이 든 경로도 읽힌다
    return [
        f"# >>> rcm {where} >>>",
        f'Include "{where}/ssh/config"',
        f"# <<< rcm {where} <<<",
    ]


def _bundle_at(text: str, data_dir: Path | str) -> tuple[int, int] | None:
    """묶음 세 줄(줄 끝 줄바꿈 포함)의 [시작, 끝) — 줄의 처음에서 시작하는 것만."""
    block = "\n".join(_bundle_lines(data_dir)) + "\n"
    at = 0 if text.startswith(block) else text.find("\n" + block)
    if at < 0:
        return None
    start = at if at == 0 else at + 1
    return start, start + len(block)


def bundle_has(text: str, data_dir: Path | str) -> bool:
    return _bundle_at(text, data_dir) is not None


def bundle_add(text: str, data_dir: Path | str) -> str:
    """맨 위 세 줄로 묶음을 더한다(F10 (a) — managed 가 모두 이긴다). 이미 있으면 그대로."""
    if bundle_has(text, data_dir):
        return text
    return "\n".join(_bundle_lines(data_dir)) + "\n" + text


def bundle_remove(text: str, data_dir: Path | str) -> str:
    at = _bundle_at(text, data_dir)
    return text if at is None else text[: at[0]] + text[at[1] :]


# ── 메인의 managed 파일 ──────────────────────────────────────────────────────


@dataclass
class Entry:
    """기기 하나의 managed 항목."""

    name: str
    connected_at: str
    addr: str
    user: str
    port: int
    aliases: list[str]
    host_keys: list[str]
    key_path: str


def _q(path: str) -> str:
    path = fwd(path)
    return f'"{path}"' if re.search(r"\s", path) else path


def managed_config(entries: list[Entry], data_dir: Path | str) -> str:
    """기기마다 표식 블록 하나. 별칭이 없는 기기(`alias_taken`)는 블록이 없다."""
    out: list[str] = []
    for e in entries:
        if not e.aliases:
            continue
        out += [
            f"# rcm device {e.name} {e.connected_at}",
            f"Host {' '.join(e.aliases)}",
            f"  HostName {e.addr}",
            f"  User {e.user}",
            f"  Port {e.port}",
            f"  IdentityFile {_q(e.key_path)}",
            "  IdentitiesOnly yes",
            f"  UserKnownHostsFile {_q(f'{fwd(data_dir)}/ssh/known_hosts')}",
            f"  HostKeyAlias rcm-{e.name}",
            "  StrictHostKeyChecking yes",
            f"# end rcm device {e.name}",
        ]
    return "\n".join(out) + "\n" if out else ""


def cut_device(text: str, name: str) -> str:
    """그 기기의 블록만 잘라 낸다. 다른 기기의 바이트는 그대로다."""
    out: list[str] = []
    skipping = False
    for line in text.splitlines():
        if line.startswith(f"# rcm device {name} "):
            skipping = True
        if not skipping:
            out.append(line)
        if line == f"# end rcm device {name}":
            skipping = False
    return "\n".join(out) + "\n" if out else ""


def known_hosts_text(entries: list[Entry]) -> str:
    """`rcm-<기기> <호스트 키>` 줄들. 별칭이 없는 기기는 넣지 않는다."""
    lines = [f"rcm-{e.name} {k}" for e in entries if e.aliases for k in e.host_keys]
    return "\n".join(lines) + "\n" if lines else ""


# ── 별칭 규칙 ────────────────────────────────────────────────────────────────

_HOST_LINE = re.compile(r"(?i)^\s*host(?:\s*=\s*|\s+)(.*)$")
_INCLUDE_LINE = re.compile(r"(?i)^\s*include(?:\s*=\s*|\s+)(.*)$")


def _stat_pair(path: Path) -> list[int]:
    st = path.stat()
    return [st.st_mtime_ns, st.st_size]


class HostTokens(set):
    """`Host` 의 평범한 토큰(소문자). `patterns` 는 와일드카드 토큰이다 — 맨 `*` 는 빼고, 둘째
    별칭(`<기기>`)만 가로챌 수 있는지 볼 때 쓴다."""

    def __init__(self) -> None:
        super().__init__()
        self.patterns: list[str] = []


def user_host_tokens(
    config: Path, ssh_dir: Path, *, skip: Path | None = None
) -> tuple[set[str] | None, dict[str, list[int]]]:
    """사용자 config 와 그것이 Include 하는 파일의 `Host` 토큰(소문자). 읽지 못한 파일 · 16 단계를
    넘는 Include 는 충돌로 본다 — 토큰은 None. 와일드카드 · 부정 토큰은 충돌로 보지 않는다.
    `inputs` 는 읽은 파일의 [mtime_ns, size]다(LV87). 없는 사용자 config 는 빈 세계다."""
    tokens = HostTokens()
    inputs: dict[str, list[int]] = {}
    skipped = None if skip is None else os.path.realpath(skip)
    seen: list[str] = []

    def walk(path: Path, depth: int) -> bool:
        real = os.path.realpath(path)
        if real == skipped:
            return True
        if depth > INCLUDE_DEPTH or real in seen:
            return False
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            inputs[str(path)] = _stat_pair(path)
        except OSError:
            return False
        seen.append(real)
        try:
            for raw in text.splitlines():
                line = raw.split("#", 1)[0]
                m = _HOST_LINE.match(line)
                if m:
                    try:
                        words = shlex.split(m.group(1), posix=True)
                    except ValueError:
                        return False  # 읽을 수 없는 줄은 충돌로 본다
                    for tok in words:
                        low = tok.lower()
                        if low.startswith("!"):
                            continue
                        if any(c in low for c in "*?"):
                            if low.strip("*") and not low.startswith("!"):
                                tokens.patterns.append(low)  # 맨 `*` 는 모두에 맞아 뺀다
                        else:
                            tokens.add(low)
                    continue
                m = _INCLUDE_LINE.match(line)
                if m:
                    try:
                        patterns = shlex.split(m.group(1), posix=True)
                    except ValueError:
                        return False
                    for pattern in patterns:
                        pattern = os.path.expanduser(pattern)
                        if not os.path.isabs(pattern):
                            pattern = str(ssh_dir / pattern)
                        for found in sorted(glob.glob(pattern)):
                            if os.path.isdir(found):
                                continue
                            if not walk(Path(found), depth + 1):
                                return False
        finally:
            seen.pop()
        return True

    if not config.exists() and not config.is_symlink():
        return set(), {}
    return (tokens if walk(config, 1) else None), inputs


def inputs_changed(inputs: dict[str, list[int]]) -> bool:
    """읽었던 파일의 (mtime_ns, size)가 하나라도 달라졌거나 없어졌으면 참."""
    for name, was in inputs.items():
        try:
            if _stat_pair(Path(name)) != list(was):
                return True
        except OSError:
            return True
    return False


def choose_aliases(
    name: str, *, user_tokens: set[str] | None, known: Callable[[str], bool]
) -> list[str]:
    """`rcm-<기기>` 가 먼저, 가로챌 위험이 없으면 `<기기>` 가 둘째다(§4.9). 후보마다 세 검사를
    지난다: 점이 없을 것(둘째만), 사용자 `Host` 토큰에 없을 것, known_hosts 에 없을 것. 사용자
    파일을 읽지 못했으면(None) 아무것도 쓰지 않는다 — 닫힌 쪽."""
    if user_tokens is None:
        return []
    out: list[str] = []
    for cand in (f"rcm-{name}", name):
        if cand == name and "." in name:
            continue
        # known_hosts 는 실제 호스트 이름을 가로채지 않으려는 검사라 `<기기>` 만 본다(F10b · F12b).
        # `rcm-` 이름은 known_hosts 에 있을 일이 없고, 도구가 없을 때도 늘 후보다(LV86)
        if cand.lower() in user_tokens or (
            cand == name
            and (
                known(cand)
                or any(
                    fnmatch.fnmatchcase(cand.lower(), p)
                    for p in getattr(user_tokens, "patterns", ())
                )
            )
        ):
            continue
        out.append(cand)
    return out
