"""한 줄 설치 프로그램의 순수한 규칙 (M8 PR3, `docs/m8-workplan.md` §4.1 · §4.11).

파일 · 프로세스 · 망에 닿지 않는다 — 단계 표, 종료 판정, 사람에게 보일 줄, 표지의 모양이 여기 있다.
부수 효과는 `remote_ci_monitor/install.py` 의 일이다. 이 파일은 도구 목록의 도구 이름이나 호스트
사실을 읽는 명령의 이름을 문자열 상수로 적지 않는다(F114, `tests/test_toolchain_catalog.py`).
"""

from __future__ import annotations

#: 사람에게 보일 줄(§4.11) — 영어 초안이다
NO_LOGIN_SESSION = (
    "launchd did not load the service (no login session here?): "
    "log in on this Mac's screen and run this line again"
)
NO_USER_MANAGER = (
    "no user service manager here: the start-without-login step was not done — "
    "run this line again and allow it"
)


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
