#!/usr/bin/env bash
# M13 PR8 실기 — docs/M13-workplan.md §5 의 PR8 행 가운데 진짜 `rcm serve` · `rcm pair` ·
# `rcm setup --pair` 로 볼 수 있는 것(RP163 · RP164 · RP165)을 돌리고, 다른 컴퓨터나 진짜 LAN 이
# 필요한 행(RP160 의 워커 종료 코드 · H2 의 허용 창 수 · RP158)은 UNKNOWN 으로 남긴다.
# pytest 가 부르지 않는다.
#
#   bash scripts/acceptance/m13_live.sh --list     # 판정 표(ID → 확인하는 것)
#   bash scripts/acceptance/m13_live.sh            # 전부(1분 안팎)
#   M13_PORT=8851 bash scripts/acceptance/m13_live.sh
#   M13_NAME=<새 이름> bash scripts/acceptance/m13_live.sh   # 시험 폴더 ~/.local/share/rcm-devtest-m13-<새 이름>
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv/bin/rcm 만 쓴다. 운영(8787 · ~/.config/rcm · ~/.local/share/rcm · launchd)은
#     읽지도 쓰지도 않는다. 이 하네스는 launchctl · systemctl 을 부르지 않는다. 운영 서버가 도는
#     8787 이나 시험 범위(8790~8899) 밖의 포트는 받지 않고 종료 2 로 멈춘다.
#   - 시험 폴더는 새로 만든다. 있는 폴더는 받지 않고, 이 하네스는 어떤 폴더도 지우지 않는다. 끝나면 폴더
#     경로를 찍는다. 증거를 본 뒤 그 경로 하나로 지운다.
#   - 모든 rcm 명령은 시험 폴더 안의 HOME · XDG 와 시험 경로의 --config 로 돈다. 셸의 RCM_* 는 지운다.
#   - 신호는 이 하네스가 띄운 자식에게만 보낸다: 띄울 때 적은 pid 와 시작 시각이 지금도 같을 때만.
#   - 비밀(코드 · 토큰 · pair_secret)은 찍지 않는다. 코드는 셸 변수에 잠깐만 있고 out/ 에는 판정과
#     고정 문장만 쓴다.
#
# 판정 줄(out/summary.txt): `PASS|FAIL|UNKNOWN <ID> <글>`. 모르면 PASS 가 아니다(PLAN.md 「fail-open
# 금지」). 종료 코드: FAIL 이 하나라도 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3,
# 모두 PASS 면 0. Ctrl-C · TERM 은 130(띄운 프로세스를 거둔 뒤).
set -euo pipefail

M13_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
RCM="$M13_ROOT/.venv/bin/rcm"
PY=${M13_PY:-$M13_ROOT/.venv/bin/python}
TEST_PREFIX="rcm-devtest-m13-"
PORT_LO=8790
PORT_HI=8899
WNAME_A="m13-w1"
WNAME_B="m13-w2"
ANAME="m13-admin"
BIN_PATH="/opt/rcm-test-m13/bin/helper-worker"

die() {
  echo "m13_live: $*" >&2
  exit 2
}

steps_table() {
  cat <<'EOF'
RP163|rcm pair --worker 로 연 창에 rcm setup --role worker --pair --force config: implementation = "rust" 와 rust_binary 가 든 옛 worker.toml 이 있던 컴퓨터 → 종료 0 · 새 worker.toml 에 두 값이 그대로(0600 · 새 토큰)
RP164|같은 길인데 옛 worker.toml 이 TOML 로 읽히지 않는다 → 짝짓기 종료 0 · 새 worker.toml 에 implementation 값이 없다
RP165|시험 서버의 GET /api/status 의 schema_version 이 1, 서버 DB 의 PRAGMA user_version 이 27(sqlite3 읽기 전용)
RP160|짝지은 Rust 서브가 서브 컴퓨터의 로그인 링크 화면에서 끊기고 워커 프로세스가 종료 0 — 다른 컴퓨터(또는 cargo 로 지은 바이너리)가 필요하다(UNKNOWN)
RP158|시험용 컴퓨터 두 대에서 짝지은 Rust 서브를 메인으로 바꾼다 — 실물 두 대(UNKNOWN)
H2|macOS 에서 Python 에서 Rust 로 바꾼 뒤 처음 다른 컴퓨터의 메인에 붙을 때 Local Network 허용 창의 수 — 실물과 진짜 LAN(UNKNOWN)
CLEANUP|띄운 프로세스가 모두 사라짐
EOF
}

# ── 순수 검사 ────────────────────────────────────────────────────────────────

