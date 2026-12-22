"""`scripts/ci/rcm-ci.sh` — 맥미니가 PR head 와 `dev` push 마다 도는 CI 스크립트 (CQ7 · CQ9~CQ12).

스크립트를 통째로 `/bin/bash` 로 돌린다. 체크아웃은 시험이 만든 작은 git 레포고, `gh` · `node` ·
`gitleaks` · 파이썬 · 그 venv 안의 명령은 부른 줄만 적는 대역이다. `git` 만 진짜다. 그래서 어느
계획에서 무슨 단계가 어떤 순서로 돌았고 GitHub 에 무엇이 올라갔는지를 한 목록으로 비교한다.
`origin/dev` 의 `tools/ci_plan.py` 는 시험이 정한 바이트를 그대로 찍는 대역이다 — 진짜 도구의
시험은 `tests/test_ci_plan.py` 에 있다. `gh` 대역은 올라온 상태를 쌓아 두었다가 읽어 주고, 그 사이에
감시(watcher)나 다른 잡이 올린 상태를 끼워 넣을 수 있다.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ci" / "rcm-ci.sh"
REAL_TOOL = Path(__file__).resolve().parent.parent / "tools" / "ci_plan.py"
TOKEN = "gho_stubTokenThatMustNeverBePrinted"
REASON = "문서만 바뀌었다"
SINCE = "2026-12-01T03:04:05Z"

pytestmark = pytest.mark.skipif(
    not Path("/bin/bash").exists() or shutil.which("git") is None, reason="needs /bin/bash and git"
)

# ── 대역 ──────────────────────────────────────────────────────────────

#: 모든 대역의 머리. 부른 이름과 인자를 한 줄로 적고, 그 줄이 `STUB_FAIL` 과 같으면 1 로 끝낸다.
#: `STUB_TERM` 과 같으면 부모(스크립트)에게 SIGTERM 을 보낸다(잡 취소).
STUB_HEAD = """#!/bin/bash
name="${0#"$STUB_BIN/"}"
line="$name $*"
[ "$name" = scripts/smoke_install.sh ] && line="PYTHON=${PYTHON##*/} $line"
line="${line//$TMPDIR/TMP}"
line="${line//$PWD/REPO}"
printf '%s\\n' "$line" >> "$STUB_LOG"
printf '%s\\n' "$TMPDIR" >> "$STUB_LOG.tmpdir"
printf '%s|%s\\n' "$line" "${RCM_REQUIRE_RUST:-}" >> "$STUB_LOG.rust"
printf '%s|%s\\n' "$line" "${RCM_SKIP_RUST:-}" >> "$STUB_LOG.skip"
[ -z "${GH_TOKEN:-}" ] || printf '%s\\n' "$line" >> "$STUB_LOG.token"
case "$name" in */pytest) printf '%s\\n' "$@" > "$STUB_LOG.pytest" ;; esac
if [ -n "$STUB_TERM" ] && [ "$line" = "$STUB_TERM" ]; then kill -TERM "$PPID"; sleep 0.3; fi
if [ -n "$STUB_FAIL" ] && [ "$line" = "$STUB_FAIL" ]; then echo "stub: red"; exit 1; fi
"""

GH = """#!/bin/bash
exec "$STUB_REAL_PYTHON" -I -S "$STUB_BIN/gh.py" "$@"
"""

#: `gh auth token` · 상태 올리기 · 상태 읽기. 받은 토큰을 stdout · stderr 에 일부러 찍는다 —
#: 스크립트가 가려야 한다. 올라온 상태는 모두 같은 초에 만들어진 것으로 쌓고 오래된 것부터 준다 —
#: 목록의 차례가 아니라 id 로 최신을 골라야 한다. `monocsp` 의 토큰이 없는 읽기는 거절한다. HEAD 가
#: 아닌 커밋의 상태는 시험이 `Checkout.others` 에 적어 둔 것이다.
GH_PY = """import json, os, sys
args, mode, token = sys.argv[1:], os.environ["STUB_GH"], os.environ["STUB_TOKEN"]
log = os.environ["STUB_LOG"]
store, between = log + ".statuses", log + ".between"

def out(text):
    sys.stdout.buffer.write(text.encode()), sys.stdout.flush()

def add(state, description, context="rcm/ci"):
    rows = json.load(open(store))
    rows.append({"id": 100 + len(rows), "created_at": "2026-12-03T00:00:00Z", "state": state,
                 "context": context, "description": description,
                 "creator": {"login": "monocsp"}})
    json.dump(rows, open(store, "w"))

def note(line):
    with open(log, "a", encoding="utf-8") as f:
        f.write(line + "\\n")

if args == ["auth", "token", "--user", "monocsp"]:
    if mode == "no-token" or mode == "token-gone-after-success" and (
            " success | " in open(log, encoding="utf-8").read()):
        sys.exit("no token for " + token)
    out("\\n" if mode == "empty-token" else token + "\\n")
    sys.exit(0)
who = "monocsp" if os.environ.get("GH_TOKEN") == token else "somebody-else"
if "POST" in args:
    sent = dict(a.split("=", 1) for a in args if "=" in a)
    note("POST {} {} {context} {state} | {description}".format(who, args[3], **sent))
    out("posted with " + token)
    print("posted with " + token, file=sys.stderr)
    lost = mode == "post-fails" or mode == "first-success-lost" and sent["state"] == "success" and (
        sum(" success | " in x for x in open(log, encoding="utf-8")) == 1)
    if lost:
        sys.exit(1)
    add(sent["state"], sent["description"], sent["context"])
elif who != "monocsp":
    sys.exit("gh: Requires authentication (HTTP 401)")
elif args == ["api", "rate_limit"]:
    pass
elif args[1].split("/")[4] in (others := json.load(open(log + ".others"))):
    out(json.dumps(others[args[1].split("/")[4]]))
else:
    note("READ " + " ".join([who, *args]))
    todo = json.load(open(between))
    now = todo.pop(0) if todo else []
    json.dump(todo, open(between, "w"))
    if now == "fails":
        out(json.dumps(json.load(open(store))))
        sys.exit(token)
    if now == "garbage":
        out("<html>" + token)
        sys.exit(0)
    for status in now:
        add(*status)
    out(json.dumps(json.load(open(store))))
"""

#: 빌드 머신의 파이썬. `-m venv .venv` 는 venv 대신 대역들을 놓고, 계획 도구와 상태 읽기(`-c`)는
#: 진짜 파이썬으로 돌린다. 상태 읽기는 단계가 아니라서 적지 않는다.
PYTHON = (
    """#!/bin/bash
case "$*" in *" -c "*) exec "$STUB_REAL_PYTHON" "$@" ;; esac
"""
    + STUB_HEAD
    + """
case "$*" in
  *ci_plan.py*) exec "$STUB_REAL_PYTHON" "$@" ;;
  "-m venv "*) mkdir -p "$3/bin" && cp "$STUB_BIN/venv/"* "$3/bin/" ;;
esac
"""
)

#: `.venv/bin/python` — 휠 빌드는 빈 파일 하나를 놓는다. PR 이 깐 venv 라서 계획 도구나 상태 읽기를
#: 여기서 돌리면 아무 일도 안 한다(단계 목록에 나타나 시험이 빨갛다).
VENV_PYTHON = (
    STUB_HEAD
    + """
case "$*" in
  "-m build "*) mkdir -p dist && : > dist/new.whl ;;
esac
exit 0
"""
)

#: `.venv/bin/pytest` — 부를 때마다 `Checkout.pytest_plan` 의 줄 하나를 꺼내 쓴다.
#: 줄은 `<종료 코드>|<실패한 노드;…>` 이고, 노드가 있으면 `-o cache_dir=` 이 가리킨 곳에
#: pytest 의 `lastfailed` 를 적는다(진짜 pytest 가 하는 일). 줄이 없으면 0 으로 끝난다.
#: 줄은 `<종료 코드>|<노드;…>|<가드>` 로 셋째 칸까지 둘 수 있다. `RCM_GUARD_FILE` 이 있으면(진짜
#: conftest 가 하는 일) 셋째 칸의 `;` 로 나눈 위반 줄을 적고 끝 표식을 남긴다.
#: 셋째 칸이 `nodone` 이면
#: 끝 표식 없이(옛 conftest · 쓰기 실패) 아무것도 적지 않는다.
PYTEST_STUB = (
    STUB_HEAD
    + """
