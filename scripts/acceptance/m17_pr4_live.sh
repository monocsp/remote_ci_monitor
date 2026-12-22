#!/usr/bin/env bash
# M17 PR4 실기 — docs/m17-workplan.md §5 의 PR4 실기 행 WM15 · WM20 (Windows 코디네이터).
#
#   WM15  Windows 메인에 맥 워커가 붙어 잡을 받는다 — 잡 succeeded, 로그가 Windows 메인의 `rcm logs`
#         로 끝까지 나온다.
#   WM20  Windows 메인의 mDNS 광고를 맥이 찾는다 — 맥의 `rcm discover` 목록에 하나, Windows 는
#         인터페이스마다 광고한다. 광고가 못 켜지면 `/api/health` `advertise.error` 가 이유를 말한다.
#
# Windows PC 의 Git Bash 에서 돌린다. 맥은 ssh 로 닿는 기계다. 둘 다 환경 변수로 준다:
#
#   M17_LAN_IP=<이 PC 의 LAN IPv4>      맥이 이 PC 에 닿는 주소(Wi-Fi 쪽, Tailscale 이 아닌 것)
#   M17_MAC_SSH=<사용자@맥>             맥에 ssh 로 닿는 이름
#   M17_MAC_RCM=<맥의 rcm 경로>         맥에 깔린 rcm 의 절대 경로(운영 서비스의 venv 가 아닌 것)
#   M17_PORT=8851                       시험 범위(8790~8899)의 빈 포트. 없으면 8790 부터 고른다
#   M17_NAME=<새 이름>                  시험 폴더 ~/.local/share/rcm-devtest-m17pr4-<새 이름>
#
#   bash scripts/acceptance/m17_pr4_live.sh --list
#   M17_LAN_IP=192.0.2.10 M17_MAC_SSH=me@mac M17_MAC_RCM=/Users/me/rcm/.venv/bin/rcm \
#     bash scripts/acceptance/m17_pr4_live.sh
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv 만 쓴다. 운영(8787 · 운영 설정 · 운영 데이터 · 서비스)은 읽지도 쓰지도 않는다.
#   - 시험 폴더는 새로 만든다. 있는 폴더는 받지 않고, 이 하네스는 어떤 폴더도 지우지 않는다.
#   - 모든 rcm 명령은 시험 폴더 안의 HOME 과 --config 로 돈다. 셸의 RCM_* 는 지운다.
#   - 이 PC 의 서버 광고 이름은 `m17pr4-devtest` 라 운영 서버와 섞이지 않는다. 맥 쪽은 그 이름만 센다.
#   - 신호는 이 하네스가 띄운 자식에게만 보낸다.
#   - 비밀(토큰)은 찍지 않는다. 맥으로는 ssh 의 표준입력으로만 건넨다.
#
# 판정 줄(out/summary.txt): `PASS|FAIL|UNKNOWN <ID> <글>`. 모르면 PASS 가 아니다. 종료 코드: FAIL 이
# 하나라도 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PREFIX="rcm-devtest-m17pr4-"
ADV_NAME="m17pr4-devtest"
PORT_LO=8790
PORT_HI=8899

die() {
  echo "m17_pr4_live: $*" >&2
  exit 2
}

table() {
  cat <<'EOF'
WM15|맥 워커가 이 서버에 붙어 풀 m17-mac 의 잡을 받는다 → 잡 succeeded, 맥의 이름이 job.worker, rcm logs 가 끝까지(마커 줄 포함)
WM20|이 서버가 인터페이스마다 광고한다(/api/health advertise.on) 그리고 맥의 rcm discover 가 m17pr4-devtest 를 한 번 찾는다
CLEANUP|띄운 프로세스가 모두 사라짐
EOF
}

if [ "${1:-}" = "--list" ]; then
  table
  exit 0
fi

# ── 시작 전 검사 ───────────────────────────────────────────────────────
if [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/.venv/Scripts/python.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  die "no .venv in $ROOT"
fi
export PYTHONUTF8=1
unset "${!RCM_@}" 2>/dev/null || true
RCM=("$PY" -m remote_ci_monitor.cli)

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

PORT=${M17_PORT:-$(pick_port)} || die "no free port in $PORT_LO-$PORT_HI"
case "$PORT" in "" | *[!0-9]*) die "bad port $PORT" ;; esac
{ [ "$PORT" -ge "$PORT_LO" ] && [ "$PORT" -le "$PORT_HI" ]; } || die "port $PORT is outside $PORT_LO-$PORT_HI (8787 is production)"

