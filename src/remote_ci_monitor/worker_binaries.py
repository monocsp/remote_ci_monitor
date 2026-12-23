"""서버가 Rust 워커 바이너리 `rcmw` 를 내주고 앞단이 받아 둔다.

M5u 결정 364 · 365 · 370, 오너 Q3 (a) · Q4 (a) · Q8 (d).

서버 쪽. `[server] worker_binaries_dir` 아래에 운영자가 릴리스 자산(또는 `cargo build`)으로

    <버전>/<target>/rcmw       # Windows target 은 `rcmw.exe`
    <버전>/SHA256SUMS          # `<sha256>  <target>/rcmw` 줄(sha256sum 꼴). Windows 는 `…/rcmw.exe`

을 둔다. 라우트 `GET /worker/binary/<target>`(워커 토큰)은 **서버 자기 버전**의 그 파일을 내주고
`X-RCM-SHA256`(SHA256SUMS 의 값) · `X-RCM-Version` 을 머리에 싣는다. 결정 81 의 「서버가 도는 것과
받는 것이 같다」를 지키려고 다른 버전은 내주지 않는다. 없으면 404 `no_worker_binary` 다. 서버
머신의 `rcm check` 는 같은 판정(`served_binary`)으로 `local rcmw` 행을 낸다 — 라우트와 행이
갈리지 않는다.

앞단 쪽. `implementation = "rust"` 인데 `rust_binary` 가 없으면 `fetch` 가 서버의 `rcmw` 를
`$XDG_CACHE_HOME/rcm/workers/<sha256 앞 16자>/rcmw` 에 받는다. 신뢰 모델은 따라가기와 같다
(`follow.py` 머리, F25): 서버가 준 코드를 실행한다. sha256 은 전송 중 깨짐을 잡는 장치이지 위조를
막는 장치가 아니다. 막는 것은 셋 — 리다이렉트를 따르지 않아 토큰이 다른 호스트로 가지 않고, 0700 ·
내 소유 폴더만 써서 남이 바꿔치지 못하고, 크기 상한과 sha256 으로 잘리거나 깨진 파일을 쓰지 않는다.
「서명 검증」은 약속하지 않는다.

Python 으로 도는 길은 서버의 404 `no_worker_binary`(`NoServedBinary`) 하나다. 나머지는 모두
`FetchError` 이고 부르는 쪽이 한 줄과 종료 2 로 끝낸다(결정 362 · 365).
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import http.client
import json
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from remote_ci_monitor import winapi

#: 내주는 target(Q8 (d) — 증거가 있는 macOS arm64 와 Windows x86_64 둘, M17 R3). 증거가 없는
#: target 은 이 목록과 `SHA256SUMS` 에 없다(RW30). 앞단은 이 목록 밖의 머신에서 서버에 묻지 않고
#: 종료 2 다
SERVED_TARGETS = ("aarch64-apple-darwin", "x86_64-pc-windows-msvc")
#: `rcm check --config` 의 `local rcmw` 행이 모두 있어야 하는 target — 서버가 내주는 target 전부다
#: (M17 R3: 릴리스가 Windows 판을 싣고 설치기가 둘 다 둔다. R2 까지는 POSIX 출력 보존으로 하나)
CHECK_TARGETS = SERVED_TARGETS
BINARY_NAME = "rcmw"
#: Windows 판의 파일 이름(M17 R2) — 서버의 폴더 · `SHA256SUMS` · 캐시 모두 이 이름이다
WINDOWS_BINARY_NAME = "rcmw.exe"
SUMS_NAME = "SHA256SUMS"
ROUTE = "/worker/binary/"
NO_BINARY_CODE = "no_worker_binary"
SHA_HEADER = "X-RCM-SHA256"
VERSION_HEADER = "X-RCM-Version"
#: 받는 바이너리의 상한(바이트). 릴리스 `rcmw` 는 1~2 MB 다
MAX_BINARY_BYTES = 64 * 1024 * 1024
#: 받기 전체의 시한(초) — 조금씩 흘리는 서버도 이 안에 끊는다
FETCH_TOTAL_SECONDS = 120.0
#: 소켓 동작마다의 시한(초)
FETCH_SOCKET_SECONDS = 15.0
#: 404 본문을 읽는 상한
ERROR_BODY_MAX = 64 * 1024
CHUNK = 64 * 1024
CHECK_ROW = "local rcmw"
#: 캐시 폴더 이름(`$XDG_CACHE_HOME/rcm/` 아래 — 따라가기의 `clients/` 곁)
CACHE_DIR = "workers"
#: 받는 중인 임시 파일의 머리(따라가기 캐시와 같은 이름 — `follow.prune` 의 규칙)
TMP_PREFIX = ".tmp-"
TRASH_PREFIX = ".trash-"
_SHA_RE = re.compile(r"[0-9a-f]{64}")
_SHA16_RE = re.compile(r"[0-9a-f]{16}")
_TRIPLES = {
    ("darwin", "arm64"): "aarch64-apple-darwin",
    ("darwin", "x86_64"): "x86_64-apple-darwin",
    ("linux", "arm64"): "aarch64-unknown-linux-gnu",
    ("linux", "x86_64"): "x86_64-unknown-linux-gnu",
    ("win32", "x86_64"): "x86_64-pc-windows-msvc",
}


def binary_name(target: str) -> str:
    """그 target 의 파일 이름 — Windows 판은 `rcmw.exe` 다."""
    return WINDOWS_BINARY_NAME if target.endswith("-windows-msvc") else BINARY_NAME


@dataclass(frozen=True)
class Served:
    """서버가 내줄 수 있는 바이너리 하나."""

    path: Path
    sha256: str
    #: 라우트가 판정할 때 연 파일(`keep_open`) — 보내기가 같은 파일을 쓴다
    fh: BinaryIO | None = field(default=None, compare=False, repr=False)


class FetchError(Exception):
    """서버의 바이너리를 쓸 수 없다 — 한 줄과 종료 2(Python 으로 물러나지 않는다). 서버가 503 으로
    답했으면 `status` 와 읽은 본문(`body`)이 있다 — 교체 중(`handing_over`)이거나 옮겨 갔다
    (`handed_over` + `to_url`)는 뜻이다(M9 PR2)."""

    def __init__(
        self,
        message: str,
        *,
        status: int = 0,
        body: dict[str, Any] | None = None,
        retry: bool = False,
    ):
        super().__init__(message)
        self.status = status
        self.body = body or {}
        #: 짝지은 설정에서 물러서며 다시 해 볼 실패(M13 PR2, 결정 682): 닿지 않음 · 관문의 거절 ·
        #: 401 · 5xx · 받다가 끊김 · 시한. 물러서도 달라지지 않는 것(3xx · 403 · 코드 없는 404 ·
        #: sha256 · 크기)은 거짓이다
        self.retry = retry


class NoServedBinary(Exception):
    """서버가 404 `no_worker_binary` 로 답했다 — 그 버전 · target 의 바이너리가 서버에 없다.
    Q4 (a) 의 길: 앞단이 한 줄을 남기고 Python 워커로 돈다."""

    def __init__(self, version: str, target: str):
        super().__init__(version, target)
        self.version = version
        self.target = target


class VersionMismatch(Exception):
    """서버가 내주는 `rcmw` 가 이 앞단과 다른 버전이다 — 받지 않는다."""

    def __init__(self, served: str):
        super().__init__(served)
        self.served = served


# ── 서버 쪽 ───────────────────────────────────────────────────────────────────


def read_sums(text: str) -> dict[str, str]:
    """`SHA256SUMS` 의 {이름: sha256}. sha256sum 이 쓰는 두 꼴(`<hex>  <이름>`, `<hex> *<이름>`)만
    읽고 나머지 줄은 건너뛴다."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](\S.*)", raw.strip())
        if m:
            out[m.group(2).strip()] = m.group(1).lower()
    return out


