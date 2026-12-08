#!/bin/sh
# rcm-install.sh — 한 줄로 rcm 을 이 컴퓨터에 깐다 (M8, docs/m8-workplan.md §4.1 · §4.2).
#
#   curl --proto '=https' --tlsv1.2 -fsSL <이 릴리스의 주소>/rcm-install.sh | sh
#
# 이 스크립트가 하는 일은 받아서 확인하고 넘기는 데까지다. 설정 · 서비스 · 관리자 권한은 받은 wheel 안의
# Python 코드(`remote_ci_monitor.install`)가 맡는다. 순서:
#   1. root 가 아니어야 한다.  2. WSL 안이면 Windows 설치 줄을 가리킨다.
#   3. 임시 폴더(0700)를 만들고 어떻게 끝나든 지운다.  4. Python 3.11.4 이상을 찾는다.
#   5. 이 릴리스의 wheel 을 받아 GitHub 가 알려 주는 지문과 견준다.
#   6. 그 wheel 위에서 도는 Python 에 자식 프로세스로 넘기고 그 종료 코드로 끝난다.
#
# 본문 전체가 함수이고 마지막 줄만 `main "$@"` 다 — 파이프로 받다가 끊겨도 아무 명령도 돌지 않는다.
# 받은 것을 `exec` 로 바꾸지 않는다: 그래야 trap 이 늘 임시 폴더를 지운다.
# 출력은 영어다. 릴리스 커밋이 아래 RCM_VERSION 의 값을 찍는다(결정 575).

RCM_VERSION="@RCM_VERSION@"
RCM_REPO="monocsp/remote_ci_monitor"
RCM_API="https://api.github.com/repos/${RCM_REPO}/releases/tags"
RCM_DOWNLOAD="https://github.com/${RCM_REPO}/releases/download"
RCM_TMP=""

# 독립 Python(python-build-standalone) — 릴리스 커밋이 태그 · 판 · target 마다의 sha256 을 찍는다.
# 찍지 않은 사본은 쓰지 못하고 그렇다고 말한다. 이 Python 은 설치 프로그램 자신만 쓴다(관리자 권한 없음).
PY_BUILD="@PY_BUILD@"
PY_VERSION="@PY_VERSION@"
PY_SHA256_aarch64_apple_darwin="@PY_SHA256_aarch64-apple-darwin@"
PY_SHA256_x86_64_apple_darwin="@PY_SHA256_x86_64-apple-darwin@"
PY_SHA256_x86_64_unknown_linux_gnu="@PY_SHA256_x86_64-unknown-linux-gnu@"
PY_SHA256_aarch64_unknown_linux_gnu="@PY_SHA256_aarch64-unknown-linux-gnu@"
PY_DOWNLOAD="https://github.com/astral-sh/python-build-standalone/releases/download"

say() { printf '%s\n' "$*" >&2; }

die() {
    code="$1"
    shift
    say "rcm-install: $*"
    exit "$code"
}

# 내가 만든 폴더만 지운다 — 이름은 만들기 전에 정해 두므로 만들다 끊겨도 여기서 지워진다. 남이
# 먼저 만들어 둔 이름이면(소유자가 다르거나 심링크) 건드리지 않는다.
cleanup() {
    if [ -n "$RCM_TMP" ] && [ -d "$RCM_TMP" ] && [ ! -L "$RCM_TMP" ] && [ -O "$RCM_TMP" ]; then
        rm -rf "$RCM_TMP"
    fi
}

# 1 단계 — root 로는 깔지 않는다. 사용자의 서비스 · 홈에 깔기 때문이다.
check_not_root() {
    if [ "$(id -u)" = "0" ]; then
        die 2 "rcm-install must not run as root — run it as the user who will use rcm"
    fi
}

# 2 단계 — WSL 안이면 Windows 쪽 설치 줄이 맞다. `--server` 를 준 한 번 실행은 통과한다.
check_not_wsl() {
    proc="${RCM_INSTALL_PROC_VERSION:-/proc/version}"
    if [ -r "$proc" ] && grep -qi microsoft "$proc" 2>/dev/null; then
        for word in "$@"; do
            if [ "$word" = "--server" ]; then
                return 0
            fi
        done
        say "rcm-install: this is WSL — install the worker from Windows with install-rcm-worker.ps1"
        say "(see docs/windows.md); or pass --server <url> to install inside WSL"
        exit 2
    fi
}