NAME=${M17_NAME:-$(date +%Y%m%d-%H%M%S)}
D="$HOME/.local/share/${PREFIX}${NAME}"
[ ! -e "$D" ] || die "$D exists — pick another M17_NAME (this script never deletes a folder)"
mkdir -p "$(dirname "$D")" && mkdir "$D" && mkdir "$D/home" "$D/out" "$D/tree" || die "cannot make $D"
# 모든 rcm 명령이 보는 홈 · XDG · 윈도 사용자 폴더는 시험 폴더 안이다. 진짜 %LOCALAPPDATA%\rcm 은 건드리지 않는다.
# ssh 는 이 환경 없이 부른다(진짜 ~/.ssh 가 필요하다).
mkdir -p "$D/home/.config" "$D/home/.local/share" "$D/home/.cache" "$D/home/.local/state" "$D/home/local"
win_path() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else echo "$1"; fi; }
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
: >"$SUMMARY"

pass() { echo "PASS $1 $2" | tee -a "$SUMMARY"; }
fail() { echo "FAIL $1 $2" | tee -a "$SUMMARY"; }
unknown() { echo "UNKNOWN $1 $2" | tee -a "$SUMMARY"; }

PIDS=()
stop_all() {
  local pid wp
  for pid in "${PIDS[@]:-}"; do
    [ -n "$pid" ] || continue
    if [ -r "/proc/$pid/winpid" ]; then
      wp=$(cat "/proc/$pid/winpid")
      taskkill //PID "$wp" //T //F >/dev/null 2>&1 || true
    else
      kill "$pid" 2>/dev/null || true
    fi
  done
  PIDS=()
  # 로컬 ssh 를 끊어도 맥의 워커는 남는다 — 이 실행의 데이터 폴더를 쓰는 워커만 맥에서 끈다
  if [ -n "${MAC_DIR:-}" ]; then
    ssh -o BatchMode=yes -o ConnectTimeout=10 "$M17_MAC_SSH" \
      "pkill -f -- '[/].local/share/$MAC_DIR/worker' ; sleep 3; pkill -9 -f -- '[/].local/share/$MAC_DIR/worker'; true" \
      >/dev/null 2>&1 || true
  fi
}
mac_worker_left() {
  [ -n "${MAC_DIR:-}" ] || return 1
  ssh -o BatchMode=yes -o ConnectTimeout=10 "$M17_MAC_SSH" "pgrep -f -- '[/].local/share/$MAC_DIR/worker'" >/dev/null 2>&1
}
trap 'stop_all; echo "evidence: $D"' EXIT
trap 'stop_all; exit 130' INT TERM

cfg_path() { # 경로를 TOML 리터럴 문자열에 넣을 수 있게 슬래시로
  echo "$1" | sed 's#\\#/#g'
}

BIND=${M17_BIND:-0.0.0.0}
cat >"$D/server.toml" <<EOF
[server]
bind = "$BIND"
port = $PORT
data_dir = '$(cfg_path "$D")/data'
advertise = true
advertise_name = "$ADV_NAME"
grace_seconds = 1
min_free_bytes = 0
worker_timeout_seconds = 30

[[presets]]
name = "ok-mac"
pool = "m17-mac"
description = "Fake preset: prints markers and exits 0"
argv = ["sh", "-c", "echo ::rcm::step::hello; echo from-mac; echo ::rcm::summary::m17 ok"]
timeout_seconds = 60
EOF

rcmcmd() { env "${ISO[@]}" "${RCM[@]}" "$@"; }

rcmcmd token --config "$D/server.toml" add verifier >"$D/client.token" 2>"$OUT/token.err" || die "token add failed"
rcmcmd token --config "$D/server.toml" add --worker m17-mac-1 >"$D/worker.token" 2>>"$OUT/token.err" || die "worker token add failed"

