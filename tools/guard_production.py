"""운영 rcm 설치를 개발 세션이 건드리지 못하게 막는 PreToolUse 훅.

`.claude/settings.json` 이 Bash · Write · Edit 앞에서 이 파일을 부른다. 훅 입력 JSON 을
stdin 으로 받아 판정 JSON 을 stdout 으로 낸다.

운영 설치는 기계에서 스스로 찾는다. **서비스 venv** 는 「PATH 의 `rcm` 이 있는 venv」가
아니다 — 워크트리 `.venv` 를 활성화한 셸에서는 그게 워크트리 빌드라 규칙이 스스로를 무력화한다
(2026-09-10 의 사고 모양, 리뷰 #89 B-1). 서비스 venv 는 **editable 설치(`direct_url.json`)가
본 체크아웃(링크된 워크트리가 아닌 것)을 가리키고 그 체크아웃 밖에 있는 venv** 다. 후보는
문서의 자리(`~/.local/share/rcm-venv`) → 설치된 서비스 유닛이 적은 `rcm` → PATH 의 `rcm`
전부의 순서로 보고 첫 것을 잡는다. 앞의 둘은 서비스가 실행하는 것이라 링크된 워크트리나
체크아웃 안의 `.venv` 여도 운영이다. 그 원본 폴더가 「운영 체크아웃」이다. 그런 설치가 없는
컴퓨터(이 레포를 clone 한 다른 사람)에서는 아무것도 막지 않는다.

판정 `decide()` 는 운영 설치를 인자(`Production`)로, 환경을 인자(`environ`)로 받는다 — 시계도
운영 설치도 안 본다. 읽는 파일은 명령이 이름 댄 설정 파일(`--config` · `./rcm.toml` ·
`$XDG_CONFIG_HOME/rcm/server.toml`)과 PATH 의 실행 파일(`_which`)뿐이다.
발견 `find_production()` 이 기계를 본다.

`rcm setup` 에는 규칙 셋이 있다(M5t-a §4.1): 운영 뿌리(편집 규칙과 같은 `production_root`)나
서비스 관리자 자리에 쓰는 것, 운영 라벨의 서비스 파일을 쓰는 것, 운영 `data_dir`(그 안 포함)을
고르는 것을 막는다. setup 은 DB 를 열지 않으므로 `DB_OPENING` · `MIGRATING` 에는 넣지 않는다.
setup 판정은 허용 목록이다(P3 4라운드): setup 에 닿을 수 있는 명령(`_setup_net`)은 명령 글 전체가
평범한 setup 명령 하나(`_plain_setup` — 셸 메타 문자 · 역슬래시 · 글롭이 없고 경로는 절대 경로나
`~`)일 때만 해석기에 묻고, 그 밖에는 막는다. 경로는 글자로도, 심볼릭 링크를 푼 경로로도 견준다.
글만 읽고 내는 명령(`_only_text` — 모든 명령 자리가 `echo` · `cat` · `grep` 같은 이름이고 명령
치환 · 할당 · 역슬래시 · 주석이 없는 명령)은 그물 밖이다. 인자 · 따옴표 글 · heredoc 몸의 rcm ·
setup 은 명령이 아니다(2026-11-29).

운영 설치가 없어도 하나는 본다 — **다른 빌드가 옛 DB 를 그 자리에서 마이그레이션하는 것**(사건 6f,
2026-11-20: 검증 에이전트가 dev 워크트리 안에서 `--config` 없이 `rcm token add` · `rcm serve` 를
돌려 그 폴더 `rcm.toml` 의 개발 DB 를 v7 → v24 로 올렸다). `rcm serve|worker|token` 의 유효
`data_dir` 에 있는 `rcm.sqlite3` 의 헤더(user_version)와 실행 파일의 빌드가 아는 `DB_VERSION` 을
**파일로만** 읽어(sqlite 로 연결하지 않는다) 낮으면 막는다. 명령 앞의 `RCM_ALLOW_MIGRATE=1` 이
「그게 목적이다」라는 표시다. 둘 중 하나라도 모르면 막지 않는다.

운영 설치가 있으면 `rcm serve` 가 운영 포트 8787 에 뜨는 것도 막는다 — `--port 8787` ·
`--port=8787` · `RCM_SERVER_PORT=8787` 이 시험 설정 위에 얹혀도 운영 서버의 자리다
(`tools/live_proc.py` 와 같은 규칙). 셸이 만드는 포트 값(`--port $P`)은 무엇이 될지 모르니
막는다. rcm 의 argparse 가 받는 줄인 옵션(`--conf` · `--data-d` · `--por`)은 정식 이름으로
읽는다. 줄임을 가르는 옵션 목록은 rcm 의 파서(`remote_ci_monitor.cli.build_parser`)에서
읽고(`_parser_options`), 두 옵션에 걸치는 줄임은 지키는 옵션으로 읽는다. 파서를 못 읽으면
지키는 옵션의 앞부분을 모두 그 옵션으로 읽는다 — 어느 쪽이든 막는 쪽이다.

알려진 한계(실수 방지용이지 적대자 방어가 아니다): `bash -c '…'` · `sh -c` · `xargs` ·
`uv run` · `$(…)` 안의 명령은 보지 않는다. 심링크 별칭(`/tmp` ↔ `/private/tmp`, 운영 data_dir
로 가는 링크)은 못 본다 — 경로는 `normpath` 로만 비교한다. `$VAR` 은 훅 프로세스의 환경으로
펼치고, 같은 명령줄 앞 조각의 `VAR=…; …` 정의는 못 본다. `pushd` 는 `cd` 가 아니다. `rcm setup`
은 다르다: 위 한계를 셸 해석으로 메우지 않고, 평범한 명령 하나가 아닌 setup 을 막는다. 어디에
쓰는지는 setup 의 해석기(`remote_ci_monitor.core.setup.where`)를 들여와 묻고, 못 들여오면
막는다(fail closed). setup 에도 남는 한계: 스크립트 · 별칭 · `python -c` 프로그램 안에서 만든
setup 호출, 세션 환경의 변수를 모르는 감싸기 뒤에서 명령으로 쓰는 것(`caffeinate $R …`)은
보지 못한다. macOS 에서는 경로를 대소문자 구분 없이 견준다(`FOLD_CASE`).

남는 위험 — setup 자신이 막는다(결정 352 · 353). 이 훅은 셸 글을 판정하므로 닫힌 목록(런처 ·
메타 문자 · 낱말 자리)마다 바깥이 있다. 변수가 명령 자리에 오는 꼴(`R=rcm; $R setup`), `sed … |
sh`, 인터프리터가 명령을 만드는 꼴(`python3 -c 'os.system(…)'`), 명령 낱말의 글롭 · `r(c)m`, 목록
밖의 런처는 고치지 않는다. 훅은 1차 방어이고, `rcm setup` 은 쓰기 직전에 이 머신의 rcm 서비스
(launchd · systemd 의 사용자 · 시스템 자리)가 쓰는 설정 · data_dir · venv · 체크아웃 · 라벨을 스스로
알아보고 거절한다(`remote_ci_monitor.setup._check_production`).

Rust 워커 `rcmw`(M5u, 형태 A)도 이름으로 알아본다. `rcmw run --handoff-fd <n> -- <argv>` 는
`rcm worker` 가 같은 PID 로 넘긴 워커다 — `--` 뒤의 꼬리는 그 `rcm worker` 의 원래 인자라
`rcm <꼬리>` 로 판정한다. 그런데 `rcmw` 는 꼬리를 읽지 않고 fd 의 넘기기 문서가 `data_dir` 을
정하므로, 운영 설치가 있으면 그 fd 를 채우는 리다이렉션(명령 앞 · `--` 뒤 포함)이 훅이 읽는
파일(`3<파일`)이고 그 `data_dir` 이 운영 밖일 때만 지나간다. 파이프 · here-string · 앞 조각의
`exec 3<…` · `3<&4` · `$` 가 든 대상은 판정하지 못하니 꼬리가 시험 설정이어도 막는다.
`cargo run --bin rcmw -- …`(`--bin=rcmw` · `-p rcmw` · `--package rcmw`)도 같은 판정이다.
`rcmw supervise … -- <명령>` 은 감싸기라 안의 명령을 판정한다. 이 조각 판정은 아래 rcmw 그물
뒤에 있다 — 그물에 든 글은 평범한 꼴일 때만 이 판정이 답이다.
`rcmw` 는 DB 를 열지 않는다. 명령 앞의 리다이렉션(`2>/dev/null rcm …`)은 명령을 가리지 않는다.

rcmw 판정은 `rcm setup` 과 같은 허용 목록이다(M5u PR7 P3 3라운드, 결정 2026-11-30). 운영 설치가
있을 때 명령이 rcmw 그물(`_rcmw_net`)에 들면 명령 글 **전체**가 평범한 rcmw 명령 하나
(`_rcmw_plain`)일 때만 위의 판정을 쓰고, 그 밖에는 「cannot judge — …」 로 막는다. 그물은 명령
자리를 찾지 않는다(P3 5라운드): 글 어디에든(따옴표 글 · 인자 · here-document 몸 포함) 이름이나
경로의 끝 조각이 rcmw 인 낱말(대소문자를 접는 디스크에서는 접어서), rcmw 에 맞을 수 있는 글롭,
`--handoff-fd`, `$` · 글롭으로 가린 `--h…` 가 있으면 그물이다. 낱말은 `$'…'` 의 이스케이프를
풀고(`$'\\x72cmw'`) `$"…"` 의 `$` 를 떼서 보며, 낱말에 붙은 치환(`$(…)` · 백틱 · `${…}` ·
`$X`)은 무엇이든 될 수 있는 조각, 괄호 식(`rc[!x]w`)은 한 글자로 본다(P3 6라운드). 그물 밖은
셋뿐이다: 글만 다루는 명령(`_only_text`), 글만 남기는 git · gh 하위 명령의 메시지 값
(`_message_places`, 명령 치환이 있으면 센다), 조각 하나짜리 평범한
`cargo build|test|check|clippy|doc|fmt`(`_quiet_cargo` — `-p` · `--bin` · `--test` ·
`--release` · `--locked` 같은 정한 옵션만, `--config` · `-Z` · `--manifest-path` 가 있으면 아니다).
평범한 rcmw 명령: 한 줄의 printable ASCII 에 `;` · `|` · `$` · 백틱 · 괄호 · 중괄호 · 역슬래시 ·
글롭 · `#` · `!` · `^` 가 없고(그래서 조각이 하나, `&&` · `||` · 바탕 실행 `&` 도 없다), 명령
자리가 rcmw 이거나 `--bin rcmw` · `-p rcmw` 로 rcmw 를 고른 `cargo run` 이며(그래서 `cd` ·
`pushd` · 감싸기 · 할당이 없다), `run --handoff-fd N` 의 fd N 을 채우는 입력 리다이렉션이 정확히
하나(`N<파일`)다. 같은 fd 를 두 번 채우면 「마지막이 이긴다」 를 흉내 내지 않고 막는다. 출력
리다이렉션(`>log` · `2>&1` · `&>log`)은 받는다. `rcmw supervise … -- <명령>` 은 안쪽 명령을 같은
규칙으로 본다. 따옴표 안의 `~` 는 평범한 꼴이 아니다 — 셸은 펼치지 않는데 훅의 경로 읽기는 펼친다.

조각 판정은 그물 안이든 밖이든 모든 조각을 본다. 조각 나누기(`_split_segments`)는 모든 명령에서
bash 처럼 줄 잇기를 잇고 역슬래시 · `$'…'` 를 읽으며, 따옴표로 쓴 리다이렉트 대상 뒤의 것까지 한
개짜리 `&` 로 나눈다. here-document 몸은 그 몸만의 글로 나누고 끝 낱말 줄도 조각이다 — 몸 줄을
건너뛰지 않는다(P3 5라운드).

이 훅은 실수를 막는다. 일부러 비켜 가는 것 — 이름을 바꾼 바이너리를 스크립트 파일 안에서 부르기,
두 이름을 다 숨긴 글(변수 `$R` · 중괄호 `r{c,}mw` 처럼 rcmw 도 `--handoff-fd` 도 글에 없는 것),
셸 설정의 별칭 · 함수 — 은 보지 못한다. 기존 rcm 규칙과 같은 선이다. 이름이나 `--handoff-fd` 를
따옴표 · 이스케이프 · 치환 · 글롭 · 변수로 일부러 숨긴 글은 이 훅이 다 알아본다고 약속하지 않는다 —
실수 막기다. 심볼릭 링크를 풀어 비교하지
않는다: 이름을 바꾼 복사본은 어차피 못 막고, 이름을 바꾼 `run` 호출도 `--handoff-fd` 가 보이니
평범한 꼴 밖이라 막힌다.

훅 자체가 터지면 막지 않고 경고만 남긴다. 모든 Bash 를 막는 가드는 가드가 아니라 고장이다.
다만 `rcm setup` 에 닿을 수 있는 명령(`_setup_net`)의 판정 중에 터지면 막는다 — setup 이
어디에 쓸지 모르기 때문이다(P3 3라운드). rcm · rcmw · cargo 를 부를 수 있는 명령(`_about_rcm`)
도 판정 중에 터지면 막는다 — 운영 DB 를 열지 모르기 때문이다(M5u PR7 P3 2라운드).
"""

from __future__ import annotations

import argparse
import fnmatch
import functools
import importlib
import json
import os
import re
import shlex
import shutil
import stat
import sys
import unicodedata
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # 3.10 이하 — data_dir 은 설정 대신 기본 경로로만 찾는다
    tomllib = None  # type: ignore[assignment]

#: 파일을 지우거나 옮기는 명령. 운영 경로가 인자로 보이면 막는다.
DESTRUCTIVE = frozenset({"rm", "rmdir", "mv", "shred", "truncate", "dd"})

#: 브랜치를 바꾸거나 커밋을 만드는 git 하위 명령. 운영 체크아웃에서는 막는다.
GIT_MUTATING = frozenset(
    {
        "switch",
        "checkout",
        "reset",
        "rebase",
        "merge",
        "restore",
        "clean",
        "stash",
        "cherry-pick",
        "revert",
        "commit",
        "add",
    }
)

#: 서비스를 멈추거나 다시 띄우는 하위 명령. 배포라서 막지 않고 물어본다.
LAUNCHCTL_MUTATING = frozenset(
    {"kickstart", "bootout", "bootstrap", "load", "unload", "stop", "kill", "remove"}
)
SYSTEMCTL_MUTATING = frozenset({"start", "stop", "restart", "reload", "enable", "disable"})

#: examples/ 의 유닛이 쓰는 서비스 이름.
SERVICE_WORDS = ("com.remote-ci-monitor", "rcm-server", "rcm-worker")

DOCS = "docs/operating.md (Upgrade → From a git checkout)"
#: 운영 데이터 디렉터리 안의 DB 를 **여는** rcm 하위 명령(M5i 결정 75). `token` 은 `list` 도
#: Store 를 열어 마이그레이션하므로 전부 쓰기다. `gc --dry-run --config` 는 사본 위에서 돌아 허용.
DB_OPENING = frozenset({"token", "web"})
#: 열면서 옛 DB 를 마이그레이션하는 하위 명령(사건 6f). `gc` 는 넣지 않는다 — `gc --dry-run
#: --config` 는 임시 사본 위에서 돌고(결정 73), 나머지 `gc` 는 서버에 HTTP 로 부탁할 뿐 DB 를
#: 열지 않는다(`cli.cmd_gc`).
MIGRATING = frozenset({"serve", "worker", "token", "web"})
#: 그 컴퓨터의 워커 설정 · 서비스 · 데이터를 **지우는** 하위 명령(M10). 운영 `worker.toml` 을 읽으면
#: 운영 워커가 없어진다.
LEAVING = frozenset({"leave"})
#: 명령 앞에 붙이면 마이그레이션이 의도라는 뜻이다.
ALLOW_MIGRATE = "RCM_ALLOW_MIGRATE"
DB_FILE = "rcm.sqlite3"
SQLITE_MAGIC = b"SQLite format 3\x00"
DB_VERSION_RE = re.compile(r"^DB_VERSION\s*=\s*(\d+)\s*$", re.M)
DEFAULT_DATA_DIR = "~/.local/share/rcm"
#: 운영 서버의 포트 — `ServerConfig.port` 의 기본값이다(`tools/live_proc.py` 의 `PRODUCTION_PORT`)
PRODUCTION_PORT = 8787
#: `[server] port` 를 덮어쓰는 환경 변수(config.py `_env_overrides`)
PORT_ENV = "RCM_SERVER_PORT"
#: docs/operating.md 「From a git checkout」이 서비스 venv 를 두라고 하는 자리.
SERVICE_VENV = "~/.local/share/rcm-venv"
#: 설치된 서비스 유닛 — 서비스가 실제로 실행하는 `rcm` 의 venv 가 후보다.
SERVICE_UNITS = (
    "~/Library/LaunchAgents/com.remote-ci-monitor.server.plist",
    "/Library/LaunchDaemons/com.remote-ci-monitor.server.plist",
    "~/.config/systemd/user/rcm-server.service",
    "/etc/systemd/system/rcm-server.service",
)
#: `rcm setup` 의 표준 라벨 — 운영 서비스가 쓰는 이름이다(`examples/` · `SERVICE_UNITS`).
SETUP_STANDARD_LABELS = ("com.remote-ci-monitor.server", "com.remote-ci-monitor.worker")
#: systemd 유닛 이름 규칙(M5t-a 6-B-V1) — 표준 라벨은 `examples/systemd/` 의 이름, 다른 라벨은
#: `<label>.service`. 훅은 패키지를 들여오지 않으므로 `remote_ci_monitor/core/setup.py` 의 같은
#: 규칙을 여기 따로 둔다 — tests/test_guard_production_setup.py 가 둘을 맞춘다.
_STANDARD_UNITS = {
    "com.remote-ci-monitor.server": "rcm-server",
    "com.remote-ci-monitor.worker": "rcm-worker",
}
#: 서비스 관리자가 서비스 파일을 읽는 자리(launchd · systemd, 사용자 · 시스템). `SERVICE_UNITS` 가
#: 모두 이 안에 있다. `rcm setup` 의 설정 · 서비스 파일이 이 안이면 거절한다 — 운영 서비스 파일
#: (`com.remote-ci-monitor.*.plist` · `rcm-*.service`)과 그 drop-in(`<유닛>.d/`)을 라벨과 상관없이
#: 덮을 수 있고, setup 자신도 이 자리에는 쓰지 않는다(§4.1 「설치 자리에 쓰지 않는다」)
SETUP_SERVICE_PLACES = (
    "~/Library/LaunchAgents",
    "/Library/LaunchAgents",
    "/Library/LaunchDaemons",
    "~/.config/systemd/user",
    "/etc/systemd/user",
    "/etc/systemd/system",
)
#: 서버 데이터 폴더를 고르는 setup 역할(역할 2 · 4). 역할을 안 주면 setup 이 물을 수 있어
#: 이쪽으로 본다.
SETUP_SERVER_ROLES = ("coordinator", "coordinator-worker")
SETUP_ROLE_LABELS = {
    "coordinator": SETUP_STANDARD_LABELS[0],
    "coordinator-worker": SETUP_STANDARD_LABELS[0],
    "worker": SETUP_STANDARD_LABELS[1],
}
#: 명령 앞에서 떼어 내는 감싸기 — 뒤의 명령을 그대로 실행한다. 이름(basename)으로 본다
#: (`/usr/bin/env`).
WRAPPERS = frozenset({"sudo", "env", "exec", "command", "nohup", "time", "builtin"})
#: 대소문자를 가리지 않는 파일시스템으로 보나 — macOS 의 기본 볼륨(APFS · HFS+)은 가리지 않는다.
#: 볼륨마다 재는 길을 파이썬이 내주지 않으므로 darwin 이면 늘 접는다(막는 쪽). setup 의
#: `core.setup.folds_case` 와 같은 규칙이고, `core.where` 에 이 값을 준다. 시험이 바꿔 끼운다
FOLD_CASE = sys.platform == "darwin"
#: Rust 워커 바이너리의 이름(M5u 결정 384) — 경로가 어디든 이름(basename)으로 본다
RCMW = "rcmw"
#: `rcmw run` 의 넘기기 문서를 훅이 읽는 상한 — 앞단이 쓰는 문서는 수 KiB 다
HANDOFF_READ_LIMIT = 1 << 20
#: 맨 이름(`rcm`)을 실행 파일로 푸는 함수 — 테스트가 바꿔 끼운다.
_which = shutil.which


@dataclass(frozen=True)
class Production:
    """이 컴퓨터의 운영 설치. 못 찾은 자리는 None 이고, 전부 None 이면 훅은 침묵한다."""

    checkout: Path | None = None
    venv: Path | None = None
    config_dir: Path | None = None
    data_dir: Path | None = None

    @property
    def known(self) -> bool:
        return any((self.checkout, self.venv, self.config_dir, self.data_dir))

    def labelled(self) -> tuple[tuple[str, Path], ...]:
        """(사람에게 보일 이름, 경로) — 메시지에 그대로 쓴다."""
        pairs = (
            ("the production checkout", self.checkout),
            ("the service virtualenv", self.venv),
            ("the server's config directory", self.config_dir),
            ("the server's data directory", self.data_dir),
        )
        return tuple((name, path) for name, path in pairs if path is not None)


@dataclass(frozen=True)
class Verdict:
    """`deny` 는 막고 `ask` 는 사람에게 물어본다. reason 은 다음 행동까지 말한다."""

    decision: str
    reason: str


# ── 경로 다루기 ──────────────────────────────────────────────────────────────


def _norm(path: Path) -> Path:
    return Path(os.path.normpath(str(path)))


def _as_path(token: str, cwd: Path) -> Path | None:
    """명령의 토큰 하나를 경로로 읽는다. 플래그·빈 문자열은 경로가 아니다."""
    text = token.strip().strip("'\"")
    if not text or text.startswith("-"):
        return None
    text = os.path.expandvars(os.path.expanduser(text))
    try:
        candidate = Path(text)
    except (OSError, ValueError):
        return None
    return _norm(candidate if candidate.is_absolute() else cwd / candidate)


def _key(path: Path) -> Path:
    """견줄 때의 경로 — `normpath`, 대소문자를 가리지 않는 디스크면 접은 것(유니코드 정규화도)."""
    text = os.path.normpath(str(path))
    if FOLD_CASE:
        text = unicodedata.normalize("NFC", text).casefold()
    return Path(text)


def inside(path: Path | None, parent: Path | None) -> bool:
    """`parent` 안에 있나. 이름이 겹치는 형제 폴더(`…-dev`)는 밖이다. macOS 에서는
    `~/.config/RCM` 도 `~/.config/rcm` 안이다(`FOLD_CASE`)."""
    if path is None or parent is None:
        return False
    try:
        _key(path).relative_to(_key(parent))
    except ValueError:
        return False
    return True


def production_root(path: Path, prod: Production) -> tuple[str, Path] | None:
    """`path` 가 운영 뿌리(체크아웃 · 서비스 venv · 설정 폴더 · data_dir) 안이면 (이름, 뿌리).

    이 집의 「운영」 정의는 이것 하나다 — 편집 규칙(`_edit_verdict`), 지우기 규칙(`_hit`),
    `rcm setup` 규칙(`_setup_place_verdict`)이 모두 이 함수를 부른다. setup 규칙이 설정 폴더만
    따로 「운영」으로 들고 있다가 체크아웃 · venv · data_dir 에 쓰는 setup 을 지나보냈다(P3
    3라운드 v1-1)."""
    for name, root in prod.labelled():
        if inside(path, root):
            return name, root
    return None


def _hit(tokens: list[str], cwd: Path, prod: Production) -> tuple[str, Path] | None:
    """토큰들 중 운영 경로를 가리키는 첫 자리를 돌려준다."""
    for token in tokens:
        path = _as_path(token, cwd)
        if path is None:
            continue
        found = production_root(path, prod)
        if found is not None:
            return found[0], path
    return None


# ── 명령 쪼개기 ──────────────────────────────────────────────────────────────


