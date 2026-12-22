"""M16 PR3 — `examples/preset/rcm-ci-linux.toml` 의 두 단계와 런처(LC16 · LC17 · LC19 · LC29 ·
LC36 · LC37 · LC41 · LC50 · LC57 · LC63).

예시 파일은 프리셋 전체가 아니라 오너의 `rcm-ci` 에 더할 **변경**이다(한 `[[presets]]` 표: 1단계는
살아 있는 키, 2단계는 `# >>> stage 2` / `# <<< stage 2` 사이의 주석). 이 파일의 시험은 그 변경을
오너의 프리셋을 흉내 낸 `BASE` 위에 얹어서(`merged`) 본다. 값은 모두 지어낸 것이다.

- 단위(프로세스 없음): `load_server_config` 가 읽는지(LC36 · LC41), 런처 argv 를 `tomllib` 으로 꺼내
  그대로 돌린 결과(LC37 · LC50). 런처는 PATH 가 가짜 `uname` 만 있는 환경에서 돌아 Mac 에서도
  Linux 에서도 같은 시험이다.
- e2e: 진짜 `rcm serve` + 진짜 `rcm worker` 둘(풀 `mac2` · `linux`). 서버 레인은 0 이라 서버가
  `any-capable` 잡을 집지 못한다. 잡은 예시의 **진짜 런처 argv** 로 돌고, 런처가 찾는 스크립트는
  워커의 HOME 아래 가짜 `rcm-ci.sh` 다.

문서(`CONTRIBUTING.md` · `AGENTS.md` · `CLAUDE.md` · `CHANGELOG.md` · `docs/`)는 이 파일이 열지
않는다 — 문서를 읽는 시험은 `tests/test_docs_rcm_ci_linux_m16.py` 에 있다(`tests/conftest.py`).
"""

from __future__ import annotations

import json
import shutil
import stat
import subprocess
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from gitrepo import build_remote
from remote_ci_monitor.config import load_server_config, supersede_warnings
from remote_ci_monitor.core.model import PLACEMENT_CAPABLE, PLACEMENT_POOL
from remote_ci_monitor.store import Store
from test_e2e_worker import (
    RCM,
    TERMINAL,
    E2EServer,
    SessionProc,
    check_real_worker,
    clean_env,
    free_port,
    kill_group,
    last_json,
    rcm,
    wait_until,
)

ROOT = Path(__file__).resolve().parents[1]
#: 시험 대상 — 시험 하나가 읽을 때마다 이 이름을 다시 본다(원형으로 바꿔 끼워 돌려 볼 수 있다)
EXAMPLE = ROOT / "examples" / "preset" / "rcm-ci-linux.toml"
NICE = Path("/usr/bin/nice")
BASH = Path("/bin/bash")
STAGE2_OPEN = "# >>> stage 2"
STAGE2_CLOSE = "# <<< stage 2"
#: 두 단계가 더할 수 있는 키의 전부 — `retry` · `env` · `requires` · `sample` · `pool` 은 없다
STAGE1_KEYS = {"name", "pools", "argv"}
STAGE2_KEYS = STAGE1_KEYS | {"placement", "concurrency_group", "concurrency_scope"}
#: 명세 §4.5.2 의 런처 글 — 네 줄, 글자까지(끝에 줄바꿈 하나)
LAUNCHER_TEXT = (
    'f="$HOME/.config/rcm/scripts/rcm-ci.sh"\n'
    '[ -f "$f" ] || { echo "::rcm::summary::rcm-ci.sh is not installed on this machine"; '
    "exit 75; }\n"
    '[ "$(uname -s 2>/dev/null)" = Linux ] && unset RCM_CI_PYTHON RCM_CI_SMOKE_PYTHON RCM_CHROME\n'
    'exec /bin/bash "$f" "$@"\n'
)
MISSING_LINE = "::rcm::summary::rcm-ci.sh is not installed on this machine"
THREE_VARS = ("RCM_CI_PYTHON", "RCM_CI_SMOKE_PYTHON", "RCM_CHROME")

