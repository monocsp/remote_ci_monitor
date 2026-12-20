#!/usr/bin/env bash
# M17 PR8 실기 — docs/m17-workplan.md §5 의 PR8 실기 행 WM46 · WM50 · WM51 · WM52 · WM53.
#
#   WM46  같은 망에 메인이 없는 Windows PC: 센 인터페이스가 모두 Private · Domain 이고 방화벽이 응답을
#         막지 않고 등록된 rcm 작업이 없으면 `rcm setup` 이 묻지 않고 coordinator-worker 가 된다.
#   WM50  맥 메인 → 짝지은 Windows 워커로 메인 교체(되돌릴 수 없음). Windows 는 먼저
#         `rcm setup --prepare main` 을 한 번 해 둔다 — 교체 때 관리자 승인(UAC)은 없다.
#   WM51  Windows 메인 → 짝지은 맥 워커로 메인 교체(되돌릴 수 없음). Windows 는 먼저
#         `rcm setup --prepare worker` 를 해 둔다(메인으로 `rcm setup` 을 했으면 이미 되어 있다).
#         은퇴한 Windows 의 서버 작업은 지워지지 않고 은퇴 모드로 돈다. 규칙 · 망 범주는 그대로이고
#         `revert-wanted` 표시(빈 파일)가 남는다.
#   WM52  교체 도중 Windows 대상의 워커 · 서버 프로세스를 강제 종료(전원 끊김 대신).
#   WM53  근처 기기 탭의 Windows 워커 줄에 「메인으로 만들기」 버튼이 있다. 준비를 안 했으면 대상 점검이
#         `target_windows_not_prepared` 와 해야 할 명령으로 거절하고, 했으면 거절하지 않는다(브라우저).
#
# 자동으로 보는 것은 WM46 뿐이다. 이 PC 에서 `rcm setup` 이 하는 결정을 **읽기만 하며 그대로** 돌린다:
# 진짜 mDNS 찾기(질의를 보내고 답을 듣는다), 망 · 방화벽 조회, 등록된 rcm 작업 조회, 그 위의 역할 결정,
# 그리고 포트 조회. 아무것도 쓰지 않고 규칙 · 망 범주 · 작업 · 운영 설정에 닿지 않는다. 결정을 세우지 못하면
# (Windows 가 아님 · 조회 실패 · 포트를 안 줌) 어느 쪽도 PASS 가 아니라 UNKNOWN 이다.
# 나머지 넷은 두 컴퓨터와 사람의 눈이 필요한 되돌릴 수 없는 일이라 이 대본은 하지 않는다 —
# UNKNOWN 과 손으로 할 순서를 찍는다(모르면 PASS 가 아니다).
#
#   bash scripts/acceptance/m17_pr8_live.sh --list
#   M17_EXPECT=main M17_PORT=18946 bash scripts/acceptance/m17_pr8_live.sh
#   M17_EXPECT=unsure bash scripts/acceptance/m17_pr8_live.sh
#   M17_EXPECT=found bash scripts/acceptance/m17_pr8_live.sh     # 같은 망에 메인이 있다고 아는 때
#
#   M17_EXPECT   main | unsure | found — 이 PC 에서 기대하는 결정. 없으면 결정만 찍고 WM46 은 UNKNOWN 이다
#   M17_PORT     포트 조회에 쓸 시험 포트(운영 8787 이 아닌 것). 없으면 포트 조회를 하지 않아 main 은 UNKNOWN 이다
#   M17_NAME     새 이름. 증거 폴더 ~/.local/share/rcm-devtest-m17pr8-<새 이름>
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv 만 쓴다. 운영(8787 · 운영 설정 · 운영 데이터 · 서비스)은 읽지도 쓰지도 않는다.
#   - 증거 폴더는 새로 만든다. 있는 폴더는 받지 않고, 이 대본은 어떤 폴더도 지우지 않는다.
#   - 모든 rcm 호출은 증거 폴더 안의 HOME 과 XDG · USERPROFILE · LOCALAPPDATA · APPDATA · ProgramData 로 돈다.
#     셸의 RCM_* 는 지운다. 서버는 띄우지 않는다. 읽는 바깥은 이 PC 의 망 · 방화벽 · 작업 목록뿐이다.
#   - 띄운 자식은 이 대본이 만든 것뿐이고 EXIT 에서 거둔다.
#
# 판정 줄(out/summary.txt): `PASS|FAIL|UNKNOWN <ID> <글>`. 종료 코드: FAIL 이 하나라도 있으면 1, 시작 전
# 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PREFIX="rcm-devtest-m17pr8-"