plan="$STUB_LOG.pytestplan"
if [ -s "$plan" ]; then
  row=$(head -n 1 "$plan"); tail -n +2 "$plan" > "$plan.next"; mv "$plan.next" "$plan"
  for a in "$@"; do case "$a" in cache_dir=*) cache=${a#cache_dir=} ;; esac; done
  rest=${row#*|}; nodes=${rest%%|*}; guard=""
  case "$rest" in *"|"*) guard=${rest#*|} ;; esac
  if [ -n "$nodes" ] && [ -n "${cache:-}" ]; then
    mkdir -p "$cache/v/cache"; json=""
    IFS=';' read -ra ids <<<"$nodes"
    for id in "${ids[@]}"; do json="$json${json:+, }\\"$id\\": true"; done
    printf '{%s}\\n' "$json" > "$cache/v/cache/lastfailed"
  fi
  if [ -n "${RCM_GUARD_FILE:-}" ] && [ "$guard" != nodone ]; then
    if [ -n "$guard" ]; then
      IFS=';' read -ra bad <<<"$guard"
      for line in "${bad[@]}"; do printf '%s\\n' "$line" >> "$RCM_GUARD_FILE"; done
    fi
    printf 'rcm-guard-done\\n' >> "$RCM_GUARD_FILE"
  fi
  exit "${row%%|*}"
fi
"""
)

#: 커밋해 두는 계획 도구의 대역 — GitHub 을 읽을 수 있으면 시험이 적어 둔 바이트와 종료 코드를
#: 그대로 낸다. 못 읽으면 진짜 도구처럼 full 이다. 파일은 진짜 도구 위에 실행부만 바꾼 것이다 —
#: 스크립트가 같은 폴더에서 `import ci_plan` 해 `verdict` 로 dev 끝의 시계를 읽기 때문이다.
_STUB_MAIN = """if subprocess.run(["gh", "api", "rate_limit"]).returncode != 0:
    print("plan=full\\ngreen=\\nreason=HTTP 401\\nsince=")
    sys.exit(0)
sys.stdout.buffer.write(open(os.environ["STUB_PLAN"], "rb").read())
sys.stdout.flush()
sys.stderr.write("ci_plan: stub\\n")
sys.exit(int(os.environ["STUB_PLAN_EXIT"]))
"""
_REAL_MAIN = 'if __name__ == "__main__":\n    raise SystemExit(main())\n'
_REAL_SOURCE = REAL_TOOL.read_text(encoding="utf-8")
assert _REAL_SOURCE.endswith(_REAL_MAIN)
PLAN_TOOL = (
    _REAL_SOURCE.removesuffix(_REAL_MAIN)
    + '\nif __name__ == "__main__":\n    import os, subprocess, sys\n'
    + "".join(f"    {line}\n" for line in _STUB_MAIN.splitlines())
)

# ── 단계 목록(오늘의 스크립트가 하던 그대로) ─────────────────────────────

PREPARE = [
    "python3.11 -m venv .venv",
    ".venv/bin/python -m pip install -q --upgrade pip",
    ".venv/bin/python -m pip install -q -e .[dev] pytest-xdist build",
]
PLAN_CALL = "python3.11 -I TMP/plan/ci_plan.py --repo REPO"
RUFF = ".venv/bin/ruff check ."
FORMAT = ".venv/bin/ruff format --check ."
#: 캐시는 잡 임시 폴더에 둔다 — `--lf` 가 읽을 수 있고 작업 공간을 더럽히지 않는다
#: 첫 판만 가장 느린 시험 표를 요청한다(SL1) — 다시 도는 판은 요청하지 않는다(SL2)
PYTEST = ".venv/bin/pytest -q -n 6 --durations=40 --durations-min=2.0 -o cache_dir=TMP/pytest-cache"
AGAIN = ".venv/bin/pytest -q -n 6 -o cache_dir=TMP/pytest-cache"
#: 실패한 것만 다시 — 한 번이다. 지난 판에 실패가 없으면 하나도 고르지 않는다(`--lfnf=none`)
RERUN = " --lf --lfnf=none"
DOC_FILES_LINE = (
    "tests/test_docs_links.py tests/test_docs_usage.py"
    " tests/test_reads_readme.py tests/test_smoke_readme.py"
)
DOC_PYTEST = f"{PYTEST} {DOC_FILES_LINE}"
DOC_AGAIN = f"{AGAIN} {DOC_FILES_LINE}"
NODE = "node --test tests/web/a.test.js tests/web/b.test.js"
MUTCHECK = ".venv/bin/python scripts/mutcheck.py -j 0"
WHEEL = ".venv/bin/python -m build --wheel -q"
SMOKE = "PYTHON=python3.14 scripts/smoke_install.sh dist/new.whl"
SECRETS = "gitleaks git . --no-banner --redact"

FULL = [*PREPARE, RUFF, FORMAT, PYTEST, NODE, MUTCHECK, WHEEL, SMOKE, SECRETS]
DOCS = [*PREPARE, PLAN_CALL, RUFF, FORMAT, DOC_PYTEST, NODE, WHEEL, SMOKE, SECRETS]
REUSE = [*PREPARE, PLAN_CALL, SECRETS]


#: `docs` 라는 말이 맞으려면 같아야 하는 자리마다 파일 하나
CODE_FILES = [
    "src/pkg/README.md",
    "rust/Cargo.toml",
    "tools/other.py",
    "scripts/mutcheck.py",
    "examples/rcm.toml",
    ".github/workflows/ci.yml",
    "pyproject.toml",
    "tests/doc_readers.txt",
    "tests/conftest.py",
]


# ── 체크아웃과 실행 ────────────────────────────────────────────────────


def git(repo: Path, *args: str) -> str:
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(repo),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        **{
            f"GIT_{who}_{what}": value
            for who in ("AUTHOR", "COMMITTER")
            for what, value in (("NAME", "t"), ("EMAIL", "t@example.com"))
        },
    }
    # gc · maintenance 는 커밋마다 뒤에서 돌 수 있는 쓰는 쪽이다 — 시험 레포는 시험만 바꾼다
    # (2026-12-22: 틀 레포의 `.git/objects` 폴더가 복사하는 사이 없어졌다)
    quiet = ["-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "core.fsmonitor=false"]
    proc = subprocess.run(
        ["git", *quiet, "-C", str(repo), *args], env=env, capture_output=True, text=True, check=True
    )
    return proc.stdout.strip()


def pack_tree(root: Path) -> bytes:
    """폴더 하나를 모드 · 시각 그대로 메모리로 담는다."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        tar.add(root, arcname=".")
    return buf.getvalue()


def unpack_tree(blob: bytes, dest: Path) -> None:
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        tar.extractall(dest, filter="fully_trusted")


class Template(NamedTuple):
    """`template` 픽스처가 주는 것. 앞의 셋은 예전 그대로고, `packed` 가 복사본의 원본이다."""

    root: Path
    green: dict[str, str]
    sha: str
    packed: bytes


def put(path: Path, text: str, *, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if executable:
        path.chmod(0o755)


@dataclass
class Result:
    code: int
    output: str
    #: 부른 줄 전부(상태 올리기는 `POST …`)를 시간순으로
    log: list[str]
    sha: str
    tmpdirs: set[str]
    rust: dict[str, str]
    #: 부른 줄 → 그때의 `RCM_SKIP_RUST`
    skip: dict[str, str]
    #: pytest 가 받은 인자 하나하나
    pytest_argv: list[str]
    #: 올라가 쌓인 상태 — GitHub 이 줄 모양 그대로
    statuses: list[dict]

    @property
    def steps(self) -> list[str]:
        return [line for line in self.log if not line.startswith(("POST ", "READ "))]

    @property
    def reads(self) -> int:
        path = f"repos/monocsp/remote_ci_monitor/commits/{self.sha}/statuses?per_page=100"
        found = [line for line in self.log if line.startswith("READ ")]
        assert set(found) <= {f"READ monocsp api {path}"}, found
        return len(found)

    @property
    def steps_without_the_plan(self) -> list[str]:
        return [line for line in self.steps if line != PLAN_CALL]

    @property
    def posts(self) -> list[tuple[str, str]]:
        """(상태, 설명). 누구로 · 어느 커밋에 · 어느 context 로 올렸는지도 여기서 본다."""
        head = f"POST monocsp repos/monocsp/remote_ci_monitor/statuses/{self.sha} rcm/ci "
        found = []
        for line in self.log:
            if line.startswith("POST "):
                assert line.startswith(head), line
                state, _, description = line.removeprefix(head).partition(" | ")
                found.append((state, description))
        return found

    @property
    def summaries(self) -> list[str]:
        mark = "::rcm::summary::"
        return [x.removeprefix(mark) for x in self.output.split("\n") if x.startswith(mark)]

    @property
    def plan_lines(self) -> list[str]:
        return [x for x in self.output.split("\n") if x.startswith("== plan ")]


@dataclass
class Checkout:
    repo: Path
    bin: Path
    #: 계획 대역이 말하는 「초록이던 조상」 — docs 는 origin/dev 의 커밋(README 만 다르다), reuse 는
    #: HEAD 의 부모(파일이 같다)
    green: dict[str, str]
    sha: str
    plan: bytes = b""
    plan_exit: int = 0
    #: 아래 시험들은 mutcheck=on 판(예전 full)을 본다. off · only 는 맨 끝에서 본다(2026-12-10).
    #: Rust 시험도 늘 돈다(`RCM_CI_RUST=on`) — 줄이는 판은 이 키를 지우고 본다(맨 끝)
    env: dict[str, str] = field(
        default_factory=lambda: {"RCM_CI_MUTCHECK": "on", "RCM_CI_RUST": "on"}
    )
    #: dev 끝(`refs/remotes/origin/dev`)의 rcm/ci 상태 목록 — 읽을 때 그 커밋의 것으로 건넨다
    dev_statuses: list | None = None
    #: pytest 를 부를 때마다 하나씩 꺼내는 `<종료 코드>|<실패한 노드;…>` (PYTEST_STUB)
    pytest_plan: list[str] = field(default_factory=list)

    #: 상태를 읽을 때마다 그 앞에 끼어드는 것 — (상태, 설명[, context]) 들이나 "fails" · "garbage"
    between: list = field(default_factory=list)
    #: HEAD 가 아닌 커밋 → 그 커밋의 상태 목록
    others: dict[str, list[dict]] = field(default_factory=dict)

    def say(
        self, plan: str, green: str | None = None, reason: str = REASON, since: str | None = None
    ) -> None:
        green = self.green[plan] if green is None else green
        since = (SINCE if plan != "full" else "") if since is None else since
        self.plan = f"plan={plan}\ngreen={green}\nreason={reason}\nsince={since}\n".encode()

    def commit(self) -> None:
        """작업 폴더 그대로를 새 HEAD 로."""
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "more")
        self.sha = git(self.repo, "rev-parse", "HEAD")

    def run(self, *, fail: str = "", term: str = "", gh: str = "", script: Path = SCRIPT) -> Result:
        work = self.repo.parent
        log, plan = work / "calls", work / "plan"
        for name in (
            log,
            *(work / f"calls.{x}" for x in ("tmpdir", "rust", "skip", "pytest", "token")),
        ):
            name.write_text("")
        (work / "calls.statuses").write_text("[]")
        (work / "calls.pytestplan").write_text("".join(f"{row}\n" for row in self.pytest_plan))
        (work / "calls.between").write_text(json.dumps(self.between))
        others = dict(self.others)
        if self.dev_statuses is not None:
            try:
                others[git(self.repo, "rev-parse", "--verify", "refs/remotes/origin/dev")] = (
                    self.dev_statuses
                )
            except subprocess.CalledProcessError:
                pass  # dev 가 없는 시험
        (work / "calls.others").write_text(json.dumps(others))
        plan.write_bytes(self.plan)
        home = work / "home"
        home.mkdir(exist_ok=True)
        env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(home),
            "LANG": "en_US.UTF-8",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "RCM_JOB_ID": "77",
            "RCM_CI_PYTHON": str(self.bin / "python3.11"),
            "RCM_CI_SMOKE_PYTHON": str(self.bin / "python3.14"),
            "RCM_CI_SETTLE_SECONDS": "0",
            # 기본은 없는 경로 — 시험은 네트워크로 나가지 않는다(dev 받기는 실패해 미러의 것을 쓴다)
            "RCM_CI_DEV_URL": str(work / "no-public-repo.git"),
            # 눈금을 짧게 — 기본 1초면 받기가 끝나기를 기다리는 시험마다 1초씩 더 걸린다.
            # 한도는 눈금 수를 늘려 그대로 60초(1200 × 0.05)로 둔다: 부하에서 느린 받기를 안 자르게
            "RCM_CI_DEV_FETCH_TICK": "0.05",
            "RCM_CI_DEV_FETCH_TICKS": "1200",
            "STUB_BIN": str(self.bin),
            "STUB_LOG": str(log),
            "STUB_PLAN": str(plan),
            "STUB_PLAN_EXIT": str(self.plan_exit),
            "STUB_REAL_PYTHON": sys.executable,
            "STUB_TOKEN": TOKEN,
            "STUB_FAIL": fail,
            "STUB_TERM": term,
            "STUB_GH": gh,
            **self.env,
        }
        proc = subprocess.run(
            ["/bin/bash", str(script)],
            cwd=self.repo,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
        )
        rust = dict(x.rsplit("|", 1) for x in (work / "calls.rust").read_text("utf-8").splitlines())
        result = Result(
            code=proc.returncode,
            output=proc.stdout.decode("utf-8", "replace"),
            log=log.read_text(encoding="utf-8").splitlines(),
            sha=self.sha,
            tmpdirs=set((work / "calls.tmpdir").read_text().splitlines()),
            rust=rust,
            skip=dict(
                x.rsplit("|", 1) for x in (work / "calls.skip").read_text("utf-8").splitlines()
            ),
            pytest_argv=(work / "calls.pytest").read_text("utf-8").splitlines(),
            statuses=json.loads((work / "calls.statuses").read_text()),
        )
        # 어느 길로 끝나도: 토큰은 안 찍히고, 잡의 임시 폴더는 남지 않고, 아무것도 주입되지 않는다
        (tmpdir,) = result.tmpdirs
        assert tmpdir.startswith("/tmp/rcmci.")
        left = Path(tmpdir).exists()
        shutil.rmtree(tmpdir, ignore_errors=True)  # 빨개진 시험이 /tmp 에 남기지 않게
        assert not left, f"{tmpdir} was left behind"
        assert TOKEN not in result.output
        # 토큰을 환경으로 받는 것은 계획 도구뿐이다 — PR 의 코드가 도는 단계에는 없다
        assert set((work / "calls.token").read_text("utf-8").splitlines()) <= {PLAN_CALL}
        assert not list(self.repo.rglob("PWNED*"))
        return result


@pytest.fixture(scope="module")
def template(tmp_path_factory) -> Template:
    """도구가 없는 첫 커밋 → origin/dev → README 만 고친 커밋 → 파일이 같은 HEAD, 그리고 대역들.

    만든 직후 한 번 메모리로 담는다. 시험마다 이 폴더를 다시 훑으면 그 사이 바뀐 것에 시험이 죽는다
    (`shutil.Error ... .git/objects/7d`, 2026-12-22) — 복사본은 담은 바이트에서만 나온다."""
    root = tmp_path_factory.mktemp("rcm-ci")
    repo, bindir = root / "repo", root / "bin"
    put(repo / ".gitignore", ".venv/\ndist/\n")
    put(repo / "README.md", "one\n")
    put(repo / "pyproject.toml", 'dev = ["pytest-xdist>=3.6"]\n')
    put(repo / "scripts/mutcheck.py", '"--jobs" "--changed-since"\n')
    put(repo / "scripts/smoke_install.sh", STUB_HEAD, executable=True)
    put(
        repo / "tests/doc_readers.txt",
        "# 문서 시험\n\ntests/test_reads_readme.py\n  tests/test_smoke_readme.py  # 자식이\n",
    )
    for name in ("docs_links", "docs_usage", "reads_readme", "smoke_readme", "store"):
        put(repo / f"tests/test_{name}.py", "")
    for name in ("a", "b"):
        put(repo / f"tests/web/{name}.test.js", "")
    for name in CODE_FILES:
        if not (repo / name).exists():
            put(repo / name, "one\n")
    git(repo, "init", "-q", "-b", "work")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "before the tool")
    put(repo / "tools/ci_plan.py", PLAN_TOOL)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "update-ref", "refs/remotes/origin/dev", "HEAD")
    green = {"full": "", "docs": git(repo, "rev-parse", "HEAD")}
    put(repo / "README.md", "two\n")
    git(repo, "commit", "-q", "-am", "docs")
    green["reuse"] = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "-q", "--allow-empty", "-m", "merge")
    git(repo, "checkout", "-q", "--detach")
    for name in ("python3.11", "python3.14"):
        put(bindir / name, PYTHON, executable=True)
    put(bindir / "gh", GH, executable=True)
    put(bindir / "gh.py", GH_PY)
    for name in ("node", "gitleaks", "venv/ruff"):
        put(bindir / name, STUB_HEAD, executable=True)
    put(bindir / "venv/pytest", PYTEST_STUB, executable=True)
    put(bindir / "venv/python", VENV_PYTHON, executable=True)
    return Template(root, green, git(repo, "rev-parse", "HEAD"), pack_tree(root))


@pytest.fixture
def ci(template: Template, tmp_path: Path) -> Checkout:
    green, sha = template.green, template.sha
    work = tmp_path / "w"
    unpack_tree(template.packed, work)
    put(work / "repo/dist/stale.whl", "")  # 지난 빌드의 휠은 smoke 로 가지 않는다
    return Checkout(repo=work / "repo", bin=work / "bin", green=dict(green), sha=sha)


PENDING = ("pending", "rcm job 77 running")
PASSED = ("success", "rcm job 77 passed")


def assert_everything_ran(ci: Checkout, result: Result) -> None:
    """오늘의 스크립트와 같은 단계 · 같은 상태 · 같은 끝 줄."""
    assert result.steps_without_the_plan == FULL
    assert result.posts == [PENDING, PASSED]
    assert result.log[0].startswith("POST ") and result.log[-1].startswith("POST ")
    assert result.summaries == [f"ALL GREEN {git(ci.repo, 'rev-parse', '--short', 'HEAD')}"]
    (line,) = result.plan_lines
    assert line.startswith("== plan full · ") and len(line) > len("== plan full · "), line
    assert result.reads == 0
    assert result.code == 0


# ── full: 오늘과 같다 (CQ7 · CQ11) ─────────────────────────────────────


def test_cq11_a_full_plan_runs_every_step_in_todays_order(ci: Checkout):
    ci.say("full", reason="코드가 바뀌었다: src/x.py")
    result = ci.run()
    assert_everything_ran(ci, result)
    assert result.plan_lines == ["== plan full · 코드가 바뀌었다: src/x.py"]
    # 계획은 deps 뒤, 첫 검사 앞에서 한 번 묻는다
    assert result.steps.index(PLAN_CALL) == len(PREPARE)


