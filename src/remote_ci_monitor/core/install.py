"""한 줄 설치 프로그램의 순수한 규칙 (M8 PR3, `docs/m8-workplan.md` §4.1 · §4.11).

파일 · 프로세스 · 망에 닿지 않는다 — 단계 표, 종료 판정, 사람에게 보일 줄, 표지의 모양이 여기 있다.
부수 효과는 `remote_ci_monitor/install.py` 의 일이다. 이 파일은 도구 목록의 도구 이름이나 호스트
사실을 읽는 명령의 이름을 문자열 상수로 적지 않는다(F114, `tests/test_toolchain_catalog.py`).
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from remote_ci_monitor.core import doctor as core_doctor
from remote_ci_monitor.core import setup as core_setup
from remote_ci_monitor.core import wintools

#: 종료 코드 — 0 됐다 · 1 안 됐다(다시 실행하면 이어진다) · 2 사용법 · 130 Ctrl-C
EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_INTERRUPTED = 0, 1, 2, 130

#: 설치 자리 안의 이름들(§4.1)
MARKER_NAME = "rcm-install.json"
OK_NAME = ".rcm-install-ok"
LOG_NAME = "install.log"
ROOT_NAME = "rcm-install"
LOCK_NAME = "rcm-install.lock"

#: 설치가 만드는 새 서브의 기본은 Python 워커다(약속 J) — Rust 는 사람이 `worker.toml` 에서 고른다
WORKER_IMPLEMENTATION = "python"

#: PATH 줄 끝에 붙이는 표시 — `--remove` 가 이 표시가 붙은 줄만 지운다(§4.17)
PATH_MARK = "# added by rcm-install"
#: 이 몫을 넘으면 옛 판을 지운다 — 쓰고 있는 판과 그 앞 판
KEEP_VERSIONS = 2

#: 「됐다」를 기다리는 시간 — 워커는 60 초, Local Network 허용을 기다릴 때는 5 분까지(§4.2 13)
READY_SECONDS = 60.0
LOCAL_NETWORK_SECONDS = 300.0
LOCAL_NETWORK_RETRY_SECONDS = 30.0
#: 워커 로그에서 Local Network 허용을 기다리는 말(§4.11)
LOCAL_NETWORK_RE = re.compile(r"No route to host|EHOSTUNREACH", re.I)
#: 서비스가 서버인지 워커인지 가르는 낱말 — 서비스 파일의 명령 줄에서 읽는다
_SERVE_RE = re.compile(rb"(?<![\w.-])serve(?![\w.-])")
_WORKER_RE = re.compile(rb"(?<![\w.-])worker(?![\w.-])")

# ── 사람에게 보일 줄(§4.11) — 영어 초안이다 ───────────────────────────────────

NO_LOGIN_SESSION = (
    "launchd did not load the service (no login session here?): "
    "log in on this Mac's screen and run this line again"
)
NO_USER_MANAGER = (
    "no user service manager here: the start-without-login step was not done — "
    "run this line again and allow it"
)
ANOTHER_RUNNING = "another rcm-install is running here"
NOT_ROOT = "rcm-install must not run as root — run it as the user who will use rcm"
FOLLOWS_COORDINATOR = "the worker follows the coordinator's version by itself"
OPEN_A_NEW_TERMINAL = "open a new terminal to use rcm"


def service_differs_line(installed: str) -> str:
    return (
        f"the installed service file {installed} differs from the one that was written — "
        "rcm left it alone"
    )


def systemd_start_line(output: str) -> str:
    why = " ".join(output.split())[:200] or "no output"
    return f"systemd did not start the service: {why}"


def restart_failed_line(label: str, output: str) -> str:
    why = " ".join(output.split())[:200] or "no output"
    return f"could not restart {label}: {why}"


def system_service_line(label: str, place: str) -> str:
    return f"system service: {label} is installed in {place} — rcm does not change it"


def root_is_a_link_line(root: str) -> str:
    return (
        f"{root} is a symbolic link — rcm-install keeps its files in a real folder; "
        "nothing was written"
    )


def root_is_unmarked_line(root: str) -> str:
    return (
        f"{root} has files but no rcm-install.json, so it is not rcm-install's — "
        "nothing was changed; move it away and run this line again"
    )


def not_registered_line(log: str, tail: str) -> str:
    last = f"; last lines: {tail}" if tail else ""
    return f"the worker did not register within 60 seconds — log: {log}{last}"


def local_network_wait_line(program: str) -> str:
    return (
        f"macOS asks whether {program} may use the local network — click Allow in the window "
        "(or System Settings > Privacy & Security > Local Network); rcm restarts the worker "
        "until it registers"
    )


def local_network_blocked_line(program: str) -> str:
    return (
        "the worker still cannot reach the coordinator: allow "
        f"{program} in System Settings > Privacy & Security > Local Network, "
        "then run this line again"
    )


def link_failed_line(reason: str) -> str:
    return f"could not make the sign-in link ({reason}) — run rcm web on this computer later"


def link_line(url: str) -> str:
    return f"open this computer's web page (one use, 10 minutes): {url}"


LINK_LOGGED = "sign-in link printed (ticket not logged)"


def foreign_rcm_line(link: str, ours: str) -> str:
    return (
        f"{link} already points somewhere else, so it was left alone — "
        f"rcm is at {ours}; put that folder on your PATH or remove the other one"
    )


def path_unknown_shell_line() -> str:
    return "rcm is in ~/.local/bin, which is not on your PATH — add it to your shell's startup file"


def coordinator_busy_line() -> str:
    return "the coordinator has running jobs — pause it and run --remove again"


def jobs_unknown_line() -> str:
    return (
        "cannot tell whether jobs are running (the coordinator's database could not be read) — "
        "nothing was removed; pause the coordinator, check rcm jobs, and run --remove again"
    )


def enable_failed_line(label: str, output: str) -> str:
    why = " ".join(output.split())[:200] or "no output"
    return f"could not enable {label}: {why}"


def not_ours_line(path: str) -> str:
    return (
        f"{path} was not written by rcm-install (it is not an rcm service and is not in the "
        "install marker) — rcm left it alone"
    )


def kept_line(path: str, copy: str, *, removing: bool = False) -> str:
    tail = " — rcm did not put it back" if removing else ""
    return f"the earlier file {path} is kept at {copy}{tail}"


# ── 표지 ──────────────────────────────────────────────────────────────────────


@dataclass
class Marker:
    """`rcm-install.json` — 이 설치 자리가 설치 프로그램의 것이라는 표지(§4.1). 비밀은 없다."""

    root: str
    versions: list[str] = field(default_factory=list)
    label: str | None = None
    role: str | None = None
    files: list[dict[str, Any]] = field(default_factory=list)
    python: str | None = None
    kept: list[str] = field(default_factory=list)
    v: int = 1

    def text(self) -> str:
        doc = {
            "v": self.v,
            "root": self.root,
            "versions": list(self.versions),
            "label": self.label,
            "role": self.role,
            "files": list(self.files),
            "python": self.python,
            "kept": list(self.kept),
        }
        return json.dumps(doc, indent=2, sort_keys=False) + "\n"

    def add_file(self, path: Path | str, kind: str, **more: Any) -> None:
        item = {"path": str(path), "kind": kind, **more}
        if not any(f.get("path") == item["path"] and f.get("kind") == kind for f in self.files):
            self.files.append(item)


def parse_marker(text: str) -> Marker | None:
    """표지의 글 → `Marker`. 읽을 수 없거나 모양이 틀리면 None(표지가 없는 것으로 친다)."""
    try:
        doc = json.loads(text)
    except ValueError:
        return None
    if not isinstance(doc, dict) or doc.get("v") != 1 or not isinstance(doc.get("root"), str):
        return None
    files = doc.get("files")
    versions = doc.get("versions")
    kept = doc.get("kept")
    return Marker(
        root=doc["root"],
        versions=[v for v in versions if isinstance(v, str)] if isinstance(versions, list) else [],
        label=doc["label"] if isinstance(doc.get("label"), str) else None,
        role=doc["role"] if isinstance(doc.get("role"), str) else None,
        files=[f for f in files if isinstance(f, dict)] if isinstance(files, list) else [],
        python=doc["python"] if isinstance(doc.get("python"), str) else None,
        kept=[k for k in kept if isinstance(k, str)] if isinstance(kept, list) else [],
    )


# ── 이 컴퓨터의 다른 rcm 서비스를 보고 갈린다(§4.2 의 5 단계, §4.10) ────────────────


def service_kind(service: Any) -> str:
    """서비스가 띄우는 것 — `server` · `worker` · `unknown`. 서비스 파일의 바이트에서 읽는다."""
    data = getattr(service, "data", None)
    if not data:
        return "unknown"
    serve, worker = bool(_SERVE_RE.search(data)), bool(_WORKER_RE.search(data))
    if serve and not worker:
        return "server"
    if worker and not serve:
        return "worker"
    return "unknown"


@dataclass(frozen=True)
class Verdict:
    """이 컴퓨터의 서비스를 보고 설치 프로그램이 할 일 — `go` · `adopt` · `refuse`."""

    kind: str
    code: int = EXIT_OK
    lines: tuple[str, ...] = ()
    adopt: Any = None


GO = Verdict("go")


def judge_services(found: Sequence[Any], *, marked: bool) -> Verdict:
    """다른 rcm 서비스가 있을 때의 판정(555 · 567). 표지가 있으면 이 컴퓨터는 이미 설치 프로그램의
    것이라 거절하지 않는다. 표지가 없으면:

    - 체크아웃을 editable 로 가리키는 서비스가 있으면 종료 2 (운영 배치다),
    - 읽을 수 없는 서비스 · 서버 서비스 · 표준이 아닌 라벨 · 둘 이상의 서비스는 종료 1,
    - 표준 라벨의 워커 서비스가 정확히 하나면 넘겨받는다."""
    if marked:
        return GO
    services = [s for s in found if getattr(s, "names", ()) or getattr(s, "problem", None)]
    if not services:
        return GO
    for s in services:
        if getattr(s, "checkout", None) is not None:
            return Verdict(
                "refuse",
                EXIT_USAGE,
                (
                    f"{s.name}: this computer's rcm service runs from a source checkout "
                    f"({s.checkout}) — rcm-install does not touch it; nothing was changed",
                ),
            )
    for s in services:
        if getattr(s, "problem", None):
            return Verdict(
                "refuse",
                EXIT_FAILED,
                (
                    f"{s.name}: rcm-install cannot tell what this service is ({s.problem}) — "
                    "nothing was changed",
                ),
            )
    servers = [s for s in services if service_kind(s) == "server"]
    if servers:
        names = ", ".join(s.name for s in servers)
        return Verdict(
            "refuse",
            EXIT_FAILED,
            (
                f"this computer already runs an rcm coordinator service ({names}) that rcm-install "
                "did not set up — it does not take it over; nothing was changed",
            ),
        )
    workers = [s for s in services if service_kind(s) == "worker"]
    standard = core_setup.STANDARD_LABELS["worker"]
    if len(services) == 1 and len(workers) == 1 and standard in services[0].names:
        return Verdict("adopt", adopt=services[0])
    names = ", ".join(s.name for s in services)
    return Verdict(
        "refuse",
        EXIT_FAILED,
        (
            f"found rcm service(s) here that rcm-install cannot take over safely ({names}) — "
            "nothing was changed",
        ),
    )


# ── PATH 줄 · 링크 · 옛 판 지우기 ────────────────────────────────────────────


def rc_target(shell: str | None, platform: str, home: Path) -> tuple[Path, str] | None:
    """로그인 셸의 시작 파일과 거기에 덧붙일 줄. 모르는 셸이면 None(§4.17)."""
    name = Path(shell).name if shell else ""
    if name == "zsh":
        return home / ".zshrc", f'export PATH="$HOME/.local/bin:$PATH"  {PATH_MARK}'
    if name == "bash":
        rc = ".bash_profile" if platform.startswith("darwin") else ".bashrc"
        return home / rc, f'export PATH="$HOME/.local/bin:$PATH"  {PATH_MARK}'
    if name == "fish":
        return (
            home / ".config" / "fish" / "conf.d" / "rcm.fish",
            f"fish_add_path -g $HOME/.local/bin  {PATH_MARK}",
        )
    return None


def on_path(directory: Path, path_env: str) -> bool:
    return any(p and Path(p) == directory for p in path_env.split(":"))


def strip_marked_lines(text: str) -> str:
    """표시한 줄만 뺀다 — 나머지 바이트는 그대로다."""
    kept = [ln for ln in text.splitlines(keepends=True) if PATH_MARK not in ln]
    return "".join(kept)


def versions_to_prune(
    existing: Iterable[str], current: str | None, previous: str | None
) -> list[str]:
    """쓰고 있는 판과 그 앞 판을 뺀 나머지."""
    keep = {v for v in (current, previous) if v}
    return sorted(v for v in existing if v not in keep)


def login_url(address: str, port: int, ticket: str) -> str:
    host = f"[{address}]" if ":" in address and not address.startswith("[") else address
    return f"http://{host}:{port}/#/token/{ticket}"


def one_line(text: str, limit: int = 200) -> str:
    return " ".join(text.split())[:limit]


def kinds_of(config: Mapping[str, Any]) -> str:
    """읽은 설정의 최상위 키로 서버 · 워커 · 클라이언트를 가른다."""
    server = config.get("server")
    if isinstance(server, dict):
        return "server"
    if any(k in config for k in ("pool", "lanes", "accept_any", "name", "data_dir")):
        return "worker"
    return "client"


# ══════════════════════════════════════════════════════════════════════════════
# 관리자 단계 — 한 번의 승격과 표 버리기(§4.5, 약속 E · N · U · V)
# ══════════════════════════════════════════════════════════════════════════════

#: 관리자 동작의 `argv[0]` 을 찾는 자리 — 사용자의 PATH 가 아니다(IN144)
SAFE_ADMIN_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
#: 「출력이 비어야 통과」 — `ok_codes=(0, 1)` 과 함께 쓰면 `grep -l` 이 맞는다(IN134 (d))
EXPECT_EMPTY = r"\A\s*\Z"
#: 쓰기와 사본에 쓰는 고정 명령 — 설치 프로그램 자신의 것이라 `SAFE_ADMIN_PATH` 를 거치지 않는다
INSTALL_BIN, CP_BIN, MV_BIN, RM_BIN, LN_BIN = (
    "/usr/bin/install",
    "/bin/cp",
    "/bin/mv",
    "/bin/rm",
    "/bin/ln",
)
BEFORE_SUFFIX, UNDO_SUFFIX = ".rcm-install-before", ".rcm-install-undo"
#: 관리자 쓰기 — root 가 만든 root 만의 임시 폴더 · 표준 입력으로 받은 바이트 · 견주기(3라운드)
MKTEMP_BIN, TEE_BIN, CMP_BIN = "/usr/bin/mktemp", "/usr/bin/tee", "/usr/bin/cmp"
ROOT_TMP_TEMPLATE = "/var/tmp/rcm-admin.XXXXXXXX"
#: `mktemp` 가 돌려준 폴더 이름은 이 앞머리 아래의 한 칸이어야 쓴다 · 지운다
ROOT_TMP_PREFIX = ROOT_TMP_TEMPLATE.rstrip("X")


def root_tmp_name_ok(name: str) -> bool:
    """`mktemp -d` 의 출력이 우리가 청한 모양(앞머리 + 글자 · 숫자)인가."""
    rest = name[len(ROOT_TMP_PREFIX) :]
    return name.startswith(ROOT_TMP_PREFIX) and re.fullmatch(r"[A-Za-z0-9]+", rest) is not None


def root_tmp_name_removable(name: str) -> bool:
    """모양이 틀려도 우리 앞머리 바로 아래 한 칸이면 지워도 된다 — 다른 곳은 건드리지 않는다."""
    rest = name[len(ROOT_TMP_PREFIX) :]
    return (
        name.startswith(ROOT_TMP_PREFIX) and bool(rest) and "/" not in rest and "\x00" not in rest
    )


#: 표를 살려 두는 간격(초) — 관리자 단계가 길 때 sudo 표가 끝나지 않게 한다
KEEPALIVE_SECONDS = 60.0
#: 신호 번호 → 종료 코드(128 + 번호)
SIGNAL_NAMES = {1: "SIGHUP", 2: "SIGINT", 15: "SIGTERM"}


@dataclass(frozen=True)
class AdminCheck:
    """맞는지 보는 동작 — 종료 코드가 `ok_codes` 에 있고 출력이 `expect` 정규식에 맞아야
    통과한다."""

    argv: tuple[str, ...]
    expect: str
    ok_codes: tuple[int, ...] = (0,)
    admin: bool = True


@dataclass(frozen=True)
class AdminRun:
    """`sudo -n -- <절대 경로 argv>`. 실패하면 `fallback` 을 한 번 돌려 본다. `undo` 는 이 동작이
    성공한 뒤 같은 단계의 다른 동작이 실패했을 때 거꾸로 돈다(실패한 동작 자신의 것은
    돌지 않는다)."""

    argv: tuple[str, ...]
    undo: tuple[str, ...] | None = None
    fallback: tuple[str, ...] | None = None
    undo_guard: AdminCheck | None = None


@dataclass(frozen=True)
class AdminWrite:
    """사용자 권한으로 임시 파일에 쓴 내용을
    `sudo -n -- /usr/bin/install -m <모드> <임시> <경로>` 로 둔다. `undo="remove"` 는 `rm -f`,
    `"restore"` 는 사람의 원래 파일을 사본에서 되돌린다."""

    path: str
    content: bytes
    mode: int
    undo: Literal["remove", "restore"]
    undo_guard: AdminCheck | None = None


@dataclass(frozen=True)
class AdminStep:
    """한 단계 — 동작은 차례대로 돈다. 하나가 실패하면 뒤 동작은 돌지 않고 이미 성공한 동작의 `undo`
    만 거꾸로 돈다. 서로 기대는 일은 한 단계에 넣는다."""

    name: str
    why: str
    actions: tuple[AdminRun | AdminWrite | AdminCheck, ...]


@dataclass(frozen=True)
class AdminFacts:
    platform: str
    user: str
    uid: int
    home: str
    role: str
    port: int
    service_python: str
    #: 아래는 M10 PR4(sshd 제공자)가 더한 칸이다. 모두 권한을 올리기 **전에** 읽는 수단이다.
    #: 비어 있으면 제공자는 아무것도 읽지 못해 단계를 내지 않는다(닫힌 쪽). 시험은 대역을 넣는다.
    read: Callable[[Sequence[str]], tuple[int, str]] | None = None
    exists: Callable[[str], bool] | None = None
    read_text: Callable[[str], str] | None = None
    listdir: Callable[[str], list[str]] | None = None
    which: Callable[[str], str | None] | None = None
    main_name: str = ""
    main_addr: str = ""
    #: 이름을 주소로 바꾼다 — 단계를 낼 때만 부른다. 없으면 이름이 주소일 때만 쓴다
    resolve: Callable[[str], str | None] | None = None


_NAME_OK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}")


def _ip_text(value: str) -> str | None:
    """IP 주소 글자(구역 번호 없는)면 그 정규형, 아니면 None."""
    import ipaddress

    if not value or "%" in value or any(c.isspace() for c in value):
        return None
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def sshd_provider(facts: AdminFacts) -> list[AdminStep]:
    """설치가 켜는 sshd 의 단계(M10 §4.11, 결정 620). 짝지은 워커(메인 이름을 안다)가 macOS ·
    Linux 에서 읽는 수단을 받았을 때만 낸다. 사실을 읽는 쪽은 주입한 수단이고 이 함수는 아무것도
    실행하지 않는다 — 계획은 순수 모듈 `sshd_setup` 이 세운다. 메인 이름은 엄격한 글자만 받고(`-C`
    값에 쉼표 · 등호가 들어가지 못한다), 주소는 IP 로 풀리면 그 IP, 풀리지 않으면 엄격히 확인한
    이름 그대로 쓴다(`Match` 를 허용하지 않아 그 값은 결과를 바꾸지 못한다). 이름을 주소로 바꾸는
    일은 단계를 낼 때만 한다."""
    if facts.role != "worker" or not facts.main_name or facts.read is None:
        return []
    if not facts.platform.startswith(("darwin", "linux")):
        return []
    name = _ip_text(facts.main_name) or (
        facts.main_name if _NAME_OK.fullmatch(facts.main_name) else None
    )
    if name is None:
        return []
    from dataclasses import replace

    from remote_ci_monitor import sshd_setup  # 순환을 피한다: sshd_setup 이 이 모듈을 쓴다

    kind = "darwin" if facts.platform.startswith("darwin") else "linux"
    extra: dict[str, Any] = {
        k: v
        for k, v in (
            ("exists", facts.exists),
            ("read_text", facts.read_text),
            ("listdir", facts.listdir),
            ("which", facts.which),
        )
        if v is not None
    }
    seen = sshd_setup.read_facts(
        platform=kind,
        user=facts.user,
        main_name=name,
        main_addr="",
        run=lambda argv: facts.read(argv),  # type: ignore[misc]
        **extra,
    )
    if not sshd_setup.plan(seen):
        return []
    addr = _ip_text(facts.main_addr) or _ip_text(name)
    if addr is None and facts.resolve is not None:
        try:
            addr = _ip_text(facts.resolve(name) or "")
        except OSError:
            addr = None
    if addr is None:
        # 풀리지 않아도 이름은 엄격한 글자만이다 — `Match` 허용이 없어 값은 결과를 안 바꾼다
        addr = name  # 풀리지 않아도
    return sshd_setup.plan(replace(seen, main_addr=addr))


#: 단계를 더하는 제공자 — M10 PR4 가 자기 것을 하나 더한다(sshd). M8 에서는 비어 있었다
EXTRA_ADMIN_STEPS: tuple[Callable[[AdminFacts], list[AdminStep]], ...] = (sshd_provider,)

#: macOS 응용 방화벽 도구(root 없이 상태를 읽고, 허용은 관리자 단계다)
FIREWALL_TOOL = "/usr/libexec/ApplicationFirewall/socketfilterfw"


def before_copy(path: str) -> str:
    p = Path(path)
    return str(p.with_name(f".{p.name}{BEFORE_SUFFIX}"))


def undo_copy(path: str) -> str:
    p = Path(path)
    return str(p.with_name(f".{p.name}{UNDO_SUFFIX}"))


def find_admin_program(
    name: str,
    *,
    exists: Callable[[str], bool],
    trusted: Callable[[str], bool] | None = None,
) -> str | None:
    """관리자 동작의 프로그램을 `SAFE_ADMIN_PATH` 에서 찾아 절대 경로로 돌려준다. 절대 경로를
    준 설정은 `trusted`(그 파일과 위 폴더가 root 소유이고 그룹 · 다른 사용자가 못 쓴다)일
    때만 받는다."""
    if "/" in name:
        return name if name.startswith("/") and trusted is not None and trusted(name) else None
    for folder in SAFE_ADMIN_PATH.split(":"):
        path = f"{folder}/{name}"
        if exists(path):
            return path
    return None


@dataclass(frozen=True)
class PlannedAction:
    action: AdminRun | AdminWrite | AdminCheck
    #: `restore` 쓰기만 — `reuse`(앞선 사본이 원본) · `copy`(새로 뜬다) ·
    #: `blocked`(앞 실행이 남긴 사본)
    mode: str | None = None


@dataclass(frozen=True)
class PlannedStep:
    name: str
    why: str
    actions: tuple[PlannedAction, ...]


@dataclass
class AdminPlan:
    steps: list[PlannedStep] = field(default_factory=list)
    #: 계획에 넣지 않은 까닭 — 요약에 `not done: …` 으로 간다
    notes: list[str] = field(default_factory=list)


def _resolve_argv(argv: Sequence[str], find: Callable[[str], str | None]) -> tuple[str, ...] | None:
    if not argv:
        return None
    program = find(argv[0])
    return None if program is None else (program, *argv[1:])


def _resolve_check(check: AdminCheck, find: Callable[[str], str | None]) -> AdminCheck | None:
    if not check.admin:
        return check
    argv = _resolve_argv(check.argv, find)
    return None if argv is None else AdminCheck(argv, check.expect, check.ok_codes, True)


def plan_admin(
    steps: Iterable[AdminStep],
    *,
    find: Callable[[str], str | None],
    lexists: Callable[[str], bool],
) -> AdminPlan:
    """단계마다 `argv[0]` 을 절대 경로로 바꾸고, 「이미 그 상태」 인지를 **계획을 만들 때** 읽은
    사실로 가린다(약속 N (다)). 이미 있는 파일을 지울 쓰기 · 없는 파일을 되돌릴 쓰기를 가진
    단계는 계획에 넣지 않는다 — 되돌림이 전부터 있던 것을 지울 수 없게 하려는 것이다. 이
    함수는 파일을 바꾸지 않는다."""
    plan = AdminPlan()
    for step in steps:
        planned: list[PlannedAction] = []
        why_not: str | None = None
        for action in step.actions:
            if isinstance(action, AdminWrite):
                if action.undo == "remove" and lexists(action.path):
                    why_not = f"not done: {step.name} — {action.path} already exists"
                    break
                if action.undo == "restore" and not lexists(action.path):
                    why_not = f"not done: {step.name} — nothing to restore at {action.path}"
                    break
                mode = None
                if action.undo == "restore":
                    if lexists(before_copy(action.path)):
                        mode = "reuse"
                    elif lexists(undo_copy(action.path)):
                        mode = "blocked"
                    else:
                        mode = "copy"
                guard = action.undo_guard and _resolve_check(action.undo_guard, find)
                if action.undo_guard and guard is None:
                    why_not = f"not done: {step.name} — cannot find {action.undo_guard.argv[0]}"
                    break
                planned.append(
                    PlannedAction(
                        AdminWrite(action.path, action.content, action.mode, action.undo, guard),
                        mode,
                    )
                )
            elif isinstance(action, AdminCheck):
                check = _resolve_check(action, find)
                if check is None:
                    why_not = f"not done: {step.name} — cannot find {action.argv[0]}"
                    break
                planned.append(PlannedAction(check))
            else:
                argv = _resolve_argv(action.argv, find)
                undo = _resolve_argv(action.undo, find) if action.undo else None
                fallback = _resolve_argv(action.fallback, find) if action.fallback else None
                guard = action.undo_guard and _resolve_check(action.undo_guard, find)
                missing = (
                    action.argv[0]
                    if argv is None
                    else action.undo[0]
                    if action.undo and undo is None
                    else action.fallback[0]
                    if action.fallback and fallback is None
                    else action.undo_guard.argv[0]
                    if action.undo_guard and guard is None
                    else None
                )
                if missing is not None:
                    why_not = f"not done: {step.name} — cannot find {missing} in {SAFE_ADMIN_PATH}"
                    break
                assert argv is not None
                planned.append(PlannedAction(AdminRun(argv, undo, fallback, guard)))
        if why_not is not None:
            plan.notes.append(why_not)
        else:
            plan.steps.append(PlannedStep(step.name, step.why, tuple(planned)))
    return plan


def join_argv(argv: Sequence[str]) -> str:
    return shlex.join(clean_argv(argv))


def clean_argv(argv: Sequence[str]) -> list[str]:
    """화면에 낼 낱말 — 제어 · 서식 글자를 지운다(`core.doctor.clean_text`와 같은 규칙)."""
    return [core_doctor.clean_text(w, 400) for w in argv]


def describe_check(check: AdminCheck) -> str:
    want = "no output" if check.expect == EXPECT_EMPTY else f"/{check.expect}/"
    return f"check: {join_argv(check.argv)} expects {want}"


def render_step(step: PlannedStep) -> list[str]:
    """한 화면에 보일 단계 — 모든 동작과 되돌림을 하나씩 보인다. argv 는 `shlex.join` 으로
    이스케이프한 것이고 실제로 도는 argv 와 글자까지 같다(IN107)."""
    lines = [f"  {step.name}  ({step.why})"]
    for planned in step.actions:
        a = planned.action
        if isinstance(a, AdminCheck):
            lines.append(f"    {describe_check(a)}")
        elif isinstance(a, AdminWrite):
            lines.append(f"    write {a.path} (mode {a.mode:04o}, undo: {a.undo}):")
            lines += [f"      | {ln}" for ln in a.content.decode("utf-8", "replace").splitlines()]
            if a.undo_guard is not None:
                lines.append(_only_if(a.undo_guard))
            if a.undo == "remove":
                lines.append(f"      undo: {join_argv((RM_BIN, '-f', a.path))}")
            elif planned.mode == "reuse":
                lines.append(f"      undo: restore from {before_copy(a.path)}")
            else:
                lines.append(f"      undo: {join_argv((MV_BIN, undo_copy(a.path), a.path))}")
        else:
            lines.append(f"    run: {join_argv(a.argv)}")
            if a.fallback:
                lines.append(f"      if it fails: {join_argv(a.fallback)}")
            if a.undo:
                if a.undo_guard is not None:
                    lines.append(_only_if(a.undo_guard))
                lines.append(f"      undo: {join_argv(a.undo)}")
    return lines


def _only_if(guard: AdminCheck) -> str:
    return f"      only if {join_argv(guard.argv)} passes and no undo before it failed:"


# ── 되돌림 · 실패 · 끊김의 줄(§4.5 (마) (바), §4.11) ──────────────────────────


def undone_line(what: str) -> str:
    return f"undone: {what}"


def undo_failed_line(what: str, why: str, left: str, kept: str | None = None) -> str:
    tail = f" — the earlier file is kept at {kept}" if kept else ""
    return f"undo failed: {what} ({one_line(why, 120)}) — left for you to remove: {left}{tail}"


def undo_skipped_line(what: str, reason: str) -> str:
    return f"undo skipped: {what} — {reason}"


def left_in_place_line(left: str, kept: str | None = None) -> str:
    tail = f" — the earlier file is kept at {kept}" if kept else ""
    return f"left in place: {left}{tail}"


def step_failed_line(step: str, action: str, why: str) -> str:
    return f"not done (failed): {step} — {action}: {one_line(why, 480)}"


def declined_line(names: Sequence[str]) -> str:
    return (
        f"not done (administrator rights declined): {', '.join(names)} — "
        "run this line again to do them"
    )


def no_sudo_line(names: Sequence[str]) -> str:
    return (
        f"not done (sudo not found): {', '.join(names)} — there is no sudo in {SAFE_ADMIN_PATH}; "
        "install it and run this line again"
    )


def interrupted_line(step: str) -> str:
    return f"interrupted during {step} — what it had done there was undone; run this line again"


def signal_exit_code(signum: int) -> int:
    return 128 + signum


SUDO_EVERY_STEP = "this computer's sudo asks for the password for every step"
WRITE_DIFFERS = "the written file differs from what rcm meant to write, so rcm removed it"
WRITE_DIFFERS_KEPT = (
    "the written file differs from what rcm meant to write and rcm could not remove it"
)
WRITE_UNCHECKED = "the written file could not be read back to check it, so rcm removed it"
WRITE_UNCHECKED_KEPT = (
    "the written file could not be read back to check it and rcm could not remove it"
)
WRITE_NOT_RESTORED = "rcm could not put the earlier file back"
WRITE_DIFFERS_RESTORED = (
    "the written file differs from what rcm meant to write, so rcm put the earlier file back"
)
WRITE_DIFFERS_NOT_RESTORED = (
    "the written file differs from what rcm meant to write"
    " and rcm could not put the earlier file back"
)
WRITE_UNCHECKED_RESTORED = (
    "the written file could not be read back to check it, so rcm put the earlier file back"
)
WRITE_UNCHECKED_NOT_RESTORED = (
    "the written file could not be read back to check it"
    " and rcm could not put the earlier file back"
)
TOOLS_NO_TERMINAL = "no terminal here — the coordinator's install commands were not run"


def blocked_why(copy: str) -> str:
    """사본 규칙 2 — 앞선 실행이 죽으며 남긴 사본일 수 있어 쓰기를 멈춘다."""
    return (
        f"{copy} already exists and may hold the earlier file — "
        "move it away and run this line again"
    )


def original_of_copy(copy: str) -> str:
    """`.<이름>.rcm-install-before` · `.rcm-install-undo` 사본이 지킨 원래 파일의 경로."""
    p = Path(copy)
    for suffix in (BEFORE_SUFFIX, UNDO_SUFFIX):
        if p.name.startswith(".") and p.name.endswith(suffix):
            return str(p.with_name(p.name[1 : -len(suffix)]))
    return copy


def interrupted_after_line(step: str) -> str:
    return f"interrupted after {step} — the rest was not done; run this line again"


def not_approved_line(tools: Sequence[str]) -> str:
    return f"not installed (not approved): {', '.join(tools)} — run this line again to do them"


def not_installed_line(tool: str, step: str, why: str) -> str:
    return f"not installed: {tool} — {step}: {one_line(why, 160)}"


def firewall_shared_line(path: str) -> str:
    return f"firewall not pre-allowed: the service python is shared ({path})"


PREALLOW_WHY = (
    "allow incoming connections for rcm's own python "
    "(used if this computer becomes the coordinator)"
)


# ── 서비스 PATH 앞에 도구 폴더 넣기(M13-4) ───────────────────────────────────


def prepend_path_in_plist(data: bytes, directories: Sequence[str]) -> bytes:
    import plistlib

    doc = plistlib.loads(data)
    env = doc.setdefault("EnvironmentVariables", {})
    env["PATH"] = _path_with(directories, str(env.get("PATH", "")))
    return plistlib.dumps(doc)


def prepend_path_in_unit(data: bytes, directories: Sequence[str]) -> bytes:
    text = data.decode("utf-8")

    def swap(found: re.Match[str]) -> str:
        quote = found.group(1) or ""
        return f"Environment={quote}PATH={_path_with(directories, found.group(2))}{quote}"

    text, count = re.subn(r'^Environment=("?)PATH=(.*?)\1$', swap, text, flags=re.M)
    if count == 0:
        text += f"Environment=PATH={_path_with(directories, '')}\n"
    return text.encode("utf-8")


def _path_with(directories: Sequence[str], old: str) -> str:
    items = [d for d in directories if d]
    items += [p for p in old.split(":") if p and p not in items]
    return ":".join(items)


def expand_bin_dir(directory: str, home: str) -> str:
    return home + directory[1:] if directory == "~" or directory.startswith("~/") else directory


# ══════════════════════════════════════════════════════════════════════════════
# 코디네이터가 준 도구 계획(§4.4 · §4.6)
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class ToolItem:
    tool: str
    reason: str  # missing | differs
    here: str | None
    coordinator: str | None
    steps: tuple[tuple[str, ...], ...] = ()
    admin: bool = False
    bin_dirs: tuple[str, ...] = ()
    refused: str | None = None
    text: str | None = None

    @property
    def runnable(self) -> bool:
        return bool(self.steps) and self.refused is None


@dataclass(frozen=True)
class ToolsView:
    items: tuple[ToolItem, ...]
    unknown: tuple[tuple[str, str], ...]  # (probe, why)
    not_needed: tuple[str, ...]
    probes: Mapping[str, Mapping[str, Any]]


def parse_tools(doc: Mapping[str, Any], platform: str | None = None) -> ToolsView:
    """doctor JSON 에서 도구 계획만 읽는다. 모양이 틀린 칸은 없는 것으로 친다.

    Windows(`platform` 을 안 주면 이 프로세스의 것)에서는 단계마다 허용 표에 다시 댄다(결정 779,
    F71). 표에 없는 단계가 하나라도 있으면 그 도구는 방법이 없는 것으로 바뀌고 까닭과 칠 명령이
    붙는다. 관리자 여부는 메인이 준 값이 아니라 표가 정하므로 늘 아니다."""
    windows = wintools.is_windows(sys.platform if platform is None else platform)
    items: list[ToolItem] = []
    for raw in doc.get("to_install") or []:
        if not isinstance(raw, Mapping):
            continue
        method = raw.get("method")
        steps: tuple[tuple[str, ...], ...] = ()
        admin, dirs = False, ()
        if isinstance(method, Mapping):
            steps = tuple(
                tuple(str(w) for w in s)
                for s in method.get("steps") or []
                if isinstance(s, list) and s
            )
            admin = bool(method.get("admin"))
            dirs = tuple(str(d) for d in method.get("bin_dirs") or [])
        refused = raw.get("method_refused")
        limit = 200
        if windows:
            admin, limit = False, wintools.SHOWN_MAX
            if steps and not refused:  # mutcheck: win-tools-parse-tools-ungated
                gated, why = wintools.gate_steps(steps)
                steps = tuple(tuple(s) for s in gated) if gated is not None else ()
                refused = why or refused
                bad = next((b for d in dirs if (b := wintools.bin_dir_problem(d))), None)
                if bad and not refused:
                    steps, refused = (), f"bin_dirs {bad}"
        items.append(
            ToolItem(
                tool=core_doctor.clean_text(raw.get("tool"), 64),
                reason=str(raw.get("reason") or "missing"),
                here=_maybe(raw.get("here")),
                coordinator=_maybe(raw.get("coordinator")),
                steps=steps,
                admin=admin,
                bin_dirs=dirs,
                refused=core_doctor.clean_text(refused, limit) if refused else None,
                text=_maybe(raw.get("install")),
            )
        )
    unknown = tuple(
        (core_doctor.clean_text(u.get("probe"), 64), str(u.get("why") or ""))
        for u in doc.get("versions_unknown") or []
        if isinstance(u, Mapping)
    )
    probes = doc.get("probes") if isinstance(doc.get("probes"), Mapping) else {}
    not_needed = tuple(
        core_doctor.clean_text(n, 64)
        for n, p in probes.items()
        if isinstance(p, Mapping) and p.get("applies") is False
    )
    return ToolsView(tuple(items), unknown, not_needed, probes)


def _maybe(value: Any) -> str | None:
    return core_doctor.clean_text(value, 160) if value not in (None, "") else None


def os_word(platform: str) -> str:
    return (
        "darwin"
        if platform.startswith("darwin")
        else "linux"
        if platform.startswith("linux")
        else "windows"
        if wintools.is_windows(platform)
        else platform
    )


def tool_line(item: ToolItem, platform: str) -> str:
    if item.reason == "differs":
        state = f"differs: here {item.here or '?'}, coordinator {item.coordinator or '?'}"
    else:
        state = "missing"
    if item.refused is not None:
        return f"  {refused_line(item.tool, item.refused)}"
    if not item.steps:
        text = f" (text: {item.text})" if item.text else ""
        return (
            f"  {item.tool} — {state} — no install method from the coordinator for "
            f"{os_word(platform)}{text}"
        )
    join = wintools.win_join if wintools.is_windows(platform) else join_argv
    shown = "; ".join(join(s) for s in item.steps)
    how = "will run as administrator" if item.admin else "will run"
    return f"  {item.tool} — {state} — {how}: {shown}"


def refused_line(tool: str, why: str) -> str:
    return f"{tool} — the coordinator's install command was refused here: {why}"


UNKNOWN_WHY = {
    "old_server": "the coordinator is older and sends no value",
    "no_coordinator_value": "the coordinator has no value (no local lanes, or not measured yet)",
}
UNKNOWN_HEADLINE_WHY = {
    "old_server": "the coordinator is older than this rcm — "
    "run rcm doctor --role worker after it is upgraded",
    "no_coordinator_value": "the coordinator has no measured value — "
    "it has no local lanes, or its "
    "probe failed or has not run yet",
}


def unknown_line(probe: str, why: str, probes: Mapping[str, Mapping[str, Any]]) -> str:
    if why == "here_error":
        entry = probes.get(probe) or {}
        state = core_doctor.clean_text(entry.get("state"), 32) or "unknown"
        value_lines = str(entry.get("value") or "").splitlines()
        first = core_doctor.clean_text(value_lines[0] if value_lines else "", 80)
        return f"  {probe} — could not measure it here ({state}: {first})"
    return f"  {probe} — {UNKNOWN_WHY.get(why, 'could not be compared')}"


def tool_screen_lines(view: ToolsView, platform: str) -> list[str]:
    """도구 화면(§4.6 · IN41 · IN62 · IN107 · IN161). 방법이 있는 도구 · 방법이 없는 도구 ·
    견주지 못한 것 · 해당 없음을 한 덩어리로 낸다. 질문은 부르는 쪽이 붙인다."""
    lines: list[str] = []
    if view.items:
        lines.append("this machine needs, for the coordinator's presets:")
        lines += [tool_line(i, platform) for i in view.items]
    if view.unknown:
        names = ", ".join(p for p, _ in view.unknown)
        reasons = "; ".join(
            dict.fromkeys(
                UNKNOWN_HEADLINE_WHY.get(w, "could not be measured here") for _, w in view.unknown
            )
        )
        if view.items:
            lines.append(f"versions not compared with the coordinator: {names}")
        else:
            lines.append(
                "nothing missing for the coordinator's presets; versions not compared with the "
                f"coordinator: {names} ({reasons})"
            )
        lines += [unknown_line(p, w, view.probes) for p, w in view.unknown]
    if not view.items and not view.unknown:
        lines.append("nothing to install for the coordinator's presets")
    if view.not_needed:
        lines.append(f"not needed on this computer: {', '.join(view.not_needed)}")
    return lines


def resolve_admin_items(view: ToolsView, find: Callable[[str], str | None]) -> ToolsView:
    """관리자로 도는 도구의 `argv[0]` 을 `SAFE_ADMIN_PATH` 의 절대 경로로 바꾼다(IN144). 화면이
    보이는 argv 와 실제로 도는 argv 가 같아진다. 찾지 못하면 그 도구는 방법이 없는 것으로 바뀐다."""
    out: list[ToolItem] = []
    for item in view.items:
        if item.admin and item.steps and item.refused is None:
            resolved: list[tuple[str, ...]] = []
            missing = None
            for step in item.steps:
                program = find(step[0])
                if program is None:
                    missing = step[0]
                    break
                resolved.append((program, *step[1:]))
            if missing is not None:
                reason = f"cannot find {core_doctor.clean_text(missing, 64)} in {SAFE_ADMIN_PATH}"
                item = replace(item, steps=(), admin=False, refused=reason)
            else:
                item = replace(item, steps=tuple(resolved))
        out.append(item)
    return ToolsView(tuple(out), view.unknown, view.not_needed, view.probes)


def recheck_items(
    view: ToolsView,
    *,
    argv_problem: Callable[[Sequence[str], frozenset[str]], str | None],
    dir_problem: Callable[[str], str | None],
) -> ToolsView:
    """코디네이터가 준 단계를 받는 쪽에서 다시 검사한다(IN114). 규칙은 서버가 쓴 함수 그대로다.
    어긋나면 그 도구는 방법이 없는 것으로 바뀌고 까닭이 붙는다 — 어떤 단계도 실행 후보로 남지
    않는다."""
    described = frozenset(view.probes) | {i.tool for i in view.items}
    out: list[ToolItem] = []
    for item in view.items:
        problem = None
        for n, step in enumerate(item.steps, 1):
            problem = argv_problem(list(step), described)
            if problem:
                problem = f"step {n}: {problem}"
                break
        if problem is None:
            for d in item.bin_dirs:
                bad = dir_problem(d)
                if bad:
                    problem = f"bin_dirs {d!r} {bad}"
                    break
        if problem is not None:
            item = ToolItem(
                item.tool,
                item.reason,
                item.here,
                item.coordinator,
                (),
                False,
                (),
                core_doctor.clean_text(problem, 200),
                item.text,
            )
        out.append(item)
    return ToolsView(tuple(out), view.unknown, view.not_needed, view.probes)


def could_not_tell_line(reason: str) -> str:
    return (
        f"could not tell what to install ({one_line(reason, 120)}) — run rcm doctor --role worker"
    )


def after_line(tool: str, before: ToolItem | None, now: ToolItem | None) -> str:
    """도구를 설치한 뒤 다시 잰 결과 한 줄 — 일치 / 불일치 / 아직 없음."""
    if now is None:
        return f"  {tool} — same as coordinator"
    if now.reason == "differs":
        return (
            f"  {tool} — differs from coordinator: here {now.here or '?'}, "
            f"coordinator {now.coordinator or '?'}"
        )
    return f"  {tool} — still missing"


# ══════════════════════════════════════════════════════════════════════════════
# 코디네이터 역할 · 올리기 (M8 PR5, §4.7 · §4.8 · §4.16)
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class RustTarget:
    """코디네이터가 Rust 워커에게 내주는 바이너리 하나(§4.7, M17 R3) — 릴리스 자산 이름, 서버 폴더
    안의 파일 이름, `SHA256SUMS` 의 줄 이름. 서버가 읽는 줄 이름(`worker_binaries.judge`)과 같다."""

    target: str
    asset: str
    file: str

    @property
    def sums_key(self) -> str:
        return f"{self.target}/{self.file}"


#: 설치기가 릴리스에서 받아 `worker_binaries_dir` 에 두는 바이너리. 서버가 내주는 target
#: (`worker_binaries.SERVED_TARGETS`)과 같고 같은 순서다 — 이 바이너리는 메인이 어느 OS 든 내준다.
#: Windows 판은 파일 이름이 `rcmw.exe` 다(M17 R3, 결정 773)
RUST_TARGETS = (
    RustTarget("aarch64-apple-darwin", "rcmw-aarch64-apple-darwin", "rcmw"),
    RustTarget("x86_64-pc-windows-msvc", "rcmw-x86_64-pc-windows-msvc.exe", "rcmw.exe"),
)
#: macOS arm64 판 하나를 가리키던 옛 이름 — 다른 코드와 시험이 쓴다. 뜻은 그대로다
RUST_TARGET = RUST_TARGETS[0].target
RUST_ASSET = RUST_TARGETS[0].asset
SUMS_ASSET = "SHA256SUMS"
SUMS_KEY = RUST_TARGETS[0].sums_key
#: 설치 자리 안의 바이너리 폴더(§4.1) — 새 `server.toml` 의 `worker_binaries_dir` 가 된다
BINARIES_DIR = "worker-binaries"


def coordinator_silent_line(url: str, log: str, tail: str) -> str:
    last = f"; last lines: {tail}" if tail else ""
    return f"the coordinator did not answer on {url} within 60 seconds — log: {log}{last}"


def rust_fallback_line(why: str) -> str:
    return (
        f"the Rust worker binary was not placed ({one_line(why, 400)}) — "
        "Rust workers will run the Python worker until you run this line again"
    )


def firewall_unknown_line(port: int) -> str:
    return (
        "could not tell whether a firewall is on — "
        f"if other computers cannot reach this one, open port {port}/tcp"
    )


def only_here_line() -> str:
    return (
        "this link opens only on this computer — "
        "from another computer, run rcm web in an SSH session from that computer"
    )


def probes_line(names: Sequence[str]) -> str:
    return "turned on the version probes of the tools found here: " + ", ".join(names)


def parse_sums(text: str) -> dict[str, str]:
    """`SHA256SUMS` 의 {이름: sha256}. `sha256sum` 의 두 꼴만 읽는다."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        found = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](\S.*)", raw.strip())
        if found:
            out[found.group(2).strip()] = found.group(1).lower()
    return out


