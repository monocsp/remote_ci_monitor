#!/usr/bin/env bash
# M5u 실기 — docs/m5u-workplan.md §5 PR8 행 · §7.1 RW29 · RW30 · RL29.
# m5tb 실기(scripts/acceptance/m5tb_live.sh)를 Rust 워커로 다시 돌리고, 서버가 내주는 rcmw 로 한 판,
# 시험 launchd 라벨로 Python → Rust 전환(RW29)을 돌린다. pytest 가 부르지 않는다.
#
#   bash scripts/acceptance/m5u_live.sh --list               # 판정 ID 표
#   bash scripts/acceptance/m5u_live.sh                      # 전부(약 22분 — m5tb 전체 실기가 G 만료를 기다린다)
#   bash scripts/acceptance/m5u_live.sh --m5tb-self-test     # m5tb 는 --self-test 만(전체 약 3분)
#   bash scripts/acceptance/m5u_live.sh --only served,launchd # 판: m5tb · served · launchd (build 는 늘 돈다)
#   M5U_PORT=8811 M5TB_PORT=8812 bash scripts/acceptance/m5u_live.sh
#
# 지키는 것(.claude/skills/_shared/test-server.md · .claude/skills/live-verify/SKILL.md §1):
#   - 이 체크아웃의 .venv/bin/rcm 과, 이 체크아웃의 rust/ 에서 `cargo build --release --locked` 한 rcmw
#     (시험 폴더에 복사한 것)만 쓴다. 시험용 손잡이 없이 제품 설정 키(implementation · rust_binary ·
#     worker_binaries_dir)로만 고른다.
#   - 운영(8787 · ~/.config/rcm · ~/.local/share/rcm · launchd com.remote-ci-monitor.* · 서비스 venv)은
#     건드리지 않는다. launchd 는 시험 라벨 local.rcm-m5u-live.worker.<무작위> 하나만 쓰고, plist 는
#     ~/Library/LaunchAgents 가 아니라 시험 폴더에 두며 끝에 bootout 하고 지운다(실패해도 trap 이).
#   - 시험 폴더는 새로 만든다: ~/.local/share/rcm-devtest-m5u/live-<무작위>(m5tb 판은
#     ~/.local/share/rcm-devtest-m5tb/m5u-<무작위>). 이미 있는 폴더는 쓰지도 지우지도 않는다(rm -r 없음).
#   - rcm 명령은 시험 폴더 안의 HOME · XDG 로, 셸의 RCM_* 는 지우고 돈다(m5tb 의 isolate_env).
#   - 신호는 이 하네스가 띄운 프로세스에만(m5tb 의 spawn · stop_ours). launchd 워커는 bootout 으로만 멈춘다.
#   - RW29 (a) 는 LAN 주소로 연 시험 서버와, 기본 게이트웨이의 시험 포트로 가는 연결 한 번씩을 잰다(받는
#     쪽이 없으면 거절이나 시간 초과다). 허용 창을 누르는 일은 사람 몫이라 하지 않는다. launchd 아래의
#     rcmw 는 그 연결에서 Local Network 허용 창을 띄울 수 있고(2026-11-30 실측: 거부되어 EHOSTUNREACH),
#     그 창과 설정의 항목은 사람이 닫거나 지운다.
#   - RW29 (b) 는 격리 속성을 붙인 사본을 실행해 본다. Gatekeeper 가 그 실행을 붙잡아 돌아오지 않을 수
#     있어 하네스의 직접 실행은 10초에 끊는다(앞단의 점검도 제한 시간이 있다).
#
# 판정 줄(out/summary.txt): PASS · FAIL · UNKNOWN · SKIP. 모르면 UNKNOWN 이다(PLAN.md 「fail-open 금지」).
# SKIP 은 사람 손이 있어야 하는 몫이다. 종료 코드는 m5tb 와 같다: FAIL 1, 시작 전 검사 2, UNKNOWN 3, 아니면 0.
set -euo pipefail

M5U_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# m5tb 하네스의 검사 · 프로세스 · 판정 함수를 그대로 쓴다(source 는 main 을 돌리지 않는다)
# shellcheck source=scripts/acceptance/m5tb_live.sh
source "$M5U_ROOT/scripts/acceptance/m5tb_live.sh"

M5U_DIR_NAME="rcm-devtest-m5u"
M5U_POOL="m5u"
LABEL_PREFIX="local.rcm-m5u-live.worker"
TARGET="aarch64-apple-darwin"
LW_NAME="m5u-launchd"

m5u_die() {
  echo "m5u_live: $*" >&2
  exit 2
}

# ── 판정 ID 표 ─────────────────────────────────────────────────────────────
# 칸: ID|판|확인 방법
m5u_steps() {
  cat <<'EOF'
BUILD|build|cargo build --release --locked 의 rcmw: --version = rcm 버전 · arm64 · ad-hoc(linker-signed) · com.apple.quarantine 없음
M5TB-RUST|m5tb|RCM_LIVE_WORKER_IMPL=rust 로 돈 m5tb 실기의 판정 줄 — FAIL 0, UNKNOWN 0
M5TB-IMPL|m5tb|그 실기가 띄운 워커마다 등록 직후 rcm machines --machine 의 impl rust · 프로세스 이름(comm) rcmw
SERVED|served|rust_binary 빈 값 + 서버 worker_binaries_dir: --check 의 worker impl 행이 캐시의 rcmw · 등록 · impl rust · comm 이 캐시의 rcmw · sha256 = SHA256SUMS · 잡 하나 succeeded
SERVED-XATTR|served|앞단이 받은 캐시 파일(<XDG_CACHE_HOME>/rcm/workers/<sha256 앞 16자>/rcmw)에 com.apple.quarantine 이 없다(§4.5 의 —). 워커가 그 캐시에서 돌지 않았거나 파일이 없으면 UNKNOWN
RW29-d|launchd|시험 라벨 launchd 워커: Python 으로 잡 둘(둘째가 끝나기를 기다림 = 드레인) → implementation = "rust" → bootout · bootstrap → 같은 서비스가 rcmw 로 등록 · impl rust · 잡 하나 · 서버의 lost 0
RW29-c|launchd|launchd 워커의 data_dir 이 ~/Documents · ~/Desktop · ~/Downloads 밖이고, Python 서비스가 빈 그 폴더에 썼고 전환 뒤 rcmw 서비스가 그 폴더에 새로 썼다(누가 썼는지 못 가리면 UNKNOWN)
RW29-b-quarantine|launchd|격리 속성을 붙인 rcmw: --check · doctor 가 속성과 고칠 명령을 말하고, 서비스는 돌거나 로그에 한 줄을 남긴다(조용한 중단 0)
RW29-b-unsigned|launchd|서명을 뗀 rcmw: --check · doctor 가 FAIL 을 말하고, 서비스는 로그 · launchctl 에 드러난다(조용한 중단 0)
RW29-a-lan|launchd|LAN 주소로 연 시험 서버에 launchd 워커(Python · Rust)가 등록하는가
RW29-a-probe|launchd|launchd 워커(Python · Rust)가 기본 게이트웨이(다른 LAN 호스트)로 보낸 연결의 결과 — EHOSTUNREACH 면 Local Network 거부
RW29-a-entry|launchd|Local Network 권한 항목이 누구 이름인가 — 시스템 로그(/usr/bin/log)의 「LocalNetwork: found bundle id … by PID」(게이트웨이 탐침 시간 안의 줄만)와 이 판의 서비스 PID 가 NECP 로 떨어진 연결. 탐침 동안 다른 rcmw 프로세스가 돌았으면 줄을 이 판에 묶을 수 없어 UNKNOWN
RW29-a-allow|launchd|허용 창을 눌러 허용한 뒤 다시 시작하면 등록되는가 — 사람 손(SKIP, 잰 것을 적는다)
RW29-clean|launchd|시험 라벨이 launchd 에 없고(launchctl print 실패), 시험 폴더의 plist 가 없고, ~/Library/LaunchAgents 에 rcm-m5u-live 가 0개이고, 명령줄이나 작업 폴더가 이 판의 시험 폴더 안인 프로세스(서비스와 그 자식, 시험 서버)가 0개다
EOF
}