def test_cq11_without_the_tool_on_origin_dev_everything_runs(ci: Checkout):
    """체크아웃에 도구가 있어도 묻지 않는다 — 도구를 처음 들이는 PR 이 이 경우다."""
    ci.say("reuse")
    git(ci.repo, "update-ref", "refs/remotes/origin/dev", "refs/remotes/origin/dev~1")
    result = ci.run()
    assert PLAN_CALL not in result.steps
    assert_everything_ran(ci, result)


@pytest.mark.parametrize("plan", ["reuse", "docs"])
def test_cq11_the_tool_comes_from_origin_dev_and_not_from_the_checkout(ci: Checkout, plan):
    """작업 폴더의 도구는 지웠거나 다른 말을 해도 상관없다."""
    ci.say(plan)
    put(ci.repo / "tools/ci_plan.py", 'open("PWNED", "w")\n')
    assert ci.run().steps == (REUSE if plan == "reuse" else DOCS)
    (ci.repo / "tools/ci_plan.py").unlink()
    assert ci.run().steps == (REUSE if plan == "reuse" else DOCS)


@pytest.mark.parametrize("name", ["RCM_CI_PLAN", "RCM_INPUT_PLAN"])
@pytest.mark.parametrize("value", ["full", "reuse", "docs", "FULL", "Auto", " ", "$(touch PWNED)"])
def test_cq11_a_person_can_only_ever_ask_for_everything(ci: Checkout, name, value):
    ci.say("reuse")
    ci.env |= {"RCM_CI_PLAN": "auto", "RCM_INPUT_PLAN": "auto", name: value}
    result = ci.run()
    assert PLAN_CALL not in result.steps
    assert_everything_ran(ci, result)


@pytest.mark.parametrize("value", ["", "auto"])
def test_cq11_empty_and_auto_leave_the_plan_to_the_tool(ci: Checkout, value):
    ci.say("reuse")
    ci.env |= {"RCM_CI_PLAN": value, "RCM_INPUT_PLAN": value}
    assert ci.run().steps == REUSE


#: 표의 `@40@` 은 시험할 때 그 계획의 진짜 초록 커밋이 된다 — 나머지가 다 맞아야 그 한 가지를 본다.
#: `@39@` 는 거기서 마지막 글자를 뺀 것이다(git 은 이것도 그 커밋으로 읽는다).
TAIL = f"reason=ok\nsince={SINCE}\n"
OK = f"plan=reuse\ngreen=@40@\n{TAIL}"
GARBAGE = {
    "nothing": "",
    "a traceback": "Traceback (most recent call last):\n  boom\nValueError: x\nmore\n",
    "unknown plan": OK.replace("reuse", "skip"),
    "upper case plan": OK.replace("reuse", "REUSE"),
    "empty plan": OK.replace("reuse", ""),
    "plan with extra text": OK.replace("plan=reuse", "plan=reuse docs"),
    "plan with a trailing space": OK.replace("plan=reuse", "plan=reuse "),
    "carriage returns": OK.replace("\n", "\r\n"),
    "plan with a NUL": OK.replace("plan=reuse", "plan=reuse\0"),
    "a space before plan": " " + OK,
    "two plan lines": "plan=full\n" + OK,
    "two plan lines, four in all": f"plan=reuse\nplan=docs\ngreen=@40@\nsince={SINCE}\n",
    "another order": f"green=@40@\nplan=reuse\n{TAIL}",
    "a line before": "warning: x\n" + OK,
    "a line after": OK + "plan=reuse\n",
    "an empty line after": OK + "\n",
    "text after without a newline": OK + "x",
    "no newline at the end": OK.rstrip("\n"),
    "no reason line": f"plan=reuse\ngreen=@40@\nsince={SINCE}\n",
    "empty reason": OK.replace("reason=ok", "reason="),
    "a control character in the reason": OK.replace("=ok", "=a\r::rcm::summary::x"),
    "empty green": OK.replace("@40@", ""),
    "39 characters": OK.replace("@40@", "@39@"),
    "41 characters": OK.replace("@40@", "@40@0"),
    "not hexadecimal": OK.replace("@40@", "@39@g"),
    "green is a command": OK.replace("@40@", "$(touch PWNED)@40@"),
    "green is a ref": OK.replace("@40@", "HEAD~1"),
    "green is an option": OK.replace("@40@", "--all"),
    "the three lines of before": "plan=reuse\ngreen=@40@\nreason=ok\n",
    "empty since": OK.replace(SINCE, ""),
    "since is a day": OK.replace(SINCE, "2026-12-01"),
    "since without T": OK.replace(SINCE, "2026-12-01 03:04:05Z"),
    "since in another zone": OK.replace(SINCE, "2026-12-01T03:04:05+09:00"),
    "since with a fraction": OK.replace(SINCE, "2026-12-01T03:04:05.1Z"),
    "since with text before": OK.replace(SINCE, "x" + SINCE),
    "since with text after": OK.replace(SINCE, SINCE + " $(touch PWNED)"),
}


@pytest.mark.parametrize("plan", ["reuse", "docs"])
@pytest.mark.parametrize("name", list(GARBAGE))
def test_cq7_cq11_an_answer_that_is_not_exactly_the_four_lines_runs_everything(
    ci: Checkout, name, plan
):
    green = ci.green[plan]
    text = GARBAGE[name].replace("plan=reuse", f"plan={plan}", 1)
    ci.plan = text.replace("@40@", green).replace("@39@", green[:-1]).encode()
    result = ci.run()
    assert PLAN_CALL in result.steps
    assert_everything_ran(ci, result)


@pytest.mark.parametrize("plan", ["reuse", "docs"])
def test_the_garbage_table_starts_from_an_answer_that_is_accepted(ci: Checkout, plan):
    """위 표의 바탕이 원래 받아들여지는 답이어야 표가 뜻을 가진다."""
    ci.plan = OK.replace("reuse", plan).replace("@40@", ci.green[plan]).encode()
    assert ci.run().steps == (REUSE if plan == "reuse" else DOCS)


@pytest.mark.parametrize("plan", ["reuse", "docs"])
def test_cq7_a_tool_that_fails_after_a_good_answer_runs_everything(ci: Checkout, plan):
    ci.say(plan)
    ci.plan_exit = 1
    assert_everything_ran(ci, ci.run())


def test_cq7_without_origin_dev_everything_runs(ci: Checkout):
    ci.say("reuse")
    git(ci.repo, "update-ref", "-d", "refs/remotes/origin/dev")
    result = ci.run()
    assert PLAN_CALL not in result.steps
    assert_everything_ran(ci, result)


# ── 도구의 말을 git 으로 다시 본다 ──────────────────────────────────────


def assert_refused(ci: Checkout, result: Result, plan: str) -> None:
    assert PLAN_CALL in result.steps
    assert_everything_ran(ci, result)
    assert "계획 도구의 말이 git 과 맞지 않는다" in result.plan_lines[0]
    assert f"({plan} · " in result.plan_lines[0]


def test_a_tool_from_origin_dev_that_says_reuse_while_the_trees_differ_is_refused(ci: Checkout):
    ci.say("reuse", green=ci.green["docs"])
    assert_refused(ci, ci.run(), "reuse")


@pytest.mark.parametrize("plan", ["reuse", "docs"])
@pytest.mark.parametrize("what", ["head", "not an ancestor", "no such commit", "a tree", "a tag"])
def test_a_green_that_is_not_an_earlier_commit_of_this_history_is_refused(ci: Checkout, plan, what):
    """파일은 모두 같다 — 조상인지만 다르다."""
    green = {
        "head": lambda: ci.sha,
        "not an ancestor": lambda: git(ci.repo, "commit-tree", "HEAD^{tree}", "-m", "x"),
        "no such commit": lambda: "0123456789abcdef0123456789abcdef01234567",
        "a tree": lambda: git(ci.repo, "rev-parse", "HEAD^{tree}"),
        "a tag": lambda: (
            git(ci.repo, "tag", "-a", "t", "-m", "x"),
            git(ci.repo, "rev-parse", "refs/tags/t"),
        )[1],
    }[what]()
    ci.say(plan, green=green)
    assert_refused(ci, ci.run(), plan)


@pytest.mark.parametrize(
    ("name", "change"),
    [
        (name, change)
        for name in CODE_FILES
        for change in ("edited", "deleted", "executable")
        # 이 둘은 full 의 단계가 읽는다 — 지우면 단계의 인자가 달라진다
        if (name, change) not in (("pyproject.toml", "deleted"), ("scripts/mutcheck.py", "deleted"))
    ],
)
def test_a_docs_claim_over_a_code_change_is_refused(ci: Checkout, name, change):
    path = ci.repo / name
    if change == "edited":
        path.write_text(path.read_text() + "# 더\n")
    elif change == "executable":
        path.chmod(0o755)
    else:
        path.unlink()
    ci.commit()
    ci.say("docs")
    assert_refused(ci, ci.run(), "docs")


def test_a_docs_claim_over_documents_and_document_tests_holds(ci: Checkout):
    put(ci.repo / "docs/new.md", "x\n")
    put(ci.repo / "tests/test_docs_links.py", "x = 1\n")
    ci.commit()
    ci.say("docs")
    assert ci.run().steps == DOCS


@pytest.mark.parametrize(
    ("plan", "broken"),
    [
        ("reuse", "show *"),
        ("reuse", "merge-base *"),
        ("reuse", "rev-parse *{commit}*"),
        ("reuse", "rev-parse *{tree}*"),
        ("docs", "show *"),
        ("docs", "merge-base *"),
        ("docs", "rev-parse *{commit}*"),
        ("docs", "ls-tree *"),
    ],
)
def test_cq7_a_git_that_fails_one_question_runs_everything(ci: Checkout, plan, broken):
    """실패한 git 이 낸 빈 답 둘이 「같다」가 되면 안 된다."""
    ci.say(plan)
    pattern = broken.replace(" ", "\\ ").replace("{", "\\{").replace("}", "\\}")
    put(
        ci.bin / "git",
        f'#!/bin/bash\ncase "$*" in {pattern}) exit 128 ;; esac\nexec {shutil.which("git")} "$@"\n',
        executable=True,
    )
    assert_everything_ran(ci, ci.run())


def test_cq11_an_older_checkout_runs_serial_pytest_and_mutcheck_as_today(ci: Checkout):
    put(ci.repo / "pyproject.toml", "")
    put(ci.repo / "scripts/mutcheck.py", "")
    ci.say("full")
    serial = {PYTEST: PYTEST.replace(" -n 6", ""), MUTCHECK: MUTCHECK.removesuffix("-j 0")}
    result = ci.run()
    assert [s.rstrip() for s in result.steps_without_the_plan] == [
        serial.get(s, s).rstrip() for s in FULL
    ]
    assert result.posts == [PENDING, PASSED]


# ── reuse (CQ9) ───────────────────────────────────────────────────────


def test_cq9_reuse_runs_only_the_secret_scan_and_names_the_green_commit(ci: Checkout):
    ci.say("reuse", reason="PR head 와 파일이 같다")
    result = ci.run()
    assert result.steps == REUSE
    short = ci.green["reuse"][:8]
    said = ("success", f"same files as {short} · full {SINCE} · rcm job 77")
    assert result.posts == [PENDING, said]
    assert result.log[-3] == SECRETS  # 성공은 검사 뒤에 올리고 한 번 읽어 본다
    assert result.reads == 1
    assert result.plan_lines == ["== plan reuse · PR head 와 파일이 같다"]
    assert result.summaries == [f"SAME FILES AS {short}"]
    assert result.code == 0


# ── docs (CQ10 · CQ12) ────────────────────────────────────────────────


def test_cq10_docs_runs_the_named_steps_and_not_mutcheck(ci: Checkout):
    ci.say("docs")
    result = ci.run()
    assert result.steps == DOCS
    assert result.posts == [
        PENDING,
        ("success", f"documents only since {ci.green['docs'][:8]} · full {SINCE} · rcm job 77"),
    ]
    assert result.log[-3] == SECRETS
    assert result.reads == 1
    assert result.plan_lines == [f"== plan docs · {REASON}"]
    assert result.summaries == [f"DOCS ONLY GREEN {git(ci.repo, 'rev-parse', '--short', 'HEAD')}"]
    assert result.code == 0


def list_on_both_sides(ci: Checkout, content: bytes | None) -> None:
    """초록이던 커밋과 HEAD 에 같은 목록을 둔다 — 목록이 다르면 그것만으로 `full` 이다."""
    path = ci.repo / "tests/doc_readers.txt"
    path.unlink() if content is None else path.write_bytes(content)
    ci.commit()
    ci.green["docs"] = ci.sha
    put(ci.repo / "README.md", "three\n")
    ci.commit()


@pytest.mark.parametrize("text", [None, "", "\n\n", "# 주석만\n   # 또 주석\n"])
def test_cq12_a_missing_or_empty_list_of_document_tests_runs_everything(ci: Checkout, text):
    list_on_both_sides(ci, None if text is None else text.encode())
    ci.say("docs")
    result = ci.run()
    assert_everything_ran(ci, result)
    assert "tests/doc_readers.txt" in result.plan_lines[0]