def _version_ok(version: str) -> bool:
    from remote_ci_monitor.follow import valid_version

    return valid_version(version)


def _expand(raw: Any) -> Path | None:
    """`~` 를 푼 경로. 모르는 사용자(`~nosuchuser/…`)의 RuntimeError 는 None 이다 — 행과 라우트가
    트레이스백 대신 「없다」 로 답한다(P6-1 P3-L (a))."""
    try:
        return Path(raw).expanduser()
    except (RuntimeError, ValueError):  # mutcheck: m5u-binary-folder-name-crashes
        return None


def _no_block(path: str, flags: int) -> int:
    # 그 자리에 FIFO 가 있어도 여는 데서 멈추지 않는다 — 보통 파일인지는 연 fd 로 본다
    # Windows 에는 FIFO 도 `O_NONBLOCK` 도 없다
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))


#: 「없다」 로 보는 errno — 그 밖의 OSError 는 있는데 못 여는 것이라 까닭을 말한다(triage-1 L1)
_ABSENT = frozenset({errno.ENOENT, errno.ENOTDIR})


def _unopenable(path: Path, e: OSError) -> str | None:
    """`path` 를 못 연 까닭(행 · 서버 로그에 그대로). 그냥 없으면 None."""
    if e.errno in _ABSENT:
        return None
    if e.errno == errno.EISDIR:
        return f"{path} is not a regular file"
    return f"cannot read {path} ({e.strerror or e})"


