#!/bin/bash
# rcm 레포의 CI — GitHub Actions 대신 맥미니에서 돈다(2026-11-20 오너 결정: GitHub 은 머지 버튼만).
# git_ref 워크스페이스(PR 브랜치의 커밋)에서 ci.yml 이 하던 검사를 그대로 돌리고,
# 끝에 GitHub 커밋 상태 `rcm/ci` 를 올린다 — 룰셋의 필수 체크가 이것만 본다.
# 이 파일이 정본이고 빌드 머신은 설치한 사본을 돌린다 — 여기서 고쳐도 다시 설치하기 전에는 바뀌지 않는다.
#
# 이미 검사한 파일은 다시 검사하지 않는다(2026-12-03 오너 결정). deps 뒤에 origin/dev 의 tools/ci_plan.py 에 묻고
#   reuse  초록이던 조상과 파일이 같다            → secrets 만
#   docs   초록이던 조상에서 문서만 바뀌었다      → mutcheck 없이, pytest 는 문서 시험만
#   full   그 밖의 전부, 그리고 모르는 것 전부    → 모든 단계
# 사람이 전부 돌리고 싶으면 프리셋 입력 plan=full(RCM_INPUT_PLAN)이나 RCM_CI_PLAN=full.
#
# 변이 시험은 rcm/ci 에서 PR 이 바꾼 파일에 걸린 것만 돈다(2026-12-10 오너 결정: 1.0.0 묶음 뒤 전부 돌리면
# mutcheck 만 60분을 넘어 90분 제한에 걸렸다). 프리셋 입력 mutcheck(RCM_INPUT_MUTCHECK)이나 RCM_CI_MUTCHECK 가 고른다.
#   changed (기본, 모르는 값도) full 판에서 origin/dev 와의 merge base 이후 바뀐 파일에 걸린 변이만 돌린다.
#           merge base 를 못 구하면 전부 돈다
#   off     rcm/ci 에 mutcheck 를 넣지 않는다
#   on      full 판에 변이 전부를 넣는다
#   only    venv · deps · 변이 전부만 돌리고 결과를 rcm/mutcheck 상태로 올린다 — rcm/ci 는 건드리지 않는다
#
# Rust 시험(cargo test · rcmw 를 부리는 pytest)은 Rust 가 바뀐 판에서만 돈다(2026-12-15 오너 결정: CI 가 너무 많다).
# 계획이 「가까운 조상 뒤로 코드가 바뀌었다」인 full 판에서 origin/dev 와의 merge base 이후 바뀐 파일이
# RUST_PATHS(아래 한 곳, src/ 전부 포함)에 하나도 안 걸리면 건너뛴다. 모르면 돈다 — full 의 까닭이 그것이 아니거나
# (초록 조상의 만료 · 없음 · 도구의 「모름」), merge base 나 바뀐 파일을 못 읽었거나, 이 커밋이 dev 에 이미 있거나,
# 사람이 전부 돌리라고 했거나(plan=full · RCM_CI_PLAN · RCM_CI_RUST=on), dev 끝에서 7일 안에 Rust 시험까지 돈
# 전체 실행을 못 읽었을 때다. 건너뛴 상태는 그 전체 실행의 시각을 `rust last` 로 물려받아 7일 시계를 새로 세지
# 못한다. 건너뛰어도 RCM_REQUIRE_RUST=1 은 그대로다 — cargo 없는 머신이 Rust 가 필요한 판에서 초록이 되지 못한다.
#
# 실패한 시험은 한 번만 다시 돈다: pytest 가 1 로 끝났고(수집 오류는 보통 2 이상이고, xdist 에서 1 이면 `::` 없는 노드로 거른다) 실패한 시험이
# RCM_CI_RERUN_MAX(기본 5)개 이하일 때, 그 시험만 `--lf` 로 다시 돌려 초록이면 초록이다. 상태 설명에
# `reran N flaky: 이름` 이 남아 흔들리는 시험이 보인다. 다시 돌아도 빨가면 빨갛다. 첫 실행에서 tests/conftest.py 의
# 세션 가드(slow 표식 없는 느린 시험 · 쓸모없는 doc_readers 줄)가 어긴 것이 있으면 다시 돌지 않는다.
#
# 두 기기가 이 파일을 돌린다(M16 · 결정 753): 빌드 머신(맥미니)과 Linux 워커. 이 파일이 둘의 정본이다.
#   빌드 머신 길  uname 이 Linux 가 아니거나 RCM_CI_PYTHON 을 받았다 — 지금까지 하던 그대로다.
#   Linux 길      uname 이 Linux 이고 RCM_CI_PYTHON 이 비었다 — umask 022 · PATH 맨 앞 ~/.local/bin ·
#                 python3.11 · python3.14 를 PATH 에서 찾고 Chrome 을 찾아 RCM_CHROME 으로 내보낸다.
#   Linux 길은 단계마다 필요한 도구와 판을 먼저 본다. 모자라면 ::rcm::fail::tools 를 남기고 75 로 끝낸다
#   (상태는 failure 가 아니라 error · unavailable at tools). 75 는 코드가 아니라 기기의 문제라는 뜻이다.
#   75 로 끝나는 곳은 이 파일에 넷이다: 도구 검사, 토큰을 못 읽는 mutcheck=only 판, 마지막 상태를 못 올린 mutcheck=only 판, --preflight 에서 모자란 도구.
#   (HOME 이 없는 Linux 길도 도구 검사의 한 가지다 — 잡은 ::rcm::fail::tools 와 요약 `HOME`, --preflight 는 `HOME missing`.)
#   (설치된 사본이 없을 때 75 를 내는 것은 실행기 쪽이다.)
#   --preflight 는 잡 없이 이 기기를 점검한다: 도구마다 한 줄, 모두 있으면 0, 모자라면 75. 빌드 머신 길에서는
#   한 줄만 말하고 0 이다. 잡은 인자 없이 돌므로 --preflight 는 잡에 보이지 않는다.
#   빌드 머신 길이 전과 다른 것은 셋뿐이다: uname 을 한 번 부른다, --preflight 를 받는다, 토큰을 못 읽는
#   mutcheck=only 가 아무것도 올리지 않고 0 이 아니라 75 로 끝난다(마지막 상태를 못 올려도 같다 — 두 길 모두). 그 밖의 단계 · 상태 문구 · 실패 1 은 그대로다.
set -uo pipefail
# ── 어느 길인가(M16 · 결정 753) ──
# Linux 길은 uname 이 정확히 Linux 라고 답하고 RCM_CI_PYTHON 이 비었을 때만 탄다. uname 이 없거나 실패하면
# 빌드 머신 길이다 — 「Darwin 이 아니면 Linux」로 쓰지 않는다(모르면 지금까지 하던 대로).
UNAME_S=$(uname -s 2>/dev/null) || UNAME_S=""
PORTABLE=0
if [ "$UNAME_S" = Linux ] && [ -z "${RCM_CI_PYTHON:-}" ]; then PORTABLE=1; fi
# 사용자 폴더의 도구(uv 가 까는 python3.11 · node 따위)를 서비스의 PATH 앞에 둔다(결정 772). 이 줄은 파일에 한 번만 둔다
portable_path() { export PATH="$HOME/.local/bin:$PATH"; }