@pytest.mark.parametrize(
    "line",
    [
        "tests/test_gone.py",
        "tests/test_gone.py::test_one",
        "tests/test_store.py::",
        "tests/test_store.py::test_one tests/test_gone.py",
        "tests/test_store.py::test_one[a b]",
        "tests/test_store.py::test_one\r",
        "tests/test_store.py:test_one",
        "tests/../tests/test_store.py::test_one",
        "tests/web/test_deep.py::test_one",
        "tests/test_link.py::test_one",
        "/tests/test_store.py",
        "::test_one",
        "-ktests/test_store.py",
        "--deselect=tests/test_store.py::test_one",
        "tests/test_folder.py",
        "tests/test_reads_readme.py tests/test_store.py",
        "tests/test_reads_readme.py\r",
        "tests/test_*.py",
        "tests",
        "README.md",
        "--collect-only",
        "$(touch PWNED)",
        "`touch PWNED`",
        "tests/x.py; touch PWNED",
    ],
)
def test_cq12_a_listed_test_that_is_not_there_is_red_and_never_a_green_docs_run(ci: Checkout, line):
    put(ci.repo / "tests/web/test_deep.py", "")
    put(ci.repo / "tests/test_folder.py/x", "")
    (ci.repo / "tests/test_link.py").symlink_to("test_store.py")
    # 마지막 줄에 줄바꿈이 없어도 읽는다
    list_on_both_sides(ci, f"tests/test_store.py\n{line}".encode())
    ci.say("docs")
    result = ci.run()
    assert result.code == 1
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]
    assert result.steps == DOCS[: DOCS.index(DOC_PYTEST)]
    assert "tests/doc_readers.txt" in result.output


NODES = [
    "tests/test_store.py::test_one",
    "tests/test_store.py::TestIt::test_two",
    "tests/test_store.py::test_three[ab]",
    "tests/test_store.py::test_four[$(touch",  # `#` 뒤는 주석이고 나머지는 글자일 뿐이다
    "tests/test_reads_readme.py",
]
DOC_FILES = ["tests/test_docs_links.py", "tests/test_docs_usage.py"]
SLOWEST = ["--durations=40", "--durations-min=2.0"]


def pytest_flags(result: Result) -> list[str]:
    (tmpdir,) = result.tmpdirs
    return ["-q", "-n", "6", *SLOWEST, "-o", f"cache_dir={tmpdir}/pytest-cache"]


def test_cq12_a_listed_node_reaches_pytest_as_one_argument(ci: Checkout):
    # `test_three[ab]` 는 셸에게 파일 이름 무늬다 — 맞는 파일이 있어도 펼치지 않는다
    put(ci.repo / "tests/test_store.py::test_threea", "")
    list_on_both_sides(ci, "".join(f"{node}  # 까닭\n" for node in NODES).encode())
    ci.say("docs")
    result = ci.run()
    assert result.pytest_argv == [*pytest_flags(result), *DOC_FILES, *NODES]
    assert result.summaries[0].startswith("DOCS ONLY GREEN ")
    assert result.code == 0


def test_cq12_a_node_that_is_gone_is_red_because_pytest_is(ci: Checkout):
    """파일은 있고 그 안의 시험이 없는 줄은 pytest 가 0 이 아닌 값으로 끝낸다."""
    node = "tests/test_store.py::test_gone"
    list_on_both_sides(ci, f"{node}\n".encode())
    ci.say("docs")
    line = " ".join([PYTEST, *DOC_FILES, node])
    result = ci.run(fail=line)
    assert result.steps[-1] == line
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]
    assert result.code == 1


def test_cq12_the_list_of_this_repository_is_accepted_line_by_line(ci: Checkout):
    """진짜 `tests/doc_readers.txt` 로 한 판 — 진짜 시험 파일들과 같은 이름의 빈 파일 위에서."""
    real = Path(__file__).resolve().parent
    names = sorted(f"tests/{path.name}" for path in real.glob("test_*.py"))
    for path in (ci.repo / "tests").glob("test_*.py"):
        path.unlink()
    for name in names:
        put(ci.repo / name, "")
    text = (real / "doc_readers.txt").read_text(encoding="utf-8")
    lines = [x for x in (raw.partition("#")[0].strip() for raw in text.splitlines()) if x]
    assert lines
    list_on_both_sides(ci, text.encode())
    ci.say("docs")
    result = ci.run()
    documents = [name for name in names if name.startswith("tests/test_docs_")]
    got = result.pytest_argv
    head = len(pytest_flags(result))
    assert got[:head] == pytest_flags(result)
    assert sorted(got[head : head + len(documents)]) == documents
    assert got[head + len(documents) :] == lines
    assert result.code == 0


# ── 빨간 단계 ─────────────────────────────────────────────────────────

STEP_NAMES = {
    PREPARE[0]: "venv",
    PREPARE[1]: "deps",
    PREPARE[2]: "deps",
    RUFF: "ruff",
    FORMAT: "format",
    PYTEST: "pytest",
    DOC_PYTEST: "pytest",
    NODE: "node",
    MUTCHECK: "mutcheck",
    WHEEL: "wheel",
    SMOKE: "smoke",
    SECRETS: "secrets",
}


@pytest.mark.parametrize(
    ("plan", "red"),
    [
        pytest.param(plan, red, id=f"{plan}-{i}-{STEP_NAMES[red]}")
        for plan, steps in (("reuse", REUSE), ("docs", DOCS), ("full", FULL))
        for i, red in enumerate(steps)
        if red != PLAN_CALL
    ],
)
def test_cq9_cq10_cq11_a_red_step_stops_the_run_and_posts_failure(ci: Checkout, plan, red):
    """계획마다 단계 하나씩을 빨갛게 — `reuse` 의 secrets 가 CQ9, `docs` 의 전부가 CQ10 이다."""
    ci.say(plan)
    steps = {"reuse": REUSE, "docs": DOCS, "full": [*PREPARE, PLAN_CALL, *FULL[3:]]}[plan]
    result = ci.run(fail=red)
    name = STEP_NAMES[red]
    assert result.code == 1
    assert result.steps == steps[: steps.index(red) + 1]  # 그 뒤로는 아무것도 안 돈다
    assert result.posts == [PENDING, ("failure", f"rcm job 77 failed at {name}")]
    assert result.summaries == [f"FAIL at {name}"]


# ── 이유 줄은 글자일 뿐이다 ────────────────────────────────────────────


@pytest.mark.parametrize(
    "reason",
    [
        "$(touch PWNED) `touch PWNED2` ${IFS}",
        '"; touch PWNED; echo "',
        "' && touch PWNED && '",
        "x | touch PWNED & > PWNED",
        "* ? [a-z] ~ \\n \\c %s %n",
        "-n plan=reuse",
        "::rcm::summary::ALL GREEN",
    ],
)
def test_a_reason_with_shell_characters_is_printed_and_nothing_else(ci: Checkout, reason):
    ci.say("docs", reason=reason)
    result = ci.run()
    assert result.steps == DOCS
    assert result.plan_lines == [f"== plan docs · {reason}"]
    assert len(result.summaries) == 1 and result.summaries[0].startswith("DOCS ONLY GREEN ")
    assert all(reason not in description for _, description in result.posts)


@pytest.mark.parametrize("plan", ["reuse", "docs"])
def test_a_korean_reason_is_read_without_a_utf8_locale(ci: Checkout, plan):
    """launchd 아래의 잡에는 LANG 이 없을 수 있다 — 한글 이유를 못 읽으면 늘 full 이 된다."""
    ci.say(plan)
    ci.env |= {"LANG": "", "LC_ALL": "C"}
    result = ci.run()
    assert result.steps == (REUSE if plan == "reuse" else DOCS)
    assert result.plan_lines == [f"== plan {plan} · {REASON}"]


# ── gh · 토큰 · 임시 폴더 ───────────────────────────────────────────────


@pytest.mark.parametrize("plan", ["reuse", "docs", "full"])
@pytest.mark.parametrize("gh", ["post-fails", "no-token", "empty-token"])
@pytest.mark.parametrize("red", [False, True])
def test_a_gh_that_cannot_post_does_not_change_the_exit_code(ci: Checkout, plan, gh, red):
    ci.say(plan)
    result = ci.run(gh=gh, fail=SECRETS if red else "")
    assert result.code == (1 if red else 0)
    assert result.steps[-1] == SECRETS
    last = "failure" if red else "success"
    if gh == "post-fails":
        again = 3 if plan != "full" and not red else 0  # 짧은 판의 성공만 다시 올려 본다
        assert [state for state, _ in result.posts] == ["pending", last, *[last] * again]
        assert f"rcm-ci: 상태 올리기 실패({last})" in result.output
    else:
        # 빈 토큰으로 올리면 gh 가 다른 로그인으로 올린다 — 올리지 않는다
        assert result.posts == [] and result.reads == 0
        # 그 토큰 없이는 어느 조상이 초록인지도 묻지 않는다
        assert PLAN_CALL not in result.steps
        assert result.steps == FULL
        assert "monocsp" in result.plan_lines[0]
        assert result.output.count("rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다") == 2


def test_the_plan_tool_reads_github_with_the_token_the_script_posts_with(ci: Checkout):
    """`gh` 대역은 그 토큰이 없는 읽기를 거절한다 — 지금 켜진 로그인에 기대면 full 이 된다."""
    ci.say("docs")
    ci.env["GH_TOKEN"] = ""
    result = ci.run()
    assert result.steps == DOCS
    assert (ci.repo.parent / "calls.token").read_text("utf-8").splitlines() == [PLAN_CALL]


def test_a_token_that_is_gone_after_the_success_ends_the_run_green(ci: Checkout):
    ci.say("reuse")
    result = ci.run(gh="token-gone-after-success")
    assert [state for state, _ in result.posts] == ["pending", "success"]
    assert result.reads == 0 and result.code == 0


# ── tools/ci_plan.py 와의 약속 ──────────────────────────────────────────


