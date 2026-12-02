"""M5w 실기 하네스 `scripts/acceptance/m5w_live.sh` 의 안전 검사(명세 §7 「실기 규칙」 1~6).

하네스는 진짜 서버 · 기기 · Chrome 을 띄우므로 pytest 가 부르지 않는다. 여기서는 하네스를 `source`
해서 검사 함수만 bash 로 부른다 — 운영 값(8787 · 운영 폴더 · 광고 켠 서버 · 알림 훅)을 서버를 띄우기
전에 거절하는지, 신호를 남의 프로세스에 보내지 않는지, `--list` 가 실기 행을 내는지, LAN 모드 기기
명령(`--server` 없는 `--knock`)이 스크립트에 없는지다. 서버 · rcm 프로세스를 띄우지 않고 망도 쓰지
않는다(가짜 `ps` 와 `--list` 만 돈다).
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "acceptance" / "m5w_live.sh"
# 문자열로만 쓰는 가짜 홈 — 있을 필요가 없다. 리눅스의 tmp_path 는 /tmp 아래라 /tmp 검사와 섞이지
# 않게 홈은 tmp_path 밖의 이름으로 둔다.
HOME = "/nonexistent-m5w/u"
BASE = f"{HOME}/.local/share/rcm-devtest-m5w-live-ab12cd34"
DATA = f"{BASE}/srv"
URL = "http://127.0.0.1:8851"


def sh(
    fn: str, *args: str, extra: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """하네스를 source 하고 함수 하나를 부른다. 파이썬은 이 시험의 해석기(`M5W_PY`)다."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "M5W_PY": sys.executable,
        "HOME": os.environ.get("HOME", "/"),
        **(extra or {}),
    }
    return subprocess.run(
        ["bash", "-c", 'source "$1" && shift && "$@"', "bash", str(SCRIPT), fn, *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
        check=False,
    )


def code_lines() -> list[str]:
    """주석 줄을 뺀 스크립트 — 역슬래시로 이어진 줄은 한 줄로 붙인다."""
    joined = SCRIPT.read_text(encoding="utf-8").replace("\\\n", " ")
    return [line for line in joined.splitlines() if not line.lstrip().startswith("#")]


def test_sourcing_the_harness_runs_nothing(tmp_path: Path) -> None:
    r = subprocess.run(
        ["bash", "-c", 'source "$1" && echo sourced', "bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "M5W_PY": sys.executable},
        timeout=15,
        check=False,
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "sourced"
    assert list(tmp_path.iterdir()) == []  # 폴더 하나 만들지 않았다


# ── 포트 ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "port", ["8787", "8788", "8789", "8900", "80", "65535", "abc", "8851x", "-8851", "123456", ""]
)
def test_port_check_refuses_production_other_sessions_and_out_of_range(port: str) -> None:
    assert sh("is_test_port", port).returncode == 1, port


@pytest.mark.parametrize("port", ["8790", "8851", "8899"])
def test_port_check_takes_a_test_port(port: str) -> None:
    assert sh("is_test_port", port).returncode == 0, port


# ── 시험 폴더 ─────────────────────────────────────────────────────────────────


def test_base_check_takes_only_a_named_m5w_devtest_folder() -> None:
    good = [BASE, f"{HOME}/.local/share/rcm-devtest-m5w-x"]
    bad = [
        f"{HOME}/.local/share/rcm",
        f"{HOME}/.local/share/rcm/m5w",
        f"{HOME}/.local/share/rcm-devtest",
        f"{HOME}/.local/share/rcm-devtest-m5w-",
        f"{HOME}/.local/share/rcm-devtest-m5t-x",
        f"{HOME}/.local/share/rcm-devtest-m5w-a/b",
        f"{HOME}/.local/share/rcm-devtest-m5w-a b",
        f"{HOME}/.local/share/rcm-devtest-m5w-x/../../rcm",
        f"{HOME}/.config/rcm",
        HOME,
        "relative/.local/share/rcm-devtest-m5w-x",
        "/tmp/rcm-devtest-m5w-x",
    ]
    for b in good:
        assert sh("is_test_base", b, HOME).returncode == 0, b
    for b in bad:
        assert sh("is_test_base", b, HOME).returncode == 1, b
    # 홈이 / 이거나 상대 경로면 무엇도 시험 폴더가 아니다
    assert sh("is_test_base", "/.local/share/rcm-devtest-m5w-x", "/").returncode == 1
    assert sh("is_test_base", "u/.local/share/rcm-devtest-m5w-x", "u").returncode == 1


def test_new_base_check_refuses_an_existing_folder_and_tmp(tmp_path: Path) -> None:
    # 이 하네스는 폴더를 다시 쓰지도 지우지도 않는다 — 있는 폴더면 시작 전에 멈춘다
    r = sh("check_new_base", BASE, HOME)
    assert r.returncode == 0, r.stdout
    home = tmp_path / "h"
    base = home / ".local" / "share" / "rcm-devtest-m5w-live-ab12cd34"
    base.mkdir(parents=True)
    r = sh("check_new_base", str(base), str(home))
    assert r.returncode == 1
    assert "exists" in r.stdout
    base.rmdir()
    base.write_text("", encoding="utf-8")  # 폴더가 아니어도 있으면 거절
    assert sh("check_new_base", str(base), str(home)).returncode == 1
    for tmp_home in ("/tmp/u", "/private/tmp/u"):
        r = sh("check_new_base", f"{tmp_home}/.local/share/rcm-devtest-m5w-x", tmp_home)
        assert r.returncode == 1, tmp_home
        assert "/tmp" in r.stdout
    r = sh("check_new_base", f"{HOME}/.local/share/rcm", HOME)
    assert r.returncode == 1
    assert r.stdout.strip()


def test_path_check_keeps_to_the_base_and_off_production_places() -> None:
    inside = [BASE, DATA, f"{BASE}/whome/cfg/worker.toml"]
    outside = [
        f"{HOME}/.config/rcm/server.toml",
        f"{HOME}/.local/share/rcm/rcm.sqlite3",
        f"{HOME}/Library/LaunchAgents/com.remote-ci-monitor.server.plist",
        f"{HOME}/Library/Logs/rcm/server.log",
        f"{BASE}/../rcm/rcm.sqlite3",
        f"{BASE}/./srv",
        f"{BASE}-other/srv",
        "/tmp/x",
        "srv",
    ]
    for p in inside:
        assert sh("is_test_path", p, BASE, HOME).returncode == 0, p
    for p in outside:
        assert sh("is_test_path", p, BASE, HOME).returncode == 1, p


# ── server.toml (실기 규칙 1) ────────────────────────────────────────────────


def _toml(path: Path, *, drop: tuple[str, ...] = (), tail: str = "", **over: str) -> None:
    keys = {
        "bind": '"127.0.0.1"',
        "port": "8851",
        "data_dir": f'"{DATA}"',
        "advertise": "false",
        "public_url": f'"{URL}"',
        **over,
    }
    body = "".join(f"{k} = {v}\n" for k, v in keys.items() if k not in drop)
    path.write_text("[server]\n" + body + 'lanes = 0\nadmission = "always"\n' + tail, "utf-8")


def _check(
    conf: Path, *, port: str = "8851", data: str = DATA, base: str = BASE, home: str = HOME
) -> subprocess.CompletedProcess[str]:
    url = f"http://127.0.0.1:{port}"
    return sh("check_server_toml", str(conf), port, data, url, base, home)


def test_server_toml_check_takes_the_test_settings(tmp_path: Path) -> None:
    conf = tmp_path / "server.toml"
    _toml(conf)
    r = _check(conf)
    assert r.returncode == 0, r.stdout
    assert r.stdout.strip() == ""


NOTIFY = '\n[[notify]]\nname = "hook"\nargv = ["true"]\n'


@pytest.mark.parametrize(
    "case,says",
    [
        (dict(port="8787"), "port"),
        (dict(port="8788"), "port"),
        (dict(port="8900"), "port"),
        (dict(drop=("port",)), "port"),
        (dict(advertise="true"), "advertise"),
        (dict(drop=("advertise",)), "advertise"),
        (dict(advertise='"false"'), "advertise"),
        (dict(port='"8851"'), "port"),
        (dict(bind='"0.0.0.0"'), "bind"),
        (dict(bind='"192.168.0.10"'), "bind"),
        (dict(drop=("bind",)), "bind"),
        (dict(drop=("public_url",)), "public_url"),
        (dict(public_url='"http://127.0.0.1:8787"'), "public_url"),
        (dict(data_dir='"/nonexistent-m5w/u/.local/share/rcm"'), "data_dir"),
        (dict(drop=("data_dir",)), "data_dir"),
        (dict(data_dir=f'"{BASE}-other/srv"'), "data_dir"),
        (dict(tail=NOTIFY), "notify"),
        (dict(tail='include = ["other.toml"]\n'), "include"),
    ],
    ids=lambda v: v if isinstance(v, str) else None,
)
def test_server_toml_check_refuses_anything_but_the_test_settings(
    tmp_path: Path, case: dict[str, object], says: str
) -> None:
    conf = tmp_path / "server.toml"
    if "tail" in case and str(case["tail"]).startswith("include"):
        # include 는 맨 위 키다 — [server] 표 앞에 둔다
        _toml(conf)
        conf.write_text(str(case["tail"]) + conf.read_text("utf-8"), "utf-8")
    else:
        _toml(conf, **case)  # type: ignore[arg-type]
    r = _check(conf)
    assert r.returncode == 1, (case, r.stdout)
    assert says in r.stdout, (case, r.stdout)  # 무엇이 틀렸는지 한 줄


def test_server_toml_check_refuses_8787_even_when_asked_for_it(tmp_path: Path) -> None:
    conf = tmp_path / "server.toml"
    _toml(conf, port="8787", public_url='"http://127.0.0.1:8787"')
    r = _check(conf, port="8787")
    assert r.returncode == 1
    assert "port" in r.stdout


def test_server_toml_check_refuses_a_data_dir_under_tmp(tmp_path: Path) -> None:
    conf = tmp_path / "server.toml"
    for home in ("/tmp/u", "/private/tmp/u"):
        base = f"{home}/.local/share/rcm-devtest-m5w-live-ab12cd34"
        _toml(conf, data_dir=f'"{base}/srv"')
        r = _check(conf, data=f"{base}/srv", base=base, home=home)
        assert r.returncode == 1, home
        assert "/tmp" in r.stdout, r.stdout


def test_server_toml_check_refuses_a_file_that_is_not_toml(tmp_path: Path) -> None:
    conf = tmp_path / "server.toml"
    conf.write_text("[server\nport = 8851\n", encoding="utf-8")
    r = _check(conf)
    assert r.returncode == 1
    assert r.stdout.strip()
    r = _check(tmp_path / "missing.toml")
    assert r.returncode == 1


def test_the_harness_checks_the_server_toml_it_writes_before_the_server_starts() -> None:
    lines = code_lines()
    main = "\n".join(lines[next(i for i, x in enumerate(lines) if x.startswith("main() {")) :])
    check = main.index('check_server_toml "$CONF"')
    assert main.index("write_server_toml") < check < main.index("start_server server")
    assert re.search(r'check_server_toml "\$CONF" [^\n]*\|\| die', main)
    assert main.index('check_new_base "$B"') < main.index('mkdir "$B"')


# ── 신호는 기록한 그 프로세스에만 ─────────────────────────────────────────────


def test_is_ours_needs_the_recorded_start_of_a_live_process() -> None:
    me = str(os.getpid())
    start = sh("proc_start", me).stdout.strip()
    assert start, "ps gave no start time for this test's own process"
    assert sh("is_ours", me, start).returncode == 0
    assert sh("is_ours", me, "Mon Jan  1 00:00:00 2001").returncode == 1
    assert sh("is_ours", me, "").returncode == 1
    for pid in ("", "abc", "12 3", "-1", "0"):
        assert sh("is_ours", pid, start).returncode == 1, pid
    init_start = sh("proc_start", "1").stdout.strip()
    assert sh("is_ours", "1", init_start).returncode == 1  # init · launchd 는 언제나 아니다
    gone = subprocess.Popen(["true"])
    gone.wait()
    assert sh("is_ours", str(gone.pid), start).returncode == 1


def test_is_ours_refuses_the_harness_shell_itself() -> None:
    r = subprocess.run(
        ["bash", "-c", 'source "$1" && is_ours "$$" "$(proc_start "$$")"', "bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", ""), "M5W_PY": sys.executable},
        timeout=15,
        check=False,
    )
    assert r.returncode == 1


def _fake_ps(tmp_path: Path, lines: list[str]) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    ps = bin_dir / "ps"
    body = "".join(f"echo '{x}'\n" for x in lines)
    ps.write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
    ps.chmod(ps.stat().st_mode | stat.S_IXUSR)
    return {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}"}


def test_chrome_pids_finds_only_this_run_s_profile(tmp_path: Path) -> None:
    prof = f"{BASE}/run/web/chrome"
    lines = [
        f"  501 /Applications/Chrome --headless=new --user-data-dir={prof} --remote-debugging-pipe",
        f"  502 /Applications/Chrome Helper --type=renderer --user-data-dir={prof}",
        f"  503 /Applications/Chrome --user-data-dir={prof}2 --remote-debugging-pipe",
        f"  504 /Applications/Chrome --user-data-dir={BASE}-other/run/web/chrome",
        "  505 /Applications/Chrome --user-data-dir=/Users/x/Library/Chrome",
        f"  506 /bin/sh -c echo user-data-dir={prof}",
    ]
    r = sh("chrome_pids", prof, extra=_fake_ps(tmp_path, lines))
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["501", "502"]
    assert sh("chrome_pids", "", extra=_fake_ps(tmp_path / "x", lines)).stdout.strip() == ""


def test_the_web_helper_and_stop_chrome_name_the_same_profile_folder() -> None:
    # stop_chrome 이 찾는 --user-data-dir=$RUN/web/chrome 은 tests/test_web_browser.py 의 Chrome 이
    # 실제로 띄우는 꼴이다: --user-data-dir=<profile>, profile = Path("$RUN/web") / "chrome"
    browser = (ROOT / "tests" / "test_web_browser.py").read_text(encoding="utf-8")
    assert 'f"--user-data-dir={profile}",' in browser
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'wb.Chrome(Path(d) / "chrome"' in text
    assert re.search(r'h web "\$URL" "\$ATOK" "\$RUN/announce/id" "\$WNAME" "\$RUN/web"\)', text)
    stop = text[text.index("stop_chrome() {") : text.index("\nstop_all() {")]
    assert 'chrome_pids "$RUN/web/chrome"' in stop
    # 남은 Chrome 도 CLEANUP 이 센다
    cleanup = text[text.index("stop_all\n  rc=$(leftovers)") :]
    assert 'chrome_pids "$RUN/web/chrome"' in cleanup[: cleanup.index("step_scan")]


# ── --list 와 LAN 모드 ───────────────────────────────────────────────────────


def test_list_prints_the_four_live_rows_and_touches_nothing(tmp_path: Path) -> None:
    r = subprocess.run(
        ["bash", str(SCRIPT), "--list"],
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "M5W_PY": sys.executable},
        timeout=15,
        check=False,
    )
    assert r.returncode == 0, r.stderr
    ids = [line.split("|", 1)[0] for line in r.stdout.splitlines() if line]
    assert {"LF21", "LF22", "LF78", "LF108"} <= set(ids)
    assert ids == ["LF21", "LF108", "LF22", "LF78", "CLEANUP", "OUT-CLEAN"]
    assert list(tmp_path.iterdir()) == []


def test_no_device_command_runs_in_lan_mode() -> None:
    # 실기 규칙 3: --server 없는 --knock 은 같은 망의 운영 서버(8787)에 knock 을 보낸다
    lines = code_lines()
    setups = [x for x in lines if re.search(r'"\$RCM"\s+setup\b', x)]
    assert len(setups) == 1, setups  # 기기는 start_device 하나로만 띄운다
    assert '--knock --server "$URL"' in setups[0]
    for line in lines:
        if "--knock" in line:
            assert re.search(r'--knock --server ("\$URL"|\$URL|<시험 URL>)', line), line
    assert [x.strip() for x in lines if re.match(r"\s*URL=", x)] == ['URL="http://127.0.0.1:$P"']
    callers = [x for x in lines if re.search(r"\bstart_device\b", x) and "()" not in x]
    assert callers and all(re.search(r"start_device lf\d+-device ", x) for x in callers), callers
    # 알림기와 도우미는 어떤 서버에도 knock · claim 을 보내지 않는다(실기 규칙 4)
    text = SCRIPT.read_text(encoding="utf-8")
    assert "/pair/knock" not in text
    assert "knock_client" not in text
    assert not re.search(r'"\$RCM"\s+(discover|pair)\b', text)
