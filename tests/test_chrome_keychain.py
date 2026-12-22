"""시험이 띄우는 Chrome 은 맥 키체인을 건드리지 않는다 — `--use-mock-keychain` 이 늘 붙는다.

2026-12-22: 다른 세션의 변이 시험이 `HOME` 을 임시 폴더로 바꿔 웹 브라우저 시험을 돌렸고,
키체인 없는 `HOME` 에서 Chrome 이 macOS 에 「Chrome」 키체인을 물어 SecurityAgent 대화상자가
빌드 머신 화면에 떴다. `--use-mock-keychain` 은 Chrome 이 진짜 키체인 대신 메모리 속 가짜를
쓰게 한다(맥이 아닌 곳에서는 무시되는 표준 스위치). `--password-store=basic` 은 리눅스에서
gnome-keyring · kwallet 을 묻는 일을 막고 맥에서는 무시된다.

이 파일은 Chrome 명령줄이 **한 곳**(`test_web_browser.Chrome`)에서만 만들어지고, 그 곳이 두 스위치를
싣는지, 하위 클래스가 그 목록을 덮어쓰지 않는지 잠근다. Chrome 을 띄우지 않는다 — `Popen` 을 가로채
명령줄만 본다.
"""

import ast
import subprocess
from pathlib import Path

import pytest

import test_web_browser as wb

ROOT = Path(__file__).resolve().parent.parent
KEYCHAIN_FLAGS = ("--use-mock-keychain", "--password-store=basic")
#: Chrome 을 CDP 로 모는 명령줄의 표지 — 목록 · 튜플 안의 문자열 리터럴로 나올 때만 센다(`ps` 출력을
#: 흉내 낸 f-string 이나 설명 글은 세지 않는다).
LAUNCH_MARKERS = ("--remote-debugging-pipe", "--headless=new")
SOURCE_DIRS = ("tests", "tools", "scripts")


class _Captured(Exception):
    def __init__(self, cmd):
        super().__init__("captured")
        self.cmd = cmd


def _captured_cmd(monkeypatch, tmp_path: Path, cls) -> list[str]:
    def fake_popen(cmd, *a, **kw):
        raise _Captured(list(cmd))

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    with pytest.raises(_Captured) as got:
        cls(tmp_path / "profile", window="800,600")
    return got.value.cmd


def test_the_chrome_command_line_carries_the_keychain_flags(monkeypatch, tmp_path):
    cmd = _captured_cmd(monkeypatch, tmp_path, wb.Chrome)
    for flag in KEYCHAIN_FLAGS:
        assert flag in cmd, f"{flag} missing from the Chrome command line: {cmd}"


def _python_files():
    for d in SOURCE_DIRS:
        for path in sorted((ROOT / d).rglob("*.py")):
            # 문서를 읽는 시험 파일은 Chrome 을 띄우지 않는다 — 읽으면 conftest 가 문서 독자로 센다.
            if not path.name.startswith("test_docs_"):
                yield path


def _launch_marker_files(also: tuple[str, ...] = ()) -> list[str]:
    """Chrome 명령줄의 표지를 리터럴로 든 파일. `also` 를 주면 그 문자열들도 리터럴로 든 파일만."""
    found = []
    for path in _python_files():
        if path == Path(__file__).resolve():
            continue  # 표지를 상수로 들고 있는 이 파일 자신
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.List | ast.Tuple):
                continue
            literals = {
                e.value
                for e in node.elts
                if isinstance(e, ast.Constant) and isinstance(e.value, str)
            }
            if literals & set(LAUNCH_MARKERS):
                source = path.read_text(encoding="utf-8")
                if all(f'"{flag}"' in source for flag in also):
                    found.append(path.relative_to(ROOT).as_posix())
                break
    return found


def test_only_the_harness_builds_a_chrome_command_line():
    """Chrome 명령줄을 만드는 곳이 하나 더 생기면(그 곳은 위 검사가 못 본다) 여기서 빨개진다.
    하네스에 기대거나, 이 시험에 그 곳을 더하고 같은 두 스위치를 싣는다."""
    # scripts/acceptance/m5y_live.py 는 Windows 에서 GPU 를 바쁘게 하려고 그 PC 의 Chrome 이나
    # Edge 를 하네스 없이 띄운다(M5y 실기). 하네스에 기댈 수 없는 곳이라 여기 적고 같은 두 스위치를
    # 싣게 한다.
    known = ["tests/test_web_browser.py", "scripts/acceptance/m5y_live.py"]
    assert _launch_marker_files() == known
    assert _launch_marker_files(also=KEYCHAIN_FLAGS) == known


def test_every_chrome_subclass_extends_the_harness_flags():
    """`FLAGS = (...)` 로 목록을 새로 쓰는 하위 클래스는 키체인 스위치를 잃는다.
    `*Chrome.FLAGS` 로 잇는다."""
    bad = []
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        if path.name.startswith("test_docs_"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            for stmt in cls.body:
                if not (
                    isinstance(stmt, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "FLAGS" for t in stmt.targets)
                ):
                    continue
                if path.name == "test_web_browser.py" and cls.name == "Chrome":
                    continue
                spreads = [
                    e
                    for e in getattr(stmt.value, "elts", [])
                    if isinstance(e, ast.Starred)
                    and ast.unparse(e.value).endswith(".FLAGS")
                    and "Chrome" in ast.unparse(e.value)
                ]
                if not spreads:
                    bad.append(f"{path.name}:{cls.name}")
    assert bad == []
