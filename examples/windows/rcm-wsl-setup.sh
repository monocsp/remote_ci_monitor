#!/usr/bin/env bash
# install-rcm-worker.ps1 이 배포판 안에서 시키는 일. Windows 쪽이 이 파일을 표준 입력으로 보낸다
# (`wsl --exec bash -s -- <명령> <인자>`). 사람이 직접 부를 일은 없다.
#
# 명령마다 몇 번을 다시 불러도 같다. 있는 것은 그대로 두고 없는 것만 더한다.
# `rcm-wsl::이름=값` 줄은 Windows 쪽이 읽고, 나머지 줄은 그대로 사람에게 보인다.
# 종료 코드는 되었으면 0, 안 되었으면 1 이다.
#
# root 로 부르는 것: new-user · packages · linger · clock. 나머지는 워커를 돌릴 사용자로 부른다.
# sudo 는 쓰지 않는다. 암호를 묻지 않으려고 Windows 쪽이 `wsl --user root` 로 부른다.
set -uo pipefail

REPO_URL=https://github.com/monocsp/remote_ci_monitor.git
UNIT=rcm-worker.service
# 이 레포의 Linux 검사 잡이 쓰는 것. 판을 올릴 때는 발행자의 체크섬 파일에서 값을 옮긴다
#   https://nodejs.org/dist/v<판>/SHASUMS256.txt
#   https://github.com/gitleaks/gitleaks/releases/download/v<판>/gitleaks_<판>_checksums.txt
#   https://static.rust-lang.org/rustup/archive/<판>/x86_64-unknown-linux-gnu/rustup-init.sha256
NODE_VERSION=22.23.5
NODE_SHA256=cdeb8670a0c81f51b4dc4ac61919f9b1ad917b304bf8221eb939570663d240f8
GITLEAKS_VERSION=8.30.1
GITLEAKS_SHA256=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
RUSTUP_VERSION=1.29.3
RUSTUP_SHA256=b1c8cb14e30889e7e2999e6b69e62d9e9b9ffc0f4df8180564d306d9680e6c55
# rust/rust-toolchain.toml 의 핀과 같다(시험이 맞춘다)
RUST_TOOLCHAIN=1.100.1
# https://www.google.com/linuxrepositories/
CHROME_KEY=EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796

work=""

put() { printf 'rcm-wsl::%s=%s\n' "$1" "$2"; }
fail() { echo "$*"; exit 1; }

