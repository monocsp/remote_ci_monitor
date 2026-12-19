#!/usr/bin/env bash
# M17 R3 실기 — docs/m17-workplan.md §7 의 WM83 (짝지은 Windows rcmw 워커의 떠나기 · SSH 준비 · 메인 되기).
#
#   WM83-leave  Windows 의 rcmw 워커가 시험 서버에 붙어 `rcm leave` 한다 → 앞단이 종료 0 으로 끝나고
#               rcmw 가 남지 않으며 서버의 워커 목록에서 빠진다. 같은 일을 Python 워커로 먼저 하고
#               두 결과(`rcm leave --json` 의 state, 앞단 종료 코드, 목록)가 같아야 한다.
#   WM83-ssh    맥 메인이 짝지은 Windows rcmw 워커의 SSH 준비 — 맥에서 `ssh rcm-<워커>` 가 들어간다.
#   WM83-main   맥 메인 → 짝지은 Windows rcmw 워커로 메인 교체.
#
# 앞의 둘은 이 PC 한 대로 돈다. 뒤의 둘은 짝지은 맥 메인과 맥에서 ssh 가 필요하다(WM34 · WM50 이 Python
# 워커로 쓰는 같은 도우미를 rcmw 가 부른다). 맥을 가리키지 않으면 UNKNOWN 이고 PASS 가 아니다:
#
#   M17_MAC_SSH=<사용자@맥>      맥에 ssh 로 닿는 이름
#   M17_MAC_RCM=<맥의 rcm 경로>  맥에 깔린 rcm 의 절대 경로(운영 서비스의 venv 가 아닌 것)
#   M17_LAN_IP=<이 PC 의 LAN IPv4>  맥이 이 PC 에 닿는 주소
#   M17_RCMW=<rcmw.exe 경로>     없으면 이 체크아웃의 rust/target/release/rcmw.exe (cargo build --release)
#   M17_PORT=8852                시험 범위(8790~8899)의 빈 포트. 없으면 8790 부터 고른다
#   M17_NAME=<새 이름>           시험 폴더 ~/.local/share/rcm-devtest-m17r3-<새 이름>
#
#   bash scripts/acceptance/m17_r3_live.sh --list
#   bash scripts/acceptance/m17_r3_live.sh
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv 만 쓴다. 운영(8787 · 운영 설정 · 운영 데이터 · 서비스)은 읽지도 쓰지도 않는다.
#   - 시험 폴더는 새로 만든다. 있는 폴더는 받지 않고, 이 하네스는 어떤 폴더도 지우지 않는다.
#   - 모든 rcm 명령은 시험 폴더 안의 HOME 과 --config 로 돈다. 셸의 RCM_* 는 지운다.
#   - 신호는 이 하네스가 띄운 자식에게만 보낸다. 비밀(토큰)은 찍지 않는다.
#
# 판정 줄(out/summary.txt): `PASS|FAIL|UNKNOWN <ID> <글>`. 모르면 PASS 가 아니다. 종료 코드: FAIL 이
# 하나라도 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PREFIX="rcm-devtest-m17r3-"
PORT_LO=8790
PORT_HI=8899

die() {
  echo "m17_r3_live: $*" >&2
  exit 2
}