def served_binary(
    folder: Any, version: str, target: str, *, keep_open: bool = False
) -> Served | None:
    """`judge` 의 판정만. 라우트와 행은 까닭도 받으려고 `judge` 를 부른다."""
    return judge(folder, version, target, keep_open=keep_open)[0]


def judge(
    folder: Any, version: str, target: str, *, keep_open: bool = False
) -> tuple[Served | None, str | None]:
    """`folder/<version>/<target>/rcmw` 를 열 수 있고, 연 것이 보통 파일이고, `SHA256SUMS` 에 그
    줄이 있으면 (그것, None). 아니면 (None, 까닭) — 라우트의 404 `no_worker_binary` 와
    `local rcmw` 의 warn 이 이 하나로 정해진다. 까닭은 파일이 있는데 쓸 수 없을 때만 있다(모드 ·
    소유자 · 보통 파일 아님 · `SHA256SUMS` 를 못 읽음 · 그 파일은 있는데 `SHA256SUMS` 에 줄이 없음).
    그냥 없으면 None 이다 — 올린 뒤 아직 옮기지 않은 서버의 정상 상태라서(Q4 (a)) 행의
    「no rcmw … in <폴더>」 로 충분하다.

    「내준다」 는 열 수 있다는 뜻이다(P6-1 G5). 있기만 하고 못 여는 파일(모드 000 · 남의 소유)을
    행은 ok 로, 라우트는 일반 500 으로 말하면 모든 Rust 워커가 종료 2 인데 점검은 정상으로
    보인다. 라우트는 `keep_open` 으로 판정할 때 연 파일(`Served.fh`)을 받아 그대로 보낸다 —
    판정과 보내기 사이에 지워져도 500 이 아니다. 행은 판정만 하고 닫는다.

    target 은 `SERVED_TARGETS` 에 든 것만 받는다(경로 조각이 되기 전에 허용 목록으로 거른다)."""
    if not folder or target not in SERVED_TARGETS or not _version_ok(version):
        return None, None
    root = _expand(folder)
    if root is None:
        return None, None
    base = root / version
    name = binary_name(target)
    path = base / target / name
    try:
        fh = open(path, "rb", opener=_no_block)  # noqa: SIM115 — 아래에서 닫거나 넘긴다
    except OSError as e:  # mutcheck: m5u-binary-served-unopenable
        return None, _unopenable(path, e)
    except ValueError:  # 경로에 NUL — 그런 이름의 파일은 없다(P6-1 P3-L (a))
        return None, None
    sums_path = base / SUMS_NAME
    try:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            fh.close()
            return None, f"{path} is not a regular file"
        sums = read_sums(sums_path.read_text(encoding="utf-8", errors="replace"))
    except OSError as e:
        fh.close()
        return None, _unopenable(sums_path, e)
    sha = sums.get(f"{target}/{name}")
    if not sha or not keep_open:
        fh.close()
    if not sha:
        # 파일은 있는데 그 줄이 없다 — 운영자가 고칠 것은 줄이다(S-F7). 파일이 없는 경우와
        # 글이 같으면 어디를 봐야 할지 모른다
        # mutcheck: m17-sums-line-missing-says-nothing
        return None, f"{path} is there but {sums_path} has no line for {target}/{name}"
    return Served(path, sha, fh if keep_open else None), None


