"""M5y 부팅 작업 측정 — docs/m5y-workplan.md §3.3 의 B1 ~ B14 와 B16 (B15 는 재지 않는다).

작업 스케줄러에 시험용 작업 하나를 등록해 재고 지운다. 등록과 지우기는 관리자 창에서 사람이 한다.
나머지 명령은 보통 창에서 돌린다. 모르는 값은 `—` 다. pytest 는 작업을 등록하지 않는다.

    python scripts/acceptance/m5y_boot_task.py prepare --server http://<같은 망의 다른 컴퓨터>:8790
        [--credential-repo URL] [--token-repo URL --token-file PATH]
    … register          # 관리자 창. B1 · B13
    … measure           # 보통 창. B2 ~ B6 · B10 · B12 · B14 · B16
    … measure-restart   # 보통 창. B11 (시험 작업의 지킴이를 끝내고 3 분까지 기다린다)
    로그오프했다가 로그인한 뒤:              … measure-logoff     # B7
    다시 시작하고 2 분 뒤 로그인한 뒤:        … measure-boot       # B8
    「종료」하고 전원 단추로 켠 뒤:           … measure-shutdown   # B9
    … cleanup           # 관리자 창. 작업과 시험 폴더를 지운다

`prepare` 는 다음에 칠 줄을 찍는다. B14 는 보통 계정에서 `prepare` 하고 다른 관리자 계정의 창에서
`register` 했을 때만 값이 나온다.

지키는 것:
  - 손대는 작업은 `TASK` 하나다. 운영 워커의 작업 · 설정 · 8787 은 읽지도 쓰지도 않는다.
  - 프로세스는 작업이 적어 둔 pid 와 시작 시각이 지금도 같을 때만 끝낸다.
  - 측정 줄에는 예 · 아니오와 수만 나온다. 계정 이름 · SID · 경로 · 주소 · git 의 출력은 없다.
  - 시험 폴더는 비공개이고 새로 만든 것만 쓴다. `prepare` 가 표식을 두고, 표식이 없는 폴더에서는
    `register` 와 `cleanup` 이 아무것도 하지 않는다. 지울 때는 이 스크립트가 만든 파일만 지운다.
  - `register` 는 XML 이 이 스크립트가 만드는 것과 같을 때만 등록한다. 그래도 XML · venv ·
    체크아웃에 쓸 수 있는 사람이 관리자 창에서 도는 것을 정하므로, 승인하는 관리자가 먼저 본다.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from remote_ci_monitor import doctor, winapi, winfiles, winproc
from remote_ci_monitor.core import setup as core
from remote_ci_monitor.core import winrules

TASK = "rcm-m5y-measure"
UNKNOWN = "—"
PRODUCTION_PORT = 8787
#: `prepare` 가 만든 폴더라는 표식. 시험 폴더에는 `worker.toml` 처럼 진짜 설정과 같은 이름이 있다
MARKER = "m5y-measure.marker"
MARK = b"made by m5y_boot_task.py prepare\n"
#: 이 스크립트가 시험 폴더에 만드는 파일 전부 — `cleanup` 은 이것만, 표식은 마지막에 지운다
FILES = (
    MARKER,
    "options.json",
    "worker.toml",
    "secret.bin",
    "task.xml",
    "register.json",
    "facts.json",
    "chain.json",
    "chain.ready",
    "starts.jsonl",
    "beats.txt",
    "mark.txt",
    "stop",
)
SECRET = b"m5y test value, not a credential"
#: 박자가 이보다 오래 비면 작업이 멈췄던 것이다(초)
GAP = 5.0

Row = tuple[str, str, str]


# ── 판정 (순수) ──────────────────────────────────────────────────────────────


def yes(value: bool | None) -> str:
    return UNKNOWN if value is None else "yes" if value else "no"


def server_problem(url: str) -> str | None:
    """시험 서버 주소로 쓸 수 없는 이유. 같은 망의 다른 컴퓨터여야 하고 운영 포트는 받지 않는다."""
    try:
        parts = urllib.parse.urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return "not a URL"
    if parts.scheme not in ("http", "https") or not host:
        return "not an http URL"
    if parts.username or parts.password:
        return "the URL must not carry a password"
    if port in (None, PRODUCTION_PORT):
        return f"give the port of a test server, not {PRODUCTION_PORT}"
    if host == "localhost":
        return "use another computer on the same network, not this one"
    with contextlib.suppress(ValueError):
        if ipaddress.ip_address(host).is_loopback:
            return "use another computer on the same network, not this one"
    return None


def identity(whoami: str, sid: str) -> dict[str, Any]:
    """`whoami /all` 의 글에서 (내 SID 인가, 승격됐나). 문구는 Windows 의 언어를 따르므로 SID 만
    본다. `S-1-16-N` 은 신뢰 수준이고 12288 부터가 관리자다."""
    level = re.search(r"\bS-1-16-(\d+)\b", whoami)
    mine = re.search(rf"(?<![\w-]){re.escape(sid)}(?![\w-])", whoami)
    return {"same_account": bool(mine), "elevated": int(level[1]) >= 12288 if level else None}


def path_difference(task: str, registry: tuple[str | None, str | None]) -> dict[str, Any]:
    """작업의 PATH 와 레지스트리로 만든 PATH(doctor 가 재는 값)의 차이 — 항목 수로만 적는다."""
    system, user = registry
    if system is None or user is None:
        return {"same": None, "only_task": None, "only_registry": None}

    def items(text: str) -> list[str]:
        return [p.rstrip("\\").casefold() for p in doctor.join_paths(text, sep=";").split(";")]

    here, there = items(task), items(doctor.join_paths(system, user, sep=";"))
    return {
        "same": here == there,
        "only_task": len(set(here) - set(there)),
        "only_registry": len(set(there) - set(here)),
    }


def longest_gap(beats: Sequence[float], since: float, until: float) -> float | None:
    """`since` 부터 `until` 까지 박자가 가장 오래 빈 초. 박자가 하나도 없으면 None."""
    inside = [b for b in beats if since <= b <= until]
    if not inside:
        return None
    points = [since, *inside, until]
    return max(b - a for a, b in zip(points, points[1:], strict=False))


def after_power(
    beats: Sequence[float], starts: Sequence[float], mark: float, now: float
) -> tuple[str, float | None]:
    """껐다 켠 뒤의 작업: (`continued` · `started again` · `not running`, 다시 뛴 첫 박자).

    `mark` 뒤 가장 긴 빈 구간의 끝이 다시 뛴 때다. 그 뒤에 새로 뜬 기록이 있으면 다시 뜬 것이고,
    없으면 최대 절전처럼 이어진 것이다."""
    later = sorted(b for b in beats if mark <= b <= now)
    if not later or now - later[-1] > GAP:
        return "not running", None
    points = [mark, *later]
    gap, first = max((b - a, b) for a, b in zip(points, points[1:], strict=False))
    if gap <= GAP:
        return "no stop was seen", None
    again = any(first - GAP <= s <= first + GAP for s in starts)
    return ("started again" if again else "continued"), first


def same_task(staged: core.TaskFacts, registered: core.TaskFacts, me: str, sid: str) -> bool:
    """등록된 작업이 쓴 파일과 같은가(§4.12). 스케줄러가 계정을 이름으로 바꿔 주면 SID 로 푼다."""

    def facts(f: core.TaskFacts) -> tuple[str, ...]:
        mine = f.user.casefold() in (me.casefold(), me.rpartition("\\")[2].casefold())
        return (sid if mine else f.user, f.logon, f.run_level, f.command, *f.arguments)

    return facts(staged) == facts(registered)


def facts_rows(facts: Mapping[str, Any]) -> list[Row]:
    """작업 안에서 잰 값(`facts.json`)을 줄로. 없는 값은 `—` 다."""

    def get(name: str, key: str) -> Any:
        return (facts.get(name) or {}).get(key)

    def shown(value: Any) -> str:
        return yes(value) if value is None or isinstance(value, bool) else str(value)

    table = (
        ("B2", "runs as the account that prepared it", "identity", "same_account"),
        ("B2", "runs elevated", "identity", "elevated"),
        ("B2", "session number", "identity", "session"),
        ("B3", "USERPROFILE is set and is the profile folder", "environment", "profile"),
        ("B3", "LOCALAPPDATA is set", "environment", "localappdata"),
        ("B3", "TEMP is set and is a folder", "environment", "temp"),
        ("B3", "PATH equals the registry PATH", "environment", "same"),
        ("B3", "PATH entries only the task has", "environment", "only_task"),
        ("B3", "PATH entries only the registry has", "environment", "only_registry"),
        ("B4", "a private worker.toml passes the check and is read", "config", "read"),
        ("B5", "Ctrl-Break was sent from the hidden console", "console", "sent"),
        ("B5", "exit code the job chose (5 is right)", "console", "exit"),
        ("B5", "processes left", "console", "left"),
        ("B10", "a value protected at logon can be read", "credentials", "unprotect"),
        ("B10", "git exit code with the saved credential", "credentials", "saved"),
        ("B10", "git exit code with token_file", "credentials", "token_file"),
        ("B16", "HTTP status of /api/health on the test server", "server", "status"),
    )
    rows = [(number, what, shown(get(name, key))) for number, what, name, key in table]
    errors = sorted(
        {str(f["error"]) for f in facts.values() if isinstance(f, dict) and "error" in f}
    )
    return [*rows, *(("!", "a probe failed", e) for e in errors)]


# ── 시험 폴더 ────────────────────────────────────────────────────────────────


def default_work() -> Path:
    return Path(winapi.user_profile_dir(), ".local", "share", TASK)


def read_json(path: Path) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def write_json(path: Path, doc: Mapping[str, Any]) -> None:
    winfiles.write_private(path, json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8"))


def read_beats(work: Path) -> list[float]:
    try:
        lines = (work / "beats.txt").read_text(encoding="ascii").splitlines()
    except OSError:
        return []
    beats = []
    for line in lines:
        with contextlib.suppress(ValueError):  # 전원이 나간 순간의 반쪽 줄
            beats.append(float(line))
    return beats


def read_starts(work: Path) -> list[dict[str, Any]]:
    try:
        lines = (work / "starts.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        with contextlib.suppress(ValueError):
            out.append(json.loads(line))
    return out


def set_mark(work: Path) -> None:
    (work / "mark.txt").write_text(repr(time.time()), encoding="ascii")


def get_mark(work: Path) -> float | None:
    try:
        return float((work / "mark.txt").read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


# ── Windows ──────────────────────────────────────────────────────────────────


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _crypt(name: str, data: bytes) -> bytes:
    """`CryptProtectData` · `CryptUnprotectData` — Windows 가 로그인 암호로 감싸는 저장소다."""
    function = getattr(winapi.open_dll("crypt32"), name)
    pointer = ctypes.POINTER(_Blob)
    function.argtypes = [pointer, *[ctypes.c_void_p] * 4, ctypes.c_uint32, pointer]
    function.restype = ctypes.c_int
    buffer = ctypes.create_string_buffer(data, len(data))
    source, out = _Blob(len(data), ctypes.addressof(buffer)), _Blob()
    if not function(source, None, None, None, None, 1, out):  # 1: 창을 띄우지 않는다
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        free = winapi.open_dll("kernel32").LocalFree
        free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
        free(out.data)


def session_id() -> int:
    function = winapi.open_dll("kernel32").ProcessIdToSessionId
    function.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
    out = ctypes.c_uint32()
    if not function(os.getpid(), out):
        raise ctypes.WinError(ctypes.get_last_error())
    return out.value


class _SessionInfo(ctypes.Structure):
    """`WTSINFOW` — 로그인 시각만 쓴다."""

    _fields_ = [
        ("state", ctypes.c_int),
        ("session", ctypes.c_uint32),
        ("counters", ctypes.c_uint32 * 6),
        ("station", ctypes.c_wchar * 32),
        ("domain", ctypes.c_wchar * 17),
        ("user", ctypes.c_wchar * 21),
        ("connected", ctypes.c_int64),
        ("disconnected", ctypes.c_int64),
        ("last_input", ctypes.c_int64),
        ("logon", ctypes.c_int64),
        ("current", ctypes.c_int64),
    ]


def logon_time() -> float | None:
    """지금 세션에 로그인한 때(유닉스 초)."""
    dll = winapi.open_dll("wtsapi32")
    query = dll.WTSQuerySessionInformationW
    query.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_uint32),
    ]
    data, size = ctypes.c_void_p(), ctypes.c_uint32()
    if not query(None, 0xFFFFFFFF, 24, data, size):  # 지금 세션, WTSSessionInfo
        return None
    try:
        if not data.value or size.value < ctypes.sizeof(_SessionInfo):
            return None
        ticks = _SessionInfo.from_address(data.value).logon
    finally:
        dll.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        dll.WTSFreeMemory(data)
    return ticks / 10_000_000 - 11_644_473_600 if ticks else None


def is_admin() -> bool:
    return bool(winapi.open_dll("shell32").IsUserAnAdmin())


def system_tool(name: str) -> str:
    return os.path.join(os.environ["SystemRoot"], "System32", name)


def run_tool(argv: Sequence[str], timeout: float = 30.0, **kw: Any) -> tuple[int | None, bytes]:
    """(종료 코드, 출력). 입력은 비어 있다 — 물으면 그 자리에서 끝난다. 못 돌리면 코드가 None."""
    try:
        done = subprocess.run(
            list(argv),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
            **kw,
        )
    except (OSError, subprocess.SubprocessError):
        return None, b""
    return done.returncode, done.stdout


def schtasks(*args: str) -> tuple[int | None, bytes]:
    return run_tool([system_tool("schtasks.exe"), *args])


def console_text(raw: bytes) -> str:
    """Windows 도구의 출력. 파이프로는 대개 콘솔 코드 페이지이고 XML 은 UTF-16 일 때가 있다."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    if b"\x00" in raw[:64]:
        return raw.decode("utf-16-le", "replace")
    return raw.decode("oem" if sys.platform == "win32" else "utf-8", "replace")