# ── 순수 검사 ─────────────────────────────────────────────────────────────────

# 사설 IPv4(RFC 1918)인가
is_private_ipv4() { # is_private_ipv4 <addr>
  case "${1:-}" in
    10.* | 192.168.*) ;;
    172.1[6-9].* | 172.2[0-9].* | 172.3[01].*) ;;
    *) return 1 ;;
  esac
  [[ $1 =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]
}

# 이 머신의 LAN 주소 하나(en0 · en1 순). 없으면 빈 줄
lan_ip() {
  local a i
  for i in en0 en1 en2; do
    a=$(ipconfig getifaddr "$i" 2>/dev/null || true)
    if is_private_ipv4 "$a"; then
      echo "$a"
      return 0
    fi
  done
  echo ""
}

gateway_ip() {
  local g
  g=$(route -n get default 2>/dev/null | awk '$1 == "gateway:" { print $2; exit }' || true)
  if is_private_ipv4 "$g"; then echo "$g"; else echo ""; fi
}

# 시험 폴더로 받을 수 있는가: <home>/.local/share/rcm-devtest-m5u/<이름 한 단계>
is_m5u_base() { # is_m5u_base <base> <real home>
  local b=${1:-} h=${2:-} rest
  plain_abs "$b" || return 1
  plain_abs "$h" || return 1
  [ "$h" != / ] || return 1
  case "$b" in
    "$h/.local/share/$M5U_DIR_NAME/"?*) rest=${b#"$h/.local/share/$M5U_DIR_NAME/"} ;;
    *) return 1 ;;
  esac
  case "$rest" in */*) return 1 ;; esac
  return 0
}

# TCC 가 서비스에 막는 자리(~/Documents · ~/Desktop · ~/Downloads) 밖인가
outside_tcc() { # outside_tcc <path> <real home>
  local d
  for d in Documents Desktop Downloads; do
    is_inside "$1" "$2/$d" && return 1
  done
  return 0
}

# 서버 설정 검사 — m5tb 의 check_server_toml 과 같되 bind 는 127.0.0.1 이나 이 머신의 LAN 주소
check_m5u_toml() { # check_m5u_toml <file> <port> <data_dir> <bind>
  local got v
  got=$(_toml_fields "$1" 2>/dev/null) || {
    echo "cannot read $1 as TOML"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^port=//p')
  { [ "$v" = "$2" ] && is_test_port "$v"; } || {
    echo "port is $v, not the test port $2"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^advertise=//p')
  [ "$v" = false ] || {
    echo "advertise is $v, not false"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^data_dir=//p')
  { [ "$v" = "$3" ] && is_test_path "$v" "$B" "$REAL_HOME"; } || {
    echo "data_dir is $v, not $3"
    return 1
  }
  v=$(printf '%s\n' "$got" | sed -n 's/^bind=//p')
  { [ "$v" = "$4" ] && { [ "$v" = 127.0.0.1 ] || [ "$v" = "${LAN:-none}" ]; }; } || {
    echo "bind is $v, not 127.0.0.1 or this machine's LAN address"
    return 1
  }
  return 0
}

# ── 쓰기 ────────────────────────────────────────────────────────────────────

m5u_server_toml() { # m5u_server_toml <file> <bind> <data_dir> [worker_binaries_dir]
  {
    printf '[server]\nbind = "%s"\nport = %s\ndata_dir = "%s"\nadvertise = false\nlanes = 0\n' "$2" "$P" "$3"
    # claim long-poll 을 짧게 — idle 워커는 SIGTERM 뒤 그 poll 이 끝나야 멈춘다(두 구현 같음,
    # 기본 20초면 bootout · stop_ours 가 그만큼 기다린다)
    printf 'admission = "always"\nworker_claim_wait_seconds = 2\n'
    [ -z "${4:-}" ] || printf 'worker_binaries_dir = "%s"\n' "$4"
    printf '\n[[presets]]\nname = "m5u-ok"\npool = "%s"\n' "$M5U_POOL"
    printf 'argv = ["sh", "-c", "echo ::rcm::step::hello; echo ok"]\ntimeout_seconds = 60\n'
    printf '\n[[presets]]\nname = "m5u-drain"\npool = "%s"\n' "$M5U_POOL"
    printf 'argv = ["sh", "-c", "echo ::rcm::step::hello; sleep 6; echo ok"]\ntimeout_seconds = 60\n'
  } >"$1"
}

# 워커 설정(0600). 구현이 rust 면 implementation = "rust", 바이너리를 주면 rust_binary
m5u_worker_toml() { # m5u_worker_toml <file> <server url> <token file> <data_dir> <python|rust> [rust_binary]
  (
    umask 077
    {
      printf 'server = "%s"\npool = "%s"\ndata_dir = "%s"\ntoken = "%s"\n' "$2" "$M5U_POOL" "$4" "$(cat "$3")"
      if [ "$5" = rust ]; then
        printf 'implementation = "rust"\n'
        [ -z "${6:-}" ] || printf 'rust_binary = "%s"\n' "$6"
      fi
    } >"$1"
  )
}

# 서버 하나를 이 판의 값으로 — 앞 서버는 먼저 멈춘다. URL · CONF · DATA · DB · CTOK 를 바꾼다
m5u_server() { # m5u_server <tag> <bind> [worker_binaries_dir]
  local why
  server_stop
  CONF="$B/$1/server.toml"
  DATA="$B/$1/server-data"
  DB="$DATA/rcm.sqlite3"
  URL="http://$2:$P"
  CTOK="$B/tok/client-$1"
  mkdir -p "$DATA"
  m5u_server_toml "$CONF" "$2" "$DATA" "${3:-}"
  why=$(check_m5u_toml "$CONF" "$P" "$DATA" "$2") || m5u_die "$1/server.toml: $why"
  server_start || return 1
  new_token "$CTOK" acceptance
}

impl_of() { # impl_of <machine> — rcm machines --machine 의 impl 칸(못 읽으면 <absent>)
  local v
  v=$(client machines --machine "$1" 2>>"$OUT/machines.err" | sed -n 's/^impl  *//p' | sed -n 1p || true)
  echo "${v:-<absent>}"
}

comm_of() { # comm_of <pid> — 프로세스 이름(경로의 마지막 조각). 없으면 <absent>
  local c
  c=$(ps -o comm= -p "${1:-0}" 2>/dev/null || true)
  if [ -n "$c" ]; then basename "$c"; else echo "<absent>"; fi
}

# ── build ────────────────────────────────────────────────────────────────────

run_build() {
  local t0 t1 rc=0 ver have arch sig q
  t0=$(date +%s)
  (cd "$M5U_ROOT/rust" && PATH="$REAL_HOME/.cargo/bin:$PATH" cargo build --release --locked) \
    >"$OUT/cargo-build.log" 2>&1 || rc=$?
  t1=$(date +%s)
  [ "$rc" = 0 ] || m5u_die "cargo build --release --locked failed (out/cargo-build.log)"
  mkdir -p "$B/bin"
  cp "$M5U_ROOT/rust/target/release/rcmw" "$B/bin/rcmw"
  RCMW="$B/bin/rcmw"
  VER=$("$PY" -I -c 'from remote_ci_monitor import __version__; print(__version__)')
  have=$("$RCMW" --version 2>/dev/null || true)
  arch=$(lipo -archs "$RCMW" 2>/dev/null || true)
  sig=$(codesign -dv "$RCMW" 2>&1 | sed -n 's/^CodeDirectory .*flags=[^(]*(\([^)]*\)).*/\1/p')
  q=$(xattr -p com.apple.quarantine "$RCMW" 2>/dev/null || echo none)
  shasum -a 256 "$RCMW" | cut -d' ' -f1 >"$OUT/rcmw.sha256"
  printf 'seconds=%s\nversion=%s\narch=%s\nsignature=%s\nquarantine=%s\n' \
    "$((t1 - t0))" "$have" "$arch" "$sig" "$q" >"$OUT/build.txt"
  if [ "$have" = "$VER" ] && [ "$arch" = arm64 ] && [ "$sig" = "adhoc,linker-signed" ] && [ "$q" = none ]; then
    verdict BUILD PASS "rcmw $have · $arch · $sig · no quarantine · build $((t1 - t0))s"
  else
    verdict BUILD FAIL "rcmw '$have' (rcm $VER) · arch '$arch' · signature '$sig' · quarantine '$q'"
  fi
}