# ── 도구 검사(M16 · 결정 767) ── Linux 길에서만 부른다. 빠진 도구는 문자열 TOOLS_BAD 에 모은다(bash 3.2 는 빈 배열을
# set -u 로 펼치면 죽는다). 도구를 실행하는 것은 판을 묻는 한 번뿐이고 git · env · cargo · cc · Chrome 은 찾기만 한다.
VERSION_RE='([0-9]+)\.([0-9]+)\.([0-9]+)'
# 아래 한 줄은 tests/test_web_browser.py 의 CHROME_NAMES 와 같아야 한다(LC47 이 이 줄을 읽는다) — 줄 끝에 말을 달지 않는다
CHROME_NAMES=(google-chrome google-chrome-stable chromium chromium-browser)
TOOLS_BAD=""        # 요약에 댈 항목들, ", " 로 잇는다
TOOLS_DONE=" "      # 이미 통과해 로그 줄을 남긴 이름들
TOOL_MODE=run       # run | preflight
SMOKE_CMD=python3.14  # python3.14 검사가 묻는 명령(사람이 준 RCM_CI_SMOKE_PYTHON 이 있으면 그 값)
V1=0 V2=0 V3=0 TOOL_VERSION=""

find_chrome() {     # CHROME_NAMES 가운데 PATH 에서 처음 찾은 것의 경로. 없으면 1
  local n p
  for n in "${CHROME_NAMES[@]}"; do
    p=$(command -v "$n" 2>/dev/null) || continue
    [ -n "$p" ] && { printf '%s' "$p"; return 0; }
  done
  return 1
}

read_version() {    # "$@" = 판을 묻는 명령. 처음 나오는 숫자.숫자.숫자 를 V1 V2 V3 TOOL_VERSION 에 둔다. 못 읽으면 1
  local out
  out=$("$@" 2>&1 </dev/null) || return 1
  [[ $out =~ $VERSION_RE ]] || return 1
  V1=$((10#${BASH_REMATCH[1]})) V2=$((10#${BASH_REMATCH[2]})) V3=$((10#${BASH_REMATCH[3]}))
  TOOL_VERSION="$V1.$V2.$V3"
}

tool_version_ok() { # $1 = 이름 — 글자가 아니라 숫자로 견준다
  case "$1" in
    python3.11) [ "$V1" -eq 3 ] && [ "$V2" -eq 11 ] ;;
    python3.14) [ "$V1" -eq 3 ] && [ "$V2" -eq 14 ] ;;
    node)       [ "$V1" -eq 22 ] ;;
    gitleaks)   [ "$V1" -gt 8 ] || { [ "$V1" -eq 8 ] && [ "$V2" -ge 19 ]; } ;;
  esac
}

tool_ok() {         # $1 이름, $2 경로, $3 판(없으면 빈 글)
  if [ "$TOOL_MODE" = preflight ]; then
    echo "rcm-ci preflight: $1 ok $2${3:+ $3}"
  else
    case "$TOOLS_DONE" in *" $1 "*) ;; *) echo "rcm-ci: $1 from PATH: $2${3:+ ($3)}"; TOOLS_DONE="$TOOLS_DONE$1 " ;; esac
  fi
  return 0
}

tool_bad() {        # $1 이름, $2 요약 항목, $3 preflight 줄의 꼬리(앞 공백 포함, 없으면 빈 글)
  TOOLS_BAD="$TOOLS_BAD${TOOLS_BAD:+, }$2"
  if [ "$TOOL_MODE" = preflight ]; then echo "rcm-ci preflight: $1 missing$3"; fi
  return 0
}

check_tool() {      # $1 = python3.11 | python3.14 | node | gitleaks | git | env | cargo | cc | chrome
  local name=$1 cmd=$1 path want=""
  if [ "$name" = chrome ]; then
    if path=$(find_chrome); then
      export RCM_CHROME="$path"
      tool_ok chrome "$path" ""
    else
      tool_bad chrome chrome ""
    fi
    return 0
  fi
  [ "$name" = python3.14 ] && cmd=$SMOKE_CMD
  path=$(command -v "$cmd" 2>/dev/null) || path=""
  if [ -z "$path" ]; then tool_bad "$name" "$name" ""; return 0; fi
  case "$name" in
    git|cargo|cc) tool_ok "$name" "$path" ""; return 0 ;;
    env)
      # 이름이 아니라 같은 파일인지 본다 — 시스템의 env 를 uv 같은 것이 가린 PATH 를 잡는다
      if [ "$path" -ef /usr/bin/env ] || [ "$path" -ef /bin/env ]; then
        tool_ok env "$path" ""
      else
        tool_bad env env " $path (needs /usr/bin/env or /bin/env)"
      fi
      return 0 ;;
    python3.11) want=3.11.x; read_version "$path" -I -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' ;;
    python3.14) want=3.14.x; read_version "$path" -I -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' ;;
    node)       want=22.x;   read_version "$path" --version ;;
    gitleaks)   want=8.19+;  read_version "$path" version ;;
  esac
  if [ $? -ne 0 ]; then    # esac 바로 뒤여야 한다 — 위 read_version 의 상태다
    tool_bad "$name" "$name version unreadable (needs $want)" " $path version unreadable (needs $want)"
  elif ! tool_version_ok "$name"; then
    tool_bad "$name" "$name $TOOL_VERSION (needs $want)" " $path $TOOL_VERSION (needs $want)"
  else
    tool_ok "$name" "$path" "$TOOL_VERSION"
  fi
  return 0
}

need_tools() { local name; for name; do check_tool "$name"; done; }   # 인자 없이 부르지 않는다

tools_gate() {      # 빠진 것이 있으면 여기서 75 로 끝난다(결정 767). post 는 아래에서 정의되지만 부를 때는 이미 있다
  [ -n "$TOOLS_BAD" ] || return 0
  echo "::rcm::fail::tools"
  echo "::rcm::summary::cannot run rcm-ci here: $TOOLS_BAD"
  post error "rcm job ${RCM_JOB_ID:-?} unavailable at tools"
  exit 75
}