def alive(start: Mapping[str, Any]) -> list[int]:
    """작업이 적은 프로세스 가운데 지금도 그 프로세스인 pid."""
    return [pid for pid, when in start.get("processes", []) if winproc.look_up(pid).start == when]


# ── 작업 안에서 ──────────────────────────────────────────────────────────────


def probe_identity(work: Path, options: Mapping[str, Any]) -> dict[str, Any]:
    _code, raw = run_tool([system_tool("whoami.exe"), "/all"])
    return {**identity(console_text(raw), str(options["sid"])), "session": session_id()}


def probe_environment(work: Path, options: Mapping[str, Any]) -> dict[str, Any]:
    profile = os.environ.get("USERPROFILE", "")
    return {
        "profile": bool(profile) and os.path.samefile(profile, winapi.user_profile_dir()),
        "localappdata": bool(os.environ.get("LOCALAPPDATA")),
        "temp": os.path.isdir(os.environ.get("TEMP", "")),
        **path_difference(os.environ.get("PATH", ""), doctor.registry_paths()),
    }


def probe_config(work: Path, options: Mapping[str, Any]) -> dict[str, Any]:
    path = work / "worker.toml"
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    return {"read": winfiles.private_problem(path) is None and doc["worker"]["pool"] == "m5y"}


