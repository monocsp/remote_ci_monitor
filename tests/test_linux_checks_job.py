"""Linux 검사 잡 `scripts/ci/linux_checks.sh` 와 그 프리셋 예시 — LXC1~LXC7.

진짜 검사를 돌리지 않는다. 스크립트를 임시 레포로 복사하고 PATH 에는 가짜 도구와 스크립트가 쓰는
기본 명령만 둔다. 가짜 도구는 받은 인자를 한 줄씩 적고, 환경 변수로 고른 명령에서 실패한다. 그래서
「도구가 없다」도 이 머신에 무엇이 깔렸는지와 상관없이 만든다. `/bin/bash` 로만 돌므로 macOS 의
bash 3.2 에서도 같은 시험이 돈다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest

from remote_ci_monitor.config import load_server_config, load_worker_config
from remote_ci_monitor.core.model import Progress
from remote_ci_monitor.core.progress import markers_from_log, progress_from_markers

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "ci" / "linux_checks.sh"
EXAMPLE = ROOT / "examples" / "preset" / "linux-checks.toml"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"
BASH = shutil.which("bash")

needs_bash = pytest.mark.skipif(BASH is None, reason="bash is not on PATH")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")

STAGES = ["isolate", "venv", "lint", "test", "web", "mutcheck", "smoke", "secrets"]
TOOLS = ["python3", "git", "node", "gitleaks", "cargo", "cc", "curl", "jq", "gh"]
#: 스크립트와 `name-failures.sh` 가 부르는 기본 명령. 이 밖의 것은 PATH 에 없다
BASICS = "bash env cat dirname mktemp rm mkdir chmod cp tee sed tr awk head".split()

FAKE = r"""#!/bin/bash
name=${0##*/}
line="$name $*"
printf '%s\n' "$line" >>"$FAKE_LOG"
if [ "$*" = "${FAKE_ENV_AT:-}" ]; then
  compgen -e | while read -r n; do printf '%s=%s\n' "$n" "${!n}"; done >"$FAKE_LOG.env"
  echo "umask=$(umask)" >>"$FAKE_LOG.env"
fi
if [ -n "${FAKE_FAIL:-}" ]; then
  case "$line" in
    $FAKE_FAIL) [ -z "${FAKE_SAY:-}" ] || echo "$FAKE_SAY"; exit "${FAKE_CODE:-1}" ;;
  esac
fi
if [ -n "${FAKE_TERM:-}" ]; then
  case "$line" in $FAKE_TERM) kill -TERM "$PPID"; exit 1 ;; esac
fi
case "$*" in
  "-m venv "*) mkdir -p "$3/bin" && cp "$0" "$3/bin/python" ;;
  "-m build "*)
    while [ $# -gt 1 ]; do
      [ "$1" = --outdir ] && mkdir -p "$2" && : >"$2/remote_ci_monitor-0-py3-none-any.whl"
      shift
    done ;;
  -c*) echo 3.12.3 ;;
