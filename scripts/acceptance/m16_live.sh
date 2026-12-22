#!/usr/bin/env bash
# M16 PR1 실기 — docs/m16-workplan.md §7.1 의 LC4 · LC9 (live) 두 행.
#   LC4 : 풀 `linux` 의 워커를 kill -9 하면 잡은 유예(disconnect_grace_seconds) 뒤 `lost` 가 되고,
#         `rcm wait --job N` 은 종료 3 이며, 워커가 다시 오고 끊긴 잡의 프로세스가 끝난 뒤에도 잡은 `lost`
#         그대로다(`succeeded` 가 되지 않고 종료 코드 · 요약 · 끝난 시각도 그대로이며, 늦은 결과는 있다면 `late_result` 에만 보인다).
#   LC9 : `supersede = "all"` · `concurrency_group = "rcm-ci"` · `concurrency_scope = "host"` ·
#         `placement = "any-capable"` 프리셋을 같은 ref 로 두 번(그 사이에 새 커밋) 내면 첫 잡은
#         `cancelled`(`cancelled_by = superseded`, `superseded_by` = 둘째 잡)이고 둘째 잡은 `running` 이며
#         `ran_on` 이 풀 `linux` 의 워커다(`--pool` 을 주지 않는다).
# pytest 가 부르지 않는다. 이 파일은 PR 에 들어갈 뿐이고 실행은 live-verify 단계의 격리 검증자가 한다.
#
#   bash scripts/acceptance/m16_live.sh --list
#   bash scripts/acceptance/m16_live.sh                  # 둘 다(약 3분 — 유예 90초를 실제로 기다린다)
#   bash scripts/acceptance/m16_live.sh --only LC4,LC9
#   M16_PORT=8798 bash scripts/acceptance/m16_live.sh
#
# 지키는 것(.claude/skills/_shared/test-server.md · .claude/skills/live-verify/SKILL.md §1):
#   - 이 체크아웃의 .venv/bin/rcm 만 쓴다. 운영(8787 · ~/.config/rcm · ~/.local/share/rcm · launchd ·
#     서비스 venv)은 건드리지 않는다.
#   - 시험 폴더는 새로 만든다: ~/.local/share/rcm-devtest-m16/live-<무작위>. 이미 있는 폴더는 쓰지도
#     지우지도 않는다(rm -rf 없음). /tmp 아래는 거절한다.
#   - rcm 명령은 모두 HOME=<시험>/home 과 XDG 네 폴더로, 셸의 RCM_* 는 지우고 돈다. 서버는 127.0.0.1 ·
#     advertise = false 이고 클라이언트와 워커는 주소를 명시한다. 포트는 8790~8899 의 빈 것.
#   - 프로세스는 tools/live_proc.py 로 띄우고 그 도구로만 신호를 보낸다(이름으로 찾아 죽이지 않는다).
#   - 프리셋은 표지만 찍고 자는 가짜다. 토큰은 600 파일에만 있고 argv 에 싣지 않는다.
#
# 판정 줄(out/summary.txt): `<ID> PASS|FAIL|UNKNOWN <글>`. 모르면 PASS 가 아니라 UNKNOWN 이다.
# 종료 코드: FAIL 이 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
RCM="$ROOT/.venv/bin/rcm"
PY="$ROOT/.venv/bin/python"
LIVE_PROC="$ROOT/tools/live_proc.py"
TEST_DIR_NAME="rcm-devtest-m16"
POOL="linux"
WORKER_NAME="linux-01"
# 서버 값: 유예 G 는 하한 max(T, 2·HB + 50) + 35 = 87 바로 위(M5t-b §7.5)
G=90
T=10
HB=1
PRESET_SLEEP=150   # 가짜 잡이 스스로 끝나는 초 — 정리가 못 닿아도 오래 남지 않는다

die() {
  echo "m16_live: $*" >&2
  exit 2
}

usage() {
  echo "usage: m16_live.sh [--list | --only LC4,LC9]" >&2
  exit 2
}

steps_table() {
  cat <<'EOF'
LC4|live|run_lc4|워커 kill -9 → 유예 뒤 lost · rcm wait --job 종료 3 · 워커가 돌아오고 잡의 프로세스가 끝나도 lost 그대로
LC9|live|run_lc9|supersede=all 로 같은 ref 를 두 번 → 첫 잡 cancelled(superseded_by 둘째) · 둘째 running 은 풀 linux 워커
EOF
}

log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*" | sed "s|${REAL_HOME:-/nonexistent}|<HOME>|g" | tee -a "$OUT/timeline.txt" >&2; }

