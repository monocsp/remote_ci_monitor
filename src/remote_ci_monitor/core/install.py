"""한 줄 설치 프로그램의 순수한 규칙 (M8 PR3, `docs/m8-workplan.md` §4.1 · §4.11).

파일 · 프로세스 · 망에 닿지 않는다 — 단계 표, 종료 판정, 사람에게 보일 줄, 표지의 모양이 여기 있다.
부수 효과는 `remote_ci_monitor/install.py` 의 일이다. 이 파일은 도구 목록의 도구 이름이나 호스트
사실을 읽는 명령의 이름을 문자열 상수로 적지 않는다(F114, `tests/test_toolchain_catalog.py`).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from remote_ci_monitor.core import setup as core_setup

#: 종료 코드 — 0 됐다 · 1 안 됐다(다시 실행하면 이어진다) · 2 사용법 · 130 Ctrl-C
EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_INTERRUPTED = 0, 1, 2, 130

#: 설치 자리 안의 이름들(§4.1)
MARKER_NAME = "rcm-install.json"
OK_NAME = ".rcm-install-ok"
LOG_NAME = "install.log"
ROOT_NAME = "rcm-install"
LOCK_NAME = "rcm-install.lock"

#: 새 서브는 Python 워커로 돈다(약속 J) — Rust 워커는 이 설치가 짝지을 수 없다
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
        f"{path} was not written by rcm-install (it differs from the prepared copy and is not in "
        "the install marker) — rcm left it alone"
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
