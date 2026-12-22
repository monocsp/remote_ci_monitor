"""M17 PR8 3라운드 T5 — 실기 대본의 `M17_PORT` 는 숫자로 바꾼 뒤 범위와 운영 포트를 본다."""

from __future__ import annotations

import re
import subprocess

import pytest

from test_m17_pr8_live_script import BASH, SCRIPT

pytestmark = pytest.mark.skipif(BASH is None, reason="no bash to run the script with")


@pytest.fixture(autouse=True)
def _no_production_home(tmp_path, monkeypatch):  # MAC1
    """대본의 역할 스캔은 설정 탐색의 옛 자리 `~/.config/rcm` 도 본다. 운영 설정이 있는 컴퓨터
    (맥미니)에서 실제 홈을 열지 않게 홈을 빈 폴더로 돌린다 — 「깨끗한 컴퓨터」 가 거기서도
    깨끗하다."""
    home = tmp_path / "no-production-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    # 개발자 셸이 운영 설정 · 데이터 폴더를 가리키고 있어도 따라가지 않는다
    for name in ("XDG_CONFIG_HOME", "RCM_CONFIG", "RCM_SERVER_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)


def port_gate(port: str) -> subprocess.CompletedProcess[str]:
    """대본에서 `M17_PORT` 를 읽는 부분만 — 폴더를 만들거나 찾기를 돌리기 전 — 그대로 돌린다."""
    text = SCRIPT.read_text(encoding="utf-8").replace("\r\n", "\n")
    got = re.search(r'(case "\$\{M17_PORT:-\}" in.*?\n)NAME=', text, re.S)
    assert got is not None, "the port check moved out of the script's head"
    program = (
        'die() { echo "die: $1" >&2; exit 3; }\n' + got.group(1) + 'echo "port=${M17_PORT:-}"\n'
    )
    return subprocess.run(  # noqa: S603
        [BASH, "-c", program],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        env={"M17_PORT": port, "PATH": ""},
    )


@pytest.mark.parametrize("port", ["8787", "08787", "008787", "0008787"])
def test_t5_the_production_port_is_refused_however_it_is_written(port):
    done = port_gate(port)
    assert done.returncode == 3 and "production port" in done.stderr, done.stderr


@pytest.mark.parametrize("port", ["0", "00000", "65536", "99999", "123456", "18a", "-1", "1.5"])
def test_t5_a_number_out_of_range_or_not_a_number_is_refused(port):
    done = port_gate(port)
    assert done.returncode == 3 and "M17_PORT must be a number" in done.stderr, done.stderr


@pytest.mark.parametrize(("given", "wanted"), [("18946", "18946"), ("018946", "18946"), ("1", "1")])
def test_t5_a_test_port_is_kept_as_a_plain_number(given, wanted):
    done = port_gate(given)
    assert done.returncode == 0 and done.stdout.strip() == f"port={wanted}", done.stderr


# ── 3라운드 T5: 모르는 것은 모른다고 찍고, 이미 코디네이터인 컴퓨터는 setup 과 같이 안다 ──────


def run_snippet(tmp_path, capsys, monkeypatch, *, port, **kw):
    from test_m17_pr8_first_main import view
    from test_m17_pr8_round1_live_script import decide

    return decide(tmp_path, capsys, monkeypatch, view(), port=port, **kw)


def test_t5_an_unknown_bind_result_stays_unknown_not_free(tmp_path, capsys, monkeypatch):
    got = run_snippet(tmp_path, capsys, monkeypatch, port="18946", port_in_use=lambda h, p: None)
    assert got["port_free"] is None  # 점검이 못 끝났으면 「비었다」가 아니다


def test_t5_a_computer_with_a_server_config_is_reported_as_already_a_coordinator(
    tmp_path, capsys, monkeypatch
):
    from remote_ci_monitor.config import user_config_dir

    server = user_config_dir("server.toml") / "server.toml"
    server.parent.mkdir(parents=True, exist_ok=True)
    server.write_text("[server]" + chr(10), encoding="utf-8")
    got = run_snippet(tmp_path, capsys, monkeypatch, port="18946")
    assert got["coordinator_here"] is True


def test_t5_an_unreadable_role_scan_is_kept_in_the_output(tmp_path, capsys, monkeypatch):
    from remote_ci_monitor.config import user_config_dir

    server = user_config_dir("server.toml") / "server.toml"
    server.parent.mkdir(parents=True, exist_ok=True)
    server.write_bytes(b"\xff\xfe not toml")  # 읽지 못하는 서버 설정도 코디네이터가 있다는 뜻이다
    got = run_snippet(tmp_path, capsys, monkeypatch, port="18946")
    assert got["coordinator_here"] is True and got["unreadable"]


def test_t5_a_clean_computer_is_not_a_coordinator(tmp_path, capsys, monkeypatch):
    got = run_snippet(tmp_path, capsys, monkeypatch, port="18946")
    assert got["coordinator_here"] is False and got["unreadable"] is None


def test_t5_the_script_decides_coordinator_before_the_main_branch():
    text = SCRIPT.read_text(encoding="utf-8")
    assert text.index("coordinator-here") < text.index("decision=main\n")