#: 서버 로그에 남긴 못 내주는 까닭 — {(폴더, target): 까닭}. 같은 까닭은 요청마다 쏟아지지 않게
#: 한 번만, 내준 뒤(또는 그냥 없어진 뒤) 다시 못 열면 다시 한 번(triage-1 L1). 열쇠는
#: `SERVED_TARGETS` 의 target 과 설정의 폴더뿐이라 요청이 늘리지 못한다
_REFUSALS: dict[tuple[str, str], str] = {}
_REFUSALS_LOCK = threading.Lock()


def note_refusal(
    folder: Any, version: str, target: str, why: str | None, log: Callable[[str], None]
) -> None:
    """라우트가 판정마다 부른다. `why` 가 있으면 처음 한 번 서버 로그에 한 줄, 없으면 잊는다.
    워커가 받는 404 는 그대로다(와이어 고정) — 까닭은 서버를 돌리는 사람에게만 간다."""
    key = (str(folder), target)
    with _REFUSALS_LOCK:
        if why is None:
            _REFUSALS.pop(key, None)
            return
        if _REFUSALS.get(key) == why:  # mutcheck: m5u-route-logs-every-refusal
            return
        _REFUSALS[key] = why
    log(
        f"rcmw {version} for {target}: {why} — answering 404 {NO_BINARY_CODE}, "
        "so Rust workers run the Python worker"
    )


def send_binary(handler: Any, served: Served, version: str) -> None:
    """200 과 `served_binary(..., keep_open=True)` 가 연 그 파일(닫는다). HEAD 면 머리만. 받는
    쪽이 끊으면(캐시에 이미 있었다) 조용히 멈춘다."""
    fh = served.fh  # mutcheck: m5u-send-binary-reopens-the-path
    if fh is None:
        raise ValueError("send_binary needs served_binary(..., keep_open=True)")
    with fh:
        size = os.fstat(fh.fileno()).st_size
        handler.send_response(200)
        handler.send_header("Content-Type", "application/octet-stream")
        handler.send_header("Content-Length", str(size))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header(SHA_HEADER, served.sha256)
        handler.send_header(VERSION_HEADER, version)
        handler.end_headers()
        if handler.command == "HEAD":
            return
        try:
            while True:
                chunk = fh.read(CHUNK)
                if not chunk:
                    break
                handler.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            handler.close_connection = True


def local_rcmw_row(cfg: Any) -> tuple[str, bool | None, str] | None:
    """서버 머신 `rcm check --config` 의 `local rcmw` 행(결정 365 · RW20 (a)). 키가 없으면 None
    (행 없음 — Rust 를 쓰지 않는 서버에 새 warn 이 생기지 않는다). 이 설치의 버전으로 target 마다
    `served_binary` 를 부르고, 하나라도 없으면 warn(종료 코드는 그대로), 다 있으면 ok."""
    from remote_ci_monitor import __version__

    raw = cfg.server.worker_binaries_dir
    if not raw:
        return None
    folder = _expand(raw) or Path(raw)
    judged = [(t, judge(folder, __version__, t)) for t in CHECK_TARGETS]
    missing = [(t, why) for t, (got, why) in judged if got is None]
    if missing:  # mutcheck: m5u-check-row-ignores-missing-rcmw
        target, why = missing[0]
        where = f" in {folder}"
        if why:  # mutcheck: m5u-check-row-hides-why-unopenable
            # 있는데 못 연다 — 경로와 까닭이 운영자가 고칠 것이다(triage-1 L1)
            where = f": {why}"
        return (
            CHECK_ROW,
            None,
            f"no rcmw {__version__} for {target}{where} — Rust workers will run the Python worker",
        )
    return (CHECK_ROW, True, f"{__version__} · {' · '.join(CHECK_TARGETS)} · {folder}")


