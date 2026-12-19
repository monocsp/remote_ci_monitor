"""Windows 에서 도구를 설치하는 허용 표와 규칙 (M17 §4.11, 결정 774 · 775 · 779 · 781).

파일 · 프로세스 · 망에 닿지 않는다. 워커가 실행하는 것은 이 파일의 `ALLOWED` 표의 argv 뿐이다.
메인이 준 `install_argv` 에서 읽는 것은 `--id <id>` 와 `--version <판>` 둘이고, 그 밖의 인자가
붙었거나 id 가 표에 없으면 실행하지 않고 「손으로 칠 명령」 으로만 보인다. 이 판정을 두 곳이 부른다:
단계를 만드는 `doctor.plan_method` 와 단계를 읽는 `core/install.parse_tools`(F71). 실행 직전에
`win_tools` 가 한 번 더 부른다.

winget 은 승격하지 않는다. 표에 `--scope user` 가 없는 도구의 설치기는 스스로 UAC 창을 띄울 수 있고
동의 화면이 그것을 미리 말한다(WM158).
"""

from __future__ import annotations

import ntpath
import re
import subprocess
import unicodedata
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any, NamedTuple

from remote_ci_monitor.core import doctor as core_doctor

#: 단계의 맨 앞 낱말. 실행할 때 `winget_path` 의 절대 경로로 바뀐다
PROGRAM = "winget"
#: `--version` 값의 꼴(결정 779). `$` 는 끝의 줄바꿈 앞에서도 맞으므로 `fullmatch` 로 쓴다
VERSION_RE = re.compile(r"[0-9][0-9A-Za-z.+-]{0,31}")  # mutcheck: win-tools-version-shape-loose
#: 사람이 칠 명령에 싣는 글자 수의 위
SHOWN_MAX = 600

VS_OVERRIDE = "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
RUSTUP_ID = "Rustlang.Rustup"
VS_BUILD_TOOLS_ID = "Microsoft.VisualStudio.2022.BuildTools"
#: 프리셋과 상관없이 없으면 늘 목록에 드는 둘(결정 781): (도구 이름, winget id)
ALWAYS = (("rustup", RUSTUP_ID), ("vs-build-tools", VS_BUILD_TOOLS_ID))


def _tail(winget_id: str, *more: str) -> tuple[str, ...]:
    return ("install", "--id", winget_id, "-e", "--source", "winget", *more)


#: 허용 표 — winget id → winget 뒤에 오는 argv. `--scope user` 는 사용자 범위 설치기가 있다고
#: 확인된 id 에만 둔다(Git · Python · gh · jq · gitleaks). 이 PC 의 `winget show` 로 잰 결과는
#: docs/m17-workplan.md §13 에 있다. rustup · VS 빌드 도구 · Node.js 는 사용자 범위 설치기가
#: 없다. 표를 바꾸면 `may_raise_uac` 가 동의 화면의 경고를 스스로 따라간다
ALLOWED: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        RUSTUP_ID: _tail(RUSTUP_ID),
        VS_BUILD_TOOLS_ID: _tail(VS_BUILD_TOOLS_ID, "--override", VS_OVERRIDE),
        "Git.Git": _tail("Git.Git", "--scope", "user"),
        "Python.Python.3.12": _tail("Python.Python.3.12", "--scope", "user"),
        "OpenJS.NodeJS.LTS": _tail("OpenJS.NodeJS.LTS"),
        "GitHub.cli": _tail("GitHub.cli", "--scope", "user"),
        "jqlang.jq": _tail("jqlang.jq", "--scope", "user"),
        "Gitleaks.Gitleaks": _tail("Gitleaks.Gitleaks", "--scope", "user"),
    }
)


def is_windows(platform: str) -> bool:
    return platform == "win32" or platform.startswith("win")


class Read(NamedTuple):
    """메인이 준 단계 하나를 읽은 결과. `argv` 는 실행할 것(맨 앞은 글자 `winget`)이고 거절이면
    None 이다. `id` 는 읽은 winget id, `version` 은 붙은 판이다."""

    argv: tuple[str, ...] | None
    why: str | None
    id: str | None = None
    version: str | None = None


def _shown(text: Any, limit: int = 80) -> str:
    return core_doctor.clean_text(text, limit)


