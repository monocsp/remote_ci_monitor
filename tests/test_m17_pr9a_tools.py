"""M17 PR9a — 설치기 콘솔의 도구 설치: 목록, 동의, 실행, 요약(docs/m17-workplan.md §4.11, 결정 774 ·
779 · 781).

Windows 를 흉내 낸다. 설치기의 바깥 세계(`win_tools.ToolsWorld`)는 가짜다 — 진짜 winget 도 진짜
`%LOCALAPPDATA%` 도 진짜 레지스트리도 쓰지 않으므로 Linux 와 macOS 에서도 돈다. 진짜 Windows
에서만 도는 시험은 `skipif` 로 표시한다. 도구는 하나도 설치하지 않는다. 가짜 `run` 이 받은 argv 를
적어 둘 뿐이다. 두 관문(`plan_method` · `parse_tools`)의 시험은 `test_m17_pr9a_gates.py` 에 있다.
"""

from __future__ import annotations

import ast
import io
import ntpath
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import doctor, win_tools
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import wintools

SRC = Path(__file__).resolve().parents[1] / "src" / "remote_ci_monitor"
LOCAL = "C:\\Users\\Tester\\AppData\\Local"
WINGET = LOCAL + "\\Microsoft\\WindowsApps\\winget.exe"
GH = ["winget", "install", "--id", "GitHub.cli", "-e", "--source", "winget", "--scope", "user"]
NODE = ["winget", "install", "--id", "OpenJS.NodeJS.LTS", "-e", "--source", "winget"]
GIT = ["winget", "install", "--id", "Git.Git", "-e", "--source", "winget", "--scope", "user"]
JQ = ["winget", "install", "--id", "jqlang.jq", "-e", "--source", "winget", "--scope", "user"]
RUSTUP = ["winget", "install", "--id", "Rustlang.Rustup", "-e", "--source", "winget"]
VS = [
    "winget",
    "install",
    "--id",
    "Microsoft.VisualStudio.2022.BuildTools",
    "-e",
    "--source",
    "winget",
    "--override",
    "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended",
]


def plan(*steps: list[str], **more: Any):
    spec = {
        "install_argv": {"windows": [list(s) for s in steps]},
        "install_admin": list(more.pop("admin", ())),
        "version_probe": "x",
        "version_capture": None,
        "bin_dirs": more.pop("bin_dirs", {}),
    }
    return doctor.plan_method(spec, None, "win32", frozenset())


def row(tool: str, *steps: list[str], reason: str = "missing", **more: Any) -> dict[str, Any]:
    """doctor 가 `plan_method` 로 만든 `to_install` 한 줄."""
    method, refused = plan(*steps, **more)
    got: dict[str, Any] = {
        "tool": tool,
        "reason": reason,
        "presets": ["p"],
        "install": None,
        "docs": "",
        "here": "1.0" if reason == "differs" else None,
        "coordinator": "2.0" if reason == "differs" else None,
        "method": method,
    }
    if refused:
        got["method_refused"] = refused
    return got


def doc(*rows: dict[str, Any], paired: bool = True, identity: str | None = "verified"):
    return {
        "to_install": list(rows),
        "versions_unknown": [],
        "probes": {},
        "pairing": {"paired": paired, "server_identity": identity, "reason": None},
    }


def typed(*steps: list[str]) -> str:
    return "type: " + "; ".join(subprocess.list2cmdline(s) for s in steps)


