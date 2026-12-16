#!/usr/bin/env bash
# M17 PR7 실기 — docs/m17-workplan.md §5 의 PR7 실기 행 WM39 · WM40 · WM43 · WM44 · WM90 · WM108
# (Windows 에서 `rcm setup --role coordinator-worker`: 부팅 작업 · 방화벽 · 망 범주).
#
#   WM39   setup 이 관리자 승인 한 번으로 작업을 등록하고 재부팅 없이 서버가 뜬다(/api/health).
#          (워크플랜의 「설정 둘 · 작업 둘」 은 구현에서 server.toml 하나 · 작업 하나다 — 워커 자리는
#          그 서버의 레인이다. 이 줄은 구현을 본다.)
#   WM43   방화벽 규칙 rcm-tcp-<포트> · rcm-mdns 가 들어옴 · 허용 · Private,Domain · 프로그램 Any 로
#          생기고 installed.json 에 이름이 적힌다. 다시 실행해도 규칙이 늘지 않는다.
#   WM44   Public 망이면 범주를 바꿀지 묻는다(사람이 터미널에서 답한다).
#   WM90   예 → Private 으로 바뀌고 규칙이 있다 · 아니요 → 범주 그대로, 규칙은 있다.
#   WM108  규칙의 프로그램 조건이 Any 이고 맥이 포트로 닿는다.
#   WM40   재부팅 뒤 아무도 로그인하지 않아도 서버가 뜬다 — 이 하네스가 재부팅하지 않는다.
#          M17_KEEP=1 로 한 번 돌리고, 사람이 재부팅한 뒤 `--after-reboot <시험 폴더>` 로 보고 거둔다.
#
# Windows PC 의 Git Bash 에서 돌린다. 관리자 승인 창이 뜬다 — 사람이 승인해야 한다(setup 한 번,
# 되돌리기 한 번, 작업 지우기 한 번 더 뜰 수 있다). 승인하지 않으면 그 줄은 UNKNOWN 이다.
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
#     rcm-* 방화벽 규칙이 있거나, 작업 com.remote-ci-monitor.server 가 있으면 아무것도 만들지 않고
#     멈춘다. 거두는 단계가 이 실행이 만든 것만 되돌리게 하려는 것이다 — 거두기 앞에서도 적힌 규칙이
#     이 실행의 이름(rcm-tcp-<포트> · rcm-mdns)이 아니면 되돌리지 않는다.
#   - 신호는 이 하네스가 띄운 자식에게만 보낸다. 비밀(토큰)은 찍지 않는다.
#
# 판정 줄(out/summary.txt): `PASS|FAIL|UNKNOWN <ID> <글>`. 모르면 PASS 가 아니다. 종료 코드: FAIL 이
# 하나라도 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PREFIX="rcm-devtest-m17pr7-"
PORT_LO=8790
PORT_HI=8899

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

PD=${PROGRAMDATA:-C:/ProgramData}

# installed.json 에 적힌 방화벽 규칙 이름과 망 프로필 이름 — 한 줄에 하나. 파일이 없으면 아무것도
# 없다. 그 밖에 읽을 수 없거나 꼴이 예상과 다르면(예외 · 목록 · 문자열 …) `?` 한 줄이다 — 호출한 쪽이
# 낯선 것으로 센다(읽지 못한 것을 「없다」로 삼키지 않는다)
recorded_entries() {
  local out
  out=$("$PY" -c "
import json, sys


def entries(doc):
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
        found += [label + ' ' + str(i.get('name', '')) for i in items]
    return found


try:
    with open(sys.argv[1] + '/rcm/installed.json', encoding='utf-8') as f:
        lines = entries(json.load(f))
except FileNotFoundError:
    sys.exit(0)
except Exception:
    lines = ['?']
print('\n'.join(lines))
" "$PD" | tr -d '\r') || out='?'
  [ -z "$out" ] || printf '%s\n' "$out"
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
  [ "$state" != 2 ] || die "cannot read the scheduled tasks (nothing was made)"
  [ "$state" != 0 ] || found="$found; the task com.remote-ci-monitor.server exists"
  [ -z "$found" ] || die "pre-flight: this machine already has rcm state${found} — this run reverts what it made, so it needs a machine without any (nothing was made)"
}

if [ -n "$AFTER" ]; then
  # shellcheck disable=SC1091
  . "$AFTER/state.env"
  D=$AFTER
else
  PORT=${M17_PORT:-$(pick_port)} || die "no free port in $PORT_LO-$PORT_HI"
  case "$PORT" in "" | *[!0-9]*) die "bad port $PORT" ;; esac
  { [ "$PORT" -ge "$PORT_LO" ] && [ "$PORT" -le "$PORT_HI" ]; } || die "port $PORT is outside $PORT_LO-$PORT_HI (8787 is production)"
  NAME=${M17_NAME:-$(date +%Y%m%d-%H%M%S)}
  case "$NAME" in *[!0-9a-z-]*) die "M17_NAME may hold only 0-9 a-z and -" ;; esac
  LABEL="com.example.rcm-test-m17pr7-$NAME"
  D="$HOME/.local/share/${PREFIX}${NAME}"
  preflight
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
$ErrorActionPreference = 'SilentlyContinue'
Get-NetConnectionProfile | ForEach-Object {
  [pscustomobject]@{ name = $_.Name; index = $_.InterfaceIndex; category = [string]$_.NetworkCategory } |
    ConvertTo-Json -Compress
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

# 거두기 — 되돌리기(승인 창) · 작업 지우기 · 서버가 멈췄는지
cleanup() {
  # 이 실행이 만든 것만 거둔다. 시작 전 검사가 규칙 · 기록 · 서버 작업이 없음을 보였으니 지금 적힌 것은
  # 이 실행의 것이다 — 그래도 이 실행의 규칙 이름이 아닌 것이 적혀 있으면 되돌리지 않는다
  local stray="" entry
  while IFS= read -r entry; do
    case "$entry" in
      "" | "rule rcm-tcp-$PORT" | "rule rcm-mdns" | "network "*) ;;
      *) stray="$stray [$entry]" ;;
    esac
  done < <(recorded_entries)
  if [ -n "$stray" ]; then
    fail CLEANUP "installed.json lists entries this run did not make:$stray — nothing was reverted; look at it by hand"
    return
  fi
  rcmcmd setup --revert-network >"$OUT/revert.txt" 2>&1 || true
  "$PY" -c "