def read_step(step: Any) -> Read:
    """한 단계에서 `--id` 와 `--version` 만 읽고 표의 argv 를 낸다.

    단계는 `winget install --id <id>` 이거나 그 id 의 표의 argv 와 글자 그대로 같아야 하고, 끝에
    `--version <판>` 이 하나 붙을 수 있다. 다른 인자(`--source` · `--override` · `;` …)가 더 있거나
    id 가 표에 없으면 거절이다."""
    if not isinstance(step, (list, tuple)) or not step:
        return Read(None, "the step is not a list of words")
    if not all(isinstance(w, str) for w in step):
        return Read(None, "the step holds something that is not text")
    if step[0] != PROGRAM:
        return Read(None, f"the step starts with {_shown(step[0], 40)!r}, not {PROGRAM}")
    rest = list(step[1:])
    version = None
    if "--version" in rest:
        if rest.index("--version") != len(rest) - 2:
            return Read(None, "--version must be the last two words, once")
        version = rest[-1]
        rest = rest[:-2]
        if not VERSION_RE.fullmatch(version):
            return Read(None, f"the version {_shown(version, 40)!r} is not a plain version")
    if len(rest) < 3 or rest[:2] != ["install", "--id"]:
        return Read(None, "the step is not winget install --id <id>")
    wanted = rest[2]
    if wanted not in ALLOWED:  # mutcheck: win-tools-run-unlisted-id
        return Read(
            None, f"{_shown(wanted, 60)!r} is not in this computer's list of installable ids"
        )
    if rest != ["install", "--id", wanted] and rest != list(ALLOWED[wanted]):
        return Read(None, f"the step has arguments beyond --id and --version for {wanted}")
    extra = ("--version", version) if version else ()
    argv = (PROGRAM, *ALLOWED[wanted], *extra)  # mutcheck: win-tools-main-argv-executed
    return Read(argv, None, wanted, version)


def win_join(argv: Sequence[str]) -> str:
    """사람이 터미널에 칠 한 줄. Windows 의 따옴표 규칙이다(`shlex` 의 작은따옴표가 아니다)."""
    return subprocess.list2cmdline([core_doctor.clean_text(w, 400) for w in argv])


def hand_command(steps: Sequence[Any]) -> str:
    """거절한 단계를 사람이 직접 칠 명령으로. 글자가 아닌 것이 든 단계는 건너뛴다."""
    words = [
        s for s in steps if isinstance(s, (list, tuple)) and all(isinstance(w, str) for w in s)
    ]
    return "; ".join(win_join(s) for s in words)


#: 잘렸다는 표시
CUT = "…"
#: 설명이 이 글자 수보다 좁게 남으면 설명을 버리고 명령을 자르는 쪽으로 간다
_MIN_LEAD = 24
_TYPE = "To install it yourself, type: "


def refusal(steps: Sequence[Any], number: int, why: str | None) -> str:
    """거절의 까닭과 직접 칠 명령 한 줄. 표시용이라 제어 글자를 지우고 `SHOWN_MAX` 를 넘지 않는다.

    넘치면 설명만 자르고(`…`) 칠 명령은 온전히 둔다. 명령 자체가 들어가지 않으면 그 명령을 `…`
    로 끝내고 잘렸다고, 원래 몇 글자였는지와 함께 말한다."""
    command = core_doctor.clean_text(hand_command(steps), 100_000)
    lead = core_doctor.clean_text(
        f"step {number}: {why}; rcm runs only the winget commands of its own list here. ", 2000
    )
    room = SHOWN_MAX - len(_TYPE) - len(command)
    if room >= len(lead):
        return lead + _TYPE + command
    if room >= _MIN_LEAD:
        return lead[: room - len(CUT) - 1].rstrip() + CUT + " " + _TYPE + command
    head = f"step {number}: the command is {len(command)} characters and is cut here: "
    return head + command[: SHOWN_MAX - len(head) - len(CUT)] + CUT


def gate_steps(steps: Sequence[Any]) -> tuple[list[list[str]] | None, str | None]:
    """단계 목록 전체를 표에 댄다. 하나라도 어긋나면 `(None, 까닭과 칠 명령)` 이고 아무 단계도
    실행 후보가 되지 않는다. 맞으면 표의 argv 목록이다."""
    out: list[list[str]] = []
    for number, step in enumerate(steps, 1):
        got = read_step(step)
        if got.argv is None:
            return None, refusal(steps, number, got.why)
        out.append(list(got.argv))
    return out, None