def service_path_of(data: bytes, manager: str) -> str | None:
    """서비스 파일이 서비스에 주는 `PATH`. 읽지 못하면 None."""
    try:
        if manager == core_setup.LAUNCHD:
            import plistlib

            env = plistlib.loads(data).get("EnvironmentVariables") or {}
            value = env.get("PATH")
            return value if isinstance(value, str) else None
        found = re.search(r'^Environment="?PATH=([^"\n]*)"?$', data.decode("utf-8"), re.M)
        return found.group(1) if found else None
    except (ValueError, UnicodeDecodeError):
        return None


def ssh_link_target(
    ssh_connection: str | None, bind: str, is_local: Callable[[str], bool]
) -> tuple[str, str] | None:
    """SSH 로 설치했을 때 링크가 쓸 (이 컴퓨터의 주소, SSH 클라이언트의 주소). 셋이 모두 맞을
    때만이다: `SSH_CONNECTION` 의 클라이언트 · 서버 주소가 올바른 IP 이고, 서버 주소가 이 컴퓨터의
    것이고, 서버가 그 주소에서 듣는다(`bind` 가 모든 주소이거나 그 주소)(§4.16)."""
    import ipaddress

    parts = (ssh_connection or "").split()
    if len(parts) != 4:  # mutcheck: m8-headless-link-loopback-only
        return None
    client, server = parts[0], parts[2]
    try:
        client_ip, server_ip = ipaddress.ip_address(client), ipaddress.ip_address(server)
    except ValueError:
        return None
    if server_ip.is_unspecified or server_ip.is_multicast or client_ip.is_unspecified:
        return None
    if not is_local(server):
        return None
    if bind not in ("0.0.0.0", "", "::") and bind != server:
        return None
    return server, client