class Rig:
    """가짜 설치기 콘솔. 돈 argv, 물은 질문, 찍은 글을 적는다."""

    def __init__(self) -> None:
        self.files = {WINGET}
        self.runs: list[tuple[list[str], dict[str, str], str | None]] = []
        self.asked: list[tuple[str, bool]] = []
        self.answers: list[bool | None] = []  # None 은 그 질문의 기본 답
        self.codes: list[int | None] = []
        self.has_rustup = False
        self.has_vs = False
        self.added: list[str] = []
        self.out = io.StringIO()
        self.tty = True
        self.elevated = False
        self.elevated_error: OSError | None = None
        self.stay_missing = False  # 설치가 끝나도 검사에는 아직 안 보인다
        self.events: list[str] = []
        self.environ = {"LOCALAPPDATA": LOCAL, "SystemRoot": "C:\\Windows", "RCM_TOKEN": "secret"}

    def ask(self, question: str, default: bool) -> bool:
        self.asked.append((question, default))
        answer = self.answers.pop(0) if self.answers else None
        return default if answer is None else answer

    def probe_elevated(self) -> bool:
        self.events.append("elevated")
        if self.elevated_error is not None:
            raise self.elevated_error
        return self.elevated

    def run(self, argv, env, cwd):
        self.events.append("run")
        self.runs.append((list(argv), dict(env), cwd))
        code = self.codes.pop(0) if self.codes else 0
        if code == 0 and not self.stay_missing:
            # 진짜 설치는 도구를 남긴다 — 설치 뒤 다시 보는 검사가 그것을 본다
            self.has_rustup = self.has_rustup or "Rustlang.Rustup" in argv
            self.has_vs = self.has_vs or "Microsoft.VisualStudio.2022.BuildTools" in argv
        return code

    def world(self) -> win_tools.ToolsWorld:
        return win_tools.ToolsWorld(
            windows=True,
            environ=self.environ,
            out=self.out,
            elevated=self.probe_elevated,
            interactive=lambda: self.tty,
            ask=self.ask,
            exists=lambda p: p in self.files,
            run=self.run,
            has_rustup=lambda: self.has_rustup,
            has_vs_build_tools=lambda: self.has_vs,
            add_path=lambda p: self.added.append(p) or True,
        )

    def go(self, document: Any, **kw: Any) -> win_tools.Outcome:
        return win_tools.install_prerequisites(document, self.world(), **kw)

    @property
    def text(self) -> str:
        return self.out.getvalue()

    @property
    def argvs(self) -> list[list[str]]:
        return [r[0] for r in self.runs]


@pytest.fixture
def rig() -> Rig:
    return Rig()


# ═════════════════════════════════════════════════════════════════════════════
# 허용 표
# ═════════════════════════════════════════════════════════════════════════════


def test_the_table_is_the_one_the_workplan_lists():
    assert set(wintools.ALLOWED) == {
        "Rustlang.Rustup",
        "Microsoft.VisualStudio.2022.BuildTools",
        "Git.Git",
        "Python.Python.3.12",
        "OpenJS.NodeJS.LTS",
        "GitHub.cli",
        "jqlang.jq",
        "Gitleaks.Gitleaks",
    }
    for winget_id, tail in wintools.ALLOWED.items():
        assert tail[:4] == ("install", "--id", winget_id, "-e")
        assert ("--source", "winget") == tail[4:6]
        assert "--force" not in tail and "--accept-package-agreements" not in tail
    for winget_id in (
        "Git.Git",
        "Python.Python.3.12",
        "GitHub.cli",
        "jqlang.jq",
        "Gitleaks.Gitleaks",
    ):
        assert wintools.ALLOWED[winget_id][-2:] == ("--scope", "user"), winget_id


def test_the_version_shape_is_the_workplans():
    ok = ["1", "1.0.0", "2.40.1", "3.12.10", "1.0.0-rc.1", "1+build", "9" * 32]
    bad = ["", "v1", "-1", ".5", "1 2", "1;2", "1\n", "1" * 33, "１", "1_0", "1/2", "1\x00"]
    for text in ok:
        assert wintools.read_step([*GH, "--version", text]).argv, text
    for text in bad:
        assert wintools.read_step([*GH, "--version", text]).argv is None, repr(text)


def test_the_last_gate_refuses_anything_but_the_tables_own_argv():
    assert wintools.run_argv(GH, WINGET) == [WINGET, *GH[1:]]
    assert wintools.run_argv(["winget", "install", "--id", "GitHub.cli"], WINGET) is None
    assert wintools.run_argv([*GH, "--force"], WINGET) is None
    assert wintools.run_argv(["winget", "install", "--id", "Evil.Tool"], WINGET) is None
    assert wintools.run_argv([WINGET, *GH[1:]], WINGET) is None


# ═════════════════════════════════════════════════════════════════════════════
# WM129 · WM110 · WM133 — 실행하는 argv
# ═════════════════════════════════════════════════════════════════════════════


def test_wm129_a_version_from_the_main_shows_on_the_screen_and_in_the_argv(rig):
    # WM129
    rig.has_rustup = rig.has_vs = True
    rig.go(doc(row("gh", [*GH, "--version", "1.0.0"])))
    assert "1.0.0" in rig.text
    assert rig.argvs == [[WINGET, *GH[1:], "--version", "1.0.0"]]


