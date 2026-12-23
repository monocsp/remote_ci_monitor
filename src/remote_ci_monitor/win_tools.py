"""설치기의 콘솔 창에서 필수 도구를 설치한다 (M17 §4.11, 결정 774 · 775 · 779 · 781).

설치기가 짝짓기를 마치고 메인의 신원을 확인한 뒤, `rcm doctor --json` 의 「설치할 것」 을 받아
`install_prerequisites(doc, world)` 를 부른다(§4.7 표의 6 단계). 이 흐름은 이렇게 한다.

- 메인이 준 단계를 실행하지 않는다. 읽는 것은 `--id` 와 `--version` 뿐이고, 실행하는 것은
  `core/wintools.ALLOWED` 표의 argv 다. 표에 없는 것은 칠 명령으로만 보인다.
- 한 화면에 목록을 보이고 한 번 동의를 받는다. 표에 `--scope user` 가 없는 도구의 설치기는 스스로
  UAC 창을 띄울 수 있다고 그 화면이 말한다. 이미 있는 도구의 판이 메인과 다르면 바꾸지 않고
  「판이 다름」 으로 보이며 따로 묻는다(기본 아니오).
- winget 은 승격하지 않는다. 절대 경로(`%LOCALAPPDATA%\\Microsoft\\WindowsApps\\winget.exe`)로만
  찾고, 이 흐름에는 승격하는 길이 없다. 승격된 창에서는 아무것도 설치하지 않는다.
- 설치기의 콘솔 창에서만 한다. 워커, 도우미, S4U 작업은 이 모듈을 가져오지 않는다(RD12). 콘솔이
  없으면 묻지도 설치하지도 않는다.
- 거절, winget 없음, 실패는 설치를 멈추지 않는다. `Outcome.summary` 가 빠진 도구와 칠 명령을 말하고
  `rcm doctor` 도 계속 말한다.

바깥과 닿는 것은 모두 `ToolsWorld` 에 있다. 시험은 그것을 바꿔 끼워 어느 OS 에서나 순서와
판단을 본다.
"""

from __future__ import annotations

import ntpath
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, TextIO

from remote_ci_monitor import winapi
from remote_ci_monitor.core import doctor as core_doctor
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import wintools

#: winget 한 단계가 이보다 오래 걸리면 멈춘 것으로 본다
PROGRAM_SECONDS = 1800
#: winget 이 「이미 설치됨」 으로 끝낼 때의 종료 코드(0x8A150061)
ALREADY_INSTALLED = (0x8A150061, 0x8A150061 - (1 << 32))

CONSENT_QUESTION = "Install the tools above with winget now?"
DIFFERS_QUESTION = "These tools are already here with another version. Change them to the main's?"


def _tty() -> bool:
    return bool(sys.stdin and sys.stdout and sys.stdin.isatty() and sys.stdout.isatty())