#: 사슬의 끝에 선 잡: Ctrl-Break 를 받으면 5 로 끝난다. 긴 `sleep` 은 Ctrl-Break 에 깨지 않는다
JOB = """import signal, sys, time
signal.signal(signal.SIGBREAK, lambda *a: sys.exit(5))
open(sys.argv[1], "w").close()
for _ in range(600):
    time.sleep(0.1)
sys.exit(1)
"""


def probe_console(work: Path, options: Mapping[str, Any]) -> dict[str, Any]:
    """M11 과 같은 사슬: 창 없는 Python → 숨은 콘솔의 워커 → 잡에 Ctrl-Break."""
    answer = work / "chain.json"
    for name in ("chain.json", "chain.ready"):
        (work / name).unlink(missing_ok=True)
    argv = [core.console_python(sys.executable), str(Path(__file__).resolve()), "in-worker"]
    flags = winapi.CREATE_NO_WINDOW
    null = subprocess.DEVNULL
    with winproc.spawn(
        [*argv, "--work", str(work)], creationflags=flags, stdin=null, stdout=null, stderr=null
    ) as tree:
        tree.proc.wait(timeout=40)
        tree.wait_empty(5)
        left = tree.active()
    return {**read_json(answer), "left": left}


def in_worker(work: Path) -> int:
    """사슬의 가운데 — 워커처럼 잡을 자기 콘솔에 띄우고 멈추라고 한다."""
    ready = work / "chain.ready"
    with winproc.spawn([sys.executable, "-c", JOB, str(ready)]) as job:
        deadline = time.monotonic() + 15
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        sent = job.ask_to_stop()
        code = None
        with contextlib.suppress(subprocess.TimeoutExpired):
            code = job.proc.wait(timeout=15)
    write_json(work / "chain.json", {"sent": sent, "exit": code})
    return 0