# ── 앞단 쪽 ───────────────────────────────────────────────────────────────────


def target_for(plat: str, machine: str, translated: bool | None = None) -> str | None:
    """이 머신의 target 이름. Rosetta 아래(`translated`)의 macOS 는 x86_64 로 보여도 arm64 다."""
    m = (machine or "").lower()
    m = {"aarch64": "arm64", "amd64": "x86_64", "x64": "x86_64"}.get(m, m)
    name = "darwin" if plat == "darwin" else ("linux" if plat.startswith("linux") else plat)
    if name == "darwin" and m == "x86_64" and translated:
        m = "arm64"
    return _TRIPLES.get((name, m))


def _translated() -> bool | None:
    """macOS 의 `sysctl.proc_translated` — 1 이면 이 프로세스는 Rosetta 아래다. 모르면 None."""
    try:
        done = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "sysctl.proc_translated"],
            capture_output=True,
            text=True,
            errors="replace",  # mutcheck: worker-binaries-sysctl-decode-strict
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = done.stdout.strip()
    return True if value == "1" else (False if value == "0" else None)


def host_arch() -> str:
    """이 기계의 실제 아키텍처 이름(arm64 · x86_64 …). Rosetta 아래의 macOS 는 arm64."""
    from remote_ci_monitor.worker_launch import normalize_arch

    machine = normalize_arch(platform.machine())
    if sys.platform == "darwin" and machine == "x86_64" and _translated():
        return "arm64"
    return machine


def host_target() -> str | None:
    """이 머신의 target(`aarch64-apple-darwin` …). 모르는 플랫폼이면 None."""
    return target_for(sys.platform, host_arch(), False)


def _strict_dir(path: Path) -> None:
    """내 소유 · 0700 인 폴더만 쓴다(없으면 0700 으로 만든다). 아니면 `FetchError`. Windows 는
    이 계정만 여는 접근 목록의 폴더만 쓴다 — 소유자 SID 가 나이고 `private_problem` 이 없다."""
    if winapi.IS_WINDOWS:
        _strict_dir_windows(path)
        return
    try:
        if not os.path.isdir(path):
            os.makedirs(path, mode=0o700, exist_ok=True)
            os.chmod(path, 0o700)
        st = os.lstat(path)
    except OSError as e:
        raise FetchError(f"cannot use {path}: {e.strerror or e}") from e
    if not stat.S_ISDIR(st.st_mode):
        raise FetchError(f"{path} is not a folder")
    if st.st_uid != os.geteuid():  # mutcheck: m5u-binary-cache-owner-unchecked
        raise FetchError(f"{path} belongs to another user")
    if stat.S_IMODE(st.st_mode) != 0o700:  # mutcheck: m5u-binary-cache-mode-unchecked
        raise FetchError(f"{path} is not 0700 (mode {stat.S_IMODE(st.st_mode):o})")