# ── 설치 점검(--preflight) ── 잡 없이 이 기기가 Linux 길을 돌릴 수 있는지만 본다. git 도 gh 도 부르지 않고
# 임시 폴더도 만들지 않으며 체크아웃 밖에서 돈다. 빌드 머신 길에서는 할 것이 없다.
if [ "${1:-}" = --preflight ]; then
  if [ "$UNAME_S" != Linux ]; then echo "rcm-ci preflight: build machine path: nothing to check here"; exit 0; fi
  # HOME 이 없으면 ~/.local/bin 을 둘 수 없다 — set -u 가 스크립트를 1 로 죽이게 두지 않고 75 로 말한다
  if [ -z "${HOME:-}" ]; then echo "rcm-ci preflight: HOME missing"; exit 75; fi
  TOOL_MODE=preflight
  SMOKE_CMD=${RCM_CI_SMOKE_PYTHON:-python3.14}   # 잡이 묻는 것과 같은 명령(아래 SMOKE_PY)
  portable_path
  if [ -x "$HOME/.cargo/bin/cargo" ]; then PATH="$HOME/.cargo/bin:$PATH"; fi
  need_tools python3.11 git gitleaks env node python3.14 cargo cc chrome
  [ -z "$TOOLS_BAD" ] || exit 75
  exit 0
fi
# 잡도 같다: Linux 길은 HOME 이 없으면 PATH 를 못 만든다. 상태를 올릴 길(git · gh)도 그 앞이라 요약만 남기고 75 로 끝낸다
if [ "$PORTABLE" = 1 ] && [ -z "${HOME:-}" ]; then
  echo "::rcm::fail::tools"
  echo "::rcm::summary::cannot run rcm-ci here: HOME"
  exit 75
fi
REPO_SLUG="monocsp/remote_ci_monitor"
CONTEXT="rcm/ci"
MUTCHECK_MODE="${RCM_CI_MUTCHECK:-${RCM_INPUT_MUTCHECK:-changed}}"
case "$MUTCHECK_MODE" in off|on|only) ;; *) MUTCHECK_MODE=changed ;; esac
if [ "$MUTCHECK_MODE" = only ]; then CONTEXT="rcm/mutcheck"; fi
SHA=$(git rev-parse HEAD)
# 두 인터프리터는 시험(tests/test_rcm_ci_script.py)이 대역으로 바꿀 수 있게 변수로 둔다
PY="${RCM_CI_PYTHON:-/opt/homebrew/bin/python3.11}"
SMOKE_PY="${RCM_CI_SMOKE_PYTHON:-/opt/homebrew/bin/python3.14}"
# Linux 길: 인터프리터는 PATH 에서 이름으로 찾는다. 파일 권한은 022(결정 755) — Linux 길에만 건다
if [ "$PORTABLE" = 1 ]; then
  umask 022
  portable_path
  PY=python3.11
  if [ -z "${RCM_CI_SMOKE_PYTHON:-}" ]; then SMOKE_PY=python3.14; fi
  SMOKE_CMD=$SMOKE_PY
fi
# 잡마다 자기 임시 폴더 — 같은 맥미니의 다른 시험(세션 · 에이전트)과 /tmp 를 나눠 쓰다 부딪히지 않게.
# 경로는 짧게 둔다(유닉스 소켓 경로 길이 제한)
export TMPDIR=$(mktemp -d /tmp/rcmci.XXXXXX)
trap 'rm -rf "$TMPDIR"' EXIT
# M5u(결정 369 · 오너 Q7 (a), 2026-11-29): Rust 워커 바이너리의 cargo 시험이 머지 조건이다.
# rustup 은 ~/.cargo 에 있고 셸 설정은 건드리지 않았으므로 PATH 를 여기서 앞에 붙인다.
# RCM_REQUIRE_RUST=1 이면 cargo 가 없을 때 Rust 시험이 건너뛰지 않고 수집 오류가 된다(fail-open 금지).
# 그래서 cargo 가 있든 없든 켠다 — cargo 가 있을 때만 켜면 cargo 가 사라진 머신이 조용히 초록이 된다.
# CARGO_TARGET_DIR 는 두지 않는다 — 잡 작업 공간의 rust/target 을 쓴다. 데운 공유 폴더는 lanes=2 로 겹친 두 잡이
# 서로의 release/rcmw 를 바꿔 끼웠다(2026-11-29 #4446, 빈 폴더 빌드는 5초 남짓이라 얻는 것이 없다).
if [ -x "$HOME/.cargo/bin/cargo" ]; then
  export PATH="$HOME/.cargo/bin:$PATH"
  unset CARGO_TARGET_DIR
fi
export RCM_REQUIRE_RUST=1
# 건너뛰라는 말은 이 스크립트가 아래에서 판정한 뒤에만 켠다 — 잡 환경에 있던 값에 기대지 않는다
unset RCM_SKIP_RUST
# Rust 시험이 기대는 파일. 하나라도 바뀌었으면 Rust 시험이 돈다. 이 목록의 정본은 여기 한 곳이다
# (tests/test_rcm_ci_script.py 가 레포를 읽어 모자라지 않은지 본다).
#   src/ 전부(Rust 종단 시험은 진짜 서버를 띄워 rcmw 를 붙이므로 서버 · 저장소 · 따라가기의 어느 변경이든
#   프로토콜을 깰 수 있다 — 2026-12-15 오너 결정: 모르면 돈다) · rust/ 전부 · cargo 시험이 읽는 벡터와 골든 ·
#   rust_tool 을 들여오는 시험과 그 도우미 · conftest(Rust 판 선택기와 요약).
#   그래서 건너뛰는 것은 문서 · 시험 · tools · scripts · CI 설정만 바뀐 판이다
RUST_PATHS=(
  'src'
  'src/*'
  'rust'
  'rust/*'
  'tests/vectors/*'
  'tests/golden/*'
  'tests/rust_tool.py'
  'tests/rust_pending.txt'
  'tests/pair_vectors.py'
  'tests/conftest.py'
  'tests/*rust*'
  'tests/test_e2e_worker_impl_m5u.py'
  'tests/test_logs_paths_m15.py'
  'tests/test_e2e_tree_cache_m11.py'
  'tests/test_mutcheck_cargo_slots.py'
  'tests/test_worker_owner_m13.py'
  'tests/test_worker_pair_golden_m13.py'
)
# 브랜치에 pytest-xdist 가 dev 의존성으로 들어 있으면(#240 부터) 병렬로, 아니면 직렬로 돈다.
# 캐시는 잡 임시 폴더에 둔다: 실패한 시험만 다시 돌리는 `--lf` 가 읽어야 하고, 작업 공간을 더럽히면 안 된다
PYTEST_CACHE="$TMPDIR/pytest-cache"
# tests/conftest.py 의 세션 가드(느린데 slow 표식이 없는 시험 · 쓸모없는 doc_readers 줄)는 시험이 다 초록일 때만
# 종료 코드를 바꾼다. 첫 실행이 시험 하나로 빨가면 가드가 말을 못 하고, 다시 돈 실행은 그 시험만 봐서 가드를
# 못 본다. 그래서 첫 실행에서 가드가 어긴 것을 이 파일에 적게 하고, 있으면 다시 돌려 초록으로 만들지 않는다.
# 가드가 다 판정하고 빠짐없이 적은 뒤 끝 표식 줄을 남기므로, 그 줄이 없으면(가드를 모르는 옛 conftest · 쓰기 실패)
# 가드가 괜찮은지 모르는 것이라 역시 다시 돌지 않는다(안 닫히는 쪽이 아니라 닫히는 쪽).
GUARD_FILE="$TMPDIR/guard-violations"
GUARD_DONE="rcm-guard-done"
PYTEST_ARGS="${RCM_CI_PYTEST_ARGS:--q}"
# 첫 판만 pytest 가 가장 느린 40개(2초 이상)를 끝에 표로 찍는다 — setup · teardown 단계도 센다. 잡 로그에만 남고
# 상태 · 요약은 그대로다. 다시 도는 판에는 주지 않는다(실패 출력을 덮는다)
PYTEST_SLOWEST="--durations=40 --durations-min=2.0"
# 다시 돌 수 있는 실패의 상한 — 이보다 많이 빨가면 흔들리는 시험이 아니라 진짜 깨진 것이다
RERUN_MAX="${RCM_CI_RERUN_MAX:-5}"
case "$RERUN_MAX" in ""|*[!0-9]*) RERUN_MAX=5 ;; esac
# 짧은 판의 성공을 올린 뒤 상태를 다시 읽기까지 기다리는 초(settle)
SETTLE_SECONDS="${RCM_CI_SETTLE_SECONDS:-5}"
# 계획을 묻기 전에 dev 를 스스로 받는다(M7 결정 543) — 워커의 미러는 잡의 ref 하나만 받아 dev 가 없거나 옛것이다.
# 주소는 공개 저장소다(토큰 없이). 시한은 눈금 60번 × 1초다 — 시험이 두 값을 줄여 쓴다.
DEV_URL="${RCM_CI_DEV_URL:-https://github.com/$REPO_SLUG.git}"
DEV_FETCH_TICKS="${RCM_CI_DEV_FETCH_TICKS:-60}"
DEV_FETCH_TICK="${RCM_CI_DEV_FETCH_TICK:-1}"
case "$DEV_FETCH_TICKS" in ""|*[!0-9]*) DEV_FETCH_TICKS=60 ;; esac

