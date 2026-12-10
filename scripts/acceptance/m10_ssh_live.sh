#!/usr/bin/env bash
# M10 PR2 실기 — docs/m10-workplan.md §7.1 의 LV66 · LV67 · LV68. 시험 서버 · 높은 포트의 시험 sshd ·
# 짝지은 워커를 HOME 샌드박스 안에서 띄워 `ssh -F <data_dir>/ssh/config rcm-<기기> true` 가 되는지 본다.
# pytest 가 부르지 않는다.
#
#   bash scripts/acceptance/m10_ssh_live.sh --list         # 판정 표(ID → 확인하는 것)
#   bash scripts/acceptance/m10_ssh_live.sh --check-only   # 운영 거절 검사만(아무것도 띄우지 않는다)
#   M10_PORT=8861 M10_SSHD_PORT=2261 bash scripts/acceptance/m10_ssh_live.sh
#   M10_NAME=<새 이름> bash scripts/acceptance/m10_ssh_live.sh   # 시험 폴더 ~/.local/share/rcm-devtest-m10ssh-<이름>
#
# 운영이면 거절한다(LV135): 시작할 때 tools/guard_production.find_production().known 이 참이면
# 아무것도 하지 않고 종료 2 로 끝난다. 운영 빌드 머신(이 레포의 서비스가 도는 컴퓨터)에서는 이
# 하네스를 돌리지 않는다 — 운영 sshd · ~/.ssh · 8787 을 건드릴 수 있어서다. 다른 컴퓨터(깨끗한 시험
# 머신)에서만 돈다.
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv/bin/rcm 만 쓴다. 시험 폴더는 새로 만든다(있으면 멈춘다). 어떤 폴더도 지우지
#     않는다. 시험 sshd 는 높은 포트(2200~2299)이고 호스트 키 · authorized_keys · pid 파일이 모두 시험
#     폴더 안이다. 진짜 ~/.ssh · /etc/ssh 는 읽지도 쓰지도 않는다.
#   - 신호는 이 하네스가 띄운 자식에게만, 띄울 때 적은 pid 로 보낸다. 이름으로 찾지 않는다.
#   - 비밀(코드 · 토큰 · pair_secret · 비밀키)은 찍지 않는다. out/ 에는 판정과 고정 문장만 쓴다.
#
# 판정 줄(out/summary.txt): PASS · FAIL · UNKNOWN(모르면 PASS 가 아니다). 종료 코드: FAIL 하나라도 1,
# 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.
set -euo pipefail

M10_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
RCM="$M10_ROOT/.venv/bin/rcm"
PY=${M10_PY:-$M10_ROOT/.venv/bin/python}
PORT_LO=8790
PORT_HI=8899
SSHD_LO=2200
SSHD_HI=2299
WNAME="m10-build-01"

die() {
  echo "m10_ssh_live: $*" >&2
  exit 2
}

steps_table() {
  cat <<'EOF'
LV66|시험 서버 · 높은 포트 시험 sshd · 워커 설정 ssh_port · ssh_authorized_keys 로 짝지은 워커 → ssh -F <data_dir>/ssh/config -o BatchMode=yes rcm-<기기> true 가 종료 0
LV67|같은 주소 · 포트에서 다른 호스트 키의 시험 sshd → 같은 ssh 가 종료 255 · stderr 에 Host key verification failed
LV68|LV66 뒤 키 사본을 밖에 두고 M5z 로 기기를 지운다 → keys/<기기> 와 managed 묶음이 없고 워커가 401 로 끝난 뒤 사본 키는 Permission denied
EOF
}

in_range() { # in_range <값> <하한> <상한>
  case "${1:-}" in "" | *[!0-9]*) return 1 ;; esac
  [ "${#1}" -le 5 ] || return 1
  [ "$1" -ge "$2" ] && [ "$1" -le "$3" ]
}

is_production() { # 운영 설치를 찾으면 0 — 진짜 판정은 가드 훅과 같은 함수다
  "$PY" -c '
import sys
sys.path.insert(0, sys.argv[1] + "/tools")
import guard_production
sys.exit(0 if guard_production.find_production().known else 1)
' "$M10_ROOT"
}

refuse_production() {
  if is_production; then
    die "this is a production build machine (an rcm service install was found) — refusing; run this on a clean test machine"
  fi
}