def may_raise_uac(argv: Sequence[str]) -> bool:
    """표의 argv 에 `--scope user` 가 없으면 그 설치기가 스스로 UAC 창을 띄울 수 있다(WM158)."""
    words = list(argv)
    return not any(a == "--scope" and b == "user" for a, b in zip(words, words[1:], strict=False))


def winget_path(environ: Mapping[str, str]) -> str | None:
    """winget 의 자리 — `%LOCALAPPDATA%\\Microsoft\\WindowsApps\\winget.exe` 하나뿐이다.

    `shutil.which` · PATH · 지금 폴더로 찾지 않는다(WM109). 승격하지 않은 같은 사용자로 도는
    파일이라 그 자리에 심긴 파일도 사용자 권한보다 큰 것을 얻지 못한다. `LOCALAPPDATA` 가 절대
    경로가 아니면 None 이다."""
    base = ""
    for key, value in environ.items():
        if key.upper() == "LOCALAPPDATA":
            base = value
            break
    if not base or not _absolute(base):
        return None
    return ntpath.join(base, "Microsoft", "WindowsApps", "winget.exe")


def _absolute(path: str) -> bool:
    drive, rest = ntpath.splitdrive(path)
    return len(drive) == 2 and drive[1] == ":" and rest.startswith("\\")


def run_argv(step: Sequence[str], program: str) -> list[str] | None:
    """실행 직전의 마지막 문. 단계가 표를 통과해야만 맨 앞을 `winget` 의 절대 경로로 바꿔 돌려주고,
    아니면 None 이다. 셸은 없다."""
    got = read_step(step)
    if got.argv is None or list(got.argv) != list(step):
        return None
    return [program, *got.argv[1:]]


# ── bin_dirs ─────────────────────────────────────────────────────────────────

_ROOT_VARS = "LOCALAPPDATA|USERPROFILE|APPDATA|ProgramFiles|ProgramData"
_BIN_DIR = re.compile(rf"%(?:{_ROOT_VARS})%(?:\\[^\\/:*?\"<>|;%{{}}]+)+\\?")
_PLACEHOLDER = "{version}"


def bin_dir_problem(path: Any) -> str | None:
    """Windows 의 `bin_dirs` 한 항목이 규칙을 어기면 그 이유. 알려진 변수 다섯(`%LOCALAPPDATA%` ·
    `%USERPROFILE%` · `%APPDATA%` · `%ProgramFiles%` · `%ProgramData%`) 중 하나로 시작하고 그 아래
    폴더가 하나 이상 있어야 한다. 임의의 `X:\\...` 는 받지 않는다 — 이 폴더는 설치 뒤 사용자 PATH 에
    쓰이기 때문이다. `..` · `;` · 다른 변수 · `{version}` 밖의 자리표도 없다."""
    if not isinstance(path, str):
        return "is not a folder"
    if len(path) > 300:
        return "is longer than 300 characters"
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in path):
        return "has a control character (one line of text, no escapes or bidi controls)"
    plain = path.replace(_PLACEHOLDER, "x")
    if not _BIN_DIR.fullmatch(plain):
        return (
            "must be an absolute Windows folder under %LOCALAPPDATA%, %USERPROFILE%, %APPDATA%, "
            "%ProgramFiles% or %ProgramData% (a drive path like C:\\... is not taken), with no ';' "
            "and no other variable"
        )
    if ".." in plain.split("\\"):
        return "must not hold .."
    return None


def expand_bin_dir(path: str, environ: Mapping[str, str]) -> str | None:
    """`%LOCALAPPDATA%\\x` 의 변수를 `environ` 의 값으로 푼다. 변수가 없거나 값이 절대 경로가 아니면
    None 이다."""
    found = re.match(r"%([A-Za-z]+)%", path)
    if found is None:
        return path
    value = ""
    for key, text in environ.items():
        if key.upper() == found.group(1).upper():
            value = text
            break
    if not value or not _absolute(value):
        return None
    return value.rstrip("\\") + path[found.end() :]