def probe_credentials(work: Path, options: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"unprotect": None}
    with contextlib.suppress(OSError):  # 파일을 못 읽으면 DPAPI 에 묻지 못했다 — 모른다
        wrapped = (work / "secret.bin").read_bytes()
        try:
            out["unprotect"] = _crypt("CryptUnprotectData", wrapped) == SECRET
        except OSError:
            out["unprotect"] = False
    quiet = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}

    def ls_remote(url: str, env: Mapping[str, str]) -> int | None:
        return run_tool(["git", "ls-remote", "--heads", url], timeout=60, env=dict(env))[0]

    if options.get("credential_repo"):
        out["saved"] = ls_remote(options["credential_repo"], quiet)
    if options.get("token_repo"):
        from remote_ci_monitor import gitops

        credential = gitops.git_env({}, credential=Path(options["token_file"]))
        out["token_file"] = ls_remote(options["token_repo"], {**quiet, **credential})
    return out


def probe_server(work: Path, options: Mapping[str, Any]) -> dict[str, Any]:
    url = options.get("server")
    if not url:
        return {}
    if problem := server_problem(url):
        raise ValueError(problem)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"{url.rstrip('/')}/api/health", timeout=10) as answer:
        return {"status": answer.status}


PROBES: dict[str, Callable[[Path, Mapping[str, Any]], dict[str, Any]]] = {
    "identity": probe_identity,
    "environment": probe_environment,
    "config": probe_config,
    "console": probe_console,
    "credentials": probe_credentials,
    "server": probe_server,
}


