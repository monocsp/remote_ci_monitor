#!/usr/bin/env bash
# M5w 실기 — docs/m5w-workplan.md §5 PR5 행 · §7 「실기 규칙」 1~6 의 LF21 · LF22 · LF78 · LF108 을 진짜
# `rcm serve` · `rcm setup --knock` · `rcm worker` · `rcm check` 프로세스와 CDP Chrome 으로 돌린다.
# pytest 가 부르지 않는다.
#
#   bash scripts/acceptance/m5w_live.sh --list     # 판정 표(ID → 확인하는 것)
#   bash scripts/acceptance/m5w_live.sh            # 전부(1~2분)
#   M5W_PORT=8851 bash scripts/acceptance/m5w_live.sh
#   M5W_NAME=<새 이름> bash scripts/acceptance/m5w_live.sh   # 시험 폴더 ~/.local/share/rcm-devtest-m5w-<새 이름>
#   M5W_PY=<파이썬> bash scripts/acceptance/m5w_live.sh       # 도우미를 돌릴 파이썬(기본 .venv/bin/python)
#
# 실기 규칙(명세 §7, 결정 423):
#   1. 시험 서버 server.toml 은 bind = "127.0.0.1" · advertise = false · public_url =
#      "http://127.0.0.1:<시험 포트>" · port(8790~8899 의 빈 포트) · data_dir(시험 폴더 안, /tmp 밖)이다.
#      서버를 띄우기 전에 이 다섯 값(형까지)과 알림 훅 0 · include 0 을 읽고 하나라도 다르면 멈춘다
#      (check_server_toml, scripts/acceptance/m5tc_live.sh 와 같은 꼴). 검사 함수는
#      tests/test_acceptance_m5w_live.py 가 source 해서 잠근다.
#   2. 모든 rcm 명령은 역할마다 시험 폴더 안의 HOME · XDG 와 시험 경로의 --config 로 돈다. 셸의 RCM_* 는
#      지운다. 진짜 HOME 을 쓰는 것은 Chrome(CDP)뿐이다.
#   3. 기기는 언제나 --server http://127.0.0.1:<시험 포트> 로 직접 신청한다. LAN 모드(--server 없음)
#      기기는 돌리지 않는다 — 같은 망의 운영 서버(8787)에 knock 이 간다.
#   4. `_rcm-knock._tcp` 알림은 하네스 알림기(PR1 의 KnockResponder, 실행마다 새 기기 비밀)로만 보이고,
#      끝에 goodbye 를 보낸다. 알림기는 어떤 서버에도 신청하지 않는다.
#   5. 조회자(「이 서버를 찾은 컴퓨터」)는 보지 않는다 — advertise = false 라 응답기가 없다(LF59).
#   6. 실물 두 대가 필요한 행(LF57 · LF58 · LF109 · LF110)은 오너 실기다(보고서의 「오너가 할 실기」).
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv/bin/rcm 만 쓴다. 운영(8787 · ~/.config/rcm · ~/.local/share/rcm · launchd
#     com.remote-ci-monitor.*)은 읽지도 쓰지도 않는다. 하네스 자신은 launchctl 을 부르지 않는다.
#     `rcm setup --role worker` 는 같은 라벨의 서비스가 이미 있는지 `launchctl print gui/<uid>/<라벨>`
#     로 한 번 묻는다(읽기 전용, setup.py 의 service_loaded). 그 라벨은 이 실행의 시험 라벨
#     (com.example.rcm-m5w-live-<무작위>)이고 bootstrap · load 는 하지 않는다. 서비스 파일은 시험 HOME
#     안에만 쓴다. 같은 setup 은 운영에 쓰지 않으려고 진짜 계정 홈의 서비스 파일 자리
#     (~/Library/LaunchAgents 등, setup.py 의 scan_services · 결정 352)를 읽기만 한다.
#   - 시험 폴더는 새로 만든다: ~/.local/share/rcm-devtest-m5w-<이름>. 있는 폴더는 받지 않고, 이 하네스는
#     어떤 폴더도 지우지 않는다. 끝나면 폴더 경로를 찍는다 — 증거를 본 뒤 그 경로 하나로 지운다.
#   - 신호는 이 하네스가 띄운 자식에게만 보낸다: 띄울 때 적은 pid 와 시작 시각(LC_ALL=C TZ=UTC
#     ps -o lstart=)이 지금도 같을 때만. 이름으로 찾지 않는다. 예외는 웹 도우미가 띄운 Chrome 하나다:
#     명령줄에 이 실행의 프로필 폴더(--user-data-dir=<시험 폴더>/run/web/chrome)가 든 프로세스만
#     찾아 멈추고, CLEANUP 이 남은 수를 센다. 실패해도 EXIT 트랩이 모두 멈춘다.
#   - 비밀(코드 · 토큰 · pair_secret · 기기 비밀)은 찍지 않는다. 기기 화면(코드)은 run/ 의 0600 파일에만
#     있고, 토큰은 0600 파일로만 간다(umask 077). out/ 에는 판정 · 수 · 고정 문장만 쓰고, 마지막에
#     out/ 에 비밀이 없는지 본다(OUT-CLEAN).
#
# 판정 줄(out/summary.txt): PASS · FAIL · UNKNOWN(모르면 PASS 가 아니다, PLAN.md 「fail-open 금지」).
# 종료 코드: FAIL 하나라도 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0. Ctrl-C ·
# TERM 은 130(띄운 프로세스를 거둔 뒤).
set -euo pipefail

M5W_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
RCM="$M5W_ROOT/.venv/bin/rcm"
PY=${M5W_PY:-$M5W_ROOT/.venv/bin/python}
TEST_PREFIX="rcm-devtest-m5w-"
LABEL_PREFIX="com.example.rcm-m5w-live-"
PROD_LABEL_PREFIX="com.remote-ci-monitor"
PORT_LO=8790
PORT_HI=8899
WNAME="m5w-w1"
CNAME="m5w-c1"
ANAME="m5w-admin"
PRESET="m5w-ok"
# LF108 의 상한(초) — 「검색」 을 누른 뒤 그 knock id 의 줄이 mDNS 로 보일 때까지
SEARCH_BOUND=4
# LF78 의 상한(초) — 서버가 다시 답한 뒤 직접 신청 행이 다시 보일 때까지(신청 주기 2초 + 1초)
REKNOCK_BOUND=3

die() {
  echo "m5w_live: $*" >&2
  exit 2
}

steps_table() {
  cat <<'EOF'
LF21|LF21|rcm setup --role worker --knock --server <시험 URL>: 관리자가 admin 라우트(웹의 「연결」 과 같은 요청)로 그 줄에 worker 창(pool default · 이름)을 열고 기기 화면의 코드를 넣는다 → 종료 0 · worker.toml 0600(token · pair_secret) · rcm worker --check 종료 0 · rcm worker 가 돈 뒤 /api/machines 와 웹 「머신」 의 tr[data-machine] 에 그 이름
LF108|LF108|하네스 알림기(KnockResponder, 시험용 knock id)가 _rcm-knock._tcp 를 알리고 CDP Chrome 이 시험 서버의 근처 기기 탭에서 「검색」 을 누른다 → 그 knock id 의 줄이 mDNS 로 4초 안에 보인다(끝에 goodbye)
LF22|LF22|rcm setup --role client --knock --server <시험 URL>: 같은 길로 client 창 → 종료 0 · client.toml 0600(token · pair_secret) · rcm check 종료 0(LF21 의 워커가 도는 동안)
LF78|LF78|rcm setup --role worker --knock --server <시험 URL> 이 기다리는 동안 시험 서버(기록한 pid)에 SIGTERM 하고 다시 띄운다 → 기기 명령은 끝나지 않고 traceback 0 · 서버가 다시 답한 뒤 3초 안에 via direct 행
CLEANUP|하네스|띄운 프로세스가 모두 사라짐
OUT-CLEAN|하네스|out/ 의 모든 파일에 토큰 · pair_secret · 기기 화면의 코드가 0건
EOF
}

# ── 순수 검사 ────────────────────────────────────────────────────────────────

is_test_port() { # is_test_port <port> — 8790~8899(8787 운영 · 8788 다른 세션은 밖이다)
  case "${1:-}" in "" | *[!0-9]*) return 1 ;; esac
  [ "${#1}" -le 5 ] || return 1
  [ "$1" -ge "$PORT_LO" ] && [ "$1" -le "$PORT_HI" ]
}

