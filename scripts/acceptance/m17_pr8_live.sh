#!/usr/bin/env bash
# M17 PR8 실기 — docs/m17-workplan.md §5 의 PR8 실기 행 WM46 · WM50 · WM51 · WM52 · WM53.
#
#   WM46  같은 망에 메인이 없는 Windows PC: 센 인터페이스가 모두 Private · Domain 이고 방화벽이 응답을
#         막지 않으면 `rcm setup` 이 묻지 않고 coordinator-worker 가 될 판정(`믿을 수 있다`)을 낸다.
#   WM50  맥 메인 → 짝지은 Windows 워커로 메인 교체(되돌릴 수 없음).
#   WM51  Windows 메인 → 짝지은 맥 워커로 메인 교체(되돌릴 수 없음) — Windows 의 서버 작업은 은퇴 뒤에도
#         남고(규칙 · 망 범주는 그대로, `revert-wanted`), 옛 메인이 다시 메인이 될 때 그 작업이 바뀐다.
#   WM52  교체 도중 Windows 대상의 워커 · 서버 프로세스를 강제 종료(전원 끊김 대신).
#   WM53  근처 기기 탭의 Windows 워커 줄에 「메인으로 만들기」 버튼이 있고 대상 점검이 거절하지 않는다(브라우저).
#
# 자동으로 보는 것은 WM46 뿐이다: 이 PC 의 망 · 방화벽을 읽기만 해서 판정을 찍는다(`rcm setup` 이 쓰는
# 바로 그 조회와 판정). 아무것도 쓰지 않고, 규칙 · 망 범주 · 작업 · 운영 설정에 닿지 않는다.
# 나머지 넷은 두 컴퓨터와 사람의 눈이 필요한 되돌릴 수 없는 일이라 이 대본은 하지 않는다 —
# UNKNOWN 과 손으로 할 순서를 찍는다(모르면 PASS 가 아니다).
#
#   bash scripts/acceptance/m17_pr8_live.sh --list
#   M17_EXPECT=main bash scripts/acceptance/m17_pr8_live.sh      # 이 PC 의 망이 깨끗하다고 아는 때
#   M17_EXPECT=unsure bash scripts/acceptance/m17_pr8_live.sh    # Public 망 · 타사 방화벽 등이라고 아는 때
#
#   M17_EXPECT   main | unsure — 이 PC 에서 기대하는 판정. 없으면 판정만 찍고 WM46 은 UNKNOWN 이다
#   M17_NAME     새 이름. 증거 폴더 ~/.local/share/rcm-devtest-m17pr8-<새 이름>
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv 만 쓴다. 운영(8787 · 운영 설정 · 운영 데이터 · 서비스)은 읽지도 쓰지도 않는다.
#   - 증거 폴더는 새로 만든다. 있는 폴더는 받지 않고, 이 대본은 어떤 폴더도 지우지 않는다.
#   - 모든 rcm 호출은 증거 폴더 안의 HOME 과 XDG · USERPROFILE · LOCALAPPDATA · APPDATA · ProgramData 로 돈다.
#     셸의 RCM_* 는 지운다. 서버는 띄우지 않는다.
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
WM46|이 PC 의 망 · 방화벽을 읽어 낸 판정이 M17_EXPECT 와 같다(main → 믿을 수 있다 · 이유 없음, unsure → 믿을 수 없다 · 이유가 한 줄 이상)
WM50|맥 메인 → 짝지은 Windows 워커로 메인 교체: Windows 가 메인, 맥은 은퇴 · 워커, 큐 · 토큰 · 기기가 옮겨짐(손으로 — UNKNOWN)
WM51|Windows 메인 → 짝지은 맥 워커로 메인 교체: 맥이 메인, Windows 는 워커, rcm setup --revert-network 안내와 revert-wanted(손으로 — UNKNOWN)
WM52|교체 도중 Windows 대상의 워커 · 서버 프로세스 강제 종료: 시한 뒤 되돌리기 · 취소 버튼, 잡 손실 0(손으로 — UNKNOWN)
WM53|근처 기기 탭의 Windows 워커 줄에 「메인으로 만들기」 버튼이 있고 대상 점검이 target_windows 로 거절하지 않는다(브라우저 — UNKNOWN)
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
case "${M17_EXPECT:-}" in "" | main | unsure) ;; *) die "M17_EXPECT must be main or unsure" ;; esac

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

