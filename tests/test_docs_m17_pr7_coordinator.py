"""문서 잠금 — Windows 코디네이터 설치(M17 PR7)가 사용자에게 하는 말(R2-1 · R2-8).

영어(usage.md)와 한국어(usage.ko.md)가 같은 약속을 말하는지 본다: 서버의 네트워크 하나만 묻는 범위,
되돌리기가 서버를 끊기 전에 묻는 질문, 「결과를 모른다」는 종료 코드 1, 승인 때와 같은 파일인지
보는 검사가 무엇을 덮고 무엇을 덮지 않는지, `--revert-network` 가 다른 옵션을 받지 않는다는 것.
쪽지 문장은 코드(`elevated.LINE_CHANGED`)에서 읽어 견준다.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from remote_ci_monitor import elevated

ROOT = Path(__file__).resolve().parents[1]
USAGE = ROOT / "docs" / "usage.md"
USAGE_KO = ROOT / "docs" / "usage.ko.md"
CHANGELOG = ROOT / "CHANGELOG.md"


def windows(path: Path) -> str:
    """사용 안내의 「Windows」 절(WSL 절 앞까지)을 한 줄로 편 글."""
    text = path.read_text(encoding="utf-8")
    start = text.index("\n### Windows\n")
    end = text.index("\n### Windows (WSL)", start)
    return " ".join(text[start:end].split())


EN = [
    # S3 — 묻는 범위
    "any other Public network is named in one line and left alone",
    "if setup cannot tell which network carries the server it asks nothing and changes nothing",
    "If that adapter is virtual or a tunnel (Tailscale, for example) it does not count",
    # S5 — 되돌리기가 서버를 끊기 전에 묻는다
    "asks once whether to keep that network Private",
    "With `--yes` the network stays Private and setup says so",
    "it asks the same question for every recorded network the revert would make Public again",
    # 결과를 모른다
    "setup prints `result unknown`, keeps the files it wrote",
    "and exits 1: run `rcm doctor`, or run setup again",
    # 쪽지 검사 — 덮는 것과 덮지 않는 것
    f"`{elevated.LINE_CHANGED}` and exits 2",
    "checks every Python file of rcm against what you saw at the prompt",
    # R3 · R4: 검사한 바이트만 메모리에서 돌린다(디스크에서 한 번 더 검사하기도 한다)
    "rcm runs only the bytes it checked",
    "the administrator step checks the package once more before it starts",
    f"`{elevated.COMPILED_LINE}` and exit 2",
    "setup then says nothing was done instead of `result unknown`",
    "does not cover the Python installation itself (the interpreter and its standard library)",
    # 되돌리기
    "It takes no other option.",
    "or whose adapter is on another network now, is not reverted",
    # R4: 세 상태 결과 · 같은 파일 거절 · 작업 잠금 · 읽지 못한 기록 · 방화벽 규칙의 소유
    "setup prints `result unknown: <the step>` with the reason, keeps every file and every record",
    "Only when every step was seen not to change anything does setup put its files back",
    "if a file cannot be put back, setup names it instead",
    "Setup says the server runs now only when it read the task's state back as running",
    "writes anything if they are the same file",
    "this one waits a short time, then stops with a line naming the lock and changes nothing",
    "its program, arguments (letter for letter), working folder, account, rights, actions, "
    "triggers (and their properties) and settings (priority and restart on failure too) all match",
    "it does not set any network back in that run, keeps the revert mark",
    "Setup removes only a rule it made or adopted, and only by the name it recorded",
    "`restart required` and keeps both rules",
    # R6: 잠금 · 되돌리기의 까닭 · 다시 띄우기 쪽지
    "does not wait for it: it stops with `another setup is running` before it writes anything",
    "it leaves a file that was changed, deleted or cannot be read since it wrote it",
    "the next run with the same config restarts the task again",
    # R7: 쪽지는 첫 변경 앞에 · 풀지 못한 의도는 되돌리지 않는다
    "writes that note into the record before its first change",
    "the revert leaves the network as it is, keeps the record and exits 1",
    # R8
    "does not record the network as changed",
    "end with `rcm setup --revert-network`, not with firewall commands",
    # R3: 막힌 항목을 손으로 지우는 법
    "To remove a stuck network entry by hand, an administrator opens "
    "`%ProgramData%\\rcm\\installed.json` and deletes that entry from the list under the key "
    "`network.profiles`",
]
KO = [
    "다른 공용 네트워크는 한 줄로 이름만 말하고 그대로 두며",
    "서버가 어느 네트워크를 쓰는지 알 수 없으면 묻지도 바꾸지도 않는다",
    "그 어댑터가 가상이거나 터널(예: Tailscale)이면 세지 않는다",
    "그 네트워크를 개인으로 둘지 한 번 묻는다",
    "`--yes` 이면 묻지 않고 개인으로 둔 뒤 그렇게 말한다",
    "기록된 네트워크마다 같은 질문을 한다",
    "setup 은 `result unknown` 이라고 말하고, 쓴 파일을 그대로 두고",
    "종료 코드 1 로 끝난다. `rcm doctor` 를 돌리거나 setup 을 다시 실행한다",
    f"`{elevated.LINE_CHANGED}` 를 찍고 종료 코드 2 로 멈추며",
    "rcm 의 파이썬 파일을 모두 승인 창에서 본 것과 견준다",
    "rcm 은 검사한 바이트만 실행한다",
    "관리자 단계는 시작하기 전에 꾸러미를 한 번 더 검사한다",
    f"`{elevated.COMPILED_LINE}` 를 찍고 종료 코드 2 로 멈춘다",
    "`result unknown` 이 아니라 아무것도 하지 않았다고 말한다",
    "파이썬 설치 자체(인터프리터와 표준 라이브러리)는 검사하지 않는다",
    # R4
    "`result unknown: <단계 이름>` 과 까닭을 말하고",
    "모든 단계가 아무것도 바꾸지 않은 것을 본 경우에만 쓴 파일을 되돌리고",
    "setup 은 작업의 상태를 도는 중으로 읽었을 때만 서버가 지금 돈다고 말하고",
    "같은 파일이면 setup 은 아무것도 쓰기 전에 거절한다",
    "이 단계는 잠깐 기다린 뒤 잠금의 이름을 말하며 아무것도 바꾸지 않고 멈춘다",
    "프로그램, 인자(글자 그대로), 작업 폴더, 계정, 권한, 동작, 방아쇠(속성까지), "
    "설정(우선순위와 실패 때 다시 시작도)이 모두 같을 때만",
    "이번 실행에서는 어느 네트워크도 되돌리지 않고",
    "setup 은 자기가 만들었거나 받아들인 규칙만, 기록해 둔 이름으로 지운다",
    "`restart required` 라고 말하고 규칙 둘을 모두 둔다",
    # R6
    "아무것도 쓰기 전에 `another setup is running` 이라고 말하고 멈춘다",
    "쓴 뒤에 바뀌었거나 지워졌거나 읽을 수 없게 된 파일을 두고",
    "같은 설정으로 다음에 실행하면 그 작업을 다시 띄운다",
    # R7
    "관리자 단계가 첫 변경 앞에 그 쪽지를 기록에 적으므로",
    "네트워크를 그대로 두고 기록을 남기며 종료 코드 1 로 끝난다",
    # R8
    "그 네트워크를 바꾼 것으로 기록하지 않는다",
    "끝은 방화벽 명령이 아니라 `rcm setup --revert-network` 이다",
    "다른 옵션은 받지 않는다.",
    "그 어댑터가 지금 다른 네트워크에 있으면 되돌리지 않고",
    "막힌 네트워크 항목을 손으로 지우려면 관리자가 `%ProgramData%\\rcm\\installed.json` 을 열어 "
    "`network.profiles` 키(`network` 아래 `profiles`) 목록에서 그 항목을 지운다",
]


@pytest.mark.parametrize(
    ("path", "phrases"),
    [pytest.param(USAGE, EN, id="en"), pytest.param(USAGE_KO, KO, id="ko")],
)
def test_the_windows_section_makes_the_promises_the_coordinator_setup_keeps(path, phrases):
    text = windows(path)
    missing = [p for p in phrases if p not in text]
    assert not missing, missing


def test_the_line_the_docs_quote_is_the_one_the_code_prints():
    assert elevated.LINE_CHANGED == (
        "the rcm files changed between the prompt and the run; nothing was done"
    )
    assert elevated.LINE_CHANGED in elevated.bootstrap_source(Path("C:/x"))


def test_the_changelog_says_what_the_check_covers_and_what_it_does_not():
    text = " ".join(CHANGELOG.read_text(encoding="utf-8").split())
    assert "checks every Python file of rcm against what you saw at the prompt" in text
    assert "The Python installation itself is not covered" in text
    assert "rcm then runs only the bytes it checked" in text
