"""M14 PR1 — 1.0.0 모듈이 Windows 에서 import 된다 (`docs/m14-workplan.md` §4.2, WM1).

맨 위에서 `import fcntl` 을 하던 모듈 다섯과 그것을 import 하는 여덟이 Windows 에서 뜨지 않았다.
`windows_only` 가 아닌 짝은 `fcntl` 이 없는 척하고 같은 전수 import 를 해서 맥 · 리눅스에서도 돈다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import remote_ci_monitor

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows")

WALK = """
import importlib, json, pkgutil, sys
{prelude}
import remote_ci_monitor as pkg
bad = []
for found in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
    try:
        importlib.import_module(found.name)
    except BaseException as e:  # noqa: BLE001
        bad.append(f"{{found.name}}: {{type(e).__name__}}: {{e}}")
print(json.dumps(bad))
"""


def import_all(prelude: str = "") -> list[str]:
    done = subprocess.run(
        [sys.executable, "-c", WALK.format(prelude=prelude)],
        env={**os.environ, "PYTHONPATH": str(SRC), "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


@windows_only
def test_wm1_every_module_imports_on_windows():
    assert import_all() == []


def test_wm1_every_module_imports_when_fcntl_does_not_exist():
    # `sys.modules` 에 None 을 두면 `import fcntl` 이 ImportError 다 — Windows 와 같은 모양이다
    assert import_all('sys.modules["fcntl"] = None') == []


#: 문서를 읽는 시험(`test_docs_*`)은 뺀다 — 모으기만 해도 `doc_readers.txt` 의 규칙에 걸린다
WINDOWS_TEST_FILES = ("test_win_*.py", "test_windows_wsl*.py")


@windows_only
def test_wm2_every_windows_test_file_collects_without_an_import_error():
    # WM2 의 전체 실행은 이 PC 에서 PR 기록에 남긴다(F35). 여기서는 그 파일들이 모여지는지만 본다 —
    # `fcntl` 이 없어 모으다 터지던 것이 WM2 가 빨갛던 첫 까닭이다
    here = Path(__file__).parent
    files = sorted(str(path) for pattern in WINDOWS_TEST_FILES for path in here.glob(pattern))
    assert files
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *files],
        env={**os.environ, "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