def load_tool():
    spec = importlib.util.spec_from_file_location("ci_plan_for_the_script", REAL_TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("plan", ["reuse", "docs", "full"])
def test_the_tool_reads_what_the_script_really_posted(ci: Checkout, plan):
    """스크립트가 올린 상태를 도구의 기본값(context · 올린 사람)과 판정에 그대로 넣는다. 어느 한쪽의
    글자가 달라지면 도구가 그 초록을 못 알아보고 늘 full 이 된다."""
    ci.say(plan)
    result = ci.run()
    tool = load_tool()
    args = tool.parse([])
    posted = datetime.fromisoformat(result.statuses[-1]["created_at"])
    verdict = tool.verdict(
        result.statuses,
        context=args.context,
        creator=args.creator,
        now=posted + timedelta(minutes=1),
        max_age_days=args.max_age_days,
    )
    assert verdict.since == (posted if plan == "full" else datetime.fromisoformat(SINCE)), verdict


@pytest.mark.parametrize("plan", ["reuse", "docs"])
def test_the_script_accepts_what_the_real_tool_prints(ci: Checkout, plan):
    """진짜 도구를 `origin/dev` 에 두고 한 판 — 조상에 전체 실행의 초록 하나가 있다."""
    shutil.copyfile(REAL_TOOL, ci.repo / "tools/ci_plan.py")
    ci.commit()
    green = ci.sha
    git(ci.repo, "update-ref", "refs/remotes/origin/dev", "HEAD")
    if plan == "docs":
        put(ci.repo / "README.md", "three\n")
    ci.commit()
    ran = (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    status = {"id": 1, "created_at": ran, "state": "success", "context": "rcm/ci"}
    ci.others[green] = [
        status | {"description": "rcm job 5 passed", "creator": {"login": "monocsp"}}
    ]
    result = ci.run()
    assert result.steps == (REUSE if plan == "reuse" else DOCS), result.plan_lines
    words = "same files as" if plan == "reuse" else "documents only since"
    assert result.posts == [PENDING, ("success", f"{words} {green[:8]} · full {ran} · rcm job 77")]


# ── 성공 위에 늦게 올라온 감시의 pending ─────────────────────────────────


@pytest.mark.parametrize("plan", ["reuse", "docs"])
@pytest.mark.parametrize(
    ("between", "again", "reads"),
    [
        pytest.param([], 0, 1, id="nobody came between"),
        pytest.param([[("pending", "running · #77")]], 1, 2, id="running"),
        pytest.param([[("pending", "queued · #77 · position 1")]], 1, 2, id="queued"),
        pytest.param([[("pending", "queued · retrying submit (1/3)")]], 1, 2, id="no number yet"),
        pytest.param(
            [[("pending", "queued · #77")], [("pending", "running · #77")]], 2, 3, id="one by one"
        ),
        pytest.param([[("pending", "running · #77")]] * 9, 3, 3, id="three times at most"),
        pytest.param([[("pending", "running · #77", "other/ci")]], 0, 1, id="another context"),
        pytest.param(["fails", "garbage", "fails"], 0, 3, id="unreadable"),
        pytest.param(["garbage", [("pending", "running · #77")]], 1, 3, id="unreadable at first"),
    ],
)
def test_a_late_pending_of_the_watcher_is_covered_by_the_success_again(
    ci: Checkout, plan, between, again, reads
):
    ci.say(plan)
    ci.between = between
    result = ci.run()
    assert result.code == 0
    assert result.steps == (REUSE if plan == "reuse" else DOCS)
    pending, *rest = result.posts
    assert pending == PENDING
    assert rest[0][0] == "success" and rest == [rest[0]] * (1 + again)
    assert result.reads == reads


@pytest.mark.parametrize(
    "status",
    [
        ("failure", "rcm job 78 failed at pytest"),
        ("error", "unavailable · rcm is not answering"),
        ("success", "rcm job 78 passed"),
        ("pending", "rcm job 78 running"),
        ("pending", "running · #78"),
        ("pending", "queued · #770"),
        ("pending", "taken-over · GitHub runs it"),
    ],
)
def test_what_another_run_says_about_the_commit_is_never_covered(ci: Checkout, status):
    """같은 커밋을 `full` 로 다시 돌린 잡이 실패했으면 짧은 판의 성공이 그 위를 덮으면 안 된다."""
    ci.say("reuse")
    ci.between = [[status]]
    result = ci.run()
    assert [state for state, _ in result.posts] == ["pending", "success"]
    assert result.code == 0


def test_a_success_that_got_lost_is_posted_again(ci: Checkout):
    ci.say("reuse")
    result = ci.run(gh="first-success-lost")
    assert [state for state, _ in result.posts] == ["pending", "success", "success"]
    assert result.code == 0


def test_a_red_short_run_is_not_settled(ci: Checkout):
    ci.say("reuse")
    ci.between = [[("pending", "running · #77")]]
    result = ci.run(fail=SECRETS)
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at secrets")]
    assert result.reads == 0 and result.code == 1


def test_a_cancelled_job_removes_its_temp_folder_and_posts_no_verdict(ci: Checkout):
    """SIGTERM 을 받은 판. 임시 폴더는 다른 모든 시험처럼 `Checkout.run` 이 본다."""
    ci.say("docs")
    result = ci.run(term=DOC_PYTEST)
    assert result.code != 0
    assert result.steps[-1] == DOC_PYTEST
    assert result.posts == [PENDING]


@pytest.mark.parametrize("cargo", [True, False])
@pytest.mark.parametrize("plan", ["docs", "full"])
def test_rust_is_required_even_where_cargo_is_gone(ci: Checkout, plan, cargo):
    """cargo 가 사라진 머신에서 Rust 시험이 건너뛰고 초록이 되면 안 된다. 이 값이 있을 때 cargo 가
    없으면 수집 오류라는 것은 `tests/test_rust_build_m5u.py` 가 본다."""
    ci.say(plan)
    if cargo:
        put(ci.repo.parent / "home/.cargo/bin/cargo", "#!/bin/bash\n", executable=True)
    ci.env["RCM_REQUIRE_RUST"] = "0"
    result = ci.run()
    assert result.rust[DOC_PYTEST if plan == "docs" else PYTEST] == "1"
    assert plan == "docs" or result.rust[MUTCHECK] == "1"


def test_the_script_keeps_the_build_machines_interpreters_as_defaults():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "${RCM_CI_PYTHON:-/opt/homebrew/bin/python3.11}" in text
    assert "${RCM_CI_SMOKE_PYTHON:-/opt/homebrew/bin/python3.14}" in text
    assert '"${RCM_CI_SETTLE_SECONDS:-5}"' in text
    assert os.access(SCRIPT, os.X_OK)


# ── dev 를 스스로 받는다 (M7 PR1b · 결정 543 · PK83 · PK84) ──────────────────

DEV_REF = "refs/remotes/origin/dev"
DEV_REFSPEC = f"+refs/heads/dev:{DEV_REF}"


def publish_dev(ci: Checkout, sha: str) -> Path:
    """공개 저장소의 대역 — `dev` 가 `sha` 인 빈 저장소. 스크립트가 이 주소를 받는다."""
    public = ci.repo.parent / "public.git"
    git(ci.repo.parent, "init", "-q", "--bare", str(public))
    git(ci.repo, "push", "-q", str(public), f"{sha}:refs/heads/dev")
    ci.env["RCM_CI_DEV_URL"] = str(public)
    return public


def fake_git(ci: Checkout, on_fetch: str) -> None:
    """`fetch` 만 대역이다(`on_fetch` 는 bash 한 덩이). 나머지는 진짜 git."""
    put(
        ci.bin / "git",
        f'#!/bin/bash\ncase "$*" in *" fetch "*) {on_fetch} ;; esac\n'
        f'exec {shutil.which("git")} "$@"\n',
        executable=True,
    )


def gone(pid: int) -> bool:
    """죽은 프로세스를 init 이 거두기까지 잠깐 걸린다 — 시각이 아니라 횟수로 센다."""
    for _ in range(500):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.01)
    return False


@pytest.mark.parametrize("mirror", ["missing", "stale"])
def test_pk83_a_dev_the_mirror_lacks_or_has_old_is_fetched_before_the_plan_is_asked(
    ci: Checkout, mirror
):
    """PK83: 미러에 `dev` 가 없거나 옛것이고 저장소의 `dev` 는 받을 수 있다 → 계획이 `docs` 다."""
    ci.say("docs")
    if mirror == "missing":
        git(ci.repo, "update-ref", "-d", DEV_REF)
    else:
        git(ci.repo, "update-ref", DEV_REF, f"{DEV_REF}~1")  # 도구가 아직 없던 커밋
    publish_dev(ci, ci.green["docs"])
    result = ci.run()
    assert result.steps == DOCS
    assert result.plan_lines == [f"== plan docs · {REASON}"]
    assert git(ci.repo, "rev-parse", DEV_REF) == ci.green["docs"]
    assert result.posts[0] == PENDING and result.posts[-1][0] == "success"
    assert result.code == 0


def test_pk83_the_fetch_asks_the_public_url_for_dev_only_and_never_prompts(ci: Checkout):
    """PK83: 물을 주소 · 받는 ref · 묻는 창 막기. 주소를 안 정하면 공개 저장소다."""
    ci.say("full")
    ci.env["RCM_CI_DEV_URL"] = ""
    fake_git(ci, 'printf "%s|%s\\n" "$GIT_TERMINAL_PROMPT" "$*" >> "$STUB_LOG.fetch"; exit 128')
    result = ci.run()
    asked = ci.repo.parent / "calls.fetch"
    assert asked.exists(), "the script never ran git fetch"
    (line,) = asked.read_text("utf-8").splitlines()
    prompt, _, argv = line.partition("|")
    assert prompt == "0"
    words = argv.split()
    assert "https://github.com/monocsp/remote_ci_monitor.git" in words
    assert words[-1] == DEV_REFSPEC
    # 저장된 자격 증명은 아예 쓰지 않는다 — 빈 값이 앞의 도우미를 모두 지운다
    assert ["-c", "credential.helper="] == words[words.index("credential.helper=") - 1 :][:2]
    assert_everything_ran(ci, result)


def test_pk83_a_person_who_asks_for_everything_does_not_fetch(ci: Checkout):
    """PK83: 사람이 전부 돌리라고 했으면 계획을 안 묻는다 — 받을 까닭도 없다."""
    ci.env["RCM_CI_PLAN"] = "full"
    fake_git(ci, 'echo asked >> "$STUB_LOG.fetch"; exit 128')
    assert_everything_ran(ci, ci.run())
    assert not (ci.repo.parent / "calls.fetch").exists()


@pytest.mark.parametrize("mirror", ["missing", "present"])
@pytest.mark.parametrize("how", ["fails", "garbage address"])
def test_pk84_a_fetch_that_fails_does_not_stop_the_job(ci: Checkout, mirror, how):
    """PK84: 받기가 실패해도 잡은 멈추지 않는다 — 미러가 없으면 `full`, 있으면 그것으로."""
    ci.say("docs")
    if mirror == "missing":
        git(ci.repo, "update-ref", "-d", DEV_REF)
    if how == "fails":
        fake_git(ci, "echo 'fatal: unable to access' >&2; exit 128")
    result = ci.run()  # 주소는 없는 경로(기본)
    if mirror == "missing":
        assert PLAN_CALL not in result.steps
        assert_everything_ran(ci, result)
    else:
        assert result.steps == DOCS
        assert result.code == 0


@pytest.mark.parametrize("stubborn", [False, True])
def test_pk84_a_fetch_that_does_not_finish_is_killed_and_the_plan_is_full(ci: Checkout, stubborn):
    """PK84: 시한 안에 안 끝난다 → 죽이고 `full`. 잠든 git 과 그 자식은 남지 않는다.

    스크립트의 1초 눈금은 `sleep` 대역이 대신한다: 대역 git 이 자식을 띄웠다고 알린 뒤에야 눈금이
    지나간다. 시계를 손으로 미는 셈이라 부하와 상관없이 같은 순서다."""
    ci.say("reuse")
    git(ci.repo, "update-ref", "-d", DEV_REF)
    ci.env |= {"RCM_CI_DEV_FETCH_TICKS": "2", "RCM_CI_DEV_FETCH_TICK": "1"}
    put(
        ci.bin / "sleep",
        '#!/bin/bash\nfor _ in $(seq 1 1000); do [ -e "$STUB_LOG.child" ] && exit 0; '
        "/bin/sleep 0.01; done\n",
        executable=True,
    )
    ignore = "trap '' TERM; " if stubborn else ""
    fake_git(
        ci,
        f'{ignore}echo $$ > "$STUB_LOG.pid"; /bin/sleep 300 & echo $! > "$STUB_LOG.child"; wait',
    )
    result = ci.run()
    assert PLAN_CALL not in result.steps
    assert_everything_ran(ci, result)
    for name in ("pid", "child"):
        started = ci.repo.parent / f"calls.{name}"
        assert started.exists(), "the script never ran git fetch"
        pid = int(started.read_text().strip())
        try:
            assert gone(pid), f"{name} {pid} is still there"
        finally:  # 빨개진 시험이 5분짜리 잠을 남기지 않게
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_pk84_a_fetch_that_finishes_in_time_is_not_cut_off(ci: Checkout):
    """시한은 기다리는 상한이다 — 끝나는 받기는 죽이지 않고 그 결과를 쓴다."""
    ci.say("docs")
    git(ci.repo, "update-ref", "-d", DEV_REF)
    publish_dev(ci, ci.green["docs"])
    ci.env |= {"RCM_CI_DEV_FETCH_TICKS": "600", "RCM_CI_DEV_FETCH_TICK": "0.1"}
    assert ci.run().steps == DOCS


def test_pk83_the_script_keeps_the_public_address_and_the_sixty_second_limit_as_defaults():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "${RCM_CI_DEV_URL:-https://github.com/$REPO_SLUG.git}" in text
    assert '"${RCM_CI_DEV_FETCH_TICKS:-60}"' in text
    assert '"${RCM_CI_DEV_FETCH_TICK:-1}"' in text
    assert "timeout " not in text  # F71: 옛 macOS 에는 없는 명령이다


# ── M7 PR3: 시운전은 커밋 상태를 올리지 않는다(결정 530, 「바깥에 남기지 않는다」의 2) ──────────


@pytest.mark.parametrize("plan", ["full", "docs", "reuse"])
def test_pk112_a_trial_run_posts_no_commit_status_and_says_so(ci: Checkout, plan):
    """PK112 — `RCM_TRIAL=1` 로 `rcm-ci.sh` 를 돌린다(가짜 `gh` · 가짜 `rcm`). 가짜 `gh` 의 상태
    올리기가
    0번이고 한 줄을 남긴다. 계획이 무엇이든(전부 · 문서만 · 같은 파일) 같다."""
    ci.say(plan)
    ci.env["RCM_TRIAL"] = "1"
    result = ci.run()
    assert result.code == 0
    assert result.posts == [], "a trial run must never post a commit status"
    assert result.statuses == []
    said = [x for x in result.output.split("\n") if "RCM_TRIAL=1" in x]
    assert said, "the script must leave one line that says why nothing was posted"
    assert TOKEN not in result.output


def test_pk112_the_same_commit_without_rcm_trial_posts_pending_and_success(ci: Checkout):
    """PK112(뒤) — 같은 커밋을 `RCM_TRIAL` 없이 돌리면 오늘처럼 `pending` · `success` 를 올린다.
    값이
    `1` 이 아니면 시운전이 아니다."""
    ci.say("full")
    result = ci.run()
    assert_everything_ran(ci, result)
    for value in ("", "0", "no"):
        ci.say("full")
        ci.env["RCM_TRIAL"] = value
        again = ci.run()
        assert again.posts == [PENDING, PASSED], value


def test_pk112_a_failing_trial_run_still_fails_but_posts_no_failure_status(ci: Checkout):
    """시운전이 빨갛게 끝나도 종료 코드는 그대로 1 이고(견줄 결과다) 실패 상태를 올리지 않는다."""
    ci.say("full")
    ci.env["RCM_TRIAL"] = "1"
    result = ci.run(fail=SMOKE)
    assert result.code == 1
    assert result.posts == []


# ── 변이 시험을 rcm/ci 에서 뗐다(2026-12-10 오너 결정) ─────────────────────────


def changed_mutcheck(ci: Checkout) -> str:
    """기본(changed) 판의 mutcheck 줄 — origin/dev 와의 merge base 이후 바뀐 파일에 걸린 것만."""
    base = git(ci.repo, "merge-base", "refs/remotes/origin/dev", "HEAD")
    return f"{MUTCHECK} --changed-since {base}"


def test_mutcheck_runs_only_the_changed_files_by_default(ci: Checkout):
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_CI_PLAN"] = "full"
    result = ci.run()
    assert result.code == 0, result.output
    assert MUTCHECK not in result.steps
    want = [changed_mutcheck(ci) if s == MUTCHECK else s for s in FULL]
    assert result.steps_without_the_plan == want
    assert {s["context"] for s in result.statuses} == {"rcm/ci"}
    assert result.statuses[-1]["state"] == "success"


def test_the_changed_mutcheck_also_runs_in_an_asked_full_plan(ci: Checkout):
    del ci.env["RCM_CI_MUTCHECK"]
    ci.say("full")
    result = ci.run()
    assert result.code == 0, result.output
    assert changed_mutcheck(ci) in result.steps


@pytest.mark.parametrize("plan", ["docs", "reuse"])
def test_the_changed_mutcheck_stays_out_of_short_plans(ci: Checkout, plan):
    del ci.env["RCM_CI_MUTCHECK"]
    ci.say(plan)
    result = ci.run()
    assert result.code == 0, result.output
    assert not [s for s in result.steps if "mutcheck" in s]


def test_without_a_merge_base_the_changed_mode_runs_every_mutant(ci: Checkout):
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_CI_PLAN"] = "full"
    git(ci.repo, "update-ref", "-d", "refs/remotes/origin/dev")
    result = ci.run()
    assert result.code == 0, result.output
    assert MUTCHECK in result.steps
    assert "merge base" in result.output


def test_a_red_changed_mutcheck_fails_rcm_ci(ci: Checkout):
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_CI_PLAN"] = "full"
    result = ci.run(fail=changed_mutcheck(ci))
    assert result.code == 1
    assert result.statuses[-1]["state"] == "failure"


def test_mutcheck_off_leaves_it_out(ci: Checkout):
    ci.env["RCM_CI_MUTCHECK"] = "off"
    ci.env["RCM_CI_PLAN"] = "full"
    result = ci.run()
    assert result.code == 0, result.output
    assert not [s for s in result.steps if "mutcheck" in s]
    assert result.steps_without_the_plan == [s for s in FULL if s != MUTCHECK]


@pytest.mark.parametrize("value", ["", "OFF", "all", "$(touch PWNED)"])
def test_an_unknown_mutcheck_value_means_changed(ci: Checkout, value):
    ci.env["RCM_CI_MUTCHECK"] = value
    ci.env["RCM_CI_PLAN"] = "full"
    result = ci.run()
    assert result.code == 0, result.output
    assert changed_mutcheck(ci) in result.steps
    assert MUTCHECK not in result.steps
    assert not (ci.repo / "PWNED").exists()


def test_the_preset_input_mutcheck_on_puts_it_back(ci: Checkout):
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_INPUT_MUTCHECK"] = "on"
    ci.env["RCM_CI_PLAN"] = "full"
    result = ci.run()
    assert result.code == 0, result.output
    assert MUTCHECK in result.steps


def test_mutcheck_only_runs_it_alone_and_posts_its_own_context(ci: Checkout):
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_INPUT_MUTCHECK"] = "only"
    result = ci.run()
    assert result.code == 0, result.output
    assert result.steps == [*PREPARE, MUTCHECK]
    assert {s["context"] for s in result.statuses} == {"rcm/mutcheck"}
    assert result.statuses[-1]["state"] == "success"


def test_a_red_mutcheck_only_run_never_touches_rcm_ci(ci: Checkout):
    del ci.env["RCM_CI_MUTCHECK"]
    ci.env["RCM_INPUT_MUTCHECK"] = "only"
    result = ci.run(fail=MUTCHECK)
    assert result.code == 1
    assert {s["context"] for s in result.statuses} == {"rcm/mutcheck"}
    assert result.statuses[-1]["state"] == "failure"


# ── Rust 시험은 Rust 가 바뀐 판에서만 (2026-12-15 오너 결정: CI 가 너무 많다) ─────────────

#: dev 끝의 초록이 기댄 전체 실행의 시각 — 건너뛴 상태가 물려받는 시계다(7일 안)
DEV_RAN = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
RUST_SKIPPED = (
    "success",
    f"rcm job 77 passed · rust skipped: no rust change · rust last {DEV_RAN}",
)
CODE_CHANGED = "0123abcd 뒤로 코드가 바뀌었다: src/x.py"


def dev_status(description: str = "rcm job 5 passed", state: str = "success", **extra) -> dict:
    return {
        "id": 1,
        "created_at": DEV_RAN,
        "state": state,
        "context": "rcm/ci",
        "description": description,
        "creator": {"login": "monocsp"},
        **extra,
    }


def rust_auto(ci: Checkout, reason: str = CODE_CHANGED, dev: list | None = None) -> None:
    """Rust 를 줄이는 판 — 도구가 「코드가 바뀌었다」인 full 이라 했고 전부를 요구한 사람이 없으며
    dev 끝에는 하루 전에 Rust 까지 돈 전체 실행의 초록이 있다."""
    del ci.env["RCM_CI_RUST"]
    ci.say("full", reason=reason)
    ci.dev_statuses = [dev_status()] if dev is None else dev


def test_rust_tests_are_skipped_when_the_diff_touches_nothing_rust_related(ci: Checkout):
    """origin/dev 와의 merge base 이후 바뀐 것은 README.md 뿐이다."""
    rust_auto(ci)
    result = ci.run()
    assert result.code == 0, result.output
    # 단계는 그대로이고, pytest 만 「Rust 는 건너뛴다」를 환경으로 받는다
    assert result.steps_without_the_plan == FULL
    assert result.skip[PYTEST] == "1"
    # cargo 가 사라진 머신이 초록이 되지 못하게 하는 장치는 그대로 켜져 있다
    assert result.rust[PYTEST] == "1"
    # 변이 시험은 건너뛴 시험에 기대 죽이는 변이를 놓치면 안 되므로 Rust 를 건너뛰지 않는다
    assert result.skip[MUTCHECK] == ""
    assert result.posts == [PENDING, RUST_SKIPPED]
    assert "rust skipped" in result.output and "README.md" not in result.output
    short = git(ci.repo, "rev-parse", "--short", "HEAD")
    assert result.summaries == [f"ALL GREEN {short} · rust skipped"]


RUST_RELATED = [
    "rust/rcmw/src/lib.rs",
    "rust/Cargo.lock",
    "rust/rust-toolchain.toml",
    "tests/vectors/worker/host.json",
    "tests/vectors/pairing/pairing.json",
    "tests/golden/worker/disk/a.json",
    "tests/rust_tool.py",
    "tests/rust_pending.txt",
    "tests/conftest.py",
    "tests/pair_vectors.py",
    "tests/test_rust_new_thing.py",
    "tests/test_e2e_rust_new_thing.py",
    "tests/test_e2e_worker_impl_m5u.py",
    "tests/test_e2e_tree_cache_m11.py",
    "tests/test_mutcheck_cargo_slots.py",
    "tests/test_worker_owner_m13.py",
    "tests/test_worker_pair_golden_m13.py",
    # src/ 는 어느 파일이든 — Rust 종단 시험이 진짜 서버를 띄워 rcmw 를 붙인다
    "src/remote_ci_monitor/server.py",
    "src/remote_ci_monitor/store.py",
    "src/remote_ci_monitor/follow.py",
    "src/remote_ci_monitor/worker_binaries.py",
    "src/remote_ci_monitor/runner.py",
    "src/remote_ci_monitor/web/app.js",
    "src/new_package/x.py",
]


@pytest.mark.parametrize("path", RUST_RELATED)
def test_rust_tests_run_when_a_file_they_depend_on_changed(ci: Checkout, path):
    rust_auto(ci)
    put(ci.repo / path, "changed\n")
    ci.commit()
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}
    assert result.posts == [PENDING, PASSED]
    assert "rust skipped" not in result.output
    assert "rust runs" in result.output