def _split_segments(command: str) -> list[str]:
    """`;` `&` `&&` `||` `|` 줄바꿈으로 나눈다. 각 조각을 따로 판정한다.

    따옴표는 bash 처럼 읽는다(M5u PR7 P3 2라운드): 따옴표 밖과 큰따옴표 안의 줄 잇기(`\\`+줄바꿈)는
    지워 한 줄로 잇고, 따옴표 밖의 `\\x` · 큰따옴표 안의 `\\"` 는 글자 하나이며, ANSI-C 따옴표
    `$'…'` 안의 `\\'` 는 따옴표를 닫지 않는다. 작은따옴표 안에는 이스케이프가 없다. `&` 는 `&&` ·
    `>&` · `<&` · `&>` 의 일부가 아니면 명령을 나눈다(바탕 실행). 따옴표로 쓴 리다이렉트 대상 뒤의
    `&`(`echo >'f'& …`)도 나눈다 — 따옴표 글은 `>&` 의 `>` 가 아니다(P3 3라운드).

    따옴표 밖의 `<<` · `<<-` 는 그 줄이 끝난 다음 줄부터 끝 낱말만 있는 줄까지를 몸으로 둔다. 몸은
    그 몸만의 글로 나눈다(P3 5라운드): 몸 줄의 아포스트로피(`it's`)가 끝 낱말 뒤의 명령을 숨기지
    않고, 셸이 실행하는 몸(`bash <<'EOF'`)의 여러 줄 따옴표도 셸처럼 이어 읽는다. 끝 낱말 줄도
    조각이다 — 주석 · 수식 안의 `<<`(`echo # <<'X'` · `$[1<<2]`)를 here-document 로 잘못 읽어도
    어느 줄도 판정에서 빠지지 않는다. 몸을 건너뛰지 않으니 몸인지 확실하지 않아도 된다."""
    out: list[str] = []
    buf: list[str] = []
    pending: list[tuple[str, bool, bool]] = []  # 이 줄이 연 here-document
    quote = ""  # "'" · '"' · "$'"
    prev = ""  # 이스케이프되지 않은 앞 글자 — `>&` · `<&` 를 가린다
    index = 0
    while index < len(command):
        char = command[index]
        if quote:
            prev = "'"  # mutcheck: m5u-guard-split-quote-keeps-prev
        if quote == "'":
            buf.append(char)
            quote = "" if char == "'" else quote
            index += 1
            continue
        if quote:
            if char == "\\" and index + 1 < len(command):
                if quote == '"' and command[index + 1] == "\n":
                    index += 2  # 큰따옴표 안의 줄 잇기도 지운다
                    continue
                buf.append(command[index : index + 2])
                index += 2
                continue
            buf.append(char)
            quote = "" if char == quote[-1] else quote
            index += 1
            continue
        if char == "\\":  # mutcheck: m5u-guard-split-ignores-backslashes
            if command.startswith("\\\n", index):
                index += 2  # 줄 잇기 — bash 가 두 글자를 지우고 한 줄로 읽는다
                continue
            buf.append(command[index : index + 2])
            prev, index = "", index + 2
            continue
        if command.startswith("$'", index):  # mutcheck: m5u-guard-split-misses-ansi-quote
            quote = "$'"
            buf.append("$'")
            index += 2
            continue
        if char in "'\"":
            quote = char
            buf.append(char)
            index += 1
            continue
        # here-document 를 여는 `<<`  # mutcheck: m5u-guard-split-misses-heredoc
        if command.startswith("<<", index) and not command.startswith("<<<", index):
            found, end = _heredoc_word(command, index)
            pending += [found] if found else []
            buf.append(command[index:end])
            prev, index = "", end
            continue
        # 한 개짜리 `&` 는 바탕 실행이라 명령을 나눈다  # mutcheck: m5u-guard-split-misses-ampersand
        amp = char == "&" and prev not in ("<", ">") and not command.startswith(("&&", "&>"), index)
        if amp or char in ";\n|" or command.startswith(("&&", "||"), index):
            out.append("".join(buf))
            buf = []
            prev = char
            index += 2 if command.startswith(("&&", "||"), index) else 1
            if char == "\n":
                for word, strip, _ in pending:
                    start = index
                    lines, index = _heredoc_lines(command, index, word, strip)
                    # 몸은 그 몸만의 글로  # mutcheck: m5u-guard-split-body-by-lines
                    out += _split_segments("\n".join(lines))
                    closing = start + sum(len(line) + 1 for line in lines)
                    # 끝 낱말 줄도 조각  # mutcheck: m5u-guard-split-drops-closing-line
                    out += _split_segments(command[closing:index])
                pending = []
            continue
        buf.append(char)
        prev = char
        index += 1
    out.append("".join(buf))
    return [segment for segment in out if segment.strip()]


@dataclass(frozen=True)
class SegmentEnv:
    """조각 하나가 CLI 에 주는 환경: 조각 앞의 `VAR=value`·`env VAR=value` 가 세션 환경 위에
    얹히고, `env -u NAME` 은 그 이름을 지우고, `env -i` 는 세션 환경을 통째로 버린다."""

    session: Mapping[str, str]
    vars: dict[str, str] = field(default_factory=dict)
    unset: frozenset[str] = frozenset()
    cleared: bool = False

    def get(self, name: str) -> str | None:
        """값. 빈 문자열도 값이다(CLI 의 `_env_overrides` 는 `in os.environ` 으로 본다)."""
        if name in self.vars:
            return self.vars[name]
        if self.cleared or name in self.unset:
            return None
        return self.session.get(name)


def _tokens(segment: str) -> list[str]:
    """조각을 토큰으로. 앞의 `(`·`{` 와 뒤의 `)`·`}`·`&` 는 감싸기라 벗긴다."""
    text = segment.strip()
    while text[:1] in ("(", "{"):
        text = text[1:].strip()
    while text.rstrip("; \t")[-1:] in (")", "}", "&"):
        text = text.rstrip("; \t")[:-1].rstrip()
    try:
        return shlex.split(text, comments=True)
    except ValueError:
        return text.split()


# ── 리다이렉션 (M5u PR7 P3 1라운드 H1 · M1) ─────────────────────────────────────

#: 셸의 리다이렉션 연산자 — 긴 것부터 견준다
_REDIRECT_OPS = ("&>>", "&>", "<<<", "<<-", "<<", "<>", "<&", "<", ">>", ">&", ">|", ">")
#: 토큰(따옴표를 벗긴 뒤)이 리다이렉션의 꼴인가 — `3<f` · `<f` · `2>&1` · `&>f` · `{fd}<f`(조각
#: 첫머리의 `{` 는 `_tokens` 가 묶음으로 벗겨 `fd}<f` 로 온다)
_REDIRECT_TOKEN = re.compile(
    r"(?:\d*|\{?\w+\})(?:" + "|".join(re.escape(op) for op in _REDIRECT_OPS) + ")"
)
#: 따옴표 밖에서 낱말을 끊는 글자
_WORD_BREAK = frozenset(" \t\n;|&()<>")


def _redirection_width(tokens: list[str], index: int) -> int:
    """`tokens[index]` 가 리다이렉션이면 그것이 차지하는 토큰 수(대상이 따로 오면 2), 아니면 0.
    토큰은 따옴표를 벗긴 꼴이라 `'3<f'` 도 리다이렉션으로 센다 — 이 값으로 지나가게 하는 판정은
    없다(`rcmw` 의 넘기기 문서는 `_redirections` 가 셸 글에서 읽는다)."""
    match = _REDIRECT_TOKEN.match(tokens[index])
    if match is None:
        return 0
    return 1 if match.end() < len(tokens[index]) or index + 1 >= len(tokens) else 2


def _drop_redirections(tokens: list[str]) -> list[str]:
    """리다이렉션을 뺀 낱말 — 프로그램이 argv 로 받는 것."""
    out: list[str] = []
    index = 0
    while index < len(tokens):
        width = _redirection_width(tokens, index)
        if width:
            index += width
            continue
        out.append(tokens[index])
        index += 1
    return out


@dataclass(frozen=True)
class Redirect:
    """조각 하나에 셸이 거는 리다이렉션. `fds` 는 그것이 채우는 fd 이고(`{name}<f` 는 셸이 고르는
    새 fd 라 비었다), `target` 은 따옴표를 벗긴 대상, `plain` 은 셸이 대상을 펼치지 않나(`$` ·
    `` ` `` · 글롭 · `<(…)` 가 없나)다. `raw` 는 적힌 그대로다."""

    fds: frozenset[int]
    op: str
    target: str
    raw: str
    plain: bool


def _quote_end(text: str, index: int) -> int:
    """`text[index]` 의 따옴표가 닫힌 다음 자리. 큰따옴표 안의 백슬래시는 한 글자를 건넌다."""
    quote = text[index]
    index += 1
    while index < len(text) and text[index] != quote:
        index += 2 if quote == '"' and text[index] == "\\" else 1
    return min(index + 1, len(text))


def _heredoc_word(text: str, index: int) -> tuple[tuple[str, bool, bool] | None, int]:
    """`text[index]` 의 `<<` · `<<-` 가 여는 here-document 의 (끝 낱말, 앞 탭을 떼나, 끝 낱말을
    따옴표 · 역슬래시로 감쌌나)와 끝 낱말 다음 자리. 끝 낱말이 없으면 None."""
    at = index + 2
    strip = text.startswith("-", at)
    at += strip
    while at < len(text) and text[at] in " \t":
        at += 1
    end = _word_end(text, at)
    raw = text[at:end]
    word = _letters(raw)
    if not word:
        return None, max(end, index + 2)
    return (word, strip, any(c in raw for c in "'\"\\")), end


def _heredoc_lines(text: str, index: int, word: str, strip: bool) -> tuple[list[str], int]:
    """`index` 줄부터 끝 낱말만 있는 줄 앞까지의 몸 줄들과 끝 낱말 줄 다음 자리. 끝 낱말이
    없으면 셸처럼 글 끝까지가 몸이다."""
    lines: list[str] = []
    while index < len(text):
        end = text.find("\n", index)
        line = text[index : end if end >= 0 else len(text)]
        index = end + 1 if end >= 0 else len(text)
        if (line.lstrip("\t") if strip else line) == word:
            break
        lines.append(line)
    return lines, index


def _paren_end(text: str, index: int) -> int:
    """`text[index]` 의 `(` 가 닫힌 다음 자리(따옴표 안의 괄호는 세지 않는다). 안의
    here-document(`$(cat <<'EOF' … EOF)`) 몸은 글자 그대로 건너뛴다 — 몸의 아포스트로피 · 괄호는
    따옴표 · 묶음이 아니다(M5u PR7 P3 4라운드 4b)."""
    depth = 0
    pending: list[tuple[str, bool, bool]] = []
    while index < len(text):
        char = text[index]
        if char == "\n" and pending:  # mutcheck: m5u-guard-paren-ignores-heredoc
            index += 1
            for word, strip, _ in pending:
                index = _heredoc_lines(text, index, word, strip)[1]
            pending = []
            continue
        if text.startswith("<<", index) and not text.startswith("<<<", index):
            found, index = _heredoc_word(text, index)
            pending += [found] if found else []
            continue
        if char in "'\"":
            index = _quote_end(text, index)
            continue
        if char == "\\":
            index += 2
            continue
        depth += {"(": 1, ")": -1}.get(char, 0)
        index += 1
        if depth == 0:
            break
    return index


def _word_end(text: str, index: int) -> int:
    """`text[index]` 에서 시작하는 셸 낱말 하나의 끝."""
    while index < len(text):
        char = text[index]
        if char in "'\"":
            index = _quote_end(text, index)
        elif char == "\\":
            index += 2
        elif text.startswith(("<(", ">(", "$("), index):
            index = _paren_end(text, index + 1)
        elif char in _WORD_BREAK:
            break
        else:
            index += 1
    return min(index, len(text))


def _redirections(text: str) -> list[Redirect]:
    """조각의 셸 글에서 셸이 거는 리다이렉션을 적힌 차례로 — 명령 앞 · 인자 사이 · `--` 뒤 어디든.
    같은 fd 는 셸이 마지막 것을 쓴다. 따옴표 · 백슬래시 안의 `<` · `>` 는 글자이고(`'3<f'` 는
    인자다), `#` 로 시작하는 낱말부터는 주석이다. `env -S '…'` 의 글 안은 셸이 아니라 리다이렉션이
    아니다."""
    out: list[Redirect] = []
    index, start = 0, 0
    while index < len(text):
        char = text[index]
        if char == "#" and index == start:
            break
        if char in "'\"":
            index = _quote_end(text, index)
            continue
        if char == "\\":
            index += 2
            continue
        op = next((o for o in _REDIRECT_OPS if text.startswith(o, index)), None)
        if op is None and char in _WORD_BREAK:
            index += 1
            start = index
            continue
        if op is None:
            index += 1
            continue
        if op in ("<", ">") and text.startswith("(", index + 1) and index == start:
            index = _paren_end(text, index + 1)  # `<(…)` 는 리다이렉션이 아니라 낱말이다
            continue
        prefix = text[start:index]
        at = index + len(op)
        while at < len(text) and text[at] in " \t":
            at += 1
        end = _word_end(text, at)
        word = text[at:end]
        try:
            target = "".join(shlex.split(word)) if word else ""
        except ValueError:
            target = word
        plain = bool(word) and re.search(r"[$`*?\[]|^[<>]\(", word) is None
        # 낱말 첫머리부터 붙은 숫자 · `{이름}` 만 fd 다. `foo<f` 는 낱말 `foo` 와 fd 0 이다. 숫자는
        # ASCII 만이다 — `²` 는 isdigit 이지만 int 가 못 읽고, `٣` 은 셸에게 낱말이다(P3 2라운드)
        named = re.fullmatch(r"\{\w+\}", prefix) is not None
        digits = prefix.isascii() and prefix.isdigit()  # mutcheck: m5u-guard-unicode-digit-fd
        if digits:
            fds = frozenset({int(prefix)})
        elif named:
            fds = frozenset()
        elif op in ("&>", "&>>") or (op == ">&" and not re.fullmatch(r"\d+-?|-", target)):
            fds = frozenset({1, 2})
        else:
            fds = frozenset({0 if op.startswith("<") else 1})
        begin = start if digits or named else index
        out.append(Redirect(fds, op, target, text[begin:end], plain))
        index = start = end
    return out


#: timeout 의 시간 낱말(`30` · `1.5m` · `2h`). GNU timeout 은 strtod 로 읽으므로 `.5` · `1.` ·
#: `1e1` · `inf` · `infinity` 도 시간이다(P6 재확인 v1-6 · v2-5)
_DURATION = re.compile(
    r"(?:(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?|inf(?:inity)?)[smhd]?", re.IGNORECASE
)
#: 값을 다음 낱말로 받는 timeout 플래그
_TIMEOUT_VALUE_FLAGS = frozenset({"-s", "--signal", "-k", "--kill-after"})
#: nice 의 조정값을 붙여 쓴 꼴(`-5` · `-n5` · `-n-5` · `--adjustment=5`)
_NICE_GLUED = re.compile(r"-n?-?\d+|--adjustment=-?\d+")


def _split_string(tokens: list[str], index: int) -> list[str] | None:
    """`tokens[index]` 가 `env` 의 `-S STRING` · `-SSTRING` · `--split-string[=]STRING` 이면 그
    글을 낱말로 나눠 그 자리에 끼운 토큰 목록, 아니면 None."""
    head = tokens[index]
    if head in ("-S", "--split-string"):
        text, used = (tokens[index + 1] if index + 1 < len(tokens) else ""), 2
    elif head.startswith("--split-string="):
        text, used = head.split("=", 1)[1], 1
    elif head.startswith("-S"):
        text, used = head[2:], 1
    else:
        return None
    try:
        words = shlex.split(text)
    except ValueError:
        words = text.split()
    return tokens[:index] + words + tokens[index + used :]


def _strip_prefix(tokens: list[str]) -> tuple[list[str], dict[str, str], set[str], bool]:
    """(argv, 조각 앞의 VAR=value, `-u` 로 지운 이름, `-i` 가 있었나). `env` 의 `-i`·`-u NAME`·
    `--unset=NAME`·`-S STRING`·`--` 를 알고, `sudo`·`exec`·`nohup` 같은 감싸기와 `nice`(조정값)
    · `timeout`(플래그와 시간 하나)을 뗀다(P6 재확인 7 · v2-7). 명령 앞의 리다이렉션(`3<f` ·
    `2> /dev/null`)도 명령이 아니라 뗀다 — 셸은 그것을 명령에 걸 뿐이다(M5u PR7 P3 1라운드 M1)."""
    env: dict[str, str] = {}
    unset: set[str] = set()
    cleared = False
    in_env = False
    index = 0
    while index < len(tokens):
        head = tokens[index]
        skip = _redirection_width(tokens, index)  # mutcheck: m5u-guard-prefix-redirect-hides
        if skip:
            index += skip
            continue
        if _name(head) in WRAPPERS:
            in_env = _name(head) == "env"
            index += 1
            continue
        if _name(head) == "nice":
            in_env, index = False, index + 1
            if index < len(tokens) and tokens[index] in ("-n", "--adjustment"):
                index += 2
            elif index < len(tokens) and _NICE_GLUED.fullmatch(tokens[index]):
                index += 1
            continue
        if _name(head) in ("timeout", "gtimeout"):
            in_env, index = False, index + 1
            while index < len(tokens) and tokens[index].startswith("-"):
                index += 2 if tokens[index] in _TIMEOUT_VALUE_FLAGS else 1
            if index < len(tokens) and _DURATION.fullmatch(tokens[index]):
                index += 1
            continue
        if in_env:
            split = _split_string(tokens, index)
            if split is not None:
                tokens = split
                continue
        if in_env and head in ("-i", "--ignore-environment", "-"):
            cleared = True
            index += 1
            continue
        if in_env and head in ("-u", "--unset"):
            if index + 1 < len(tokens):
                unset.add(tokens[index + 1])
            index += 2
            continue
        if in_env and head.startswith("--unset="):
            unset.add(head.split("=", 1)[1])
            index += 1
            continue
        if in_env and head == "--":
            index += 1
            in_env = False
            continue
        name, sep, value = head.partition("=")
        if sep and not head.startswith("-") and "/" not in name:
            env[name] = value
            index += 1
            continue
        break
    return tokens[index:], env, unset, cleared


def _env_of(segment: str, session: Mapping[str, str]) -> SegmentEnv:
    """조각 앞의 `VAR=value` 와 `env` 의 플래그가 만드는 환경 — CLI 가 읽는 `RCM_CONFIG` ·
    `RCM_SERVER_DATA_DIR` · `XDG_CONFIG_HOME` 이 여기 온다."""
    _, env, unset, cleared = _strip_prefix(_tokens(segment))
    return SegmentEnv(session, env, frozenset(unset), cleared)


def _argv(segment: str) -> list[str]:
    """조각 하나를 argv 로. 앞의 감싸기(`sudo`·`env …`·`exec`·`nohup`·`time`·`command`)와
    `VAR=value` 는 떼어 낸다."""
    return _strip_prefix(_tokens(segment))[0]


def _name(token: str) -> str:
    return Path(token).name


def _is_pip(argv: list[str]) -> bool:
    head = _name(argv[0]) if argv else ""
    if head.startswith("pip"):
        return True
    if head.startswith("python") and argv[1:3] == ["-m", "pip"]:
        return True
    return head == "uv" and len(argv) > 1 and argv[1] == "pip"


def _rcm_subcommand(argv: list[str]) -> str | None:
    """`rcm serve` 처럼 이 도구를 실행하는 조각이면 하위 명령을 돌려준다. `python -u -m
    remote_ci_monitor` 처럼 인터프리터 플래그가 있어도 같다(`_subcommand_index`)."""
    index = _subcommand_index(argv)
    return None if index is None else argv[index]


def _src_import(name: str) -> ModuleType:
    """이 레포의 `src` 에서 모듈을 들여온다 — 훅은 패키지를 설치하지 않은 python3 로 돈다."""
    src = str(Path(__file__).resolve().parents[1] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    return importlib.import_module(name)


@functools.lru_cache(maxsize=8)
def _parser_options(subcommand: str) -> frozenset[str] | None:
    """rcm 의 argparse 가 그 하위 명령에서 받는 옵션 이름들(`--config` · `-h` …). 줄인 옵션을
    rcm 과 같이 가르려고 실제 파서(`remote_ci_monitor.cli.build_parser`)에서 읽는다 — 목록을
    손으로 적으면 cli 가 옵션을 더할 때 어긋난다. 못 읽으면 None(부르는 쪽이 막는 쪽으로 읽는다)."""
    try:
        parser = _src_import("remote_ci_monitor.cli").build_parser()
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction) and subcommand in action.choices:
                return frozenset(action.choices[subcommand]._option_string_actions)
    except Exception:  # noqa: BLE001 — 파서를 못 읽어도 판정은 한다(막는 쪽으로)
        return None
    return None


@functools.lru_cache(maxsize=8)
def _parser_subcommands(subcommand: str) -> frozenset[str] | None:
    """그 하위 명령 아래의 안쪽 하위 명령 이름들(`token` 의 `add` · `list` · `revoke`). 없으면
    빈 집합, 파서를 못 읽으면 None."""
    try:
        parser = _src_import("remote_ci_monitor.cli").build_parser()
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction) and subcommand in action.choices:
                inner = action.choices[subcommand]._actions
                found = [a for a in inner if isinstance(a, argparse._SubParsersAction)]
                return frozenset(name for a in found for name in a.choices)
    except Exception:  # noqa: BLE001 — 못 읽으면 부르는 쪽이 막는 쪽으로 읽는다
        return None
    return None


def _options_end(argv: list[str]) -> int:
    """rcm 이 옵션을 그만 읽는 자리 — 하위 명령 뒤의 첫 `--`. argparse 는 그 뒤의 낱말을 모두
    위치 인자로 읽는다(`rcm token revoke -- --config=x` 의 `--config=x` 는 토큰 이름이다).

    하위 명령 앞의 `--` 는 끝이 아니다 — Python 3.14 의 argparse 는 그 `--` 를 지우고 하위
    명령의 파서가 뒤의 옵션을 읽는다. 바로 뒤에 안쪽 하위 명령 이름이 오는 `--`(`rcm token --
    list`)도 같은 까닭으로 끝이 아니다. 파서를 못 읽으면 `-` 로 시작하지 않는 낱말은 모두 안쪽
    하위 명령일 수 있다고 본다 — 덜 자르는 쪽이 막는 쪽이다."""
    start = _subcommand_index(argv)
    if start is None:
        return len(argv)
    inner = _parser_subcommands(argv[start])
    for index in range(start + 1, len(argv)):
        if argv[index] != "--":
            continue
        after = argv[index + 1] if index + 1 < len(argv) else None
        nested = after is not None and (
            after in inner if inner is not None else not after.startswith("-")
        )
        if not nested:
            return index
    return len(argv)


@functools.lru_cache(maxsize=8)
def _parser_value_options(subcommand: str) -> frozenset[str] | None:
    """그 하위 명령과 안쪽 하위 명령(`token add` …)에서 다음 낱말을 값으로 받는 옵션 이름들
    (`--config` · `--bind` · `--server`). `--debug` 같은 켜기 옵션은 빠진다. 파서를 못 읽으면
    None(`_takes_value` 가 지키는 옵션만 값을 받는다고 본다)."""
    try:
        parser = _src_import("remote_ci_monitor.cli").build_parser()
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction) and subcommand in action.choices:
                names: set[str] = set()
                stack = [action.choices[subcommand]]
                while stack:
                    for inner in stack.pop()._actions:
                        if isinstance(inner, argparse._SubParsersAction):
                            stack.extend(inner.choices.values())
                        elif inner.option_strings and inner.nargs != 0:
                            names.update(inner.option_strings)
                return frozenset(names)
    except Exception:  # noqa: BLE001 — 못 읽으면 부르는 쪽이 막는 쪽으로 읽는다
        return None
    return None


#: 파서를 못 읽을 때 값을 받는다고 보는 옵션 — 지키는 옵션뿐이다. 나머지 옵션 뒤의 낱말은 위치
#: 자리로 읽는다(막는 쪽)
_VALUE_FALLBACK = ("--config", "-c", "--data", "--data-dir", "--port")
#: 낱말 맨 앞에 오면 셸이 펼친 뒤 `-` 로 시작할 수 있는 글자 — 변수 · 명령 치환(`$` · 백틱),
#: 중괄호 펼치기(`{`), 글롭(`*` `?` `[`), 서브셸(`(`)
_SHAPED_START = frozenset("$`{*?[(")
#: 리다이렉션 낱말(`>` · `2>` · `>>` · `&>` · `<`). 연산자뿐이면 다음 낱말이 그 대상이다
_REDIRECT = re.compile(r"(?:\d+|&)?(?:>>|>&|>\||<<<|<<-?|<&|<>|>|<)")


def _takes_value(word: str, subcommand: str) -> bool:
    """옵션 낱말 `word`(`=` 앞)가 다음 낱말을 값으로 받나. 줄인 옵션(`--conf`)은 그 앞부분이
    맞는 옵션 가운데 값을 받는 것이 있으면 받는다고 본다 — 두 옵션에 걸치면 rcm 이 멈춘다."""
    values = _parser_value_options(subcommand)
    if values is None:
        return _reads_as(word, _VALUE_FALLBACK, None)
    if word in values:
        return True
    if word in (_parser_options(subcommand) or ()):
        return False  # 값을 받지 않는 다른 옵션의 이름 그대로다
    return word.startswith("--") and len(word) > 2 and any(v.startswith(word) for v in values)


def _shaped_option(argv: list[str]) -> str | None:
    """셸이 펼친 뒤 옵션이 될 수 있는 낱말 — 펼친 뒤에야 어느 옵션인지 정해지니 훅은 읽을 수
    없다. 이름을 셸이 만드는 옵션 낱말(`--port$E` · `--data-dir\\`x\\`` · `--conf*`, `=` 뒤의
    값은 보지 않는다)과, 맨 앞이 셸 글자라 `-` 로 시작할 수 있는 낱말(`$E--port` · `${E}--port`
    · `{--port,8787}` · `add $NAME`, P3 2라운드 F1)이다.

    값을 받는 옵션의 다음 낱말(`--config $D/server.toml`)은 값이라 옵션이 되지 않고(argparse 는
    `-` 로 시작하는 값을 받지 않고 멈춘다), 리다이렉션의 대상(`> $D/client.token`)은 인자가
    아니라 보지 않는다. `--` 뒤는 옵션이 아니라 보지 않는다(`_options_end`)."""
    start = _subcommand_index(argv)
    if start is None:
        return None
    subcommand = argv[start]
    end = _options_end(argv)
    index = start + 1
    while index < end:
        token = argv[index]
        redirect = _REDIRECT.match(token)
        if redirect is not None:
            index += 2 if redirect.end() == len(token) else 1
            continue
        if token.startswith("-"):
            name, equals, _ = token.partition("=")
            if _shaped(name) or "(" in name:
                return token
            if not equals and _takes_value(name, subcommand):
                index += 2  # 값 자리 — 펼쳐도 옵션으로 읽히지 않는다
                continue
        elif token[:1] in _SHAPED_START:
            return token
        index += 1
    return None