def test_wm110_vs_build_tools_runs_the_tables_argv_without_a_scope_and_unelevated(rig):
    # WM110
    rig.has_rustup = True
    rig.go(doc(row("vs-build-tools", VS)))
    (argv,) = rig.argvs
    assert argv == [WINGET, *VS[1:]]
    assert "--scope" not in argv
    assert argv[-2:] == [
        "--override",
        "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended",
    ]
    # 승격 여부를 먼저 묻고 나서 돈다(그 값이 늘 거짓인 것을 다시 확인하지 않는다)
    assert rig.events.index("elevated") < rig.events.index("run")


def test_wm133_the_flow_has_no_way_to_start_anything_elevated(rig):
    # WM133 — 메인의 `install_admin` 은 계획에서 이미 버려졌고, 흐름에는 승격하는 길이 없다
    rig.has_rustup = rig.has_vs = True
    rig.go(doc(row("gh", GH, admin=("windows",))))
    assert rig.argvs == [[WINGET, *GH[1:]]]
    assert not hasattr(win_tools.ToolsWorld, "run_elevated")
    assert "run_elevated" not in (SRC / "win_tools.py").read_text(encoding="utf-8")


# ═════════════════════════════════════════════════════════════════════════════
# WM109 — winget 은 절대 경로로만 찾는다
# ═════════════════════════════════════════════════════════════════════════════


def test_wm109_winget_is_found_only_under_localappdata(rig, tmp_path, monkeypatch):
    fake = tmp_path / "winget.exe"
    fake.write_bytes(b"MZ")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path), os.environ.get("PATH", "")]))

    def which(*_a: Any, **_k: Any) -> str:
        return str(fake)

    monkeypatch.setattr(shutil, "which", which)
    rig.has_rustup = rig.has_vs = True
    rig.go(doc(row("gh", GH)))
    (argv,) = rig.argvs
    assert argv[0] == WINGET and argv[0] != str(fake)
    # 프로그램 자리에 맨 이름 `winget` 이 없다(`--source winget` 의 값 하나만 남는다)
    assert argv[0] != "winget" and argv.count("winget") == 1


def test_wm109_without_the_file_there_nothing_is_run_and_the_hand_commands_are_listed(
    rig, tmp_path, monkeypatch
):
    rig.files.clear()
    fake = tmp_path / "winget.exe"
    fake.write_bytes(b"MZ")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(shutil, "which", lambda *_a, **_k: str(fake))
    rig.has_rustup = rig.has_vs = True
    out = rig.go(doc(row("gh", GH)))
    assert rig.runs == [] and rig.asked == []
    assert out.by_hand == ["gh"]
    assert typed(GH) in rig.text


@pytest.mark.parametrize("base", ["", "relative\\dir", "\\rooted", "C:rel", "..\\x"])
def test_wm109_a_localappdata_that_is_not_absolute_finds_no_winget(base):
    assert wintools.winget_path({"LOCALAPPDATA": base}) is None
    assert wintools.winget_path({}) is None


def test_wm109_the_path_is_built_from_localappdata_alone():
    assert wintools.winget_path({"LocalAppData": LOCAL}) == WINGET
    assert ntpath.basename(WINGET) == "winget.exe"


# ═════════════════════════════════════════════════════════════════════════════
# WM85 · WM86 · WM130 · WM87 — 목록, 동의, 거절, winget 없음
# ═════════════════════════════════════════════════════════════════════════════


def test_wm85_one_screen_lists_the_mains_tools_with_rustup_and_vs_and_asks_once(rig):
    # WM85 의 단위 부분 — 메인의 프리셋이 요구하는 도구 + rustup · VS 빌드 도구, 한 번 동의
    out = rig.go(doc(row("node", NODE), row("gh", [*GH, "--version", "2.40.1"])))
    assert len(rig.asked) == 1 and rig.asked[0][1] is True
    for tool in ("node", "gh", "rustup", "vs-build-tools"):
        assert tool in rig.text
    assert "2.40.1" in rig.text
    assert out.installed == ["node", "gh", "rustup", "vs-build-tools"]
    assert rig.argvs == [
        [WINGET, *NODE[1:]],
        [WINGET, *GH[1:], "--version", "2.40.1"],
        [WINGET, *RUSTUP[1:]],
        [WINGET, *VS[1:]],
    ]


def test_wm85_rustup_and_vs_are_not_offered_when_they_are_there(rig):
    rig.has_rustup = rig.has_vs = True
    out = rig.go(doc())
    assert rig.runs == [] and rig.asked == []
    assert out.installed == []