def run_probes(work: Path) -> dict[str, Any]:
    options = read_json(work / "options.json")
    facts: dict[str, Any] = {}
    for name, probe in PROBES.items():
        try:
            facts[name] = probe(work, options)
        except Exception as e:  # noqa: BLE001 — 하나가 안 되어도 나머지를 잰다. 문구는 싣지 않는다
            facts[name] = {"error": f"{name}: {type(e).__name__}"}
    return facts


def in_task(work: Path, *, beat: Callable[[float], None] = time.sleep) -> int:
    """작업이 띄우는 것. 자손 하나를 거느리고 `stop` 이 생길 때까지 1 초마다 시각을 적는다. 처음
    떴을 때만 잰다."""
    idle = [sys.executable, "-c", "import time; time.sleep(86400)"]
    null = subprocess.DEVNULL
    with winproc.spawn(idle, stdin=null, stdout=null, stderr=null) as child:
        processes = [(pid, winproc.process_start(pid)) for pid in (os.getpid(), child.pid)]
        with open(work / "starts.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": time.time(), "processes": processes}) + "\n")
        with open(work / "beats.txt", "a", encoding="ascii") as fh:
            measured = (work / "facts.json").exists()
            while not (work / "stop").exists():
                fh.write(f"{time.time():.3f}\n")
                fh.flush()
                if not measured:
                    write_json(work / "facts.json", run_probes(work))
                    measured = True
                beat(1.0)
    return 0


# ── 사람이 치는 명령 ──────────────────────────────────────────────────────────


def show(rows: Sequence[Row]) -> None:
    for number, what, value in rows:
        print(f"{number:<4} {what}: {value}")


def command_line(verb: str, work: Path) -> str:
    words = [sys.executable, str(Path(__file__).resolve()), verb, "--work", str(work)]
    return "& " + " ".join(core.powershell_quote(w) for w in words)


def made_by_prepare(work: Path) -> bool:
    try:
        return (work / MARKER).read_bytes() == MARK
    except OSError:
        return False


def staged_task(work: Path, sid: str) -> bytes:
    """시험 작업의 XML — `prepare` 가 쓰고 `register` 가 견준다."""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    words = [str(Path(__file__).resolve()), "in-task", "--work", str(work)]
    return core.task_xml(command=str(pythonw), arguments=words, user=sid, label=TASK)