def _reads_as(word: str, names: tuple[str, ...], subcommand: str | None) -> bool:
    """옵션 낱말 `word`(`=` 앞)를 rcm 이 `names` 가운데 하나로 읽나. argparse 는 `allow_abbrev`
    를 끄지 않아 긴 옵션의 앞부분(`--conf`)도 그 옵션이다. 다른 옵션과 글자가 같으면 그 옵션이고,
    두 옵션 이상의 앞부분이면 rcm 은 거부하지만 여기서는 지키는 옵션으로 읽는다(막는 쪽). 파서의
    목록을 못 읽으면(`_parser_options` 가 None) `names` 의 앞부분을 모두 그 옵션으로 읽는다."""
    if word in names:
        return True
    if not word.startswith("--") or len(word) <= 2:
        return False
    options = _parser_options(subcommand) if subcommand else None
    if options is not None and word in options:
        return False
    pool = names if options is None else options
    return any(name in names for name in pool if name.startswith(word))


def _option_hits(
    argv: list[str],
    names: tuple[str, ...],
    subcommand: str | None = None,
    *,
    past_end: bool = False,
) -> list[tuple[str, str]]:
    """`--x v` · `--x=v` 꼴을 (옵션 낱말, 값)으로 모두, 적힌 차례로. 줄인 옵션(`--conf v`)도
    읽는다(`_reads_as`). 하위 명령 뒤의 `--` 다음은 위치 인자라 읽지 않는다(`_options_end`) —
    `past_end` 면 끝까지 읽는다(적힌 것은 모두 막는 포트처럼 넓게 볼 때)."""
    end = len(argv) if past_end else _options_end(argv)
    hits: list[tuple[str, str]] = []
    for index, token in enumerate(argv[:end]):
        if not token.startswith("-"):
            continue
        word, equals, value = token.partition("=")
        if not _reads_as(word, names, subcommand):
            continue
        if equals:
            hits.append((word, value))
        elif index + 1 < end:
            hits.append((word, argv[index + 1]))
    return hits


def _option_values(
    argv: list[str],
    names: tuple[str, ...],
    subcommand: str | None = None,
    *,
    past_end: bool = False,
) -> list[str]:
    """`--x v` · `--x=v` 꼴의 값을 모두, 적힌 차례로."""
    return [value for _, value in _option_hits(argv, names, subcommand, past_end=past_end)]