# 4 단계 — hashlib.scrypt · venv · ensurepip 가 있는 Python 3.11.4 이상.
python_ok() {
    "$1" -I -c 'import sys, hashlib, venv, ensurepip
hashlib.scrypt
sys.exit(0 if sys.version_info >= (3, 11, 4) else 1)' >/dev/null 2>&1
}

find_python() {
    # macOS 의 /usr/bin/python3 는 Command Line Tools 의 shim 이다 — 절대 실행하지 않는다
    # (시험만 RCM_INSTALL_CLT_SHIM 으로 그 자리를 바꾼다)
    shim="${RCM_INSTALL_CLT_SHIM:-/usr/bin/python3}"
    for name in python3.13 python3.12 python3.11 python3; do
        path=$(command -v "$name" 2>/dev/null) || continue
        if [ "$(uname -s)" = "Darwin" ] && [ "$path" = "$shim" ]; then
            continue
        fi
        if python_ok "$path"; then
            printf '%s\n' "$path"
            return 0
        fi
    done
    return 1
}

# 이 컴퓨터의 독립 Python target — 64 비트 macOS, glibc 의 64 비트 Linux 뿐이다
libc_is_glibc() {
    libc_out=$( (ldd --version 2>&1 || true) | head -n 3)
    case "$libc_out" in
        *musl*) return 1 ;;
        *GNU*libc* | *GLIBC* | *glibc*) return 0 ;;
    esac
    getconf GNU_LIBC_VERSION >/dev/null 2>&1
}

detect_target() {
    case "$(uname -s)/$(uname -m)" in
        Darwin/arm64 | Darwin/aarch64) printf 'aarch64-apple-darwin\n' ;;
        Darwin/x86_64) printf 'x86_64-apple-darwin\n' ;;
        Linux/x86_64 | Linux/amd64) libc_is_glibc && printf 'x86_64-unknown-linux-gnu\n' ;;
        Linux/aarch64 | Linux/arm64) libc_is_glibc && printf 'aarch64-unknown-linux-gnu\n' ;;
        *) return 1 ;;
    esac
}

file_sha256() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d ' ' -f 1
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | cut -d ' ' -f 1
    elif command -v openssl >/dev/null 2>&1; then
        openssl dgst -sha256 "$1" | sed 's/^.*= *//'
    else
        return 1
    fi
}

# 3 단계의 둘째 길 — Python 이 없으면 이 target 의 독립 Python 을 임시 폴더에 받아 지문을 보고 푼다.
# 성공하면 py 에 그 python3 의 경로를 두고 파이썬 쪽이 복사할 자리를 환경 변수로 알린다.
get_standalone_python() {
    target=$(detect_target) || {
        die 1 "no Python build for $(uname -sm) (needs 64-bit macOS or Linux with glibc) — install Python 3.11.4 or newer and run this line again"
    }
    case "$PY_BUILD$PY_VERSION" in
        *"@"* | "")
            die 1 "this copy has no Python build stamped — install Python 3.11.4 or newer and run this line again"
            ;;
    esac
    var="PY_SHA256_$(printf '%s' "$target" | tr '-' '_')"
    eval "want=\${$var}"
    case "$want" in
        "" | *"@"*) die 1 "this copy has no Python checksum for ${target} — install Python 3.11.4 or newer and run this line again" ;;
    esac
    archive="cpython-${PY_VERSION}+${PY_BUILD}-${target}-install_only.tar.gz"
    fetch "${PY_DOWNLOAD}/${PY_BUILD}/${archive}" "$RCM_TMP/$archive" \
        || die 1 "cannot download Python for ${target} — install Python 3.11.4 or newer and run this line again"
    got=$(file_sha256 "$RCM_TMP/$archive") || die 1 "cannot read the downloaded Python"
    if [ "$got" != "$want" ]; then
        die 1 "the downloaded Python does not match this release's checksum — nothing was installed"
    fi
    (umask 077 && mkdir "$RCM_TMP/py") || die 1 "cannot make a temporary folder"
    tar -xzf "$RCM_TMP/$archive" -C "$RCM_TMP/py" || die 1 "cannot unpack the downloaded Python"
    py="$RCM_TMP/py/python/bin/python3"
    python_ok "$py" || die 1 "the downloaded Python does not run here — install Python 3.11.4 or newer and run this line again"
    RCM_INSTALL_STANDALONE="$RCM_TMP/py/python"
    RCM_INSTALL_PY_VERSION="$PY_VERSION"
    RCM_INSTALL_PY_TARGET="$target"
    export RCM_INSTALL_STANDALONE RCM_INSTALL_PY_VERSION RCM_INSTALL_PY_TARGET
    say "using a standalone Python ${PY_VERSION} for ${target}"
}

