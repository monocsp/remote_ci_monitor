#!/usr/bin/env bash
# M5t-c 실기 — docs/m5tc-workplan.md §5 PR6 행 · §7 의 PI31 · PI32(완료 줄은 PI25, 문장은 §4.3 판정 표
# J2 · J4 · J6)를 진짜 `rcm serve` · `rcm pair` · `rcm setup --pair` · `rcm worker` 프로세스로 돌린다.
# pytest 가 부르지 않는다.
#
#   bash scripts/acceptance/m5tc_live.sh --list        # 단계 표(판정 ID → 확인하는 것)
#   bash scripts/acceptance/m5tc_live.sh --self-test   # rcm 없이 검출기(비밀 찾기 · 위장 서버 기록 · 중계)만, 약 6초
#   bash scripts/acceptance/m5tc_live.sh               # 전부(1분 남짓)
#   M5TC_PORT=8871 bash scripts/acceptance/m5tc_live.sh
#   M5TC_KEEP=all bash scripts/acceptance/m5tc_live.sh # 시험 폴더를 통째로 남긴다(DB · 설정 · 캡처 · 진짜
#                                                      # 시험 비밀까지 — 그 폴더를 레포에 넣지 않는다)
#   M5TC_BASE=~/.local/share/rcm-devtest-m5tc/<새 이름> bash scripts/acceptance/m5tc_live.sh  # 시험 폴더를 정한다
#                                                      # (그 자리의 새 폴더만 받는다)
#   M5TC_PY=<파이썬> bash scripts/acceptance/m5tc_live.sh # 도우미를 돌릴 파이썬(기본 .venv/bin/python)
#
# 시작 전 검사: .venv/bin/rcm(그 shebang 의 파이썬)과 도우미의 파이썬이 둘 다 이 체크아웃의
# src/remote_ci_monitor 를 들여오지 않으면 종료 2 로 멈춘다 — 다른 빌드를 시험하지 않는다.
#
# 무엇을 하나(순서대로):
#   PI31  시험 서버(lanes = 0 · advertise = false · public_url = 중계 URL)에서 rcm pair --worker 가 창을
#         연다 → 다른 HOME 의 일회용 워커가 화면의 코드 한 줄을 stdin 으로 받아 rcm setup --role worker
#         --pair 를 한다 → rcm worker → 기본 풀 가짜 프리셋 잡 → rcm wait 0 → (PI32) → rcm token revoke →
#         그 토큰의 워커 호출 401 · 워커 종료 0 → 모든 로그 · 교환 요청 캡처에서 코드 · 토큰 · pair_secret 0건.
#   PI32  짝지은 워커가 붙은 주소(중계)를 진짜 서버에서 위장 서버로 옮긴다. 중계를 잠깐 끊어(연결 거부)
#         워커가 「확인 전」으로 돌아간 것(J4 줄)을 본 뒤에 위장 서버로 잇는다 — 이미 확인된 연결로 토큰
#         요청이 위장 서버에 닿는 일을 하네스가 만들지 않게. 위장 서버는 다른 pair.key 로 형식이 맞는 hello
#         답을 낸다(J2). 그다음 위장 서버를 내리고 중계를 진짜 서버로 되돌려, 워커가 사람 손 없이 다시
#         붙는지 본다. 웹은 tests/test_web_browser.py 의 CDP Chrome 으로 토큰 입력 · SSE 큐 갱신을 본다.
#
# 위장 서버의 자리: 명세는 별칭 루프백 주소(127.0.0.2)를 말한다. macOS 는 lo0 별칭이 없으면 그 주소에
# bind 할 수 없고 별칭을 만들려면 sudo 가 필요하다. 이 하네스는 sudo 를 쓰지 않는다. 127.0.0.2 에 bind 가
# 되면 거기에, 안 되면 127.0.0.1 의 다른 포트에 위장 서버를 띄운다. 어느 쪽이든 워커가 부르는 주소는
# 중계 하나이고, 중계가 그 주소 뒤의 서버를 바꾼다 — 「같은 주소를 다른 머신이 잡았다」를 그대로 만든다.
#
# 지키는 것(.claude/skills/_shared/test-server.md · .claude/skills/live-verify/SKILL.md §1):
#   - 이 체크아웃의 .venv/bin/rcm 만 쓴다. 운영(8787 · 8788 · ~/.config/rcm · ~/.local/share/rcm ·
#     launchd com.remote-ci-monitor.* · 서비스 venv)은 건드리지 않는다. launchctl 을 부르지 않는다
#     (rcm setup 이 시험 라벨을 읽기 전용으로 조회하는 것은 rcm 의 몫이다).
#   - 시험 폴더는 새로 만든다: ~/.local/share/rcm-devtest-m5tc/live-<무작위>. 이미 있는 폴더는 받지
#     않는다. /tmp 아래는 거절한다. 포트는 8870~8899 에서 빈 것(M5TC_PORT 로 서버 포트를 줄 수 있다).
#   - rcm 명령은 역할마다 시험 폴더 안의 HOME 과 XDG 네 폴더로 돈다: 코디네이터 <시험>/home, 워커
#     <시험>/whome, 클라이언트 <시험>/chome. 셸의 RCM_* 는 모두 지운다. 서버는 bind 127.0.0.1 ·
#     advertise = false 이고 클라이언트 · 워커는 URL 을 명시한다. Chrome 만 진짜 HOME 으로 돈다(test-server.md).
#   - 신호는 이 하네스가 띄운 자식에게만 보낸다: 띄울 때 적은 pid 와 시작 시각(LC_ALL=C TZ=UTC ps -o
#     lstart=)이 지금도 같을 때만. 이름으로 찾지 않는다.
#   - 비밀(코드 · 토큰 · pair_secret)은 stdout 에 찍지 않는다. 코드는 rcm pair 의 화면 파일(run/pair.screen,
#     0600)에만 있고 셸 변수로 rcm setup 의 stdin 에 간다. 토큰은 0600 파일과 환경 변수로만 간다.
#     중계 · 위장 서버의 요청 캡처는 run/ 안 0600 이다. 하네스가 umask 077 로 돌아 셸 리다이렉트로
#     만드는 파일도 0600 이다.
#   - 끝나면(실패해도) 자기 프로세스를 모두 거두고, 이 실행이 만든 작업 폴더(run · srv · whome · chome ·
#     home · xdg · src · bin)를 지운다. 증거 out/ 는 남긴다(비밀 0건을 이 하네스가 확인한 폴더다:
#     PI31-g 가 프로세스를 거둔 뒤 out/ 전부를 읽고, 해시 목록까지 쓴 뒤 마지막 검사가 한 번 더 읽는다).
#     M5TC_KEEP=all 이면 아무것도 지우지 않고, M5TC_KEEP=none 이면 out/ 까지 지운다.
#
# 판정 줄(out/summary.txt): PASS · FAIL · UNKNOWN. 모르면 PASS 가 아니라 UNKNOWN 이다(PLAN.md 「fail-open
# 금지」). 앞 단계가 막혀 돌지 못한 판정도 UNKNOWN 줄을 받는다.
# 종료 코드: FAIL 이 하나라도 있으면 1, 시작 전 검사에서 멈추면 2(시험 폴더를 만들었으면 out/ 까지
# 지운다), UNKNOWN 이 하나라도 있으면 3(서버를 띄운 뒤 더 갈 수 없거나 하네스가 뜻하지 않게 멈춘
# 때도, FAIL 이 없으면 3), 모두 PASS 면 0. Ctrl-C · TERM 으로 멈추면 130 이다 — 판정이 끝나지 않은
# 실행이다. 정리하는 동안 받은 두 번째 Ctrl-C · TERM 은 무시하고 정리를 끝까지 한다.
set -euo pipefail

M5TC_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
RCM="$M5TC_ROOT/.venv/bin/rcm"
PY=${M5TC_PY:-$M5TC_ROOT/.venv/bin/python}
PROD_LABEL_PREFIX="com.remote-ci-monitor"
TEST_DIR_NAME="rcm-devtest-m5tc"
TEST_LABEL_PREFIX="com.example.rcm-m5tc-live-"
PORT_LO=8870
PORT_HI=8899
# 토큰 이름 — 사람 이름 · 호스트 이름이 아니다
WNAME="m5tc-w1"
CNAME="m5tc-client"
ANAME="m5tc-admin"
# 기본 풀의 가짜 프리셋 하나와 다른 풀의 것 하나 — 창이 「그 풀로 갈 프리셋 수」 1 을 찍어야 한다
PRESET="m5tc-ok"
OTHER_POOL="m5tc-elsewhere"
DEFAULT_PRESETS=1
# 시험 서버 값: heartbeat 2초(끊김을 빨리 알아챈다), worker_timeout 30초(하한 10, heartbeat 보다 커야 한다)
HB=2
T=30
PAIR_TTL=5

die() {
  echo "m5tc_live: $*" >&2
  exit 2
}

# ── 단계 표 ──────────────────────────────────────────────────────────────────
# 칸: 판정 ID|명세 행|확인하는 것. 판정 줄은 이 ID 로 하나씩 나온다
steps_table() {
  cat <<'EOF'
PI31-a|PI31 · PI25 (a)|rcm pair --worker 화면: 코드 한 줄 · kind · pool default · 이름 · 그 풀로 갈 프리셋 수 · 그 서버의 URL(public_url) · 만료 시각 · stderr 의 기다림 줄, 루프백이라 경고 0
PI31-b|PI31 · PI25 (b) 워커 쪽|rcm setup --role worker --pair(코드는 stdin 한 줄, 두 번째 승인 없음): 종료 0 · stdout 은 설정 · 서비스 파일 경로 · 「paired with … · pool default · 1 presets can come here · results go back …」 · worker.toml 0600 · server = 화면의 URL · name · pool · pair_secret 꼴
PI31-c|PI31 · PI25 (b) 코디네이터 쪽|rcm pair 종료 0 · 「paired: worker '<이름>' · pool default · host … · from 127.0.0.1 · at … local time」 · 「next: rcm machines … rcm token revoke <이름>」
PI31-d|PI31 · PI25 (c)|rcm token list 의 그 행에 paired from(host @ 127.0.0.1)
PI31-e|PI31|rcm worker 가 붙는다(/api/status idle) · 기본 풀 가짜 프리셋 잡 · rcm wait 0 · 잡 succeeded · worker = 짝지은 이름
PI32-a|PI32|주소 뒤가 위장 서버로 바뀐 뒤: 위장 서버 요청 기록이 모두 POST /pair/hello · Authorization 0 · 워커의 hello 가 둘 이상(되풀이)
PI32-b|PI32 · J2|워커가 종료하지 않는다(같은 pid · 시작 시각) · 워커 로그에 J2 문장(client.hello_sentence) · 상태 파일 failing · hello_bad_mac
PI32-c|PI32 · §4.6|rcm worker --check: 종료 1 · 「FAIL  server identity <J2 문장>」 · 토큰 쓰는 행은 skipped: server not verified
PI32-d|PI32 · §4.6|rcm doctor --role worker --json: 종료 1 · pairing.server_identity failing · reason hello_bad_mac · problems 에 J2 문장(역할 worker)
PI32-e|PI32|위장 서버를 내리고 주소를 되돌리면: 같은 워커 프로세스가 「server at … verified again」 · 다시 idle · 새 잡 succeeded(그 워커) · rcm wait 0
PI32-web|PI32|CDP Chrome(tests/test_web_browser.py): 390px 영어 · SSE 에서 토큰 입력 → 「ok · <이름>」 · 대화상자 닫힘 · localStorage · 다시 읽지 않고 새 잡 행이 나타남 · 오류 수집기 0, 1280px 한국어 폴링 화면도 오류 0
PI31-f|PI31|rcm token revoke 종료 0 · 그 토큰의 워커 호출(GET /worker/spec) 401 · 워커 로그에 J6 문장 · 워커 종료 0 · 상태 파일 token_rejected
PI31-g|PI31|교환 요청 캡처가 있고(POST /pair/exchange 1번 이상) 모든 로그 · 캡처 · 상태 파일 · 서버와 워커의 data_dir 에서 코드 · 토큰 · pair_secret(과 그 키) · 시험 admin · client 토큰 0건. 찾기 함수는 같은 실행에서 심은 대조군을 찾아야 한다
PI31|PI31|PI31-a~g 가 모두 PASS
PI32|PI32|PI32-a~e · PI32-web 이 모두 PASS
CLEANUP|하네스|띄운 프로세스가 모두 사라짐
EOF
}

# ── 순수 검사 함수 ────────────────────────────────────────────────────────────

# 시험 포트인가: 8790~8899 의 숫자. 8787(운영) · 8788(다른 세션의 dev 서버)은 그 밖이다
is_test_port() { # is_test_port <port>
  case "${1:-}" in "" | *[!0-9]*) return 1 ;; esac
  [ "${#1}" -le 5 ] || return 1
  [ "$1" -ge 8790 ] && [ "$1" -le 8899 ]
}

# 127.0.0.1:<port> 가 비었는가 — 누가 듣고 있거나 bind 가 안 되면 비지 않았다. 검사기가 돌지 못해도
# 「빔」을 찍지 않으므로 비지 않음이다
port_free() { # port_free <port>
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

# 절대 경로이고 `.` · `..` · 빈 조각이 없는가
plain_abs() { # plain_abs <path>
  case "${1:-}" in /*) ;; *) return 1 ;; esac
  case "$1/" in */../* | */./* | *//*) return 1 ;; esac
  return 0
}

# <path> 가 <root> 이거나 그 안인가 — 글자로 견준다(조각 경계를 지킨다)
is_inside() { # is_inside <path> <root>
  local p=${1%/} r=${2%/}
  [ -n "$r" ] || return 1
  [ "$p" = "$r" ] && return 0
  case "$p" in "$r"/*) return 0 ;; esac
  return 1
}

# 시험 폴더로 받을 수 있는가: <home>/.local/share/rcm-devtest-m5tc/<이름 한 단계>
is_test_base() { # is_test_base <base> <real home>
  local b=${1:-} h=${2:-} rest
  plain_abs "$b" || return 1
  plain_abs "$h" || return 1
  [ "$h" != / ] || return 1
  case "$b" in
    "$h/.local/share/$TEST_DIR_NAME/"?*) rest=${b#"$h/.local/share/$TEST_DIR_NAME/"} ;;
    *) return 1 ;;
  esac
  case "$rest" in */*) return 1 ;; esac
  return 0
}