# ── m5tb 실기를 Rust 워커로 ──────────────────────────────────────────────────

run_m5tb() {
  local mb rc=0 fails unknowns passes rows bad
  mb="$REAL_HOME/.local/share/rcm-devtest-m5tb/m5u-$RID"
  echo "<HOME>${mb#"$REAL_HOME"}" >"$OUT/m5tb-base.txt"
  log "m5tb live run with the Rust worker ($M5TB_MODE) · base <HOME>${mb#"$REAL_HOME"} · port $P_M5TB"
  # m5tb 는 자기 시험 폴더 · 격리 환경을 만든다. 구현 변수는 isolate_env 전에 읽힌다
  if [ "$M5TB_MODE" = self-test ]; then
    env RCM_LIVE_WORKER_IMPL=rust RCM_LIVE_RUST_BINARY="$RCMW" M5TB_PORT="$P_M5TB" M5TB_BASE="$mb" \
      HOME="$REAL_HOME" bash "$M5U_ROOT/scripts/acceptance/m5tb_live.sh" --self-test \
      >"$OUT/m5tb.log" 2>&1 || rc=$?
  else
    env RCM_LIVE_WORKER_IMPL=rust RCM_LIVE_RUST_BINARY="$RCMW" M5TB_PORT="$P_M5TB" M5TB_BASE="$mb" \
      HOME="$REAL_HOME" bash "$M5U_ROOT/scripts/acceptance/m5tb_live.sh" \
      >"$OUT/m5tb.log" 2>&1 || rc=$?
  fi
  sed -i '' "s|$REAL_HOME|<HOME>|g" "$OUT/m5tb.log" 2>/dev/null || true
  if [ ! -s "$mb/out/summary.txt" ]; then
    verdict M5TB-RUST FAIL "the m5tb harness wrote no summary (exit $rc, out/m5tb.log)"
    verdict M5TB-IMPL UNKNOWN "no m5tb run to read"
    return 0
  fi
  cp "$mb/out/summary.txt" "$OUT/m5tb-summary.txt"
  fails=$(awk '$2 == "FAIL"' "$OUT/m5tb-summary.txt" | wc -l | tr -d ' ')
  unknowns=$(awk '$2 == "UNKNOWN"' "$OUT/m5tb-summary.txt" | wc -l | tr -d ' ')
  passes=$(awk '$2 == "PASS"' "$OUT/m5tb-summary.txt" | wc -l | tr -d ' ')
  # --m5tb-self-test 면 m5tb 는 자기 점검만 돌았다 — 판정 줄이 그것을 말한다(전체 실기로 읽히지 않게)
  local mt="m5tb"
  if [ "$M5TB_MODE" = self-test ]; then mt="m5tb --self-test only (not the live run)"; fi
  if [ "$fails" = 0 ] && [ "$unknowns" = 0 ] && [ "$rc" = 0 ]; then
    verdict M5TB-RUST PASS "$mt exit 0 · $passes PASS · 0 FAIL · 0 UNKNOWN (out/m5tb-summary.txt)"
  elif [ "$fails" != 0 ]; then
    verdict M5TB-RUST FAIL "$mt exit $rc · $passes PASS · $fails FAIL ($(awk '$2 == "FAIL" { printf "%s ", $1 }' "$OUT/m5tb-summary.txt")) · $unknowns UNKNOWN"
  else
    verdict M5TB-RUST UNKNOWN "$mt exit $rc · $passes PASS · 0 FAIL · $unknowns UNKNOWN ($(awk '$2 == "UNKNOWN" { printf "%s ", $1 }' "$OUT/m5tb-summary.txt"))"
  fi
  if [ ! -s "$mb/out/worker-impl.tsv" ]; then
    verdict M5TB-IMPL FAIL "the m5tb run left no out/worker-impl.tsv — its workers were not started as Rust workers"
    return 0
  fi
  cp "$mb/out/worker-impl.tsv" "$OUT/m5tb-worker-impl.tsv"
  rows=$(wc -l <"$OUT/m5tb-worker-impl.tsv" | tr -d ' ')
  bad=$(awk -F '\t' '$3 != "rust" || $4 != "rcmw" { printf "%s(impl %s, comm %s) ", $1, $3, $4 }' "$OUT/m5tb-worker-impl.tsv")
  if [ -z "$bad" ]; then
    verdict M5TB-IMPL PASS "$rows worker start(s), each impl rust and comm rcmw (out/m5tb-worker-impl.tsv)"
  else
    verdict M5TB-IMPL FAIL "not Rust: $bad"
  fi
}

# ── 서버가 내주는 rcmw 로 ────────────────────────────────────────────────────

