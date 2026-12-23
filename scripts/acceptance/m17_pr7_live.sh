#!/usr/bin/env bash
# M17 PR7 실기 — docs/m17-workplan.md §5 의 PR7 실기 행 WM39 · WM40 · WM43 · WM44 · WM90 · WM108
# (Windows 에서 `rcm setup --role coordinator-worker`: 부팅 작업 · 방화벽 · 망 범주).
#
#   WM39   setup 이 관리자 승인 한 번으로 작업을 등록하고 재부팅 없이 서버가 뜬다(/api/health).
#          (워크플랜의 「설정 둘 · 작업 둘」 은 구현에서 server.toml 하나 · 서버 작업 하나다 — 워커
#          자리는 그 서버의 레인이다. 이 줄은 구현을 본다. setup 은 나중에 서브가 될 때 쓸 대기 워커
#          작업 com.remote-ci-monitor.worker 도 등록만 해 둔다(`setup._prepared_spec`) — 판정하지 않고
#          거두기만 한다.)
#   WM43   방화벽 규칙 rcm-tcp-<포트> · rcm-mdns 가 들어옴 · 허용 · Private,Domain · 프로그램 Any 로
#          생기고 installed.json 에 이름이 적힌다. 다시 실행해도 규칙이 늘지 않는다.
#   WM44   Public 망이면 범주를 바꿀지 묻는다(사람이 터미널에서 답한다).
#   WM90   예 → Private 으로 바뀌고 규칙이 있다 · 아니요 → 범주 그대로, 규칙은 있다.
#   WM108  규칙의 프로그램 조건이 Any 이고 맥이 포트로 닿는다. 망이 Public 이라 UNKNOWN 이었고 WM90 이
#          답 y 로 통과하면 Private 이 된 뒤 맥에 다시 물어 WM108 줄을 하나 더 쓴다(마지막 줄이 이긴다).
#   WM40   재부팅 뒤 아무도 로그인하지 않아도 서버가 뜬다 — 이 하네스가 재부팅하지 않는다.
#          M17_KEEP=1 로 한 번 돌리고, 사람이 재부팅한 뒤 `--after-reboot <시험 폴더>` 로 보고 거둔다.
#
# Windows PC 의 Git Bash 에서 돌린다. 관리자 승인 창이 뜬다 — 사람이 승인해야 한다(setup 한 번,
# 되돌리기 한 번, 작업 둘을 지울 때 한 번씩 더 뜰 수 있다). 승인하지 않으면 그 줄은 UNKNOWN 이다.
#
#   M17_PORT=8851                시험 범위(8790~8899)의 빈 포트. 없으면 8790 부터 고른다
#   M17_NAME=<새 이름>           시험 폴더 ~/.local/share/rcm-devtest-m17pr7-<새 이름> · 작업 라벨
#   M17_BIND=0.0.0.0             서버가 듣는 주소
#   M17_LAN_IP=<이 PC 의 LAN IPv4>  맥이 이 PC 에 닿는 주소(없으면 닿기는 UNKNOWN)
#   M17_MAC_SSH=<사용자@맥>      맥에 ssh 로 닿는 이름(`curl` 로 /api/health 를 부른다)
#   M17_ANSWER=y|n               WM44 · WM90: Public 망에서 물음에 사람이 할 답. 터미널이 필요하다
#   M17_KEEP=1                   거두지 않고 둔다(WM40 의 재부팅 시험용)
#   M17_DRY=1                    시작 전 검사만 하고 멈춘다(폴더도 승인 창도 없다)
#
#   bash scripts/acceptance/m17_pr7_live.sh --list
#   M17_DRY=1 bash scripts/acceptance/m17_pr7_live.sh
#   bash scripts/acceptance/m17_pr7_live.sh
#   bash scripts/acceptance/m17_pr7_live.sh --after-reboot ~/.local/share/rcm-devtest-m17pr7-<이름>
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv 만 쓴다. 운영(8787 · 운영 설정 · 운영 데이터 · 서비스)은 읽지도 쓰지도 않는다.
#   - 시험 폴더는 새로 만든다. 있는 폴더는 받지 않고, 이 하네스는 어떤 폴더도 지우지 않는다.
#   - 모든 rcm 명령은 시험 폴더 안의 HOME 과 --config 로 돈다. 셸의 RCM_* 는 지운다.
#   - 시험 작업의 라벨은 com.example.rcm-test-m17pr7-<이름> 이라 운영 작업과 섞이지 않는다.
#   - 하네스가 못 막는 것: 승격된 단계는 진짜 %ProgramData%\rcm\installed.json 에 쓰고 진짜 방화벽과
#     작업 스케줄러에 닿는다(승격된 쪽은 환경 변수를 믿지 않는다 — WM161). 그 항목은 거두는 단계
#     (`rcm setup --revert-network` · 작업 지우기)가 되돌린다. 작업이 띄우는 서버의 server.log 는 진짜
#     %LOCALAPPDATA%\rcm\logs 에 쓴다.
#   - 시작 전 검사(종료 2): %ProgramData%\rcm\installed.json 에 방화벽 규칙 · 망 프로필이 적혀 있거나,
#     rcm-* 방화벽 규칙이 있거나, 작업 com.remote-ci-monitor.server · com.remote-ci-monitor.worker
#     가운데 하나라도 있으면 아무것도 만들지 않고 멈춘다. 거두는 단계가 이 실행이 만든 것만 되돌리게
#     하려는 것이다 — 거두기 앞에서도 적힌 규칙이 이 실행의 이름(rcm-tcp-<포트> · rcm-mdns)이
#     아니면 되돌리지 않는다.
#   - 소유 증거: 망은 어댑터 GUID 와 이름이 모두 같고 질문 앞뒤의 기록 차이에서 새로 생긴 항목만 이
#     실행의 것이다(모호하면 거두기를 거절한다). 작업은 등록 때 저장한 작업 정의(out/task.xml)가 이
#     실행의 시험 폴더를 가리킬 때만 지우고, 지우다 난 오류는 판정에 싣는다. WM40 은 시작 때 저장한
#     부팅 시각(BOOT0)과 다른 부팅 시각을 볼 때만 통과한다. 읽지 못한 것은 모두 「없다」가 아니다.
#   - 대기 워커 작업은 첫 실행의 시작 전 검사가 없음을 봤고(state.env 의 WORKER_FREE) 지금의 작업
#     정의가 이 실행의 시험 폴더의 worker.toml 을 가리킬 때만 지운다. 두 작업 가운데 하나라도 남으면
#     CLEANUP 은 FAIL 이다.
#   - 신호는 이 하네스가 띄운 자식에게만 보낸다. 비밀(토큰)은 찍지 않는다.
#
# 판정 줄(out/summary.txt): `PASS|FAIL|UNKNOWN <ID> <글>`. 모르면 PASS 가 아니다. 종료 코드: FAIL 이
# 하나라도 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PREFIX="rcm-devtest-m17pr7-"
PORT_LO=8790
PORT_HI=8899
# setup 이 서버 작업과 함께 등록만 해 두는 대기 워커 작업의 이름 — 라벨을 고를 수 없다
WORKER_LABEL="com.remote-ci-monitor.worker"