port_free() { # port_free <port> — 누가 듣거나 bind 가 안 되면 비지 않았다
  local got
  got=$("$PY" -I - "${1:-}" 2>/dev/null <<'EOF' || true
import socket, sys
port = int(sys.argv[1])
c = socket.socket()
c.settimeout(1)
try:
    c.connect(("127.0.0.1", port))
    print("busy")
    sys.exit(0)
except OSError:
    pass
finally:
    c.close()
s = socket.socket()
try:
    s.bind(("127.0.0.1", port))
    print("free")
except OSError:
    print("busy")
finally:
    s.close()
EOF
  )
  [ "$got" = free ]
}

plain_abs() { # plain_abs <path> — 절대 경로이고 . · .. · 빈 조각이 없다
  case "${1:-}" in /*) ;; *) return 1 ;; esac
  case "$1/" in */../* | */./* | *//*) return 1 ;; esac
  return 0
}

is_inside() { # is_inside <path> <root>
  local p=${1%/} r=${2%/}
  [ -n "$r" ] || return 1
  [ "$p" = "$r" ] && return 0
  case "$p" in "$r"/*) return 0 ;; esac
  return 1
}

is_test_base() { # is_test_base <base> <real home> — <home>/.local/share/rcm-devtest-m5w-<이름>
  local b=${1:-} h=${2:-} rest
  plain_abs "$b" && plain_abs "$h" && [ "$h" != / ] || return 1
  case "$b" in "$h/.local/share/$TEST_PREFIX"?*) rest=${b#"$h/.local/share/$TEST_PREFIX"} ;; *) return 1 ;; esac
  case "$rest" in */* | *[!A-Za-z0-9._-]*) return 1 ;; esac
  return 0
}

is_test_path() { # is_test_path <path> <base> <real home> — 시험 폴더 안이고 운영 자리 밖
  local p=${1:-} b=${2:-} h=${3:-} prod
  plain_abs "$p" && is_inside "$p" "$b" || return 1
  for prod in "$h/.config/rcm" "$h/.local/share/rcm" "$h/Library/LaunchAgents" "$h/Library/Logs/rcm"; do
    is_inside "$p" "$prod" && return 1
  done
  return 0
}

is_test_label() { # is_test_label <label>
  local l=${1:-} lower rest
  lower=$(printf '%s' "$l" | tr '[:upper:]' '[:lower:]')
  case "$lower" in "$PROD_LABEL_PREFIX" | "$PROD_LABEL_PREFIX".*) return 1 ;; esac
  case "$l" in "$LABEL_PREFIX"*) ;; *) return 1 ;; esac
  rest=${l#"$LABEL_PREFIX"}
  case "$rest" in "" | *[!a-z0-9]*) return 1 ;; esac
  return 0
}