#: 오너의 프리셋을 흉내 낸 것 — 값은 지어냈다. 예시가 바꿔서는 안 되는 키가 여기 다 있다
BASE: dict[str, Any] = {
    "name": "rcm-ci",
    "source_modes": ["git_ref"],
    "repo": "rcm",
    "pool": "mac2",
    "concurrency_group": "rcm-ci",
    "supersede": "all",
    "sample": False,
    "timeout_seconds": 3300,
    "requires": ["/usr/bin/nice", "git"],
    "argv": ["/usr/bin/nice", "-n", "10", "/bin/bash", "old-script.sh"],
    "env": {"RCM_CI_PYTHON": "/nonexistent/python3.11", "RCM_CHROME": "/nonexistent/chrome"},
}

needs_launcher_tools = pytest.mark.skipif(
    not (NICE.is_file() and BASH.is_file()), reason="/usr/bin/nice or /bin/bash is missing"
)
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")


# ── 예시 파일 읽기 ───────────────────────────────────────────────────────────


def example() -> str:
    assert EXAMPLE.is_file(), f"missing {EXAMPLE.relative_to(ROOT)}"
    return EXAMPLE.read_text(encoding="utf-8")


def stage1() -> dict[str, Any]:
    """예시의 살아 있는 `[[presets]]` 하나 — 표가 하나뿐이어야 한다."""
    doc = tomllib.loads(example())
    assert set(doc) == {"presets"}, f"the example holds more than [[presets]]: {sorted(doc)}"
    assert len(doc["presets"]) == 1, "the example must hold exactly one [[presets]] table"
    return doc["presets"][0]


def stage2() -> dict[str, Any]:
    """2단계 표지 사이의 주석을 풀어 읽은 같은 표 — 1단계 키는 그대로 있다."""
    text = example()
    assert text.count(STAGE2_OPEN) == 1 and text.count(STAGE2_CLOSE) == 1, (
        f"the example needs exactly one pair of {STAGE2_OPEN!r} / {STAGE2_CLOSE!r} markers"
    )
    head, rest = text.split(STAGE2_OPEN, 1)
    block, tail = rest.split(STAGE2_CLOSE, 1)
    lines = block.strip("\n").splitlines()
    assert len(lines) >= 3, f"stage 2 holds {len(lines)} lines, expected the three keys"
    assert all(ln.startswith("# ") for ln in lines), f"stage 2 lines must start with '# ': {lines}"
    opened = "\n".join(ln[2:] for ln in lines)
    return tomllib.loads(head + opened + "\n" + tail)["presets"][0]


def launcher() -> list[str]:
    argv = stage1()["argv"]
    assert argv[:5] == ["/usr/bin/nice", "-n", "10", "/bin/bash", "-c"], argv[:5]
    assert len(argv) == 7 and argv[6] == "rcm-ci", f"the launcher argv has {len(argv)} elements"
    return argv


# ── 설정 만들기 ──────────────────────────────────────────────────────────────


def merged(stage: dict[str, Any]) -> dict[str, Any]:
    return {**BASE, **stage}


def _value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v)  # JSON 문자열은 TOML 기본 문자열로도 맞다
    if isinstance(v, list):
        return "[" + ", ".join(_value(x) for x in v) + "]"
    raise TypeError(v)


def to_toml(preset: dict[str, Any]) -> str:
    """프리셋 하나를 `[[presets]]` 로 — 표 `env` 는 맨 뒤에 `[presets.env]` 로."""
    lines = ["[[presets]]"]
    lines += [f"{k} = {_value(v)}" for k, v in preset.items() if k != "env"]
    if preset.get("env"):
        lines.append("[presets.env]")
        lines += [f"{k} = {_value(v)}" for k, v in preset["env"].items()]
    return "\n".join(lines) + "\n"


def test_lc36_the_helper_serializer_round_trips_the_base_preset():
    """도우미의 점검 — 이게 틀리면 아래 시험이 합친 설정을 잘못 읽는다(예시와 무관하다)."""
    p = {**BASE, "pools": ["linux"], "argv": [*BASE["argv"], 'quote " and \n newline']}
    assert tomllib.loads(to_toml(p))["presets"][0] == p


REPOS = '[[repos]]\nname = "rcm"\nurl = "https://example.invalid/rcm.git"\n\n'


# ── LC36 · LC41 — 예시가 설정으로 읽힌다 ─────────────────────────────────────


