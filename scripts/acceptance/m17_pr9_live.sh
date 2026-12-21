#!/usr/bin/env bash
# M17 PR9 실기 — docs/m17-workplan.md §5 의 PR9 실기 행(설치기의 역할 · 올리기 · 옮기기 · sshd · 관리자 키).
#
#   WM69   설치기의 옮기기 도중 강제 종료 뒤 다시 실행하면 남은 이름부터 잇고 잃은 파일 0, 반쯤 옮긴 파일 0
#          (진짜 NTFS 위의 진짜 파일 이름 바꾸기 — 자동으로 본다)
#   WM131  표지(`.moving.json`)가 이름을 옮기기보다 먼저 있다 — 옮기는 도중에 표지가 보인다(자동)
#   WM34 · WM54 · WM55 · WM56 · WM92 · WM100 · WM101 · WM104 · WM105 · WM108 · WM115 · WM137 · WM157 · WM159
#          진짜 관리자 승인 창, 진짜 작업 스케줄러, 진짜 OpenSSH 서버가 필요하다. 이 대본은 하지 않는다 —
#          UNKNOWN 과 손으로 할 순서를 찍는다(모르면 PASS 가 아니다).
#
# 자동으로 보는 둘은 파일 시스템만 본다: 이 PC 의 NTFS 에서 `win_move.run` 을 진짜 파일로 돌린다. 작업 ·
# 잠금(`take_locks`) · 쉼 확인 · 방화벽 · sshd 는 가짜 세계라 이 PASS 는 그것들을 말하지 않는다. 작업은
# 하나도 읽거나 쓰지 않는다(가짜 세계가 「작업 없음」 이라고 답한다) — 운영의 작업 이름에 닿지 않는다.
#
#   bash scripts/acceptance/m17_pr9_live.sh --list
#   M17_NAME=a bash scripts/acceptance/m17_pr9_live.sh
#
#   M17_NAME   새 이름. 증거 폴더 ~/.local/share/rcm-devtest-m17pr9-<새 이름>
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv 만 쓴다. 포트를 열지 않는다(8787 도 8788 도 건드리지 않는다).
#   - 증거 폴더는 새로 만든다. 있는 폴더는 받지 않고, 이 대본은 어떤 폴더도 지우지 않는다.
#   - 모든 파이썬 호출은 증거 폴더 안의 HOME 과 XDG · USERPROFILE · LOCALAPPDATA · APPDATA · ProgramData 로
#     돈다. 셸의 RCM_* 는 지운다. 서버도 워커도 작업도 띄우지 않는다.
#   - 띄운 자식은 이 대본이 만든 것뿐이고 EXIT 에서 거둔다.
#
# 판정 줄(out/summary.txt): `PASS|FAIL|UNKNOWN <ID> <글>`. 종료 코드: FAIL 이 하나라도 있으면 1, 시작 전
# 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PREFIX="rcm-devtest-m17pr9-"

die() {
  echo "m17_pr9_live: $*" >&2
  exit 2
}

table() {
  cat <<'EOF'
WM69|옮기기 도중 강제 종료(진짜 NTFS) 뒤 다시 실행하면 남은 이름부터 잇고 모든 파일의 바이트가 그대로이며 반쯤 옮긴 파일이 없다
WM131|옮기는 도중에 표지가 이름을 옮기기보다 먼저 있고, 다 옮기면 표지가 사라진다
WM34|워커 역할의 설치기: 관리자 계정에서 한 번의 승인 창으로 sshd 설치 · 시작 · 코디네이터의 키 받기 · 키 줄 쓰기(손으로 — UNKNOWN)
WM54|코디네이터가 없는 새 컴퓨터에서 설치기: 한 번의 승인 창으로 코디네이터 + 워커가 되고 /api/health 가 답한다(손으로 — UNKNOWN)
WM55|이미 있는 코디네이터를 가까이에서 찾으면 묻고 워커가 된다(손으로 — UNKNOWN)
WM56|코디네이터의 올리기: 도는 작업을 기다렸다가 서버 작업을 멈추고 새 판으로 바꾸고 판을 묻는다(손으로 — UNKNOWN)
WM92|승인 창은 모든 일에 한 번뿐이다(손으로 — UNKNOWN)
WM100|-Uninstall: rcm 이 깐 sshd 는 예라고 할 때만 지운다, 기본은 아니요(손으로 — UNKNOWN)
WM101|옮기기를 시작하려는데 워커가 도는 작업이 켜져 있다: 끄고 끝낸 뒤 옮기고 실행 전 상태로 돌아온다(손으로 — UNKNOWN)
WM104|설치기가 깐 sshd 의 OpenSSH-Server-In-TCP 규칙의 프로필이 Private · Domain 뿐이다(손으로 — UNKNOWN)
WM105|관리자 계정의 키 줄이 administrators_authorized_keys 에 들어가고 ACL 이 SYSTEM · Administrators 뿐이다(손으로 — UNKNOWN)
WM108|올리기로 Python 경로가 바뀐 Windows 메인에 맥이 닿는다(손으로 — UNKNOWN)
WM115|sshd 를 설치하다 끊긴 뒤 다시 실행하면 이어 간다(손으로 — UNKNOWN)
WM137|-Uninstall 의 승인 창에서 아니요: 아무것도 지우지 않는다(손으로 — UNKNOWN)
WM157|관리자 계정에서 rcm leave 뒤 설치기를 다시 실행하면 관리자 키 파일의 rcm 줄만 빠진다(손으로 — UNKNOWN)
WM159|승격된 자식의 명령 줄에 해시가 있고 그 밖의 사용자 쓰기 파일을 읽지 않는다(진짜 승인 창 — UNKNOWN)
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
  local pid
  for pid in "${PIDS[@]:-}"; do
    [ -n "$pid" ] || continue
    kill "$pid" 2>/dev/null || true
  done
}
trap stop_all EXIT