env "${ISO[@]}" "${RCM[@]}" serve --config "$D/server.toml" >"$OUT/server.log" 2>&1 &
PIDS+=("$!")
URL="http://127.0.0.1:$PORT"
ok=0
for _ in $(seq 1 100); do
  if "$PY" -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen(sys.argv[1]+'/api/health',timeout=2).status==200 else 1)" "$URL" 2>/dev/null; then
    ok=1
    break
  fi
  sleep 0.3
done
[ "$ok" = 1 ] || { cat "$OUT/server.log" >&2; die "the test server did not come up"; }

client() { RCM_SERVER="$URL" RCM_TOKEN="$(tr -d "\r" <"$D/client.token")" env "${ISO[@]}" "${RCM[@]}" "$@"; }
health() { "$PY" -c "import urllib.request,sys; print(urllib.request.urlopen(sys.argv[1]+'/api/health',timeout=5).read().decode())" "$URL"; }

HEALTH=$(health)
echo "$HEALTH" | "$PY" -c "import json,sys; d=json.load(sys.stdin); d.pop('token',None); print(json.dumps(d))" >"$OUT/health.json"

mac_ready=1
[ -n "${M17_LAN_IP:-}" ] && [ -n "${M17_MAC_SSH:-}" ] && [ -n "${M17_MAC_RCM:-}" ] || mac_ready=0
LAN_URL="http://${M17_LAN_IP:-}:$PORT"

# ── WM20 — 광고 ────────────────────────────────────────────────────────
adv=$(echo "$HEALTH" | "$PY" -c "import json,sys; a=json.load(sys.stdin).get('advertise') or {}; print(a.get('on'), '|', a.get('error') or '')")
case "$adv" in
  "True | ") adv_on=1 ;;
  *) adv_on=0 ;;
esac
if [ "$mac_ready" = 0 ]; then
  if [ "$adv_on" = 1 ]; then
    unknown WM20 "advertise.on 은 참이지만 맥을 가리키지 않았다(M17_LAN_IP · M17_MAC_SSH · M17_MAC_RCM) — 찾기는 보지 못했다"
  else
    unknown WM20 "광고가 꺼져 있다: ${adv#*| } — 맥도 가리키지 않았다"
  fi
else
  if [ "$adv_on" != 1 ]; then
    fail WM20 "이 서버의 광고가 꺼져 있다: ${adv#*| }"
  else
    # 맥이 찾는다 — 찾기는 몇 초 걸린다. 이름이 한 번 나와야 한다
    found=0
    for _ in 1 2 3; do
      ssh -o BatchMode=yes -o ConnectTimeout=10 "$M17_MAC_SSH" "$M17_MAC_RCM discover" >"$OUT/mac-discover.txt" 2>&1 || true
      found=$(grep -c "$ADV_NAME" "$OUT/mac-discover.txt" || true)
      [ "${found:-0}" -ge 1 ] && break
    done
    if [ "${found:-0}" = 1 ]; then
      pass WM20 "맥의 rcm discover 가 $ADV_NAME 를 한 번 찾았고 advertise.on 이 참이다"
    elif [ "${found:-0}" -gt 1 ]; then
      fail WM20 "맥의 rcm discover 목록에 $ADV_NAME 가 $found 번 나왔다(한 번이어야 한다)"
    else
      fail WM20 "맥의 rcm discover 가 $ADV_NAME 를 찾지 못했다(out/mac-discover.txt)"
    fi
  fi
fi

# ── WM15 — 맥 워커 ─────────────────────────────────────────────────────
if [ "$mac_ready" = 0 ]; then
  unknown WM15 "맥을 가리키지 않았다(M17_LAN_IP · M17_MAC_SSH · M17_MAC_RCM)"