def _strict_dir_windows(path: Path) -> None:
    from remote_ci_monitor import winfiles

    try:
        if not os.path.isdir(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                winfiles.make_private_folder(path)
            except FileExistsError:
                pass
        st = os.lstat(path)
    except OSError as e:
        raise FetchError(f"cannot use {path}: {e.strerror or e}") from e
    if not stat.S_ISDIR(st.st_mode) or winfiles.is_reparse(path):
        raise FetchError(f"{path} is not a folder")
    if not winfiles.owned_by_me(path):
        raise FetchError(f"{path} belongs to another user")
    why = winfiles.private_problem(path)
    if why:
        raise FetchError(f"{path} is not private: {why}")


def _cache_folder(root: Path) -> Path:
    """`<root>/workers` — 뿌리(`$XDG_CACHE_HOME/rcm`)는 따라가기와 같은 규칙으로 보고 그 아래
    `workers/` 는 0700 이어야 한다."""
    from remote_ci_monitor.follow import FollowError, check_cache_safe

    try:
        check_cache_safe(root)
    except FollowError as e:
        # `reason` 은 속성이다 — 부르면 TypeError 로 앞단이 트레이스백과 함께 죽는다(P2-2)
        reason = e.reason  # mutcheck: m5u-binary-cache-root-reason-crash
        raise FetchError(f"the cache {root} cannot be used: {reason}") from e
    folder = root / CACHE_DIR
    _strict_dir(folder)
    return folder


def _sha_of(path: Path) -> str | None:
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(CHUNK), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _opener() -> urllib.request.OpenerDirector:
    from remote_ci_monitor.follow import no_redirect_opener

    return no_redirect_opener()  # mutcheck: m5u-binary-follow-takes-redirect


def _open(url: str, token: str | None, version: str, target: str) -> Any:
    from remote_ci_monitor.follow import FollowError, _headers

    try:
        headers = _headers(token, "application/octet-stream", url)
    except FollowError as e:
        # 짝지은 관문이 서버를 확인하지 못했다 — 토큰은 나가지 않았다. 다시 해 볼 실패다
        raise FetchError(
            "cannot reach the server: it did not prove it is the coordinator", retry=True
        ) from e
    req = urllib.request.Request(url, headers=headers)
    try:
        return _opener().open(req, timeout=FETCH_SOCKET_SECONDS)
    except urllib.error.HTTPError as e:
        code = e.code
        try:
            body = e.read(ERROR_BODY_MAX) if code in (404, 503) else b""
        except (OSError, http.client.HTTPException):
            body = b""
        finally:
            e.close()
        if code == 404:
            try:
                doc = json.loads(body) if body else None
            except ValueError:
                doc = None
            if isinstance(doc, dict) and doc.get("code") == NO_BINARY_CODE:
                raise NoServedBinary(version, target) from None
        if code == 503:
            try:
                answer = json.loads(body) if body else None
            except ValueError:
                answer = None
            raise FetchError(
                f"the server answered HTTP 503 for {ROUTE}{target}",
                status=503,
                body=answer if isinstance(answer, dict) else None,
                retry=True,
            ) from None
        if 300 <= code < 400:
            raise FetchError(
                f"the server answered {code} — rcm does not follow redirects; set server to the "
                "final URL"
            ) from None
        raise FetchError(
            f"the server answered HTTP {code} for {ROUTE}{target}",
            retry=code == 401 or code >= 500,  # mutcheck: rs-binary-403-retries
        ) from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        reason = getattr(e, "reason", None) or e
        text = getattr(reason, "strerror", None) or str(reason)
        raise FetchError(f"cannot reach the server: {text}", retry=True) from e


def _discard(tmp: Path) -> None:
    """임시 파일을 지운다. 지우다 난 오류(읽기 전용 · 사라진 폴더)는 삼킨다 — 앞의 사유를 가리지
    않게. 남은 것은 `prune_cache` 가 한 시간 뒤에 치운다(P6-1 G1)."""
    with contextlib.suppress(OSError):  # mutcheck: m5u-binary-cleanup-hides-reason
        tmp.unlink(missing_ok=True)


def _download(resp: Any, dest_folder: Path, size: int, sha: str) -> Path:
    """본문을 `dest_folder` 의 임시 파일로 흘려 받고 sha256 을 맞춘 뒤 그 경로를 준다. 실패면
    임시 파일을 지우고 `FetchError` — 캐시에 아무것도 남지 않는다. 임시 파일을 만들지 못하는
    것(가득 찬 디스크 · inode 바닥 · 읽기 전용)도 `FetchError` 다(P6-1 G1)."""
    tmp: Path | None = None
    ok = False
    try:
        fd, name = tempfile.mkstemp(prefix=TMP_PREFIX, dir=dest_folder)
        tmp = Path(name)
        digest = hashlib.sha256()
        got = 0
        with os.fdopen(fd, "wb") as fh:
            while True:
                try:
                    reader = getattr(resp, "read1", None) or resp.read
                    chunk = reader(CHUNK)
                except http.client.IncompleteRead as e:
                    got += len(e.partial)
                    chunk = b""
                except (OSError, http.client.HTTPException) as e:
                    raise FetchError(
                        f"the download broke off after {got} bytes: {e}", retry=True
                    ) from e
                if not chunk:
                    break
                got += len(chunk)
                if got > size:  # mutcheck: m5u-binary-stream-past-length
                    raise FetchError(f"the server sent more than the {size} bytes it announced")
                digest.update(chunk)
                fh.write(chunk)
        if got < size:
            raise FetchError(f"the download was truncated: got {got} of {size} bytes", retry=True)
        actual = digest.hexdigest()
        if actual != sha:  # mutcheck: m5u-binary-sha-unchecked
            raise FetchError(  # mutcheck: m5u-fallback-on-bad-binary
                f"its sha256 {actual[:16]}… does not match the server's {sha[:16]}…"
            )
        os.chmod(tmp, 0o700)
        ok = True
        return tmp
    except OSError as e:
        raise FetchError(f"cannot write {tmp or dest_folder}: {e.strerror or e}") from e
    finally:
        if not ok and tmp is not None:
            _discard(tmp)


def _older_than(path: Path, seconds: float, now: float) -> bool:
    try:
        return now - os.lstat(path).st_mtime > seconds
    except OSError:
        return False


def _remove(path: Path) -> None:
    """폴더면 통째로, 아니면 그 이름만(링크는 링크만) 지운다. 오류는 삼킨다."""
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, ignore_errors=True)
        return
    with contextlib.suppress(OSError):
        os.unlink(path)