die() {
  echo "m17_pr7_live: $*" >&2
  exit 2
}

table() {
  cat <<'EOF'
WM39|setup 이 승인 한 번으로 작업 하나를 등록하고 재부팅 없이 서버가 /api/health 에 답한다
WM43|rcm-tcp-<포트> · rcm-mdns 가 Inbound Allow Private,Domain Program=Any 로 있고 installed.json 에 적혔고 다시 실행해도 규칙이 늘지 않는다
WM44|Public 망이면 범주를 바꿀지 묻고, 묻기 전에는 범주 · 규칙이 바뀌지 않았다(터미널 · M17_ANSWER 가 있을 때)
WM90|답이 예면 Private 으로 바뀌고 아니요면 그대로이며, 규칙은 어느 쪽에도 있다
WM108|규칙의 프로그램 조건이 Any 이고 맥이 이 포트로 닿는다(M17_LAN_IP · M17_MAC_SSH 가 있을 때)
WM40|재부팅 뒤 로그인 없이 서버가 뜬다(--after-reboot 로 본다)
CLEANUP|규칙 · 작업 · 서버가 모두 사라짐
EOF
}

if [ "${1:-}" = "--list" ]; then
  table
  exit 0
fi

AFTER=""
if [ "${1:-}" = "--after-reboot" ]; then
  AFTER=${2:-}
  [ -n "$AFTER" ] && [ -d "$AFTER" ] && [ -f "$AFTER/state.env" ] || die "--after-reboot needs the test folder of a run made with M17_KEEP=1"
fi

# ── 시작 전 검사 ───────────────────────────────────────────────────────
if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"
else
  die "no .venv/Scripts/python.exe in $ROOT (this harness is for Windows)"
fi
export PYTHONUTF8=1
unset "${!RCM_@}" 2>/dev/null || true
RCM=("$PY" -m remote_ci_monitor.cli)
command -v powershell.exe >/dev/null 2>&1 || die "no powershell.exe"

pick_port() {
  local p
  for p in $(seq "$PORT_LO" "$PORT_HI"); do
    "$PY" -c "import socket,sys; s=socket.socket(); s.bind(('0.0.0.0',int(sys.argv[1])))" "$p" 2>/dev/null && {
      echo "$p"
      return 0
    }
  done
  return 1
}

win_path() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else echo "$1"; fi; }

# 이 컴퓨터가 마지막으로 켜진 시각(UTC). 읽지 못하면 비어 있고 종료 1 이다 — 같은 값인지 견주려는 것뿐이다
boot_time() {
  local out
  out=$(powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command \
    "(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime().ToString('o')" \
    2>/dev/null | tr -d '\r' | sed -n 1p) || return 1
  [ -n "$out" ] || return 1
  printf '%s\n' "$out"
}

# 두 부팅 시각이 같은 부팅인가. Windows 는 LastBootUpTime 을 읽을 때마다 지금 시각에서 가동 시간을 빼서
# 내므로 같은 부팅에서도 값이 1 초 안쪽으로 흔들린다(2026-12-23: …36.9559180Z 와 …36.9564970Z 가 같은
# 부팅이었고, 글자로 견준 하네스가 재부팅하지 않은 PC 에 WM40 PASS 를 냈다). 두 값이 120 초 안이면 같은
# 부팅이다. 읽지 못한 값은 같은 부팅으로 친다 — 모르면 PASS 가 아니다.
same_boot() {
  "$PY" -c "
import sys
from datetime import datetime
def at(text):
    head, _, frac = text.strip().rstrip('Z').partition('.')
    return datetime.fromisoformat(head + ('.' + frac[:6] if frac else ''))
try:
    apart = abs((at(sys.argv[1]) - at(sys.argv[2])).total_seconds())
except ValueError:
    sys.exit(0)
sys.exit(0 if apart < 120 else 1)
" "$1" "$2"
}

PD=${PROGRAMDATA:-C:/ProgramData}