verdict() { # verdict <id> <PASS|FAIL|UNKNOWN> <글>
  local word=$2
  case "$word" in PASS | FAIL | UNKNOWN) ;; *)
    set -- "$1" UNKNOWN "no verdict word ($word $3)"
    word=UNKNOWN
    ;;
  esac
  printf '%-5s %-8s %s\n' "$1" "$word" "$3" | sed "s|${REAL_HOME:-/nonexistent}|<HOME>|g" | tee -a "$OUT/summary.txt"
}

# 127.0.0.1:<port> 가 비었는가 — 듣는 쪽이 있거나 bind 가 안 되거나 검사기가 못 돌면 비지 않았다
port_free() {
  local got
  got=$("$PY" -I - "$1" 2>/dev/null <<'EOF' || true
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
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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

is_test_port() {
  case "${1:-}" in "" | *[!0-9]*) return 1 ;; esac
  [ "${#1}" -le 5 ] && [ "$1" -ge 8790 ] && [ "$1" -le 8899 ]
}

# 셸의 RCM_* 를 지우고 HOME 과 XDG 네 폴더를 시험 폴더 안으로 둔다
isolate_env() {
  local b=$1 v
  for v in $(env | sed -n 's/^\(RCM_[A-Za-z0-9_]*\)=.*/\1/p'); do unset "$v"; done
  export HOME="$b/home"
  export XDG_CONFIG_HOME="$b/xdg/config" XDG_DATA_HOME="$b/xdg/data"
  export XDG_STATE_HOME="$b/xdg/state" XDG_CACHE_HOME="$b/xdg/cache"
}

# ── 설정 ────────────────────────────────────────────────────────────────

write_configs() {
  cat >"$CONF" <<EOF
[server]
bind = "127.0.0.1"
port = $P
data_dir = "$DATA"
advertise = false
lanes = 0
grace_seconds = 2
worker_timeout_seconds = $T
worker_heartbeat_seconds = $HB
worker_claim_wait_seconds = 2
disconnect_grace_seconds = $G

[[repos]]
name = "app"
url = "$BARE"

[[presets]]
name = "lc4"
pool = "$POOL"
argv = ["sh", "-c", 'echo ::rcm::step::long; echo \$\$ > "\$RCM_MARK_DIR/\$RCM_JOB_ID.pid"; i=0; while [ \$i -lt $PRESET_SLEEP ] && [ ! -e "\$RCM_MARK_DIR/\$RCM_JOB_ID.go" ]; do i=\$((i+1)); sleep 1; done']
timeout_seconds = 600
[presets.env]
RCM_MARK_DIR = "$MARKS"

[[presets]]
name = "lc9"
placement = "any-capable"
concurrency_group = "rcm-ci"
concurrency_scope = "host"
supersede = "all"
source_modes = ["git_ref"]
repo = "app"
argv = ["sh", "-c", 'echo ::rcm::step::slow; echo \$\$ > "\$RCM_MARK_DIR/\$RCM_JOB_ID.pid"; exec sleep $PRESET_SLEEP']
timeout_seconds = 600
[presets.env]
RCM_MARK_DIR = "$MARKS"
EOF
  cat >"$WCONF" <<EOF
server = "$URL"
pool = "$POOL"
data_dir = "$B/worker"

[[repos]]
name = "app"
url = "$BARE"
EOF
}

# ── 프로세스 ────────────────────────────────────────────────────────────

lp() { "$PY" -I "$LIVE_PROC" "$@"; }

client() { # client <rcm 인자…> — 클라이언트는 주소와 토큰을 명시한다
  (cd "$SRC" && RCM_SERVER="$URL" RCM_TOKEN="$(cat "$CTOK")" "$RCM" --no-follow "$@")
}

new_token() { # new_token <파일> <이름> [--worker]
  local f=$1 name=$2
  shift 2
  (umask 077 && "$RCM" token --config "$CONF" add "$@" "$name" >"$f") || return 1
  [ -s "$f" ]
}

server_start() {
  lp start --dir "$B" --name server -- "$RCM" serve --config "$CONF" >>"$OUT/server.start" 2>&1 || return 1
  local i
  for i in $(seq 1 100); do
    if "$PY" -I -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1] + "/api/health", timeout=2)' "$URL" 2>/dev/null; then
      return 0
    fi
    sleep 0.2
  done
  return 1
}