class UnsureOption(Exception):
    """되풀이한 옵션에서 rcm 이 어느 값을 쓰는지 훅이 모른다 — 부르는 쪽(`_bash_verdict`)이
    한 줄 이유로 막는다(fail closed)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _surely_reads_as(word: str, names: tuple[str, ...], subcommand: str | None) -> bool:
    """rcm 이 `word` 를 틀림없이 `names` 의 옵션으로 읽나. 글자가 같거나, 파서의 목록에서 그
    앞부분이 맞는 옵션이 하나뿐이고 그것이 `names` 에 있을 때다. 두 옵션 이상의 앞부분(`--d`)
    이거나 파서를 못 읽었으면 모른다."""
    if word in names:
        return True
    options = _parser_options(subcommand) if subcommand else None
    if options is None:
        return False
    matches = [name for name in options if name.startswith(word)]
    return len(matches) == 1 and matches[0] in names


def _option_value(
    argv: list[str], names: tuple[str, ...], subcommand: str | None = None
) -> str | None:
    """rcm 이 쓰는 값. argparse 는 같은 옵션을 되풀이하면 마지막 값을 쓴다(`--conf a
    --config=b` 면 b). 값이 갈리는데 그 가운데 rcm 이 그 옵션으로 읽는지 확실하지 않은 낱말
    (`_surely_reads_as`)이 있으면 어느 값이 이기는지 모르니 `UnsureOption` 을 낸다."""
    hits = _option_hits(argv, names, subcommand)
    if not hits:
        return None
    if len({value for _, value in hits}) > 1 and not all(
        _surely_reads_as(word, names, subcommand) for word, _ in hits
    ):
        shown = " ".join(f"{word} {value}" for word, value in hits)
        raise UnsureOption(
            f"`rcm {subcommand}` here repeats an option with different values ({shown}), and "
            "the hook cannot tell which one rcm uses, so it may be production's; write the "
            f"option once, in full. See {DOCS}."
        )
    return hits[-1][1]


def _git_target(argv: list[str], cwd: Path) -> tuple[str | None, Path]:
    """(하위 명령, 대상 레포). `-C` 가 있으면 그 폴더가 대상이다."""
    target = cwd
    subcommand: str | None = None
    index = 1
    while index < len(argv):
        token = argv[index]
        if token == "-C" and index + 1 < len(argv):
            resolved = _as_path(argv[index + 1], cwd)
            if resolved is not None:
                target = resolved
            index += 2
            continue
        if token in ("-c", "--git-dir", "--work-tree"):
            index += 2
            continue
        if token.startswith("-"):
            index += 1
            continue
        subcommand = token
        break
    return subcommand, target


# ── 판정 (순수) ──────────────────────────────────────────────────────────────


def _edit_verdict(file_path: str, cwd: Path, prod: Production) -> Verdict | None:
    target = _as_path(file_path, cwd)
    if target is None:
        return None
    found = production_root(target, prod)
    if found is None:
        return None
    name, root = found
    if root == prod.checkout:
        return Verdict(
            "deny",
            f"{target} is inside the production checkout ({prod.checkout}): the build machine "
            "runs this folder through an editable install, so editing it changes what is running "
            "right now, and the next `git pull` will conflict. Make the change in a worktree, "
            f"open a pull request to `dev`, and let it reach `main`. See {DOCS}.",
        )
    return Verdict(
        "deny",
        f"{target} is inside {name} ({root}). A development session does not write there; "
        f"give a test server its own config, port and data_dir instead. See {DOCS}.",
    )


def has_local_config(cwd: Path) -> bool:
    """rcm 이 `./rcm.toml` 을 설정으로 집나. rcm 은 파일이 아닌 후보(폴더)를 건너뛴다
    (`config.find_server_config` 의 `is_file()`, P3 2라운드 F3)."""
    return (cwd / "rcm.toml").is_file()


def _bash_verdict(
    command: str, cwd: Path, prod: Production, local_config: bool, session: Mapping[str, str]
) -> Verdict | None:
    """조각마다 판정한다. `cd <dir>` 은 뒤 조각의 cwd 를 바꾸고, 그러면 `./rcm.toml` 이 있는지도
    그 폴더에서 다시 본다(`(cd …)` 서브셸의 `cd` 도 뒤로 새지만 그쪽이 안전한 방향이다).

    `rcm setup` 은 조각으로 나누지 않는다. 운영 설치가 있고 명령이 setup 에 닿을 수 있으면
    (`_setup_net`) 명령 글 전체가 평범한 setup 명령 하나여야 한다(`_setup_verdict`, P3 4라운드).

    `rcmw` 도 명령 글 전체로 먼저 본다(M5u PR7 P3 3라운드). 운영 설치가 있고 명령이 rcmw 그물
    (`_rcmw_net`)에 들면 글 전체가 평범한 rcmw 명령 하나(`_rcmw_plain`)여야 조각 판정의 답을
    쓴다. 아니면 「cannot judge」 로 막고, 조각 판정도 막는 글이면 그 까닭을 덧붙인다. 조각
    판정은 그물 안이든 밖이든 모든 조각을 본다 — here-document 몸의 줄도 건너뛰지 않는다(P3
    5라운드)."""
    if prod.known:
        installer = _installer_verdict(command)
        if installer is not None:
            return installer
    net = prod.known and _rcmw_net(command)
    gate = _rcmw_plain(command) if net else None  # mutcheck: m5u-guard-rcmw-not-simple
    if prod.known and _setup_net(command):
        verdict = _setup_verdict(command, cwd, prod, session)
        if verdict is not None or gate is None:
            return verdict
        return _rcmw_cannot_judge(gate, prod, None)
    verdict = _segments_verdict(command, cwd, prod, local_config, session)
    if gate is not None:
        return _rcmw_cannot_judge(gate, prod, verdict)
    return verdict


#: 한 줄 설치 프로그램(M8 §4.12) — 운영 설치가 있는 컴퓨터에서 실행하는 명령을 막는다
INSTALL_SCRIPT = "rcm-install.sh"
INSTALL_MODULE = "remote_ci_monitor.install"
INSTALL_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
INSTALL_FETCHERS = frozenset({"curl", "wget"})


def _module_words(words: list[str]) -> bool:
    """`python` 의 `-m` 이 설치 프로그램 모듈을 받는 모든 철자: `-m <모듈>` · `-m<모듈>` ·
    `-Im <모듈>`(짧은 플래그 묶음의 끝 `m` 이 모듈 이름을 받는다)."""
    for at, word in enumerate(words):
        if word == "--":
            break
        found = re.fullmatch(r"-([A-Za-z]*?)m(.*)", word)
        if found is None:
            continue
        module = found.group(2) or (words[at + 1] if at + 1 < len(words) else "")
        if module == INSTALL_MODULE:
            return True
    return False


def _code_runs_installer(words: list[str]) -> bool:
    """`python -c '<글>'` 이 설치 프로그램 모듈을 가져와 **부르는** 글인가. 가져오기만 하는 글
    (`import remote_ci_monitor.install`)은 읽기라 통과한다 — 부르는 글에는 괄호가 있다."""
    for at, word in enumerate(words):
        if word == "--":
            break
        if re.fullmatch(r"-[A-Za-z]*c", word) and at + 1 < len(words):
            text = words[at + 1]
            names = INSTALL_MODULE in text or re.search(r"\bimport\s+install\b", text)
            if names and "(" in text:
                return True
    return False


def _curl_targets(words: list[str]) -> list[str]:
    """`curl` 이 파일로 쓰는 곳들 — `-o X` · `-oX` · `-fsSLo X` · `--output X` · `--output=X`.
    `-O` · `-J` · `--remote-name` 은 이름을 따로 정하지 않는 파일이라 `""` 로 센다. 하나도 없으면
    빈 목록."""
    out: list[str] = []
    for at, w in enumerate(words):
        nxt = words[at + 1] if at + 1 < len(words) else ""
        if w == "--output":
            out.append(nxt)
        elif w.startswith("--output="):
            out.append(w.split("=", 1)[1])
        elif w.startswith("--remote-name"):
            out.append("")
        elif w.startswith("--") or not w.startswith("-"):
            continue
        elif re.fullmatch(r"-[A-Za-z]*o", w):
            out.append(nxt)
        elif re.fullmatch(r"-[A-Za-z]*o.+", w):
            out.append(w.split("o", 1)[1])
        elif re.fullmatch(r"-[A-Za-z]*[OJ][A-Za-z]*", w):
            out.append("")
    return out


#: 표준 출력을 가리키는 이름들 — `-` 와 장치 파일 셋
STDOUT_NAMES = frozenset({"-", "/dev/stdout", "/dev/fd/1", "/proc/self/fd/1"})


def _wget_targets(words: list[str]) -> list[str]:
    """`wget` 이 받은 글을 쓰는 곳들 — `-O X` · `-OX` · `-qO X` · `-qO-` · `--output-document X` ·
    `--output-document=X`. `-O` 가 없으면 빈 목록이다(주소에서 딴 이름의 파일에 쓴다)."""
    out: list[str] = []
    for at, w in enumerate(words):
        nxt = words[at + 1] if at + 1 < len(words) else ""
        if w == "--output-document":
            out.append(nxt)
        elif w.startswith("--output-document="):
            out.append(w.split("=", 1)[1])
        elif w.startswith("--") or not w.startswith("-"):
            continue
        else:
            found = re.fullmatch(r"-[A-Za-z]*O(.*)", w)
            if found:
                out.append(found.group(1) or nxt)
    return out


def _fetch_to_file(head: str, words: list[str]) -> bool:
    """`curl` · `wget` 이 받은 것을 표준 출력이 아니라 파일로 쓰는가 — 그러면 셸에 파이프로 넘어가지
    않는다. 출력 대상이 하나라도 표준 출력(`STDOUT_NAMES`)이면 아니다 — `curl` 은 주소와 `-o` 를
    차례로 짝지어서 주소 여럿에 하나만 표준 출력일 수 있다."""
    if head == "curl":
        targets = _curl_targets(words)
        return bool(targets) and not any(t in STDOUT_NAMES for t in targets)
    if head == "wget":
        return not any(t in STDOUT_NAMES for t in _wget_targets(words))
    return False


def _pipelines(command: str) -> list[list[list[str]]] | None:
    """`|` 로 이어진 조각의 사슬들 — 사슬 하나는 조각마다의 낱말 목록이다. `&&` · `||` · `;` ·
    `&` 에서 사슬이 끊어진다. 따옴표는 셸처럼 읽는다. 줄바꿈이 있거나 읽지 못하면 None(이어짐을
    모른다 — 부르는 쪽이 넓게 막는다)."""
    if "\n" in command:
        return None
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    chains: list[list[list[str]]] = []
    chain: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if token in ("|", "|&"):
            if current:
                chain.append(current)
            current = []
        elif token in ("&&", "||", ";", "&", ";;"):
            if current:
                chain.append(current)
            if len(chain) > 1:
                chains.append(chain)
            chain, current = [], []
        else:
            current.append(token)
    if current:
        chain.append(current)
    if len(chain) > 1:
        chains.append(chain)
    return chains


def _installer_verdict(command: str) -> Verdict | None:
    """설치 프로그램을 **실행하는** 명령: 셸이 `rcm-install.sh` 를 읽음(`-n` 하나뿐이면 문법
    검사라 통과) · 그 경로가 명령 낱말 · `. rcm-install.sh` · `source rcm-install.sh` · 그 파일을
    `|` 로 셸에 넘김(`curl … | sh`, `cat … | sh`) · `python -m` 으로 설치 모듈(모든 철자, `--remove`
    포함) · 그 모듈을 가져와 부르는 `python -c`. 이름을 대거나 읽기만 하는 명령은 통과한다.
    허용하는 길은 없다 — 에이전트는 이 컴퓨터에서 설치 프로그램을 실행하지 않는다."""
    mentions = shell_waits = False
    for segment in _split_segments(command):
        argv = _argv(segment)
        if not argv:
            continue
        head, words = _name(argv[0]), argv[1:]
        if head.endswith(INSTALL_SCRIPT):
            return _installer_deny("runs the installer script")
        if argv[0] in (".", "source") and any(INSTALL_SCRIPT in w for w in words):
            return _installer_deny("sources the installer script into a shell")
        if head in INSTALL_SHELLS:
            names = [w for w in words if INSTALL_SCRIPT in w]
            options = [w for w in words if w.startswith("-") and INSTALL_SCRIPT not in w]
            if names and options != ["-n"]:
                return _installer_deny("hands the installer script to a shell")
            if not names:
                shell_waits = True
        if any(INSTALL_SCRIPT in w for w in words) and not _fetch_to_file(head, words):
            mentions = True
        if head.startswith("python"):
            if _module_words(words):
                return _installer_deny("runs the installer module")
            if _code_runs_installer(words):
                return _installer_deny("runs the installer module from python -c")
    chains = _pipelines(command)
    if chains is None:  # 이어짐을 모르면 넓게 본다
        if mentions and shell_waits:
            return _installer_deny("pipes the installer script into a shell")
        return None
    for chain in chains:  # 셸로 끝나는 사슬 어디에서든 설치 프로그램을 읽으면 막는다
        last = _argv(shlex.join(chain[-1]))
        if not last or _name(last[0]) not in INSTALL_SHELLS:
            continue
        if any(INSTALL_SCRIPT in w for w in last[1:]):
            continue
        for stage in chain[:-1]:
            argv = _argv(shlex.join(stage))
            if not argv:
                continue
            head, words = _name(argv[0]), argv[1:]
            if any(INSTALL_SCRIPT in w for w in words) and not _fetch_to_file(head, words):
                return _installer_deny("pipes the installer script into a shell")
    return None


def _installer_deny(what: str) -> Verdict:
    return Verdict(
        "deny",
        f"This {what}: the installer registers an rcm service and changes this computer's rcm "
        "install, and this machine is the build machine that runs production. Agents never run "
        f"the installer here (reading it is fine: cat, sh -n, shellcheck, git diff). See {DOCS}.",
    )


def _segments_verdict(
    command: str,
    cwd: Path,
    prod: Production,
    local_config: bool,
    session: Mapping[str, str],
) -> Verdict | None:
    """조각마다(`_split_segments`) 판정한다 — 처음 나온 판정이 답이다."""
    for segment in _split_segments(command):
        argv = _argv(segment)
        if not argv:
            continue
        if argv[0] == "cd":
            target = _as_path(argv[1], cwd) if len(argv) > 1 else _as_path("~", cwd)
            if target is not None:
                cwd = target
                local_config = has_local_config(cwd)
            continue
        env = _env_of(segment, session)
        try:
            verdict = _segment_verdict(
                argv, cwd, prod, local_config, env=env, redirects=_redirections(segment)
            )
        except UnsureOption as unsure:
            verdict = Verdict("deny", unsure.reason)
        if verdict is not None:
            return verdict
    return None


def _segment_verdict(
    argv: list[str],
    cwd: Path,
    prod: Production,
    local_config: bool,
    env: SegmentEnv | None = None,
    redirects: list[Redirect] | None = None,
) -> Verdict | None:
    """조각 하나의 판정. `rcm setup` 은 여기 오지 않는다 — 명령 글 전체로 `_setup_verdict` 가
    본다. `redirects` 는 셸이 이 조각에 거는 리다이렉션(`_redirections`)이다 — 모르면(None)
    `rcmw run` 의 넘기기 문서를 읽지 못한 것으로 본다."""
    head = _name(argv[0])
    env = env or SegmentEnv({})

    # 대소문자를 가리지 않는 디스크(macOS)에서는 `RCMW` 도 rcmw 를 실행한다(P3 2라운드)
    if FOLD_CASE and head.lower() == RCMW:  # mutcheck: m5u-guard-rcmw-case
        head = RCMW
    if head == RCMW:  # mutcheck: m5u-guard-misses-rcmw
        return _rcmw_verdict(argv, cwd, prod, local_config, env, redirects)
    if head == "cargo":
        inner = _cargo_rcmw(argv)  # mutcheck: m5u-guard-misses-cargo-rcmw
        verdict = _rcmw_verdict(inner, cwd, prod, local_config, env, redirects) if inner else None
        if verdict is not None:
            return Verdict(
                verdict.decision,
                f"`cargo run` here runs `rcmw` with the words after its `--`: {verdict.reason}",
            )

    if head in DESTRUCTIVE:
        found = _hit(argv[1:], cwd, prod)
        if found is not None:
            name, path = found
            return Verdict(
                "deny",
                f"`{head}` would remove or move {path}, which is inside {name}. That is the "
                f"running build machine, not a scratch directory. See {DOCS}.",
            )

    if _is_pip(argv):
        if inside(_as_path(argv[0], cwd), prod.venv):
            return Verdict(
                "ask",
                f"This installs into the service virtualenv ({prod.venv}) — it changes what the "
                "build machine runs as soon as the service restarts. Confirm only if you mean to "
                f"deploy. See {DOCS}.",
            )
        found = _hit(argv, cwd, prod)
        if found is not None:
            name, path = found
            return Verdict(
                "ask",
                f"This pip command names {path} ({name}). Confirm that you mean to change the "
                f"build machine. See {DOCS}.",
            )

    if head == "launchctl":
        words = [token for token in argv[1:] if not token.startswith("-")]
        if words and words[0] in LAUNCHCTL_MUTATING and _mentions_service(argv):
            return Verdict(
                "ask",
                "This restarts or stops the rcm service. Jobs that are running become `lost` "
                "(exit 3 for the sessions waiting on them), so do it with the queue empty. "
                f"See {DOCS}.",
            )

    if head == "systemctl":
        words = [token for token in argv[1:] if not token.startswith("-")]
        if words and words[0] in SYSTEMCTL_MUTATING and _mentions_service(argv):
            return Verdict(
                "ask",
                "This restarts or stops the rcm service. Jobs that are running become `lost` "
                f"(exit 3 for the sessions waiting on them). See {DOCS}.",
            )

    if head == "git":
        subcommand, target = _git_target(argv, cwd)
        if subcommand in GIT_MUTATING and inside(target, prod.checkout):
            if (
                subcommand in ("switch", "checkout")
                and "main" in argv[argv.index(subcommand) + 1 :]
            ):
                return None
            return Verdict(
                "deny",
                f"`git {subcommand}` in {target} would change the production checkout, and the "
                "build machine runs whatever is checked out there. Keep it on `main` and move it "
                f"only with `git pull --ff-only`. Work in a worktree instead. See {DOCS}.",
            )

    subcommand = _rcm_subcommand(argv)
    if subcommand in DB_OPENING | MIGRATING | LEAVING and prod.known:
        shaped = _shaped_option(argv)
        if shaped is not None:
            return Verdict(
                "deny",
                f"`rcm {subcommand}` here has the word `{shaped}`, which the shell expands before "
                "rcm reads it, so the hook cannot tell whether it becomes an option (`--port`, "
                "`--config`, `--data-dir`); write option names and the arguments after them "
                f"(a token name) as plain letters. See {DOCS}.",
            )
    if subcommand in ("serve", "worker") and not _wants_help(argv):
        verdict = _server_verdict(argv, cwd, prod, subcommand, local_config, env)
        if verdict is None and subcommand == "serve" and prod.known:
            verdict = _port_verdict(argv, cwd, prod, local_config, env)
        if verdict is not None:
            return verdict
    if subcommand in LEAVING and prod.known and not _wants_help(argv):
        verdict = _leave_verdict(argv, cwd, prod, env)
        if verdict is not None:
            return verdict
    if subcommand in DB_OPENING and not _wants_help(argv):
        verdict = _db_write_verdict(argv, cwd, prod, subcommand, local_config, env)
        if verdict is not None:
            return verdict
    if subcommand in MIGRATING and not _wants_help(argv):
        verdict = _migration_verdict(argv, cwd, prod, subcommand, local_config, env)
        if verdict is not None:
            return verdict
    if subcommand in DB_OPENING | MIGRATING and prod.known and not _wants_help(argv):
        verdict = _missing_config_verdict(argv, cwd, prod.config_dir, subcommand, env)
        if verdict is not None:
            return verdict

    return None


# ── Rust 워커 `rcmw` (M5u PR7 · RW24) ───────────────────────────────────────


def _rcmw_verdict(
    argv: list[str],
    cwd: Path,
    prod: Production,
    local_config: bool,
    env: SegmentEnv,
    redirects: list[Redirect] | None = None,
) -> Verdict | None:
    """`rcmw` 조각 하나. `run` 은 `rcm worker` 가 넘긴 워커이고 `supervise` 는 감싸기다. 그 밖
    (`--version`, 사용법)은 아무것도 열지 않는다.

    `rcmw run` 은 꼬리를 읽지 않는다(`handoff::parse_args`) — 워커가 여는 `data_dir` 은 fd 로
    받는 넘기기 문서가 정한다. 그래서 꼬리가 운영이면 막고, 꼬리가 시험 설정이어도 그 fd 를
    채우는 셸의 마지막 리다이렉션이 훅이 읽는 파일(`3<f`)이고 그 `data_dir` 이 운영 밖일 때만
    지나간다. 그 밖(파이프 · here-string · 앞 조각의 `exec 3<…` · `3<&4` · `$` 가 든 대상)은
    판정하지 못하니 막는다(P3 1라운드 H1)."""
    words = argv[1:]
    if words[:1] == ["supervise"]:
        return _rcmw_supervise_verdict(words, cwd, prod, local_config, env, redirects)
    if words[:1] != ["run"]:
        return None
    rest = words[1:]
    cut = rest.index("--") if "--" in rest else len(rest)
    opts, tail = rest[:cut], _drop_redirections(rest[cut + 1 :])
    if tail:
        # 꼬리는 그 워커를 넘긴 `rcm worker` 의 원래 인자다(`cli._main` 의 `follow_argv`)
        inner = _segment_verdict(["rcm", *tail], cwd, prod, local_config, env)
        if inner is not None:
            return Verdict(
                inner.decision,
                "`rcmw run` is the worker `rcm worker` hands over, and the words after its `--` "
                f"are that `rcm` command: {inner.reason}",
            )
    if not prod.known:
        return None
    fd = _rcmw_handoff_fd(_drop_redirections(opts))
    if fd is None:
        return _rcmw_unknown(fd, "no `--handoff-fd <n>`", prod)
    last = next((r for r in reversed(redirects or []) if int(fd) in r.fds), None)
    if last is None:  # mutcheck: m5u-guard-trusts-the-tail
        return _rcmw_unknown(fd, "this command does not redirect it from a file", prod)
    if last.op != "<" or not last.plain:
        return _rcmw_unknown(fd, f"`{last.raw}` is not a plain `{fd}<file`", prod)
    source = _as_path(last.target, cwd)
    if source is None:
        return _rcmw_unknown(fd, f"`{last.raw}` does not name a file", prod)
    data = _handoff_data_dir(source, cwd)
    if data is None:
        return _rcmw_unknown(fd, f"{source} is not a handoff document with a `data_dir`", prod)
    if inside(data, prod.data_dir):
        return Verdict(
            "deny",
            f"`rcmw run` here would open the production worker data directory "
            f"({prod.data_dir}): its handoff {source} names `data_dir` {data}, which "
            "`rcm worker` refuses too. Give the test worker its own `data_dir` and start it "
            f"with `rcm worker --config <its worker.toml>`. See {DOCS}.",
        )
    return None


def _rcmw_supervise_verdict(
    words: list[str],
    cwd: Path,
    prod: Production,
    local_config: bool,
    env: SegmentEnv,
    redirects: list[Redirect] | None = None,
) -> Verdict | None:
    """`rcmw supervise --parent <pid> --grace <s> -- <명령>` 은 그 명령을 실행한다 — 안의 명령을
    조각 하나로 판정한다. 안의 `env`·`VAR=` 도 그 명령의 환경이고, 조각의 리다이렉션은 안의
    명령이 물려받는다."""
    if "--" not in words:
        return None
    inner, vars_, unset, cleared = _strip_prefix(words[words.index("--") + 1 :])
    if not inner:
        return None
    inner_env = SegmentEnv(
        env.session, {**env.vars, **vars_}, env.unset | frozenset(unset), env.cleared or cleared
    )
    verdict = _segment_verdict(inner, cwd, prod, local_config, inner_env, redirects)
    if verdict is None:
        return None
    return Verdict(
        verdict.decision, f"`rcmw supervise` runs the command after its `--`: {verdict.reason}"
    )


def _rcmw_handoff_fd(opts: list[str]) -> str | None:
    """`--handoff-fd <n>` · `--handoff-fd=<n>` 의 n(숫자일 때만, `03` 은 `3`)."""
    for index, token in enumerate(opts):
        if token == "--handoff-fd" and index + 1 < len(opts):
            value = opts[index + 1]
        elif token.startswith("--handoff-fd="):
            value = token.split("=", 1)[1]
        else:
            continue
        return str(int(value)) if value.isascii() and value.isdigit() else None
    return None


#: `cargo` 의 하위 명령 앞 플래그 가운데 값을 다음 낱말로 받는 것
_CARGO_GLOBAL_VALUE = frozenset({"-C", "--config", "-Z", "--color", "--explain"})
#: `cargo run` 이 실행할 대상을 고르는 플래그
_CARGO_TARGET_FLAGS = ("--bin", "--package", "--example", "-p")


def _cargo_rcmw(argv: list[str]) -> list[str] | None:
    """`cargo [+도구] [플래그] run|r … -- <인자>` 가 `rcmw` 를 실행하면 `["rcmw", *인자]`.
    대상을 `--bin rcmw` · `--bin=rcmw` · `-p rcmw` · `--package rcmw` 로 골랐을 때만 rcmw 다
    (P3 1라운드 M2). 다른 이름 · `--example` 이 하나라도 있거나 대상을 고르지 않으면 None 이다.

    대상을 고르지 않은 `cargo run` 은 cargo 가 위로 올라가며 찾는 `Cargo.toml` 과
    `--manifest-path` 에 기대므로 글만으로 rcmw 인지 확실히 읽을 수 없다. 2라운드에는 `--` 뒤에
    `--handoff-fd` 가 있으면 rcmw 로 읽었지만, 3라운드부터는 그 낱말이 rcmw 그물(`_rcmw_net`)에
    들고 평범한 꼴(`_rcmw_plain`)이 아니라 막힌다."""
    words = argv[1:]
    index = 0
    while index < len(words) and words[index].startswith(("+", "-")):
        index += 2 if words[index] in _CARGO_GLOBAL_VALUE else 1
    if index >= len(words) or words[index] not in ("run", "r"):
        return None
    rest = words[index + 1 :]
    cut = rest.index("--") if "--" in rest else len(rest)
    named: list[tuple[str, str]] = []
    for at, word in enumerate(rest[:cut]):
        for flag in _CARGO_TARGET_FLAGS:
            if word == flag:
                named.append((flag, rest[at + 1] if at + 1 < cut else ""))
            elif word.startswith(flag + "=") or (flag == "-p" and word[:2] == "-p" and word[2:3]):
                named.append((flag, word.split("=", 1)[1] if "=" in word else word[2:]))
            else:
                continue
            break
    # 대상은 rcmw 로만  # mutcheck: m5u-guard-cargo-run-any-project
    if not named or any(flag == "--example" or value != RCMW for flag, value in named):
        return None
    return [RCMW, *rest[cut + 1 :]]


def _handoff_data_dir(source: Path, cwd: Path) -> Path | None:
    """넘기기 문서(`worker_launch.handoff` 의 JSON)의 `data_dir`. 못 읽으면 None. 정규 파일이
    아니면(FIFO · 장치) 열지 않는다 — FIFO 는 쓰는 쪽이 올 때까지 open 이 멈춘다. NUL 이 든 경로의
    `ValueError` 도 「읽지 못함」 이다(P3 2라운드 LOW)."""
    try:
        if not stat.S_ISREG(source.stat().st_mode):  # mutcheck: m5u-guard-opens-a-fifo
            return None
        with source.open("rb") as handle:
            raw = handle.read(HANDOFF_READ_LIMIT + 1)
    except (OSError, ValueError):  # mutcheck: m5u-guard-nul-path-crashes
        return None
    if len(raw) > HANDOFF_READ_LIMIT:
        return None
    try:
        doc = json.loads(raw)
    except ValueError:
        return None
    value = doc.get("data_dir") if isinstance(doc, dict) else None
    if not isinstance(value, str) or not value:
        return None
    path = Path(value).expanduser()
    return _norm(path if path.is_absolute() else cwd / path)


def _rcmw_unknown(fd: str | None, why: str, prod: Production) -> Verdict:
    where = f"fd {fd}" if fd is not None else "a file descriptor it does not name"
    return Verdict(
        "deny",
        f"`rcmw run` here reads its worker configuration from {where}, and the hook cannot "
        f"read it ({why}), so it cannot tell whether the worker opens the production data "
        f"directory ({prod.data_dir}). Start it with `rcm worker --config <test worker.toml>`, "
        f"which hands the configuration over, or give the handoff as a file (`3<handoff.json`). "
        f"See {DOCS}.",
    )


#: rcmw 를 부를 수 있는 명령의 낱말(따옴표 · 역슬래시를 벗긴 글자에서, 대소문자 없이): 이름
#: `rcmw`(경로의 끝 조각으로도)와 `handoff-fd`. 훅이 터질 때(`_about_rcm`) 쓰는 거친 낱말이다.
#: `rust/rcmw/src` · `rcmw.sha256` · `…_rcmw.py` 는 아니다
_RCMW_WORD = re.compile(r"(?<![\w.-])rcmw(?![\w./-])|handoff-fd", re.IGNORECASE)


# ── rcmw 그물과 평범한 rcmw 명령 (M5u PR7 P3 3 · 5라운드) ─────────────────────────────
#
# 1 · 2 · 3라운드 HIGH 는 가드의 셸 읽기가 bash 와 다른 철자에서 나왔다. 그래서 `rcm setup` 규칙
# (`_setup_net` · `_plain_setup` · `_only_text`)과 같은 허용 목록이 되었다(결정 2026-11-30): 그물에
# 든 글은 글 전체가 평범한 rcmw 명령 하나일 때만 조각 판정의 답을 쓴다. 3~5라운드 HIGH 는 다시
# 그물이 rcmw 의 명령 자리를 셸 문법으로 찾는 데서 나왔다(이름 바꾼 머리, 감싸기, 키워드 뒤의
# 할당, 옵션 묶음, `su -c`, 가짜 heredoc). 그래서 그물은 명령 자리를 찾지 않는다(P3 5라운드, 메인
# 세션 결정 2026-11-30): 낱말이 글 어디에든 있으면 그물이다.

#: 낱말 `--handoff-fd`(앞에 글자 · `-` 가 붙지 않은 것) — 평범한 꼴(`_rcmw_plain`)이 센다. rcmw 의
#: `run` 은 이 낱말 없이는 시작하지 않는다(`handoff::parse_args`)
_HANDOFF_WORD = re.compile(r"(?<![\w-])--handoff-fd")
#: 펼치기로 가린 `--handoff-fd` — `--h` 로 시작하는 낱말에 `$` · 백틱 · 글롭 · 중괄호가 있다
#: (`--handoff-f$X`, `--hand*`)
_HIDDEN_HANDOFF = re.compile(r"(?<![\w-])--h[\w-]*[$`*?\[{]")
#: 글 안에서 셸이 명령을 실행하는 조각
_RUNS_TEXT = ("$(", "`", "<(", ">(")
#: 그물이 명령 글을 나누는 리다이렉션 연산자 — 긴 것부터 견준다
_NET_REDIRECTS = ("<<<", "<<-", "<<", "&>>", "&>", "<>", "<&", ">&", ">>", ">|", "<", ">")
#: 그물이 낱말을 자르는 글자: 공백, 셸이 명령을 나누고 묶는 글자, 리다이렉션, 할당 · 옵션 값의
#: `=`, 중괄호 펼치기의 `{` `,` `}`, git 별칭의 `!`, `:`. 자른 조각의 이름(경로의 끝 조각)을 본다
_NET_BREAKS = re.compile(r"[\s;&|()<>`=!{},:]+")
#: 그물 밖의 평범한 cargo 하위 명령 — 빌드 · 시험 · 검사만 하고 rcmw 를 실행하지 않는다
#: (`cargo run` 은 아니다)
_CARGO_QUIET = frozenset({"build", "test", "check", "clippy", "doc", "fmt"})
#: 그 평범한 cargo 가 `--` 앞에 받는 옵션(P3 6라운드). `--no-deps` 는 `cargo doc` 의 것이다
_CARGO_FLAGS = frozenset(
    {
        "--lib", "--tests", "--release", "--locked", "--frozen", "--offline", "--workspace",
        "--all-targets", "--no-run", "--no-deps", "-q", "-v",
    }
)  # fmt: skip
#: 값을 받는 옵션 — `-p rcmw` · `--package=rcmw` · `--bin rcmw` · `--test <이름>`
_CARGO_VALUES = frozenset({"-p", "--package", "--bin", "--test"})

#: 글만 남기는 git 하위 명령과 그 글 인자(P3 4라운드 3). `git notes` 는 `add` · `append` 만이다
_GIT_TEXT_SUBCOMMANDS = frozenset({"commit", "tag"})
_GIT_MESSAGE_FLAGS = ("-m", "--message", "-F", "--file")
#: `git` 과 하위 명령 사이에 와도 되는 옵션 — `-C <폴더>` · `--no-pager` · `-P`. `-c` 는 별칭 ·
#: `core.pager` · `core.sshCommand` 로 명령을 실행하게 하므로 없다
_GIT_TEXT_GLOBALS = frozenset({"-C", "--no-pager", "-P"})
#: 글만 남기는 gh 명령(`gh pr|issue|release create|edit|comment`)과 그 글 인자
_GH_TEXT_COMMANDS = frozenset({"pr", "issue", "release"})
_GH_TEXT_ACTIONS = frozenset({"create", "edit", "comment"})
_GH_MESSAGE_FLAGS = (
    "-t", "--title", "-b", "--body", "-F", "--body-file", "-n", "--notes", "--notes-file",
)  # fmt: skip
#: 끝 낱말을 따옴표로 감싼 here-document 를 `cat` 으로 읽는 커밋 메시지(`"$(cat <<'EOF' … EOF )"`)
#: — 몸은 글자 그대로이고 `cat` 은 글만 낸다
_QUOTED_CAT = re.compile(r"\"\$\(cat <<(-?)'([A-Za-z_][A-Za-z0-9_]*)'\n(.*)\n\2\n?\)\"", re.S)
#: 글만 남기는 git · gh 명령 한 줄에 끝 낱말을 따옴표로 감싼 here-document 하나를 준 글 전체
#: (`git commit -F - <<'EOF'` … `EOF`) — 몸은 그 명령이 메시지로 읽는다(P3 5라운드)
_MESSAGE_HEREDOC = re.compile(r"([^\n]*?)<<(-?)'([A-Za-z_][A-Za-z0-9_]*)'[ \t]*\n(.*)\n\3\n?", re.S)
#: 메시지 here-document 의 첫 줄에서 따옴표 밖에 없어야 하는 글자 — 명령을 잇고 묶는 글자,
#: 펼치기 · 치환, 역슬래시, 주석, 리다이렉션(`<<` 는 따로 뗀다)
_MESSAGE_LINE_FORBIDDEN = frozenset(";&|$`(){}\\*?[]#!^<>")


def _first_word(words: list[str]) -> int | None:
    """할당(`NAME=value`)이 아닌 첫 낱말의 번호."""
    return next((at for at, word in enumerate(words) if not _ASSIGNMENT.match(word)), None)


def _message_places(words: list[str]) -> set[int] | None:
    """글만 남기는 git · gh 하위 명령이면 그 글 인자 낱말의 번호들, 아니면 None(P3 4라운드 3).

    `git [-C <폴더>] [--no-pager] commit|tag|notes add|notes append` 의 `-m` · `--message` ·
    `-F` · `--file` 값(`-m<글>` · `--message=<글>` · `-am <글>` 도), `gh pr|issue|release
    create|edit|comment` 의 `--title` · `-t` · `--body` · `-b` · `--body-file` · `-F` · `--notes`
    · `-n` · `--notes-file` 값이다. 그 밖의 git · gh(별칭 · `-c` · `rebase -x` · `bisect run` ·
    `submodule foreach` · `filter-branch`)는 보통 명령이다 — git 이 그 글을 실행한다."""
    head = _first_word(words)
    if head is None:
        return None
    name, index = _name(words[head]), head + 1
    if name == "git":
        while index < len(words) and words[index] in _GIT_TEXT_GLOBALS:
            index += 2 if words[index] == "-C" else 1
        sub, action = (words[index : index + 2] + ["", ""])[:2]
        if sub == "notes" and action in ("add", "append"):
            index += 1
        elif sub not in _GIT_TEXT_SUBCOMMANDS:
            return None
        flags = _GIT_MESSAGE_FLAGS
    elif name == "gh":
        group, action = (words[index : index + 2] + ["", ""])[:2]
        if group not in _GH_TEXT_COMMANDS or action not in _GH_TEXT_ACTIONS:
            return None
        index, flags = index + 1, _GH_MESSAGE_FLAGS
    else:
        return None
    places: set[int] = set()
    for at in range(index + 1, len(words)):
        word = words[at]
        if word == "--":
            break
        if word in flags or (name == "git" and re.fullmatch(r"-[A-Za-z]*[mF]", word)):
            places.add(at + 1)
        elif any(
            word.startswith(f + "=") if f.startswith("--") else word.startswith(f) and word != f
            for f in flags
        ):
            places.add(at)
    return places


def _quoted_cat(raw: str) -> bool:
    """적힌 낱말이 `"$(cat <<'EOF' … EOF )"` 꼴의 글인가 — 몸 안에 끝 낱말 줄이 먼저 오면 그 뒤
    줄은 `$(…)` 안의 명령이라 아니다."""
    match = _QUOTED_CAT.fullmatch(raw)
    if match is None:
        return False
    strip, word, body = match.groups()
    lines = [line.lstrip("\t") if strip else line for line in body.split("\n")]
    return word not in lines  # mutcheck: m5u-guard-rcmw-quoted-cat-ends-early


@dataclass
class _NetSegment:
    """그물이 보는 조각 하나: 낱말(따옴표를 벗긴 글자, 적힌 그대로, 리다이렉션 대상인가)과 그
    조각의 here-document 몸."""

    words: list[tuple[str, str, bool]] = field(default_factory=list)
    bodies: list[str] = field(default_factory=list)

    def plain(self) -> list[str]:
        """리다이렉션 대상이 아닌 낱말(따옴표를 벗긴 글자)."""
        return [letters for letters, _, target in self.words if not target]


def _rcmw_name(word: str, *, glob: bool = False) -> bool:
    """낱말이 rcmw 를 부르나 — 이름이나 경로의 끝 조각이 `rcmw`(대소문자를 접는 디스크에서는
    접어서). `glob` 이면 펼쳐 rcmw 가 될 수 있는 글롭(`r?mw`)도 센다."""
    name = _name(word).lower() if FOLD_CASE else _name(word)
    if name == RCMW:
        return True
    # 펼쳐 rcmw 가 될 수 있는 글롭  # mutcheck: m5u-guard-rcmw-net-misses-glob
    return glob and any(c in name for c in "*?[") and fnmatch.fnmatchcase(RCMW, name)


# ── 그물이 보는 낱말의 모양 (P3 6라운드) ──────────────────────────────────────────────
#
# `_letters` 는 따옴표 · 역슬래시만 벗긴다. 그래서 `$'rcmw'` 가 `$rcmw` 로, `$'\x72cmw'` 가
# `$x72cmw` 로 남았고 낱말에 붙은 치환(`r$(:)cmw`, ``r`:`cmw``)은 `_NET_BREAKS` 에 잘렸다. 괄호
# 글롭(`rc[!x]w`)도 괄호 안의 `!` · `,` · `:` · `=` 에서 잘렸다. 그물은 `_letters` 글과 함께
# `_shown` 글도 보고, 괄호 식 하나를 한 글자(`?`)로 본다(`_net_globs`). 이름이나 `--handoff-fd`
# 를 따옴표 · 이스케이프 · 치환 · 글롭 · 변수로 일부러 숨긴 글은 이 훅이 다 알아본다고 약속하지
# 않는다 — 실수 막기다. 위 꼴만 값싸게 막는다.

#: 낱말에 붙은 치환(`$(…)` · 백틱 · `${…}` · `$NAME` · `$[…]`) 자리 — 무엇이든 될 수 있는 조각
_ANY = ""
#: `$'…'` 의 한 글자 이스케이프
_ANSI_C = {
    "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r",
    "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?",
}  # fmt: skip
#: `$'…'` 의 숫자 이스케이프: 8진 `\NNN`, `\xHH`, `\uHHHH`, `\UHHHHHHHH`
_ANSI_C_NUMBER = re.compile(
    r"([0-7]{1,3})|x([0-9A-Fa-f]{1,2})|u([0-9A-Fa-f]{1,4})|U([0-9A-Fa-f]{1,8})"
)
#: `$` 뒤의 변수 이름과 특수 변수
_DOLLAR_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!-]")


def _ansi_c(body: str) -> str:
    """`$'…'` 몸의 이스케이프를 bash 처럼 푼다(`\\x72` · `\\162` · `\\u0072` · `\\n` · `\\cX`).
    모르는 이스케이프는 뒤 글자만 남긴다(넓게 본다)."""
    out: list[str] = []
    index = 0
    while index < len(body):
        char = body[index]
        if char != "\\" or index + 1 >= len(body):
            out.append(char)
            index += 1
            continue
        escape = body[index + 1]
        number = _ANSI_C_NUMBER.match(body, index + 1)
        if escape in _ANSI_C:
            out.append(_ANSI_C[escape])
            index += 2
        elif number is not None:
            octal, *hexes = number.groups()
            value = int(octal, 8) if octal else int(next(h for h in hexes if h), 16)
            out.append(chr(value) if value <= 0x10FFFF else "")
            index = number.end()
        elif escape == "c" and index + 2 < len(body):
            out.append(chr(ord(body[index + 2]) & 0x1F))
            index += 3
        else:
            out.append(escape)
            index += 2
    return "".join(out)


def _substitution_end(text: str, index: int) -> int | None:
    """`text[index]` 에서 시작하는 치환(`$(…)` · `$((…))` · 백틱 · `${…}` · `$[…]` · `$NAME` ·
    `$1`)이 끝난 다음 자리. 치환이 아니면 None. 닫히지 않으면 글 끝이다."""
    size = len(text)
    if text[index] == "`":
        at = index + 1
        while at < size and text[at] != "`":
            at += 2 if text[at] == "\\" else 1
        return min(at + 1, size)
    if text[index] != "$" or index + 1 >= size:
        return None
    after = text[index + 1]
    if after == "(":
        return _paren_end(text, index + 1)
    if after in "{[":
        end = text.find("}" if after == "{" else "]", index + 2)
        return end + 1 if end >= 0 else size
    name = _DOLLAR_NAME.match(text, index + 1)
    return name.end() if name is not None else None


def _shown(text: str) -> str:
    """셸이 낱말로 만들 글자 — `_letters` 와 달리 `$'…'` 의 이스케이프를 풀고(`$'\\x72cmw'` →
    `rcmw`), `$"…"` 의 `$` 를 떼며, 치환은 무엇이든 될 수 있는 조각 `_ANY` 로 둔다(`r$(:)cmw` →
    `r` `_ANY` `cmw`). 줄 잇기는 지우고 역슬래시는 뒤 글자만 남긴다. 닫히지 않은 따옴표는 글
    끝까지다."""
    out: list[str] = []
    index, size = 0, len(text)
    while index < size:
        char = text[index]
        if char == "\\":
            out.append(text[index + 1 : index + 2].replace("\n", ""))
            index += 2
        elif text.startswith("$'", index):
            at = index + 2
            while at < size and text[at] != "'":
                at += 2 if text[at] == "\\" else 1
            # `$'…'` 의 이스케이프를 푼다  # mutcheck: m5u-guard-rcmw-shown-keeps-escapes
            out.append(_ansi_c(text[index + 2 : min(at, size)]))
            index = at + 1
        elif text.startswith('$"', index):
            index += 1
        elif char == "'":
            end = text.find("'", index + 1)
            end = size if end < 0 else end
            out.append(text[index + 1 : end])
            index = end + 1
        elif char == '"':
            index += 1
            while index < size and text[index] != '"':
                end = _substitution_end(text, index)
                if end is not None:
                    out.append(_ANY)
                    index = end
                elif text[index] == "\\":
                    out.append(text[index + 1 : index + 2].replace("\n", ""))
                    index += 2
                else:
                    out.append(text[index])
                    index += 1
            index += 1
        else:
            end = _substitution_end(text, index)
            # 낱말에 붙은 치환  # mutcheck: m5u-guard-rcmw-shown-cuts-substitutions
            out.append(char if end is None else _ANY)
            index = index + 1 if end is None else end
    return "".join(out)


def _bracket_end(text: str, index: int) -> int | None:
    """`text[index]` 의 `[` 로 여는 괄호 식(`[^x]` · `[!x]` · `[a,m]` · `[[:alpha:]]` · `[=m=]`)이
    끝난 다음 자리. 공백 · `/` 전에 닫히지 않으면 None(글자 그대로의 `[`)."""
    at = index + 1
    if text[at : at + 1] in ("!", "^"):
        at += 1
    if text[at : at + 1] == "]":
        at += 1
    while at < len(text):
        if text.startswith(("[:", "[=", "[."), at):
            close = text.find(text[at + 1] + "]", at + 2)
            if close < 0:
                return None
            at = close + 2
        elif text[at] == "]":
            return at + 1
        elif text[at].isspace() or text[at] == "/":
            return None
        else:
            at += 1
    return None


def _net_globs(text: str) -> list[str]:
    """그물이 이름을 견줄 조각 — `_NET_BREAKS` 로 자르되 괄호 식 안은 자르지 않는다. 괄호 식 하나는
    한 글자 `?` 이고(막는 쪽으로 넓게), 닫히지 않은 `[` 는 글자 그대로(`[[]`), `_ANY` 는 `*` 다.
    `_ANY` 만으로 된 조각은 이름을 만들 글자가 없어 뺀다 — 그 치환 안의 글은 `_letters` 로 센다."""
    pieces: list[str] = []
    piece: list[str] = []
    lettered = False
    index = 0
    while index <= len(text):
        char = text[index] if index < len(text) else " "
        if char == "[":  # mutcheck: m5u-guard-rcmw-net-cuts-brackets
            end = _bracket_end(text, index)
            piece.append("[[]" if end is None else "?")
            lettered, index = True, index + 1 if end is None else end
            continue
        if _NET_BREAKS.fullmatch(char):
            if lettered:  # mutcheck: m5u-guard-rcmw-net-substitution-alone
                pieces.append("".join(piece))
            piece, lettered = [], False
        elif char == _ANY:
            piece.append("*")
        else:
            piece.append(char)
            lettered = True
        index += 1
    return pieces


def _net_handoff(text: str) -> bool:
    """글(적힌 그대로)에 `--handoff-fd` 나 펼치기로 가린 `--h…` 가 있나 — `_letters` 글과
    `_shown` 글(치환 자리는 `$`) 둘 다 본다."""
    for form in (_letters(text), _shown(text).replace(_ANY, "$")):
        # 낱말 `--handoff-fd`  # mutcheck: m5u-guard-rcmw-net-misses-handoff
        if "--handoff-fd" in form:
            return True
        # 펼치기로 가린 `--h…`  # mutcheck: m5u-guard-rcmw-net-misses-hidden
        if _HIDDEN_HANDOFF.search(form):
            return True
    return False


def _net_named(text: str) -> bool:
    """글(적힌 그대로)에 rcmw 를 부를 수 있는 낱말이 있나 — `_letters` 글을 `_NET_BREAKS` 로 자른
    조각과, `_letters` · `_shown` 글의 `_net_globs` 조각 가운데 이름이 rcmw 이거나 rcmw 에 맞을 수
    있는 글롭(`_rcmw_name`)이 있으면 참이다."""
    letters = _letters(text)
    pieces = _NET_BREAKS.split(letters)
    # 감싼 이름 · 괄호 글롭  # mutcheck: m5u-guard-rcmw-net-ignores-shown
    pieces += _net_globs(letters) + _net_globs(_shown(text))
    return any(_rcmw_name(piece, glob=True) for piece in pieces)


def _net_hit(text: str) -> bool:
    """글에 그물 낱말(`_net_handoff` · `_net_named`)이 있나."""
    return _net_handoff(text) or _net_named(text)


def _quoted_end(command: str, index: int) -> int | None:
    """`command[index]` 에서 시작하는 따옴표 · 치환 조각(`'…'` · `$'…'` · `"…"` · `$(…)` ·
    `${…}` · 백틱)이 끝난 다음 자리. 닫히지 않으면 None."""
    if command.startswith("$'", index):
        at = index + 2
        while at < len(command) and command[at] != "'":
            at += 2 if command[at] == "\\" else 1
        return at + 1 if at < len(command) else None
    if command.startswith("$(", index):
        end = _paren_end(command, index + 1)
        return end if command[end - 1 : end] == ")" else None
    if command.startswith("${", index):
        end = command.find("}", index)
        return end + 1 if end >= 0 else None
    char = command[index]
    if char == "'":
        end = command.find("'", index + 1)
        return end + 1 if end >= 0 else None
    at = index + 1
    while at < len(command) and command[at] != char:
        if command[at] == "\\":
            at += 2
        elif char == '"' and command.startswith(("$(", "`"), at):
            inner = _quoted_end(command, at)
            if inner is None:
                return None
            at = inner
        else:
            at += 1
    return at + 1 if at < len(command) else None


def _net_segments(command: str) -> list[_NetSegment] | None:
    """명령 글을 그물이 보는 조각으로 — 따옴표 · 치환을 한 낱말로 묶고, `;` · `&` · `|` · 괄호 ·
    줄바꿈에서 나누며, here-document 몸은 낱말이 아니라 그 조각의 몸으로 둔다. 리다이렉션 연산자
    뒤 낱말은 대상이다. 따옴표가 닫히지 않으면 None(모른다). 그물은 이 조각에서 git · gh 의 메시지
    값만 가려낸다 — 몸도 대상도 낱말로 센다(`_net_texts`)."""
    segments = [_NetSegment()]
    raw: list[str] = []
    target = False  # 다음 낱말이 리다이렉션 대상이다
    delimiter: bool | None = None  # 다음 낱말이 here-document 끝 낱말이다(`<<-` 면 참)
    pending: list[tuple[_NetSegment, str, bool]] = []

    def flush() -> None:
        nonlocal target, delimiter
        if not raw:
            return
        text = "".join(raw)
        raw.clear()
        letters = _letters(text)
        if delimiter is not None:
            pending.append((segments[-1], letters, delimiter))
            delimiter = None
        segments[-1].words.append((letters, text, target))
        target = False

    index, size = 0, len(command)
    while index < size:
        char = command[index]
        if char == "\\":
            if not command.startswith("\\\n", index):
                raw.append(command[index : index + 2])
            index += 2
            continue
        if char in "'\"`" or command.startswith(("$'", "$(", "${"), index):
            end = _quoted_end(command, index)
            if end is None:
                return None
            raw.append(command[index:end])
            index = end
            continue
        if char in " \t":
            flush()
            index += 1
            continue
        if char == "\n":
            flush()
            segments.append(_NetSegment())
            index += 1
            for segment, word, strip in pending:
                start = index
                while index < size:
                    end = command.find("\n", index)
                    line = command[index : end if end >= 0 else size]
                    after = end + 1 if end >= 0 else size
                    if (line.lstrip("\t") if strip else line) == word:
                        segment.bodies.append(command[start:index])
                        index = after
                        break
                    index = after
                else:
                    segment.bodies.append(command[start:index])
            pending.clear()
            continue
        op = next((o for o in _NET_REDIRECTS if command.startswith(o, index)), None)
        if op is not None:
            flush()
            target = True
            if op in ("<<", "<<-"):
                delimiter = op == "<<-"
            index += len(op)
            continue
        if char in ";&|()":
            flush()
            segments.append(_NetSegment())
            index += 1
            continue
        raw.append(char)
        index += 1
    flush()
    return segments


def _net_texts(segments: list[_NetSegment]) -> list[str]:
    """그물이 보는 글(적힌 그대로 — 따옴표 · 이스케이프는 `_net_hit` 이 읽는다) — 모든
    낱말(리다이렉션 대상 · here-document 끝 낱말 포함)과 몸. 글만 남기는 git · gh 하위 명령의
    메시지 값(`_message_places`)만 뺀다. 메시지 값에 명령 치환이 있으면 센다 —
    `"$(cat <<'EOF' … EOF)"` 꼴(`_quoted_cat`)이면 그 몸도 메시지다."""
    out: list[str] = []
    for segment in segments:
        messages = _message_places(segment.plain())  # mutcheck: m5u-guard-rcmw-net-trusts-any-git
        at = 0
        for _, raw, target in segment.words:
            message = not target and messages is not None and at in messages
            at += not target
            runs = any(piece in raw for piece in _RUNS_TEXT) and not _quoted_cat(raw)
            if message and not runs:  # mutcheck: m5u-guard-rcmw-net-trusts-git
                continue
            out.append(raw)
        # here-document 몸  # mutcheck: m5u-guard-rcmw-net-skips-bodies
        out += segment.bodies
    return out


def _message_heredoc(command: str) -> str | None:
    """명령 글 전체가 메시지 here-document 꼴이면 그 첫 줄(`<<'EOF'` 앞), 아니면 None(P3 5라운드).

    꼴은 정확히 이렇다: 한 줄의 글만 남기는 git · gh 명령(`_message_places`)에 끝 낱말을 따옴표로
    감싼 `<<'WORD'` 하나, 몸, 끝 낱말 줄, 그리고 끝. 첫 줄에는 따옴표 밖에
    `_MESSAGE_LINE_FORBIDDEN` 이 없고 큰따옴표 안에 `$` · 백틱 · 역슬래시가 없다 — 주석 안의 `<<`
    (`# <<'EOF'`), 수식(`$[1<<2]`), 둘째 명령(`&& …`)이면 몸은 셸이 실행하는 줄일 수 있다. 몸
    안에 끝 낱말 줄이 먼저 오면 그 뒤는 명령이라 아니다."""
    match = _MESSAGE_HEREDOC.fullmatch(command)
    if match is None:
        return None
    line, strip, word, body = match.groups()
    if word in (x.lstrip("\t") if strip else x for x in body.split("\n")):
        return None
    quote = ""
    for char in line:
        if quote:
            if quote == '"' and char in "$`\\":
                return None
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in _MESSAGE_LINE_FORBIDDEN:  # mutcheck: m5u-guard-rcmw-message-heredoc-loose
            return None
    segments = _net_segments(line)
    if quote or segments is None or len(segments) != 1:
        return None
    return line if _message_places(segments[0].plain()) is not None else None


def _quiet_cargo(command: str) -> list[str] | None:
    """명령 글 전체가 조각 하나짜리 평범한 `cargo build|test|check|clippy|doc|fmt …` 이면 그
    `--` 뒤 꼬리(시험 이름 거르기 · 도구 인자)의 낱말, 아니면 None(P3 5 · 6라운드).

    평범한 낱말뿐이고(`_plain_rcmw_tokens`: 한 줄, `;` · `|` · `$` · 백틱 · 괄호 · 역슬래시 ·
    글롭 · `#` 없음, 그래서 `&&` 도 없다) 리다이렉션이 없다. `--` 앞의 옵션은 `_CARGO_FLAGS` 와
    값을 받는 `_CARGO_VALUES`(`-p rcmw` · `--bin=rcmw`, 값은 `-` 로 시작하지 않는다)뿐이다.
    `--config`(runner · rustc-wrapper · browser 로 rcmw 를 돌린다) · `-Z` · `--manifest-path` ·
    `--target-dir` · `+도구` · 위치 인자가 있으면 아니다. `cargo run` · `cargo install` 도 아니다.
    꼬리의 낱말은 그물이 그대로 센다."""
    parsed = _plain_rcmw_tokens(command)
    if isinstance(parsed, str):
        return None
    words, redirects = parsed
    # 평범한 cargo 한 조각  # mutcheck: m5u-guard-rcmw-quiet-cargo-loose
    if redirects or len(words) < 2 or words[0] != "cargo" or words[1] not in _CARGO_QUIET:
        return None
    at = 2
    while at < len(words):
        word = words[at]
        if word == "--":
            return words[at + 1 :]
        name, eq, value = word.partition("=")
        if word in _CARGO_FLAGS:
            at += 1
        elif word in _CARGO_VALUES and words[at + 1 : at + 2] and words[at + 1][:1] != "-":
            at += 2
        elif eq and name.startswith("--") and name in _CARGO_VALUES and value[:1] not in "-":
            at += 1
        else:  # 받지 않는 옵션 · 위치 인자  # mutcheck: m5u-guard-rcmw-quiet-cargo-any-option
            return None
    return []


def _rcmw_net(command: str) -> bool:
    """이 명령이 `rcmw run` 을 부를 수 있나 — rcmw 의 하나뿐인 그물(M5u PR7 P3 5라운드).

    운영 설치가 있을 때 명령 글 어디에든(따옴표 글 · 인자 · 리다이렉션 대상 · here-document 몸
    포함) 다음 하나가 있으면 참이다(`_net_hit`): 따옴표를 벗긴 글(`_letters`)이나 이스케이프를
    풀고 치환을 「무엇이든」 으로 둔 글(`_shown`)을 공백 · 셸 구분자 · `=` 등(`_NET_BREAKS`)으로
    자른 조각의 이름(경로의 끝 조각)이 `rcmw`(대소문자를 접는 디스크에서는 접어서)이거나 펼쳐
    rcmw 가 될 수 있는 글롭이다(`_rcmw_name`, 괄호 식 하나는 한 글자 — `_net_globs`), 또는 글에
    `--handoff-fd` 나 펼치기로 가린 `--h…`(`_HIDDEN_HANDOFF`)가 있다. 명령 자리를 찾지 않는다.

    그물 밖은 셋뿐이다. 글만 다루는 명령(`_only_text`), 글만 남기는 git · gh 의 메시지 값
    (`_net_texts` 가 뺀다. 글 전체가 `_message_heredoc` 꼴이면 그 몸도), 조각 하나짜리 평범한
    `cargo build|test|check|clippy|doc|fmt`(`_quiet_cargo` — 정한 옵션만, `--` 앞의 rcmw 이름만
    빼고 `--handoff-fd` 와 꼬리는 센다). 명령 글을 나누지 못하면(닫히지 않은 따옴표) 글 전체를
    본다. 이름이나 `--handoff-fd` 를 따옴표 · 이스케이프 · 치환 · 글롭 · 변수로 일부러 숨긴 글은
    이 훅이 다 알아본다고 약속하지 않는다 — 실수 막기다."""
    if _only_text(command):  # mutcheck: m5u-guard-rcmw-net-reads-text
        return False
    line = _message_heredoc(command)
    if line is not None:  # mutcheck: m5u-guard-rcmw-net-message-body
        command = line
    tail = _quiet_cargo(command)  # mutcheck: m5u-guard-rcmw-net-trusts-cargo
    segments = _net_segments(command)
    texts = [command] if segments is None else _net_texts(segments)
    for text in texts:
        if _net_handoff(text):
            return True
        # 어디에 있든 rcmw 낱말  # mutcheck: m5u-guard-rcmw-net-misses-word
        if tail is None and _net_named(text):
            return True
    # 평범한 cargo 의 `--` 뒤 꼬리  # mutcheck: m5u-guard-rcmw-net-trusts-cargo-tail
    return tail is not None and any(_net_named(word) for word in tail)


#: 평범한 rcmw 명령에 없는 글자 — 명령을 잇는 글자(`;` · `|`), 펼치기(`$` · 백틱 · 중괄호 · 글롭 ·
#: `!` · `^`), 묶음 · 치환(괄호), 역슬래시, 주석 `#`. `&` · `<` · `>` 는 리다이렉션의 꼴만 받는다
_PLAIN_RCMW_FORBIDDEN = frozenset(";|$`(){}\\*?[]#!^")
#: 평범한 리다이렉션: fd 숫자(ASCII) 와 연산자. `<<` · `<>` · `<&` · `>|` 는 받지 않는다
_PLAIN_REDIRECT = re.compile(r"([0-9]*)(&>>|&>|>>|>&|>|<)")
#: 평범한 낱말: 따옴표 없는 글자와 통째로 감싼 `'…'` · `"…"` 조각을 이은 것
_PLAIN_RCMW_WORD = re.compile(r"""(?:[^ \t'"<>&]+|'[^']*'|"[^"]*")+""")
_PLAIN_PIECE = re.compile(r"""'([^']*)'|"([^"]*)"|([^'"]+)""")


@dataclass(frozen=True)
class _PlainRedirect:
    """평범한 리다이렉션 하나 — 채우는 fd, 연산자, 따옴표를 벗긴 대상."""

    fds: frozenset[int]
    op: str
    target: str


def _unquote(word: str) -> str:
    """평범한 낱말의 따옴표를 벗긴다(평범한 글에는 역슬래시 · `$` 가 없으니 글자 그대로다)."""
    pieces = (next(g for g in m.groups() if g is not None) for m in _PLAIN_PIECE.finditer(word))
    return "".join(pieces)


def _plain_expands(text: str) -> bool:
    """셸이 펼칠 수 있는 낱말인가 — `=` 로 시작하거나(zsh 의 `=명령`), 맨 앞의 `~` · `~/` 밖에
    `~` 가 있다(`~user`, 가운데의 `~`)."""
    if text.startswith("="):  # mutcheck: m5u-guard-rcmw-plain-expands
        return True
    rest = text[2:] if text.startswith("~/") else text[1:] if text == "~" else text
    return "~" in rest


def _quoted_tilde(word: str) -> bool:
    """적힌 낱말의 따옴표 안에 `~` 가 있나. 셸은 따옴표 안의 `~` 를 홈으로 펼치지 않는다
    (`3<'~/h.json'` 은 cwd 의 `./~/h.json`) — 훅의 경로 읽기(`_as_path`)는 펼치므로 그 꼴은
    평범하지 않다(P3 4라운드 4a)."""
    pieces = (m.group(1) or m.group(2) or "" for m in _PLAIN_PIECE.finditer(word))
    return any("~" in piece for piece in pieces)  # mutcheck: m5u-guard-rcmw-plain-quoted-tilde


def _plain_rcmw_tokens(command: str) -> tuple[list[str], list[_PlainRedirect]] | str:
    """평범한 글을 (따옴표를 벗긴 낱말, 리다이렉션)으로. 평범하지 않으면 그 까닭."""
    for char in command:
        if char == "\n":
            return "more than one line"
        if not (" " <= char <= "~" or char == "\t"):
            return f"the character {char!r}, which is not printable ASCII"
    bad = next((c for c in command if c in _PLAIN_RCMW_FORBIDDEN), None)
    if bad is not None:
        return f"`{bad}`, which the shell uses to join, group or expand words"
    words: list[str] = []
    redirects: list[_PlainRedirect] = []
    index, size = 0, len(command)
    while True:
        while index < size and command[index] in " \t":
            index += 1
        if index >= size:
            return words, redirects
        match = _PLAIN_REDIRECT.match(command, index)
        if match is not None:
            fd_text, op = match.groups()
            at = match.end()
            if op == "<" and command[at : at + 1] in ("<", ">", "&"):
                return f"`{command[index : at + 1]}`, which is not a plain `<file`"
            while at < size and command[at] in " \t":
                at += 1
            word = _PLAIN_RCMW_WORD.match(command, at)
            if word is None or (word.end() < size and command[word.end()] not in " \t"):
                return f"`{command[index:]}`, which is not a plain redirection to one file"
            target = _unquote(word.group(0))
            if _plain_expands(target) or _quoted_tilde(word.group(0)):
                return f"`{word.group(0)}`, which the shell may expand or leaves as it is"
            fd = int(fd_text) if fd_text else None
            if op == ">&":
                if not (target.isascii() and target.isdigit()):
                    return f"`{command[index : word.end()]}`, which is not `N>&M`"
                fds = frozenset({1 if fd is None else fd})
            elif op in ("&>", "&>>"):
                if fd is not None:
                    return f"`{command[index : word.end()]}`, which is not a plain redirection"
                fds = frozenset({1, 2})
            else:
                fds = frozenset({fd if fd is not None else (0 if op == "<" else 1)})
            redirects.append(_PlainRedirect(fds, op, target))
            index = word.end()
            continue
        word = _PLAIN_RCMW_WORD.match(command, index)
        if word is None or (word.end() < size and command[word.end()] not in " \t"):
            return f"`{command[index:].split()[0]}`, which is not a plain word"
        text = _unquote(word.group(0))
        if _plain_expands(text) or _quoted_tilde(word.group(0)):
            return f"`{word.group(0)}`, which the shell may expand or leaves as it is"
        words.append(text)
        index = word.end()


def _plain_rcmw_args(args: list[str]) -> tuple[str | None, int | None]:
    """rcmw 의 인자(`rcmw` 뒤)가 평범한 꼴인가 — (까닭 또는 None, `run` 의 넘기기 fd 또는 None).

    `run` 은 rcmw 가 받는 꼴 그대로 `--handoff-fd <ASCII 숫자> [-- <꼬리>]` 이다
    (`handoff::parse_args`). `supervise … -- <명령>` 은 안쪽 명령을 같은 규칙으로 본다: 안쪽이
    rcmw · `cargo run` 이면 그 꼴이고, 다른 명령이면 할당 · 감싸기 · 런처가 아니어야 한다. 그 밖
    (`--version`, 사용법)은 아무것도 열지 않는다."""
    if args[:1] == ["run"]:
        rest = args[1:]
        if (
            len(rest) < 2
            or rest[0] != "--handoff-fd"
            or re.fullmatch(r"[0-9]+", rest[1]) is None
            or (len(rest) > 2 and rest[2] != "--")
        ):
            return "`rcmw run` words other than `--handoff-fd <n> [-- …]`", None
        return None, int(rest[1])
    if args[:1] == ["supervise"] and "--" in args:
        inner = args[args.index("--") + 1 :]
        if not inner:
            return None, None
        head = inner[0]
        if _rcmw_name(head) or _name(head) == "cargo":
            return _plain_rcmw_argv(inner)
        # 안쪽의 할당 · 감싸기 · 런처  # mutcheck: m5u-guard-rcmw-plain-supervise-wrapper
        if _ASSIGNMENT.match(head) or _name(head) in _LAUNCHERS | {"cd", "pushd"}:
            return f"`{head}` after `rcmw supervise … --`, which runs another command", None
    return None, None


def _plain_cargo(argv: list[str]) -> list[str] | str:
    """평범한 `cargo run` 이 rcmw 를 고르면 rcmw 의 인자(`--` 뒤), 아니면 까닭. 대상은 `--bin
    rcmw` · `--bin=rcmw` · `-p rcmw` · `--package rcmw` 로만 고른다 — 대상을 고르지 않은
    `cargo run` 은 cargo 가 찾는 작업 공간에 기대므로 받지 않는다."""
    inner = _cargo_rcmw(argv)
    if inner is None:
        return "a `cargo` command other than a `cargo run` that picks `--bin rcmw` or `-p rcmw`"
    return inner[1:]


def _plain_rcmw_argv(argv: list[str]) -> tuple[str | None, int | None]:
    """평범한 낱말의 argv 가 rcmw 명령인가 — (까닭 또는 None, 넘기기 fd 또는 None)."""
    head = argv[0]
    if _name(head) == "cargo" or (FOLD_CASE and _name(head).lower() == "cargo"):
        inner = _plain_cargo(argv)
        if isinstance(inner, str):
            return inner, None
        return _plain_rcmw_args(inner)
    if not _rcmw_name(head):  # mutcheck: m5u-guard-rcmw-plain-any-head
        return (
            f"`{head}` in the command's place — only `rcmw …` (by name or path) or "
            "`cargo run --bin rcmw -- …` is read",
            None,
        )
    return _plain_rcmw_args(argv[1:])


def _rcmw_plain(command: str) -> str | None:
    """명령 글 **전체**가 평범한 rcmw 명령 하나면 None, 아니면 까닭 한 마디.

    평범한 rcmw 명령은 이렇다. 한 줄의 printable ASCII 이고 `_PLAIN_RCMW_FORBIDDEN` 이 없다. 그래서
    조각이 하나뿐이고(`;` · `&&` · `||` · `|` · `&` · 줄바꿈이 없다) 명령 치환 · 글롭 · 역슬래시 ·
    `$` 도 없다. 낱말은 따옴표 없는 글자나 통째로 감싼 `'…'` · `"…"` 이고, `=` 로 시작하지 않으며
    `~` 는 따옴표 밖 맨 앞의 `~` · `~/` 뿐이다(`'~/h.json'` 은 펼쳐지지 않는다). 명령 자리는
    rcmw(이름이나 경로, 끝 조각이 rcmw)이거나 rcmw 를 고른 `cargo run` 이다 — 그래서 `cd` ·
    `pushd` · 감싸기 · 할당이 없다. 리다이렉션은 낱말 앞에서 시작하는 `N<f` · `<f` · `>f` ·
    `N>f` · `>>f` · `N>>f` · `N>&M` · `&>f` · `&>>f` 뿐이다. `rcmw run --handoff-fd N` 이면
    fd N 을 채우는 입력 리다이렉션이 정확히 하나(`N<파일`, N 이 0 이면 `<파일` 도)이고 다른
    입력 리다이렉션도, fd N 에 거는 다른 리다이렉션도 없다 — 같은 fd 가 둘이면 「마지막이
    이긴다」(bash) 와 「둘을 잇는다」(zsh 의 MULTIOS) 가 갈리니 막는다. 낱말 `--handoff-fd` 는 그
    자리 하나에만 있다."""
    parsed = _plain_rcmw_tokens(command)
    if isinstance(parsed, str):
        return parsed
    words, redirects = parsed
    if not words:
        return "no command"
    why, fd = _plain_rcmw_argv(words)
    if why is not None:
        return why
    handoffs = sum(1 for w in words + [r.target for r in redirects] if _HANDOFF_WORD.search(w))
    if handoffs != (0 if fd is None else 1):  # mutcheck: m5u-guard-rcmw-plain-extra-handoff
        return "a `--handoff-fd` word outside `rcmw run --handoff-fd <n>`"
    if fd is None:
        return None
    inputs = [r for r in redirects if r.op == "<"]
    # 넘기기 fd 의 입력은 정확히 하나  # mutcheck: m5u-guard-rcmw-plain-duplicate-fd
    if len(inputs) != 1 or fd not in inputs[0].fds:
        return f"not exactly one input redirection, `{fd}<file`, for fd {fd}"
    # 넘기기 fd 에 거는 다른 리다이렉션  # mutcheck: m5u-guard-rcmw-plain-other-redirect
    if any(fd in r.fds for r in redirects if r.op != "<"):
        return f"another redirection of fd {fd}"
    return None


def _rcmw_cannot_judge(why: str, prod: Production, alone: Verdict | None) -> Verdict:
    """그물에 든 글이 평범한 rcmw 명령이 아닐 때의 거절. 조각 판정도 막는 글이면(`alone`) 그
    까닭을 덧붙인다 — 무엇을 고쳐야 하는지 둘 다 보인다."""
    also = ""
    if alone is not None and alone.decision == "deny":
        also = f" On its own it is refused too: {alone.reason}"
    return Verdict(
        "deny",
        "cannot judge — this command can run `rcmw run` (it has the word `rcmw`, a glob that "
        f"matches it, or `--handoff-fd` somewhere in it), but it is not one plain `rcmw` "
        f"command: {why}. The hook reads only `rcmw run --handoff-fd <n> <n><file> [-- <rcm "
        "worker words>]` (also through `cargo run --bin rcmw -- …` or `rcmw supervise … -- "
        "<command>`) written alone: one command on one line, with no `cd`, wrapper, "
        "`NAME=value`, `$`, glob, backslash or second command and exactly one `<n><file>`. "
        f"Anything else could open the production data directory ({prod.data_dir}) without the "
        "hook seeing it. Run the plain command (or a plain `cargo build -p rcmw`) as its own "
        "Bash call, start the worker with `rcm worker --config <test worker.toml>`, or write "
        f"text with the Write tool and pass the file (`git commit -F <file>`). See {DOCS}.{also}",
    )


def _missing_config_verdict(
    argv: list[str], cwd: Path, prod_config_dir: Path | None, subcommand: str, env: SegmentEnv
) -> Verdict | None:
    """글자 그대로 적힌 설정(`--config` · `RCM_CONFIG`)이 훅이 볼 때 파일이 아니면 막는다. 같은
    명령의 앞 조각이 그 파일을 만들 수 있다(`cp <운영 설정> /tmp/x.toml && rcm serve --config
    /tmp/x.toml` — 운영 포트 · 운영 data_dir, P3 2라운드 F2). 셸 글자가 든 경로(`$D/server.toml`,
    test-server.md 의 띄우기 줄)는 판정하지 못하니 지나간다 — 앞 조각이 그 경로에 쓰는지까지는
    보지 않는다. `rcm worker` 는 `RCM_CONFIG` 를 읽지 않는다(`cli._worker_config`)."""
    config = _option_value(argv, ("--config", "-c"), subcommand) or None
    shown = f"--config {config}"
    if config is None and subcommand != "worker":
        config = env.get("RCM_CONFIG") or None  # CLI 도 빈 `RCM_CONFIG=` 는 무시한다
        shown = f"RCM_CONFIG={config}"
    if config is None or _shaped(config) or "(" in config:
        return None
    path = _as_path(config, cwd)
    if path is None or inside(path, prod_config_dir) or path.is_file():
        return None  # 운영 설정 폴더 안이면 앞의 규칙이 운영 설정으로 이미 판정했다
    return Verdict(
        "deny",
        f"`rcm {subcommand}` here reads the config `{shown}`, which is not a file when the hook "
        "looks, so the hook cannot read its port or `data_dir`; if an earlier part of this "
        "command makes it (a copy of the production config keeps production's port and data "
        f"directory), make the file in a command of its own first. See {DOCS}.",
    )


# ── 다른 빌드가 옛 DB 를 올리는 것 (사건 6f) ─────────────────────────────────


def _venv_of(argv: list[str], cwd: Path) -> Path | None:
    """이 조각이 실행하는 파일이 든 venv. venv 의 `bin/python` 은 바탕 인터프리터로 가는
    심링크라 먼저 풀지 않은 경로를 보고, 그다음 실제 파일(`~/.local/bin/rcm` → venv)을 본다."""
    token = argv[0]
    if "/" in token:
        found: Path | None = _as_path(token, cwd)
    else:
        located = _which(token)
        found = Path(located) if located else None
    if found is None:
        return None
    for candidate in (found, Path(os.path.realpath(found))):
        venv = _norm(candidate.parent.parent)
        if (venv / "pyvenv.cfg").exists():
            return venv
    return None


def _db_user_version(db: Path) -> int | None:
    """sqlite 헤더의 user_version(오프셋 60, 4바이트 big-endian). 연결하지 않는다 — 연결은 그
    자체로 `-wal`·`-shm` 을 만들고, 이 훅은 아무것도 바꾸면 안 된다. 없거나 sqlite 가 아니면
    None."""
    try:
        with db.open("rb") as handle:
            header = handle.read(100)
    except OSError:
        return None
    if len(header) < 64 or not header.startswith(SQLITE_MAGIC):
        return None
    wal = db.with_name(db.name + "-wal")
    try:
        if wal.stat().st_size > 0:
            return None  # 새 user_version 이 아직 -wal 에만 있을 수 있다 — 헤더는 낡았을지 모른다
    except OSError:
        pass
    return int.from_bytes(header[60:64], "big")


def _build_db_version(venv: Path) -> int | None:
    """그 venv 의 빌드가 아는 `DB_VERSION` — editable 이면 원본의 `store.py`, 아니면
    site-packages 의 것. 못 찾거나 숫자가 없으면 None."""
    stores: list[Path] = []
    source = _editable_source(venv)
    if source is not None:
        stores.append(source / "src" / "remote_ci_monitor" / "store.py")
    stores.extend(sorted(venv.glob("lib/python*/site-packages/remote_ci_monitor/store.py")))
    for store in stores:
        try:
            text = store.read_text(encoding="utf-8")
        except OSError:
            continue
        match = DB_VERSION_RE.search(text)
        if match:
            return int(match.group(1))
    return None


def _migration_verdict(
    argv: list[str],
    cwd: Path,
    prod: Production,
    subcommand: str,
    local_config: bool,
    env: SegmentEnv,
) -> Verdict | None:
    """유효 `data_dir` 의 DB 가 이 빌드보다 옛 판이면 막는다 — 열면 그 자리에서 올라가고, 그 DB 를
    만든 옛 빌드는 다시 못 연다. 서비스 venv 가 운영 데이터를 여는 것은 배포 뒤의 정상 운영이다."""
    if env.vars.get(ALLOW_MIGRATE) == "1":
        return None
    venv = _venv_of(argv, cwd)
    if venv is None:
        return None
    effective = _effective_data_dir(argv, cwd, prod, local_config, env, subcommand)
    if effective is None:
        return None
    if not effective.is_absolute():
        effective = _norm(cwd / effective)  # CLI 도 상대 `data_dir` 을 작업 폴더 기준으로 연다
    if inside(venv, prod.venv) and inside(effective, prod.data_dir):
        return None
    db = effective / DB_FILE
    have = _db_user_version(db)
    want = _build_db_version(venv)
    if have is None or want is None or have >= want:
        return None
    return Verdict(
        "deny",
        f"`rcm {subcommand}` here opens {db} (v{have}) with the build in {venv}, which knows "
        f"v{want}: it migrates that database from v{have} to v{want} on open, and the build that "
        "made it will refuse it afterwards (2026-11-20, a dev database went v7 → v24 this way). "
        "Point `--data-dir` or a config of its own at a new data_dir, or prefix the command with "
        f"`{ALLOW_MIGRATE}=1` if migrating this database is the point. See {DOCS}.",
    )


def _executable(argv: list[str], cwd: Path) -> Path | None:
    """이 조각이 실행하는 파일. `python -m …` 이면 그 python, 맨 이름이면 PATH 로 푼다."""
    token = argv[0]
    if "/" in token:
        return _as_path(token, cwd)
    found = _which(token)
    return _norm(Path(os.path.realpath(found))) if found else None


def _config_data_dir(config: Path) -> Path | None:
    """설정 파일의 `data_dir` — `server.toml` 은 `[server].data_dir`, `worker.toml` 은 최상위 키.
    없으면 기본값. 못 읽으면 None — CLI 도 그 자리에서 먼저 실패한다.

    CLI(`ServerConfig.data_dir`)와 같이 `expanduser` 만 한다 — `$VAR` 은 펼치지 않는다."""
    if tomllib is None:
        return None
    try:
        with config.open("rb") as handle:
            raw = tomllib.load(handle)
        section = raw.get("server")  # worker.toml 에서는 `server` 가 URL 문자열이다
        declared = section.get("data_dir") if isinstance(section, dict) else raw.get("data_dir")
    except (OSError, tomllib.TOMLDecodeError, AttributeError):
        return None
    if isinstance(declared, str) and declared:
        return _norm(Path(declared).expanduser())
    return _norm(Path(DEFAULT_DATA_DIR).expanduser())


def _effective_data_dir(
    argv: list[str],
    cwd: Path,
    prod: Production,
    local_config: bool,
    env: SegmentEnv,
    subcommand: str = "token",
) -> Path | None:
    """CLI 와 같은 우선순위로 이 명령이 열 데이터 디렉터리를 정한다: `--data-dir` →
    `$RCM_SERVER_DATA_DIR` → 선택된 설정(`--config` → `$RCM_CONFIG` → `./rcm.toml` →
    `$XDG_CONFIG_HOME/rcm/server.toml` → 운영 설정)의 `data_dir` → 기본값. 모르면 None(막지 않는다).

    `RCM_SERVER_DATA_DIR` 은 CLI 의 env 덮어쓰기(`RCM_<SECTION>_<KEY>`, config.py `_env_overrides`)
    다 — 설정 파일보다 우선하고 `--data-dir` 보다는 뒤다. `[server]` 의 다른 키도 env 로 덮이지만
    DB 의 자리를 정하는 경로 키는 `data_dir` 하나라 그것만 본다. 빈 값(`RCM_SERVER_DATA_DIR=`)도
    CLI 는 적용한다 — `data_dir = ""` 은 현재 디렉터리다. `worker` 는 `[server]` 를 읽지 않으니
    그 env 는 건너뛴다(`load_worker_config` 는 `RCM_WORKER_TOKEN` 만 본다)."""
    data = _option_value(argv, ("--data", "--data-dir"), subcommand)
    if data is not None:  # 빈 `--data-dir ""` 도 값이다 — CLI 는 작업 폴더를 연다
        return _norm(cwd) if data == "" else _as_path(data, cwd)
    if subcommand != "worker":
        data = env.get("RCM_SERVER_DATA_DIR")
        if data is not None:
            return _norm(cwd) if data == "" else _as_path(data, cwd)
    # 빈 `--config=` 는 CLI 에게 `--config` 가 없는 것이다(`find_server_config` 의 `if explicit`)
    config = _option_value(argv, ("--config", "-c"), subcommand) or None
    if config is None:
        config = env.get("RCM_CONFIG") or None  # CLI 도 빈 `RCM_CONFIG=` 는 무시한다
    if config is not None:
        path = _as_path(config, cwd)
        if path is None:
            return None
        if inside(path, prod.config_dir):
            return prod.data_dir  # 운영 설정 그 자체 — 파일을 읽을 것도 없다
        return _config_data_dir(path)
    if local_config:
        local = cwd / "rcm.toml"
        return _config_data_dir(local) if local.is_file() else None
    xdg = env.get("XDG_CONFIG_HOME")
    if xdg:
        candidate = _norm(Path(xdg).expanduser() / "rcm" / f"{_config_kind(subcommand)}.toml")
        if inside(candidate, prod.config_dir):
            return prod.data_dir
        if candidate.is_file():  # rcm 은 폴더인 후보를 건너뛴다(`find_server_config`, F3)
            return _config_data_dir(candidate)
    if prod.config_dir is not None:
        return prod.data_dir  # 탐색이 운영 설정까지 내려간다
    return _norm(Path(DEFAULT_DATA_DIR).expanduser())


def _config_kind(subcommand: str) -> str:
    return "worker" if subcommand == "worker" else "server"


def _db_write_verdict(
    argv: list[str],
    cwd: Path,
    prod: Production,
    subcommand: str,
    local_config: bool,
    env: SegmentEnv,
) -> Verdict | None:
    """운영 DB 를 서비스 venv 밖의 빌드로 여는 것을 막는다(결정 75). 옛 빌드는 새 DB 를 거절하고
    새 빌드는 옛 DB 를 **그 자리에서 마이그레이션한다** — 2026-09-10 에 그렇게 운영 서비스가
    재시작 불가가 됐다. 서비스 자신의 rcm 은 정상 운영이라 막지 않는다."""
    if prod.data_dir is None:
        return None
    executable = _executable(argv, cwd)
    if executable is not None and inside(executable, prod.venv):
        return None
    effective = _effective_data_dir(argv, cwd, prod, local_config, env)
    if not inside(effective, prod.data_dir):
        return None
    own = f"{prod.venv}/bin/rcm" if prod.venv else "the service's own rcm"
    return Verdict(
        "deny",
        f"`rcm {subcommand}` here would open the production database in {prod.data_dir} with a "
        "build that is not the service's — a different build migrates the database on open, and "
        "the running service may then refuse to start (2026-09-10). Use "
        f"`{own} {subcommand} …` for production, or point `--config`/`--data-dir` at a test "
        f"server. `rcm gc --dry-run --config` is fine: it plans on a temporary copy. See {DOCS}.",
    )


def _port_verdict(
    argv: list[str], cwd: Path, prod: Production, local_config: bool, env: SegmentEnv
) -> Verdict | None:
    """`rcm serve` 가 운영 포트에 뜨는 것을 막는다. `--port`(줄임 포함)와 `RCM_SERVER_PORT` 는
    설정 위에 얹힌다(`cli._server_config` · `_env_overrides`) — 시험 설정이 8790 이어도. 적힌
    8787 은 이기지 않는 값이어도 막는다(`tools/live_proc.py` 와 같다). 값은 argparse 의
    `type=int` 처럼 `int()` 로 읽는다. 셸이 만드는 값(`$P` · 백틱 · 글롭)은 모르니 막는다.

    둘 다 없으면 고른 설정의 `[server].port`, 그것도 없으면 기본값 8787 로 뜬다
    (`_config_port_verdict`)."""
    found = _written_port_verdict(argv, env)
    if found is not None:
        return found
    if _option_value(argv, ("--port",), "serve") is not None or env.get(PORT_ENV) is not None:
        return None  # 적힌 값이 이긴다 — 숫자가 아니면 rcm 이 뜨기 전에 멈춘다
    return _config_port_verdict(argv, cwd, prod, local_config, env)


def _config_port(config: Path) -> int | None:
    """설정 파일의 `[server].port` — 없으면 기본값 8787(`ServerConfig.port`). 값은 CLI 의
    `_coerce_scalar` 처럼 읽는다: 정수, 또는 앞뒤 공백을 뗀 정수 글자. 파일을 못 읽거나 값이
    정수가 아니면 None — CLI 는 그 자리에서 멈추지만 훅은 모르는 것으로 보고 막는다."""
    if tomllib is None:
        return None
    try:
        with config.open("rb") as handle:
            raw = tomllib.load(handle)
    except (OSError, ValueError):  # TOMLDecodeError · UnicodeDecodeError 는 ValueError 다
        return None
    section = raw.get("server", {})
    if not isinstance(section, dict):
        return None
    value = section.get("port", PRODUCTION_PORT)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _config_port_verdict(
    argv: list[str], cwd: Path, prod: Production, local_config: bool, env: SegmentEnv
) -> Verdict | None:
    """`--port` 도 `RCM_SERVER_PORT` 도 없는 `rcm serve` 의 포트는 설정이 정한다. 설정은 CLI 와
    같은 차례로 고른다(`--config` → `$RCM_CONFIG` → `./rcm.toml` → `$XDG_CONFIG_HOME/rcm/
    server.toml` → `~/.config/rcm/server.toml`, `_effective_data_dir` 과 같다). 탐색이 운영 설정
    까지 가면 운영 서버의 포트이고, 설정이 없으면 기본값 8787 이다."""
    config = _option_value(argv, ("--config", "-c"), "serve") or None
    if config is None:
        config = env.get("RCM_CONFIG") or None  # CLI 도 빈 `RCM_CONFIG=` 는 무시한다
    chosen: Path | None = None
    if config is not None:
        chosen = _as_path(config, cwd)
        if chosen is None:
            return _unread_port(f"`{config}`")
    elif local_config:
        chosen = cwd / "rcm.toml"
    else:
        xdg = env.get("XDG_CONFIG_HOME")
        if xdg:
            candidate = _norm(Path(xdg).expanduser() / "rcm" / "server.toml")
            if candidate.is_file() or inside(candidate, prod.config_dir):
                chosen = candidate
    if chosen is None and prod.config_dir is not None:
        chosen = prod.config_dir / "server.toml"
    if chosen is not None and inside(chosen, prod.config_dir):
        return Verdict(
            "deny",
            f"`rcm serve` here takes its port from the production config in {prod.config_dir}, "
            "because nothing else names a port or a config: it would bind the production "
            f"server's port. Give the test server a config with its own `port`, or pass `--port`. "
            f"See {DOCS}.",
        )
    if chosen is None:
        legacy = _norm(Path("~/.config/rcm/server.toml").expanduser())
        chosen = legacy if legacy.is_file() else None  # 폴더면 rcm 은 설정 없이 뜬다
    if chosen is None:
        port, shown = PRODUCTION_PORT, "no config file names a port, so rcm uses its default"
    elif not chosen.is_file():
        # 없는 파일이면 rcm 이 뜨기 전에 멈춘다(`find_server_config` 의 「config file not
        # found」). 셸이 만드는 경로(`--config $D/server.toml`, test-server.md 의 띄우기 줄)도
        # 훅에게는 없는 파일이다 — `data_dir` 규칙(`_config_data_dir`)처럼 막지 않는다
        return None
    else:
        port = _config_port(chosen)
        if port is None:
            return _unread_port(str(chosen))
        shown = f"set in {chosen}, or the default when it names no port"
    if port != PRODUCTION_PORT:
        return None
    return Verdict(
        "deny",
        f"`rcm serve` here binds port {PRODUCTION_PORT} ({shown}), the production server's port; "
        "give the test server's config a `port` of its own, such as 8790, or pass `--port`. "
        f"See {DOCS}.",
    )


def _unread_port(where: str) -> Verdict:
    return Verdict(
        "deny",
        f"`rcm serve` here takes its port from the config {where}, which the hook cannot read as "
        f"TOML with a whole-number `[server].port`, so it cannot tell whether it is the "
        f"production port {PRODUCTION_PORT}; fix the config or pass `--port`. See {DOCS}.",
    )


def _written_port_verdict(argv: list[str], env: SegmentEnv) -> Verdict | None:
    """적힌 포트(`--port` · `RCM_SERVER_PORT`)가 8787 이거나 셸이 만드는 값이면 막는다. `--` 뒤의
    `--port 8787` 도 센다(`past_end`) — rcm 은 그 명령을 거부하지만 적힌 8787 은 모두 막는다."""
    hits = _option_values(argv, ("--port",), "serve", past_end=True)
    written = [(f"--port {value}", value) for value in hits]
    value = env.get(PORT_ENV)
    if value is not None:
        written.append((f"{PORT_ENV}={value}", value))
    for shown, value in written:
        try:
            port: int | None = int(value)
        except ValueError:
            port = None
        if port == PRODUCTION_PORT:
            return Verdict(
                "deny",
                f"`rcm serve` here binds port {PRODUCTION_PORT} ({shown}), the production server's "
                "port, even over a test config; give the test server a port of its own, such as "
                f"8790. See {DOCS}.",
            )
        if port is None and _shaped(value):
            return Verdict(
                "deny",
                f"`rcm serve` here takes its port from `{shown}`, which the shell builds, so the "
                f"hook cannot tell whether it is the production port {PRODUCTION_PORT}; write the "
                f"port as a number. See {DOCS}.",
            )
    return None


def _wants_help(argv: list[str]) -> bool:
    """`-h` · `--help` 가 옵션 자리에 있나. `--` 뒤의 `-h` 는 위치 인자다(`rcm token add -- -h`
    는 이름이 `-h` 인 토큰을 만든다) — `_options_end`."""
    head = argv[: _options_end(argv)]
    return "--help" in head or "-h" in head


def _mentions_service(argv: list[str]) -> bool:
    return any(word in token for token in argv for word in SERVICE_WORDS)


def _server_verdict(
    argv: list[str],
    cwd: Path,
    prod: Production,
    subcommand: str,
    local_config: bool,
    env: SegmentEnv,
) -> Verdict | None:
    """운영 데이터 디렉터리를 쓰는 서버·워커를 막는다 — `--data` 로든, 운영 설정으로든, 설정
    **사본**(`data_dir` 만 운영)이나 `RCM_SERVER_DATA_DIR` 로든. 유효 `data_dir` 은
    `_effective_data_dir` 이 CLI 와 같은 순서로 정한다."""
    config = _option_value(argv, ("--config", "-c"), subcommand) or None
    data = _option_value(argv, ("--data", "--data-dir"), subcommand)
    if data is not None and inside(_as_path(data, cwd), prod.data_dir):
        return Verdict(
            "deny",
            f"`rcm {subcommand}` here would write the production data directory ({prod.data_dir}) "
            f"while the service is using it — two servers, one SQLite database. See {DOCS}.",
        )
    if config is not None and inside(_as_path(config, cwd), prod.config_dir):
        return Verdict(
            "deny",
            f"`rcm {subcommand}` with the production config ({config}) would bind the "
            "production port and data directory. Copy it, change `port` and `data_dir`, and "
            f"point `--config` at the copy. See {DOCS}.",
        )
    effective = _effective_data_dir(argv, cwd, prod, local_config, env, subcommand)
    if not inside(effective, prod.data_dir):
        return None
    if config is not None or env.get("RCM_CONFIG"):
        return Verdict(
            "deny",
            f"`rcm {subcommand}` with this config would write the production data directory "
            f"({prod.data_dir}) while the service is using it — two servers, one SQLite database. "
            "A copy of the production config still points at the production `data_dir`, and "
            "`RCM_SERVER_DATA_DIR` overrides whatever the file says: give the test server its own "
            f"`data_dir`. See {DOCS}.",
        )
    return Verdict(
        "deny",
        f"`rcm {subcommand}` with no `--config` finds the production config in "
        f"{prod.config_dir}, so it would bind the production port and data directory. A test "
        f"server gets its own config file, `port` and `data_dir`. See {DOCS}.",
    )


def _leave_verdict(argv: list[str], cwd: Path, prod: Production, env: SegmentEnv) -> Verdict | None:
    """`leave` 가 읽을 `worker.toml` 이 운영 설정 폴더 안이면 막는다. `--config` 를 주지 않으면
    `rcm worker` 와 같은 기본 자리(`$XDG_CONFIG_HOME/rcm` 또는 `~/.config/rcm`)다. 자리를 모르면
    (풀리지 않는 변수 · 알 수 없는 HOME) 운영 것으로 본다."""
    config = _option_value(argv, ("--config",), "leave")
    if config is not None:
        resolved = os.path.expandvars(os.path.expanduser(config.strip().strip("'\"")))
        # 풀리지 않는 변수 · 명령 치환은 어느 자리인지 모른다 — 운영 것으로 본다
        target = None if any(c in resolved for c in "$`") else _as_path(config, cwd)
        if target is None:
            return _leave_denied()
    else:
        xdg, home = env.get("XDG_CONFIG_HOME"), env.get("HOME")
        base = Path(xdg) if xdg else (Path(home) / ".config" if home else None)
        target = None if base is None else base / "rcm"
    if target is not None and not inside(target, prod.config_dir):
        return None
    return _leave_denied()


def _leave_denied() -> Verdict:
    return Verdict(
        "deny",
        "`rcm leave` here would read the production worker.toml and remove that worker's settings, "
        "service and data. Point `--config` at a test worker.toml (its own `data_dir` and token), "
        f"or run it from the service's own shell. See {DOCS}.",
    )


# ── `rcm setup` (M5t-a §4.1, TR20 · TR33) ────────────────────────────────────
#
# 「setup 이 어디에 쓰나」는 setup 의 해석기 `remote_ci_monitor.core.setup.where` 가 정한다 — 훅은
# 그것을 들여와 부른다. P3 1 · 2라운드의 HIGH 는 모두 훅이 setup 의 계산을 따로 다시 하다
# 어긋난 것이었다(빈 값 · `${VAR:-x}` · 대소문자 · 줄인 옵션 · `--service-file`). 3라운드까지는
# 훅이 셸 단계(따옴표 · 변수 · `~` · 리다이렉션)를 했고, 4라운드부터는 셸 단계가 따옴표 벗기기와
# 맨 앞 `~` 뿐인 명령(`_plain_setup`)만 받는다. P3 5라운드에 셸 단계(`_lex` · `_expand_word` ·
# `cd` 따라가기)를 지웠다 — setup 이 아닌 규칙의 `cd` 는 PR 전처럼 `_as_path` 로 짐작한다.


def unit_name(label: str) -> str:
    """systemd 유닛 파일 이름(6-B-V1) — setup · doctor 와 같은 규칙."""
    return f"{_STANDARD_UNITS.get(label, label)}.service"


def _setup_core() -> ModuleType:
    """setup 의 해석기 모듈(`_src_import`). 그 모듈은 표준 라이브러리만 쓴다."""
    return _src_import("remote_ci_monitor.core.setup")


#: 앞머리 할당 `NAME=` — 그물과 허용 모양이 본다
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")

#: `core.where` 가 읽는 환경 — 앞머리 할당의 값을 모르면 setup 이 쓸 자리도 모른다
_WHERE_ENV = ("HOME", "XDG_CONFIG_HOME")


def _python_module_end(argv: list[str]) -> int | None:
    """`python [플래그…] -m remote_ci_monitor[.cli]` 이면 모듈 이름 다음 자리. 인터프리터
    플래그(`-u` · `-E` · `-I` · `-X dev` · `-W x`)는 건너뛴다."""
    i = 1
    while i < len(argv):
        token = argv[i]
        if token == "-m":
            module, i = (argv[i + 1] if i + 1 < len(argv) else None), i + 2
        elif token.startswith("-m"):
            module, i = token[2:], i + 1
        elif token in ("-W", "-X"):
            i += 2
            continue
        elif token.startswith("-") and token not in ("-", "--") and not token.startswith("-c"):
            i += 1
            continue
        else:
            return None
        return i if module in ("remote_ci_monitor", "remote_ci_monitor.cli") else None
    return None


def _subcommand_index(argv: list[str]) -> int | None:
    """`rcm serve` 처럼 이 도구를 실행하는 argv 면 하위 명령의 자리. 실행 파일과 python 은
    이름(basename)으로 본다."""
    if not argv:
        return None
    head = _name(argv[0])
    if head.startswith("python"):
        start = _python_module_end(argv)
        if start is None:
            return None
    elif head in ("rcm", "remote-ci-monitor"):
        start = 1
    else:
        return None
    for index in range(start, len(argv)):
        if not argv[index].startswith("-"):
            return index
    return None


# ── `rcm setup`: 허용 목록 (P3 4라운드) ───────────────────────────────────────
#
# 네 라운드 동안 훅은 임의의 셸 글을 setup 에 대해 해석하려 했고, 라운드마다 새 셸 문법(줄
# 잇기 · 실행되지 않은 `cd` · 앞 세그먼트의 변수 · `${S}tup` · `--help` 뒤의 밀반입)이 그 해석을
# 비껴갔다. 셸 문법의 거부 목록은 완성할 수 없다. 그래서 운영 설치가 있는 머신에서는 setup 에
# 닿을 수 있는 명령(`_setup_net`)이 평범한 명령 하나(`_plain_setup`)일 때만 해석기에 묻고,
# 나머지는 막는다.

#: rcm 실행 파일(이름이 `rcm` · `remote-ci-monitor`)이나 이 패키지(`remote_ci_monitor`, `-m` ·
#: `-mremote_ci_monitor` · `-Imremote_ci_monitor` · `-c` 로 부를 때). `rcm.toml` · `rcm-server` ·
#: 워크트리 이름(`remote_ci_monitor-x`)은 아니다. 경로 조각(앞뒤에 `/`,
#: `src/remote_ci_monitor/x.py`)도 아니다 — 그 폴더를 읽는 `find` · `git ls-files` 가
#: 막혔다(P6 재확인 354 · v2-1)
_RCM_WORD = re.compile(
    r"(?<![\w.-])(?:rcm|remote-ci-monitor)(?![\w./-])"
    r"|(?:(?<![\w/-])|(?<![\w])-[A-Za-z]*m)remote_ci_monitor(?![\w/-])",
    re.IGNORECASE,
)
#: 낱말 setup: 하위 명령 `setup` 과 모듈 `remote_ci_monitor.setup`. `setup.py` · `test_setup` ·
#: `…-setup-…` 은 아니다
_SETUP_WORD = re.compile(r"(?<![\w-])setup(?![\w./-])", re.IGNORECASE)
#: 그물이 명령 글을 자르는 자리: 셸의 분리 · 묶음 글자와 백틱. 따옴표는 보지 않는다(넓게 자른다)
_ROUGH_TOKEN = re.compile(r"[;&|()\n`]|[^\s;&|()`]+")
_BREAKS = frozenset(";&|()\n`")
#: 셸이 낱말을 쓰인 글자와 다르게 만드는 글자: 펼치기(`$` 백틱 `{` `}`), 글롭(`*` `?` `[`),
#: 리다이렉션(`<` `>`). 명령 자리나 하위 명령 자리의 낱말에 있으면 그 낱말이 무엇이 될지 모른다
_SHAPING = frozenset("$`{}*?[<>")
#: 뒤 낱말을 여전히 명령 자리로 두는 셸 낱말
_KEYWORDS = frozenset({"!", "if", "then", "else", "elif", "do", "while", "until", "{", "}"})
#: 명령 자리의 `[` · `[[` 는 시험 명령이다 — 다른 명령을 실행하지 않는다
_TESTS = frozenset({"[", "[["})
#: 받은 명령을 실행하는 명령. 그 뒤의 변수 낱말은 모두 명령 자리일 수 있다(플래그의 값인지
#: 가리지 않는다)
_LAUNCHERS = WRAPPERS | frozenset(
    {
        "nice", "timeout", "gtimeout", "xargs", "eval", "doas", "su", "caffeinate", "stdbuf",
        "setsid", "watch", "bash", "sh", "zsh", "dash", "ksh", "fish", "source", ".", "arch",
        "ssh", "uv", "uvx", "pipx", "poetry", "script", "unbuffer", "flock", "ionice", "chronic",
        "expect", "socat", "parallel",
    }
)  # fmt: skip
#: 받은 줄(stdin · 파일 · `:::` · 찾은 파일)을 다른 명령의 인자로 붙여 실행하는 런처 — 그 인자는
#: 명령 글에 없다(P3 5라운드 v1-1). 이름(basename)으로 본다
_FEEDERS = frozenset({"xargs", "gxargs", "parallel", "entr", "rush", "xe"})
#: 그 낱말이 있으면 명령을 실행하는 플래그 — find 의 `-exec` 무리와 fd 의 긴 꼴
_FEEDER_FLAGS = frozenset({"-exec", "-execdir", "-ok", "-okdir", "--exec", "--exec-batch"})
#: fd 의 짧은 실행 플래그(`-x` · `-X`) — 흔한 글자라 fd · fdfind 낱말이 같이 있을 때만 본다
_FD = frozenset({"fd", "fdfind"})
#: 명령에 가상 터미널을 주는 런처 — 그 아래 하위 명령 없는 `rcm` 은 첫 실행 질문을 띄우고
#: 예면 setup 을 돌린다(P3 5라운드 v1-2)
_PTY_LAUNCHERS = frozenset({"script", "unbuffer", "expect", "socat", "tmux", "screen"})
#: ssh 가 터미널을 주는 플래그: `-t` · `-tt` 와 그 글자를 묶은 꼴(`-qt`). `RequestTTY` 는 따로 본다
_SSH_TTY = re.compile(r"-[A-Za-z]*t[A-Za-z]*")
#: python 이 터미널을 여는 낱말(`import pty` · `pty.spawn` · `os.openpty` · `pexpect`)
_PYTHON_PTY = re.compile(r"\b(?:pty|openpty|forkpty|pexpect)\b")
#: 낱말 앞의 리다이렉션 연산자(`<` · `2>` · `>>` · `&>` · `2>&`) — 그 뒤는 파일 이름이다
_REDIRECTION = re.compile(r"^(?:\d*|&)?[<>]+&?")
#: 글롭이 펼쳐져 될 수 있는 이 도구의 이름
_TOOL_NAMES = ("rcm", "remote-ci-monitor", "remote_ci_monitor")


def _letters(text: str) -> str:
    """셸이 글자로 남길 것 — 줄 잇기(`\\`+줄바꿈)를 지우고 따옴표와 역슬래시를 벗긴다. 그래서
    `se\\<줄바꿈>tup` · `s'etup'` · `r\\cm` 도 낱말로 보인다."""
    return re.sub(r"[\\'\"]", "", text.replace("\\\n", ""))


def _shaped(word: str) -> bool:
    return any(c in _SHAPING for c in word)


def _shaped_after(tokens: list[str], index: int) -> bool:
    """`tokens[index]` 다음의 하위 명령 자리가 글자 그대로가 아닌가. 글자 그대로의 플래그
    (`--no-follow`)는 건너뛰고, 첫 다른 낱말이 펼치기 · 글롭이면, 또는 그 자리에 명령
    치환(백틱 · `(`)이 오면 참이다. 명령이 끝나면(`;` `&` `|` `)` 줄바꿈) 거짓이다."""
    for position in range(index + 1, len(tokens)):
        token = tokens[position]
        if token in ("`", "("):
            return True
        if token in _BREAKS:
            return False
        word = _letters(token)
        if word.startswith("-"):
            continue
        glued = tokens[position + 1 : position + 2] == ["("]  # zsh 의 `s(e)tup` 글롭
        return _shaped(word) or glued
    return False


def _setup_net(command: str) -> bool:
    """이 명령이 `rcm setup` 에 닿을 수 있나 — 하나뿐인 그물.

    rcm 을 부를 수 있는 명령(글에 rcm 낱말이 있거나, 명령 자리에 변수 · 글롭이 있다)이 (a) 글
    어디에든 낱말 setup 을 담거나, (b) rcm(또는 그 변수) 다음 하위 명령 자리가 글자 그대로가
    아니면 참이다. 참이면 `_setup_verdict` 가 명령 글 전체를 평범한 setup 명령 하나로 읽을 수
    있을 때만 허용한다. 평범한 `rcm setup …` 도 (a) 로 여기 걸린다.

    따옴표는 하위 명령을 숨기지 못한다 — 따옴표를 벗긴 글자(`_letters`)에 setup 이 그대로
    보이므로 (a) 가 잡는다. 그래서 (b) 는 따옴표가 아니라 셸이 글자를 바꾸는 것(`_SHAPING`)만
    본다. 글에 rcm 낱말이 있으면 변수 낱말은 어디서든 rcm 일 수 있다(`R=rcm; nice $R …`).

    (c) 런처 낱말(인자를 넘기는 `_launches`, 터미널을 주는 `_gives_a_terminal`)과 rcm 일 수 있는
    낱말(`_could_be_rcm`)이 글 어디에든 함께 있어도 참이다. 자리는 보지 않는다 — 앞에 붙은
    리다이렉션(`<f xargs rcm`)이 런처를 명령 자리에서 밀어냈다(P6 재확인 1).

    글만 다루는 명령(`_only_text` — 모든 명령 자리가 `echo` · `cat` · `grep` 같은 이름)은 그물
    밖이다. 글 속의 rcm · setup 은 명령이 아니다(2026-11-29)."""
    if _only_text(command):
        return False
    text = command.replace("\\\n", "")
    letters = _letters(text)
    names_rcm = bool(_RCM_WORD.search(letters))
    can_call = names_rcm
    tokens = _ROUGH_TOKEN.findall(text)
    if _launcher_cause(command) is not None:  # 자리를 보지 않는다
        return True
    position = True  # 다음 낱말이 명령 자리다
    wrapped = False  # 감싸기 뒤 — 변수 낱말은 모두 명령 자리일 수 있다
    for index, token in enumerate(tokens):
        if token in _BREAKS:
            position, wrapped = True, False
            continue
        word = _letters(token)
        found = _RCM_WORD.search(word)
        if found is not None and (_shaped(word[found.end() :]) or _shaped_after(tokens, index)):
            return True
        at_command = position or wrapped
        assignment = bool(_ASSIGNMENT.match(word))
        if at_command and (assignment or word in _KEYWORDS):
            continue
        variable = "$" in word or "`" in token
        if not assignment and (
            (position and _shaped(word) and word not in _TESTS)
            or ((wrapped or names_rcm) and variable)
        ):
            can_call = True
            if _shaped_after(tokens, index):
                return True
        if at_command and _name(word) in _LAUNCHERS:
            wrapped = True
        position = False
    return can_call and bool(_SETUP_WORD.search(letters))


def _launcher_cause(command: str) -> tuple[str, str] | None:
    """(런처 낱말, rcm 일 수 있는 낱말) — 그물의 (c) 가 이 명령을 잡은 원인. 없으면 None.

    런처는 글 앞에서부터 낱말을 더해 가며 `_launches` · `_gives_a_terminal` 이 처음 참이 되는
    낱말이다. rcm 일 수 있는 낱말(`_could_be_rcm`)은 자리를 보지 않되, `$` · 백틱 낱말만은 그
    런처 **뒤**에 있을 때 센다(P6 재확인 354) — `echo $HOME | xargs ls` 의 `$HOME` 은 런처가
    실행할 명령이 될 수 없다."""
    text = command.replace("\\\n", "")
    letters = _letters(text)
    tokens = _ROUGH_TOKEN.findall(text)
    words: list[str] = []
    launcher: tuple[int, str] | None = None
    for index, token in enumerate(tokens):
        if token in _BREAKS:
            continue
        words.append(_letters(token))
        if _launches(words) or _gives_a_terminal(words, letters):
            launcher = (index, words[-1])
            break
    if launcher is None:
        return None
    at, name = launcher
    for index, token in enumerate(tokens):
        if _could_be_rcm(token, after=index > at):
            return name, _letters(token) or token
    return None


def _launches(words: list[str]) -> bool:
    """명령 글 어디에든 받은 인자로 명령을 실행하는 런처 낱말이 있나(xargs · parallel · entr ·
    rush · xe, find 의 `-exec` 무리, fd 의 `-x` · `-X` · `--exec`). 자리는 보지 않는다 — 앞에
    붙은 리다이렉션(`<f xargs …`)이 런처를 명령 자리에서 밀어내도 낱말은 남는다(P6 재확인 1)."""
    names = {_name(word) for word in words}
    if names & _FEEDERS or _FEEDER_FLAGS.intersection(words):
        return True
    return bool(names & _FD) and bool({"-x", "-X"}.intersection(words))


def _gives_a_terminal(words: list[str], letters: str) -> bool:
    """명령 글 어디에든 가상 터미널을 주는 런처 낱말이 있나(script · unbuffer · expect · socat ·
    tmux · screen, `ssh -t`, python 의 pty · pexpect). 자리는 보지 않는다(P6 재확인 1)."""
    names = {_name(word) for word in words}
    if names & _PTY_LAUNCHERS:
        return True
    if "ssh" in names and (
        any(_SSH_TTY.fullmatch(word) for word in words) or "requesttty" in letters.lower()
    ):
        return True
    return any(name.startswith("python") for name in names) and bool(_PYTHON_PTY.search(letters))


def _could_be_rcm(token: str, *, after: bool = True) -> bool:
    """이 낱말이 rcm 일 수 있나 — rcm 낱말이거나, 셸이 펼치는 변수 · 명령 치환(`$` · 백틱),
    펼쳐 rcm 이 될 수 있는 글롭(`r?m` · `*`)이나 중괄호 펼치기(`{r,x}cm`). 앞의 리다이렉션
    연산자는 떼고 본다 — `2>/dev/null` · `<f` 는 rcm 이 아니다. `*.py` · find 의 `{}` 도 아니다.

    `$` · 백틱 낱말은 런처 뒤(`after`)에 있고, 펼친 끝 조각(마지막 `/` 뒤)이 글자 그대로의 다른
    이름이 아닐 때만 센다(P6 재확인 354 · v2-2): `"$PWD/x"` 는 펼쳐도 `…/x` 다."""
    if "$" in token or "`" in token:
        return after and _open_tail(token)
    word = _letters(token)
    if _RCM_WORD.search(word):
        return True
    word = _REDIRECTION.sub("", word)
    name = word.rstrip("/").rsplit("/", 1)[-1].lower()
    if any(c in name for c in "*?[") and any(
        fnmatch.fnmatchcase(tool, name) for tool in _TOOL_NAMES
    ):
        return True
    return "{" in word and ("," in word or ".." in word)


def _open_tail(token: str) -> bool:
    """펼치기가 든 낱말의 끝 조각(마지막 `/` 뒤)이 rcm 일 수 있나 — 그 조각에 `$` · 백틱이
    있거나 글자 그대로 rcm 이면 참이다."""
    tail = _letters(token).rstrip("/").rsplit("/", 1)[-1]
    if not tail or "$" in tail or "`" in tail:
        return True
    return _could_be_rcm(tail)


# ── 그물 밖: 글만 다루는 명령 (2026-11-29, SN 카드) ──────────────────────────
#
# 그물은 글 어디에든 rcm 과 setup 이 함께 있으면 막았다. 그래서 메모를 쓰는 `echo`, 글을 찾는
# `grep`, `cat` heredoc 의 몸까지 막혔다(2026-11-29 하루에 수십 번). 여기서는 명령 글을 셸처럼
# 읽어 명령 자리의 낱말만 본다. 모든 명령 자리가 글만 읽고 내는 명령(`_TEXT_COMMANDS`)이면 인자 ·
# 따옴표 글 · heredoc 몸의 rcm · setup 은 명령이 아니다. 읽는 법은 일부러 좁다. 명령 치환,
# `${`, `$'` · `$"` 따옴표, 할당, 역슬래시, 주석, 묶음 `( )`, 목록 밖의 명령, 경로로 부른 명령,
# 점 파일 · 서비스 자리에 쓰는 리다이렉션, `cd` 가 있는 줄의 상대 경로 쓰기 가운데 하나라도
# 있으면 그물이 #272 그대로 본다(모르면 막는다). 셸과 똑같이 읽는다고 확신하는 꼴만 남긴다.

#: 받은 글을 명령으로 실행하는 길(플래그 · 프로그램 인자 · 수식 평가)이 없는 명령. 이름 그대로만
#: 센다 — `/bin/cat` 처럼 경로로 부르면 목록 밖이다. 넣지 않은 것: `printf`(`-v` 로 변수를 쓰고
#: zsh 는 수 인자를 수식으로 평가한다) · `sort`(`--compress-program`) · `rg`(`--pre`) · `sed`(`e`)
#: · `awk`(`system`) · `tee`(파일 이름을 받는다) · `[` · `test` · `[[`(수식 평가) · `uniq`(둘째
#: 인자 파일에 쓴다, P2-2). 남은 이름은 파일에 쓰는 옵션 · 인자가 없다(GNU · BSD, 2026-11-29 확인)
_TEXT_COMMANDS = frozenset(
    {
        "cat", "cd", "cut", "echo", "false", "grep", "head", "ls", "tail", "tr", "true",
        "wc", ":",
    }
)  # fmt: skip
#: 어디에 있든(따옴표 · heredoc 몸 안도) 셸이 글을 명령으로 만들 수 있는 조각. `${` 는 zsh 의
#: `${(e)X}` · bash 의 `${X@P}` 가 값을 다시 펼친다. `$'` · `$"` 는 따옴표의 짝을 셸과 다르게 맞출
#: 수 있다 — ANSI-C 따옴표 `$'…'` 안의 `\'` 는 이스케이프다(P2-2). zsh 의 `$~X` 는 값을 글롭으로
#: 펼치고 글롭 한정자 `(e:…:)` 는 코드를 실행한다
_TEXT_UNSAFE = ("`", "$(", "${", "$[", "$'", '$"', "$~")
#: 셸 연산자 — 긴 것부터 맞춘다
_TEXT_OPERATORS = (
    "&>>", "<<<", "<<-", "&&", "||", "|&", ";;", "<<", ">>", ">&", "<&", "&>", ">|", "<>",
    ";", "&", "|", "(", ")", "<", ">",
)  # fmt: skip
_TEXT_SEPARATORS = frozenset({";", "&", "&&", "||", "|", "|&", "\n"})
#: 뒤 낱말이 읽을 파일 · 글 · fd 인 리다이렉션
_TEXT_READS = frozenset({"<", "<&", "<<<"})
#: 뒤 낱말이 쓸 파일인 리다이렉션(`>&` 뒤가 fd 숫자 · `-` 면 쓰기가 아니다)
_TEXT_WRITES = frozenset({">", ">>", ">|", "<>", "&>", "&>>", ">&"})
#: 명령 자리에 있어도 다음 낱말을 명령 자리로 두는 셸 낱말
_TEXT_KEYWORDS = frozenset({"{", "}", "!"})
#: 쓰면 다른 무언가가 나중에 실행할 수 있는 자리 — 점으로 시작하는 조각(`~/.zshenv` ·
#: `.git/hooks`)과 서비스 관리자가 읽는 폴더. 접은 글자(`casefold`)로 견준다 — APFS 는 대소문자를
#: 가리지 않는다(`~/library/launchagents` 도 같은 폴더다, P2-2)
_TEXT_RUN_PLACES = frozenset({"launchagents", "launchdaemons", "systemd", "autostart"})
#: 리다이렉션 앞에 붙은 fd 번호(`2>`)
_IO_NUMBER = re.compile(r"\d+(?=[<>])")
#: heredoc 의 끝 낱말로 받는 꼴
_HEREDOC_WORD = re.compile(r"[\w.-]+")


def _only_text(command: str) -> bool:
    """이 명령은 글만 읽고 내나 — 참이면 글 속의 rcm · setup 은 명령이 아니다(그물 밖).

    모든 명령 자리가 `_TEXT_COMMANDS` 의 이름이고, `_TEXT_UNSAFE` 조각 · 할당 · 역슬래시 · 주석 ·
    묶음이 없으며, 쓰는 리다이렉션이 `_text_target_ok` 인 자리일 때만 참이다. 셸처럼 읽지 못하면
    (`_text_tokens` 가 None) 거짓이다."""
    if any(piece in command for piece in _TEXT_UNSAFE):
        return False
    tokens = _text_tokens(command)
    if tokens is None:
        return False
    at_command, has_command, redirected = True, False, False
    changes_dir, relative_write = False, False
    index = 0
    while index < len(tokens):
        operator, value = tokens[index]
        index += 1
        if operator and value in _TEXT_SEPARATORS:
            if redirected and not has_command:  # zsh 는 명령 없는 리다이렉션에 NULLCMD 를 돌린다
                return False
            at_command, has_command, redirected = True, False, False
            continue
        if operator:
            if index >= len(tokens) or tokens[index][0]:
                return False  # 묶음 `( )` · `;;` · 뒤 낱말 없는 리다이렉션
            target = tokens[index][1]
            index += 1
            redirected = True
            if value in ("<<", "<<-") or value in _TEXT_READS:
                continue
            if value == ">&" and (target.isdigit() or target == "-"):
                continue
            if value not in _TEXT_WRITES or not _text_target_ok(target):
                return False
            relative_write = relative_write or not target.startswith(("/", "~/"))
            continue
        if not at_command:
            continue
        if value in _TEXT_KEYWORDS:
            continue
        if value not in _TEXT_COMMANDS:
            return False  # 목록 밖 · 경로 · 변수 · 할당 · 글롭
        changes_dir = changes_dir or value == "cd"
        at_command, has_command = False, True
    if changes_dir and relative_write:
        return False  # `cd` 뒤의 상대 경로는 어디에 쓰는지 모른다(`cd .git/hooks && … > x`, P2-2)
    return not (redirected and not has_command)


def _text_target_ok(target: str) -> bool:
    """글을 써도 되는 리다이렉션 자리인가. 셸이 바꿀 글자가 없고(맨 앞 `~/` 는 된다), 점으로
    시작하는 조각과 서비스 관리자 폴더(`_TEXT_RUN_PLACES`)가 없어야 한다. `!` 도 안 된다 — zsh 의
    `>!` 는 연산자라서 그 뒤 낱말이 진짜 자리다. ASCII 밖 글자가 있으면 거짓이다 — 파일 시스템이
    접어서 같게 보는 글자(`ſ` 는 s)를 다 셀 수 없다."""
    if not target.isascii():
        return False
    path = target[2:] if target.startswith("~/") else target
    if not path or path.startswith("=") or any(c in path for c in "$*?[]{}~!^"):
        return False
    for part in path.split("/"):
        if part.casefold() in _TEXT_RUN_PLACES or (
            part.startswith(".") and part not in (".", "..")
        ):
            return False
    return True


def _text_tokens(command: str) -> list[tuple[bool, str]] | None:
    """명령 글을 (연산자인가, 글자) 낱말로 — 셸처럼 따옴표를 벗기고 heredoc 몸은 건너뛴다.

    heredoc(`<<` · `<<-`)의 몸은 그 줄이 끝난 다음 줄부터 끝 낱말만 있는 줄까지이고 낱말로 내지
    않는다 — 읽는 명령이 글로 받는다. 끝 낱말은 연산자 다음 낱말로 낸다. 역슬래시(홑따옴표 밖),
    따옴표 밖의 `#`, 닫히지 않은 따옴표, 꼴이 다른 끝 낱말이면 None(모른다)."""
    tokens: list[tuple[bool, str]] = []
    pending: list[tuple[str, bool, bool]] = []  # (끝 낱말, 앞 탭을 떼나, 따옴표로 감쌌나)
    delimiter_next: bool | None = None  # 다음 낱말이 heredoc 끝 낱말이다(`<<-` 면 참)
    index, size = 0, len(command)
    while index < size:
        char = command[index]
        if char in " \t":
            index += 1
            continue
        if char == "\n":
            if delimiter_next is not None:
                return None
            tokens.append((True, "\n"))
            index += 1
            for word, strip, quoted in pending:
                index = _heredoc_end(command, index, word, strip, quoted)
                if index < 0:
                    return None
            pending = []
            continue
        number = _IO_NUMBER.match(command, index)
        if number is not None:
            index = number.end()
        operator = next((op for op in _TEXT_OPERATORS if command.startswith(op, index)), None)
        if operator is not None:
            if delimiter_next is not None:
                return None
            tokens.append((True, operator))
            index += len(operator)
            if operator in ("<<", "<<-"):
                delimiter_next = operator == "<<-"
            continue
        start = index
        word, index = _text_word(command, index)
        if word is None:
            return None
        if delimiter_next is not None:
            if not _HEREDOC_WORD.fullmatch(word):
                return None
            quoted = any(quote in command[start:index] for quote in "'\"")
            pending.append((word, delimiter_next, quoted))
            delimiter_next = None
        tokens.append((False, word))
    if delimiter_next is not None:
        return None
    return tokens


def _text_word(command: str, index: int) -> tuple[str | None, int]:
    """`command[index]` 에서 시작하는 낱말 하나 — 따옴표를 벗긴 글자와 그 다음 자리."""
    letters: list[str] = []
    size = len(command)
    while index < size:
        char = command[index]
        if char in " \t\n;&|()<>":
            break
        if char == "\\" or char == "#":
            return None, index
        if char in "'\"":
            end = command.find(char, index + 1)
            if end < 0:
                return None, index
            quoted = command[index + 1 : end]
            if char == '"' and "\\" in quoted:
                return None, index
            if char == "'" and "\\" in quoted:
                return None, index  # bash · zsh 는 글자로 읽지만 모든 셸이 그렇다고 확신하지 않는다
            letters.append(quoted)
            index = end + 1
            continue
        letters.append(char)
        index += 1
    return "".join(letters), index


def _heredoc_end(command: str, index: int, word: str, strip: bool, quoted: bool) -> int:
    """heredoc 몸이 끝난 다음 자리 — `index` 줄부터 끝 낱말만 있는 줄까지. 끝 낱말이 없으면
    셸처럼 글 끝까지가 몸이다. 끝 낱말을 따옴표로 감싸지 않은 몸에 역슬래시가 있으면 -1(모른다)
    — 셸이 역슬래시+줄바꿈으로 줄을 이어 끝 낱말 줄을 만들 수 있다."""
    size = len(command)
    while index < size:
        end = command.find("\n", index)
        line = command[index : end if end >= 0 else size]
        index = end + 1 if end >= 0 else size
        if not quoted and "\\" in line:
            return -1
        if (line.lstrip("\t") if strip else line) == word:
            break
    return index


#: 허용 모양에 있으면 안 되는 글자: 셸 메타 문자(`;` `&` `|` `$` 백틱 `(` `)` `{` `}` `<` `>`),
#: 역슬래시, 글롭(`*` `?` `[` `]`), 주석 `#`, 이력 · zsh 글롭 `!` `^`. 줄바꿈과 다른 제어 문자도
#: 안 된다(`_plain_words`)
_PLAIN_FORBIDDEN = frozenset(";&|$`(){}<>\\*?[]#!^")
#: 허용 모양의 낱말: 따옴표 없는 글자, 또는 홑 · 겹 따옴표로 통째로 감싼 값(앞에 `NAME=` ·
#: `--flag=` 가 붙을 수 있다). 따옴표 안에 다른 따옴표는 없다
_PLAIN_WORD = re.compile(r"""(?:[^ \t'"=]*=)?(?:'[^'"]*'|"[^'"]*")|[^ \t'"]+""")
#: 허용 모양의 python: `python` · `python3` · `python3.11`
_PYTHON = re.compile(r"python(?:3(?:\.\d+)?)?")
_RCM_NAMES = ("rcm", "remote-ci-monitor")
#: setup 의 경로 플래그(`core.parse_args` 의 이름)
_SETUP_PATHS = ("config", "service_file", "data_dir")
#: 앞머리 할당에서 `~` 를 setup 이 푸는 환경 이름 — HOME 은 글자 그대로 홈이 된다
_ENV_TILDE_OK = frozenset({"XDG_CONFIG_HOME"})
#: 그물의 거절 — 허용 모양을 그대로 말한다
PLAIN_RULE = (
    "run `rcm setup` as one plain command: no ; & | $ ` ( ) < > or backslash, "
    "absolute or ~ paths only"
)


@dataclass(frozen=True)
class PlainSetup:
    """평범한 `rcm setup` 명령 하나 — 앞머리 `NAME=value`(값, 따옴표로 감쌌나)와 `setup` 뒤의
    인자(따옴표를 벗긴 글자)."""

    prefix: tuple[tuple[str, str, bool], ...]
    args: tuple[str, ...]


def _plain_words(command: str) -> list[tuple[str, bool]] | None:
    """명령 글을 (따옴표를 벗긴 낱말, 따옴표가 있었나) 로. 허용 모양이 아니면 None."""
    if any(c in _PLAIN_FORBIDDEN or (c < " " and c != "\t") or c == "\x7f" for c in command):
        return None
    words: list[tuple[str, bool]] = []
    pos, end = 0, len(command)
    while True:
        while pos < end and command[pos] in " \t":
            pos += 1
        if pos >= end:
            return words
        m = _PLAIN_WORD.match(command, pos)
        if m is None or (m.end() < end and command[m.end()] not in " \t"):
            return None
        raw = m.group(0)
        words.append((raw.replace("'", "").replace('"', ""), "'" in raw or '"' in raw))
        pos = m.end()


def _plain_setup(command: str) -> PlainSetup | None:
    """명령 글 **전체**가 평범한 setup 명령 하나면 그 내용, 아니면 None.

    모양: 선택적인 `NAME=value` 접두 → rcm 낱말(이름이 `rcm` · `remote-ci-monitor`, 또는
    `python[3[.x]] [플래그] -m remote_ci_monitor[.cli]`) → 글자 그대로의 `setup` → 인자들.
    글 어디에도 `_PLAIN_FORBIDDEN` 이 없다. 그래서 셸은 따옴표를 벗기고 낱말을 나누고 맨 앞
    `~` 를 펼치는 것밖에 하지 않는다 — 훅이 그것을 그대로 한다. 앞머리 값의 맨 앞이 아닌 `~`
    (`a:~/b`, 할당에서 셸이 펼친다)는 받지 않는다."""
    words = _plain_words(command)
    if not words:
        return None
    index = 0
    prefix: list[tuple[str, str, bool]] = []
    while index < len(words) and _ASSIGNMENT.match(words[index][0]):
        name, _, value = words[index][0].partition("=")
        if "~" in value[1:]:
            return None
        prefix.append((name, value, words[index][1]))
        index += 1
    head = _name(words[index][0]) if index < len(words) else ""
    if head in _RCM_NAMES:
        start = index + 1
    elif _PYTHON.fullmatch(head):
        offset = _python_module_end([word for word, _ in words[index:]])
        if offset is None:
            return None
        start = index + offset
    else:
        return None
    if start >= len(words) or words[start][0] != "setup":
        return None
    return PlainSetup(tuple(prefix), tuple(word for word, _ in words[start + 1 :]))


def _anchored(value: str) -> bool:
    """작업 폴더에 기대지 않는 경로 글자 — 절대 경로, `~`, `~/…`(`~user` 는 아니다)."""
    return value.startswith("/") or value == "~" or value.startswith("~/")


def _home_joined(home: Path, value: str) -> str:
    """`~` · `~/…` 를 그 홈으로 — 셸의 펼치기."""
    return (str(home).rstrip("/") + value[1:]) or "/"


def _not_plain(cause: tuple[str, str] | None = None) -> Verdict:
    """그물의 거절. 런처 규칙이 잡았으면 원인(런처 낱말 + rcm 일 수 있는 낱말)과 나누는 법을
    말한다(P6 재확인 354)."""
    why = ""
    if cause is not None:
        why = (
            f" It was stopped because the launcher `{cause[0]}` and the word `{cause[1]}` are in "
            "the same command — a launcher can run that word as a command the hook cannot see. "
            "If they belong to different steps, split them into two Bash calls."
        )
    return Verdict(
        "deny",
        "This command can reach `rcm setup`, but not as a plain `rcm setup …` call the hook can "
        "read, so it cannot tell what setup would write — its config file, service file, label "
        f"or data directory. In short, {PLAIN_RULE} (`NAME=value` in front is fine; no `cd`, "
        "`env`, `sudo` or a second command). If the words are only text — a "
        "commit message, an echo — put the text in a file (`git commit -F <file>`, "
        f'`gh pr create --title "$(cat <file>)"`).{why} See {DOCS}.',
    )


def _loose_path(what: str, value: str) -> Verdict:
    return Verdict(
        "deny",
        f"`rcm setup` here gives {what} the path {value!r}, which depends on the working folder "
        "or another user's home; the hook does not trust the working folder to tell where setup "
        f"would write. In short, {PLAIN_RULE}. See {DOCS}.",
    )


#: 반복할 수 있는 setup 의 값 플래그 — setup 은 마지막 값을 쓰지만 훅은 앞의 값도 본다(막는 쪽)
_SETUP_VALUE_FLAGS = ("--role", "--config", "--label", "--service-file", "--data-dir")


def _with_earlier_values(args: tuple[str, ...]) -> list[list[str]]:
    """그대로의 인자와, 반복한 값 플래그마다 앞의 값이 마지막이 되게 뒤의 것을 뺀 인자들."""
    out = [list(args)]
    for flag in _SETUP_VALUE_FLAGS:
        spots = [i for i, t in enumerate(args) if t == flag or t.startswith(flag + "=")]
        for keep in spots[:-1]:
            drop: set[int] = set()
            for spot in spots:
                if spot > keep:
                    drop |= {spot, spot + 1} if args[spot] == flag else {spot}
            out.append([t for i, t in enumerate(args) if i not in drop])
    return out


def _tilde_choices(ns: Any, session_home: Path) -> list[dict[str, str | None]]:
    """경로 플래그 값의 `~` 를 누가 푸나 — 셸(맨 앞의 따옴표 없는 `~`, 세션의 HOME)과
    setup(`--config=~/x` · 따옴표 안, 그 명령의 HOME). 어느 쪽인지 글자로 가리지 않고 둘 다 본다."""
    choices: list[dict[str, str | None]] = [{}]
    for flag in _SETUP_PATHS:
        value = getattr(ns, flag)
        options = [value]
        if isinstance(value, str) and (value == "~" or value.startswith("~/")):
            options.append(_home_joined(session_home, value))
        choices = [{**choice, flag: option} for choice in choices for option in options]
    return choices


def _real(path: Path) -> Path:
    """심볼릭 링크를 푼 경로 — 존재하는 가장 깊은 조상까지 `os.path.realpath` 가 풀고, 없는
    꼬리는 글자 그대로 붙인다. setup 이 쓸 파일은 아직 없으니 링크는 조상에 있다(P3 4라운드)."""
    return Path(_realpath(str(path)))


@functools.lru_cache(maxsize=256)
def _realpath(text: str) -> str:
    """`os.path.realpath` 를 한 번만 — 훅은 한 판정에 같은 뿌리를 여러 번 푼다(macOS 의 `/home`
    처럼 자동 마운트를 거치는 자리는 한 번에 수십 ms 다)."""
    return os.path.realpath(text)


def _real_production(prod: Production) -> Production:
    def real(path: Path | None) -> Path | None:
        return None if path is None else _real(path)

    return Production(
        checkout=real(prod.checkout),
        venv=real(prod.venv),
        config_dir=real(prod.config_dir),
        data_dir=real(prod.data_dir),
    )


def _service_place(path: Path, home: Path) -> Path | None:
    """서비스 관리자가 읽는 자리(`SETUP_SERVICE_PLACES`) 안이면 그 자리. `~` 는 이 사용자의 홈
    (세션의 HOME)이다 — 운영 서비스는 명령 앞의 `HOME=` 으로 옮겨 가지 않는다. 글자로도,
    심볼릭 링크를 푼 경로로도 본다."""
    for place in SETUP_SERVICE_PLACES:
        root = Path(str(home) + place[1:]) if place.startswith("~") else Path(place)
        if inside(path, root) or inside(_real(path), _real(root)):
            return _norm(root)
    return None


def _setup_verdict(
    command: str, cwd: Path, prod: Production, session: Mapping[str, str]
) -> Verdict | None:
    """setup 에 닿을 수 있는 명령(`_setup_net`)의 판정. 평범한 명령 하나(`_plain_setup`)가
    아니면 막는다. 그렇다면 setup 의 세 규칙을 setup 의 해석기 `core.where` 로 본다:

    1. 쓸 자리(설정 파일 · 서비스 파일)가 운영 뿌리 넷(`production_root` — 체크아웃 · 서비스
       venv · 설정 폴더 · data_dir, 편집 규칙과 같은 함수) 안이거나 서비스 관리자가 읽는 자리
       (`SETUP_SERVICE_PLACES`) 안이면 거절한다.
    2. 서비스 라벨이 운영 라벨이면 거절한다. `--label` 이 없으면 역할의 표준 라벨이다. 역할을 안
       주면 setup 이 물을 수 있으니 모든 역할로 본다. client 는 서비스 파일이 없다.
    3. 역할 2 · 4 의 `data_dir` 이 운영 `data_dir` 이거나 그 안이면 거절한다(6-A-L4 · 6-B-V5).

    경로는 절대 경로나 `~` · `~/…` 만 받는다(작업 폴더를 믿지 않는다). 견줄 때는 글자로도,
    심볼릭 링크를 푼 경로(`_real`)로도 본다. 모르면 운영으로 본다(fail closed): 해석기를 못
    들여오거나, setup 의 파서 · 해석기가 거절할 명령줄이면 거절한다. `--help` · `-h` 는 허용
    모양일 때만 지나간다."""
    plain = _plain_setup(command)
    if plain is None:
        return _not_plain(_launcher_cause(command))
    if _wants_help(list(plain.args)):
        return None
    try:
        core = _setup_core()
    except Exception as e:  # noqa: BLE001 — 해석기를 못 들여오면 setup 을 막는다(fail closed)
        return Verdict(
            "deny",
            "`rcm setup` is refused: the hook could not load remote_ci_monitor.core.setup, which "
            f"decides where setup writes ({type(e).__name__}: {e}). Run the hook from a checkout "
            f"with src/ on Python 3.9 or newer. See {DOCS}.",
        )
    session_home = Path(session["HOME"]) if session.get("HOME") else Path.home()
    environ = dict(session)
    for name, value, quoted in plain.prefix:
        if not quoted and (value == "~" or value.startswith("~/")):
            value = _home_joined(session_home, value)  # 셸이 할당의 맨 앞 `~` 를 펼친다
        environ[name] = value
    for name in _WHERE_ENV:
        value = environ.get(name)
        if value and not (value.startswith("/") or (name in _ENV_TILDE_OK and _anchored(value))):
            return _loose_path(f"${name}", value)
    home = core.home_of(environ, Path.home())
    units = {unit_name(standard) for standard in SETUP_STANDARD_LABELS}
    manager = core.manager_of(sys.platform)
    for args in _with_earlier_values(plain.args):
        try:
            ns = core.parse_args(args)
            for flag in _SETUP_PATHS:
                value = getattr(ns, flag)
                if value is not None and not _anchored(value):
                    return _loose_path("--" + flag.replace("_", "-"), value)
            places = [
                place
                for paths in _tilde_choices(ns, session_home)
                for place in _resolve(core, ns, paths, environ, home, cwd, manager)
            ]
        except (core.SetupArgError, core.SetupValueError) as e:
            return Verdict(
                "deny",
                f"`rcm setup {shlex.join(args)}` is not a command setup reads ({e}) — the hook "
                f"cannot tell where it would write, so it refuses it. See {DOCS}.",
            )
        verdict = _setup_place_verdict(places, prod, session_home, units)
        if verdict is not None:
            return verdict
    return None


def _resolve(
    core: ModuleType,
    ns: Any,
    paths: Mapping[str, str | None],
    environ: Mapping[str, str],
    home: Path,
    cwd: Path,
    manager: str | None,
) -> list[Any]:
    """setup 이 그 명령줄로 쓸 자리 — 역할을 안 주면 setup 이 물을 수 있으니 모든 역할."""
    roles = [ns.role] if ns.role else list(core.ROLES)
    return [
        core.where(
            role,
            environ=environ,
            cwd=cwd,
            home=home,
            manager=manager,
            config=paths["config"],
            label=ns.label,
            service_file=paths["service_file"],
            data_dir=paths["data_dir"],
            fold_case=FOLD_CASE,
            expand_user=os.path.expanduser,
        )
        for role in roles
    ]


def _setup_place_verdict(
    places: list[Any], prod: Production, session_home: Path, units: set[str]
) -> Verdict | None:
    """`core.where` 의 답 하나하나에 세 규칙을 댄다. 쓰는 파일(설정 · 서비스)마다 운영 뿌리 넷
    (`production_root` — 편집 규칙과 같은 함수)과 서비스 관리자 자리를 본다. 글자로도, 심볼릭
    링크를 푼 경로로도 본다."""
    real_prod = _real_production(prod)
    for found in places:
        for target in (found.config, found.service_file):
            if target is None:
                continue
            hit = production_root(target, prod) or production_root(_real(target), real_prod)
            if hit is not None:
                name, root = hit
                return Verdict(
                    "deny",
                    f"`rcm setup` here would write {target}, inside {name} ({root}). Give it a "
                    "test HOME or XDG_CONFIG_HOME, or `--config` and `--service-file` paths of its "
                    f"own. See {DOCS}.",
                )
            place = _service_place(target, session_home)
            if place is not None:
                return Verdict(
                    "deny",
                    f"`rcm setup` here would write {target} inside {place}, where the service "
                    "manager reads service files — the production service's files live there. "
                    "Let setup write its config and service file elsewhere and copy the service "
                    f"file yourself. See {DOCS}.",
                )
        label = found.label
        if label is not None:
            if label in SETUP_STANDARD_LABELS or unit_name(label) in units:
                return Verdict(
                    "deny",
                    f"`rcm setup` here would write a service file labelled {label} — the "
                    "production service's label on this machine. Pass `--label` with a test "
                    f"label. See {DOCS}.",
                )
        if found.role in SETUP_SERVER_ROLES and found.data_dir is not None:
            data = found.data_dir
            if inside(data, prod.data_dir) or inside(_real(data), real_prod.data_dir):
                return Verdict(
                    "deny",
                    f"`rcm setup` here would point a server at {data}, inside the production "
                    f"data directory ({prod.data_dir}) — that server would open the production "
                    "database with the build that ran setup. Pass `--data-dir` with a new folder "
                    f"of its own. See {DOCS}.",
                )
    return None


def decide(
    tool_name: str,
    tool_input: dict[str, object],
    prod: Production,
    cwd: Path,
    *,
    local_config: bool = False,
    environ: Mapping[str, str] | None = None,
) -> Verdict | None:
    """막을 이유가 있으면 Verdict, 없으면 None. 운영 설치를 못 찾았으면 옛 DB 마이그레이션
    (`_migration_verdict`) 하나만 본다 — 운영 경로를 묻는 다른 규칙은 그때 할 말이 없다.

    `local_config` 는 세션 cwd 에 `./rcm.toml` 이 있다는 뜻이다 — 그러면 `--config` 없는
    `rcm serve` 도 운영 설정을 집지 않는다(`cd` 뒤에는 그 폴더에서 다시 본다). `$RCM_CONFIG` ·
    `$RCM_SERVER_DATA_DIR` · `$XDG_CONFIG_HOME` 은 `environ`(None 이면 프로세스 환경)에서 읽는다.
    """
    session = os.environ if environ is None else environ
    if tool_name in ("Write", "Edit", "NotebookEdit"):
        if not prod.known:
            return None
        file_path = tool_input.get("file_path") or tool_input.get("notebook_path")
        return _edit_verdict(str(file_path), cwd, prod) if isinstance(file_path, str) else None
    if tool_name == "Bash":
        command = tool_input.get("command")
        if not isinstance(command, str):
            return None
        return _bash_verdict(command, cwd, prod, local_config, session)
    return None


# ── 발견 (I/O) ───────────────────────────────────────────────────────────────


def _venv_candidates() -> list[tuple[Path, bool]]:
    """서비스 venv 후보를 순서대로: 문서의 자리 → 설치된 서비스 유닛이 적은 `rcm` → PATH 의
    `rcm`·`remote-ci-monitor` 전부. 심링크(`~/.local/bin/rcm`)는 실제 파일로 푼다. 둘째 값은
    서비스가 그 venv 를 실행한다는 근거가 있나다 — 문서의 자리와 유닛은 있고, PATH 는 짐작이다."""
    out: list[tuple[Path, bool]] = []

    def add(launcher: Path | None, runs: bool) -> None:
        if launcher is None:
            return
        real = Path(os.path.realpath(launcher))
        venv = _norm(real.parent.parent)
        if all(venv != seen for seen, _ in out) and (venv / "pyvenv.cfg").exists():
            out.append((venv, runs))

    documented = Path(SERVICE_VENV).expanduser()
    if (documented / "pyvenv.cfg").exists():
        out.append((_norm(documented), True))
    for unit in SERVICE_UNITS:
        add(_launcher_in_unit(Path(unit).expanduser()), True)
    for directory in os.environ.get("PATH", "").split(os.pathsep):
        for name in ("rcm", "remote-ci-monitor"):
            launcher = Path(directory) / name
            if directory and launcher.is_file():
                add(launcher, False)
    return out


def _launcher_in_unit(unit: Path) -> Path | None:
    """유닛 파일(plist·service)에 적힌 `…/bin/rcm` — 서비스가 실제로 실행하는 것."""
    try:
        text = unit.read_text(encoding="utf-8")
    except OSError:
        return None
    for match in re.finditer(r"(/[^\s<>\"']*?/bin/(?:rcm|remote-ci-monitor))\b", text):
        return Path(match.group(1))
    return None


def _editable_source(venv: Path) -> Path | None:
    for info in venv.glob("lib/python*/site-packages/remote_ci_monitor-*.dist-info"):
        record = info / "direct_url.json"
        if not record.exists():
            continue
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or not data.get("dir_info", {}).get("editable"):
            continue
        url = str(data.get("url", ""))
        if url.startswith("file://"):
            return _norm(Path(urllib.parse.unquote(url[len("file://") :])))
    return None


def _is_linked_worktree(checkout: Path) -> bool:
    """`git worktree add` 가 만든 폴더는 `.git` 이 디렉터리가 아니라 파일이다."""
    return (checkout / ".git").is_file()


def _service_install() -> tuple[Path | None, Path | None]:
    """(서비스 venv, 운영 체크아웃). editable 원본이 있는 첫 후보다. 서비스가 그 venv 를 실행한다는
    근거(문서의 자리 · 설치된 유닛, `runs`)가 있으면 자리와 상관없이 운영이다 — 서비스가 체크아웃
    안의 `.venv` 를 실행하는 꼴도 있다(P6 재확인 2 · v2-2). 근거가 없는 후보(PATH)는 venv 가 원본
    밖에 있고 원본이 링크된 워크트리가 아닐 때만 운영이다: 개발자 자신의 워크트리 `.venv` 는
    venv 가 원본 안에 있어 빠지고, 링크된 워크트리를 설치한 venv 는 개발 빌드다. 서비스를
    워크트리(`remote_ci_monitor-service`)에서 돌리는 머신이 있다(P3 5라운드 v1-3)."""
    for venv, runs in _venv_candidates():
        checkout = _editable_source(venv)
        if checkout is None or (inside(venv, checkout) and not runs):
            continue
        if _is_linked_worktree(checkout) and not runs:
            continue
        return venv, checkout
    return None, None


def _config_dir() -> Path | None:
    """서비스의 설정 자리 — 문서의 `~/.config/rcm` 뿐이다. 세션의 `XDG_CONFIG_HOME` 은 **이
    세션의** CLI 가 설정을 찾는 자리지 서비스의 것이 아니다(launchd·systemd 유닛은 셸 환경을
    물려받지 않는다). 그것을 따르면 시험 XDG 설정이 「운영」이 되어 진짜 data_dir 이 보호에서
    빠진다(M5l L4.10). 판정 쪽은 `_effective_data_dir` 이 XDG 를 CLI 순서대로 본다."""
    root = Path("~/.config/rcm").expanduser()
    if (root / "server.toml").exists() or (root / "worker.toml").exists():
        return _norm(root)
    return None


def _data_dir(config_dir: Path | None) -> Path | None:
    if config_dir is not None and tomllib is not None:
        config = config_dir / "server.toml"
        try:
            with config.open("rb") as handle:
                raw = tomllib.load(handle)
            declared = raw.get("server", {}).get("data_dir")
        except (OSError, tomllib.TOMLDecodeError, AttributeError):
            declared = None
        if isinstance(declared, str) and declared:
            return _norm(Path(declared).expanduser())
    default = Path("~/.local/share/rcm").expanduser()
    return _norm(default) if default.exists() else None


def find_production() -> Production:
    venv, checkout = _service_install()
    config_dir = _config_dir()
    return Production(
        checkout=checkout, venv=venv, config_dir=config_dir, data_dir=_data_dir(config_dir)
    )


# ── 훅 진입점 ────────────────────────────────────────────────────────────────


def _about_setup(payload: Any) -> bool:
    """훅 입력이 `rcm setup` 에 닿을 수 있는 Bash 명령인가(`_setup_net`). 무엇이 터져도 답한다 —
    모양이 이상한 입력은 setup 이 아니고, 그물이 터진 Bash 명령은 setup 에 닿는 쪽이다(fail
    closed, PR #274 P3 LOW)."""
    try:
        tool_input = payload.get("tool_input") or {}
        command = tool_input.get("command")
        if payload.get("tool_name") != "Bash":
            return False
    except Exception:  # noqa: BLE001 — 모양이 이상한 입력은 setup 이 아니다
        return False
    try:
        return _setup_net(str(command or ""))
    except Exception:  # noqa: BLE001 — 그물이 터지면 setup 이 어디에 쓸지 모른다
        return True


#: Rust 워커를 실행할 수 있는 낱말(`_about_rcm`) — `cargo run` 이 rcmw 를 부른다
_CARGO_WORD = re.compile(r"(?<![\w.-])cargo(?![\w.-])", re.IGNORECASE)


def _about_rcm(payload: Any) -> bool:
    """훅 입력이 setup 그물(`_setup_net`) 밖에서 rcm · rcmw 를 부를 수 있는 Bash 명령인가 —
    따옴표를 벗긴 글에 rcm 낱말(`_RCM_WORD`), rcmw 낱말(`_RCMW_WORD`) 이나 `cargo` 가 있거나, 글
    전체가 rcmw 그물과 같은 판정(`_net_hit`: 감싼 이름 · 글롭 · 가린 `--h…`)에 드나(P3 6라운드).
    판정 중에 훅이 터지면 이런 명령은 막는다(M5u PR7 P3 2라운드). 그물 안의 명령은
    `_about_setup` 이 맡는다. 무엇이 터져도 답한다 — 모양이 이상한 입력은 아니고, 글을 읽다
    터지면 그렇다."""
    try:
        if payload.get("tool_name") != "Bash":
            return False
        command = str((payload.get("tool_input") or {}).get("command") or "")
    except Exception:  # noqa: BLE001 — 모양이 이상한 입력은 rcm 명령이 아니다
        return False
    try:
        if _setup_net(command):
            return False
        letters = _letters(command)
        if any(word.search(letters) for word in (_RCM_WORD, _RCMW_WORD, _CARGO_WORD)):
            return True
        return _net_hit(command)  # mutcheck: m5u-guard-crash-misses-hidden-rcmw
    except Exception:  # noqa: BLE001 — 글을 읽다 터지면 rcm 을 부를지 모른다
        return True


def main() -> int:
    payload: Any = {}
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        cwd = Path(str(payload.get("cwd") or os.getcwd()))
        verdict = decide(
            str(payload.get("tool_name", "")),
            payload.get("tool_input") or {},
            find_production(),
            cwd,
            local_config=has_local_config(cwd),
            environ=os.environ,
        )
    except Exception as error:
        if not _about_setup(payload):
            if not _about_rcm(payload):  # mutcheck: m5u-guard-crash-allows-rcm
                # rcm 과 무관한 명령은 가드가 터져도 막지 않는다 — 대신 눈에 보이게 알린다
                print(json.dumps({"systemMessage": f"guard_production.py failed: {error!r}"}))
                return 0
            # rcm · rcmw · cargo 를 판정하다 터지면 막는다 — 운영 DB 를 열지 모른다(P3 2라운드)
            verdict = Verdict(
                "deny",
                f"cannot judge — the hook failed while judging this command ({error!r}), which "
                "names `rcm`, `rcmw` or `cargo`, so it cannot tell whether it opens the production "
                "data directory; it refuses it. Write the command as plain words on one line, or "
                f"fix tools/guard_production.py. See {DOCS}.",
            )
        else:
            # setup 판정 중 터지면 막는다 — setup 이 어디에 쓸지 모른다(P3 3라운드, fail closed)
            verdict = Verdict(
                "deny",
                f"The hook failed while judging this `rcm setup` command ({error!r}), so it "
                "cannot tell where setup would write; it refuses it. Write it as a plain "
                f"`rcm setup …` command, or fix tools/guard_production.py. See {DOCS}.",
            )
    if verdict is None:
        return 0
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": verdict.decision,
                    "permissionDecisionReason": verdict.reason,
                }
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