# 시험 경로인가: 시험 폴더 안이고 진짜 홈의 운영 자리 안이 아니다
is_test_path() { # is_test_path <path> <base> <real home>
  local p=${1:-} b=${2:-} h=${3:-} prod
  plain_abs "$p" || return 1
  is_inside "$p" "$b" || return 1
  for prod in "$h/.config/rcm" "$h/.local/share/rcm" "$h/Library/LaunchAgents" \
    "$h/Library/Logs/rcm"; do
    is_inside "$p" "$prod" && return 1
  done
  return 0
}

# 시험 라벨인가: com.example.rcm-m5tc-live-<소문자 · 숫자>. 운영 접두사는 대소문자와 상관없이 먼저 거절
is_test_label() { # is_test_label <label>
  local l=${1:-} lower rest
  lower=$(printf '%s' "$l" | tr '[:upper:]' '[:lower:]')
  case "$lower" in "$PROD_LABEL_PREFIX" | "$PROD_LABEL_PREFIX".*) return 1 ;; esac
  case "$l" in "$TEST_LABEL_PREFIX"*) ;; *) return 1 ;; esac
  rest=${l#"$TEST_LABEL_PREFIX"}
  case "$rest" in "" | *[!a-z0-9]*) return 1 ;; esac
  return 0
}