run_served() {
  local bins wtok wconf wdata rc=0 implrow reg impl comm path cached sha want q jid st who cfile csha
  bins="$B/served/bins"
  mkdir -p "$bins/$VER/$TARGET"
  cp "$RCMW" "$bins/$VER/$TARGET/rcmw"
  want=$(shasum -a 256 "$bins/$VER/$TARGET/rcmw" | cut -d' ' -f1)
  printf '%s  %s/rcmw\n' "$want" "$TARGET" >"$bins/$VER/SHA256SUMS"
  m5u_server served 127.0.0.1 "$bins" || {
    verdict SERVED FAIL "the test server did not come up (out/server.log)"
    verdict SERVED-XATTR UNKNOWN "no server"
    return 0
  }
  wtok="$B/tok/w-served"
  new_token "$wtok" m5u-served --worker || m5u_die "worker token failed"
  wconf="$B/served/worker.toml"
  wdata="$B/served/worker"
  mkdir -p "$wdata"
  m5u_worker_toml "$wconf" "$URL" "$wtok" "$wdata" rust
  # 점검이 시작과 같은 길로 서버의 rcmw 를 캐시에 받는다(PR6 workplan_diff 7)
  "$RCM" worker --check --config "$wconf" >"$OUT/served-check.txt" 2>&1 || rc=$?
  implrow=$(grep -m1 'worker impl' "$OUT/served-check.txt" || true)
  spawn served-worker "$OUT/served-worker.log" "$RCM" worker --config "$wconf" || true
  W_PID=${SPAWNED:-}
  WORKER_PIDS+=("$W_PID")
  reg=0
  wait_registered m5u-served 40 && reg=1
  impl=$(impl_of m5u-served)
  comm=$(comm_of "$W_PID")
  path=$(ps -o comm= -p "$W_PID" 2>/dev/null || true)
  cached=0
  case "$path" in "$XDG_CACHE_HOME/rcm/workers/"????????????????/rcmw) cached=1 ;; esac
  sha=$( [ -f "$path" ] && shasum -a 256 "$path" | cut -d' ' -f1 || echo none)
  # 격리 속성은 앞단이 받아 둔 캐시 파일에서 읽는다 — 자리는 서버가 준 sha256 의 앞 16자
  # (src/remote_ci_monitor/worker_binaries.py 의 캐시 규칙). ps 가 가리키는 파일이 아니라 받은 파일이 판정 대상이다
  cfile="$XDG_CACHE_HOME/rcm/workers/${want:0:16}/rcmw"
  csha=$( [ -f "$cfile" ] && shasum -a 256 "$cfile" | cut -d' ' -f1 || echo none)
  q=$( [ -f "$cfile" ] && { xattr -p com.apple.quarantine "$cfile" 2>/dev/null || echo none; } || echo "<no file>")
  jid=$(submit m5u-ok)
  st=$( [ -n "$jid" ] && h waitstate "$URL" "$CTOK" "$jid" 60 terminal || echo "<no job>")
  who=$( [ -n "$jid" ] && h job "$URL" "$CTOK" "$jid" worker || echo "<no job>")
  {
    echo "check_exit=$rc"
    echo "check_row=$implrow"
    echo "registered=$reg impl=$impl comm=$comm cached=$cached"
    echo "sha256=$sha served=$want"
    echo "cache_file=$cfile cache_sha256=$csha quarantine=$q"
    echo "job=$jid state=$st worker=$who"
  } | sed "s|$REAL_HOME|<HOME>|g" >"$OUT/served.txt"
  case "$implrow" in
    *"rust · $XDG_CACHE_HOME/rcm/workers/"*"· v$VER · $TARGET · sha256 $want"*) implrow=ok ;;
  esac
  if [ "$rc" = 0 ] && [ "$implrow" = ok ] && [ "$reg" = 1 ] && [ "$impl" = rust ] && [ "$comm" = rcmw ] &&
    [ "$cached" = 1 ] && [ "$sha" = "$want" ] && [ "$st" = succeeded ] && [ "$who" = m5u-served ]; then
    verdict SERVED PASS "--check exit 0 with 'rust · <cache>/rcmw · v$VER · $TARGET · sha256 = SHA256SUMS' · registered · impl rust · comm rcmw from the cache · job #$jid succeeded on m5u-served"
  else
    verdict SERVED FAIL "$(tr '\n' ' ' <"$OUT/served.txt")"
  fi
  if [ "$cached" != 1 ]; then
    verdict SERVED-XATTR UNKNOWN "the worker did not run from the cache (process path $(echo "${path:-<none>}" | sed "s|$REAL_HOME|<HOME>|g")), so the file the front fetched is not known"
  elif [ "$q" = "<no file>" ]; then
    verdict SERVED-XATTR UNKNOWN "no cached file at <cache>/rcm/workers/${want:0:16}/rcmw to read"
  elif [ "$q" = none ]; then
    verdict SERVED-XATTR PASS "the file the front fetched into <cache>/rcm/workers/${want:0:16}/rcmw (sha256 $([ "$csha" = "$want" ] && echo '= SHA256SUMS' || echo "$csha, not SHA256SUMS")) has no com.apple.quarantine attribute; the worker ran from the cache"
  else
    verdict SERVED-XATTR FAIL "the fetched <cache>/rcm/workers/${want:0:16}/rcmw carries com.apple.quarantine '$q'"
  fi
  stop_ours "$W_PID"
  server_stop
}

# ── launchd: 시험 라벨 ──────────────────────────────────────────────────────

lctl_print() { launchctl print "gui/$UIDN/$LABEL" 2>/dev/null || true; }
svc_loaded() { launchctl print "gui/$UIDN/$LABEL" >/dev/null 2>&1; }
svc_field() { # svc_field <key> — launchctl print 의 맨 바깥 「key = value」
  lctl_print | awk -v k="$1" '{ line = $0; sub(/^[ \t]+/, "", line) }
    index(line, k " = ") == 1 { print substr(line, length(k) + 4); exit }'
}
svc_pid() { svc_field pid; }

svc_up() {
  is_prod_label "$LABEL" && m5u_die "refusing a production label $LABEL"
  launchctl bootstrap "gui/$UIDN" "$PLIST" 2>>"$OUT/launchctl.err"
}

svc_down() {
  local i
  svc_loaded || return 0
  launchctl bootout "gui/$UIDN/$LABEL" 2>>"$OUT/launchctl.err" || true
  for i in $(seq 1 100); do
    svc_loaded || return 0
    sleep 0.2
  done
  log "the test label is still loaded after bootout"
  return 1
}

svc_log_since() { # svc_log_since <byte offset> — 그 뒤에 쓴 서비스 로그(집 경로 · LAN 주소 가림)
  tail -c "+$(($1 + 1))" "$SVC_LOG" 2>/dev/null | redact || true
}

log_size() { wc -c <"$SVC_LOG" 2>/dev/null | tr -d ' ' || echo 0; }

redact() {
  sed -e "s|$REAL_HOME|<HOME>|g" -e "s|${LAN:-<no-lan>}|<lan-ip>|g" -e "s|${GW:-<no-gw>}|<gateway-ip>|g"
}

write_plist() { # 제품의 cli.worker_plist 를 그대로 쓰고 Label 만 시험 라벨로 바꾼다
  "$PY" -I - "$RCM" "$WCONF" "$LW/home" "$LABEL" "$PLIST" <<'EOF'
import plistlib, sys
from pathlib import Path
from remote_ci_monitor import cli
rcm, conf, home, label, out = sys.argv[1:6]
doc = plistlib.loads(cli.worker_plist(Path(rcm), Path(conf), Path(home)))
doc["Label"] = label
Path(out).write_bytes(plistlib.dumps(doc))
print(doc["StandardErrorPath"])
EOF
}

# 서비스를 이 설정으로 다시 읽힌다(bootout · bootstrap) — 설정 파일만 바꾼다
svc_switch() { # svc_switch <python|rust> <server url> [rust_binary]
  m5u_worker_toml "$WCONF" "$2" "$B/tok/w-lw" "$LW/worker-data" "$1" "${3:-}"
  svc_down || true
  mark # 앞 서비스가 멈추며 쓴 줄은 이 판의 로그가 아니다
  svc_up
}

# 바이너리를 직접 --version 으로 — 출력 첫 줄과 종료 코드(신호로 죽으면 -N). 격리 속성이 붙은
# 파일은 exec 가 돌아오지 않을 수 있어(2026-11-30 실측) 10초에 끊는다. 앞단의 점검도 시간 제한이 있다
bin_version() { # bin_version <path>
  "$PY" -I - "$1" <<'EOF'
import subprocess, sys
try:
    p = subprocess.run([sys.argv[1], "--version"], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=10, check=False)
    lines = (p.stdout or p.stderr).decode("utf-8", "replace").strip().splitlines()
    print(f"out={lines[0] if lines else '<none>'} rc={p.returncode}")
except subprocess.TimeoutExpired:
    print("out=<none> rc=timeout-10s")
except OSError as e:
    print(f"out=<none> rc=oserror-{e.errno}")
EOF
}

# <t0> 뒤에 시험 워커 이름으로 새 세션이 등록됐나 — 서버 DB 의 worker_sessions(읽기 전용).
# 앞 판의 세션이 아직 idle 로 보여도 새 등록과 헷갈리지 않는다
registered_since() { # registered_since <t0 epoch>
  local n
  n=$(db "SELECT count(*) FROM worker_sessions WHERE worker_name = ? AND registered_at > ?" \
    "$LW_NAME" "$1" 2>/dev/null || echo 0)
  [ "${n:-0}" -gt 0 ] 2>/dev/null
}

# 서비스가 새로 등록할 때까지 <seconds> 기다리고(못 하면 그대로) 그 사이 로그 · launchctl 상태를 out 에
mark() { # 다음 svc_watch 의 기준 — 로그 크기와 지금 시각
  OFF=$(log_size)
  T0=$(h now)
}