clean_path() {  # WSL 은 Windows 의 PATH 를 뒤에 붙인다. 그쪽의 node.exe 를 Linux 도구로 세지 않는다
  local part out="$HOME/.local/bin:$HOME/.cargo/bin" IFS=:
  for part in $PATH; do
    case "$part" in /mnt/*|"") ;; *) out="$out:$part" ;; esac
  done
  PATH=$out
  export PATH
}

scratch() {
  [ -n "$work" ] && return
  work=$(mktemp -d) || fail "no temporary folder"
  trap 'rm -rf "${work:?}"' EXIT
}

fetch() {  # fetch <주소> <sha256> <받을 자리>
  curl -fsSL --retry 3 -o "$3" "$1" || fail "could not download $1"
  echo "$2  $3" | sha256sum -c - >/dev/null 2>&1 || fail "the checksum of $1 is wrong; it was not used"
}

need_x86_64() {
  [ "$(uname -m)" = x86_64 ] || fail "the tools for the Linux checks are pinned for x86_64 only (this is $(uname -m))"
}

user_bus() {  # `wsl --exec` 로 들어오면 로그인 세션이 없다
  local dir
  dir=/run/user/$(id -u)
  if [ -d "$dir" ]; then
    export XDG_RUNTIME_DIR="$dir" DBUS_SESSION_BUS_ADDRESS="unix:path=$dir/bus"
  fi
}

# ── root ─────────────────────────────────────────────────────────────────────

conf_set() {  # conf_set <파일> <절> <키> <값>: 그 줄만 바꾸고 나머지는 둔다
  local next
  next=$(awk -v s="$2" -v k="$3" -v v="$4" '
    /^[[:space:]]*\[/ {
      inside = ($0 ~ ("^[[:space:]]*\\[" s "\\]")); print
      if (inside && !done) { print k "=" v; done = 1 }
      next }
    inside && $0 ~ ("^[[:space:]]*" k "[[:space:]]*=") { next }
    { print }
    END { if (!done) print "\n[" s "]\n" k "=" v }' "$1") || return 1
  printf '%s\n' "$next" >"$1"
}

cmd_wsl_conf() {  # <파일> <사용자>
  touch "$1" && conf_set "$1" boot systemd true && conf_set "$1" user default "$2"
}

cmd_new_user() {  # <wsl.conf> <이름>: 이 설치가 막 만든 배포판에서만 부른다
  local name
  # 첫 부팅의 cloud-init 이 사용자를 만들 수 있다. 끝나기를 기다렸다가 본다
  if command -v cloud-init >/dev/null 2>&1; then timeout 180 cloud-init status --wait >/dev/null 2>&1; fi
  name=$(getent passwd | awk -F: '$3 >= 1000 && $3 < 60000 && $7 !~ /(nologin|false)$/ { print $1; exit }')
  if [ -z "$name" ]; then
    name=$2
    # 암호를 만들지 않는다. 암호로는 들어올 수 없고 sudo 도 못 쓴다. CI 잡이 이 사용자로 돈다
    useradd --create-home --user-group --shell /bin/bash "$name" || fail "could not create the user $name"
    echo "created the Linux user $name (no password, no sudo)"
  fi
  cmd_wsl_conf "$1" "$name" || fail "could not write $1"
  put user "$name"
}

apt_get() {
  DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1 apt-get -q -o DPkg::Lock::Timeout=300 "$@"
}

install_packages() {
  local p missing=""
  for p in "$@"; do
    [ "$(dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null)" = installed ] || missing="$missing $p"
  done
  if [ -z "$missing" ]; then
    echo "already installed: $*"
    return
  fi
  echo "installing:$missing"
  local try
  for try in 1 2 3; do  # 새 배포판은 첫 부팅에 스스로 apt 를 돌린다. 그 잠금이 풀릴 때까지
    apt_get update >/dev/null && break
    [ "$try" = 3 ] && fail "apt-get update failed"
    sleep 20
  done
  # shellcheck disable=SC2086
  apt_get install -y --no-install-recommends $missing >/dev/null || fail "apt-get install failed:$missing"
}

cmd_packages() {  # [checks]
  install_packages python3 python3-venv pipx git curl ca-certificates procps
  [ "${1:-}" = checks ] || return 0
  need_x86_64
  install_packages jq build-essential xz-utils gnupg
  scratch

  local have
  have=$(node --version 2>/dev/null)
  case "$have" in
    v22.*|v2[3-9].*|v[3-9][0-9].*) echo "node $have is there" ;;
    *)
      [ ! -e /usr/local/bin/node ] || fail "/usr/local/bin/node is $have; the checks need 22. Remove it and run again"
      echo "installing node $NODE_VERSION"
      fetch "https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-linux-x64.tar.xz" "$NODE_SHA256" "$work/node"
      tar -xJf "$work/node" -C /usr/local --strip-components=1 --no-same-owner \
        --exclude='*/CHANGELOG.md' --exclude='*/LICENSE' --exclude='*/README.md' || fail "could not unpack node"
      ;;
  esac

  if gitleaks git --help >/dev/null 2>&1; then  # 8.19 보다 낡으면 `git` 명령이 없다
    echo "gitleaks $(gitleaks version) is there"
  else
    echo "installing gitleaks $GITLEAKS_VERSION"
    fetch "https://github.com/gitleaks/gitleaks/releases/download/v$GITLEAKS_VERSION/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" \
      "$GITLEAKS_SHA256" "$work/gitleaks.tgz"
    tar -xzf "$work/gitleaks.tgz" -C "$work" gitleaks && install -m 755 "$work/gitleaks" /usr/local/bin/gitleaks \
      || fail "could not install gitleaks"
  fi

  if command -v google-chrome >/dev/null 2>&1; then
    echo "$(google-chrome --version 2>/dev/null) is there"
  else
    install_chrome
  fi
}