table() {
  cat <<'EOF'
WM83-leave|rcmw 워커의 rcm leave 가 Python 워커와 같다 → 앞단 종료 0, rcmw 프로세스 0, 서버 목록에서 빠짐, leave --json 의 state 가 같음
WM83-ssh|맥 메인이 짝지은 Windows rcmw 워커의 SSH 를 준비한다 → 맥에서 ssh rcm-<워커> 가 들어감 (맥 필요)
WM83-main|맥 메인 → 짝지은 Windows rcmw 워커로 메인 교체 → 큐 · 토큰 · 기기가 옮겨짐 (맥 필요)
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
  EXE_DEFAULT="$ROOT/rust/target/release/rcmw.exe"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  die "WM83 runs on a Windows PC (this checkout has a POSIX .venv)"
else
  die "no .venv in $ROOT"
fi
export PYTHONUTF8=1
unset "${!RCM_@}" 2>/dev/null || true
RCM=("$PY" -m remote_ci_monitor.cli)
RCMW=${M17_RCMW:-$EXE_DEFAULT}
[ -f "$RCMW" ] || die "no rcmw.exe at $RCMW (cargo build --release --locked in rust/, or set M17_RCMW)"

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
mkdir -p "$(dirname "$D")" && mkdir "$D" && mkdir "$D/home" "$D/out" || die "cannot make $D"
mkdir -p "$D/home/.config" "$D/home/.local/share" "$D/home/.cache" "$D/home/.local/state" "$D/home/local"
mkdir -p "$D/home/roaming" "$D/home/programdata" "$D/temp"
win_path() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else echo "$1"; fi; }
ISO=(
  "HOME=$D/home"
  "XDG_CONFIG_HOME=$D/home/.config"
  "XDG_DATA_HOME=$D/home/.local/share"
  "XDG_CACHE_HOME=$D/home/.cache"
  "XDG_STATE_HOME=$D/home/.local/state"
  "USERPROFILE=$(win_path "$D/home")"
  "LOCALAPPDATA=$(win_path "$D/home/local")"
  "APPDATA=$(win_path "$D/home/roaming")"
  "ProgramData=$(win_path "$D/home/programdata")"
  "ALLUSERSPROFILE=$(win_path "$D/home/programdata")"
  "TEMP=$(win_path "$D/temp")"
  "TMP=$(win_path "$D/temp")"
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
}
trap 'stop_all; echo "evidence: $D"' EXIT
trap 'stop_all; exit 130' INT TERM

slash() { echo "$1" | sed 's#\\#/#g'; }
DW=$(slash "$(win_path "$D")")
private() { # 토큰이 든 파일은 이 사용자만 열 수 있게 한다(Windows)
  # 실패하면 넘어가지 않는다 — 이 파일들에는 살아 있는 토큰이 있다. 증거 요약에 경고를 남기고 멈춘다
  if ! MSYS2_ARG_CONV_EXCL='*' icacls "$(win_path "$1")" /inheritance:r /grant:r "${USERNAME}:F" >/dev/null 2>&1; then
    echo "WARN private-failed $1: icacls could not restrict the file; it holds a live token" | tee -a "$SUMMARY"
    die "icacls failed on $1 (the file holds a live token)"
  fi
}

cat >"$D/server.toml" <<EOF
[server]
bind = "127.0.0.1"
port = $PORT
data_dir = '$DW/data'
grace_seconds = 1
min_free_bytes = 0
lanes = 1
worker_timeout_seconds = 10
worker_heartbeat_seconds = 1
worker_claim_wait_seconds = 2

[[presets]]
name = "ok-win"
pool = "m17-win"
description = "Fake preset: prints a marker and exits 0"
argv = ["sh", "-c", "echo from-win; echo ::rcm::summary::m17 ok"]
timeout_seconds = 60
EOF

rcmcmd() { env "${ISO[@]}" "${RCM[@]}" "$@"; }

rcmcmd token --config "$D/server.toml" add verifier >"$D/client.token" 2>"$OUT/token.err" || die "token add failed"
rcmcmd token --config "$D/server.toml" add --worker m17-py >"$D/py.token" 2>>"$OUT/token.err" || die "worker token add failed"
rcmcmd token --config "$D/server.toml" add --worker m17-rs >"$D/rs.token" 2>>"$OUT/token.err" || die "worker token add failed"
private "$D/client.token"
private "$D/py.token"
private "$D/rs.token"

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

listed() { # 서버 목록에 그 이름의 워커가 있나
  "$PY" -c "
import json,sys,urllib.request
req=urllib.request.Request(sys.argv[1]+'/api/status',headers={'Authorization':'Bearer '+open(sys.argv[3]).read().strip()})
d=json.load(urllib.request.urlopen(req,timeout=5))
sys.exit(0 if any(w.get('worker')==sys.argv[2] for w in d['server']['workers']) else 1)" "$URL" "$1" "$D/client.token" 2>/dev/null
}