@pytest.mark.parametrize(
    "path",
    [
        "tests/test_store.py",
        "tools/other.py",
        "scripts/mutcheck.py",
        "docs/usage.md",
        "pyproject.toml",
        "문서/메모 rust 노트.txt",
        "notes/rust/readme.txt",
    ],
)
def test_rust_tests_stay_skipped_for_files_they_do_not_depend_on(ci: Checkout, path):
    rust_auto(ci)
    # pyproject.toml 은 병렬 pytest 를 고르는 글을 들고 있어야 같은 줄이 남는다
    put(ci.repo / path, 'dev = ["pytest-xdist>=3.6"]\n# changed\n')
    ci.commit()
    result = ci.run()
    assert result.code == 0, result.output
    assert result.skip[PYTEST] == "1"
    assert result.posts == [PENDING, RUST_SKIPPED]


def test_a_rust_file_that_was_renamed_away_still_counts(ci: Checkout):
    """이름 바꾸기를 찾으면 새 이름만 보인다 — 옛 이름이 rust/ 였다는 것을 놓치면 안 된다."""
    rust_auto(ci)
    git(ci.repo, "update-ref", "refs/remotes/origin/dev", "HEAD")
    git(ci.repo, "mv", "rust/Cargo.toml", "elsewhere.toml")
    ci.commit()
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}


def test_without_origin_dev_the_rust_tests_run(ci: Checkout):
    rust_auto(ci)
    git(ci.repo, "update-ref", "-d", "refs/remotes/origin/dev")
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}
    assert result.posts == [PENDING, PASSED]
    assert "rust runs" in result.output


@pytest.mark.parametrize("broken", ["merge-base *", "diff-tree *"])
def test_a_git_that_cannot_say_what_changed_runs_the_rust_tests(ci: Checkout, broken):
    rust_auto(ci)
    pattern = broken.replace(" ", "\\ ")
    put(
        ci.bin / "git",
        f'#!/bin/bash\ncase "$*" in {pattern}) exit 128 ;; esac\nexec {shutil.which("git")} "$@"\n',
        executable=True,
    )
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}
    assert result.posts == [PENDING, PASSED]


def test_an_empty_diff_is_not_proof_that_nothing_rust_changed(ci: Checkout):
    """merge base 는 있는데 바뀐 파일이 하나도 안 읽히면 모르는 것이다."""
    rust_auto(ci)
    git(ci.repo, "update-ref", "refs/remotes/origin/dev", "HEAD")
    ci.commit()  # 빈 커밋
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}


def test_a_commit_on_dev_itself_runs_the_rust_tests(ci: Checkout):
    """dev 에 들어간 커밋 — 그 커밋이 Rust 를 바꿔 들어왔는지는 merge base 로 알 수 없다."""
    rust_auto(ci)
    git(ci.repo, "update-ref", "refs/remotes/origin/dev", "HEAD")
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}
    assert "rust runs" in result.output


@pytest.mark.parametrize("name", ["RCM_CI_PLAN", "RCM_INPUT_PLAN"])
def test_a_person_who_asks_for_everything_gets_the_rust_tests(ci: Checkout, name):
    rust_auto(ci)
    ci.env[name] = "full"
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}
    assert result.posts == [PENDING, PASSED]


@pytest.mark.parametrize("value", ["on", "ON", "$(touch PWNED)", ""])
def test_rust_on_means_run_and_anything_else_means_auto(ci: Checkout, value):
    rust_auto(ci)
    ci.env["RCM_CI_RUST"] = value
    result = ci.run()
    assert result.code == 0, result.output
    assert not (ci.repo / "PWNED").exists()
    if value == "on":
        assert set(result.skip.values()) == {""}
    else:
        assert result.skip[PYTEST] == "1"


@pytest.mark.parametrize("plan", ["docs", "reuse"])
def test_short_plans_never_ask_for_the_rust_skip(ci: Checkout, plan):
    del ci.env["RCM_CI_RUST"]
    ci.say(plan)
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}
    assert "rust skipped" not in result.output and "rust runs" not in result.output


def test_a_skip_in_the_environment_does_not_leak_into_a_run_that_needs_rust(ci: Checkout):
    """잡 환경이 가진 값에 기대지 않는다 — 스크립트가 켜거나 지운다."""
    rust_auto(ci)
    put(ci.repo / "rust/rcmw/src/lib.rs", "changed\n")
    ci.commit()
    ci.env["RCM_SKIP_RUST"] = "1"
    result = ci.run()
    assert set(result.skip.values()) == {""}


def test_a_skipped_run_that_fails_still_posts_a_failure(ci: Checkout):
    rust_auto(ci)
    result = ci.run(fail=NODE)
    assert result.code == 1
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at node")]


def ago(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.mark.parametrize(
    "reason",
    [
        "비교할 조상이 없다",
        "파일이 같거나 문서만 다른 조상 가운데 초록이 없다: 0123abcd 전체 실행이 8.0일 전",
        "파일이 같거나 문서만 다른 조상 가운데 초록이 없다: 0123abcd 상태 없음",
        "모름: GitHub 이 답하지 않는다",
        "origin/dev 에서 tools/ci_plan.py 를 꺼내지 못했다",
        "계획 도구가 실패했다",
        "0123abcd 뒤로 코드가 바뀌었다",  # 도구의 말투가 아니다(콜론 없음)
        "코드가 바뀌었다: src/x.py",  # 조상이 없다
    ],
)
def test_a_full_plan_for_any_other_reason_than_changed_code_runs_the_rust_tests(
    ci: Checkout, reason
):
    """초록 조상이 만료됐거나 없거나 도구가 모른다고 한 full 은 Rust 시험까지 돈다."""
    rust_auto(ci, reason)
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}
    assert result.posts == [PENDING, PASSED]
    assert "rust runs" in result.output


OLD = ago(8)  # 값으로만 쓴다(시험 이름은 위의 문장 열쇠라 시각이 이름에 들지 않는다)
DEV_UNSURE = {
    "no status at all": [],
    "queued": [dev_status("queued · #5 · position 1", "pending")],
    "failed": [dev_status(state="failure")],
    "the watcher's text": [dev_status("passed · #5")],
    "somebody else posted it": [dev_status(creator={"login": "kim"})],
    "a full run eight days ago": [dev_status(created_at=OLD)],
    "skipped without a clock": [dev_status("rcm job 5 passed · rust skipped: no rust change")],
    "skipped with a clock eight days ago": [
        dev_status(f"rcm job 5 passed · rust skipped: no rust change · rust last {OLD}")
    ],
    "a skipped run of eight days ago": [
        dev_status(f"same files as 0123abcd · full {OLD} · rcm job 5")
    ],
}