# installed.json 에 적힌 방화벽 규칙 이름과 망 프로필 이름 — 한 줄에 하나. 파일이 없으면 아무것도
# 없다. 그 밖에 읽을 수 없거나 꼴이 예상과 다르면(예외 · 목록 · 문자열 …) `?` 한 줄이다 — 호출한 쪽이
# 낯선 것으로 센다(읽지 못한 것을 「없다」로 삼키지 않는다). 인자 `changed` 는 망 중에 범주를 바꾼
# 것(`state` 가 `changed`)만 낸다 — 이 실행이 바꾼 망을 가리는 데 쓴다(R6 N7)
recorded_entries() {
  local out
  out=$("$PY" -c "
import json, sys


def entries(doc, only):
    if not isinstance(doc, dict):
        raise ValueError('not an object')
    found = []
    for key, inner, label in (('firewall', 'rules', 'rule'), ('network', 'profiles', 'network')):
        part = doc.get(key)
        if part is None:
            continue
        if not isinstance(part, dict):
            raise ValueError(key)
        items = part.get(inner, [])
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise ValueError(inner)
        for i in items:
            if only == 'changed' and (label != 'network' or i.get('state') != 'changed'):
                continue
            who = str(i.get('name', ''))
            if label == 'network':  # 어댑터 GUID 와 이름이 함께 정체다 — 중괄호 없이 소문자로 맞춘다
                who = str(i.get('guid', '')).strip('{}').lower() + ' ' + who
            found.append(label + ' ' + who)
    return found


try:
    with open(sys.argv[1] + '/rcm/installed.json', encoding='utf-8') as f:
        lines = entries(json.load(f), sys.argv[2])
except FileNotFoundError:
    sys.exit(0)
except Exception:
    lines = ['?']
print('\n'.join(lines))
" "$PD" "${1:-}" | tr -d '\r') || out='?'
  [ -z "$out" ] || printf '%s\n' "$out"
}

# 이 실행이 바꾼 망 — 질문 앞뒤의 기록(`recorded_entries changed`, 정렬한 두 파일)에서 새로 생긴 망 항목
# 하나가 「어댑터 GUID 이름」으로 물은 망과 정확히 같을 때뿐이다(R6 N7). 인자: 앞 · 뒤 파일, setup 의
# 종료 코드, 물은 망의 GUID 와 이름. 출력: 이 실행의 것이면 「guid 이름」(중괄호 없이 소문자), 새 항목이
# 없으면 빈 글, 모호하면 `?`(두 기록 중 하나를 읽지 못했다 · setup 이 0 으로 끝나지 않았다 · 새 항목이
# 둘 이상이다 · 물은 망이 아니다)
network_owner() {
  local before=$1 after=$2 code=$3 want new
  want="$(printf '%s' "$4" | tr -d '{}' | tr '[:upper:]' '[:lower:]') $5"
  if [ ! -f "$before" ] || [ ! -f "$after" ] || grep -qx '?' "$before" "$after"; then
    echo '?'
    return 0
  fi
  new=$(comm -13 <(sort "$before") <(sort "$after") | grep '^network ' | sed 's/^network //')
  if [ -z "$new" ]; then
    echo ''
  elif [ "$code" != 0 ] || [ "$(echo "$new" | grep -c .)" != 1 ] || [ "$new" != "$want" ]; then
    echo '?'
  else
    echo "$new"
  fi
}

# 서버가 쓰는 인터페이스의 색인 — setup 이 물을 때 쓰는 고르는 길 전부(`setup.server_interface`: bind
# 주소 · 기본 경로 · 세는 어댑터 가운데 Public 하나)를 부른다. 표준 입력은 Public 망의 JSON 줄들이다.
# 못 찾으면 빈 글, 읽지 못하면 종료 1 이다(R6 N13)
server_interface_of() {
  "$PY" -c "
import json, sys
from remote_ci_monitor import setup
public = [json.loads(line) for line in sys.stdin if line.strip().startswith('{')]
index = setup.server_interface(setup.World(), sys.argv[1], public)
print('' if index is None else index)
" "$1"
}

# 저장한 작업 정의가 이 실행의 것인가(R6 N8). 인자: 등록 때 저장한 파일, 지금의 파일(비면 견주지
# 않는다), 이 실행의 설정 경로. 정의는 rcm 이 읽는 그대로(`task_facts`) 풀어 설정 경로가 이 실행의
# 것이고(대소문자 · 슬래시는 가리지 않는다) 지금 것이 저장한 것과 모든 항목이 같아야 한다.
# 종료: 0 이 실행의 것 · 1 아니다(바뀌었다) · 2 읽지 못했다
task_is_ours() {
  "$PY" -c "
import sys
from remote_ci_monitor.core.setup import task_facts


def read(path):
    raw = open(path, 'rb').read()
    if b'\x00' in raw[:200] and raw[:2] not in (b'\xff\xfe', b'\xfe\xff'):
        raw = b'\xff\xfe' + raw
    return task_facts(raw)


def same(a, b):
    back = chr(92)  # 슬래시와 역슬래시, 대소문자는 가리지 않는다
    return a.replace('/', back).casefold() == b.replace('/', back).casefold()


try:
    saved = read(sys.argv[1])
    current = read(sys.argv[2]) if sys.argv[2] else saved
except (OSError, ValueError):
    sys.exit(2)
args = list(saved.arguments)
if '--config' not in args or args.index('--config') + 1 >= len(args):
    sys.exit(1)
if not same(args[args.index('--config') + 1], sys.argv[3]) or current != saved:
    sys.exit(1)
" "$1" "${2:-}" "$3" 2>/dev/null
}

# 작업 스케줄러에 그 이름의 작업이 있나. 0 있다 · 1 없다 · 2 읽지 못했다. 「없다」는 목록을 읽는 데
# 성공했는데 그 이름이 없을 때뿐이다(`/TN` 질의의 오류는 없음과 접근 거부를 가를 수 없다)
task_state() {
  local list
  list=$(MSYS2_ARG_CONV_EXCL='*' schtasks /Query /FO CSV /NH 2>/dev/null | tr -d '\r') || return 2
  case "$list" in
    *"\"\\$1\""*) return 0 ;;
  esac
  return 1
}

# 시작 전 검사 — 이 실행이 만든 것만 거두려면 시작할 때 아무것도 없어야 한다. 하나라도 있으면 아무것도
# 만들지 않고 종료 2 다(운영 · 다른 시험이 이미 쓰는 규칙 · 기록 · 작업을 거두다 지우지 않는다)
preflight() {
  local found="" names entries state
  # 「규칙이 없다」(ObjectNotFound)만 없음이다. 서비스가 멈췄거나 접근이 막힌 읽기 실패는 종료 3 → 멈춘다
  names=$(powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command \
    "try { Get-NetFirewallRule -Name 'rcm-*' -ErrorAction Stop | ForEach-Object { \$_.Name } } catch { if (\$_.CategoryInfo.Category -ne 'ObjectNotFound') { exit 3 } }; exit 0" \
    2>/dev/null | tr -d '\r') || die "cannot read the firewall rules (nothing was made)"
  [ -z "$names" ] || found="$found; rcm-* firewall rules exist ($(echo $names))"
  entries=$(recorded_entries)
  [ -z "$entries" ] || found="$found; installed.json lists $(echo $entries | tr '\n' ',')"
  task_state com.remote-ci-monitor.server
  state=$?
  [ "$state" != 2 ] || die "cannot read the scheduled tasks to look for the production task (nothing was made)"
  [ "$state" != 0 ] || found="$found; the task com.remote-ci-monitor.server exists"
  task_state "$WORKER_LABEL"
  state=$?
  [ "$state" != 2 ] || die "cannot read the scheduled tasks to look for the worker task (nothing was made)"
  [ "$state" != 0 ] || found="$found; the task $WORKER_LABEL exists"
  [ -z "$found" ] || die "pre-flight: this machine already has rcm state${found} — this run reverts what it made, so it needs a machine without any (nothing was made)"
}

if [ -n "$AFTER" ]; then
  # 대기 워커 작업이 없었다는 것은 첫 실행의 state.env 만 말한다 — 셸에 남은 값은 증거가 아니다
  WORKER_FREE=0
  # shellcheck disable=SC1091
  . "$AFTER/state.env"
  D=$AFTER