def prune_cache(
    folder: Path,
    *,
    keep: int | None = None,
    protect: Path | None = None,
    now: float | None = None,
) -> list[Path]:
    """`workers/` 를 따라가기 캐시(`follow.prune`)와 같은 규칙으로 치운다. 앞단이 바이너리를 고른
    뒤마다 부른다. 지운 경로를 돌려준다. 치우다 난 오류는 삼킨다 — 치우기가 기동을 막지 않는다.

    받다가 죽었거나(SIGKILL · SIGTERM) 받기 상한에 버려진 앞단이 `<sha16>/` 에 남긴 `.tmp-*` 와
    `workers/` 의 `.trash-*` 는 `follow.LEFTOVER_SECONDS`(한 시간)가 지나면 지운다. 그보다 젊은
    것은 다른 앞단이 지금 받는 중일 수 있어 남긴다(P6-1 G2).

    `<sha16>/` 폴더는 최근에 쓴 `keep`(기본 `follow.KEEP_VERSIONS`, 3) 개와 `protect`(지금 exec
    할 바이너리의 폴더)를 남기고 지운다. 「최근에 쓴」 은 폴더의 mtime 이다 — 앞단이 고를 때마다
    찍는다(`_touch`). 지울 폴더는 `.trash-*` 로 옮긴 뒤 지운다 — 반쯤 지운 폴더가 받아 둔 것처럼
    보이지 않게. 링크 · 파일 · 모르는 이름은 남긴다(P6-1 G6)."""
    from remote_ci_monitor.follow import KEEP_VERSIONS, LEFTOVER_SECONDS

    keep = KEEP_VERSIONS if keep is None else keep
    now = time.time() if now is None else now
    removed: list[Path] = []
    used: list[tuple[int, str, Path]] = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return removed
    for name in names:
        path = folder / name
        if name.startswith((TMP_PREFIX, TRASH_PREFIX)):
            if _older_than(path, LEFTOVER_SECONDS, now):
                _remove(path)
                removed.append(path)
            continue
        if not _SHA16_RE.fullmatch(name):
            continue  # 모르는 이름은 남의 것일 수 있다
        try:
            st = os.lstat(path)
            inner = sorted(os.listdir(path)) if stat.S_ISDIR(st.st_mode) else []
        except OSError:
            continue
        gone = False
        for leftover in (path / n for n in inner if n.startswith(TMP_PREFIX)):
            if _older_than(leftover, LEFTOVER_SECONDS, now):
                _remove(leftover)
                removed.append(leftover)
                gone = True
        if gone:
            # 치운 것으로 폴더의 mtime(마지막으로 쓴 때)이 새로 보이지 않게 되돌린다
            with contextlib.suppress(OSError):
                os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        if stat.S_ISDIR(st.st_mode):
            used.append((st.st_mtime_ns, name, path))
    used.sort(reverse=True)
    for i, (_, _name, path) in enumerate(used):
        if i < keep or path == protect:  # mutcheck: m5u-binary-prune-drops-the-running-one
            continue
        trash = folder / f"{TRASH_PREFIX}{secrets.token_hex(6)}"
        try:
            os.rename(path, trash)
        except OSError:
            continue  # 다른 앞단이 먼저 옮겼다
        shutil.rmtree(trash, ignore_errors=True)
        removed.append(path)
    return removed