die() {
  echo "m17_pr8_live: $*" >&2
  exit 2
}

table() {
  cat <<'EOF'
WM46|이 PC 에서 setup 이 하는 결정(진짜 찾기 · 망 조회 · 등록된 작업 조회 · 포트 조회)이 M17_EXPECT 와 같다(main → 묻지 않고 메인, unsure → 믿을 수 없어 묻고 이유를 말함, found → 다른 메인을 봄)
WM50|맥 메인 → 짝지은 Windows 워커로 메인 교체: 먼저 Windows 에서 rcm setup --prepare main. Windows 가 메인, 맥은 은퇴 · 워커, 큐 · 토큰 · 기기가 옮겨짐, 교체 중 관리자 승인 창이 없음(손으로 — UNKNOWN)
WM51|Windows 메인 → 짝지은 맥 워커로 메인 교체: 먼저 Windows 에서 rcm setup --prepare worker. 맥이 메인, Windows 는 워커, 은퇴한 서버 작업은 남음, revert-network 안내와 revert-wanted, 승인 창 없음(손으로 — UNKNOWN)
WM52|교체 도중 Windows 대상의 워커 · 서버 프로세스 강제 종료: 시한 뒤 되돌리기 · 취소 버튼, 잡 손실 0, 준비한 작업은 지워지지 않음(손으로 — UNKNOWN)
WM53|근처 기기 탭의 Windows 워커 줄에 「메인으로 만들기」 버튼이 있고, 준비를 안 했으면 대상 점검이 target_windows_not_prepared 와 명령으로 거절하고 했으면 거절하지 않는다(브라우저 — UNKNOWN)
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
case "${M17_EXPECT:-}" in "" | main | unsure | found) ;; *) die "M17_EXPECT must be main, unsure or found" ;; esac
# 숫자로 먼저 바꾼 뒤 본다 — `08787` 도 운영 포트다(bash 의 `10#` 로 앞의 0 을 십진수로 읽는다)
case "${M17_PORT:-}" in
  "") ;;
  *[!0-9]* | ?????????*) die "M17_PORT must be a number from 1 to 65535" ;;
  *) M17_PORT=$((10#$M17_PORT))
     { [ "$M17_PORT" -ge 1 ] && [ "$M17_PORT" -le 65535 ]; } || die "M17_PORT must be a number from 1 to 65535"
     export M17_PORT ;;
esac
[ "${M17_PORT:-}" != 8787 ] || die "M17_PORT must not be the production port 8787"

NAME=${M17_NAME:-$(date +%Y%m%d-%H%M%S)}
D="$HOME/.local/share/${PREFIX}${NAME}"
[ ! -e "$D" ] || die "$D exists — pick another M17_NAME (this script never deletes a folder)"
mkdir -p "$(dirname "$D")" && mkdir "$D" && mkdir "$D/home" "$D/out" || die "cannot make $D"
mkdir -p "$D/home/.config" "$D/home/.local/share" "$D/home/.cache" "$D/home/.local/state" \
  "$D/home/local" "$D/home/roaming" "$D/home/programdata"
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

# ── WM46 — 이 PC 에서 setup 이 하는 결정 ────────────────────────────────
# 조회는 Windows 에서만 돈다. 진짜 찾기(mDNS 질의)와 망 · 작업 목록 조회는 읽기뿐이고 아무것도 쓰지 않는다.
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) on_windows=1 ;;
  *) on_windows=0 ;;