# ── WM46 — 이 PC 의 판정 ───────────────────────────────────────────────
# 조회는 Windows 에서만 돈다. 읽기만 하고 아무것도 쓰지 않는다.
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) on_windows=1 ;;
  *) on_windows=0 ;;
esac
if [ "$on_windows" = 0 ]; then
  unknown WM46 "Windows 가 아니다 — 이 판정은 Windows PC 에서만 읽는다"
else
  env "${ISO[@]}" "$PY" - >"$OUT/verdict.json" 2>"$OUT/verdict.err" <<'PYEOF'
import json
from remote_ci_monitor import setup as s

world = s.World()
verdict = s._windows_verdict(world)
print(json.dumps({"reliable": verdict.reliable, "reasons": list(verdict.reasons)}))
PYEOF
  code=$?
  if [ "$code" != 0 ] || [ ! -s "$OUT/verdict.json" ]; then
    unknown WM46 "판정을 읽지 못했다(종료 $code, out/verdict.err)"
  else
    reliable=$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1],encoding='utf-8'))['reliable'])" "$OUT/verdict.json")
    nreasons=$("$PY" -c "import json,sys; print(len(json.load(open(sys.argv[1],encoding='utf-8'))['reasons']))" "$OUT/verdict.json")
    case "${M17_EXPECT:-}" in
      main)
        if [ "$reliable" = True ] && [ "$nreasons" = 0 ]; then
          pass WM46 "이 PC 의 판정은 믿을 수 있다(이유 없음) — 메인 없음을 읽고 묻지 않는다"
        else
          fail WM46 "믿을 수 있어야 하는데 이유 $nreasons 개로 믿을 수 없다(out/verdict.json)"
        fi
        ;;
      unsure)
        if [ "$reliable" = False ] && [ "$nreasons" -ge 1 ]; then
          pass WM46 "이 PC 의 판정은 믿을 수 없고 이유를 말한다($nreasons 개, out/verdict.json)"
        else
          fail WM46 "믿을 수 없어야 하는데 판정이 reliable=$reliable 이유 $nreasons 개다(out/verdict.json)"
        fi
        ;;
      *)
        unknown WM46 "기대(M17_EXPECT=main|unsure)를 주지 않았다 — 판정은 out/verdict.json 에 있다(reliable=$reliable, 이유 $nreasons 개)"
        ;;
    esac
  fi
fi

# ── WM50 · WM51 · WM52 · WM53 — 손으로 ─────────────────────────────────
# 되돌릴 수 없는 일이다. 두 컴퓨터의 진짜 짝짓기 · 서비스 · UAC 가 든다 — 이 대본이 하지 않는다.
unknown WM50 "손으로: 시험용 맥 메인과 짝지은 Windows 워커. 웹 근처 기기 탭 → Windows 줄 → 메인으로 만들기. 끝난 뒤 Windows 에서 rcm doctor 의 server task 행이 ok 이고 맥은 은퇴 · 워커다"
unknown WM51 "손으로: Windows 메인에서 짝지은 맥 워커를 메인으로. 끝난 뒤 맥이 메인이고 Windows 는 워커이며 은퇴 결과에 'unchanged' 와 rcm setup --revert-network 가 있고 rcm doctor 의 network 행이 같은 말을 한다('reverted' 는 없다). 은퇴한 Windows 의 서버 작업은 남는다 — 작업 삭제는 이 컴퓨터가 다시 메인이 될 때다"
unknown WM52 "손으로: 교체 도중 Windows 대상의 python.exe(워커 · 서버)를 작업 관리자로 끝낸다. 시한 뒤 옛 메인이 되돌리기 · 취소를 보이고 잡 손실이 0 이며 두 메인이 동시에 잡을 주지 않는다"
unknown WM53 "브라우저: 시험 서버의 근처 기기 탭에서 Windows 워커 줄의 「메인으로 만들기」 버튼을 보고 눌러 대상 점검이 target_windows 로 거절하지 않는지 본다"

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