def task_is_ours(work: Path) -> bool:
    """XML 이 `prepare` 가 쓴 그대로인가. 계정은 시험 폴더의 주인이다 — 폴더에 쓸 수 있는 사람도
    주인을 남의 계정으로 바꾸지는 못한다."""
    try:
        owner = winapi.full_sid(winrules.parse_sddl(winapi.read_sddl(work)).owner)
        return (work / "task.xml").read_bytes() == staged_task(work, owner)
    except (OSError, ValueError):
        return False


def prepare(args: argparse.Namespace, work: Path) -> int:
    if args.server and (problem := server_problem(args.server)):
        print(f"--server: {problem}", file=sys.stderr)
        return 2
    if bool(args.token_repo) != bool(args.token_file):
        print("--token-repo and --token-file go together", file=sys.stderr)
        return 2
    if is_admin():
        print("run prepare in a normal window — the task must be yours", file=sys.stderr)
        return 2
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if core.store_python(sys.base_prefix) or not pythonw.is_file():
        print("this Python cannot be the task's: use the python.org build", file=sys.stderr)
        return 2
    work.parent.mkdir(parents=True, exist_ok=True)
    try:
        winfiles.make_private_folder(work)
    except FileExistsError:
        print("the test folder is already there — run cleanup first", file=sys.stderr)
        return 1
    winfiles.write_private(work / MARKER, MARK)
    sid = winapi.user_sid()
    task = staged_task(work, sid)
    token_file = str(Path(args.token_file).resolve()) if args.token_file else None
    write_json(
        work / "options.json",
        {
            "sid": sid,
            "server": args.server,
            "credential_repo": args.credential_repo,
            "token_repo": args.token_repo,
            "token_file": token_file,
        },
    )
    winfiles.write_private(work / "worker.toml", b'[worker]\npool = "m5y"\n')
    winfiles.write_private(work / "secret.bin", _crypt("CryptProtectData", SECRET))
    winfiles.write_private(work / "task.xml", task)
    print("type this line in an administrator PowerShell window:")
    print(f"  {command_line('register', work)}")
    print(
        "  (check task.xml first: UserId is your SID (whoami /user), S4U, LeastPrivilege, Command "
        "is the pythonw.exe next to this Python — whoever can write the file, this Python or its "
        "checkout decides what is registered and run)"
    )
    print("then, in this window:")
    print(f"  {command_line('measure', work)}")
    return 0


def register(work: Path) -> int:
    """B1 · B13. 관리자 창에서 돈다."""
    if not is_admin():
        print("register needs an administrator window", file=sys.stderr)
        return 2
    if not made_by_prepare(work):
        print("prepare did not make this folder — nothing was registered", file=sys.stderr)
        return 2
    staged = work / "task.xml"
    if not task_is_ours(work):
        print(
            "task.xml is not the task prepare writes (the account that owns the folder, S4U, "
            "LeastPrivilege, this script) — nothing was registered",
            file=sys.stderr,
        )
        return 2
    create = ("/Create", "/TN", TASK, "/XML", str(staged))
    first, _out = schtasks(*create)
    second, out = schtasks(*create)
    asked = asks(console_text(out))
    doc = {"first": first, "second": second, "asked": asked, "sid": winapi.user_sid()}
    (work / "register.json").write_text(json.dumps(doc), encoding="utf-8")
    show(register_rows(doc))
    return 0 if first == 0 else 1


def asks(text: str) -> bool | None:
    """schtasks 가 물었나. 글은 Windows 의 언어를 따르므로 두 글자를 고르게 하는 꼴(`(Y/N)` 이나
    `(J/N)`)만 본다. 그 꼴이 없으면 안 물은 것인지 다르게 물은 것인지 모른다."""
    return True if re.search(r"[(\[]\s*\w\s*/\s*\w\s*[)\]]", text) else None


def register_rows(doc: Mapping[str, Any]) -> list[Row]:
    first = doc.get("first")
    code = UNKNOWN if first is None else str(first)
    second = doc.get("second")
    return [
        ("B1", "exit code of /Create with the UTF-16 file and no input", code),
        (
            "B1",
            "registered without asking for a password",
            yes(None if first is None else first == 0),
        ),
        ("B13", "exit code of a second /Create", UNKNOWN if second is None else str(second)),
        ("B13", "it asks before it replaces", yes(doc.get("asked"))),
    ]


def wait_for(check: Callable[[], Any], seconds: float) -> Any:
    deadline = time.monotonic() + seconds
    while not (found := check()) and time.monotonic() < deadline:
        time.sleep(0.25)
    return found