def test_lc36_the_example_holds_one_delta_table_and_names_the_order():
    """한 표, 1단계는 `pools` 와 `argv` 뿐, 2단계는 거기에 셋을 더할 뿐. 머리에 순서와 dry-run."""
    s1, s2 = stage1(), stage2()
    assert set(s1) == STAGE1_KEYS, f"stage 1 keys: {sorted(s1)}"
    assert set(s2) == STAGE2_KEYS, f"stage 2 keys: {sorted(s2)}"
    assert s1["name"] == "rcm-ci" and s2["name"] == "rcm-ci"
    assert s1["pools"] == ["linux"], "stage 1 must name the pool the Linux worker is in"
    assert s2["pools"] == ["linux"], "stage 2 keeps `pools`: `--pool linux` is refused without it"
    assert s2["argv"] == s1["argv"], "stage 2 must not change the launcher"
    head = example().split("[[presets]]", 1)[0]
    assert "rcm reload --dry-run" in head, "the header must say to run `rcm reload --dry-run` first"
    assert "retry" in head, "the header must say why there is no [presets.retry] (exit 75)"


@needs_git
@pytest.mark.parametrize("which", ["stage1", "stage2"])
def test_lc36_both_stages_load_and_leave_the_rest_of_the_preset_alone(tmp_path: Path, which: str):
    """두 단계를 차례로 합쳐 `load_server_config` 가 읽는다 — 재시도 · env · requires 는 그대로."""
    stage = {"stage1": stage1, "stage2": stage2}[which]()
    # 예시가 더하는 키는 닫힌 집합이다 — `[presets.retry]` 나 `env` 가 끼어들면 여기서 걸린다
    assert set(stage) <= STAGE2_KEYS, (
        f"{which} adds keys it must not: {sorted(set(stage) - STAGE2_KEYS)}"
    )
    path = tmp_path / "server.toml"
    path.write_text(REPOS + to_toml(merged(stage)), encoding="utf-8")
    cfg = load_server_config(path, environ={})
    (preset,) = cfg.presets
    assert preset.name == "rcm-ci"
    assert preset.retry is None, "a retry policy would hide exit 75 (a machine that cannot run it)"
    assert preset.sample is False
    assert preset.supersede == "all"
    assert dict(preset.env) == BASE["env"], "the example must not touch [presets.env]"
    assert preset.requires == tuple(BASE["requires"]), "the example must not touch requires"
    assert preset.timeout_seconds == BASE["timeout_seconds"]
    assert preset.pool == "mac2", "the example must not move the preset's own pool"
    assert preset.argv == tuple(launcher()), "the launcher argv reaches the loaded preset as is"
    assert supersede_warnings(cfg) == []


@needs_git
def test_lc41_stage_two_is_any_capable_with_one_job_per_computer(tmp_path: Path):
    """2단계 = `any-capable` + 그룹 `rcm-ci` + 호스트 범위. 1단계는 풀 배치에 풀 범위 그대로."""
    path = tmp_path / "server.toml"
    path.write_text(REPOS + to_toml(merged(stage2())), encoding="utf-8")
    (p2,) = load_server_config(path, environ={}).presets
    assert p2.placement == PLACEMENT_CAPABLE
    assert p2.concurrency_group == "rcm-ci"
    assert p2.concurrency_scope == "host"
    assert p2.pool == "mac2" and p2.pools == ("linux",)

    path.write_text(REPOS + to_toml(merged(stage1())), encoding="utf-8")
    (p1,) = load_server_config(path, environ={}).presets
    assert p1.placement == PLACEMENT_POOL
    assert p1.concurrency_scope == "pool"
    assert p1.pool == "mac2" and p1.pools == ("linux",)


# ── LC37 · LC50 — 런처 ───────────────────────────────────────────────────────


def test_lc37_the_launcher_is_the_four_frozen_lines():
    """런처 글은 명세 §4.5.2 의 네 줄 그대로(끝에 줄바꿈 하나), `'''` 없이."""
    text = launcher()[5]
    assert text == LAUNCHER_TEXT
    assert "'''" not in text, "a triple quote would end the TOML string"
    # 같은 줄이 예시의 다른 곳(주석 포함)에 또 나오면 변이의 `old` 가 하나로 정해지지 않는다
    for line in LAUNCHER_TEXT.splitlines():
        assert example().count(line) == 1, f"launcher line appears more than once: {line!r}"