from remote_ci_monitor import install
from remote_ci_monitor.core import setup as c
try:
    install.remove_service('$LABEL', manager=c.TASK)
except install.ServiceError as e:
    print(e)
" >"$OUT/remove-task.txt" 2>&1 || true
  sleep 2
  local left="" listed state
  # 읽지 못한 것은 「남지 않았다」가 아니다 — 없음은 읽는 데 성공하고 비었을 때뿐이다
  listed=$(rules) || left="$left rules(unreadable)"
  [ -z "$listed" ] || left="$left rules"
  task_state "$LABEL"
  state=$?
  [ "$state" != 0 ] || left="$left task"
  [ "$state" != 2 ] || left="$left task(unreadable)"
  ! health_ok || left="$left server"
  if [ -z "$left" ]; then
    pass CLEANUP "규칙 · 작업 · 서버가 사라졌다"
  else
    fail CLEANUP "남은 것:$left(out/revert.txt · out/remove-task.txt) — 손으로: rcm setup --revert-network, schtasks /Delete /TN $LABEL"
  fi
}

if [ -n "$AFTER" ]; then
  # ── WM40 — 재부팅 뒤 ───────────────────────────────────────────────
  if health_ok; then
    if [ "$mac_ready" = 1 ]; then
      code=$(ssh -o BatchMode=yes -o ConnectTimeout=10 "$M17_MAC_SSH" "curl -s -m 10 -o /dev/null -w %{http_code} $LAN_URL/api/health" 2>/dev/null || true)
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
  if grep -q '^FAIL' "$SUMMARY"; then exit 1; fi
  if grep -q '^UNKNOWN' "$SUMMARY"; then exit 3; fi
  exit 0
fi

printf 'PORT=%s\nLABEL=%s\nNAME=%s\nBIND=%s\nM17_LAN_IP=%s\nM17_MAC_SSH=%s\n' \
  "$PORT" "$LABEL" "$NAME" "$BIND" "${M17_LAN_IP:-}" "${M17_MAC_SSH:-}" >"$D/state.env"

SETUP=(setup --role coordinator-worker --bind "$BIND" --port "$PORT" --label "$LABEL"
  --config "$(win_path "$D/server.toml")" --data-dir "$(win_path "$D/data")" --no-advertise)

before_rules=$(rules | wc -l | tr -d ' ')
echo ">>> 관리자 승인 창이 뜬다. 승인한다." >&2

# ── WM39 — 등록과 기동 ─────────────────────────────────────────────────
rcmcmd "${SETUP[@]}" --yes >"$OUT/setup1.txt" 2>&1
code=$?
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
  grep -q '^FAIL' "$SUMMARY" && exit 1
  exit 3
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
rcmcmd "${SETUP[@]}" --force all --yes >"$OUT/setup2.txt" 2>&1 || true
rules >"$OUT/rules2.jsonl"
n1=$(wc -l <"$OUT/rules1.jsonl" | tr -d ' ')
n2=$(wc -l <"$OUT/rules2.jsonl" | tr -d ' ')
[ "$n1" = "$n2" ] || bad="$bad rerun($n1->$n2)"
if [ -z "$bad" ]; then
  pass WM43 "두 규칙이 Inbound Allow Private,Domain Program=Any 로 있고 installed.json 에 적혔으며 다시 실행해도 $n2 개다(실행 전 rcm-* 규칙 $before_rules 개)"
else
  fail WM43 "맞지 않는 것:$bad(out/rules1.jsonl · out/rules2.jsonl · out/setup2.txt)"
fi