def control_rows(work: Path, options: Mapping[str, Any]) -> list[Row]:
    """B6: 보통 창에서 작업을 보고 끝내고 다시 띄운다."""
    query, _ = schtasks("/Query", "/TN", TASK)
    xml, raw = schtasks("/Query", "/TN", TASK, "/XML")
    same: bool | None = None
    if xml == 0:
        _, me = run_tool([system_tool("whoami.exe")])
        with contextlib.suppress(OSError, ValueError):
            staged = core.task_facts((work / "task.xml").read_bytes())
            found = core.task_facts(console_text(raw))
            same = same_task(staged, found, console_text(me).strip(), str(options["sid"]))
    before = read_starts(work)
    end, _ = schtasks("/End", "/TN", TASK)
    time.sleep(5)
    left = len(alive(before[-1])) if before and end == 0 else None
    run, _ = schtasks("/Run", "/TN", TASK)
    again = wait_for(lambda: len(read_starts(work)) > len(before), 20) if run == 0 else None
    codes = [("/Query", query), ("/Query /XML", xml), ("/End", end), ("/Run", run)]
    return [
        *(("B6", f"exit code of {n}", UNKNOWN if c is None else str(c)) for n, c in codes),
        ("B6", "the registered XML equals the file", yes(same)),
        ("B6", "processes left 5 s after /End", UNKNOWN if left is None else str(left)),
        ("B6", "it started again after /Run", yes(again)),
    ]


def measure(work: Path) -> int:
    facts = wait_for(lambda: read_json(work / "facts.json"), 90)
    if not facts:
        print("the task has not written its facts — is it registered?", file=sys.stderr)
        return 1
    options, registered = read_json(work / "options.json"), read_json(work / "register.json")
    rows = [*register_rows(registered), *facts_rows(facts)]
    starts = read_starts(work)
    seen = [winproc.look_up(pid) for pid, _when in starts[-1]["processes"]] if starts else []
    visible = all(p.state == winproc.ALIVE and p.start is not None for p in seen)
    rows.append(
        ("B12", "a normal window sees the task's processes", yes(visible if seen else None))
    )
    rows += control_rows(work, options)
    other = registered.get("sid") not in (None, options.get("sid"))
    ran_as_me = (facts.get("identity") or {}).get("same_account") if other else None
    rows.append(("B14", "approved by another administrator, runs as me", yes(ran_as_me)))
    show(rows)
    set_mark(work)
    print("next: measure-restart, then log off and on and run measure-logoff")
    return 0


def measure_restart(work: Path) -> int:
    """B11: 시험 작업의 지킴이 자리를 끝내고 다시 뜰 때까지 잰다."""
    starts = read_starts(work)
    running = alive(starts[-1]) if starts else []
    if not running or running[0] != starts[-1]["processes"][0][0]:
        print("the test task is not running", file=sys.stderr)
        return 1
    code, _ = run_tool([system_tool("taskkill.exe"), "/F", "/PID", str(running[0])])
    began = time.monotonic()
    again = code == 0 and wait_for(lambda: len(read_starts(work)) > len(starts), 180)
    seconds = f"{time.monotonic() - began:.0f}" if again else UNKNOWN
    show(
        [
            ("B11", "a normal window could end the keeper", yes(code == 0)),
            ("B11", "started again within 180 s", yes(bool(again) if code == 0 else None)),
            ("B11", "seconds until it started again", seconds),
        ]
    )
    set_mark(work)
    return 0


def measure_logoff(work: Path) -> int:
    """B7: 로그오프와 로그인 사이에 박자가 가장 오래 빈 초."""
    mark, logon = get_mark(work), logon_time()
    if mark is None or logon is None or logon <= mark:
        print("log off and on after the last measure command, then run this", file=sys.stderr)
        return 1
    gap = longest_gap(read_beats(work), mark, time.time())
    later = [s for s in read_starts(work) if s["at"] > mark]
    show(
        [
            ("B7", "longest silence in seconds", UNKNOWN if gap is None else f"{gap:.1f}"),
            ("B7", "the task started again", yes(bool(later))),
        ]
    )
    set_mark(work)
    return 0