# ── 올리기 일지(§4.8) ─────────────────────────────────────────────────────────

UPGRADE_NAME = "upgrade.json"
#: 일지의 stage — 이 순서로 간다
STAGES = (
    "token",
    "binaries",
    "paused",
    "waiting",
    "stopping",
    "switched",
    "started",
    "rolling-back",  # 새 판이 못 떠 옛 판으로 돌아가는 중 — 다시 실행이 새 판을 또 띄우지 않는다
)
#: 서비스가 멈췄거나 새 빌드가 DB 를 바꿨을 수 있는 stage — 다시 실행해도 묻지 않고 거기서 잇는다
LATE_STAGES = ("stopping", "switched", "started")
UPGRADE_TOKEN_PREFIX = "rcm-install-upgrade-"


#: DB 를 옛 판으로 되돌리는 걸음 — 이 순서로 간다. 걸음마다 보이는 일이 하나다(M17 PR9b B5)
RESTORE_STAGES = ("begin", "staged", "displaced", "restored")
#: 쓰던 DB 를 옆에 둘 이름 — 자리를 가리키는 말이 아니라 `backup/` 안의 이름 하나다
_KEPT_NAME = re.compile(r"rcm\.sqlite3\.failed-[0-9A-Za-z.+_-]{1,80}")