def test_wm85_rustup_and_vs_are_offered_without_any_preset_asking_for_them(rig):
    out = rig.go(doc())
    assert out.installed == ["rustup", "vs-build-tools"]
    assert rig.argvs == [[WINGET, *RUSTUP[1:]], [WINGET, *VS[1:]]]


def test_wm85_a_main_tool_that_is_rustup_is_not_listed_twice(rig):
    rig.has_vs = True
    out = rig.go(doc(row("cargo", RUSTUP)))
    assert rig.argvs == [[WINGET, *RUSTUP[1:]]]
    assert out.installed == ["cargo"]


def test_wm85_the_path_folders_are_added_after_a_good_install_only(rig):
    rig.has_rustup = rig.has_vs = True
    links = {"windows": ["%LOCALAPPDATA%\\Microsoft\\WinGet\\Links"]}
    jq_dirs = {"windows": ["%LOCALAPPDATA%\\j"]}
    rig.go(doc(row("gh", GH, bin_dirs=links), row("jq", JQ, bin_dirs=jq_dirs)))
    assert rig.added == [LOCAL + "\\Microsoft\\WinGet\\Links", LOCAL + "\\j"]
    rig.added.clear()
    rig.codes = [1, 0]
    rig.go(doc(row("gh", GH, bin_dirs=links), row("jq", JQ, bin_dirs=jq_dirs)))
    assert rig.added == [LOCAL + "\\j"]


def test_wm86_a_no_runs_nothing_and_the_summary_lists_what_is_missing_and_what_to_type(rig):
    # WM86 · WM130
    rig.answers = [False]
    out = rig.go(doc(row("gh", GH)))
    assert rig.runs == []
    assert out.declined == ["gh", "rustup", "vs-build-tools"]
    text = "\n".join(out.summary)
    assert "not installed (not approved): gh, rustup, vs-build-tools" in text
    for step in (GH, RUSTUP, VS):
        assert typed(step) in text
    assert "rcm doctor" in text
    assert text in rig.text  # 요약은 화면에도 찍힌다


def test_wm130_a_declined_consent_makes_no_winget_call_at_all(rig):
    rig.answers = [False, False]
    rig.go(doc(row("node", NODE), row("gh", GH)))
    assert rig.runs == []


def test_wm130_without_a_terminal_nothing_is_asked_and_nothing_is_run(rig):
    # S4U 작업이나 도우미에는 사용자가 보는 콘솔이 없다
    rig.tty = False
    out = rig.go(doc(row("gh", GH)))
    assert rig.runs == [] and rig.asked == []
    assert "no terminal" in rig.text
    assert "gh" in out.by_hand


def test_wm86_the_install_goes_on_after_a_failure_and_the_summary_names_it(rig):
    rig.codes = [1, 0, 0, 0]
    out = rig.go(doc(row("gh", GH), row("jq", JQ)))
    assert len(rig.runs) == 4  # gh 가 실패해도 이어 간다
    assert out.failed == ["gh"]
    assert "jq" in out.installed and "rustup" in out.installed
    text = "\n".join(out.summary)
    assert "not installed: gh" in text and "winget exit 1" in text
    assert typed(GH) in text


def test_wm86_a_winget_that_cannot_start_is_a_failure_not_a_crash(rig):
    rig.has_rustup = rig.has_vs = True
    rig.codes = [None]
    out = rig.go(doc(row("gh", GH)))
    assert out.failed == ["gh"]
    assert "could not start" in "\n".join(out.summary)


def test_wm87_without_winget_the_tools_become_commands_to_type_and_the_install_goes_on(rig):
    # WM87 — Python 이 없을 때의 python.org 링크와 종료는 설치기(PR9b) 몫이다
    rig.files.clear()
    out = rig.go(doc(row("gh", GH), row("node", NODE)))
    assert rig.runs == [] and rig.asked == []
    assert out.by_hand == ["gh", "node", "rustup", "vs-build-tools"]
    text = "\n".join(out.summary)
    assert "App Installer" in text
    assert typed(NODE) in text


def test_a_tool_the_gates_refused_is_listed_with_its_command_and_not_run(rig):
    rig.has_rustup = rig.has_vs = True
    bad = ["winget", "install", "--id", "Evil.Tool", "-e", "--source", "winget"]
    out = rig.go(doc(row("t", bad), row("gh", GH)))
    assert out.by_hand == ["t"] and out.installed == ["gh"]
    assert rig.argvs == [[WINGET, *GH[1:]]]
    assert typed(bad) in "\n".join(out.summary)
    assert typed(bad) in rig.text


