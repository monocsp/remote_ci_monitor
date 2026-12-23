"""서비스 도구의 출력이 이 파이썬의 문자 인코딩이 아니어도 `install._run_real` 이 죽지 않는다.

2026-12-23 실기(M17 PR7, 한국어 Windows): 하네스가 `PYTHONUTF8=1` 로 `install.remove_service` 를
불렀고 `schtasks` 는 cp949 로 「성공」 을 찍었다. `text=True` 뿐이던 `_run_real` 에서 출력을 읽는
스레드가 `UnicodeDecodeError` 로 죽어 traceback 이 사용자에게 나갔다(작업은 지워졌다).
`PYTHONUTF8=1` 은 사용자가 흔히 켜는 설정이다. 출력은 사람에게 보일 글이라 못 읽는 바이트는
바꿔 적으면 된다.
"""

import sys

from remote_ci_monitor import install

#: cp949 의 「성공」 — UTF-8 로는 읽히지 않는 바이트다
CP949_SUCCESS = b"\xbc\xba\xb0\xf8"


def _tool(stream: str) -> list[str]:
    code = f"import sys; sys.{stream}.buffer.write({CP949_SUCCESS!r} + b': ok')"
    # -X utf8: 자식이 무엇을 찍는지는 바이트로 정했다. 읽는 쪽(이 프로세스)의 인코딩이 문제다
    return [sys.executable, "-c", code]


def test_tool_output_in_another_encoding_does_not_break_the_run(monkeypatch):
    # 읽는 쪽이 UTF-8 일 때(맥 · 리눅스 · PYTHONUTF8=1 인 Windows)의 일이다
    monkeypatch.setattr("locale.getpreferredencoding", lambda *a, **k: "utf-8", raising=False)
    monkeypatch.setattr("locale.getencoding", lambda: "utf-8", raising=False)
    code, out = install._run_real(_tool("stdout"))
    assert code == 0
    assert out.endswith(": ok"), out


def test_tool_error_output_in_another_encoding_does_not_break_the_run(monkeypatch):
    monkeypatch.setattr("locale.getpreferredencoding", lambda *a, **k: "utf-8", raising=False)
    monkeypatch.setattr("locale.getencoding", lambda: "utf-8", raising=False)
    code, out = install._run_real(_tool("stderr"))
    assert code == 0
    assert out.endswith(": ok"), out
