#!/usr/bin/env bash
# 이 레포의 검사를 Linux 워커에서 돌리는 rcm 잡. 프리셋 예시는 examples/preset/linux-checks.toml,
# 설명은 CONTRIBUTING.md 「The Linux check job」이다.
#
# 커밋 상태를 올리지 않는다. 필수 체크 `rcm/ci` 는 맥미니 잡의 것이고, 둘이 올리면 그 판정이 섞인다.
#
# 종료 코드
#   0   고른 단계가 모두 통과했다
#   1   검사 하나가 실패했다 — `::rcm::fail::<단계>` 로 밝히고 거기서 멈춘다
#   75  이 머신이 검사를 돌리지 못했다(없는 도구 · venv · pip · 죽은 프로세스). 코드의 실패가 아니다
#
# 환경 변수(이 셋 밖의 RCM_* 는 지운다)
#   RCM_CI_STEPS   쉼표로 이은 단계 이름. 그 단계만 돈다(필요하면 venv 도). 시험과 손 실행용
#   RCM_CI_PYTHON  venv 를 만들 Python(기본 python3)
#   RCM_CHROME     Chrome 의 경로나 이름. 있으면 브라우저 시험을 건너뛸 수 없다
#
# `set -e` 는 쓰지 않는다. 단계의 종료 코드를 보고 1 과 75 를 가른다.
set -uo pipefail

CHECKS="lint test web mutcheck smoke secrets"
EX_LEAKS=3    # gitleaks 가 유출을 찾았을 때. 기본값 1 은 gitleaks 자신의 오류와 같은 코드다

root=$(cd "$(dirname "$0")/../.." && pwd) && cd "$root" || exit 75
python=${RCM_CI_PYTHON:-python3}
version="" work="" stage="" plan="" passed=""

wanted() {  # 주어진 단계 가운데 하나라도 이번에 도는가
  local name
  for name in "$@"; do
    case " $plan " in *" $name "*) return 0 ;; esac
  done
  return 1
}

not_run() {  # 시작하지 않은 검사 이름. 요약이 그것을 숨기지 않는다
  local name out=""
  for name in $CHECKS; do
    wanted "$name" || continue
    case " $passed $stage " in *" $name "*) ;; *) out="$out $name" ;; esac
  done
  [ -z "$out" ] || echo " · not run:$out"
}

cannot_run() {  # 머신 쪽 문제. 검사 단계에는 fail 을 찍지 않는다 — 실패한 검사가 아니다
  case "$stage" in isolate|venv) echo "::rcm::fail::$stage" ;; esac
  echo "::rcm::summary::could not run the linux checks: $1$(not_run)"
  exit 75
}

need() {  # need <도구> <인자…>: 격리한 환경에서 정말 뜨는지까지 본다(버전 관리자의 shim 은 집을 본다)
  local tool=$1
  shift
  command -v "$tool" >/dev/null 2>&1 || cannot_run "missing tool: $tool"
  "$tool" "$@" >"$work/probe" 2>&1 || { cat "$work/probe"; cannot_run "$tool $* does not work here"; }
}

choose_stages() {
  local name chosen=""
  if [ -z "${RCM_CI_STEPS:-}" ]; then
    plan="isolate venv $CHECKS"
    return
  fi
  set -f
  for name in ${RCM_CI_STEPS//,/ }; do
    case " isolate venv $CHECKS " in
      *" $name "*) chosen="$chosen $name" ;;
      *) cannot_run "RCM_CI_STEPS names no such stage: $name" ;;
    esac
  done
  set +f
  [ -n "$chosen" ] || cannot_run "RCM_CI_STEPS names no stage"
  plan=$chosen
  if wanted venv lint test mutcheck smoke; then chosen="$chosen venv"; fi
  plan="isolate"
  for name in venv $CHECKS; do
    case " $chosen " in *" $name "*) plan="$plan $name" ;; esac
  done
}