is_test_port() { # 8790~8899 (8787 운영 · 8788 다른 세션은 밖이다)
  case "${1:-}" in "" | *[!0-9]*) return 1 ;; esac
  [ "${#1}" -le 5 ] || return 1
  [ "$1" -ge "$PORT_LO" ] && [ "$1" -le "$PORT_HI" ]
}

port_free() {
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

plain_abs() {
  case "${1:-}" in /*) ;; *) return 1 ;; esac
  case "$1/" in */../* | */./* | *//*) return 1 ;; esac
  return 0
}

is_inside() {
  local p=${1%/} r=${2%/}
  [ -n "$r" ] || return 1
  [ "$p" = "$r" ] && return 0
  case "$p" in "$r"/*) return 0 ;; esac
  return 1
}

check_new_base() { # check_new_base <base> <real home> — 틀리면 까닭 한 줄과 1
  local b=${1:-} h=${2:-} rest
  plain_abs "$b" && plain_abs "$h" && [ "$h" != / ] || {
    echo "base $b or home $h is not a plain absolute path"
    return 1
  }
  case "$b" in "$h/.local/share/$TEST_PREFIX"?*) rest=${b#"$h/.local/share/$TEST_PREFIX"} ;; *)
    echo "base $b is not ~/.local/share/$TEST_PREFIX<name>"
    return 1
    ;;
  esac
  case "$rest" in */* | *[!A-Za-z0-9._-]*)
    echo "base name $rest has a character this harness does not take"
    return 1
    ;;
  esac
  [ ! -e "$b" ] || {
    echo "$b exists — pick a new name with M13_NAME (this harness never reuses or removes a folder)"
    return 1
  }
  if is_inside "$b" /tmp || is_inside "$b" /private/tmp; then
    echo "base $b is under /tmp"
    return 1
  fi
  return 0
}

proc_start() { LC_ALL=C TZ=UTC ps -o lstart= -p "${1:-0}" 2>/dev/null | sed 's/^ *//;s/ *$//' || true; }

proc_gone() {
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

# ── 프로세스 ─────────────────────────────────────────────────────────────────

log() { echo "m13_live: $*" >&2; }

role_env() { # role_env <coord|worker|admin> — 자식 셸 안에서만
  local r
  case "$1" in
    coord) r="$B/home" ;;
    worker) r="$WH" ;;
    admin) r="$B/home" ;;
    *) exit 2 ;;
  esac
  export HOME="$r" XDG_CONFIG_HOME="$r/xdg/config" XDG_DATA_HOME="$r/xdg/data"
  export XDG_STATE_HOME="$r/xdg/state" XDG_CACHE_HOME="$r/xdg/cache"
  if [ "$1" = admin ]; then
    export RCM_SERVER="$URL"
    RCM_TOKEN=$(cat "$ATOK")
    export RCM_TOKEN
  fi
}