# 서버를 띄우기 전 검사: server.toml 의 port · advertise · data_dir · bind · public_url 이 시험 값이고
# 알림 훅이 없다. 틀리면 무엇이 틀렸는지 한 줄을 찍고 1
check_server_toml() { # check_server_toml <file> <port> <data_dir> <public_url> <base> <real home>
  local f=$1 port=$2 data=$3 pub=$4 base=$5 home=$6 got v
  got=$("$PY" -I - "$f" 2>/dev/null <<'EOF'
import sys, tomllib
with open(sys.argv[1], "rb") as fh:
    d = tomllib.load(fh)
s = d.get("server", {})
def show(v):
    if v is None:
        return "<missing>"
    return str(v).lower() if isinstance(v, bool) else str(v)
for k in ("port", "advertise", "data_dir", "bind", "public_url", "lanes"):
    print(f"{k}={show(s.get(k))}")
print(f"notify={len(d.get('notify') or [])}")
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
  v=$(printf '%s\n' "$got" | sed -n 's/^bind=//p')
  [ "$v" = 127.0.0.1 ] || {
    echo "server.toml bind is $v, not 127.0.0.1"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^public_url=//p')
  [ "$v" = "$pub" ] || {
    echo "server.toml public_url is $v, not the relay $pub"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^notify=//p')
  [ "$v" = 0 ] || {
    echo "server.toml has $v notify hook(s); this harness runs none"
    return 1
  }
  return 0
}

# 프로세스 신원 — 시작 시각(LC_ALL=C TZ=UTC 로 고정한 ps 출력). 없으면 빈 글
proc_start() { # proc_start <pid>
  LC_ALL=C TZ=UTC ps -o lstart= -p "${1:-0}" 2>/dev/null | sed 's/^ *//;s/ *$//' || true
}

# 끝났는가: ps 에 없거나 좀비(거두기만 남음)
proc_gone() { # proc_gone <pid>
  local st
  st=$(ps -o stat= -p "${1:-0}" 2>/dev/null | tr -d ' ' || true)
  [ -z "$st" ] && return 0
  case "$st" in Z*) return 0 ;; esac
  return 1
}

# 이 하네스가 띄운 그 프로세스인가: pid 가 1 보다 크고 이 셸이 아니며 시작 시각이 적어 둔 것과 같다
is_ours() { # is_ours <pid> <recorded start>
  local pid=${1:-} rec=${2:-}
  case "$pid" in "" | *[!0-9]*) return 1 ;; esac
  [ "$pid" -gt 1 ] && [ "$pid" != "$$" ] && [ -n "$rec" ] || return 1
  proc_gone "$pid" && return 1
  [ "$(proc_start "$pid")" = "$rec" ]
}

# 운영과 떼어 놓는다: 셸의 RCM_* 를 모두 지우고 HOME 과 XDG 네 폴더를 시험 폴더 안으로 둔다
isolate_env() { # isolate_env <base>
  local b=$1 v
  for v in $(env | sed -n 's/^\(RCM_[A-Za-z0-9_]*\)=.*/\1/p'); do unset "$v"; done
  export HOME="$b/home"
  export XDG_CONFIG_HOME="$b/xdg/config" XDG_DATA_HOME="$b/xdg/data"
  export XDG_STATE_HOME="$b/xdg/state" XDG_CACHE_HOME="$b/xdg/cache"
}

# ── 도우미(파이썬) — 실행 때 시험 폴더에 쓴다 ───────────────────────────────────

write_helper() { # write_helper <dir> → <dir>/m5tc_helper.py
  mkdir -p "$1"
  cat >"$1/m5tc_helper.py" <<'EOF'
"""M5t-c 실기 하네스(scripts/acceptance/m5tc_live.sh)의 도우미.

하네스가 실행마다 시험 폴더에 쓴다. 표준 라이브러리와 이 체크아웃의 remote_ci_monitor 만
쓴다. 비밀(코드 · 토큰 · pair_secret)은 읽기만 하고 어디에도 찍지 않는다. 찍는 것은
개수 · 종류 이름 · 판정 낱말뿐이다."""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(os.environ.get("M5TC_ROOT", "."))
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CODE_RE = re.compile(r"^pairing code: ([A-Z2-7]{5})-([A-Z2-7]{5})$", re.M)
SECRET_RE = re.compile(r"^([0-9a-f]{32}):([0-9a-f]{64})$")


def stamp() -> str:
    return time.strftime("%H:%M:%S", time.gmtime())


def write_private(path: Path, data: bytes, *, append: bool = False) -> None:
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC)
    fd = os.open(path, flags, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def replace_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def get_json(url: str, token: str | None = None, timeout: float = 10) -> tuple[int, object]:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with OPENER.open(req, timeout=timeout) as r:
            return int(r.status), json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return int(e.code), None
    except (OSError, ValueError):
        return 0, None


def read_token(path: str) -> str:
    return Path(path).read_text(encoding="utf-8").strip()


# ── 중계: 워커가 부르는 주소. 그 뒤의 서버를 바꾸고(upstream), 끊고(refuse), 다시 잇는다(open) ──


class Relay:
    """요청마다 새 연결(urllib · Connection: close)이라 연결의 첫 머리가 곧 요청줄이다.

    뒤 서버(upstream)는 `호스트:포트` 글이다. 위장 서버가 127.0.0.2 에 뜨면 그 호스트로 건다.
    모든 연결의 「시각 · 메서드 · 경로 · Authorization 머리가 있었나 · 그때의 뒤 서버」를
    index.tsv 에 적는다(머리의 값은 적지 않는다). /pair/* 요청만 바이트 그대로
    pair-capture.bin(0600)에 적는다. 이것이 교환 요청 캡처다. 토큰을 싣는 다른 요청의
    바이트는 적지 않는다."""

    def __init__(self, ctl: Path, port: int, upstream: str):
        self.ctl, self.port, self.upstream = ctl, port, upstream
        self.mode = "open"
        self.accepted = 0
        self.lock = threading.Lock()
        self.file_lock = threading.Lock()
        self.socks: set[socket.socket] = set()
        self.listener: socket.socket | None = None
        self.closed = threading.Event()
        self.index = ctl / "index.tsv"
        self.capture = ctl / "pair-capture.bin"
        write_private(self.index, b"")
        write_private(self.capture, b"")
        self._listen()

    def _listen(self) -> None:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", self.port))
        s.listen(64)
        s.settimeout(0.1)
        self.listener = s
        self.closed.clear()
        threading.Thread(target=self._accept, args=(s,), daemon=True).start()

    def _accept(self, s: socket.socket) -> None:
        # 받는 소켓은 이 스레드가 닫는다. 다른 스레드가 닫으면 macOS 의 accept 가 깨어나지 않을
        # 수 있다
        while self.listener is s:
            try:
                c, _ = s.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with self.lock:
                if self.listener is not s or self.mode != "open":
                    c.close()
                    continue
                up = self.upstream
                self.accepted += 1
                self.socks.add(c)
            threading.Thread(target=self._serve, args=(c, up), daemon=True).start()
        s.close()
        self.closed.set()

    def _close(self, *socks: socket.socket) -> None:
        for x in socks:
            with self.lock:
                self.socks.discard(x)
            try:
                x.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                x.close()
            except OSError:
                pass

    def _append(self, path: Path, data: bytes) -> None:
        with self.file_lock:
            write_private(path, data, append=True)

    def _serve(self, c: socket.socket, up: str) -> None:
        buf = b""
        try:
            c.settimeout(30)
            while b"\r\n\r\n" not in buf and len(buf) < 65536:
                chunk = c.recv(65536)
                if not chunk:
                    break
                buf += chunk
            c.settimeout(None)
        except OSError:
            self._close(c)
            return
        head = buf.split(b"\r\n\r\n", 1)[0].decode("latin-1", "replace").split("\r\n")
        first = (head[0].split(" ") + ["", ""])[:2]
        method, route = first[0], first[1].split("?", 1)[0]
        auth = int(any(h.lower().startswith("authorization:") for h in head[1:]))
        self._append(self.index, f"{stamp()}\t{method}\t{route}\t{auth}\t{up}\n".encode())
        pair = route.startswith("/pair/")
        host, _, port = up.rpartition(":")
        try:
            # 닿지 않는 주소(별칭 없는 127.0.0.2)는 3초 안에 포기한다
            u = socket.create_connection((host, int(port)), timeout=3)
            u.settimeout(None)
        except OSError:
            self._close(c)
            return
        with self.lock:
            self.socks.add(u)
        if pair:
            self._append(self.capture, f"\n=== {stamp()} {method} {route} ===\n".encode() + buf)
        try:
            u.sendall(buf)
        except OSError:
            self._close(c, u)
            return
        threading.Thread(target=self._pump, args=(c, u, pair), daemon=True).start()
        self._pump(u, c, False)
        self._close(c, u)

    def _pump(self, src: socket.socket, dst: socket.socket, capture: bool) -> None:
        while True:
            try:
                data = src.recv(65536)
            except OSError:
                return
            if not data:
                return
            if capture:
                self._append(self.capture, data)
            try:
                dst.sendall(data)
            except OSError:
                return

    def apply(self, mode: str, upstream: str) -> None:
        with self.lock:
            self.upstream = upstream
            self.mode = mode
            lst = self.listener
            if mode == "refuse":
                self.listener = None
            socks = list(self.socks) if mode == "refuse" else []
        if mode == "refuse":
            if lst is not None:
                self.closed.wait(5)
            self._close(*socks)
        elif self.listener is None:
            self._listen()

    def state(self) -> str:
        return f"mode={self.mode} upstream={self.upstream} accepted={self.accepted}"


def upstream_ok(up: str) -> bool:
    """`호스트:포트` 꼴인가 — 호스트는 루프백(127.x.x.x)만 받는다."""
    host, _, port = up.rpartition(":")
    return host.startswith("127.") and port.isdigit() and 0 < int(port) < 65536


def cmd_relay(ctl: str, port: str, upstream: str) -> int:
    d = Path(ctl)
    if not upstream_ok(upstream):
        print(f"bad upstream {upstream!r}", file=sys.stderr)
        return 2
    r = Relay(d, int(port), upstream)
    gen = 0
    replace_text(d / "state", f"gen=0 {r.state()}\n")
    while not (d / "quit").exists():
        try:
            want = (d / "want").read_text(encoding="utf-8").split()
        except OSError:
            want = []
        if (
            len(want) == 3
            and want[0].isdigit()
            and int(want[0]) > gen
            and want[1] in ("open", "refuse")
            and upstream_ok(want[2])
        ):
            r.apply(want[1], want[2])
            gen = int(want[0])
        replace_text(d / "state", f"gen={gen} {r.state()}\n")
        time.sleep(0.05)
    r.apply("refuse", r.upstream)
    return 0


def cmd_relaylog(ctl: str) -> int:
    """중계 기록 → 교환 · hello 요청 수와 캡처의 덩이 수."""
    d = Path(ctl)
    rows = [x.split("\t") for x in (d / "index.tsv").read_text(encoding="utf-8").splitlines() if x]
    ex = sum(1 for r in rows if len(r) >= 3 and r[1] == "POST" and r[2] == "/pair/exchange")
    hello = sum(1 for r in rows if len(r) >= 3 and r[1] == "POST" and r[2] == "/pair/hello")
    blocks = (d / "pair-capture.bin").read_bytes().count(b"\n=== ")
    print(f"connections={len(rows)} exchange={ex} hello={hello} captured={blocks}")
    return 0


# ── 위장 서버: 다른 pair.key 로 형식이 맞는 hello 답(J2), 그 밖은 404. 받은 요청은 모두 적는다 ──


def cmd_impostor(ctl: str, host: str, port: str) -> int:
    from remote_ci_monitor.core import pairing as cp

    d = Path(ctl)
    key = os.urandom(32)  # 이 위장 서버의 pair.key — 짝지은 코디네이터의 것이 아니다
    index, capture = d / "index.tsv", d / "capture.bin"
    write_private(index, b"")
    write_private(capture, b"")
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *args: object) -> None:
            pass

        def _record(self) -> tuple[str, bytes]:
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            body = self.rfile.read(max(0, min(n, 65536))) if n > 0 else b""
            route = self.path.split("?", 1)[0]
            auth = int(any(k.lower() == "authorization" for k in self.headers.keys()))
            raw = (self.requestline + "\r\n" + str(self.headers)).encode(
                "latin-1", "replace"
            ) + body
            with lock:
                write_private(
                    index,
                    f"{stamp()}\t{self.command}\t{route}\t{auth}\t{len(body)}\n".encode(),
                    append=True,
                )
                write_private(capture, f"\n=== {stamp()} ===\n".encode() + raw, append=True)
            return route, body

        def _send(self, status: int, doc: object) -> None:
            data = json.dumps(doc).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _any(self) -> None:
            route, body = self._record()
            if self.command != "POST" or route != "/pair/hello":
                self._send(404, {"error": "not found"})
                return
            try:
                doc = json.loads(body)
                pid, nonce, dialed = doc["pair_id"], doc["nonce"], doc["dialed"]
                if not all(isinstance(x, str) for x in (pid, nonce, dialed)):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                self._send(400, {"error": "bad hello"})
                return
            k = cp.derive_pair_secret(key, pid)
            ch = cp.make_challenge(key, pid, int(time.time()), os.urandom(8))
            self._send(
                200, {"v": 1, "challenge": ch, "mac": cp.hello_mac(k, pid, nonce, dialed, ch)}
            )

        do_POST = do_GET = do_PUT = do_DELETE = do_PATCH = _any

    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    replace_text(d / "port", f"{srv.server_address[1]}\n")
    while not (d / "quit").exists():
        time.sleep(0.1)
    srv.shutdown()
    srv.server_close()
    return 0


def cmd_implog(ctl: str) -> int:
    """위장 서버 기록 → 요청 수 · hello 수 · 그 밖 · Authorization 머리가 있던 요청 수."""
    rows = [
        x.split("\t")
        for x in (Path(ctl) / "index.tsv").read_text(encoding="utf-8").splitlines()
        if x
    ]
    hello = sum(1 for r in rows if len(r) >= 4 and r[1] == "POST" and r[2] == "/pair/hello")
    other = sorted(
        {
            f"{r[1]} {r[2]}"
            for r in rows
            if len(r) >= 4 and not (r[1] == "POST" and r[2] == "/pair/hello")
        }
    )
    auth = sum(1 for r in rows if len(r) >= 4 and r[3] == "1")
    print(f"requests={len(rows)} hello={hello} other={len(rows) - hello} auth={auth}")
    print("other_routes=" + (",".join(other) or "-"))
    return 0


def cmd_canbind(host: str) -> int:
    s = socket.socket()
    try:
        s.bind((host, 0))
        print("yes")
    except OSError:
        print("no")
    finally:
        s.close()
    return 0


# ── 비밀 찾기 ────────────────────────────────────────────────────────────────


def needles(toml_path: str, screen: str, tokfiles: list[str]) -> dict[str, list[bytes]]:
    """찾을 값 — 종류 이름 → 바이트 꼴들. 값은 돌려주기만 하고 찍지 않는다."""
    out: dict[str, list[bytes]] = {}
    try:
        doc = tomllib.loads(Path(toml_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    tok = doc.get("token")
    if isinstance(tok, str) and len(tok) >= 8:
        out["token"] = [tok.encode()]
    ps = doc.get("pair_secret")
    m = SECRET_RE.fullmatch(ps) if isinstance(ps, str) else None
    if m:
        out["pair_secret"] = [ps.encode(), m.group(2).encode()]
    try:
        text = Path(screen).read_text(encoding="utf-8")
    except OSError:
        text = ""
    c = CODE_RE.search(text)
    if c:
        a, b = c.group(1), c.group(2)
        forms = {f"{a}-{b}", f"{a}{b}", f"{a}-{b}".lower(), f"{a}{b}".lower(), f"{a} {b}"}
        out["code"] = [f.encode() for f in sorted(forms)]
    for f in tokfiles:
        try:
            v = read_token(f)
        except OSError:
            continue
        if len(v) >= 8:
            out[f"token:{Path(f).name}"] = [v.encode()]
    return out


def count_hits(data: bytes, found: dict[str, list[bytes]]) -> dict[str, int]:
    """종류마다 그 값의 꼴들이 몇 번 나오나. JSON 에 \\u 로 적힌 꼴은 없다 — 값이 모두 ASCII 다."""
    return {kind: sum(data.count(f) for f in forms) for kind, forms in found.items()}


def _files(paths: list[str], skip: list[str]) -> list[Path]:
    skips = [Path(s) for s in skip]
    out: list[Path] = []
    for p in paths:
        root = Path(p)
        if not root.exists():
            continue
        cands = [root] if root.is_file() else sorted(x for x in root.rglob("*") if x.is_file())
        for x in cands:
            if x.is_symlink():
                continue
            if any(x == s or s in x.parents for s in skips):
                continue
            out.append(x)
    return out


def _read_all(files: list[Path], found: dict[str, list[bytes]]) -> tuple[dict[str, int], dict]:
    """파일을 하나씩 읽어 센다 → (종류마다 합, 합계).

    못 읽은 파일도 센다 — 못 본 것은 깨끗함이 아니다."""
    by_kind = {k: 0 for k in found}
    tot = {"files": len(files), "read": 0, "bytes": 0, "hits": 0, "unreadable": 0, "seen": set()}
    for f in files:
        try:
            data = f.read_bytes()
        except OSError:
            tot["unreadable"] += 1
            print(f"unreadable\t{f}")
            continue
        tot["read"] += 1
        tot["seen"].add(f)
        print(f"scanned\t{f}\t{len(data)}")
        tot["bytes"] += len(data)
        hits = {k: n for k, n in count_hits(data, found).items() if n}
        for k, n in hits.items():
            by_kind[k] += n
        if hits:
            tot["hits"] += sum(hits.values())
            print(f"hit\t{f}\t" + ",".join(f"{k}={n}" for k, n in sorted(hits.items())))
    return by_kind, tot


def cmd_scan(*argv: str) -> int:
    """scan --toml F --screen F [--tok F]… [--skip P]… [--must F]… [--control-file F] -- PATH…
    파일마다 맞은 종류를 `hit<TAB>경로<TAB>종류=수,…` 로, 끝에 합계 한 줄을 찍는다:
    `files= read= bytes= hits= unreadable= missing_roots= must_missing=`. 없는 뿌리 · 못 읽은 파일 ·
    읽지 못한 --must 파일은 그 줄에 세어 「아무것도 못 본 깨끗함」을 가린다.
    --control-file 은 찾을 값을 모두 담은 덩이를 그 파일(0600)에 쓰고, 같은 읽기 길로 읽어 종류마다
    찾는지 본 뒤 지운다(파일을 읽는 길까지 대조한다)."""
    args = list(argv)
    paths = args[args.index("--") + 1 :] if "--" in args else []
    opts = args[: args.index("--")] if "--" in args else args
    toml_path = screen = control = ""
    toks: list[str] = []
    skip: list[str] = []
    must: list[str] = []
    for o, v in zip(opts[::2], opts[1::2], strict=False):
        if o == "--toml":
            toml_path = v
        elif o == "--screen":
            screen = v
        elif o == "--tok":
            toks.append(v)
        elif o == "--skip":
            skip.append(v)
        elif o == "--must":
            must.append(v)
        elif o == "--control-file":
            control = v
    found = needles(toml_path, screen, toks)
    kinds = sorted(found)
    missing = [k for k in ("code", "token", "pair_secret") if k not in found]
    print("kinds=" + ",".join(kinds))
    print("missing=" + (",".join(missing) or "-"))
    if control:
        cf = Path(control)
        blob = b"\n".join(b"x " + f + b" y" for forms in found.values() for f in forms)
        write_private(cf, blob)
        try:
            by_kind, _ = _read_all(_files([control], []), found)
        finally:
            cf.unlink(missing_ok=True)
        print("control_found=" + ",".join(sorted(k for k, n in by_kind.items() if n > 0)))
        print("control_missed=" + (",".join(sorted(k for k in found if not by_kind.get(k))) or "-"))
        return 0
    lost = [p for p in paths if not Path(p).exists()]
    for p in lost:
        print(f"missing_root\t{p}")
    _, tot = _read_all(_files(paths, skip), found)
    unseen = [m for m in must if Path(m) not in tot["seen"]]
    print(
        f"files={tot['files']} read={tot['read']} bytes={tot['bytes']} hits={tot['hits']} "
        f"unreadable={tot['unreadable']} missing_roots={len(lost)} "
        f"must_missing={','.join(Path(m).name for m in unseen) or '-'}"
    )
    return 0


def cmd_redact(screen: str, dest: str) -> int:
    """rcm pair 화면의 사본 — 코드만 <code> 로 바꾼다(다른 줄은 그대로)."""
    text = Path(screen).read_text(encoding="utf-8")
    text = CODE_RE.sub("pairing code: <code>", text)
    Path(dest).write_text(text, encoding="utf-8")
    return 0


# ── 자기 점검용 가짜 비밀(실행마다 새 값) ────────────────────────────────────────


def cmd_fakesecrets(d: str) -> int:
    root = Path(d)
    root.mkdir(parents=True, exist_ok=True)
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    code = "".join(secrets.choice(alphabet) for _ in range(10))
    pid, k = secrets.token_hex(16), secrets.token_hex(32)
    tok = secrets.token_urlsafe(24)
    toml = f'server = "http://127.0.0.1:1"\ntoken = "{tok}"\npair_secret = "{pid}:{k}"\n'
    write_private(root / "worker.toml", toml.encode())
    write_private(root / "screen", f"pairing code: {code[:5]}-{code[5:]}\n".encode())
    write_private(root / "tok", (secrets.token_urlsafe(24) + "\n").encode())
    logs = root / "logs"
    logs.mkdir(exist_ok=True)
    # 심은 기록: 토큰은 머리 꼴로, 코드는 소문자 · 대시 없이, pair_secret 은 키 부분만
    planted = (
        f"GET /x HTTP/1.1\r\nAuthorization: Bearer {tok}\r\n\r\n"
        f"typed {code.lower()} by mistake\nkey {k}\n"
    )
    write_private(logs / "planted.log", planted.encode())
    write_private(root / "clean.log", b"nothing secret here\npairing code: <code>\n")
    return 0


def cmd_hello(url: str) -> int:
    """짝짓지 않은 임의의 비밀로 hello 하나 — 판정 낱말과 상태만(자기 점검)."""
    from remote_ci_monitor.client import pair_hello

    h = pair_hello(url, secrets.token_hex(16), os.urandom(32))
    print(f"verdict={h.verdict} status={h.status}")
    return 0


def cmd_poke(url: str, tokfile: str) -> int:
    """Authorization 머리를 실은 요청 하나(자기 점검 — 기록이 그것을 세는지 본다)."""
    req = urllib.request.Request(
        url,
        data=b"{}",
        method="POST",
        headers={
            "Authorization": f"Bearer {read_token(tokfile)}",
            "Content-Type": "application/json",
        },
    )
    try:
        with OPENER.open(req, timeout=5) as r:
            print(f"status={r.status}")
    except urllib.error.HTTPError as e:
        print(f"status={e.code}")
    except OSError:
        print("status=0")
    return 0


# ── 서버 · 워커의 사실 ─────────────────────────────────────────────────────────


def cmd_job(url: str, tokfile: str, jid: str) -> int:
    code, doc = get_json(f"{url}/jobs/{jid}", read_token(tokfile))
    if code != 200 or not isinstance(doc, dict):
        print(f"http={code} state=<absent> worker=<absent> exit_code=<absent>")
        return 0
    print(
        f"http={code} state={doc.get('state')} worker={doc.get('worker')} "
        f"exit_code={doc.get('exit_code')} preset={doc.get('preset')}"
    )
    return 0


def cmd_workerstate(url: str, tokfile: str, name: str) -> int:
    """/api/status 의 그 원격 워커 레인 상태들(쉼표). 없으면 absent, 못 읽으면 unknown."""
    code, doc = get_json(f"{url}/api/status", read_token(tokfile))
    ws = ((doc or {}).get("server") or {}).get("workers") if isinstance(doc, dict) else None
    if code != 200 or not isinstance(ws, list):
        print("unknown")
        return 0
    states = sorted(
        {str(w.get("state")) for w in ws if isinstance(w, dict) and w.get("worker") == name}
    )
    print(",".join(states) or "absent")
    return 0


def cmd_status(url: str, toml_path: str) -> int:
    """그 worker.toml 의 토큰으로 GET <url> 하나 — HTTP 상태만."""
    tok = tomllib.loads(Path(toml_path).read_text(encoding="utf-8")).get("token") or ""
    code, _ = get_json(url, tok)
    print(code)
    return 0


def cmd_tomlinfo(path: str) -> int:
    p = Path(path)
    mode = oct(p.stat().st_mode & 0o777)
    doc = tomllib.loads(p.read_text(encoding="utf-8"))
    ps = doc.get("pair_secret")
    tok = doc.get("token")
    print(
        f"mode={mode} server={doc.get('server')} pool={doc.get('pool')} name={doc.get('name')} "
        f"lanes={doc.get('lanes')} token={'present' if isinstance(tok, str) and tok else 'absent'} "
        f"pair_secret={'ok' if isinstance(ps, str) and SECRET_RE.fullmatch(ps) else 'bad'}"
    )
    return 0


def cmd_pairstate(toml_path: str) -> int:
    """짝지은 워커의 상태 파일(§4.3) — 이 빌드의 읽는 함수로. 비밀은 그 파일에 없다."""
    from remote_ci_monitor import pair_state
    from remote_ci_monitor.config import load_worker_config

    cfg = load_worker_config(Path(toml_path), environ={})
    status, doc = pair_state.read_pair_state(cfg.data_path, cfg.pair_id)
    doc = doc or {}
    ex = doc.get("exited") or {}
    lt = doc.get("last_terminal") or {}
    print(
        f"read={status} identity={doc.get('server_identity')} "
        f"registration={doc.get('registration')} reason={doc.get('reason')} "
        f"reject_verified={doc.get('reject_verified')} pid={doc.get('pid')} "
        f"exited_code={ex.get('code') if isinstance(ex, dict) else None} "
        f"exited_reason={ex.get('reason') if isinstance(ex, dict) else None} "
        f"last_terminal={lt.get('reason') if isinstance(lt, dict) else None}"
    )
    return 0


def cmd_sentence(kind: str, url: str) -> int:
    """판정 문장을 진짜 생산자에서 만든다.

    j2 · j4 · again · j6 · j2doctor(rcm doctor --role worker 의 문장) · dialed."""
    from remote_ci_monitor import remote_worker
    from remote_ci_monitor.client import Hello, client_hello_sentence, hello_sentence
    from remote_ci_monitor.core import pairing as cp

    d = cp.canonical_dialed(url) or url
    if kind == "j2":
        print(hello_sentence(Hello("mismatch", 200, d)))
    elif kind == "j4":
        print(hello_sentence(Hello("unavailable", 0, d)))
    elif kind == "again":
        print(f"server at {d} verified again")
    elif kind == "j6":
        print(remote_worker.pair_sentence("J6", d))
    elif kind == "j2doctor":
        print(client_hello_sentence(Hello("mismatch", 200, d), role="worker"))
    elif kind == "dialed":
        print(d)
    else:
        return 2
    return 0


def cmd_doctor(jsonfile: str, j2: str) -> int:
    try:
        doc = json.loads(Path(jsonfile).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("json=bad")
        return 0
    pairing = doc.get("pairing") or {}
    problems = [p for p in doc.get("problems") or [] if isinstance(p, str)]
    # 빈 문장으로는 찾지 않는다 — 모른다
    found = int(j2 in problems) if j2 else "unknown"
    print(
        f"json=ok exit={doc.get('exit')} identity={pairing.get('server_identity')} "
        f"reason={pairing.get('reason')} j2_problem={found} problems={len(problems)}"
    )
    return 0


def cmd_jobid() -> int:
    """rcm run --no-wait 의 JSON(stdin) → job_id 하나. cancel_token 은 찍지 않는다."""
    try:
        print(json.loads(sys.stdin.read())["job_id"])
    except (ValueError, KeyError, TypeError):
        print("")
    return 0


def cmd_dumpjobs(url: str, tokfile: str, dest: str) -> int:
    tok = read_token(tokfile)
    keys = (
        "id",
        "preset",
        "state",
        "created_at",
        "started_at",
        "finished_at",
        "exit_code",
        "worker",
        "ran_on",
        "summary_code",
    )
    rows = []
    for n in range(1, 50):
        code, doc = get_json(f"{url}/jobs/{n}", tok)
        if code != 200 or not isinstance(doc, dict):
            break
        rows.append({k: doc.get(k) for k in keys})
    Path(dest).write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    return 0


# ── 웹: CDP Chrome(tests/test_web_browser.py) ─────────────────────────────────

READY_JS = (
    "(() => { const e = document.querySelector('[data-stuck]'); "
    "const t = e ? e.textContent.trim() : ''; "
    "return document.readyState === 'complete' && t.length > 0 && t !== '—' && "
    "!!document.querySelector('#tok-btn') && !!document.querySelector('#queue'); })()"
)


def _quiet(c: object, js: str) -> object:
    """식 하나를 값으로 — 실패해도 식(토큰이 들어 있을 수 있다)을 어디에도 싣지 않는다."""
    try:
        r = c.call("Runtime.evaluate", {"expression": js, "returnByValue": True})  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return None
    if "exceptionDetails" in r:
        return None
    return r.get("result", {}).get("value")


def _until(c: object, js: str, seconds: float) -> tuple[object, float]:
    t0 = time.monotonic()
    while True:
        v = _quiet(c, js)
        if v:
            return v, time.monotonic() - t0
        if time.monotonic() - t0 >= seconds:
            return v, time.monotonic() - t0
        time.sleep(0.1)


def cmd_web(url: str, ctl: str, tokfile: str, name: str) -> int:
    """토큰 입력 · SSE 큐 갱신(390px 영어) → 폴링 화면(1280px 한국어). 사실을 `키=값` 줄로.
    ctl/ready 를 쓰고 ctl/job(잡 번호)을 기다린다 — 그 잡은 하네스가 낸다."""
    d = Path(ctl)
    tok = read_token(tokfile)
    facts: dict[str, object] = {}

    def show() -> None:
        for k, v in facts.items():
            print(f"{k}={str(v).replace(tok, '<token>')}")

    sys.path.insert(0, str(ROOT / "tests"))
    try:
        import test_web_browser as wb
    except Exception as e:  # noqa: BLE001 — 도우미가 없으면 모른다
        facts["web"] = f"unavailable {type(e).__name__}"
        replace_text(d / "ready", "no\n")
        show()
        return 0
    if wb.CHROME is None:
        facts["web"] = "no-chrome"
        replace_text(d / "ready", "no\n")
        show()
        return 0
    try:
        with wb.Chrome(d / "chrome", window="900,844") as c:
            # 하네스가 이 도우미를 거둘 때 Chrome 도 거두게 pid 를 남긴다(명령줄에 이 프로필
            # 폴더가 있다)
            replace_text(d / "chrome.pid", f"{c.proc.pid}\n")
            c.viewport(390, 844, mobile=True)
            c.open(f"{url}/?lang=en", ready_js=READY_JS, timeout=40)
            facts["en_width"] = c.eval("window.innerWidth")
            facts["en_errors_open"] = len(c.page_errors())
            _quiet(c, "document.querySelector('#tok-btn').click(), true")
            facts["dialog_opened"] = _quiet(
                c, "document.querySelector('#tok-dialog').open === true"
            )
            _quiet(
                c,
                "(() => { const i = document.querySelector('#tok-input'); i.value = "
                + json.dumps(tok)
                + "; i.form.requestSubmit(); return true; })()",
            )
            st, secs = _until(
                c,
                "(() => { const s = document.querySelector('[data-tok-status]'); "
                "const t = s ? s.textContent : ''; return t.startsWith('ok · ') ? t : ''; })()",
                20,
            )
            facts["token_status"] = st or _quiet(
                c, "document.querySelector('[data-tok-status]').textContent"
            )
            facts["token_seconds"] = round(secs, 2)
            facts["dialog_closed"] = _quiet(
                c, "document.querySelector('#tok-dialog').open === false"
            )
            facts["button"] = _quiet(c, "document.querySelector('#tok-btn').textContent.trim()")
            facts["stored"] = _quiet(c, "localStorage.getItem('rcm.token') === " + json.dumps(tok))
            _quiet(c, "window.__m5tcMark = 1, true")
            before = _quiet(
                c, "[...document.querySelectorAll('[data-job]')].map(e => e.dataset.job).join(',')"
            )
            replace_text(d / "ready", "yes\n")
            t0 = time.monotonic()
            jid = ""
            while time.monotonic() - t0 < 120 and not jid:
                try:
                    jid = (d / "job").read_text(encoding="utf-8").strip()
                except OSError:
                    time.sleep(0.2)
            facts["job"] = jid or "<none>"
            # 그 잡은 화면이 준비된 뒤에 났다. 그때 화면에 없던 행이 다시 읽지 않고 나타나야
            # 큐 갱신이다
            facts["job_absent_at_ready"] = jid not in str(before or "").split(",")
            # 이 페이지가 SSE(/events)를 쥐고 있나 — 서버가 세는 SSE 연결 수
            code, st = get_json(f"{url}/api/status", tok)
            server = (st or {}).get("server") if isinstance(st, dict) else None
            facts["sse_connections"] = (
                server.get("sse_connections") if isinstance(server, dict) else f"http {code}"
            )
            if jid.isdigit():
                sel = f'[data-job="{jid}"]'
                seen, secs = _until(
                    c, f"document.querySelector('#queue {sel}, #recent {sel}') !== null", 60
                )
                facts["job_row"] = bool(seen)
                facts["job_row_seconds"] = round(secs, 2)
                facts["no_reload"] = _quiet(c, "window.__m5tcMark === 1")
                c.frames(2)
            facts["en_errors"] = len(c.page_errors())
            c.viewport(1280, 900, mobile=False)
            c.open(f"{url}/?poll=1&lang=ko", ready_js=READY_JS, timeout=40)
            facts["ko_width"] = c.eval("window.innerWidth")
            facts["ko_button"] = _quiet(c, "document.querySelector('#tok-btn').textContent.trim()")
            if jid.isdigit():
                facts["ko_job_row"] = bool(
                    _until(
                        c, f"document.querySelector('#recent [data-job=\"{jid}\"]') !== null", 30
                    )[0]
                )
            c.frames(2)
            facts["ko_errors"] = len(c.page_errors())
        facts["web"] = "ok"
    except Exception as e:  # noqa: BLE001
        facts["web"] = f"failed {type(e).__name__}: {str(e)[:200]}"
        if not (d / "ready").exists():
            replace_text(d / "ready", "no\n")
    facts["name"] = name
    show()
    return 0


COMMANDS = {
    "relay": cmd_relay,
    "relaylog": cmd_relaylog,
    "impostor": cmd_impostor,
    "implog": cmd_implog,
    "canbind": cmd_canbind,
    "scan": cmd_scan,
    "redact": cmd_redact,
    "fakesecrets": cmd_fakesecrets,
    "hello": cmd_hello,
    "poke": cmd_poke,
    "job": cmd_job,
    "workerstate": cmd_workerstate,
    "status": cmd_status,
    "tomlinfo": cmd_tomlinfo,
    "pairstate": cmd_pairstate,
    "sentence": cmd_sentence,
    "doctor": cmd_doctor,
    "jobid": cmd_jobid,
    "dumpjobs": cmd_dumpjobs,
    "web": cmd_web,
}

if __name__ == "__main__":
    fn = COMMANDS.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if fn is None:
        print(f"unknown command; one of {', '.join(sorted(COMMANDS))}", file=sys.stderr)
        sys.exit(2)
    sys.exit(fn(*sys.argv[2:]))
EOF
}

# ── 실행: 기록 · 판정 ───────────────────────────────────────────────────────────

log() {
  printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*" | sed "s|${REAL_HOME:-/nonexistent}|<HOME>|g" |
    tee -a "$OUT/timeline.txt" >&2 || true
}

# 서버를 띄운 뒤 더 갈 수 없다 — 사전 검사(종료 2)가 아니다. 판정 못 한 것은 UNKNOWN, 종료 3
give_up() {
  log "cannot go on: $*"
  fill_missing "$*"
  exit 3
}

# 도우미 실패 기록을 다른 판정 몫으로 옮긴다(hf_take)·되돌린다(hf_give) — 한 단계가 두 판정의 사실을
# 섞어 모을 때 실패가 엉뚱한 판정에 붙지 않게
hf_take() { # hf_take <file>
  cat "$RUN/helper-fail" >>"$1" 2>/dev/null || true
  : >"$RUN/helper-fail"
}
hf_give() { # hf_give <file>
  cat "$1" >>"$RUN/helper-fail" 2>/dev/null || true
  : >"$1"
}

# 도우미 한 번. 죽어도(0 이 아닌 종료) 하네스를 멈추지 않는다 — run/helper-fail 에 적고 0 을 돌려준다.
# 다음 judge 가 그 단계를 UNKNOWN 으로 둔다(set -e 가 종료 1 로 끝내면 FAIL 로 읽힌다)
h() {
  local rc=0
  "$PY" -I "$H" "$@" || rc=$?
  if [ "$rc" != 0 ]; then
    printf 'h %s exited %s\n' "${1:-?}" "$rc" >>"$RUN/helper-fail" 2>/dev/null || true
    printf 'm5tc_live: helper %s exited %s\n' "${1:-?}" "$rc" >&2
  fi
  return 0
}

verdict() { # verdict <id> <PASS|FAIL|UNKNOWN> <text>
  local word=${2:-} text=${3:-}
  case "$word" in
    PASS | FAIL | UNKNOWN) ;;
    *)
      text="no verdict word (${word:-empty}${text:+ $text})"
      word=UNKNOWN
      ;;
  esac
  printf '%-9s %-7s %s\n' "$1" "$word" "$text" | sed "s|${REAL_HOME:-/nonexistent}|<HOME>|g" |
    tee -a "$OUT/summary.txt"
  [ "$word" != FAIL ] || FAILS=$((FAILS + 1))
}

# 판정 하나를 사실 목록으로: 실패한 검사의 이름이 하나라도 있으면 FAIL, 모르는 것이 있으면 UNKNOWN
judge() { # judge <id> <PASS 글> — BAD(실패 검사) · UNK(모르는 것) 변수를 읽는다
  local hf=""
  # 그 단계에서 도우미가 죽었으면 빈 출력에서 나온 FAIL 일 수 있다 — 모른다
  if [ -s "$RUN/helper-fail" ]; then
    hf=$(tr '\n' ' ' <"$RUN/helper-fail")
    : >"$RUN/helper-fail"
  fi
  if [ -n "$hf" ]; then
    verdict "$1" UNKNOWN "a helper failed, so this step cannot be judged: ${hf% }${BAD:+ · also: ${BAD# ; }}${UNK:+ · ${UNK# ; }}"
  elif [ -n "$BAD" ]; then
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

# 그 판정 줄의 낱말(없으면 빈 글)
word_of() { awk -v i="$1" '$1 == i { w = $2 } END { print w }' "$OUT/summary.txt"; }

# 판정 줄이 없는 ID 에 UNKNOWN 한 줄 — 앞 단계가 막혀 그 단계가 돌지 못했다
fill_missing() { # fill_missing <이유>
  local id
  for id in $(steps_table | cut -d '|' -f1); do
    case "$id" in PI31 | PI32 | CLEANUP) continue ;; esac
    [ -n "$(word_of "$id")" ] && continue
    verdict "$id" UNKNOWN "not reached — $1 (see timeline.txt)"
  done
}

rollup() { # rollup <ID> <접두사> — 하위 판정을 모은다
  local id=$1 pre=$2 w f=0 u=0 n=0 sub
  for sub in $(steps_table | cut -d '|' -f1 | grep "^$pre" || true); do
    w=$(word_of "$sub")
    n=$((n + 1))
    case "$w" in PASS) ;; FAIL) f=$((f + 1)) ;; *) u=$((u + 1)) ;; esac
  done
  if [ "$f" -gt 0 ]; then
    verdict "$id" FAIL "$f of $n sub-verdicts failed"
  elif [ "$u" -gt 0 ] || [ "$n" = 0 ]; then
    verdict "$id" UNKNOWN "$u of $n sub-verdicts unknown"
  else
    verdict "$id" PASS "all $n sub-verdicts passed"
  fi
}