worker_start() {
  RCM_WORKER_TOKEN="$(cat "$WTOK")" lp start --dir "$B" --name worker -- "$RCM" worker --config "$WCONF" >>"$OUT/worker.start" 2>&1 || return 1
  local i
  for i in $(seq 1 100); do
    if jget_status_has_worker; then return 0; fi
    sleep 0.3
  done
  return 1
}

jget_status_has_worker() {
  RCM_URL="$URL" RCM_TOKEN_FILE="$CTOK" "$PY" -I -c '
import json, os, sys, urllib.request
req = urllib.request.Request(os.environ["RCM_URL"] + "/api/status")
req.add_header("Authorization", "Bearer " + open(os.environ["RCM_TOKEN_FILE"]).read().strip())
doc = json.load(urllib.request.urlopen(req, timeout=3))
text = json.dumps(doc)
sys.exit(0 if "linux-01" in text else 1)
' 2>/dev/null
}

# 잡 문서의 칸 하나: job_field <번호> <점으로 이은 칸 이름> → 값(없으면 빈 글)
job_field() {
  RCM_URL="$URL" RCM_TOKEN_FILE="$CTOK" "$PY" -I -c '
import json, os, sys, urllib.request
job, path = sys.argv[1:]
req = urllib.request.Request(os.environ["RCM_URL"] + "/jobs/" + job)
req.add_header("Authorization", "Bearer " + open(os.environ["RCM_TOKEN_FILE"]).read().strip())
try:
    value = json.load(urllib.request.urlopen(req, timeout=5))
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
except Exception:
    value = None
print("" if value is None else value)
' "$1" "$2" 2>/dev/null || true
}

wait_field() { # wait_field <번호> <칸> <값> <초> — 그 칸이 그 값이 될 때까지
  local end=$((SECONDS + $4))
  while [ "$SECONDS" -lt "$end" ]; do
    [ "$(job_field "$1" "$2")" = "$3" ] && return 0
    sleep 0.5
  done
  return 1
}

submit() { # submit <프리셋> [--source git_ref --ref <ref>] → 잡 번호
  local raw
  raw=$(client run "$@" --by acceptance --no-wait --no-join 2>>"$OUT/submit.err") || return 0
  printf '%s' "$raw" | "$PY" -I -c 'import json, sys; print(json.loads(sys.stdin.read())["job_id"])' 2>/dev/null || true
}

# 잡이 적은 pid 를 처음 읽을 때의 시작 시각과 함께 적어 둔다 — 정리는 시각이 같을 때만 죽인다
proc_start() { LC_ALL=C TZ=UTC ps -p "$1" -o lstart= 2>/dev/null | sed 's/^ *//; s/ *$//'; }