# ── 이 PC 에서 NTFS 의 진짜 파일로 옮기기 ────────────────────────────────
# 가짜 세계는 「작업 없음」 이라고 답한다. 이름 바꾸기와 같은 볼륨 판정과 파일 잠금은 진짜다.
cat >"$OUT/move_live.py" <<'EOF'
import hashlib
import json
import os
import sys
from pathlib import Path

from remote_ci_monitor import paths, win_move, winfiles

home = Path(os.environ["USERPROFILE"])
local = Path(os.environ["LOCALAPPDATA"])
mode = sys.argv[1]


class World:
    def __init__(self, die_after: int | None) -> None:
        self.renamed = 0
        self.die_after = die_after
        self.seen_marker_first = None

    def same_volume(self, a, b):
        return os.stat(a).st_dev == os.stat(b).st_dev

    def task_state(self, label):
        return None

    def task_check(self, label, configs):
        return "ok", ""

    def task_set_enabled(self, label, enabled):
        pass

    def task_end(self, label):
        return True

    def task_run(self, label):
        return True

    def task_retarget(self, label, config):
        pass

    def idle(self):
        return "idle", "idle"

    def take_locks(self):
        release = lambda: None  # noqa: E731
        release.release_data = lambda: None
        return release

    def rename(self, src, dst):
        if self.seen_marker_first is None:
            marker = local / paths.ROOT_NAME / paths.MOVING_FILE
            self.seen_marker_first = marker.is_file()
            Path(os.environ["M17_OUT"], "marker-first.txt").write_text(str(self.seen_marker_first))
            phase = json.loads(marker.read_text("utf-8")).get("phase") if marker.is_file() else None
            Path(os.environ["M17_OUT"], "marker-phase.txt").write_text(str(phase))  # WM131: 일지의 단계
        if self.die_after is not None and self.renamed >= self.die_after:
            os._exit(9)  # 강제 종료 — 어떤 정리도 돌지 않는다
        self.renamed += 1
        winfiles.rename(src, dst)

    def now(self):
        return 0.0

    def sleep(self, seconds):
        pass


def tree(root):
    out = {}
    if root.exists():
        for p in sorted(root.rglob("*")):
            if p.is_file() and p.name not in (win_move.MOVED_NOTE, paths.MOVING_FILE):
                out[p.name + ":" + hashlib.sha256(p.read_bytes()).hexdigest()[:16]] = 1
    return out


spec = win_move.Spec(home=home, local=local)
OLD = [
    home / ".config" / "rcm",
    home / ".local" / "share" / "rcm-worker",
    home / ".local" / "state" / "rcm",
    home / ".cache" / "rcm",
]  # 새 자리(LOCALAPPDATA)도 이 시험 홈 안에 있어서 홈 전체를 훑으면 새 파일이 섞인다


def old_tree():
    out = {}
    for root in OLD:
        out.update(tree(root))
    return out