# 종료 코드: FAIL 1, UNKNOWN(또는 판정 줄이 하나도 없음) 3, 아니면 0
summary_rc() { # summary_rc <summary.txt>
  awk '$2 == "FAIL" { f = 1 } $2 == "UNKNOWN" { u = 1 } NF { n = 1 }
    END { print (f ? 1 : (u || !n ? 3 : 0)) }' "$1" 2>/dev/null || echo 3
}

kv() { # kv <키> <"k=v k=v" 글> — 그 키의 값
  printf '%s\n' "$2" | tr ' ' '\n' | sed -n "s/^$1=//p" | sed -n 1p
}

# ── 실행: 기다림 · 프로세스 ─────────────────────────────────────────────────────

wait_file() { # wait_file <path> <seconds>
  local i
  for i in $(seq 1 $(($2 * 10))); do
    [ -s "$1" ] && return 0
    sleep 0.1
  done
  return 1
}

wait_http() { # wait_http <url> <seconds>
  local i code
  for i in $(seq 1 $(($2 * 5))); do
    code=$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' "$1/api/health" 2>/dev/null || true)
    case "$code" in 2?? | 5??) return 0 ;; esac
    sleep 0.2
  done
  return 1
}

# 파일의 <offset> 바이트 뒤에 고정 문자열이 나올 때까지(초)
# 빈 글은 아무 줄에나 맞으므로 기다리지 않고 실패한다
wait_text() { # wait_text <file> <offset> <text> <seconds>
  local i t
  [ -n "$3" ] || return 1
  for i in $(seq 1 $(($4 * 5))); do
    # pipefail 아래에서는 grep -q 를 파이프 끝에 두지 않는다(tests/test_shell_pipefail.py) — 다 받아서 찾는다
    t=$(tail -c "+$(($2 + 1))" "$1" 2>/dev/null || true)
    if grep -qF -- "$3" <<<"$t"; then return 0; fi
    sleep 0.2
  done
  return 1
}

# 판정 문장이 비었으면 그 단계는 모른다 — 생산자(h sentence)가 깨졌다
need_text() { # need_text <무엇> <글>
  [ -n "${2:-}" ] || unk "the harness could not build $1 (h sentence printed nothing)"
}