run_isolate() {
  # 잡은 워커와 같은 사용자로 돈다. 시험이 실수로 워커의 설정 · 데이터를 건드리지 못하게 한다.
  # 이것은 실수를 막는 장치이고 공격을 막는 장치가 아니다.
  #
  # 집은 TMPDIR 옆이다. tests/conftest.py 의 운영 가드는 레포와 임시 폴더 아래를 봐주므로 집이 그
  # 안에 있으면 가드가 꺼진다. /tmp 바로 아래인 이유는 유닉스 소켓 경로의 한도(약 100바이트)다.
  # 워커 서비스의 umask 를 물려받지 않는다. Ubuntu 의 systemd 사용자 서비스는 0002 인데, 그러면 새 폴더를
  # 그룹도 쓸 수 있어서 rcm 이 캐시 폴더로 받지 않는다. 그래서 시험 일곱이 실패했다(2026-12-03, 잡 #4712)
  umask 022

  work=$(mktemp -d /tmp/rcmci.XXXXXX) || cannot_run "no temporary folder under /tmp"
  trap 'rm -rf "$work"' EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM

  # rustup 의 cargo 는 툴체인을 집에서 찾는다. 툴체인만 원래 자리로 두고 나머지 캐시는 새 집에 생긴다
  if [ -z "${RUSTUP_HOME:-}" ] && [ -d "${HOME:-}/.rustup" ]; then export RUSTUP_HOME="$HOME/.rustup"; fi
  export HOME="$work/home" TMPDIR="$work/tmp"
  export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache"
  export XDG_DATA_HOME="$HOME/.local/share" XDG_STATE_HOME="$HOME/.local/state"
  export XDG_RUNTIME_DIR="$HOME/.run"
  mkdir -p "$TMPDIR" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME" \
    "$XDG_RUNTIME_DIR" || cannot_run "cannot write under $work"
  unset DBUS_SESSION_BUS_ADDRESS    # 로그인 세션의 systemd --user 로 가는 길이다
  export PYTHONUNBUFFERED=1         # 출력이 파이프를 지나도 로그가 밀리지 않는다

  local name
  for name in "${!RCM_@}"; do
    case "$name" in RCM_CI_STEPS|RCM_CI_PYTHON|RCM_CHROME) ;; *) unset "$name" ;; esac
  done
  # cargo 나 jq 가 없으면 시험은 실패가 아니라 skip 이 된다. 건너뛴 채 통과하지 않게 여기서 요구한다
  export RCM_REQUIRE_RUST=1

  if wanted venv; then
    command -v "$python" >/dev/null 2>&1 || cannot_run "missing tool: $python"
    version=$("$python" -c 'import platform, sys
print(platform.python_version())
sys.exit(sys.version_info < (3, 11, 4))') || cannot_run "$python ${version:-(does not start)} is not Python 3.11.4 or newer"
  fi
  if wanted test mutcheck secrets; then need git --version; fi
  if wanted test mutcheck web; then need node --version; fi
  if wanted test mutcheck; then
    need jq --version
    need cc --version    # cargo 의 링커
    cd rust || cannot_run "no rust/ folder"
    need cargo --version    # rust-toolchain.toml 의 핀을 여기서 찾는다
    cd "$root" || cannot_run "cannot return to $root"
    [ -z "${RCM_CHROME:-}" ] || command -v "$RCM_CHROME" >/dev/null 2>&1 \
      || cannot_run "missing tool: $RCM_CHROME (RCM_CHROME)"
  fi
  if wanted test smoke; then need curl --version; fi
  if wanted secrets; then need gitleaks git --help; fi    # 8.19 보다 낡으면 `git` 명령이 없다
}

run_venv() {
  # 레포의 .venv 가 아니다. 손으로 돌려도 개발용 venv 를 바꾸지 않는다
  "$python" -m venv "$work/venv" || return 75
  "$work/venv/bin/python" -m pip install -q --disable-pip-version-check -e '.[dev]' || return 75
  # 크레이트를 미리 받는다. 시험 도중에 받다가 망이 끊기면 코드의 실패로 보인다
  if wanted test mutcheck; then
    (cd rust && cargo fetch --locked) || return 75
  fi
}

run_lint() {  # 하나가 실패해도 둘 다 본다
  local check format
  "$work/venv/bin/python" -m ruff check .
  check=$?
  "$work/venv/bin/python" -m ruff format --check .
  format=$?
  [ "$check" -eq 0 ] || return "$check"
  return "$format"
}

run_test() {
  bash examples/preset/name-failures.sh --pattern '^FAILED ([^ ]+).*$' -- \
    "$work/venv/bin/python" -m pytest -n auto
}

run_web() { node --test tests/web/*.test.js; }

run_mutcheck() { "$work/venv/bin/python" scripts/mutcheck.py -j 0; }

run_smoke() {
  "$work/venv/bin/python" -m build --wheel --outdir "$work/dist" . || return
  PYTHON=$(command -v "$python") scripts/smoke_install.sh "$work"/dist/*.whl
}

run_secrets() {  # 전체 이력을 본다. --redact 는 찾은 값을 로그에 남기지 않는다
  gitleaks git --no-banner --verbose --redact --exit-code "$EX_LEAKS" .
  case $? in
    0) return 0 ;;
    "$EX_LEAKS") return 1 ;;
    *) return 75 ;;
  esac
}

choose_stages
set -- $plan
echo "::rcm::steps::$#"
for stage in $plan; do
  echo "::rcm::step::$stage"
  "run_$stage"
  rc=$?
  case $rc in
    0) passed="$passed $stage" ;;
    # 126 · 127 은 부를 수 없는 명령, 137 은 SIGKILL(대개 메모리 부족)이다
    75|126|127|137) cannot_run "$stage stopped (exit $rc)" ;;
    *)
      echo "::rcm::fail::$stage"
      echo "::rcm::summary::linux checks failed: $stage (exit $rc)$(not_run)"
      exit 1
      ;;
  esac
done

note=""
[ -z "$version" ] || note=" · python $version"
if wanted test mutcheck && [ -z "${RCM_CHROME:-}" ]; then
  note="$note · browser tests not required (RCM_CHROME is not set)"
fi
if [ -n "${RCM_CI_STEPS:-}" ]; then
  echo "::rcm::summary::linux checks passed, only: ${plan#isolate }$note"
else
  echo "::rcm::summary::linux checks passed: $CHECKS$note"
fi