@pytest.mark.parametrize("case", DEV_UNSURE)
def test_without_a_rust_run_on_dev_in_the_last_seven_days_the_rust_tests_run(ci: Checkout, case):
    """건너뛴 상태가 시계를 새로 세면 Rust 가 영영 안 돈다. dev 끝의 시계가 늙으면 돈다."""
    rust_auto(ci, dev=DEV_UNSURE[case])
    result = ci.run()
    assert result.code == 0, result.output
    assert set(result.skip.values()) == {""}
    assert result.posts == [PENDING, PASSED]
    assert "rust runs" in result.output


@pytest.mark.parametrize(
    "shape",
    [
        "rcm job 5 passed · rust skipped: no rust change · rust last {t}",
        "same files as 0123abcd · full {t} · rcm job 5",
        "documents only since 0123abcd · full {t} · rcm job 5 · reran 1 flaky: test_a",
    ],
    ids=["rust-skipped", "same-files", "documents-only-flaky"],
)
def test_a_skipped_run_passes_on_the_clock_of_the_last_rust_run_and_does_not_restart_it(
    ci: Checkout, shape
):
    # 시각은 시험 안에서 채운다 — 수집 때 시계를 읽으면 워커마다 이름이 달라
    # xdist 가 「수집한 시험이 다르다」 며 멈춘다
    three = ago(3)
    rust_auto(ci, dev=[dev_status(shape.format(t=three))])
    result = ci.run()
    assert result.code == 0, result.output
    assert result.skip[PYTEST] == "1"
    said = f"rcm job 77 passed · rust skipped: no rust change · rust last {three}"
    assert result.posts == [PENDING, ("success", said)]


def test_the_reason_the_script_waits_for_is_what_the_real_tool_says():
    """스크립트는 계획 도구의 「뒤로 코드가 바뀌었다」 말투를 알아본다. 말이 바뀌면 빨개진다."""
    import re

    spec = importlib.util.spec_from_file_location("real_ci_plan", REAL_TOOL)
    tool = importlib.util.module_from_spec(spec)
    sys.modules["real_ci_plan"] = tool
    spec.loader.exec_module(tool)
    try:
        candidate = tool.Candidate("a" * 40, "code", 2, (b"src/x.py", b"src/y.py"))
        plan = tool.decide([candidate], lambda sha: tool.Verdict(None, "상태 없음"))
    finally:
        del sys.modules["real_ci_plan"]
    assert plan.plan == "full"
    pattern = re.search(r"^CODE_CHANGED_RE='([^']+)'", SCRIPT.read_text("utf-8"), re.M).group(1)
    assert re.match(pattern, plan.reason), plan.reason


def test_the_rust_paths_cover_what_the_rust_tests_read():
    """Rust 쪽이 기대는 파일이 목록에 없으면 그 파일만 고친 PR 이 Rust 시험 없이 초록이 된다.

    목록은 스크립트의 `RUST_PATHS` 한 곳에 있다. 여기서는 레포를 읽어 모자라지 않은지 본다."""
    import fnmatch
    import re

    root = SCRIPT.parent.parent.parent
    block = re.search(r"^RUST_PATHS=\(\n(.*?)^\)", SCRIPT.read_text("utf-8"), re.S | re.M)
    assert block, "RUST_PATHS=( … ) 가 스크립트에 없다"
    patterns = re.findall(r"^\s*'([^']+)'", block.group(1), re.M)
    assert patterns

    def covered(path: str) -> bool:
        return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)

    missing: list[str] = []
    # 1. rust_tool 을 들여오는 시험 파일과 그 도우미
    for test in sorted((root / "tests").glob("*.py")):
        if test.name.startswith("test_docs_"):  # 문서 시험은 읽지 않는다(짧은 판이 도는 것들이다)
            continue
        imported = re.search(r"^\s*(?:import|from) rust_tool\b", test.read_text("utf-8"), re.M)
        if imported and not covered(f"tests/{test.name}"):
            missing.append(f"tests/{test.name}")
    # 2. Rust 소스가 이름을 대거나 include_str 로 읽는 파이썬 파일 · 벡터 · 골든
    named = set()
    for source in (root / "rust").rglob("*.rs"):
        if "target" in source.parts:
            continue
        text = source.read_text("utf-8")
        named |= set(re.findall(r"src/remote_ci_monitor/[A-Za-z_]+\.py", text))
        named |= set(re.findall(r"(?:\.\./)+(tests/(?:vectors|golden)/[A-Za-z_/]+)", text))
    assert named, "Rust 소스에서 아무 경로도 못 읽었다"
    for path in sorted(named):
        probe = path if path.endswith(".py") else path.rstrip("/") + "/x.json"
        if not covered(probe):
            missing.append(path)
    assert not missing, f"RUST_PATHS 에 없다: {missing}"
    # 3. src/ 는 어느 파일이든 걸린다(Rust 종단 시험이 진짜 서버를 띄운다)
    for source in sorted((root / "src").rglob("*.py")):
        assert covered(source.relative_to(root).as_posix()), source
    # 4. 목록이 문서 · 시험 · 도구까지 삼키지 않는다
    for harmless in ("README.md", "docs/usage.md", "tests/test_store.py", "tools/ci_plan.py"):
        assert not covered(harmless), harmless


# ── 실패한 시험은 한 번만 다시 돈다 ────────────────────────────────────────────────────────────

A = "tests/test_a.py::test_flaky"
B = "tests/test_b.py::TestIt::test_other[x]"


def flaky(ci: Checkout, *rows: str, plan: str = "full") -> None:
    ci.say(plan)
    ci.pytest_plan = list(rows)


def test_a_single_flaky_failure_turns_green_on_the_rerun_and_the_status_names_it(ci: Checkout):
    flaky(ci, f"1|{A}", "0|")
    result = ci.run()
    assert result.code == 0, result.output
    # 실패한 것만, 같은 인자로 한 번 — 그 뒤 단계는 그대로 이어진다
    want = [AGAIN + RERUN if s == PYTEST else s for s in FULL]
    want.insert(want.index(AGAIN + RERUN), PYTEST)
    assert result.steps_without_the_plan == want
    assert result.posts == [PENDING, ("success", "rcm job 77 passed · reran 1 flaky: test_flaky")]
    assert A in result.output  # 로그에는 노드 전체가 남는다
    short = git(ci.repo, "rev-parse", "--short", "HEAD")
    assert result.summaries == [f"ALL GREEN {short} · reran 1 flaky: test_flaky"]


def test_two_flaky_failures_are_named_in_order(ci: Checkout):
    flaky(ci, f"1|{B};{A}", "0|")
    result = ci.run()
    assert result.code == 0, result.output
    said = "rcm job 77 passed · reran 2 flaky: test_flaky, test_other[x]"
    assert result.posts[-1] == ("success", said)


def test_a_failure_that_stays_red_on_the_rerun_stays_red(ci: Checkout):
    flaky(ci, f"1|{A}", f"1|{A}")
    result = ci.run()
    assert result.code == 1
    assert result.steps[-1] == AGAIN + RERUN
    assert NODE not in result.steps
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]
    assert result.summaries == ["FAIL at pytest"]


def test_a_rerun_that_fails_on_another_test_stays_red(ci: Checkout):
    flaky(ci, f"1|{A}", f"1|{B}")
    result = ci.run()
    assert result.code == 1
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]


def test_a_rerun_that_runs_nothing_is_not_green(ci: Checkout):
    """첫 판이 빨간 까닭이 시험이 아니면 `--lf` 는 고를 것이 없고 pytest 는 5 로 끝난다."""
    flaky(ci, f"1|{A}", "5|")
    result = ci.run()
    assert result.code == 1
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]


def many(count: int) -> str:
    return ";".join(f"tests/test_m.py::test_{i}" for i in range(count))


def test_more_than_five_failures_are_a_real_break_and_are_not_retried(ci: Checkout):
    flaky(ci, f"1|{many(6)}", "0|")
    result = ci.run()
    assert result.code == 1
    assert result.steps[-1] == PYTEST  # 다시 돌지 않았다
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]
    assert "6" in result.output and "다시 돌리지 않는다" in result.output


def test_five_failures_are_still_retried(ci: Checkout):
    flaky(ci, f"1|{many(5)}", "0|")
    result = ci.run()
    assert result.code == 0, result.output
    assert result.posts[-1][1].startswith("rcm job 77 passed · reran 5 flaky: test_0, test_1")


def test_the_cap_can_be_changed_or_turned_off(ci: Checkout):
    flaky(ci, f"1|{many(2)}", "0|")
    ci.env["RCM_CI_RERUN_MAX"] = "1"
    assert ci.run().code == 1
    flaky(ci, f"1|{many(2)}", "0|")
    ci.env["RCM_CI_RERUN_MAX"] = "0"
    result = ci.run()
    assert result.code == 1 and result.steps[-1] == PYTEST


@pytest.mark.parametrize(
    "row",
    [
        pytest.param(f"2|{A}", id="interrupted (a collection error) with a failed node"),
        pytest.param("2|tests/test_broken.py", id="a collection error"),
        pytest.param("3|", id="an internal error"),
        pytest.param("4|", id="a usage error"),
        pytest.param("1|tests/test_broken.py", id="a collection error that kept going"),
        pytest.param(f"1|{A};tests/test_broken.py", id="a failure next to one"),
        pytest.param("1|", id="a session failure with no failed test"),
    ],
)
def test_collection_and_session_errors_are_never_retried_into_green(ci: Checkout, row):
    flaky(ci, row, "0|")
    result = ci.run()
    assert result.code == 1
    assert result.steps[-1] == PYTEST
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]


def test_no_cache_means_no_rerun(ci: Checkout):
    """캐시를 끄는 인자(`-p no:cacheprovider`)를 받으면 `lastfailed` 가 없다 — 지난 대로 빨갛다."""
    ci.say("full")
    ci.env["RCM_CI_PYTEST_ARGS"] = "-q -p no:cacheprovider"
    ci.pytest_plan = ["1|", "0|"]
    result = ci.run()
    assert result.code == 1
    assert result.steps.count(f"{PYTEST.replace('-q', '-q -p no:cacheprovider', 1)}") == 1


def test_the_cache_lives_in_the_jobs_temp_folder_and_not_in_the_workspace(ci: Checkout):
    flaky(ci, f"1|{A}", "0|")
    result = ci.run()
    assert result.code == 0, result.output
    assert not list(ci.repo.rglob(".pytest_cache"))
    assert f"cache_dir={next(iter(result.tmpdirs))}/pytest-cache" in result.pytest_argv


def test_a_flaky_docs_run_is_named_in_its_status_too(ci: Checkout):
    flaky(ci, f"1|{A}", "0|", plan="docs")
    result = ci.run()
    assert result.code == 0, result.output
    assert result.steps == [
        *DOCS[: DOCS.index(DOC_PYTEST)],
        DOC_PYTEST,
        DOC_AGAIN + RERUN,
        *DOCS[DOCS.index(DOC_PYTEST) + 1 :],
    ]
    said = f"documents only since {ci.green['docs'][:8]} · full {SINCE} · rcm job 77"
    assert result.posts == [PENDING, ("success", f"{said} · reran 1 flaky: test_flaky")]


FLAKY_PROJECT = '''\
import pathlib

import pytest

HERE = pathlib.Path(__file__).parent


def once(name):
    """첫 부름에서만 실패한다 — 흔들리는 시험."""
    seen = HERE / f"seen-{name}"
    if not seen.exists():
        seen.write_text("x")
        raise AssertionError("first time")


def test_fine():
    pass


@pytest.mark.parametrize("n", ["a b", "c"])
def test_param(n):
    pass


def test_flaky():
    once("plain")


@pytest.mark.parametrize("n", ["x y", "z"])
def test_flaky_param(n):
    if n == "x y":
        once("param")
'''
BROKEN_PROJECT = FLAKY_PROJECT + "\n\ndef test_always_red():\n    raise AssertionError('real')\n"