has_after() { # has_after <file> <offset> <text> → 1 · 0 (빈 글은 0)
  local t
  t=$(tail -c "+$(($2 + 1))" "$1" 2>/dev/null || true)
  if [ -n "$3" ] && grep -qF -- "$3" <<<"$t"; then echo 1; else echo 0; fi
}

size_of() { wc -c <"$1" 2>/dev/null | tr -d ' ' || echo 0; }

# 역할마다 HOME · XDG · 클라이언트 환경 — 자식 셸 안에서만 부른다
role_env() { # role_env <coord|worker|client|admin|web>
  case "$1" in
    coord) export HOME="$B/home" ;;
    worker)
      export HOME="$WH" XDG_CONFIG_HOME="$WH/xdg/config" XDG_DATA_HOME="$WH/xdg/data"
      export XDG_STATE_HOME="$WH/xdg/state" XDG_CACHE_HOME="$WH/xdg/cache"
      ;;
    client)
      export HOME="$CH" XDG_CONFIG_HOME="$CH/xdg/config" XDG_DATA_HOME="$CH/xdg/data"
      export XDG_STATE_HOME="$CH/xdg/state" XDG_CACHE_HOME="$CH/xdg/cache"
      export RCM_SERVER="$URL"
      RCM_TOKEN=$(cat "$CTOK")
      export RCM_TOKEN
      ;;
    admin)
      export HOME="$B/home" RCM_SERVER="$URL"
      RCM_TOKEN=$(cat "$ATOK")
      export RCM_TOKEN
      ;;
    web) export HOME="$REAL_HOME" ;;
    *) exit 2 ;;
  esac
}

# 자식 하나를 띄우고 pid · 시작 시각을 적는다 → SPAWNED. stderr 칸이 = 이면 stdout 과 같은 파일
spawn() { # spawn <이름> <stdout> <stderr|=> <역할> <명령…>
  local name=$1 o=$2 e=$3 role=$4
  shift 4
  if [ "$e" = "=" ]; then
    (
      role_env "$role"
      exec "$@"
    ) >"$o" 2>&1 </dev/null &
  else
    (
      role_env "$role"
      exec "$@"
    ) >"$o" 2>"$e" </dev/null &
  fi
  SPAWNED=$!
  printf '%s\t%s\t%s\n' "$name" "$SPAWNED" "$(proc_start "$SPAWNED")" >>"$RUN/procs.tsv"
}

recorded_start() { # recorded_start <pid>
  awk -F '\t' -v p="$1" '$2 == p { s = $3 } END { print s }' "$RUN/procs.tsv" 2>/dev/null || true
}

alive() { # alive <pid> → 0 이면 띄운 그 프로세스가 아직 돈다
  is_ours "${1:-}" "$(recorded_start "${1:-}")"
}

# 끝날 때까지(초) 기다리고 종료 코드를 EXIT_RC 에. 안 끝나면 EXIT_RC=none
wait_exit() { # wait_exit <pid> <seconds>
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

# 띄운 그 프로세스에만 TERM, 10초 안에 안 끝나면 KILL. 그다음 거둔다
stop_proc() { # stop_proc <pid>
  local pid=${1:-} rec i
  [ -n "$pid" ] || return 0
  rec=$(recorded_start "$pid")
  if is_ours "$pid" "$rec"; then
    kill -TERM "$pid" 2>/dev/null || true
    for i in $(seq 1 50); do
      proc_gone "$pid" && break
      sleep 0.2
    done
    if is_ours "$pid" "$rec"; then kill -KILL "$pid" 2>/dev/null || true; fi
  fi
  wait "$pid" 2>/dev/null || true
}

# 웹 도우미가 띄운 Chrome — 명령줄에 이 실행의 프로필 폴더가 있을 때만 기록해 멈춘다(도우미가 못 닫았을 때)
stop_chrome() {
  local pid cmd
  pid=$(tr -d ' \n' <"$RUN/web/chrome.pid" 2>/dev/null || true)
  case "$pid" in "" | *[!0-9]*) return 0 ;; esac
  proc_gone "$pid" && return 0
  cmd=$(ps -ww -o command= -p "$pid" 2>/dev/null || true)
  case "$cmd" in *"--user-data-dir=$RUN/web/chrome"*) ;; *) return 0 ;; esac
  printf '%s\t%s\t%s\n' chrome "$pid" "$(proc_start "$pid")" >>"$RUN/procs.tsv"
  log "the web helper left Chrome pid $pid running — stopping it"
  stop_proc "$pid"
}

stop_all() {
  local p
  [ -n "${RUN:-}" ] || return 0
  [ -d "$RUN/web" ] && stop_chrome
  [ -d "$RUN/relay" ] && : >"$RUN/relay/quit" 2>/dev/null || true
  [ -d "$RUN/imp" ] && : >"$RUN/imp/quit" 2>/dev/null || true
  if [ -s "$RUN/procs.tsv" ]; then
    for p in $(cut -f2 "$RUN/procs.tsv"); do stop_proc "$p"; done
  fi
}

leftovers() { # leftovers → 아직 도는 기록된 프로세스 수
  local n=0 p
  for p in $(cut -f2 "$RUN/procs.tsv" 2>/dev/null); do
    if alive "$p"; then n=$((n + 1)); fi
  done
  echo "$n"
}

# 중계를 바꾼다 — 상태 파일의 gen 이 그 번호가 될 때까지 기다린다
relay_set() { # relay_set <open|refuse> <upstream 호스트:포트>
  local i
  RSEQ=$((RSEQ + 1))
  printf '%s %s %s\n' "$RSEQ" "$1" "$2" >"$RUN/relay/want.tmp"
  mv "$RUN/relay/want.tmp" "$RUN/relay/want"
  for i in $(seq 1 100); do
    grep -qF "gen=$RSEQ mode=$1 upstream=$2 " "$RUN/relay/state" 2>/dev/null && return 0
    sleep 0.1
  done
  log "relay did not take '$1 $2'"
  return 1
}

relay_start() { # relay_start <listen port> <upstream 호스트:포트>
  mkdir -p "$RUN/relay"
  RSEQ=0
  spawn relay "$OUT/relay.log" = coord "$PY" -I "$H" relay "$RUN/relay" "$1" "$2"
  R_PID=$SPAWNED
  wait_file "$RUN/relay/state" 10
}

impostor_start() { # impostor_start <host> <port>
  mkdir -p "$RUN/imp"
  spawn impostor "$OUT/impostor.log" = coord "$PY" -I "$H" impostor "$RUN/imp" "$1" "$2"
  I_PID=$SPAWNED
  wait_file "$RUN/imp/port" 10
}

new_token() { # new_token <file> <name> [--admin]
  local file=$1
  shift
  (umask 077 && (role_env coord && exec "$RCM" token --config "$CONF" add "$@") 2>>"$OUT/token.err" |
    tail -1 >"$file") || true
  [ -s "$file" ]
}

submit() { # submit <프리셋> → 잡 번호(못 하면 빈 줄). 원문(cancel_token 이 있다)은 run/ 에만
  local rc=0 n=$((SUBMITS + 1))
  SUBMITS=$n
  (cd "$SRC" && role_env client && exec "$RCM" --no-follow run "$1" --by acceptance --no-wait --no-join) \
    >"$RUN/submit-$n.json" 2>>"$OUT/submit.err" || rc=$?
  if [ "$rc" != 0 ]; then
    log "rcm run $1 exited $rc: $(tail -1 "$OUT/submit.err")"
    echo ""
    return 0
  fi
  h jobid <"$RUN/submit-$n.json"
}

rwait() { # rwait <잡> <초> <이름> → RW_RC
  RW_RC=0
  (role_env client && exec "$RCM" --no-follow wait --job "$1" --timeout "$2") \
    >"$OUT/$3.out" 2>"$OUT/$3.err" || RW_RC=$?
}

wait_worker_state() { # wait_worker_state <상태> <초> → 0 이면 그 상태가 보였다
  local i got
  for i in $(seq 1 $(($2 * 2))); do
    got=$(h workerstate "$URL" "$CTOK" "$WNAME" 2>/dev/null || echo unknown)
    case ",$got," in *",$1,"*) return 0 ;; esac
    sleep 0.5
  done
  return 1
}

# ── 단계 ────────────────────────────────────────────────────────────────────

# PI31-a~d: 창을 열고, 워커가 그 코드로 짝짓고, 양쪽 완료 줄과 token list
step_pair() {
  local scr="$RUN/pair.screen" err="$OUT/pair.err" printed code rc info line
  log "PI31: rcm pair --worker --name $WNAME --ttl $PAIR_TTL (admin token, $URL)"
  spawn pair "$scr" "$err" admin "$RCM" --no-follow pair --worker --name "$WNAME" --ttl "$PAIR_TTL"
  PAIR_PID=$SPAWNED
  if ! wait_text "$scr" 0 "expires: " 30; then
    bad "rcm pair printed no window within 30 s: $(tail -1 "$err" 2>/dev/null)"
    judge PI31-a ""
    return 1
  fi
  grep -Eq '^pairing code: [A-Z2-7]{5}-[A-Z2-7]{5}$' "$scr" || bad "no 'pairing code: XXXXX-XXXXX' line"
  line="kind: worker · pool: default · name: $WNAME · presets that can go there: $DEFAULT_PRESETS"
  grep -qxF -- "$line" "$scr" || bad "no line '$line'"
  printed=$(sed -n 's/^on the worker: rcm setup --role worker --pair --server //p' "$scr" | sed -n 1p)
  [ "$printed" = "$RURL" ] || bad "the printed URL is '$printed', not the public_url $RURL"
  grep -Eq '^expires: .+ local time \(in '"$PAIR_TTL"' min\)$' "$scr" || bad "no 'expires: … local time (in $PAIR_TTL min)' line"
  grep -qF "waiting for the worker to use the code — Ctrl-C closes the window" "$err" ||
    bad "stderr has no waiting line"
  if grep -q '^warning:' "$err"; then bad "stderr has a warning on a loopback URL: $(grep '^warning:' "$err" | sed -n 1p)"; fi
  judge PI31-a "window: code line · kind worker · pool default · name $WNAME · $DEFAULT_PRESETS preset(s) · URL $printed · expires in $PAIR_TTL min · no warning"

  # 워커 쪽: 화면의 코드 한 줄을 stdin 으로(코드는 이 셸 변수에만 잠깐 있다)
  log "PI31: rcm setup --role worker --pair --server $printed (code on stdin, HOME=<whome>)"
  code=$(sed -n 's/^pairing code: //p' "$scr" | sed -n 1p)
  rc=0
  printf '%s\n' "$code" | (role_env worker && exec "$RCM" setup --role worker --pair --server "$printed" \
    --lanes 1 --label "$LABEL" --yes --config "$WCONF") >"$OUT/setup.out" 2>"$OUT/setup.err" || rc=$?
  code=""
  [ "$rc" = 0 ] || bad "setup exited $rc: $(grep -v '^warning' "$OUT/setup.err" | tail -1)"
  [ "$(sed -n 1p "$OUT/setup.out")" = "$WCONF" ] || bad "setup stdout line 1 is not the config path"
  line="paired with $printed as '$WNAME' · pool default · $DEFAULT_PRESETS presets can come here · results go back to the coordinator and the requester's rcm wait gets them"
  grep -qxF -- "$line" "$OUT/setup.err" || bad "setup stderr has no line '$line'"
  grep -q '^then: start the service, then run `' "$OUT/setup.err" || bad "setup stderr has no 'then: start the service' line"
  if [ -f "$WCONF" ]; then
    info=$(h tomlinfo "$WCONF")
    [ "$(kv mode "$info")" = 0o600 ] || bad "worker.toml mode is $(kv mode "$info")"
    [ "$(kv server "$info")" = "$printed" ] || bad "worker.toml server is $(kv server "$info")"
    [ "$(kv name "$info")" = "$WNAME" ] || bad "worker.toml name is $(kv name "$info")"
    [ "$(kv pool "$info")" = default ] || bad "worker.toml pool is $(kv pool "$info")"
    [ "$(kv token "$info")" = present ] || bad "worker.toml has no token"
    [ "$(kv pair_secret "$info")" = ok ] || bad "worker.toml pair_secret is not <hex32>:<hex64>"
  else
    bad "setup wrote no $WCONF"
  fi
  judge PI31-b "setup exit 0 · 'paired with … as '$WNAME' · pool default · $DEFAULT_PRESETS presets can come here …' · worker.toml 0600 with server, name, pool, token and a well-formed pair_secret"

  # 코디네이터 쪽 완료 줄
  if wait_exit "$PAIR_PID" 30; then
    [ "$EXIT_RC" = 0 ] || bad "rcm pair exited $EXIT_RC: $(tail -1 "$err")"
  else
    bad "rcm pair still waiting 30 s after setup"
  fi
  grep -Eq "^paired: worker '$WNAME' · pool default · host [^ ]+ · from 127\.0\.0\.1 · at .+ local time$" "$scr" ||
    bad "no 'paired: worker '$WNAME' · pool default · host … · from 127.0.0.1 · at … local time' line"
  if grep -Eq "^paired: .* · host — · " "$scr"; then bad "the completion line has no host name"; fi
  line="next: rcm machines shows it once its service runs · not the machine you meant: rcm token revoke $WNAME"
  grep -qxF -- "$line" "$scr" || bad "no line '$line'"
  judge PI31-c "rcm pair exit 0 · 'paired: worker '$WNAME' · pool default · host <host> · from 127.0.0.1 · at … local time' · 'next: rcm machines … rcm token revoke $WNAME'"

  (role_env coord && exec "$RCM" token --config "$CONF" list) >"$OUT/token-list.txt" 2>&1 || bad "rcm token list failed"
  line=$(grep -E "^ *$WNAME " "$OUT/token-list.txt" | sed -n 1p || true)
  [ -n "$line" ] || bad "rcm token list has no row for $WNAME"
  case "$line" in *"@ 127.0.0.1"*) ;; *) bad "the $WNAME row has no 'paired from … @ 127.0.0.1'" ;; esac
  judge PI31-d "rcm token list: the $WNAME row says paired from <host> @ 127.0.0.1"
  [ "$(word_of PI31-b)" = PASS ]
}