install_chrome() {
  echo "installing Google Chrome from Google's signed apt repository"
  local ring=/usr/share/keyrings/google-chrome.gpg list=/etc/apt/sources.list.d/google-chrome.sources
  curl -fsSL --retry 3 -o "$work/key" https://dl.google.com/linux/linux_signing_key.pub \
    || fail "could not download Google's signing key"
  mkdir -m 700 "$work/gpg" || fail "no temporary folder"
  gpg --homedir "$work/gpg" --batch --quiet --import "$work/key" 2>/dev/null
  # 받은 파일의 다른 키는 버리고 지문이 맞는 열쇠 하나만 쓴다. 없으면 파일이 비어서 멈춘다
  gpg --homedir "$work/gpg" --batch --yes --output "$work/ring" --export "$CHROME_KEY" 2>/dev/null
  [ -s "$work/ring" ] || fail "Google's signing key does not have the fingerprint $CHROME_KEY; Chrome was not installed"
  install -m 644 "$work/ring" "$ring" || fail "could not write $ring"
  cat >"$list" <<LIST || fail "could not write $list"
Types: deb
URIs: https://dl.google.com/linux/chrome-stable/deb/
Suites: stable
Components: main
Architectures: amd64
Signed-By: $ring
LIST
  install_packages google-chrome-stable
}

cmd_linger() {  # <사용자>: 아무도 로그인하지 않아도 배포판이 뜰 때 그 사용자의 서비스가 뜬다
  local uid i
  uid=$(id -u "$1") || fail "no such user: $1"
  loginctl enable-linger "$1" || fail "loginctl enable-linger $1 failed"
  for i in $(seq 30); do
    [ -S "/run/user/$uid/bus" ] && return 0
    sleep 1
  done
  fail "systemd did not start the services of $1 within 30 seconds"
}

cmd_clock() {
  # WSL 은 배포판의 시계를 Windows 에 맞춘다. timesyncd 까지 맞추면 둘이 시계를 서로 당긴다.
  # 2026-12-03 실측(WSL2 커널 6.18.58.1): 100초에 세 번, 약 2.5초씩 뒤로 뛰었고 시간을 재는 시험이
  # 깨졌다. timesyncd 를 끄면 100초에 0번이었다(한 번씩 쟀다)
  local unit=systemd-timesyncd
  if ! systemctl is-enabled --quiet $unit 2>/dev/null && ! systemctl is-active --quiet $unit; then
    echo "the clock follows Windows only ($unit is off)"
    return 0
  fi
  systemctl disable --now $unit 2>/dev/null
  if systemctl is-active --quiet $unit; then fail "could not turn $unit off"; fi
  echo "turned off $unit in this distribution: Windows already sets its clock, and both at once make it jump back"
  echo "to undo that, as root: systemctl enable --now $unit"
}

# ── 워커를 돌릴 사용자 ───────────────────────────────────────────────────────

rcm_field() {  # rcm_field <키>: `rcm version --json` 에서. 없으면 빈 줄
  rcm version --json 2>/dev/null | python3 -c '
import json, sys
try:
    doc = json.load(sys.stdin)
except ValueError:
    sys.exit()
value = (doc.get("follow") or {}).get(sys.argv[1]) or doc.get(sys.argv[1]) or ""
print(value if isinstance(value, str) else "")' "$1"
}

# worker.toml 에는 token 과 pair_secret 이 들어 있다. 이 스크립트는 필요한 값 하나만 읽고,
# 파일이나 그 줄을 화면에 내보내지 않는다. 파서의 오류 글도 줄을 실을 수 있어 버린다
worker_value() {  # worker_value <키> <없을 때>: 주소의 계정은 빼고, 줄을 끊는 값은 ? 로 바꾼다
  python3 -c '
import re, sys, tomllib
with open(sys.argv[1], "rb") as f:
    value = str(tomllib.load(f).get(sys.argv[2], sys.argv[3]))
print(re.sub("//[^/]*@", "//", value) if value.isprintable() else "?")' \
    "$HOME/.config/rcm/worker.toml" "$1" "$2" 2>/dev/null
}
worker_pool() { worker_value pool default; }