esac
if [ "$on_windows" = 0 ]; then
  unknown WM46 "Windows 가 아니다 — 이 결정은 Windows PC 에서만 읽는다"
else
  env "${ISO[@]}" "M17_PORT=${M17_PORT:-}" "$PY" - >"$OUT/decision.json" 2>"$OUT/decision.err" <<'PYEOF'
import io
import json
import os

from remote_ci_monitor import setup as s
from remote_ci_monitor.core import setup as core

world = s.World()
world.stdout, world.stderr = io.StringIO(), io.StringIO()
args = s.build_parser().parse_args([])
roles_here, unreadable = s.scan_roles(os.environ)
reason = s._why_not_main(args, world, roles_here)  # 이미 설정 · 서비스 · 등록된 작업이 있나
# 이미 코디네이터인 컴퓨터인가 — setup 이 쓰는 같은 판정이다. 읽지 못한 역할(`unreadable`)도 센다
coordinator = s.coordinator_here(roles_here, unreadable)
search, saw = s._search_settled(world)  # 진짜 찾기(막히면 세 번까지)
how, got = s._outcome(world, search, saw, appeared=False)
out = {
    "how": how,
    "unsure": how == s._ASK and got == s._UNSURE,
    "why_not_main": list(reason) if reason else None,
    "coordinator_here": coordinator,
    "unreadable": unreadable,
    "reasons": list(world.unsure_reasons),
    "said": world.stdout.getvalue().splitlines(),
    "asked": list(getattr(search, "asked", None) or ()),
    "found": len(getattr(search, "found", ()) or ()),
    "error": getattr(search, "error", None),
    "port": None,
    "port_free": None,
}
port = os.environ.get("M17_PORT")
if how == s._MAIN and reason is None and port:
    out["port"] = int(port)
    in_use = world.port_in_use(core.ALL_ADDRESS, int(port))
    out["port_free"] = None if in_use is None else in_use is False  # 모르면 모른다 — 비었다고 하지 않는다
print(json.dumps(out, ensure_ascii=False))
PYEOF
  code=$?
  if [ "$code" != 0 ] || [ ! -s "$OUT/decision.json" ]; then
    unknown WM46 "결정을 읽지 못했다(종료 $code, out/decision.err)"
  else
    field() { "$PY" -c "import json,sys; v=json.load(open(sys.argv[1],encoding='utf-8'))[sys.argv[2]]; print(json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v)" "$OUT/decision.json" "$1"; }
    how=$(field how)
    unsure=$(field unsure)
    why=$(field why_not_main)
    pfree=$(field port_free)
    coordinator=$(field coordinator_here)
    nreasons=$("$PY" -c "import json,sys; print(len(json.load(open(sys.argv[1],encoding='utf-8'))['reasons']))" "$OUT/decision.json")
    if [ "$coordinator" = True ]; then
      decision=coordinator-here  # 이미 코디네이터다 — setup 은 찾지도 않고 새 메인을 만들지 않는다
    elif [ "$how" = main ] && [ "$why" = None ] && [ "$pfree" = True ]; then
      decision=main
    elif [ "$how" = main ] && [ "$why" = None ] && [ "$pfree" = None ]; then
      decision=main-port-unknown
    elif [ "$unsure" = True ]; then
      decision=unsure
    elif [ "$how" = found ]; then
      decision=found
    else
      decision="other(how=$how, why_not_main=$why, port_free=$pfree)"
    fi
    case "${M17_EXPECT:-}" in
      "")
        unknown WM46 "기대(M17_EXPECT=main|unsure|found)를 주지 않았다 — 결정은 $decision (out/decision.json)"
        ;;
      main)
        if [ "$decision" = main ]; then
          pass WM46 "이 PC 는 묻지 않고 메인이 된다: 찾기에 답한 메인 없음, 센 인터페이스 모두 믿을 수 있음, 등록된 작업 없음, 포트 $M17_PORT 비어 있음(out/decision.json)"
        elif [ "$decision" = main-port-unknown ]; then
          unknown WM46 "찾기 · 망 · 작업은 메인을 가리키지만 M17_PORT 를 주지 않아 포트를 보지 못했다(out/decision.json)"
        else
          fail WM46 "메인이 되어야 하는데 결정이 $decision 이다(out/decision.json)"
        fi
        ;;
      unsure)
        if [ "$decision" = unsure ] && [ "$nreasons" -ge 1 ]; then
          pass WM46 "이 PC 는 믿을 수 없어 묻고 이유를 말한다($nreasons 개, out/decision.json)"
        else
          fail WM46 "믿을 수 없어야 하는데 결정이 $decision 이다(이유 $nreasons 개, out/decision.json)"
        fi
        ;;
      found)
        if [ "$decision" = found ]; then
          pass WM46 "이 PC 는 같은 망의 다른 메인을 보고 메인이 되지 않는다(out/decision.json)"
        else
          fail WM46 "다른 메인을 봐야 하는데 결정이 $decision 이다(out/decision.json)"
        fi
        ;;
    esac
  fi