def run_launcher(
    tmp_path: Path,
    *extra: str,
    uname: str | None,
    script: str | None,
    env_extra: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess, Path]:
    """예시의 argv 를 고치지 않고 돌린다. PATH 는 가짜 `uname` 폴더 하나뿐이라 진짜 `uname` 에
    닿지 않는다 — `uname` 은 `Linux` · `Darwin` 을 찍거나(문자열) 실패하거나(`"fail"`)
    없다(None)."""
    home = tmp_path / "home"
    stubbin = tmp_path / "stubbin"
    home.mkdir(exist_ok=True)
    stubbin.mkdir(exist_ok=True)
    if uname is not None:
        body = "exit 1\n" if uname == "fail" else f"echo {uname}\n"
        fake = stubbin / "uname"
        fake.write_text("#!/bin/sh\n" + body)
        fake.chmod(0o755)
    if script is not None:
        target = home / ".config" / "rcm" / "scripts" / "rcm-ci.sh"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(script)
        target.chmod(0o644)  # 런처는 `/bin/bash "$f"` 로 돌리므로 실행 권한이 필요 없다
    env = {"HOME": str(home), "PATH": str(stubbin), **(env_extra or {})}
    proc = subprocess.run(
        [*launcher(), *extra], env=env, capture_output=True, text=True, timeout=30, cwd=tmp_path
    )
    return proc, home


RECORDER = (
    'printf "%s\\n" "$@" > "$HOME/args.txt"\n/usr/bin/env > "$HOME/env.txt"\nexit ${STUB_EXIT:-0}\n'
)


@needs_launcher_tools
@pytest.mark.parametrize("uname", ["Linux", "Darwin"])
def test_lc37_a_home_without_the_script_ends_75_on_both_paths(tmp_path: Path, uname: str):
    proc, home = run_launcher(tmp_path, uname=uname, script=None)
    assert proc.returncode == 75, (proc.returncode, proc.stdout, proc.stderr)  # 127 이 아니다
    assert proc.stdout.splitlines() == [MISSING_LINE], proc.stdout
    assert not (home / "args.txt").exists()


@needs_launcher_tools
def test_lc37_a_folder_where_the_script_should_be_is_not_a_script(tmp_path: Path):
    """`[ -f ]` — 같은 이름의 폴더가 있어도 설치된 것이 아니다."""
    (tmp_path / "home" / ".config" / "rcm" / "scripts" / "rcm-ci.sh").mkdir(parents=True)
    proc, _ = run_launcher(tmp_path, uname="Linux", script=None)
    assert proc.returncode == 75 and proc.stdout.splitlines() == [MISSING_LINE]


@needs_launcher_tools
def test_lc37_an_installed_script_is_execed_with_the_arguments(tmp_path: Path):
    """있는 홈에서는 그 스크립트가 인자와 함께 돌고, 그 종료 코드가 런처의 것이다."""
    proc, home = run_launcher(tmp_path, "--preflight", uname="Darwin", script=RECORDER)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert (home / "args.txt").read_text().splitlines() == ["--preflight"]

    proc, home = run_launcher(tmp_path, uname="Darwin", script=RECORDER)  # 잡은 인자 없이 돈다
    assert proc.returncode == 0
    assert (home / "args.txt").read_text() == "\n", "a job passes no argument"

    proc, _ = run_launcher(
        tmp_path, "--preflight", uname="Darwin", script=RECORDER, env_extra={"STUB_EXIT": "7"}
    )
    assert proc.returncode == 7, "the script's exit code must be the launcher's (exec, not a call)"


@needs_launcher_tools
@pytest.mark.parametrize(
    "uname, dropped",
    [("Linux", True), ("Darwin", False), ("fail", False), (None, False)],
    ids=["Linux", "Darwin", "uname-fails", "no-uname"],
)
def test_lc50_only_a_positive_linux_drops_the_three_variables(
    tmp_path: Path, uname: str | None, dropped: bool
):
    given = {
        "RCM_CI_PYTHON": "/x/py311",
        "RCM_CI_SMOKE_PYTHON": "/x/py314",
        "RCM_CHROME": "/x/chrome",
        "RCM_OTHER": "kept",
    }
    proc, home = run_launcher(tmp_path, uname=uname, script=RECORDER, env_extra=given)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    seen = dict(ln.split("=", 1) for ln in (home / "env.txt").read_text().splitlines() if "=" in ln)
    assert seen.get("RCM_OTHER") == "kept", "no other variable is touched"
    for name in THREE_VARS:
        if dropped:
            assert name not in seen, f"{name} must be dropped when uname says Linux"
        else:
            assert seen.get(name) == given[name], f"{name} must reach the script unchanged"