def _touch(path: Path) -> None:
    """`<sha16>/` 를 「방금 썼다」로 찍는다 — `prune_cache` 가 최근에 쓴 판을 남긴다."""
    with contextlib.suppress(OSError):
        os.utime(path)  # mutcheck: m5u-binary-use-not-stamped


def _fetch(server: str, token: str | None, target: str, root: Path, version: str) -> Path:
    folder = _cache_folder(root)
    url = server.rstrip("/") + ROUTE + target
    resp = _open(url, token, version, target)
    with resp:
        served = resp.headers.get(VERSION_HEADER) or ""
        if served != version:
            raise VersionMismatch(served or "?")
        sha = (resp.headers.get(SHA_HEADER) or "").strip().lower()
        if not _SHA_RE.fullmatch(sha):
            raise FetchError(f"the server's answer has no {SHA_HEADER}")
        try:
            size = int(resp.headers.get("Content-Length") or "")
        except ValueError:
            raise FetchError("the server's answer has no Content-Length") from None
        if size > MAX_BINARY_BYTES:
            raise FetchError(f"the server's rcmw is larger than {MAX_BINARY_BYTES} bytes")
        if size <= 0:
            raise FetchError("the server's rcmw is empty")
        dest_folder = folder / sha[:16]
        dest = dest_folder / binary_name(target)
        _strict_dir(dest_folder)
        _touch(dest_folder)  # 받는 중에도 가장 최근 — 다른 앞단의 정리가 이 폴더를 옮기지 않는다
        tmp: Path | None = None
        if _sha_of(dest) != sha:  # 같으면 이미 받아 둔 같은 바이트 — 본문은 읽지 않고 닫는다
            tmp = _download(resp, dest_folder, size, sha)
    if tmp is not None:
        try:
            os.replace(tmp, dest)
        except OSError as e:
            _discard(tmp)
            raise FetchError(f"cannot write {dest}: {e.strerror or e}") from e
    prune_cache(folder, protect=dest_folder)  # mutcheck: m5u-binary-cache-never-pruned
    return dest


def fetch(server: str, token: str | None, target: str, *, root: Path, version: str) -> Path:
    """서버의 `rcmw`(이 앞단과 같은 `version`)를 캐시에 두고 그 경로를 준다. 이미 같은 sha256 의
    파일이 있으면 본문을 받지 않는다. 받기 전체에 `FETCH_TOTAL_SECONDS` 를 건다.

    `NoServedBinary`(404 `no_worker_binary`) · `VersionMismatch` · `FetchError` 를 낸다."""
    from remote_ci_monitor.follow import _TIMEOUT, _bounded

    got = _bounded(
        lambda: _fetch(server, token, target, root, version),
        FETCH_TOTAL_SECONDS,
        "rcm-rcmw-fetch",
    )
    if got is _TIMEOUT:
        raise FetchError(f"the download took longer than {FETCH_TOTAL_SECONDS:.0f} s", retry=True)
    return got