svc_watch() { # svc_watch <tag> <seconds> — mark 뒤의 것만 → REG(1 · 0)
  local i p
  REG=0
  # 지켜보는 동안 본 서비스 PID(out/lw-<tag>.pids)와 이름이 rcmw 인 모든 프로세스(out/lw-<tag>.rcmw-pids).
  # 시스템 로그 줄을 이 판의 프로세스에 묶을 때(RW29-a-entry)와 남은 프로세스를 셀 때(RW29-clean) 읽는다
  : >"$OUT/lw-$1.pids"
  : >"$OUT/lw-$1.rcmw-pids"
  for i in $(seq 1 $(($2 * 2))); do
    p=$(svc_pid)
    [ -z "$p" ] || echo "$p" >>"$OUT/lw-$1.pids"
    pgrep -x rcmw >>"$OUT/lw-$1.rcmw-pids" 2>/dev/null || true
    if registered_since "$T0"; then
      REG=1
      break
    fi
    sleep 0.5
  done
  sort -u -o "$OUT/lw-$1.pids" "$OUT/lw-$1.pids"
  sort -u -o "$OUT/lw-$1.rcmw-pids" "$OUT/lw-$1.rcmw-pids"
  # 새 세션의 등록이 /api/status 에도 보이게(바로 뒤의 잡 제출이 그 워커를 찾게)
  [ "$REG" = 0 ] || wait_registered "$LW_NAME" 10 || true
  svc_log_since "$OFF" >"$OUT/lw-$1.log"
  {
    echo "registered=$REG"
    echo "state=$(svc_field state)"
    echo "pid=$(svc_pid)"
    echo "runs=$(svc_field runs)"
    echo "last_exit=$(svc_field 'last exit code')"
    echo "last_terminating_signal=$(svc_field 'last terminating signal')"
  } >"$OUT/lw-$1.launchctl.txt"
}

