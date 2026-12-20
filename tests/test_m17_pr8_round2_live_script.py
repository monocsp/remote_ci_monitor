"""M17 PR8 3라운드 T5 — 실기 대본의 `M17_PORT` 는 숫자로 바꾼 뒤 범위와 운영 포트를 본다."""

from __future__ import annotations

import re
import subprocess

import pytest

from test_m17_pr8_live_script import BASH, SCRIPT

pytestmark = pytest.mark.skipif(BASH is None, reason="no bash to run the script with")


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