reap_marks() {
  local f pid rec
  for f in "$MARKS"/*.pid; do
    [ -f "$f" ] || continue
    pid=$(cat "$f" 2>/dev/null || true)
    case "$pid" in "" | *[!0-9]*) continue ;; esac
    rec=$(cat "$f.start" 2>/dev/null || true)
    [ -n "$rec" ] && [ "$pid" -gt 1 ] && [ "$(proc_start "$pid")" = "$rec" ] && kill -TERM "$pid" 2>/dev/null || true
  done
}

note_marks() { # 새로 생긴 표지 파일의 시작 시각을 적는다
  local f pid
  for f in "$MARKS"/*.pid; do
    [ -f "$f" ] && [ ! -f "$f.start" ] || continue
    pid=$(cat "$f" 2>/dev/null || true)
    case "$pid" in "" | *[!0-9]*) continue ;; esac
    proc_start "$pid" >"$f.start" 2>/dev/null || true
  done
}

cleanup() {
  note_marks || true
  lp stop-all --dir "$B" >>"$OUT/stop-all.txt" 2>&1 || true
  reap_marks || true
}

# ── LC4 ─────────────────────────────────────────────────────────────────

# 잡이 적어 둔 pid 의 프로세스가 끝났는가 — 시작 시각을 적어 둔 것(note_marks)과 달라졌거나 없으면 끝난 것이다
orphan_gone() { # orphan_gone <pid> <적어 둔 시작 시각>
  [ "$(proc_start "$1")" != "$2" ]
}

run_lc4() {
  local job code pidf pid rec i ended
  local state code_before code_after exit_after done_before done_after late
  job=$(submit lc4)
  [ -n "$job" ] || { verdict LC4 UNKNOWN "the job was not submitted (out/submit.err)"; return 0; }
  if ! wait_field "$job" state running 60; then
    verdict LC4 UNKNOWN "job #$job never ran on the $POOL worker"
    return 0
  fi
  pidf="$MARKS/$job.pid"
  for i in $(seq 1 50); do [ -s "$pidf" ] && break; sleep 0.2; done
  [ -s "$pidf" ] || { verdict LC4 UNKNOWN "the job never wrote its pid file ($pidf)"; return 0; }
  note_marks
  pid=$(cat "$pidf")
  rec=$(cat "$pidf.start" 2>/dev/null || true)
  [ -n "$rec" ] || { verdict LC4 UNKNOWN "could not record the start time of the job's process"; return 0; }
  lp signal --dir "$B" --name worker --sig KILL --expect-config "$WCONF" >>"$OUT/signal.txt" 2>&1 ||
    { verdict LC4 UNKNOWN "could not signal the worker (out/signal.txt)"; return 0; }
  log "LC4 worker killed; waiting for the grace of ${G}s"
  if ! wait_field "$job" state lost $((G + 40)); then
    verdict LC4 FAIL "job #$job is $(job_field "$job" state), not lost, ${G}+40s after the worker was killed"
    return 0
  fi
  code=0
  client wait --job "$job" >"$OUT/lc4-wait.txt" 2>&1 || code=$?
  code_before=$(job_field "$job" summary_code)
  done_before=$(job_field "$job" finished_at)
  worker_start || { verdict LC4 UNKNOWN "the worker did not come back (out/worker.start)"; return 0; }
  # 끊긴 잡의 프로세스는 아직 자고 있다 — 워커가 돌아온 지금 끝나게 해서 「늦게 온 결과」가
  # 생길 수 있는 상황을 만든다. 프로세스가 끝나고도 몇 초를 더 기다린 뒤에 잡을 읽는다
  : >"$MARKS/$job.go"
  ended=no
  for i in $(seq 1 60); do
    if orphan_gone "$pid" "$rec"; then ended=yes; break; fi
    sleep 0.5
  done
  if [ "$ended" != yes ]; then
    verdict LC4 UNKNOWN "the orphaned job process $pid did not end after the worker came back"
    return 0
  fi
  log "LC4 the orphaned job process ended; reading the job after $((T + 2))s"
  sleep $((T + 2))
  state=$(job_field "$job" state)
  code_after=$(job_field "$job" summary_code)
  exit_after=$(job_field "$job" exit_code)
  done_after=$(job_field "$job" finished_at)
  late=$(job_field "$job" late_result.outcome)
  # 잡의 결과는 `lost` 그대로고 늦게 온 결과가 있어도 `late_result` 에만 보인다: 상태 · 종료 코드 ·
  # 요약 · 끝난 시각이 그대로다(서버는 같은 세션의 늦은 finish 만 받는다 — 새 워커는 새 세션이라 보통 none)
  if [ "$code" = 3 ] && [ "$state" = lost ] && [ -z "$exit_after" ] &&
    [ "$code_after" = "$code_before" ] && [ "$done_after" = "$done_before" ]; then
    verdict LC4 PASS "job #$job lost after the grace · rcm wait exit 3 · still $state ($code_after, no exit code) after the worker came back and its process ended · late_result: ${late:-none}"
  else
    verdict LC4 FAIL "rcm wait exit $code (want 3) · after the worker came back and the process ended: state=$state (want lost) exit_code='$exit_after' (want empty) summary_code=$code_after (was $code_before) finished_at=$done_after (was $done_before) late_result=${late:-none}"
  fi
}

# ── LC9 ─────────────────────────────────────────────────────────────────

push_commit() { # push_commit <글>
  (cd "$WORK" && echo "$1" >>README &&
    git -c user.name=acceptance -c user.email=acceptance@example.invalid commit -qam "$1" &&
    git push -q origin feat) >>"$OUT/git.txt" 2>&1
}

run_lc9() {
  local first second who
  first=$(submit lc9 --source git_ref --ref feat)
  [ -n "$first" ] || { verdict LC9 UNKNOWN "the first job was not submitted (out/submit.err)"; return 0; }
  if ! wait_field "$first" state running 90; then
    verdict LC9 UNKNOWN "job #$first never ran (state $(job_field "$first" state); reason $(job_field "$first" reason))"
    return 0
  fi
  push_commit "second commit" || { verdict LC9 UNKNOWN "git push failed (out/git.txt)"; return 0; }
  second=$(submit lc9 --source git_ref --ref feat)
  [ -n "$second" ] || { verdict LC9 UNKNOWN "the second job was not submitted (out/submit.err)"; return 0; }
  wait_field "$second" state running 90 || true
  wait_field "$first" state cancelled 30 || true
  who=$(job_field "$second" ran_on)
  if [ "$(job_field "$first" state)" = cancelled ] &&
    [ "$(job_field "$first" cancelled_by)" = superseded ] &&
    [ "$(job_field "$first" superseded_by)" = "$second" ] &&
    [ "$(job_field "$second" state)" = running ] && [ "$who" = "$WORKER_NAME" ]; then
    verdict LC9 PASS "#$first cancelled (superseded by #$second) · #$second running on $who (pool $POOL)"
  else
    verdict LC9 FAIL "#$first: $(job_field "$first" state)/$(job_field "$first" cancelled_by)/$(job_field "$first" superseded_by) · #$second: $(job_field "$second" state) on '$who'"
  fi
}

# ── main ────────────────────────────────────────────────────────────────

main() {
  local only="LC4,LC9" real_home=${HOME:-} rid rc id
  case "${1:-}" in
    "") ;;
    --list)
      steps_table
      return 0
      ;;
    --only)
      [ -n "${2:-}" ] || usage
      only=$2
      ;;
    *) usage ;;
  esac
  for id in $(printf '%s' "$only" | tr ',' ' '); do
    case "$id" in LC4 | LC9) ;; *) die "unknown row $id (LC4, LC9)" ;; esac
  done
  case "$real_home" in /?*) ;; *) die "HOME must be an absolute path other than / ($real_home)" ;; esac
  P=${M16_PORT:-8798}
  is_test_port "$P" || die "M16_PORT $P is not a test port (8790-8899)"
  [ -x "$PY" ] && [ -x "$RCM" ] || die "no $RCM — make the worktree's .venv first"
  [ -f "$LIVE_PROC" ] || die "no $LIVE_PROC"
  port_free "$P" || die "port $P is in use (or could not be checked)"
  rid=$("$PY" -I -c 'import secrets; print(secrets.token_hex(4))')
  B="$real_home/.local/share/$TEST_DIR_NAME/live-$rid"
  case "$B" in /tmp/* | /private/tmp/*) die "base $B is under /tmp" ;; esac
  [ ! -e "$B" ] || die "$B exists — pick a new name (this harness never reuses or deletes a folder)"
  mkdir -p "$(dirname "$B")"
  mkdir "$B" || die "cannot create $B"
  REAL_HOME=$real_home
  OUT="$B/out" DATA="$B/data" CONF="$B/server.toml" WCONF="$B/worker.toml" MARKS="$B/marks"
  SRC="$B/src" BARE="$B/remote.git" WORK="$B/work" URL="http://127.0.0.1:$P"
  CTOK="$B/tok/client" WTOK="$B/tok/worker"
  mkdir -p "$OUT" "$B/home" "$B/xdg/config" "$B/xdg/data" "$B/xdg/state" "$B/xdg/cache" \
    "$B/worker" "$MARKS" "$SRC" "$DATA"
  (umask 077 && mkdir -p "$B/tok")
  : >"$OUT/summary.txt"
  # 가짜 원격 저장소: 가지 `feat` 에 커밋 하나
  git init -q --bare "$BARE" &&
    git clone -q "$BARE" "$WORK" 2>>"$OUT/git.txt" &&
    (cd "$WORK" && git checkout -q -b feat && echo m16 >README &&
      git -c user.name=acceptance -c user.email=acceptance@example.invalid add README &&
      git -c user.name=acceptance -c user.email=acceptance@example.invalid commit -qm init &&
      git push -q origin feat) >>"$OUT/git.txt" 2>&1 || die "the fake repository failed (out/git.txt)"
  write_configs
  isolate_env "$B"
  cd "$B/home"
  trap cleanup EXIT
  trap 'exit 130' INT TERM
  log "base <HOME>${B#"$REAL_HOME"} · port $P · rows $only"
  server_start || die "the test server did not come up (out/server.start, server.log)"
  new_token "$CTOK" acceptance || die "client token failed"
  new_token "$WTOK" "$WORKER_NAME" --worker || die "worker token failed"
  worker_start || die "the worker did not register (out/worker.start)"
  for id in $(printf '%s' "$only" | tr ',' ' '); do
    case "$id" in
      LC4) run_lc4 ;;
      LC9) run_lc9 ;;
    esac
  done
  cleanup
  trap - EXIT
  rc=0
  if grep -q ' FAIL ' "$OUT/summary.txt"; then rc=1; elif grep -q ' UNKNOWN ' "$OUT/summary.txt"; then rc=3; fi
  log "done · exit $rc · results in $OUT"
  return "$rc"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