# ── WM108 — 프로그램 조건 Any, 맥이 닿는다 ────────────────────────────
prog=$(jfield "$tcp" program <"$OUT/rules2.jsonl")
profiles >"$OUT/profiles1.jsonl"
if [ "$prog" != Any ]; then
  fail WM108 "규칙 $tcp 의 프로그램 조건이 Any 가 아니다(${prog:-없음})"
elif [ "$mac_ready" = 0 ]; then
  unknown WM108 "프로그램 조건은 Any 이다. 맥을 가리키지 않아(M17_LAN_IP · M17_MAC_SSH) 맥에서 닿는지는 보지 못했다"
elif grep -q '"category":"Public"' "$OUT/profiles1.jsonl"; then
  unknown WM108 "프로그램 조건은 Any 이다. 연결된 망이 Public 이라 닿지 않는 것이 맞다 — Private 으로 바꾼 뒤 다시 본다"
else
  code=$(ssh -o BatchMode=yes -o ConnectTimeout=10 "$M17_MAC_SSH" "curl -s -m 10 -o /dev/null -w %{http_code} $LAN_URL/api/health" 2>/dev/null || true)
  if [ "$code" = 200 ]; then
    pass WM108 "규칙의 프로그램 조건이 Any 이고 맥이 $LAN_URL/api/health 에서 200 을 받았다"
  else
    fail WM108 "프로그램 조건은 Any 인데 맥에서 닿지 않는다(HTTP ${code:-없음})"
  fi
fi

# ── WM44 · WM90 — Public 망의 물음 ─────────────────────────────────────
pub=$(grep '"category":"Public"' "$OUT/profiles1.jsonl" | sed -n 1p)
if [ -z "$pub" ]; then
  unknown WM44 "연결된 망 중 Public 이 없다 — 이 PC 의 망을 Public 으로 두고 다시 돌린다"
  unknown WM90 "연결된 망 중 Public 이 없다"
elif [ -z "${M17_ANSWER:-}" ] || [ ! -t 0 ] || [ ! -t 1 ]; then
  unknown WM44 "Public 망이 있지만 물음에 답할 터미널이 없거나 M17_ANSWER 가 없다(--yes 는 묻지도 바꾸지도 않는다)"
  unknown WM90 "같은 까닭"
else
  netname=$(echo "$pub" | "$PY" -c "import json,sys; print(json.loads(sys.stdin.read())['name'])")
  rules >"$OUT/rules3.jsonl"
  echo ">>> 이제 setup 이 「Change $netname to Private」 를 묻는다. '$M17_ANSWER' 를 입력한다." >&2
  rcmcmd "${SETUP[@]}" --force all
  profiles >"$OUT/profiles2.jsonl"
  read -r -p "setup 이 Public 망을 Private 으로 바꿀지 물었나? (y/n) " asked
  now=$(grep -F "\"name\":\"$netname\"" "$OUT/profiles2.jsonl" | sed -n 1p | "$PY" -c "import json,sys; print(json.loads(sys.stdin.read() or '{}').get('category',''))")
  if [ "$asked" = y ]; then
    pass WM44 "setup 이 물었다(시험하는 사람이 확인했다). 물음 앞의 규칙은 $(wc -l <"$OUT/rules3.jsonl" | tr -d ' ') 개였다"
  else
    fail WM44 "setup 이 Public 망을 바꿀지 묻지 않았다고 했다"
  fi
  want=Public
  [ "$M17_ANSWER" = y ] && want=Private
  rules >"$OUT/rules4.jsonl"
  if [ "$now" = "$want" ] && [ -n "$(rules | sed -n 1p)" ]; then
    pass WM90 "답 $M17_ANSWER 뒤 $netname 은 $now 이고 규칙은 그대로 $(wc -l <"$OUT/rules4.jsonl" | tr -d ' ') 개다"
  else
    fail WM90 "답 $M17_ANSWER 뒤 $netname 은 ${now:-?} 인데 $want 이어야 한다(out/profiles2.jsonl)"
  fi
fi

# ── WM40 — 재부팅은 사람이 한다 ────────────────────────────────────────
if [ "${M17_KEEP:-}" = 1 ]; then
  unknown WM40 "재부팅 시험을 기다린다: 이 PC 를 재부팅하고 로그인하지 않은 채 기다린 뒤 bash scripts/acceptance/m17_pr7_live.sh --after-reboot $D"
  echo "--- $SUMMARY"
  cat "$SUMMARY"
  echo "(거두지 않았다: 작업 $LABEL · 규칙 · 서버가 남아 있다)"
  if grep -q '^FAIL' "$SUMMARY"; then exit 1; fi
  exit 3
fi
unknown WM40 "재부팅 시험은 하지 않았다(M17_KEEP=1 로 돌리고 --after-reboot 로 본다)"

cleanup
echo "--- $SUMMARY"
cat "$SUMMARY"
if grep -q '^FAIL' "$SUMMARY"; then exit 1; fi
if grep -q '^UNKNOWN' "$SUMMARY"; then exit 3; fi
exit 0
