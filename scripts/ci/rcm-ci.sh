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
set -uo pipefail
REPO_SLUG="monocsp/remote_ci_monitor"
CONTEXT="rcm/ci"
MUTCHECK_MODE="${RCM_CI_MUTCHECK:-${RCM_INPUT_MUTCHECK:-changed}}"
case "$MUTCHECK_MODE" in off|on|only) ;; *) MUTCHECK_MODE=changed ;; esac
if [ "$MUTCHECK_MODE" = only ]; then CONTEXT="rcm/mutcheck"; fi
SHA=$(git rev-parse HEAD)
# 두 인터프리터는 시험(tests/test_rcm_ci_script.py)이 대역으로 바꿀 수 있게 변수로 둔다
PY="${RCM_CI_PYTHON:-/opt/homebrew/bin/python3.11}"
SMOKE_PY="${RCM_CI_SMOKE_PYTHON:-/opt/homebrew/bin/python3.14}"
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
# 브랜치에 pytest-xdist 가 dev 의존성으로 들어 있으면(#240 부터) 병렬로, 아니면 직렬로 돈다
PYTEST_ARGS="${RCM_CI_PYTEST_ARGS:--q -p no:cacheprovider}"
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
  local tok; tok=$(token) || { echo "rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다"; return 0; }
  GH_TOKEN="$tok" gh api -X POST "repos/$REPO_SLUG/statuses/$SHA" \
    -f state="$1" -f context="$CONTEXT" -f description="${2:0:139}" >/dev/null 2>&1 \
    || echo "rcm-ci: 상태 올리기 실패($1)"
}

STEP=start
fail() { echo "::rcm::summary::FAIL at $STEP"; post failure "rcm job ${RCM_JOB_ID:-?} failed at $STEP"; exit 1; }
step() { STEP=$1; echo "== $STEP $(date +%H:%M:%S)"; shift; "$@" || fail; }

# ── 계획 ── 모르면 full 이다. PLAN 이 reuse · docs 가 되는 줄은 ask_plan 의 맨 끝 하나뿐이고,
# 그 앞의 어디서 돌아 나가도 full 이 남는다.
PLAN=full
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
    case "$forced" in ""|auto) ;; *) REASON="사람이 전부 돌리라고 했다(RCM_CI_PLAN · RCM_INPUT_PLAN)"; return ;; esac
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
  if ! tok=$(token); then
    REASON="monocsp 의 gh 토큰을 못 읽어 어느 조상이 초록인지 물을 수 없다"; return
  fi
  # venv 가 아니라 빌드 머신의 파이썬이다 — venv 에는 PR 이 깐 .pth 가 있고 인터프리터가 뜰 때 돈다
  if ! GH_TOKEN="$tok" "$PY" -I "$dir/ci_plan.py" --repo "$PWD" >"$dir/answer"; then
    REASON="계획 도구가 실패했다"; return
  fi
  REASON="계획 도구의 답을 읽을 수 없다"
  # 정확히 네 줄: 읽은 네 줄을 다시 적은 것이 받은 바이트와 같아야 한다(더 있는 줄 · 빠진 줄바꿈 · NUL 이 여기서
  # 걸린다). 제어 문자는 로그의 줄을 꾸밀 수 있어 받지 않는다.
  { IFS= read -r first && IFS= read -r second && IFS= read -r third && IFS= read -r fourth; } <"$dir/answer" || return
  printf '%s\n' "$first" "$second" "$third" "$fourth" | cmp -s - "$dir/answer" || return
  LC_ALL=C tr -d '\000-\011\013-\037\177' <"$dir/answer" | cmp -s - "$dir/answer" || return
  case "$third" in reason=?*) ;; *) return ;; esac
  case "$first" in
    plan=full) [ "$second$fourth" = "green=since=" ] && REASON=${third#reason=}; return ;;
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
  .venv/bin/pytest $PYTEST_ARGS tests/test_docs_*.py "${DOC_READERS[@]}"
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
  step mutcheck  .venv/bin/python scripts/mutcheck.py $MUT_ARGS
}
# 변이 시험만 도는 판 — 계획을 묻지 않고, rcm/ci 가 아니라 rcm/mutcheck 를 올린다
if [ "$MUTCHECK_MODE" = only ]; then
  run_mutcheck
  echo "::rcm::summary::MUTCHECK GREEN $(git rev-parse --short HEAD)"
  post success "rcm job ${RCM_JOB_ID:-?} mutcheck passed"
  exit 0
fi
ask_plan
printf '== plan %s · %s\n' "$PLAN" "$REASON"
if [ "$PLAN" != reuse ]; then
  step ruff      .venv/bin/ruff check .
  step format    .venv/bin/ruff format --check .
  # 10코어에 10워커면 시험이 띄우는 서버 · 워커와 겹쳐 시간 문턱 시험이 밀린다(2026-11-20) — 6 으로 여유를 둔다
  if grep -q "pytest-xdist" pyproject.toml; then PYTEST_ARGS="$PYTEST_ARGS -n 6"; fi
  if [ "$PLAN" = docs ]; then
    step pytest    pytest_documents
  else
    step pytest    .venv/bin/pytest $PYTEST_ARGS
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
# 설명의 모양은 tools/ci_plan.py 가 읽는다 — 바꾸면 거기도 같이 바꾼다
case "$PLAN" in
  reuse)
    echo "::rcm::summary::SAME FILES AS ${GREEN:0:8}"
    DONE="same files as ${GREEN:0:8} · full $SINCE · rcm job ${RCM_JOB_ID:-?}"
    post success "$DONE"; settle "$DONE" ;;
  docs)
    echo "::rcm::summary::DOCS ONLY GREEN $(git rev-parse --short HEAD)"
    DONE="documents only since ${GREEN:0:8} · full $SINCE · rcm job ${RCM_JOB_ID:-?}"
    post success "$DONE"; settle "$DONE" ;;
  *)
    echo "::rcm::summary::ALL GREEN $(git rev-parse --short HEAD)"
    post success "rcm job ${RCM_JOB_ID:-?} passed" ;;
esac