cmd_state() {
  local i state=""
  put uid "$(id -u)"
  put user "$(id -un)"
  for i in $(seq 30); do
    state=$(systemctl is-system-running 2>/dev/null)
    case "$state" in running|degraded|offline|unknown) break ;; esac
    sleep 1
  done
  put systemd "$state"
  if [ -f "$HOME/.config/rcm/worker.toml" ]; then
    put paired yes
    put pool "$(worker_pool)"
    put server "$(worker_value server "")"
  else
    put paired no
  fi
  put rcm "$(rcm_field installed)"
  # 사람이 먼저 띄워 둔 연결 대기. 둘을 같이 띄우면 코드가 둘이 된다
  put knock "$(pgrep -u "$(id -u)" -f 'setup --role worker --knock' | sed -n 1p)"
}

cmd_same() {  # <주소>: 그 서버가 이 워커와 짝지은 코디네이터인가. yes · no · unknown
  local py answer=""
  # rcm 이 깔린 파이썬으로 워커가 하는 것과 같은 hello 를 보낸다. 토큰은 보내지 않는다. 손으로 만든
  # 토큰에는 짝지은 비밀이 없고, 다른 판의 rcm 이면 이 함수가 없을 수 있다. 그러면 모르는 것이다
  py=$(sed -n '1s/^#!//p' "$(command -v rcm)" 2>/dev/null)
  case "$py" in
    */python*) answer=$("$py" -I -c '
import sys, tomllib
from remote_ci_monitor import client
from remote_ci_monitor.core import pairing
with open(sys.argv[1], "rb") as f:
    pair_id, k = pairing.parse_pair_secret(tomllib.load(f).get("pair_secret"))
verdict = client.pair_hello(sys.argv[2], pair_id, k).verdict
print({"ok": "yes", "mismatch": "no"}.get(verdict, ""))' "$HOME/.config/rcm/worker.toml" "$1" 2>/dev/null) ;;
  esac
  put same "${answer:-unknown}"
}

cmd_rcm() {  # <판>: 코디네이터가 도는 판의 릴리스 태그
  local have
  have=$(rcm_field installed)
  if [ "$have" = "$1" ]; then
    echo "rcm $1 is there"
    return 0
  fi
  echo "installing rcm $1${have:+ (found $have)}"
  pipx install --force "git+${REPO_URL%.git}@v$1" || fail "could not install rcm $1 from its release tag v$1"
  have=$(rcm_field installed)
  [ "$have" = "$1" ] || fail "rcm says it is ${have:-missing} after installing $1"
}

cmd_reach() {  # <코디네이터>
  curl -fsS --max-time 10 -o /dev/null "$1/api/health" \
    || fail "Windows reaches $1 but this distribution does not"
}

cmd_knock() {  # <코디네이터> <풀 또는 ->
  local pool=()
  [ "$2" = - ] || pool=(--pool "$2")
  # 창을 닫거나 Ctrl-C 를 누르면 Windows 쪽이 이 번호로 끝낸다. exec 라 번호가 그대로다
  user_bus
  put pid $$
  exec rcm setup --role worker --knock --server "$1" ${pool[@]+"${pool[@]}"}
}

cmd_aside() {  # 다른 풀로 짝지은 설정을 치운다. 지우지 않는다
  local conf=$HOME/.config/rcm/worker.toml staged=$HOME/.config/rcm/service/$UNIT stamp
  user_bus
  if systemctl --user is-active --quiet $UNIT; then
    fail "a worker is running with those settings and may have a job, so nothing was changed"
  fi
  systemctl --user stop $UNIT 2>/dev/null  # 켜지다 죽기를 되풀이하던 것
  stamp=$(date +%Y%m%d-%H%M%S)
  mv "$conf" "$conf.$stamp" || fail "cannot move $conf"
  # setup 은 이 파일이 있어도 시작하지 않는다
  if [ -f "$staged" ]; then mv "$staged" "$staged.$stamp" || fail "cannot move $staged"; fi
  echo "the old settings are now $conf.$stamp (they hold a token; do not share the file)"
}