spawn() { # spawn <이름> <stdout> <stderr> <역할> <명령…> → SPAWNED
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

stop_proc() { # 기록한 그 프로세스에만, 10초 뒤 KILL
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

stop_all() {
  local p
  [ -n "${RUN:-}" ] && [ -s "$RUN/procs.tsv" ] || return 0
  for p in $(cut -f2 "$RUN/procs.tsv"); do stop_proc "$p"; done
}

leftovers() {
  local n=0 p
  for p in $(cut -f2 "$RUN/procs.tsv" 2>/dev/null); do
    if is_ours "$p" "$(recorded_start "$p")"; then n=$((n + 1)); fi
  done
  echo "$n"
}

wait_http() {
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
  for i in $(seq 1 $(($3 * 5))); do
    t=$(cat "$1" 2>/dev/null || true)
    if grep -qF -- "$2" <<<"$t"; then return 0; fi
    sleep 0.2
  done
  return 1
}

# ── 판정 ─────────────────────────────────────────────────────────────────────

verdict() { # verdict <PASS|FAIL|UNKNOWN> <id> <글>
  printf '%s %s %s\n' "$1" "$2" "$3" >>"$OUT/summary.txt"
  log "$1 $2 — $3"
}

summary_rc() {
  local t
  t=$(cat "$1" 2>/dev/null || true)
  if grep -q '^FAIL ' <<<"$t"; then
    echo 1
  elif grep -q '^UNKNOWN ' <<<"$t"; then
    echo 3
  else
    echo 0
  fi
}

toml_has() { # toml_has <file> <key> → present|absent|unreadable, 값은 찍지 않는다
  "$PY" -I - "$1" "$2" <<'EOF' || echo unreadable
import sys, tomllib
try:
    with open(sys.argv[1], "rb") as fh:
        d = tomllib.load(fh)
except (OSError, ValueError):
    print("unreadable")
    sys.exit(0)
print("present" if sys.argv[2] in d else "absent")
EOF
}

toml_value() { # toml_value <file> <key> — 비밀이 아닌 키(implementation · rust_binary)만 부른다
  "$PY" -I - "$1" "$2" <<'EOF' || true
import sys, tomllib
with open(sys.argv[1], "rb") as fh:
    print(tomllib.load(fh).get(sys.argv[2], ""))
EOF
}

# 창을 열고 그 코드로 worker 설정을 다시 짝짓는다 → PAIR_RC
repair() { # repair <이름> <config>
  local name=$1 cfg=$2 scr="$RUN/pair-$1.screen" code="" rc=0
  spawn "pair-$name" "$scr" "$OUT/pair-$name.err" admin \
    "$RCM" --no-follow pair --worker --name "$name" --ttl 5
  local pid=$SPAWNED
  wait_text "$scr" "pairing code: " 30 || {
    PAIR_RC=pair-window
    return 0
  }
  code=$(sed -n 's/^pairing code: //p' "$scr" | sed -n 1p)
  printf '%s\n' "$code" | (role_env worker && exec "$RCM" setup --role worker --pair --server "$URL" \
    --lanes 1 --label "com.example.rcm-m13-live-$RID" --yes --force config --config "$cfg") \
    >"$OUT/setup-$name.out" 2>"$OUT/setup-$name.err" || rc=$?
  code=""
  PAIR_RC=$rc
  # 짝짓기가 성공하면 창이 닫혀 `rcm pair` 가 끝난다. 실패했으면 창을 거둔다(기다리지 않는다)
  local i
  for i in $(seq 1 50); do
    proc_gone "$pid" && break
    sleep 0.2
  done
  stop_proc "$pid"
}

step_rp163() {
  local cfg="$WH/cfg/worker.toml" impl bin mode
  printf 'server = "http://127.0.0.1:1"\ntoken = "old"\nimplementation = "rust"\nrust_binary = "%s"\n' "$BIN_PATH" >"$cfg"
  log "RP163: rcm setup --pair --force config over a worker.toml with implementation = rust"
  repair "$WNAME_A" "$cfg"
  impl=$(toml_value "$cfg" implementation)
  bin=$(toml_value "$cfg" rust_binary)
  mode=$(stat -f '%Lp' "$cfg" 2>/dev/null || stat -c '%a' "$cfg" 2>/dev/null || echo "?")
  if [ "$PAIR_RC" = 0 ] && [ "$impl" = rust ] && [ "$bin" = "$BIN_PATH" ] && [ "$mode" = 600 ]; then
    verdict PASS RP163 "re-pairing exit 0 · the new worker.toml (mode 600) keeps implementation = rust and rust_binary"
  else
    verdict FAIL RP163 "setup result $PAIR_RC · implementation=$impl · rust_binary=$bin · mode=$mode"
  fi
}

step_rp164() {
  local cfg="$WH/cfg2/worker.toml" has
  mkdir -p "$WH/cfg2"
  printf 'implementation = "rust"\nrust_binary = [unclosed\n' >"$cfg"
  log "RP164: the same over a worker.toml that is not TOML"
  repair "$WNAME_B" "$cfg"
  has=$(toml_has "$cfg" implementation)
  if [ "$PAIR_RC" = 0 ] && [ "$has" = absent ]; then
    verdict PASS RP164 "re-pairing exit 0 · the new worker.toml has no implementation value"
  else
    verdict FAIL RP164 "setup result $PAIR_RC · implementation is $has in the new file"
  fi
}

step_rp165() {
  local doc ver db
  doc=$(curl --noproxy '*' -s -H "Authorization: Bearer $(cat "$ATOK")" "$URL/api/status" || true)
  ver=$(sed -n 's/.*"schema_version": *\([0-9][0-9]*\).*/\1/p' <<<"$doc" | sed -n 1p)
  db=$("$PY" -I - "$SRV" <<'EOF' || echo "?"
import sqlite3, sys
from pathlib import Path
files = sorted(Path(sys.argv[1]).glob("rcm.sqlite3"))
if not files:
    print("?")
    sys.exit(0)
con = sqlite3.connect(f"file:{files[0]}?mode=ro", uri=True)
print(con.execute("PRAGMA user_version").fetchone()[0])
EOF
  )
  if [ "$ver" = 1 ] && [ "$db" = 27 ]; then
    verdict PASS RP165 "/api/status schema_version 1 · the server database is at version 27"
  else
    verdict FAIL RP165 "schema_version=${ver:-?} · database version=$db"
  fi
}

step_unknown() {
  verdict UNKNOWN RP160 "needs a second computer or a cargo-built binary: not run here"
  verdict UNKNOWN RP158 "needs two physical test computers: not run here"
  verdict UNKNOWN H2 "needs a Mac that switches Python to Rust and a real LAN: not run here"
}

write_server_toml() {
  {
    printf '[server]\nbind = "127.0.0.1"\nport = %s\ndata_dir = "%s"\nadvertise = false\n' "$P" "$SRV"
    printf 'public_url = "%s"\nlanes = 0\nadmission = "always"\n' "$URL"
  } >"$CONF"
}

on_exit() {
  local rc=$?
  trap - EXIT
  trap '' INT TERM
  stop_all
  [ -z "${B:-}" ] || echo "m13_live: the test folder is kept: ${B/#$REAL_HOME/<HOME>} — remove it by that path once the evidence is read" >&2
  exit "$rc"
}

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
  local real_home=${HOME:-} rc name why
  case "${1:-}" in
    "") ;;
    --list)
      steps_table
      return 0
      ;;
    *)
      echo "usage: m13_live.sh [--list]" >&2
      exit 2
      ;;
  esac
  case "$real_home" in /?*) ;; *) die "HOME must be an absolute path other than / ($real_home)" ;; esac
  [ -x "$PY" ] || die "no $PY — make the worktree's .venv first"
  [ -x "$RCM" ] || die "no $RCM — make the worktree's .venv first"
  if [ -n "${M13_PORT:-}" ]; then
    P=$M13_PORT
    is_test_port "$P" || die "M13_PORT $P is not a test port ($PORT_LO-$PORT_HI)"
    port_free "$P" || die "port $P is in use (or could not be checked)"
  else
    P=$(pick_port) || die "no free port in $PORT_LO-$PORT_HI"
  fi
  RID=$("$PY" -I -c 'import secrets; print(secrets.token_hex(4))')
  name=${M13_NAME:-live-$RID}
  B="$real_home/.local/share/$TEST_PREFIX$name"
  why=$(check_new_base "$B" "$real_home") || die "$why"
  umask 077
  REAL_HOME=$real_home
  OUT="$B/out"
  RUN="$B/run"
  SRV="$B/srv"
  WH="$B/whome"
  CONF="$B/server.toml"
  URL="http://127.0.0.1:$P"
  ATOK="$RUN/tok-admin"
  mkdir -p "$(dirname "$B")"
  mkdir "$B" || die "cannot create $B"
  trap on_exit EXIT
  trap 'exit 130' INT TERM
  for d in "$B/home" "$WH"; do
    mkdir -p "$d/xdg/config" "$d/xdg/data" "$d/xdg/state" "$d/xdg/cache" "$d/cfg"
  done
  mkdir -p "$OUT" "$RUN" "$SRV"
  : >"$OUT/summary.txt"
  : >"$RUN/procs.tsv"
  for v in $(env | sed -n 's/^\(RCM_[A-Za-z0-9_]*\)=.*/\1/p'); do unset "$v"; done
  export HOME="$B/home" XDG_CONFIG_HOME="$B/home/xdg/config" XDG_DATA_HOME="$B/home/xdg/data"
  export XDG_STATE_HOME="$B/home/xdg/state" XDG_CACHE_HOME="$B/home/xdg/cache"
  cd "$B/home"
  log "base <HOME>${B#"$REAL_HOME"} · server $P · $("$RCM" --version 2>/dev/null | tr -d '\n') · $(uname -sr)"

  write_server_toml
  spawn server "$OUT/server.log" "$OUT/server.err" coord "$RCM" serve --config "$CONF"
  wait_http 30 || {
    verdict UNKNOWN RP163 "the test server did not come up (out/server.err)"
    exit 3
  }
  (role_env coord && exec "$RCM" token --config "$CONF" add "$ANAME" --admin) 2>>"$OUT/token.err" |
    tail -1 >"$ATOK" || true
  [ -s "$ATOK" ] || {
    verdict UNKNOWN RP163 "admin token failed (out/token.err)"
    exit 3
  }

  step_rp163
  step_rp164
  step_rp165
  step_unknown

  stop_all
  rc=$(leftovers)
  if [ "$rc" = 0 ]; then
    verdict PASS CLEANUP "every process this harness started is gone"
  else
    verdict FAIL CLEANUP "$rc recorded process(es) still running"
  fi
  rc=$(summary_rc "$OUT/summary.txt")
  log "done · exit $rc · results in <base>/out/summary.txt"
  return "$rc"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