# 5 단계 — 릴리스 JSON 에서 wheel 의 주소와 지문을 읽는다. 이름은 정확히 맞아야 하고 주소는 이
# 릴리스의 내려받기 폴더로 시작해야 한다. 출력: "<주소> <sha256>"
read_release() {
    "$1" -I -c '
import json, sys
doc = json.load(open(sys.argv[1], encoding="utf-8"))
name, prefix = sys.argv[2], sys.argv[3]
for a in doc.get("assets") or []:
    if a.get("name") != name:
        continue
    url, digest = a.get("browser_download_url") or "", a.get("digest") or ""
    if not url.startswith(prefix) or not digest.startswith("sha256:"):
        sys.exit(3)
    print(url, digest[len("sha256:"):])
    sys.exit(0)
sys.exit(4)
' "$2" "$3" "$4"
}

sha256_of() {
    "$1" -I -c '
import hashlib, sys
print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())
' "$2"
}

# 다른 곳으로 넘기는 응답도 https 만 따른다 — 릴리스 JSON 이 지문의 출처라서 이것도 검사 대상이다
fetch() {
    curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fsSL -o "$2" "$1"
}

main() {
    # 처음 걸어 둔다 — 임시 폴더는 아래에서 이름을 정한 뒤에 만들고 cleanup 은 없으면 아무것도 안 한다
    trap cleanup EXIT INT TERM HUP
    wheel=""
    # `--wheel FILE` 만 가려내고 나머지 인자는 따옴표로 싸지 않고 순서대로 뒤로 돌려 보낸다
    # (인자에 줄바꿈이나 따옴표가 있어도 그대로 간다)
    left=$#
    while [ "$left" -gt 0 ]; do
        case "$1" in
            --wheel)
                [ "$left" -ge 2 ] || die 2 "--wheel needs a file"
                wheel="$2"
                shift 2
                left=$((left - 2))
                ;;
            *)
                set -- "$@" "$1"
                shift
                left=$((left - 1))
                ;;
        esac
    done

    check_not_root
    check_not_wsl "$@"

    case "$RCM_VERSION" in
        "" | "@"*)
            die 1 "this copy was not stamped by a release — use the script from a release page"
            ;;
    esac

    RCM_TMP="${TMPDIR:-/tmp}/rcm-install.$$"
    (umask 077 && mkdir "$RCM_TMP") || {
        RCM_TMP=""
        die 1 "cannot make a temporary folder"
    }

    # 바깥에서 들어온 값이 파이썬 쪽을 속이지 못하게 지운다 — 독립 Python 을 받았을 때만 아래에서 다시 둔다
    unset RCM_INSTALL_STANDALONE RCM_INSTALL_PY_VERSION RCM_INSTALL_PY_TARGET
    if py=$(find_python); then
        :
    else
        get_standalone_python
    fi

    if [ -n "$wheel" ]; then
        [ -f "$wheel" ] || die 1 "no such wheel: $wheel"
        say "test wheel $wheel: digest not checked"
    else
        tag="v${RCM_VERSION}"
        name="remote_ci_monitor-${RCM_VERSION}-py3-none-any.whl"
        fetch "${RCM_API}/${tag}" "$RCM_TMP/release.json" || die 1 "cannot download the release information for ${tag}"
        found=$(read_release "$py" "$RCM_TMP/release.json" "$name" "${RCM_DOWNLOAD}/${tag}/") \
            || die 1 "the release ${tag} has no ${name} from ${RCM_DOWNLOAD}/${tag}/ — nothing was installed"
        url=${found%% *}
        want=${found##* }
        wheel="$RCM_TMP/$name"
        fetch "$url" "$wheel" || die 1 "cannot download ${name}"
        got=$(sha256_of "$py" "$wheel") || die 1 "cannot read the downloaded wheel"
        if [ "$got" != "$want" ]; then
            die 1 "the downloaded wheel does not match this release's checksum — nothing was installed"
        fi
    fi

    # 터미널이 있으면 거기서 읽는다. 없으면 /dev/null — `curl … | sh` 의 stdin 은 이 스크립트 자신이다
    if (: </dev/tty) 2>/dev/null; then
        input=/dev/tty
    else
        input=/dev/null
    fi
    "$py" -I -c '
import pathlib, sys
sys.path.insert(0, sys.argv[1])
from remote_ci_monitor import install
sys.exit(install.bootstrap(sys.argv[2:], wheel=pathlib.Path(sys.argv[1])))
' "$wheel" "$@" <"$input"
    code=$?
    exit "$code"
}

main "$@"