# PI31-e: 워커를 띄워 기본 풀 잡 하나
step_job1() {
  local jid facts
  log "PI31: rcm worker --config <whome>/cfg/worker.toml"
  spawn worker "$OUT/worker.log" = worker "$RCM" --no-follow worker --config "$WCONF"
  W_PID=$SPAWNED
  if ! wait_worker_state idle 40; then
    bad "the worker never showed idle in /api/status (out/worker.log: $(tail -1 "$OUT/worker.log"))"
    judge PI31-e ""
    return 1
  fi
  jid=$(submit "$PRESET")
  if [ -z "$jid" ]; then
    bad "rcm run $PRESET failed (out/submit.err)"
    judge PI31-e ""
    return 1
  fi
  JOB1=$jid
  rwait "$jid" 90 wait-job1
  [ "$RW_RC" = 0 ] || bad "rcm wait --job $jid exited $RW_RC"
  facts=$(h job "$URL" "$CTOK" "$jid")
  [ "$(kv state "$facts")" = succeeded ] || bad "job #$jid is $(kv state "$facts")"
  [ "$(kv worker "$facts")" = "$WNAME" ] || bad "job #$jid ran on '$(kv worker "$facts")', not $WNAME"
  judge PI31-e "worker idle · job #$jid ($PRESET, pool default) succeeded on $WNAME · rcm wait 0"
  [ "$(word_of PI31-e)" = PASS ]
}

# PI32-a~d: 주소 뒤를 위장 서버로
step_impostor() {
  local off j2 j4 imp n i facts st rc doc dj2 j2_seen alive_before
  j2=$(h sentence j2 "$RURL")
  j4=$(h sentence j4 "$RURL")
  dj2=$(h sentence j2doctor "$RURL")
  need_text "the J2 sentence" "$j2"
  need_text "the J4 sentence" "$j4"
  need_text "the doctor J2 sentence" "$dj2"
  if [ -n "$UNK" ]; then
    judge PI32-a ""
    return 1
  fi
  log "PI32: impostor on $IHOST:$IP (its own pair.key)"
  if ! impostor_start "$IHOST" "$IP"; then
    bad "the impostor did not start (out/impostor.log)"
    judge PI32-a ""
    return 1
  fi
  off=$(size_of "$OUT/worker.log")
  IMP_OFF=$off
  log "PI32: relay refuses — the coordinator is gone from $RURL"
  relay_set refuse "127.0.0.1:$P" || bad "the relay did not refuse"
  if ! wait_text "$OUT/worker.log" "$off" "$j4" 40; then
    unk "the worker logged no J4 line within 40 s after the address went away — not moving the address"
    judge PI32-a ""
    return 1
  fi
  log "PI32: the worker went back to unverified (J4); $RURL now leads to the impostor"
  relay_set open "$IHOST:$IP" || bad "the relay did not open to the impostor"
  n=0
  for i in $(seq 1 120); do
    n=$(kv hello "$(h implog "$RUN/imp")")
    [ "${n:-0}" -ge 2 ] && break
    sleep 0.5
  done
  WORKER_HELLOS=${n:-0}
  [ "${n:-0}" -ge 2 ] || bad "the impostor got ${n:-0} hello(s) from the worker in 60 s, not 2 or more"
  # 워커 쪽 사실(J2 문장 · 살아 있음 · 상태 파일)은 검사 명령을 돌리기 전에 모으고 PI32-b 가 판정한다
  j2_seen=0
  wait_text "$OUT/worker.log" "$off" "$j2" 10 && j2_seen=1
  alive_before=0
  alive "$W_PID" && alive_before=1
  hf_take "$RUN/helper-fail.a"
  facts=$(HOME="$WH" h pairstate "$WCONF")
  hf_take "$RUN/helper-fail.b"
  hf_give "$RUN/helper-fail.a"
  printf '%s\n' "$facts" >"$OUT/pair-state-impostor.txt"

  log "PI32: rcm worker --check and rcm doctor --role worker while the impostor holds the address"
  rc=0
  (role_env worker && exec "$RCM" --no-follow worker --config "$WCONF" --check) >"$OUT/worker-check.txt" 2>&1 || rc=$?
  CHECK_RC=$rc
  rc=0
  (role_env worker && exec "$RCM" --no-follow doctor --role worker --config "$WCONF" --json) \
    >"$OUT/doctor.json" 2>"$OUT/doctor.err" || rc=$?
  DOCTOR_RC=$rc
  imp=$(h implog "$RUN/imp")
  printf '%s\n' "$imp" >"$OUT/impostor-requests.txt"
  [ "$(kv other "$imp")" = 0 ] || bad "the impostor got $(kv other "$imp") request(s) other than POST /pair/hello: $(printf '%s\n' "$imp" | sed -n 's/^other_routes=//p')"
  [ "$(kv auth "$imp")" = 0 ] || bad "$(kv auth "$imp") request(s) to the impostor carried an Authorization header"
  [ "$(kv requests "$imp")" -gt 0 ] 2>/dev/null || unk "the impostor log is empty"
  judge PI32-a "impostor log: $(kv requests "$imp") request(s), all POST /pair/hello, Authorization 0 · the worker said hello $WORKER_HELLOS times before the checks"

  hf_give "$RUN/helper-fail.b"
  [ "$alive_before" = 1 ] || bad "the worker process was gone before the checks"
  alive "$W_PID" || bad "the worker exited while the impostor held the address"
  [ "$j2_seen" = 1 ] || bad "the worker log has no J2 sentence within 10 s of the impostor's hellos"
  [ "$(kv identity "$facts")" = failing ] || bad "state file server_identity is $(kv identity "$facts")"
  [ "$(kv reason "$facts")" = hello_bad_mac ] || bad "state file reason is $(kv reason "$facts")"
  judge PI32-b "worker pid $W_PID still running (before and after the checks) · J2 sentence in its log · state file (read before the checks) failing · hello_bad_mac"

  [ "$CHECK_RC" = 1 ] || bad "rcm worker --check exited $CHECK_RC, not 1"
  grep -qxF -- "FAIL  server identity $j2" "$OUT/worker-check.txt" || bad "no 'FAIL  server identity <J2>' row"
  for st in server token presets; do
    grep -Eq "^warn +$st +— skipped: server not verified$" "$OUT/worker-check.txt" ||
      bad "the $st row is not 'skipped: server not verified'"
  done
  judge PI32-c "rcm worker --check exit 1 · 'FAIL  server identity <J2>' · server, token and presets skipped"

  doc=$(h doctor "$OUT/doctor.json" "$dj2")
  [ "$(kv json "$doc")" = ok ] || unk "rcm doctor printed no JSON (exit $DOCTOR_RC: $(tail -1 "$OUT/doctor.err"))"
  [ "$DOCTOR_RC" = 1 ] || bad "rcm doctor exited $DOCTOR_RC, not 1"
  [ "$(kv identity "$doc")" = failing ] || bad "pairing.server_identity is $(kv identity "$doc")"
  [ "$(kv reason "$doc")" = hello_bad_mac ] || bad "pairing.reason is $(kv reason "$doc")"
  [ "$(kv j2_problem "$doc")" = 1 ] || bad "problems has no J2 sentence for the worker role"
  judge PI32-d "rcm doctor --role worker exit 1 · pairing.server_identity failing · reason hello_bad_mac · J2 sentence in problems"
  return 0
}

# PI32-e · PI32-web: 위장 서버를 내리고 주소를 되돌린다. 웹 화면이 그동안 새 잡을 본다
step_back() {
  local off again ready jid facts w
  again=$(h sentence again "$RURL")
  need_text "the 'verified again' sentence" "$again"
  off=$(size_of "$OUT/worker.log")
  log "PI32: impostor down, $RURL leads to the coordinator again"
  : >"$RUN/imp/quit"
  stop_proc "$I_PID"
  relay_set open "127.0.0.1:$P" || bad "the relay did not open to the coordinator"
  if [ -n "$again" ] && ! wait_text "$OUT/worker.log" "$off" "$again" 120; then
    bad "no '$again' within 120 s"
  fi
  alive "$W_PID" || bad "the worker process is not the one started before the impostor"
  wait_worker_state idle 60 || bad "the worker is not idle again in /api/status within 60 s"

  log "PI32-web: CDP Chrome on $URL (390 px en · SSE, then 1280 px ko · polling)"
  mkdir -p "$RUN/web"
  spawn web "$OUT/web.log" "$OUT/web.err" web "$PY" -I "$H" web "$URL" "$RUN/web" "$CTOK" "$CNAME"
  WEB_PID=$SPAWNED
  wait_file "$RUN/web/ready" 90 || true
  ready=$(cat "$RUN/web/ready" 2>/dev/null || echo none)
  jid=$(submit "$PRESET")
  [ -n "$jid" ] && printf '%s\n' "$jid" >"$RUN/web/job"
  if [ -n "$jid" ]; then
    rwait "$jid" 90 wait-job2
    [ "$RW_RC" = 0 ] || bad "rcm wait --job $jid exited $RW_RC"
    facts=$(h job "$URL" "$CTOK" "$jid")
    [ "$(kv state "$facts")" = succeeded ] || bad "job #$jid is $(kv state "$facts")"
    [ "$(kv worker "$facts")" = "$WNAME" ] || bad "job #$jid ran on '$(kv worker "$facts")', not $WNAME"
  else
    bad "rcm run $PRESET failed after the address came back (out/submit.err)"
  fi
  judge PI32-e "same worker pid $W_PID logged '$again' with no restart · idle again · job #${jid:-?} succeeded on $WNAME · rcm wait 0"

  wait_exit "$WEB_PID" 150 || stop_proc "$WEB_PID"
  stop_chrome
  w=$(tr '\n' ' ' <"$OUT/web.log" 2>/dev/null || true)
  case "$(kv web "$w")" in
    ok) ;;
    "") unk "the web helper printed nothing (ready: $ready, out/web.err)" ;;
    *) unk "web: $(sed -n 's/^web=//p' "$OUT/web.log" | sed -n 1p)" ;;
  esac
  if [ "$(kv web "$w")" = ok ]; then
    [ "$(kv en_width "$w")" = 390 ] || bad "the phone width inside the page is $(kv en_width "$w"), not 390"
    case "$(sed -n 's/^token_status=//p' "$OUT/web.log")" in "ok · $CNAME"*) ;; *) bad "token status is '$(sed -n 's/^token_status=//p' "$OUT/web.log")'" ;; esac
    [ "$(kv dialog_opened "$w")" = True ] || bad "the token dialog did not open"
    [ "$(kv dialog_closed "$w")" = True ] || bad "the token dialog did not close after a good token"
    [ "$(kv stored "$w")" = True ] || bad "localStorage does not hold the token"
    case "$(sed -n 's/^button=//p' "$OUT/web.log")" in *"$CNAME"*) ;; *) bad "the token button does not name $CNAME" ;; esac
    [ "$(kv job_absent_at_ready "$w")" = True ] || bad "job #${jid:-?} was already on the page when it was ready"
    [ "$(kv sse_connections "$w")" -ge 1 ] 2>/dev/null ||
      bad "the server counted $(kv sse_connections "$w") SSE connection(s) while the en page was open"
    [ "$(kv job_row "$w")" = True ] || bad "job #${jid:-?} never appeared on the open page"
    [ "$(kv no_reload "$w")" = True ] || bad "the page reloaded before the job appeared"
    [ "$(kv en_errors "$w")" = 0 ] || bad "en page errors: $(kv en_errors "$w")"
    [ "$(kv ko_width "$w")" = 1280 ] || bad "desktop width inside the page is $(kv ko_width "$w")"
    case "$(sed -n 's/^ko_button=//p' "$OUT/web.log")" in *"$CNAME"*) ;; *) bad "the ko page does not remember the token" ;; esac
    [ "$(kv ko_job_row "$w")" = True ] || bad "the ko page has no recent row for job #${jid:-?}"
    [ "$(kv ko_errors "$w")" = 0 ] || bad "ko page errors: $(kv ko_errors "$w")"
  fi
  judge PI32-web "390 px en (SSE, $(kv sse_connections "$w") stream(s) on the server): token accepted as $CNAME in $(kv token_seconds "$w") s, dialog closed, stored · job #${jid:-?} appeared in $(kv job_row_seconds "$w") s without a reload · errors 0 · 1280 px ko (polling): token remembered, row present, errors 0"
}

# PI31-f: 폐기
step_revoke() {
  local off j6 rc code facts
  j6=$(h sentence j6 "$RURL")
  need_text "the J6 sentence" "$j6"
  off=$(size_of "$OUT/worker.log")
  log "PI31: rcm token revoke $WNAME"
  rc=0
  (role_env coord && exec "$RCM" token --config "$CONF" revoke "$WNAME") >"$OUT/revoke.out" 2>&1 || rc=$?
  [ "$rc" = 0 ] || bad "rcm token revoke exited $rc"
  code=$(h status "$URL/worker/spec" "$WCONF")
  case "$code" in
    401) ;;
    "" | 0 | *[!0-9]*) unk "the revoked worker token got no HTTP answer on GET /worker/spec ('$code')" ;;
    *) bad "a call with the revoked worker token got $code, not 401" ;;
  esac
  if wait_exit "$W_PID" 90; then
    [ "$EXIT_RC" = 0 ] || bad "the worker exited $EXIT_RC, not 0"
  else
    bad "the worker still runs 90 s after the revoke"
  fi
  [ -z "$j6" ] || [ "$(has_after "$OUT/worker.log" "$off" "$j6")" = 1 ] || bad "the worker log has no J6 sentence"
  facts=$(HOME="$WH" h pairstate "$WCONF")
  printf '%s\n' "$facts" >"$OUT/pair-state-revoked.txt"
  case "$(kv last_terminal "$facts") $(kv exited_reason "$facts")" in
    *token_rejected*) ;;
    *) bad "the state file says last_terminal=$(kv last_terminal "$facts") exited=$(kv exited_reason "$facts")" ;;
  esac
  judge PI31-f "revoke exit 0 · the worker token gets 401 on GET /worker/spec · J6 sentence · worker exit $EXIT_RC · state file token_rejected"
}

# 비밀 찾기 한 번 — 결과 글을 stdout 에. 일부러 비밀을 담는 파일(워커 설정 · rcm pair 화면 ·
# 토큰 파일 · Chrome 프로필)만 뺀다. WCONF · RUN · OUT · ATOK · CTOK 를 읽는다. SCAN_MUST(한 줄에
# 경로 하나)의 파일은 꼭 읽어야 한다 — 못 읽으면 합계 줄의 must_missing 에 이름이 남는다
secret_scan() { # secret_scan <root…>
  local -a must=()
  local m
  while IFS= read -r m; do
    [ -n "$m" ] && must+=(--must "$m")
  done <<EOF
${SCAN_MUST:-}
EOF
  h scan --toml "$WCONF" --screen "$RUN/pair.screen" --tok "$ATOK" --tok "$CTOK" \
    --skip "$WCONF" --skip "$RUN/pair.screen" --skip "$RUN/tok" --skip "$RUN/web/chrome" \
    ${must[@]+"${must[@]}"} -- "$@"
}