esac
exit 0
"""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)


@dataclass
class Run:
    code: int
    out: str
    calls: list[str]
    env: dict[str, str] = field(default_factory=dict)

    @property
    def steps(self) -> list[str]:
        return re.findall(r"^::rcm::step::(.+)$", self.out, re.M)

    @property
    def fails(self) -> list[str]:
        return re.findall(r"^::rcm::fail::(.+)$", self.out, re.M)

    @property
    def summary(self) -> str:
        found = re.findall(r"^::rcm::summary::(.+)$", self.out, re.M)
        assert len(found) == 1, f"one summary line expected, got {found}\n{self.out}"
        return found[0]

    def called(self, pattern: str) -> bool:
        return any(re.search(pattern, c) for c in self.calls)

    def progress(self) -> Progress:
        """서버가 로그를 읽는 그 함수로 읽는다."""
        now = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
        markers = markers_from_log([(now, ln) for ln in self.out.splitlines()])
        return progress_from_markers(
            markers, started_at=now, finished_at=now, now=now, exit_code=self.code
        )


class Bench:
    """가짜 도구가 든 PATH 와 스크립트만 든 임시 레포."""

    def __init__(self, tmp: Path) -> None:
        assert SCRIPT.is_file(), f"missing {SCRIPT.relative_to(ROOT)}"
        assert BASH is not None
        self.tmp, self.bin, self.repo = tmp, tmp / "bin", tmp / "repo"
        self.log = tmp / "calls.log"
        for name in BASICS:
            real = subprocess.run(
                [BASH, "-c", f"type -P {name}"], capture_output=True, text=True, check=True
            ).stdout.strip()
            write(self.bin / name, f'#!/bin/bash\nexec "{real}" "$@"\n')
        for name in TOOLS:
            write(self.bin / name, FAKE)
        write(self.repo / "scripts" / "ci" / SCRIPT.name, SCRIPT.read_text(encoding="utf-8"))
        wrapper = ROOT / "examples" / "preset" / "name-failures.sh"
        write(self.repo / "examples" / "preset" / wrapper.name, wrapper.read_text(encoding="utf-8"))
        write(self.repo / "scripts" / "smoke_install.sh", FAKE)
        write(self.repo / "tests" / "web" / "a.test.js", "")
        (self.repo / "rust").mkdir()

    def run(self, cwd: Path | None = None, umask: int = -1, **env: str) -> Run:
        assert BASH is not None
        full = {
            "PATH": str(self.bin),
            "HOME": str(self.tmp / "worker-home"),
            "FAKE_LOG": self.log.as_posix(),
            **env,
        }
        if "SYSTEMROOT" in os.environ:
            full["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        p = subprocess.run(
            [BASH, (self.repo / "scripts" / "ci" / SCRIPT.name).as_posix()],
            cwd=cwd or self.repo,
            env=full,
            capture_output=True,
            timeout=120,
            umask=umask,
        )
        calls = self.log.read_text(encoding="utf-8").splitlines() if self.log.is_file() else []
        seen = Path(f"{self.log}.env")
        pairs = seen.read_text(encoding="utf-8").splitlines() if seen.is_file() else []
        return Run(
            p.returncode,
            p.stdout.decode("utf-8") + p.stderr.decode("utf-8"),
            calls,
            dict(x.split("=", 1) for x in pairs if "=" in x),
        )


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


# ── LXC1 — 다 돌고 통과 ───────────────────────────────────────────────────────


@needs_bash
def test_lxc1_a_full_run_runs_every_check_in_order_and_passes(bench: Bench):
    r = bench.run()
    assert r.code == 0, r.out
    assert r.steps == STAGES
    assert f"::rcm::steps::{len(STAGES)}" in r.out
    assert r.fails == []
    for pattern in (
        r"^python3 -m venv ",
        r"^python -m pip install .*-e \.\[dev\]",
        r"^cargo fetch --locked",
        r"^python -m ruff check \.$",
        r"^python -m ruff format --check \.$",
        r"^python -m pytest",
        r"^node --test tests/web/a\.test\.js$",
        r"^python scripts/mutcheck\.py",
        r"^python -m build --wheel ",
        r"^smoke_install\.sh .+/remote_ci_monitor-0-py3-none-any\.whl$",
        # 3 이 빠지면 유출이 gitleaks 자신의 오류와 같은 1 로 와서 75(머신 문제)로 끝난다
        r"^gitleaks git .*--redact .*--exit-code 3 ",
    ):
        assert r.called(pattern), f"{pattern} was not called: {r.calls}"
    assert "passed" in r.summary
    assert all(s in r.summary for s in STAGES[2:])


@needs_bash
def test_lxc1_it_posts_no_commit_status(bench: Bench):
    """`rcm/ci` 는 맥미니 잡의 것이다 — 이 잡은 gh 를 안 부르고 curl 은 있는지만 본다."""
    r = bench.run()
    assert r.code == 0, r.out
    assert not r.called(r"^gh ")
    assert {c for c in r.calls if c.startswith("curl ")} <= {"curl --version"}


@needs_bash
def test_lxc1_it_finds_the_repository_from_its_own_path(bench: Bench):
    r = bench.run(cwd=bench.tmp, RCM_CI_STEPS="web")
    assert r.code == 0 and r.called(r"^node --test tests/web/a\.test\.js$"), r.out


# ── LXC2 — 워커 계정에서 떼어 놓기 ────────────────────────────────────────────

PYTEST_AT = "-m pytest -n auto"


@needs_bash
def test_lxc2_home_xdg_and_tmpdir_are_the_jobs_own(bench: Bench):
    given = {
        "XDG_CONFIG_HOME": "/worker/config",
        "XDG_CACHE_HOME": "/worker/cache",
        "XDG_DATA_HOME": "/worker/data",
        "XDG_STATE_HOME": "/worker/state",
        "XDG_RUNTIME_DIR": "/worker/run",
        "TMPDIR": "/worker/tmp",
    }
    bus = "unix:path=/worker/run/bus"
    r = bench.run(FAKE_ENV_AT=PYTEST_AT, DBUS_SESSION_BUS_ADDRESS=bus, **given)
    assert r.code == 0 and r.env, r.out
    assert "DBUS_SESSION_BUS_ADDRESS" not in r.env
    home, tmp = r.env["HOME"], r.env["TMPDIR"]
    assert "worker-home" not in home
    for name, value in given.items():
        assert r.env[name] != value, name
        if name.startswith("XDG_"):
            assert r.env[name].startswith(home + "/"), name
    # tests/conftest.py 의 운영 가드는 임시 폴더와 레포 아래를 봐준다 — 집이 그 안이면 가드가 꺼진다
    assert not home.startswith(tmp + "/") and "/repo/" not in home
    # 유닉스 소켓 경로 한도(약 100바이트) 때문에 짧아야 한다
    assert tmp.startswith("/tmp/") and len(tmp) < 40


@needs_bash
@pytest.mark.skipif(os.name != "posix", reason="no umask to inherit")
@pytest.mark.parametrize("inherited", [0o002, 0o077])
def test_lxc2_the_umask_is_the_jobs_own(bench: Bench, inherited: int):
    """Ubuntu 의 systemd 사용자 서비스는 0002 다. 새 폴더를 그룹도 쓸 수 있다(잡 #4712)."""
    r = bench.run(umask=inherited, FAKE_ENV_AT=PYTEST_AT)
    assert r.code == 0 and r.env["umask"] == "0022", r.out


@needs_bash
def test_lxc2_inherited_rcm_variables_are_dropped_except_its_own_knobs(bench: Bench):
    chrome = (bench.bin / "git").as_posix()
    r = bench.run(
        FAKE_ENV_AT=PYTEST_AT,
        RCM_WORKER_TOKEN="t",
        RCM_SERVER="http://coordinator.invalid",
        RCM_JOB_ID="7",
        RCM_CI_PYTHON="python3",
        RCM_CHROME=chrome,
    )
    assert r.code == 0 and r.env, r.out
    left = {k for k in r.env if k.startswith("RCM_")}
    # RCM_REQUIRE_RUST 는 스크립트가 켠다: cargo 가 없으면 Rust 시험이 skip 이 아니라 실패다
    assert left == {"RCM_CI_PYTHON", "RCM_CHROME", "RCM_REQUIRE_RUST"}


@needs_bash
@pytest.mark.parametrize("fail", ["", "node --test*"])
def test_lxc2_the_temporary_folder_is_removed(bench: Bench, fail: str):
    assert BASH is not None
    r = bench.run(FAKE_ENV_AT="--test tests/web/a.test.js", FAKE_FAIL=fail)
    work = r.env["HOME"].rsplit("/", 1)[0]
    assert work.startswith("/tmp/")
    assert subprocess.run([BASH, "-c", f'[ ! -e "{work}" ]']).returncode == 0, work


@needs_bash
def test_lxc2_a_cancel_cleans_up_and_is_not_a_failed_check(bench: Bench):
    assert BASH is not None
    at = "--test tests/web/a.test.js"
    r = bench.run(RCM_CI_STEPS="web", FAKE_ENV_AT=at, FAKE_TERM="node --test*")
    assert r.code == 143, r.out
    assert r.fails == []
    work = r.env["HOME"].rsplit("/", 1)[0]
    assert subprocess.run([BASH, "-c", f'[ ! -e "{work}" ]']).returncode == 0, work


# ── LXC3 — 검사가 실패하면 1 ──────────────────────────────────────────────────


@needs_bash
@pytest.mark.parametrize(
    ("stage", "command", "code"),
    [
        ("lint", "python -m ruff check*", "1"),
        ("lint", "python -m ruff format*", "1"),
        ("test", "python -m pytest*", "1"),
        ("test", "python -m pytest*", "2"),
        ("web", "node --test*", "1"),
        ("mutcheck", "python scripts/mutcheck.py*", "1"),
        ("smoke", "python -m build*", "1"),
        ("smoke", "smoke_install.sh*", "1"),
        ("secrets", "gitleaks git --no-banner*", "3"),
    ],
)
def test_lxc3_a_failed_check_exits_1_and_is_declared(bench: Bench, stage, command, code):
    r = bench.run(FAKE_FAIL=command, FAKE_CODE=code)
    assert r.code == 1, r.out
    assert r.fails == [stage]
    assert r.progress().failed_step == stage
    ran = STAGES[: STAGES.index(stage) + 1]
    assert r.steps == ran
    assert stage in r.summary and "passed" not in r.summary.split("·")[0]
    for later in STAGES[STAGES.index(stage) + 1 :]:
        assert later in r.summary, f"{later} did not run and the summary does not say so"


@needs_bash
def test_lxc3_a_failed_pytest_names_the_tests(bench: Bench):
    r = bench.run(FAKE_FAIL="python -m pytest*", FAKE_SAY="FAILED tests/test_a.py::test_x - boom")
    assert r.code == 1
    assert r.fails == ["tests/test_a.py::test_x", "test"]
    assert r.progress().failed_step == "test"


# ── LXC4 — 머신이 검사를 못 돌리면 75 ─────────────────────────────────────────

CHECKS = set(STAGES[2:])


@needs_bash
@pytest.mark.parametrize(
    "tool", ["python3", "git", "node", "gitleaks", "cargo", "cc", "curl", "jq"]
)
def test_lxc4_a_missing_tool_is_75_and_no_check_is_blamed(bench: Bench, tool: str):
    (bench.bin / tool).unlink()
    r = bench.run()
    assert r.code == 75, r.out
    assert tool in r.summary and "could not run" in r.summary
    assert not CHECKS & set(r.fails)
    assert r.steps == ["isolate"]


@needs_bash
@pytest.mark.parametrize(
    ("command", "stage"),
    [
        ("python3 -c*", "isolate"),  # 3.11.4 보다 낡은 Python
        ("node --version", "isolate"),  # PATH 에는 있지만 뜨지 않는 도구
        ("gitleaks git --help", "isolate"),  # `gitleaks git` 이 없는 옛 판
        ("cargo --version", "isolate"),  # 고정 툴체인을 못 받은 rustup
        ("python3 -m venv*", "venv"),
        ("python -m pip*", "venv"),
        ("cargo fetch*", "venv"),
    ],
)
def test_lxc4_a_broken_preparation_is_75(bench: Bench, command: str, stage: str):
    r = bench.run(FAKE_FAIL=command)
    assert r.code == 75, r.out
    assert "could not run" in r.summary
    assert not CHECKS & set(r.fails)
    assert r.steps[-1] == stage


@needs_bash
@pytest.mark.parametrize(
    ("command", "code", "stage"),
    [
        ("python -m pytest*", "137", "test"),  # 메모리가 모자라 커널이 죽였다
        ("node --test*", "127", "web"),
        ("gitleaks git --no-banner*", "1", "secrets"),  # gitleaks 자신의 오류 — 유출은 3 이다
    ],
)
def test_lxc4_a_check_that_could_not_finish_is_not_a_failed_check(bench, command, code, stage):
    r = bench.run(FAKE_FAIL=command, FAKE_CODE=code)
    assert r.code == 75, r.out
    assert r.fails == []
    assert stage in r.summary and "could not run" in r.summary


@needs_bash
def test_lxc4_a_chrome_that_was_asked_for_and_is_missing_is_75(bench: Bench):
    r = bench.run(RCM_CHROME="no-such-chrome")
    assert r.code == 75 and "no-such-chrome" in r.summary, r.out


@needs_bash
def test_lxc4_the_summary_says_when_chrome_was_not_asked_for(bench: Bench):
    """Chrome 이 없으면 브라우저 시험은 조용히 건너뛴다 — 통과 문장이 그것을 숨기지 않는다."""
    assert "RCM_CHROME" in bench.run().summary
    chrome = (bench.bin / "git").as_posix()
    assert "RCM_CHROME" not in bench.run(RCM_CHROME=chrome).summary


# ── LXC5 — 단계 고르기 ────────────────────────────────────────────────────────


@needs_bash
def test_lxc5_a_subset_runs_only_those_stages_and_needs_only_their_tools(bench: Bench):
    for tool in ("python3", "cargo", "cc", "gitleaks", "curl", "jq"):
        (bench.bin / tool).unlink()
    r = bench.run(RCM_CI_STEPS="web")
    assert r.code == 0, r.out
    assert r.steps == ["isolate", "web"]
    assert "::rcm::steps::2" in r.out
    assert "only" in r.summary and "web" in r.summary and "lint" not in r.summary


@needs_bash
def test_lxc5_a_check_that_needs_the_venv_gets_it_and_the_order_is_fixed(bench: Bench):
    r = bench.run(RCM_CI_STEPS="web, lint")
    assert r.code == 0, r.out
    assert r.steps == ["isolate", "venv", "lint", "web"]
    assert not r.called("^cargo")


@needs_bash
@pytest.mark.parametrize("steps", ["lnt", "lint,tset", ",", " "])
def test_lxc5_a_selection_that_names_no_real_stage_never_passes(bench: Bench, steps: str):
    r = bench.run(RCM_CI_STEPS=steps)
    assert r.code == 75, r.out
    assert "RCM_CI_STEPS" in r.summary
    assert not r.called("^(node|python)")


# ── LXC6 — 프리셋 예시 ────────────────────────────────────────────────────────


def example() -> str:
    assert EXAMPLE.is_file(), f"missing {EXAMPLE.relative_to(ROOT)}"
    return EXAMPLE.read_text(encoding="utf-8")


def example_repos() -> str:
    """예시의 주석에 든 `[[repos]]` 블록 — server.toml 과 worker.toml 이 함께 쓴다."""
    m = re.search(r'^# \[\[repos\]\]\n(?:# \w+ = ".+"\n)+', example(), re.M)
    assert m, "the example shows no commented [[repos]] entry"
    return re.sub(r"^# ", "", m.group(0), flags=re.M)


def check_preset(cfg) -> None:
    (preset,) = cfg.presets
    assert preset.name == "linux-checks"
    assert preset.pool == "linux" and preset.pools == ()
    assert preset.source_modes == ("git_ref",)
    assert preset.repo == cfg.repos[0].name
    assert preset.argv[-1] == SCRIPT.relative_to(ROOT).as_posix()
    assert (ROOT / preset.argv[-1]).is_file()
    assert {"git", "node", "gitleaks", "cargo", "cc", "curl", "jq"} <= set(preset.requires)
    assert not any("RCM_CI_STEPS" in k for k in preset.env)  # 늘 전부 돈다


@needs_git
def test_lxc6_the_example_pasted_into_server_toml_loads(tmp_path: Path):
    path = tmp_path / "server.toml"
    path.write_text(example_repos() + "\n" + example(), encoding="utf-8")
    check_preset(load_server_config(path, environ={}))


@needs_git
def test_lxc6_the_example_loads_as_an_included_file(tmp_path: Path):
    included = tmp_path / "presets.linux-checks.toml"
    included.write_text(example(), encoding="utf-8")
    included.chmod(0o600)
    path = tmp_path / "server.toml"
    path.write_text(f'include = ["{included.name}"]\n\n' + example_repos(), encoding="utf-8")
    check_preset(load_server_config(path, environ={}))


def test_lxc6_the_worker_entry_loads_and_matches_the_preset(tmp_path: Path):
    path = tmp_path / "worker.toml"
    path.write_text(
        'server = "http://coordinator.invalid:8787"\npool = "linux"\n\n' + example_repos(),
        encoding="utf-8",
    )
    cfg = load_worker_config(path, environ={})
    assert cfg.pool == "linux"
    assert re.search(rf'^repo = "{cfg.repos[0].name}"', example(), re.M)
    assert cfg.repos[0].url.startswith("https://")  # 공개 레포라 워커에 자격이 필요 없다


# ── LXC7 — 문서 ───────────────────────────────────────────────────────────────


def test_lxc7_the_docs_say_what_has_to_happen_first_and_what_a_failure_means():
    text = CONTRIBUTING.read_text(encoding="utf-8")
    m = re.search(r"^## The Linux check job$(.+?)^## ", text, re.M | re.S)
    assert m, "CONTRIBUTING.md has no «The Linux check job» section"
    prose = re.sub(r"^```.*?^```$", "", text, flags=re.M | re.S)
    assert "## The Linux check job" in prose.splitlines(), "the heading is inside a code block"
    sec = " ".join(m.group(1).split())
    assert "scripts/ci/linux_checks.sh" in sec and "examples/preset/linux-checks.toml" in sec
    assert "No job arrives before the preset is on the coordinator" in sec
    assert "does not block a merge" in sec and "`rcm/ci`" in sec
    assert "RCM_CI_STEPS" in sec and "75" in sec