def test_a_tool_without_any_method_shows_the_mains_text(rig):
    rig.has_rustup = rig.has_vs = True
    got = {"tool": "xcodes", "reason": "missing", "method": None, "install": "get it yourself"}
    out = rig.go(doc(got))
    assert rig.runs == [] and out.by_hand == ["xcodes"]
    assert "get it yourself" in "\n".join(out.summary)


# ═════════════════════════════════════════════════════════════════════════════
# WM88 — 이미 있는 도구의 판이 메인과 다르다
# ═════════════════════════════════════════════════════════════════════════════


def test_wm88_a_differing_version_is_shown_and_not_changed_unless_the_answer_is_yes(rig):
    got = row("gh", [*GH, "--version", "2.0"], reason="differs")
    rig.has_rustup = rig.has_vs = True
    out = rig.go(doc(got))  # 질문의 기본 답으로 답한다
    assert rig.runs == []
    assert rig.asked and rig.asked[0][1] is False  # 기본 답은 아니오다
    assert "version differs" in rig.text
    assert "here 1.0" in rig.text and "main 2.0" in rig.text
    assert out.left_differs == ["gh"]
    assert "version differs, not changed: gh" in "\n".join(out.summary)


def test_wm88_a_yes_changes_it_to_the_mains_version(rig):
    got = row("gh", [*GH, "--version", "2.0"], reason="differs")
    rig.has_rustup = rig.has_vs = True
    rig.answers = [True]
    out = rig.go(doc(got))
    assert rig.argvs == [[WINGET, *GH[1:], "--version", "2.0"]]
    assert out.installed == ["gh"] and out.left_differs == []


def test_wm88_the_missing_tools_are_asked_with_yes_and_the_differing_ones_apart(rig):
    rig.has_rustup = rig.has_vs = True
    rig.answers = [True, False]
    out = rig.go(doc(row("node", NODE), row("gh", [*GH, "--version", "2.0"], reason="differs")))
    assert [d for _q, d in rig.asked] == [True, False]
    assert rig.argvs == [[WINGET, *NODE[1:]]]
    assert out.left_differs == ["gh"]


def test_wm88_a_no_to_the_first_question_does_not_skip_the_second(rig):
    rig.has_rustup = rig.has_vs = True
    rig.answers = [False, True]
    out = rig.go(doc(row("node", NODE), row("gh", [*GH, "--version", "2.0"], reason="differs")))
    assert rig.argvs == [[WINGET, *GH[1:], "--version", "2.0"]]
    assert out.declined == ["node"]


def test_wm88_a_differing_tool_is_not_changed_by_a_yes_to_the_install_question(rig):
    # 「설치할까요」 에 예 해도 이미 있는 도구의 판을 바꾸는 것은 따로 묻는다
    rig.has_rustup = rig.has_vs = True
    rig.answers = [True, False]
    rig.go(doc(row("gh", [*GH, "--version", "2.0"], reason="differs"), row("node", NODE)))
    assert [r for r in rig.argvs if "GitHub.cli" in r] == []


# ═════════════════════════════════════════════════════════════════════════════
# WM94 — 짝짓기로 메인의 신원을 확인한 뒤에만
# ═════════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "document",
    [
        doc(row("gh", GH), paired=False),
        doc(row("gh", GH), identity="unknown"),
        doc(row("gh", GH), identity="failing"),
        doc(row("gh", GH), identity=None),
        {"to_install": [row("gh", GH)]},
        {"to_install": [row("gh", GH)], "pairing": "yes"},
        {
            "to_install": [row("gh", GH)],
            "pairing": {"paired": "yes", "server_identity": "verified"},
        },
        None,
        [],
    ],
)
def test_wm94_before_pairing_has_verified_the_main_no_tool_step_runs(rig, document):
    out = rig.go(document)
    assert rig.runs == [] and rig.asked == []
    assert out.installed == []
    assert "verified" in rig.text


def test_wm94_the_first_computer_that_becomes_the_main_uses_its_own_config(rig):
    # 처음 컴퓨터가 메인이 되는 경우는 자기 설정이라서 같은 표만 쓴다
    out = rig.go(None, own_config=True)
    assert out.installed == ["rustup", "vs-build-tools"]
    assert rig.argvs == [[WINGET, *RUSTUP[1:]], [WINGET, *VS[1:]]]