run_launchd() {
  local reg1 pid1 comm1 impl1 j1 s1 w1 j2 s2 w2 reg2 pid2 comm2 impl2 j3 s3 w3 lost states rc
  local qc qd qrc qdrc uc ud urc udrc qrow urow qok uok py_n rs_n
  UIDN=$(id -u)
  LW="$B/lw"
  LABEL="$LABEL_PREFIX.$RID"
  is_prod_label "$LABEL" && m5u_die "label $LABEL is a production label"
  PLIST="$LW/$LABEL.plist"
  WCONF="$LW/worker.toml"
  mkdir -p "$LW/home/Library/Logs/rcm" "$LW/worker-data" "$LW/q" "$LW/u"
  LAN=$(lan_ip)
  GW=$(gateway_ip)
  local bind=${LAN:-127.0.0.1}
  m5u_server lw "$bind" || {
    verdict RW29-d FAIL "the test server did not come up on $(echo "$bind" | redact) (out/server.log)"
    return 0
  }
  new_token "$B/tok/w-lw" "$LW_NAME" --worker || m5u_die "worker token failed"
  m5u_worker_toml "$WCONF" "$URL" "$B/tok/w-lw" "$LW/worker-data" python
  SVC_LOG=$(write_plist) || m5u_die "cannot write the test plist"
  : >"$SVC_LOG"
  sed "s|$REAL_HOME|<HOME>|g" "$PLIST" >"$OUT/lw-plist.xml"
  echo "$LABEL" >"$OUT/lw-label.txt"

  # (d) Python 으로 시작
  mark
  svc_up || {
    verdict RW29-d FAIL "launchctl bootstrap failed (out/launchctl.err)"
    return 0
  }
  svc_watch python 60
  reg1=$REG
  pid1=$(svc_pid)
  comm1=$(comm_of "$pid1")
  impl1=$(impl_of "$LW_NAME")
  j1=$(submit m5u-ok)
  s1=$( [ -n "$j1" ] && h waitstate "$URL" "$CTOK" "$j1" 60 terminal || echo "<no job>")
  w1=$( [ -n "$j1" ] && h job "$URL" "$CTOK" "$j1" worker || echo "<no job>")
  # 드레인: 도는 잡이 끝날 때까지 기다린 뒤에만 바꾼다(docs/operating.md 전환 1단계)
  j2=$(submit m5u-drain)
  s2=$( [ -n "$j2" ] && h waitstate "$URL" "$CTOK" "$j2" 60 terminal || echo "<no job>")
  w2=$( [ -n "$j2" ] && h job "$URL" "$CTOK" "$j2" worker || echo "<no job>")
  echo "last_heartbeat_before_switch=$(h now)" >"$OUT/lw-switch.txt"
  # (c) 처음에 빈 data_dir 에 Python 서비스가 남긴 것(전환 전)
  py_n=$(find "$LW/worker-data" -mindepth 1 2>/dev/null | wc -l | tr -d ' ')

  # (d) Rust 로 — 설정만 바꾸고 서비스 파일을 다시 읽힌다
  m5u_worker_toml "$WCONF" "$URL" "$B/tok/w-lw" "$LW/worker-data" rust "$RCMW"
  rc=0
  "$RCM" worker --check --config "$WCONF" >"$OUT/lw-check-rust.txt" 2>&1 || rc=$?
  echo "check_exit=$rc" >>"$OUT/lw-switch.txt"
  svc_down || true
  # (c) Python 서비스가 멈춘 뒤의 표지 — 이보다 새로운 data_dir 안의 경로는 rcmw 서비스가 쓴 것이다
  sleep 1
  touch "$LW/switch-mark"
  sleep 1
  mark
  svc_up || log "bootstrap with the Rust config failed (out/launchctl.err)"
  svc_watch rust 60
  echo "first_register_after_switch=$(h now)" >>"$OUT/lw-switch.txt"
  reg2=$REG
  pid2=$(svc_pid)
  comm2=$(comm_of "$pid2")
  impl2=$(impl_of "$LW_NAME")
  j3=$(submit m5u-ok)
  s3=$( [ -n "$j3" ] && h waitstate "$URL" "$CTOK" "$j3" 60 terminal || echo "<no job>")
  w3=$( [ -n "$j3" ] && h job "$URL" "$CTOK" "$j3" worker || echo "<no job>")
  lost=$(db "SELECT count(*) FROM jobs WHERE state = 'lost'" 2>/dev/null || echo "?")
  states=$(db "SELECT id || ':' || state FROM jobs ORDER BY id" 2>/dev/null | tr '\n' ' ' || true)
  {
    echo "python: registered=$reg1 pid=$pid1 comm=$comm1 impl=$impl1 job#$j1=$s1@$w1 drain#$j2=$s2@$w2"
    echo "rust: registered=$reg2 pid=$pid2 comm=$comm2 impl=$impl2 job#$j3=$s3@$w3"
    echo "server_lost=$lost jobs=$states"
  } >>"$OUT/lw-switch.txt"
  if [ "$reg1" = 1 ] && [ "$s1" = succeeded ] && [ "$w1" = "$LW_NAME" ] && [ "$s2" = succeeded ] &&
    [ "$w2" = "$LW_NAME" ] && [ "$impl1" = "—" ] && [ "$reg2" = 1 ] && [ "$impl2" = rust ] &&
    [ "$comm2" = rcmw ] && [ "$s3" = succeeded ] && [ "$w3" = "$LW_NAME" ] && [ "$lost" = 0 ]; then
    verdict RW29-d PASS "python ($comm1, impl —) ran #$j1 and #$j2 → drained → implementation = \"rust\" → bootout · bootstrap → same label runs rcmw (impl rust) and ran #$j3 · lost 0 ($states)"
  else
    verdict RW29-d FAIL "$(tr '\n' ' ' <"$OUT/lw-switch.txt" | redact)"
  fi

  # (c) data_dir 이 TCC 자리 밖이고 두 서비스가 거기에 썼다 — Python 은 빈 폴더에 남긴 것으로,
  # rcmw 는 Python 서비스가 멈춘 뒤의 표지보다 새로운 경로로 가린다
  rs_n=$(find "$LW/worker-data" -mindepth 1 -newer "$LW/switch-mark" 2>/dev/null | wc -l | tr -d ' ')
  echo "data_dir: python left ${py_n} path(s) before the switch · rcmw wrote ${rs_n} path(s) newer than the switch mark" >>"$OUT/lw-switch.txt"
  if ! outside_tcc "$LW/worker-data" "$REAL_HOME"; then
    verdict RW29-c FAIL "data_dir <HOME>${LW#"$REAL_HOME"}/worker-data is inside ~/Documents · ~/Desktop · ~/Downloads"
  elif [ "${py_n:-0}" -ge 1 ] && [ "${rs_n:-0}" -ge 1 ] && [ "$reg1" = 1 ] && [ "$reg2" = 1 ]; then
    verdict RW29-c PASS "data_dir <HOME>${LW#"$REAL_HOME"}/worker-data is outside ~/Documents · ~/Desktop · ~/Downloads; the Python service left ${py_n} path(s) in the empty folder before the switch and the rcmw service wrote ${rs_n} path(s) after the Python service had stopped"
  else
    verdict RW29-c UNKNOWN "data_dir <HOME>${LW#"$REAL_HOME"}/worker-data is outside the TCC folders, but who wrote it is not shown: python paths ${py_n} (registered $reg1) · rcmw paths after the switch ${rs_n} (registered $reg2)"
  fi

  # 여기부터 시스템 로그를 읽는다 — (b) 의 AppleSystemPolicy 거부와 (a) 의 Local Network 판정
  SYS_T0=$(date '+%Y-%m-%d %H:%M:%S')

  # (b) 격리 속성을 붙인 rcmw
  cp "$RCMW" "$LW/q/rcmw"
  xattr -w com.apple.quarantine "0081;$(printf '%x' "$(date +%s)");Safari;" "$LW/q/rcmw"
  m5u_worker_toml "$LW/worker-q.toml" "$URL" "$B/tok/w-lw" "$LW/worker-data" rust "$LW/q/rcmw"
  qrc=0
  qdrc=0
  "$RCM" worker --check --config "$LW/worker-q.toml" >"$OUT/lw-q-check.txt" 2>&1 || qrc=$?
  "$RCM" doctor --role worker --config "$LW/worker-q.toml" >"$OUT/lw-q-doctor.txt" 2>&1 || qdrc=$?
  bin_version "$LW/q/rcmw" >"$OUT/lw-q-version.txt"
  svc_switch rust "$URL" "$LW/q/rcmw" || log "bootstrap with the quarantined binary failed"
  svc_watch q 25
  svc_down || true
  qc=$(grep -c 'com.apple.quarantine' "$OUT/lw-q-check.txt" || true)
  qd=$(grep -c 'com.apple.quarantine' "$OUT/lw-q-doctor.txt" || true)
  qrow="check exit $qrc (quarantine named ${qc}×) · doctor exit $qdrc (named ${qd}×) · --version $(tr '\n' ' ' <"$OUT/lw-q-version.txt")· service registered=$REG · log lines $(grep -c . "$OUT/lw-q.log" || true) (quarantine named $(grep -c quarantine "$OUT/lw-q.log" || true)) · $(grep -v '^registered' "$OUT/lw-q.launchctl.txt" | tr '\n' ' ')"
  qok=0
  if [ "$qc" -ge 1 ] && [ "$qd" -ge 1 ] && { [ "$REG" = 1 ] || grep -q . "$OUT/lw-q.log"; }; then qok=1; fi

  # (b) 서명을 뗀 rcmw
  cp "$RCMW" "$LW/u/rcmw"
  codesign --remove-signature "$LW/u/rcmw" 2>>"$OUT/launchctl.err" || true
  codesign -dv "$LW/u/rcmw" >"$OUT/lw-u-codesign.txt" 2>&1 || true
  m5u_worker_toml "$LW/worker-u.toml" "$URL" "$B/tok/w-lw" "$LW/worker-data" rust "$LW/u/rcmw"
  urc=0
  udrc=0
  "$RCM" worker --check --config "$LW/worker-u.toml" >"$OUT/lw-u-check.txt" 2>&1 || urc=$?
  "$RCM" doctor --role worker --config "$LW/worker-u.toml" >"$OUT/lw-u-doctor.txt" 2>&1 || udrc=$?
  bin_version "$LW/u/rcmw" >"$OUT/lw-u-version.txt"
  svc_switch rust "$URL" "$LW/u/rcmw" || log "bootstrap with the unsigned binary failed"
  svc_watch u 25
  svc_down || true
  uc=$(grep -c 'FAIL' "$OUT/lw-u-check.txt" || true)
  ud=$(grep -ci 'fail' "$OUT/lw-u-doctor.txt" || true)
  urow="check exit $urc (FAIL rows $uc) · doctor exit $udrc (fail rows $ud) · --version $(tr '\n' ' ' <"$OUT/lw-u-version.txt")· service registered=$REG · log lines $(grep -c . "$OUT/lw-u.log" || true) (signature named $(grep -ci 'sign' "$OUT/lw-u.log" || true)) · $(grep -v '^registered' "$OUT/lw-u.launchctl.txt" | tr '\n' ' ')"
  uok=0
  if [ "$urc" != 0 ] && [ "$uc" -ge 1 ] && [ "$ud" -ge 1 ] && { [ "$REG" = 1 ] || grep -q . "$OUT/lw-u.log"; }; then uok=1; fi

  # (a) LAN — 이 머신의 LAN 주소로 연 서버에 두 구현이 등록했는가(위 (d))
  if [ -z "$LAN" ]; then
    verdict RW29-a-lan UNKNOWN "no private LAN address on en0 · en1 · en2 — the server ran on 127.0.0.1"
  elif [ "$reg1" = 1 ] && [ "$reg2" = 1 ]; then
    verdict RW29-a-lan PASS "the launchd worker registered with the server bound to <lan-ip> as Python and as rcmw (traffic to this machine's own address goes over lo0)"
  else
    verdict RW29-a-lan FAIL "server on <lan-ip>: python registered=$reg1 · rcmw registered=$reg2 (out/lw-python.log · out/lw-rust.log)"
  fi

  # (a) 다른 LAN 호스트(기본 게이트웨이)로 — 받는 쪽이 없는 시험 포트. EHOSTUNREACH 면 권한 거부
  local pa ra
  if [ -z "$GW" ]; then
    verdict RW29-a-probe UNKNOWN "no private default gateway to probe"
    pa="—"
    ra="—"
  else
    svc_switch python "http://$GW:$P"
    svc_watch probe-python 20
    svc_down || true
    pa=$(probe_kind "$OUT/lw-probe-python.log")
    # 탐침 시간(시스템 로그와 같은 지역 시각, 초 단위) — LocalNetwork 줄에는 PID 가 없어 시간으로 묶는다
    PROBE_T0=$(date '+%Y-%m-%d %H:%M:%S')
    svc_switch rust "http://$GW:$P" "$RCMW"
    svc_watch probe-rust 20
    svc_down || true
    PROBE_T1=$(date '+%Y-%m-%d %H:%M:%S')
    ra=$(probe_kind "$OUT/lw-probe-rust.log")
    case "$pa/$ra" in
      *unknown*) verdict RW29-a-probe UNKNOWN "python → <gateway-ip>: $pa · rcmw → <gateway-ip>: $ra (out/lw-probe-*.log)" ;;
      *) verdict RW29-a-probe PASS "python → <gateway-ip>: $pa · rcmw → <gateway-ip>: $ra — each said it in its log (out/lw-probe-*.log)" ;;
    esac
  fi
  # 시스템 로그(이름이 log 인 하네스 함수와 헷갈리지 않게 /usr/bin/log). 같은 경로의 rcmw 만 센다
  local sys asp_q asp_u lnet necp
  sys="$OUT/lw-syslog.txt"
  /usr/bin/log show --start "$SYS_T0" --style compact --predicate 'eventMessage CONTAINS[c] "rcmw"' \
    2>/dev/null | grep -E 'LocalNetwork|NECP|AppleSystemPolicy|Security policy' | redact >"$sys" || true
  asp_q=$(grep -c "Security policy would not allow process: .*/lw/q/rcmw" "$sys" || true)
  asp_u=$(grep -c "Security policy would not allow process: .*/lw/u/rcmw" "$sys" || true)
  # 이 판의 rcmw 에 묶는다: NECP 줄은 탐침 동안 본 서비스 PID, LocalNetwork 줄은 탐침 시간 안
  local ours others counts
  ours=$(tr '\n' ' ' <"$OUT/lw-probe-rust.pids" 2>/dev/null || true)
  others=$(comm -13 "$OUT/lw-probe-rust.pids" "$OUT/lw-probe-rust.rcmw-pids" 2>/dev/null | grep -c . || true)
  counts=$(entry_counts "$sys" "${PROBE_T0:-}" "${PROBE_T1:-}" "$ours")
  echo "probe window ${PROBE_T0:-—} .. ${PROBE_T1:-—} · service pids ${ours:-none} · other rcmw processes alive then ${others} · $counts" >"$OUT/lw-entry.txt"
  lnet=$(kv lnet_in "$counts")
  necp=$(kv necp_ours "$counts")
  if [ "$qok" = 1 ]; then
    verdict RW29-b-quarantine PASS "${qrow}· AppleSystemPolicy refused it ${asp_q}× (out/lw-syslog.txt)"
  else
    verdict RW29-b-quarantine FAIL "${qrow}· AppleSystemPolicy refused it ${asp_q}×"
  fi
  if [ "$uok" = 1 ]; then
    verdict RW29-b-unsigned PASS "${urow}· AppleSystemPolicy refused it ${asp_u}× (out/lw-syslog.txt)"
  else
    verdict RW29-b-unsigned FAIL "${urow}· AppleSystemPolicy refused it ${asp_u}×"
  fi
  # (a) 권한 항목의 이름 — macOS 가 Local Network 판정에서 이 프로세스를 무엇으로 찾았나
  # 다른 곳의 rcmw 줄은 세기만 한다(이 판의 PASS 문장에는 넣지 않는다)
  local elsewhere="other rcmw PIDs in NECP lines $(kv other_pids "$counts") · LocalNetwork lines outside the probe window $(kv lnet_out "$counts")"
  if [ "${others:-0}" != 0 ]; then
    verdict RW29-a-entry UNKNOWN "${others} other rcmw process(es) ran during the probe, so the LocalNetwork lines (they carry no PID) cannot be tied to this run's rcmw · this run's NECP drops ${necp}× · ${elsewhere} (out/lw-entry.txt)"
  elif [ -n "$ours" ] && [ "${lnet:-0}" -ge 1 ] && [ "${necp:-0}" -ge 1 ]; then
    verdict RW29-a-entry PASS "while only this run's rcmw ran (service PID ${ours% }), macOS looked it up as 'rcmw' (LocalNetwork: found bundle id rcmw by PID ${lnet}× inside the probe window) and the kernel dropped that PID's connections by NECP policy ${necp}× — the entry is rcmw, not the Python named in the service file · elsewhere: ${elsewhere} (out/lw-entry.txt · out/lw-syslog.txt)"
  else
    verdict RW29-a-entry UNKNOWN "no system log line tied to this run's rcmw: service PID(s) ${ours:-none} · LocalNetwork lookups in the probe window ${lnet:-0}× · NECP drops by that PID ${necp:-0}× · ${elsewhere} (out/lw-entry.txt)"
  fi
  verdict RW29-a-allow SKIP "— (사람 손 필요, 잰 것: LAN 서버 등록 python=$reg1 · rcmw=$reg2, 게이트웨이 연결 python=$pa · rcmw=$ra, 탐침 시간 안 시스템 로그의 rcmw 조회 ${lnet}회 — 허용 창을 눌러 허용한 뒤 다시 시작해 등록되는지는 GUI 라 보지 못함)"

  server_stop
  launchd_clean
}