# 꼭 읽어야 할 파일 — 이 실행에서 생긴 것만(앞 단계가 막히면 뒤 단계의 파일은 없다)
scan_must() {
  printf '%s\n' "$OUT/summary.txt" "$OUT/timeline.txt" "$OUT/server.log" "$RUN/relay/index.tsv" \
    "$RUN/relay/pair-capture.bin" "$SRV/rcm.sqlite3"
  [ -z "$W_PID" ] || printf '%s\n' "$OUT/worker.log"
  [ -z "$I_PID" ] || printf '%s\n' "$RUN/imp/index.tsv" "$RUN/imp/capture.bin"
}

# 비밀 찾기 결과 → bad · unk. 맞은 것이 있으면 FAIL. 합계가 없거나, 없는 뿌리 · 못 읽은 파일 ·
# 읽지 못한 필수 파일이 있거나, 읽은 파일이 0 이면 모른다 — 아무것도 못 본 찾기는 깨끗함이 아니다
scan_verdict() { # scan_verdict <secret_scan 의 글>
  local got=$1 tot hits n
  tot=$(printf '%s\n' "$got" | grep '^files=' | tail -1 || true)
  hits=$(kv hits "$tot")
  case "$hits" in
    "" | *[!0-9]*)
      unk "the scan printed no total"
      return 0
      ;;
    0) ;;
    *) bad "$hits hit(s): $(printf '%s\n' "$got" | grep '^hit' | sed -n 1,3p | tr '\n' ' ')" ;;
  esac
  n=$(kv missing_roots "$tot")
  [ "$n" = 0 ] || unk "${n:-?} scan root(s) do not exist: $(printf '%s\n' "$got" | grep '^missing_root' | cut -f2 | sed -n 1,3p | tr '\n' ' ')"
  n=$(kv unreadable "$tot")
  [ "$n" = 0 ] || unk "${n:-?} file(s) could not be read: $(printf '%s\n' "$got" | grep '^unreadable' | cut -f2 | sed -n 1,3p | tr '\n' ' ')"
  n=$(kv must_missing "$tot")
  [ "$n" = - ] || unk "required file(s) not read: ${n:-?}"
  n=$(kv read "$tot")
  [ "${n:-0}" -gt 0 ] 2>/dev/null || unk "the scan read no file"
}

# 마지막으로 out/ 에 쓴 뒤의 검사 — 0 깨끗, 1 맞음, 3 모름. out/ 에는 아무것도 쓰지 않는다
# (판정 줄 · 시각 줄 · 해시 목록까지 읽는다. 결과는 종료 코드와 stderr 로만 알린다)
final_check() { # final_check <out>
  local got
  got=$(SCAN_MUST=$(printf '%s\n' "$1/summary.txt" "$1/timeline.txt") && secret_scan "$1" 2>&1)
  (
    BAD="" UNK=""
    scan_verdict "$got"
    [ "$(printf '%s\n' "$got" | sed -n 's/^missing=//p')" = - ] || unk "no needle for some kind"
    [ -z "$BAD" ] || exit 1
    [ -z "$UNK" ] || exit 3
    exit 0
  )
}

# PI31-g: 비밀 0건
step_scan() {
  local relay ctl got miss
  relay=$(h relaylog "$RUN/relay")
  printf '%s\n' "$relay" >"$OUT/relay-requests.txt"
  [ "$(kv exchange "$relay")" -ge 1 ] 2>/dev/null || unk "the relay saw no POST /pair/exchange — no exchange request was captured"
  [ "$(kv captured "$relay")" -ge 1 ] 2>/dev/null || unk "the exchange capture is empty"
  ctl=$(h scan --control-file "$RUN/scan-control.bin" --toml "$WCONF" --screen "$RUN/pair.screen" --tok "$ATOK" --tok "$CTOK" -- 2>&1)
  miss=$(printf '%s\n' "$ctl" | sed -n 's/^missing=//p')
  [ "$miss" = - ] || unk "the scan has no needle for: $miss"
  [ "$(printf '%s\n' "$ctl" | sed -n 's/^control_missed=//p')" = - ] ||
    unk "the scan did not find its own planted control for: $(printf '%s\n' "$ctl" | sed -n 's/^control_missed=//p')"
  h redact "$RUN/pair.screen" "$OUT/pair.screen.txt"
  got=$(SCAN_MUST=$(scan_must) && secret_scan "$OUT" "$RUN" "$SRV" "$WH" "$CH" "$B/home" 2>&1 | sed "s|$B|<base>|g")
  printf '%s\n' "$got" >"$RUN/secret-scan.txt"
  scan_verdict "$got"
  judge PI31-g "exchange captured ($(kv exchange "$relay") POST /pair/exchange) · $(kv read "$(printf '%s\n' "$got" | grep '^files=' | tail -1)") file(s) read for code, token, pair_secret and the test tokens: 0 hits, 0 unreadable, every required file read · skipped by design: worker.toml, the pair screen, the token files, the Chrome profile · the control written to a file was found"
  cp "$RUN/secret-scan.txt" "$OUT/secret-scan.txt"
}

# ── 설정 ────────────────────────────────────────────────────────────────────

write_server_toml() {
  {
    printf '[server]\nbind = "127.0.0.1"\nport = %s\ndata_dir = "%s"\nadvertise = false\nlanes = 0\n' "$P" "$SRV"
    printf 'public_url = "%s"\nworker_timeout_seconds = %s\nworker_heartbeat_seconds = %s\n' "$RURL" "$T" "$HB"
    printf 'admission = "always"\n'
    printf '\n[[presets]]\nname = "%s"\ndescription = "Fake preset: prints one step marker and exits 0"\n' "$PRESET"
    printf 'argv = ["sh", "-c", "echo ::rcm::step::hello; echo m5tc-ok"]\ntimeout_seconds = 60\n'
    printf '\n[[presets]]\nname = "m5tc-other"\npool = "%s"\n' "$OTHER_POOL"
    printf 'argv = ["sh", "-c", "echo other"]\ntimeout_seconds = 60\n'
  } >"$CONF"
}

# ── 정리 ────────────────────────────────────────────────────────────────────

# 이 실행이 만든 작업 폴더만 지운다(표지 파일의 무작위 값이 같을 때만). out/ 는 남긴다
remove_own() { # remove_own [none] — none 이면 out/ 까지(사전 검사에서 멈춘 실행). M5TC_KEEP=all 이 이긴다
  local keep=${1:-${M5TC_KEEP:-out}} d
  [ "${M5TC_KEEP:-}" = all ] && keep=all
  [ -n "${B:-}" ] && [ -n "${RID:-}" ] || return 0
  [ "$keep" = all ] && {
    log "M5TC_KEEP=all: kept <base>"
    return 0
  }
  is_test_base "$B" "$REAL_HOME" || return 0
  [ "$(cat "$B/.m5tc-live" 2>/dev/null)" = "$RID" ] || return 0
  for d in "$B/run" "$B/srv" "$B/whome" "$B/chome" "$B/home" "$B/xdg" "$B/src" "$B/bin" "$CONF"; do
    is_inside "$d" "$B" && [ "$d" != "$B" ] || continue
    [ -e "$d" ] || [ -L "$d" ] || continue
    chmod -R u+w "$d" 2>/dev/null || true
    rm -r -- "$d" </dev/null 2>/dev/null || log "could not remove <base>/${d#"$B"/}"
  done
  if [ "$keep" = none ]; then
    rm -r -- "$OUT" "$B/.m5tc-live" </dev/null 2>/dev/null || true
    rmdir "$B" 2>/dev/null || true
  fi
}

on_exit() {
  local rc=$? w
  trap - EXIT
  # 정리 중의 두 번째 Ctrl-C · TERM 은 받지 않는다 — 정리를 끝까지 한다
  trap '' INT TERM
  stop_all
  if [ "${FINISHED:-0}" != 1 ] && [ "${PHASE:-pre}" = run ]; then
    case "$rc" in
      2 | 3 | 130) ;;
      *)
        # 뜻하지 않게 멈췄다(set -e 등). 판정 못 한 단계는 UNKNOWN 이고, FAIL 이 없으면 종료 3
        log "the harness stopped unexpectedly (exit $rc)"
        fill_missing "the harness stopped (exit $rc)" || true
        w=$(summary_rc "$OUT/summary.txt")
        if [ "$w" = 1 ]; then rc=1; else rc=3; fi
        ;;
    esac
  fi
  if [ "${FINISHED:-0}" != 1 ]; then
    if [ "$rc" = 2 ] && [ "${PHASE:-pre}" = pre ]; then remove_own none; else remove_own; fi
  fi
  exit "$rc"
}

# ── 자기 점검: rcm 없이 검출기만 ────────────────────────────────────────────────

self_test() {
  local s="$RUN/self" got v rc
  h fakesecrets "$s"
  got=$(h scan --toml "$s/worker.toml" --screen "$s/screen" --tok "$s/tok" -- "$s/logs")
  case "$(printf '%s\n' "$got" | grep '^hit' || true)" in
    *code=*pair_secret=*token=*) verdict SELF-scan PASS "the planted token, code (lower case, no dash) and pair_secret key were all found" ;;
    *) verdict SELF-scan FAIL "the planted secrets were not all found: $(printf '%s\n' "$got" | grep -E '^(hit|files)' | tr '\t\n' '  ')" ;;
  esac
  got=$(h scan --toml "$s/worker.toml" --screen "$s/screen" --tok "$s/tok" -- "$s/clean.log")
  case "$got" in *"hits=0"*) verdict SELF-clean PASS "a clean file has 0 hits" ;; *) verdict SELF-clean FAIL "a clean file: $got" ;; esac
  got=$(h scan --control-file "$s/control.bin" --toml "$s/worker.toml" --screen "$s/screen" --tok "$s/tok" --)
  v=$(printf '%s\n' "$got" | sed -n 's/^control_missed=//p')
  if [ "$v" = - ]; then verdict SELF-control PASS "the control written to a file and read back the same way finds every kind"; else verdict SELF-control FAIL "the control missed: $v"; fi

  # 아무것도 못 본 찾기는 깨끗함이 아니다: 없는 뿌리 · 못 읽는 파일 · 꼭 봐야 할 파일이 빠짐
  printf 'x\n' >"$s/locked.log"
  chmod 000 "$s/locked.log"
  got=$(h scan --toml "$s/worker.toml" --screen "$s/screen" --tok "$s/tok" \
    --must "$s/logs/planted.log" -- "$s/nowhere" "$s/locked.log")
  chmod 600 "$s/locked.log"
  BAD="" UNK=""
  scan_verdict "$got"
  v=PASS
  [ -n "$UNK" ] && v=UNKNOWN
  [ -n "$BAD" ] && v=FAIL
  # 셋 다 따로 잡아야 한다(하나만 잡고 나머지를 놓치는 판정을 막는다)
  case "$UNK" in *"do not exist"*) ;; *) v="$v without the missing root" ;; esac
  case "$UNK" in *"could not be read"*) ;; *) v="$v without the unreadable file" ;; esac
  case "$UNK" in *"required file"*) ;; *) v="$v without the required file" ;; esac
  BAD="" UNK=""
  if [ "$v" = UNKNOWN ]; then
    verdict SELF-blind PASS "a scan with a missing root, an unreadable file and a required file it never read is UNKNOWN"
  else
    verdict SELF-blind FAIL "a scan that read nothing (missing root, unreadable file, required file not read) was judged $v: $(printf '%s\n' "$got" | grep -E '^(unreadable|files)' | tr '\t\n' '  ')"
  fi

  # out/summary.txt 는 bad · unk 의 자유 글을 담는다 — 비밀 찾기가 빼면 안 된다. 마지막으로 out/ 에
  # 쓴 뒤의 검사(final_check)는 심은 비밀이 있는 out/ 에서 1, 깨끗한 out/ 에서 0 이어야 한다
  mkdir -p "$s/fake/out" "$s/fake/run" "$s/clean/out"
  cp "$s/screen" "$s/fake/run/pair.screen"
  cp "$s/logs/planted.log" "$s/fake/out/summary.txt"
  cp "$s/logs/planted.log" "$s/fake/out/timeline.txt"
  printf 'PI31-a    PASS    nothing secret\n' >"$s/clean/out/summary.txt"
  printf '00:00:00 nothing secret\n' >"$s/clean/out/timeline.txt"
  got=$(WCONF="$s/worker.toml" RUN="$s/fake/run" OUT="$s/fake/out" ATOK="$s/tok" CTOK="$s/tok" &&
    secret_scan "$s/fake/out")
  if grep -q "^hit"$'\t'".*/summary.txt"$'\t' <<<"$got"; then
    verdict SELF-summary PASS "the evidence scan reads out/summary.txt (a planted secret there is found)"
  else
    verdict SELF-summary FAIL "a secret planted in out/summary.txt was not found: $(printf '%s\n' "$got" | grep -E '^(hit|files)' | tr '\t\n' '  ')"
  fi
  rc=0
  (WCONF="$s/worker.toml" RUN="$s/fake/run" OUT="$s/fake/out" ATOK="$s/tok" CTOK="$s/tok" &&
    final_check "$s/fake/out") || rc=$?
  v=0
  (WCONF="$s/worker.toml" RUN="$s/fake/run" OUT="$s/clean/out" ATOK="$s/tok" CTOK="$s/tok" &&
    final_check "$s/clean/out") || v=$?
  if [ "$rc" = 1 ] && [ "$v" = 0 ]; then
    verdict SELF-final PASS "the check after the last write finds a planted secret in out/ (1) and passes a clean out/ (0)"
  else
    verdict SELF-final FAIL "the check after the last write gave $rc for a planted secret (want 1) and $v for a clean out/ (want 0)"
  fi

  # 도우미가 죽으면(파이썬 예외 · 모르는 명령) 그 단계는 FAIL 도 하네스 중단도 아니고 UNKNOWN 이다
  mkdir -p "$s/judge"
  : >"$s/judge/summary.txt"
  v=$( (OUT="$s/judge" && h no-such-command 2>/dev/null && judge SELF-x "nothing failed" >/dev/null &&
    word_of SELF-x) || true)
  if [ "$v" = UNKNOWN ]; then
    verdict SELF-helper PASS "a step whose helper exited non-zero is UNKNOWN and the harness goes on"
  else
    verdict SELF-helper FAIL "a step whose helper exited non-zero was judged '${v:-nothing — the harness stopped}', not UNKNOWN"
  fi

  # 빈 문장은 아무 줄에나 맞는다 — 기다림 · 찾기는 실패하고, 단계는 UNKNOWN 이어야 한다
  printf 'any line\n' >"$s/any.log"
  v=""
  if wait_text "$s/any.log" 0 "" 1; then v="wait_text matched an empty text"; fi
  [ "$(has_after "$s/any.log" 0 "")" = 0 ] || v="$v ; has_after matched an empty text"
  BAD="" UNK=""
  need_text "the J2 sentence" ""
  [ -n "$UNK" ] || v="$v ; an empty sentence left the step without an UNKNOWN"
  BAD="" UNK=""
  if [ -z "$v" ]; then
    verdict SELF-empty PASS "an empty sentence matches nothing and makes the step UNKNOWN"
  else
    verdict SELF-empty FAIL "${v# ; }"
  fi

  impostor_start "$IHOST" "$IP" || {
    verdict SELF-impostor FAIL "the impostor did not start (out/impostor.log)"
    return 0
  }
  relay_start "$RP" "$IHOST:$IP" || {
    verdict SELF-relay FAIL "the relay did not start (out/relay.log)"
    return 0
  }
  got=$(h hello "$RURL")
  [ "$(kv verdict "$got")" = mismatch ] || BAD="hello through the relay: $got (want mismatch)"
  got=$(h poke "$RURL/worker/heartbeat" "$s/tok")
  got=$(h implog "$RUN/imp")
  [ "$(kv hello "$got")" = 1 ] || BAD="$BAD ; impostor hello count $(kv hello "$got")"
  [ "$(kv other "$got")" = 1 ] || BAD="$BAD ; impostor other count $(kv other "$got")"
  [ "$(kv auth "$got")" = 1 ] || BAD="$BAD ; impostor counted $(kv auth "$got") Authorization header(s), not 1"
  judge SELF-impostor "the impostor answers a well-formed hello that does not verify (J2), and its log counts the request with an Authorization header"
  got=$(h scan --toml "$s/worker.toml" --screen "$s/screen" --tok "$s/tok" -- "$RUN/imp/capture.bin")
  case "$got" in *"token:tok=1"*) verdict SELF-capture PASS "the impostor capture holds the poked token, so a leak would be found" ;; *) verdict SELF-capture FAIL "the impostor capture scan: $(printf '%s\n' "$got" | tr '\t\n' '  ')" ;; esac
  got=$(h relaylog "$RUN/relay")
  [ "$(kv hello "$got")" = 1 ] && [ "$(kv captured "$got")" = 1 ] || BAD="relay log: $got (want hello=1 captured=1)"
  relay_set refuse "$IHOST:$IP" || BAD="$BAD ; refuse not applied"
  got=$(h hello "$RURL")
  [ "$(kv status "$got")" = 0 ] || BAD="$BAD ; hello while refusing: $got (want status 0)"
  relay_set open "$IHOST:$IP" || BAD="$BAD ; open not applied"
  got=$(h hello "$RURL")
  [ "$(kv verdict "$got")" = mismatch ] || BAD="$BAD ; hello after reopening: $got"
  judge SELF-relay "the relay logs and captures /pair/* only, refuses connections and opens again on the same port"

  # 중계는 받은 호스트로 건다: 위장 서버가 없는 쪽 호스트(같은 포트)로 보내면 hello 가 닿지 않는다
  v=127.0.0.2
  [ "$IHOST" = 127.0.0.2 ] && v=127.0.0.1
  relay_set open "$v:$IP" || BAD="open to $v:$IP not applied"
  got=$(h hello "$RURL")
  [ "$(kv status "$got")" = 0 ] || BAD="$BAD ; told to dial $v:$IP (nobody there), the relay reached a server: $got"
  relay_set open "$IHOST:$IP" || BAD="$BAD ; open to $IHOST:$IP not applied"
  got=$(h hello "$RURL")
  [ "$(kv verdict "$got")" = mismatch ] || BAD="$BAD ; hello to the impostor on $IHOST:$IP: $got"
  judge SELF-relayhost "the relay dials the host it is told: $v:$IP (nobody) is not reached, $IHOST:$IP (the impostor) is"

  # 셸 리다이렉트로 만든 파일(rcm pair 화면 · rcm run 의 원문)은 0600 이어야 한다
  spawn perm "$s/spawned.out" = coord sh -c 'echo x'
  wait "$SPAWNED" 2>/dev/null || true
  : >"$s/redirect.out"
  v="$(ls -l "$s/spawned.out" | cut -c1-10) $(ls -l "$s/redirect.out" | cut -c1-10)"
  if [ "$v" = "-rw------- -rw-------" ]; then
    verdict SELF-perm PASS "files the harness makes by redirection are 0600"
  else
    verdict SELF-perm FAIL "files made by redirection are '$v', not -rw-------"
  fi
  stop_all
  v=$(leftovers)
  if [ "$v" = 0 ]; then verdict CLEANUP PASS "every process this harness started is gone"; else verdict CLEANUP FAIL "$v process(es) still running"; fi
}

