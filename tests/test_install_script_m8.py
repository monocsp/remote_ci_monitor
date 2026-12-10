"""M8 PR3 — `examples/install/rcm-install.sh`(docs/m8-workplan.md §4.1 · §4.2 의 1~4 단계).

스크립트를 진짜 `sh` 로 돌리되 PATH 맨 앞에 대역을 둔다: `id`(root 인가), `curl`(릴리스 JSON 과
wheel), `python3`(진짜 파이썬을 감싼 것 — 설치 프로그램의 `bootstrap` 을 부르는 줄만 기록하고
돌리지 않는다). 진짜 망 · 서비스 · 홈에 닿지 않는다. 임시 폴더와 HOME 은 시험의 임시 폴더다.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "examples" / "install" / "rcm-install.sh"
VERSION = "9.9.9"
BASE = "https://github.com/monocsp/remote_ci_monitor/releases/download/v9.9.9/"
WHEEL_NAME = f"remote_ci_monitor-{VERSION}-py3-none-any.whl"
WHEEL_BYTES = b"PK-pretend-wheel"


def script_text() -> str:
    assert SCRIPT.exists(), f"{SCRIPT} is missing"
    return SCRIPT.read_text(encoding="utf-8")


FAKE_ID = '#!/bin/sh\necho "id $*" >> "$FAKE_LOG"\necho "${FAKE_UID:-501}"\n'
FAKE_CURL = r"""#!/bin/sh
out=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2;;
    --proto|--max-time|--retry) shift 2;;
    -*) shift;;
    *) url="$1"; shift;;
  esac