# 빈 토큰은 못 읽은 것과 같다 — GH_TOKEN 이 비면 gh 가 지금 켜진 다른 로그인으로 올린다
token() { local tok; tok=$(gh auth token --user monocsp 2>/dev/null) && [ -n "$tok" ] && printf '%s' "$tok"; }

post() {  # $1 state, $2 description — 토큰은 출력하지 않는다
  # 시운전(M7 결정 530): rcm 이 같은 일을 다른 컴퓨터에서 다시 돌려 결과만 견준다. 그 판이 이 커밋의 상태를 올리면
  # 시운전이 머지 근거를 바꾸게 된다 — 아무것도 올리지 않는다. 종료 코드는 그대로다(견줄 결과다).
  if [ "${RCM_TRIAL:-}" = 1 ]; then echo "rcm-ci: RCM_TRIAL=1 시운전이라 상태를 올리지 않는다($1)"; return 0; fi
  # 마지막 올리기가 안 올라갔는지는 POST_LOST 로 남긴다 — 종료 코드는 여기서 바꾸지 않는다(mutcheck=only 만 읽는다)
  POST_LOST=0
  local tok; tok=$(token) || { POST_LOST=1; echo "rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다"; return 0; }
  GH_TOKEN="$tok" gh api -X POST "repos/$REPO_SLUG/statuses/$SHA" \
    -f state="$1" -f context="$CONTEXT" -f description="${2:0:139}" >/dev/null 2>&1 \
    || { POST_LOST=1; echo "rcm-ci: 상태 올리기 실패($1)"; }
}
POST_LOST=0

STEP=start
fail() { echo "::rcm::summary::FAIL at $STEP"; post failure "rcm job ${RCM_JOB_ID:-?} failed at $STEP"; exit 1; }
step() { STEP=$1; echo "== $STEP $(date +%H:%M:%S)"; shift; "$@" || fail; }

# ── 계획 ── 모르면 full 이다. PLAN 이 reuse · docs 가 되는 줄은 ask_plan 의 맨 끝 하나뿐이고,
# 그 앞의 어디서 돌아 나가도 full 이 남는다.
PLAN=full
FORCED=0   # 사람이 전부 돌리라고 했으면 1 — Rust 시험도 건너뛰지 않는다
RUST_SKIPPED=0
CODE_CHANGED=0   # 도구가 「가까운 조상 뒤로 코드가 바뀌었다」고 한 full 이면 1
CODE_CHANGED_RE='^[0-9a-f]{8} 뒤로 코드가 바뀌었다: '
RUST_LAST=""     # Rust 시험까지 돈 마지막 전체 실행의 시각(건너뛸 때만)
GREEN=""
SINCE=""
REASON=""
DOC_READERS=()
# docs 라는 말이 맞으려면 초록이던 커밋과 같아야 하는 자리
CODE_PATHS=(src rust tools scripts examples .github pyproject.toml tests/doc_readers.txt tests/conftest.py)

# 공개 저장소에서 dev 를 refs/remotes/origin/dev 로 받는다. 못 받으면 1 이다 — 그때는 미러에 있는 것을 쓰고, 그것도
# 없으면 계획은 full 이다(전체는 늘 안전한 쪽). 시한에는 `timeout` 명령을 쓰지 않는다: 옛 macOS 에는 그 명령이 없다(F71).
# git 을 백그라운드로 띄우고 눈금마다 살았는지 보다가, 시한이 지나도 살아 있으면 자식까지 죽인다.
fetch_dev() {
  local pid kids i
  # credential.helper= 는 저장된 자격 증명을 아예 쓰지 않게 한다 — 공개 저장소를 익명으로 받는다
  GIT_TERMINAL_PROMPT=0 git -c credential.helper= -c gc.auto=0 -c maintenance.auto=false \
    fetch -q --no-tags \
    "$DEV_URL" "+refs/heads/dev:refs/remotes/origin/dev" >/dev/null 2>&1 </dev/null &
  pid=$!
  for ((i = 0; i < DEV_FETCH_TICKS; i++)); do
    kill -0 "$pid" 2>/dev/null || break
    sleep "$DEV_FETCH_TICK"
  done
  if kill -0 "$pid" 2>/dev/null; then
    kids=$(pgrep -P "$pid" 2>/dev/null)
    kill -TERM $kids "$pid" 2>/dev/null
    for ((i = 0; i < 5; i++)); do
      kill -0 "$pid" 2>/dev/null || break
      sleep "$DEV_FETCH_TICK"
    done
    kill -KILL $kids "$pid" 2>/dev/null
    wait "$pid" 2>/dev/null
    echo "rcm-ci: dev 받기가 시한 안에 끝나지 않아 죽였다"
    return 1
  fi
  wait "$pid" || { echo "rcm-ci: dev 를 받지 못했다"; return 1; }
}