# 게이트웨이 연결이 어떻게 끝났나 — 로그 글에서
probe_kind() { # probe_kind <log>
  if grep -qiE 'EHOSTUNREACH|No route to host' "$1" 2>/dev/null; then
    echo "denied (No route to host)"
  elif grep -qiE 'refused|ECONNREFUSED' "$1" 2>/dev/null; then
    echo "allowed (connection refused by the gateway)"
  elif grep -qiE 'timed out|timeout' "$1" 2>/dev/null; then
    echo "allowed (timed out at the gateway)"
  else
    echo "unknown (no connection error in the log)"
  fi
}

kv() { # kv <key> <"k=v k=v …"> — 그 key 의 값(없으면 0)
  local v
  v=$(printf '%s\n' "$2" | tr ' ' '\n' | sed -n "s/^$1=//p" | sed -n 1p)
  echo "${v:-0}"
}

# 시스템 로그(compact) 줄을 이 판의 rcmw 에 묶어 센다. LocalNetwork 줄에는 PID 가 없으므로 줄 머리의
# 시각(초까지)이 <t0>..<t1> 안이면 이 판의 것, NECP 줄은 「process: rcmw:<pid>」 의 pid 가 <pids> 에
# 있으면 이 판의 것이다. 시각이 비면 LocalNetwork 줄은 모두 바깥이다
entry_counts() { # entry_counts <syslog file> <t0> <t1> <"pid pid …">
  awk -v t0="$2" -v t1="$3" -v pids=" $4 " '
    /LocalNetwork: found bundle id rcmw by PID/ {
      ts = substr($0, 1, 19)
      if (t0 != "" && t1 != "" && ts >= t0 && ts <= t1) lin++; else lout++
    }
    /process: rcmw:[0-9]+.*reason: NECP/ {
      s = $0; sub(/.*process: rcmw:/, "", s); sub(/[^0-9].*/, "", s)
      if (index(pids, " " s " ") > 0) nours++; else { nother++; if (!(s in seen)) { seen[s] = 1; po++ } }
    }
    END { printf "lnet_in=%d lnet_out=%d necp_ours=%d necp_other=%d other_pids=%d\n", lin, lout, nours, nother, po }
  ' "$1" 2>/dev/null || echo "lnet_in=0 lnet_out=0 necp_ours=0 necp_other=0 other_pids=0"
}

# 이 판의 시험 폴더(<B>)가 명령줄에 있거나 작업 폴더가 그 안인 프로세스 — 이 하네스($$)는 뺀다.
# 서비스가 띄운 잡(sh · sleep)은 명령줄에 폴더가 없어도 작업 폴더가 data_dir 안이라 잡힌다.
# 부르는 쪽은 먼저 cd / 한다(하네스의 파이프 자식이 시험 폴더를 작업 폴더로 갖지 않게). 폴더는
# 환경으로 넘긴다(awk 의 명령줄에 폴더가 보이면 awk 자신이 잡힌다)
leftover_procs() { # leftover_procs <base> → 「pid comm」 줄
  local c
  {
    ps -axww -o pid=,command= 2>/dev/null | LEFT_B="$1/" awk 'index($0, ENVIRON["LEFT_B"]) > 0 { print $1 }'
    lsof -nP -d cwd -F pn 2>/dev/null | LEFT_B="$1" awk '
      /^p/ { pid = substr($0, 2) }
      /^n/ { b = ENVIRON["LEFT_B"]; n = substr($0, 2); if (n == b || index(n, b "/") == 1) print pid }'
  } | sort -un | while IFS= read -r p; do
    [ "$p" != "$$" ] || continue
    c=$(ps -o comm= -p "$p" 2>/dev/null || true)
    [ -z "$c" ] || echo "$p $(basename "$c")"
  done
}