# ── main ────────────────────────────────────────────────────────────────────

usage() {
  echo "usage: m5tc_live.sh [--list | --self-test]" >&2
  exit 2
}

# 그 파이썬이 들여오는 remote_ci_monitor 의 __init__.py(실제 경로). 못 들여오면 빈 글
src_of() { # src_of <python>
  "$1" -I -c 'import os, remote_ci_monitor as m; print(os.path.realpath(m.__file__))' 2>/dev/null || true
}

pick_port() { # pick_port <제외 포트…> → 8870~8899 에서 빈 포트 하나
  local p x skip
  for p in $(seq "$PORT_LO" "$PORT_HI"); do
    skip=0
    for x in "$@"; do [ "$p" = "$x" ] && skip=1; done
    [ "$skip" = 0 ] || continue
    if port_free "$p"; then
      echo "$p"
      return 0
    fi
  done
  return 1
}

main() {
  local real_home=${HOME:-} mode=all rc fc
  case "${1:-}" in
    "") ;;
    --list)
      steps_table
      return 0
      ;;
    --self-test) mode=self ;;
    *) usage ;;
  esac
  case "$real_home" in /?*) ;; *) die "HOME must be an absolute path other than / ($real_home)" ;; esac
  [ -x "$PY" ] || die "no $PY — make the worktree's .venv first"
  [ -x "$RCM" ] || die "no $RCM — make the worktree's .venv first"
  # 이 체크아웃의 src/ 를 시험한다 — rcm(그 shebang 의 파이썬)과 도우미의 파이썬(M5TC_PY) 둘 다
  local want rpy
  want=$(cd "$M5TC_ROOT/src/remote_ci_monitor" 2>/dev/null && pwd -P)/__init__.py
  [ "$(src_of "$PY")" = "$want" ] ||
    die "$PY imports remote_ci_monitor from '$(src_of "$PY")', not this checkout's src/ (M5TC_PY)"
  rpy=$(sed -n '1s/^#![[:space:]]*\([^[:space:]]*\).*/\1/p' "$RCM")
  case "$(basename "${rpy:-none}")" in python*) ;; *) die "cannot tell which Python $RCM runs (shebang '${rpy:-none}')" ;; esac
  [ "$(src_of "$rpy")" = "$want" ] ||
    die "$RCM runs remote_ci_monitor from '$(src_of "$rpy")', not this checkout's src/"

  # 포트와 시험 폴더 검사가 먼저다 — 아무것도 만들기 전에 멈춘다
  if [ -n "${M5TC_PORT:-}" ]; then
    P=$M5TC_PORT
    is_test_port "$P" || die "M5TC_PORT $P is not a test port (8790-8899)"
    port_free "$P" || die "port $P is in use (or could not be checked)"
  else
    P=$(pick_port) || die "no free port in $PORT_LO-$PORT_HI"
  fi
  RP=$(pick_port "$P") || die "no free relay port in $PORT_LO-$PORT_HI"
  IP=$(pick_port "$P" "$RP") || die "no free impostor port in $PORT_LO-$PORT_HI"
  for x in "$P" "$RP" "$IP"; do is_test_port "$x" || die "port $x is not a test port"; done

  RID=$("$PY" -I -c 'import secrets; print(secrets.token_hex(4))')
  B=${M5TC_BASE:-$real_home/.local/share/$TEST_DIR_NAME/live-$RID}
  is_test_base "$B" "$real_home" || die "base $B is not ~/.local/share/$TEST_DIR_NAME/<name>"
  [ ! -e "$B" ] || die "$B exists — pick a new name (this harness never reuses a folder)"
  if is_inside "$B" /tmp || is_inside "$B" /private/tmp; then die "base $B is under /tmp"; fi
  LABEL="$TEST_LABEL_PREFIX$RID"
  is_test_label "$LABEL" || die "label $LABEL is not a test label"
  # 이 실행이 만드는 파일은 모두 0600 · 폴더는 0700 이다 — 셸 리다이렉트로 쓰는 rcm pair 화면(코드)과
  # rcm run 의 원문(cancel_token)도
  umask 077
  REAL_HOME=$real_home
  PHASE=pre
  FINISHED=0
  W_PID="" I_PID="" R_PID="" PAIR_PID="" WEB_PID=""
  OUT="$B/out"
  RUN="$B/run"
  SRV="$B/srv"
  WH="$B/whome"
  CH="$B/chome"
  SRC="$B/src"
  CONF="$B/server.toml"
  WCONF="$WH/cfg/worker.toml"
  H="$B/bin/m5tc_helper.py"
  URL="http://127.0.0.1:$P"
  RURL="http://127.0.0.1:$RP"
  CTOK="$RUN/tok/client"
  ATOK="$RUN/tok/admin"
  mkdir -p "$(dirname "$B")"
  mkdir "$B" || die "cannot create $B"
  printf '%s\n' "$RID" >"$B/.m5tc-live"
  # 폴더를 만든 바로 뒤부터 EXIT 트랩이 정리한다. 사전 검사(종료 2)에서 멈추면 out/ 까지 지운다
  trap on_exit EXIT
  trap 'exit 130' INT TERM
  mkdir -p "$OUT" "$B/home" "$B/xdg/config" "$B/xdg/data" "$B/xdg/state" "$B/xdg/cache" "$SRC" "$SRV" "$B/bin" \
    "$WH/xdg/config" "$WH/xdg/data" "$WH/xdg/state" "$WH/xdg/cache" "$CH/xdg/config" "$CH/xdg/data" \
    "$CH/xdg/state" "$CH/xdg/cache"
  (umask 077 && mkdir -p "$RUN/tok" "$WH/cfg")
  chmod 700 "$RUN"
  : >"$OUT/summary.txt"
  : >"$RUN/procs.tsv"
  FAILS=0
  SUBMITS=0
  BAD=""
  UNK=""
  write_helper "$B/bin"
  export M5TC_ROOT
  isolate_env "$B"
  cd "$B/home"
  env | grep -E '^(RCM_|XDG_|HOME=)' | sed "s|$REAL_HOME|<HOME>|g" | sort >"$OUT/env.txt" || true
  IHOST=127.0.0.1
  [ "$(h canbind 127.0.0.2)" = yes ] && IHOST=127.0.0.2
  log "base <HOME>${B#"$REAL_HOME"} · server $P · relay $RP · impostor $IHOST:$IP · $("$RCM" --version 2>/dev/null | tr -d '\n') · $(uname -sr) · mode $mode"

  if [ "$mode" = self ]; then
    PHASE=self
    self_test
    rc=$(summary_rc "$OUT/summary.txt")
    log "self-test done · $FAILS failed · exit $rc · results in <base>/out"
    return "$rc"
  fi

  write_server_toml
  why=$(check_server_toml "$CONF" "$P" "$SRV" "$RURL" "$B" "$REAL_HOME") || die "server.toml: $why"
  (cd "$SRC" && git init -q -b main && echo m5tc >README &&
    git -c user.name=acceptance -c user.email=acceptance@example.invalid add README &&
    git -c user.name=acceptance -c user.email=acceptance@example.invalid commit -qm init) ||
    die "git repo failed"
  # 사전 검사는 여기까지다. 이 뒤에 멈추면 종료 2 가 아니라 UNKNOWN 판정과 종료 3 이다
  PHASE=run
  spawn server "$OUT/server.log" = coord "$RCM" serve --config "$CONF"
  S_PID=$SPAWNED
  wait_http "$URL" 30 || give_up "the test server did not come up (out/server.log)"
  new_token "$CTOK" "$CNAME" || give_up "client token failed (out/token.err)"
  new_token "$ATOK" "$ANAME" --admin || give_up "admin token failed (out/token.err)"
  relay_start "$RP" "127.0.0.1:$P" || give_up "the relay did not start (out/relay.log)"

  if step_pair; then
    if step_job1; then
      step_impostor && step_back
      step_revoke
    fi
  fi
  h dumpjobs "$URL" "$CTOK" "$OUT/jobs.json"
  # 잡 목록 도우미의 실패는 PI31-g 의 것이 아니다 — 적고 지운다
  if [ -s "$RUN/helper-fail" ]; then log "jobs.json: $(tr '\n' ' ' <"$RUN/helper-fail")"; fi
  : >"$RUN/helper-fail"
  # 프로세스를 먼저 모두 거둔다 — 서버가 멈출 때 쓰는 로그까지 비밀 찾기가 읽는다
  stop_all
  rc=$(leftovers)
  if [ "$rc" = 0 ]; then verdict CLEANUP PASS "every process this harness started is gone"; else verdict CLEANUP FAIL "$rc process(es) still running"; fi
  step_scan
  # 여기서부터 out/ 에 쓰는 것은 판정 낱말 · 수 · 고정 문장 · 해시뿐이다. 그것도 final_check 가 읽는다
  fill_missing "an earlier step stopped"
  rollup PI31 PI31-
  rollup PI32 PI32-
  rc=$(summary_rc "$OUT/summary.txt")
  log "done · $FAILS failed · exit $rc · results in <base>/out"
  (cd "$OUT" && find . -type f ! -name 'sha256.txt*' | sort | sed 's|^\./||' | while IFS= read -r f; do shasum -a 256 "$f"; done) >"$OUT/sha256.txt.tmp" &&
    mv "$OUT/sha256.txt.tmp" "$OUT/sha256.txt"
  # out/ 에 마지막으로 쓴 뒤 — 결과는 stderr 와 종료 코드로만(out/ 은 이제 바꾸지 않는다)
  fc=0
  final_check "$OUT" || fc=$?
  case "$fc" in
    0) ;;
    1)
      echo "m5tc_live: out/ holds a secret after the last write (see <base>/out) — exit 1" >&2
      rc=1
      ;;
    *)
      echo "m5tc_live: the last check of out/ could not read every file — exit 3 unless something failed" >&2
      [ "$rc" = 1 ] || rc=3
      ;;
  esac
  FINISHED=1
  remove_own
  return "$rc"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
