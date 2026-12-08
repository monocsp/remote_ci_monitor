#!/usr/bin/env bash
# M10 PR4 실기 — docs/m10-workplan.md §7.1 의 LV115. 시험용 Mac(Remote Login 꺼짐)이나 Linux VM(sshd 없음)
# 에서 설치 줄을 실행하고 메인 화면에서 승인한 **뒤에**, 메인 계정에서 그 기기로 키 로그인이 되고
# 비밀번호 로그인은 거절되는지 본다. pytest 가 부르지 않는다.
#
# 이 스크립트는 sudo · sshd · 서비스 관리자 · 방화벽을 부르지 않는다. 설치 줄을 실행하는 것(관리자 암호를
# 한 번 치는 일)과 메인 화면에서 승인하는 일은 사람이 시험용 기계에서 한다. 이 스크립트는 그 뒤의
# 결과만 읽는다: 메인이 만든 `<data_dir>/ssh/config` 로 `ssh` 를 두 번 부른다.
#
#   bash scripts/acceptance/m10_sshd_live.sh --list         # 판정 표(ID → 확인하는 것)
#   bash scripts/acceptance/m10_sshd_live.sh --check-only   # 운영 거절 검사만(아무것도 하지 않는다)
#   M10_SSH_CONFIG=<data_dir>/ssh/config M10_DEVICE=<기기 이름> \
#     bash scripts/acceptance/m10_sshd_live.sh
#
# 운영이면 거절한다(LV136): 시작할 때 tools/guard_production.find_production().known 이 참이면
# 아무것도 하지 않고 종료 2 로 끝난다. 운영 빌드 머신(이 레포의 서비스가 도는 컴퓨터)에서는 돌리지
# 않는다 — 운영 sshd · ~/.ssh 를 건드릴 수 있어서다. 시험용 Mac · Linux VM 에서만 돈다.
#
# 판정 줄: PASS · FAIL · UNKNOWN(모르면 PASS 가 아니다). 종료 코드: FAIL 하나라도 1, 시작 전 검사에서
# 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0. 비밀(키 · 토큰)은 찍지 않는다.
set -euo pipefail

M10_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PY=${M10_PY:-$M10_ROOT/.venv/bin/python}

die() {
  echo "m10_sshd_live: $*" >&2
  exit 2
}

steps_table() {
  cat <<'EOF'
LV115|설치 줄 실행 · 메인 승인 뒤 메인 계정에서 ssh -F <data_dir>/ssh/config -o BatchMode=yes rcm-<기기> true 가 종료 0, 같은 기기로 비밀번호 로그인은 거절
EOF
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

safe_word() { # 기기 이름 · 경로에 쓸 수 없는 글자가 있으면 거절한다
  case "${1:-}" in "" | *[!A-Za-z0-9._/-]*) return 1 ;; esac
}

main() {
  case "${1:-}" in
    --list)
      steps_table
      return 0
      ;;
    --check-only)
      refuse_production
      echo "m10_sshd_live: not a production machine — nothing was started"
      return 0
      ;;
    "") ;;
    *) die "unknown argument: $1" ;;
  esac
  refuse_production

  local cfg=${M10_SSH_CONFIG:-} name=${M10_DEVICE:-}
  safe_word "$cfg" || die "M10_SSH_CONFIG must be the path of <data_dir>/ssh/config (letters, digits, . _ / - only)"
  safe_word "$name" || die "M10_DEVICE must be the device name (letters, digits, . _ - only)"
  [ -f "$cfg" ] || die "$cfg does not exist — approve the device on the main screen first"

  local out
  out=$(mktemp -d "${TMPDIR:-/var/tmp}/m10-sshd-live.XXXXXX")
  local fail=0 unknown=0 rc=0
  : >"$out/summary.txt"

  # (1) 키 로그인 — 설치가 sshd 를 켜고 메인의 키를 받게 했다
  rc=0
  ssh -F "$cfg" -o BatchMode=yes -o ConnectTimeout=8 "rcm-$name" true >"$out/key.out" 2>&1 || rc=$?
  if [ "$rc" -eq 0 ]; then
    echo "LV115 key login PASS" >>"$out/summary.txt"
  elif [ "$rc" -eq 255 ]; then
    echo "LV115 key login UNKNOWN ssh could not connect (exit 255) — is sshd up and reachable?" >>"$out/summary.txt"
    unknown=1
  else
    echo "LV115 key login FAIL exit $rc" >>"$out/summary.txt"
    fail=1
  fi

  # (2) 비밀번호 로그인은 거절 — 키로만 받는다. 종료 255 와 Permission denied 가 함께여야 거절이다
  rc=0
  ssh -F "$cfg" -o BatchMode=yes -o ConnectTimeout=8 -o PubkeyAuthentication=no \
    -o PreferredAuthentications=password "rcm-$name" true >"$out/password.out" 2>&1 || rc=$?
  if [ "$rc" -eq 0 ]; then
    echo "LV115 password login FAIL the password login was accepted" >>"$out/summary.txt"
    fail=1
  elif [ "$rc" -eq 255 ] && grep -q 'Permission denied' "$out/password.out"; then
    echo "LV115 password login PASS refused" >>"$out/summary.txt"
  else
    echo "LV115 password login UNKNOWN exit $rc without Permission denied" >>"$out/summary.txt"
    unknown=1
  fi

  echo "m10_sshd_live: evidence in $out"
  cat "$out/summary.txt"
  if [ "$fail" -ne 0 ]; then return 1; fi
  if [ "$unknown" -ne 0 ]; then return 3; fi
  return 0
}

# source 되면 아무것도 하지 않는다 — 시험이 함수만 부른다
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