@dataclass
class Restore:
    """DB 되돌리기의 이름과 걸음. 일지에 적혀 다시 실행이 **이 이름으로** 이어 간다 — 이름은 일지가
    정하고 어댑터가 새로 지어내지 않는다. `begin` 사본을 만들기 전 · `staged` 백업을 사본으로 만들고
    머리글을 읽었다 · `displaced` 쓰던 DB 와 곁파일을 옆에 두었다 · `restored` 사본이 자리에
    있다."""

    kept: str
    stage: str = "begin"
    #: 설치기가 서버 작업을 꺼 두었다 — 사람이 끈 작업은 다시 켜지 않는다(GAP-ROLLBACK-TASK)
    held: bool = False


@dataclass
class Journal:
    """`upgrade.json` — 올리는 동안에만 있다. 토큰 값은 들지 않는다(이름만)."""

    from_: str
    to: str
    stage: str = "token"
    upgrade_tokens: list[str] = field(default_factory=list)
    db_user_version: int | None = None
    v: int = 1
    restore: Restore | None = None
    #: 큐를 멈춘 토큰 이름 — 폐기를 기다리는 `upgrade_tokens` 와 따로 적는다. 토큰을 폐기해도 큐가
    #: 풀린 것을 읽을 때까지 남는다(P2-5 MED-R2-4)
    pause_owners: list[str] = field(default_factory=list)

    def text(self) -> str:
        doc: dict[str, Any] = {
            "v": self.v,
            "from": self.from_,
            "to": self.to,
            "stage": self.stage,
            "upgrade_tokens": list(self.upgrade_tokens),
            "db_user_version": self.db_user_version,
        }
        if self.pause_owners:
            doc["pause_owners"] = list(self.pause_owners)
        if self.restore is not None:  # 되돌리지 않는 올리기의 일지는 1.0.0 의 꼴 그대로다
            doc["restore"] = {"kept": self.restore.kept, "stage": self.restore.stage}
            if self.restore.held:
                doc["restore"]["held"] = True
        return json.dumps(doc, indent=2) + "\n"