else
  # 토큰은 ssh 표준입력으로만 건넨다. 맥의 워커는 이 하네스가 끝날 때 stop_all 이 맥에서 끈다
  MAC_DIR="rcm-devtest-m17pr4-$NAME"
  ssh -o BatchMode=yes "$M17_MAC_SSH" "mkdir -p \$HOME/.local/share/$MAC_DIR/home" >/dev/null 2>&1 || true
  (
    tr -d "\r" <"$D/worker.token" | ssh -o BatchMode=yes "$M17_MAC_SSH" \
      "read -r T; cd \$HOME/.local/share/$MAC_DIR && HOME=\$PWD/home RCM_WORKER_TOKEN=\$T exec $M17_MAC_RCM worker --server $LAN_URL --pool m17-mac --lanes 1 --data \$PWD/worker" \
      >"$OUT/mac-worker.log" 2>&1
  ) &
  PIDS+=("$!")
  seen=0
  for _ in $(seq 1 60); do
    if client top --json 2>/dev/null | "$PY" -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if any(w.get('worker') for w in d['server']['workers']) else 1)"; then
      seen=1
      break
    fi
    sleep 1
  done
  if [ "$seen" != 1 ]; then
    fail WM15 "맥 워커가 60초 안에 이 서버에 나타나지 않았다(out/mac-worker.log)"
  else
    (cd "$D/tree" && git init -q 2>/dev/null; echo m17 >README.md)
    (cd "$D/tree" && client run ok-mac --by acceptance --timeout 60) >"$OUT/run.json" 2>"$OUT/run.err"
    code=$?
    JOB=$("$PY" -c "
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1],encoding='utf-8') if l.startswith('{')]
print(rows[-1].get('id','') if rows else '')" "$OUT/run.json")
    state=$("$PY" -c "
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1],encoding='utf-8') if l.startswith('{')]
print(rows[-1].get('state','') if rows else '')" "$OUT/run.json")
    if [ -n "$JOB" ]; then
      client logs "$JOB" >"$OUT/job-$JOB.log" 2>&1 || true
      M17_JOB_TOKEN="$(tr -d "\r" <"$D/client.token")" "$PY" - "$URL" "$JOB" >"$OUT/jobs.json" 2>&1 <<'PYEOF' || true
import json, sys, urllib.request
import os

url, job = sys.argv[1:3]
token = os.environ["M17_JOB_TOKEN"]  # 토큰은 환경으로만 — 프로세스 목록에 보이지 않게
req = urllib.request.Request(f"{url}/jobs/{job}", headers={"Authorization": f"Bearer {token}"})
doc = json.loads(urllib.request.urlopen(req, timeout=10).read())
print(json.dumps({k: doc.get(k) for k in ("id", "state", "worker", "pool", "summary", "exit_code")}))
PYEOF
    fi
    worker=$("$PY" -c "import json,sys; print((json.loads(open(sys.argv[1],encoding='utf-8').read() or '{}') or {}).get('worker') or '')" "$OUT/jobs.json" 2>/dev/null || true)
    if [ "$code" = 0 ] && [ "$state" = succeeded ] && [ -n "$worker" ] && grep -q "from-mac" "$OUT/job-$JOB.log" 2>/dev/null && grep -q "::rcm::summary::m17 ok" "$OUT/job-$JOB.log" 2>/dev/null; then
      pass WM15 "잡 $JOB succeeded, worker=$worker, rcm logs 가 끝까지 나왔다"
    elif [ -z "$worker" ] && [ "$state" = succeeded ]; then
      unknown WM15 "잡 $JOB 은 succeeded 인데 job.worker 가 비어 있다 — 로컬 레인이 답했을 수 있다"
    else
      fail WM15 "잡 ${JOB:-?} state=${state:-?} 종료 $code worker=${worker:-없음}(out/run.json · out/job-*.log)"
    fi
  fi
fi

# ── 거두기 ─────────────────────────────────────────────────────────────
stop_all
sleep 1
if "$PY" -c "import urllib.request,sys; urllib.request.urlopen(sys.argv[1]+'/api/health',timeout=2)" "$URL" 2>/dev/null; then
  fail CLEANUP "서버가 아직 답한다"
elif mac_worker_left; then
  fail CLEANUP "맥에 이 실행의 워커가 남았다(~/.local/share/$MAC_DIR/worker)"
else
  pass CLEANUP "띄운 프로세스가 사라졌다"
fi

echo "--- $SUMMARY"
cat "$SUMMARY"
if grep -q '^FAIL' "$SUMMARY"; then exit 1; fi
if grep -q '^UNKNOWN' "$SUMMARY"; then exit 3; fi
exit 0