ask_plan() {
  local dir="$TMPDIR/plan" forced first second third fourth plan green tok
  for forced in "${RCM_CI_PLAN:-}" "${RCM_INPUT_PLAN:-}"; do
    case "$forced" in ""|auto) ;; *) REASON="사람이 전부 돌리라고 했다(RCM_CI_PLAN · RCM_INPUT_PLAN)"; FORCED=1; return ;; esac
  done
  # 못 받아도 멈추지 않는다 — 미러의 dev 를 쓰거나, 없으면 아래에서 full 이 된다
  fetch_dev || echo "rcm-ci: 미러에 있는 dev 를 쓴다(없으면 전체를 돈다)"
  # 도구는 자기를 고친 커밋을 판단하지 못한다 — 체크아웃의 것이 아니라 이미 dev 에 들어간 것을 꺼내 돌린다
  REASON="계획 도구를 둘 임시 폴더를 만들지 못했다"
  mkdir "$dir" || return
  if ! git show refs/remotes/origin/dev:tools/ci_plan.py >"$dir/ci_plan.py" 2>/dev/null; then
    REASON="origin/dev 에서 tools/ci_plan.py 를 꺼내지 못했다"; return
  fi
  # 상태를 읽는 것도 올리는 토큰으로 — 지금 켜진 gh 로그인에 기대지 않는다. 토큰은 이 명령의 환경에만 둔다.
  # venv 가 아니라 빌드 머신의 파이썬이다 — venv 에는 PR 이 깐 .pth 가 있고 인터프리터가 뜰 때 돈다
  if tok=$(token); then
    if ! GH_TOKEN="$tok" "$PY" -I "$dir/ci_plan.py" --repo "$PWD" >"$dir/answer"; then
      REASON="계획 도구가 실패했다"; return
    fi
  elif [ "$PORTABLE" = 1 ]; then
    # Linux 길이고 토큰이 없다(M16 · 결정 757): 공개 상태를 토큰 없이 읽는다. GH_TOKEN 을 주지 않는다
    if ! "$PY" -I "$dir/ci_plan.py" --repo "$PWD" --anonymous >"$dir/answer"; then
      REASON="계획 도구가 실패했다"; return
    fi
  else
    REASON="monocsp 의 gh 토큰을 못 읽어 어느 조상이 초록인지 물을 수 없다"; return
  fi
  REASON="계획 도구의 답을 읽을 수 없다"
  # 정확히 네 줄: 읽은 네 줄을 다시 적은 것이 받은 바이트와 같아야 한다(더 있는 줄 · 빠진 줄바꿈 · NUL 이 여기서
  # 걸린다). 제어 문자는 로그의 줄을 꾸밀 수 있어 받지 않는다.
  { IFS= read -r first && IFS= read -r second && IFS= read -r third && IFS= read -r fourth; } <"$dir/answer" || return
  printf '%s\n' "$first" "$second" "$third" "$fourth" | cmp -s - "$dir/answer" || return
  LC_ALL=C tr -d '\000-\011\013-\037\177' <"$dir/answer" | cmp -s - "$dir/answer" || return
  case "$third" in reason=?*) ;; *) return ;; esac
  case "$first" in
    plan=full)
      [ "$second$fourth" = "green=since=" ] || return
      REASON=${third#reason=}
      # Rust 시험을 건너뛰어도 되는 full 은 「코드가 바뀌었다」 하나뿐이다. 초록 조상이 만료됐거나 없거나
      # 도구가 모른다고 한 full 은 그 밖의 까닭이고, 그때는 Rust 시험까지 돈다(tools/ci_plan.py 의 말투)
      [[ $REASON =~ $CODE_CHANGED_RE ]] && CODE_CHANGED=1
      return ;;
    plan=reuse) plan=reuse ;;
    plan=docs) plan=docs ;;
    *) return ;;
  esac
  [[ "$second" =~ ^green=[0-9a-f]{40}$ ]] || return
  [[ "$fourth" =~ ^since=[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] || return
  green=${second#green=}
  if ! claim_holds "$plan" "$green"; then
    REASON="계획 도구의 말이 git 과 맞지 않는다($plan · ${green:0:8})"; return
  fi
  if [ "$plan" = docs ]; then
    read_doc_readers
    if [ "${#DOC_READERS[@]}" -eq 0 ]; then
      REASON="tests/doc_readers.txt 가 없거나 비었다"; return
    fi
  fi
  REASON=${third#reason=} SINCE=${fourth#since=} GREEN=$green PLAN=$plan
}

# 도구가 틀려도 검사를 건너뛰지 않게 그 말을 여기서 git 으로 다시 본다. 초록이었는지는 도구만 안다.
# git 이 실패하면 거짓이다 — 빈 답 둘을 「같다」로 읽지 않는다.
claim_holds() {  # $1 plan, $2 green
  local old new
  old=$(git rev-parse --verify -q "$2^{commit}" 2>/dev/null) || return 1
  [ "$old" = "$2" ] && [ "$2" != "$SHA" ] || return 1
  git merge-base --is-ancestor "$2" "$SHA" 2>/dev/null || return 1
  case "$1" in
    reuse)
      old=$(git rev-parse --verify -q "$2^{tree}" 2>/dev/null) || return 1
      new=$(git rev-parse --verify -q "$SHA^{tree}" 2>/dev/null) || return 1 ;;
    docs)  # diff 는 설정으로 파일을 숨길 수 있어 두 커밋의 항목(모드 · 객체 이름)을 견준다
      old=$(git ls-tree --full-tree "$2" "${CODE_PATHS[@]}" 2>/dev/null) || return 1
      new=$(git ls-tree --full-tree "$SHA" "${CODE_PATHS[@]}" 2>/dev/null) || return 1 ;;
    *) return 1 ;;
  esac
  [ -n "$new" ] && [ "$old" = "$new" ]
}

# tests/test_docs_*.py 밖에서 문서를 읽는 시험 — 한 줄에 파일 하나나 노드 하나(`tests/test_x.py::test_y`), `#` 뒤는 주석
read_doc_readers() {
  local line
  [ -f tests/doc_readers.txt ] || return
  while read -r line || [ -n "$line" ]; do
    read -r line <<<"${line%%#*}"
    [ -z "$line" ] || DOC_READERS+=("$line")
  done <tests/doc_readers.txt
}