def _parse_restore(raw: object) -> Restore | None | Literal[False]:
    """일지의 `restore` 칸 — 없으면 None, 꼴이 틀리면 False(일지를 믿지 않는다)."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        return False
    kept, stage = raw.get("kept"), raw.get("stage")
    if not isinstance(kept, str) or _KEPT_NAME.fullmatch(kept) is None:
        return False
    if stage not in RESTORE_STAGES:
        return False
    held = raw.get("held", False)
    if not isinstance(held, bool):
        return False
    return Restore(kept, stage, held)


def parse_journal(text: str) -> Journal | None:
    try:
        doc = json.loads(text)
    except ValueError:
        return None
    if not isinstance(doc, dict) or doc.get("v") != 1:
        return None
    names, stage = doc.get("upgrade_tokens"), doc.get("stage")
    version = doc.get("db_user_version")
    restore = _parse_restore(doc.get("restore"))
    owners = doc.get("pause_owners", [])
    if (
        not isinstance(owners, list)
        or not all(isinstance(n, str) and n.startswith(UPGRADE_TOKEN_PREFIX) for n in owners)
        or not isinstance(doc.get("from"), str)
        or not isinstance(doc.get("to"), str)
        or stage not in STAGES
        or not isinstance(names, list)
        or not all(isinstance(n, str) for n in names)
        or not (version is None or (isinstance(version, int) and not isinstance(version, bool)))
        or restore is False
    ):
        return None
    return Journal(
        doc["from"],
        doc["to"],
        stage,
        list(names),
        version,
        restore=restore,
        pause_owners=list(owners),
    )


def upgrade_token_name(suffix: str) -> str:
    return UPGRADE_TOKEN_PREFIX + suffix


def interrupted_upgrade_line(to: str) -> str:
    return f"an upgrade to {to} was interrupted here — run the v{to} line again"


NOT_INSTALLED_COORDINATOR = (
    "this coordinator was not installed by rcm-install — follow docs/operating.md «Upgrade»"
)
NOT_ADMIN_FIRST = (
    "the upgrade could not get an admin token on this coordinator — "
    "nothing was paused; run this line again"
)
NOT_ADMIN_LATE = (
    "the upgrade could not get an admin token — the queue stays paused; run this line again"
)


def going_back_line(old: str, new: str) -> str:
    return (
        f"Going back to {old} needs you: {new} did not start and the database may have changed — "
        "see docs/operating.md «Going back to the old build»; the upgrade journal was kept, "
        "run the same line again after fixing it"
    )


def restore_question(old: str, kept: str) -> str:
    return (
        "the new version changed the database and did not start; "
        f"go back to {old} with the copy the server made before the change? "
        f"the changed database is kept as {kept} [y/N] "
    )


def scheduled_line(count: int) -> str:
    return (
        f"{count} scheduled job(s) are waiting — one that comes due while the coordinator is "
        "stopped starts late"
    )


def already_current_line(version: str) -> str:
    return f"rcm {version} is already what this coordinator runs"