else
  REGISTERED=0
  MADE_NET=""
  PORT=${M17_PORT:-$(pick_port)} || die "no free port in $PORT_LO-$PORT_HI"
  case "$PORT" in "" | *[!0-9]*) die "bad port $PORT" ;; esac
  { [ "$PORT" -ge "$PORT_LO" ] && [ "$PORT" -le "$PORT_HI" ]; } || die "port $PORT is outside $PORT_LO-$PORT_HI (8787 is production)"
  NAME=${M17_NAME:-$(date +%Y%m%d-%H%M%S)}
  case "$NAME" in *[!0-9a-z-]*) die "M17_NAME may hold only 0-9 a-z and -" ;; esac
  LABEL="com.example.rcm-test-m17pr7-$NAME"
  D="$HOME/.local/share/${PREFIX}${NAME}"
  preflight
  # 이 실행이 쓸 작업 라벨도 비어 있어야 한다 — 있는 작업은 이 실행의 것이 아니니 거두다 지우면 안 된다
  task_state "$LABEL"
  case $? in
    0) die "the task $LABEL already exists — pick another M17_NAME (nothing was made)" ;;
    2) die "cannot read the scheduled tasks (nothing was made)" ;;
  esac
  if [ "${M17_DRY:-}" = 1 ]; then
    echo "dry run: would use port $PORT, folder $D, task $LABEL; nothing was made"
    exit 0
  fi
  [ ! -e "$D" ] || die "$D exists — pick another M17_NAME (this script never deletes a folder)"
  mkdir -p "$(dirname "$D")" && mkdir "$D" && mkdir "$D/home" "$D/out" || die "cannot make $D"
fi
mkdir -p "$D/home/.config" "$D/home/.local/share" "$D/home/.cache" "$D/home/.local/state" "$D/home/local" "$D/out"
ISO=(
  "HOME=$D/home"
  "XDG_CONFIG_HOME=$D/home/.config"
  "XDG_DATA_HOME=$D/home/.local/share"
  "XDG_CACHE_HOME=$D/home/.cache"
  "XDG_STATE_HOME=$D/home/.local/state"
  "USERPROFILE=$(win_path "$D/home")"
  "LOCALAPPDATA=$(win_path "$D/home/local")"
)
OUT="$D/out"
SUMMARY="$OUT/summary.txt"
[ -n "$AFTER" ] || : >"$SUMMARY"
BIND=${M17_BIND:-0.0.0.0}
URL="http://127.0.0.1:$PORT"
LAN_URL="http://${M17_LAN_IP:-}:$PORT"
mac_ready=1
[ -n "${M17_LAN_IP:-}" ] && [ -n "${M17_MAC_SSH:-}" ] || mac_ready=0

pass() { echo "PASS $1 $2" | tee -a "$SUMMARY"; }
fail() { echo "FAIL $1 $2" | tee -a "$SUMMARY"; }
unknown() { echo "UNKNOWN $1 $2" | tee -a "$SUMMARY"; }

# 같은 항목의 마지막 판정이 이긴다 — 첫 실행의 UNKNOWN(재부팅을 기다린다)이 재부팅 뒤의 PASS 로
# 바뀐다(A4). FAIL 이 하나라도 남으면 1, 남은 UNKNOWN 이 있으면 3, 아니면 0
verdict() {
  awk '
    $1 == "PASS" || $1 == "FAIL" || $1 == "UNKNOWN" { last[$2] = $1 }
    END {
      for (id in last) {
        if (last[id] == "FAIL") bad = 1
        else if (last[id] != "PASS") open = 1
      }
      if (bad) exit 1
      if (open) exit 3
      exit 0
    }' "$SUMMARY"
}

# 이 실행이 등록한 작업인가 · 바꾼 망이 있나 — 거두기가 이 실행의 것만 지우도록 state.env 에 남긴다(A3 · A6)
REGISTERED=${REGISTERED:-0}
MADE_NET=${MADE_NET:-}
CONFIG=${CONFIG:-}

trap 'echo "evidence: $D"' EXIT

rcmcmd() { env "${ISO[@]}" "${RCM[@]}" "$@"; }
ps() { powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$(win_path "$1")"; }
health_ok() {
  "$PY" -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen(sys.argv[1]+'/api/health',timeout=3).status==200 else 1)" "$URL" 2>/dev/null
}
wait_health() { # 최대 $1 초
  local _
  for _ in $(seq 1 "$1"); do
    health_ok && return 0
    sleep 1
  done
  return 1
}
task_exists() { task_state "$LABEL"; }
# 맥에서 이 서버의 /api/health 를 불러 WM108 을 판정한다
judge_wm108() {
  local code
  code=$("${M17_SSH_CMD:-ssh}" -o BatchMode=yes -o ConnectTimeout=10 "$M17_MAC_SSH" "curl -s -m 10 -o /dev/null -w %{http_code} $LAN_URL/api/health" 2>/dev/null || true)
  if [ "$code" = 200 ]; then
    pass WM108 "규칙의 프로그램 조건이 Any 이고 맥이 $LAN_URL/api/health 에서 200 을 받았다"
  else
    fail WM108 "프로그램 조건은 Any 인데 맥에서 닿지 않는다(HTTP ${code:-없음})"
  fi
}