cmd_rust() {
  need_x86_64
  if [ ! -x "$HOME/.cargo/bin/rustup" ]; then
    scratch
    echo "installing rustup $RUSTUP_VERSION with Rust $RUST_TOOLCHAIN"
    fetch "https://static.rust-lang.org/rustup/archive/$RUSTUP_VERSION/x86_64-unknown-linux-gnu/rustup-init" \
      "$RUSTUP_SHA256" "$work/rustup-init"
    chmod +x "$work/rustup-init"
    "$work/rustup-init" -y --no-modify-path --profile minimal --default-toolchain "$RUST_TOOLCHAIN" >/dev/null 2>&1 \
      || fail "rustup-init failed"
  fi
  # 있으면 아무것도 받지 않는다. rustup 이 배포 목록의 체크섬으로 확인한다
  "$HOME/.cargo/bin/rustup" toolchain install "$RUST_TOOLCHAIN" --profile minimal --no-self-update >/dev/null 2>&1 \
    || fail "could not install Rust $RUST_TOOLCHAIN"
  echo "Rust $RUST_TOOLCHAIN is there"
}

add_repository() {  # 워커가 이 레포를 받아 올 수 있게. 있는 항목은 고치지 않는다
  local conf=$1 have
  have=$(python3 -c '
import sys, tomllib
with open(sys.argv[1], "rb") as f:
    repos = tomllib.load(f).get("repos", [])
print(next((r.get("url", "?") for r in repos if r.get("name") == "rcm"), ""))' "$conf" 2>/dev/null) \
    || fail "cannot read $conf"
  if [ -z "$have" ]; then
    printf '\n[[repos]]\nname = "rcm"\nurl = "%s"\n' "$REPO_URL" >>"$conf" || fail "cannot write $conf"
    echo "added the repository rcm to $conf"
    changed=yes
  elif [ "$have" != "$REPO_URL" ]; then
    put note "the repository named rcm in $conf is $have; it was left as it is"
  fi
}

cmd_service() {  # <풀> [checks]
  local conf=$HOME/.config/rcm/worker.toml staged=$HOME/.config/rcm/service/$UNIT
  local units=$HOME/.config/systemd/user drop changed=""
  drop=$units/$UNIT.d/10-rcm-wsl.conf
  [ -f "$conf" ] || fail "$conf is missing; pair first"
  # 토큰은 코디네이터에서 풀에 묶인다. 다른 풀이면 남의 잡(배포도)이 이 컴퓨터로 온다
  [ "$(worker_pool)" = "$1" ] || fail "this computer is paired for the pool '$(worker_pool)', not '$1'; the worker was not started"
  user_bus
  [ "${2:-}" = checks ] && add_repository "$conf"

  mkdir -p "$units/$UNIT.d" || fail "cannot write $units"
  if [ ! -f "$units/$UNIT" ]; then
    if [ ! -f "$staged" ]; then
      mkdir -p "${staged%/*}"
      rcm init worker --service-file "$staged" >/dev/null || fail "could not write the service file"
    fi
    cp "$staged" "$units/$UNIT" || fail "could not install the service"
    changed=yes
  fi
  # 유닛은 이 로그에 이어 쓴다. 폴더가 없으면 systemd 가 서비스를 209/STDOUT 으로 끝낸다
  local log
  while IFS= read -r log; do
    mkdir -p "${log%/*}" || fail "cannot make ${log%/*}"
  done < <(sed -n 's/^Standard[A-Z][a-z]*=append://p' "$units/$UNIT")
  # 유닛은 그대로 두고 PATH 만 덧씌운다. 잡은 이 PATH 를 물려받는다. rcm 이 깔린 폴더는 맨 뒤다.
  # /usr/lib/wsl/lib 에는 WSL 이 넣어 주는 nvidia-smi 가 있다. 없으면 웹에 GPU 가 안 나온다
  local want
  want=$(printf '%s\n' '# written by install-rcm-worker.ps1: the folders jobs find their tools in' '[Service]' \
    'Environment=PATH=%h/.cargo/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/usr/lib/wsl/lib:%h/.local/bin')
  if [ "$(cat "$drop" 2>/dev/null)" != "$want" ]; then
    printf '%s\n' "$want" >"$drop" || fail "cannot write $drop"
    changed=yes
  fi

  systemctl --user daemon-reload || fail "systemctl --user does not answer"
  systemctl --user enable $UNIT 2>/dev/null || fail "could not enable $UNIT"
  if systemctl --user is-active --quiet $UNIT; then
    # 다시 시작하면 도는 잡이 죽는다
    [ -z "$changed" ] || put note "the running worker was not restarted and does not see the change yet; when it has no job, run in the distribution: systemctl --user restart rcm-worker"
  else
    systemctl --user start $UNIT || fail "could not start $UNIT; see: journalctl --user -u rcm-worker"
  fi
}

cmd_verify() {  # [checks]: 실제로 본 것만 말한다
  local bad=0 pid again out code name value
  user_bus
  pid=$(systemctl --user show -p MainPID --value $UNIT 2>/dev/null)
  sleep 5  # 바로 죽는 서비스도 잠깐은 active 다
  again=$(systemctl --user show -p MainPID --value $UNIT 2>/dev/null)
  if systemctl --user is-active --quiet $UNIT && [ -n "$pid" ] && [ "$pid" != 0 ] && [ "$pid" = "$again" ]; then
    put ok "service|running, process $pid"
  else
    put fail "service|not running; see: journalctl --user -u rcm-worker, and ~/.local/state/rcm/worker.log"
    bad=1
  fi
  if systemctl --user is-enabled --quiet $UNIT && [ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" = yes ]; then
    put ok "starts with Ubuntu|service enabled, linger on"
  else
    put fail "starts with Ubuntu|the service is not enabled or linger is off"
    bad=1
  fi
  if systemctl is-active --quiet systemd-timesyncd; then
    put note "systemd-timesyncd runs next to Windows' own clock setting; the clock may jump back"
  else
    put ok "clock|set by Windows only"
  fi
  out=$(rcm worker --check 2>&1)
  code=$?
  printf '%s\n' "$out"
  if [ $code = 0 ]; then
    put ok "rcm worker --check|exit 0"
  else
    put fail "rcm worker --check|exit $code"
    bad=1
  fi
  put ok "pool|$(worker_pool)"
  value=$(rcm_field installed)
  if [ "$(rcm_field mode)" = follow ] && [ "$(rcm_field install)" = wheel ]; then
    put ok "rcm $value|set to follow the coordinator's version by itself"
  else
    put note "rcm $value does not follow the coordinator's version (pinned, or not installed from a release)"
  fi
  if [ "${1:-}" = checks ]; then
    # 서비스의 PATH 로, 잡이 찾는 것처럼 찾는다
    local path="$HOME/.cargo/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/usr/lib/wsl/lib:$HOME/.local/bin"
    for name in "node --version" "gitleaks version" "cargo +$RUST_TOOLCHAIN --version" "cc --version" \
      "jq --version" "git --version" "google-chrome --version"; do
      # shellcheck disable=SC2086
      if value=$(env -i HOME="$HOME" PATH="$path" $name 2>/dev/null | sed -n 1p) && [ -n "$value" ]; then
        put ok "${name%% *}|$value"
      else
        put fail "${name%% *}|not usable with the PATH of the service"
        bad=1
      fi
    done
  fi
  return $bad
}

cmd_remove() {  # 워커만 내린다. 설정(토큰이 들어 있다) · rcm · 도구 · 사용자는 둔다
  local units=$HOME/.config/systemd/user
  user_bus
  systemctl --user disable --now $UNIT 2>/dev/null
  if systemctl --user is-active --quiet $UNIT; then fail "the worker is still running"; fi
  rm -f "${units:?}/${UNIT:?}.d/10-rcm-wsl.conf"
  rmdir "${units:?}/${UNIT:?}.d" 2>/dev/null
  # setup 이 쓴 파일 그대로일 때만 지운다
  if cmp -s "$HOME/.config/rcm/service/$UNIT" "$units/$UNIT"; then rm -f "${units:?}/${UNIT:?}"; fi
  systemctl --user daemon-reload
  echo "the worker service is stopped and removed"
}

main() {
  local command=${1:-}
  shift
  exec 2>&1  # 한 줄기로 보낸다. 오류가 앞뒤 줄 사이에 제자리로 보인다
  clean_path
  case "$command" in
    state|same|rcm|reach|knock|aside|rust|service|verify|remove|packages|linger|clock) "cmd_$command" "$@" ;;
    new-user) cmd_new_user "$@" ;;
    wsl-conf) cmd_wsl_conf "$@" ;;
    *) fail "no such command: $command" ;;
  esac
}

main "$@" </dev/null; exit $?