def measure_power(work: Path, number: str) -> int:
    """B8 · B9: 껐다 켠 뒤 작업이 어떻게 되었고 로그인보다 먼저 뛰었나."""
    mark, logon = get_mark(work), logon_time()
    if mark is None or logon is None or logon <= mark:
        print("restart or shut down after the last measure command, then run this", file=sys.stderr)
        return 1
    starts = [float(s["at"]) for s in read_starts(work)]
    state, first = after_power(read_beats(work), starts, mark, time.time())
    early = None if first is None else first < logon
    lead = UNKNOWN if first is None else f"{logon - first:.0f}"
    show(
        [
            (number, "the task", state),
            (number, "its first beat came before the logon", yes(early)),
            (number, "seconds from that beat to the logon", lead),
        ]
    )
    set_mark(work)
    return 0


def cleanup(work: Path) -> int:
    """시험 작업과 시험 폴더를 지운다. 작업을 지우려면 관리자 창이어야 한다."""
    if not made_by_prepare(work):
        with contextlib.suppress(OSError):  # 파일이 하나라도 있으면 지워지지 않는다
            work.rmdir()
            print("the folder was empty and is gone")
            return 0
        print(
            "prepare did not make this folder — nothing was deleted (a test task left without its "
            f"folder: schtasks /Delete /TN {TASK})",
            file=sys.stderr,
        )
        return 2
    folder = Path(system_tool("Tasks"))
    with contextlib.suppress(OSError):
        (work / "stop").touch()
    try:
        os.stat(folder / TASK)
        there: bool | None = True
    except FileNotFoundError:
        there = False if folder.is_dir() else None
    except OSError:
        there = None
    if there is not False:
        schtasks("/End", "/TN", TASK)
        code, _ = schtasks("/Delete", "/TN", TASK, "/F")
        if code != 0:
            print("the test task is still there — run cleanup as administrator", file=sys.stderr)
            return 1
    time.sleep(1.0)
    for name in FILES:
        if name != MARKER:
            with contextlib.suppress(OSError):  # 못 지운 것은 아래에서 남은 파일로 보인다
                (work / name).unlink()
    try:
        left = [p.name for p in work.iterdir() if p.name != MARKER]
        if not left:
            (work / MARKER).unlink()
            try:
                work.rmdir()
            except OSError:
                winfiles.write_private(work / MARKER, MARK)  # 다시 돌릴 수 있게 표식을 되돌린다
                raise
    except OSError:
        left = [MARKER]
    if left:
        print(
            "the test task is gone, but its folder still holds other files or files in use — "
            "they were kept",
            file=sys.stderr,
        )
        return 1
    print("the test task and its folder are gone")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Measure the Windows boot task (M5y B1-B14, B16).")
    sub = p.add_subparsers(dest="verb", required=True)
    verbs = ("prepare", "register", "measure", "measure-restart", "measure-logoff")
    verbs += ("measure-boot", "measure-shutdown", "cleanup", "in-task", "in-worker")
    for verb in verbs:
        one = sub.add_parser(verb)
        one.add_argument("--work", type=Path, help="test folder (default: in your profile)")
        if verb == "prepare":
            one.add_argument("--server", help="a test server on another computer (B16)")
            one.add_argument(
                "--credential-repo", help="private repository Git Credential Manager opens"
            )
            one.add_argument("--token-repo", help="private repository for --token-file")
            one.add_argument("--token-file", help="file holding a token, as in [[repos]]")
    args = p.parse_args(argv)
    if not winapi.IS_WINDOWS:
        print("this measures Windows — run it there", file=sys.stderr)
        return 2
    if args.verb in ("register", "cleanup") and args.work is None:
        # 다른 관리자 계정의 창일 수 있다 — 그 계정의 홈을 짐작하지 않는다(B14)
        print("pass --work (the line prepare printed has it)", file=sys.stderr)
        return 2
    work = args.work.absolute() if args.work else default_work()
    if args.verb == "prepare":
        return prepare(args, work)
    if args.verb in ("measure-boot", "measure-shutdown"):
        return measure_power(work, "B8" if args.verb == "measure-boot" else "B9")
    actions = {
        "register": register,
        "measure": measure,
        "measure-restart": measure_restart,
        "measure-logoff": measure_logoff,
        "cleanup": cleanup,
        "in-task": in_task,
        "in-worker": in_worker,
    }
    return actions[args.verb](work)


if __name__ == "__main__":
    sys.exit(main())