def test_wm94_own_config_does_not_loosen_the_table(rig):
    rig.has_rustup = rig.has_vs = True
    out = rig.go(doc(row("t", ["winget", "install", "--id", "Evil.Tool"])), own_config=True)
    assert rig.runs == [] and out.by_hand == ["t"]


# ═════════════════════════════════════════════════════════════════════════════
# WM158 — UAC 는 동의 화면이 미리 말한다. 설치는 설치기 콘솔에서만
# ═════════════════════════════════════════════════════════════════════════════


def test_wm158_the_consent_screen_says_which_installers_may_raise_their_own_uac(rig):
    out = rig.go(doc(row("node", NODE), row("git", GIT), row("gh", GH)))
    assert "UAC" in rig.text
    line = next(ln for ln in rig.text.splitlines() if "UAC" in ln)
    assert "node" in line and "rustup" in line and "vs-build-tools" in line
    assert "git" not in line and "gh" not in line
    assert "never runs winget as administrator" in rig.text
    assert out.installed == ["node", "git", "gh", "rustup", "vs-build-tools"]


def test_wm158_the_three_names_are_the_tools_without_a_user_scope():
    # 표가 바뀌면 동의 화면의 말이 스스로 따라간다 — 이 PC 의 `winget show` 로 사용자 범위 설치기가
    # 없다고 잰 id 가 그 셋이다(rustup · VS 빌드 도구 · Node.js)
    raised = {i for i, tail in wintools.ALLOWED.items() if wintools.may_raise_uac(tail)}
    assert raised == {
        "Rustlang.Rustup",
        "Microsoft.VisualStudio.2022.BuildTools",
        "OpenJS.NodeJS.LTS",
    }
    for winget_id in ("Git.Git", "Python.Python.3.12", "GitHub.cli", "jqlang.jq"):
        assert not wintools.may_raise_uac(wintools.ALLOWED[winget_id]), winget_id
    assert not wintools.may_raise_uac(wintools.ALLOWED["Gitleaks.Gitleaks"])


def test_wm158_no_uac_line_when_every_tool_installs_for_the_user_only(rig):
    rig.has_rustup = rig.has_vs = True
    rig.go(doc(row("git", GIT), row("gh", GH), row("jq", JQ)))
    assert "UAC" not in rig.text


def test_wm158_an_elevated_window_installs_nothing(rig):
    # 승격 없이 돈다 — 승격된 창에서는 winget 을 부르지 않는다
    rig.elevated = True
    out = rig.go(doc(row("gh", GH)))
    assert rig.runs == [] and rig.asked == []
    assert "administrator" in rig.text
    assert "gh" in out.by_hand


def test_wm158_the_children_get_a_clean_environment_and_a_safe_folder(rig):
    rig.has_rustup = rig.has_vs = True
    rig.go(doc(row("gh", GH)))
    _argv, env, cwd = rig.runs[0]
    assert "RCM_TOKEN" not in env and env["LOCALAPPDATA"] == LOCAL
    assert cwd == "C:\\Windows"


WORKER_SIDE = (
    "worker.py",
    "worker_helper.py",
    "worker_keeper.py",
    "worker_launch.py",
    "remote_worker.py",
    "runner.py",
    "job_supervisor.py",
    "worker_binaries.py",
    "leave.py",
    "leave_notifier.py",
    "winproc.py",
    "setup.py",
    "cli.py",
)
# 이 목록에 없는 `worker_install.py` 가 PR9b 에서 이 흐름을 부르는 설치기 쪽이다