# 실기 규칙 1: server.toml 의 port · advertise · data_dir · bind · public_url 과 알림 훅 0
check_server_toml() { # check_server_toml <file> <port> <data_dir> <public_url> <base> <real home>
  local f=$1 port=$2 data=$3 pub=$4 base=$5 home=$6 got v
  got=$("$PY" -I - "$f" 2>/dev/null <<'EOF'
import sys, tomllib
with open(sys.argv[1], "rb") as fh:
    d = tomllib.load(fh)
s = d.get("server", {})
# 형까지 본다: advertise = "false"(문자열)나 port = "8851" 은 시험 값이 아니다
WANT = {"port": int, "advertise": bool}
def show(k, v):
    if v is None:
        return "<missing>"
    if type(v) is not WANT.get(k, str):
        return f"<{type(v).__name__}>"
    return str(v).lower() if isinstance(v, bool) else str(v)
for k in ("port", "advertise", "data_dir", "bind", "public_url"):
    print(f"{k}={show(k, s.get(k))}")
print(f"notify={len(d.get('notify') or [])}")
print(f"include={len(d.get('include') or [])}")
EOF
  ) || {
    echo "cannot read $f as TOML"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^port=//p')
  { [ "$v" = "$port" ] && is_test_port "$v"; } || {
    echo "server.toml port is $v, not the test port $port"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^advertise=//p')
  [ "$v" = false ] || {
    echo "server.toml advertise is $v, not false"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^data_dir=//p')
  { [ "$v" = "$data" ] && is_test_path "$v" "$base" "$home"; } || {
    echo "server.toml data_dir is $v, not the test data_dir $data"
    return 1
  }
  if is_inside "$v" /tmp || is_inside "$v" /private/tmp; then
    echo "server.toml data_dir $v is under /tmp"
    return 1
  fi
  v=$(printf '%s\n' "$got" | sed -n 's/^bind=//p')
  [ "$v" = 127.0.0.1 ] || {
    echo "server.toml bind is $v, not 127.0.0.1"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^public_url=//p')
  [ "$v" = "$pub" ] || {
    echo "server.toml public_url is $v, not $pub"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^notify=//p')
  [ "$v" = 0 ] || {
    echo "server.toml has $v notify hook(s); this harness runs none"
    return 1
  }
  # include 로 들인 파일은 이 검사가 읽지 않는다 — 알림 훅이 거기서 올 수 있다
  v=$(printf '%s\n' "$got" | sed -n 's/^include=//p')
  [ "$v" = 0 ] || {
    echo "server.toml has $v include(s); this harness reads only its own file"
    return 1
  }
  return 0
}

# 시험 폴더: ~/.local/share/rcm-devtest-m5w-<이름>, 아직 없고 /tmp 밖이다(test-server.md)
check_new_base() { # check_new_base <base> <real home> — 틀리면 까닭 한 줄과 1
  local b=${1:-} h=${2:-}
  is_test_base "$b" "$h" || {
    echo "base $b is not ~/.local/share/$TEST_PREFIX<name>"
    return 1
  }
  [ ! -e "$b" ] || {
    echo "$b exists — pick a new name with M5W_NAME (this harness never reuses or removes a folder)"
    return 1
  }
  if is_inside "$b" /tmp || is_inside "$b" /private/tmp; then
    echo "base $b is under /tmp"
    return 1
  fi
  return 0
}

proc_start() { LC_ALL=C TZ=UTC ps -o lstart= -p "${1:-0}" 2>/dev/null | sed 's/^ *//;s/ *$//' || true; }

proc_gone() { # ps 에 없거나 좀비
  local st
  st=$(ps -o stat= -p "${1:-0}" 2>/dev/null | tr -d ' ' || true)
  [ -z "$st" ] && return 0
  case "$st" in Z*) return 0 ;; esac
  return 1
}

is_ours() { # is_ours <pid> <recorded start>
  local pid=${1:-} rec=${2:-}
  case "$pid" in "" | *[!0-9]*) return 1 ;; esac
  [ "$pid" -gt 1 ] && [ "$pid" != "$$" ] && [ -n "$rec" ] || return 1
  proc_gone "$pid" && return 1
  [ "$(proc_start "$pid")" = "$rec" ]
}

# ── 도우미(파이썬) — 실행 때 시험 폴더에 쓴다 ───────────────────────────────────

write_helper() { # write_helper <dir> → <dir>/m5w_helper.py
  mkdir -p "$1"
  cat >"$1/m5w_helper.py" <<'EOF'
"""M5w 실기 하네스(scripts/acceptance/m5w_live.sh)의 도우미. 실행마다 시험 폴더에 쓴다.

표준 라이브러리와 이 체크아웃의 remote_ci_monitor 만 쓴다. 비밀(코드 · 토큰 · pair_secret · 기기
비밀)은 읽기만 하고 찍지 않는다. 찍는 것은 `키=값` 의 수 · 상태 낱말 · knock id 앞 6자다."""

from __future__ import annotations

import json
import os
import re
import secrets
import signal
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("M5W_ROOT", "."))
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CODE_RE = re.compile(r"^code: ([A-Z2-7]{5}-[A-Z2-7]{5})  ", re.M)
SHORT_RE = re.compile(r" · ([0-9a-f]{6})$", re.M)
SECRET_RE = re.compile(r"^([0-9a-f]{32}):([0-9a-f]{64})$")


def token_of(path: str) -> str:
    return Path(path).read_text(encoding="utf-8").strip()


def call(url: str, tokfile: str, method: str, path: str, body: object = None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + token_of(tokfile))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with OPENER.open(req, timeout=15) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw) if raw else None
        except ValueError:
            return e.code, None
    except (OSError, ValueError):
        return 0, None


def screen(path: str) -> tuple[str | None, str | None]:
    """기기 화면(stdout 파일)의 표지와 코드. 코드는 돌려주기만 하고 찍지 않는다."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None, None
    c = CODE_RE.search(text)
    s = SHORT_RE.search(text)
    return (s.group(1) if s else None), (c.group(1) if c else None)


def rows(url: str, tokfile: str) -> list[dict]:
    status, doc = call(url, tokfile, "GET", "/pair/nearby")
    if status != 200 or not isinstance(doc, dict):
        return []
    return list(doc.get("devices") or [])


def cmd_connect(url, tokfile, screen_file, kind, name, wait="30"):
    """그 기기 화면의 표지가 목록에 나오면 그 줄에 창을 연다(웹의 「연결」 과 같은 요청)."""
    t0 = time.monotonic()
    short = code = None
    row = None
    while time.monotonic() - t0 < float(wait):
        short, code = screen(screen_file)
        if short and code:
            row = next((r for r in rows(url, tokfile) if r.get("short") == short), None)
            if row is not None:
                break
        time.sleep(0.2)
    if row is None:
        print(f"connect=no-row short={short or '-'} code={'present' if code else 'missing'}")
        return 0
    body = {"kind": kind, "knock_id": row["id"], "code": code, "name": name}
    if kind == "worker":
        body["pool"] = "default"
    status, doc = call(url, tokfile, "POST", "/pair", body)
    wid = doc.get("id") if isinstance(doc, dict) else None
    err = doc.get("code") if isinstance(doc, dict) and status != 201 else None
    print(f"connect=status-{status} short={short} via={','.join(row.get('via') or [])} "
          f"window={wid or '-'} error={err or '-'} seconds={time.monotonic() - t0:.2f}")
    return 0


def cmd_window(url, tokfile, wid):
    status, doc = call(url, tokfile, "GET", "/pair")
    if status != 200:
        print(f"window=http-{status}")
        return 0
    w = next((w for w in doc.get("windows") or [] if w.get("id") == wid), None)
    if w is None:
        print("window=gone")
    else:
        print(f"window={w.get('state')} reason={w.get('reason') or '-'} kind={w.get('kind')}")
    return 0


def cmd_waitrow(url, tokfile, short, via, seconds):
    """표지가 `short` 인 줄이 `via` 를 가질 때까지 0.1초마다 읽는다."""
    t0 = time.monotonic()
    while True:
        row = next((r for r in rows(url, tokfile) if r.get("short") == short), None)
        if row is not None and via in (row.get("via") or []):
            print(f"seen=1 seconds={time.monotonic() - t0:.2f} via={','.join(row['via'])}")
            return 0
        if time.monotonic() - t0 >= float(seconds):
            got = ",".join(row.get("via") or []) if row else "-"
            print(f"seen=0 seconds={time.monotonic() - t0:.2f} via={got}")
            return 0
        time.sleep(0.1)


def cmd_screen(screen_file):
    short, code = screen(screen_file)
    print(f"short={short or '-'} code={'present' if code else 'missing'}")
    return 0


def cmd_tomlinfo(path):
    p = Path(path)
    try:
        mode = oct(p.stat().st_mode & 0o777)
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"read=failed {type(e).__name__}")
        return 0
    ps = str(doc.get("pair_secret") or "")
    print(f"mode={mode} server={doc.get('server', '-')} name={doc.get('name', '-')} "
          f"pool={doc.get('pool', '-')} token={'present' if doc.get('token') else 'missing'} "
          f"pair_secret={'ok' if SECRET_RE.match(ps) else 'bad'}")
    return 0


def cmd_machines(url, tokfile, name, seconds):
    t0 = time.monotonic()
    while True:
        status, doc = call(url, tokfile, "GET", "/api/machines")
        names = []
        if status == 200 and isinstance(doc, dict):
            for m in doc.get("machines") or []:
                names += [str(m.get("id") or ""), str(m.get("name") or "")]
        if name in names:
            print(f"listed=1 seconds={time.monotonic() - t0:.2f}")
            return 0
        if time.monotonic() - t0 >= float(seconds):
            print(f"listed=0 status={status} count={len(names)}")
            return 0
        time.sleep(0.5)


def cmd_announce(d):
    """하네스 알림기(실기 규칙 4): 새 기기 비밀의 knock id 로 `_rcm-knock._tcp` 를 알리고, `quit`
    파일이 생기거나 TERM 이 오면 goodbye 를 보내고 끝난다. 어떤 서버에도 신청하지 않는다."""
    from remote_ci_monitor import __version__
    from remote_ci_monitor.core.knock import knock_id_of
    from remote_ci_monitor.mdns import KnockResponder

    out = Path(d)
    kid = knock_id_of(secrets.token_hex(32))
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *a: stop.update(now=True))
    r = KnockResponder(
        kid,
        host_name="m5w-announcer",
        os_name="macos" if sys.platform == "darwin" else "linux",
        version=__version__.split("+")[0][:32],
        role="worker",
    )
    ok = r.start()
    (out / "id").write_text(kid + "\n", encoding="utf-8")
    (out / "started").write_text(
        ("ok" if ok else f"failed {r.error}") + f" first_send={r.first_send_error or 'ok'}\n",
        encoding="utf-8",
    )
    t0 = time.monotonic()
    while not stop["now"] and not (out / "quit").exists() and time.monotonic() - t0 < 600:
        time.sleep(0.1)
    if ok:
        r.stop()  # goodbye(같은 PTR · TXT, TTL 0)
    (out / "stopped").write_text("goodbye\n" if ok else "never-started\n", encoding="utf-8")
    return 0


def cmd_search(url, tokfile):
    status, doc = call(url, tokfile, "POST", "/pair/nearby/search", {})
    if status != 202:
        print(f"search=http-{status}")
        return 0
    t0 = time.monotonic()
    s = None
    while time.monotonic() - t0 < 30:
        st, doc = call(url, tokfile, "GET", "/pair/nearby")
        s = (doc or {}).get("search") if st == 200 and isinstance(doc, dict) else None
        if isinstance(s, dict) and not s.get("running"):
            break
        time.sleep(0.2)
    s = s or {}
    print(f"search=done ok={s.get('ok')} error={s.get('error') or '-'} found={s.get('found')}")
    return 0


NEARBY_READY = "!!document.querySelector('[data-nearby-search]')"
PAGE_READY = "document.readyState === 'complete' && !!document.querySelector('#tok-btn')"


def _quiet(c, js):
    try:
        r = c.call("Runtime.evaluate", {"expression": js, "returnByValue": True})
    except Exception:  # noqa: BLE001
        return None
    if "exceptionDetails" in r:
        return None
    return r.get("result", {}).get("value")


def cmd_web(url, tokfile, announced_id_file, machine, d):
    """CDP Chrome(진짜 HOME): 근처 기기 탭의 「검색」 → 알림기 줄이 mDNS 로 보이는 시간(LF108),
    머신 표의 tr[data-machine](LF21). 사실을 `키=값` 줄로."""
    facts: dict[str, object] = {}
    tok = token_of(tokfile)
    kid = Path(announced_id_file).read_text(encoding="utf-8").strip()
    sys.path.insert(0, str(ROOT / "tests"))
    try:
        import test_web_browser as wb
    except Exception as e:  # noqa: BLE001
        print(f"web=unavailable-{type(e).__name__}")
        return 0
    if wb.CHROME is None:
        print("web=no-chrome")
        return 0
    try:
        with wb.Chrome(Path(d) / "chrome", window="1280,900") as c:
            (Path(d) / "chrome.pid").write_text(f"{c.proc.pid}\n", encoding="utf-8")
            c.viewport(1280, 900, mobile=False)
            c.open(f"{url}/?lang=en", ready_js=PAGE_READY, timeout=40)
            _quiet(c, "localStorage.setItem('rcm.token', " + json.dumps(tok) + "), true")
            # 다른 쿼리로 새로 읽는다 — 해시만 바꾸면 페이지가 토큰을 다시 읽지 않는다
            c.open(f"{url}/?lang=en&tab=1#/nearby", ready_js=NEARBY_READY, timeout=40)
            row_js = (
                "(() => { const r = document.querySelector("
                + json.dumps(f'[data-knock="{kid}"]')
                + "); if (!r) return null; "
                "const v = r.querySelector('[data-fact=\"via\"]'); "
                "return v ? v.textContent : ''; })()"
            )
            _quiet(c, "document.querySelector('[data-nearby-search]').click(), true")
            t0 = time.monotonic()
            via = None
            while time.monotonic() - t0 < 15:
                via = _quiet(c, row_js)
                if via and "mDNS" in via:
                    break
                time.sleep(0.05)
            secs = time.monotonic() - t0
            facts["row_seen"] = int(bool(via and "mDNS" in via))
            facts["row_seconds"] = f"{secs:.2f}"
            facts["row_via"] = (via or "-").replace(" ", "_")
            line = _quiet(
                c,
                "(() => { const e = document.querySelector('[data-nearby-status-line]'); "
                "return e ? e.dataset.state + ':' + e.textContent : ''; })()",
            )
            facts["status_line"] = "_".join(str(line or "-").split())
            facts["rows"] = _quiet(c, "document.querySelectorAll('[data-knock]').length")
            facts["nearby_errors"] = len(c.page_errors())
            c.open(f"{url}/?lang=en&tab=2", ready_js=PAGE_READY, timeout=40)
            msel = f'#machines tr[data-machine="{machine}"]'
            t1 = time.monotonic()
            seen = None
            while time.monotonic() - t1 < 30 and not seen:
                seen = _quiet(c, f"document.querySelector('{msel}') !== null")
                time.sleep(0.2)
            facts["machine_row"] = int(bool(seen))
            facts["home_errors"] = len(c.page_errors())
        facts["web"] = "ok"
    except Exception as e:  # noqa: BLE001 — 글에서 토큰을 빼고 한 낱말로
        why = " ".join(str(e).replace(tok, "<token>").split())[:200].replace(" ", "_")
        facts["web"] = f"failed-{type(e).__name__}:{why}"
    for k, v in facts.items():
        print(f"{k}={v}")
    return 0


def cmd_scan(out_dir, *secret_sources):
    """out/ 의 모든 파일에서 토큰 · pair_secret(과 그 키) · 기기 화면의 코드(하이픈 · 뺀 꼴, 대소문자)를
    찾는다. 비밀 원문은 찍지 않고 수만 찍는다. 읽을 비밀이 하나도 없으면 모른다(needles=0)."""
    needles: list[bytes] = []
    for src in secret_sources:
        p = Path(src)
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        if p.suffix == ".toml":
            doc = tomllib.loads(text)
            for k in ("token", "pair_secret"):
                v = str(doc.get(k) or "")
                if v:
                    needles.append(v.encode())
                    if ":" in v:
                        needles.append(v.split(":", 1)[1].encode())
        elif p.suffix == ".screen":
            _, code = screen(src)
            if code:
                flat = code.replace("-", "")
                for f in (code, flat):
                    needles += [f.encode(), f.lower().encode()]
        elif text.strip():
            needles.append(text.strip().encode())
    hits = files = 0
    for f in sorted(Path(out_dir).rglob("*")):
        if not f.is_file():
            continue
        files += 1
        data = f.read_bytes()
        if any(n in data for n in needles):
            hits += 1
            print(f"hit={f.name}")
    print(f"needles={len(needles)} files={files} hits={hits}")
    return 0


COMMANDS = {
    "connect": cmd_connect,
    "window": cmd_window,
    "waitrow": cmd_waitrow,
    "screen": cmd_screen,
    "tomlinfo": cmd_tomlinfo,
    "machines": cmd_machines,
    "announce": cmd_announce,
    "search": cmd_search,
    "web": cmd_web,
    "scan": cmd_scan,
}

if __name__ == "__main__":
    fn = COMMANDS.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if fn is None:
        print(f"unknown command; one of {', '.join(sorted(COMMANDS))}", file=sys.stderr)
        sys.exit(2)
    sys.exit(fn(*sys.argv[2:]))
EOF
}

# ── 기록 · 판정 ──────────────────────────────────────────────────────────────

log() {
  printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*" | sed "s|${REAL_HOME:-/nonexistent}|<HOME>|g" |
    tee -a "$OUT/timeline.txt" >&2 || true
}

verdict() { # verdict <id> <PASS|FAIL|UNKNOWN> <text>
  local word=${2:-} text=${3:-}
  case "$word" in PASS | FAIL | UNKNOWN) ;; *)
    text="no verdict word (${word:-empty})"
    word=UNKNOWN
    ;;
  esac
  printf '%-9s %-7s %s\n' "$1" "$word" "$text" | sed "s|${REAL_HOME:-/nonexistent}|<HOME>|g" |
    tee -a "$OUT/summary.txt"
}

judge() { # judge <id> <PASS 글> — BAD · UNK 를 읽고 비운다
  if [ -n "$BAD" ]; then
    verdict "$1" FAIL "${BAD# ; }"
  elif [ -n "$UNK" ]; then
    verdict "$1" UNKNOWN "${UNK# ; }"
  else
    verdict "$1" PASS "$2"
  fi
  BAD=""
  UNK=""
}
bad() { BAD="$BAD ; $*"; }
unk() { UNK="$UNK ; $*"; }

word_of() { awk -v i="$1" '$1 == i { w = $2 } END { print w }' "$OUT/summary.txt"; }

fill_missing() { # 판정 줄이 없는 ID 에 UNKNOWN
  local id
  for id in $(steps_table | cut -d '|' -f1); do
    [ -n "$(word_of "$id")" ] && continue
    verdict "$id" UNKNOWN "not reached — $1 (see timeline.txt)"
  done
}

summary_rc() {
  awk '$2 == "FAIL" { f = 1 } $2 == "UNKNOWN" { u = 1 } NF { n = 1 }
    END { print (f ? 1 : (u || !n ? 3 : 0)) }' "$1" 2>/dev/null || echo 3
}

kv() { printf '%s\n' "$2" | tr ' ' '\n' | sed -n "s/^$1=//p" | sed -n 1p; }

h() { # 도우미 한 번 — 죽어도 하네스는 가고, 그 단계는 빈 사실로 UNKNOWN 이 된다
  local rc=0
  "$PY" -I "$H" "$@" || rc=$?
  [ "$rc" = 0 ] || printf 'm5w_live: helper %s exited %s\n' "${1:-?}" "$rc" >&2
  return 0
}

# ── 프로세스 ────────────────────────────────────────────────────────────────

role_env() { # role_env <coord|worker|client|d78|announce|web> — 자식 셸 안에서만
  local r
  case "$1" in
    coord | announce) r="$B/home" ;;
    worker) r="$WH" ;;
    client) r="$CH" ;;
    d78) r="$DH" ;;
    web)
      export HOME="$REAL_HOME"
      return 0
      ;;
    *) exit 2 ;;
  esac
  export HOME="$r" XDG_CONFIG_HOME="$r/xdg/config" XDG_DATA_HOME="$r/xdg/data"
  export XDG_STATE_HOME="$r/xdg/state" XDG_CACHE_HOME="$r/xdg/cache"
}

spawn() { # spawn <이름> <stdout> <stderr> <역할> <명령…> → SPAWNED(pid), run/procs.tsv 에 기록
  local name=$1 o=$2 e=$3 role=$4
  shift 4
  (
    role_env "$role"
    exec "$@"
  ) >"$o" 2>"$e" </dev/null &
  SPAWNED=$!
  printf '%s\t%s\t%s\n' "$name" "$SPAWNED" "$(proc_start "$SPAWNED")" >>"$RUN/procs.tsv"
}

recorded_start() { awk -F '\t' -v p="$1" '$2 == p { s = $3 } END { print s }' "$RUN/procs.tsv" 2>/dev/null || true; }

alive() { is_ours "${1:-}" "$(recorded_start "${1:-}")"; }

wait_exit() { # wait_exit <pid> <seconds> → EXIT_RC(none 이면 아직 돈다)
  local pid=$1 i
  EXIT_RC=none
  for i in $(seq 1 $(($2 * 5))); do
    if proc_gone "$pid"; then
      EXIT_RC=0
      wait "$pid" 2>/dev/null || EXIT_RC=$?
      return 0
    fi
    sleep 0.2
  done
  return 1
}

stop_proc() { # stop_proc <pid> [TERM|INT] — 기록한 그 프로세스에만, 10초 뒤 KILL, 거둔 종료 코드는 STOP_RC
  local pid=${1:-} sig=${2:-TERM} rec i
  STOP_RC=none
  [ -n "$pid" ] || return 0
  rec=$(recorded_start "$pid")
  if is_ours "$pid" "$rec"; then
    kill "-$sig" "$pid" 2>/dev/null || true
    for i in $(seq 1 50); do
      proc_gone "$pid" && break
      sleep 0.2
    done
    if is_ours "$pid" "$rec"; then kill -KILL "$pid" 2>/dev/null || true; fi
  fi
  STOP_RC=0
  wait "$pid" 2>/dev/null || STOP_RC=$?
}

# 명령줄에 `--user-data-dir=<profile>` 이 낱말 하나로 든 pid. tests/test_web_browser.py 의 Chrome 은
# `--user-data-dir={profile}` 로 띄우고, 도우미의 profile 은 "$RUN/web/chrome" 이다. 그 폴더 이름에는
# 실행마다 새 이름이 들어 있어 다른 실행 · 사용자의 Chrome 과 섞이지 않는다. Chrome 이 띄운 도우미
# 프로세스(렌더러 등)도 같은 낱말을 물려받는다.
chrome_pids() { # chrome_pids <profile>
  [ -n "${1:-}" ] || return 0
  ps -A -ww -o pid=,command= 2>/dev/null | WANT="--user-data-dir=$1" awk '
    { for (i = 2; i <= NF; i++) if ($i == ENVIRON["WANT"]) { print $1; next } }' || true
}

stop_chrome() { # 웹 도우미가 남긴 Chrome — 도우미가 적은 pid 와 이 실행의 프로필 폴더를 쓰는 프로세스
  local pid
  # chrome.pid 는 CDP 가 붙은 뒤에야 생긴다. 그 전에 도우미가 죽었으면 프로필 폴더로만 찾는다
  for pid in $(tr -d ' ' <"$RUN/web/chrome.pid" 2>/dev/null || true) $(chrome_pids "$RUN/web/chrome"); do
    case "$pid" in "" | *[!0-9]*) continue ;; esac
    proc_gone "$pid" && continue
    case " $(ps -ww -o command= -p "$pid" 2>/dev/null || true) " in
      *" --user-data-dir=$RUN/web/chrome "*) ;;
      *) continue ;;
    esac
    [ -n "$(recorded_start "$pid")" ] ||
      printf '%s\t%s\t%s\n' chrome "$pid" "$(proc_start "$pid")" >>"$RUN/procs.tsv"
    stop_proc "$pid"
  done
}

stop_all() {
  local p
  [ -n "${RUN:-}" ] && [ -d "$RUN" ] || return 0
  [ -d "$RUN/web" ] && stop_chrome
  [ -d "$RUN/announce" ] && : >"$RUN/announce/quit" 2>/dev/null || true
  if [ -s "$RUN/procs.tsv" ]; then
    for p in $(cut -f2 "$RUN/procs.tsv"); do stop_proc "$p"; done
  fi
}

leftovers() {
  local n=0 p
  for p in $(cut -f2 "$RUN/procs.tsv" 2>/dev/null); do
    if alive "$p"; then n=$((n + 1)); fi
  done
  echo "$n"
}

wait_http() { # wait_http <seconds>
  local i code
  for i in $(seq 1 $(($1 * 5))); do
    code=$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' "$URL/api/health" 2>/dev/null || true)
    case "$code" in 2?? | 5??) return 0 ;; esac
    sleep 0.2
  done
  return 1
}

wait_text() { # wait_text <file> <text> <seconds>
  local i t
  [ -n "$2" ] || return 1
  for i in $(seq 1 $(($3 * 5))); do
    t=$(cat "$1" 2>/dev/null || true)
    if grep -qF -- "$2" <<<"$t"; then return 0; fi
    sleep 0.2
  done
  return 1
}

start_server() { # start_server <이름>
  spawn "$1" "$OUT/$1.log" "$OUT/$1.err" coord "$RCM" serve --config "$CONF"
  S_PID=$SPAWNED
  wait_http 30
}

# 기기 하나를 띄운다(실기 규칙 2 · 3: 시험 HOME · --config · --server 직접 신청)
start_device() { # start_device <이름> <역할> <role> <config> [setup 인자…] → D_PID
  local name=$1 who=$2 role=$3 cfg=$4
  shift 4
  spawn "$name" "$RUN/$name.screen" "$OUT/$name.err" "$who" \
    "$RCM" setup --role "$role" --knock --server "$URL" --config "$cfg" --yes "$@"
  D_PID=$SPAWNED
}

# ── 단계 ────────────────────────────────────────────────────────────────────

step_lf22() {
  local cfg="$CH/cfg/client.toml" got info rc
  log "LF22: rcm setup --role client --knock --server $URL (HOME=<base>/chome)"
  start_device lf22-device client client "$cfg"
  got=$(h connect "$URL" "$ATOK" "$RUN/lf22-device.screen" client "$CNAME" 30)
  log "LF22: $got"
  case "$(kv connect "$got")" in status-201) ;; *) bad "the admin could not open a client window: $got" ;; esac
  [ "$(kv via "$got")" = direct ] || unk "the row's via was '$(kv via "$got")', not direct"
  if wait_exit "$D_PID" 40; then
    [ "$EXIT_RC" = 0 ] || bad "setup exited $EXIT_RC: $(tail -1 "$OUT/lf22-device.err")"
  else
    bad "setup still waiting 40 s after the window opened"
  fi
  if grep -q 'Traceback' "$OUT/lf22-device.err"; then bad "setup printed a traceback"; fi
  info=$(h tomlinfo "$cfg")
  [ "$(kv mode "$info")" = 0o600 ] || bad "client.toml mode is $(kv mode "$info")"
  [ "$(kv server "$info")" = "$URL" ] || bad "client.toml server is $(kv server "$info")"
  [ "$(kv token "$info")" = present ] || bad "client.toml has no token"
  [ "$(kv pair_secret "$info")" = ok ] || bad "client.toml pair_secret is not <hex32>:<hex64>"
  rc=0
  (role_env client && RCM_SERVER="$URL" exec "$RCM" check --no-follow --client-config "$cfg") \
    >"$OUT/lf22-check.out" 2>"$OUT/lf22-check.err" </dev/null || rc=$?
  [ "$rc" = 0 ] || bad "rcm check exited $rc: $(tail -1 "$OUT/lf22-check.err")"
  judge LF22 "setup exit 0 · client.toml 0600 with server, token and a well-formed pair_secret · rcm check exit 0"
}

step_lf21() {
  local cfg="$WH/cfg/worker.toml" got info rc
  log "LF21: rcm setup --role worker --knock --server $URL (HOME=<base>/whome)"
  start_device lf21-device worker worker "$cfg" --label "$LABEL"
  got=$(h connect "$URL" "$ATOK" "$RUN/lf21-device.screen" worker "$WNAME" 30)
  log "LF21: $got"
  case "$(kv connect "$got")" in status-201) ;; *) bad "the admin could not open a worker window: $got" ;; esac
  if wait_exit "$D_PID" 40; then
    [ "$EXIT_RC" = 0 ] || bad "setup exited $EXIT_RC: $(tail -1 "$OUT/lf21-device.err")"
  else
    bad "setup still waiting 40 s after the window opened"
  fi
  if grep -q 'Traceback' "$OUT/lf21-device.err"; then bad "setup printed a traceback"; fi
  grep -qF "paired with $URL as '$WNAME' · pool default · " "$OUT/lf21-device.err" ||
    bad "setup stderr has no 'paired with $URL as '$WNAME' · pool default' line"
  info=$(h tomlinfo "$cfg")
  [ "$(kv mode "$info")" = 0o600 ] || bad "worker.toml mode is $(kv mode "$info")"
  [ "$(kv name "$info")" = "$WNAME" ] || bad "worker.toml name is $(kv name "$info")"
  [ "$(kv pool "$info")" = default ] || bad "worker.toml pool is $(kv pool "$info")"
  [ "$(kv token "$info")" = present ] || bad "worker.toml has no token"
  [ "$(kv pair_secret "$info")" = ok ] || bad "worker.toml pair_secret is not <hex32>:<hex64>"
  rc=0
  (role_env worker && exec "$RCM" worker --check --no-follow --config "$cfg") \
    >"$OUT/lf21-check.out" 2>"$OUT/lf21-check.err" </dev/null || rc=$?
  [ "$rc" = 0 ] || bad "rcm worker --check exited $rc: $(tail -1 "$OUT/lf21-check.err")"
  log "LF21: rcm worker --config <base>/whome/cfg/worker.toml"
  spawn worker "$OUT/worker.log" "$OUT/worker.err" worker "$RCM" worker --no-follow --config "$cfg"
  W_PID=$SPAWNED
  got=$(h machines "$URL" "$ATOK" "$WNAME" 40)
  [ "$(kv listed "$got")" = 1 ] || bad "/api/machines does not list $WNAME after 40 s: $got"
  LF21_FACTS="setup exit 0 · worker.toml 0600 (name, pool default, token, pair_secret) · rcm worker --check exit 0 · /api/machines lists $WNAME"
  # 웹 「머신」 의 tr[data-machine] 은 LF108 의 Chrome 이 함께 본다(step_web)
}

step_web() { # LF108 과 LF21 의 웹 칸
  local got sec gone api api_row
  mkdir -p "$RUN/announce" "$RUN/web"
  log "LF108: harness announcer (KnockResponder, a new test knock id) on _rcm-knock._tcp"
  spawn announcer "$OUT/announcer.log" "$OUT/announcer.err" announce "$PY" -I "$H" announce "$RUN/announce"
  A_PID=$SPAWNED
  if ! wait_text "$RUN/announce/started" "first_send=" 15; then
    unk "the announcer did not start (out/announcer.err)"
    judge LF108 ""
    unk "the web check did not run"
    return 0
  fi
  log "LF108: announcer $(cat "$RUN/announce/started")"
  case "$(cat "$RUN/announce/started")" in ok*) ;; *) unk "announcer: $(cat "$RUN/announce/started")" ;; esac
  # Chrome 만 진짜 HOME 으로 돈다(test-server.md — 다른 HOME 의 headless Chrome 은 http 페이지를 못 연다)
  got=$(role_env web && h web "$URL" "$ATOK" "$RUN/announce/id" "$WNAME" "$RUN/web")
  printf '%s\n' "$got" >"$OUT/web-facts.txt"
  log "web: $(tr '\n' ' ' <<<"$got")"
  # 같은 알림을 admin 라우트로 한 번 더 — 화면이 못 그린 것인지 서버가 못 찾은 것인지 가른다(판정은 화면)
  api=$(h search "$URL" "$ATOK")
  api_row=$(h waitrow "$URL" "$ATOK" "$(cut -c1-6 "$RUN/announce/id")" mdns 1)
  log "LF108 (api cross-check): $api · $api_row"
  : >"$RUN/announce/quit"
  wait_exit "$A_PID" 15 || true
  gone=$(cat "$RUN/announce/stopped" 2>/dev/null || echo none)
  case "$(kv web "$got")" in
    ok)
      sec=$(kv row_seconds "$got")
      if [ "$(kv row_seen "$got")" = 1 ]; then
        awk -v s="$sec" -v b="$SEARCH_BOUND" 'BEGIN { exit !(s + 0 <= b + 0) }' ||
          bad "the row showed after $sec s, over $SEARCH_BOUND s"
      else
        bad "the announcer's row never showed as mDNS within 15 s (via '$(kv row_via "$got")')"
      fi
      [ "$(kv nearby_errors "$got")" = 0 ] || bad "page errors on the Nearby tab: $(kv nearby_errors "$got")"
      ;;
    *) unk "web: $(kv web "$got")" ;;
  esac
  [ "$gone" = goodbye ] || unk "the announcer did not report its goodbye ($gone)"
  judge LF108 "Search pressed on the Nearby tab → the announcer's row shown as mDNS after $(kv row_seconds "$got") s (bound $SEARCH_BOUND s) · page errors 0 · goodbye sent"
  # LF21 의 웹 칸
  if [ -n "${LF21_FACTS:-}" ]; then
    case "$(kv web "$got")" in
      ok)
        [ "$(kv machine_row "$got")" = 1 ] || bad "the web's machines table has no tr[data-machine=\"$WNAME\"]"
        [ "$(kv home_errors "$got")" = 0 ] || bad "page errors on the home page: $(kv home_errors "$got")"
        ;;
      *) unk "web: $(kv web "$got")" ;;
    esac
  fi
}

step_lf78() {
  local cfg="$DH/cfg/worker.toml" short got
  log "LF78: rcm setup --role worker --knock --server $URL (HOME=<base>/d78home), then SIGTERM the test server"
  start_device lf78-device d78 worker "$cfg" --label "${LABEL}x"
  if ! wait_text "$OUT/lf78-device.err" "waiting for a coordinator to connect this machine" 30; then
    bad "the device printed no waiting line (out/lf78-device.err)"
    judge LF78 ""
    return 0
  fi
  short=$(kv short "$(h screen "$RUN/lf78-device.screen")")
  got=$(h waitrow "$URL" "$ATOK" "$short" direct 10)
  [ "$(kv seen "$got")" = 1 ] || unk "the device's row was not listed before the restart: $got"
  log "LF78: SIGTERM server pid $S_PID"
  stop_proc "$S_PID" TERM
  sleep 3 # 기기가 서버 없이 몇 번 신청하게 둔다(연결 거부)
  alive "$D_PID" || bad "the device command ended while the server was down"
  start_server server2 || {
    bad "the test server did not come back (out/server2.log)"
    judge LF78 ""
    return 0
  }
  got=$(h waitrow "$URL" "$ATOK" "$short" direct 15)
  log "LF78: after restart $got"
  if [ "$(kv seen "$got")" = 1 ]; then
    awk -v s="$(kv seconds "$got")" -v b="$REKNOCK_BOUND" 'BEGIN { exit !(s + 0 <= b + 0) }' ||
      bad "the direct row came back after $(kv seconds "$got") s, over $REKNOCK_BOUND s"
  else
    bad "no via direct row within 15 s of the restart"
  fi
  alive "$D_PID" || bad "the device command ended after the restart"
  stop_proc "$D_PID" TERM
  # SIGTERM 은 Ctrl-C 와 같다(§4.5 끝, 종료 130)
  [ "$STOP_RC" = 130 ] || bad "the device exited $STOP_RC on SIGTERM, not 130"
  if grep -q 'Traceback' "$OUT/lf78-device.err"; then bad "the device printed a traceback"; fi
  [ ! -e "$cfg" ] || bad "the device wrote $cfg without a window"
  judge LF78 "the device kept waiting through the server's SIGTERM and restart · traceback 0 · its via direct row was back $(kv seconds "$got") s after the server answered (bound $REKNOCK_BOUND s) · nothing written"
}

step_scan() {
  local got
  got=$(h scan "$OUT" "$ATOK" "$WH/cfg/worker.toml" "$CH/cfg/client.toml" \
    "$RUN/lf21-device.screen" "$RUN/lf22-device.screen" "$RUN/lf78-device.screen")
  case "$(kv needles "$got")" in "" | 0) unk "no secret to look for (the configs and screens are missing)" ;; esac
  [ "$(kv hits "$got")" = 0 ] || bad "out/ holds a secret: $(grep '^hit=' <<<"$got" | tr '\n' ' ')"
  judge OUT-CLEAN "$(kv files "$got") files in out/ hold none of $(kv needles "$got") secret forms"
}

write_server_toml() {
  {
    printf '[server]\nbind = "127.0.0.1"\nport = %s\ndata_dir = "%s"\nadvertise = false\n' "$P" "$SRV"
    printf 'public_url = "%s"\nlanes = 0\nadmission = "always"\n' "$URL"
    printf 'worker_heartbeat_seconds = 2\nworker_timeout_seconds = 30\n'
    printf '\n[[presets]]\nname = "%s"\ndescription = "Fake preset: prints one step marker and exits 0"\n' "$PRESET"
    printf 'argv = ["sh", "-c", "echo ::rcm::step::hello; echo m5w-ok"]\ntimeout_seconds = 60\n'
  } >"$CONF"
}

on_exit() {
  local rc=$?
  trap - EXIT
  trap '' INT TERM
  stop_all
  if [ "${FINISHED:-0}" != 1 ] && [ "${PHASE:-pre}" = run ]; then
    case "$rc" in 2 | 130) ;; *)
      log "the harness stopped unexpectedly (exit $rc)"
      fill_missing "the harness stopped (exit $rc)" || true
      [ "$(summary_rc "$OUT/summary.txt")" = 1 ] && rc=1 || rc=3
      ;;
    esac
  fi
  [ -z "${B:-}" ] || echo "m5w_live: the test folder is kept: ${B/#$REAL_HOME/<HOME>} — remove it by that path once the evidence is read" >&2
  exit "$rc"
}

usage() {
  echo "usage: m5w_live.sh [--list]" >&2
  exit 2
}

src_of() { "$1" -I -c 'import os, remote_ci_monitor as m; print(os.path.realpath(m.__file__))' 2>/dev/null || true; }

pick_port() {
  local p
  for p in $(seq "$PORT_LO" "$PORT_HI"); do
    if port_free "$p"; then
      echo "$p"
      return 0
    fi
  done
  return 1
}

main() {
  local real_home=${HOME:-} rc want rpy name why
  case "${1:-}" in
    "") ;;
    --list)
      steps_table
      return 0
      ;;
    *) usage ;;
  esac
  case "$real_home" in /?*) ;; *) die "HOME must be an absolute path other than / ($real_home)" ;; esac
  [ -x "$PY" ] || die "no $PY — make the worktree's .venv first"
  [ -x "$RCM" ] || die "no $RCM — make the worktree's .venv first"
  want=$(cd "$M5W_ROOT/src/remote_ci_monitor" 2>/dev/null && pwd -P)/__init__.py
  [ "$(src_of "$PY")" = "$want" ] || die "$PY imports remote_ci_monitor from '$(src_of "$PY")', not this checkout's src/"
  rpy=$(sed -n '1s/^#![[:space:]]*\([^[:space:]]*\).*/\1/p' "$RCM")
  [ "$(src_of "$rpy")" = "$want" ] || die "$RCM runs remote_ci_monitor from '$(src_of "$rpy")', not this checkout's src/"

  if [ -n "${M5W_PORT:-}" ]; then
    P=$M5W_PORT
    is_test_port "$P" || die "M5W_PORT $P is not a test port ($PORT_LO-$PORT_HI)"
    port_free "$P" || die "port $P is in use (or could not be checked)"
  else
    P=$(pick_port) || die "no free port in $PORT_LO-$PORT_HI"
  fi
  RID=$("$PY" -I -c 'import secrets; print(secrets.token_hex(4))')
  name=${M5W_NAME:-live-$RID}
  B="$real_home/.local/share/$TEST_PREFIX$name"
  why=$(check_new_base "$B" "$real_home") || die "$why"
  LABEL="$LABEL_PREFIX$RID"
  is_test_label "$LABEL" || die "label $LABEL is not a test label"
  umask 077
  REAL_HOME=$real_home
  PHASE=pre
  FINISHED=0
  OUT="$B/out"
  RUN="$B/run"
  SRV="$B/srv"
  WH="$B/whome"
  CH="$B/chome"
  DH="$B/d78home"
  CONF="$B/server.toml"
  H="$B/bin/m5w_helper.py"
  URL="http://127.0.0.1:$P"
  ATOK="$RUN/tok/admin"
  mkdir -p "$(dirname "$B")"
  mkdir "$B" || die "cannot create $B"
  trap on_exit EXIT
  trap 'exit 130' INT TERM
  for d in "$B/home" "$WH" "$CH" "$DH"; do
    mkdir -p "$d/xdg/config" "$d/xdg/data" "$d/xdg/state" "$d/xdg/cache" "$d/cfg"
  done
  mkdir -p "$OUT" "$RUN/tok" "$SRV" "$B/bin"
  : >"$OUT/summary.txt"
  : >"$RUN/procs.tsv"
  BAD=""
  UNK=""
  write_helper "$B/bin"
  export M5W_ROOT
  for v in $(env | sed -n 's/^\(RCM_[A-Za-z0-9_]*\)=.*/\1/p'); do unset "$v"; done
  export HOME="$B/home" XDG_CONFIG_HOME="$B/home/xdg/config" XDG_DATA_HOME="$B/home/xdg/data"
  export XDG_STATE_HOME="$B/home/xdg/state" XDG_CACHE_HOME="$B/home/xdg/cache"
  cd "$B/home"
  env | grep -E '^(RCM_|XDG_|HOME=)' | sed "s|$REAL_HOME|<HOME>|g" | sort >"$OUT/env.txt" || true
  log "base <HOME>${B#"$REAL_HOME"} · server $P · $("$RCM" --version 2>/dev/null | tr -d '\n') · $(uname -sr)"

  write_server_toml
  why=$(check_server_toml "$CONF" "$P" "$SRV" "$URL" "$B" "$REAL_HOME") || die "server.toml: $why"
  # 시작 전 검사는 여기까지다. 이 뒤에 멈추면 종료 2 가 아니라 UNKNOWN 과 종료 3 이다
  PHASE=run
  start_server server || {
    log "the test server did not come up (out/server.log)"
    fill_missing "the test server did not come up"
    exit 3
  }
  (role_env coord && exec "$RCM" token --config "$CONF" add "$ANAME" --admin) 2>>"$OUT/token.err" |
    tail -1 >"$ATOK" || true
  [ -s "$ATOK" ] || {
    log "admin token failed (out/token.err)"
    fill_missing "admin token failed"
    exit 3
  }

  # LF21 이 먼저다 — 워커가 돌아야 client 의 rcm check 가 「capacity」 를 통과한다(서버는 lanes = 0)
  LF21_FACTS=""
  step_lf21
  BAD_KEEP=$BAD
  UNK_KEEP=$UNK
  BAD=""
  UNK=""
  step_web
  BAD="$BAD_KEEP$BAD"
  UNK="$UNK_KEEP$UNK"
  judge LF21 "${LF21_FACTS:-—} · the web's machines table has tr[data-machine=\"$WNAME\"]"
  step_lf22
  step_lf78

  stop_all
  rc=$(leftovers)
  # Chrome 은 도우미의 자식이라 procs.tsv 에 없을 수 있다 — 이 실행의 프로필 폴더로 따로 센다
  chrome_left=0
  for p in $(chrome_pids "$RUN/web/chrome"); do
    proc_gone "$p" || chrome_left=$((chrome_left + 1))
  done
  if [ "$rc" = 0 ] && [ "$chrome_left" = 0 ]; then
    verdict CLEANUP PASS "every process this harness started is gone · Chrome left 0"
  else
    verdict CLEANUP FAIL "$rc recorded process(es) and $chrome_left Chrome process(es) still running"
  fi
  step_scan
  fill_missing "an earlier step stopped"
  rc=$(summary_rc "$OUT/summary.txt")
  log "done · exit $rc · results in <base>/out/summary.txt"
  FINISHED=1
  return "$rc"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