# 방화벽 규칙을 읽는다(승격 없이 읽힌다) — 한 줄에 JSON 하나씩
cat >"$OUT/rules.ps1" <<'EOF'
$ErrorActionPreference = 'Stop'
try {
  $found = @(Get-NetFirewallRule -Name 'rcm-*')
} catch {
  if ($_.CategoryInfo.Category -eq 'ObjectNotFound') { exit 0 }
  [Console]::Error.WriteLine($_.Exception.Message)
  exit 3
}
$found | ForEach-Object {
  $port = $_ | Get-NetFirewallPortFilter
  $app = $_ | Get-NetFirewallApplicationFilter
  [pscustomobject]@{
    name = $_.Name; display = $_.DisplayName; direction = [string]$_.Direction
    action = [string]$_.Action; profile = [string]$_.Profile; protocol = [string]$port.Protocol
    local_port = [string]$port.LocalPort; program = [string]$app.Program
  } | ConvertTo-Json -Compress
}
EOF
cat >"$OUT/profiles.ps1" <<'EOF'
$ErrorActionPreference = 'Stop'
try {
  $found = @(Get-NetConnectionProfile)
  foreach ($p in $found) {
    $a = Get-NetAdapter -InterfaceIndex $p.InterfaceIndex
    [pscustomobject]@{
      name = $p.Name; index = $p.InterfaceIndex; guid = [string]$a.InterfaceGuid
      category = [string]$p.NetworkCategory
    } | ConvertTo-Json -Compress
  }
} catch {
  [Console]::Error.WriteLine($_.Exception.Message)
  exit 3
}
EOF
rules() { ps "$OUT/rules.ps1" | tr -d '\r'; }
profiles() { ps "$OUT/profiles.ps1" | tr -d '\r'; }
jfield() { "$PY" -c "
import json, sys
rows = [json.loads(l) for l in sys.stdin if l.strip().startswith('{')]
want, key = sys.argv[1], sys.argv[2]
for r in rows:
    if r.get('name') == want:
        print(r.get(key, ''))
" "$1" "$2"; }

# 작업 하나를 제품의 코드로 지운다. 지우지 못하면 그 까닭을 찍는다
remove_task_with_rcm() {
  "$PY" -c "
from remote_ci_monitor import install
from remote_ci_monitor.core import setup as c
try:
    install.remove_service('$1', manager=c.TASK)
except install.ServiceError as e:
    print(e)
"
}

# 대기 워커 작업(setup 이 등록만 해 둔다). 증거 둘이 있을 때만 지운다: 첫 실행의 시작 전 검사가 이
# 작업이 없음을 봤고(WORKER_FREE), 지금의 정의가 이 실행의 시험 폴더의 worker.toml 을 가리킨다. 작업이
# 없으면 아무것도 하지 않는다. 지운 뒤에도 남았는지는 `cleanup` 이 본다. 부른 쪽의 `left` 에 적는다
remove_worker_task() {
  task_state "$WORKER_LABEL" || return 0
  if [ "$WORKER_FREE" != 1 ] || [ -z "$CONFIG" ]; then
    left="$left worker-task-evidence(none)"
    return
  fi
  if ! MSYS2_ARG_CONV_EXCL='*' schtasks /Query /TN "$WORKER_LABEL" /XML >"$OUT/worker-task.xml" 2>"$OUT/worker-task.err"; then
    left="$left worker-task-evidence(unreadable)"
    return
  fi
  task_is_ours "$OUT/worker-task.xml" "" "${CONFIG%server.toml}worker.toml"
  case $? in
    0)
      remove_task_with_rcm "$WORKER_LABEL" >"$OUT/remove-worker-task.txt" 2>&1 || left="$left worker-task-removal(exit $?)"
      [ ! -s "$OUT/remove-worker-task.txt" ] || left="$left worker-task-removal($(tr '\n\r' '  ' <"$OUT/remove-worker-task.txt" | cut -c1-200))"
      ;;
    1) left="$left worker-task-evidence(elsewhere)" ;;
    *) left="$left worker-task-evidence(unreadable)" ;;
  esac
}

# 거두기 — 되돌리기(승인 창) · 작업 지우기 · 서버가 멈췄는지
cleanup() {
  # 이 실행이 만든 것만 거둔다. 시작 전 검사가 규칙 · 기록 · 서버 작업이 없음을 보였으니 지금 적힌 것은
  # 이 실행의 것이다 — 그래도 이 실행의 규칙 이름이 아닌 것이 적혀 있으면 되돌리지 않는다
  # 망 항목은 이 실행이 바꾼 망(MADE_NET: 어댑터 GUID 와 이름) 하나만 받는다 — 사전 검사 뒤에 다른 곳이
  # 더한 항목은 이 실행의 것이 아니다(A3). 어느 항목이 이 실행의 것인지 모호하면(MADE_NET=?) 거절한다
  local stray="" entry nets=0
  while IFS= read -r entry; do
    case "$entry" in
      "" | "rule rcm-tcp-$PORT" | "rule rcm-mdns") ;;
      "network "*)
        nets=1
        [ -n "$MADE_NET" ] && [ "$MADE_NET" != "?" ] && [ "$entry" = "network $MADE_NET" ] || stray="$stray [$entry]"
        ;;
      *) stray="$stray [$entry]" ;;
    esac
  done < <(recorded_entries)
  if [ "$nets" = 1 ] && [ "$MADE_NET" = "?" ]; then
    fail CLEANUP "installed.json lists networks and which one this run changed is ambiguous — nothing was reverted; look at it by hand"
    return
  fi
  if [ -n "$stray" ]; then
    fail CLEANUP "installed.json lists entries this run did not make:$stray — nothing was reverted; look at it by hand"
    return
  fi
  local left="" listed state revert_code
  rcmcmd setup --revert-network >"$OUT/revert.txt" 2>&1
  revert_code=$?
  # 되돌리기가 실패하면 규칙이 지워졌어도 거두기는 실패다(A2)
  [ "$revert_code" = 0 ] || left="$left revert(exit $revert_code)"
  # 작업은 이 실행이 등록한 것만 지운다 — 사전 검사가 이 라벨이 비었음을 봤고, 등록한 것을 본 뒤에만 REGISTERED 다(A6)
  # 등록했다는 표시만으로는 지우지 않는다(R6 N8) — 등록 때 저장한 작업 정의(setup 이 0 으로 끝났고 정의를
  # 읽었다)가 이 실행의 설정 경로를 가리켜야 하고, 지우기 바로 앞에서 지금의 작업을 다시 읽어 저장한 것과
  # 모든 항목이 같아야 한다. 다르거나 읽지 못하면 지우지 않는다
  if [ "$REGISTERED" = 1 ]; then
    if [ ! -s "$OUT/task.xml" ] || [ -z "$CONFIG" ]; then
      left="$left registration-evidence(missing)"
    elif ! MSYS2_ARG_CONV_EXCL='*' schtasks /Query /TN "$LABEL" /XML >"$OUT/task-now.xml" 2>"$OUT/task-now.err"; then
      left="$left registration-evidence(unreadable)"
    else
      task_is_ours "$OUT/task.xml" "$OUT/task-now.xml" "$CONFIG"
      case $? in
        0)
          remove_task_with_rcm "$LABEL" >"$OUT/remove-task.txt" 2>&1 || left="$left task-removal(exit $?)"
          [ ! -s "$OUT/remove-task.txt" ] || left="$left task-removal($(tr '\n\r' '  ' <"$OUT/remove-task.txt" | cut -c1-200))"
          ;;
        1) left="$left registration-evidence(changed)" ;;
        *) left="$left registration-evidence(unreadable)" ;;
      esac
    fi
  fi
  remove_worker_task
  sleep 2
  # 읽지 못한 것은 「남지 않았다」가 아니다 — 없음은 읽는 데 성공하고 비었을 때뿐이다
  listed=$(rules) || left="$left rules(unreadable)"
  [ -z "$listed" ] || left="$left rules"
  # 기록에 이 실행의 항목이 남지 않았고 망의 범주가 시작할 때와 같아야 한다(A2)
  local record
  record=$(recorded_entries | tr '\n' ' ')
  [ -z "${record// /}" ] || left="$left record($record)"
  if [ -f "$OUT/profiles0.jsonl" ]; then
    profiles | sort >"$OUT/profiles-end.jsonl" || left="$left networks(unreadable)"
    sort "$OUT/profiles0.jsonl" | cmp -s - "$OUT/profiles-end.jsonl" || left="$left network-categories"
  else
    left="$left network-baseline(missing)"
  fi
  task_state "$LABEL"
  state=$?
  if [ "$state" = 0 ]; then
    left="$left task"
    [ "$REGISTERED" = 1 ] || left="$left registration-evidence(none)"
  fi
  [ "$state" != 2 ] || left="$left task(unreadable)"
  task_state "$WORKER_LABEL"
  case $? in
    0) left="$left worker-task" ;;
    2) left="$left worker-task-list(unreadable)" ;;
  esac
  ! health_ok || left="$left server"
  if [ -z "$left" ]; then
    pass CLEANUP "규칙 · 작업 · 서버가 사라졌다"
  else
    # 워커 작업은 남의 것일 수 있다 — 정의를 보지 않고 지우라고 하지 않는다
    local hint=""
    case "$left" in
      *worker-task*) hint=" · 작업 $WORKER_LABEL 은 정의(schtasks /Query /TN $WORKER_LABEL /XML)가 이 시험 폴더를 가리킬 때만 지운다" ;;
    esac
    fail CLEANUP "남은 것:$left(out/revert.txt · out/remove-task.txt) — 손으로: rcm setup --revert-network, schtasks /Delete /TN $LABEL$hint"
  fi
}

