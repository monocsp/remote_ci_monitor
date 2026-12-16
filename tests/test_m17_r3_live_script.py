"""`scripts/acceptance/m17_r3_live.sh`(WM83 실기)의 격리 — S-F6.

이 스크립트는 운영과 같은 PC 에서 도는 시험용 서버 · 워커를 띄운다. 그것이 진짜 사용자 폴더에 닿지
않게 하는 일은 `tests/rcmw_rig.py` 와 같은 변수들을 시험 폴더 안으로 옮기는 것이고, 토큰이 든 파일은
이 사용자만 열 수 있어야 한다. 스크립트를 돌리지 않고 글을 본다(돌리는 것은 실기다).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from rcmw_rig import ISOLATED_VARS

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "acceptance" / "m17_r3_live.sh"


def text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def iso_block() -> str:
    m = re.search(r"^ISO=\(\n(.*?)^\)", text(), re.S | re.M)
    assert m, "the ISO=( … ) array is gone"
    return m.group(1)


def test_s_f6_the_live_script_moves_every_user_folder_variable_into_its_own_folder():
    block = iso_block()
    moved = set(re.findall(r'^\s*"([A-Za-z_]+)=', block, re.M))
    missing = [v for v in ISOLATED_VARS if v not in moved]
    assert missing == [], f"not moved under the test folder: {missing}"
    for name in ("APPDATA", "ProgramData", "TEMP", "TMP"):
        line = next(ln for ln in block.splitlines() if f'"{name}=' in ln)
        assert "$D/" in line, line  # 시험 폴더 안이다


def test_s_f6_the_token_files_are_private_as_soon_as_they_are_written():
    body = text()
    for name in ("client", "py", "rs"):
        write = body.index(f'>"$D/{name}.token"')
        after = body[write:]
        assert re.search(rf'private "\$D/{name}\.token"', after), (
            f"{name}.token is not made private"
        )
    # 파일을 쓴 줄과 서버를 띄우는 줄 사이에 있다 — 서버가 도는 동안 열려 있지 않다
    serve = body.index('serve --config "$D/server.toml"')
    for name in ("client", "py", "rs"):
        assert body.index(f'private "$D/{name}.token"') < serve, name


def test_s_f6_the_script_is_valid_bash():
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("no bash")
    done = subprocess.run([bash, "-n", str(SCRIPT)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