if mode == "make":
    for rel, data in (
        ((".config", "rcm", "worker.toml"), b'server = "http://m:8787"\n'),
        ((".local", "share", "rcm-worker", "token"), b"secret"),
        ((".local", "share", "rcm-worker", "jobs", "a.txt"), b"a" * 1000),
        ((".local", "state", "rcm", "submissions.json"), b"{}"),
        ((".cache", "rcm", "follow.json"), b"{}"),
    ):
        p = home.joinpath(*rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    Path(os.environ["M17_OUT"], "before.json").write_text(json.dumps(sorted(old_tree())))
elif mode == "die":
    out = win_move.run(spec, World(int(sys.argv[2])))
    sys.exit(0)  # 여기에 오면 죽지 않은 것이다
elif mode == "finish":
    out = win_move.run(spec, World(None))
    Path(os.environ["M17_OUT"], "finish.json").write_text(
        json.dumps({"code": out.code, "lines": out.lines, "moved": out.moved})
    )
    sys.exit(out.code)
elif mode == "after":
    before = set(json.loads(Path(os.environ["M17_OUT"], "before.json").read_text()))
    after = set(tree(local / paths.ROOT_NAME))
    left = set(old_tree())
    print(json.dumps({"lost": sorted(before - after), "left_behind": sorted(left & before)}))
EOF

run_py() {
  env "${ISO[@]}" M17_OUT="$(win_path "$OUT")" "$PY" "$@"
}

if ! "$PY" -c "import sys; sys.exit(0 if sys.platform == 'win32' else 1)"; then
  unknown WM69 "this is not Windows — the move on a real NTFS was not run"
  unknown WM131 "this is not Windows — the move on a real NTFS was not run"
else
  run_py "$OUT/move_live.py" make >"$OUT/make.log" 2>&1 || fail WM69 "could not make the old layout (see out/make.log)"
  run_py "$OUT/move_live.py" die 2 >"$OUT/die.log" 2>&1
  died=$?
  if [ "$died" != 9 ]; then
    fail WM69 "the forced end did not happen (exit $died)"
  else
    run_py "$OUT/move_live.py" finish >"$OUT/finish.log" 2>&1
    finished=$?
    verdict=$(run_py "$OUT/move_live.py" after 2>"$OUT/after.err")
    if [ "$finished" = 0 ] && echo "$verdict" | grep -q '"lost": \[\]' && echo "$verdict" | grep -q '"left_behind": \[\]'; then
      pass WM69 "killed after 2 renames, run again: nothing lost, nothing left behind ($verdict)"
    else
      fail WM69 "finish exit $finished, $verdict"
    fi
  fi
  if [ "$(cat "$OUT/marker-first.txt" 2>/dev/null)" = "True" ]     && [ "$(cat "$OUT/marker-phase.txt" 2>/dev/null)" = "moving" ]     && [ ! -e "$D/home/local/rcm/.moving.json" ]; then
    pass WM131 "the marker (phase moving) was there before the first rename and is gone after the move"
  else
    fail WM131 "marker-first=$(cat "$OUT/marker-first.txt" 2>/dev/null) phase=$(cat "$OUT/marker-phase.txt" 2>/dev/null) marker-left=$([ -e "$D/home/local/rcm/.moving.json" ] && echo yes || echo no)"
  fi
fi

# ── 손으로 할 것 ───────────────────────────────────────────────────────
for id in WM34 WM54 WM55 WM56 WM92 WM100 WM101 WM104 WM105 WM108 WM115 WM137 WM157 WM159; do
  unknown "$id" "needs a real administrator prompt, task scheduler or OpenSSH server — run by hand, see docs/usage.md"
done
# 손으로 하는 순서가 쓸 시험용 이름과 포트 — 운영의 작업 이름 · 8787 이 아니다. 환경 변수로 바꾼다
M17_TASK_PREFIX=${M17_TASK_PREFIX:-com.rcm-devtest.m17pr9.${NAME}}
M17_PORT=${M17_PORT:-8791}
case "$M17_PORT" in 8787 | "" | *[!0-9]*) die "M17_PORT must be a number other than 8787 (this is not production)" ;; esac
cat >"$OUT/by-hand.txt" <<EOF
Windows 11, 일반 창(관리자 아님). 시험용 계정, 시험용 작업 이름(${M17_TASK_PREFIX}.server · ${M17_TASK_PREFIX}.worker),
시험용 포트 ${M17_PORT} 만 쓴다. 운영의 작업 이름과 8787 에는 닿지 않는다.
1. WM54  rcm-install-windows.cmd -Role coordinator-worker (서버 설정의 port = ${M17_PORT}) → 승인 창 한 번, /api/health 가 새 판으로 답함.
2. WM56  더 새 릴리스의 파일을 같은 컴퓨터에서 실행 → 도는 잡이 끝나길 기다린 뒤 판이 바뀜.
3. WM34 · WM105  관리자 계정에서 -Role worker, OpenSSH 물음에 예 → 승인 창 한 번,
   %ProgramData%\ssh\administrators_authorized_keys 에 rcm 줄 하나(ACL: SYSTEM · Administrators).
4. WM100 · WM137  -Uninstall → 승인 창에서 아니요: 아무것도 지우지 않음. 예: sshd 물음의 기본은 아니요.
5. WM157  rcm leave 뒤 설치기를 다시 실행 → rcm 줄만 빠짐. rcm setup --apply-ssh-key 로도 바꿔 본다.
6. 끝낸 뒤 시험용 작업을 치운다: schtasks /Delete /TN ${M17_TASK_PREFIX}.server /F  (그리고 .worker)
EOF
pass CLEANUP "nothing was started, so nothing is left"

# ── 끝 ─────────────────────────────────────────────────────────────────
echo "evidence: $D/out"
if grep -q '^FAIL' "$SUMMARY"; then exit 1; fi
if grep -q '^UNKNOWN' "$SUMMARY"; then exit 3; fi
exit 0