# 시험 서버를 멈춘 뒤에 부른다(서버의 명령줄에도 시험 폴더가 있다)
launchd_clean() {
  local loaded plist_left agents left i seen
  [ -n "${LABEL:-}" ] || return 0
  svc_down || true
  rm -f "$PLIST"
  loaded=0
  svc_loaded && loaded=1
  plist_left=0
  [ -e "$PLIST" ] && plist_left=1
  agents=$(find "$REAL_HOME/Library/LaunchAgents" -maxdepth 1 -name '*rcm-m5u-live*' 2>/dev/null | wc -l | tr -d ' ')
  # 띄운 프로세스: 서비스(본 PID 들)와 그 자식, 시험 서버. bootout 뒤 끝나는 데 몇 초 줄 수 있다
  cd /
  left=""
  for i in $(seq 1 20); do
    left=$(leftover_procs "$B")
    [ -n "$left" ] || break
    sleep 0.5
  done
  cd "$B/home"
  seen=$(cat "$OUT"/lw-*.pids 2>/dev/null | sort -u | tr '\n' ' ')
  {
    echo "launchctl print gui/<uid>/$LABEL → $(launchctl print "gui/$UIDN/$LABEL" >/dev/null 2>&1 && echo found || echo 'not found')"
    echo "plist $([ -e "$PLIST" ] && echo present || echo absent)"
    echo "LaunchAgents entries named rcm-m5u-live: $agents"
    echo "processes whose command line or working folder is in the test folder: $(printf '%s' "$left" | grep -c . || true)${left:+ ($(printf '%s' "$left" | tr '\n' ',' | sed 's/,$//'))}"
    echo "service PIDs seen during the round: ${seen:-none}"
  } >"$OUT/lw-clean.txt"
  if [ "$loaded" = 0 ] && [ "$plist_left" = 0 ] && [ "$agents" = 0 ] && [ -z "$left" ]; then
    verdict RW29-clean PASS "$(tr '\n' ' ' <"$OUT/lw-clean.txt")"
  else
    verdict RW29-clean FAIL "$(tr '\n' ' ' <"$OUT/lw-clean.txt")"
  fi
  LABEL=""
}

# 돌린 판(build 와 --only 의 판)의 판정 ID 가운데 줄이 없는 것을 UNKNOWN 으로 채운다 — 판이 중간에
# 돌아오면(서버가 안 뜸 등) 그 뒤 ID 가 요약에서 조용히 빠지지 않게
fill_missing() { # fill_missing <rounds csv>
  local id round rest
  while IFS='|' read -r id round rest; do
    case ",build,$1," in *,"$round",*) ;; *) continue ;; esac
    awk -v id="$id" '$1 == id { f = 1 } END { exit !f }' "$OUT/summary.txt" ||
      verdict "$id" UNKNOWN "no verdict line: the $round round returned before this check (out/timeline.txt)"
  done < <(m5u_steps)
}

m5u_cleanup() {
  if [ -n "${LABEL:-}" ]; then
    svc_down || true
    rm -f "${PLIST:-/nonexistent}"
  fi
  cleanup
}

# ── main ────────────────────────────────────────────────────────────────────

m5u_usage() {
  echo "usage: m5u_live.sh [--list] [--m5tb-self-test] [--only m5tb,served,launchd]" >&2
  exit 2
}

m5u_main() {
  local real_home=${HOME:-} only="m5tb,served,launchd" rc r
  M5TB_MODE=full
  while [ $# -gt 0 ]; do
    case "$1" in
      --list)
        m5u_steps
        return 0
        ;;
      --m5tb-self-test) M5TB_MODE=self-test ;;
      --only)
        [ -n "${2:-}" ] || m5u_usage
        only=$2
        shift
        ;;
      *) m5u_usage ;;
    esac
    shift
  done
  for r in $(printf '%s' "$only" | tr ',' ' '); do
    case "$r" in m5tb | served | launchd) ;; *) m5u_die "unknown round $r (m5tb, served, launchd)" ;; esac
  done
  case "$real_home" in /?*) ;; *) m5u_die "HOME must be an absolute path other than / ($real_home)" ;; esac
  [ "$(uname -s)/$(uname -m)" = Darwin/arm64 ] || m5u_die "this run needs macOS arm64 (the one published target)"

  P=${M5U_PORT:-8811}
  P_M5TB=${M5TB_PORT:-8812}
  is_test_port "$P" || m5u_die "M5U_PORT $P is not a test port (8790-8899)"
  is_test_port "$P_M5TB" || m5u_die "M5TB_PORT $P_M5TB is not a test port (8790-8899)"
  [ "$P" != "$P_M5TB" ] || m5u_die "M5U_PORT and M5TB_PORT must differ"
  [ -x "$PY" ] || m5u_die "no $PY"
  [ -x "$RCM" ] || m5u_die "no $RCM — make the worktree's .venv first"
  port_free "$P" || m5u_die "port $P is in use (or could not be checked)"
  case ",$only," in
    *,m5tb,*) port_free "$P_M5TB" || m5u_die "port $P_M5TB is in use (or could not be checked)" ;;
  esac

  RID=$("$PY" -I -c 'import secrets; print(secrets.token_hex(4))')
  B="$real_home/.local/share/$M5U_DIR_NAME/live-$RID"
  is_m5u_base "$B" "$real_home" || m5u_die "base $B is not ~/.local/share/$M5U_DIR_NAME/<name>"
  [ ! -e "$B" ] || m5u_die "$B exists — pick a new name"
  if is_inside "$B" /tmp || is_inside "$B" /private/tmp; then m5u_die "base $B is under /tmp"; fi
  mkdir -p "$(dirname "$B")"
  mkdir "$B" || m5u_die "cannot create $B"
  REAL_HOME=$real_home
  OUT="$B/out"
  SRC="$B/src"
  H="$B/bin/m5tb_helper.py"
  MARKS="$B/marks" # m5tb 의 정리(reap_marks)가 읽는다 — 이 판의 프리셋은 표지를 쓰지 않는다
  mkdir -p "$OUT" "$B/home" "$B/xdg/config" "$B/xdg/data" "$B/xdg/state" "$B/xdg/cache" "$B/bin" "$B/run" \
    "$SRC" "$MARKS"
  (umask 077 && mkdir -p "$B/tok")
  : >"$OUT/summary.txt"
  FAILS=0
  LAUNCHERS=()
  WORKER_PIDS=()
  LABEL=""
  write_helper "$B/bin"
  export M5TB_ROOT
  trap m5u_cleanup EXIT
  trap 'exit 130' INT TERM
  log "base <HOME>${B#"$REAL_HOME"} · port $P (m5tb $P_M5TB) · rounds $only · m5tb $M5TB_MODE"

  run_build
  case ",$only," in *,m5tb,*) run_m5tb ;; esac

  # 이 판의 서버 · 워커 · launchd 워커는 시험 HOME · XDG 로 돈다
  isolate_env "$B"
  cd "$B/home"
  env | grep -E '^(RCM_|XDG_|HOME=)' | sed "s|$REAL_HOME|<HOME>|g" | sort >"$OUT/env.txt" || true
  (cd "$SRC" && git init -q -b main && echo m5u >README &&
    git -c user.name=acceptance -c user.email=acceptance@example.invalid add README &&
    git -c user.name=acceptance -c user.email=acceptance@example.invalid commit -qm init) ||
    m5u_die "git repo failed"
  case ",$only," in *,served,*) run_served ;; esac
  case ",$only," in *,launchd,*) run_launchd ;; esac
  fill_missing "$only"

  m5u_cleanup
  trap - EXIT
  (cd "$OUT" && find . -type f ! -name sha256.txt | sed 's|^\./||' | sort | while IFS= read -r f; do
    shasum -a 256 "$f"
  done) >"$OUT/sha256.txt" || true
  rc=$(summary_rc "$OUT/summary.txt")
  log "done · $FAILS failed · exit $rc · results in <HOME>${OUT#"$REAL_HOME"}"
  return "$rc"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  m5u_main "$@"
fi