def real_run_pytest(
    tmp_path: Path,
    source: str,
    *,
    files: dict[str, str] | None = None,
    plugin: bool = True,
    guard_file_writable: bool = True,
) -> subprocess.CompletedProcess:
    """스크립트의 `run_pytest` 를 떼어 와 진짜 pytest(-n 2)와 진짜 `lastfailed` 위에서 돌린다.

    레포의 진짜 `tests/conftest.py`(세션 가드)를 플러그인으로 건 `project/tests/` 위에서 돈다.
    `files` 는 거기에 더 놓을 파일(`이름: 내용`)이다. `plugin=False` 는 가드를 모르는 옛 conftest 를
    흉내 내고(플러그인을 걸지 않는다), `guard_file_writable=False` 는 위반 파일에 쓸 수 없는 때다.
    시험 하나의 시간 예산은 0.5 초로 낮춘다."""
    import re

    pytest_bin = Path(sys.executable).parent / "pytest"
    if not pytest_bin.exists():
        pytest.skip("no pytest executable next to the interpreter")
    text = SCRIPT.read_text("utf-8")
    block = re.search(r"^LASTFAILED='.*?(?=^# 상태 설명 · 요약에 붙이는 말)", text, re.S | re.M)
    assert block, "LASTFAILED · run_pytest 를 스크립트에서 못 찾았다"
    # 첫 판이 쓰는 느린 시험 표 인자도 스크립트의 것을 그대로 가져온다(SL1)
    slowest = re.search(r'^PYTEST_SLOWEST="(.*)"$', text, re.M)
    assert slowest, "PYTEST_SLOWEST 를 스크립트에서 못 찾았다"
    project = tmp_path / "project"
    (project / ".venv/bin").mkdir(parents=True)
    (project / ".venv/bin/pytest").symlink_to(pytest_bin)
    # 진짜 conftest 를 심볼릭 링크로 걸고 `-p` 로 읽는다 — 목록은 링크 옆의 doc_readers.txt 다
    tests = project / "tests"
    put(tests / "test_flaky.py", source)
    put(project / "README.md", "# a document the tests may read\n")
    put(tests / "doc_readers.txt", "")
    for name, body in (files or {}).items():
        put(tests / name, body)
    run_args = "tests"
    if plugin:
        (tests / "repo_conftest.py").symlink_to(Path(__file__).resolve().parent / "conftest.py")
        run_args = "-p repo_conftest tests"
    guard_file = tmp_path / "guard violations"
    if not guard_file_writable:
        guard_file.touch()
        guard_file.chmod(0o444)
    harness = tmp_path / "harness.sh"
    put(
        harness,
        "\n".join(
            [
                "set -uo pipefail",
                f"PY='{sys.executable}'",
                "PYTEST_ARGS='-q -n 2 -p no:randomly'",
                f"PYTEST_SLOWEST='{slowest.group(1)}'",
                f"export PYTHONPATH='{project / 'tests'}'",
                f"PYTEST_CACHE='{tmp_path / 'cache dir'}'",
                f"GUARD_FILE='{guard_file}'",
                "GUARD_DONE=rcm-guard-done",
                "RERUN_MAX=5",
                block.group(0),
                f"cd '{project}'",
                f"run_pytest {run_args}; code=$?",
                'echo "code=$code"',
                "echo \"flaky=${FLAKY//$'\\n'/|}\"",
            ]
        ),
    )
    skip = ("RCM_", "PYTEST_", "PYTHONPATH")
    env = {k: v for k, v in os.environ.items() if not k.startswith(skip)}
    env["RCM_TEST_SLOW_SECONDS"] = "0.5"
    return subprocess.run(
        ["/bin/bash", str(harness)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_the_rerun_picks_exactly_the_failed_nodes_from_the_real_lastfailed(tmp_path):
    """진짜 `lastfailed`(캐시 경로에 공백이 있다)에서 실패한 노드만 골라 다시 돌고 초록이 된다."""
    done = real_run_pytest(tmp_path, FLAKY_PROJECT)
    out = done.stdout
    assert "code=0" in out, out[-3000:]
    # 실패한 둘만: 괄호와 공백이 든 노드까지 그대로
    want = "flaky=tests/test_flaky.py::test_flaky|tests/test_flaky.py::test_flaky_param[x y]"
    assert want in out, out
    assert "실패한 시험 2개만 한 번 다시 돈다" in out
    rerun = out.split("실패한 시험 2개만 한 번 다시 돈다")[1]
    assert "2 passed" in rerun and "failed" not in rerun, out


def test_a_test_that_stays_red_in_the_real_rerun_keeps_the_step_red(tmp_path):
    done = real_run_pytest(tmp_path, BROKEN_PROJECT)
    out = done.stdout
    assert "code=1" in out, out[-3000:]
    assert "flaky=\n" in out + "\n"  # 초록이 된 것으로 치지 않는다
    assert "3개만 한 번 다시 돈다" in out
    assert "test_always_red" in out


def test_a_real_collection_error_is_not_retried(tmp_path):
    """xdist 에서는 수집 오류도 1 로 끝난다. `lastfailed` 에는 `::` 없는 파일만 남아 거른다."""
    done = real_run_pytest(tmp_path, FLAKY_PROJECT + "\nimport no_such_module_anywhere\n")
    out = done.stdout
    assert "code=1" in out and "flaky=\n" in out, out[-3000:]
    assert "다시 돌리지 않는다" in out and "다시 돈다" not in out


SLOW_TEST = "\n\nimport time\n\n\n{mark}def test_slow():\n    time.sleep(1.2)\n"
READS_README = "\n\ndef test_reads_a_document():\n    open('README.md').read()\n"


def guarded(tmp_path: Path, extra: str, **kw) -> str:
    done = real_run_pytest(tmp_path, FLAKY_PROJECT + extra, **kw)
    return done.stdout + done.stderr


def test_a_flaky_failure_does_not_hide_an_unmarked_slow_test(tmp_path):
    """첫 실행은 흔들리는 시험 때문에 1 로 끝나 가드가 종료 코드를 못 바꾼다. 다시 돈 실행은
    그 시험만 봐서 느린 시험을 못 본다 — 그래도 이 단계는 초록이 되면 안 된다."""
    out = guarded(tmp_path, SLOW_TEST.format(mark=""))
    assert "code=1" in out, out[-3000:]
    assert "flaky=\n" in out + "\n"
    assert "세션 가드가 어겼다" in out and "slow-unmarked: " in out
    assert "test_slow" in out.split("세션 가드가 어겼다")[1]
    assert "다시 돈다" not in out


def test_a_marked_slow_test_does_not_stop_the_rerun(tmp_path):
    """같은 시험에 slow 표식이 있으면 위반이 아니다 — 가드가 거짓으로 막지 않는다."""
    out = guarded(tmp_path, SLOW_TEST.format(mark="@pytest.mark.slow\n"))
    assert "code=0" in out, out[-3000:]
    assert "실패한 시험 2개만 한 번 다시 돈다" in out and "세션 가드" not in out


def test_a_flaky_failure_does_not_hide_a_stale_doc_reader_line(tmp_path):
    """doc_readers.txt 에 적혔는데 문서를 하나도 안 읽은 줄도 같다 — `--lf` 로 다시 돈 실행은
    그 판정을 건너뛴다(`_stale_readers`)."""
    out = guarded(tmp_path, "", files={"doc_readers.txt": "tests/test_flaky.py\n"})
    assert "code=1" in out, out[-3000:]
    assert "flaky=\n" in out + "\n"
    assert "stale-doc-reader: tests/test_flaky.py" in out
    assert "다시 돈다" not in out


def test_a_doc_reader_line_that_reads_a_document_does_not_stop_the_rerun(tmp_path):
    out = guarded(tmp_path, READS_README, files={"doc_readers.txt": "tests/test_flaky.py\n"})
    assert "code=0" in out, out[-3000:]
    assert "실패한 시험 2개만 한 번 다시 돈다" in out and "세션 가드" not in out


def test_the_guards_still_turn_a_green_run_red(tmp_path):
    """가드는 그대로다: 시험이 다 초록인 실행에서 종료 코드를 1 로 바꾼다(위반 기록과 따로)."""
    green = FLAKY_PROJECT.replace('raise AssertionError("first time")', "pass")
    done = real_run_pytest(tmp_path, green + SLOW_TEST.format(mark=""))
    out = done.stdout + done.stderr
    assert "code=1" in out and "without @pytest.mark.slow" in out, out[-3000:]


def test_a_conftest_without_the_guard_done_line_is_not_trusted_and_nothing_is_rerun(tmp_path):
    """이 브랜치의 conftest 가 가드 기록을 모르면(옛 판) 파일은 빈 채다 — 그걸 「위반 없음」으로
    읽어 흔들리는 실패를 초록으로 만들면 안 된다."""
    out = guarded(tmp_path, SLOW_TEST.format(mark=""), plugin=False)
    assert "code=1" in out and "flaky=\n" in out + "\n", out[-3000:]
    assert "끝 표식을 남기지 않았다" in out and "다시 돈다" not in out


def test_a_guard_file_that_cannot_be_written_means_no_rerun(tmp_path):
    """위반을 적지 못했으면(끝 표식도 못 남긴다) 가드가 괜찮은지 모른다 — 다시 돌지 않는다."""
    out = guarded(tmp_path, "", guard_file_writable=False)
    assert "code=1" in out and "flaky=\n" in out + "\n", out[-3000:]
    assert "끝 표식을 남기지 않았다" in out and "다시 돈다" not in out


def test_the_summary_of_a_slow_test_without_a_mark_still_prints_on_a_red_run(tmp_path):
    """종료 코드는 시험이 다 초록일 때만 바꾸지만 요약 절은 빨간 실행에도 나온다(예전 그대로)."""
    out = guarded(tmp_path, SLOW_TEST.format(mark="") + "\n\ndef test_red():\n    assert 0\n")
    assert "without @pytest.mark.slow" in out and "test_slow" in out


@pytest.mark.parametrize(
    "row",
    ["1|{A}|nodone", "1|{A}|slow-unmarked: tests/test_x.py::test_slow"],
    ids=["no-done-line", "a-violation"],
)
def test_the_stub_run_without_a_clean_guard_record_is_not_rerun(ci: Checkout, row):
    flaky(ci, row.format(A=A), "0|")
    result = ci.run()
    assert result.code == 1
    assert result.steps[-1] == PYTEST  # 다시 돌지 않았다
    assert result.posts == [PENDING, ("failure", "rcm job 77 failed at pytest")]


CHILD_PYTEST_TEST = '''

import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.slow
def test_spawns_a_child_pytest_with_a_violation(tmp_path):
    """시험이 띄운 자식 pytest 는 위반을 안고 끝난다 — 바깥의 위반 파일에 아무것도 쓰면 안 된다."""
    assert "RCM_GUARD_FILE" not in os.environ
    child = tmp_path / "child"
    child.mkdir()
    (child / "repo_conftest.py").symlink_to(Path(__file__).parent / "repo_conftest.py")
    body = "import time\\n\\ndef test_slow():\\n    time.sleep(1.2)\\n"
    (child / "test_child.py").write_text(body)
    env = {**os.environ, "PYTHONPATH": str(child)}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "repo_conftest", "-o", "addopts=",
         "-p", "no:randomly", "-q", str(child)],
        capture_output=True, text=True, env=env, cwd=child, timeout=60,
    )
    assert done.returncode == 1, done.stdout + done.stderr
    assert "without @pytest.mark.slow" in done.stdout, done.stdout
'''


def test_a_child_pytest_cannot_write_into_the_outer_guard_file(tmp_path):
    """바깥 실행이 위반 파일 경로를 환경에서 지우므로, 시험이 띄운 자식 pytest(자기도 이 conftest 를
    쓴다)는 바깥 파일에 위반 줄도 끝 표식도 덧붙이지 못한다. 그러지 않으면 재실행이 늘 막히거나,
    자식의 끝 표식이 바깥의 것을 대신한다. 바깥의 흔들리는 실패는 그대로 다시 돌아 초록이 된다."""
    done = real_run_pytest(tmp_path, FLAKY_PROJECT + CHILD_PYTEST_TEST)
    out = done.stdout + done.stderr
    assert "code=0" in out, out[-3000:]
    assert "실패한 시험 2개만 한 번 다시 돈다" in out
    assert (tmp_path / "guard violations").read_text().splitlines() == ["rcm-guard-done"]


def test_a_flaky_rerun_and_a_rust_skip_are_both_said(ci: Checkout):
    rust_auto(ci)
    ci.pytest_plan = [f"1|{A}", "0|"]
    result = ci.run()
    assert result.code == 0, result.output
    said = f"{RUST_SKIPPED[1]} · reran 1 flaky: test_flaky"
    assert result.posts == [PENDING, ("success", said)]
    # 다시 돌 때도 Rust 는 같은 이유로 건너뛴다
    assert result.skip[AGAIN + RERUN] == "1"


def test_a_rerun_status_that_is_too_long_is_cut_but_still_a_success(ci: Checkout):
    names = ";".join(f"tests/test_long.py::test_{'x' * 40}{i}" for i in range(5))
    flaky(ci, f"1|{names}", "0|")
    result = ci.run()
    assert result.code == 0, result.output
    state, text = result.posts[-1]
    assert state == "success" and text.startswith("rcm job 77 passed · reran 5 flaky: ")
    assert len(text) <= 139


# ── 가장 느린 시험 (SL1~SL4) ─────────────────────────────────────────────


@pytest.mark.parametrize("plan", ["full", "docs"])
def test_sl1_the_first_pass_asks_pytest_for_its_slowest_tests(ci: Checkout, plan):
    # SL1: 첫 판은 2초 이상 걸린 것 중 가장 느린 40개를 로그에 찍게 한다
    ci.say(plan)
    result = ci.run()
    assert result.code == 0, result.output
    got = result.pytest_argv
    assert got[got.index("--durations=40") :][:2] == SLOWEST
    assert got.count("--durations=40") == 1 and got.count("--durations-min=2.0") == 1


def test_sl2_the_rerun_of_failed_tests_does_not_print_the_table(ci: Checkout):
    # SL2: 다시 도는 판은 실패 출력을 덮지 않게 표를 찍지 않는다
    flaky(ci, f"1|{A}", "0|")
    result = ci.run()
    assert result.code == 0, result.output
    first, again = [s for s in result.steps if s.startswith(".venv/bin/pytest")]
    assert all(flag in first for flag in SLOWEST)
    assert not any(flag in again for flag in ("--durations", "--durations-min"))
    assert again.endswith(RERUN)
    assert not any(flag in result.pytest_argv for flag in SLOWEST)


@pytest.mark.parametrize("plan", ["reuse"])
def test_sl3_a_plan_that_skips_pytest_asks_for_nothing(ci: Checkout, plan):
    # SL3: pytest 를 건너뛰는 판은 새 것이 없다
    ci.say(plan)
    result = ci.run()
    assert result.pytest_argv == []
    assert not any("--durations" in s for s in result.steps)


def test_sl4_the_table_changes_no_status_text_or_summary(ci: Checkout):
    # SL4: 표는 잡 로그에만 간다 — 상태 · 요약 줄은 그대로다
    ci.say("full")
    result = ci.run()
    short = git(ci.repo, "rev-parse", "--short", "HEAD")
    assert result.posts == [PENDING, PASSED]
    assert result.summaries == [f"ALL GREEN {short}"]
