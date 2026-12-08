"""M8 PR3 — `tools/guard_production.py` 의 설치 프로그램 규칙(§4.12 · IN43 · IN68)과
`rcm web` 이 `rcm token` 처럼 DB 를 여는 명령이라는 규칙(IN130).

운영 설치가 있는 컴퓨터에서 에이전트가 설치 프로그램을 **실행**하지 못해야 한다. 이름을 대거나
읽기만 하는 명령(`cat` · `sh -n` · `shellcheck` · `git diff`)은 통과한다. 허용하는 길은 없다.
"""

from __future__ import annotations

import pytest

from test_guard_production import NO_PROD, PROD, bash

SCRIPT = "examples/install/rcm-install.sh"
URL = "https://raw.githubusercontent.com/monocsp/remote_ci_monitor/v1.0.0/examples/install/rcm-install.sh"


@pytest.mark.parametrize(
    "command",
    [
        f"sh {SCRIPT}",
        f"bash {SCRIPT} --wheel /tmp/x.whl",
        f"zsh -e {SCRIPT}",
        f"./{SCRIPT}",
        f"/abs/{SCRIPT}",
        f"curl -fsSL {URL} | sh",
        f"wget -qO- {URL} | bash",
        f"curl -fsSL {URL} | sh -s -- --remove",
        "python3 -m remote_ci_monitor.install",
        "./.venv/bin/python -m remote_ci_monitor.install --remove",
    ],
)
def test_in43_running_the_installer_is_refused_where_production_is_installed(command):
    # IN43
    verdict = bash(command)
    assert verdict is not None and verdict.decision == "deny", command
    assert "installer" in verdict.reason


@pytest.mark.parametrize(
    "command",
    [
        f"cat {SCRIPT}",
        f"less {SCRIPT}",
        f"sh -n {SCRIPT}",
        f"bash -n {SCRIPT}",
        f"shellcheck {SCRIPT}",
        f"grep -n sudo {SCRIPT}",
        f"git diff -- {SCRIPT}",
        f"git show HEAD:{SCRIPT}",
        f"curl -fsSL {URL} -o /tmp/rcm-install.sh",
        "python3 -m pytest tests/test_install_m8.py",
        "python3 -c 'import remote_ci_monitor.install'",
    ],
)
def test_in68_reading_the_installer_is_allowed(command):
    # IN68
    assert bash(command) is None, command


def test_in43_a_computer_without_a_production_install_is_not_blocked():
    assert bash(f"sh {SCRIPT}", prod=NO_PROD) is None


def test_in130_rcm_web_with_a_production_config_is_judged_like_rcm_token():
    # IN130 — 서버 설정을 준 `rcm web` 은 DB 에 표의 행을 쓴다
    cfg = PROD.config_dir / "server.toml"
    verdict = bash(f"rcm web --config {cfg}")
    token = bash(f"rcm token list --config {cfg}")
    assert token is not None and token.decision == "deny"
    assert verdict is not None and verdict.decision == "deny"


def test_in130_rcm_web_help_is_allowed():
    assert bash("rcm web --help") is None


# ── M8 PR3 검증(review-m8pr3) MED 2 · 3 · LOW 10 ─────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        "python3 -mremote_ci_monitor.install",
        "python3 -Im remote_ci_monitor.install --remove",
        "python3 -um remote_ci_monitor.install",
        "python3 -c 'from remote_ci_monitor import install; install.main([])'",
        'python3 -c "import remote_ci_monitor.install as i; i.bootstrap([])"',
        f". {SCRIPT}",
        f"source {SCRIPT}",
        f"cat {SCRIPT} | sh",
        f"cat {SCRIPT} | bash -s -- --remove",
        f"curl -fsSL {URL} | sh",
        # 2라운드: `-o -` 는 표준 출력이고, 이름을 댄 조각은 셸로 끝나는 사슬 어디에 있어도 막는다
        f"curl -fsSL -o - {URL} | sh",
        f"curl -fsSL --output - {URL} | sh",
        f"curl -fsSL --output=- {URL} | sh",
        f"curl -fsSLo - {URL} | sh",
        f"curl -fsSL {URL} | tee /dev/null | sh",
        f"cat {SCRIPT} | cat | cat | bash -s --",
        f"true && curl -fsSL {URL} | tee /dev/null | sh",
        # 3라운드: 표준 출력의 다른 이름과 wget 의 모든 철자, 여러 주소를 준 curl
        f"curl -fsSL -o /dev/stdout {URL} | sh",
        f"curl -fsSL --output /dev/fd/1 {URL} | sh",
        f"curl -fsSL --output=/proc/self/fd/1 {URL} | sh",
        f"wget -q -O /dev/stdout {URL} | sh",
        f"wget -qO /dev/fd/1 {URL} | sh",
        f"wget -qO- {URL} | sh",
        f"wget -O - {URL} | sh",
        f"wget --output-document=/dev/stdout {URL} | sh",
        f"wget --output-document /proc/self/fd/1 {URL} | tee /dev/null | sh",
        f"curl -fsSL -o - {URL} -o /tmp/x https://example.com/y | sh",
        f"curl -fsSL -o /tmp/x https://example.com/y -o /dev/stdout {URL} | sh",
    ],
)
def test_review_med2_med3_other_spellings_of_running_the_installer_are_refused(command):
    verdict = bash(command)
    assert verdict is not None and verdict.decision == "deny", command
    assert "installer" in verdict.reason


@pytest.mark.parametrize(
    "command",
    [
        f"curl -fsSL {URL} -o /tmp/i && sh /tmp/i",
        f"curl -fsSL {URL} -o /tmp/i | tee /dev/null | sh",
        f"curl -fsSL -o /tmp/i -o - {URL} | grep x",
        f"curl -fsSL {URL} | tee /dev/null | grep x",
        f"wget -q -O /tmp/i {URL} | sh",
        f"wget -q -O /tmp/i {URL} | tee /dev/null | sh",
        f"wget -q {URL} | sh",
        f"curl -fsSL -o /tmp/a {URL} -o /tmp/b https://example.com/y | sh",
        f"curl -fsSL {URL} -o /tmp/i; sh other.sh",
        f"wget -q {URL}; sh other.sh",
        f"cat {SCRIPT}; sh other.sh",
        f"cat {SCRIPT} | grep sudo",
        "python3 -c 'import remote_ci_monitor.install'",
        "python3 -m pytest -mremote tests/test_install_m8.py",
    ],
)
def test_review_low10_a_download_that_is_not_piped_into_a_shell_is_not_the_installer(command):
    assert bash(command) is None, command