def _ask(question: str, default: bool) -> bool:
    """콘솔에서 예 · 아니오를 묻는다. 그냥 엔터면 기본 답이고, 입력이 끊기면 아니오다."""
    hint = "[Y/n]" if default else "[y/N]"
    try:
        answer = input(f"{question} {hint} ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    if not answer:
        return default
    return answer in ("y", "yes")


def child_env(environ: Mapping[str, str]) -> dict[str, str]:
    """winget 에 넘기는 환경 — 이 설치기의 것에서 `RCM_` 로 시작하는 변수(토큰 따위)만 뺀다."""
    return {k: v for k, v in environ.items() if not k.upper().startswith("RCM_")}


def _run(argv: Sequence[str], env: Mapping[str, str], cwd: str | None) -> int | None:
    """winget 한 단계를 이 콘솔에서 돌린다. 셸 없이 argv 로. 띄우지 못하거나 끝나지 않으면 None."""
    try:
        return subprocess.run(
            list(argv), env=dict(env), cwd=cwd, timeout=PROGRAM_SECONDS, check=False
        ).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def _env(environ: Mapping[str, str], name: str) -> str:
    """환경 변수 하나. Windows 의 변수 이름은 대소문자를 가리지 않는다."""
    for key, value in environ.items():
        if key.upper() == name.upper():
            return value
    return ""


def _has_rustup(environ: Mapping[str, str]) -> bool:
    """`%USERPROFILE%` 가 절대 경로일 때만 본다 — 상대 경로면 지금 폴더 밑을 보게 된다."""
    home = _env(environ, "USERPROFILE")
    if not wintools._absolute(home):
        return False
    return os.path.isfile(ntpath.join(home, ".cargo", "bin", "rustup.exe"))


def _has_vs_build_tools(environ: Mapping[str, str]) -> bool:
    """`vswhere` 가 C++ 도구가 든 설치를 찾는가. vswhere 는 고정된 자리의 것만 쓰고, 그 자리와
    돌리는 폴더(`%SystemRoot%`)가 절대 경로가 아니면 돌리지 않는다."""
    base = _env(environ, "ProgramFiles(x86)")
    root = _env(environ, "SystemRoot")
    if not (wintools._absolute(base) and wintools._absolute(root)):
        return False
    vswhere = ntpath.join(base, "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if not os.path.isfile(vswhere):
        return False
    try:
        done = subprocess.run(
            [
                vswhere,
                "-products",
                "*",
                "-requires",
                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                "-latest",
                "-property",
                "installationPath",
            ],
            capture_output=True,
            text=True,
            errors="replace",  # mutcheck: win-tools-vswhere-decode-strict
            timeout=60,
            check=False,
            cwd=root,  # mutcheck: win-tools-vswhere-from-cwd
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and bool(done.stdout.strip())


@dataclass
class ToolsWorld:
    """바깥 세계. 시험이 바꿔 끼운다."""

    windows: bool = winapi.IS_WINDOWS
    environ: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    out: TextIO = field(default_factory=lambda: sys.stdout)
    elevated: Callable[[], bool] = winapi.is_elevated
    interactive: Callable[[], bool] = _tty
    #: (질문, 기본 답) → 답
    ask: Callable[[str, bool], bool] = _ask
    exists: Callable[[str], bool] = os.path.lexists
    #: (argv, 환경, 시작 폴더) → 종료 코드. 못 띄웠으면 None
    run: Callable[[Sequence[str], Mapping[str, str], str | None], int | None] = _run
    has_rustup: Callable[[], bool] | None = None
    has_vs_build_tools: Callable[[], bool] | None = None
    #: 사용자 `Path` 에 폴더를 더한다. 더했으면 참
    add_path: Callable[[str], bool] | None = None

    def say(self, text: str = "") -> None:
        self.out.write(f"{text}\n")
        self.out.flush()

    def rustup_there(self) -> bool:
        return (self.has_rustup or (lambda: _has_rustup(self.environ)))()

    def vs_there(self) -> bool:
        return (self.has_vs_build_tools or (lambda: _has_vs_build_tools(self.environ)))()


@dataclass
class Outcome:
    """흐름이 한 일. 설치기는 `summary` 를 자기 요약에 싣는다."""

    #: 설치했다(winget 이 0 으로 끝났고 설치 뒤 다시 봐도 있다 — 볼 수 없는 도구는 0 만으로)
    installed: list[str] = field(default_factory=list)
    #: winget 이 「이미 설치됨」 이라 했다 — 아무것도 바꾸지 않았다
    already: list[str] = field(default_factory=list)
    #: 사용자가 아니라고 했다
    declined: list[str] = field(default_factory=list)
    #: winget 이 실패했거나 못 띄웠다
    failed: list[str] = field(default_factory=list)
    #: rcm 이 돌리지 않는다 — 칠 명령으로만 보인다(표에 없음 · winget 없음 · 콘솔 없음 · 승격된 창)
    by_hand: list[str] = field(default_factory=list)
    #: 이미 있고 판이 달라 바꾸지 않았다
    left_differs: list[str] = field(default_factory=list)
    summary: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Pick:
    """한 도구의 실행 후보 — 표의 argv 목록과 그 뒤에 더할 PATH 폴더."""

    item: ci.ToolItem
    steps: tuple[tuple[str, ...], ...]
    differs: bool


def _verified(doc: Any) -> bool:
    """짝짓기가 끝나고 메인의 신원이 확인됐다는 doctor 의 말(`pairing`)."""
    pairing = doc.get("pairing") if isinstance(doc, Mapping) else None
    return (
        isinstance(pairing, Mapping)
        and pairing.get("paired") is True
        and pairing.get("server_identity") == "verified"
    )


def _always_items(world: ToolsWorld, covered: set[str]) -> list[ci.ToolItem]:
    """프리셋과 상관없이 없으면 늘 목록에 드는 둘(결정 781). 이미 목록에 같은 id 가 있으면 뺀다."""
    there = {"rustup": world.rustup_there, "vs-build-tools": world.vs_there}
    out = []
    for tool, winget_id in wintools.ALWAYS:
        if winget_id in covered or there[tool]():
            continue
        step = (wintools.PROGRAM, *wintools.ALLOWED[winget_id])
        out.append(ci.ToolItem(tool, "missing", None, None, steps=(step,)))
    return out


def _step_id(step: Sequence[str]) -> str | None:
    return wintools.read_step(list(step)).id


def _gated(item: ci.ToolItem) -> tuple[tuple[tuple[str, ...], ...] | None, str | None]:
    """실행 직전의 확인 — 단계마다 표를 다시 대고, 표의 argv 와 글자 그대로 같아야 한다."""
    for n, step in enumerate(item.steps, 1):
        got = wintools.read_step(list(step))
        if got.argv is None or got.argv != tuple(step):
            return None, wintools.refusal(item.steps, n, got.why or "not the table's argv")
    return item.steps, None


def _hand_line(item: ci.ToolItem) -> str:
    """칠 명령이 있으면 그것을, 없으면 메인이 준 글을 말하는 한 줄."""
    if item.refused:
        return f"  {item.tool} — {item.refused}"
    if item.steps:
        return f"  {item.tool} — type: {wintools.hand_command(item.steps)}"
    text = f" (the main says: {item.text})" if item.text else ""
    return f"  {item.tool} — no install method for windows{text}"


def _tool_line(item: ci.ToolItem, would: str) -> str:
    shown = "; ".join(wintools.win_join(s) for s in item.steps)
    if item.reason == "differs":
        state = f"version differs (here {item.here or '?'}, main {item.coordinator or '?'})"
    else:
        state = "missing"
    return f"  {item.tool} — {state} — {would}: {shown}"


def _uac_tools(picks: Sequence[_Pick]) -> list[str]:
    return [p.item.tool for p in picks if any(wintools.may_raise_uac(s) for s in p.steps)]


def install_prerequisites(
    doc: Any, world: ToolsWorld | None = None, *, own_config: bool = False
) -> Outcome:
    """이 컴퓨터의 필수 도구를 설치기 콘솔에서 설치한다(§4.7 의 6 단계).

    `doc` 은 `rcm doctor --json --role worker` 의 문서다. 짝짓기로 메인의 신원을 확인한 뒤의 문서만
    받는다(`pairing.paired` 가 참이고 `pairing.server_identity` 가 `verified`). 처음 컴퓨터가 메인이
    되는 경우는 자기 설정이라서 `own_config=True` 로 부르고, 같은 표만 쓴다. 설치를 안 한 도구는
    `Outcome.summary` 에 칠 명령과 함께 든다. 이 함수는 예외로 설치를 멈추지 않는다."""
    world = world or ToolsWorld()
    out = Outcome()
    if not world.windows:
        return out
    if not own_config and not _verified(doc):  # mutcheck: win-tools-install-before-pairing-verified
        _finish(
            world,
            out,
            ["tools are installed only after pairing has verified the main computer — nothing ran"],
        )
        return out
    view = ci.parse_tools(doc if isinstance(doc, Mapping) else {}, "win32")
    covered = {i for it in view.items for s in it.steps if (i := _step_id(s)) is not None}
    items = [*view.items, *_always_items(world, covered)]
    picks: list[_Pick] = []
    hand: list[ci.ToolItem] = []
    for item in items:
        steps, why = _gated(item) if item.steps and not item.refused else (None, item.refused)
        if steps is None:
            hand.append(replace(item, steps=item.steps if not why else (), refused=why))
            continue
        picks.append(_Pick(item, steps, item.reason == "differs"))
    if not picks and not hand:
        world.say("nothing to install for the main's presets")
        return out
    why_not = _blocked(world)
    program = wintools.winget_path(world.environ)  # mutcheck: win-tools-winget-from-cwd
    if picks and why_not is None and (program is None or not world.exists(program)):
        where = program or "%LOCALAPPDATA%\\Microsoft\\WindowsApps\\winget.exe"
        why_not = (
            f"winget was not found at {where} (it comes with Microsoft's App Installer) — "
            "rcm looks only there"
        )
    if why_not is not None:
        hand = [*(p.item for p in picks), *hand]
        picks = []
    _screen(world, picks, hand)
    notes: list[str] = [why_not] if why_not else []
    declined: list[_Pick] = []
    approved: list[_Pick] = []
    missing = [p for p in picks if not p.differs]
    differing = [p for p in picks if p.differs]
    if missing and world.ask(CONSENT_QUESTION, True):  # mutcheck: win-tools-install-without-consent
        approved += missing
    else:
        declined += missing
    if differing and world.ask(DIFFERS_QUESTION, False):  # mutcheck: win-tools-version-downgrade
        approved += differing
    else:
        out.left_differs += [p.item.tool for p in differing]
    for pick in approved:
        _install(world, out, pick, program or "")
    out.declined += [p.item.tool for p in declined]
    out.by_hand += [i.tool for i in hand]
    _summary(out, hand, declined, differing, notes)
    _finish(world, out, out.summary)
    return out


def _why(exc: BaseException) -> str:
    """예외의 글을 한 줄로. 비면 이름만."""
    return core_doctor.clean_text(exc, 120) or type(exc).__name__


def _blocked(world: ToolsWorld) -> str | None:
    """콘솔이 없거나 승격된 창이면 설치하지 않는 까닭. 아니면 None."""
    try:
        elevated = world.elevated()  # mutcheck: win-tools-install-from-elevated-window
    except OSError as exc:  # mutcheck: win-tools-elevation-unknown-installs
        # 승격됐는지 모르면 승격된 창일 수 있다 — 설치하지 않고 칠 명령만 보인다
        return (
            f"could not tell whether this window runs as administrator ({_why(exc)}) — "
            "nothing was installed; type the commands yourself, or run the installer again "
            "in a normal window"
        )
    if elevated:
        return (
            "this window runs as administrator, and rcm never installs tools from one — "
            "run the installer again in a normal window"
        )
    if not world.interactive():
        return "no terminal here — the tools were not installed (a person must agree in the window)"
    return None


def _screen(world: ToolsWorld, picks: Sequence[_Pick], hand: Sequence[ci.ToolItem]) -> None:
    """한 화면: 설치할 도구, UAC 경고, 칠 명령. 질문은 부르는 쪽이 붙인다."""
    missing = [p for p in picks if not p.differs]
    differing = [p for p in picks if p.differs]
    if missing:
        world.say("this computer needs these tools for the main's presets:")
        for pick in missing:
            world.say(_tool_line(pick.item, "will run"))
    if differing:
        world.say("these tools are already here, with another version than the main's:")
        for pick in differing:
            world.say(_tool_line(pick.item, "would run"))
    if picks:
        world.say(
            "rcm runs only the commands of its own list, in this window, without administrator "
            "rights: it never runs winget as administrator"
        )
        raised = _uac_tools(picks)
        if raised:  # mutcheck: win-tools-uac-not-announced
            world.say(
                "the installers of these may show their own Windows UAC prompt "
                f"(they do not install for your account only): {', '.join(raised)}"
            )
    if hand:
        world.say("rcm does not run these — type the command yourself if you want the tool:")
        for item in hand:
            world.say(_hand_line(item))


def _install(world: ToolsWorld, out: Outcome, pick: _Pick, program: str) -> None:
    """한 도구의 단계를 차례로 돈다. 하나가 실패하면 그 도구는 거기서 멈추고 다음 도구로 간다."""
    tool = pick.item.tool
    env = child_env(world.environ)
    cwd = _env(world.environ, "SystemRoot") or None
    already = False
    for step in pick.steps:
        argv = wintools.run_argv(step, program)
        if argv is None:
            out.by_hand.append(tool)
            return
        code = world.run(argv, env, cwd)
        if code is None:
            out.failed.append(tool)
            out.summary.append(
                f"not installed: {tool} — could not start winget — type: {wintools.win_join(step)}"
            )
            return
        if code in ALREADY_INSTALLED:
            already = True  # mutcheck: win-tools-already-installed-counted
            continue
        if code != 0:
            shown = code & 0xFFFFFFFF if code < 0 else code
            out.failed.append(tool)
            out.summary.append(
                f"not installed: {tool} — winget exit {shown} — type: {wintools.win_join(step)}"
            )
            return
    if already:
        # 아무것도 바꾸지 않았다 — 「설치했다」 도 PATH 에 더하기도 아니다
        (out.left_differs if pick.differs else out.already).append(tool)
        return
    if _present(world, pick) is False:
        out.failed.append(tool)
        out.summary.append(
            f"not installed: {tool} — winget ended without an error, but {tool} was not found "
            f"afterwards — type: {'; '.join(wintools.win_join(s) for s in pick.steps)}"
        )
        return
    out.installed.append(tool)
    _put_on_path(world, pick)


def _present(world: ToolsWorld, pick: _Pick) -> bool | None:
    """설치 뒤 다시 본다. 이 흐름이 볼 수 있는 것은 rustup 과 VS 빌드 도구뿐이고, 그 밖의 도구는
    모른다(None) — 모르는 것을 없다고 하지 않는다."""
    ids = {i for s in pick.steps if (i := _step_id(s)) is not None}
    seen = []
    if wintools.RUSTUP_ID in ids:
        seen.append(world.rustup_there())
    if wintools.VS_BUILD_TOOLS_ID in ids:
        seen.append(world.vs_there())
    return all(seen) if seen else None


def _put_on_path(world: ToolsWorld, pick: _Pick) -> None:
    if world.add_path is None:
        return
    for folder in pick.item.bin_dirs:
        real = wintools.expand_bin_dir(folder, world.environ)
        if real is not None:
            world.add_path(real)


def _summary(
    out: Outcome,
    hand: Sequence[ci.ToolItem],
    declined: Sequence[_Pick],
    differing: Sequence[_Pick],
    notes: Sequence[str],
) -> None:
    lines = list(notes)
    if out.installed:
        lines.append(f"installed: {', '.join(out.installed)}")
        lines.append(
            "open a new terminal to use them; a worker that is running sees them after its "
            "next start"
        )
    if out.already:
        lines.append(
            f"already there, not changed: {', '.join(out.already)} — winget says they are "
            "installed; open a new terminal, and if rcm doctor still lists them, check PATH"
        )
    if declined:
        lines.append(
            f"not installed (not approved): {', '.join(p.item.tool for p in declined)} — "
            "type the commands yourself, or run the installer again"
        )
        lines += [_hand_line(p.item) for p in declined]
    for pick in differing:
        if pick.item.tool in out.left_differs:
            lines.append(
                f"version differs, not changed: {pick.item.tool} "
                f"(here {pick.item.here or '?'}, main {pick.item.coordinator or '?'})"
            )
    lines += [f"not installed by rcm: {_hand_line(i).strip()}" for i in hand]
    if out.failed or out.by_hand or declined or out.left_differs or out.already:
        lines.append("rcm doctor lists what is still missing")
    out.summary = [*lines, *out.summary]


def _finish(world: ToolsWorld, out: Outcome, lines: Sequence[str]) -> None:
    """요약을 찍는다. 도구 이름과 칠 명령은 이미 제어 글자를 지운 것이라 줄을 다시 다듬지 않는다
    (앞의 들여쓰기가 지워진다)."""
    if lines is not out.summary:
        out.summary.extend(lines)
    for line in lines:
        world.say(line)