# 목록의 줄이 tests/ 바로 아래의 있는 파일을 가리키지 않으면 빨강이다 — 지워졌거나 이름이 바뀐 시험을 빼고 초록이 되지
# 않게. 파일 안에 그 시험이 없는 것은 pytest 가 0 이 아닌 값으로 끝낸다.
is_test_line() {
  local file="${1%%::*}"
  case "$1" in *[[:space:]]*|*::) return 1 ;; esac
  case "$file" in tests/*/*) return 1 ;; tests/?*.py) [ -f "$file" ] && [ ! -L "$file" ] ;; *) return 1 ;; esac
}

pytest_documents() {
  local line
  for line in "${DOC_READERS[@]}"; do
    is_test_line "$line" && continue
    printf 'rcm-ci: tests/doc_readers.txt 에 적힌 시험 파일이 없다: %s\n' "$line"
    return 1
  done
  run_pytest tests/test_docs_*.py "${DOC_READERS[@]}"
}

# pytest 가 남긴 `lastfailed` 에서 실패한 노드를 한 줄에 하나씩 꺼낸다. 다시 돌려도 되는 모양이 아니면 1 이다:
# 못 읽거나, 비었거나, `::` 이 없는 노드가 있다(수집 오류는 파일 이름만 남는다). 줄바꿈이 든 이름도 거른다.
LASTFAILED='
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        rows = json.load(f)
except (OSError, ValueError):
    sys.exit(1)
if not isinstance(rows, dict) or not rows:
    sys.exit(1)
ids = sorted(rows)
if any(not isinstance(i, str) or "::" not in i or "\n" in i for i in ids):
    sys.exit(1)
print("\n".join(ids))
'
FLAKY=""   # 한 번 다시 돌아 초록이 된 노드들(한 줄에 하나)

# pytest 를 돌린다. 실패가 시험 몇 개뿐이면 그것만 한 번 다시 돈다. 인자는 pytest 에 줄 시험 경로들이다.
# 다시 돌지 않는 때(그대로 빨갛다): 종료 코드가 1 이 아니다(2 는 수집 오류 · 중단, 3 · 4 는 내부 · 사용법 오류),
# 캐시를 못 읽는다, `::` 없는 실패(수집 오류)가 있다, 실패가 RERUN_MAX 개를 넘는다, 첫 실행에서 세션 가드가 어겼거나 가드의 끝 표식이 없다.
# 다시 돌아서도 빨가면(--lfnf=none 이라 고를 것이 없어 5 로 끝나는 것도) 그 종료 코드가 이 단계의 것이다.
run_pytest() {
  local code ids count
  # 캐시 경로는 따옴표로 한 낱말로 준다(PYTEST_ARGS 는 낱말로 나뉘지만 이 경로는 나뉘지 않는다)
  : > "$GUARD_FILE"   # 비어 있는 채로 남으면(끝 표식 없음) 가드를 믿지 않는다
  RCM_GUARD_FILE="$GUARD_FILE" .venv/bin/pytest $PYTEST_ARGS $PYTEST_SLOWEST -o "cache_dir=$PYTEST_CACHE" "$@"; code=$?
  [ "$code" -eq 0 ] && return 0
  if [ "$code" -ne 1 ]; then
    echo "rcm-ci: pytest 가 $code 로 끝났다 — 실패한 시험이 아니라 수집 · 세션 오류라 다시 돌리지 않는다"
    return "$code"
  fi
  if ! ids=$("$PY" -I -X utf8 -c "$LASTFAILED" "$PYTEST_CACHE/v/cache/lastfailed" 2>/dev/null); then
    echo "rcm-ci: 실패한 시험을 캐시에서 읽지 못했거나 시험이 아닌 실패가 섞여 다시 돌리지 않는다"
    return "$code"
  fi
  if ! grep -qx "$GUARD_DONE" "$GUARD_FILE" 2>/dev/null; then
    echo "rcm-ci: 이 브랜치의 tests/conftest.py 가 세션 가드의 끝 표식을 남기지 않았다(옛 conftest 이거나 못 썼다) — 가드를 믿을 수 없어 다시 돌리지 않는다"
    return "$code"
  fi
  if grep -vqx "$GUARD_DONE" "$GUARD_FILE"; then
    echo "rcm-ci: 실패한 시험 말고도 세션 가드가 어겼다 — 다시 돌려 가리지 않고 그대로 빨갛다:"
    grep -vx "$GUARD_DONE" "$GUARD_FILE" | sed -n '1,10s/^/  /p'
    return "$code"
  fi
  count=$(printf '%s\n' "$ids" | wc -l | tr -d ' ')
  if [ "$count" -gt "$RERUN_MAX" ]; then
    echo "rcm-ci: 실패한 시험이 ${count}개로 ${RERUN_MAX}개를 넘는다 — 흔들리는 것이 아니라 깨진 것이라 다시 돌리지 않는다"
    return "$code"
  fi
  echo "rcm-ci: 실패한 시험 ${count}개만 한 번 다시 돈다:"
  printf '  %s\n' "$ids"
  .venv/bin/pytest $PYTEST_ARGS -o "cache_dir=$PYTEST_CACHE" "$@" --lf --lfnf=none || return $?
  FLAKY=$ids
  echo "rcm-ci: 다시 돌아 초록이 된 시험(흔들리는 시험이다):"
  printf '  %s\n' "$ids"
}

# 상태 설명 · 요약에 붙이는 말 — 다시 돌아 초록이 된 시험의 이름(노드의 `::` 뒤 끝)을 셋까지 적는다
flaky_said() {
  local id n=0 total names=""
  [ -n "$FLAKY" ] || return 0
  total=$(printf '%s\n' "$FLAKY" | wc -l | tr -d ' ')
  while IFS= read -r id; do
    n=$((n + 1))
    [ "$n" -le 3 ] || break
    names="$names${names:+, }${id##*::}"
  done <<<"$FLAKY"
  [ "$total" -le 3 ] || names="$names, +$((total - 3))"
  printf ' · reran %s flaky: %s' "$total" "$names"
}

# ── Rust 시험을 건너뛸까 ── 건너뛰어도 되는 것이 증명될 때만 0 이다. 모르면 1(돈다)이다.
# RUST_REASON 에 까닭을 남긴다. 바뀐 파일은 `diff-tree` 로 읽는다: 설정으로 파일을 숨길 수 없고(claim_holds 와 같다),
# `-z` 라 한글 · 공백 이름이 따옴표로 바뀌지 않고, `--no-renames` 라 rust/ 에서 옮겨 간 파일의 옛 이름도 보인다.
RUST_REASON=""

# dev 끝의 rcm/ci 초록이 기대는 「Rust 시험까지 돈 마지막 전체 실행」의 시각을 찍는다. 계획 도구(origin/dev 의 것)의
# `verdict` 로 읽으므로 7일이 지났거나 초록이 아니거나 못 읽으면 1 이다. 그 도구가 새 꼬리(`rust last`)를 모르는
# 옛것이면 건너뛴 상태를 초록으로 치지 않아 역시 1 이다 — 모르면 Rust 시험이 돈다.
DEV_CLOCK='
import json, sys
from datetime import UTC, datetime
sys.path.insert(0, sys.argv[1])
import ci_plan
# 인자가 셋이면 공개 상태를 토큰 없이 읽는다(Linux 길 · 토큰 없음). 옛 도구에는 그 함수가 없어 여기서 죽고 1 이다
if len(sys.argv) == 4:
    body = ci_plan.public_statuses(sys.argv[2])(sys.argv[3])
else:
    body = json.load(sys.stdin)
verdict = ci_plan.verdict(
    body, context="rcm/ci", creator="monocsp", now=datetime.now(UTC), max_age_days=7
)
if verdict.since is None:
    sys.exit(1)
print(verdict.since.astimezone(UTC).strftime(ci_plan.TIME_FORMAT))
'
rust_clock() {
  local dev tok body
  dev=$(git rev-parse --verify -q "refs/remotes/origin/dev^{commit}" 2>/dev/null) || return 1
  if tok=$(token); then
    body=$(GH_TOKEN="$tok" gh api "repos/$REPO_SLUG/commits/$dev/statuses?per_page=100" 2>/dev/null) || return 1
    RUST_LAST=$(printf '%s' "$body" | "$PY" -I -X utf8 -c "$DEV_CLOCK" "$TMPDIR/plan" 2>/dev/null) || return 1
  elif [ "$PORTABLE" = 1 ]; then
    # Linux 길이고 토큰이 없다: dev 끝의 공개 상태를 읽는다. 못 읽으면 1 이고 Rust 시험이 돈다
    RUST_LAST=$("$PY" -I -X utf8 -c "$DEV_CLOCK" "$TMPDIR/plan" "$REPO_SLUG" "$dev" 2>/dev/null </dev/null) || return 1
  else
    return 1
  fi
  [[ $RUST_LAST =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]]
}

rust_untouched() {
  local base path pattern n=0 list="$TMPDIR/changed"
  if [ "$FORCED" = 1 ]; then RUST_REASON="사람이 전부 돌리라고 했다"; return 1; fi
  if [ "${RCM_CI_RUST:-}" = on ]; then RUST_REASON="RCM_CI_RUST=on"; return 1; fi
  if [ "$CODE_CHANGED" != 1 ]; then
    RUST_REASON="full 의 까닭이 「코드가 바뀌었다」가 아니다: $REASON"; return 1
  fi
  if ! base=$(git merge-base refs/remotes/origin/dev "$SHA" 2>/dev/null) || [ -z "$base" ]; then
    RUST_REASON="origin/dev 와의 merge base 를 구하지 못했다"; return 1
  fi
  if [ "$base" = "$SHA" ]; then
    RUST_REASON="이 커밋은 dev 에 이미 들어 있어 견줄 기준이 없다"; return 1
  fi
  if ! git diff-tree -r --no-renames --name-only -z "$base" "$SHA" >"$list" 2>/dev/null; then
    RUST_REASON="바뀐 파일의 목록을 읽지 못했다"; return 1
  fi
  while IFS= read -r -d '' path; do
    n=$((n + 1))
    for pattern in "${RUST_PATHS[@]}"; do
      # shellcheck disable=SC2053 — 오른쪽은 일부러 무늬다
      if [[ $path == $pattern ]]; then RUST_REASON="Rust 시험이 기대는 파일이 바뀌었다: $path"; return 1; fi
    done
  done <"$list"
  if [ "$n" -eq 0 ]; then RUST_REASON="바뀐 파일이 하나도 읽히지 않았다"; return 1; fi
  # 건너뛰기가 시계를 새로 세지 못하게: 7일 안에 Rust 시험까지 돈 전체 실행이 dev 끝에 있어야 건너뛴다
  if ! rust_clock; then
    RUST_REASON="dev 끝에서 7일 안에 Rust 시험까지 돈 전체 실행을 읽지 못했다"; return 1
  fi
  RUST_REASON="바뀐 파일 ${n}개 가운데 Rust 시험이 기대는 것이 없다(Rust 시험의 마지막 전체 실행 $RUST_LAST)"
}

# 짧은 판은 빌드 머신의 감시(watcher)가 자기 `queued · #N` · `running · #N` 을 아직 올리는 사이에 끝날 수 있다. 그러면
# 늦은 pending 이 성공을 가린다 — 잠깐 뒤에 읽어 보고 그럴 때만 성공을 다시 올린다, 세 번까지. 다른 잡이 올린 것과
# 실패 · 성공은 덮지 않는다(같은 커밋을 full 로 다시 돌린 잡의 실패를 가리면 안 된다). 잡의 결과는 바꾸지 않는다.
LATEST_STATUS='
import json, sys
context, said, job = sys.argv[1:]
rows = [s for s in json.load(sys.stdin) if s["context"] == context]
last = max(rows, key=lambda s: (s["created_at"], s["id"]), default=None)
state, text = (last["state"], last["description"] or "") if last else ("pending", "queued")
word, _, rest = text.partition(" · ")
number = rest.split(" · ")[0]
late = word in ("queued", "running") and (not number.startswith("#") or number == "#" + job)
if (state, text) == ("success", said):
    print("ours")
elif state == "pending" and (late or text == f"rcm job {job} running"):
    print("covered")
else:
    print("other")
'

settle() {  # $1 = 올린 성공의 설명
  local round tok word
  [ "${RCM_TRIAL:-}" = 1 ] && return 0  # 올린 것이 없으니 읽어 볼 것도 없다
  tok=$(token) || return 0
  for round in 1 2 3; do
    sleep "$SETTLE_SECONDS"
    word=$(GH_TOKEN="$tok" gh api "repos/$REPO_SLUG/commits/$SHA/statuses?per_page=100" 2>/dev/null \
      | "$PY" -I -X utf8 -c "$LATEST_STATUS" "$CONTEXT" "$1" "${RCM_JOB_ID:-?}" 2>/dev/null) || word=unreadable
    case "$word" in
      covered) echo "rcm-ci: 성공이 pending 에 가려 다시 올린다($round/3)"; post success "$1" ;;
      ours|other) return 0 ;;
      *) echo "rcm-ci: 올린 상태를 읽지 못했다($round/3)" ;;
    esac
  done
  return 0
}

# 무엇을 돌릴지 알기 전에 첫 줄의 도구를 본다. 빠졌으면 코드가 아니라 기기의 문제이므로 failure 가 아니라 75 로 끝낸다
if [ "$PORTABLE" = 1 ]; then
  need_tools python3.11 git gitleaks env
  # 변이 시험만 도는 판도 node 를 본다 — mutcheck.py 에 node 로 도는 변이가 있다
  if [ "$MUTCHECK_MODE" = only ]; then need_tools node chrome cargo cc; fi
  tools_gate
fi
# 변이 시험만 도는 판은 결과를 rcm/mutcheck 로 올리는 것이 일의 전부다. 토큰을 못 읽으면 올릴 수 없으니
# 시험을 돌리기 전에 75 로 끝낸다(결정 756 — 전에는 아무것도 올리지 않고 0 으로 끝나 초록처럼 보였다).
# 시험 삼아 돌린 판(RCM_TRIAL=1)은 애초에 올리지 않으므로 그대로 둔다. 두 길 모두에 적용된다
if [ "$MUTCHECK_MODE" = only ] && [ "${RCM_TRIAL:-}" != 1 ] && ! token >/dev/null; then
  echo "::rcm::summary::cannot post rcm/mutcheck: no gh token on this machine"
  exit 75
fi
post pending "rcm job ${RCM_JOB_ID:-?} running"
step venv      "$PY" -m venv .venv
step deps      .venv/bin/python -m pip install -q --upgrade pip
step deps      .venv/bin/python -m pip install -q -e ".[dev]" pytest-xdist build
run_mutcheck() {  # $1 = changed 면 origin/dev 와의 merge base 이후 바뀐 파일에 걸린 변이만
  local base
  # 변이 시험도 병렬로(#244 부터 -j 가 있다)
  MUT_ARGS=""; if grep -q -- "--jobs" scripts/mutcheck.py; then MUT_ARGS="-j 0"; fi
  # 기준은 ask_plan 이 받아 둔 origin/dev 다. merge base 를 못 구하거나 옛 체크아웃이면 전부 돈다(안전한 쪽)
  if [ "${1:-}" = changed ] && grep -q -- "--changed-since" scripts/mutcheck.py; then
    if base=$(git merge-base refs/remotes/origin/dev HEAD 2>/dev/null) && [ -n "$base" ]; then
      MUT_ARGS="$MUT_ARGS --changed-since $base"
    else
      echo "rcm-ci: origin/dev 와의 merge base 가 없어 변이를 전부 돌린다"
    fi
  fi
  # 변이 시험은 Rust 를 건너뛰지 않는다: 건너뛴 시험에 기대 변이를 죽이면 살아남은 변이로 빨개진다
  step mutcheck  env -u RCM_SKIP_RUST .venv/bin/python scripts/mutcheck.py $MUT_ARGS
}
# 변이 시험만 도는 판 — 계획을 묻지 않고, rcm/ci 가 아니라 rcm/mutcheck 를 올린다
if [ "$MUTCHECK_MODE" = only ]; then
  run_mutcheck
  echo "::rcm::summary::MUTCHECK GREEN $(git rev-parse --short HEAD)"
  post success "rcm job ${RCM_JOB_ID:-?} mutcheck passed"
  # 이 판의 일은 rcm/mutcheck 를 올리는 것이다. 시작할 때는 토큰이 읽혔는데 마지막 올리기가 안 됐으면 코드가 아니라
  # 기기 · 망의 문제라 0 으로 끝내지 않고 75 로 끝낸다(M16 E19). 시운전은 post 가 일찍 돌아와 POST_LOST 가 0 이다
  if [ "$POST_LOST" = 1 ]; then
    echo "::rcm::summary::cannot post rcm/mutcheck: the final status was not posted"
    exit 75
  fi
  exit 0
fi
ask_plan
printf '== plan %s · %s\n' "$PLAN" "$REASON"
if [ "$PORTABLE" = 1 ] && [ "$PLAN" != reuse ]; then need_tools node python3.14; tools_gate; fi
if [ "$PLAN" != reuse ]; then
  step ruff      .venv/bin/ruff check .
  step format    .venv/bin/ruff format --check .
  # 10코어에 10워커면 시험이 띄우는 서버 · 워커와 겹쳐 시간 문턱 시험이 밀린다(2026-11-20) — 여유를 둔다.
  # 놀고 있는 한 대에서 시험 전체(한 파일 뺀 것)를 한 번씩 재니 6 은 1,121초, 8 은 944초(−16%)로 실패 0,
  # 10 은 878초에 실패 2 와 817초에 실패 0 이었다(2026-12-22). 시험은 계산보다 기다리는 시간이 길다
  if grep -q "pytest-xdist" pyproject.toml; then PYTEST_ARGS="$PYTEST_ARGS -n 8"; fi
  # 문서만 바뀐 판의 pytest 는 문서 시험뿐이라 Rust 를 부르지 않는다 — 판정은 full 판만 한다
  if [ "$PLAN" = full ]; then
    if rust_untouched; then
      export RCM_SKIP_RUST=1
      RUST_SKIPPED=1
      echo "== rust skipped · $RUST_REASON"
    else
      echo "== rust runs · $RUST_REASON"
    fi
    # Chrome 은 웹 브라우저 시험이, cargo 와 cc 는 Rust 시험과 변이 시험이 쓴다
    if [ "$PORTABLE" = 1 ]; then
      if [ "$RUST_SKIPPED" != 1 ] || [ "$MUTCHECK_MODE" = changed ] || [ "$MUTCHECK_MODE" = on ]; then need_tools cargo cc; fi
      need_tools chrome
      tools_gate
    fi
  fi
  if [ "$PLAN" = docs ]; then
    step pytest    pytest_documents
  else
    step pytest    run_pytest
  fi
  step node      bash -c 'node --test tests/web/*.test.js'
  if [ "$PLAN" != docs ]; then
    case "$MUTCHECK_MODE" in
      on) run_mutcheck ;;
      changed) run_mutcheck changed ;;
    esac
  fi
  step wheel     bash -c 'rm -rf dist && .venv/bin/python -m build --wheel -q'
  step smoke     bash -c 'PYTHON="$1" scripts/smoke_install.sh dist/*.whl' smoke "$SMOKE_PY"
fi
step secrets   gitleaks git . --no-banner --redact
# 설명의 모양은 tools/ci_plan.py 가 읽는다 — 바꾸면 거기도 같이 바꾼다.
# 뒤에 붙는 말(Rust 를 건너뛰었다 · 다시 돌아 초록이 된 시험)은 그 도구가 알아보는 두 꼴뿐이다
FLAKY_SAID=$(flaky_said)
case "$PLAN" in
  reuse)
    echo "::rcm::summary::SAME FILES AS ${GREEN:0:8}"
    DONE="same files as ${GREEN:0:8} · full $SINCE · rcm job ${RCM_JOB_ID:-?}"
    post success "$DONE"; settle "$DONE" ;;
  docs)
    echo "::rcm::summary::DOCS ONLY GREEN $(git rev-parse --short HEAD)$FLAKY_SAID"
    DONE="documents only since ${GREEN:0:8} · full $SINCE · rcm job ${RCM_JOB_ID:-?}$FLAKY_SAID"
    post success "$DONE"; settle "$DONE" ;;
  *)
    SUMMARY_SAID=""; STATUS_SAID=""
    if [ "$RUST_SKIPPED" = 1 ]; then SUMMARY_SAID=" · rust skipped"; STATUS_SAID=" · rust skipped: no rust change · rust last $RUST_LAST"; fi
    echo "::rcm::summary::ALL GREEN $(git rev-parse --short HEAD)$SUMMARY_SAID$FLAKY_SAID"
    post success "rcm job ${RCM_JOB_ID:-?} passed$STATUS_SAID$FLAKY_SAID" ;;
esac