main() {
  case "${1:-}" in
    --list)
      steps_table
      return 0
      ;;
    --check-only)
      refuse_production
      echo "m10_ssh_live: not a production machine — nothing was started"
      return 0
      ;;
    "") ;;
    *) die "unknown argument: $1" ;;
  esac
  refuse_production

  local port=${M10_PORT:-8861} sshd_port=${M10_SSHD_PORT:-2261} name=${M10_NAME:-$(date +%s)}
  in_range "$port" "$PORT_LO" "$PORT_HI" || die "M10_PORT must be $PORT_LO..$PORT_HI"
  in_range "$sshd_port" "$SSHD_LO" "$SSHD_HI" || die "M10_SSHD_PORT must be $SSHD_LO..$SSHD_HI"
  local sshd_bin
  sshd_bin=$(command -v sshd || true)
  [ -n "$sshd_bin" ] || sshd_bin=/usr/sbin/sshd
  [ -x "$sshd_bin" ] || die "no sshd binary — LV66 LV67 LV68 are UNKNOWN here"

  local base="$HOME/.local/share/rcm-devtest-m10ssh-$name"
  case "$base" in /tmp/* | /private/tmp/*) die "the test folder must not be under /tmp" ;; esac
  [ ! -e "$base" ] || die "$base exists — pick another M10_NAME"
  mkdir -p "$(dirname "$base")"
  mkdir "$base"
  local home="$base/home" data="$base/srv" wdata="$base/worker" out="$base/out" run="$base/run"
  mkdir "$home" "$data" "$wdata" "$out" "$run"
  mkdir -m 700 "$home/.ssh" "$base/sshd"
  : >"$out/summary.txt"

  # 시험 sshd 둘 — 호스트 키가 다르다. 하나가 먼저, 둘째는 LV67 에서 같은 포트로 갈아 끼운다
  ssh-keygen -q -t ed25519 -N "" -C "" -f "$base/sshd/host-a"
  ssh-keygen -q -t ed25519 -N "" -C "" -f "$base/sshd/host-b"
  local akeys="$base/sshd/authorized_keys"
  : >"$akeys"
  chmod 600 "$akeys"
  local user
  user=$(id -un)
  for tag in a b; do
    cat >"$base/sshd/sshd_config_$tag" <<EOF
Port $sshd_port
ListenAddress 127.0.0.1
HostKey $base/sshd/host-$tag
PidFile $base/sshd/pid-$tag
AuthorizedKeysFile $akeys
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
UsePAM no
StrictModes no
EOF
  done

  local pids=()
  cleanup() {
    local p
    for p in "${pids[@]}"; do
      kill "$p" 2>/dev/null || true
    done
  }
  trap cleanup EXIT

  "$sshd_bin" -D -e -f "$base/sshd/sshd_config_a" >"$run/sshd-a.log" 2>&1 &
  pids+=("$!")

  cat >"$data/server.toml" <<EOF
[server]
bind = "127.0.0.1"
port = $port
data_dir = "$data"
advertise = false
public_url = "http://127.0.0.1:$port"
lanes = 0
EOF
  HOME="$home" "$RCM" serve --config "$data/server.toml" >"$run/serve.log" 2>&1 &
  pids+=("$!")

  local i
  for i in $(seq 1 50); do
    if curl -fsS "http://127.0.0.1:$port/api/health" >/dev/null 2>&1; then break; fi
    sleep 0.2
  done

  # 짝짓기: 관리자 토큰 → rcm pair --worker 화면의 코드 → rcm setup --role worker --pair
  local admin
  admin=$(HOME="$home" "$RCM" token add m10-admin --admin --config "$data/server.toml" | tail -n 1)
  umask 077
  printf '%s\n' "$admin" >"$run/admin.token"
  HOME="$home" "$RCM" pair --worker --name "$WNAME" --config "$data/server.toml" >"$run/pair.screen" 2>&1 &
  pids+=("$!")
  local code=""
  for i in $(seq 1 50); do
    code=$(sed -n 's/^pairing code: \([A-Z2-7-]*\)$/\1/p' "$run/pair.screen" | tr -d '-' || true)
    [ -z "$code" ] || break
    sleep 0.2
  done
  [ -n "$code" ] || die "no pairing code on the pair screen"
  printf '%s\n' "$code" | HOME="$home" "$RCM" setup --role worker --pair \
    --server "http://127.0.0.1:$port" --config "$wdata/worker.toml" --data-dir "$wdata" \
    >"$run/setup.log" 2>&1 || die "worker setup failed (see $run/setup.log)"
  {
    echo "ssh_port = $sshd_port"
    echo "ssh_authorized_keys = \"$akeys\""
  } >>"$wdata/worker.toml"
  HOME="$home" "$RCM" worker --config "$wdata/worker.toml" >"$run/worker.log" 2>&1 &
  local wpid=$!
  pids+=("$wpid")

  local cfg="$data/ssh/config"
  for i in $(seq 1 100); do
    [ -f "$cfg" ] && break
    sleep 0.2
  done

  local rc=0 fail=0 unknown=0
  if [ -f "$cfg" ]; then
    if ssh -F "$cfg" -o BatchMode=yes -o ConnectTimeout=5 "rcm-$WNAME" true >"$out/lv66.out" 2>&1; then
      echo "LV66 PASS" >>"$out/summary.txt"
    else
      echo "LV66 FAIL ssh exited non-zero" >>"$out/summary.txt"
      fail=1
    fi
  else
    echo "LV66 UNKNOWN no managed config appeared (see $run/worker.log)" >>"$out/summary.txt"
    unknown=1
  fi

  # LV68 의 키 사본 — 샌드박스 밖이 아니라 시험 폴더의 다른 줄에 둔다(지우는 것은 이 하네스가 아니다)
  [ -f "$data/ssh/keys/$WNAME" ] && cp "$data/ssh/keys/$WNAME" "$run/key-copy" && chmod 600 "$run/key-copy"

  # LV67 — 같은 포트에서 호스트 키만 다른 sshd 로 갈아 끼운다
  kill "${pids[2]}" 2>/dev/null || true
  wait "${pids[2]}" 2>/dev/null || true
  "$sshd_bin" -D -e -f "$base/sshd/sshd_config_b" >"$run/sshd-b.log" 2>&1 &
  pids+=("$!")
  sleep 1
  if [ -f "$cfg" ]; then
    rc=0
    ssh -F "$cfg" -o BatchMode=yes -o ConnectTimeout=5 "rcm-$WNAME" true >"$out/lv67.out" 2>&1 || rc=$?
    if [ "$rc" -eq 255 ] && grep -q 'Host key verification failed' "$out/lv67.out"; then
      echo "LV67 PASS" >>"$out/summary.txt"
    else
      echo "LV67 FAIL exit $rc" >>"$out/summary.txt"
      fail=1
    fi
  else
    echo "LV67 UNKNOWN no managed config" >>"$out/summary.txt"
    unknown=1
  fi

  # LV68 — 관리자가 기기를 지운다(M5z) → 첫 차례 뒤 키와 묶음이 없다 → 워커가 끝난 뒤 사본 키는 거절된다
  if [ -f "$run/key-copy" ]; then
    curl -fsS -X POST -H "Authorization: Bearer $(cat "$run/admin.token")" \
      -H 'Content-Type: application/json' -d "{\"name\":\"$WNAME\"}" \
      "http://127.0.0.1:$port/api/devices/remove" >"$out/lv68-remove.json" 2>&1 || true
    for i in $(seq 1 100); do
      [ ! -f "$data/ssh/keys/$WNAME" ] && break
      sleep 0.2
    done
    wait "$wpid" 2>/dev/null || true
    rc=0
    ssh -i "$run/key-copy" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no \
      -o UserKnownHostsFile=/dev/null -p "$sshd_port" "$user@127.0.0.1" true >"$out/lv68.out" 2>&1 || rc=$?
    if [ ! -f "$data/ssh/keys/$WNAME" ] && grep -q 'Permission denied' "$out/lv68.out"; then
      echo "LV68 PASS" >>"$out/summary.txt"
    else
      echo "LV68 FAIL exit $rc" >>"$out/summary.txt"
      fail=1
    fi
  else
    echo "LV68 UNKNOWN no key copy" >>"$out/summary.txt"
    unknown=1
  fi

  echo "m10_ssh_live: evidence in $base"
  cat "$out/summary.txt"
  if [ "$fail" -ne 0 ]; then return 1; fi
  if [ "$unknown" -ne 0 ]; then return 3; fi
  return 0
}

# source 되면 아무것도 하지 않는다 — 시험이 함수만 부른다
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