if [ -n "$AFTER" ]; then
  # ── WM40 — 재부팅 뒤 ───────────────────────────────────────────────
  now_boot=$(boot_time) || now_boot=""
  if health_ok; then
    if [ -z "${BOOT0:-}" ]; then
      unknown WM40 "시작 때 부팅 시각을 저장하지 않았다(state.env 에 BOOT0 가 없다) — 재부팅했는지 알 수 없다"
    elif [ -z "$now_boot" ]; then
      unknown WM40 "지금 부팅 시각을 읽지 못했다 — 재부팅했는지 알 수 없다"
    elif same_boot "$BOOT0" "$now_boot"; then
      unknown WM40 "이 컴퓨터는 재부팅되지 않았다(부팅 시각이 시작 때와 같다: $BOOT0) — 서버가 답해도 재부팅 시험이 아니다"
    elif [ "$mac_ready" = 1 ]; then
      code=$("${M17_SSH_CMD:-ssh}" -o BatchMode=yes -o ConnectTimeout=10 "$M17_MAC_SSH" "curl -s -m 10 -o /dev/null -w %{http_code} $LAN_URL/api/health" 2>/dev/null || true)
      if [ "$code" = 200 ]; then
        pass WM40 "재부팅 뒤 서버가 답하고 맥에서도 /api/health 200 이다(로그인 여부는 시험하는 사람이 확인: 로그인 없이 기다렸나)"
      else
        fail WM40 "재부팅 뒤 이 PC 에서는 답하지만 맥에서 닿지 않는다(HTTP ${code:-없음})"
      fi
    else
      unknown WM40 "재부팅 뒤 이 PC 에서 서버가 답한다. 맥을 가리키지 않아 맥에서 닿는지는 보지 못했다"
    fi
  else
    fail WM40 "재부팅 뒤 서버가 답하지 않는다(작업 $LABEL: $(task_exists && echo 있음 || echo 없음))"
  fi
  cleanup
  echo "--- $SUMMARY"
  cat "$SUMMARY"
  verdict
  exit $?
fi

BOOT0=$(boot_time) || die "cannot read the boot time (nothing was made); WM40 needs it"
printf 'PORT=%s\nLABEL=%s\nNAME=%s\nBIND=%s\nM17_LAN_IP=%s\nM17_MAC_SSH=%s\nBOOT0=%s\n' \
  "$PORT" "$LABEL" "$NAME" "$BIND" "${M17_LAN_IP:-}" "${M17_MAC_SSH:-}" "$BOOT0" >"$D/state.env"
# 시작 전 검사가 대기 워커 작업이 없음을 봤다 — 거두기가 그 작업을 지울 수 있는 첫 증거다
WORKER_FREE=1
echo "WORKER_FREE=1" >>"$D/state.env"

CONFIG=$(win_path "$D/server.toml")
printf 'CONFIG=%q\n' "$CONFIG" >>"$D/state.env"
SETUP=(setup --role coordinator-worker --bind "$BIND" --port "$PORT" --label "$LABEL"
  --config "$CONFIG" --data-dir "$(win_path "$D/data")" --no-advertise)

before_rules=$(rules | wc -l | tr -d ' ')
# 거두기가 되돌아갔는지 견줄 시작 때의 망 범주(A2)
profiles | sort >"$OUT/profiles0.jsonl" || die "cannot read the network profiles (nothing was made)"
echo ">>> 관리자 승인 창이 뜬다. 승인한다." >&2

# ── WM39 — 등록과 기동 ─────────────────────────────────────────────────
rcmcmd "${SETUP[@]}" --yes >"$OUT/setup1.txt" 2>&1
code=$?
# 사전 검사가 이 라벨이 비었음을 봤다 — 지금 있는 작업이 이 실행의 것이라는 증거를 거두기 전에 남긴다:
# setup 의 종료 코드와 작업 정의(out/task.xml). setup 이 0 으로 끝났고 정의를 읽었고 그 정의가 이 실행의
# 설정 경로를 가리킬 때만 등록한 것이다(A6 · R6 N8)
if task_exists; then
  MSYS2_ARG_CONV_EXCL='*' schtasks /Query /TN "$LABEL" /XML >"$OUT/task.xml" 2>"$OUT/task-query.err"
  qcode=$?
  printf 'setup-exit %s\nquery-exit %s\ntask %s\n' "$code" "$qcode" "$LABEL" >"$OUT/registration.txt"
  if [ "$code" = 0 ] && [ "$qcode" = 0 ] && task_is_ours "$OUT/task.xml" "" "$CONFIG"; then
    REGISTERED=1
    echo "REGISTERED=1" >>"$D/state.env"
  else
    echo "registration evidence: the task $LABEL exists but setup exit $code, query exit $qcode and its definition do not show it is this run's ($CONFIG)" >>"$OUT/registration.txt"
  fi
fi
if [ "$code" != 0 ]; then
  if grep -q "refused" "$OUT/setup1.txt"; then
    unknown WM39 "관리자 승인이 거절되었다(종료 $code) — out/setup1.txt"
  else
    fail WM39 "setup 이 종료 $code 로 끝났다(out/setup1.txt)"
  fi
  unknown WM43 "WM39 에서 멈췄다"
  unknown WM108 "WM39 에서 멈췄다"
  cleanup
  echo "--- $SUMMARY"
  cat "$SUMMARY"
  verdict
  exit $?