fi

# ── WM50 · WM51 · WM52 · WM53 — 손으로 ─────────────────────────────────
# 되돌릴 수 없는 일이다. 두 컴퓨터의 진짜 짝짓기 · 서비스 · UAC 가 든다 — 이 대본이 하지 않는다.
unknown WM50 "손으로: 시험용 맥 메인과 짝지은 Windows 워커. 먼저 Windows 에서 rcm setup --prepare main(승인 한 번). 웹 근처 기기 탭 → Windows 줄 → 메인으로 만들기. 교체 도중 관리자 승인 창이 뜨지 않는다. 끝난 뒤 Windows 에서 rcm doctor 의 server task 행이 ok 이고 맥은 은퇴 · 워커다. --prepare 를 안 한 Windows 는 같은 점검이 target_windows_not_prepared 와 그 명령으로 거절한다"
unknown WM51 "손으로: 먼저 Windows 메인에서 rcm setup --prepare worker(rcm setup 으로 메인을 만들었다면 이미 되어 있다). 짝지은 맥 워커를 메인으로 만든다 — 교체 도중 승인 창이 없다. 끝난 뒤 맥이 메인이고 Windows 는 워커이며 은퇴 결과에 'unchanged' 와 rcm setup --revert-network 가 항상 있고 rcm doctor 의 network 행이 같은 말을 한다('reverted' 는 없다). revert-wanted 표시는 빈 파일이다. 은퇴한 Windows 의 서버 작업은 지워지지 않고 은퇴 모드로 돈다(schtasks /Query 로 본다) — 그 작업이 바뀌는 때는 이 컴퓨터가 다시 메인이 될 때다. 준비를 안 한 Windows 메인은 근처 기기 탭의 제안이 handover_not_prepared 로 거절된다"
unknown WM52 "손으로: 교체 도중 Windows 대상의 python.exe(워커 · 서버)를 작업 관리자로 끝낸다. 시한 뒤 옛 메인이 되돌리기 · 취소를 보이고 잡 손실이 0 이며 두 메인이 동시에 잡을 주지 않는다. 되돌린 뒤에도 준비한 작업(schtasks /Query)은 그대로 남는다"
unknown WM53 "브라우저: 시험 서버의 근처 기기 탭에서 Windows 워커 줄의 「메인으로 만들기」 버튼을 보고 눌러 대상 점검을 본다 — 준비를 안 했으면 target_windows_not_prepared 와 rcm setup --prepare main 안내로 거절하고, 했으면 거절하지 않는다(target_windows 는 더 이상 없다)"

# ── 거두기 ─────────────────────────────────────────────────────────────
stop_all
if [ "${#PIDS[@]}" = 0 ]; then
  pass CLEANUP "띄운 프로세스가 없다"
else
  fail CLEANUP "프로세스가 남았다"
fi

echo "--- $SUMMARY"
cat "$SUMMARY"
if grep -q '^FAIL' "$SUMMARY"; then exit 1; fi
if grep -q '^UNKNOWN' "$SUMMARY"; then exit 3; fi
exit 0