# ── e2e: 진짜 서버 + 진짜 워커 둘 ────────────────────────────────────────────

SERVER_TOML = """\
[server]
bind = "127.0.0.1"
port = {port}
data_dir = "{data_dir}"
lanes = 0
grace_seconds = 2
admission = "always"
worker_timeout_seconds = 10
worker_heartbeat_seconds = 1
worker_claim_wait_seconds = 2

[[repos]]
name = "rcm"
url = "{url}"

"""

WORKER_TOML = """\
{extra}[[repos]]
name = "rcm"
url = "{url}"
"""

#: 런처가 찾는 가짜 스크립트 — 어느 잡이 돌았는지 HOME 에 한 줄 남긴다
STUB_SCRIPT = 'echo "$RCM_JOB_ID" >> "$HOME/ran.txt"\necho ::rcm::summary::stub\nsleep 0.3\n'
MAC2, LINUX = "w-mac2", "w-linux"
POOL_OF = {MAC2: "mac2", LINUX: "linux"}


class PoolsServer(E2EServer):
    """`E2EServer` 의 수명 · HTTP 도우미는 그대로, 설정만 이 파일의 것."""

    def __init__(self, tmp_path: Path, *, url: str):
        self.port = free_port()
        self.data_dir = tmp_path / "server-data"
        self.config = tmp_path / "server.toml"
        self.log = tmp_path / "server.log"
        self.home = tmp_path / "home"
        self.home.mkdir(exist_ok=True)
        self.env = clean_env(self.home)
        self._url = url
        self.proc = None
        self._out = None

    def write_config(self, preset: dict[str, Any] | None) -> None:
        text = SERVER_TOML.format(port=self.port, data_dir=self.data_dir, url=self._url)
        self.config.write_text(text + (to_toml(preset) if preset else ""))

    def post(self, path: str, token: str, body: dict[str, Any]) -> tuple[int, Any]:
        req = urllib.request.Request(
            self.url + path,
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw = e.read()
            return e.code, json.loads(raw) if raw else {}


class PoolWorker:
    """`rcm worker` 하나. 토큰 이름 = 워커 이름, 풀은 이름으로 정해진다."""

    def __init__(self, rig: Rig, name: str, *, accept_any: bool = True):
        self.rig, self.name = rig, name
        self.log = rig.tmp / f"{name}.log"
        config = rig.tmp / f"{name}.toml"
        extra = "" if accept_any else "accept_any = false\n\n"
        config.write_text(WORKER_TOML.format(extra=extra, url=rig.remote.url))
        server = rig.server
        self.argv = [
            *RCM,
            "worker",
            "--server",
            server.url,
            "--pool",
            POOL_OF[name],
            "--lanes",
            "1",
            "--data",
            str(rig.tmp / f"{name}-data"),
            "--config",
            str(config),
        ]
        token = server.token(name, worker=True)
        self.env = {**server.env, "RCM_WORKER_TOKEN": token}
        self.proc: subprocess.Popen | None = None
        self._out = None

    def start(self) -> None:
        self._out = self.log.open("ab")
        self.proc = SessionProc(self.argv, env=self.env, stdout=self._out, stderr=subprocess.STDOUT)

    def log_text(self) -> str:
        return self.log.read_text(errors="replace") if self.log.exists() else ""

    def kill(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            check_real_worker(self.proc.pid, self.env)
            kill_group(self.proc.pid)
            self.proc.wait(timeout=10)
        if self._out is not None:
            self._out.close()
            self._out = None


class Rig:
    """서버 + (원하는) 워커 + 클라이언트 · admin 토큰. 상태는 HTTP 로 읽는다."""

    def __init__(self, tmp_path: Path, preset: dict[str, Any] | None):
        self.tmp = tmp_path
        remote_root = tmp_path / "remote"
        remote_root.mkdir()
        self.remote = build_remote(remote_root)
        self.server = PoolsServer(tmp_path, url=self.remote.url)
        self.workers: dict[str, PoolWorker] = {}
        try:
            self.server.write_config(preset)
            # 런처가 찾는 스크립트 — 워커의 HOME(= 서버 env 의 HOME) 아래, 모든 잡이 같은 것을 본다
            script = self.server.home / ".config" / "rcm" / "scripts" / "rcm-ci.sh"
            script.parent.mkdir(parents=True)
            script.write_text(STUB_SCRIPT)
            script.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH)
            self.server.start()
            self.client = self.server.token("laptop")
            self.admin = self.server.token("ops", admin=True)
        except BaseException:
            # R7 — 만들다 실패한 Rig 는 fixture 의 `made` 에 들어가지 못한다. 켠 서버를 여기서 끈다
            self.server.kill()
            raise

    def start_worker(self, name: str, *, accept_any: bool = True) -> PoolWorker:
        w = PoolWorker(self, name, accept_any=accept_any)
        self.workers[name] = w
        w.start()
        self.wait_reported(name)
        return w

    def wait_reported(self, name: str, timeout: float = 30) -> None:
        w = self.workers[name]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            assert w.proc is not None
            if w.proc.poll() is not None:
                raise AssertionError(f"{name} exited {w.proc.returncode}:\n{w.log_text()}")
            m = self.machines().get(name)
            if m and m["alive"] and m["fingerprint"]["hash"]:
                return
            time.sleep(0.1)
        raise AssertionError(f"{name} never reported:\n{w.log_text()}\n{self.server.log_text()}")

    def machines(self) -> dict[str, dict[str, Any]]:
        """`rcm machines --json` 의 `machines` 를 id 로 — 서버가 아직 안 뜨면 빈 사전."""
        out = rcm("machines", "--json", env=self.server.client_env(self.client))
        if out.returncode != 0:
            return {}
        try:
            doc = json.loads(out.stdout)
        except ValueError:
            return {}
        return {m["id"]: m for m in doc.get("machines", [])}

    def run(self, *, pool: str | None = None) -> tuple[dict[str, Any], str]:
        """`rcm run rcm-ci --source git_ref --ref main [--pool P] --no-wait --no-join`
        → (JSON 한 줄, stderr). 제출이 거절되면 시험이 그 자리에서 실패한다."""
        argv = ["run", "rcm-ci", "--source", "git_ref", "--ref", "main"]
        argv += ["--pool", pool] if pool else []
        out = rcm(
            *argv, "--no-wait", "--no-join", env=self.server.client_env(self.client), cwd=self.tmp
        )
        assert out.returncode == 0, (
            f"rcm run {' '.join(argv)} exited {out.returncode}: {out.stderr}"
        )
        return last_json(out.stdout), out.stderr

    def job(self, jid: int) -> dict[str, Any]:
        status, doc = self.server.get(f"/jobs/{jid}", self.client)
        assert status == 200, doc
        return doc

    def reasons(self, jid: int) -> set[str]:
        """대기열 줄이 말하는 사유 — 잡이 줄에 있는 동안만 보인다."""
        status, doc = self.server.get("/api/status", self.client)
        if status != 200:
            return set()
        return {
            str(row["reason"])
            for pool in doc.get("pools", [])
            for row in pool.get("queue", [])
            if row.get("id") == jid and row.get("reason")
        }

    def wait_terminal(self, jid: int, timeout: float = 40) -> tuple[dict[str, Any], set[str]]:
        """끝난 잡 문서와, 기다리는 동안 한 번이라도 본 사유들."""
        seen: set[str] = set()
        last: dict[str, Any] = {}

        def done() -> bool:
            nonlocal last
            seen.update(self.reasons(jid))
            last = self.job(jid)
            return last["state"] in TERMINAL

        try:
            wait_until(done, timeout, f"job #{jid} to finish")
        except AssertionError:
            logs = "\n".join(f"[{n}]\n{w.log_text()}" for n, w in self.workers.items())
            raise AssertionError(f"job #{jid} is {last.get('state')}:\n{logs}") from None
        return last, seen

    def run_and_finish(self, *, pool: str | None = None) -> int:
        """한 번에 하나 — 호스트 범위가 같은 컴퓨터의 둘을 막으므로 끝난 뒤 다음을 낸다."""
        answer, _ = self.run(pool=pool)
        jid = int(answer["job_id"])
        doc, _ = self.wait_terminal(jid)
        assert doc["state"] == "succeeded", (doc, self.stub_runs())
        return jid

    def stub_runs(self) -> list[str]:
        p = self.server.home / "ran.txt"
        return p.read_text().split() if p.exists() else []

    def store_jobs(self) -> list[Any]:
        store = Store(self.server.data_dir / "rcm.sqlite3")
        try:
            return list(store.list_jobs_by_preset(["rcm-ci"], 100))
        finally:
            store.close()

    def where(self, jid: int) -> tuple[str | None, str]:
        (job,) = [j for j in self.store_jobs() if j.id == jid]
        return job.worker_name, job.pool

    def teardown(self) -> None:
        """워커 · 서버를 모두 끈다. 하나가 실패해도 나머지는 끄고, 첫 실패를 마지막에 올린다(R7)."""
        first: BaseException | None = None
        for part in (*self.workers.values(), self.server):
            try:
                part.kill()
            except BaseException as e:  # noqa: BLE001 — 나머지를 끈 뒤 다시 올린다
                first = first or e
        if first is not None:
            raise first


@pytest.fixture
def rig_factory(tmp_path: Path):
    made: list[Rig] = []

    def make(preset: dict[str, Any] | None) -> Rig:
        rig = Rig(tmp_path, preset)
        made.append(rig)
        return rig

    yield make
    first: BaseException | None = None
    for rig in made:
        try:
            rig.teardown()
        except BaseException as e:  # noqa: BLE001 — 다음 Rig 도 꺼야 한다
            first = first or e
    if first is not None:
        raise first


# R7 — 시작이 실패해도 서버가 남지 않고, 끄는 길 하나가 실패해도 나머지가 꺼진다


@needs_git
def test_r7_a_failed_start_leaves_no_server_behind(tmp_path: Path, monkeypatch):
    killed: list[str] = []

    def no_start(self: PoolsServer) -> None:
        raise RuntimeError("the server did not start")

    monkeypatch.setattr(PoolsServer, "start", no_start)
    monkeypatch.setattr(PoolsServer, "kill", lambda self: killed.append("server"))
    with pytest.raises(RuntimeError, match="did not start"):
        Rig(tmp_path, None)
    assert killed == ["server"], "a Rig that failed to start must stop what it started"


def test_r7_teardown_stops_everything_even_when_one_stop_fails():
    killed: list[str] = []

    class Part:
        def __init__(self, name: str, fails: bool = False):
            self.name, self.fails = name, fails

        def kill(self) -> None:
            killed.append(self.name)
            if self.fails:
                raise RuntimeError(f"{self.name} would not stop")

    rig = object.__new__(Rig)
    rig.workers = {"a": Part("a", fails=True), "b": Part("b")}  # type: ignore[assignment]
    rig.server = Part("server")  # type: ignore[assignment]
    with pytest.raises(RuntimeError, match="would not stop"):
        rig.teardown()
    assert killed == ["a", "b", "server"], f"a failed stop left the rest running: {killed}"


e2e_needs = [needs_git, needs_launcher_tools]


def e2e(fn):
    """진짜 서버 · 워커가 필요한 시험 — git 과 런처의 두 절대 경로가 있어야 한다."""
    for mark in e2e_needs:
        fn = mark(fn)
    return fn


@e2e
def test_lc16_a_pool_linux_job_waits_when_no_linux_worker_is_up(rig_factory):
    rig = rig_factory(merged(stage1()))
    rig.start_worker(MAC2)
    answer, err = rig.run(pool="linux")
    jid = int(answer["job_id"])
    assert answer["state"] == "queued" and answer["reason"] == "worker_down", answer
    assert "worker down" in err, err
    time.sleep(5)  # 기다림(claim wait 2초)이 몇 번 돌아도 mac2 워커가 집어 가지 않는다
    assert rig.job(jid)["state"] == "queued"
    assert rig.where(jid) == (None, "linux")
    assert not [j for j in rig.store_jobs() if j.state == "succeeded"]
    assert rig.stub_runs() == []


@e2e
def test_lc17_stage_two_runs_on_mac2_when_no_linux_worker_is_up(rig_factory):
    rig = rig_factory(merged(stage2()))
    rig.start_worker(MAC2)
    answer, _ = rig.run()  # 감시기처럼 풀을 적지 않는다
    jid = int(answer["job_id"])
    assert answer.get("reason") != "worker_down", answer
    doc, seen = rig.wait_terminal(jid)
    assert doc["state"] == "succeeded", doc
    assert "worker_down" not in seen, f"the queue said worker_down for a job {MAC2} could take"
    assert rig.where(jid)[0] == MAC2


@e2e
def test_lc19_stage_one_sends_each_job_to_its_own_pool(rig_factory):
    rig = rig_factory(merged(stage1()))
    rig.start_worker(MAC2)
    rig.start_worker(LINUX)
    plain = rig.run_and_finish()
    named = rig.run_and_finish(pool="linux")
    assert rig.where(plain) == (MAC2, "mac2")
    assert rig.where(named) == (LINUX, "linux")
    assert sorted(rig.stub_runs()) == sorted([str(plain), str(named)]), (
        "the launcher found the script"
    )


@e2e
def test_lc29_the_linux_worker_becomes_eligible_and_needs_no_trial(rig_factory):
    rig = rig_factory(dict(BASE))  # 오너의 프리셋 그대로 — 예시를 얹기 전
    rig.start_worker(MAC2)
    rig.start_worker(LINUX)
    before = rig.machines()[LINUX]["presets"]["rcm-ci"]
    assert (before["state"], before["code"]) == ("ineligible", "other_pool"), before

    rig.server.write_config(merged(stage1()))
    status, body = rig.server.post("/reload", rig.admin, {})
    assert status == 200, body
    seen: list[dict[str, Any]] = []

    def eligible() -> bool:
        seen.append(rig.machines()[LINUX]["presets"]["rcm-ci"])
        return (seen[-1]["state"], seen[-1]["code"]) == ("eligible", "ok")

    wait_until(eligible, 30, f"{LINUX} to see rcm-ci as eligible after the reload")
    assert not [s for s in seen if s["code"] in ("trial_needed", "trial_unavailable")], seen
    assert rig.machines()[MAC2]["presets"]["rcm-ci"]["state"] == "eligible"  # 본래 풀은 그대로


@e2e
def test_lc57_a_worker_that_opted_out_takes_only_its_own_pool(rig_factory):
    rig = rig_factory(merged(stage2()))
    rig.start_worker(LINUX, accept_any=False)
    rig.start_worker(MAC2)
    for _ in range(3):
        jid = rig.run_and_finish()
        assert rig.where(jid)[0] == MAC2, "an opted-out worker took a job with no pool"
        assert rig.machines()[LINUX]["alive"], "the opted-out worker must stay up"
    named = rig.run_and_finish(pool="linux")
    assert rig.where(named) == (LINUX, "linux")


@e2e
def test_lc63_removing_the_stage_two_keys_and_reloading_keeps_the_linux_worker_out(rig_factory):
    rig = rig_factory(merged(stage2()))
    lin = rig.start_worker(LINUX)  # 먼저 혼자 — 2단계가 정말 켜졌다는 것을 본다
    first = rig.run_and_finish()
    assert rig.where(first)[0] == LINUX, "stage 2 was not on: the Linux worker did not take it"
    mac = rig.start_worker(MAC2)
    pids = (rig.server.proc.pid, lin.proc.pid, mac.proc.pid)

    rig.server.write_config(merged(stage1()))  # 2단계 키 셋만 지운다
    status, body = rig.server.post("/reload", rig.admin, {})
    assert status == 200, body

    for _ in range(3):
        jid = rig.run_and_finish()
        assert rig.where(jid)[0] == MAC2, "the Linux worker still takes jobs with no pool"
    named = rig.run_and_finish(pool="linux")
    assert rig.where(named) == (LINUX, "linux")
    assert pids == (rig.server.proc.pid, lin.proc.pid, mac.proc.pid)
    assert all(p.poll() is None for p in (rig.server.proc, lin.proc, mac.proc)), "nothing restarted"