fi
if task_exists && wait_health 90; then
  pass WM39 "setup 이 종료 0 으로 끝났고 작업 $LABEL 이 있으며 재부팅 없이 $URL/api/health 가 답한다"
elif task_exists; then
  fail WM39 "작업은 있지만 90초 안에 서버가 답하지 않는다(out/setup1.txt)"
else
  fail WM39 "setup 이 0 으로 끝났는데 작업 $LABEL 이 없다"
fi

# ── WM43 — 방화벽 규칙 ─────────────────────────────────────────────────
rules >"$OUT/rules1.jsonl"
tcp="rcm-tcp-$PORT"
bad=""
for want in "$tcp:TCP:$PORT:rcm $PORT" "rcm-mdns:UDP:5353:rcm mdns"; do
  n=${want%%:*}
  rest=${want#*:}
  proto=${rest%%:*}
  rest=${rest#*:}
  lport=${rest%%:*}
  disp=${rest#*:}
  [ "$(jfield "$n" direction <"$OUT/rules1.jsonl")" = Inbound ] || bad="$bad $n:direction"
  [ "$(jfield "$n" action <"$OUT/rules1.jsonl")" = Allow ] || bad="$bad $n:action"
  [ "$(jfield "$n" protocol <"$OUT/rules1.jsonl")" = "$proto" ] || bad="$bad $n:protocol"
  [ "$(jfield "$n" local_port <"$OUT/rules1.jsonl")" = "$lport" ] || bad="$bad $n:port"
  [ "$(jfield "$n" display <"$OUT/rules1.jsonl")" = "$disp" ] || bad="$bad $n:display"
  [ "$(jfield "$n" program <"$OUT/rules1.jsonl")" = Any ] || bad="$bad $n:program"
  prof=$(jfield "$n" profile <"$OUT/rules1.jsonl")
  case "$prof" in *Private*Domain* | *Domain*Private*) ;; *) bad="$bad $n:profile($prof)" ;; esac
  case "$prof" in *Public*) bad="$bad $n:public" ;; esac
done
recorded=$("$PY" -c "
import json, sys
try:
    doc = json.load(open(sys.argv[1] + '/rcm/installed.json', encoding='utf-8'))
except (OSError, ValueError):
    doc = {}
print(' '.join(sorted(r.get('name', '') for r in (doc.get('firewall') or {}).get('rules', []))))
" "$PD")
case " $recorded " in *" $tcp "*) ;; *) bad="$bad installed.json($recorded)" ;; esac
case " $recorded " in *" rcm-mdns "*) ;; *) bad="$bad installed.json(rcm-mdns)" ;; esac
echo ">>> 다시 실행한다(승인 창이 한 번 더 뜬다)." >&2
rcmcmd "${SETUP[@]}" --force all --reuse-data-dir --yes >"$OUT/setup2.txt" 2>&1
code2=$?
[ "$code2" = 0 ] || bad="$bad rerun-exit($code2)"
rules >"$OUT/rules2.jsonl"
n1=$(wc -l <"$OUT/rules1.jsonl" | tr -d ' ')
n2=$(wc -l <"$OUT/rules2.jsonl" | tr -d ' ')
[ "$n1" = "$n2" ] || bad="$bad rerun($n1->$n2)"
# 개수만이 아니라 규칙 하나하나가 같아야 한다(이름 · 방향 · 프로필 · 포트 · 프로그램)
sort "$OUT/rules1.jsonl" | cmp -s - <(sort "$OUT/rules2.jsonl") || bad="$bad rerun-rules-differ"
if [ -z "$bad" ]; then
  pass WM43 "두 규칙이 Inbound Allow Private,Domain Program=Any 로 있고 installed.json 에 적혔으며 다시 실행해도 $n2 개다(실행 전 rcm-* 규칙 $before_rules 개)"
else
  fail WM43 "맞지 않는 것:$bad(out/rules1.jsonl · out/rules2.jsonl · out/setup2.txt)"
fi

# ── WM108 — 프로그램 조건 Any, 맥이 닿는다 ────────────────────────────
prog=$(jfield "$tcp" program <"$OUT/rules2.jsonl")
profiles_ok=1
profiles >"$OUT/profiles1.jsonl" || profiles_ok=0
# 망이 Public 이라는 것 하나 때문에 미뤘나 — 그러면 WM90 이 Private 으로 바꾼 뒤에 다시 본다
wm108_public=0
if [ "$prog" != Any ]; then
  fail WM108 "규칙 $tcp 의 프로그램 조건이 Any 가 아니다(${prog:-없음})"
elif [ "$profiles_ok" = 0 ]; then
  unknown WM108 "프로그램 조건은 Any 이다. 망 프로필을 읽지 못해(out/profiles1.jsonl) 맥에서 닿는지 가리지 못했다"
elif [ "$mac_ready" = 0 ]; then
  unknown WM108 "프로그램 조건은 Any 이다. 맥을 가리키지 않아(M17_LAN_IP · M17_MAC_SSH) 맥에서 닿는지는 보지 못했다"
elif grep -q '"category":"Public"' "$OUT/profiles1.jsonl"; then
  wm108_public=1
  unknown WM108 "프로그램 조건은 Any 이다. 연결된 망이 Public 이라 닿지 않는 것이 맞다 — Private 으로 바꾼 뒤 다시 본다"
else
  judge_wm108
fi

# ── WM44 · WM90 — Public 망의 물음 ─────────────────────────────────────
# 묻는 것은 서버가 쓰는 인터페이스의 망 하나다 — bind 주소를 가진 어댑터, 모든 주소에 묶었으면 기본
# 경로의 어댑터, 그것도 모르면 세는 어댑터 가운데 Public 하나. 아무 Public 망이나 고르지 않는다(A5)
# rcm 이 쓰는 고르는 길 전부(setup.server_interface)를 그대로 부른다 — 베낀 PowerShell 도, 길의 일부만도
# 아니다(R5-F3 · R6 N13). 찾지 못하면 비어 있고, 읽지 못하면 종료 1 이다
planned=""
if [ "$profiles_ok" = 1 ]; then
  planned=$({ grep '"category":"Public"' "$OUT/profiles1.jsonl" || true; } \
    | server_interface_of "$BIND" 2>"$OUT/planned.err" | tr -d '\r' | sed -n 1p) || planned=""