done
echo "curl $url" >> "$FAKE_LOG"
case "$url" in
  */releases/tags/*) src="$FAKE_JSON";;
  *) src="$FAKE_WHEEL";;
esac
[ -n "$src" ] && [ -f "$src" ] || exit 22
if [ -n "$out" ]; then cp "$src" "$out"; else cat "$src"; fi
"""
FAKE_PYTHON = r"""#!/bin/sh
echo "python $1 $2" >> "$FAKE_LOG"
case "$*" in
  *install.bootstrap*)
    shift 3
    echo "bootstrap $*" >> "$FAKE_LOG"
    data=$(cat 2>/dev/null)
    if [ -n "$data" ]; then echo "STDIN_HAD_DATA" >> "$FAKE_LOG"; fi
    exit "${FAKE_BOOT_RC:-0}";;
esac
exec "$REAL_PYTHON" "$@"
"""


class Box:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.tmpdir = tmp_path / "tmp"
        self.tmpdir.mkdir()
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        self.log = tmp_path / "calls.log"
        self.log.write_text("")
        self.wheel_src = tmp_path / "release.whl"
        self.wheel_src.write_bytes(WHEEL_BYTES)
        self.json = tmp_path / "release.json"
        self.set_release()
        for name, text in (("id", FAKE_ID), ("curl", FAKE_CURL), ("python3", FAKE_PYTHON)):
            path = self.bin / name
            path.write_text(text)
            path.chmod(0o755)
        stamped = tmp_path / "rcm-install.sh"
        # 릴리스 커밋은 자리표 대신 그 판을 찍는다(결정 575) —
        # 찍힌 값이든 자리표든 시험의 판으로 바꾼다
        stamped.write_text(
            re.sub(r'(?m)^RCM_VERSION="[^"]*"$', f'RCM_VERSION="{VERSION}"', script_text())
        )
        self.script = stamped
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(self.home),
            "TMPDIR": str(self.tmpdir),
            "FAKE_LOG": str(self.log),
            "FAKE_JSON": str(self.json),
            "FAKE_WHEEL": str(self.wheel_src),
            "REAL_PYTHON": sys.executable,
        }

    def set_release(self, *, digest: str | None = None, url: str | None = None) -> None:
        good = hashlib.sha256(WHEEL_BYTES).hexdigest()
        asset = {
            "name": WHEEL_NAME,
            "browser_download_url": url or BASE + WHEEL_NAME,
            "digest": f"sha256:{digest or good}",
        }
        self.json.write_text(json.dumps({"tag_name": f"v{VERSION}", "assets": [asset]}))

    def run(
        self, *args: str, stdin: bytes | None = None, **env: str
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["sh", str(self.script), *args],
            input=stdin if stdin is not None else b"",
            env={**self.env, **env},
            capture_output=True,
            start_new_session=True,  # 제어 터미널이 없다 — /dev/tty 를 열 수 없다
            timeout=60,
        )

    def calls(self) -> list[str]:
        return [ln for ln in self.log.read_text().splitlines() if ln]

    def curls(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("curl ")]

    def bootstrap_calls(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("bootstrap ")]

    def home_files(self) -> list[str]:
        return sorted(str(p.relative_to(self.home)) for p in self.home.rglob("*"))


@pytest.fixture
def box(tmp_path) -> Box:
    return Box(tmp_path)


def text(done: subprocess.CompletedProcess) -> str:
    return (done.stdout + done.stderr).decode("utf-8", "replace")


# ── 모양 ──────────────────────────────────────────────────────────────────────


def test_the_script_is_posix_sh_and_parses():
    assert script_text().startswith("#!/bin/sh\n")
    done = subprocess.run(["sh", "-n", str(SCRIPT)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_in113_the_script_never_mentions_sudo():
    # IN113 — 관리자 권한은 설치 프로그램의 Python 쪽 몫이다. sh 어디에도 없다
    assert "sudo" not in script_text()


def test_the_last_line_runs_main_and_the_body_is_all_functions():
    lines = [ln for ln in script_text().splitlines() if ln.strip()]
    assert lines[-1] == 'main "$@"'


def test_in74_a_truncated_script_runs_nothing(box, tmp_path):
    # IN74 — 앞 절반만 sh 에 들어간다: 어떤 명령도 돌지 않고 아무것도 만들지 않는다
    lines = box.script.read_text().splitlines(keepends=True)
    half = "".join(lines[: len(lines) // 2])
    done = subprocess.run(
        ["sh"], input=half.encode(), env=box.env, capture_output=True, cwd=tmp_path, timeout=30
    )
    assert box.calls() == [], text(done)
    assert box.home_files() == []
    assert sorted(p.name for p in box.tmpdir.iterdir()) == []


# ── 1 · 2 단계: root · WSL ────────────────────────────────────────────────────


def test_in32_root_is_refused_before_anything_is_made(box):
    # IN32
    done = box.run(FAKE_UID="0")
    assert done.returncode == 2, text(done)
    assert "must not run as root" in text(done)
    assert box.curls() == [] and box.bootstrap_calls() == []
    assert list(box.tmpdir.iterdir()) == [] and box.home_files() == []


def test_in46_wsl_without_a_server_points_to_the_windows_installer(box, tmp_path):
    # IN46
    proc = tmp_path / "proc-version"
    proc.write_text("Linux version 5.15.90.1-microsoft-standard-WSL2 (gcc)\n")
    done = box.run(RCM_INSTALL_PROC_VERSION=str(proc))
    assert done.returncode == 2, text(done)
    assert "install-rcm-worker.ps1" in text(done)
    assert box.curls() == [] and not any("python" in c for c in box.calls())


def test_in46_wsl_with_a_server_goes_on(box, tmp_path):
    proc = tmp_path / "proc-version"
    proc.write_text("Linux version 5.15.90.1-microsoft-standard-WSL2 (gcc)\n")
    done = box.run("--server", "http://c:8787", RCM_INSTALL_PROC_VERSION=str(proc))
    assert done.returncode == 0, text(done)


# ── 3 · 4 단계: 받기 · 지문 · 넘기기 ─────────────────────────────────────────


def test_a_good_release_hands_the_checked_wheel_to_python_and_cleans_up(box):
    done = box.run("--role", "worker", FAKE_BOOT_RC="7")
    assert done.returncode == 7, text(done)  # 자식의 종료 코드로 끝난다
    boots = box.bootstrap_calls()
    assert len(boots) == 1 and "--role" in boots[0] and "worker" in boots[0]
    assert WHEEL_NAME in boots[0]
    assert list(box.tmpdir.iterdir()) == []  # 임시 폴더가 지워졌다
    assert box.curls()[0].endswith("/releases/tags/v9.9.9")
    assert box.curls()[1] == f"curl {BASE}{WHEEL_NAME}"


def test_in30_a_wheel_that_does_not_match_the_digest_stops_everything(box):
    # IN30
    box.set_release(digest="0" * 64)
    done = box.run()
    assert done.returncode == 1, text(done)
    assert "checksum" in text(done)
    assert box.bootstrap_calls() == []
    assert box.home_files() == [] and list(box.tmpdir.iterdir()) == []


@pytest.mark.parametrize(
    "bad",
    [
        "https://evil.example/releases/download/v9.9.9/" + WHEEL_NAME,
        "http://github.com/monocsp/remote_ci_monitor/releases/download/v9.9.9/" + WHEEL_NAME,
        "https://github.com/monocsp/remote_ci_monitor/releases/download/v9.9.8/" + WHEEL_NAME,
        "https://github.com/monocsp/other/releases/download/v9.9.9/" + WHEEL_NAME,
    ],
)
def test_in75_an_asset_from_another_address_is_never_requested(box, bad):
    # IN75
    box.set_release(url=bad)
    done = box.run()
    assert done.returncode == 1, text(done)
    assert all(bad not in c for c in box.curls())
    assert len(box.curls()) == 1  # 릴리스 JSON 하나뿐이다
    assert box.bootstrap_calls() == []


def test_a_release_without_the_exact_wheel_name_is_refused(box):
    doc = json.loads(box.json.read_text())
    doc["assets"][0]["name"] = "remote_ci_monitor-9.9.9.tar.gz"
    box.json.write_text(json.dumps(doc))
    done = box.run()
    assert done.returncode == 1, text(done)
    assert box.bootstrap_calls() == []


def test_a_failed_download_ends_with_one_and_nothing_left(box):
    box.env["FAKE_WHEEL"] = str(box.tmp / "missing.whl")
    done = box.run()
    assert done.returncode == 1, text(done)
    assert box.bootstrap_calls() == [] and list(box.tmpdir.iterdir()) == []


def test_wheel_flag_skips_the_download_and_says_so(box):
    wheel = box.tmp / WHEEL_NAME
    wheel.write_bytes(b"whatever")
    done = box.run("--wheel", str(wheel), "--role", "client")
    assert done.returncode == 0, text(done)
    assert f"test wheel {wheel}: digest not checked" in text(done)
    assert box.curls() == []
    boot = box.bootstrap_calls()[0]
    assert (
        str(wheel) in boot and "--role" in boot and "--wheel" not in boot.split("bootstrap", 1)[1]
    )


def test_an_unstamped_copy_of_the_script_says_which_release_it_wants(box, tmp_path):
    raw = tmp_path / "raw.sh"
    # 릴리스 뒤의 레포 사본에는 판이 찍혀 있다 — 찍지 않은 사본을 만들어 본다
    raw.write_text(
        re.sub(r'(?m)^RCM_VERSION="[^"]*"$', 'RCM_VERSION="@RCM_VERSION@"', script_text())
    )
    done = subprocess.run(["sh", str(raw)], input=b"", env=box.env, capture_output=True, timeout=30)
    assert done.returncode == 1, text(done)
    assert "release" in text(done)
    assert box.curls() == []


# ── 입력 ──────────────────────────────────────────────────────────────────────


def test_in73_without_a_terminal_python_never_reads_the_scripts_own_stdin(box):
    # IN73 — `curl … | sh` 면 stdin 이 스크립트다. 터미널이 없으면 /dev/null 로 바꿔 넘긴다
    done = box.run(stdin=b"echo this-is-the-script-text\n")
    assert done.returncode == 0, text(done)
    assert "STDIN_HAD_DATA" not in box.calls()


def test_the_script_does_not_exec_python_so_the_trap_always_cleans(box):
    body = script_text()
    assert "exec " not in "\n".join(
        ln for ln in body.splitlines() if not ln.lstrip().startswith("#")
    )