@pytest.mark.parametrize("name", WORKER_SIDE)
def test_wm158_the_worker_the_helper_and_the_tasks_never_install_tools(name):
    # 도구 설치는 설치기의 콘솔 창에서만 한다(RD12) — 워커 쪽 모듈은 이 모듈을 가져오지 않는다
    tree = ast.parse((SRC / name).read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.rsplit(".", 1)[-1] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {a.name for a in node.names} | {(node.module or "").rsplit(".", 1)[-1]}
    assert not names & {"win_tools"}, name


def test_wm158_nothing_but_the_installer_reaches_the_install_flow():
    importers = []
    for path in sorted(SRC.rglob("*.py")):
        if path.name != "win_tools.py" and "install_prerequisites" in path.read_text(
            encoding="utf-8"
        ):
            importers.append(path.name)
    assert importers == ["worker_install.py"]  # PR9b: 설치기의 도구 단계(§4.7 의 6)


# ═════════════════════════════════════════════════════════════════════════════
# 닫힌 길
# ═════════════════════════════════════════════════════════════════════════════


def test_a_step_that_reaches_the_flow_around_the_gates_is_still_not_run(rig, monkeypatch):
    # 두 관문이 모두 뚫렸다고 가정한다 — 실행기가 한 번 더 막는다
    evil = ci.ToolItem(
        "t", "missing", None, None, steps=(("winget", "install", "--id", "Evil.Tool"),)
    )
    monkeypatch.setattr(ci, "parse_tools", lambda d, p=None: ci.ToolsView((evil,), (), (), {}))
    rig.has_rustup = rig.has_vs = True
    out = rig.go(doc())
    assert rig.runs == []
    assert out.by_hand == ["t"]


def test_no_shell_is_used_and_the_argv_is_a_list(rig):
    rig.has_rustup = rig.has_vs = True
    rig.go(doc(row("gh", GH)))
    assert all(isinstance(a, list) and all(isinstance(w, str) for w in a) for a in rig.argvs)
    source = (SRC / "win_tools.py").read_text(encoding="utf-8")
    assert "shell=True" not in source and "os.system" not in source


def test_the_flow_does_nothing_off_windows():
    rig = Rig()
    world = rig.world()
    world.windows = False
    out = win_tools.install_prerequisites(doc(row("gh", GH)), world)
    assert rig.runs == [] and rig.asked == [] and out.installed == []


def test_hand_commands_are_one_line_without_control_characters():
    step = ["winget", "install", "--id", "Evil\x1b[31m.Tool\u202e", "x\ny"]
    method, refused = plan(step)
    assert method is None
    assert "\x1b" not in refused and "\u202e" not in refused and "\n" not in refused
    assert len(refused) <= wintools.SHOWN_MAX


# ═════════════════════════════════════════════════════════════════════════════
# 1라운드 리뷰 — 이미 설치됨(F1) · 승격 여부를 못 읽음(F2) · 잘린 거절(F4) · 고정된 자리(F5)
# ═════════════════════════════════════════════════════════════════════════════

ALREADY = 0x8A150061


def test_f1_already_installed_is_not_installed_for_a_differing_tool(rig):
    # winget 은 「이미 설치됨」 으로 끝났을 뿐 아무것도 바꾸지 않았다 — 「설치했다」 가 아니다
    rig.has_rustup = rig.has_vs = True
    rig.answers = [True]  # 판이 다른 도구를 바꿔도 되냐는 질문
    rig.codes = [ALREADY]
    out = rig.go(doc(row("gh", GH, reason="differs")))
    assert out.installed == [] and out.failed == []
    assert out.left_differs == ["gh"]
    assert "version differs, not changed: gh" in "\n".join(out.summary)
    assert rig.added == []


def test_f1_already_installed_for_a_missing_tool_is_already_there_not_installed(rig):
    rig.has_vs = True
    rig.stay_missing = True  # winget 이 이미 있다고 하는데 우리 검사는 아직 못 찾는다
    rig.codes = [ALREADY]
    out = rig.go(doc())
    assert out.installed == [] and out.failed == []
    assert out.already == ["rustup"]
    text = "\n".join(out.summary)
    assert "already there, not changed: rustup" in text
    assert "installed: rustup" not in text.replace("already there", "")


def test_f1_the_same_code_as_a_negative_number_is_the_same_word(rig):
    rig.has_vs = True
    rig.codes = [ALREADY - (1 << 32)]
    out = rig.go(doc())
    assert out.already == ["rustup"] and out.installed == [] and out.failed == []


def test_f1_a_clean_exit_is_checked_again_and_not_found_is_a_failure(rig):
    rig.has_vs = True
    rig.stay_missing = True
    rig.codes = [0]
    out = rig.go(doc())
    assert out.installed == [] and out.failed == ["rustup"]
    text = "\n".join(out.summary)
    assert "not found afterwards" in text and typed(RUSTUP) in text


def test_f1_a_clean_exit_with_the_tool_there_is_installed(rig):
    rig.has_vs = True
    out = rig.go(doc())
    assert out.installed == ["rustup"] and out.already == []


def test_f1_a_negative_exit_code_is_a_failure_shown_as_the_unsigned_number(rig):
    rig.has_rustup = rig.has_vs = True
    rig.codes = [-1, 0]
    out = rig.go(doc(row("gh", GH), row("jq", JQ)))
    assert out.failed == ["gh"] and out.installed == ["jq"]
    assert "winget exit 4294967295" in "\n".join(out.summary)


def test_f1_a_failed_start_is_a_failure(rig):
    rig.has_rustup = rig.has_vs = True
    rig.codes = [None]
    out = rig.go(doc(row("gh", GH)))
    assert out.failed == ["gh"] and out.installed == []


def test_f2_a_probe_that_raises_means_unknown_so_nothing_is_installed(rig):
    rig.elevated_error = OSError("access denied")
    out = rig.go(doc(row("gh", GH)))
    assert rig.runs == [] and rig.asked == []
    assert out.installed == [] and "gh" in out.by_hand
    assert "could not tell" in rig.text and "access denied" in rig.text
    assert typed(GH) in rig.text


def test_f6_the_elevation_probe_is_asked_before_any_winget_call(rig):
    rig.has_rustup = rig.has_vs = True
    rig.go(doc(row("gh", GH)))
    assert "elevated" in rig.events and "run" in rig.events
    assert rig.events.index("elevated") < rig.events.index("run")


def test_f4_a_cut_refusal_keeps_the_command_whole_and_cuts_the_explanation():
    step = ["winget", "install", "--id", "Evil.Tool", "a" * 250, "b" * 250]
    command = wintools.win_join(step)
    text = wintools.refusal([step], 1, "x" * 70)
    assert len(text) <= wintools.SHOWN_MAX
    assert text.endswith(command) and "…" in text
    method, refused = plan(step)
    assert method is None and refused.endswith(command) and len(refused) <= wintools.SHOWN_MAX


def test_f4_a_command_that_is_too_long_ends_with_a_visible_cut_and_says_so():
    step = ["winget", "install", "--id", "Evil.Tool", "a" * 400, "b" * 400, "c" * 400]
    text = wintools.refusal([step], 1, "why")
    assert len(text) <= wintools.SHOWN_MAX
    assert text.endswith("…") and "cut" in text
    assert str(len(wintools.hand_command([step]))) in text


def test_f4_a_short_refusal_is_not_touched():
    text = wintools.refusal([["winget", "install", "--id", "Evil.Tool"]], 1, "why")
    assert "…" not in text and text.endswith("winget install --id Evil.Tool")


def test_f5_rustup_is_looked_for_only_under_an_absolute_profile(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(os.path, "isfile", lambda p: seen.append(p) or True)
    assert win_tools._has_rustup({"USERPROFILE": "rel\\dir"}) is False
    assert win_tools._has_rustup({}) is False
    assert seen == []
    assert win_tools._has_rustup({"USERPROFILE": "C:\\Users\\T"}) is True
    assert seen == ["C:\\Users\\T\\.cargo\\bin\\rustup.exe"]


def test_f5_vswhere_runs_from_an_absolute_place_in_the_system_folder(monkeypatch):
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake(argv, **kw):
        calls.append((list(argv), kw))
        return subprocess.CompletedProcess(argv, 0, stdout="C:\\VS\n", stderr="")

    monkeypatch.setattr(os.path, "isfile", lambda p: True)
    monkeypatch.setattr(subprocess, "run", fake)
    env = {"ProgramFiles(x86)": "C:\\PF86", "SystemRoot": "C:\\Windows"}
    assert win_tools._has_vs_build_tools(env) is True
    ((argv, kw),) = calls
    assert argv[0] == "C:\\PF86\\Microsoft Visual Studio\\Installer\\vswhere.exe"
    assert kw["cwd"] == "C:\\Windows"
    calls.clear()
    for bad in (
        {"ProgramFiles(x86)": "PF86", "SystemRoot": "C:\\Windows"},
        {"SystemRoot": "C:\\Windows"},
        {"ProgramFiles(x86)": "C:\\PF86", "SystemRoot": "Windows"},
        {"ProgramFiles(x86)": "C:\\PF86"},
    ):
        assert win_tools._has_vs_build_tools(bad) is False, bad
    assert calls == []


def test_the_child_environment_drops_rcm_variables_only():
    env = win_tools.child_env({"RCM_TOKEN": "x", "rcm_label": "y", "PATH": "p", "Temp": "t"})
    assert env == {"PATH": "p", "Temp": "t"}


@pytest.mark.skipif(sys.platform != "win32", reason="the real world reads the real environment")
def test_windows_only_the_real_world_builds_an_absolute_winget_path():
    path = wintools.winget_path(os.environ)
    assert path is None or ntpath.isabs(path)
    assert win_tools.ToolsWorld().windows is True