fi
pub=""
if [ -n "$planned" ]; then
  pub=$(grep '"category":"Public"' "$OUT/profiles1.jsonl" | "$PY" -c "
import json, sys
for line in sys.stdin:
    row = json.loads(line)
    if str(row.get('index')) == sys.argv[1]:
        print(line.strip())
        break
" "$planned")
fi
if [ "$profiles_ok" = 0 ]; then
  unknown WM44 "망 프로필을 읽지 못했다(out/profiles1.jsonl) — 서버의 망을 가리지 못한다"
  unknown WM90 "같은 까닭"
elif [ -z "$planned" ]; then
  unknown WM44 "서버가 쓰는 인터페이스를 알 수 없다(가상 · 터널 어댑터가 기본 경로일 수 있다) — M17_BIND 를 이 PC 의 주소로 두고 다시 돌린다"
  unknown WM90 "같은 까닭"
elif [ -z "$pub" ]; then
  unknown WM44 "서버가 쓰는 인터페이스($planned)의 망이 Public 이 아니다 — 그 망을 Public 으로 두고 다시 돌린다"
  unknown WM90 "같은 까닭"
elif [ -z "${M17_ANSWER:-}" ] || [ ! -t 0 ] || [ ! -t 1 ]; then
  unknown WM44 "서버가 쓰는 인터페이스 $planned 의 망이 Public 이지만 물음에 답할 터미널이 없거나 M17_ANSWER 가 없다(--yes 는 묻지도 바꾸지도 않는다)"
  unknown WM90 "같은 까닭"
else
  netname=$(echo "$pub" | "$PY" -c "import json,sys; print(json.loads(sys.stdin.read())['name'])")
  netguid=$(echo "$pub" | "$PY" -c "import json,sys; print(json.loads(sys.stdin.read()).get('guid',''))")
  # 이 망이 이 실행의 것이 되는 때는 질문 앞뒤의 기록 차이에서 새 망 항목이 생겼을 때뿐이다 — 답이
  # 예라는 말이 아니라 기록이 말한다(R5-F1). 새 항목이 둘 이상이거나 기록을 읽지 못하면 모호하다(?)
  recorded_entries changed | sort >"$OUT/record-before.txt"
  rules >"$OUT/rules3.jsonl"
  echo ">>> 이제 setup 이 「Change $netname to Private」 를 묻는다. '$M17_ANSWER' 를 입력한다." >&2
  rcmcmd "${SETUP[@]}" --force all --reuse-data-dir
  scode=$?
  recorded_entries changed | sort >"$OUT/record-after.txt"
  # 두 기록을 읽었고 · setup 이 0 으로 끝났고 · 새로 생긴 바꾼 망이 정확히 하나이고 · 그것이 물은 망(GUID 와
  # 이름)과 같을 때만 이 실행의 망이다. 아니면 모호하다(?) — 거두기가 망을 되돌리지 않는다(R6 N7)
  MADE_NET=$(network_owner "$OUT/record-before.txt" "$OUT/record-after.txt" "$scode" "$netguid" "$netname")
  printf 'MADE_NET=%q\n' "$MADE_NET" >>"$D/state.env"
  profiles >"$OUT/profiles2.jsonl" || scode="$scode+profiles"
  read -r -p "setup 이 Public 망을 Private 으로 바꿀지 물었나? (y/n) " asked
  # 같은 어댑터 GUID 와 같은 이름의 프로필만 본다(같은 이름의 다른 망 · 같은 어댑터의 다른 망이 아니다)
  now=$("$PY" -c "
import json, sys
for line in sys.stdin:
    if line.strip().startswith('{'):
        row = json.loads(line)
        if row.get('guid') == sys.argv[1] and row.get('name') == sys.argv[2]:
            print(row.get('category', ''))
            break
" "$netguid" "$netname" <"$OUT/profiles2.jsonl")
  if [ "$scode" != 0 ]; then
    fail WM44 "물음을 거친 setup 이 종료 $scode 로 끝났다"
  elif [ "$asked" = y ]; then
    pass WM44 "setup 이 서버의 망 $netname(인터페이스 $planned)에 대해 물었다(시험하는 사람이 확인했다). 물음 앞의 규칙은 $(wc -l <"$OUT/rules3.jsonl" | tr -d ' ') 개였다"
  else
    fail WM44 "setup 이 Public 망을 바꿀지 묻지 않았다고 했다"
  fi
  want=Public
  [ "$M17_ANSWER" = y ] && want=Private
  rules >"$OUT/rules4.jsonl"
  bad90=""
  [ "$scode" = 0 ] || bad90="$bad90 setup-exit($scode)"
  [ "$now" = "$want" ] || bad90="$bad90 category(${now:-?}!=$want)"
  # 두 규칙이 모두 있고 물음 앞과 같아야 한다 — 아무 규칙 하나가 남은 것으로는 통과하지 않는다
  for need in "$tcp" rcm-mdns; do
    [ -n "$(jfield "$need" name <"$OUT/rules4.jsonl")" ] || bad90="$bad90 missing($need)"
  done
  sort "$OUT/rules3.jsonl" | cmp -s - <(sort "$OUT/rules4.jsonl") || bad90="$bad90 rules-changed"
  if [ "$M17_ANSWER" != y ]; then
    read -r -p "아니요라고 답한 뒤 setup 이 다른 컴퓨터가 닿지 못할 수 있다는 경고를 찍었나? (y/n) " warned
    [ "$warned" = y ] || bad90="$bad90 no-reachability-warning"
  fi
  if [ -z "$bad90" ]; then
    pass WM90 "답 $M17_ANSWER 뒤 $netname 은 $now 이고 규칙 둘이 그대로 있다($(wc -l <"$OUT/rules4.jsonl" | tr -d ' ') 개)"
    if [ "$M17_ANSWER" = y ] && [ "$wm108_public" = 1 ]; then
      judge_wm108
    fi
  else
    fail WM90 "맞지 않는 것:$bad90(out/profiles2.jsonl · out/rules3.jsonl · out/rules4.jsonl)"
  fi
fi

# ── WM40 — 재부팅은 사람이 한다 ────────────────────────────────────────
if [ "${M17_KEEP:-}" = 1 ]; then
  unknown WM40 "재부팅 시험을 기다린다: 이 PC 를 재부팅하고 로그인하지 않은 채 기다린 뒤 bash scripts/acceptance/m17_pr7_live.sh --after-reboot $D"
  echo "--- $SUMMARY"
  cat "$SUMMARY"
  echo "(거두지 않았다: 작업 $LABEL · 규칙 · 서버가 남아 있다)"
  verdict
  exit $?
fi
unknown WM40 "재부팅 시험은 하지 않았다(M17_KEEP=1 로 돌리고 --after-reboot 로 본다)"

cleanup
echo "--- $SUMMARY"
cat "$SUMMARY"
verdict
exit $?