# 한 워커로 붙고 떠난다. 결과를 한 줄 `front=<코드> state=<state> listed=<0|1> rcmw=<남은 수>` 로 돌려준다
leave_one() {
  local kind=$1 name=$2 token_file=$3 impl_lines=""
  [ "$kind" = rust ] && impl_lines="implementation = \"rust\"
rust_binary = '$(slash "$(win_path "$RCMW")")'"
  cat >"$D/$kind.toml" <<EOF
server = "$URL"
token = "$(cat "$token_file")"
name = "$name"
pool = "m17-win"
lanes = 1
data_dir = '$DW/worker-$kind'
$impl_lines
EOF
  private "$D/$kind.toml"
  env "${ISO[@]}" "${RCM[@]}" worker --config "$D/$kind.toml" >"$OUT/worker-$kind.log" 2>&1 &
  local front=$!
  PIDS+=("$front")
  local seen=0
  for _ in $(seq 1 60); do
    if listed "$name"; then seen=1; break; fi
    sleep 1
  done
  [ "$seen" = 1 ] || { echo "front=none state=never-registered listed=0 rcmw=0"; return; }
  rcmcmd leave --config "$D/$kind.toml" --yes --json >"$OUT/leave-$kind.json" 2>"$OUT/leave-$kind.err"
  local code="running"
  for _ in $(seq 1 60); do
    if ! kill -0 "$front" 2>/dev/null; then wait "$front"; code=$?; break; fi
    sleep 1
  done
  local state left=0 rcmw
  state=$("$PY" -c "
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1],encoding='utf-8') if l.startswith('{')]
print(rows[0].get('state','') if rows else 'none')" "$OUT/leave-$kind.json")
  listed "$name" && left=1
  # 이 워커의 데이터 폴더를 가리키는 rcmw 가 남았나(세션 파일의 pid 가 살아 있나)
  rcmw=$("$PY" - "$D/worker-$kind" <<'PYEOF'
import glob, json, subprocess, sys
n = 0
for path in glob.glob(sys.argv[1] + "/worker-sessions/*/rcmw.json"):
    try:
        pid = json.load(open(path, encoding="utf-8")).get("pid")
    except (OSError, ValueError):
        continue
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    n += 1 if "rcmw.exe" in out else 0
print(n)
PYEOF
)
  echo "front=$code state=$state listed=$left rcmw=$rcmw"
}

# ── WM83-leave ─────────────────────────────────────────────────────────
py=$(leave_one python m17-py "$D/py.token")
rs=$(leave_one rust m17-rs "$D/rs.token")
echo "python: $py" >"$OUT/leave-compare.txt"
echo "rust:   $rs" >>"$OUT/leave-compare.txt"
if [ "$py" = "front=0 state=removed listed=0 rcmw=0" ] && [ "$rs" = "$py" ]; then
  pass WM83-leave "rcmw 워커의 떠나기가 Python 워커와 같다: $rs"
elif [ "${py%% *}" = "front=none" ] || [ "${rs%% *}" = "front=none" ]; then
  fail WM83-leave "워커가 60초 안에 붙지 않았다(python: $py / rust: $rs, out/worker-*.log)"
else
  fail WM83-leave "결과가 다르다 python: $py / rust: $rs (out/leave-*.json · out/worker-*.log)"
fi

# ── WM83-ssh · WM83-main ───────────────────────────────────────────────
if [ -z "${M17_MAC_SSH:-}" ] || [ -z "${M17_MAC_RCM:-}" ] || [ -z "${M17_LAN_IP:-}" ]; then
  unknown WM83-ssh "짝지은 맥 메인을 가리키지 않았다(M17_MAC_SSH · M17_MAC_RCM · M17_LAN_IP)"
  unknown WM83-main "짝지은 맥 메인을 가리키지 않았다(M17_MAC_SSH · M17_MAC_RCM · M17_LAN_IP)"
else
  unknown WM83-ssh "맥 메인과 짝짓는 순서는 WM34 의 실기 줄과 같다 — rcmw 워커로 한 번 돌려 사람이 확인한다"
  unknown WM83-main "맥 메인과 짝짓는 순서는 WM50 의 실기 줄과 같다 — rcmw 워커로 한 번 돌려 사람이 확인한다"
fi

# ── 거두기 ─────────────────────────────────────────────────────────────
stop_all
sleep 1
if "$PY" -c "import urllib.request,sys; urllib.request.urlopen(sys.argv[1]+'/api/health',timeout=2)" "$URL" 2>/dev/null; then
  fail CLEANUP "서버가 아직 답한다"
else
  pass CLEANUP "띄운 프로세스가 사라졌다"
fi

echo "--- $SUMMARY"
cat "$SUMMARY"
if grep -q '^FAIL' "$SUMMARY"; then exit 1; fi
if grep -q '^UNKNOWN' "$SUMMARY"; then exit 3; fi
exit 0
